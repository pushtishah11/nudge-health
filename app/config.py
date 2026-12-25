"""Settings, read from environment variables or the .env file.

If a required setting is missing, the app refuses to start and names it,
instead of failing later with a confusing error.
"""

from typing import Literal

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


settings = Settings()
