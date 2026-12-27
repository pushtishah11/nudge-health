"""The shared Claude client: credentials are found, or it's a setup error
before any request is made. No test calls the real API."""

import pytest
from pydantic import SecretStr

from app import claude
from app.claude import DrafterNotConfigured
from tests.claude_fakes import FALLBACK, THINKING, message, text


@pytest.fixture
def no_sign_in(monkeypatch, tmp_path):
    """A machine with no key and no `ant auth login` profile, whatever this one has."""
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE", "ANTHROPIC_CONFIG_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(claude.settings, "anthropic_api_key", None)
    claude.client.cache_clear()
    yield
    claude.client.cache_clear()


def test_no_credentials_is_a_setup_error_before_any_request(no_sign_in):
    with pytest.raises(DrafterNotConfigured):
        claude.client()


def test_a_missing_profile_is_a_setup_error(no_sign_in, monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path / "nowhere"))
    with pytest.raises(DrafterNotConfigured):
        claude.client()


def test_the_key_from_settings_is_used_with_the_time_limit(no_sign_in, monkeypatch):
    monkeypatch.setattr(claude.settings, "anthropic_api_key", SecretStr("sk-made-up"))
    made = claude.client()
    assert (made.api_key, made.timeout) == ("sk-made-up", claude.TIMEOUT_SECONDS)


def test_fallbacks_only_for_models_that_offer_them():
    assert claude.fallback_options("claude-opus-5-5") == {"betas": [claude.FALLBACK_BETA], "fallbacks": "default"}
    assert claude.fallback_options("claude-haiku-5-5") == {}


def test_only_text_after_the_last_fallback_is_read():
    # Each declining model's partial text comes before its fallback block.
    second = FALLBACK | {"from": {"model": "claude-opus-4-8"}, "to": {"model": "claude-opus-4-7"}}
    response = message(text("first"), FALLBACK, text("second"), second, THINKING, text("an"), text("swer"))
    assert claude.final_text(response) == "answer"


def test_with_no_fallback_all_the_text_is_read():
    assert claude.final_text(message(THINKING, text("an"), text("swer"))) == "answer"
