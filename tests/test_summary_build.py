"""Putting the doctor summary together for a date range, with made-up
check-ins in a rolled-back transaction."""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import (
    DailyLog,
    DoctorQuestion,
    Insight,
    LabReport,
    LabResult,
    Meal,
    Medication,
    Message,
    Period,
    Symptom,
    SymptomEntry,
    User,
)
from app.models.lasting import LabReportStatus
from app.packs.sync import sync
from app.summary.build import NOT_A_DIAGNOSIS, build_summary
from app.tracking import start_tracking

TODAY = date(2026, 12, 10)
START, END = date(2026, 12, 3), date(2026, 12, 9)


@pytest.fixture
def user(session):
    sync(session)
    user = User(channel="in_app", timezone="Asia/Kolkata", consent_at=datetime.now(UTC))
    session.add(user)
    session.flush()
    start_tracking(session, user.id, ["bloating"], on=date(2026, 1, 1))
    # Nov 30 to Dec 10 checked in, except Dec 4. Bloating on all 5 days with
    # dairy (Dec 6-10) and none of the 5 without: enough for an insight.
    for n in range(11):
        day = TODAY - timedelta(days=n)
        if day == date(2026, 12, 4):
            continue
        dairy = n < 5
        session.add(DailyLog(user_id=user.id, log_date=day, checked_in_at=datetime.now(UTC), source="dashboard"))
        session.add(Meal(user_id=user.id, log_date=day, description="made-up meal",
                         tags=["dairy"] if dairy else [], source="dashboard"))
        if dairy:
            bloating = session.scalar(select(Symptom.id).where(Symptom.key == "bloating"))
            session.add(SymptomEntry(user_id=user.id, log_date=day, symptom_id=bloating, source="dashboard"))
    for day in (date(2026, 12, 4), TODAY):
        session.add(Message(user_id=user.id, direction="inbound", channel="in_app", body="made-up reply",
                            log_date=day, red_flag="blood_in_stool", red_flag_by="rules"))
    session.add(DoctorQuestion(user_id=user.id, text="Should I get a stool test?"))
    session.flush()
    return user


def test_the_summary_covers_its_range(session, user):
    summary = build_summary(session, user, START, END, today=TODAY)

    assert (summary.start, summary.end) == (START, END)
    # Dec 3-9 is 7 days; Dec 4 has no check-in.
    assert (summary.days_in_range, summary.check_in_days) == (7, 6)
    assert summary.note == NOT_A_DIAGNOSIS
    # Dec 6-9 have bloating; Dec 10 is after the range.
    [bloating] = summary.symptoms
    assert (bloating.label, bloating.days, bloating.out_of) == ("Bloating", 4, 6)
    # Dec 4's red flag counts though it isn't a check-in; Dec 10's is outside.
    assert [(f.log_date, f.kind) for f in summary.red_flags] == [(date(2026, 12, 4), "blood_in_stool")]
    assert [q.text for q in summary.questions] == ["Should I get a stool test?"]
    assert [r.name for r in summary.ratings] == ["energy", "mood", "stress"]
    assert (summary.sleep.days_reported, summary.bowel.entries) == (0, 0)


def test_insights_are_recounted_and_shown_in_my_own_voice(session, user):
    summary = build_summary(session, user, START, END, today=TODAY)

    [row] = session.scalars(select(Insight).where(Insight.user_id == user.id))
    # The same pattern and counts as Patterns shows, in the voice the whole
    # summary has. Counted over its own 90-day window, which its sentence
    # names: Dec 10 is in it, though it's after the summary's range.
    assert row.text == (
        "In the last 90 days: Bloating on 5 of the 5 days you logged dairy, and on 0 of the 5 days "
        "you logged meals without it. A possible pattern, not proof."
    )
    assert [(i.id, i.text) for i in summary.insights] == [(row.id, (
        "In the last 90 days: Bloating on 5 of the 5 days I logged dairy, and on 0 of the 5 days "
        "I logged meals without it. A possible pattern, not proof."
    ))]


def test_a_dismissed_insight_is_left_out(session, user):
    build_summary(session, user, START, END, today=TODAY)
    session.execute(Insight.__table__.update().where(Insight.user_id == user.id)
                    .values(dismissed_at=datetime.now(UTC)))

    assert build_summary(session, user, START, END, today=TODAY).insights == []


def test_lab_reports_taken_in_the_range_are_shown_oldest_first(session, user):
    for day, lab in [(START - timedelta(days=1), "before"), (END, "last day"), (START, "first day"),
                     (END + timedelta(days=1), "after")]:
        report = LabReport(user_id=user.id, status=LabReportStatus.CONFIRMED, collected_on=day, lab_name=lab)
        session.add(report)
        session.flush()
        session.add(LabResult(user_id=user.id, report_id=report.id, line=0, marker="TSH", value_text="2.0"))
    session.flush()

    labs = build_summary(session, user, START, END, today=TODAY).labs

    assert [r.lab_name for r in labs] == ["first day", "last day"]
    assert [r.marker for r in labs[0].results] == ["TSH"]


def test_medicines_taken_on_a_day_in_the_range_are_shown_as_the_medicines_page_lists_them(session, user):
    for name, started, stopped in [
        ("zinc", None, START),  # stopped on its first day
        ("Vitamin D", None, None),  # no days known
        ("iron", END, None),  # started on its last day
        ("Metformin", date(2026, 11, 1), START - timedelta(days=1)),  # stopped the day before
        ("Inositol", END + timedelta(days=1), None),  # started the day after
        ("Antacid", START + timedelta(days=1), START + timedelta(days=2)),  # inside it
    ]:
        session.add(Medication(user_id=user.id, name=name, started_on=started, stopped_on=stopped))
    session.flush()

    meds = build_summary(session, user, START, END, today=TODAY).medications

    # Still taken first, by name, then the stopped, most recently stopped first.
    assert [m.name for m in meds] == ["iron", "Vitamin D", "Antacid", "zinc"]


def test_another_users_medicines_are_not_shown(session, user):
    someone_else = User(channel="in_app", timezone="Asia/Kolkata", consent_at=datetime.now(UTC))
    session.add(someone_else)
    session.flush()
    session.add(Medication(user_id=someone_else.id, name="Iron"))
    session.flush()

    assert build_summary(session, user, START, END, today=TODAY).medications == []


def _period(session, user, start, end=None):
    session.add(Period(user_id=user.id, start_date=start, end_date=end, source="dashboard"))
    session.flush()


def test_periods_that_started_in_the_range_are_shown_oldest_first(session, user):
    _period(session, user, date(2026, 11, 5), date(2026, 11, 9))
    # It runs into the range but started before it, so it isn't shown.
    _period(session, user, date(2026, 11, 30), START)
    _period(session, user, START + timedelta(days=1), START + timedelta(days=2))
    _period(session, user, END, END)
    # Started after the range.
    _period(session, user, TODAY)

    section = build_summary(session, user, START, END, today=TODAY).periods

    assert [(p.start_date, p.days, p.days_after_previous) for p in section.periods] == [
        # The first one's gap counts from the one before the range.
        (date(2026, 12, 4), 2, 4),
        (END, 1, 5),
    ]
    assert (section.shortest_gap, section.longest_gap) == (4, 5)


def test_a_period_still_going_counts_up_to_today_not_the_end_of_the_range(session, user):
    _period(session, user, END)

    [period] = build_summary(session, user, START, END, today=TODAY).periods.periods

    # Dec 9 and 10.
    assert (period.end_date, period.days) == (None, 2)


def test_with_no_gap_to_count_there_is_no_shortest_or_longest(session, user):
    _period(session, user, START, START)

    section = build_summary(session, user, START, END, today=TODAY).periods

    assert [p.days_after_previous for p in section.periods] == [None]
    assert (section.shortest_gap, section.longest_gap) == (None, None)


def test_with_no_periods_the_section_is_empty(session, user):
    section = build_summary(session, user, START, END, today=TODAY).periods

    assert (section.periods, section.shortest_gap, section.longest_gap) == ([], None, None)


def test_a_one_day_range(session, user):
    summary = build_summary(session, user, END, END, today=TODAY)
    assert (summary.days_in_range, summary.check_in_days) == (1, 1)


def test_start_after_end_is_refused(session, user):
    with pytest.raises(ValueError):
        build_summary(session, user, END, START, today=TODAY)
