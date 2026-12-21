# polyrepo-map

**Zero-LLM, zero-dependency cross-repo system map & contract index generator for AI coding agents.**

[한국어 README](README.ko.md)

When you manage multiple interconnected repositories (microservices, BFF frontends, async workers, GitOps infra), AI coding agents (Claude Code, Codex, Antigravity, Cursor) waste thousands of tokens re-scanning sibling repositories every session—and still miss runtime seams that static AST parsers cannot follow.

`polyrepo-map` scans your local workspace in seconds with **$0 LLM token cost** and outputs a **2-tier Markdown map** built specifically for AI agents and engineers:

1. **`SYSTEM_MAP.md`** (~80–120 lines) — Auto-generated Mermaid topology + Quick Router + active service table. Cheap enough to read at the start of every session.
2. **`index/*.md`** — Detailed contract indices queried on-demand via `rg` / `grep`:
   - `index/services.md` — Repo inventory, branches, languages, ports, datastores, entry docs (`AGENTS.md`, `CLAUDE.md`, `README.md`)
   - `index/http-contracts.md` — OpenAPI 3.x specs, Protobuf/gRPC services, backend route prefixes, Next.js BFF proxies, internal hosts & env URL keys
   - `index/db-tables.md` — Shared SQL/ORM table matrix (DDL/Schema owner, Write repos, Read repos) + migration directories
   - `index/event-contracts.md` — Declarative outbox/event rules + auto-detected NestJS / Kafka / RabbitMQ / BullMQ topics & queues
   - `index/infra-deployments.md` — Central GitOps repo (Kubernetes / Flux / Caddy) reverse-mapped to service repos
   - `index/packages.md` — Scoped `@org/*` npm matrices, Python wheels, Rust workspace crates, Go `replace`
3. **`flows/*.md`** — Short (15–35 line) cross-repo flow notes distilled across sessions so agents never re-investigate the same end-to-end flow twice.

---

## Why `polyrepo-map` vs. AST Graphs / Context Bundlers?

| Approach | Examples | Strength | Gap in Polyrepo Microservices |
|---|---|---|---|
| AST Knowledge Graph | Graphify, CodeGraph | Deep call graphs inside a large single repo | Cannot follow HTTP/BFF proxies, shared DB tables, DB outbox, Kafka topics, or GitOps manifests across separate repos |
| LLM Doc Generators | RepoSwarm, repo-map | High-level narrative summaries | Token cost on every refresh, latency, hallucination risk |
| Context Bundlers | Repomix | Packs raw source files into one prompt | Increases context size instead of routing to the exact seam |
| **`polyrepo-map`** | This project | **Zero-LLM, stdlib-only, 2-tier runtime seam index** | Designed for cross-repo contracts; pair with `rg` or LSP for intra-file edits |

---

## Supported Stacks (Out of the Box)

- **HTTP / RPC**: FastAPI, Flask, **NestJS**, Express, Fastify, Hono, **Spring Boot** (Java/Kotlin), Go (`net/http`, Gin, Echo, Chi), Rust (Axum), **OpenAPI 3.x** (JSON/YAML), **Protobuf / gRPC** (`.proto`), Next.js App Router BFF (`app/api/**/route.ts`)
- **Databases & ORMs**: Raw SQL, **Prisma** (`schema.prisma`), **TypeORM** (`@Entity`), SQLAlchemy (`__tablename__`), Alembic, JPA/Hibernate (`@Table`), MySQL, PostgreSQL, ClickHouse, SQLite, MongoDB, Oracle
- **Async & Brokers**: **NestJS Microservices** (`@EventPattern`/`@MessagePattern`), **Kafka**, **RabbitMQ**, **BullMQ**, plus declarative custom **DB Outbox** rules
- **Infra & Packaging**: Kubernetes / Flux CD, Caddy (`Caddyfile`), Docker Compose, scoped npm packages, Python wheels, Rust workspaces, Go module `replace`
- **Security by Default**: Never reads actual `.env` files (`.env.example` only), skips SOPS `.enc.yaml`, strips credentials/query strings/webhook token paths from URLs.

---

## Quick Start

### Install

```bash
# Run directly with uvx (once published) or install from source
pip install -e .
# or without installing:
PYTHONPATH=src python3 -m polyrepo_map --help
```

### 1. Initialize your workspace

```bash
polyrepo-map init /path/to/your-workspace
```

This creates `/path/to/your-workspace/_system-map/sysmap.json` with auto-discovered Git repositories without touching any individual service repo.

### 2. Customize `sysmap.json` (optional)

Add service roles, `aliases` (e.g., when repo `my-app-repo` deploys image `my-app`), `infra_repos`, `internal_domains`, `event_rules`, or `manual_edges`. See [`examples/acme-commerce/_system-map/sysmap.json`](examples/acme-commerce/_system-map/sysmap.json).

### 3. Build the map

```bash
polyrepo-map build /path/to/your-workspace/_system-map/sysmap.json
```

### 4. Install the bundled AI Agent Skill (`SKILL.md`)

Teach Claude Code, Codex, Antigravity, or Cursor to read `SYSTEM_MAP.md` first and distill new cross-repo flows into `flows/`:

```bash
# Installs to ~/.agents/skills/polyrepo-map/SKILL.md (default)
polyrepo-map install-skill

# Or target specific agents: claude | codex | cursor | agents | all
polyrepo-map install-skill --target claude
polyrepo-map install-skill --target all
```

You can also inspect or copy [`skills/polyrepo-map/SKILL.md`](skills/polyrepo-map/SKILL.md) directly.

---

## Live Example

Explore a complete multi-stack example (NestJS + Spring Boot + BullMQ + Prisma + Kafka + Protobuf + Next.js + Kubernetes/Caddy GitOps) in [`examples/acme-commerce/`](examples/acme-commerce/_system-map/SYSTEM_MAP.md):

```bash
PYTHONPATH=src python3 -m polyrepo_map build examples/acme-commerce/_system-map/sysmap.json
```

---

## `sysmap.json` Key Options

| Key | Description |
|---|---|
| `name` | Display title of the workspace |
| `language` | Output Markdown language: `"en"` (default) or `"ko"` |
| `workspace_root` | Root directory containing sibling repositories (absolute or relative to `sysmap.json`) |
| `exclude_dirs` | Directories to skip (e.g., demos, scratch folders, `_system-map`) |
| `internal_domains` | Domain suffixes to include in host edge detection (e.g., `["acme.internal", "svc.cluster.local"]`) |
| `infra_repos` | Central GitOps/infra repositories for reverse-mapping K8s/Caddy deployments |
| `auto_detect_brokers` | Auto-detect NestJS / Kafka / RabbitMQ / BullMQ topics & queues (default: `true`) |
| `event_rules` | Declarative rules for custom DB outbox / worker registries |
| `package_rules` | `npm_scopes` (`["@acme/"]`) and `wheel_dirs` |
| `services.<rel>.aliases` | Extra app/image names for matching GitOps manifests |
| `manual_edges` | Explicit edges (`from`, `to`, `label`, `style: "solid"\|"dashed"`) merged into auto Mermaid |

---

## Development & Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## License

MIT — see [LICENSE](LICENSE).
