# Async Event, Outbox & Broker Contracts (`index/event-contracts.md`)

> Auto-generated: `2026-12-21 13:17` (`polyrepo-map`)

## Auto-Detected Broker Topics & Queues (NestJS / Kafka / RabbitMQ / BullMQ)

| Broker | Topic / Queue / Pattern | Producers | Consumers | Status |
|---|---|---|---|---|
| Kafka | `billing.settled` | `billing-spring/src/main/java/com/acme/billing/BillingController.java` | `orders-nestjs/src/orders.controller.ts` | Matched |
| BullMQ | `order-emails` | `orders-nestjs/src/orders.controller.ts` | `notifications-worker/src/email.worker.ts` | Matched |
| Kafka | `order.created` | `orders-nestjs/src/orders.controller.ts` | `billing-spring/src/main/java/com/acme/billing/BillingController.java` | Matched |
