"""The FastAPI app. Routes get added here as features arrive."""

from fastapi import FastAPI

app = FastAPI(title="Nudge Health")


@app.get("/health")
def health() -> dict[str, str]:
    # Lets us (and later, the hosting provider) check the app is up.
    # Deliberately doesn't touch the database, so it answers even if Postgres is down.
    return {"status": "ok"}
