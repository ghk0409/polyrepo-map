# polyrepo-map

[![CI](https://github.com/ghk0409/polyrepo-map/actions/workflows/ci.yml/badge.svg)](https://github.com/ghk0409/polyrepo-map/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![Dependencies: Zero](https://img.shields.io/badge/dependencies-zero%20(stdlib)-brightgreen)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

**Zero-LLM, zero-dependency cross-repo system map & contract index generator for AI coding agents.**

[한국어 README](README.ko.md)

When you work across multiple interconnected repositories (microservices, BFF frontends, async workers, GitOps infra), AI coding agents (Claude Code, Codex, Antigravity, Cursor) burn thousands of tokens re-scanning sibling repos every session—and still miss runtime seams that static AST parsers cannot follow.

`polyrepo-map` scans your local workspace in seconds with **$0 LLM token cost** and outputs a **2-tier Markdown map** built specifically for AI agents and engineers:

1. **`SYSTEM_MAP.md`** (~60–100 lines) — Auto-generated Mermaid topology + Quick Router + active service table. Cheap enough to read at the start of every session.
2. **`index/*.md`** — Detailed contract indices queried on-demand via `rg` / `grep`.
3. **`flows/*.md`** — Short (15–35 line) cross-repo flow notes distilled across sessions so agents never re-investigate the same end-to-end flow twice.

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
| **`polyrepo-map`** | This project | **Zero-LLM, stdlib-only, 2-tier runtime seam index** | Built for cross-repo contracts; pair with `rg` or LSP for intra-file edits |

---

## Quick Start

### Run immediately with `uvx` (zero install)

```bash
# Once published on PyPI:
uvx polyrepo-map init /path/to/your-workspace
uvx polyrepo-map build /path/to/your-workspace/_system-map/sysmap.json

# Or directly from GitHub right now:
uvx --from git+https://github.com/ghk0409/polyrepo-map polyrepo-map init /path/to/your-workspace
uvx --from git+https://github.com/ghk0409/polyrepo-map polyrepo-map build /path/to/your-workspace/_system-map/sysmap.json
```

### Or install with `pip` / `uv tool`

```bash
uv tool install polyrepo-map
# or: pip install polyrepo-map
# or from GitHub: pip install git+https://github.com/ghk0409/polyrepo-map.git
```

### Install the bundled AI Agent Skill (`SKILL.md`)

Teach Claude Code, Codex, Antigravity, or Cursor to read `SYSTEM_MAP.md` first and distill new cross-repo flows into `flows/`:

```bash
# Installs to ~/.agents/skills/polyrepo-map/SKILL.md (default)
polyrepo-map install-skill

# Or target specific agents: agents | claude | codex | cursor | all
polyrepo-map install-skill --target claude
polyrepo-map install-skill --target all
```

You can also inspect or copy [`skills/polyrepo-map/SKILL.md`](skills/polyrepo-map/SKILL.md) directly.

### Ask one question

After a build, get only the part you need instead of reading the index files:

```bash
polyrepo-map query orders-nestjs             # callers, calls, shared tables, events, deployment files
polyrepo-map query orders-nestjs --callers   # one section only
polyrepo-map query commerce_orders           # who declares, writes, and reads a table, with file and line
polyrepo-map query order.created             # producers and consumers of a topic or event
```

It works from any directory inside the workspace; elsewhere, pass `--map /path/to/workspace`. Each answer also lists what the scan could not see, so an agent checks those places instead of searching every repo again. If a checkout is behind commits you already fetched, the newer commits are searched as well.

---

## How Links Are Found, and What Is Missed

The map is a static scan. It tells you where to look; it does not prove what happens at runtime.

| Seam | Evidence used | Known gaps |
|---|---|---|
| HTTP, basis `host` (solid edge) | Code or config names a host that exactly one other repo owns: repo name, alias, Compose service it builds, Kubernetes Service, ingress host, or a host your infra repo routes to it | Addresses assembled at runtime. A host in a block-list or test case looks the same as a call |
| HTTP, basis `path` (dashed `HTTP?` edge) | At least two URL paths that only one other repo serves, or one path next to a base-URL variable named after it | Paths served by two or more repos are skipped as ambiguous |
| Shared tables | SQL text and ORM declarations. Everyday names (`events`, `device`, `order`) count once a schema declares them | Table names built at runtime. If the name appears as a plain string or setting, `query` lists that file. Two services with separate databases can use the same name; those rows are marked for checking |
| Brokers | Topic or queue name as a string literal on both sides | Names passed through variables or config |

- **Every HTTP row lists the file and line behind it.** Open it before relying on the row.
- **A missing row does not mean there is no dependency.** For security or impact analysis, confirm in the source and on the branch you deploy.
- **`index/blind-spots.md` lists what the scan could not see**: checkouts that lack commits you already fetched, address settings with no value in the repo, calls with too little evidence to draw, and services with no known domain. `query` shows the entries that matter for your question.
- **Only files tracked by Git are read**, from the branch you have checked out. Ignored files, submodules, and untracked files are left out; `index/services.md` shows how many untracked files each repo has. Directories without Git are read in full.

**Accuracy check.** On the public [Sock Shop](https://github.com/microservices-demo) polyrepo (8 service repos and 1 deployment repo, read by hand first), 4 of the 6 HTTP links between services were found and none were invented. It also reported the load test in the deployment repo that calls `front-end`, which is real. The 2 missed links (`orders` → `payment`, `orders` → `shipping`) build their address in Java at runtime.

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
| `infra_repos` | Central GitOps/infra repositories for reverse-mapping K8s/Caddy deployments |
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
