# polyrepo-map

[![CI](https://github.com/ghk0409/polyrepo-map/actions/workflows/ci.yml/badge.svg)](https://github.com/ghk0409/polyrepo-map/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![Dependencies: Zero](https://img.shields.io/badge/dependencies-zero%20(stdlib)-brightgreen)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

**A map of how your repos connect, so AI coding agents stop searching all of them again in every session.**

[한국어 README](README.ko.md)

When one product is split across many repos, an agent asked "who calls this API?" or "who writes this table?" has to search every repo, and does it again in the next session. `polyrepo-map` scans your local checkouts once, in seconds, and keeps the answers as Markdown files that both people and agents can read:

- which repo calls which over HTTP
- which repos share a database table
- who publishes and who receives each event
- which manifests deploy each service

Agents then ask for just the part they need with `polyrepo-map query`. Each answer lists the files behind it, and names the places the scan could not check.

It runs locally, calls no LLM, and needs only Python 3.11+. It is meant for large workspaces, where searching every repo is slow and expensive. In a monorepo, or when all your repos together are small, plain search is usually enough.

---

## Quick Start

You need Python 3.11+ and [uv](https://docs.astral.sh/uv/). The package is not on PyPI yet, so install it from GitHub:

```bash
uv tool install git+https://github.com/ghk0409/polyrepo-map
# or: pip install git+https://github.com/ghk0409/polyrepo-map
```

Point it at the folder that holds your repos:

```bash
polyrepo-map init /path/to/workspace                 # finds the Git repos and writes _system-map/sysmap.json
polyrepo-map build /path/to/workspace/_system-map    # scans them and writes the map
```

Then teach your agent to use it:

```bash
polyrepo-map install-skill --target claude           # agents (default) | claude | codex | cursor | all
```

This installs [`SKILL.md`](skills/polyrepo-map/SKILL.md), which tells the agent to run `polyrepo-map query` first and when to stop searching. Your service repos are never modified.

### Ask one question

```bash
polyrepo-map query orders-nestjs             # callers, calls, shared tables, events, deployment files
polyrepo-map query orders-nestjs --callers   # one section only
polyrepo-map query commerce_orders           # who declares, writes, and reads a table, with file and line
polyrepo-map query order.created             # producers and consumers of a topic or event
```

It works from any directory inside the workspace; elsewhere, pass `--map /path/to/workspace`. If a checkout is behind commits you already fetched, the newer commits are searched as well.

### Try it on the example first

```bash
git clone https://github.com/ghk0409/polyrepo-map
cd polyrepo-map/examples/acme-commerce
polyrepo-map build _system-map
polyrepo-map query orders-nestjs
```

### What gets written

| File | Contents |
|---|---|
| `SYSTEM_MAP.md` | One-page overview: diagram, service list, and where to look for each task |
| `index/*.md` | Full tables for HTTP calls, database tables, events, deployments, packages, and blind spots |
| `flows/*.md` | Short notes on end-to-end flows, written by you or your agent. A rebuild never changes them |

---

## What It Generates (Live Preview)

Running `polyrepo-map build` on [`examples/acme-commerce/`](examples/acme-commerce/_system-map/SYSTEM_MAP.md) (NestJS + Spring Boot + BullMQ Worker + Next.js BFF + Prisma + Kafka + Protobuf + K8s/Caddy GitOps) produces this **automatically, with no hand-written edges and zero LLM calls**:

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

<details>
<summary><strong>Sample generated tables (Quick Router, Cross-Framework Kafka/BullMQ, Shared DB, GitOps)</strong></summary>

**Quick Router (`SYSTEM_MAP.md`)**

| Task | Start Here |
|---|---|
| **HTTP / OpenAPI / gRPC & Frontend API Impact** | `index/http-contracts.md` (OpenAPI 1, gRPC 1, FE 1) |
| **Shared DB Tables & Migration Ownership** | `index/db-tables.md` (1 shared table: `commerce_orders` — Prisma ↔ JPA) |
| **Async Events, Outbox & Message Brokers** | `index/event-contracts.md` (3 matched topics/queues) |
| **GitOps, Caddy & K8s Deployments** | `index/infra-deployments.md` |

**Cross-Repo HTTP Calls (`index/http-contracts.md`)**

| Caller | Target | Basis | Matched | Evidence |
|---|---|---|---|---|
| `storefront-web` | `orders-nestjs` | host | `orders-nestjs`, paths: 1 | `storefront-web/.env.example:1`<br>`storefront-web/src/app/api/orders/route.ts:2` |

**Cross-Framework Broker Matching (`index/event-contracts.md`)**

| Broker | Topic / Queue | Producers | Consumers | Status |
|---|---|---|---|---|
| Kafka | `order.created` | `orders-nestjs/src/orders.controller.ts` | `billing-spring/.../BillingController.java` | Matched |
| Kafka | `billing.settled` | `billing-spring/.../BillingController.java` | `orders-nestjs/src/orders.controller.ts` | Matched |
| BullMQ | `order-emails` | `orders-nestjs/src/orders.controller.ts` | `notifications-worker/src/email.worker.ts` | Matched |

</details>

---

## Why `polyrepo-map` vs. AST Graphs / Context Bundlers?

| Approach | Examples | Strength | Gap in Polyrepo Microservices |
|---|---|---|---|
| AST Knowledge Graph | Graphify, CodeGraph | Deep call graphs inside a large single repo | Cannot follow HTTP/BFF proxies, shared DB tables, DB outbox, Kafka topics, or GitOps manifests across separate repos |
| LLM Doc Generators | RepoSwarm, repo-map | High-level narrative summaries | Token cost on every refresh, latency, hallucination risk |
| Context Bundlers | Repomix | Packs raw source files into one prompt | Increases context size instead of routing to the exact seam |
| Cross-repo contract graph | [Code System Graph](https://github.com/dertin/code-system-graph), [Ariadne](https://github.com/whyy9527/ariadne) | Closest to this project: map contracts between repos and serve them to agents | Contracts live in a stored graph you query through a tool, not in Markdown files you can read and review |
| **`polyrepo-map`** | This project | **Zero-LLM, stdlib-only, 2-tier runtime seam index** | Built for cross-repo contracts; pair with `rg` or LSP for intra-file edits |

---

## How Links Are Found, and What Is Missed

The map is a static scan. It tells you where to look; it does not prove what happens at runtime.

| Seam | Evidence used | Known gaps |
|---|---|---|
| HTTP, basis `host` (solid edge) | Code or config names a host that exactly one other repo owns: repo name, alias, Compose service it builds, Kubernetes Service, ingress host, or a host your infra repo routes to it | Addresses assembled at runtime. If the repo names the target as a plain string, `query` lists it as a place to check. A host in a block-list or test case looks the same as a call |
| HTTP, basis `path` (dashed `HTTP?` edge) | At least two URL paths that only one other repo serves, or one path next to a base-URL variable named after it | Paths served by two or more repos are skipped as ambiguous |
| Shared tables | SQL text and ORM declarations. Everyday names (`events`, `device`, `order`) count once a schema declares them | Table names built at runtime. If the name appears as a plain string or setting, `query` lists that file. Two services with separate databases can use the same name; those rows are marked for checking |
| Brokers | Topic or queue name as a string literal on both sides | Names passed through variables or config |

- **Every HTTP row lists the file and line behind it.** Open it before relying on the row.
- **A missing row does not mean there is no dependency.** For security or impact analysis, confirm in the source and on the branch you deploy.
- **`index/blind-spots.md` lists what the scan could not see**: checkouts that lack commits you already fetched, address settings with no value in the repo, calls with too little evidence to draw, addresses built at runtime, and services with no known domain. `query` shows the entries that matter for your question.
- **Only files tracked by Git are read**, from the branch you have checked out. Ignored files, submodules, and untracked files are left out; `index/services.md` shows how many untracked files each repo has. Directories without Git are read in full.

**Accuracy check.** On the public [Sock Shop](https://github.com/microservices-demo) polyrepo (8 service repos and 1 deployment repo, read by hand first), 4 of the 6 HTTP links between services were found and none were invented. The other 2 (`orders` → `payment`, `orders` → `shipping`) build their address in Java at runtime, so they are not drawn. `query payment` still names `orders`, with the line to open, as a place to check.

**Does it save tokens?** It depends on size.

| Workspace | Question | No map | With `query` |
|---|---|---|---|
| Private, about 25 repos | Who calls this API? | 148k | 78k |
| Private, about 25 repos | Who uses this table? | 69k | 41k |
| Sock Shop, 9 small repos | Who calls `payment`? | 14.9k | 7.9k |
| Sock Shop, 9 small repos | Rename `catalogue`: callers and manifests? | 8.6k | 13.1k |

These are tokens an agent read, without its base prompt. The private rows are one run without the map and the mean of two with it, on an earlier build, and cannot be repeated by others. The Sock Shop rows are means of three runs; [the setup is written down](docs/decisions/0002-sock-shop-check.md) so you can repeat them.

---

## Supported Stacks (Out of the Box)

- **HTTP / RPC**: FastAPI, Flask, **NestJS**, Express, Fastify, Hono, **Spring Boot** (Java/Kotlin), Go (`net/http`, Gin, Echo, Chi), Rust (Axum), **OpenAPI 3.x** (JSON/YAML), **Protobuf / gRPC** (`.proto`), Next.js App Router BFF (`app/api/**/route.ts`)
- **Databases & ORMs**: Raw SQL, **Prisma** (`schema.prisma`), **TypeORM** (`@Entity`), SQLAlchemy (`__tablename__`), Alembic, JPA/Hibernate (`@Table`), MySQL, PostgreSQL, ClickHouse, SQLite, MongoDB, Oracle
- **Async & Brokers**: **NestJS Microservices** (`@EventPattern`/`@MessagePattern`), **Kafka**, **RabbitMQ**, **BullMQ**, plus declarative custom **DB Outbox** rules
- **Infra & Packaging**: Kubernetes / Flux CD, Caddy (`Caddyfile`), Docker Compose, scoped npm packages, Python wheels, Rust workspaces, Go module `replace`
- **Security by Default**: Never reads actual `.env` files (`.env.example` only), skips SOPS `.enc.yaml`, strips credentials/query strings/webhook token paths from URLs.

---

## `sysmap.json` Key Options

Customize `/path/to/workspace/_system-map/sysmap.json` (your individual service Git repos are never modified):

| Key | Description |
|---|---|
| `name` | Display title of the workspace |
| `language` | Output Markdown language: `"en"` (default) or `"ko"` |
| `workspace_root` | Root directory containing sibling repositories (absolute or relative to `sysmap.json`) |
| `exclude_dirs` | Directories to skip (e.g., demos, scratch folders, `_system-map`) |
| `internal_domains` | Domain suffixes to include in host edge detection (e.g., `["acme.internal", "svc.cluster.local"]`) |
| `infra_repos` | Repos that hold the K8s/Caddy manifests for the others. `init` fills this in when it recognizes one; calls made from these repos are not listed |
| `auto_detect_http` | Detect cross-repo HTTP calls from hosts and paths (default: `true`) |
| `include_untracked` | Also read new files that are not committed yet (default: `false`) |
| `auto_detect_brokers` | Auto-detect NestJS / Kafka / RabbitMQ / BullMQ topics & queues (default: `true`) |
| `event_rules` | Declarative rules for custom DB outbox / worker registries |
| `package_rules` | `npm_scopes` (`["@acme/"]`) and `wheel_dirs` |
| `services.<rel>.aliases` | Extra app/image names for matching GitOps manifests and HTTP hosts |
| `services.<rel>.hosts` | Domains that reach this service but appear in none of its manifests (e.g., production, when a staging branch is checked out) |
| `manual_edges` | Explicit edges (`from`, `to`, `label`, `style: "solid"\|"dashed"`) merged into auto Mermaid |

See [`examples/acme-commerce/_system-map/sysmap.json`](examples/acme-commerce/_system-map/sysmap.json) for a full working example.

---

## Development & Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## License

MIT — see [LICENSE](LICENSE).
