"""Settings, read from environment variables or the .env file.

If a required setting is missing, the app refuses to start and names it,
instead of failing later with a confusing error.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    # Where Postgres lives, e.g. postgresql+psycopg://user:password@localhost:5433/nudge
    database_url: str

    # Lets a request say who it is with an X-Dev-User-Id header, until real
    # sign-in exists. Off unless set, so a server that forgets this setting
    # refuses every request instead of trusting the header. Never turn it on
    # anywhere real people's data lives.
    allow_dev_auth: bool = False


settings = Settings()
