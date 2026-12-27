"""Uploading lab report PDFs, through the real app, with made-up users and a
fake reader, so no test calls the API. The "PDFs" are a few made-up bytes:
the fake reader never opens them."""

from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from starlette.requests import Request

from app.api.deps import get_session
from app.api.lab_uploads import DAILY_UPLOADS, MAX_PDF_BYTES, get_reader
from app.claude import DrafterNotConfigured
from app.labs.extract import ExtractionFailed
from app.labs.prompt import LabDraft
from app.main import app
from app.models import LabReport, User
from app.models.lasting import LabReportStatus

PDF = b"%PDF-1.7\nmade-up lab report\n%%EOF"
PDF_HEADERS = {"Content-Type": "application/pdf"}
DRAFT = {
    "collected_on": "2026-12-03",
    "lab_name": "Made-up Labs",
    "results": [{"marker": "TSH (Ultrasensitive)", "marker_key": "tsh", "value": "4.31",
                 "unit": "mIU/L", "low": "0.40", "high": "4.0", "page": 1}],
}


class FakeReader:
    def __init__(self):
        self.calls = []
        self.error = None

    def __call__(self, pdf):
        self.calls.append(pdf)
        if self.error:
            raise self.error
        return LabDraft.model_validate(DRAFT)


@pytest.fixture
def reader():
    return FakeReader()


@pytest.fixture
def client(session, reader):
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_reader] = lambda: reader
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def user(session):
    return _new_user(session)


@pytest.fixture
def headers(auth_headers, user):
    return auth_headers(user) | PDF_HEADERS


def test_an_upload_is_saved_then_read_into_a_draft(client, session, headers, user, reader, lab_files):
    response = client.post("/lab-reports/upload", content=PDF, headers=headers)

    assert response.status_code == 201
    body = response.json()
    assert (body["status"], body["draft"]) == ("extracted", DRAFT)
    assert reader.calls == [PDF]
    session.rollback()  # undoes anything the route didn't commit
    [report] = _reports(session, user)
    assert (str(report.id), report.status, report.parsed) == (body["id"], "extracted", DRAFT)
    # Named by id only, and kept where the setting says.
    assert report.file_path == f"{report.id}.pdf"
    assert (lab_files / report.file_path).read_bytes() == PDF
    assert [p.name for p in lab_files.iterdir()] == [report.file_path]


def test_a_draft_is_waiting_to_be_checked_and_not_yet_on_the_labs_page(client, headers):
    uploaded = client.post("/lab-reports/upload", content=PDF, headers=headers).json()

    assert client.get("/lab-reports/drafts", headers=headers).json() == [uploaded]
    assert client.get("/lab-reports", headers=headers).json() == []


def test_a_report_that_cant_be_read_is_kept_to_type_in(client, session, headers, user, reader, lab_files):
    reader.error = ExtractionFailed("stopped: refusal, category None")

    response = client.post("/lab-reports/upload", content=PDF, headers=headers)

    assert response.status_code == 201
    assert (response.json()["status"], response.json()["draft"]) == ("failed", None)
    session.rollback()  # undoes anything the route didn't commit
    [report] = _reports(session, user)
    assert (report.status, report.parsed) == ("failed", None)
    assert (lab_files / report.file_path).read_bytes() == PDF


def test_with_no_reader_set_up_the_pdf_is_still_kept(client, session, headers, user, reader, lab_files):
    reader.error = DrafterNotConfigured("no Claude API key or `ant auth login` sign-in found")

    response = client.post("/lab-reports/upload", content=PDF, headers=headers)

    assert response.status_code == 503
    assert response.json()["detail"] == "Reading reports isn't available right now. Your PDF is saved."
    session.rollback()  # the upload itself was committed before reading
    [report] = _reports(session, user)
    assert (report.status, report.parsed) == ("uploaded", None)
    assert (lab_files / report.file_path).read_bytes() == PDF
    [waiting] = client.get("/lab-reports/drafts", headers=headers).json()
    assert (waiting["id"], waiting["status"]) == (str(report.id), "uploaded")


@pytest.mark.parametrize("content_type", ["application/pdf; charset=binary", "Application/PDF"])
def test_the_pdf_type_is_read_loosely(client, auth_headers, user, content_type):
    response = client.post("/lab-reports/upload", content=PDF,
                           headers=auth_headers(user) | {"Content-Type": content_type})
    assert response.status_code == 201


@pytest.mark.parametrize(
    ("content", "content_type"),
    [
        (PDF, "image/png"),
        (PDF, None),
        (b"\x89PNG\r\n\x1a\n made-up", "application/pdf"),
        (b"", "application/pdf"),
        (b" %PDF-1.7", "application/pdf"),
    ],
    ids=["png_type", "no_type", "png_bytes", "empty", "not_at_the_start"],
)
def test_only_a_pdf_is_taken(client, session, auth_headers, user, reader, lab_files, content, content_type):
    headers = auth_headers(user) | ({"Content-Type": content_type} if content_type else {})

    response = client.post("/lab-reports/upload", content=content, headers=headers)

    assert response.status_code == 415
    _assert_nothing_kept(session, user, reader, lab_files)


def test_a_pdf_at_the_size_limit_is_taken(client, headers):
    pdf = PDF + b"0" * (MAX_PDF_BYTES - len(PDF))
    assert client.post("/lab-reports/upload", content=pdf, headers=headers).status_code == 201


@pytest.mark.parametrize("chunked", [False, True], ids=["with_length", "chunked"])
def test_a_pdf_over_the_size_limit_is_refused(client, session, headers, user, reader, lab_files, chunked):
    pdf = PDF + b"0" * (MAX_PDF_BYTES + 1 - len(PDF))
    # Sent in pieces, a body has no Content-Length, so the limit is counted as it arrives.
    content = (pdf[i:i + 65536] for i in range(0, len(pdf), 65536)) if chunked else pdf

    response = client.post("/lab-reports/upload", content=content, headers=headers)

    assert response.status_code == 413
    _assert_nothing_kept(session, user, reader, lab_files)


def test_a_stated_length_over_the_limit_is_refused_before_reading(client, headers, monkeypatch):
    read = []
    original = Request.stream

    def stream(request):
        read.append(True)
        return original(request)

    monkeypatch.setattr(Request, "stream", stream)

    response = client.post("/lab-reports/upload", content=PDF + b"0" * MAX_PDF_BYTES, headers=headers)

    assert response.status_code == 413
    assert read == []


def test_the_daily_limit_counts_every_upload(client, session, headers, user, reader, lab_files):
    recent = datetime.now(UTC) - timedelta(hours=23)
    for n in range(DAILY_UPLOADS - 1):
        _add(session, user, status=LabReportStatus.FAILED, file_path=f"made-up-{n}.pdf", created_at=recent)
    # A checked upload was still an upload.
    _add(session, user, status=LabReportStatus.CONFIRMED, collected_on=date(2026, 12, 1),
         file_path="made-up-confirmed.pdf", created_at=recent)
    before = len(_reports(session, user))

    response = client.post("/lab-reports/upload", content=PDF, headers=headers)

    assert response.status_code == 429
    assert len(_reports(session, user)) == before
    assert reader.calls == []
    assert not lab_files.exists()


def test_under_the_daily_limit_an_upload_is_taken(client, session, headers, user):
    recent = datetime.now(UTC) - timedelta(hours=23)
    for n in range(DAILY_UPLOADS - 1):
        _add(session, user, status=LabReportStatus.FAILED, file_path=f"made-up-{n}.pdf", created_at=recent)
    # Neither of these counts: a typed-in report, and an upload over a day ago.
    _add(session, user, status=LabReportStatus.CONFIRMED, collected_on=date(2026, 12, 1), created_at=recent)
    _add(session, user, status=LabReportStatus.FAILED, file_path="made-up-old.pdf",
         created_at=datetime.now(UTC) - timedelta(hours=25))

    assert client.post("/lab-reports/upload", content=PDF, headers=headers).status_code == 201


def test_another_users_uploads_dont_count(client, session, headers):
    other = _new_user(session)
    for n in range(DAILY_UPLOADS):
        _add(session, other, status=LabReportStatus.FAILED, file_path=f"made-up-{n}.pdf")

    assert client.post("/lab-reports/upload", content=PDF, headers=headers).status_code == 201


def test_signing_in_comes_first(client, session, user, reader, lab_files):
    response = client.post("/lab-reports/upload", content=PDF, headers=PDF_HEADERS)

    assert response.status_code == 401
    _assert_nothing_kept(session, user, reader, lab_files)


def test_if_saving_fails_the_file_goes_too(client, session, headers, lab_files, monkeypatch):
    def broken_commit():
        raise RuntimeError("made-up database failure")

    monkeypatch.setattr(session, "commit", broken_commit)

    with pytest.raises(RuntimeError, match="made-up database failure"):
        client.post("/lab-reports/upload", content=PDF, headers=headers)

    assert list(lab_files.iterdir()) == []


def test_drafts_are_newest_first_and_only_unchecked_ones(client, session, headers, user):
    older = _add(session, user, status=LabReportStatus.FAILED, file_path="a.pdf",
                 created_at=datetime(2026, 12, 1, tzinfo=UTC))
    newer = _add(session, user, status=LabReportStatus.EXTRACTED, file_path="b.pdf", parsed=DRAFT,
                 created_at=datetime(2026, 12, 2, tzinfo=UTC))
    _add(session, user, status=LabReportStatus.CONFIRMED, collected_on=date(2026, 12, 1), file_path="c.pdf")

    drafts = client.get("/lab-reports/drafts", headers=headers).json()

    assert drafts == [
        {"id": str(newer.id), "status": "extracted", "uploaded_at": "2026-12-02T00:00:00Z", "draft": DRAFT},
        {"id": str(older.id), "status": "failed", "uploaded_at": "2026-12-01T00:00:00Z", "draft": None},
    ]


def test_each_user_sees_only_their_own_drafts(client, session, headers):
    _add(session, _new_user(session), status=LabReportStatus.EXTRACTED, file_path="theirs.pdf", parsed=DRAFT)

    assert client.get("/lab-reports/drafts", headers=headers).json() == []


def test_the_pdf_can_be_opened_to_check_the_draft(client, headers):
    uploaded = client.post("/lab-reports/upload", content=PDF, headers=headers).json()

    response = client.get(f"/lab-reports/{uploaded['id']}/file", headers=headers)

    assert response.status_code == 200
    assert response.content == PDF
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == 'inline; filename="lab-report.pdf"'
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_a_checked_upload_still_has_its_pdf(client, session, headers, user, lab_files):
    lab_files.mkdir()
    (lab_files / "checked.pdf").write_bytes(PDF)
    report = _add(session, user, status=LabReportStatus.CONFIRMED, collected_on=date(2026, 12, 1),
                  file_path="checked.pdf")

    assert client.get(f"/lab-reports/{report.id}/file", headers=headers).content == PDF


def test_another_users_pdf_is_not_found(client, session, auth_headers, user):
    other = _new_user(session)
    other_headers = auth_headers(other) | PDF_HEADERS
    theirs = client.post("/lab-reports/upload", content=PDF, headers=other_headers).json()

    response = client.get(f"/lab-reports/{theirs['id']}/file", headers=auth_headers(user))

    assert response.status_code == 404


def test_no_pdf_is_not_found(client, session, headers, user, lab_files):
    typed_in = _add(session, user, status=LabReportStatus.CONFIRMED, collected_on=date(2026, 12, 1))
    gone = _add(session, user, status=LabReportStatus.FAILED, file_path="gone.pdf")

    for report_id in (typed_in.id, gone.id, "00000000-0000-0000-0000-000000000000"):
        assert client.get(f"/lab-reports/{report_id}/file", headers=headers).status_code == 404


def _assert_nothing_kept(session, user, reader, lab_files):
    assert _reports(session, user) == []
    assert reader.calls == []
    assert not lab_files.exists() or list(lab_files.iterdir()) == []


def _new_user(session) -> User:
    user = User(channel="in_app", timezone="Asia/Kolkata", consent_at=datetime.now(UTC))
    session.add(user)
    session.flush()
    return user


def _add(session, user, **fields) -> LabReport:
    report = LabReport(user_id=user.id, **fields)
    session.add(report)
    session.flush()
    return report


def _reports(session, user) -> list[LabReport]:
    session.expire_all()
    return list(session.scalars(select(LabReport).where(LabReport.user_id == user.id)))
