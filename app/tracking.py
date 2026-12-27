"""Which symptoms each user tracks, and on which days.

A symptom is tracked on day d if started_on <= d < stopped_on (or from
started_on onwards while stopped_on is empty). This file is the one place
that rule is written down in code.

Days are the user's own local dates: callers work out "today" in the user's
timezone and pass it in. Nothing here commits; the caller decides.
"""

import uuid
from datetime import date, timedelta

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.models import Symptom, UserSymptom


def start_tracking(
    session: Session, user_id: uuid.UUID, symptom_keys: list[str], on: date
) -> None:
    """Start tracking these symptoms from `on`. Ones already tracked are left
    as they are, so this is safe to call with the whole list again."""
    symptom_ids = _symptom_ids(session, symptom_keys)
    already_open = set(
        session.scalars(
            select(UserSymptom.symptom_id).where(
                UserSymptom.user_id == user_id,
                UserSymptom.symptom_id.in_(symptom_ids),
                UserSymptom.stopped_on.is_(None),
            )
        )
    )
    for symptom_id in symptom_ids:
        if symptom_id not in already_open:
            session.add(
                UserSymptom(user_id=user_id, symptom_id=symptom_id, started_on=on)
            )


def stop_tracking(
    session: Session, user_id: uuid.UUID, symptom_keys: list[str], on: date
) -> None:
    """Stop tracking these symptoms. `on` is the first day they're no longer
    tracked. Symptoms that aren't being tracked are ignored."""
    symptom_ids = _symptom_ids(session, symptom_keys)
    session.execute(
        update(UserSymptom)
        .where(
            UserSymptom.user_id == user_id,
            UserSymptom.symptom_id.in_(symptom_ids),
            UserSymptom.stopped_on.is_(None),
        )
        .values(stopped_on=on)
    )


def change_tracking(
    session: Session, user_id: uuid.UUID, symptom_keys: set[str], today: date, *, checked_in_today: bool
) -> None:
    """Track exactly these symptoms from here on, keeping the history.

    One added starts today, or tomorrow if today already has a check-in:
    that check-in never asked about it, so it mustn't count it as not there.
    One taken off stops from tomorrow, so an answer already given today is
    kept. Changing either back before it takes effect undoes it, so no stretch
    is left that never covered a day.
    """
    tomorrow = today + timedelta(days=1)
    wanted = set(_symptom_ids(session, sorted(symptom_keys)))
    # The stretch of each symptom that hasn't ended by today: still open, or
    # stopping from tomorrow (later, after a change of timezone). There's at
    # most one, since a new one is only added when there's none.
    current = {
        row.symptom_id: row
        for row in session.scalars(
            select(UserSymptom).where(
                UserSymptom.user_id == user_id,
                or_(UserSymptom.stopped_on.is_(None), UserSymptom.stopped_on > today),
            )
        )
    }
    for symptom_id, row in current.items():
        if row.stopped_on is None and symptom_id not in wanted:
            if row.started_on > today:
                session.delete(row)
            else:
                row.stopped_on = tomorrow
        elif row.stopped_on is not None and symptom_id in wanted:
            row.stopped_on = None
    for symptom_id in wanted - current.keys():
        session.add(UserSymptom(
            user_id=user_id, symptom_id=symptom_id, started_on=tomorrow if checked_in_today else today
        ))


def tracked_on(session: Session, user_id: uuid.UUID, day: date) -> set[str]:
    """The keys of the symptoms this user was tracking on `day`."""
    keys = session.scalars(
        select(Symptom.key)
        .join(UserSymptom, UserSymptom.symptom_id == Symptom.id)
        .where(
            UserSymptom.user_id == user_id,
            UserSymptom.started_on <= day,
            or_(UserSymptom.stopped_on.is_(None), UserSymptom.stopped_on > day),
        )
    )
    return set(keys)


def tracked_between(
    session: Session, user_id: uuid.UUID, start: date, end: date
) -> dict[date, set[str]]:
    """For each day from start to end (both included), the keys of the
    symptoms tracked that day. The same rule as tracked_on, for many days at
    once, with one query instead of one per day."""
    stretches = session.execute(
        select(Symptom.key, UserSymptom.started_on, UserSymptom.stopped_on)
        .join(UserSymptom, UserSymptom.symptom_id == Symptom.id)
        .where(
            UserSymptom.user_id == user_id,
            UserSymptom.started_on <= end,
            or_(UserSymptom.stopped_on.is_(None), UserSymptom.stopped_on > start),
        )
    ).all()
    days = {start + timedelta(days=n): set() for n in range((end - start).days + 1)}
    for day, keys in days.items():
        for key, started_on, stopped_on in stretches:
            if started_on <= day and (stopped_on is None or day < stopped_on):
                keys.add(key)
    return days


def _symptom_ids(session: Session, symptom_keys: list[str]) -> list[uuid.UUID]:
    # Refuse unknown keys loudly: silently skipping one would mean a symptom
    # the user chose is quietly not tracked.
    found = dict(
        session.execute(
            select(Symptom.key, Symptom.id).where(Symptom.key.in_(symptom_keys))
        ).all()
    )
    unknown = sorted(set(symptom_keys) - found.keys())
    if unknown:
        raise ValueError(f"Unknown symptom keys: {unknown}")
    return [found[key] for key in symptom_keys]
