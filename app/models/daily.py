"""Once per day: how the user's day went, one row per user per day."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, between, one_of


class CheckInSource(StrEnum):
    """How the user gave their check-in."""

    CHAT = "chat"
    DASHBOARD = "dashboard"


class DailyLog(Base):
    """One day for one user.

    A day only counts in insights if checked_in_at is set. A row without it
    holds data we got some other way (later, from a watch), and the user
    never told us about that day. That is missing, not fine.
    """

    __tablename__ = "daily_logs"
    __table_args__ = (
        UniqueConstraint("user_id", "log_date"),
        between("energy", 1, 5),
        between("mood", 1, 5),
        between("stress", 1, 5),
        between("sleep_hours", 0, 24),
        one_of("source", CheckInSource),
        # A check-in always says how it was given, and only check-ins have a source.
        CheckConstraint(
            "(source IS NULL) = (checked_in_at IS NULL)",
            name="source_matches_checked_in",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE")
    )
    # The user's own local day. A 12:30am reply still belongs to the day we asked about.
    log_date: Mapped[date]
    # 1-5 scales. Empty means "not reported", which is not the same as low.
    energy: Mapped[int | None] = mapped_column(SmallInteger)
    mood: Mapped[int | None] = mapped_column(SmallInteger)
    stress: Mapped[int | None] = mapped_column(SmallInteger)
    # Numeric, not float, so 7.5 is stored as exactly 7.5.
    sleep_hours: Mapped[Decimal | None] = mapped_column(Numeric(3, 1))
    notes: Mapped[str | None] = mapped_column(Text)
    # True only when the user said there was no bowel movement that day. False
    # with no bowel entries means we don't know, which is not the same as none.
    # Code keeps it consistent: it can't be true on a day with bowel entries.
    no_bowel_movement: Mapped[bool] = mapped_column(server_default=false())
    source: Mapped[str | None]
    # When the user confirmed this day's check-in. Empty means no check-in.
    checked_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The message whose confirmation created this log, so every saved value can
    # be traced back to what the user said. Empty for dashboard entries. If the
    # message is ever removed, the log stays and just loses the link.
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL")
    )
