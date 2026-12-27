"""The draft: what we think a check-in reply said, before the user confirms it.

The LLM fills one in from a message, and it is stored in messages.parsed.
The user can edit it on the confirm screen, then confirm.py writes it to the
real tables. Every field is checked here, so a bad draft, whether from the
LLM or from an edited request, never reaches the database.

Things that need the database (is this symptom key in the catalog?) are
checked when the draft is confirmed, not here.

To store a draft: draft.model_dump(mode="json"). To read one back:
Draft.model_validate(message.parsed).
"""

import uuid
from datetime import time
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator, model_validator

from app.models.moments import PartOfDay
from app.packs import MealTag

SYMPTOM_KEY = r"^[a-z]+(_[a-z]+)*$"
# What a draft can say about a period on its day.
PeriodSaid = Literal["started", "ended"]


class _Strict(BaseModel):
    # A misspelt or unexpected field ("red_flag", "moood") is refused, not dropped.
    model_config = ConfigDict(extra="forbid")


class _Timed(_Strict):
    """When something happened, only as precisely as the user said it."""

    part_of_day: PartOfDay | None = None
    # A clock time the user actually gave ("at 8pm"), in their own local time.
    clock_time: time | None = None

    @field_validator("clock_time")
    @classmethod
    def _local_time_only(cls, value: time | None) -> time | None:
        if value is not None and value.tzinfo is not None:
            raise ValueError("a clock time is local to the user, without a timezone")
        return value

    @model_validator(mode="after")
    def _one_kind_of_time(self):
        # An exact time already says the part of the day, as in the tables.
        if self.part_of_day is not None and self.clock_time is not None:
            raise ValueError("give a part of the day or a clock time, not both")
        return self


class DraftDay(_Strict):
    """How the day went. Left out means not reported, which is not the same as low."""

    energy: int | None = Field(default=None, ge=1, le=5)
    mood: int | None = Field(default=None, ge=1, le=5)
    stress: int | None = Field(default=None, ge=1, le=5)
    sleep_hours: Decimal | None = Field(default=None, ge=0, le=24, decimal_places=1)
    notes: str | None = Field(default=None, max_length=2000)
    # True only if the user said there was none.
    no_bowel_movement: bool = False

    @field_serializer("sleep_hours", when_used="json")
    def _as_number(self, value: Decimal | None) -> float | None:
        # JSON gets 7.5, not the string "7.5".
        return None if value is None else float(value)


class DraftSymptom(_Timed):
    """A catalog symptom by its key, or the user's own words for anything else."""

    symptom_key: str | None = Field(default=None, pattern=SYMPTOM_KEY, max_length=64)
    other_text: str | None = Field(default=None, min_length=1, max_length=200)
    # 1 mild, 2 moderate, 3 severe. Left out if the user didn't say.
    severity: int | None = Field(default=None, ge=1, le=3)

    @model_validator(mode="after")
    def _key_or_text(self):
        if (self.symptom_key is None) == (self.other_text is None):
            raise ValueError("give a symptom_key or other_text, exactly one")
        return self


class DraftMeal(_Timed):
    # In the user's own words, e.g. "rajma chawal".
    description: str = Field(min_length=1, max_length=500)
    tags: list[MealTag] = Field(default_factory=list)

    @field_validator("tags")
    @classmethod
    def _no_repeats(cls, tags: list[MealTag]) -> list[MealTag]:
        # A repeated tag means nothing extra, so keep the first of each.
        return list(dict.fromkeys(tags))


class DraftBowel(_Timed):
    # Bristol stool scale, 1-7. Left out if the user didn't say.
    stool_type: int | None = Field(default=None, ge=1, le=7)


class DraftDose(_Timed):
    """A dose of one of the person's medicines, taken or not."""

    # The medicine in their own words ("my thyroid tablet"), kept so the
    # confirm screen can show what they said.
    said: str = Field(min_length=1, max_length=200)
    # Which of their medicines it was. Matched by name in our code, or chosen
    # by the person on the confirm screen; a dose can't be saved without it.
    medication_id: uuid.UUID | None = None
    # False only when they said they didn't take it ("forgot my iron"). Not
    # mentioning a medicine says nothing, so it's never saved as not taken.
    taken: bool


class DraftActivity(_Timed):
    """Something active the person did: a walk, yoga, a dance class. Only a
    record of it, never measured against a goal."""

    # In their own words ("evening walk", "badminton"), never a category.
    what: str = Field(min_length=1, max_length=200)
    # Only when they gave a number ("30 min walk"). "A long walk" has none,
    # since working one out would be a guess.
    minutes: int | None = Field(default=None, ge=1, le=1440)


class Draft(_Strict):
    """One reply's worth of logging, all for the message's log_date.

    An empty draft is valid: "all fine today" is still a check-in.
    """

    day: DraftDay = Field(default_factory=DraftDay)
    symptoms: list[DraftSymptom] = Field(default_factory=list, max_length=30)
    meals: list[DraftMeal] = Field(default_factory=list, max_length=20)
    bowel: list[DraftBowel] = Field(default_factory=list, max_length=20)
    doses: list[DraftDose] = Field(default_factory=list, max_length=20)
    activities: list[DraftActivity] = Field(default_factory=list, max_length=20)
    # What they said about a period on this day: one started, or the one
    # still going ended. Left out when they didn't mention one. Anything about
    # another day ("day 3", "started yesterday") goes in unclear, since
    # working out its date would be a guess.
    period: PeriodSaid | None = None
    # Bits of the message that couldn't be placed (e.g. "yesterday I..."),
    # shown back to the user so nothing they said is lost silently.
    unclear: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("unclear")
    @classmethod
    def _short_lines(cls, lines: list[str]) -> list[str]:
        if any(not line.strip() or len(line) > 500 for line in lines):
            raise ValueError("each unclear line must be 1 to 500 characters")
        return lines

    @model_validator(mode="after")
    def _none_means_none(self):
        if self.day.no_bowel_movement and self.bowel:
            raise ValueError("no_bowel_movement can't be true with bowel entries")
        return self
