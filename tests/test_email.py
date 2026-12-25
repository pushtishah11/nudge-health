"""Sending the sign-in link with the console backend."""

import pytest

from app.config import settings
from app.email import send_sign_in_link

LINK = "http://localhost:3000/sign-in?token=made-up-token"


def test_in_development_the_link_is_printed(capsys):
    send_sign_in_link("made-up@example.com", LINK)

    printed = capsys.readouterr().out
    assert "made-up@example.com" in printed
    assert LINK in printed


def test_outside_development_the_console_backend_refuses(capsys, monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")

    with pytest.raises(RuntimeError, match="only runs in development"):
        send_sign_in_link("made-up@example.com", LINK)
    assert capsys.readouterr().out == ""  # the link never reached the console
