# Docker CI/CD Pipeline

GitHub Actions pipeline: test -> build -> push to Docker Hub -> deploy via SSH.

## 1. Prepare the Ubuntu VM
```bash
unzip docker-cicd.zip && cd docker-cicd
./setup-ubuntu.sh
newgrp docker          # or log out and back in
```

## 2. Try it locally
```bash
./run-local.sh
curl http://localhost:8080/health
```

## 3. Push to GitHub
```bash
git init -b main
git add . && git commit -m "Initial commit"
git remote add origin https://github.com/<you>/docker-cicd.git
git push -u origin main
```

## 4. GitHub secrets (Settings -> Secrets and variables -> Actions)
| Secret | Value |
|---|---|
| DOCKERHUB_USERNAME | your Docker Hub username |
| DOCKERHUB_TOKEN | Docker Hub access token (Read & Write) |
| SERVER_HOST | deploy server IP/hostname |
| SERVER_USER | SSH user (must be in the docker group) |
| SERVER_SSH_KEY | private SSH key; public key goes in server ~/.ssh/authorized_keys |

Optional: create a `production` environment in repo settings to require manual approval.

## 5. Release a version
```bash
git tag v1.0.0 && git push --tags
```

## Image tags
| Trigger | Tags |
|---|---|
| push to main | latest, main, sha-xxxxxxx |
| tag v1.2.3 | 1.2.3, 1.2, sha-xxxxxxx |
| pull request | tests only |
