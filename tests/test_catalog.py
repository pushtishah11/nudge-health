"""The public symptom catalog, after syncing the pack definitions."""

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_session
from app.main import app
from app.packs import CORE_MARKERS, CORE_SYMPTOMS, PACKS, MealTag
from app.packs.sync import sync


@pytest.fixture
def client(session):
    sync(session)
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_the_catalog_lists_core_symptoms_and_each_pack(client):
    response = client.get("/catalog")  # no sign-in needed

    assert response.status_code == 200
    catalog = response.json()
    assert {s["key"] for s in catalog["core"]} == {s.key for s in CORE_SYMPTOMS}
    assert {p["key"]: {s["key"] for s in p["symptoms"]} for p in catalog["packs"]} == {
        pack.key: {s.key for s in pack.symptoms} for pack in PACKS
    }


def test_symptoms_are_in_alphabetical_order(client):
    labels = [s["label"] for s in client.get("/catalog").json()["core"]]

    assert labels == sorted(labels)


def test_meal_tags_come_with_their_names(client):
    tags = client.get("/catalog").json()["meal_tags"]

    assert [t["value"] for t in tags] == [tag.value for tag in MealTag]
    assert {"value": "legumes", "name": "legumes (like rajma, chana or dal)"} in tags


def test_lab_markers_come_in_the_order_they_are_defined(client):
    catalog = client.get("/catalog").json()

    assert catalog["core_markers"] == [{"key": m.key, "label": m.label} for m in CORE_MARKERS]
    assert {p["key"]: [m["key"] for m in p["markers"]] for p in catalog["packs"]} == {
        pack.key: [m.key for m in pack.markers] for pack in PACKS
    }
