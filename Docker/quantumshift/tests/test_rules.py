"""Every rule ships positive and negative examples; verify them all."""

import pytest

from quantumshift.rules import Rule, load_rules
from quantumshift.scanners.code import scan_source

RULES = load_rules()
LANG = {"python": "python", "javascript": "javascript"}


def _cases() -> list[tuple[Rule, str, bool]]:
    out: list[tuple[Rule, str, bool]] = []
    for r in RULES:
        out += [(r, s, True) for s in r.tests.positive]
        out += [(r, s, False) for s in r.tests.negative]
    return out


@pytest.mark.parametrize(
    "rule,snippet,positive",
    _cases(),
    ids=lambda v: v.id if isinstance(v, Rule) else None,
)
def test_rule_examples(rule: Rule, snippet: str, positive: bool) -> None:
    findings = scan_source(snippet, LANG[rule.language], RULES)
    hits = [f for f in findings if f.rule_id == rule.id]
    if positive:
        assert hits, f"{rule.id} did not fire on:\n{snippet}"
    else:
        assert not hits, f"{rule.id} fired on negative example:\n{snippet}"


def test_rule_ids_unique_and_present() -> None:
    ids = [r.id for r in RULES]
    assert len(ids) == len(set(ids))
    assert len(ids) >= 18


def test_typescript_uses_javascript_rules() -> None:
    src = "import { generateKeyPairSync } from 'crypto';\n" \
          "const k: any = generateKeyPairSync('rsa', { modulusLength: 2048 });\n"
    f = scan_source(src, "typescript", RULES)
    assert f and f[0].key_size_or_curve == "2048"
