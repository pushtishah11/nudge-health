"""The pack definitions are well formed, and syncing them into the database
is safe to repeat. Database tests run in a rolled-back transaction."""

import re

from sqlalchemy import select, update

from app.models import Pack, Symptom
from app.packs import (
    ALL_MARKERS,
    CORE_MARKERS,
    CORE_SYMPTOMS,
    MEAL_TAG_NAMES,
    PACKS,
    MealTag,
)
from app.packs.sync import sync

ALL_SYMPTOMS = CORE_SYMPTOMS + tuple(s for pack in PACKS for s in pack.symptoms)
SNAKE_CASE = re.compile(r"[a-z]+(_[a-z]+)*")
# Test names have digits in them: vitamin_b12, free_t4, hba1c.
MARKER_KEY = re.compile(r"[a-z][a-z0-9]*(_[a-z0-9]+)*")


def test_keys_are_unique_and_snake_case():
    symptom_keys = [s.key for s in ALL_SYMPTOMS]
    pack_keys = [pack.key for pack in PACKS]

    assert len(symptom_keys) == len(set(symptom_keys))
    assert len(pack_keys) == len(set(pack_keys))
    assert [k for k in symptom_keys + pack_keys if not SNAKE_CASE.fullmatch(k)] == []


def test_marker_keys_are_unique_and_snake_case():
    keys = [m.key for m in ALL_MARKERS]

    assert len(keys) == len(set(keys))
    assert [k for k in keys if not MARKER_KEY.fullmatch(k)] == []


def test_all_markers_holds_core_first_then_every_packs():
    assert ALL_MARKERS[: len(CORE_MARKERS)] == CORE_MARKERS
    assert all(m in ALL_MARKERS for pack in PACKS for m in pack.markers)


def test_every_pack_has_markers_and_each_label_is_its_own():
    labels = [m.label for m in ALL_MARKERS]

    assert all(pack.markers for pack in PACKS)
    # The person picks a marker by its label, so two the same would be a guess.
    assert len(labels) == len(set(labels))
    assert all(label and label == label.strip() for label in labels)


def test_meal_tags_are_unique_and_snake_case():
    # An Enum with a repeated value silently makes an alias, which would
    # hide a tag, so compare the declared names with the distinct members.
    assert len(MealTag.__members__) == len(MealTag)
    assert [t for t in MealTag if not SNAKE_CASE.fullmatch(t)] == []


def test_every_meal_tag_has_a_name():
    assert list(MEAL_TAG_NAMES) == list(MealTag)
    assert all(name and name == name.strip() for name in MEAL_TAG_NAMES.values())


def test_syncing_twice_changes_nothing(session):
    sync(session)
    first = _snapshot(session)
    sync(session)

    # Same rows, and the same ids: entries pointing at them stay valid.
    assert _snapshot(session) == first


def test_symptoms_point_at_their_pack_and_core_has_none(session):
    sync(session)
    pack_of = dict(session.execute(select(Symptom.key, Symptom.pack_id)).all())
    pack_ids = dict(session.execute(select(Pack.key, Pack.id)).all())

    for pack in PACKS:
        for symptom in pack.symptoms:
            assert pack_of[symptom.key] == pack_ids[pack.key]
    for symptom in CORE_SYMPTOMS:
        assert pack_of[symptom.key] is None


def test_sync_restores_a_changed_label(session):
    sync(session)
    session.execute(
        update(Symptom).where(Symptom.key == "bloating").values(label="Something else")
    )

    sync(session)

    label = session.scalar(select(Symptom.label).where(Symptom.key == "bloating"))
    assert label == "Bloating"


def test_sync_reports_but_keeps_a_symptom_no_longer_in_code(session):
    session.add(Symptom(key="made_up_old_symptom", label="Made-up old symptom"))

    stale = sync(session)

    assert stale == ["symptom made_up_old_symptom"]
    assert session.scalar(select(Symptom).where(Symptom.key == "made_up_old_symptom"))


def _snapshot(session):
    rows = session.execute(select(Symptom.id, Symptom.key, Symptom.label, Symptom.pack_id))
    packs = session.execute(select(Pack.id, Pack.key, Pack.name))
    return sorted(rows.all()), sorted(packs.all())
