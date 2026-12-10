"""Orchestrates discovery scanners -> normalization -> risk scoring."""

from __future__ import annotations

from pathlib import Path

from .models import Finding
from .policy import Policy
from .risk import ScoredFinding, score_all
from .rules import load_rules
from .scanners.code import DEFAULT_IGNORE_DIRS, scan_path
from .scanners.config import scan_config
from .scanners.deps import scan_dependencies


def discover(path: Path, policy: Policy, extra_rule_dirs: list[Path] | None = None,
             code_only: bool = False) -> list[Finding]:
    """Run offline scanners (code, dependencies, config) on a path."""
    ignore = DEFAULT_IGNORE_DIRS | frozenset(policy.scan.exclude)
    rules = load_rules(extra_rule_dirs)
    findings = scan_path(path, rules, ignore)
    if not code_only:
        findings += scan_dependencies(path, ignore_dirs=ignore)
        findings += scan_config(path, ignore_dirs=ignore)
    return sorted(findings, key=lambda f: f.sort_key())


def run_scan(path: Path, policy: Policy, extra_rule_dirs: list[Path] | None = None,
             code_only: bool = False) -> list[ScoredFinding]:
    return score_all(discover(path, policy, extra_rule_dirs, code_only), policy)
