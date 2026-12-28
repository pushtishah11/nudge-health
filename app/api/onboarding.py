"""Finishing setup after signing in: POST /onboarding.

Consent is recorded here, not on the sign-up form, because only now do we
know the person agreeing owns the email address. It can only happen once;
changing packs or symptoms later goes through /settings.
"""

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.auth import UserOut
from app.api.deps import SessionDep, SignedInUser
from app.api.settings import NudgeTime, as_time
from app.models import User
from app.models.people import PackStatus
from app.users.choices import ChoiceError, PackChoice
from app.users.onboarding import AlreadySetUp, complete_onboarding

router = APIRouter(tags=["onboarding"])


class PackChoiceIn(BaseModel):
    key: str
    status: PackStatus  # diagnosed or suspected


class OnboardingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Must be exactly true: anything else is refused before any code runs.
    consent: Literal[True]
    name: str | None = Field(default=None, max_length=100)
    timezone: str = Field(max_length=64)
    # Asked at setup, so they're chosen, never switched on for the person.
    nudge_on: bool
    nudge_at: NudgeTime
    packs: list[PackChoiceIn] = []
    # Any catalog symptom, not only those in the chosen packs.
    symptoms: list[str] = Field(default=[], max_length=100)


@router.post("/onboarding", response_model=UserOut)
def onboard(body: OnboardingIn, user: SignedInUser, session: SessionDep) -> User:
    try:
        complete_onboarding(
            session,
            user,
            timezone=body.timezone,
            packs=[PackChoice(key=p.key, status=p.status) for p in body.packs],
            symptom_keys=body.symptoms,
            name=body.name,
            now=datetime.now(UTC),
            nudge_on=body.nudge_on,
            nudge_at=as_time(body.nudge_at),
        )
    except AlreadySetUp:
        raise HTTPException(status.HTTP_409_CONFLICT, "Setup is already done") from None
    except ChoiceError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
    session.commit()
    return user
