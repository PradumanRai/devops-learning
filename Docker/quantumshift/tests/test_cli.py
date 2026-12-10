import json
from pathlib import Path

from typer.testing import CliRunner

from quantumshift import __version__
from quantumshift.cbom import validate_cbom
from quantumshift.cli import app

FIXTURES = Path(__file__).parent.parent / "fixtures"
runner = CliRunner()


def test_version() -> None:
    r = runner.invoke(app, ["version"])
    assert r.exit_code == 0 and __version__ in r.stdout


def test_init_creates_policy_and_refuses_overwrite(tmp_path: Path) -> None:
    target = tmp_path / "quantumshift.yml"
    assert runner.invoke(app, ["init", str(target)]).exit_code == 0
    assert "years_to_crqc" in target.read_text()
    assert runner.invoke(app, ["init", str(target)]).exit_code == 2
    assert runner.invoke(app, ["init", str(target), "--force"]).exit_code == 0


def test_scan_table_output() -> None:
    r = runner.invoke(app, ["scan", str(FIXTURES / "js_app"), "--code-only"])
    assert r.exit_code == 0
    assert "findings (8)" in r.stdout and "assumption" in r.stdout


def test_fail_on_threshold() -> None:
    assert runner.invoke(app, ["scan", str(FIXTURES / "js_app"), "--fail-on", "info"]).exit_code == 1
    assert runner.invoke(app, ["scan", str(FIXTURES / "js_app"), "--fail-on", "none"]).exit_code == 0
    assert runner.invoke(app, ["scan", str(FIXTURES / "js_app"), "--fail-on", "critical"]).exit_code == 0


def test_scan_writes_valid_cbom(tmp_path: Path) -> None:
    out = tmp_path / "cbom.json"
    r = runner.invoke(app, ["scan", str(FIXTURES / "python_app"), "--cbom", str(out)])
    assert r.exit_code == 0
    text = out.read_text()
    assert validate_cbom(text) == []
    data = json.loads(text)
    assert data["bomFormat"] == "CycloneDX" and data["specVersion"] == "1.6"
    assert any(c["type"] == "cryptographic-asset" for c in data["components"])


def test_invalid_policy_is_clean_error(tmp_path: Path) -> None:
    bad = tmp_path / "q.yml"
    bad.write_text("planning: {years_to_crqc: -3}\n")
    r = runner.invoke(app, ["scan", str(FIXTURES / "python_app"), "--policy", str(bad)])
    assert r.exit_code == 2


def test_policy_fail_on_used_when_policy_given(tmp_path: Path) -> None:
    pol = tmp_path / "q.yml"
    pol.write_text("fail_on: info\n")
    r = runner.invoke(app, ["scan", str(FIXTURES / "js_app"), "--policy", str(pol)])
    assert r.exit_code == 1
