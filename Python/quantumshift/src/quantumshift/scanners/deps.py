"""Dependency scanner: lockfiles/manifests matched against the crypto library knowledge base."""

from __future__ import annotations

import json
import re
import tomllib
from importlib import resources
from pathlib import Path

import yaml

from ..models import Family, Finding, Location, Source, Usage, make_finding_id
from ..redact import redact
from .code import MAX_FILE_BYTES, iter_source_files

DEP_FILES = {"requirements.txt", "poetry.lock", "package-lock.json", "go.sum"}


def load_kb(path: Path | None = None) -> dict[tuple[str, str], dict[str, object]]:
    text = (
        path.read_text("utf-8")
        if path
        else (resources.files("quantumshift") / "data" / "crypto_libraries.yml").read_text("utf-8")
    )
    data = yaml.safe_load(text)
    return {(lib["ecosystem"], lib["name"].lower()): lib for lib in data["libraries"]}


def _norm_pypi(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


_REQ = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*(?:(==|>=|~=|<=|>|<)\s*([^\s;,#]+))?")


def parse_requirements(text: str) -> list[tuple[str, str | None, int]]:
    out: list[tuple[str, str | None, int]] = []
    for i, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if not s or s.startswith(("#", "-")):
            continue
        m = _REQ.match(s)
        if m:
            out.append((_norm_pypi(m.group(1)), m.group(3), i))
    return out


def parse_poetry_lock(text: str) -> list[tuple[str, str | None, int]]:
    data = tomllib.loads(text)
    return [(_norm_pypi(p["name"]), p.get("version"), 0) for p in data.get("package", [])]


def parse_package_lock(text: str) -> list[tuple[str, str | None, int]]:
    data = json.loads(text)
    out: list[tuple[str, str | None, int]] = []
    for key, val in (data.get("packages") or {}).items():
        if key.startswith("node_modules/"):
            name = key.split("node_modules/")[-1]
            out.append((name.lower(), val.get("version"), 0))
    for name, val in (data.get("dependencies") or {}).items():  # lockfile v1
        out.append((name.lower(), val.get("version"), 0))
    return out


def parse_go_sum(text: str) -> list[tuple[str, str | None, int]]:
    seen: set[tuple[str, str]] = set()
    out: list[tuple[str, str | None, int]] = []
    for i, line in enumerate(text.splitlines(), 1):
        parts = line.split()
        if len(parts) >= 2:
            ver = parts[1].removesuffix("/go.mod")
            if (parts[0], ver) not in seen:
                seen.add((parts[0], ver))
                out.append((parts[0].lower(), ver, i))
    return out


_PARSERS = {
    "requirements.txt": ("pypi", parse_requirements),
    "poetry.lock": ("pypi", parse_poetry_lock),
    "package-lock.json": ("npm", parse_package_lock),
    "go.sum": ("go", parse_go_sum),
}


def scan_dependency_file(path: Path, rel: str, kb: dict[tuple[str, str], dict[str, object]]
                         ) -> list[Finding]:
    ecosystem, parser = _PARSERS[path.name]
    try:
        if path.stat().st_size > MAX_FILE_BYTES * 20:  # lockfiles can be large
            return []
        entries = parser(path.read_text("utf-8", errors="replace"))
    except (OSError, ValueError, json.JSONDecodeError, tomllib.TOMLDecodeError):
        return []
    findings: list[Finding] = []
    for name, version, line in entries:
        lib = kb.get((ecosystem, name))
        if lib is None:
            continue
        families = [str(f) for f in lib["families"]]  # type: ignore[attr-defined]
        pqc = str(lib["pqc_support"])
        ev = redact(f"{name}=={version}" if version else name)
        findings.append(
            Finding(
                id=make_finding_id("DEP", rel, name, version),
                source=Source.DEPENDENCY,
                location=Location(file=rel, line=line or None),
                algorithm="/".join(families) if families else "post-quantum" if pqc == "yes" else "n/a",
                family=Family(families[0]) if families else Family.OTHER,
                key_size_or_curve=None,
                usage=Usage.UNKNOWN,
                library=name,
                # Presence of a library does not prove usage, so confidence stays modest.
                confidence=0.5 if families else 0.3,
                evidence=ev,
                rule_id="DEP-CRYPTO-LIBRARY",
                metadata={
                    "ecosystem": ecosystem,
                    "version": version or "",
                    "pqc_support": pqc,
                    "note": str(lib.get("note", "")),
                },
            )
        )
    return findings


def scan_dependencies(root: Path, kb: dict[tuple[str, str], dict[str, object]] | None = None,
                      ignore_dirs: frozenset[str] | None = None) -> list[Finding]:
    kb = kb if kb is not None else load_kb()
    root = root.resolve()
    base = root if root.is_dir() else root.parent
    out: list[Finding] = []
    kwargs = {"ignore_dirs": ignore_dirs} if ignore_dirs is not None else {}
    for p in iter_source_files(root, **kwargs):
        if p.name in DEP_FILES:
            out.extend(scan_dependency_file(p, p.relative_to(base).as_posix(), kb))
    return sorted(out, key=lambda f: f.sort_key())
