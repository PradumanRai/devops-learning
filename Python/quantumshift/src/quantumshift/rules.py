"""Rule model and loader. Rules are YAML data files, validated with pydantic."""

from __future__ import annotations

from importlib import resources
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .models import Family, Usage


class ArgSpec(BaseModel):
    """Where to find a value in a call: keyword name, position, and optional object property."""

    model_config = ConfigDict(extra="forbid")

    arg: str | None = None  # keyword argument name (Python)
    position: int | None = None  # positional index
    property: str | None = None  # property of an object/dict literal argument
    kind: Literal["int", "string", "string_list", "name"] = "string"

    @model_validator(mode="after")
    def _needs_locator(self) -> ArgSpec:
        if self.arg is None and self.position is None:
            raise ValueError("ArgSpec needs 'arg' and/or 'position'")
        return self


class SelectorValue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    algorithm: str | None = None
    family: Family | None = None
    usage: Usage | None = None
    key_size_or_curve: str | None = None


class Selector(ArgSpec):
    """An argument whose value decides *whether* the rule fires and what it maps to."""

    values: dict[str, SelectorValue]
    on_unresolved: Literal["skip", "emit"] = "skip"
    case_insensitive: bool = True


class RuleTests(BaseModel):
    model_config = ConfigDict(extra="forbid")

    positive: list[str] = Field(min_length=1)
    negative: list[str] = Field(min_length=1)


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    language: Literal["python", "javascript"]
    description: str
    call: list[str] = Field(min_length=1)  # dotted suffixes, e.g. "rsa.generate_private_key"
    algorithm: str | None = None
    family: Family
    usage: Usage = Usage.UNKNOWN
    library: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    imports: list[str] = Field(default_factory=list)
    selector: Selector | None = None
    extract: dict[Literal["key_size", "curve"], ArgSpec] = Field(default_factory=dict)
    tests: RuleTests

    @model_validator(mode="after")
    def _has_algorithm(self) -> Rule:
        if self.algorithm is None and self.selector is None:
            raise ValueError(f"{self.id}: needs 'algorithm' or a 'selector'")
        return self


def default_rules_dir() -> Path:
    return Path(str(resources.files("quantumshift") / "rules"))


def load_rule_file(path: Path) -> list[Rule]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("rules"), list):
        raise ValueError(f"{path}: expected a top-level 'rules:' list")
    rules = [Rule.model_validate(r) for r in data["rules"]]
    return rules


def load_rules(extra_dirs: list[Path] | None = None) -> list[Rule]:
    """Load built-in rules plus any rules from extra directories. Rule ids must be unique."""
    rules: list[Rule] = []
    seen: set[str] = set()
    for d in [default_rules_dir(), *(extra_dirs or [])]:
        for f in sorted(d.glob("*.yml")):
            for rule in load_rule_file(f):
                if rule.id in seen:
                    raise ValueError(f"duplicate rule id {rule.id!r} in {f}")
                seen.add(rule.id)
                rules.append(rule)
    return rules
