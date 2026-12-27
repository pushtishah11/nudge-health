"""Lab reports: add one typed in by hand, list, edit and delete.

Typing a report in is confirming it. The values are the person's own, so it
is saved as confirmed straight away; only what the AI reads from a PDF
(app/api/lab_uploads.py) needs a confirm step first, and confirming saves it
with save_report, the same as here. Only confirmed reports are listed or
edited, so unchecked numbers never reach the dashboard. Deleting works on
any report, a draft included, and takes its PDF with it.

Each result comes back with its position against its own report's range,
worked out every time and never stored. Reports are read in app/labs/reports.py,
which the doctor summary uses too. GET /lab-reports/by-test lists each test
across the reports instead (app/labs/history.py), read the same way.

Every query filters by the signed-in user, and another user's report is
answered with 404, never 403.
"""

import logging
import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, SessionDep
from app.dates import local_today
from app.labs import files
from app.labs.history import MarkerHistory, marker_histories
from app.labs.limits import MAX_NAME, MAX_RESULTS, MAX_UNIT, MAX_VALUE
from app.labs.ranges import plain_number
from app.labs.reports import LabReportOut, confirmed_reports, report_out
from app.models import LabReport, LabResult, User
from app.models.lasting import LabReportStatus
from app.packs import ALL_MARKERS

log = logging.getLogger(__name__)

router = APIRouter(prefix="/lab-reports", tags=["lab reports"])

MARKER_KEYS = frozenset(m.key for m in ALL_MARKERS)


def _required(text: str) -> str:
    if not text.strip():
        raise ValueError("this can't be empty")
    return text.strip()


def _optional(text: str | None) -> str | None:
    return (text or "").strip() or None


class LabResultIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The test's name as the report prints it, e.g. "TSH (Ultrasensitive)".
    marker: str = Field(max_length=MAX_NAME)
    # One of the packs' markers, so the same test lines up across reports.
    # Empty for a test that isn't in the list.
    marker_key: str | None = None
    # As printed: "4.31", "<0.01", "Negative".
    value: str = Field(max_length=MAX_VALUE)
    unit: str | None = Field(default=None, max_length=MAX_UNIT)
    # The report's own range; either end can be missing ("< 5.0"). Text, not
    # numbers, so every printed digit is kept: "0.40" stays "0.40".
    low: str | None = Field(default=None, max_length=MAX_VALUE)
    high: str | None = Field(default=None, max_length=MAX_VALUE)

    @field_validator("marker", "value")
    @classmethod
    def _not_blank(cls, text: str) -> str:
        return _required(text)

    @field_validator("unit")
    @classmethod
    def _blank_is_none(cls, unit: str | None) -> str | None:
        return _optional(unit)

    @field_validator("marker_key")
    @classmethod
    def _known_marker(cls, key: str | None) -> str | None:
        if key is not None and key not in MARKER_KEYS:
            raise ValueError("not one of the listed tests")
        return key

    @field_validator("low", "high")
    @classmethod
    def _range_end(cls, end: str | None) -> str | None:
        end = _optional(end)
        if end is not None and plain_number(end) is None:
            raise ValueError("a range end must be a plain number, like 0.4")
        return end

    @model_validator(mode="after")
    def _range_in_order(self) -> "LabResultIn":
        low, high = _number(self.low), _number(self.high)
        if low is not None and high is not None and low > high:
            raise ValueError("the range's low end is above its high end")
        return self


class LabReportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The day the sample was taken, as printed on the report.
    collected_on: date
    lab_name: str | None = Field(default=None, max_length=MAX_NAME)
    # In the report's own order.
    results: list[LabResultIn] = Field(min_length=1, max_length=MAX_RESULTS)

    @field_validator("lab_name")
    @classmethod
    def _blank_is_none(cls, name: str | None) -> str | None:
        return _optional(name)


@router.get("", response_model=list[LabReportOut])
def list_reports(user: CurrentUser, session: SessionDep) -> list[LabReportOut]:
    """Newest first, by the day the sample was taken."""
    return confirmed_reports(session, user.id)


@router.get("/by-test", response_model=list[MarkerHistory])
def list_by_test(user: CurrentUser, session: SessionDep) -> list[MarkerHistory]:
    """Each test on two or more reports, its results oldest first."""
    return marker_histories(session, user.id)


@router.post("", response_model=LabReportOut, status_code=status.HTTP_201_CREATED)
def add_report(body: LabReportIn, user: CurrentUser, session: SessionDep) -> LabReportOut:
    report = LabReport(user_id=user.id, status=LabReportStatus.CONFIRMED)
    out = save_report(session, user, report, body)
    session.commit()
    return out


@router.put("/{report_id}", response_model=LabReportOut)
def edit_report(
    report_id: uuid.UUID, body: LabReportIn, user: CurrentUser, session: SessionDep
) -> LabReportOut:
    """Replace the whole report with what the form holds now."""
    report = _find(session, user, report_id)
    out = save_report(session, user, report, body)
    session.commit()
    return out


@router.delete("/{report_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_report(report_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Response:
    """Delete a report, checked or not, with its results and its PDF."""
    report = session.scalar(
        select(LabReport).where(LabReport.id == report_id, LabReport.user_id == user.id)
    )
    if report is None:
        raise _not_found()
    name = report.file_path
    # Its results go with it: their foreign key deletes on cascade.
    session.delete(report)
    session.commit()
    # Only once the report is gone, so a failed delete never leaves a report
    # without its PDF. A file left behind is only logged, by id.
    if name is not None:
        try:
            files.remove(name)
        except OSError:
            log.exception("couldn't delete the PDF of deleted lab report %s", report_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def save_report(
    session: Session, user: User, report: LabReport, body: LabReportIn
) -> LabReportOut:
    """Write the report and its results, replacing any it had. Doesn't commit.

    The date is checked before anything is written, so a refused report
    leaves nothing behind, even before the request's session is rolled back.
    """
    if body.collected_on > local_today(user.timezone):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That date is after today")
    report.collected_on = body.collected_on
    report.lab_name = body.lab_name
    session.add(report)  # a new one joins the session; an edited one is already in it
    session.flush()  # gives a new report its id
    # An edit replaces every result, so the form is the whole report.
    session.execute(delete(LabResult).where(LabResult.report_id == report.id))
    results = [
        LabResult(
            user_id=user.id,
            report_id=report.id,
            line=line,
            marker=result.marker,
            marker_key=result.marker_key,
            value_text=result.value,
            # Worked out here, never sent: the number is whatever was printed.
            value=plain_number(result.value),
            unit=result.unit,
            ref_low=_number(result.low),
            ref_high=_number(result.high),
        )
        for line, result in enumerate(body.results)
    ]
    session.add_all(results)
    session.flush()
    return report_out(report, results)


def _find(session: Session, user: User, report_id: uuid.UUID) -> LabReport:
    # Filtering by user_id is what keeps one user's reports from another.
    report = session.scalar(
        select(LabReport).where(
            LabReport.id == report_id,
            LabReport.user_id == user.id,
            LabReport.status == LabReportStatus.CONFIRMED,
        )
    )
    if report is None:
        raise _not_found()
    return report


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "No such report")


def _number(text: str | None) -> Decimal | None:
    return None if text is None else plain_number(text)

