"""The lab report endpoints, through the real app, with made-up users and
made-up results in a rolled-back transaction."""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.api.deps import get_session
from app.labs.limits import MAX_RESULTS
from app.dates import local_today
from app.main import app
from app.models import LabReport, LabResult, User
from app.models.lasting import LabReportStatus

TSH = {"marker": "TSH (Ultrasensitive)", "marker_key": "tsh", "value": "4.31",
       "unit": "mIU/L", "low": "0.40", "high": "4.0"}
FREE_T4 = {"marker": "Free T4", "marker_key": "free_t4", "value": "1.1", "unit": "ng/dL",
           "low": "0.8", "high": "1.8"}
ANTI_TPO = {"marker": "Anti-TPO", "marker_key": "anti_tpo", "value": "<0.01", "high": "34"}


@pytest.fixture
def client(session):
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def user(session):
    return _new_user(session)


@pytest.fixture
def theirs(session):
    """Another user's report, with one result."""
    other = _new_user(session)
    report = LabReport(user_id=other.id, status=LabReportStatus.CONFIRMED,
                       collected_on=date(2026, 12, 1), lab_name="Someone else's lab")
    session.add(report)
    session.flush()
    session.add(LabResult(user_id=other.id, report_id=report.id, line=0, marker="TSH",
                          value_text="2.0", value=Decimal("2.0")))
    session.flush()
    return report


def _report(**changes):
    return {"collected_on": "2026-12-03", "lab_name": "  Made-up Labs ",
            "results": [TSH, FREE_T4, ANTI_TPO]} | changes


def test_a_report_is_added_and_listed(client, auth_headers, user):
    headers = auth_headers(user)

    added = client.post("/lab-reports", json=_report(), headers=headers)

    assert added.status_code == 201
    report = added.json()
    assert (report["collected_on"], report["lab_name"]) == ("2026-12-03", "Made-up Labs")
    assert report["results"] == [
        # Every printed digit kept: "0.40", not "0.4".
        {"marker": "TSH (Ultrasensitive)", "marker_key": "tsh", "value": "4.31",
         "unit": "mIU/L", "low": "0.40", "high": "4.0", "position": "above"},
        {"marker": "Free T4", "marker_key": "free_t4", "value": "1.1", "unit": "ng/dL",
         "low": "0.8", "high": "1.8", "position": "within"},
        # Not a plain number, so not compared.
        {"marker": "Anti-TPO", "marker_key": "anti_tpo", "value": "<0.01", "unit": None,
         "low": None, "high": "34", "position": None},
    ]
    assert client.get("/lab-reports", headers=headers).json() == [report]


def test_the_number_is_worked_out_and_results_keep_their_order(client, auth_headers, session, user):
    client.post("/lab-reports", json=_report(), headers=auth_headers(user))

    [report] = _reports(session, user)
    assert (report.status, report.file_path) == ("confirmed", None)
    assert [(r.line, r.marker_key, r.value_text, r.value) for r in _results(session, report)] == [
        (0, "tsh", "4.31", Decimal("4.31")),
        (1, "free_t4", "1.1", Decimal("1.1")),
        (2, "anti_tpo", "<0.01", None),
    ]


def test_results_are_listed_in_the_reports_order_whatever_order_they_were_saved(
    client, auth_headers, session, user
):
    report = LabReport(user_id=user.id, status=LabReportStatus.CONFIRMED,
                       collected_on=date(2026, 12, 3))
    session.add(report)
    session.flush()
    for line, marker in [(2, "Third"), (0, "First"), (1, "Second")]:
        session.add(LabResult(user_id=user.id, report_id=report.id, line=line, marker=marker,
                              value_text="1"))
        session.flush()
    # An index on report_id could hand the rows back in line order by luck.
    # With index scans off for this transaction, only ORDER BY can sort them.
    for setting in ("enable_indexscan", "enable_bitmapscan", "enable_indexonlyscan"):
        session.execute(text(f"SET LOCAL {setting} = off"))

    [listed] = client.get("/lab-reports", headers=auth_headers(user)).json()

    assert [r["marker"] for r in listed["results"]] == ["First", "Second", "Third"]


def test_a_test_not_in_the_list_and_blanks_are_kept_as_empty(client, auth_headers, user):
    other = {"marker": "Homocysteine", "value": " 12 ", "unit": " ", "low": "", "high": None}

    added = client.post("/lab-reports", json=_report(lab_name=" ", results=[other]),
                        headers=auth_headers(user)).json()

    assert added["lab_name"] is None
    assert added["results"] == [{"marker": "Homocysteine", "marker_key": None, "value": "12",
                                 "unit": None, "low": None, "high": None, "position": None}]


def test_tiny_numbers_come_back_as_written(client, auth_headers, user):
    tiny = TSH | {"value": "0.0000001", "low": "0.0000001", "high": "0.00001"}

    [result] = client.post("/lab-reports", json=_report(results=[tiny]),
                           headers=auth_headers(user)).json()["results"]

    assert (result["low"], result["high"], result["position"]) == ("0.0000001", "0.00001", "within")


def test_reports_are_listed_newest_first(client, auth_headers, user):
    headers = auth_headers(user)
    for day, name in [("2026-11-02", "older"), ("2026-12-10", "newest"), ("2026-11-20", "middle")]:
        client.post("/lab-reports", json=_report(collected_on=day, lab_name=name), headers=headers)

    listed = client.get("/lab-reports", headers=headers).json()

    assert [r["lab_name"] for r in listed] == ["newest", "middle", "older"]


def test_two_reports_on_one_day_list_the_later_added_first(client, auth_headers, session, user):
    headers = auth_headers(user)
    for name in ["first", "second"]:
        client.post("/lab-reports", json=_report(lab_name=name), headers=headers)
    # Times in the opposite order to the ids, so only the times can sort them.
    lower_id, higher_id = sorted(_reports(session, user), key=lambda r: r.id)
    lower_id.created_at, higher_id.created_at = _at(2), _at(1)
    session.flush()

    listed = client.get("/lab-reports", headers=headers).json()

    assert [r["lab_name"] for r in listed] == [lower_id.lab_name, higher_id.lab_name]


def test_a_report_dated_the_persons_today_is_kept(client, auth_headers, user):
    today = local_today(user.timezone)

    added = client.post("/lab-reports", json=_report(collected_on=today.isoformat()),
                        headers=auth_headers(user))

    assert added.status_code == 201


@pytest.mark.parametrize("body", [
    _report(results=[]),
    _report(results=[TSH] * (MAX_RESULTS + 1)),
    _report(results=[TSH | {"marker_key": "made_up_test"}]),
    _report(results=[TSH | {"marker": "  "}]),
    _report(results=[TSH | {"value": ""}]),
    _report(results=[TSH | {"low": "5", "high": "4"}]),
    _report(results=[TSH | {"low": "<0.4"}]),
    _report(results=[TSH | {"high": "4,0"}]),
    _report(results=[TSH | {"extra": 1}]),
    _report(extra=1),
    _report(collected_on="not a date"),
    {"results": [TSH]},
])
def test_a_bad_report_is_refused(client, auth_headers, session, user, body):
    response = client.post("/lab-reports", json=body, headers=auth_headers(user))

    assert response.status_code == 422
    assert _reports(session, user) == []


def test_a_report_dated_after_the_persons_today_is_refused(client, auth_headers, session, user):
    tomorrow = local_today(user.timezone) + timedelta(days=1)

    response = client.post("/lab-reports", json=_report(collected_on=tomorrow.isoformat()),
                           headers=auth_headers(user))

    assert response.status_code == 422
    assert _reports(session, user) == []


def test_an_edit_replaces_the_whole_report(client, auth_headers, session, user):
    headers = auth_headers(user)
    added = client.post("/lab-reports", json=_report(), headers=headers).json()
    fixed_tsh = TSH | {"value": "3.9"}

    edited = client.put(f"/lab-reports/{added['id']}", headers=headers,
                        json=_report(collected_on="2026-12-04", lab_name="Other Labs", results=[fixed_tsh]))

    assert edited.status_code == 200
    assert edited.json() | {"results": None} == {
        "id": added["id"], "collected_on": "2026-12-04", "lab_name": "Other Labs", "results": None,
    }
    assert [(r["value"], r["position"]) for r in edited.json()["results"]] == [("3.9", "within")]
    assert client.get("/lab-reports", headers=headers).json() == [edited.json()]
    [report] = _reports(session, user)
    assert [(r.line, r.value_text) for r in _results(session, report)] == [(0, "3.9")]


def test_a_refused_edit_changes_nothing(client, auth_headers, session, user):
    headers = auth_headers(user)
    added = client.post("/lab-reports", json=_report(), headers=headers).json()
    tomorrow = local_today(user.timezone) + timedelta(days=1)

    response = client.put(f"/lab-reports/{added['id']}", headers=headers,
                          json=_report(collected_on=tomorrow.isoformat(), results=[FREE_T4]))

    assert response.status_code == 422
    assert client.get("/lab-reports", headers=headers).json() == [added]


def test_a_report_is_deleted_with_its_results(client, auth_headers, session, user):
    headers = auth_headers(user)
    added = client.post("/lab-reports", json=_report(), headers=headers).json()

    assert client.delete(f"/lab-reports/{added['id']}", headers=headers).status_code == 204
    session.expire_all()
    assert _reports(session, user) == []
    assert session.scalars(select(LabResult).where(LabResult.user_id == user.id)).all() == []
    assert client.delete(f"/lab-reports/{added['id']}", headers=headers).status_code == 404


def test_a_report_not_yet_confirmed_is_not_shown_or_changed(client, auth_headers, session, user):
    # What a PDF upload will be before the person checks it.
    draft = LabReport(user_id=user.id, status=LabReportStatus.EXTRACTED, file_path="made-up.pdf",
                      parsed={"collected_on": None, "lab_name": None, "results": []})
    session.add(draft)
    session.flush()
    headers = auth_headers(user)

    assert client.get("/lab-reports", headers=headers).json() == []
    assert client.put(f"/lab-reports/{draft.id}", json=_report(), headers=headers).status_code == 404
    assert client.delete(f"/lab-reports/{draft.id}", headers=headers).status_code == 404
    session.refresh(draft)
    assert (draft.status, draft.collected_on) == ("extracted", None)


def test_each_user_sees_only_their_own(client, auth_headers, user, theirs):
    assert client.get("/lab-reports", headers=auth_headers(user)).json() == []


@pytest.mark.parametrize(("method", "body"), [("put", _report()), ("delete", None)])
def test_another_users_report_is_not_found(client, auth_headers, session, user, theirs, method, body):
    response = client.request(method, f"/lab-reports/{theirs.id}", json=body, headers=auth_headers(user))

    assert response.status_code == 404
    session.expire_all()
    assert session.get(LabReport, theirs.id).lab_name == "Someone else's lab"
    assert [r.value_text for r in _results(session, theirs)] == ["2.0"]


@pytest.mark.parametrize(("method", "path"), [
    ("get", "/lab-reports"),
    ("post", "/lab-reports"),
    ("put", f"/lab-reports/{uuid.uuid4()}"),
    ("delete", f"/lab-reports/{uuid.uuid4()}"),
])
def test_lab_reports_need_a_signed_in_set_up_user(client, auth_headers, session, method, path):
    body = _report() if method in ("post", "put") else None
    assert client.request(method, path, json=body).status_code == 401

    not_set_up = User(channel="in_app", timezone="Asia/Kolkata")
    session.add(not_set_up)
    session.flush()
    assert client.request(method, path, json=body, headers=auth_headers(not_set_up)).status_code == 403
    assert _reports(session, not_set_up) == []


def _new_user(session) -> User:
    user = User(channel="in_app", timezone="Asia/Kolkata", consent_at=datetime.now(UTC))
    session.add(user)
    session.flush()
    return user


def _at(day: int) -> datetime:
    return datetime(2026, 12, day, 12, tzinfo=UTC)


def _reports(session, user) -> list[LabReport]:
    return list(session.scalars(select(LabReport).where(LabReport.user_id == user.id)))


def _results(session, report) -> list[LabResult]:
    return list(session.scalars(
        select(LabResult).where(LabResult.report_id == report.id).order_by(LabResult.line)
    ))
