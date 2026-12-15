# Docker Security Scanner

A DevSecOps starter that builds a hardened image and scans it with Trivy.

## Quick start
```bash
docker build -t secure-demo:latest .
./scripts/scan.sh secure-demo:latest          # fails on HIGH/CRITICAL or root user
open reports/secure-demo_latest.html          # HTML vulnerability report
docker compose up -d                          # run with secrets + hardening
```

## What it demonstrates
| Topic | Where |
|---|---|
| Trivy vuln/secret/misconfig scanning | `scripts/scan.sh` |
| Non-root container | `Dockerfile` (`USER 10001`), checked in `scan.sh` |
| Docker secrets (no env vars) | `docker-compose.yml`, `app/app.py` |
| Vulnerability reports | `scripts/report.py` -> `reports/*.html` |
| Hardening (read-only FS, cap_drop, no-new-privileges) | `docker-compose.yml` |
| CI/CD gate + SARIF upload | `.github/workflows/security-scan.yml` |

## Best practices checklist
- Minimal, pinned base image (use digests in prod); multi-stage builds
- Never `ENV`/`ARG` secrets; use Docker/Swarm/K8s secrets
- `.dockerignore` to keep secrets and `.git` out of the build context
- Drop capabilities, read-only root FS, `no-new-privileges`
- Scan on every build; fail the pipeline on fixable HIGH/CRITICAL
- Rebuild regularly to pick up base-image patches
- Lint with hadolint; sign images with cosign (stretch goal)

## Stretch goals
Scan IaC with `trivy config .`, generate SBOMs (`trivy image --format cyclonedx`), add cosign signing, Slack alerts, scan history dashboard.
