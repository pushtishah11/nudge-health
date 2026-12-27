"""The database's own rules for a lab report's state, so no code path can
leave a draft on a saved report or an unchecked report with no PDF."""

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.models import LabReport, User
from app.models.lasting import LabReportStatus as S

DRAFT = {"collected_on": None, "lab_name": None, "results": []}
FILE = "made-up.pdf"
DAY = date(2026, 12, 3)


@pytest.fixture
def user(session):
    user = User(channel="in_app", timezone="Asia/Kolkata", consent_at=datetime.now(UTC))
    session.add(user)
    session.flush()
    return user


@pytest.mark.parametrize(
    "fields",
    [
        {"status": S.UPLOADED, "file_path": FILE},
        {"status": S.EXTRACTED, "file_path": FILE, "parsed": DRAFT},
        {"status": S.FAILED, "file_path": FILE},
        {"status": S.CONFIRMED, "collected_on": DAY},  # typed in
        {"status": S.CONFIRMED, "collected_on": DAY, "file_path": FILE},  # uploaded, then checked
    ],
    ids=["uploaded", "extracted", "failed", "typed_in", "confirmed_upload"],
)
def test_allowed(session, user, fields):
    session.add(LabReport(user_id=user.id, **fields))
    session.flush()


@pytest.mark.parametrize(
    "fields, rule",
    [
        ({"status": S.EXTRACTED, "file_path": FILE}, "draft_only_when_extracted"),
        ({"status": S.UPLOADED, "file_path": FILE, "parsed": DRAFT}, "draft_only_when_extracted"),
        ({"status": S.FAILED, "file_path": FILE, "parsed": DRAFT}, "draft_only_when_extracted"),
        ({"status": S.CONFIRMED, "collected_on": DAY, "file_path": FILE, "parsed": DRAFT},
         "draft_only_when_extracted"),
        ({"status": S.UPLOADED}, "unconfirmed_has_file"),
        ({"status": S.EXTRACTED, "parsed": DRAFT}, "unconfirmed_has_file"),
        ({"status": S.FAILED}, "unconfirmed_has_file"),
    ],
    ids=["extracted_no_draft", "uploaded_draft", "failed_draft", "confirmed_draft",
         "uploaded_no_file", "extracted_no_file", "failed_no_file"],
)
def test_refused(session, user, fields, rule):
    with pytest.raises(IntegrityError, match=f"ck_lab_reports_{rule}"), session.begin_nested():
        session.add(LabReport(user_id=user.id, **fields))
        session.flush()


def test_clearing_a_draft_empties_the_column(session, user):
    report = LabReport(user_id=user.id, status=S.EXTRACTED, file_path=FILE, parsed=DRAFT)
    session.add(report)
    session.flush()

    report.status, report.parsed, report.collected_on = S.CONFIRMED, None, DAY
    session.flush()

    # SQL's NULL, not the JSON value null, which the rule would see as a draft.
    stored = session.scalar(text("SELECT parsed IS NULL FROM lab_reports WHERE id = :id"),
                            {"id": report.id})
    assert stored is True
    assert session.scalar(select(LabReport.parsed).where(LabReport.id == report.id)) is None
