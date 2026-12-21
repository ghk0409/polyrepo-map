# polyrepo-map (한국어)

**AI 코딩 에이전트를 위한 Zero-LLM · Zero-Dependency 크로스-레포 시스템 맵 & 계약 색인 생성기**

[English README](README.md)

여러 Git 저장소(마이크로서비스, BFF 프론트엔드, 비동기 워커, GitOps 인프라)가 서로 연동되는 환경에서 Claude Code, Codex, Antigravity, Cursor 같은 에이전트를 쓰면 매 세션마다 타 레포를 다시 뒤지느라 토큰과 시간이 낭비됩니다. 특히 HTTP 프록시, 공유 DB 테이블, Outbox/Kafka 이벤트, GitOps 배포 같은 **런타임·데이터 경계**는 일반 AST 그래프 도구로는 잘 이어지지 않습니다.

`polyrepo-map`은 Python 3.11+ 표준 라이브러리만으로 로컬 워크스페이스를 수 초 만에 정적 스캔해 **2-Tier Markdown 지도**를 생성합니다.

1. **`SYSTEM_MAP.md`** (~100줄) — 자동 생성 Mermaid 토폴로지 + 작업별 Quick Router + Active 서비스 요약표
2. **`index/*.md`** — 필요할 때만 `rg`로 조회하는 세부 계약 색인 (`services.md`, `http-contracts.md`, `db-tables.md`, `event-contracts.md`, `infra-deployments.md`, `packages.md`)
3. **`flows/*.md`** — 세션 중 파악한 크로스-레포 흐름을 15~35줄로 증류해 다음 세션의 재탐색 제거

## 빠른 시작

```bash
# 1. 워크스페이스 초기화 (기존 서비스 Git 레포를 건드리지 않음)
polyrepo-map init /path/to/workspace --lang ko

# 2. 시스템 맵 및 세부 색인 생성
polyrepo-map build /path/to/workspace/_system-map/sysmap.json

# 3. AI 에이전트용 SKILL.md 설치 (claude | codex | cursor | agents | all)
polyrepo-map install-skill --target all
```

## 지원 스택

- **HTTP / RPC**: FastAPI, Flask, **NestJS**, Express, Fastify, Hono, **Spring Boot**(Java/Kotlin), Go, Rust(Axum), **OpenAPI 3.x**, **Protobuf/gRPC**, Next.js App Router BFF
- **DB / ORM**: Raw SQL, **Prisma**, **TypeORM**, SQLAlchemy, Alembic, JPA/Hibernate, MySQL, PostgreSQL, ClickHouse, SQLite, MongoDB, Oracle
- **비동기 / 브로커**: **NestJS Microservices**, **Kafka**, **RabbitMQ**, **BullMQ**, 커스텀 DB Outbox 선언형 규칙
- **인프라 / 패키지**: Kubernetes / Flux CD, Caddy, Docker Compose, npm `@scope/*`, Python wheels, Rust workspace, Go `replace`
- **보안 기본값**: 실제 `.env` 미열람, SOPS `.enc.yaml` 제외, URL 자격증명·웹훅 토큰 경로 자동 제거

## 예제 실행

```bash
PYTHONPATH=src python3 -m polyrepo_map build examples/acme-commerce/_system-map/sysmap.json
```

결과 샘플은 [`examples/acme-commerce/_system-map/SYSTEM_MAP.md`](examples/acme-commerce/_system-map/SYSTEM_MAP.md)에서 확인할 수 있습니다.
