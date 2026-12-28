"""The sections of the doctor summary, one function each.

Everything here is plain counting over the user's checked-in days, with the
same missing-data rules as insights (app/insights/days.py): a day without a
confirmed check-in isn't counted, and a symptom's absence only counts on
days it was tracked. Numbers are reported as counts of days, never as
averages or labels like "high" or "poor", so nothing reads as a judgement.
"""

import statistics
import uuid
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.insights.days import FREE_TEXT, Day, worst_severity
from app.models import BowelEntry, DailyLog, DoctorQuestion, Message, Workout
from app.packs import SYMPTOM_LABELS
from app.periods import PeriodOut, recorded_periods

SEVERITY_NAMES = {1: "mild", 2: "moderate", 3: "severe", None: "not said"}
# What each red-flag rule (app/safety/red_flags.py) is called on the page. It
# names what was mentioned, never what it might mean.
RED_FLAG_NAMES = {
    "blood_in_stool": "blood in stool",
    "severe_pain": "severe or worsening pain",
    "weight_loss": "weight loss",
    "fever_with_gut": "fever with gut symptoms",
    "trouble_swallowing": "trouble swallowing",
    "repeated_vomiting": "repeated vomiting",
}
RATINGS = ("energy", "mood", "stress")


class SymptomLine(BaseModel):
    label: str
    # Days it was present.
    days: int
    # Days it could have been: tracked and checked in. None when there is
    # nothing to count against (free text, or a symptom that wasn't tracked).
    out_of: int | None
    # How bad it was at its worst on each of those days: {"mild": 12, ...}.
    severity: dict[str, int]


class RatingLine(BaseModel):
    name: str
    days_reported: int
    # How many days got each score, 1 to 5. Every score is listed, even at 0.
    days_by_score: dict[int, int]


class SleepLine(BaseModel):
    days_reported: int
    # The middle night: half were this long or shorter. A night actually
    # reported, never an average of two.
    middle: Decimal | None
    shortest: Decimal | None
    longest: Decimal | None


class BowelSection(BaseModel):
    entries: int
    # How many entries had each Bristol type, 1 to 7, plus those without one.
    entries_by_type: dict[int, int]
    type_not_said: int
    # Days the user said there was no bowel movement.
    no_movement_days: int


class ActivityLine(BaseModel):
    # The person's words, grouped as free-text symptoms are: trimmed and
    # lowercased, so "Evening walk" and "evening walk" are one, but "walk"
    # is another, since merging different words would be a guess.
    what: str
    # Days it was logged. There's nothing to count against: a day without
    # it says nothing, and there's no count of days with any activity.
    days: int
    # Its minutes, only from the times they were said, as the fewest and
    # most for one time. Never a total, which would read as a score.
    days_minutes_said: int
    shortest_minutes: int | None
    longest_minutes: int | None


class RedFlagLine(BaseModel):
    log_date: date
    kind: str  # the rule's key, e.g. "blood_in_stool"
    name: str  # what the page shows, e.g. "blood in stool"


class QuestionLine(BaseModel):
    id: uuid.UUID
    text: str


class PeriodSection(BaseModel):
    # Periods that started in the range, oldest first, counted as the Periods
    # page counts them.
    periods: list[PeriodOut]
    # The fewest and most days from one recorded start to the next, among
    # those periods: real gaps, never an average. Empty with none to count.
    shortest_gap: int | None
    longest_gap: int | None


def symptoms(session: Session, user_id: uuid.UUID, days: list[Day]) -> list[SymptomLine]:
    """Every symptom logged or tracked on these days, most days first."""
    worst = worst_severity(session, user_id, days)
    lines = []

    tracked = sorted({key for day in days for key in day.tracked})
    for key in tracked:
        present = [d.log_date for d in days if d.had_symptom(key)]
        out_of = sum(d.had_symptom(key) is not None for d in days)
        lines.append(_line(SYMPTOM_LABELS.get(key, key), present, out_of, worst, key))

    # Never tracked in this range (or free text), so there's nothing to count
    # against: only the days it was logged. A tracked symptom logged outside
    # its tracking is left out, as in insights.
    untracked: dict[str, list[date]] = defaultdict(list)
    for (name, log_date) in worst:
        if name not in tracked:
            untracked[name].append(log_date)
    for name, logged in untracked.items():
        label = name.removeprefix(FREE_TEXT) if name.startswith(FREE_TEXT) else SYMPTOM_LABELS.get(name, name)
        lines.append(_line(label, sorted(logged), None, worst, name))

    return sorted(lines, key=lambda line: (-line.days, line.label))


def ratings(session: Session, user_id: uuid.UUID, days: list[Day]) -> tuple[list[RatingLine], SleepLine]:
    """Energy, mood and stress as days per score, and sleep as its spread."""
    logs = _check_in_logs(session, user_id, days)
    lines = []
    for name in RATINGS:
        scores = Counter(getattr(log, name) for log in logs if getattr(log, name) is not None)
        lines.append(RatingLine(
            name=name,
            days_reported=sum(scores.values()),
            days_by_score={score: scores[score] for score in range(1, 6)},
        ))
    nights = sorted(log.sleep_hours for log in logs if log.sleep_hours is not None)
    sleep = SleepLine(
        days_reported=len(nights),
        middle=statistics.median_low(nights) if nights else None,
        shortest=nights[0] if nights else None,
        longest=nights[-1] if nights else None,
    )
    return lines, sleep


def bowel(session: Session, user_id: uuid.UUID, days: list[Day]) -> BowelSection:
    """Bowel entries by Bristol type, and the days with none reported."""
    dates = [d.log_date for d in days]
    types = Counter(session.scalars(
        select(BowelEntry.stool_type).where(
            BowelEntry.user_id == user_id, BowelEntry.log_date.in_(dates)
        )
    ))
    logs = _check_in_logs(session, user_id, days)
    return BowelSection(
        entries=sum(types.values()),
        entries_by_type={stool_type: types[stool_type] for stool_type in range(1, 8)},
        type_not_said=types[None],
        no_movement_days=sum(log.no_bowel_movement for log in logs),
    )


def activities(session: Session, user_id: uuid.UUID, days: list[Day]) -> list[ActivityLine]:
    """Every activity logged on these days, most days first."""
    dates = [d.log_date for d in days]
    logged: dict[str, set[date]] = defaultdict(set)
    minutes: dict[str, dict[date, list[int]]] = defaultdict(lambda: defaultdict(list))
    for what, log_date, duration in session.execute(
        select(Workout.type, Workout.log_date, Workout.duration_min).where(
            Workout.user_id == user_id, Workout.log_date.in_(dates)
        )
    ):
        name = what.strip().lower()
        logged[name].add(log_date)
        if duration is not None:
            minutes[name][log_date].append(duration)
    lines = []
    for name, logged_on in logged.items():
        said = [m for day_minutes in minutes[name].values() for m in day_minutes]
        lines.append(ActivityLine(
            what=name,
            days=len(logged_on),
            days_minutes_said=len(minutes[name]),
            shortest_minutes=min(said, default=None),
            longest_minutes=max(said, default=None),
        ))
    return sorted(lines, key=lambda line: (-line.days, line.what))


def red_flags(session: Session, user_id: uuid.UUID, start: date, end: date) -> list[RedFlagLine]:
    """Every red-flagged message about a day in the range, oldest first: its
    day and kind only. The message text stays out, to keep the page short and
    hold no surprises. Not limited to check-in days, since a red-flagged
    message never becomes one."""
    rows = session.execute(
        select(Message.log_date, Message.red_flag)
        .where(
            Message.user_id == user_id,
            Message.red_flag.is_not(None),
            Message.log_date.between(start, end),
        )
        .order_by(Message.log_date, Message.created_at)
    )
    return [
        RedFlagLine(log_date=log_date, kind=kind, name=RED_FLAG_NAMES.get(kind, kind))
        for log_date, kind in rows
    ]


def open_questions(session: Session, user_id: uuid.UUID) -> list[QuestionLine]:
    """Questions for the doctor not yet marked as asked, oldest first. Not
    limited to the range: an open question is open whenever it was written."""
    rows = session.scalars(
        select(DoctorQuestion)
        .where(DoctorQuestion.user_id == user_id, DoctorQuestion.done_at.is_(None))
        .order_by(DoctorQuestion.created_at, DoctorQuestion.id)
    )
    return [QuestionLine(id=row.id, text=row.text) for row in rows]


def periods(session: Session, user_id: uuid.UUID, start: date, end: date, today: date) -> PeriodSection:
    """The periods that started from start to end. All of them are read, not
    only those, so the first one's gap counts from the period before it even
    when that one started before the range."""
    shown = [p for p in recorded_periods(session, user_id, today) if start <= p.start_date <= end][::-1]
    gaps = [p.days_after_previous for p in shown if p.days_after_previous is not None]
    return PeriodSection(periods=shown, shortest_gap=min(gaps, default=None), longest_gap=max(gaps, default=None))


def _line(label: str, present: list[date], out_of: int | None, worst: dict, name: str) -> SymptomLine:
    severities = Counter(worst.get((name, day)) for day in present)
    return SymptomLine(
        label=label,
        days=len(present),
        out_of=out_of,
        severity={SEVERITY_NAMES[level]: severities[level] for level in SEVERITY_NAMES},
    )


def _check_in_logs(session: Session, user_id: uuid.UUID, days: list[Day]) -> list[DailyLog]:
    dates = [d.log_date for d in days]
    return list(session.scalars(
        select(DailyLog).where(DailyLog.user_id == user_id, DailyLog.log_date.in_(dates))
    ))
