"""read_report, with a fake client: no test calls the real API or needs a key.
The "PDF" is a few made-up bytes, since the fake never reads it."""

import base64
import logging
from datetime import date

import anthropic
import httpx2
import pytest

from app import claude
from app.labs import extract
from app.labs.extract import ExtractionFailed, read_report
from app.labs.limits import MAX_NAME, MAX_RESULTS, MAX_UNIT, MAX_VALUE
from app.labs.prompt import SYSTEM_PROMPT, user_turn
from app.packs import ALL_MARKERS
from tests.claude_fakes import FALLBACK, THINKING, fake_client, message, text

PDF = b"%PDF-1.7 made-up lab report"
TSH = {"marker": "TSH (Ultrasensitive)", "marker_key": "tsh", "value": "4.31", "unit": "mIU/L",
       "low": "0.40", "high": "4.0", "page": 1}
GOOD = {"collected_on": "2026-12-03", "lab_name": "Made-up Labs", "results": [TSH]}


def test_a_good_reply_becomes_a_draft():
    client, _ = fake_client(message(THINKING, text(GOOD)))

    draft = read_report(PDF, client=client)

    assert (draft.collected_on, draft.lab_name) == (date(2026, 12, 3), "Made-up Labs")
    [result] = draft.results
    assert result.model_dump() == TSH


def test_request_shape():
    client, messages = fake_client(message(text(GOOD)))

    read_report(PDF, client=client)

    [call] = messages.calls
    assert call["model"] == "claude-opus-5-5"
    assert call["max_tokens"] == extract.MAX_TOKENS
    assert call["system"] == [{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}]
    assert call["messages"] == [{"role": "user", "content": user_turn(base64.b64encode(PDF).decode())}]
    assert call["output_config"] == {"effort": "high", "format": extract.OUTPUT_FORMAT}
    assert (call["betas"], call["fallbacks"]) == ([claude.FALLBACK_BETA], "default")


def test_only_the_pdf_is_sent():
    [document, ask] = user_turn("UERG")

    assert document == {"type": "document",
                        "source": {"type": "base64", "media_type": "application/pdf", "data": "UERG"}}
    assert ask == {"type": "text", "text": "Copy the results from this lab report."}


def test_the_prompt_lists_every_marker_and_asks_for_nothing_personal():
    assert all(f"- {m.key}: {m.label}" in SYSTEM_PROMPT for m in ALL_MARKERS)
    assert "Never copy the patient's name" in SYSTEM_PROMPT


def test_model_comes_from_settings_and_fallbacks_only_where_offered(monkeypatch):
    monkeypatch.setattr(extract.settings, "lab_model", "claude-haiku-5-5")
    client, messages = fake_client(message(text(GOOD)))

    read_report(PDF, client=client)

    [call] = messages.calls
    assert call["model"] == "claude-haiku-5-5"
    assert "fallbacks" not in call and "betas" not in call


def test_the_answer_after_a_fallback_is_used():
    client, _ = fake_client(message(text('{"collected_on": nu'), FALLBACK, THINKING, text(GOOD),
                                    model="claude-opus-4-8"))

    assert read_report(PDF, client=client).lab_name == "Made-up Labs"


def test_an_unknown_key_and_a_range_end_that_isnt_a_number_are_left_for_the_person():
    odd = TSH | {"marker_key": "thyroid_stimulating", "low": "<0.4", "high": " 4.0 "}
    nothing = TSH | {"marker": "Anti-TPO", "marker_key": None, "value": "<0.01", "unit": None,
                     "low": None, "high": "34", "page": 2}
    client, _ = fake_client(message(text(GOOD | {"results": [odd, nothing]})))

    first, second = read_report(PDF, client=client).results

    assert (first.marker, first.marker_key, first.low, first.high) == ("TSH (Ultrasensitive)", None, None, "4.0")
    assert (second.marker_key, second.value, second.low, second.high, second.page) == (None, "<0.01", None, "34", 2)


def test_a_report_with_no_date_lab_or_results_is_still_a_draft():
    client, _ = fake_client(message(text({"collected_on": None, "lab_name": None, "results": []})))

    draft = read_report(PDF, client=client)

    assert (draft.collected_on, draft.lab_name, draft.results) == (None, None, [])


@pytest.mark.parametrize(
    "response",
    [
        message(stop_reason="refusal", stop_details={"type": "refusal", "category": None}),
        # Only a finished reply counts, even if the text happens to parse.
        message(text(GOOD), stop_reason="refusal", stop_details={"type": "refusal", "category": "bio"}),
        message(text(GOOD), stop_reason="max_tokens"),
        message(text("not json")),
        message(text(GOOD | {"results": [TSH | {"page": 0}]})),
        message(text(GOOD | {"results": [TSH | {"value": ""}]})),
        message(text(GOOD | {"results": [TSH | {"marker": ""}]})),
        message(text(GOOD | {"results": [TSH | {"marker": "x" * (MAX_NAME + 1)}]})),
        message(text(GOOD | {"lab_name": "x" * (MAX_NAME + 1)})),
        message(text(GOOD | {"results": [TSH | {"value": "1" * (MAX_VALUE + 1)}]})),
        message(text(GOOD | {"results": [TSH | {"unit": "x" * (MAX_UNIT + 1)}]})),
        message(text(GOOD | {"results": [TSH | {"low": "1" * (MAX_VALUE + 1)}]})),
        message(text(GOOD | {"results": [TSH | {"high": "1" * (MAX_VALUE + 1)}]})),
        message(text(GOOD | {"results": [TSH] * (MAX_RESULTS + 1)})),
        message(text(GOOD | {"collected_on": "3 Dec 2026"})),
        message(text(GOOD | {"patient": "Made-up Person"})),  # nothing extra is kept
        message(text(GOOD | {"results": [TSH | {"flag": "H"}]})),
        message(THINKING),  # no text at all
    ],
    ids=["refusal", "refusal_with_text", "max_tokens", "not_json", "page_0", "no_value", "no_name",
         "long_name", "long_lab_name", "long_value", "long_unit", "long_low", "long_high", "too_many",
         "bad_date", "extra_field", "extra_result_field", "empty"],
)
def test_unusable_replies_fail(response):
    client, _ = fake_client(response)

    with pytest.raises(ExtractionFailed):
        read_report(PDF, client=client)


def test_api_errors_fail():
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    client, _ = fake_client(error=anthropic.APIConnectionError(request=request))

    with pytest.raises(ExtractionFailed, match="APIConnectionError"):
        read_report(PDF, client=client)


def test_lab_values_are_never_logged(caplog):
    caplog.set_level(logging.DEBUG, logger="app.labs.extract")
    secret = "7.77777"
    # Too long for a value, so the rejected value Pydantic would quote is the secret.
    bad = GOOD | {"results": [TSH | {"value": secret * 20}]}
    good = GOOD | {"results": [TSH | {"value": secret}]}
    for response in (message(text(bad)), message(text(good))):
        client, _ = fake_client(response)
        try:
            read_report(PDF, client=client)
        except ExtractionFailed as error:
            assert secret not in str(error)

    # Only the outcome, the model and the counts.
    assert [r.getMessage() for r in caplog.records] == [
        "reading a lab report failed: invalid draft: 1 errors",
        "read a lab report with claude-opus-5-5: 1 results, 1800 input, 1500 cached, 400 output tokens",
    ]
    assert secret not in caplog.text


def test_the_real_client_gets_the_longer_timeout(monkeypatch):
    seen = {}

    class Client:
        def with_options(self, **options):
            seen.update(options)
            return fake_client(message(text(GOOD)))[0]

    monkeypatch.setattr(extract.claude, "client", lambda: Client())

    read_report(PDF)

    assert seen == {"timeout": extract.TIMEOUT_SECONDS}
