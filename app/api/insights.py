"""Insights: possible patterns in the user's check-ins, and dismissing them.

Reading recounts them first (app/insights/refresh.py), so the numbers are
always current. Every query filters by the signed-in user, and another
user's insight is answered with 404, never 403.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.api.deps import CurrentUser, SessionDep
from app.insights.refresh import refresh
from app.models import Insight

router = APIRouter(prefix="/insights", tags=["insights"])


class InsightOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    type: str
    # The sentence to show, counts included.
    text: str
    # The numbers behind it, e.g. {"days_with": 11, "symptom_with": 8, ...}.
    counts: dict[str, Any]


@router.get("", response_model=list[InsightOut])
def list_insights(user: CurrentUser, session: SessionDep) -> list[Insight]:
    """Possible patterns from the last 90 days, biggest difference first.
    Dismissed ones are left out."""
    shown = refresh(session, user)
    session.commit()
    return shown


@router.post("/{insight_id}/dismiss", status_code=status.HTTP_204_NO_CONTENT)
def dismiss(insight_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Response:
    """Stop showing an insight. It stays dismissed even if the pattern comes
    back later. Dismissing one again changes nothing."""
    # Filtering by user_id is what keeps one user's insights from another.
    insight = session.scalar(
        select(Insight).where(Insight.id == insight_id, Insight.user_id == user.id)
    )
    if insight is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such insight")
    if insight.dismissed_at is None:
        insight.dismissed_at = datetime.now(UTC)
        session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
