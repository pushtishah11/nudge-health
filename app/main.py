"""The FastAPI app. Routes get added here as features arrive."""

from fastapi import FastAPI

from app.api import (
    account,
    auth,
    catalog,
    daily_logs,
    doctor_questions,
    doctor_visits,
    insights,
    lab_reports,
    lab_uploads,
    medications,
    messages,
    onboarding,
    periods,
    settings,
    summary,
    trends,
)

app = FastAPI(title="Nudge Health")
app.include_router(account.router)
app.include_router(auth.router)
app.include_router(catalog.router)
app.include_router(daily_logs.router)
app.include_router(doctor_questions.router)
app.include_router(doctor_visits.router)
app.include_router(insights.router)
app.include_router(lab_reports.router)
app.include_router(lab_uploads.router)
app.include_router(medications.router)
app.include_router(messages.router)
app.include_router(onboarding.router)
app.include_router(periods.router)
app.include_router(settings.router)
app.include_router(summary.router)
app.include_router(trends.router)


@app.get("/health")
def health() -> dict[str, str]:
    # Lets us (and later, the hosting provider) check the app is up.
    # Deliberately doesn't touch the database, so it answers even if Postgres is down.
    return {"status": "ok"}
