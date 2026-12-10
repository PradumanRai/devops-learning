from quantumshift.models import Finding
from quantumshift.redact import redact
from quantumshift.rules import load_rules
from quantumshift.scanners.code import scan_source


def test_redacts_common_secrets() -> None:
    assert "hunter2" not in redact('password = "hunter2"')
    assert "AKIAABCDEFGHIJKLMNOP" not in redact("key = AKIAABCDEFGHIJKLMNOP")
    pem = "-----BEGIN RSA PRIVATE KEY-----\nabc\n-----END RSA PRIVATE KEY-----"
    assert "abc" not in redact(pem)


def test_trims_long_evidence() -> None:
    assert len(redact("x" * 1000)) <= 200


def test_evidence_in_findings_is_redacted() -> None:
    secret = "A" * 40
    src = f'import jwt\nt = jwt.encode({{"a": 1}}, "{secret}", algorithm="RS256")\n'
    f: list[Finding] = scan_source(src, "python", load_rules())
    assert f and "AAAAAAAAAA" not in f[0].evidence
