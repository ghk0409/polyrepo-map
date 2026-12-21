# Order Checkout & Settlement Flow

- **Summary**: `storefront-web` → `orders-nestjs` (`POST /api/v1/orders`) → Kafka `order.created` → `billing-spring` → Kafka `billing.settled` → `orders-nestjs` + BullMQ `order-emails` → `notifications-worker`
- **Last verified**: 2026-12-21

## Key Code Locations

1. `storefront-web/src/app/api/orders/route.ts` — BFF proxy forwarding to `ORDERS_API_URL`
2. `orders-nestjs/src/orders.controller.ts` — `createOrder` emits `order.created`; `handleBillingSettled` consumes `billing.settled`
3. `orders-nestjs/prisma/schema.prisma` — owns `commerce_orders` schema
4. `billing-spring/src/main/java/com/acme/billing/BillingController.java` — listens on `order.created`, sends `billing.settled`
5. `notifications-worker/src/email.worker.ts` — consumes BullMQ `order-emails` queue

## Invariants

- `commerce_orders` DDL is owned by `orders-nestjs` (Prisma). `billing-spring` must not alter columns independently.
- Deploy schema/event consumers before producers when bumping payload versions.
