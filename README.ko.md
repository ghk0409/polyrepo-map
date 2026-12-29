# polyrepo-map (한국어)

[![CI](https://github.com/ghk0409/polyrepo-map/actions/workflows/ci.yml/badge.svg)](https://github.com/ghk0409/polyrepo-map/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![Dependencies: Zero](https://img.shields.io/badge/dependencies-zero%20(stdlib)-brightgreen)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

**AI 코딩 에이전트를 위한 Zero-LLM · Zero-Dependency 크로스-레포 시스템 맵 & 계약 색인 생성기**

[English README](README.md)

여러 Git 저장소(마이크로서비스, BFF 프론트엔드, 비동기 워커, GitOps 인프라)가 서로 연동되는 환경에서 Claude Code, Codex, Antigravity, Cursor 같은 에이전트를 쓰면 매 세션마다 타 레포를 다시 뒤지느라 토큰과 시간이 낭비됩니다. 특히 HTTP 프록시, 공유 DB 테이블, Outbox/Kafka 이벤트, GitOps 배포 같은 **런타임·데이터 경계**는 일반 AST 그래프 도구로는 잘 이어지지 않습니다.

`polyrepo-map`은 Python 3.11+ 표준 라이브러리만으로 로컬 워크스페이스를 수 초 만에 정적 스캔해 **2-Tier Markdown 지도**를 생성합니다.

1. **`SYSTEM_MAP.md`** (~60–100줄) — 자동 생성 Mermaid 토폴로지 + 작업별 Quick Router + Active 서비스 요약표
2. **`index/*.md`** — 필요할 때만 `rg`로 조회하는 세부 계약 색인 (`services.md`, `http-contracts.md`, `db-tables.md`, `event-contracts.md`, `infra-deployments.md`, `packages.md`)
3. **`flows/*.md`** — 세션 중 파악한 크로스-레포 흐름을 15~35줄로 증류해 다음 세션의 재탐색 제거

---

## 생성 결과 미리보기 (`examples/acme-commerce`)

NestJS + Spring Boot + BullMQ Worker + Next.js + Prisma + Kafka + Protobuf + K8s/Caddy GitOps로 구성된 예제 워크스페이스에 `polyrepo-map build`를 실행하면 **LLM 호출이나 직접 적은 연결선 없이 1초 이내**에 아래와 같은 토폴로지와 계약 표가 자동 생성됩니다.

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

- `storefront-web` → `orders-nestjs` HTTP 호출을 `.env.example`의 주소와 `route.ts`의 경로로 자동 탐지
- NestJS(`ClientKafka`) ↔ Spring(`@KafkaListener`)의 `order.created`, `billing.settled` 교차 프레임워크 자동 매칭
- NestJS(`@InjectQueue`) ↔ Worker(`@Processor`)의 BullMQ 큐 자동 매칭
- Prisma `schema.prisma` ↔ Spring JPA `@Table` 공유 테이블(`commerce_orders`) 자동 탐지
- 전체 샘플: [`examples/acme-commerce/_system-map/SYSTEM_MAP.md`](examples/acme-commerce/_system-map/SYSTEM_MAP.md)

---

## 빠른 시작

```bash
# uvx로 설치 없이 바로 실행 (PyPI 등록 후):
uvx polyrepo-map init /path/to/workspace --lang ko
uvx polyrepo-map build /path/to/workspace/_system-map/sysmap.json

# 또는 GitHub에서 바로 실행:
uvx --from git+https://github.com/ghk0409/polyrepo-map polyrepo-map init /path/to/workspace --lang ko
uvx --from git+https://github.com/ghk0409/polyrepo-map polyrepo-map build /path/to/workspace/_system-map/sysmap.json

# AI 에이전트용 SKILL.md 설치 (agents | claude | codex | cursor | all):
uvx --from git+https://github.com/ghk0409/polyrepo-map polyrepo-map install-skill --target all
```

### 필요한 것만 물어보기

지도를 만든 뒤에는 색인 파일을 읽지 않고 필요한 부분만 꺼낼 수 있습니다.

```bash
polyrepo-map query orders-nestjs             # 호출하는 곳, 호출 대상, 공유 테이블, 이벤트, 배포 파일
polyrepo-map query orders-nestjs --callers   # 한 부분만
polyrepo-map query commerce_orders           # 테이블을 선언·쓰기·읽기 하는 파일과 줄
polyrepo-map query order.created             # 토픽·이벤트를 발행하고 받는 곳
```

워크스페이스 안이면 어느 폴더에서든 됩니다. 밖에서는 `--map /path/to/workspace`를 붙이세요. 답에는 지도가 확인하지 못한 곳도 함께 나오므로, 에이전트가 모든 레포를 다시 검색하지 않고 그곳만 확인하면 됩니다. 체크아웃이 이미 받아 둔 커밋보다 뒤처져 있으면 새 커밋도 함께 검색합니다.

## 연결을 찾는 근거와 한계

이 지도는 정적 분석 결과입니다. 어디를 봐야 하는지 알려 주지만, 실제 실행 결과를 증명하지는 않습니다.

| 연결 | 사용하는 근거 | 찾지 못하는 것 |
|---|---|---|
| HTTP `host` (실선) | 코드나 설정에 다른 저장소 하나만 가진 호스트가 있음: 저장소 이름, 별칭, 직접 빌드하는 Compose 서비스, Kubernetes Service, 인그레스 호스트, 인프라 저장소가 연결한 호스트 | 실행 중에 조립되는 주소. 차단 목록이나 테스트에 적힌 호스트도 호출과 똑같이 보임 |
| HTTP `path` (점선 `HTTP?`) | 다른 저장소 하나만 제공하는 경로를 2개 이상 사용하거나, 대상 이름이 들어간 주소 변수와 함께 1개 사용 | 둘 이상의 저장소가 제공하는 경로는 모호해서 제외 |
| 공유 테이블 | SQL 문과 ORM 선언. `events`, `device`, `order` 같은 흔한 이름은 스키마 선언이 있을 때만 인정 | 실행 중에 만드는 테이블 이름. 이름이 문자열이나 설정에 그대로 있으면 `query`가 그 파일을 알려 줌. DB가 달라도 이름이 같을 수 있어 확인 표시를 붙임 |
| 브로커 | 양쪽 코드에 문자열로 적힌 토픽·큐 이름 | 변수나 설정으로 넘기는 이름 |

- **HTTP 연결마다 근거 파일과 줄을 표시합니다.** 사용하기 전에 열어서 확인하세요.
- **지도에 없다고 의존성이 없는 것은 아닙니다.** 보안이나 영향 범위를 판단할 때는 원본 코드와 실제 배포 브랜치를 확인하세요.
- **지도가 확인하지 못한 곳은 `index/blind-spots.md`에 나옵니다.** 이미 받아 둔 커밋보다 뒤처진 체크아웃, 레포에 값이 없는 주소 설정, 근거가 부족한 호출 후보, 도메인을 모르는 서비스입니다. `query`는 질문과 관련된 항목만 보여줍니다.
- **체크아웃된 브랜치에서 Git이 추적하는 파일만 읽습니다.** 무시 파일, 서브모듈, 커밋하지 않은 새 파일은 제외하고, 새 파일 수는 `index/services.md`에 표시합니다. Git을 쓰지 않는 폴더는 전체를 읽습니다.

**정확도 확인:** 공개 멀티레포 [Sock Shop](https://github.com/microservices-demo)(서비스 저장소 8개, 배포 저장소 1개)의 코드를 먼저 읽어 정답을 만든 뒤 비교했습니다. 서비스 간 HTTP 연결 6개 중 4개를 찾았고, 잘못 만든 연결은 없었습니다. 배포 저장소의 부하 테스트가 `front-end`를 호출하는 연결도 찾았으며, 실제 호출이 맞습니다. 놓친 2개(`orders` → `payment`, `orders` → `shipping`)는 Java 코드가 실행 중에 주소를 조립합니다.

**관련 설정(`sysmap.json`):** `auto_detect_http`(기본 `true`), `include_untracked`(기본 `false`), `services.<레포>.hosts`(매니페스트에 없는 도메인 추가)

## 지원 스택

- **HTTP / RPC**: FastAPI, Flask, **NestJS**, Express, Fastify, Hono, **Spring Boot**(Java/Kotlin), Go, Rust(Axum), **OpenAPI 3.x**, **Protobuf/gRPC**, Next.js App Router BFF
- **DB / ORM**: Raw SQL, **Prisma**, **TypeORM**, SQLAlchemy, Alembic, JPA/Hibernate, MySQL, PostgreSQL, ClickHouse, SQLite, MongoDB, Oracle
- **비동기 / 브로커**: **NestJS Microservices**, **Kafka**, **RabbitMQ**, **BullMQ**, 커스텀 DB Outbox 선언형 규칙
- **인프라 / 패키지**: Kubernetes / Flux CD, Caddy, Docker Compose, npm `@scope/*`, Python wheels, Rust workspace, Go `replace`
- **보안 기본값**: 실제 `.env` 미열람, SOPS `.enc.yaml` 제외, URL 자격증명·웹훅 토큰 경로 자동 제거
