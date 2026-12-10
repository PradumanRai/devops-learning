"""CycloneDX 1.6 Cryptographic Bill of Materials (CBOM) builder and validator."""

from __future__ import annotations

import hashlib
from collections import defaultdict

from cyclonedx.model import Property
from cyclonedx.model.bom import Bom
from cyclonedx.model.component import Component, ComponentType
from cyclonedx.model.component_evidence import ComponentEvidence, Occurrence
from cyclonedx.model.crypto import (
    AlgorithmProperties,
    CryptoAssetType,
    CryptoFunction,
    CryptoPrimitive,
    CryptoProperties,
)
from cyclonedx.output.json import JsonV1Dot6
from cyclonedx.schema import SchemaVersion
from cyclonedx.validation.json import JsonStrictValidator

from . import __version__
from .models import Family, Source, Usage
from .risk import ScoredFinding

_PRIMITIVE = {
    Usage.KEY_EXCHANGE: CryptoPrimitive.KEY_AGREE,
    Usage.SIGNATURE: CryptoPrimitive.SIGNATURE,
    Usage.ENCRYPTION: CryptoPrimitive.PKE,
    Usage.HASHING: CryptoPrimitive.HASH,
    Usage.KDF: CryptoPrimitive.KDF,
    Usage.UNKNOWN: CryptoPrimitive.UNKNOWN,
}
_FUNCTIONS = {
    Usage.KEY_EXCHANGE: [CryptoFunction.KEYGEN],
    Usage.SIGNATURE: [CryptoFunction.SIGN, CryptoFunction.VERIFY],
    Usage.ENCRYPTION: [CryptoFunction.ENCRYPT, CryptoFunction.DECRYPT],
    Usage.HASHING: [CryptoFunction.DIGEST],
    Usage.KDF: [CryptoFunction.KEYDERIVE],
    Usage.UNKNOWN: [CryptoFunction.UNKNOWN],
}
_QUANTUM_VULNERABLE = {Family.RSA, Family.ECC, Family.DH, Family.DSA}


def _ref(*parts: object) -> str:
    return "qs-" + hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12]


def build_cbom(scored: list[ScoredFinding]) -> Bom:
    """Group findings into algorithm assets (one per algorithm/size/usage) with occurrences."""
    bom = Bom()
    bom.metadata.tools.components.add(
        Component(name="quantumshift", version=__version__, type=ComponentType.APPLICATION)
    )

    groups: dict[tuple[str, str, str, str], list[ScoredFinding]] = defaultdict(list)
    for s in scored:
        f = s.finding
        if f.source is Source.DEPENDENCY:
            continue
        groups[(f.algorithm, f.family.value, f.key_size_or_curve or "", f.usage.value)].append(s)

    for (algo, family, key, usage), items in sorted(groups.items()):
        fam, use = Family(family), Usage(usage)
        param = key if key.isdigit() else None
        curve = key if key and not key.isdigit() and key != "unknown" else None
        name = f"{algo}-{key}" if key and key != "unknown" else algo
        occurrences = [
            Occurrence(
                location=(str(i.finding.location)),
                line=i.finding.location.line,
                additional_context=f"{i.finding.rule_id}: {i.finding.evidence}"[:300],
            )
            for i in items
        ]
        top = max(items, key=lambda i: i.score)
        props = [
            Property(name="quantumshift:family", value=family),
            Property(name="quantumshift:quantum-vulnerable",
                     value=str(fam in _QUANTUM_VULNERABLE).lower()),
            Property(name="quantumshift:max-priority-score", value=str(top.score)),
            Property(name="quantumshift:max-severity", value=top.severity.value),
            Property(name="quantumshift:min-confidence",
                     value=str(min(i.finding.confidence for i in items))),
            Property(name="quantumshift:finding-count", value=str(len(items))),
        ]
        comp = Component(
            name=name,
            type=ComponentType.CRYPTOGRAPHIC_ASSET,
            bom_ref=_ref(algo, family, key, usage),
            crypto_properties=CryptoProperties(
                asset_type=CryptoAssetType.ALGORITHM,
                algorithm_properties=AlgorithmProperties(
                    primitive=_PRIMITIVE[use],
                    parameter_set_identifier=param,
                    curve=curve,
                    crypto_functions=_FUNCTIONS[use],
                    # Level 0 = no quantum security. Only set where we know it.
                    nist_quantum_security_level=0 if fam in _QUANTUM_VULNERABLE else None,
                ),
            ),
            evidence=ComponentEvidence(occurrences=occurrences),
            properties=props,
        )
        bom.components.add(comp)

    for s in scored:
        f = s.finding
        if f.source is not Source.DEPENDENCY:
            continue
        bom.components.add(
            Component(
                name=f.library or f.algorithm,
                version=f.metadata.get("version") or None,
                type=ComponentType.LIBRARY,
                bom_ref=_ref("dep", f.location.file, f.library, f.metadata.get("version")),
                properties=[
                    Property(name="quantumshift:pqc-support", value=f.metadata.get("pqc_support", "unknown")),
                    Property(name="quantumshift:declared-in", value=str(f.location)),
                    Property(name="quantumshift:families", value=f.algorithm),
                ],
            )
        )
    return bom


def cbom_to_json(bom: Bom) -> str:
    return JsonV1Dot6(bom).output_as_string(indent=2)


def validate_cbom(json_text: str) -> list[str]:
    """Validate against the CycloneDX 1.6 JSON schema. Returns a list of error messages."""
    err = JsonStrictValidator(SchemaVersion.V1_6).validate_str(json_text)
    return [] if err is None else [str(err)]
