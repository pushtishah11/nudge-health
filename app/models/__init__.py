"""Every model file is imported here, so importing app.models registers
all tables on Base.metadata. Alembic relies on this to see every table."""

from app.models.auth import AuthSession, DeleteToken, LinkRequest, SignInToken
from app.models.chat import DoctorQuestion, DoctorVisit, Insight, Message
from app.models.daily import DailyLog
from app.models.lasting import LabReport, LabResult, LabUpload, Medication, Period
from app.models.moments import BowelEntry, Meal, MedDose, SymptomEntry, Workout
from app.models.people import Pack, Symptom, User, UserPack, UserSymptom

__all__ = [
    "AuthSession",
    "BowelEntry",
    "DailyLog",
    "DeleteToken",
    "DoctorQuestion",
    "DoctorVisit",
    "Insight",
    "LabReport",
    "LabResult",
    "LabUpload",
    "LinkRequest",
    "Meal",
    "MedDose",
    "Medication",
    "Message",
    "Pack",
    "Period",
    "SignInToken",
    "Symptom",
    "SymptomEntry",
    "User",
    "UserPack",
    "UserSymptom",
    "Workout",
]
