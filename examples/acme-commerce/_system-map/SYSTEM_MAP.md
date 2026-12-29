# Acme Commerce Cross-Repo System Map (`SYSTEM_MAP.md`)

> Auto-generated: `2026-12-29 15:07` | Refresh: `polyrepo-map build examples/acme-commerce/_system-map/sysmap.json`
> Read this map first to locate cross-repo seams in seconds. Query `index/*.md` with `rg` for details.

## 1. Topology Overview

```mermaid
flowchart LR
    subgraph N_backend["Backend Services"]
        N_billing_spring["billing-spring"]
        N_notifications_worker["notifications-worker"]
        N_orders_nestjs["orders-nestjs"]
    end
    subgraph N_frontend["Frontend"]
        N_storefront_web["storefront-web"]
    end
    subgraph N_infra["Platform GitOps"]
        N_platform_infra["platform-infra"]
    end
    N_billing_spring -->|"Kafka"| N_orders_nestjs
    N_orders_nestjs -->|"Kafka"| N_billing_spring
    N_orders_nestjs -->|"BullMQ"| N_notifications_worker
    N_platform_infra -.->|"GitOps deploy"| N_billing_spring
    N_platform_infra -.->|"GitOps deploy"| N_orders_nestjs
    N_storefront_web -->|"HTTP"| N_orders_nestjs
```

## 2. Quick Router (Where to Look First)

| Task | Start Here |
|---|---|
| **HTTP / OpenAPI / gRPC & Frontend API Impact** | [`index/http-contracts.md`](index/http-contracts.md) (OpenAPI 1, gRPC 1, FE 1) |
| **Shared DB Tables & Migration Ownership** | [`index/db-tables.md`](index/db-tables.md) (1 shared tables) |
| **Async Events, Outbox & Message Brokers** | [`index/event-contracts.md`](index/event-contracts.md) (outbox/rules 0, broker topics 3) |
| **GitOps, Caddy & K8s Deployments** | [`index/infra-deployments.md`](index/infra-deployments.md) |
| **Internal Packages, Wheels & Workspaces** | [`index/packages.md`](index/packages.md) |
| **What the Map Could Not See** | [`index/blind-spots.md`](index/blind-spots.md) (0 stale checkouts, 0 repos with unknown targets) |
| **Full Repo Inventory (Branches, Ports, Entry Docs)** | [`index/services.md`](index/services.md) (5 repos, 4 active) |

## 3. Active Services Quick Table

| Repo | Role | Primary Datastores | Entry Doc |
|---|---|---|---|
| `billing-spring` | Invoice & payment settlement service (Spring Boot + JPA + Kafka) | Kafka | - |
| `notifications-worker` | Async transactional email worker (BullMQ) | Redis | - |
| `orders-nestjs` | Order management API (NestJS + Prisma + OpenAPI + gRPC + Kafka/BullMQ) | Kafka, PostgreSQL, Redis | - |
| `platform-infra` | Kubernetes & Caddy GitOps deployment repository | - | - |
| `storefront-web` | Customer storefront web app (Next.js App Router BFF) | - | - |

## 4. Distilled Cross-Repo Flow Notes (`flows/`)

Accumulate cross-repo domain flows in 15-35 lines under [`flows/README.md`](flows/README.md).

- [`flows/order-checkout.md`](flows/order-checkout.md) — Order Checkout & Settlement Flow

## 5. Operating Rules

- **Do not edit manually**: `SYSTEM_MAP.md` and `index/*.md` are overwritten by `polyrepo-map build`.
- **Metadata & overrides**: Edit [`sysmap.json`](sysmap.json) and rebuild.
- **Agent workflow**: Run `polyrepo-map query <repo|table|event>` first. Without the command, `rg` the relevant `index/*.md`, then open only the files it names.
