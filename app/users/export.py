"""A copy of everything stored about a person, for them to download.

Every table with a user_id holds a person's own data, and each is copied
row by row, every column as stored, except the three that hold link and
session secrets (LEFT_OUT). Reading the tables from the schema, not from a list
here, means a new table is in the copy without anyone remembering to add it.

Ids are kept, so a row can be followed to the one it points at (an entry to
its message, a result to its report). Symptoms and packs are shared by
everyone, so only those the person's rows point at are added, with their
names, to read those ids by. Lab PDFs are named but not included: each can
be downloaded from the Labs page. Nothing here writes.
"""

import uuid
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from sqlalchemy import Table, select
from sqlalchemy.orm import Session

from app.db import Base
from app.models import Pack, Symptom, User

# Hashes of sign-in links, sessions and delete links: not the person's data, and a copy of
# them would only be something to leak.
LEFT_OUT = frozenset({"sign_in_tokens", "auth_sessions", "delete_tokens"})


def persons_tables() -> list[Table]:
    """Every table holding a person's own rows, by name."""
    return sorted(
        (t for t in Base.metadata.tables.values() if "user_id" in t.columns and t.name not in LEFT_OUT),
        key=lambda t: t.name,
    )


def export_account(session: Session, user: User, now: datetime) -> dict[str, Any]:
    """`now` is in UTC, as the route gives it."""
    tables = {table.name: _rows(session, table, user.id) for table in persons_tables()}
    account = session.execute(select(User.__table__).where(User.id == user.id)).mappings().one()
    return {
        "exported_at": _plain(now),
        "about": (
            "Everything Nudge stores about you, table by table, as stored. Lab report PDFs aren't "
            "included: each can be downloaded from the Labs page."
        ),
        "account": {column: _plain(value) for column, value in account.items()},
        "tables": tables,
        "symptoms": _referenced(session, Symptom, tables, "symptom_id", "label"),
        "packs": _referenced(session, Pack, tables, "pack_id", "name"),
    }


def _rows(session: Session, table: Table, user_id: uuid.UUID) -> list[dict[str, Any]]:
    # By primary key, so the same data always exports the same way.
    query = select(table).where(table.c.user_id == user_id).order_by(*table.primary_key.columns)
    return [
        {column: _plain(value) for column, value in row.items() if column != "user_id"}
        for row in session.execute(query).mappings()
    ]


def _referenced(session: Session, model, tables: dict, column: str, name: str) -> list[dict[str, str]]:
    ids = {row[column] for rows in tables.values() for row in rows if row.get(column)}
    found = session.execute(
        select(model.id, model.key, getattr(model, name)).where(model.id.in_(ids)).order_by(model.key)
    )
    return [{"id": str(id_), "key": key, "name": label} for id_, key, label in found]


def _plain(value: Any) -> Any:
    """A value as JSON can hold it. A number from a lab report stays text,
    so every printed digit is kept."""
    if isinstance(value, uuid.UUID | Decimal):
        return str(value)
    if isinstance(value, datetime | date | time):
        return value.isoformat()
    return value
