# Kubernetes Storage and Security

A collection of Kubernetes manifests demonstrating persistent storage, pod volume mounts, privileged containers, and security contexts.

## Project Structure

```text
Kubernetes-Storage-and-Security/
├── README.md
├── pod.yaml
├── priv-pod.yaml
├── pv.yaml
├── pvc.yaml
└── sc-pod.yaml
```

## Manifest Details

| File | Purpose |
|---|---|
| pv.yaml | Creates a 1Gi PersistentVolume using hostPath. |
| pvc.yaml | Requests 512Mi of persistent storage. |
| pod.yaml | Deploys an Nginx pod using the pvc-lab claim. |
| priv-pod.yaml | Demonstrates a privileged BusyBox container. |
| sc-pod.yaml | Demonstrates a pod-level security context using UID 600. |

## Deployment

Apply the storage resources:

```bash
kubectl apply -f pv.yaml
kubectl apply -f pvc.yaml
```

Check storage:

```bash
kubectl get pv,pvc
```

Deploy the pods:

```bash
kubectl apply -f pod.yaml
kubectl apply -f priv-pod.yaml
kubectl apply -f sc-pod.yaml
```

Verify:

```bash
kubectl get pods
kubectl describe pod pv-pod
kubectl describe pod priv-test
kubectl describe pod sc-pod
```

## Important Notes

- The PV specifies ReadWriteOnce, while the PVC requests ReadOnlyMany. These access modes are incompatible for binding.
- The hostPath directory `/mnt/data` must exist on the appropriate Kubernetes node.
- Privileged containers have elevated permissions. Use them only in controlled lab environments.
- The Nginx pod mounts its PVC read-only at `/mnt/readonly`.

## Cleanup

```bash
kubectl delete -f pod.yaml
kubectl delete -f priv-pod.yaml
kubectl delete -f sc-pod.yaml
kubectl delete -f pvc.yaml
kubectl delete -f pv.yaml
```

## Learning Objectives

- PersistentVolumes and PersistentVolumeClaims
- Kubernetes volume mounts
- Read-only volume access
- Privileged containers
- Pod security contexts
