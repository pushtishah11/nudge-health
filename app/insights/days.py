"""A user's check-in days as plain facts, ready for insights to count.

Every insight starts here, so the rules about missing data are written once:

- Only days with a confirmed check-in exist. A day without one is missing,
  not fine, so it isn't returned at all.
- A symptom is only known on days it was tracked. On those days, not being
  logged means "not present". On other days its answer is None: unknown.
- A meal tag is only known on days with at least one meal logged. A check-in
  with no meals tells us nothing about dairy, so its answer is None too.
- The stress rating is only known on days it was given. A check-in without
  one is None, never low.
- Sleep is only known on days it was given: the hours slept the night
  before that day. A check-in without it is None, never short.
- Periods are recorded on their own page, so whether a day was inside one
  is True or False, never None: False only means none was recorded then.
  A period not recorded puts its days with the rest, which can hide a
  difference between period days and others, but never make one up.

Insights count only True and False, and leave None days out.

How bad a symptom was is counted here too (worst_severity), so the summary
and trends can't work out "worst that day" differently.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DailyLog, Meal, Symptom, SymptomEntry
from app.periods import period_days
from app.tracking import tracked_between

# Marks free text apart from catalog keys, so typing "bloating" doesn't merge
# into the catalog symptom.
FREE_TEXT = "text:"


@dataclass(frozen=True)
class Day:
    log_date: date
    # Catalog symptoms tracked that day, and those logged that day.
    tracked: frozenset[str]
    logged: frozenset[str]
    # Tags of the meals logged that day, and whether any meal was logged.
    meal_tags: frozenset[str]
    has_meals: bool
    # 1-5 as given that day, or None if it wasn't.
    stress: int | None = None
    # Hours slept the night before, as given, or None if they weren't.
    sleep_hours: Decimal | None = None
    # Inside a period the person recorded, one still going included.
    in_period: bool = False

    def had_symptom(self, key: str) -> bool | None:
        """Whether the symptom was present, or None if it wasn't tracked."""
        if key not in self.tracked:
            return None
        return key in self.logged

    def had_tag(self, tag: str) -> bool | None:
        """Whether a meal had this tag, or None if no meals were logged."""
        if not self.has_meals:
            return None
        return tag in self.meal_tags


def check_in_days(session: Session, user_id: uuid.UUID, start: date, end: date) -> list[Day]:
    """The user's checked-in days from start to end (both included), oldest first.

    Five queries for the whole range, each filtered by the user, then plain
    Python. Free-text symptoms are left out: they have no key to count by.
    """
    answers = {log_date: (stress, sleep) for log_date, stress, sleep in session.execute(
        select(DailyLog.log_date, DailyLog.stress, DailyLog.sleep_hours)
        .where(
            DailyLog.user_id == user_id,
            DailyLog.checked_in_at.is_not(None),
            DailyLog.log_date.between(start, end),
        )
        .order_by(DailyLog.log_date)
    )}
    if not answers:
        return []
    dates = list(answers)

    tracked = tracked_between(session, user_id, start, end)

    logged: dict[date, set[str]] = defaultdict(set)
    for log_date, key in session.execute(
        select(SymptomEntry.log_date, Symptom.key)
        .join(Symptom, Symptom.id == SymptomEntry.symptom_id)
        .where(SymptomEntry.user_id == user_id, SymptomEntry.log_date.between(start, end))
    ):
        logged[log_date].add(key)

    tags: dict[date, set[str]] = defaultdict(set)
    meal_days: set[date] = set()
    for log_date, meal_tags in session.execute(
        select(Meal.log_date, Meal.tags).where(
            Meal.user_id == user_id, Meal.log_date.between(start, end)
        )
    ):
        meal_days.add(log_date)
        tags[log_date].update(meal_tags)

    # A period still going is counted up to end: no day here is later.
    in_period = period_days(session, user_id, end)

    return [
        Day(
            log_date=day,
            tracked=frozenset(tracked[day]),
            logged=frozenset(logged[day]),
            meal_tags=frozenset(tags[day]),
            has_meals=day in meal_days,
            stress=answers[day][0],
            sleep_hours=answers[day][1],
            in_period=day in in_period,
        )
        for day in dates
    ]


def worst_severity(
    session: Session, user_id: uuid.UUID, days: list[Day]
) -> dict[tuple[str, date], int | None]:
    """For each symptom and checked-in day it was logged, its worst severity
    (None if none was given). Free text is grouped by its words, lowercased."""
    dates = [d.log_date for d in days]
    worst: dict[tuple[str, date], int | None] = {}
    rows = session.execute(
        select(SymptomEntry.log_date, Symptom.key, SymptomEntry.other_text, SymptomEntry.severity)
        .outerjoin(Symptom, Symptom.id == SymptomEntry.symptom_id)
        .where(SymptomEntry.user_id == user_id, SymptomEntry.log_date.in_(dates))
    )
    for log_date, key, other_text, severity in rows:
        name = key or FREE_TEXT + other_text.strip().lower()
        known = worst.get((name, log_date))
        worst[(name, log_date)] = max((s for s in (known, severity) if s is not None), default=None)
    return worst
