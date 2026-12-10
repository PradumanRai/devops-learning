"""TLS scanner. Only hosts explicitly listed in quantumshift.yml are ever contacted.

The network collection step is isolated in `collect_tls_info` (uses sslyze, an optional
dependency) so that conversion to findings can be unit-tested with mocked data.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..models import Family, Finding, Location, Source, Usage, make_finding_id
from ..policy import Policy

AUTHORIZATION_NOTICE = (
    "TLS scanning sends real handshakes to the hosts listed in quantumshift.yml. "
    "Only scan systems you own or are explicitly authorized to test."
)
LEGACY_PROTOCOLS = {"SSL 2.0", "SSL 3.0", "TLS 1.0", "TLS 1.1"}


@dataclass
class TlsInfo:
    host: str
    port: int
    protocols: list[str] = field(default_factory=list)  # e.g. ["TLS 1.2", "TLS 1.3"]
    groups: list[str] = field(default_factory=list)  # key exchange groups / curves offered
    cert_key_type: str | None = None  # RSA | ECC | DSA
    cert_key_size_or_curve: str | None = None
    cert_signature_algorithm: str | None = None
    error: str | None = None


def _is_hybrid(group: str) -> bool:
    g = group.lower()
    return "mlkem" in g or "kyber" in g


def findings_from_tls_info(info: TlsInfo) -> list[Finding]:
    """Convert collected TLS facts to normalized findings (pure function, easy to test)."""
    loc = Location(host=info.host, port=info.port)
    hybrid = any(_is_hybrid(g) for g in info.groups)
    meta = {"hybrid_offered": "true" if hybrid else "not_detected"}
    out: list[Finding] = []

    def add(rule: str, algo: str, fam: Family, usage: Usage, key: str | None, ev: str,
            conf: float, extra: dict[str, str] | None = None) -> None:
        out.append(Finding(
            id=make_finding_id(rule, info.host, info.port, algo, key),
            source=Source.TLS, location=loc, algorithm=algo, family=fam, key_size_or_curve=key,
            usage=usage, library="sslyze", confidence=conf, evidence=ev, rule_id=rule,
            metadata={**meta, **(extra or {})},
        ))

    for g in sorted(set(info.groups)):
        low = g.lower()
        if _is_hybrid(g):
            add("TLS-KEX-HYBRID", g, Family.OTHER, Usage.KEY_EXCHANGE, None,
                f"group {g} offered", 0.9, {"hybrid": "true"})
        elif low.startswith("ffdhe"):
            add("TLS-KEX-GROUP", "DHE", Family.DH, Usage.KEY_EXCHANGE, g, f"group {g} offered", 0.9)
        else:
            add("TLS-KEX-GROUP", "ECDHE", Family.ECC, Usage.KEY_EXCHANGE, g, f"group {g} offered", 0.9)
    for proto in info.protocols:
        if proto in LEGACY_PROTOCOLS:
            add("TLS-LEGACY-PROTOCOL", proto, Family.OTHER, Usage.KEY_EXCHANGE, None,
                f"{proto} accepted", 0.95, {"legacy_protocol": "true"})
    if info.cert_key_type:
        fam = Family(info.cert_key_type) if info.cert_key_type in Family.__members__ else Family.OTHER
        add("TLS-CERT-KEY", info.cert_key_type, fam, Usage.SIGNATURE, info.cert_key_size_or_curve,
            f"certificate key {info.cert_key_type} {info.cert_key_size_or_curve or ''}; "
            f"signature {info.cert_signature_algorithm or 'unknown'}", 0.98,
            {"signature_algorithm": info.cert_signature_algorithm or ""})
    return out


def collect_tls_info(host: str, port: int) -> TlsInfo:  # pragma: no cover - needs network
    """Run sslyze against one host. Not exercised by unit tests (network required).

    Written against the sslyze 6.x API; verify against your installed version.
    Hybrid groups may not be listed by sslyze's curve probe, so absence of a hybrid group is
    reported as "not_detected", never as "not supported".
    """
    try:
        from sslyze import (
            ScanCommand,
            Scanner,
            ServerNetworkLocation,
            ServerScanRequest,
        )
    except ImportError:
        return TlsInfo(host, port, error="sslyze is not installed (pip install quantumshift[tls])")
    try:
        request = ServerScanRequest(
            server_location=ServerNetworkLocation(host, port),
            scan_commands={
                ScanCommand.SSL_2_0_CIPHER_SUITES, ScanCommand.SSL_3_0_CIPHER_SUITES,
                ScanCommand.TLS_1_0_CIPHER_SUITES, ScanCommand.TLS_1_1_CIPHER_SUITES,
                ScanCommand.TLS_1_2_CIPHER_SUITES, ScanCommand.TLS_1_3_CIPHER_SUITES,
                ScanCommand.ELLIPTIC_CURVES, ScanCommand.CERTIFICATE_INFO,
            },
        )
        scanner = Scanner()
        scanner.queue_scans([request])
        info = TlsInfo(host, port)
        for result in scanner.get_results():
            sr = result.scan_result
            for label, attr in [("SSL 2.0", "ssl_2_0_cipher_suites"), ("SSL 3.0", "ssl_3_0_cipher_suites"),
                                ("TLS 1.0", "tls_1_0_cipher_suites"), ("TLS 1.1", "tls_1_1_cipher_suites"),
                                ("TLS 1.2", "tls_1_2_cipher_suites"), ("TLS 1.3", "tls_1_3_cipher_suites")]:
                res = getattr(sr, attr).result
                if res is not None and res.accepted_cipher_suites:
                    info.protocols.append(label)
            curves = sr.elliptic_curves.result
            if curves is not None:
                info.groups = [c.name for c in curves.supported_curves or []]
            ci = sr.certificate_info.result
            if ci is not None and ci.certificate_deployments:
                leaf = ci.certificate_deployments[0].received_certificate_chain[0]
                from ..scanners.config import _pubkey_info

                algo, fam, key = _pubkey_info(leaf.public_key())
                info.cert_key_type = fam.value
                info.cert_key_size_or_curve = key
                info.cert_signature_algorithm = getattr(leaf.signature_algorithm_oid, "_name", None)
        return info
    except Exception as exc:  # noqa: BLE001 - report any scanner failure per host
        return TlsInfo(host, port, error=f"{type(exc).__name__}: {exc}")


def scan_tls(policy: Policy, collector=collect_tls_info) -> tuple[list[Finding], list[str]]:  # type: ignore[no-untyped-def]
    """Scan only hosts listed in the policy. Returns (findings, error messages)."""
    findings: list[Finding] = []
    errors: list[str] = []
    for h in policy.hosts:
        info = collector(h.host, h.port)
        if info.error:
            errors.append(f"{h.host}:{h.port}: {info.error}")
            continue
        findings.extend(findings_from_tls_info(info))
    return findings, errors
