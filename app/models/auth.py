"""Sign-in: one-time sign-in link tokens, the sessions they start, the
requests for links counted by network, and the links that delete an account.

The token tables store only a SHA-256 hash of each token, never the token itself.
The raw token exists only in the email link or the browser cookie, so a
copy of the database can't be used to sign in as anyone.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class SignInToken(Base):
    """The token inside an emailed sign-in link. Usable once, briefly."""

    __tablename__ = "sign_in_tokens"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(unique=True)
    # Also what the "links per hour" limit counts.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Set when the link is used. A used link never works again.
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuthSession(Base):
    """A signed-in browser. The cookie holds the token; this row holds its hash."""

    __tablename__ = "auth_sessions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # A fixed end: after this the user signs in again.
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Set on sign-out. A revoked session never works again.
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DeleteToken(Base):
    """The token inside an emailed link that deletes an account.

    A table of its own, not a kind of sign-in token, so a delete link can
    never sign anyone in and a sign-in link can never delete an account.
    It needs no "used" mark: using it deletes the account, and the row with it.
    """

    __tablename__ = "delete_tokens"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(unique=True)
    # Also what the "delete links per hour" limit counts.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LinkRequest(Base):
    """One request for a sign-in or sign-up link, counted by the network it
    came from, so one network can't ask for links without end.

    It has no user_id: it's counted whether or not the email has an account,
    so the limit can't tell anyone which emails do. The network is stored
    only scrambled with a secret key (app/sign_in_limit.py), and rows are
    deleted after an hour, once they no longer count.
    """

    __tablename__ = "link_requests"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    network_hash: Mapped[str] = mapped_column(index=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
