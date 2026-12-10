"""Risk engine: priority score from algorithm, usage, data lifetime (Mosca), and exposure."""

from __future__ import annotations

from importlib import resources
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from .models import Finding, Severity
from .policy import Policy


class RiskWeights(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vulnerability: dict[str, float]
    algorithm_overrides: dict[str, float] = Field(default_factory=dict)
    small_rsa_bits: int = 2048
    small_key_bump: float = 0.0
    usage: dict[str, float]
    lifetime_sensitivity: dict[str, float]
    exposure: dict[str, float]
    sensitivity: dict[str, float]
    hybrid_offered_factor: float = 0.5
    severity_thresholds: dict[str, float]


def load_weights(path: Path | None = None) -> RiskWeights:
    if path is None:
        text = (resources.files("quantumshift") / "data" / "risk_weights.yml").read_text("utf-8")
    else:
        text = path.read_text(encoding="utf-8")
    return RiskWeights.model_validate(yaml.safe_load(text))


class Mosca(BaseModel):
    x_retention_years: float
    y_migration_years: float
    z_years_to_crqc: float

    @property
    def total(self) -> float:
        return self.x_retention_years + self.y_migration_years

    @property
    def at_risk(self) -> bool:
        return self.total > self.z_years_to_crqc

    @property
    def margin_years(self) -> float:
        return self.total - self.z_years_to_crqc


class ScoredFinding(BaseModel):
    finding: Finding
    score: float
    severity: Severity
    explanation: str
    mosca: Mosca
    data_class: str
    exposure: str
    warnings: list[str] = Field(default_factory=list)


def mosca_factor(m: Mosca) -> float:
    """0..1 urgency from Mosca's inequality (X + Y > Z)."""
    if m.at_risk:
        return 0.6 + 0.4 * min(1.0, m.margin_years / m.z_years_to_crqc)
    return 0.2 + 0.4 * (m.total / m.z_years_to_crqc)


def _severity(score: float, w: RiskWeights) -> Severity:
    for name in ("CRITICAL", "HIGH", "MEDIUM", "LOW"):
        if score >= w.severity_thresholds[name]:
            return Severity(name)
    return Severity.INFO


def score_finding(f: Finding, policy: Policy, w: RiskWeights) -> ScoredFinding:
    dc_name, dc, exposure = policy.data_class_for(f)
    mosca = Mosca(
        x_retention_years=dc.retention_years,
        y_migration_years=policy.planning.migration_years,
        z_years_to_crqc=policy.planning.years_to_crqc,
    )
    algo_key = f.algorithm.upper()
    vuln = w.algorithm_overrides.get(algo_key, w.vulnerability.get(f.family.value, 0.3))
    if f.metadata.get("hybrid") == "true":
        vuln = 0.0  # hybrid post-quantum group/algorithm: informational
    elif f.metadata.get("hybrid_offered") == "true" and f.family.value in ("ECC", "RSA", "DH"):
        vuln *= w.hybrid_offered_factor
    usage_w = w.usage.get(f.usage.value, 0.7)
    sens = w.lifetime_sensitivity.get(f.usage.value, 0.8)
    raw_lifetime = mosca_factor(mosca)
    lifetime = 1.0 - sens * (1.0 - raw_lifetime)  # low-sensitivity usages are less lifetime-driven
    exp_w = w.exposure.get(exposure, 0.85)
    sens_w = w.sensitivity.get(dc.sensitivity, 0.8)
    conf_w = 0.5 + 0.5 * f.confidence
    score = round(100 * vuln * usage_w * lifetime * exp_w * sens_w * conf_w, 1)
    severity = _severity(score, w)

    verdict = "AT RISK (X+Y > Z)" if mosca.at_risk else "not yet at risk under these assumptions"
    explanation = (
        f"score {score} = 100 × algorithm {vuln:.2f} ({f.family.value}) × usage {usage_w:.2f} "
        f"({f.usage.value}) × data-lifetime {lifetime:.2f} × exposure {exp_w:.2f} ({exposure}) "
        f"× sensitivity {sens_w:.2f} ({dc.sensitivity}) × confidence {conf_w:.2f}. "
        f"Mosca: X={mosca.x_retention_years:g}y retention (data class '{dc_name}') + "
        f"Y={mosca.y_migration_years:g}y migration = {mosca.total:g}y vs "
        f"Z={mosca.z_years_to_crqc:g}y until a quantum computer (an assumption): {verdict}."
    )
    return ScoredFinding(
        finding=f, score=score, severity=severity, explanation=explanation, mosca=mosca,
        data_class=dc_name, exposure=exposure,
    )


def score_all(
    findings: list[Finding], policy: Policy, weights: RiskWeights | None = None
) -> list[ScoredFinding]:
    w = weights or load_weights(Path(policy.risk_weights) if policy.risk_weights else None)
    scored = [score_finding(f, policy, w) for f in findings]
    return sorted(scored, key=lambda s: (-s.score, s.finding.sort_key()))
