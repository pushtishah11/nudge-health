"""make_draft, with a fake client: no test calls the real API or needs a key.

The fake returns real SDK response objects, so these tests read responses
the same way production code does.
"""

import logging
from datetime import date

import anthropic
import httpx2
import pytest

from app import claude
from app.chat import parse
from app.chat.parse import DraftingFailed, make_draft
from app.chat.prompt import SYSTEM_PROMPT, user_turn
from tests.claude_fakes import FALLBACK, THINKING, fake_client, message, text

DAY = date(2026, 12, 8)
TEXT = "pet phool raha tha after lunch, rajma chawal khaya"
GOOD = {
    "red_flag": None,
    "draft": {
        "day": {"energy": 2},
        "symptoms": [{"symptom_key": "bloating", "part_of_day": "afternoon"}],
        "meals": [{"description": "rajma chawal", "tags": ["legumes"]}],
    },
}


def test_good_reply_becomes_a_draft():
    client, _ = fake_client(message(THINKING, text(GOOD)))
    reply = make_draft(TEXT, DAY, {"bloating"}, client=client)
    assert reply.red_flag is None
    assert reply.draft.day.energy == 2
    assert reply.draft.symptoms[0].symptom_key == "bloating"
    assert reply.draft.meals[0].tags == ["legumes"]


def test_a_period_comes_through_and_the_schema_offers_it():
    said = {"red_flag": None, "draft": {"period": "started", "symptoms": [{"symptom_key": "period_cramps"}]}}
    client, messages = fake_client(message(text(said)))

    reply = make_draft("periods aa gaye, cramps bhi", DAY, {"period_cramps"}, client=client)

    assert reply.draft.period == "started"
    [call] = messages.calls
    period = call["output_config"]["format"]["schema"]["$defs"]["Draft"]["properties"]["period"]
    assert "started" in str(period) and "ended" in str(period)


def test_a_medicine_id_from_the_model_is_never_kept():
    # It never sees the person's medicines, so any id it gives is made up.
    made_up = {"red_flag": None, "draft": {"doses": [
        {"said": "Thyronorm", "taken": True, "medication_id": "00000000-0000-0000-0000-000000000001"},
    ]}}
    client, _ = fake_client(message(text(made_up)))

    reply = make_draft("took my Thyronorm", DAY, set(), client=client)

    [dose] = reply.draft.doses
    assert (dose.said, dose.taken, dose.medication_id) == ("Thyronorm", True, None)


def test_activities_from_the_model_are_kept_as_given():
    drafted = {"red_flag": None, "draft": {"activities": [
        {"what": "evening walk", "minutes": 30, "part_of_day": "evening"},
        {"what": "yoga"},
    ]}}
    client, _ = fake_client(message(text(drafted)))

    reply = make_draft("30 min evening walk, and some yoga", DAY, set(), client=client)

    assert [(a.what, a.minutes, a.part_of_day) for a in reply.draft.activities] == [
        ("evening walk", 30, "evening"), ("yoga", None, None),
    ]


def test_a_draft_with_an_activity_the_checks_refuse_fails():
    # Zero minutes fails the Draft checks, as any bad shape does.
    drafted = {"red_flag": None, "draft": {"activities": [{"what": "walk", "minutes": 0}]}}
    client, _ = fake_client(message(text(drafted)))

    with pytest.raises(DraftingFailed):
        make_draft("walked", DAY, set(), client=client)


def test_request_shape():
    client, messages = fake_client(message(text(GOOD)))
    make_draft(TEXT, DAY, {"bloating"}, client=client)
    [call] = messages.calls
    assert call["model"] == "claude-opus-5-5"
    assert call["system"] == [
        {"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}
    ]
    assert call["messages"] == [{"role": "user", "content": user_turn(TEXT, DAY, {"bloating"})}]
    assert call["output_config"] == {"effort": "medium", "format": parse.OUTPUT_FORMAT}
    assert call["betas"] == [claude.FALLBACK_BETA]
    assert call["fallbacks"] == "default"


def test_model_comes_from_settings_and_fallbacks_only_where_offered(monkeypatch):
    monkeypatch.setattr(parse.settings, "drafter_model", "claude-haiku-5-5")
    client, messages = fake_client(message(text(GOOD)))
    make_draft(TEXT, DAY, set(), client=client)
    [call] = messages.calls
    assert call["model"] == "claude-haiku-5-5"
    assert "fallbacks" not in call and "betas" not in call


def test_red_flag_comes_through():
    client, _ = fake_client(message(text({"red_flag": "blood_in_stool", "draft": {}})))
    assert make_draft("kuch laal sa dikha", DAY, set(), client=client).red_flag == "blood_in_stool"


def test_answer_after_a_fallback_is_used():
    # The declined model's partial output comes before the fallback block.
    client, _ = fake_client(
        message(text('{"red_flag": nu'), FALLBACK, THINKING, text(GOOD), model="claude-opus-4-8")
    )
    assert make_draft(TEXT, DAY, set(), client=client).draft.day.energy == 2


def test_unknown_symptom_key_becomes_free_text():
    reply = {
        "red_flag": None,
        "draft": {
            "symptoms": [
                {"symptom_key": "joint_pain", "severity": 2, "part_of_day": "morning"},
                {"symptom_key": "gas"},
            ]
        },
    }
    client, _ = fake_client(message(text(reply)))
    unknown, known = make_draft(TEXT, DAY, set(), client=client).draft.symptoms
    assert unknown.symptom_key is None
    assert unknown.other_text == "joint pain"
    assert (unknown.severity, unknown.part_of_day) == (2, "morning")
    assert known.symptom_key == "gas"


@pytest.mark.parametrize(
    "response",
    [
        message(stop_reason="refusal", stop_details={"type": "refusal", "category": None}),
        # Only a finished reply counts, even if the text happens to parse.
        message(text(GOOD), stop_reason="refusal", stop_details={"type": "refusal", "category": "bio"}),
        message(text(GOOD), stop_reason="max_tokens"),
        message(text("not json")),
        message(text({"red_flag": None, "draft": {"day": {"energy": 9}}})),  # fails our checks
        message(text({"red_flag": "chest_pain", "draft": {}})),  # not one of our flags
        message(THINKING),  # no text at all
    ],
    ids=["refusal", "refusal_with_text", "max_tokens", "not_json", "out_of_range", "unknown_flag", "empty"],
)
def test_unusable_replies_fail(response):
    client, _ = fake_client(response)
    with pytest.raises(DraftingFailed):
        make_draft(TEXT, DAY, set(), client=client)


def test_api_errors_fail():
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    client, _ = fake_client(error=anthropic.APIConnectionError(request=request))
    with pytest.raises(DraftingFailed, match="APIConnectionError"):
        make_draft(TEXT, DAY, set(), client=client)


def test_health_data_is_never_logged(caplog):
    caplog.set_level(logging.DEBUG, logger="app.chat.parse")
    secret = "pet dard 7 baar"
    # Too long for notes, so the rejected value Pydantic would quote is the secret.
    bad = {"red_flag": None, "draft": {"day": {"notes": secret * 200}}}
    good = {"red_flag": None, "draft": {"day": {"notes": secret}}}
    for response in (message(text(bad)), message(text(good))):
        client, _ = fake_client(response)
        try:
            make_draft(secret, DAY, set(), client=client)
        except DraftingFailed as error:
            assert secret not in str(error)
    assert caplog.records  # something was logged...
    assert secret not in caplog.text  # ...but never the message or the draft
