"""The limit on sign-in and sign-up links per network, with made-up addresses
from the ranges set aside for documentation, in a rolled-back transaction."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy import func, select

from app import sign_in_limit
from app.api.deps import get_session
from app.config import Settings, settings
from app.main import app
from app.models import LinkRequest, User
from app.sign_in_limit import MAX_PER_NETWORK_PER_HOUR, allow, network_hash

NOW = datetime(2026, 12, 29, 10, 0, tzinfo=UTC)
HOME = "203.0.113.5"
CAFE = "198.51.100.7"
REFUSED = "Too many sign-in requests from this network. Please try again in an hour."


def _use_up(session, address, now=NOW):
    for n in range(MAX_PER_NETWORK_PER_HOUR):
        assert allow(session, address, now + timedelta(seconds=n))


# Counting


def test_a_network_gets_its_requests_then_is_refused(session):
    _use_up(session, HOME)

    assert not allow(session, HOME, NOW + timedelta(minutes=5))


def test_a_refused_request_isnt_counted_so_waiting_is_enough(session):
    _use_up(session, HOME)
    for n in range(5):
        assert not allow(session, HOME, NOW + timedelta(minutes=10 + n))

    # An hour after the first ones, they no longer count, and the refused
    # ones never did.
    assert allow(session, HOME, NOW + timedelta(hours=1, seconds=1))


def test_rows_are_deleted_once_they_no_longer_count(session):
    _use_up(session, HOME)

    allow(session, CAFE, NOW + timedelta(hours=2))

    assert session.scalar(select(func.count()).select_from(LinkRequest)) == 1


def test_another_network_has_its_own_count(session):
    _use_up(session, HOME)

    assert allow(session, CAFE, NOW + timedelta(minutes=5))


@pytest.mark.parametrize(
    ("first", "second", "same"),
    [
        ("2001:db8:1:2::1", "2001:db8:1:2:ffff::9", True),  # one home's /64
        ("2001:db8:1:2::1", "2001:db8:1:3::1", False),  # the next /64
        ("::ffff:203.0.113.5", HOME, True),  # IPv4 written as IPv6
        (HOME, "203.0.113.6", False),
        (None, "testclient", True),  # not addresses: one network, still limited
    ],
)
def test_what_counts_as_one_network(first, second, same):
    assert (network_hash(first) == network_hash(second)) is same


# Never storing the address


def test_only_a_scrambled_network_is_stored(session):
    allow(session, HOME, NOW)

    [row] = session.scalars(select(LinkRequest))
    assert HOME not in row.network_hash
    assert set(LinkRequest.__table__.columns.keys()) == {"id", "network_hash", "requested_at"}


def test_the_scrambling_depends_on_the_secret_key(monkeypatch):
    monkeypatch.setattr(settings, "network_key", SecretStr("made-up key one"))
    one = network_hash(HOME)
    monkeypatch.setattr(settings, "network_key", SecretStr("made-up key two"))

    # Without the key, hashing every address can't find which one it was.
    assert network_hash(HOME) != one
    assert one != sign_in_limit.hashlib.sha256(HOME.encode()).hexdigest()


def test_the_app_wont_start_outside_development_without_a_key(monkeypatch):
    monkeypatch.delenv("NETWORK_KEY", raising=False)

    with pytest.raises(ValidationError, match="NETWORK_KEY"):
        Settings(_env_file=None, database_url="made-up", environment="production")
    Settings(_env_file=None, database_url="made-up", environment="production", network_key="made-up")
    Settings(_env_file=None, database_url="made-up", environment="development")


# The routes


@pytest.fixture
def from_home(session):
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app, client=(HOME, 50000))
    app.dependency_overrides.clear()


def _fill_from_home(client):
    # Half sign-ins for emails with no account, half sign-ups: both count.
    for n in range(MAX_PER_NETWORK_PER_HOUR):
        if n % 2:
            response = client.post("/auth/sign-in", json={"email": f"made-up-nobody-{n}@example.com"})
        else:
            response = client.post("/auth/sign-up", json={"email": f"made-up-{n}@example.com", "timezone": "Asia/Kolkata"})
        assert response.status_code == 202


def test_past_the_limit_signing_in_is_refused_whoever_it_is(from_home, session, capsys):
    session.add(User(email="made-up-known@example.com", channel="in_app", timezone="Asia/Kolkata"))
    session.flush()
    _fill_from_home(from_home)
    capsys.readouterr()

    for email in ("made-up-known@example.com", "made-up-nobody@example.com"):
        response = from_home.post("/auth/sign-in", json={"email": email})
        # The same answer for an email with an account and one without.
        assert (response.status_code, response.json()["detail"]) == (429, REFUSED)
    assert "#token=" not in capsys.readouterr().out


def test_past_the_limit_no_account_is_made(from_home, session, capsys):
    _fill_from_home(from_home)

    response = from_home.post("/auth/sign-up", json={"email": "made-up-late@example.com", "timezone": "Asia/Kolkata"})

    assert (response.status_code, response.json()["detail"]) == (429, REFUSED)
    assert session.scalar(select(User).where(User.email == "made-up-late@example.com")) is None
    assert "made-up-late" not in capsys.readouterr().out


def test_another_network_can_still_sign_in(from_home, session):
    _fill_from_home(from_home)

    from_cafe = TestClient(app, client=(CAFE, 50000))

    assert from_cafe.post("/auth/sign-in", json={"email": "made-up-nobody@example.com"}).status_code == 202


def test_a_request_for_an_email_with_no_account_is_still_saved(from_home, session):
    from_home.post("/auth/sign-in", json={"email": "made-up-nobody@example.com"})

    session.rollback()  # undoes anything the route didn't commit
    assert session.scalar(select(func.count()).select_from(LinkRequest)) == 1
