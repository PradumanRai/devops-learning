# Private Docker Registry

Self-hosted registry (`registry:2`) with TLS, htpasswd authentication, and persistent storage.

```
client ──HTTPS(TLS)──► registry:5000 ──► ./data   (image storage)
          basic auth      │
                          └── ./auth/htpasswd (bcrypt)  ./certs (CA + server cert)
```

## Quick start (Ubuntu VM)
```bash
unzip private-registry.zip && cd private-registry
chmod +x setup.sh scripts/*.sh
./setup.sh                 # or: ./setup.sh registry.example.internal
./scripts/test-push-pull.sh
```
`setup.sh` installs Docker, creates a private CA and server certificate, asks for an admin
user, starts the registry, and makes this machine's Docker trust the CA.
The certificate only covers the host/IP you give setup, so use that same name from clients.

## Daily use
```bash
docker login <host>:5000
docker tag myapp:1.0 <host>:5000/myteam/myapp:1.0
docker push <host>:5000/myteam/myapp:1.0
docker pull <host>:5000/myteam/myapp:1.0
```

## Connect other machines
Copy `certs/ca.crt` (never `ca.key`) to the client, then:
```bash
sudo mkdir -p /etc/docker/certs.d/<host>:5000
sudo cp ca.crt /etc/docker/certs.d/<host>:5000/ca.crt
docker login <host>:5000
```
Also open TCP 5000 in `ufw` / your cloud security group: `sudo ufw allow 5000/tcp`.

## Management
| Task | Command |
|---|---|
| Add / change user | `scripts/add-user.sh <name>` |
| Remove user | `scripts/remove-user.sh <name>` |
| List images and tags | `scripts/list.sh` |
| Delete a tag | `scripts/delete-image.sh repo:tag` |
| Reclaim disk space | `scripts/gc.sh` |
| Backup | `scripts/backup.sh` |
| Logs | `docker compose logs -f registry` |
| Renew certs | `scripts/gen-certs.sh --force && docker compose restart` (then re-trust CA on clients) |

Server certs are valid 365 days; the CA is valid 10 years.

## Storage
Images live in `./data` (bind mount). To use bigger disk, mount it and change the `./data`
path in `docker-compose.yml`. Deleting a tag does not free space until `gc.sh` runs.

## Security notes
- Clients use TLS and basic auth. Don't expose port 5000 to the internet without a firewall or VPN.
- `certs/ca.key`, `certs/server.key`, `auth/` and backups are secrets; they are in `.gitignore`.
- Passwords are stored as bcrypt hashes.
- Trying plain HTTP or a wrong CA is rejected, which is what you want.

## Troubleshooting
| Error | Fix |
|---|---|
| `x509: certificate signed by unknown authority` | Install `ca.crt` under `/etc/docker/certs.d/<host>:5000/` |
| `x509: certificate is valid for X, not Y` | Use the host/IP the cert was made for, or regenerate with `EXTRA_SANS` |
| `unauthorized: authentication required` | `docker login <host>:5000` |
| `connection refused` / timeout | Check `docker ps`, firewall, and security group for port 5000 |
