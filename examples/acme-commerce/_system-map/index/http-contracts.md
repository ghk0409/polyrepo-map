# HTTP, OpenAPI, gRPC Contracts & Frontend Proxies (`index/http-contracts.md`)

> Auto-generated: `2026-12-21 13:17` (`polyrepo-map`)
> Security: `.env` values are never read; webhook/token URL paths are stripped.

## 1. OpenAPI Contracts

| Repo | Spec File | Title | Version | Paths | Role |
|---|---|---|---|---|---|
| `orders-nestjs` | [`openapi.json`](../../orders-nestjs/openapi.json) | Acme Orders API | `1.2.0` | 2 | spec |

## 2. Protobuf / gRPC Services

| Repo | Proto File | Package | Service | RPCs | Sample Methods |
|---|---|---|---|---|---|
| `orders-nestjs` | [`proto/orders.proto`](../../orders-nestjs/proto/orders.proto) | `acme.orders.v1` | `OrderService` | 2 | `GetOrder`, `ReserveInventory` |

## Backend Route Prefixes (FastAPI / NestJS / Express / Spring / Go / Rust)

| Service | Frameworks | Est. Endpoints | Top Route Prefixes |
|---|---|---|---|
| `billing-spring` | Spring | 2 | `/api/v1/billing`(2) |
| `orders-nestjs` | NestJS | 2 | `/api/v1/orders`(2) |

## Frontend API Proxies & Upstream Prefixes

### `storefront-web`

- **Backend URL Env Keys**: `ORDERS_API_URL`
- **Next.js `app/api/**/route.ts` Proxies**: 1
- **Proxy Prefixes**: `/api/orders`(1)

## Internal Hosts & URL Env Keys by Repo

| Repo | Detected Internal Hosts | URL/Endpoint Env Keys (top 10) |
|---|---|---|
