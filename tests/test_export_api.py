"""Downloading a copy of everything stored about a person, through the real
app, with made-up users in a rolled-back transaction."""

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.deps import get_session
from app.db import Base
from app.main import app
from app.models import User
from app.packs.sync import sync
from app.users.export import LEFT_OUT, persons_tables
from tests.everything import everything


@pytest.fixture
def client(session):
    sync(session)
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def people(client, session, lab_files):
    return everything(session, "asha@example.com"), everything(session, "made-up@example.com")


def _export(client, auth_headers, user) -> dict:
    response = client.get("/account/export", headers=auth_headers(user))
    assert response.status_code == 200
    return response.json()


def test_its_a_file_to_download_with_a_neutral_name_and_never_cached(client, auth_headers, people):
    response = client.get("/account/export", headers=auth_headers(people[0]))

    assert response.headers["content-type"] == "application/json"
    assert response.headers["content-disposition"] == 'attachment; filename="nudge-data.json"'
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_every_table_with_a_persons_data_is_in_it_but_the_sign_in_secrets(client, auth_headers, people):
    exported = _export(client, auth_headers, people[0])

    with_user_id = {t.name for t in Base.metadata.tables.values() if "user_id" in t.columns}
    assert set(exported["tables"]) == with_user_id - LEFT_OUT
    assert LEFT_OUT == {"sign_in_tokens", "auth_sessions", "delete_tokens"}
    assert [t.name for t in persons_tables()] == sorted(exported["tables"])
    # tests/everything.py gives a person a row in each, and two lab reports.
    counts = {name: len(rows) for name, rows in exported["tables"].items()}
    assert counts == {name: 1 for name in counts} | {"lab_reports": 2}


def test_rows_are_as_stored_without_the_user_id(client, auth_headers, people):
    exported = _export(client, auth_headers, people[0])
    tables = exported["tables"]

    [message] = tables["messages"]
    assert (message["body"], message["log_date"], message["direction"]) == ("Bloated after lunch", "2026-12-01", "inbound")
    [entry] = tables["symptom_entries"]
    # An id is kept, so the entry can be followed to its message.
    assert entry["message_id"] == message["id"]
    [result] = tables["lab_results"]
    # A number from a report stays text, so every printed digit is kept.
    assert (result["marker"], result["value_text"], result["value"]) == ("TSH", "4.10", "4.10")
    assert [visit["notes"] for visit in tables["doctor_visits"]] == ["Asked about TSH"]
    assert all("user_id" not in row for rows in tables.values() for row in rows)
    # Valid JSON throughout: dates and ids as text.
    assert json.loads(json.dumps(exported)) == exported


def test_the_account_itself_is_in_it(client, auth_headers, people):
    account = _export(client, auth_headers, people[0])["account"]

    assert (account["id"], account["email"], account["name"], account["timezone"]) == (
        str(people[0].id), "asha@example.com", "Asha", "Asia/Kolkata",
    )
    assert account["consent_at"] == "2026-12-02T00:00:00+00:00"
    assert _export(client, auth_headers, people[1])["account"]["email"] == "made-up@example.com"


def test_shared_symptoms_and_packs_are_named_only_where_its_rows_point_at_them(client, auth_headers, people):
    exported = _export(client, auth_headers, people[0])

    [symptom] = exported["symptoms"]
    assert (symptom["key"], symptom["name"]) == ("bloating", "Bloating")
    assert {row["symptom_id"] for row in exported["tables"]["symptom_entries"]} == {symptom["id"]}
    [pack] = exported["packs"]
    assert (pack["key"], pack["name"]) == ("pcos", "PCOS")
    assert exported["tables"]["user_packs"][0]["pack_id"] == pack["id"]


def test_nothing_of_anyone_elses_is_in_it(client, session, auth_headers, people):
    asha, other = people

    exported = json.dumps(_export(client, auth_headers, asha))

    assert str(other.id) not in exported
    assert "made-up@example.com" not in exported
    # Every row of theirs that has its own id. (user_packs has none: its key
    # is the person and a pack, and packs are shared by everyone.)
    for table in persons_tables():
        if "id" not in table.columns:
            continue
        for row_id in session.scalars(select(table.c.id).where(table.c.user_id == other.id)):
            assert str(row_id) not in exported, table.name


def test_the_same_data_always_exports_the_same_way(client, auth_headers, people):
    first = _export(client, auth_headers, people[0])
    second = _export(client, auth_headers, people[0])

    first.pop("exported_at"), second.pop("exported_at")
    assert first == second


def test_an_account_not_set_up_yet_can_export_what_little_it_has(client, session, auth_headers):
    new = User(channel="in_app", timezone="Asia/Kolkata", email="new@example.com")
    session.add(new)
    session.flush()

    exported = _export(client, auth_headers, new)

    assert exported["account"]["email"] == "new@example.com"
    assert all(rows == [] for rows in exported["tables"].values())
    assert (exported["symptoms"], exported["packs"]) == ([], [])


def test_signed_out_is_refused(client):
    assert client.get("/account/export").status_code == 401
