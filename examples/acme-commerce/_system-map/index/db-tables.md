# Database Table Access & Migration Ownership (`index/db-tables.md`)

> Auto-generated: `2026-12-21 13:17` (`polyrepo-map`)
> Static scan of SQL files, Prisma, TypeORM, SQLAlchemy, JPA, Alembic, and SQL literals. Verify with `rg <table>` before schema changes.

## 1. Shared Tables (2+ repos: **1**)

| Table | DDL / Schema Owner | Write Repos | Read Repos |
|---|---|---|---|
| `commerce_orders` | `billing-spring`, `orders-nestjs` | - | - |

## 2. Per-Service Datastores & Migration Directories

| Repo | Datastores | Migration Directories (files) |
|---|---|---|
| `billing-spring` | Kafka | - |
| `notifications-worker` | Redis | - |
| `orders-nestjs` | Kafka, PostgreSQL, Redis | - |
