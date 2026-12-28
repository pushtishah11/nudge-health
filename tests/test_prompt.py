"""The drafter's prompt and the shape it asks for. Nothing here calls the API."""

import inspect
import re
from datetime import date
from typing import get_args

import anthropic
import pytest
from pydantic import ValidationError

from app.chat.draft import PeriodSaid
from app.chat.prompt import SYSTEM_PROMPT, LlmReply, RedFlagKey, user_turn
from app.packs import CORE_SYMPTOMS, PACKS, MealTag
from app.safety.red_flags import RULES, check


def test_red_flag_keys_match_the_safety_rules():
    # A rule added or renamed in red_flags.py must show up here too, or the
    # model could never raise it.
    assert set(get_args(RedFlagKey)) == {rule.key for rule in RULES}


def test_system_prompt_names_every_catalog_symptom():
    for symptom in (*CORE_SYMPTOMS, *(s for pack in PACKS for s in pack.symptoms)):
        assert f"- {symptom.key}: {symptom.label}" in SYSTEM_PROMPT


def test_system_prompt_names_every_meal_tag():
    for tag in MealTag:
        assert f"- {tag.value}\n" in SYSTEM_PROMPT


def test_system_prompt_names_every_period_value_in_its_own_section():
    periods = SYSTEM_PROMPT.split("\n## Periods\n")[1].split("\n## ")[0]
    for said in get_args(PeriodSaid):
        assert f"\n- {said}: " in periods


def test_a_period_is_only_set_in_its_own_section():
    # "period started" was once an example of a note; now it has a field, so
    # the notes examples mustn't send it there too.
    notes = SYSTEM_PROMPT.split("## Notes and unclear")[1].split("## Red flags")[0]
    assert "period" not in notes


def test_the_prompt_says_how_to_draft_a_dose():
    medicines = SYSTEM_PROMPT.split("\n## Medicines\n")[1].split("\n## ")[0]
    for field in ("said", "taken", "medication_id"):
        assert f"\n- {field}: " in medicines
    assert "medication_id: always null" in medicines


def test_a_dose_is_only_drafted_in_its_own_section():
    # "took my thyroid tablet" was once an example of a note; now doses have
    # their own place, so the notes examples mustn't send one there too.
    notes = SYSTEM_PROMPT.split("## Notes and unclear")[1].split("## Red flags")[0]
    assert "tablet" not in notes and "medicine" not in notes


def test_the_prompt_says_how_to_draft_an_activity():
    activity = SYSTEM_PROMPT.split("\n## Activity\n")[1].split("\n## ")[0]
    for field in ("what", "minutes"):
        assert f"\n- {field}: " in activity
    assert "Never estimate" in activity
    # Nothing that measures a person against a goal.
    assert "Never add steps, distance, calories" in activity


def test_an_activity_is_only_drafted_in_its_own_section():
    notes = SYSTEM_PROMPT.split("## Notes and unclear")[1].split("## Red flags")[0]
    for word in ("walk", "yoga", "gym", "exercise"):
        assert word not in notes


def _severity_words():
    table = SYSTEM_PROMPT.split("\nSeverity (")[1].split("\n\n")[0]
    words = {}
    for line in table.splitlines()[1:]:
        level, said = line.removeprefix("- ").split(": ")
        words[int(level)] = said.removeprefix("only ").split(", ")
    return words


def test_the_severity_table_has_three_levels_in_both_scripts():
    words = _severity_words()
    assert set(words) == {1, 2, 3}
    for said in words.values():
        assert any(re.search("[\u0900-\u097f]", word) for word in said)


@pytest.mark.parametrize("pain", ["pain", "दर्द"])
def test_severe_in_the_prompt_is_severe_in_the_safety_rules(pain):
    # A catalog pain symptom at 3 is a red flag when the draft is confirmed,
    # so 3 may only use words the rules already flag next to a pain word.
    # Otherwise "bahut dard", which the rules let through, would come back
    # from the drafter as a doctor reply.
    words = _severity_words()
    assert {word for word in words[3] if check(f"{word} {pain}") != "severe_pain"} == set()
    assert {word for word in words[1] + words[2] if check(f"{word} {pain}")} == set()


def test_system_prompt_names_every_red_flag():
    for key in get_args(RedFlagKey):
        assert f"- {key}: " in SYSTEM_PROMPT


def test_user_turn_gives_the_day_tracked_symptoms_and_the_reply():
    tracked = {"gas", "nausea", "bloating", "acne", "fatigue"}
    turn = user_turn("pet phool raha tha, chai pi", date(2026, 12, 8), tracked)
    assert "Date being logged: Tuesday 2026-12-08" in turn
    # Sorted, so the same person gets the same text every time.
    assert "Symptoms this person tracks: acne, bloating, fatigue, gas, nausea" in turn
    assert turn.endswith("<reply>\npet phool raha tha, chai pi\n</reply>")


def test_user_turn_with_nothing_tracked():
    turn = user_turn("all good", date(2026, 12, 8), set())
    assert "Symptoms this person tracks: none" in turn


def test_user_turn_takes_nothing_that_identifies_a_person():
    # The only way anything reaches the model is through these arguments, so
    # a new one (a user, an email) has to be a deliberate change to this test.
    assert list(inspect.signature(user_turn).parameters) == ["text", "log_date", "tracked"]


def test_reply_needs_a_red_flag_decision():
    with pytest.raises(ValidationError):
        LlmReply.model_validate({"draft": {}})


def test_reply_accepts_a_flag_or_null():
    assert LlmReply.model_validate({"red_flag": None, "draft": {}}).red_flag is None
    flagged = LlmReply.model_validate({"red_flag": "blood_in_stool", "draft": {}})
    assert flagged.red_flag == "blood_in_stool"


@pytest.mark.parametrize(
    "reply",
    [
        {"red_flag": "chest_pain", "draft": {}},  # not one of our rules
        {"red_flag": None, "draft": {}, "advice": "drink water"},  # extra field
        {"red_flag": None, "draft": {"day": {"energy": 9}}},  # draft checks still apply
    ],
)
def test_reply_refuses_bad_shapes(reply):
    with pytest.raises(ValidationError):
        LlmReply.model_validate(reply)


def test_sdk_can_turn_the_reply_into_an_api_schema():
    # Structured outputs need every object closed to extra fields. This uses
    # the SDK's own converter, so a schema it can't send fails here, not live.
    schema = anthropic.transform_schema(LlmReply)
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == {"red_flag", "draft"}
    objects = [d for d in schema["$defs"].values() if d.get("type") == "object"]
    assert objects and all(d["additionalProperties"] is False for d in objects)


def test_a_red_flag_is_still_drafted():
    # Our reply tells the person to see a doctor first; the draft lets them
    # log what they said as well, so the model mustn't leave it empty.
    flags = SYSTEM_PROMPT.split("## Red flags")[1]
    assert "empty draft" not in flags
    assert "still fill in the draft" in " ".join(flags.split())
