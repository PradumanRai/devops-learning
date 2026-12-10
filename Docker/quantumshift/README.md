# QuantumShift

Open-source CLI that scans a codebase for **quantum-vulnerable cryptography** (RSA, ECC/ECDH/ECDSA,
DH, DSA, weak hashes), ranks findings by **data lifetime** (Mosca's inequality), and writes a
**CycloneDX CBOM**. Scanning is local and deterministic; no source code ever leaves your machine.

> Status: **Phases 1 and 2 of the build prompts are implemented** (code, dependency, config and
> TLS scanning, CBOM, risk engine). The breakage predictor, fix engine, HTML/SARIF reports, GitHub
> Action and release hardening (Phases 3 to 5) are not built yet. See "Limitations".

## Install

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"          # add ",tls" for live TLS scanning via sslyze
```

## Quickstart

```bash
quantumshift init                                   # writes quantumshift.yml (review the assumptions!)
quantumshift scan .                                 # rich table of findings
quantumshift scan . --explain                       # show how every score was computed
quantumshift scan . --cbom cbom.json                # CycloneDX 1.6 CBOM, schema-validated
quantumshift scan . --policy quantumshift.yml --fail-on high   # non-zero exit for CI
quantumshift scan . --json                          # machine-readable findings
quantumshift scan . --tls --policy quantumshift.yml # also scan hosts listed in the policy file
```

Exit codes: `0` ok, `1` findings at/above `--fail-on`, `2` bad input/policy, `3` CBOM failed validation.

## What is scanned

| Source | What | Files |
|---|---|---|
| code | Python, JavaScript, TypeScript call patterns (tree-sitter) | `.py .js .jsx .mjs .cjs .ts .tsx` |
| dependency | crypto libraries and their PQC support (`data/crypto_libraries.yml`) | `requirements.txt poetry.lock package-lock.json go.sum` |
| config | nginx, Apache, sshd, PEM certs/keys, JWT algorithms in config | `*.conf sshd_config *.pem *.crt *.key *.yml *.json *.toml .env` |
| tls | live handshake facts via sslyze, **only hosts in `quantumshift.yml`**, only with `--tls` | n/a |

`node_modules`, `vendor`, `build`, `dist`, `.git`, virtualenvs etc. are skipped; symlinks are not
followed; files over 1 MB are skipped; evidence snippets are redacted and trimmed.

## Policy file (`quantumshift.yml`)

Defines scan paths, TLS hosts, **data classes** (`retention_years`, `sensitivity`), path rules mapping
files to data classes/exposure, `fail_on`, and the planning assumptions
`years_to_crqc` (Z, default 15) and `migration_years` (Y, default 5). **Z is an assumption, not a
prediction.** Mosca: you are late when `X + Y > Z`, where X is the data's retention time.

## Risk scoring

```
score = 100 × algorithm × usage × data-lifetime × exposure × sensitivity × (0.5 + 0.5·confidence)
```

All weights and severity thresholds live in `src/quantumshift/data/risk_weights.yml`; override with
`risk_weights:` in the policy. Every finding carries a plain-language explanation (`--explain`). Changing
`retention_years` for a data class changes the ranking, and the explanation shows why. Hybrid
post-quantum groups score 0 (informational). See `docs/risk.md`.

## Rule format

Rules are YAML in `src/quantumshift/rules/` (add more with `--rules DIR`). Example:

```yaml
rules:
  - id: PY-CRYPTOGRAPHY-RSA-KEYGEN
    language: python                  # python | javascript (TypeScript uses javascript rules)
    description: RSA key generation with pyca/cryptography.
    call: [rsa.generate_private_key]  # dotted suffix match on the callee
    algorithm: RSA
    family: RSA                       # RSA|ECC|DH|DSA|AES|SHA|OTHER
    usage: unknown                    # key_exchange|signature|encryption|hashing|kdf|unknown
    library: cryptography
    confidence: 0.95                  # base; lowered when values can't be resolved
    imports: [cryptography]           # optional: confidence ×0.6 if the file doesn't import these
    extract:
      key_size: {arg: key_size, position: 1, kind: int}   # kinds: int|string|string_list|name
    tests:                            # REQUIRED: positive and negative examples
      positive: ["from cryptography.hazmat.primitives.asymmetric import rsa\nrsa.generate_private_key(65537, 2048)\n"]
      negative: ["x = generate_private_key(65537, 2048)\n"]
```

A `selector` (an argument whose *value* decides whether the rule fires, e.g. JWT `algorithm="RS256"`)
maps values to algorithm/family/usage; see the JWT rules. Constants in the same file
(`KEY_BITS = 2048`) are resolved; unresolved values become `unknown` with lower confidence.

**Adding a rule:** add it to a YAML file, include positive and negative `tests`, run `pytest`
(`tests/test_rules.py` executes every example automatically), then add a fixture + `expected_findings.json`
entry if it should appear in the golden scans.

## Development

```bash
pytest && ruff check . && mypy
```

Layout: `src/quantumshift/{models,rules,risk,policy,cbom,pipeline,cli}.py`, `scanners/{code,deps,config,tls}.py`,
`rules/*.yml`, `data/*.yml`, `fixtures/` (golden tests), `tests/`, `docs/`.

## Limitations (honest list)

- Detection is call-pattern based within a single file. No cross-file data flow, no reachability analysis,
  aliased imports/dynamic dispatch can be missed, and RSA/EC keygen usage (signature vs encryption) is
  reported as `unknown` unless the code reveals it.
- Dependency presence does not prove usage (confidence 0.5). The library knowledge base is hand curated, has
  no verified minimum PQC versions yet (`pqc_min_version: null`), and goes stale: re-verify before relying on it.
- The sslyze adapter (`collect_tls_info`) is **untested against a live server** here; conversion to findings is
  unit-tested with mocked data. Hybrid groups may not be reported by sslyze, so absence is "not_detected".
- Rules ship at the package path `src/quantumshift/rules/` (not a top-level `rules/`) so they install with pip.
- Not implemented yet: breakage predictor, fix engine/PRs, HTML/SARIF reports, diff mode, GitHub Action,
  parallel scanning and the Phase 5 hardening pass. Verify current liboqs, sslyze and CycloneDX APIs before
  building on them.
- The LICENSE file is a short Apache-2.0 notice; replace it with the full text before publishing.
