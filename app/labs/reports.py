"""Confirmed lab reports as a person reads them: each result with where it
sits against its own report's range.

The Labs page (GET /lab-reports) and the doctor summary both read reports
here, so they can't show a result differently. Only confirmed reports are
read: an unchecked draft never reaches either. A helper that receives a
session never commits.
"""

import uuid
from collections import defaultdict
from datetime import date
from decimal import Decimal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.labs.ranges import Position, position
from app.models import LabReport, LabResult
from app.models.lasting import LabReportStatus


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


def confirmed_reports(
    session: Session, user_id: uuid.UUID, *, between: tuple[date, date] | None = None
) -> list[LabReportOut]:
    """The person's confirmed reports, newest first by the day the sample
    was taken, each with its results in the report's own order. With
    `between`, only reports taken from its first day to its last, both
    included."""
    query = select(LabReport).where(
        LabReport.user_id == user_id, LabReport.status == LabReportStatus.CONFIRMED
    )
    if between is not None:
        query = query.where(LabReport.collected_on.between(*between))
    reports = session.scalars(
        query.order_by(
            LabReport.collected_on.desc(), LabReport.created_at.desc(), LabReport.id.desc()
        )
    ).all()

    results_of = defaultdict(list)
    for result in session.scalars(
        select(LabResult)
        .where(
            LabResult.user_id == user_id,
            LabResult.report_id.in_([report.id for report in reports]),
        )
        .order_by(LabResult.line)
    ):
        results_of[result.report_id].append(result)
    return [report_out(report, results_of[report.id]) for report in reports]


def report_out(report: LabReport, results: list[LabResult]) -> LabReportOut:
    """One report as it's shown, its results in the order given."""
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


def _text(number: Decimal | None) -> str | None:
    # "f" keeps the digits as stored: str() would write 0.0000001 as 1E-7.
    return None if number is None else format(number, "f")
