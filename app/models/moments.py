"""At a moment: things that happen at some point in a day (a symptom, a meal,
a bowel movement, a workout, a dose of medicine).

People rarely say exactly when something happened, so each entry stores
only what the user actually told us:

- log_date     always: the user's own local day it belongs to
- part_of_day  if they said roughly when, e.g. "after lunch" -> afternoon
- occurred_at  only if they gave a real clock time

How precise an entry is can be read off those columns, so we never invent
a clock time, and there is no separate precision label to fall out of step.
"""

import uuid
from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, between, one_of


class PartOfDay(StrEnum):
    MORNING = "morning"
    AFTERNOON = "afternoon"
    EVENING = "evening"
    NIGHT = "night"


class EntrySource(StrEnum):
    """Where an entry came from."""

    CHAT = "chat"
    DASHBOARD = "dashboard"


class MomentEntry:
    """The columns every moment table shares. Each table inherits these."""

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE")
    )
    log_date: Mapped[date]
    part_of_day: Mapped[str | None]
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source: Mapped[str]
    # The message this entry came from. Empty for dashboard entries.
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL")
    )


def moment_table_args(table: str, *extra: CheckConstraint) -> tuple:
    """Constraints and the index every moment table needs, plus its own checks.

    Each table needs its own copies (a constraint belongs to one table),
    which is why this is a function and not a shared tuple.
    """
    return (
        # Insights always ask for "this user, these days".
        Index(f"ix_{table}_user_id_log_date", "user_id", "log_date"),
        one_of("part_of_day", PartOfDay),
        one_of("source", EntrySource),
        # An exact time already says the part of the day, so store one or the other.
        CheckConstraint(
            "part_of_day IS NULL OR occurred_at IS NULL", name="one_kind_of_time"
        ),
        *extra,
    )


class SymptomEntry(MomentEntry, Base):
    __tablename__ = "symptom_entries"
    __table_args__ = moment_table_args(
        "symptom_entries",
        between("severity", 1, 3),
        # Either a symptom from the catalog or free text, never both or neither.
        CheckConstraint(
            "(symptom_id IS NULL) <> (other_text IS NULL)",
            name="symptom_or_other_text",
        ),
    )

    # A catalog symptom that people have logged can't be deleted.
    symptom_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("symptoms.id", ondelete="RESTRICT")
    )
    other_text: Mapped[str | None] = mapped_column(Text)
    # 1 mild, 2 moderate, 3 severe. Empty if the user didn't say.
    severity: Mapped[int | None] = mapped_column(SmallInteger)


class Meal(MomentEntry, Base):
    __tablename__ = "meals"
    __table_args__ = moment_table_args("meals")

    # In the user's own words, e.g. "rajma chawal".
    description: Mapped[str] = mapped_column(Text)
    # e.g. {dairy, spicy}. The allowed tags are MealTag in app/packs/gut.py,
    # checked in code before saving.
    tags: Mapped[list[str]] = mapped_column(
        ARRAY(Text), server_default=text("'{}'")
    )


class BowelEntry(MomentEntry, Base):
    __tablename__ = "bowel_entries"
    __table_args__ = moment_table_args("bowel_entries", between("stool_type", 1, 7))

    # Bristol stool scale, 1-7. Empty if the user didn't say.
    stool_type: Mapped[int | None] = mapped_column(SmallInteger)


class Workout(MomentEntry, Base):
    """occurred_at, if known, is when the workout started."""

    __tablename__ = "workouts"
    __table_args__ = moment_table_args(
        "workouts",
        between("intensity", 1, 5),
        CheckConstraint("duration_min > 0", name="duration_min"),
    )

    # Free text for now, e.g. "walk", "yoga".
    type: Mapped[str]
    duration_min: Mapped[int | None] = mapped_column(SmallInteger)
    intensity: Mapped[int | None] = mapped_column(SmallInteger)


class MedDose(MomentEntry, Base):
    __tablename__ = "med_doses"
    __table_args__ = moment_table_args("med_doses")

    # Deleting a medication (only done for one entered by mistake) deletes its doses.
    medication_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("medications.id", ondelete="CASCADE")
    )
    # False records a missed dose, which is not the same as "not mentioned".
    taken: Mapped[bool]
