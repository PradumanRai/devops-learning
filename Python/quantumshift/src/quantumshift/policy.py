"""quantumshift.yml policy file: scan scope, hosts, data classes, planning assumptions."""

from __future__ import annotations

from fnmatch import fnmatch
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from .models import Finding, Severity

SAMPLE_POLICY = """\
# QuantumShift policy file.
version: 1

scan:
  paths: ["."]
  exclude: []               # extra directory names to skip (node_modules, vendor, build... already skipped)

# Only hosts listed here are scanned for TLS, and only when you pass --tls.
# List only systems you are authorized to test.
hosts: []
#  - {host: example.com, port: 443}

# ASSUMPTIONS (Mosca's inequality: X + Y > Z means you are already late).
planning:
  years_to_crqc: 15         # Z: years until a quantum computer breaks RSA/ECC. ASSUMPTION, not a prediction.
  migration_years: 5        # Y: how long migrating this system would take you.

# X is retention_years: how long the protected data must stay confidential.
data_classes:
  default:      {retention_years: 10, sensitivity: medium}
  customer_pii: {retention_years: 25, sensitivity: high}
  telemetry:    {retention_years: 2,  sensitivity: low}

# Map paths to a data class and exposure (first match wins).
path_rules:
  - {glob: "src/payments/**", data_class: customer_pii, exposure: public}
  - {glob: "scripts/**",      data_class: telemetry,    exposure: internal}

fail_on: high               # critical | high | medium | low | info | none
risk_weights: null          # optional path to a custom risk weights YAML
"""


class ScanConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paths: list[str] = Field(default_factory=lambda: ["."])
    exclude: list[str] = Field(default_factory=list)


class HostConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    host: str
    port: int = 443


class Planning(BaseModel):
    model_config = ConfigDict(extra="forbid")
    years_to_crqc: float = Field(default=15, gt=0)
    migration_years: float = Field(default=5, ge=0)


class DataClass(BaseModel):
    model_config = ConfigDict(extra="forbid")
    retention_years: float = Field(ge=0)
    sensitivity: Literal["low", "medium", "high", "critical"] = "medium"


class PathRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    glob: str
    data_class: str | None = None
    exposure: Literal["public", "internal", "unknown"] | None = None


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = 1
    scan: ScanConfig = Field(default_factory=ScanConfig)
    hosts: list[HostConfig] = Field(default_factory=list)
    planning: Planning = Field(default_factory=Planning)
    data_classes: dict[str, DataClass] = Field(
        default_factory=lambda: {"default": DataClass(retention_years=10, sensitivity="medium")}
    )
    path_rules: list[PathRule] = Field(default_factory=list)
    fail_on: Literal["critical", "high", "medium", "low", "info", "none"] = "high"
    risk_weights: str | None = None

    def data_class_for(self, finding: Finding) -> tuple[str, DataClass, str]:
        """Return (class name, class, exposure) for a finding using path rules."""
        name, exposure = finding.data_class, "unknown"
        if finding.source.value == "tls":
            exposure = "public"
        path = finding.location.file
        if path:
            for rule in self.path_rules:
                if fnmatch(path, rule.glob):
                    name = rule.data_class or name
                    exposure = rule.exposure or exposure
                    break
        name = name or "default"
        dc = self.data_classes.get(name) or self.data_classes.get("default")
        if dc is None:
            dc = DataClass(retention_years=10, sensitivity="medium")
        return name, dc, exposure

    def fail_severity(self) -> Severity | None:
        return None if self.fail_on == "none" else Severity(self.fail_on.upper())


def load_policy(path: Path | None) -> Policy:
    if path is None:
        return Policy()
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return Policy.model_validate(data)
