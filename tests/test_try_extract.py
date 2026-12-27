"""The local try-the-lab-reader command. read_report is replaced by a fake, so
no test calls the API."""

import json
from datetime import date

import pytest

from app.claude import DrafterNotConfigured
from app.config import settings
from app.labs import try_extract
from app.labs.extract import ExtractionFailed
from app.labs.prompt import LabDraft

MADE_UP_PDF = b"%PDF-1.7\nmade up\n%%EOF"


@pytest.fixture
def pdf_file(tmp_path):
    path = tmp_path / "made-up-report.pdf"
    path.write_bytes(MADE_UP_PDF)
    return path


@pytest.fixture
def read(monkeypatch):
    """Records each read_report call and returns `read.draft`."""
    monkeypatch.setattr(settings, "environment", "development")

    class Fake:
        def __init__(self):
            self.calls = []
            self.draft = LabDraft(
                collected_on=date(2026, 12, 2),
                lab_name=None,
                results=[{
                    "marker": "TSH", "marker_key": "tsh", "value": "4.31",
                    "unit": "mIU/L", "low": "0.40", "high": None, "page": 1,
                }],
            )
            self.error = None

        def __call__(self, pdf):
            self.calls.append(pdf)
            if self.error:
                raise self.error
            return self.draft

    fake = Fake()
    monkeypatch.setattr(try_extract, "read_report", fake)
    return fake


def test_refuses_outside_development(read, pdf_file, monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")
    with pytest.raises(SystemExit, match="only runs in development"):
        try_extract.main([str(pdf_file)])
    assert read.calls == []


def test_prints_the_draft(read, pdf_file, capsys):
    try_extract.main([str(pdf_file)])
    assert read.calls == [MADE_UP_PDF]
    assert json.loads(capsys.readouterr().out) == {
        "collected_on": "2026-12-02",
        "results": [{"marker": "TSH", "marker_key": "tsh", "value": "4.31", "unit": "mIU/L", "low": "0.40", "page": 1}],
    }


def test_a_missing_file_is_refused(read, tmp_path):
    with pytest.raises(SystemExit, match="Can't read"):
        try_extract.main([str(tmp_path / "nothing.pdf")])
    assert read.calls == []


def test_a_file_that_isnt_a_pdf_is_refused_before_the_api(read, tmp_path):
    path = tmp_path / "report.pdf"
    path.write_bytes(b"\x89PNG\r\n")
    with pytest.raises(SystemExit, match="isn't a PDF"):
        try_extract.main([str(path)])
    assert read.calls == []


def test_failed_reading_says_why(read, pdf_file):
    read.error = ExtractionFailed("stopped: refusal, category None")
    with pytest.raises(SystemExit, match="No draft: stopped: refusal"):
        try_extract.main([str(pdf_file)])


def test_missing_setup_says_how_to_sign_in(read, pdf_file):
    read.error = DrafterNotConfigured("no Claude API key or `ant auth login` sign-in found")
    with pytest.raises(SystemExit, match="ant auth login"):
        try_extract.main([str(pdf_file)])
