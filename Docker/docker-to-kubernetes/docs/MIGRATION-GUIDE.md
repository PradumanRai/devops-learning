# Migration Guide: Docker to Kubernetes

## 1. Map Docker concepts to Kubernetes

| Docker / Compose concept | Kubernetes resource | Purpose |
|---|---|---|
| Docker image | Container image in Pod spec | Same packaged application |
| Compose service/container replicas | Deployment + Pods | Desired replica count and self-healing |
| Published/internal container port | Service | Stable in-cluster endpoint |
| Environment values | ConfigMap | Non-sensitive configuration |
| Docker named volume | PersistentVolumeClaim backed by PersistentVolume | Persistent storage |
| Reverse proxy / host routing | Ingress + Ingress controller | HTTP(S) routing into the cluster |

## 2. Build and publish

Build the image, tag it with an immutable version, then push it to a registry:

```bash
docker build -t YOUR_DOCKERHUB_USERNAME/docker-to-kubernetes:1.0.0 .
docker login
docker push YOUR_DOCKERHUB_USERNAME/docker-to-kubernetes:1.0.0
```

Edit `k8s/deployment.yaml` and set the image to the pushed image. Avoid using `latest` for repeatable releases.

## 3. Local cluster image options

### Minikube

```bash
minikube image build -t docker-to-kubernetes:1.0.0 .
```

Set the Deployment image to `docker-to-kubernetes:1.0.0` and keep `imagePullPolicy: IfNotPresent`.

### kind

```bash
docker build -t docker-to-kubernetes:1.0.0 .
kind load docker-image docker-to-kubernetes:1.0.0
```

Set the Deployment image to `docker-to-kubernetes:1.0.0`.

### Remote cluster

Push the image to a registry accessible by the cluster and use the full registry image reference. For a private registry, create an imagePullSecret and reference it from the Pod spec. Do not commit registry credentials.

## 4. Storage considerations

The PVC requests 1Gi and uses the default StorageClass. Kubernetes dynamically provisions a PersistentVolume if the cluster has a suitable provisioner. Check:

```bash
kubectl get storageclass
kubectl get pvc -n docker-migration
kubectl get pv
```

If the PVC remains `Pending`, the cluster may not have a default StorageClass or a compatible provisioner. Set `storageClassName` in `k8s/pvc.yaml` to a class available in your cluster.

The example uses one `ReadWriteOnce` claim mounted by two replicas. This is suitable only when the cluster's storage backend and scheduling topology support the intended access pattern. RWO generally means read-write mount by one node, not necessarily one Pod. For multi-node replicas that need shared writable files, choose a supported RWX storage backend, or redesign state storage (for example, a database/object store). Do not assume local hostPath storage is durable or portable.

## 5. Ingress considerations

An Ingress object is only a routing rule. An Ingress controller must be installed and running. The example specifies `ingressClassName: nginx`; change it to match the IngressClass in your cluster.

## 6. Migration checklist

- [ ] Confirm app listens on `0.0.0.0` and its port is configurable.
- [ ] Build and test the container locally.
- [ ] Run as non-root and keep the image minimal.
- [ ] Move non-secret configuration into a ConfigMap.
- [ ] Put credentials in Kubernetes Secrets or an external secret manager, not ConfigMaps.
- [ ] Define readiness and liveness probes.
- [ ] Define CPU/memory requests and limits.
- [ ] Choose storage class and access mode based on workload requirements.
- [ ] Expose the app with a Service; configure Ingress and TLS as required.
- [ ] Validate rollout, persistence, logs, scaling, and rollback.
