"""Config scanner: nginx, Apache, sshd_config, PEM certificates/keys, JWT algorithms in config."""

from __future__ import annotations

import re
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import dsa, ec, ed448, ed25519, rsa

from ..models import Family, Finding, Location, Source, Usage, make_finding_id
from ..redact import redact
from .code import MAX_FILE_BYTES, iter_source_files

PEM_EXTS = {".pem", ".crt", ".cer", ".key"}
JWT_CFG_EXTS = {".yml", ".yaml", ".json", ".toml", ".env", ".ini", ".properties", ".cfg"}
SKIP_NAMES = {"expected_findings.json", "cbom.json", "package-lock.json", "package.json"}
PEM_MAX_BYTES = 200_000


def _mk(rule: str, rel: str, line: int | None, algorithm: str, family: Family, usage: Usage,
        key: str | None, evidence: str, library: str, conf: float = 0.85,
        meta: dict[str, str] | None = None) -> Finding:
    return Finding(
        id=make_finding_id(rule, rel, line, algorithm, key),
        source=Source.CONFIG,
        location=Location(file=rel, line=line),
        algorithm=algorithm, family=family, key_size_or_curve=key, usage=usage,
        library=library, confidence=conf, evidence=redact(evidence), rule_id=rule,
        metadata=meta or {},
    )


# --- cipher / curve helpers ---------------------------------------------------------------------

_CURVE_NAMES = {"prime256v1": "P-256", "secp256r1": "P-256", "secp384r1": "P-384",
                "secp521r1": "P-521", "x25519": "X25519", "x448": "X448"}


def _curve_finding(rule: str, rel: str, line: int, curve: str, ev: str, lib: str) -> Finding | None:
    c = curve.strip()
    if not c or c.lower() == "auto":
        return None
    low = c.lower()
    if "mlkem" in low or "kyber" in low:  # hybrid post-quantum group: informational
        return _mk(rule, rel, line, c, Family.OTHER, Usage.KEY_EXCHANGE, None, ev, lib, 0.9,
                   {"hybrid": "true"})
    return _mk(rule, rel, line, "ECDH", Family.ECC, Usage.KEY_EXCHANGE,
               _CURVE_NAMES.get(low, c), ev, lib)


def _cipher_findings(rule: str, rel: str, line: int, ciphers: str, ev: str, lib: str
                     ) -> list[Finding]:
    fams: dict[str, Finding] = {}
    for tok in re.split(r"[:,\s]+", ciphers):
        t = tok.strip().upper()
        if not t or t[0] in "!-+@" or t in {"HIGH", "MEDIUM", "LOW", "ALL", "DEFAULT", "COMPLEMENTOFDEFAULT"}:
            continue
        if t.startswith(("ECDHE", "ECDH-")) or "ECDHE" in t:
            fams.setdefault("ECC", _mk(rule, rel, line, "ECDHE", Family.ECC, Usage.KEY_EXCHANGE,
                                       None, ev, lib, 0.8))
        elif t.startswith(("DHE", "EDH", "DH-")) or "-DHE-" in t:
            fams.setdefault("DH", _mk(rule, rel, line, "DHE", Family.DH, Usage.KEY_EXCHANGE,
                                      None, ev, lib, 0.8))
        elif t.startswith(("TLS_AES", "TLS_CHACHA")):
            continue  # TLS 1.3 suites say nothing about key exchange
        elif "RSA" in t or re.match(r"^(AES|CAMELLIA|DES|3DES|SEED)[\w-]*-SHA", t):
            fams.setdefault("RSA", _mk(rule, rel, line, "RSA key transport", Family.RSA,
                                       Usage.KEY_EXCHANGE, None, ev, lib, 0.7))
    return list(fams.values())


def _protocol_findings(rule: str, rel: str, line: int, protos: str, ev: str, lib: str
                       ) -> list[Finding]:
    out = []
    for tok in re.split(r"[\s,]+", protos):
        if tok.lstrip("+").upper() in {"TLSV1", "TLSV1.0", "TLSV1.1", "SSLV3", "SSLV2"}:
            out.append(_mk(rule, rel, line, tok.lstrip("+"), Family.OTHER, Usage.KEY_EXCHANGE,
                           None, ev, lib, 0.9, {"legacy_protocol": "true"}))
    return out


# --- nginx / Apache ---------------------------------------------------------------------------

_NGINX_HINT = re.compile(r"^\s*ssl_(protocols|ciphers|ecdh_curve|certificate)\b", re.M)
_APACHE_HINT = re.compile(r"^\s*SSL(Protocol|CipherSuite|OpenSSLConfCmd|CertificateFile)\b", re.M | re.I)


def scan_nginx(text: str, rel: str) -> list[Finding]:
    out: list[Finding] = []
    for i, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip().rstrip(";")
        m = re.match(r"ssl_(protocols|ciphers|ecdh_curve)\s+(.+)$", line)
        if not m:
            continue
        kind, val = m.group(1), m.group(2).strip().strip("'\"")
        if kind == "ecdh_curve":
            for c in val.split(":"):
                f = _curve_finding("CFG-NGINX-ECDH-CURVE", rel, i, c, raw, "nginx")
                if f:
                    out.append(f)
        elif kind == "ciphers":
            out += _cipher_findings("CFG-NGINX-CIPHERS", rel, i, val, raw, "nginx")
        else:
            out += _protocol_findings("CFG-NGINX-PROTOCOLS", rel, i, val, raw, "nginx")
    return out


def scan_apache(text: str, rel: str) -> list[Finding]:
    out: list[Finding] = []
    for i, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        m = re.match(r"(?i)SSLCipherSuite\s+(.+)$", line)
        if m:
            out += _cipher_findings("CFG-APACHE-CIPHERS", rel, i, m.group(1).strip("'\""), raw, "apache")
            continue
        m = re.match(r"(?i)SSLProtocol\s+(.+)$", line)
        if m:
            out += _protocol_findings("CFG-APACHE-PROTOCOL", rel, i, m.group(1), raw, "apache")
            continue
        m = re.match(r"(?i)SSLOpenSSLConfCmd\s+(?:Curves|Groups)\s+(\S+)", line)
        if m:
            for c in m.group(1).split(":"):
                f = _curve_finding("CFG-APACHE-CURVES", rel, i, c, raw, "apache")
                if f:
                    out.append(f)
    return out


# --- sshd -------------------------------------------------------------------------------------

_SSH_KEX = {
    "diffie-hellman-group1-sha1": ("DH", Family.DH, "1024"),
    "diffie-hellman-group14-sha1": ("DH", Family.DH, "2048"),
    "diffie-hellman-group14-sha256": ("DH", Family.DH, "2048"),
    "diffie-hellman-group16-sha512": ("DH", Family.DH, "4096"),
    "diffie-hellman-group-exchange-sha256": ("DH", Family.DH, None),
    "curve25519-sha256": ("ECDH", Family.ECC, "X25519"),
    "curve25519-sha256@libssh.org": ("ECDH", Family.ECC, "X25519"),
    "ecdh-sha2-nistp256": ("ECDH", Family.ECC, "P-256"),
    "ecdh-sha2-nistp384": ("ECDH", Family.ECC, "P-384"),
    "ecdh-sha2-nistp521": ("ECDH", Family.ECC, "P-521"),
}
_SSH_SIG = {
    "ssh-rsa": ("RSA", Family.RSA, None), "rsa-sha2-256": ("RSA", Family.RSA, None),
    "rsa-sha2-512": ("RSA", Family.RSA, None), "ssh-dss": ("DSA", Family.DSA, "1024"),
    "ecdsa-sha2-nistp256": ("ECDSA", Family.ECC, "P-256"),
    "ecdsa-sha2-nistp384": ("ECDSA", Family.ECC, "P-384"),
    "ecdsa-sha2-nistp521": ("ECDSA", Family.ECC, "P-521"),
    "ssh-ed25519": ("Ed25519", Family.ECC, "Ed25519"),
}


def scan_sshd(text: str, rel: str) -> list[Finding]:
    out: list[Finding] = []
    for i, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        m = re.match(r"(?i)(KexAlgorithms|HostKeyAlgorithms|PubkeyAcceptedAlgorithms|"
                     r"PubkeyAcceptedKeyTypes)\s+(.+)$", line)
        if not m:
            continue
        directive, values = m.group(1).lower(), m.group(2)
        for v in values.lstrip("+-^").split(","):
            v = v.strip()
            if directive == "kexalgorithms":
                hit = _SSH_KEX.get(v)
                if hit:
                    out.append(_mk("CFG-SSHD-KEX", rel, i, hit[0], hit[1], Usage.KEY_EXCHANGE,
                                   hit[2], raw, "openssh", 0.9))
                elif "mlkem" in v or "sntrup" in v:
                    out.append(_mk("CFG-SSHD-KEX", rel, i, v, Family.OTHER, Usage.KEY_EXCHANGE,
                                   None, raw, "openssh", 0.9, {"hybrid": "true"}))
            else:
                hit = _SSH_SIG.get(v)
                if hit:
                    out.append(_mk("CFG-SSHD-SIG", rel, i, hit[0], hit[1], Usage.SIGNATURE,
                                   hit[2], raw, "openssh", 0.9))
    return out


# --- JWT algorithms in config -----------------------------------------------------------------

_JWT_ALG = re.compile(
    r"""(?ix)["']?(?:jwt[_.-]?)?(?:signing[_.-]?)?(?:alg|algorithm|algorithms)["']?\s*[:=]\s*
        \[?\s*["']?(?P<alg>(?:RS|PS|ES)(?:256|384|512)|EdDSA)["']?"""
)


def scan_jwt_config(text: str, rel: str) -> list[Finding]:
    out: list[Finding] = []
    for i, raw in enumerate(text.splitlines(), 1):
        m = _JWT_ALG.search(raw)
        if m:
            alg = m.group("alg")
            fam = Family.RSA if alg[:2] in ("RS", "PS") else Family.ECC
            out.append(_mk("CFG-JWT-ALGORITHM", rel, i, alg, fam, Usage.SIGNATURE, None, raw,
                           "jwt-config", 0.7))
    return out


# --- PEM files ----------------------------------------------------------------------------------


def _pubkey_info(pub: object) -> tuple[str, Family, str | None]:
    if isinstance(pub, rsa.RSAPublicKey):
        return "RSA", Family.RSA, str(pub.key_size)
    if isinstance(pub, ec.EllipticCurvePublicKey):
        return "ECDSA", Family.ECC, pub.curve.name
    if isinstance(pub, dsa.DSAPublicKey):
        return "DSA", Family.DSA, str(pub.key_size)
    if isinstance(pub, ed25519.Ed25519PublicKey):
        return "Ed25519", Family.ECC, "Ed25519"
    if isinstance(pub, ed448.Ed448PublicKey):
        return "Ed448", Family.ECC, "Ed448"
    return "UNKNOWN", Family.OTHER, None


def scan_pem(data: bytes, rel: str) -> list[Finding]:
    out: list[Finding] = []
    if b"BEGIN CERTIFICATE" in data:
        try:
            cert = x509.load_pem_x509_certificate(data)
        except ValueError:
            return out
        algo, fam, key = _pubkey_info(cert.public_key())
        sig = getattr(cert.signature_algorithm_oid, "_name", str(cert.signature_algorithm_oid))
        out.append(_mk("CFG-PEM-CERTIFICATE", rel, 1, algo, fam, Usage.SIGNATURE, key,
                       f"X.509 certificate: {algo} {key or ''}, signature {sig}", "x509", 0.99,
                       {"signature_algorithm": str(sig),
                        "not_after": cert.not_valid_after_utc.date().isoformat()}))
    if re.search(rb"BEGIN (RSA |EC |DSA |ENCRYPTED |)PRIVATE KEY", data):
        meta = {"warning": "private key stored in repository"}
        try:
            priv = serialization.load_pem_private_key(data, password=None)
            algo, fam, key = _pubkey_info(priv.public_key())
            out.append(_mk("CFG-PEM-PRIVATE-KEY", rel, 1, algo, fam, Usage.UNKNOWN, key,
                           f"PEM private key ({algo} {key or ''}); contents redacted", "pem",
                           0.99, meta))
        except (ValueError, TypeError):
            out.append(_mk("CFG-PEM-PRIVATE-KEY", rel, 1, "UNKNOWN", Family.OTHER, Usage.UNKNOWN,
                           None, "PEM private key (encrypted or unparsable); contents redacted",
                           "pem", 0.4, meta))
    return out


# --- driver ---------------------------------------------------------------------------------------


def scan_config_file(path: Path, rel: str) -> list[Finding]:
    name = path.name
    suffix = path.suffix.lower()
    if name in SKIP_NAMES:
        return []
    try:
        size = path.stat().st_size
    except OSError:
        return []
    if suffix in PEM_EXTS:
        if size > PEM_MAX_BYTES:
            return []
        return scan_pem(path.read_bytes(), rel)
    if size > MAX_FILE_BYTES:
        return []
    is_sshd = name == "sshd_config" or ("sshd_config.d" in path.parts and suffix == ".conf")
    is_conf = suffix in {".conf", ".cnf"} or name.endswith(".conf.j2")
    is_cfg = suffix in JWT_CFG_EXTS or name.startswith(".env")
    if not (is_sshd or is_conf or is_cfg):
        return []
    text = path.read_text("utf-8", errors="replace")
    out: list[Finding] = []
    if is_sshd:
        out += scan_sshd(text, rel)
    elif is_conf:
        if _NGINX_HINT.search(text):
            out += scan_nginx(text, rel)
        if _APACHE_HINT.search(text):
            out += scan_apache(text, rel)
    if is_cfg:
        out += scan_jwt_config(text, rel)
    return out


def scan_config(root: Path, ignore_dirs: frozenset[str] | None = None) -> list[Finding]:
    root = root.resolve()
    base = root if root.is_dir() else root.parent
    kwargs = {"ignore_dirs": ignore_dirs} if ignore_dirs is not None else {}
    out: list[Finding] = []
    for p in iter_source_files(root, **kwargs):
        out.extend(scan_config_file(p, p.relative_to(base).as_posix()))
    return sorted(out, key=lambda f: f.sort_key())
