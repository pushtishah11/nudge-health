"""The dashboard's copy of the API schema must match the API."""

from app.export_openapi import SCHEMA_FILE, schema_text


def test_the_dashboard_schema_is_up_to_date():
    assert SCHEMA_FILE.read_text(encoding="utf-8") == schema_text(), (
        "web/openapi.json is out of date: run `python -m app.export_openapi`, "
        "then `npm run types` in web/"
    )
