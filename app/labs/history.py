"""Each lab test across the person's reports, oldest first.

Built on confirmed_reports, so a result sits against its range here exactly
as it does on its report: each against the range printed on its own report,
never against another's. Results are lined up only by the test's catalog
key, never by the name a report prints: guessing that two printed names are
the same test is how a history goes wrong. A test typed in without a key
stays on its report only.

A test shows only once it's on two or more reports. One result is already
on its report, and "over time" needs two. A helper that receives a session
never commits.
"""

import uuid
from datetime import date

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.labs.ranges import Position
from app.labs.reports import confirmed_reports
from app.packs import ALL_MARKERS

MIN_REPORTS = 2


class MarkerResult(BaseModel):
    report_id: uuid.UUID
    collected_on: date
    marker: str  # as that report printed it
    value: str
    unit: str | None
    low: str | None
    high: str | None
    position: Position | None


class MarkerHistory(BaseModel):
    marker_key: str
    label: str
    results: list[MarkerResult]


def marker_histories(session: Session, user_id: uuid.UUID) -> list[MarkerHistory]:
    """Every catalog test on at least MIN_REPORTS confirmed reports, in the
    catalog's order, each with its results oldest first: by the day the
    sample was taken, then in the order the reports were added, then as
    printed on the report."""
    results_of: dict[str, list[MarkerResult]] = {}
    # confirmed_reports is newest first; reversed, every tie is broken the
    # same way, the other way round.
    for report in reversed(confirmed_reports(session, user_id)):
        for result in report.results:
            if result.marker_key is None:
                continue
            results_of.setdefault(result.marker_key, []).append(
                MarkerResult(
                    report_id=report.id,
                    collected_on=report.collected_on,
                    **result.model_dump(exclude={"marker_key"}),
                )
            )
    return [
        MarkerHistory(marker_key=marker.key, label=marker.label, results=results)
        for marker in ALL_MARKERS
        if (results := results_of.get(marker.key))
        and len({r.report_id for r in results}) >= MIN_REPORTS
    ]
