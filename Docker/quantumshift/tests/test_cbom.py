import json
from pathlib import Path

from quantumshift.cbom import build_cbom, cbom_to_json, validate_cbom
from quantumshift.pipeline import run_scan
from quantumshift.policy import Policy

FIXTURES = Path(__file__).parent.parent / "fixtures"


def test_cbom_validates_against_cyclonedx_schema() -> None:
    scored = run_scan(FIXTURES, Policy())  # code + deps + config together
    text = cbom_to_json(build_cbom(scored))
    assert validate_cbom(text) == []
    data = json.loads(text)
    kinds = {c["type"] for c in data["components"]}
    assert {"cryptographic-asset", "library"} <= kinds
    asset = next(c for c in data["components"] if c["name"] == "RSA-2048")
    assert asset["cryptoProperties"]["assetType"] == "algorithm"
    assert asset["evidence"]["occurrences"][0]["location"]
    assert asset["cryptoProperties"]["algorithmProperties"]["nistQuantumSecurityLevel"] == 0


def test_validator_rejects_bad_document() -> None:
    assert validate_cbom('{"bomFormat": "CycloneDX", "specVersion": "1.6", "components": 5}')
