"""People and setup: who the users are, which packs exist, which packs each
user has, and the catalog of symptoms."""

import uuid
from datetime import datetime, time
from enum import StrEnum

from sqlalchemy import DateTime, ForeignKey, Time, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, one_of


class Channel(StrEnum):
    """Where a user's nightly check-in is sent."""

    IN_APP = "in_app"
    WHATSAPP = "whatsapp"
    IMESSAGE = "imessage"


class PackStatus(StrEnum):
    """Whether a condition has been diagnosed or the user only suspects it."""

    DIAGNOSED = "diagnosed"
    SUSPECTED = "suspected"


class User(Base):
    __tablename__ = "users"
    __table_args__ = (one_of("channel", Channel),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Nullable: we may learn someone's phone number before their name.
    name: Mapped[str | None]
    # Stored in international form, e.g. +919812345678. Nullable because
    # in-app users may never give one.
    phone: Mapped[str | None] = mapped_column(unique=True)
    channel: Mapped[str]
    # An IANA name such as "Asia/Kolkata". This decides where the user's
    # day starts and ends, which is what the late-reply rule depends on.
    timezone: Mapped[str]
    # Local time in the user's own timezone, so "9pm" means 9pm wherever they are.
    checkin_time: Mapped[time] = mapped_column(Time, server_default=text("'21:00'"))
    # Empty until the user agrees. We never message anyone without it.
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Pack(Base):
    """An optional condition pack, such as PCOS or thyroid. Shared by everyone.

    Gut is not a row here: it is core, and every user gets it.
    """

    __tablename__ = "packs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Stable name that code refers to, e.g. "pcos". Never shown to users.
    key: Mapped[str] = mapped_column(unique=True)
    # Display name, e.g. "PCOS".
    name: Mapped[str]


class UserPack(Base):
    """Which packs a user has added. A user can add each pack only once,
    because the two ids together are the primary key."""

    __tablename__ = "user_packs"
    __table_args__ = (one_of("status", PackStatus),)

    # Deleting a user deletes their packs too.
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    # A pack that users have added can't be deleted.
    pack_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("packs.id", ondelete="RESTRICT"), primary_key=True
    )
    status: Mapped[str]
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Symptom(Base):
    """The symptom catalog, shared by everyone. Anything not in the catalog
    is logged as free text instead."""

    __tablename__ = "symptoms"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Stable name that code refers to, e.g. "bloating".
    key: Mapped[str] = mapped_column(unique=True)
    # Display name, e.g. "Bloating".
    label: Mapped[str]
    # Empty means a core (gut) symptom that every user sees.
    pack_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("packs.id", ondelete="RESTRICT")
    )
