"""Questions for the doctor: the list the person brings to an appointment.

The person writes them, or makes one from an insight (in app/api/insights.py).
Every query filters by the signed-in user, and another user's question is
answered with 404, never 403.
"""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select

from app.api.deps import CurrentUser, SessionDep
from app.models import DoctorQuestion, User

router = APIRouter(prefix="/doctor-questions", tags=["doctor questions"])

MAX_LENGTH = 1000


class QuestionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(max_length=MAX_LENGTH)

    @field_validator("text")
    @classmethod
    def _not_blank(cls, text: str) -> str:
        if not text.strip():
            raise ValueError("the question is empty")
        return text.strip()


class QuestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    text: str
    # The insight that suggested it, if one did and it still exists.
    insight_id: uuid.UUID | None
    created_at: datetime
    # When it was marked as asked. Empty means still open.
    done_at: datetime | None


@router.get("", response_model=list[QuestionOut])
def list_questions(user: CurrentUser, session: SessionDep) -> list[DoctorQuestion]:
    """Open questions first, oldest first, then the asked ones, latest first."""
    return list(session.scalars(
        select(DoctorQuestion)
        .where(DoctorQuestion.user_id == user.id)
        # Open ones have no done_at, so they sort first.
        .order_by(
            DoctorQuestion.done_at.desc().nulls_first(),
            DoctorQuestion.created_at,
            DoctorQuestion.id,
        )
    ))


@router.post("", response_model=QuestionOut, status_code=status.HTTP_201_CREATED)
def add_question(body: QuestionIn, user: CurrentUser, session: SessionDep) -> DoctorQuestion:
    question = DoctorQuestion(user_id=user.id, text=body.text)
    session.add(question)
    session.commit()
    return question


@router.patch("/{question_id}", response_model=QuestionOut)
def edit_question(
    question_id: uuid.UUID, body: QuestionIn, user: CurrentUser, session: SessionDep
) -> DoctorQuestion:
    question = _find(session, user, question_id)
    question.text = body.text
    session.commit()
    return question


@router.post("/{question_id}/done", response_model=QuestionOut)
def mark_asked(question_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> DoctorQuestion:
    """Mark a question as asked. Marking it again keeps the first time."""
    question = _find(session, user, question_id)
    if question.done_at is None:
        question.done_at = datetime.now(UTC)
        session.commit()
    return question


@router.delete("/{question_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_question(question_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Response:
    session.delete(_find(session, user, question_id))
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _find(session, user: User, question_id: uuid.UUID) -> DoctorQuestion:
    # Filtering by user_id is what keeps one user's questions from another.
    question = session.scalar(
        select(DoctorQuestion).where(
            DoctorQuestion.id == question_id, DoctorQuestion.user_id == user.id
        )
    )
    if question is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such question")
    return question
