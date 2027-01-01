"""Insights: possible patterns in the user's check-ins, and dismissing them.

Reading recounts them first (app/insights/refresh.py), so the numbers are
always current. An insight can also become a question for the doctor.
Every query filters by the signed-in user, and another user's insight is
answered with 404, never 403.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import CurrentUser, SessionDep
from app.api.doctor_questions import QuestionOut
from app.insights.refresh import QUESTIONS, SIDES, refresh
from app.models import DoctorQuestion, Insight, User

router = APIRouter(prefix="/insights", tags=["insights"])


class InsightOut(BaseModel):
    id: uuid.UUID
    type: str
    # The sentence to show, counts included.
    text: str
    # The numbers behind it, e.g. {"days_with": 11, "symptom_with": 8, ...}.
    counts: dict[str, Any]
    # The two kinds of day compared, in the sentence's own words, to label
    # its counts: days_with and symptom_with, then days_without and
    # symptom_without. Worked out when read, like the doctor question.
    side_with: str
    side_without: str


@router.get("", response_model=list[InsightOut])
def list_insights(user: CurrentUser, session: SessionDep) -> list[InsightOut]:
    """Possible patterns from the last 90 days, biggest difference first.
    Dismissed ones are left out."""
    shown = refresh(session, user)
    session.commit()
    return [_out(insight) for insight in shown]


def _out(insight: Insight) -> InsightOut:
    side_with, side_without = SIDES[insight.type](insight.subject, insight.counts)
    return InsightOut(
        id=insight.id,
        type=insight.type,
        text=insight.text,
        counts=insight.counts,
        side_with=side_with,
        side_without=side_without,
    )


@router.post("/{insight_id}/dismiss", status_code=status.HTTP_204_NO_CONTENT)
def dismiss(insight_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Response:
    """Stop showing an insight. It stays dismissed even if the pattern comes
    back later. Dismissing one again changes nothing."""
    insight = _find(session, user, insight_id)
    if insight.dismissed_at is None:
        insight.dismissed_at = datetime.now(UTC)
        session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{insight_id}/question",
    response_model=QuestionOut,
    status_code=status.HTTP_201_CREATED,
    responses={200: {"model": QuestionOut, "description": "Already on the list"}},
)
def make_question(
    insight_id: uuid.UUID, response: Response, user: CurrentUser, session: SessionDep
) -> DoctorQuestion:
    """Add the insight to the doctor questions, worded as a question in the
    person's own voice, with the counts they saw. If it is already there and
    not yet asked, that question is returned (200) instead of a second one."""
    insight = _find(session, user, insight_id)
    existing = session.scalar(
        select(DoctorQuestion).where(
            DoctorQuestion.user_id == user.id,
            DoctorQuestion.insight_id == insight.id,
            DoctorQuestion.done_at.is_(None),
        )
    )
    if existing is not None:
        response.status_code = status.HTTP_200_OK
        return existing

    text = QUESTIONS[insight.type](insight.subject, insight.counts)
    question = DoctorQuestion(user_id=user.id, text=text, insight_id=insight.id)
    session.add(question)
    session.commit()
    return question


def _find(session, user: User, insight_id: uuid.UUID) -> Insight:
    # Filtering by user_id is what keeps one user's insights from another.
    insight = session.scalar(
        select(Insight).where(Insight.id == insight_id, Insight.user_id == user.id)
    )
    if insight is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such insight")
    return insight
