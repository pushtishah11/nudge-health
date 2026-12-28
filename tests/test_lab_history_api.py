"""Each lab test across reports (GET /lab-reports/by-test), through the real
app, with made-up users and made-up results in a rolled-back transaction."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.deps import get_session
from app.main import app
from app.models import LabReport, User
from app.packs import ALL_MARKERS

BY_TEST = "/lab-reports/by-test"


@pytest.fixture
def client(session):
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def user(session):
    return _new_user(session)


def test_a_test_on_two_reports_is_listed_oldest_first_each_with_its_own_range(
    client, auth_headers, user
):
    headers = auth_headers(user)
    _add(client, headers, "2026-07-10", _tsh("3.10", "0.5", "4.5", printed="TSH (3rd gen)"))
    _add(client, headers, "2026-03-03", _tsh("6.2", "0.4", "4.0", unit="mIU/L"))
    _add(client, headers, "2026-11-20", _tsh("<0.01", "0.5", "4.5"))

    listed = client.get(BY_TEST, headers=headers).json()

    reports = {r["collected_on"]: r["id"] for r in client.get("/lab-reports", headers=headers).json()}
    assert listed == [{
        "marker_key": "tsh",
        "label": "TSH",
        "results": [
            # Each against the range on its own report, as typed.
            {"report_id": reports["2026-03-03"], "collected_on": "2026-03-03", "marker": "TSH",
             "value": "6.2", "unit": "mIU/L", "low": "0.4", "high": "4.0", "position": "above"},
            {"report_id": reports["2026-07-10"], "collected_on": "2026-07-10",
             "marker": "TSH (3rd gen)", "value": "3.10", "unit": None, "low": "0.5",
             "high": "4.5", "position": "within"},
            # Not a plain number, so not compared.
            {"report_id": reports["2026-11-20"], "collected_on": "2026-11-20", "marker": "TSH",
             "value": "<0.01", "unit": None, "low": "0.5", "high": "4.5", "position": None},
        ],
    }]


def test_a_test_on_only_one_report_is_left_out(client, auth_headers, user):
    headers = auth_headers(user)
    # Twice on one report is still one report: not "over time".
    _add(client, headers, "2026-03-03", _tsh("6.2"), _tsh("5.9", printed="TSH repeat"))
    _add(client, headers, "2026-07-10", _result("free_t4", "1.1"))

    assert client.get(BY_TEST, headers=headers).json() == []

    _add(client, headers, "2026-08-01", _tsh("3.0"))

    [tsh] = client.get(BY_TEST, headers=headers).json()
    # Both results from the first report, in the order it printed them.
    assert [(r["collected_on"], r["value"]) for r in tsh["results"]] == [
        ("2026-03-03", "6.2"), ("2026-03-03", "5.9"), ("2026-08-01", "3.0"),
    ]


def test_tests_are_lined_up_by_key_never_by_printed_name(client, auth_headers, user):
    headers = auth_headers(user)
    typed = {"marker": "Vitamin D", "value": "21"}  # typed in, no key chosen
    _add(client, headers, "2026-03-03", typed)
    _add(client, headers, "2026-07-10", typed)

    assert client.get(BY_TEST, headers=headers).json() == []


def test_tests_come_in_the_catalogs_order(client, auth_headers, user):
    headers = auth_headers(user)
    keys = ["tsh", "total_testosterone", "hba1c"]  # thyroid, PCOS, core
    for day in ["2026-03-03", "2026-07-10"]:
        _add(client, headers, day, *(_result(key, "1") for key in keys))

    listed = client.get(BY_TEST, headers=headers).json()

    catalog = [m.key for m in ALL_MARKERS]
    assert [h["marker_key"] for h in listed] == sorted(keys, key=catalog.index)
    assert [h["label"] for h in listed] == ["HbA1c", "Total testosterone", "TSH"]


def test_two_reports_on_one_day_list_the_earlier_added_first(client, auth_headers, session, user):
    headers = auth_headers(user)
    _add(client, headers, "2026-03-03", _tsh("1"))
    _add(client, headers, "2026-03-03", _tsh("2"))
    # Times in the opposite order to the ids, so only the times can sort them.
    lower_id, higher_id = sorted(_reports(session, user), key=lambda r: r.id)
    lower_id.created_at, higher_id.created_at = _at(2), _at(1)
    session.flush()

    [tsh] = client.get(BY_TEST, headers=headers).json()

    assert [r["report_id"] for r in tsh["results"]] == [str(higher_id.id), str(lower_id.id)]


def test_each_user_sees_only_their_own(client, auth_headers, session, user):
    other = _new_user(session)
    # One report each: put together, they'd make a history.
    _add(client, auth_headers(user), "2026-03-03", _tsh("6.2"))
    _add(client, auth_headers(other), "2026-07-10", _tsh("3.1"))

    assert client.get(BY_TEST, headers=auth_headers(user)).json() == []
    assert client.get(BY_TEST, headers=auth_headers(other)).json() == []


def test_the_history_needs_a_signed_in_set_up_user(client, auth_headers, session):
    assert client.get(BY_TEST).status_code == 401

    not_set_up = User(channel="in_app", timezone="Asia/Kolkata")
    session.add(not_set_up)
    session.flush()
    assert client.get(BY_TEST, headers=auth_headers(not_set_up)).status_code == 403


def _tsh(value, low=None, high=None, *, unit=None, printed="TSH"):
    return _result("tsh", value, low, high, unit=unit, printed=printed)


def _result(key, value, low=None, high=None, *, unit=None, printed=None):
    return {"marker": printed or key, "marker_key": key, "value": value,
            "low": low, "high": high, "unit": unit}


def _add(client, headers, day, *results):
    response = client.post("/lab-reports", json={"collected_on": day, "results": list(results)},
                           headers=headers)
    assert response.status_code == 201, response.json()


def _new_user(session) -> User:
    user = User(channel="in_app", timezone="Asia/Kolkata", consent_at=datetime.now(UTC))
    session.add(user)
    session.flush()
    return user


def _at(day: int) -> datetime:
    return datetime(2026, 12, day, 12, tzinfo=UTC)


def _reports(session, user) -> list[LabReport]:
    return list(session.scalars(select(LabReport).where(LabReport.user_id == user.id)))
