"""make_draft, with a fake client: no test calls the real API or needs a key.

The fake returns real SDK response objects, so these tests read responses
the same way production code does.
"""

import json
import logging
from datetime import date
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from anthropic.types.beta import BetaMessage
from pydantic import SecretStr

from app.chat import parse
from app.chat.parse import DrafterNotConfigured, DraftingFailed, make_draft
from app.chat.prompt import SYSTEM_PROMPT, user_turn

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


class FakeMessages:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.calls = response, error, []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.response


def fake_client(response=None, error=None):
    messages = FakeMessages(response, error)
    return SimpleNamespace(beta=SimpleNamespace(messages=messages)), messages


def message(*content, stop_reason="end_turn", stop_details=None, model="claude-opus-5-5"):
    return BetaMessage.model_validate(
        {
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "model": model,
            "stop_reason": stop_reason,
            "stop_details": stop_details,
            "stop_sequence": None,
            "usage": {"input_tokens": 1800, "output_tokens": 400, "cache_read_input_tokens": 1500},
            "content": list(content),
        }
    )


def text(value):
    return {"type": "text", "text": value if isinstance(value, str) else json.dumps(value)}


THINKING = {"type": "thinking", "thinking": "", "signature": "sig"}
FALLBACK = {
    "type": "fallback",
    "from": {"model": "claude-opus-5-5"},
    "to": {"model": "claude-opus-4-8"},
    "trigger": {"type": "refusal"},
}


def test_good_reply_becomes_a_draft():
    client, _ = fake_client(message(THINKING, text(GOOD)))
    reply = make_draft(TEXT, DAY, {"bloating"}, client=client)
    assert reply.red_flag is None
    assert reply.draft.day.energy == 2
    assert reply.draft.symptoms[0].symptom_key == "bloating"
    assert reply.draft.meals[0].tags == ["legumes"]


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
    assert call["betas"] == [parse.FALLBACK_BETA]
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
        message(text('{"red_flag": null, "dra'), stop_reason="max_tokens"),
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


@pytest.fixture
def no_sign_in(monkeypatch, tmp_path):
    """A machine with no key and no `ant auth login` profile, whatever this one has."""
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE", "ANTHROPIC_CONFIG_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(parse.settings, "anthropic_api_key", None)
    parse._default_client.cache_clear()
    yield
    parse._default_client.cache_clear()


def test_no_credentials_is_a_setup_error_before_any_request(no_sign_in):
    with pytest.raises(DrafterNotConfigured):
        make_draft(TEXT, DAY, set())


def test_a_missing_profile_is_a_setup_error(no_sign_in, monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path / "nowhere"))
    with pytest.raises(DrafterNotConfigured):
        make_draft(TEXT, DAY, set())


def test_the_key_from_settings_is_used(no_sign_in, monkeypatch):
    monkeypatch.setattr(parse.settings, "anthropic_api_key", SecretStr("sk-made-up"))
    assert parse._default_client().api_key == "sk-made-up"
