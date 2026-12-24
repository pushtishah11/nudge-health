"""Database basics shared by every model."""

from enum import StrEnum

from sqlalchemy import CheckConstraint, MetaData
from sqlalchemy.orm import DeclarativeBase

# Give every index and constraint a predictable name. Without this, Postgres
# makes up names, and later migrations that drop or change them get messy.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    # All columns, so a unique pair is uq_daily_logs_user_id_log_date, not just _user_id.
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Every table inherits from this, which is how Alembic finds them all."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def one_of(column: str, choices: type[StrEnum]) -> CheckConstraint:
    """A CHECK constraint that only allows the values of a Python enum.

    We use plain text columns with a CHECK instead of Postgres ENUM types,
    because adding a value to a Postgres ENUM later is awkward to migrate.
    The constraint is named after the column, e.g. ck_users_channel.
    """
    allowed = ", ".join(f"'{choice.value}'" for choice in choices)
    return CheckConstraint(f"{column} IN ({allowed})", name=column)


def between(column: str, low: int, high: int) -> CheckConstraint:
    """A CHECK constraint that keeps a number inside a scale, e.g. mood 1-5.

    An empty (NULL) value still passes, so "not reported" stays allowed.
    The constraint is named after the column, e.g. ck_daily_logs_mood.
    """
    return CheckConstraint(f"{column} BETWEEN {low} AND {high}", name=column)
