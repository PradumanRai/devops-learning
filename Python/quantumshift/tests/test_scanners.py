import datetime
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import NameOID

from quantumshift.models import Family, Source
from quantumshift.policy import HostConfig, Policy
from quantumshift.scanners.config import scan_config
from quantumshift.scanners.deps import scan_dependencies
from quantumshift.scanners.tls import TlsInfo, findings_from_tls_info, scan_tls

FIXTURES = Path(__file__).parent.parent / "fixtures"


def test_dependency_scanner_fixtures() -> None:
    f = scan_dependencies(FIXTURES / "deps")
    libs = {x.library: x for x in f}
    assert {"cryptography", "pyjwt", "pycryptodome", "paramiko", "jsonwebtoken", "node-forge",
            "golang.org/x/crypto", "liboqs-python", "@noble/post-quantum"} <= set(libs)
    assert "requests" not in libs and "flask" not in libs and "express" not in libs
    assert all(x.source is Source.DEPENDENCY for x in f)
    assert libs["liboqs-python"].metadata["pqc_support"] == "yes"
    assert libs["pycryptodome"].metadata["pqc_support"] == "none"
    assert libs["cryptography"].metadata["version"] == "42.0.5"


def test_config_scanner_nginx_apache_sshd_jwt() -> None:
    f = scan_config(FIXTURES / "config")
    rules = {x.rule_id for x in f}
    assert {"CFG-NGINX-PROTOCOLS", "CFG-NGINX-CIPHERS", "CFG-NGINX-ECDH-CURVE", "CFG-APACHE-CURVES",
            "CFG-SSHD-KEX", "CFG-SSHD-SIG", "CFG-JWT-ALGORITHM"} <= rules
    nginx_curves = {x.key_size_or_curve for x in f if x.rule_id == "CFG-NGINX-ECDH-CURVE"}
    assert nginx_curves == {"X25519", "P-256"}
    hybrids = [x for x in f if x.metadata.get("hybrid") == "true"]
    assert any(x.algorithm == "X25519MLKEM768" for x in hybrids)
    assert all(x.source is Source.CONFIG for x in f)
    assert not any("AKIA" in x.evidence for x in f)


def _write_cert(tmp: Path) -> None:
    key = rsa.generate_private_key(65537, 2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "t.example")])
    now = datetime.datetime.now(datetime.UTC)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(1)
            .not_valid_before(now).not_valid_after(now + datetime.timedelta(days=30))
            .sign(key, hashes.SHA256()))
    (tmp / "server.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (tmp / "id.key").write_bytes(ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))


def test_pem_certificate_and_private_key(tmp_path: Path) -> None:
    _write_cert(tmp_path)
    f = {x.rule_id: x for x in scan_config(tmp_path)}
    cert = f["CFG-PEM-CERTIFICATE"]
    assert cert.algorithm == "RSA" and cert.key_size_or_curve == "2048"
    assert cert.metadata["signature_algorithm"]
    priv = f["CFG-PEM-PRIVATE-KEY"]
    assert priv.family is Family.ECC and priv.key_size_or_curve == "secp256r1"
    assert "PRIVATE KEY-----" not in priv.evidence  # key material never in evidence
    assert priv.metadata["warning"]


def test_tls_findings_from_info_hybrid_detection() -> None:
    info = TlsInfo("a.example", 443, protocols=["TLS 1.0", "TLS 1.3"],
                   groups=["X25519", "secp256r1", "X25519MLKEM768"],
                   cert_key_type="RSA", cert_key_size_or_curve="2048",
                   cert_signature_algorithm="sha256WithRSAEncryption")
    f = findings_from_tls_info(info)
    assert all(x.source is Source.TLS and x.location.host == "a.example" for x in f)
    assert any(x.metadata.get("hybrid") == "true" for x in f)
    assert all(x.metadata["hybrid_offered"] == "true" for x in f)
    assert any(x.rule_id == "TLS-LEGACY-PROTOCOL" for x in f)
    assert any(x.rule_id == "TLS-CERT-KEY" and x.family is Family.RSA for x in f)


def test_tls_scan_only_contacts_configured_hosts() -> None:
    contacted: list[tuple[str, int]] = []

    def fake(host: str, port: int) -> TlsInfo:
        contacted.append((host, port))
        return TlsInfo(host, port, groups=["x25519"]) if host != "bad.example" else \
            TlsInfo(host, port, error="timeout")

    pol = Policy(hosts=[HostConfig(host="ok.example"), HostConfig(host="bad.example", port=8443)])
    findings, errors = scan_tls(pol, collector=fake)
    assert contacted == [("ok.example", 443), ("bad.example", 8443)]
    assert len(findings) == 1 and errors == ["bad.example:8443: timeout"]
    assert scan_tls(Policy(), collector=fake) == ([], [])  # no hosts configured -> no contact


def test_symlinks_and_ignored_dirs_not_followed(tmp_path: Path) -> None:
    from quantumshift.rules import load_rules
    from quantumshift.scanners.code import scan_path

    code = "import hashlib\nhashlib.md5(b'x')\n"
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "a.py").write_text(code)
    outside = tmp_path.parent / "outside_secret.py"
    outside.write_text(code)
    (tmp_path / "link.py").symlink_to(outside)
    (tmp_path / "real.py").write_text(code)
    found = scan_path(tmp_path, load_rules())
    assert [f.location.file for f in found] == ["real.py"]
