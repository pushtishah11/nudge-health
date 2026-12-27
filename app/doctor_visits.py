"""Doctor visits as a record of appointments: those had, and those booked.

A visit is a day and, if the person wants, notes exactly as typed. Nothing
reads or interprets the notes, and they're never printed on the doctor
summary: they're the person's own jottings, and the summary is handed to a
doctor. A booked visit is only a record: nothing reminds anyone of it.

Read with recorded_visits, which the doctor page and the summary's "since my
last visit" share, so they can't disagree about which visit was the last.
Every query filters by the user.
"""

import uuid
from datetime import date

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DoctorVisit


class VisitOut(BaseModel):
    id: uuid.UUID
    visit_date: date
    # As typed. Empty if none were written.
    notes: str | None


class RecordedVisits(BaseModel):
    # From today on, soonest first. A visit today is still to come, so the
    # summary made for it runs from the visit before.
    upcoming: list[VisitOut]
    # Before today, most recent first.
    past: list[VisitOut]


def recorded_visits(session: Session, user_id: uuid.UUID, today: date) -> RecordedVisits:
    rows = session.scalars(select(DoctorVisit).where(DoctorVisit.user_id == user_id))
    visits = sorted(
        (VisitOut.model_validate(row, from_attributes=True) for row in rows),
        key=lambda visit: (visit.visit_date, visit.id),
    )
    return RecordedVisits(
        upcoming=[visit for visit in visits if visit.visit_date >= today],
        past=[visit for visit in reversed(visits) if visit.visit_date < today],
    )
