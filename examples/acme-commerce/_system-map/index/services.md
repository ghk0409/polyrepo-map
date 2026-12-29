# Acme Commerce Service Inventory (`index/services.md`)

> Auto-generated: `2026-12-29 14:11` (`polyrepo-map`) — Do not edit manually. Update metadata in `sysmap.json`.
> Scans tracked files of the checked-out branch. Ignored files, submodules, and new uncommitted files are left out.

## Backend Services (3)

| Repo | Status | Branch | Files | Languages | Domains / Ports | Datastores | Entry Docs |
|---|---|---|---|---|---|---|---|
| `billing-spring` | active | `-` | 1 | .java:1 | - | Kafka | - |
| `notifications-worker` | active | `-` | 1 | .ts:1 | - | Redis | - |
| `orders-nestjs` | active | `-` | 4 | .prisma:1, .proto:1, .ts:1 | - | Kafka, PostgreSQL, Redis | - |

- **`billing-spring`**: Invoice & payment settlement service (Spring Boot + JPA + Kafka)
- **`notifications-worker`**: Async transactional email worker (BullMQ)
- **`orders-nestjs`**: Order management API (NestJS + Prisma + OpenAPI + gRPC + Kafka/BullMQ)

## Frontend (1)

| Repo | Status | Branch | Files | Languages | Domains / Ports | Datastores | Entry Docs |
|---|---|---|---|---|---|---|---|
| `storefront-web` | active | `-` | 3 | .ts:1 | - | - | - |

- **`storefront-web`**: Customer storefront web app (Next.js App Router BFF)

## Platform GitOps (1)

| Repo | Status | Branch | Files | Languages | Domains / Ports | Datastores | Entry Docs |
|---|---|---|---|---|---|---|---|
| `platform-infra` | infra | `-` | 2 | .yaml:1 | port 3000/8080 | - | - |

- **`platform-infra`**: Kubernetes & Caddy GitOps deployment repository
