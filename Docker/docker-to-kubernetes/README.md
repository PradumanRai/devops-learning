# Docker to Kubernetes Migration

A hands-on cloud-native migration lab. Containerize a small application with Docker, then deploy it to Kubernetes using Deployments, Services, ConfigMaps, Ingress, and Persistent Volumes.

## Architecture

```text
                         Browser / curl
                               |
                         Ingress (HTTP)
                               |
                       Service: web (ClusterIP)
                               |
                    Deployment: web (2 replicas)
                         /           \
                    Pod 1             Pod 2
                       \               /
                        Persistent Volume Claim
                                  |
                         /data (shared app data)

ConfigMap ---------------------> application environment
Dockerfile -------------------> portable container image
```

> The sample app is intentionally small and uses Python's standard library. It exposes `/`, `/health`, `/ready`, `/config`, and `/visits`. The `/visits` endpoint writes a counter file to the mounted persistent volume so you can verify storage survives Pod replacement.

## Project structure

```text
docker-to-kubernetes/
├── app/
│   └── server.py
├── k8s/
│   ├── namespace.yaml
│   ├── configmap.yaml
│   ├── pvc.yaml
│   ├── deployment.yaml
│   ├── service.yaml
│   ├── ingress.yaml
│   └── kustomization.yaml
├── docker-compose.yml
├── Dockerfile
├── .dockerignore
├── .gitignore
├── Makefile
├── scripts/
│   ├── build.sh
│   ├── deploy.sh
│   ├── verify.sh
│   ├── rollback.sh
│   └── cleanup.sh
└── docs/
    ├── MIGRATION-GUIDE.md
    └── TROUBLESHOOTING.md
```

## Prerequisites

- Docker Engine and Docker Compose plugin
- A Kubernetes cluster: Minikube, kind, Docker Desktop Kubernetes, or a managed cluster
- `kubectl`
- An Ingress controller installed in the cluster for the Ingress exercise
- A default StorageClass for dynamic PVC provisioning (recommended)

Check tools:

```bash
docker --version
docker compose version
kubectl version --client
kubectl cluster-info
kubectl get nodes
kubectl get storageclass
```

## 1. Run with Docker first

```bash
docker build -t docker-to-kubernetes:1.0.0 .
docker run -d --name migration-demo -p 8080:8080 \
  -e APP_MESSAGE="Running in Docker" \
  -v migration-data:/data \
  docker-to-kubernetes:1.0.0

curl http://localhost:8080/health
curl http://localhost:8080/config
curl http://localhost:8080/visits
docker logs migration-demo
```

Expected health response:

```json
{"status":"healthy"}
```

Try persistent data, then recreate the container:

```bash
curl http://localhost:8080/visits
docker rm -f migration-demo
docker run -d --name migration-demo -p 8080:8080 \
  -e APP_MESSAGE="Running in Docker again" \
  -v migration-data:/data \
  docker-to-kubernetes:1.0.0
curl http://localhost:8080/visits
```

The visit counter should continue increasing because the named volume remains.

Or use Compose:

```bash
docker compose up -d --build
docker compose ps
curl http://localhost:8080/
docker compose down
```

`docker compose down` preserves the named volume. Use `docker compose down -v` only when you intentionally want to delete the demo data.

## 2. Build an image for Kubernetes

Build and tag the image:

```bash
docker build -t YOUR_DOCKERHUB_USERNAME/docker-to-kubernetes:1.0.0 .
```

Push it to Docker Hub:

```bash
docker login
docker push YOUR_DOCKERHUB_USERNAME/docker-to-kubernetes:1.0.0
```

Update `k8s/deployment.yaml` and replace the sample image value with your actual image:

```yaml
image: YOUR_DOCKERHUB_USERNAME/docker-to-kubernetes:1.0.0
```

For a local-only cluster, see the image-loading instructions in `docs/MIGRATION-GUIDE.md`.

## 3. Deploy to Kubernetes

Review the manifests before applying:

```bash
kubectl apply --dry-run=client -k k8s/
kubectl diff -k k8s/
```

Deploy:

```bash
kubectl apply -k k8s/
kubectl get all -n docker-migration
kubectl get pvc -n docker-migration
kubectl get pods -n docker-migration -o wide
```

Wait for the Deployment:

```bash
kubectl rollout status deployment/web -n docker-migration
```

Test without Ingress first using port-forward:

```bash
kubectl port-forward -n docker-migration svc/web 8080:80
```

In another terminal:

```bash
curl http://localhost:8080/health
curl http://localhost:8080/config
curl http://localhost:8080/visits
```

## 4. Configure Ingress

The Ingress resource requires an Ingress controller. Installing the resource alone does not install a controller.

Check:

```bash
kubectl get ingressclass
kubectl get pods -A | grep -i ingress
```

For Minikube:

```bash
minikube addons enable ingress
```

For kind or another cluster, install a compatible controller using its official installation instructions.

The manifest uses host `docker-migration.local`. Add a DNS record or a local hosts-file entry pointing that name to your cluster's Ingress IP, then browse to:

```text
http://docker-migration.local/
```

Get the Ingress address:

```bash
kubectl get ingress -n docker-migration
```

For a quick test without DNS, use the Ingress controller's reachable IP and a `Host` header:

```bash
curl -H 'Host: docker-migration.local' http://INGRESS_IP/
```

## 5. Verify persistence and scaling

```bash
kubectl get pvc -n docker-migration
kubectl get pv
kubectl scale deployment/web -n docker-migration --replicas=3
kubectl get pods -n docker-migration -o wide
kubectl rollout status deployment/web -n docker-migration
```

Write a few visits:

```bash
kubectl port-forward -n docker-migration svc/web 8080:80
# In another terminal:
curl http://localhost:8080/visits
```

Delete one Pod and confirm the Deployment recreates it:

```bash
kubectl get pods -n docker-migration
kubectl delete pod -n docker-migration POD_NAME
kubectl get pods -n docker-migration -w
```

The PVC is mounted at `/data`. The default PVC requests 1Gi with `ReadWriteOnce`; actual provisioning depends on the cluster's StorageClass. A single PVC is shared by the replicas in this demo. Some storage backends do not allow multiple nodes to mount an RWO volume concurrently. For a multi-node production workload, choose storage/access modes and application write semantics deliberately (for example, a database or object storage rather than a shared local file).

## 6. Update and rollback

Change `APP_MESSAGE` in `k8s/configmap.yaml`, then apply and check rollout:

```bash
kubectl apply -k k8s/
kubectl rollout status deployment/web -n docker-migration
kubectl rollout history deployment/web -n docker-migration
```

Rollback:

```bash
kubectl rollout undo deployment/web -n docker-migration
kubectl rollout status deployment/web -n docker-migration
```

## 7. Cleanup

```bash
kubectl delete -k k8s/
```

PVC deletion can delete dynamically provisioned storage depending on the StorageClass reclaim policy. Back up anything important before cleanup.

For the Docker Compose environment:

```bash
docker compose down
```

## Learning outcomes

- Build a small, non-root Docker image.
- Run the same image locally and in Kubernetes.
- Configure environment settings with a ConfigMap.
- Expose Pods internally through a Service.
- Route HTTP traffic through Ingress.
- Persist application data with a PVC/PV.
- Scale a Deployment, inspect health, and roll back a release.

## Production considerations

This is a learning project, not a production-ready reference architecture. Before production use, add TLS, resource requests/limits tuned from measurements, NetworkPolicies, image scanning/signing, secret management, backups, monitoring, and an appropriate storage design. Do not put credentials in ConfigMaps.
