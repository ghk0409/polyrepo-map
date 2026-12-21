# Central GitOps & Infrastructure Deployments (`index/infra-deployments.md`)

> Auto-generated: `2026-12-21 13:17` (`polyrepo-map`)
> SOPS encrypted files (`.enc.yaml`) are skipped.

## `platform-infra`

### Service Repo ↔ Deployment Manifests

| Service Repo | Manifest Paths |
|---|---|
| `billing-spring` | `k8s/apps/workloads.yaml` |
| `orders-nestjs` | `k8s/apps/workloads.yaml` |

### Caddy Reverse Proxy Routes

| Host / Pattern | Upstream | File |
|---|---|---|
| `api.acme.internal` | `orders-nestjs:3000` | `host/Caddyfile` |
| `billing.acme.internal` | `billing-spring:8080` | `host/Caddyfile` |

### Kubernetes Workloads & Images

| Manifest | Linked Services | Images | Hosts |
|---|---|---|---|
| `k8s/apps/workloads.yaml` | `billing-spring`, `orders-nestjs` | `registry.acme.internal/billing-spring:2.0.1`, `registry.acme.internal/orders-nestjs:1.2.0` | - |
