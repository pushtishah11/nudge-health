"""Deleting an account, through the real app, with made-up users in a
rolled-back transaction. Two people each have a row in every table that
holds a person's data; deleting one account must leave nothing of theirs
and everything of the other's."""

import uuid
from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.api.account import CONFIRM
from app.api.deps import get_session
from app.auth import SESSION_COOKIE, create_sign_in_token, start_session
from app.db import Base
from app.labs import files
from app.main import app
from app.models import (
    BowelEntry,
    DailyLog,
    DoctorQuestion,
    DoctorVisit,
    Insight,
    LabReport,
    LabResult,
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
from app.packs.sync import sync
from app.tracking import start_tracking
from app.users.accounts import find_user_by_email

DEC_1 = date(2026, 12, 1)
NOW = datetime(2026, 12, 2, tzinfo=UTC)
# Every table with a user_id, each holding a person's own data.
PERSONS_TABLES = sorted(table.name for table in Base.metadata.sorted_tables if "user_id" in table.columns)


@pytest.fixture
def client(session):
    sync(session)
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def people(client, session, lab_files):
    return _everything(session, "asha@example.com"), _everything(session, "made-up@example.com")


def test_every_table_with_a_persons_data_is_filled_in_here(session, people):
    # A new table with a user_id must be given a row in _everything, so the
    # test below proves it's deleted with the account too.
    for person in people:
        assert {name for name in PERSONS_TABLES if _rows(session, name, person) == 0} == set()


def test_deleting_an_account_leaves_nothing_of_it_and_all_of_someone_elses(client, session, auth_headers, people, lab_files):
    asha, other = people
    headers = auth_headers(asha)
    before = {name: _rows(session, name, other) for name in PERSONS_TABLES}
    their_pdf = session.scalar(select(LabReport.file_path).where(LabReport.user_id == other.id))

    response = client.request("DELETE", "/account", json={"confirm": CONFIRM}, headers=headers)

    assert response.status_code == 204
    # Committed, not only done in the session.
    session.rollback()
    assert session.get(User, asha.id) is None
    assert {name: _rows(session, name, asha) for name in PERSONS_TABLES} == dict.fromkeys(PERSONS_TABLES, 0)
    assert {name: _rows(session, name, other) for name in PERSONS_TABLES} == before
    # Only their PDF is left in the folder.
    assert [path.name for path in lab_files.iterdir()] == [their_pdf]
    # The email is free to sign up with again.
    assert find_user_by_email(session, "asha@example.com") is None


def test_the_browser_is_signed_out_and_its_session_no_longer_works(client, auth_headers, people):
    headers = auth_headers(people[0])

    response = client.request("DELETE", "/account", json={"confirm": CONFIRM}, headers=headers)

    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{SESSION_COOKIE}=") and "Max-Age=0" in cookie and "HttpOnly" in cookie
    assert client.get("/auth/me", headers=headers).status_code == 401


def test_an_account_not_set_up_yet_can_be_deleted(client, session, auth_headers):
    new = User(channel="in_app", timezone="Asia/Kolkata", email="new@example.com")
    session.add(new)
    session.flush()

    response = client.request("DELETE", "/account", json={"confirm": CONFIRM}, headers=auth_headers(new))

    assert response.status_code == 204
    assert session.get(User, new.id) is None


def test_a_pdf_that_cant_be_removed_doesnt_stop_the_delete(client, session, auth_headers, people, monkeypatch):
    asha = people[0]

    def fails(name):
        raise OSError("made-up failure")

    monkeypatch.setattr(files, "remove", fails)
    response = client.request("DELETE", "/account", json={"confirm": CONFIRM}, headers=auth_headers(asha))

    assert response.status_code == 204
    session.rollback()
    assert session.get(User, asha.id) is None


@pytest.mark.parametrize(
    "body",
    [None, {}, {"confirm": "yes"}, {"confirm": "Delete my account"}, {"confirm": CONFIRM, "also": 1}],
    ids=["no body", "no words", "other words", "other case", "extra field"],
)
def test_without_the_exact_words_nothing_is_deleted(client, session, auth_headers, people, lab_files, body):
    asha = people[0]
    headers = auth_headers(asha)
    before = {name: _rows(session, name, asha) for name in PERSONS_TABLES}
    pdfs = sorted(path.name for path in lab_files.iterdir())

    response = client.request("DELETE", "/account", json=body, headers=headers)

    assert response.status_code == 422
    assert {name: _rows(session, name, asha) for name in PERSONS_TABLES} == before
    assert sorted(path.name for path in lab_files.iterdir()) == pdfs


def test_signed_out_is_refused(client, session, people):
    assert client.request("DELETE", "/account", json={"confirm": CONFIRM}).status_code == 401
    assert session.get(User, people[0].id) is not None


def _rows(session, table_name: str, user: User) -> int:
    table = Base.metadata.tables[table_name]
    return session.scalar(select(func.count()).select_from(table).where(table.c.user_id == user.id))


def _everything(session, email: str) -> User:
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
    confirmed = LabReport(user_id=user.id, status=LabReportStatus.CONFIRMED, collected_on=DEC_1)
    session.add(confirmed)
    session.flush()
    session.add(LabResult(user_id=user.id, report_id=confirmed.id, marker="TSH", value_text="4.1", line=0))
    create_sign_in_token(session, user, NOW)
    start_session(session, user, NOW)
    session.flush()
    return user
