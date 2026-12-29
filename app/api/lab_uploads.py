"""Lab report PDFs: upload one, list the reports waiting to be checked, open
a report's PDF, and confirm one once it's checked. Discarding one is deleting
it (app/api/lab_reports.py).

An upload is saved and committed before it is read, so the PDF is kept
whatever happens next and no transaction stays open during the AI call, as
with chat messages. Reading it gives a draft (extracted) or nothing (failed).
Either way the person checks it, or types it in from the PDF, in the same
form as a typed-in report, and only then does it reach the Labs page or the
doctor summary.

The PDF is the request's whole body (Content-Type: application/pdf), so no
form-parsing library is needed.

Every query filters by the signed-in user, and another user's report is
answered with 404, never 403.
"""

import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, SessionDep
from app.api.lab_reports import LabReportIn, save_report
from app.claude import DrafterNotConfigured
from app.labs import files
from app.labs.extract import ExtractionFailed, read_report
from app.labs.prompt import LabDraft
from app.labs.reports import LabReportOut
from app.models import LabReport, LabUpload, User
from app.models.lasting import LabReportStatus

log = logging.getLogger(__name__)

router = APIRouter(prefix="/lab-reports", tags=["lab reports"])

# Reports are usually well under 1 MB; scans of many pages can be a few MB.
MAX_PDF_BYTES = 10 * 1024 * 1024
# Each upload is a paid AI call, and a long one. Nobody needs this many in a
# day; it caps the cost of a bug or of someone abusing an account.
DAILY_UPLOADS = 10

Reader = Callable[[bytes], LabDraft]


def get_reader() -> Reader:
    """The real reader. Tests replace it, so they never call the API."""
    return read_report


ReaderDep = Annotated[Reader, Depends(get_reader)]


async def _pdf_body(request: Request) -> bytes:
    """The uploaded PDF. Read in pieces, so an oversized body is refused as
    soon as it passes the limit instead of being held in memory first."""
    media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media_type != "application/pdf":
        raise _not_a_pdf()
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > MAX_PDF_BYTES:
        raise _too_large()
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_PDF_BYTES:
            raise _too_large()
    # Every PDF starts this way. Checked here, so a wrong file isn't paid for.
    if not body.startswith(b"%PDF-"):
        raise _not_a_pdf()
    return bytes(body)


PdfBody = Annotated[bytes, Depends(_pdf_body)]


class LabDraftOut(BaseModel):
    id: uuid.UUID
    # uploaded: not read (yet, or reading stopped short); extracted: a draft
    # to check; failed: couldn't be read, so it's typed in from the PDF.
    status: str
    uploaded_at: datetime
    draft: LabDraft | None


# The body isn't a declared parameter, so the API description says what it is.
_PDF_REQUEST = {
    "requestBody": {
        "required": True,
        "content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}},
    }
}


@router.post(
    "/upload",
    status_code=status.HTTP_201_CREATED,
    response_model=LabDraftOut,
    openapi_extra=_PDF_REQUEST,
)
def upload_report(
    user: CurrentUser, session: SessionDep, reader: ReaderDep, pdf: PdfBody
) -> LabDraftOut:
    """Upload a lab report PDF. It comes back as a draft to check, or as
    failed, to type in from the PDF."""
    if _uploads_in_last_day(session, user) >= DAILY_UPLOADS:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "That's a lot of reports for one day. Please try again tomorrow.",
        )

    report = LabReport(id=uuid.uuid4(), user_id=user.id, status=LabReportStatus.UPLOADED)
    report.file_path = files.save(report.id, pdf)
    # Counted from here on, whatever happens to the report.
    session.add_all([report, LabUpload(user_id=user.id)])
    try:
        # Committed before reading, so the PDF is kept whatever happens next.
        session.commit()
    except Exception:
        files.remove(report.file_path)  # nothing points at it
        raise

    try:
        draft = reader(pdf)
    except DrafterNotConfigured:
        log.error("lab reader is not configured: no Claude API key or sign-in")
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Reading reports isn't available right now. Your PDF is saved.",
        ) from None
    except ExtractionFailed:
        report.status = LabReportStatus.FAILED
    else:
        report.status = LabReportStatus.EXTRACTED
        report.parsed = draft.model_dump(mode="json")
    session.commit()
    return _out(report)


@router.get("/drafts", response_model=list[LabDraftOut])
def list_drafts(user: CurrentUser, session: SessionDep) -> list[LabDraftOut]:
    """Uploaded reports not yet checked, newest upload first."""
    reports = session.scalars(
        select(LabReport)
        .where(LabReport.user_id == user.id, LabReport.status != LabReportStatus.CONFIRMED)
        .order_by(LabReport.created_at.desc(), LabReport.id)
    )
    return [_out(report) for report in reports]


@router.get(
    "/{report_id}/file",
    response_class=FileResponse,
    responses={200: {"content": {"application/pdf": {}}}},
)
def report_file(report_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> FileResponse:
    """The report's PDF, to check a draft against. Any report with one."""
    name = session.scalar(
        select(LabReport.file_path).where(
            LabReport.id == report_id,
            LabReport.user_id == user.id,
            LabReport.file_path.is_not(None),
        )
    )
    if name is None or not files.path(name).is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such report")
    return FileResponse(
        files.path(name),
        media_type="application/pdf",
        # Shown in the browser, under a name that says nothing about whose it is.
        filename="lab-report.pdf",
        content_disposition_type="inline",
        # Health data: not kept in the browser's cache, never sniffed as anything else.
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.post("/{report_id}/confirm", response_model=LabReportOut)
def confirm_report(
    report_id: uuid.UUID, body: LabReportIn, user: CurrentUser, session: SessionDep
) -> LabReportOut:
    """Save a report the person has checked: a draft as they corrected it, or
    one typed in from a PDF that couldn't be read. It gets the same checks as
    a typed-in report, and the draft is cleared."""
    # Filtering by user_id is what keeps one user's reports from another.
    # The row lock means two confirms at once can't both save results.
    report = session.scalar(
        select(LabReport)
        .where(LabReport.id == report_id, LabReport.user_id == user.id)
        .with_for_update()
    )
    if report is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such report")
    if report.status == LabReportStatus.CONFIRMED:
        raise HTTPException(status.HTTP_409_CONFLICT, "That report has no draft waiting")
    # Saved first: it refuses a date after today before writing anything.
    out = save_report(session, user, report, body)
    report.status = LabReportStatus.CONFIRMED
    report.parsed = None
    session.commit()
    return out


def _uploads_in_last_day(session: Session, user: User) -> int:
    # Uploads, not reports: deleting a report doesn't give its place back.
    since = datetime.now(UTC) - timedelta(days=1)
    return session.scalar(
        select(func.count())
        .select_from(LabUpload)
        .where(LabUpload.user_id == user.id, LabUpload.uploaded_at > since)
    )


def _out(report: LabReport) -> LabDraftOut:
    return LabDraftOut(
        id=report.id,
        status=report.status,
        uploaded_at=report.created_at,
        draft=None if report.parsed is None else LabDraft.model_validate(report.parsed),
    )


def _not_a_pdf() -> HTTPException:
    return HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Only a PDF can be uploaded")


def _too_large() -> HTTPException:
    return HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "That PDF is too large")
