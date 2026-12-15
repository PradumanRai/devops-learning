# Troubleshooting

## Pod stuck in ImagePullBackOff

```bash
kubectl describe pod POD_NAME -n docker-migration
kubectl get pods -n docker-migration
```

Check that the image reference in `k8s/deployment.yaml` exists and is accessible. For local clusters, ensure the image was loaded into the cluster runtime. For private registries, configure an imagePullSecret.

## PVC stuck in Pending

```bash
kubectl get storageclass
kubectl describe pvc app-data -n docker-migration
kubectl get events -n docker-migration --sort-by=.lastTimestamp
```

Install/enable a storage provisioner or set a valid `storageClassName` in `k8s/pvc.yaml`.

## Pod not Ready or CrashLoopBackOff

```bash
kubectl describe pod POD_NAME -n docker-migration
kubectl logs POD_NAME -n docker-migration
kubectl logs POD_NAME -n docker-migration --previous
```

The app needs `/data` to be writable by UID/GID 10001. Check the storage backend's permissions and `fsGroup` support.

## Ingress returns 404 or has no address

```bash
kubectl get ingressclass
kubectl get ingress -n docker-migration
kubectl get pods -A | grep -i ingress
kubectl describe ingress web -n docker-migration
```

Install a compatible Ingress controller, ensure its class matches `ingressClassName`, and configure DNS/hosts mapping for `docker-migration.local`.

## Service has no endpoints

```bash
kubectl get pods -n docker-migration --show-labels
kubectl get endpoints web -n docker-migration
kubectl describe service web -n docker-migration
```

Check that Service selectors match Pod labels and that Pods are Ready.
