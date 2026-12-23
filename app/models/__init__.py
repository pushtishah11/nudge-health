"""Every model file is imported here, so importing app.models registers
all tables on Base.metadata. Alembic relies on this to see every table."""

from app.models.people import Pack, Symptom, User, UserPack

__all__ = ["Pack", "Symptom", "User", "UserPack"]
