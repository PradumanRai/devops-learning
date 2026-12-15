# All Commands

## 1. Install Trivy
```bash
# macOS
brew install trivy
# Ubuntu/Debian
sudo apt-get install -y wget gnupg lsb-release
wget -qO - https://aquasecurity.github.io/trivy-repo/deb/public.key | sudo gpg --dearmor -o /usr/share/keyrings/trivy.gpg
echo "deb [signed-by=/usr/share/keyrings/trivy.gpg] https://aquasecurity.github.io/trivy-repo/deb $(lsb_release -sc) main" | sudo tee /etc/apt/sources.list.d/trivy.list
sudo apt-get update && sudo apt-get install -y trivy
trivy --version
```

## 2. Build and scan
```bash
docker build -t secure-demo:latest .
chmod +x scripts/scan.sh
./scripts/scan.sh secure-demo:latest              # HIGH,CRITICAL gate
./scripts/scan.sh secure-demo:latest CRITICAL     # stricter/looser threshold
```

## 3. Individual Trivy commands
```bash
trivy image secure-demo:latest                                  # full scan
trivy image --severity HIGH,CRITICAL secure-demo:latest         # filter severity
trivy image --ignore-unfixed secure-demo:latest                 # only fixable
trivy image --scanners secret secure-demo:latest                # secrets only
trivy image --scanners misconfig secure-demo:latest             # misconfigurations
trivy image --format json -o reports/out.json secure-demo:latest
trivy image --format sarif -o trivy.sarif secure-demo:latest
trivy image --format cyclonedx -o sbom.json secure-demo:latest  # SBOM
trivy image --exit-code 1 --severity CRITICAL secure-demo:latest # CI gate
trivy config .                                                  # scan Dockerfile/compose (IaC)
trivy fs .                                                      # scan project files
```

## 4. HTML report
```bash
python3 scripts/report.py reports/secure-demo_latest.json reports/secure-demo_latest.html
open reports/secure-demo_latest.html      # macOS (use xdg-open on Linux)
```

## 5. Non-root verification
```bash
docker inspect --format '{{.Config.User}}' secure-demo:latest
docker run --rm secure-demo:latest id
docker run --rm secure-demo:latest whoami
```

## 6. Docker secrets
```bash
echo "my-real-password" > secrets/db_password.txt
chmod 600 secrets/db_password.txt
docker compose up -d
docker compose exec app ls -l /run/secrets/
docker compose logs app
docker compose down

# Swarm-mode secrets (alternative)
docker swarm init
printf "my-real-password" | docker secret create db_password -
docker secret ls
```

## 7. Hardening checks
```bash
docker inspect secure-demo:latest | grep -i user
docker compose exec app touch /test            # should fail (read-only FS)
docker run --rm --cap-drop ALL --read-only --security-opt no-new-privileges:true secure-demo:latest id
```

## 8. Lint Dockerfile
```bash
docker run --rm -i hadolint/hadolint < Dockerfile
```

## 9. Compare vulnerable vs hardened (demo)
```bash
trivy image python:3.8 | tail -30
trivy image python:3.12-slim | tail -30
```

## 10. Image signing (stretch goal)
```bash
brew install cosign
cosign generate-key-pair
cosign sign --key cosign.key secure-demo:latest
cosign verify --key cosign.pub secure-demo:latest
```

## 11. Git / CI
```bash
git init && git add . && git commit -m "Docker security scanner"
git remote add origin <your-repo-url> && git push -u origin main
# Workflow runs automatically: .github/workflows/security-scan.yml
```

## 12. Cleanup
```bash
docker compose down -v
docker rmi secure-demo:latest
trivy clean --all
```
