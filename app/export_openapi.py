"""Write the API's OpenAPI schema to web/openapi.json, for the dashboard.

The dashboard's TypeScript types are generated from that file, so it must
match the API. After changing a route or a response model, run:

    python -m app.export_openapi
    (cd web && npm run types)

A test fails if the file is out of date, and the dashboard's CI job fails
if the types don't match the file.
"""

import json
import sys
from pathlib import Path

from app.config import settings
from app.main import app

SCHEMA_FILE = Path(__file__).resolve().parent.parent / "web" / "openapi.json"


def schema_text() -> str:
    return json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n"


def main() -> None:
    if settings.environment != "development":
        sys.exit("This command only runs in development.")
    SCHEMA_FILE.write_text(schema_text(), encoding="utf-8")
    print(f"Wrote {SCHEMA_FILE}")


if __name__ == "__main__":
    main()
