"""Deleting an account, through the real app, with made-up users in a
rolled-back transaction. Two people each have a row in every table that
holds a person's data; deleting one account must leave nothing of theirs
and everything of the other's.

The console email backend prints links, so the tests read the delete link's
token from what was printed, as a developer would copy it from the terminal.
"""

import re
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.api.account import CONFIRM
from app.api.deps import get_session
from app.auth import SESSION_COOKIE, create_sign_in_token, hash_token
from app.db import Base
from app.labs import files
from app.main import app
from app.models import DeleteToken, LabReport, User
from app.packs.sync import sync
from app.users.accounts import find_user_by_email
from app.users.delete_links import MAX_DELETE_LINKS_PER_HOUR, create_delete_token
from tests.everything import everything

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
    return everything(session, "asha@example.com"), everything(session, "made-up@example.com")


def test_every_table_with_a_persons_data_is_filled_in_here(session, people):
    # A new table with a user_id must be given a row in tests/everything.py, so the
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


# Deleting with an emailed link.


def test_asking_emails_a_link_and_deletes_nothing(client, session, auth_headers, people, capsys):
    asha = people[0]
    headers = auth_headers(asha)
    before = {name: _rows(session, name, asha) for name in PERSONS_TABLES}

    response = client.post("/account/delete-link", json={"confirm": CONFIRM}, headers=headers)

    assert response.status_code == 202
    assert response.json() == {"detail": "Check your email for a link to delete your account."}
    printed = capsys.readouterr().out
    assert "Use this link to delete your Nudge account for asha@example.com" in printed
    assert "http://localhost:3000/delete-account#token=" in printed
    # Saved, and the only new row is the link itself.
    session.rollback()
    after = {name: _rows(session, name, asha) for name in PERSONS_TABLES}
    assert after == before | {"delete_tokens": before["delete_tokens"] + 1}


def test_the_link_deletes_everything_and_needs_no_session(client, session, auth_headers, people, lab_files, capsys):
    asha, other = people
    before = {name: _rows(session, name, other) for name in PERSONS_TABLES}
    their_pdf = session.scalar(select(LabReport.file_path).where(LabReport.user_id == other.id))
    token = _ask_for_link(client, auth_headers(asha), capsys)

    # Opened on another device, signed in there or not.
    response = client.post("/account/delete", json={"token": token})

    assert response.status_code == 204
    session.rollback()
    assert session.get(User, asha.id) is None
    assert {name: _rows(session, name, asha) for name in PERSONS_TABLES} == dict.fromkeys(PERSONS_TABLES, 0)
    assert {name: _rows(session, name, other) for name in PERSONS_TABLES} == before
    assert [path.name for path in lab_files.iterdir()] == [their_pdf]
    assert find_user_by_email(session, "asha@example.com") is None


def test_deleting_with_the_link_signs_the_browser_out(client, auth_headers, people, capsys):
    headers = auth_headers(people[0])
    token = _ask_for_link(client, headers, capsys)

    response = client.post("/account/delete", json={"token": token}, headers=headers)

    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{SESSION_COOKIE}=") and "Max-Age=0" in cookie and "HttpOnly" in cookie
    assert client.get("/auth/me", headers=headers).status_code == 401


def test_a_link_works_once(client, auth_headers, people, capsys):
    token = _ask_for_link(client, auth_headers(people[0]), capsys)
    assert client.post("/account/delete", json={"token": token}).status_code == 204

    again = client.post("/account/delete", json={"token": token})

    assert again.status_code == 400
    assert again.json() == {"detail": "This link is invalid or has expired"}


@pytest.mark.parametrize("minutes_ago, deleted", [(14, True), (15, False), (60, False)])
def test_a_link_lasts_15_minutes(client, session, people, minutes_ago, deleted):
    asha = people[0]
    token = create_delete_token(session, asha, datetime.now(UTC) - timedelta(minutes=minutes_ago))
    session.flush()

    response = client.post("/account/delete", json={"token": token})

    assert response.status_code == (204 if deleted else 400)
    assert (session.get(User, asha.id) is None) == deleted


@pytest.mark.parametrize("token", ["made-up-token", "", "x" * 200], ids=["made up", "empty", "long"])
def test_a_made_up_link_deletes_nothing(client, session, people, token):
    response = client.post("/account/delete", json={"token": token})

    assert response.status_code == 400
    assert response.json() == {"detail": "This link is invalid or has expired"}
    assert all(session.get(User, person.id) is not None for person in people)


@pytest.mark.parametrize("body", [None, {}, {"token": "x" * 201}, {"token": "t", "also": 1}], ids=["no body", "no token", "too long", "extra field"])
def test_a_malformed_request_deletes_nothing(client, session, people, body):
    assert client.post("/account/delete", json=body).status_code == 422
    assert all(session.get(User, person.id) is not None for person in people)


def test_a_sign_in_link_cant_delete_and_a_delete_link_cant_sign_in(client, session, people):
    asha = people[0]
    now = datetime.now(UTC)
    sign_in = create_sign_in_token(session, asha, now)
    delete = create_delete_token(session, asha, now)
    session.flush()

    assert client.post("/account/delete", json={"token": sign_in}).status_code == 400
    assert client.post("/auth/verify", json={"token": delete}).status_code == 400
    assert session.get(User, asha.id) is not None


def test_only_the_links_hash_is_stored(client, session, auth_headers, people, capsys):
    asha = people[0]
    token = _ask_for_link(client, auth_headers(asha), capsys)

    stored = set(session.scalars(select(DeleteToken.token_hash).where(DeleteToken.user_id == asha.id)))

    assert hash_token(token) in stored
    assert token not in stored


def test_too_many_links_in_an_hour_are_refused_and_sign_in_still_works(client, session, auth_headers, capsys):
    new = User(channel="in_app", timezone="Asia/Kolkata", email="new@example.com")
    session.add(new)
    session.flush()
    headers = auth_headers(new)
    for _ in range(MAX_DELETE_LINKS_PER_HOUR):
        assert client.post("/account/delete-link", json={"confirm": CONFIRM}, headers=headers).status_code == 202
    capsys.readouterr()

    response = client.post("/account/delete-link", json={"confirm": CONFIRM}, headers=headers)

    assert response.status_code == 429
    assert response.json() == {"detail": "Too many links to delete this account. Please try again in an hour."}
    assert capsys.readouterr().out == ""  # nothing sent
    # Delete links have their own limit, so the person can still sign in.
    client.post("/auth/sign-in", json={"email": "new@example.com"})
    assert "Sign-in link for new@example.com" in capsys.readouterr().out


def test_links_asked_for_over_an_hour_ago_dont_count(client, session, auth_headers, capsys):
    new = User(channel="in_app", timezone="Asia/Kolkata", email="new@example.com")
    session.add(new)
    session.flush()
    for _ in range(MAX_DELETE_LINKS_PER_HOUR):
        create_delete_token(session, new, datetime.now(UTC) - timedelta(minutes=61))
    session.flush()

    response = client.post("/account/delete-link", json={"confirm": CONFIRM}, headers=auth_headers(new))

    assert response.status_code == 202


def test_an_account_not_set_up_yet_can_ask_and_be_deleted(client, session, auth_headers, capsys):
    new = User(channel="in_app", timezone="Asia/Kolkata", email="new@example.com")
    session.add(new)
    session.flush()
    token = _ask_for_link(client, auth_headers(new), capsys)

    assert client.post("/account/delete", json={"token": token}).status_code == 204
    assert session.get(User, new.id) is None


@pytest.mark.parametrize(
    "body",
    [None, {}, {"confirm": "yes"}, {"confirm": "Delete my account"}, {"confirm": CONFIRM, "also": 1}],
    ids=["no body", "no words", "other words", "other case", "extra field"],
)
def test_without_the_exact_words_no_link_is_sent(client, session, auth_headers, people, capsys, body):
    asha = people[0]
    links = _rows(session, "delete_tokens", asha)

    response = client.post("/account/delete-link", json=body, headers=auth_headers(asha))

    assert response.status_code == 422
    assert capsys.readouterr().out == ""
    assert _rows(session, "delete_tokens", asha) == links


def test_signed_out_no_link_is_sent(client, capsys, people):
    assert client.post("/account/delete-link", json={"confirm": CONFIRM}).status_code == 401
    assert capsys.readouterr().out == ""


def _ask_for_link(client, headers, capsys) -> str:
    capsys.readouterr()
    assert client.post("/account/delete-link", json={"confirm": CONFIRM}, headers=headers).status_code == 202
    match = re.search(r"#token=(\S+)", capsys.readouterr().out)
    assert match, "no delete link was printed"
    return match.group(1)


def _rows(session, table_name: str, user: User) -> int:
    table = Base.metadata.tables[table_name]
    return session.scalar(select(func.count()).select_from(table).where(table.c.user_id == user.id))
