# polyrepo-map (한국어)

[![CI](https://github.com/ghk0409/polyrepo-map/actions/workflows/ci.yml/badge.svg)](https://github.com/ghk0409/polyrepo-map/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![Dependencies: Zero](https://img.shields.io/badge/dependencies-zero%20(stdlib)-brightgreen)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

**AI 에이전트가 세션마다 모든 레포를 다시 뒤지지 않도록, 레포들이 어떻게 연결되는지 지도로 만들어 줍니다.**

[English README](README.md)

서비스가 여러 레포로 나뉘어 있으면, AI 에이전트는 "이 API를 누가 호출하지?", "이 테이블에 누가 쓰지?"를 알아내려고 모든 레포를 검색합니다. 다음 세션에서는 그 일을 처음부터 다시 합니다. `polyrepo-map`은 내 컴퓨터에 받아 둔 레포들을 몇 초 만에 한 번 훑고, 그 답을 사람과 에이전트가 모두 읽을 수 있는 Markdown 파일로 남깁니다.

- 어느 레포가 어느 레포를 HTTP로 호출하는지
- 어느 레포들이 같은 DB 테이블을 쓰는지
- 이벤트를 누가 보내고 누가 받는지
- 각 서비스를 어떤 매니페스트가 배포하는지

에이전트는 `polyrepo-map query`로 필요한 부분만 꺼내 씁니다. 답에는 근거가 된 파일과 지도가 확인하지 못한 곳이 함께 나옵니다.

모두 내 컴퓨터에서 실행되고, LLM을 호출하지 않으며, Python 3.11 이상만 있으면 됩니다. 모든 레포를 검색하는 데 시간과 토큰이 많이 드는 큰 워크스페이스를 위한 도구입니다. 모노레포이거나 레포를 다 합쳐도 규모가 작다면 일반 검색으로도 대체로 충분합니다.

---

## 빠른 시작

Python 3.11 이상과 [uv](https://docs.astral.sh/uv/)가 필요합니다. 아직 PyPI에 없어서 GitHub에서 설치합니다.

```bash
uv tool install git+https://github.com/ghk0409/polyrepo-map
# 또는: pip install git+https://github.com/ghk0409/polyrepo-map
```

레포들이 모여 있는 폴더를 지정합니다.

```bash
polyrepo-map init /path/to/workspace --lang ko       # Git 레포를 찾아 _system-map/sysmap.json 작성
polyrepo-map build /path/to/workspace/_system-map    # 레포를 훑어 지도 생성
```

에이전트에게 사용법을 알려 줍니다.

```bash
polyrepo-map install-skill --target claude           # agents(기본값) | claude | codex | cursor | all
```

[`SKILL.md`](skills/polyrepo-map/SKILL.md)가 설치됩니다. `polyrepo-map query`부터 실행하고 언제 검색을 멈출지 에이전트에게 알려 주는 파일입니다. 서비스 레포는 수정하지 않습니다.

### 필요한 것만 물어보기

```bash
polyrepo-map query orders-nestjs             # 호출하는 곳, 호출 대상, 공유 테이블, 이벤트, 배포 파일
polyrepo-map query orders-nestjs --callers   # 한 부분만
polyrepo-map query commerce_orders           # 테이블을 선언·쓰기·읽기 하는 파일과 줄
polyrepo-map query order.created             # 토픽·이벤트를 보내고 받는 곳
```

워크스페이스 안이면 어느 폴더에서든 됩니다. 밖에서는 `--map /path/to/workspace`를 붙이세요. 체크아웃이 이미 받아 둔 커밋보다 뒤처져 있으면 새 커밋도 함께 검색합니다.

### 예제로 먼저 써 보기

```bash
git clone https://github.com/ghk0409/polyrepo-map
cd polyrepo-map/examples/acme-commerce
polyrepo-map build _system-map
polyrepo-map query orders-nestjs
```

### 만들어지는 파일

| 파일 | 내용 |
|---|---|
| `SYSTEM_MAP.md` | 한 장짜리 전체 그림: 연결도, 서비스 목록, 작업별로 볼 곳 |
| `index/*.md` | HTTP 호출, DB 테이블, 이벤트, 배포, 패키지, 확인하지 못한 곳의 전체 표 |
| `flows/*.md` | 여러 레포를 거치는 흐름을 짧게 적는 메모. 사람이나 에이전트가 쓰며, 다시 빌드해도 바뀌지 않음 |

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

## 연결을 찾는 근거와 한계

이 지도는 정적 분석 결과입니다. 어디를 봐야 하는지 알려 주지만, 실제 실행 결과를 증명하지는 않습니다.

| 연결 | 사용하는 근거 | 찾지 못하는 것 |
|---|---|---|
| HTTP `host` (실선) | 코드나 설정에 다른 저장소 하나만 가진 호스트가 있음: 저장소 이름, 별칭, 직접 빌드하는 Compose 서비스, Kubernetes Service, 인그레스 호스트, 인프라 저장소가 연결한 호스트 | 실행 중에 조립되는 주소. 대상 이름이 문자열로 있으면 `query`가 확인할 곳으로 알려 줌. 차단 목록이나 테스트에 적힌 호스트도 호출과 똑같이 보임 |
| HTTP `path` (점선 `HTTP?`) | 다른 저장소 하나만 제공하는 경로를 2개 이상 사용하거나, 대상 이름이 들어간 주소 변수와 함께 1개 사용 | 둘 이상의 저장소가 제공하는 경로는 모호해서 제외 |
| 공유 테이블 | SQL 문과 ORM 선언. `events`, `device`, `order` 같은 흔한 이름은 스키마 선언이 있을 때만 인정 | 실행 중에 만드는 테이블 이름. 이름이 문자열이나 설정에 그대로 있으면 `query`가 그 파일을 알려 줌. DB가 달라도 이름이 같을 수 있어 확인 표시를 붙임 |
| 브로커 | 양쪽 코드에 문자열로 적힌 토픽·큐 이름 | 변수나 설정으로 넘기는 이름 |

- **HTTP 연결마다 근거 파일과 줄을 표시합니다.** 사용하기 전에 열어서 확인하세요.
- **지도에 없다고 의존성이 없는 것은 아닙니다.** 보안이나 영향 범위를 판단할 때는 원본 코드와 실제 배포 브랜치를 확인하세요.
- **지도가 확인하지 못한 곳은 `index/blind-spots.md`에 나옵니다.** 이미 받아 둔 커밋보다 뒤처진 체크아웃, 레포에 값이 없는 주소 설정, 근거가 부족한 호출 후보, 실행 중에 조립하는 주소, 도메인을 모르는 서비스입니다. `query`는 질문과 관련된 항목만 보여줍니다.
- **체크아웃된 브랜치에서 Git이 추적하는 파일만 읽습니다.** 무시 파일, 서브모듈, 커밋하지 않은 새 파일은 제외하고, 새 파일 수는 `index/services.md`에 표시합니다. Git을 쓰지 않는 폴더는 전체를 읽습니다.

**정확도 확인:** 공개 멀티레포 [Sock Shop](https://github.com/microservices-demo)(서비스 저장소 8개, 배포 저장소 1개)의 코드를 먼저 읽어 정답을 만든 뒤 비교했습니다. 서비스 간 HTTP 연결 6개 중 4개를 찾았고, 잘못 만든 연결은 없었습니다. 나머지 2개(`orders` → `payment`, `orders` → `shipping`)는 Java 코드가 실행 중에 주소를 조립해서 연결로 그리지 못합니다. 대신 `query payment`가 `orders`의 어느 줄을 확인해야 하는지 알려 줍니다.

**토큰이 줄어드나요?** 규모에 따라 다릅니다.

| 워크스페이스 | 질문 | 지도 없음 | `query` 사용 |
|---|---|---|---|
| 비공개, 레포 약 25개 | 이 API를 누가 호출하나? | 148k | 78k |
| 비공개, 레포 약 25개 | 이 테이블을 누가 쓰나? | 69k | 41k |
| Sock Shop, 작은 레포 9개 | `payment`를 누가 호출하나? | 14.9k | 7.9k |
| Sock Shop, 작은 레포 9개 | `catalogue` 이름을 바꾸면? 호출하는 곳과 배포 파일은? | 8.6k | 13.1k |

에이전트가 읽은 토큰이며 기본 프롬프트는 뺐습니다. 비공개 결과는 이전 버전으로 지도 없이 1번, 지도와 함께 2번 잰 값이고, 다른 사람이 재현할 수 없습니다. Sock Shop 결과는 3번씩 잰 평균이며, 직접 재 볼 수 있도록 [측정 방법](docs/decisions/0002-sock-shop-check.md)을 적어 두었습니다.

**관련 설정(`sysmap.json`):** `infra_repos`(배포 매니페스트를 모아 둔 레포. `init`이 알아보면 채우며, 이 레포에서 나가는 호출은 표시하지 않음), `auto_detect_http`(기본 `true`), `include_untracked`(기본 `false`), `services.<레포>.hosts`(매니페스트에 없는 도메인 추가)

## 지원 스택

- **HTTP / RPC**: FastAPI, Flask, **NestJS**, Express, Fastify, Hono, **Spring Boot**(Java/Kotlin), Go, Rust(Axum), **OpenAPI 3.x**, **Protobuf/gRPC**, Next.js App Router BFF
- **DB / ORM**: Raw SQL, **Prisma**, **TypeORM**, SQLAlchemy, Alembic, JPA/Hibernate, MySQL, PostgreSQL, ClickHouse, SQLite, MongoDB, Oracle
- **비동기 / 브로커**: **NestJS Microservices**, **Kafka**, **RabbitMQ**, **BullMQ**, 커스텀 DB Outbox 선언형 규칙
- **인프라 / 패키지**: Kubernetes / Flux CD, Caddy, Docker Compose, npm `@scope/*`, Python wheels, Rust workspace, Go `replace`
- **보안 기본값**: 실제 `.env` 미열람, SOPS `.enc.yaml` 제외, URL 자격증명·웹훅 토큰 경로 자동 제거
