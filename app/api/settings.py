"""What a person chose, after setup: GET /settings and PUT /settings.

PUT replaces the whole set, as the settings page shows it, and the server
works out what changed (app/users/settings.py). A symptom added starts
today, or tomorrow if today already has a check-in; one taken off stops
from tomorrow. The answer is the settings as they now are.

The nudge's time is "HH:MM" on a 24-hour clock, in the person's own time
zone, here and in setup (NudgeTime), so both take exactly the same.
"""

from datetime import UTC, datetime, time
from typing import Annotated

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.deps import CurrentUser, SessionDep
from app.models.people import PackStatus
from app.users.choices import ChoiceError, PackChoice
from app.users.settings import Settings, change_settings, read_settings

router = APIRouter(tags=["settings"])


# "21:00": hours and minutes, nothing else, so a time can't be read two ways.
NudgeTime = Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$", examples=["21:00"])]


def as_time(clock: str) -> time:
    return time.fromisoformat(clock)


def as_clock(at: time) -> str:
    return at.strftime("%H:%M")


class PackChoiceModel(BaseModel):
    key: str
    status: PackStatus  # diagnosed or suspected


class SettingsOut(BaseModel):
    name: str | None
    timezone: str
    # Whether Nudge asks how the day was each evening, and when. The time is
    # kept while it's off, so turning it back on keeps it.
    nudge_on: bool
    nudge_at: NudgeTime
    packs: list[PackChoiceModel]
    symptoms: list[str]


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Blank is no name.
    name: str | None = Field(max_length=100)
    timezone: str = Field(max_length=64)
    nudge_on: bool
    nudge_at: NudgeTime
    packs: list[PackChoiceModel] = Field(max_length=20)
    # Any catalog symptom, not only those in the chosen packs.
    symptoms: list[str] = Field(max_length=100)

    @field_validator("name")
    @classmethod
    def _blank_is_none(cls, name: str | None) -> str | None:
        return (name or "").strip() or None


def _out(settings: Settings) -> SettingsOut:
    return SettingsOut(
        name=settings.name,
        timezone=settings.timezone,
        nudge_on=settings.nudge_on,
        nudge_at=as_clock(settings.nudge_at),
        packs=[PackChoiceModel(key=p.key, status=p.status) for p in settings.packs],
        symptoms=settings.symptoms,
    )


@router.get("/settings", response_model=SettingsOut)
def get_settings(user: CurrentUser, session: SessionDep) -> SettingsOut:
    return _out(read_settings(session, user))


@router.put("/settings", response_model=SettingsOut)
def put_settings(body: SettingsIn, user: CurrentUser, session: SessionDep) -> SettingsOut:
    try:
        change_settings(
            session,
            user,
            name=body.name,
            timezone=body.timezone,
            nudge_on=body.nudge_on,
            nudge_at=as_time(body.nudge_at),
            packs=[PackChoice(key=p.key, status=p.status) for p in body.packs],
            symptom_keys=body.symptoms,
            now=datetime.now(UTC),
        )
    except ChoiceError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
    session.commit()
    return _out(read_settings(session, user))
