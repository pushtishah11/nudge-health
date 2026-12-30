"""Settings, read from environment variables or the .env file.

If a required setting is missing, the app refuses to start and names it,
instead of failing later with a confusing error.
"""

from pathlib import Path
from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    # Where Postgres lives, e.g. postgresql+psycopg://user:password@localhost:5433/nudge
    database_url: str

    # Where the app is running. Defaults to production, the safe choice: things
    # meant only for a developer's machine (like printing sign-in links) refuse
    # to run unless this is explicitly "development".
    environment: Literal["development", "production"] = "production"

    # How emails are sent. "console" prints them, for local development only.
    # A real provider gets added here before launch.
    email_backend: Literal["console"] = "console"

    # The dashboard's address. Sign-in links point at its sign-in page.
    frontend_url: str = "http://localhost:3000"

    # The key for the Claude API, which turns replies into drafts. Optional: on a
    # developer's machine the SDK can use an `ant auth login` sign-in instead.
    # SecretStr keeps it out of logs and error messages.
    anthropic_api_key: SecretStr | None = None

    # Which Claude model drafts replies. A setting, so switching models is a
    # one-line change with no code edits.
    drafter_model: str = "claude-opus-5-5"

    # Which Claude model reads lab report PDFs into drafts.
    lab_model: str = "claude-opus-5-5"

    # The folder uploaded lab report PDFs are kept in. Kept out of git.
    lab_files_dir: Path = Path("lab_files")

    # Scrambles each network's address before it's stored for the sign-in
    # limit, so a copy of the database can't be read back into addresses.
    # Any long random text, e.g. from `python -c "import secrets;
    # print(secrets.token_hex(32))"`. Required outside development.
    network_key: SecretStr | None = None

    @model_validator(mode="after")
    def _network_key_outside_development(self) -> "Settings":
        if self.environment != "development" and self.network_key is None:
            raise ValueError("NETWORK_KEY must be set outside development")
        return self


settings = Settings()
