"""Chat and output: the messages we exchange with users, and what we show
back to them (insights, questions for their doctor, doctor visits)."""

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, one_of
from app.models.people import Channel


class Direction(StrEnum):
    INBOUND = "inbound"  # from the user
    OUTBOUND = "outbound"  # from us


class DraftStatus(StrEnum):
    """What happened to the draft made from a message."""

    PENDING = "pending"  # waiting for the user to confirm
    CONFIRMED = "confirmed"  # the user said yes; entries are saved
    DISCARDED = "discarded"  # the user said no, or it was replaced


class RedFlagBy(StrEnum):
    """What raised a red flag. The fixed rules always run first; the LLM can
    only add a flag as a backup, never remove one."""

    RULES = "rules"
    LLM = "llm"


class Message(Base):
    """Every message in or out, saved before anything else happens to it.

    A reply becomes a draft in `parsed`, and entries are only written to the
    real tables once the user confirms it.
    """

    __tablename__ = "messages"
    __table_args__ = (
        Index("ix_messages_user_id_created_at", "user_id", "created_at"),
        one_of("direction", Direction),
        one_of("channel", Channel),
        one_of("status", DraftStatus),
        one_of("red_flag_by", RedFlagBy),
        # A draft always has a status, and a status always belongs to a draft.
        CheckConstraint("(status IS NULL) = (parsed IS NULL)", name="draft_has_status"),
        CheckConstraint(
            "(red_flag IS NULL) = (red_flag_by IS NULL)", name="red_flag_has_source"
        ),
        # A red-flagged message is never a normal log, so it can't hold a draft.
        CheckConstraint("red_flag IS NULL OR parsed IS NULL", name="red_flag_no_draft"),
        # Only replies from the user get drafts or red flags.
        CheckConstraint(
            "direction = 'inbound' OR (parsed IS NULL AND red_flag IS NULL)",
            name="only_inbound_parsed",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE")
    )
    direction: Mapped[str]
    channel: Mapped[str]
    # Health data: stored, but never written to logs.
    body: Mapped[str] = mapped_column(Text)
    # The day this message is about. A nudge stores the day it asks about; a
    # reply takes the day of the nudge it answers, so a 12:30am reply still
    # counts for the day before. Entries use it as a default, and keep their
    # own log_date if the user says "that was Tuesday".
    log_date: Mapped[date]
    # The draft the LLM made from this reply. Empty if there's no draft.
    # none_as_null: Python's None must be an empty column, not the JSON value
    # null, or the draft_has_status check would see a draft that isn't there.
    parsed: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    status: Mapped[str | None]
    # Whether the user changed the draft before confirming it.
    edited: Mapped[bool] = mapped_column(server_default=false())
    # Which red-flag rule fired, e.g. "blood_in_stool". Empty if none.
    red_flag: Mapped[str | None]
    red_flag_by: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Insight(Base):
    """A possible pattern, worked out with plain counts (no LLM).

    Insights are recomputed regularly. Each one is identified by its type and
    subject, so recomputing updates the same row, and a dismissed insight
    stays dismissed. There is no confidence score: the counts are the measure.
    """

    __tablename__ = "insights"
    __table_args__ = (UniqueConstraint("user_id", "type", "subject"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE")
    )
    # Which insight made this, e.g. "symptom_with_meal_tag".
    type: Mapped[str]
    # What it is about, e.g. "bloating+dairy".
    subject: Mapped[str]
    # The sentence shown, e.g. "Bloating on 8 of 11 days with dairy."
    text: Mapped[str] = mapped_column(Text)
    # e.g. {"days_with": 8, "days_checked_in": 11}
    counts: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # When the counts were last recomputed.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DoctorQuestion(Base):
    """A question the user wants to ask their doctor."""

    __tablename__ = "doctor_questions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    text: Mapped[str] = mapped_column(Text)
    # The insight that suggested it. Empty if the user wrote it themselves.
    # If the insight is deleted, the question stays.
    insight_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("insights.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # When the user marked it as asked. Empty means still open.
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DoctorVisit(Base):
    __tablename__ = "doctor_visits"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    visit_date: Mapped[date]
    notes: Mapped[str | None] = mapped_column(Text)
