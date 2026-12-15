# Blue-Green Deployment Using Docker

Release new versions with zero downtime: run the new version alongside the live one,
verify it, then flip Nginx over. The old version stays warm for instant rollback.

```
            +--> blue  (v1, live)
 user --> nginx
            +--> green (v2, idle -> health check -> smoke test -> switch)
```

## Deploy flow (`scripts/deploy.sh`)
1. Build and start the **idle** color with the new version
2. Wait for Docker health check = `healthy` (abort if not; users unaffected)
3. Smoke test the new color directly from the nginx container
4. Validate (`nginx -t`) and gracefully reload nginx to switch traffic
5. Verify 10 live requests return 200; otherwise **auto-rollback**

## Components
| Requirement | Implementation |
|---|---|
| Blue/green environments | `blue` and `green` services (compose profiles) |
| Nginx traffic switching | `nginx/upstream/active.conf` rewritten + graceful reload |
| Health checks | Compose `healthcheck` on `/health`, polled by `wait_healthy` |
| Rollback | `scripts/rollback.sh` + automatic rollback in `deploy.sh` |

See `COMMANDS.md` to run everything.

## Production notes
Use an image registry and immutable tags; keep DB migrations backward-compatible
(both versions run against the same DB during a switch); add metrics-based verification;
in Kubernetes the same pattern uses two Deployments and a Service selector swap.
