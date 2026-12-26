"""A user's check-in days as plain facts, ready for insights to count.

Every insight starts here, so the rules about missing data are written once:

- Only days with a confirmed check-in exist. A day without one is missing,
  not fine, so it isn't returned at all.
- A symptom is only known on days it was tracked. On those days, not being
  logged means "not present". On other days its answer is None: unknown.
- A meal tag is only known on days with at least one meal logged. A check-in
  with no meals tells us nothing about dairy, so its answer is None too.

Insights count only True and False, and leave None days out.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DailyLog, Meal, Symptom, SymptomEntry
from app.tracking import tracked_between


@dataclass(frozen=True)
class Day:
    log_date: date
    # Catalog symptoms tracked that day, and those logged that day.
    tracked: frozenset[str]
    logged: frozenset[str]
    # Tags of the meals logged that day, and whether any meal was logged.
    meal_tags: frozenset[str]
    has_meals: bool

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

    Four queries for the whole range, each filtered by the user, then plain
    Python. Free-text symptoms are left out: they have no key to count by.
    """
    dates = session.scalars(
        select(DailyLog.log_date)
        .where(
            DailyLog.user_id == user_id,
            DailyLog.checked_in_at.is_not(None),
            DailyLog.log_date.between(start, end),
        )
        .order_by(DailyLog.log_date)
    ).all()
    if not dates:
        return []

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

    return [
        Day(
            log_date=day,
            tracked=frozenset(tracked[day]),
            logged=frozenset(logged[day]),
            meal_tags=frozenset(tags[day]),
            has_meals=day in meal_days,
        )
        for day in dates
    ]
