"""Changing what a person tracks after setup, with made-up users in a
rolled-back transaction. NOW is the evening of 21 Dec in UTC: already the
22nd in Kolkata, still the 21st in New York."""

from datetime import UTC, date, datetime, time

import pytest
from sqlalchemy import select

from app.models import DailyLog, Pack, Symptom, User, UserPack, UserSymptom
from app.packs.sync import sync
from app.tracking import start_tracking
from app.users.choices import ChoiceError, PackChoice
from app.users.settings import change_settings, read_settings

NOW = datetime(2026, 12, 21, 20, 0, tzinfo=UTC)
DEC = {n: date(2026, 12, n) for n in range(1, 24)}


@pytest.fixture
def user(session):
    sync(session)
    user = _new_user(session)
    start_tracking(session, user.id, ["bloating", "gas"], on=DEC[1])
    session.add(UserPack(user_id=user.id, pack_id=_pack_id(session, "pcos"), status="suspected"))
    session.flush()
    return user


def _change(session, user, **changes):
    choices = {
        "name": "Asha", "timezone": "Asia/Kolkata", "packs": [PackChoice("pcos", "suspected")],
        "symptom_keys": ["bloating", "gas"], "nudge_on": False, "nudge_at": time(21), **changes,
    }
    change_settings(session, user, now=NOW, **choices)
    session.flush()


def test_the_settings_are_read_as_they_are(session, user):
    settings = read_settings(session, user)

    assert (settings.name, settings.timezone) == ("Asha", "Asia/Kolkata")
    assert settings.packs == [PackChoice("pcos", "suspected")]
    assert settings.symptoms == ["bloating", "gas"]


def test_name_and_timezone_are_changed(session, user):
    _change(session, user, name=None, timezone="America/New_York")

    assert (user.name, user.timezone) == (None, "America/New_York")


def test_the_nudge_is_turned_on_and_off_and_keeps_its_time(session, user):
    assert (read_settings(session, user).nudge_on, read_settings(session, user).nudge_at) == (False, time(21))

    _change(session, user, nudge_on=True, nudge_at=time(20, 30))
    assert (read_settings(session, user).nudge_on, read_settings(session, user).nudge_at) == (True, time(20, 30))

    # Off keeps the time, so turning it back on finds it as it was.
    _change(session, user, nudge_on=False, nudge_at=time(20, 30))
    assert (read_settings(session, user).nudge_on, read_settings(session, user).nudge_at) == (False, time(20, 30))


def test_a_pack_can_be_added_changed_or_taken_off(session, user):
    _change(session, user, packs=[PackChoice("thyroid", "diagnosed"), PackChoice("pcos", "diagnosed")])
    assert read_settings(session, user).packs == [PackChoice("pcos", "diagnosed"), PackChoice("thyroid", "diagnosed")]

    _change(session, user, packs=[PackChoice("thyroid", "suspected")])
    assert read_settings(session, user).packs == [PackChoice("thyroid", "suspected")]

    _change(session, user, packs=[])
    assert read_settings(session, user).packs == []


def test_packs_are_read_by_key_whatever_order_they_were_added(session, user):
    _change(session, user, packs=[PackChoice("thyroid", "diagnosed")])
    _change(session, user, packs=[PackChoice("thyroid", "diagnosed"), PackChoice("pcos", "suspected")])

    assert [pack.key for pack in read_settings(session, user).packs] == ["pcos", "thyroid"]


def test_symptoms_start_and_stop_on_the_persons_own_today(session, user):
    _change(session, user, symptom_keys=["bloating", "acne"])

    # The 22nd in Kolkata: acne starts that day, gas stops from the 23rd.
    assert _stretches(session, user) == {
        ("bloating", DEC[1], None), ("gas", DEC[1], DEC[23]), ("acne", DEC[22], None),
    }
    assert read_settings(session, user).symptoms == ["acne", "bloating"]


def test_today_is_in_the_timezone_being_saved(session, user):
    _change(session, user, timezone="America/New_York", symptom_keys=["bloating", "gas", "acne"])

    # Still the 21st in New York.
    assert ("acne", DEC[21], None) in _stretches(session, user)


def test_after_todays_check_in_a_symptom_added_starts_tomorrow(session, user):
    session.add(DailyLog(user_id=user.id, log_date=DEC[22], checked_in_at=NOW, source="dashboard"))
    # Only a check-in counts: a day row from a watch, or another user's
    # check-in, would not.
    session.add(DailyLog(user_id=user.id, log_date=DEC[21], energy=4))
    other = _new_user(session)
    session.add(DailyLog(user_id=other.id, log_date=DEC[21], checked_in_at=NOW, source="dashboard"))
    session.flush()

    _change(session, user, symptom_keys=["bloating", "gas", "acne"])
    assert ("acne", DEC[23], None) in _stretches(session, user)
    # Listed as tracked, though it starts tomorrow.
    assert read_settings(session, user).symptoms == ["acne", "bloating", "gas"]

    _change(session, user, timezone="America/New_York", symptom_keys=["bloating", "gas", "acne", "nausea"])
    assert ("nausea", DEC[21], None) in _stretches(session, user)


@pytest.mark.parametrize(
    "changes",
    [
        {"timezone": "Mars/Base"},
        {"packs": [PackChoice("made_up_pack", "diagnosed")]},
        {"packs": [PackChoice("pcos", "diagnosed"), PackChoice("pcos", "suspected")]},
        {"symptom_keys": ["acne", "made_up_symptom"]},
    ],
    ids=["bad timezone", "unknown pack", "pack twice", "unknown symptom"],
)
def test_anything_unknown_is_refused_and_nothing_changes(session, user, changes):
    with pytest.raises(ChoiceError):
        _change(session, user, **{"name": "Someone else", "packs": [], "symptom_keys": ["acne"], **changes})

    assert (user.name, user.timezone) == ("Asha", "Asia/Kolkata")
    assert read_settings(session, user).packs == [PackChoice("pcos", "suspected")]
    assert _stretches(session, user) == {("bloating", DEC[1], None), ("gas", DEC[1], None)}


def test_another_users_settings_are_left_alone(session, user):
    other = _new_user(session)
    start_tracking(session, other.id, ["bloating"], on=DEC[1])
    session.add(UserPack(user_id=other.id, pack_id=_pack_id(session, "thyroid"), status="diagnosed"))
    session.flush()

    _change(session, user, packs=[], symptom_keys=["acne"])

    other_settings = read_settings(session, other)
    assert other_settings.packs == [PackChoice("thyroid", "diagnosed")]
    assert other_settings.symptoms == ["bloating"]
    assert read_settings(session, user).symptoms == ["acne"]
    assert read_settings(session, user).packs == []


def _new_user(session) -> User:
    user = User(channel="in_app", name="Asha", timezone="Asia/Kolkata", consent_at=NOW)
    session.add(user)
    session.flush()
    return user


def _pack_id(session, key):
    return session.scalar(select(Pack.id).where(Pack.key == key))


def _stretches(session, user) -> set[tuple[str, date, date | None]]:
    return set(session.execute(
        select(Symptom.key, UserSymptom.started_on, UserSymptom.stopped_on)
        .join(UserSymptom, UserSymptom.symptom_id == Symptom.id)
        .where(UserSymptom.user_id == user.id)
    ).all())
