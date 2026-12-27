"""A fake Claude client for tests, so no test calls the real API or needs a
key. It returns the SDK's real response objects, so tests read responses
the same way production code does. Used by both drafters' tests."""

import json
from types import SimpleNamespace

from anthropic.types.beta import BetaMessage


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
