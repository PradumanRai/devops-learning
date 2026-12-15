# All Commands

## 1. Prerequisites
```bash
docker --version && docker compose version && curl --version
chmod +x scripts/*.sh
```

## 2. First-time start (blue = v1 live)
```bash
./scripts/init.sh v1
curl http://localhost:8080/            # {"color": "blue", "version": "v1"}
./scripts/status.sh
```

## 3. Deploy a new version (green)
```bash
./scripts/deploy.sh v2
curl http://localhost:8080/            # {"color": "green", "version": "v2"}
```

## 4. Deploy again (alternates back to blue)
```bash
./scripts/deploy.sh v3
```

## 5. Manual traffic switch / rollback
```bash
./scripts/switch.sh blue
./scripts/switch.sh green
./scripts/rollback.sh                  # back to previous color
```

## 6. Prove zero downtime
```bash
# Terminal 1
./scripts/load_test.sh 300
# Terminal 2 (while terminal 1 runs)
./scripts/deploy.sh v4
# Expect: "failures: 0" with a mix of old and new versions
```

## 7. Failure demos
```bash
# A) Unhealthy release: health check fails, deploy aborts, users never affected
./scripts/deploy.sh v5-bad

# B) Healthy but broken release: switches, verification fails, AUTO ROLLBACK
./scripts/deploy.sh v5-broken
```

## 8. Health check and inspection
```bash
docker compose --profile blue --profile green ps
docker inspect -f '{{.State.Health.Status}}' $(docker compose ps -q blue)
docker compose logs nginx
docker compose exec nginx nginx -t
cat nginx/upstream/active.conf
cat .state/active .state/previous
```

## 9. Cleanup
```bash
./scripts/cleanup.sh                                   # stop idle color
docker compose --profile blue --profile green down -v  # tear down everything
rm -f .env .state/*
```
