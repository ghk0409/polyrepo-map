# Database Table Access & Migration Ownership (`index/db-tables.md`)

> Auto-generated: `2026-12-29 23:11` (`polyrepo-map`)
> Static scan of SQL files, Prisma, TypeORM, SQLAlchemy, JPA, Alembic, and SQL literals. Verify with `rg <table>` before schema changes.

## 1. Shared Tables (2+ repos: **1**)

| Table | DDL / Schema Owner | Write Repos | Read Repos | Check |
|---|---|---|---|---|
| `commerce_orders` | `billing-spring`, `orders-nestjs` | - | - | same name declared by several repos — confirm it is one database |

## 2. Per-Service Datastores & Migration Directories

| Repo | Datastores | Migration Directories (files) |
|---|---|---|
| `billing-spring` | Kafka | - |
| `notifications-worker` | Redis | - |
| `orders-nestjs` | Kafka, PostgreSQL, Redis | - |
