"""The Claude client, and reading its replies, shared by both drafters: the
message drafter (app/chat/parse.py) and the lab report reader (app/labs).

Each drafter builds its own request and checks its own reply. What's here is
what they must do the same way: find credentials, opt into fallbacks where a
model offers them, and read only the answering model's text.
"""

from functools import cache

import anthropic
from anthropic.types.beta import BetaMessage

from app.config import settings

# The SDK retries twice on network errors and overloads, each with this limit.
# A drafter that needs longer asks for it with client().with_options(timeout=...).
TIMEOUT_SECONDS = 60

# If the model declines a request, the API re-runs it on another model in the
# same call ("default" picks one by the reason for declining). Only these
# models offer it, so it is sent only for them.
FALLBACK_BETA = "server-side-fallback-2026-07-01"
FALLBACK_MODELS = frozenset(
    {"claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1"}
)


class DrafterNotConfigured(Exception):
    """No Claude API key or `ant auth login` sign-in was found."""


@cache
def client() -> anthropic.Anthropic:
    # With no key set, the SDK uses an `ant auth login` sign-in instead.
    # A failure isn't cached, so signing in works without a restart.
    key = settings.anthropic_api_key
    try:
        made = anthropic.Anthropic(
            api_key=key.get_secret_value() if key else None, timeout=TIMEOUT_SECONDS
        )
    except anthropic.CredentialsError as error:  # e.g. a sign-in profile that's missing
        raise DrafterNotConfigured(str(error)) from None
    # Without this check, the SDK only notices at the first request, and with
    # a TypeError rather than one of its API errors.
    if made.api_key is None and made.auth_token is None and made.credentials is None:
        raise DrafterNotConfigured("no Claude API key or `ant auth login` sign-in found")
    return made


def fallback_options(model: str) -> dict:
    """The request options that turn on fallbacks, for models that offer them."""
    return {"betas": [FALLBACK_BETA], "fallbacks": "default"} if model in FALLBACK_MODELS else {}


def final_text(response: BetaMessage) -> str:
    # After a fallback, content can hold a declined model's partial output,
    # then a fallback block, then the answer. Only text after the last
    # fallback block belongs to the model that answered.
    blocks = response.content
    starts = [i + 1 for i, block in enumerate(blocks) if block.type == "fallback"]
    answer = blocks[starts[-1]:] if starts else blocks
    return "".join(block.text for block in answer if block.type == "text")
