"""Turning one check-in reply into a draft, with Claude.

make_draft() sends the reply and returns an LlmReply: a checked Draft, plus a
red flag if the model saw one. Anything else (an API error, a refusal, a
reply cut short, a draft that fails our checks) raises DraftingFailed, and
the caller asks the person to say it another way. If no API key or sign-in
is set up at all, it raises DrafterNotConfigured instead: that is a setup
problem to fix, not something the person can fix by rephrasing. Nothing is
saved here.

This is a backup to the safety rules, not a replacement: the caller runs
app/safety/red_flags.py on the raw text first, and confirm.py checks the
draft again before anything is written.

Message text and drafts are health data, so they are never logged. Logs get
only the outcome, the model and token counts.
"""

import logging
from datetime import date
from functools import cache

import anthropic
from anthropic.types.beta import BetaMessage
from pydantic import ValidationError

from app.chat.draft import Draft, DraftSymptom
from app.chat.prompt import SYSTEM_PROMPT, LlmReply, user_turn
from app.config import settings
from app.packs import ALL_SYMPTOMS

log = logging.getLogger(__name__)

# Thinking counts towards this as well as the draft itself. A short reply's
# draft is a few hundred tokens; this leaves plenty of room to think.
MAX_TOKENS = 8000
# A chat reply should come back quickly. The SDK retries twice on network
# errors and overloads, each with this limit.
TIMEOUT_SECONDS = 60
# medium is Opus 5.5's default; written out so a model change doesn't
# silently change how hard it thinks.
EFFORT = "medium"

# If the model declines a request, the API re-runs it on another model in the
# same call ("default" picks one by the reason for declining). Only these
# models offer it, so it is sent only for them.
FALLBACK_BETA = "server-side-fallback-2026-07-01"
FALLBACK_MODELS = frozenset(
    {"claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1"}
)

# The API wants every object closed to extra fields and has no grammar for
# limits like "1 to 5", so the SDK rewrites the schema; we still check those
# limits ourselves when reading the reply.
OUTPUT_FORMAT = {"type": "json_schema", "schema": anthropic.transform_schema(LlmReply)}

CATALOG_KEYS = frozenset(s.key for s in ALL_SYMPTOMS)


class DraftingFailed(Exception):
    """No usable draft came back. The message says why, without any health data."""


class DrafterNotConfigured(Exception):
    """No Claude API key or `ant auth login` sign-in was found."""


def make_draft(
    text: str,
    log_date: date,
    tracked: set[str],
    *,
    client: anthropic.Anthropic | None = None,
) -> LlmReply:
    """Draft one reply. `tracked` is the symptom keys this person tracks on
    log_date. Tests pass a fake `client`; everything else uses the real one."""
    client = client or _default_client()
    model = settings.drafter_model
    fallback = {"betas": [FALLBACK_BETA], "fallbacks": "default"} if model in FALLBACK_MODELS else {}
    try:
        response = client.beta.messages.create(
            model=model,
            max_tokens=MAX_TOKENS,
            # The system prompt is the same for every message, so it is cached.
            system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user_turn(text, log_date, tracked)}],
            output_config={"effort": EFFORT, "format": OUTPUT_FORMAT},
            **fallback,
        )
    except anthropic.APIError as error:
        # The type is enough to tell what went wrong; the error's own text
        # could quote the request.
        raise _failed(f"api error: {type(error).__name__}") from None

    if response.stop_reason != "end_turn":
        # A refusal or a reply cut off at max_tokens is incomplete JSON at best.
        category = response.stop_details.category if response.stop_details else None
        raise _failed(f"stopped: {response.stop_reason}, category {category}")

    try:
        reply = LlmReply.model_validate_json(_final_text(response))
    except ValidationError as error:
        # A ValidationError's text quotes the values it rejected, so log only
        # how many there were.
        raise _failed(f"invalid draft: {error.error_count()} errors") from None

    _log_usage(response)
    return reply.model_copy(update={"draft": _unknown_keys_as_text(reply.draft)})


@cache
def _default_client() -> anthropic.Anthropic:
    # With no key set, the SDK uses an `ant auth login` sign-in instead.
    # A failure isn't cached, so signing in works without a restart.
    key = settings.anthropic_api_key
    try:
        client = anthropic.Anthropic(
            api_key=key.get_secret_value() if key else None, timeout=TIMEOUT_SECONDS
        )
    except anthropic.CredentialsError as error:  # e.g. a sign-in profile that's missing
        raise DrafterNotConfigured(str(error)) from None
    # Without this check, the SDK only notices at the first request, and with
    # a TypeError rather than one of its API errors.
    if client.api_key is None and client.auth_token is None and client.credentials is None:
        raise DrafterNotConfigured("no Claude API key or `ant auth login` sign-in found")
    return client


def _final_text(response: BetaMessage) -> str:
    # After a fallback, content can hold a declined model's partial output,
    # then a fallback block, then the answer. Only text after the last
    # fallback block belongs to the model that answered.
    blocks = response.content
    starts = [i + 1 for i, block in enumerate(blocks) if block.type == "fallback"]
    answer = blocks[starts[-1]:] if starts else blocks
    return "".join(block.text for block in answer if block.type == "text")


def _unknown_keys_as_text(draft: Draft) -> Draft:
    """A symptom key the catalog doesn't have becomes free text, so the person
    sees it on the confirm screen instead of the confirm being refused."""
    symptoms = [
        s if s.symptom_key is None or s.symptom_key in CATALOG_KEYS
        else DraftSymptom(
            other_text=s.symptom_key.replace("_", " "),
            severity=s.severity,
            part_of_day=s.part_of_day,
            clock_time=s.clock_time,
        )
        for s in draft.symptoms
    ]
    return draft.model_copy(update={"symptoms": symptoms})


def _failed(reason: str) -> DraftingFailed:
    log.warning("drafting failed: %s", reason)
    return DraftingFailed(reason)


def _log_usage(response: BetaMessage) -> None:
    usage = response.usage
    log.info(
        "drafted with %s: %d input, %d cached, %d output tokens",
        response.model,
        usage.input_tokens,
        usage.cache_read_input_tokens or 0,
        usage.output_tokens,
    )
