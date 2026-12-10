"""Golden-file tests: scanning fixtures must reproduce expected_findings.json exactly."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from quantumshift.cli import app

FIXTURES = Path(__file__).parent.parent / "fixtures"


@pytest.mark.parametrize("name", ["python_app", "js_app"])
def test_scan_matches_expected_findings(name: str) -> None:
    result = CliRunner().invoke(app, ["scan", str(FIXTURES / name), "--code-only", "--json"])
    assert result.exit_code == 0, result.output
    actual = json.loads(result.stdout)
    expected = json.loads((FIXTURES / name / "expected_findings.json").read_text())
    assert actual == expected


def test_scan_is_deterministic() -> None:
    runner = CliRunner()
    a = runner.invoke(app, ["scan", str(FIXTURES / "python_app"), "--json"]).stdout
    b = runner.invoke(app, ["scan", str(FIXTURES / "python_app"), "--json"]).stdout
    assert a == b


def test_no_false_positives_in_fixture() -> None:
    result = CliRunner().invoke(app, ["scan", str(FIXTURES / "python_app"), "--code-only", "--json"])
    lines = {f["location"]["line"] for f in json.loads(result.stdout)}
    assert 44 not in lines and 48 not in lines  # sha256 and string literal are not findings
