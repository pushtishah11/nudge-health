"""Lab reports typed in by hand: add, list, edit and delete.

Typing a report in is confirming it. The values are the person's own, so it
is saved as confirmed straight away; only what the AI extracts from a PDF
(later) needs a confirm step first. Only confirmed reports are listed or
changed here, so unchecked numbers never reach the dashboard.

Each result comes back with its position against its own report's range,
worked out by app/labs/ranges.py every time and never stored.

Every query filters by the signed-in user, and another user's report is
answered with 404, never 403.
"""

import uuid
from collections import defaultdict
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, SessionDep
from app.dates import local_today
from app.labs.ranges import Position, plain_number, position
from app.models import LabReport, LabResult, User
from app.models.lasting import LabReportStatus
from app.packs import ALL_MARKERS

router = APIRouter(prefix="/lab-reports", tags=["lab reports"])

MARKER_KEYS = frozenset(m.key for m in ALL_MARKERS)
MAX_RESULTS = 100
MAX_NAME = 200  # a test's or a lab's name
MAX_VALUE = 100
MAX_UNIT = 50


def _required(text: str) -> str:
    if not text.strip():
        raise ValueError("this can't be empty")
    return text.strip()


def _optional(text: str | None) -> str | None:
    return (text or "").strip() or None


class LabResultIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The test's name as the report prints it, e.g. "TSH (Ultrasensitive)".
    marker: str = Field(max_length=MAX_NAME)
    # One of the packs' markers, so the same test lines up across reports.
    # Empty for a test that isn't in the list.
    marker_key: str | None = None
    # As printed: "4.31", "<0.01", "Negative".
    value: str = Field(max_length=MAX_VALUE)
    unit: str | None = Field(default=None, max_length=MAX_UNIT)
    # The report's own range; either end can be missing ("< 5.0"). Text, not
    # numbers, so every printed digit is kept: "0.40" stays "0.40".
    low: str | None = Field(default=None, max_length=MAX_VALUE)
    high: str | None = Field(default=None, max_length=MAX_VALUE)

    @field_validator("marker", "value")
    @classmethod
    def _not_blank(cls, text: str) -> str:
        return _required(text)

    @field_validator("unit")
    @classmethod
    def _blank_is_none(cls, unit: str | None) -> str | None:
        return _optional(unit)

    @field_validator("marker_key")
    @classmethod
    def _known_marker(cls, key: str | None) -> str | None:
        if key is not None and key not in MARKER_KEYS:
            raise ValueError("not one of the listed tests")
        return key

    @field_validator("low", "high")
    @classmethod
    def _range_end(cls, end: str | None) -> str | None:
        end = _optional(end)
        if end is not None and plain_number(end) is None:
            raise ValueError("a range end must be a plain number, like 0.4")
        return end

    @model_validator(mode="after")
    def _range_in_order(self) -> "LabResultIn":
        low, high = _number(self.low), _number(self.high)
        if low is not None and high is not None and low > high:
            raise ValueError("the range's low end is above its high end")
        return self


class LabReportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The day the sample was taken, as printed on the report.
    collected_on: date
    lab_name: str | None = Field(default=None, max_length=MAX_NAME)
    # In the report's own order.
    results: list[LabResultIn] = Field(min_length=1, max_length=MAX_RESULTS)

    @field_validator("lab_name")
    @classmethod
    def _blank_is_none(cls, name: str | None) -> str | None:
        return _optional(name)


class LabResultOut(BaseModel):
    marker: str
    marker_key: str | None
    value: str
    unit: str | None
    low: str | None
    high: str | None
    # Against this report's range. Empty when the value isn't a plain number
    # or the report printed no range.
    position: Position | None


class LabReportOut(BaseModel):
    id: uuid.UUID
    collected_on: date
    lab_name: str | None
    results: list[LabResultOut]


@router.get("", response_model=list[LabReportOut])
def list_reports(user: CurrentUser, session: SessionDep) -> list[LabReportOut]:
    """Newest first, by the day the sample was taken."""
    reports = session.scalars(
        select(LabReport)
        .where(LabReport.user_id == user.id, LabReport.status == LabReportStatus.CONFIRMED)
        .order_by(
            LabReport.collected_on.desc(), LabReport.created_at.desc(), LabReport.id.desc()
        )
    ).all()
    results_of = defaultdict(list)
    for result in session.scalars(
        select(LabResult)
        .where(
            LabResult.user_id == user.id,
            LabResult.report_id.in_([report.id for report in reports]),
        )
        .order_by(LabResult.line)
    ):
        results_of[result.report_id].append(result)
    return [_out(report, results_of[report.id]) for report in reports]


@router.post("", response_model=LabReportOut, status_code=status.HTTP_201_CREATED)
def add_report(body: LabReportIn, user: CurrentUser, session: SessionDep) -> LabReportOut:
    report = LabReport(user_id=user.id, status=LabReportStatus.CONFIRMED)
    out = _save(session, user, report, body)
    session.commit()
    return out


@router.put("/{report_id}", response_model=LabReportOut)
def edit_report(
    report_id: uuid.UUID, body: LabReportIn, user: CurrentUser, session: SessionDep
) -> LabReportOut:
    """Replace the whole report with what the form holds now."""
    report = _find(session, user, report_id)
    out = _save(session, user, report, body)
    session.commit()
    return out


@router.delete("/{report_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_report(report_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Response:
    # Its results go with it: their foreign key deletes on cascade.
    session.delete(_find(session, user, report_id))
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _save(session: Session, user: User, report: LabReport, body: LabReportIn) -> LabReportOut:
    """Write the report and its results, replacing any it had. Doesn't commit.

    The date is checked before anything is written, so a refused report
    leaves nothing behind, even before the request's session is rolled back.
    """
    if body.collected_on > local_today(user.timezone):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That date is after today")
    report.collected_on = body.collected_on
    report.lab_name = body.lab_name
    session.add(report)  # a new one joins the session; an edited one is already in it
    session.flush()  # gives a new report its id
    # An edit replaces every result, so the form is the whole report.
    session.execute(delete(LabResult).where(LabResult.report_id == report.id))
    results = [
        LabResult(
            user_id=user.id,
            report_id=report.id,
            line=line,
            marker=result.marker,
            marker_key=result.marker_key,
            value_text=result.value,
            # Worked out here, never sent: the number is whatever was printed.
            value=plain_number(result.value),
            unit=result.unit,
            ref_low=_number(result.low),
            ref_high=_number(result.high),
        )
        for line, result in enumerate(body.results)
    ]
    session.add_all(results)
    session.flush()
    return _out(report, results)


def _out(report: LabReport, results: list[LabResult]) -> LabReportOut:
    return LabReportOut(
        id=report.id,
        collected_on=report.collected_on,
        lab_name=report.lab_name,
        results=[
            LabResultOut(
                marker=r.marker,
                marker_key=r.marker_key,
                value=r.value_text,
                unit=r.unit,
                low=_text(r.ref_low),
                high=_text(r.ref_high),
                position=position(r.value, r.ref_low, r.ref_high),
            )
            for r in results
        ],
    )


def _find(session: Session, user: User, report_id: uuid.UUID) -> LabReport:
    # Filtering by user_id is what keeps one user's reports from another.
    report = session.scalar(
        select(LabReport).where(
            LabReport.id == report_id,
            LabReport.user_id == user.id,
            LabReport.status == LabReportStatus.CONFIRMED,
        )
    )
    if report is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such report")
    return report


def _number(text: str | None) -> Decimal | None:
    return None if text is None else plain_number(text)


def _text(number: Decimal | None) -> str | None:
    # "f" keeps the digits as stored: str() would write 0.0000001 as 1E-7.
    return None if number is None else format(number, "f")
