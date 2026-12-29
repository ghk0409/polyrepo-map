# HTTP, OpenAPI, gRPC Contracts & Frontend Proxies (`index/http-contracts.md`)

> Auto-generated: `2026-12-29 15:07` (`polyrepo-map`)
> Security: `.env` values are never read; webhook/token URL paths are stripped.

## Cross-Repo HTTP Calls

`host`: the caller's code or config names a host owned by the target. `path`: the caller uses paths only the target serves (dashed `HTTP?` in the topology). Open the evidence before relying on a row. Addresses built at runtime are not detected, so a missing row does not mean there is no call.

| Caller | Target | Basis | Matched | Evidence | In `manual_edges` |
|---|---|---|---|---|---|
| `storefront-web` | `orders-nestjs` | host | `orders-nestjs`, paths: 1 | `storefront-web/.env.example:1`<br>`storefront-web/src/app/api/orders/route.ts:2` | - |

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
| `storefront-web` | - | `ORDERS_API_URL` |
