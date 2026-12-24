"""Settings, read from environment variables or the .env file.

If a required setting is missing, the app refuses to start and names it,
instead of failing later with a confusing error.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    # Where Postgres lives, e.g. postgresql+psycopg://user:password@localhost:5433/nudge
    database_url: str


settings = Settings()
