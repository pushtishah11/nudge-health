"""Lasts a while: things with a start and (maybe) an end, plus lab reports
and their results."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, one_of
from app.models.moments import EntrySource


class Medication(Base):
    """A medicine the user takes or took. Stopping one sets stopped_on;
    deleting is only for one entered by mistake."""

    __tablename__ = "medications"
    # A CHECK passes when either date is empty, so this only bites when both are known.
    __table_args__ = (
        CheckConstraint("stopped_on >= started_on", name="stopped_after_started"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(Text)
    # As the user wrote it, e.g. "50 mcg". Never parsed or checked.
    dose: Mapped[str | None] = mapped_column(Text)
    # Optional: people often don't remember when they started.
    started_on: Mapped[date | None]
    # Empty means still taking it.
    stopped_on: Mapped[date | None]


class Period(Base):
    """A recorded period. Only a record: nothing here predicts a cycle."""

    __tablename__ = "periods"
    __table_args__ = (
        CheckConstraint("end_date >= start_date", name="ended_after_started"),
        one_of("source", EntrySource),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    start_date: Mapped[date]
    # Empty means it's still going.
    end_date: Mapped[date | None]
    source: Mapped[str]
    # The message it came from ("period started today"). Empty for dashboard entries.
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL")
    )


class LabReportStatus(StrEnum):
    UPLOADED = "uploaded"  # PDF saved, not read yet
    EXTRACTED = "extracted"  # draft ready for the user to review
    CONFIRMED = "confirmed"  # user checked it; results are saved
    FAILED = "failed"  # we couldn't read it


class LabReport(Base):
    """One lab report: an uploaded PDF, or results typed in by hand.

    Extracted values stay in `parsed` (a draft) until the user confirms them.
    Only then are lab_results rows written, so unchecked numbers never reach
    the dashboard.
    """

    __tablename__ = "lab_reports"
    __table_args__ = (
        one_of("status", LabReportStatus),
        # A saved report needs its date, or its results can't go on a timeline.
        CheckConstraint(
            "status <> 'confirmed' OR collected_on IS NOT NULL",
            name="confirmed_has_date",
        ),
        # A draft exists only while it waits to be checked: confirming clears
        # it, and a report that couldn't be read has none.
        CheckConstraint(
            "(status = 'extracted') = (parsed IS NOT NULL)",
            name="draft_only_when_extracted",
        ),
        # Only a typed-in report has no PDF, and typing one in confirms it.
        CheckConstraint(
            "status = 'confirmed' OR file_path IS NOT NULL",
            name="unconfirmed_has_file",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # One date for the whole report. Empty until the user confirms it.
    collected_on: Mapped[date | None]
    lab_name: Mapped[str | None] = mapped_column(Text)
    # Where the PDF is stored, named by id so the path holds no personal
    # details. Empty for results typed in by hand.
    file_path: Mapped[str | None] = mapped_column(Text)
    # The name the file was uploaded with, only for showing it back to the user.
    original_filename: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str]
    # The extracted draft (app/labs/prompt.py's LabDraft), until it's confirmed.
    # none_as_null: Python's None must be an empty column, not the JSON value
    # null, or the CHECK above would see a draft.
    parsed: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class LabUpload(Base):
    """One PDF uploaded to be read: who and when, nothing from the PDF.

    The daily upload limit counts these, not reports, since a report can be
    deleted and its upload was still a paid AI call. Nothing links it to the
    report, so deleting the report leaves it. It goes only with the account.
    """

    __tablename__ = "lab_uploads"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class LabResult(Base):
    """One confirmed value from a report. There's no stored below/within/above:
    that is worked out from the value and the report's own range, in app/labs."""

    __tablename__ = "lab_results"
    __table_args__ = (
        # A marker's trend over time: "this user's TSH".
        Index("ix_lab_results_user_id_marker_key", "user_id", "marker_key"),
        CheckConstraint("ref_low <= ref_high", name="range_in_order"),
        UniqueConstraint("report_id", "line"),
        CheckConstraint("line >= 0", name="line_not_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE")
    )
    report_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("lab_reports.id", ondelete="CASCADE"), index=True
    )
    # The test name exactly as the report prints it, e.g. "TSH (Ultrasensitive)".
    marker: Mapped[str] = mapped_column(Text)
    # Our own stable name from a pack's marker list, e.g. "tsh", so the same
    # test from different labs lines up. Empty if we don't recognise it yet.
    marker_key: Mapped[str | None] = mapped_column(Text)
    # Exactly as printed: "4.31", "<0.01", "Negative".
    value_text: Mapped[str] = mapped_column(Text)
    # Only when the printed value is a plain number. No fixed precision,
    # so it keeps every digit the report printed.
    value: Mapped[Decimal | None] = mapped_column(Numeric)
    unit: Mapped[str | None] = mapped_column(Text)
    # The range printed on this report. Either side can be missing ("< 5.0").
    ref_low: Mapped[Decimal | None] = mapped_column(Numeric)
    ref_high: Mapped[Decimal | None] = mapped_column(Numeric)
    # Its place on the report, counting from 0. Results come back in the
    # report's own order, so tests printed together (a thyroid panel) stay together.
    line: Mapped[int]
