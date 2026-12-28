"""People and setup: who the users are, which packs exist, which packs each
user has, the catalog of symptoms, and which symptoms each user tracks."""

import uuid
from datetime import date, datetime, time
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Time, false, func, text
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
    __table_args__ = (
        one_of("channel", Channel),
        # Stored lowercase and trimmed, so "Pushti@X.com " and "pushti@x.com"
        # can't become two accounts.
        CheckConstraint("email = lower(trim(email))", name="email_normalised"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Nullable: we may learn someone's phone number before their name.
    name: Mapped[str | None]
    # Stored in international form, e.g. +919812345678. Nullable because
    # in-app users may never give one.
    phone: Mapped[str | None] = mapped_column(unique=True)
    # How the user signs in to the dashboard. Nullable: someone who only uses
    # chat may never give one.
    email: Mapped[str | None] = mapped_column(unique=True)
    channel: Mapped[str]
    # An IANA name such as "Asia/Kolkata". This decides where the user's
    # day starts and ends, which is what the late-reply rule depends on.
    timezone: Mapped[str]
    # Local time in the user's own timezone, so "9pm" means 9pm wherever they are.
    checkin_time: Mapped[time] = mapped_column(Time, server_default=text("'21:00'"))
    # Whether Nudge asks how the day was at checkin_time. Off until the person
    # turns it on: setup asks, and it's never switched on for them.
    nudge_on: Mapped[bool] = mapped_column(server_default=false())
    # The last day the nudge asked about, so it's never sent twice for one day
    # (app/nudge.py). Empty until the first.
    nudged_on: Mapped[date | None]
    # Empty until the user agrees. We never message anyone without it.
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    @property
    def set_up(self) -> bool:
        """Finished setting up, which is when consent is given."""
        return self.consent_at is not None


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


class UserSymptom(Base):
    """One stretch of time during which a user tracked a symptom.

    Tracking is what gives silence a meaning: on a day a symptom is tracked,
    a check-in that doesn't mention it counts as "not present". On other days
    its absence tells us nothing, so insights leave those days out.

    A symptom is tracked on day d if started_on <= d < stopped_on (or from
    started_on onwards while stopped_on is empty). Stopping and starting again
    adds a new row, so the history is kept.
    """

    __tablename__ = "user_symptoms"
    __table_args__ = (
        CheckConstraint("stopped_on >= started_on", name="stopped_after_started"),
        # At most one open stretch per user and symptom: a symptom can't be
        # tracked twice at the same time.
        Index(
            "uq_user_symptoms_one_open",
            "user_id",
            "symptom_id",
            unique=True,
            postgresql_where=text("stopped_on IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # A symptom someone tracks (or tracked) can't be deleted from the catalog.
    symptom_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("symptoms.id", ondelete="RESTRICT")
    )
    # The user's own local day tracking started.
    started_on: Mapped[date]
    # The first day it was no longer tracked. Empty means still tracking.
    stopped_on: Mapped[date | None]
