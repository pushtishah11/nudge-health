"""Reading one lab report PDF into a draft, with Claude.

read_report() sends the PDF and returns a checked LabDraft. Anything else (an
API error, a refusal, a reply cut short, a draft that fails our checks)
raises ExtractionFailed, and the person is told it couldn't be read, so they
can type it in instead. With no API key or sign-in at all, the shared client
raises DrafterNotConfigured: a setup problem, not the person's. Nothing is
saved here.

The draft is only ever a starting point. The person checks it in the same
form as a report they type in, and saving it runs the same checks.

Lab values are health data, so they are never logged. Logs get only the
outcome, the model and token counts.
"""

import base64
import logging

import anthropic
from anthropic.types.beta import BetaMessage
from pydantic import ValidationError

from app import claude
from app.config import settings
from app.labs.prompt import SYSTEM_PROMPT, DraftResult, LabDraft, user_turn
from app.labs.ranges import plain_number
from app.packs import ALL_MARKERS

log = logging.getLogger(__name__)

# Thinking counts towards this as well as the draft. A full report of 100
# results is around 7,000 tokens of draft. Kept under the point (about
# 21,000) where the SDK insists on streaming.
MAX_TOKENS = 16000
# Reading a long report takes far longer than drafting a chat reply.
TIMEOUT_SECONDS = 180
# Copying numbers from a table has to be exact, so it thinks harder than the
# chat drafter's medium. Written out so a model change doesn't change it.
EFFORT = "high"

OUTPUT_FORMAT = {"type": "json_schema", "schema": anthropic.transform_schema(LabDraft)}

MARKER_KEYS = frozenset(m.key for m in ALL_MARKERS)


class ExtractionFailed(Exception):
    """No usable draft came back. The message says why, without any lab values."""


def read_report(pdf: bytes, *, client: anthropic.Anthropic | None = None) -> LabDraft:
    """Read one PDF. Tests pass a fake `client`; everything else uses the real one."""
    client = client or claude.client().with_options(timeout=TIMEOUT_SECONDS)
    model = settings.lab_model
    try:
        response = client.beta.messages.create(
            model=model,
            max_tokens=MAX_TOKENS,
            # The system prompt is the same for every report, so it is cached.
            system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user_turn(base64.b64encode(pdf).decode("ascii"))}],
            output_config={"effort": EFFORT, "format": OUTPUT_FORMAT},
            **claude.fallback_options(model),
        )
    except anthropic.APIError as error:
        # The type is enough to tell what went wrong; the error's own text
        # could quote the request.
        raise _failed(f"api error: {type(error).__name__}") from None

    if response.stop_reason != "end_turn":
        category = response.stop_details.category if response.stop_details else None
        raise _failed(f"stopped: {response.stop_reason}, category {category}")

    try:
        draft = LabDraft.model_validate_json(claude.final_text(response))
    except ValidationError as error:
        # A ValidationError's text quotes the values it rejected, so log only
        # how many there were.
        raise _failed(f"invalid draft: {error.error_count()} errors") from None

    _log_usage(response, len(draft.results))
    return draft.model_copy(update={"results": [_tidy(r) for r in draft.results]})


def _tidy(result: DraftResult) -> DraftResult:
    """Make a result fit the form it's checked in, without guessing: a key we
    don't have is emptied (its name stays, so the person can pick), and so is
    a range end that isn't a plain number, for the person to fill in."""
    return result.model_copy(update={
        "marker_key": result.marker_key if result.marker_key in MARKER_KEYS else None,
        "low": _plain(result.low),
        "high": _plain(result.high),
    })


def _plain(end: str | None) -> str | None:
    return end.strip() if end is not None and plain_number(end) is not None else None


def _failed(reason: str) -> ExtractionFailed:
    log.warning("reading a lab report failed: %s", reason)
    return ExtractionFailed(reason)


def _log_usage(response: BetaMessage, results: int) -> None:
    usage = response.usage
    log.info(
        "read a lab report with %s: %d results, %d input, %d cached, %d output tokens",
        response.model,
        results,
        usage.input_tokens,
        usage.cache_read_input_tokens or 0,
        usage.output_tokens,
    )
