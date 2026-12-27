"""The local try-the-drafter command. make_draft is replaced by a fake, so no
test calls the API."""

import json
from datetime import date

import pytest

from app.chat import try_draft
from app.chat.parse import DraftingFailed
from app.claude import DrafterNotConfigured
from app.chat.prompt import LlmReply
from app.config import settings


@pytest.fixture
def drafted(monkeypatch):
    """Records each make_draft call and returns `drafted.reply`."""
    monkeypatch.setattr(settings, "environment", "development")

    class Fake:
        def __init__(self):
            self.calls = []
            self.reply = LlmReply.model_validate({"red_flag": None, "draft": {"day": {"energy": 2}}})
            self.error = None

        def __call__(self, text, log_date, tracked):
            self.calls.append((text, log_date, tracked))
            if self.error:
                raise self.error
            return self.reply

    fake = Fake()
    monkeypatch.setattr(try_draft, "make_draft", fake)
    return fake


def test_refuses_outside_development(drafted, monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")
    with pytest.raises(SystemExit, match="only runs in development"):
        try_draft.main(["thaka hua tha"])
    assert drafted.calls == []


def test_prints_the_draft(drafted, capsys):
    try_draft.main(["thaka hua tha", "--date", "2026-12-08", "--track", "gas", "bloating"])
    assert drafted.calls == [("thaka hua tha", date(2026, 12, 8), {"gas", "bloating"})]
    assert json.loads(capsys.readouterr().out) == {"day": {"energy": 2}}


def test_safety_rules_stop_it_before_the_api(drafted, capsys):
    try_draft.main(["potty mein khoon tha"])
    assert drafted.calls == []
    assert "blood_in_stool" in capsys.readouterr().out


def test_shows_the_model_flag(drafted, capsys):
    drafted.reply = LlmReply.model_validate({"red_flag": "weight_loss", "draft": {}})
    try_draft.main(["kapde dheele ho gaye"])
    assert "The model flagged it: weight_loss" in capsys.readouterr().out


def test_shows_when_confirming_would_flag(drafted, capsys):
    drafted.reply = LlmReply.model_validate(
        {"red_flag": None, "draft": {"symptoms": [{"symptom_key": "stomach_pain", "severity": 3}]}}
    )
    try_draft.main(["pet mein dard"])
    assert "Confirming would flag it: severe_pain" in capsys.readouterr().out


def test_unknown_tracked_key_is_refused(drafted):
    with pytest.raises(SystemExit, match="Unknown symptom keys"):
        try_draft.main(["theek tha", "--track", "sneezing"])
    assert drafted.calls == []


def test_failed_drafting_says_why(drafted):
    drafted.error = DraftingFailed("stopped: refusal, category None")
    with pytest.raises(SystemExit, match="No draft: stopped: refusal"):
        try_draft.main(["theek tha"])


def test_missing_setup_says_how_to_sign_in(drafted):
    drafted.error = DrafterNotConfigured("no Claude API key or `ant auth login` sign-in found")
    with pytest.raises(SystemExit, match="ant auth login"):
        try_draft.main(["theek tha"])
