import json
import sys

import pytest

from catalog_extractor import __main__ as cli, assemble, bundle, pipeline, production


def test_run_rejects_empty_pdf_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["catalog_extractor", "run", str(tmp_path)])
    with pytest.raises(SystemExit, match="no PDF files found"):
        cli.main()


def test_quote_and_call_modes_are_exclusive(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["catalog_extractor", "run", str(tmp_path), "--dry-run", "--call"])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
    assert "--dry-run" in capsys.readouterr().err


@pytest.mark.parametrize("operation", ["assemble", "run"])
def test_invalid_export_reports_failure_without_writing(tmp_path, monkeypatch, capsys, operation):
    (tmp_path / "run.json").write_text(json.dumps({"school": "Example University", "year": "2025-2026"}))
    dest = tmp_path / "exports"
    dest.mkdir()
    prior = dest / "01_university_year.csv"
    prior.write_text("existing export")
    monkeypatch.setattr(assemble, "build", lambda *_: {"report": {}})
    monkeypatch.setattr(assemble, "problems", lambda _: ["04 degree_year_id missing from 02"])
    monkeypatch.setattr(assemble, "write", lambda *_: pytest.fail("invalid export must not be written"))
    if operation == "run":
        (tmp_path / "input.PDF").touch()
        monkeypatch.setattr(bundle, "classify", lambda pdf, _: ("catalog", {"name": pdf.name}))
        monkeypatch.setattr(pipeline, "run", lambda *_: (tmp_path, {}))

        def quote(*_, dry_run, **__):
            assert dry_run
            return {"units": {}, "first_call_bound_usd": 0, "worst_case_usd": 0, "d9_envelope_usd": 0,
                    "spent_before_usd": 0, "plans": {}}, None

        monkeypatch.setattr(production, "run", quote)
    monkeypatch.setattr(sys, "argv", ["catalog_extractor", operation, str(tmp_path), "--out", str(dest)])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 1
    assert "04 degree_year_id missing from 02" in capsys.readouterr().err
    assert prior.read_text() == "existing export"
