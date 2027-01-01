"""A made-up person with one row in every table that holds a person's data,
and a lab PDF, for tests about the whole account (deleting it, exporting it).

Every table with a user_id must get a row here: tests/test_account_api.py
fails if one doesn't, so a new table is never left out of those tests.
"""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import select

from app.auth import create_sign_in_token, start_session
from app.labs import files
from app.models import (
    BowelEntry,
    DailyLog,
    DoctorQuestion,
    DoctorVisit,
    Insight,
    LabReport,
    LabResult,
    LabUpload,
    Meal,
    MedDose,
    Medication,
    Message,
    Pack,
    Period,
    Symptom,
    SymptomEntry,
    User,
    UserPack,
    Workout,
)
from app.models.lasting import LabReportStatus
from app.tracking import start_tracking
from app.users.delete_links import create_delete_token

DEC_1 = date(2026, 12, 1)
NOW = datetime(2026, 12, 2, tzinfo=UTC)


def everything(session, email: str) -> User:
    """A person with one row in every table holding their data, and a PDF."""
    user = User(channel="in_app", name="Asha", timezone="Asia/Kolkata", email=email, consent_at=NOW)
    session.add(user)
    session.flush()
    bloating = session.scalar(select(Symptom.id).where(Symptom.key == "bloating"))
    pcos = session.scalar(select(Pack.id).where(Pack.key == "pcos"))
    session.add(UserPack(user_id=user.id, pack_id=pcos, status="suspected"))
    start_tracking(session, user.id, ["bloating"], on=DEC_1)
    message = Message(user_id=user.id, direction="inbound", channel="in_app", body="Bloated after lunch", log_date=DEC_1)
    session.add(message)
    session.flush()
    session.add_all([
        DailyLog(user_id=user.id, log_date=DEC_1, checked_in_at=NOW, source="chat", message_id=message.id),
        SymptomEntry(user_id=user.id, log_date=DEC_1, symptom_id=bloating, source="chat", message_id=message.id),
        Meal(user_id=user.id, log_date=DEC_1, description="rajma chawal", source="chat"),
        BowelEntry(user_id=user.id, log_date=DEC_1, stool_type=4, source="chat"),
        Workout(user_id=user.id, log_date=DEC_1, type="evening walk", source="chat"),
        Period(user_id=user.id, start_date=DEC_1, source="dashboard"),
        DoctorVisit(user_id=user.id, visit_date=DEC_1, notes="Asked about TSH"),
    ])
    medicine = Medication(user_id=user.id, name="Thyronorm", dose="50 mcg")
    insight = Insight(user_id=user.id, type="symptom_with_meal_tag", subject="bloating+legumes", text="A possible pattern, not proof.", counts={})
    session.add_all([medicine, insight])
    session.flush()
    session.add_all([
        MedDose(user_id=user.id, log_date=DEC_1, medication_id=medicine.id, taken=True, source="chat"),
        DoctorQuestion(user_id=user.id, text="Could they be related?", insight_id=insight.id),
    ])
    report_id = uuid.uuid4()
    session.add(LabReport(
        id=report_id, user_id=user.id, status=LabReportStatus.UPLOADED,
        file_path=files.save(report_id, b"%PDF-1.4 made up"),
    ))
    session.add(LabUpload(user_id=user.id))
    confirmed = LabReport(user_id=user.id, status=LabReportStatus.CONFIRMED, collected_on=DEC_1)
    session.add(confirmed)
    session.flush()
    session.add(LabResult(user_id=user.id, report_id=confirmed.id, marker="TSH", value_text="4.10", value=Decimal("4.10"), line=0))
    create_sign_in_token(session, user, NOW)
    start_session(session, user, NOW)
    create_delete_token(session, user, NOW)
    session.flush()
    return user
