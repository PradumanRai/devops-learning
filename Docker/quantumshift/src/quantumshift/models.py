"""Core data models: the normalized Finding schema and related enums."""

from __future__ import annotations

import hashlib
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class Source(StrEnum):
    CODE = "code"
    DEPENDENCY = "dependency"
    CONFIG = "config"
    TLS = "tls"


class Family(StrEnum):
    RSA = "RSA"
    ECC = "ECC"
    DH = "DH"
    DSA = "DSA"
    AES = "AES"
    SHA = "SHA"
    OTHER = "OTHER"


class Usage(StrEnum):
    KEY_EXCHANGE = "key_exchange"
    SIGNATURE = "signature"
    ENCRYPTION = "encryption"
    HASHING = "hashing"
    KDF = "kdf"
    UNKNOWN = "unknown"  # used when the code does not reveal how a key is used


class Severity(StrEnum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INFO = "INFO"

    @property
    def rank(self) -> int:
        return ["INFO", "LOW", "MEDIUM", "HIGH", "CRITICAL"].index(self.value)


class Location(BaseModel):
    """Where a finding lives: a file (and line) or a network endpoint."""

    model_config = ConfigDict(frozen=True)

    file: str | None = None
    line: int | None = None
    host: str | None = None
    port: int | None = None

    def __str__(self) -> str:
        if self.host:
            return f"{self.host}:{self.port}" if self.port else self.host
        return f"{self.file}:{self.line}" if self.line else (self.file or "?")


class Finding(BaseModel):
    """One normalized cryptographic usage, regardless of which scanner found it."""

    id: str
    source: Source
    location: Location
    algorithm: str
    family: Family
    key_size_or_curve: str | None = None
    usage: Usage = Usage.UNKNOWN
    library: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    evidence: str = ""
    data_class: str | None = None
    rule_id: str | None = None
    metadata: dict[str, str] = Field(default_factory=dict)

    def sort_key(self) -> tuple[str, str, int, str]:
        return (
            self.source.value,
            self.location.file or self.location.host or "",
            self.location.line or 0,
            self.rule_id or self.algorithm,
        )


def make_finding_id(*parts: object) -> str:
    """Deterministic short id (not security sensitive)."""
    raw = "|".join(str(p) for p in parts)
    return "QS-" + hashlib.sha256(raw.encode()).hexdigest()[:10].upper()
