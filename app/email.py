"""Sending emails: the sign-in link, and the link that deletes an account.

Callers don't know how emails go out; the EMAIL_BACKEND setting decides. The
console backend prints them, which is enough to sign in on your own machine.
A real provider is added as another backend before launch, without changing
any caller.
"""

from app.config import settings


def send_sign_in_link(email: str, link: str) -> None:
    _send(email, "Sign-in link", link)


def send_delete_link(email: str, link: str) -> None:
    _send(email, "Use this link to delete your Nudge account", link)


def _send(email: str, what: str, link: str) -> None:
    if settings.email_backend == "console":
        _print_to_console(email, what, link)
    else:
        raise RuntimeError(f"Unknown email backend: {settings.email_backend}")


def _print_to_console(email: str, what: str, link: str) -> None:
    # A link works like a password for 15 minutes, so printing it is only
    # acceptable on a developer's machine.
    if settings.environment != "development":
        raise RuntimeError("The console email backend only runs in development")
    print(f"\n{what} for {email}:\n{link}\n", flush=True)
