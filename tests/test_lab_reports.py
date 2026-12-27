"""Reading confirmed lab reports, as the Labs page and the doctor summary
both do. Made-up users and results in a rolled-back transaction."""

from datetime import UTC, date, datetime
from decimal import Decimal

from app.labs.reports import confirmed_reports
from app.models import LabReport, LabResult, User
from app.models.lasting import LabReportStatus


def test_only_reports_taken_in_the_range_are_read_both_ends_included(session):
    user = _new_user(session)
    for day in (date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 15), date(2026, 12, 31), date(2027, 1, 1)):
        _report(session, user, day)

    reports = confirmed_reports(session, user.id, between=(date(2026, 12, 1), date(2026, 12, 31)))

    assert [r.collected_on for r in reports] == [date(2026, 12, 31), date(2026, 12, 15), date(2026, 12, 1)]
    assert len(confirmed_reports(session, user.id)) == 5


def test_drafts_and_other_peoples_reports_are_never_read(session):
    user, other = _new_user(session), _new_user(session)
    _report(session, other, date(2026, 12, 1))
    session.add(LabReport(user_id=user.id, status=LabReportStatus.EXTRACTED, file_path="made-up.pdf",
                          parsed={"collected_on": "2026-12-03", "lab_name": None, "results": []}))
    session.flush()

    assert confirmed_reports(session, user.id) == []
    assert confirmed_reports(session, user.id, between=(date(2026, 1, 1), date(2026, 12, 31))) == []


def test_a_result_reads_as_it_was_printed_with_where_it_sits(session):
    user = _new_user(session)
    _report(session, user, date(2026, 12, 3))

    [report] = confirmed_reports(session, user.id)

    [result] = report.results
    assert (result.value, result.low, result.high, result.position) == ("4.31", "0.40", "4.0", "above")


def _new_user(session) -> User:
    user = User(channel="in_app", timezone="Asia/Kolkata", consent_at=datetime.now(UTC))
    session.add(user)
    session.flush()
    return user


def _report(session, user: User, day: date) -> LabReport:
    report = LabReport(user_id=user.id, status=LabReportStatus.CONFIRMED, collected_on=day)
    session.add(report)
    session.flush()
    session.add(LabResult(
        user_id=user.id, report_id=report.id, line=0, marker="TSH", value_text="4.31",
        value=Decimal("4.31"), ref_low=Decimal("0.40"), ref_high=Decimal("4.0"),
    ))
    session.flush()
    return report
