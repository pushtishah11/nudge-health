"""The draft schema: what a valid draft looks like, and what is refused.
No database needed. Every value here is made up."""

from datetime import time
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.chat.draft import Draft

FULL = {
    "day": {"energy": 3, "mood": 4, "stress": 2, "sleep_hours": 7.5, "notes": "made-up"},
    "symptoms": [
        {"symptom_key": "bloating", "severity": 2, "part_of_day": "afternoon"},
        {"other_text": "itchy eyes"},
    ],
    "meals": [{"description": "rajma chawal", "tags": ["legumes"], "clock_time": "20:00"}],
    "bowel": [{"stool_type": 4, "part_of_day": "morning"}],
    "unclear": ["yesterday I had a headache"],
}


def test_a_full_draft_is_read_as_given():
    draft = Draft.model_validate(FULL)

    assert draft.day.sleep_hours == Decimal("7.5")
    assert draft.symptoms[0].symptom_key == "bloating"
    assert draft.symptoms[1].other_text == "itchy eyes"
    assert draft.meals[0].clock_time == time(20, 0)
    assert draft.bowel[0].part_of_day == "morning"


def test_a_draft_survives_being_stored_and_read_back():
    draft = Draft.model_validate(FULL)
    stored = draft.model_dump(mode="json")

    assert Draft.model_validate(stored) == draft
    assert stored["day"]["sleep_hours"] == 7.5  # a number, not "7.5"


def test_an_empty_draft_is_valid():
    # "All fine today" is still a check-in with nothing to report.
    draft = Draft.model_validate({})

    assert draft.symptoms == [] and draft.day.no_bowel_movement is False
    assert draft.period is None


def test_a_dose_is_read_as_given():
    draft = Draft.model_validate({"doses": [
        {"said": "my thyroid tablet", "taken": True, "part_of_day": "morning"},
        {"said": "iron", "taken": False, "medication_id": "00000000-0000-0000-0000-000000000001"},
    ]})

    taken, not_taken = draft.doses
    assert (taken.said, taken.taken, taken.part_of_day, taken.medication_id) == (
        "my thyroid tablet", True, "morning", None,
    )
    assert (not_taken.taken, str(not_taken.medication_id)) == (False, "00000000-0000-0000-0000-000000000001")
    assert Draft.model_validate(draft.model_dump(mode="json")) == draft
    assert Draft.model_validate({"doses": [{"said": "x" * 200, "taken": True}]}).doses[0].said == "x" * 200


def test_an_activity_is_read_as_given():
    draft = Draft.model_validate({"activities": [
        {"what": "evening walk", "minutes": 30, "part_of_day": "evening"},
        {"what": "yoga"},
    ]})

    walk, yoga = draft.activities
    assert (walk.what, walk.minutes, walk.part_of_day) == ("evening walk", 30, "evening")
    assert (yoga.what, yoga.minutes) == ("yoga", None)
    assert Draft.model_validate(draft.model_dump(mode="json")) == draft
    longest = Draft.model_validate({"activities": [{"what": "x" * 200, "minutes": 1440}, {"what": "y", "minutes": 1}]})
    assert [(a.what, a.minutes) for a in longest.activities] == [("x" * 200, 1440), ("y", 1)]


@pytest.mark.parametrize("said", ["started", "ended"])
def test_a_period_starting_or_ending_that_day(said):
    assert Draft.model_validate({"period": said}).period == said


@pytest.mark.parametrize(
    "change",
    [
        # Values out of range.
        {"day": {"energy": 6}},
        {"day": {"mood": 0}},
        {"day": {"sleep_hours": 25}},
        {"day": {"sleep_hours": 7.25}},
        {"symptoms": [{"symptom_key": "bloating", "severity": 4}]},
        {"bowel": [{"stool_type": 8}]},
        # A symptom needs exactly one of a catalog key or free text.
        {"symptoms": [{"severity": 2}]},
        {"symptoms": [{"symptom_key": "bloating", "other_text": "bloating"}]},
        {"symptoms": [{"symptom_key": "Bloating!"}]},
        {"symptoms": [{"other_text": ""}]},
        # One kind of time at most, and a clock time is the user's own.
        {"bowel": [{"part_of_day": "morning", "clock_time": "08:00"}]},
        {"bowel": [{"clock_time": "08:00+05:30"}]},
        {"bowel": [{"part_of_day": "midnight"}]},
        # Only the tags we know, and a meal needs a description.
        {"meals": [{"description": "toast", "tags": ["healthy"]}]},
        {"meals": [{"description": ""}]},
        # A dose needs their words and whether it was taken.
        {"doses": [{"said": "", "taken": True}]},
        {"doses": [{"said": "my tablet"}]},
        {"doses": [{"taken": True}]},
        {"doses": [{"said": "my tablet", "taken": True, "medication_id": "not an id"}]},
        {"doses": [{"said": "my tablet", "taken": True, "dose": "50 mcg"}]},
        {"doses": [{"said": "my tablet", "taken": True}] * 21},
        {"doses": [{"said": "x" * 201, "taken": True}]},
        # An activity in their words, and minutes only as a whole number of them.
        {"activities": [{"what": ""}]},
        {"activities": [{"minutes": 30}]},
        {"activities": [{"what": "x" * 201}]},
        {"activities": [{"what": "walk", "minutes": 0}]},
        {"activities": [{"what": "walk", "minutes": 1441}]},
        {"activities": [{"what": "walk", "minutes": 1.5}]},
        {"activities": [{"what": "walk", "intensity": 3}]},
        {"activities": [{"what": "walk"}] * 21},
        # A period started or ended that day, nothing else.
        {"period": "day 3"},
        {"period": "Started"},
        # "None" and a bowel entry contradict each other.
        {"day": {"no_bowel_movement": True}, "bowel": [{"stool_type": 4}]},
        # Unexpected fields are refused, including a red flag: those never
        # belong in a draft.
        {"red_flag": "blood_in_stool"},
        {"day": {"moood": 3}},
        {"unclear": [""]},
    ],
)
def test_a_bad_draft_is_refused(change):
    with pytest.raises(ValidationError):
        Draft.model_validate({**FULL, **change})


def test_a_repeated_meal_tag_is_kept_once():
    draft = Draft.model_validate({"meals": [{"description": "chai", "tags": ["dairy", "caffeine", "dairy"]}]})

    assert draft.meals[0].tags == ["dairy", "caffeine"]


def test_no_bowel_movement_on_its_own_is_fine():
    draft = Draft.model_validate({"day": {"no_bowel_movement": True}})

    assert draft.day.no_bowel_movement is True
