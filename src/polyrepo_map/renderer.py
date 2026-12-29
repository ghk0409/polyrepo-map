"""2-Tier Markdown renderer (SYSTEM_MAP.md with auto Mermaid + index/*.md), supporting en/ko."""

from __future__ import annotations

import collections
import re
from typing import Dict, List, Set, Tuple

from polyrepo_map.config import SysmapConfig
from polyrepo_map.scanner import rel_link


def _mermaid_id(label: str) -> str:
    return "N_" + re.sub(r"[^A-Za-z0-9]", "_", label)


def _t(cfg: SysmapConfig, en: str, ko: str) -> str:
    return ko if cfg.language == "ko" else en


def render_services_md(cfg: SysmapConfig, services: List[dict], generated_at: str) -> str:
    idx_dir = cfg.output_dir / "index"
    lines = [
        f"# {cfg.name} {_t(cfg, 'Service Inventory', '서비스 인벤토리')} (`index/services.md`)",
        "",
        f"> {_t(cfg, 'Auto-generated', '자동 생성')}: `{generated_at}` (`polyrepo-map`) — "
        + _t(cfg, "Do not edit manually. Update metadata in `sysmap.json`.", "수동 편집 금지. 설명·제외 목록은 `sysmap.json`에서 관리."),
        "> " + (
            _t(cfg, "Scans the checked-out branch, including untracked files that Git does not ignore.", "체크아웃된 브랜치를 읽으며, Git이 무시하지 않는 새 파일도 포함합니다.")
            if cfg.include_untracked
            else _t(cfg, "Scans tracked files of the checked-out branch. Ignored files, submodules, and untracked files are left out.", "체크아웃된 브랜치에서 Git이 추적하는 파일만 읽습니다. 무시 파일·서브모듈·커밋하지 않은 새 파일은 제외합니다.")
        ),
        "",
    ]

    groups = list(cfg.groups)
    known_gids = {g["id"] for g in groups}
    if any(s["group"] not in known_gids for s in services):
        groups.append({"id": "other", "title": _t(cfg, "Other (Auto-discovered)", "기타 (자동 발견)")})

    by_group: Dict[str, List[dict]] = collections.defaultdict(list)
    for s in services:
        gid = s["group"] if s["group"] in known_gids else "other"
        by_group[gid].append(s)

    hdr = _t(
        cfg,
        "| Repo | Status | Branch | Files | Languages | Domains / Ports | Datastores | Entry Docs |",
        "| 레포 | 상태 | 브랜치 | 파일 수 | 주 언어 | 도메인 / 포트 | 데이터스토어 | 진입 문서 |",
    )

    for g in groups:
        items = by_group.get(g["id"], [])
        if not items:
            continue
        lines.extend([f"## {g['title']} ({len(items)})", "", hdr, "|---|---|---|---|---|---|---|---|"])
        for s in items:
            hp_parts = []
            if s["hosts"]:
                hp_parts.append(", ".join(f"`{h}`" for h in s["hosts"][:2]))
            if s["ports"]:
                hp_parts.append("port " + "/".join(s["ports"][:2]))
            hp = " · ".join(hp_parts) if hp_parts else "-"
            ds = ", ".join(s["datastores"]) if s["datastores"] else "-"
            docs = ", ".join(
                f"[{d}]({rel_link(idx_dir, s['path'] / d)})" for d in s["existing_docs"][:3]
            ) or "-"
            branch = f"`{s['branch']}`"
            if s["untracked"]:
                branch += _t(cfg, f" ({s['untracked']} untracked)", f" (새 파일 {s['untracked']})")
            lines.append(
                f"| `{s['rel']}` | {s['status']} | {branch} | {s['file_count']} | {s['top_langs']} | {hp} | {ds} | {docs} |"
            )
        lines.append("")
        for s in items:
            lines.append(f"- **`{s['rel']}`**: {s['role']}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def render_events_md(cfg: SysmapConfig, event_data: dict, generated_at: str) -> str:
    lines = [
        f"# {_t(cfg, 'Async Event, Outbox & Broker Contracts', '비동기 이벤트 · Outbox · 브로커 계약')} (`index/event-contracts.md`)",
        "",
        f"> {_t(cfg, 'Auto-generated', '자동 생성')}: `{generated_at}` (`polyrepo-map`)",
        "",
    ]

    for grp in event_data.get("declarative", []):
        lines.append(f"## {grp['name']}")
        if grp["description"]:
            lines.extend(["", grp["description"]])
        lines.extend([
            "",
            "| `event_type` | ver | Producer | Consumer | Downstream | DLQ | Status |",
            "|---|---|---|---|---|---|---|",
        ])
        for c in grp["consumers"]:
            prods = "<br>".join(c["producers"]) if c["producers"] else _t(cfg, "*(not detected locally)*", "*(로컬 코드 미탐지)*")
            status = "Matched" if c["producers"] else "Consumer Only"
            dlq = "Yes" if c["dlq"] else "No"
            lines.append(
                f"| `{c['event_type']}` | v{c['event_version']} | {prods} | `{c['handler_file']}` | {c['downstream']} | {dlq} | {status} |"
            )
        if grp["notes"]:
            lines.append("")
            for n in grp["notes"]:
                lines.append(f"- {n}")
        lines.append("")

    brokers = event_data.get("brokers", [])
    if brokers:
        lines.extend([
            f"## {_t(cfg, 'Auto-Detected Broker Topics & Queues (NestJS / Kafka / RabbitMQ / BullMQ)', '자동 탐지 브로커 토픽 · 큐 (NestJS / Kafka / RabbitMQ / BullMQ)')}",
            "",
            "| Broker | Topic / Queue / Pattern | Producers | Consumers | Status |",
            "|---|---|---|---|---|",
        ])
        for b in brokers:
            prods = "<br>".join(b["producers"][:4]) or "-"
            cons = "<br>".join(b["consumers"][:4]) or "-"
            st = "Matched" if b["matched"] else ("Consumer Only" if b["consumers"] else "Producer Only")
            lines.append(f"| {b['broker']} | `{b['topic']}` | {prods} | {cons} | {st} |")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def render_db_tables_md(cfg: SysmapConfig, db_data: dict, generated_at: str) -> str:
    shared = db_data["shared_tables"]
    owners = db_data["migration_owners"]

    lines = [
        f"# {_t(cfg, 'Database Table Access & Migration Ownership', 'DB 테이블 접근 & 마이그레이션 소유 매트릭스')} (`index/db-tables.md`)",
        "",
        f"> {_t(cfg, 'Auto-generated', '자동 생성')}: `{generated_at}` (`polyrepo-map`)",
        "> " + _t(
            cfg,
            "Static scan of SQL files, Prisma, TypeORM, SQLAlchemy, JPA, Alembic, and SQL literals. Verify with `rg <table>` before schema changes.",
            "기준: SQL·Prisma·TypeORM·SQLAlchemy·JPA·Alembic·SQL 리터럴 정적 파싱. 스키마 변경 전 해당 레포에서 `rg <테이블명>`으로 최종 확인.",
        ),
        "",
        f"## 1. {_t(cfg, f'Shared Tables (2+ repos: **{len(shared)}**)', f'공유 테이블 (2개 이상 레포 참조: **{len(shared)}개**)')}",
        "",
    ]
    if shared:
        lines.extend([
            _t(cfg, "| Table | DDL / Schema Owner | Write Repos | Read Repos | Check |", "| 테이블 | DDL / 스키마 소유 | Write 레포 | Read 레포 | 확인 |"),
            "|---|---|---|---|---|",
        ])
        ordered = sorted(shared.items(), key=lambda kv: (-kv[1]["repo_count"], kv[0]))
        for tbl, ops in ordered:
            ddl = ", ".join(f"`{r}`" for r in ops["ddl"]) or "-"
            wr = ", ".join(f"`{r}`" for r in ops["write"]) or "-"
            rd = ", ".join(f"`{r}`" for r in ops["read"]) or "-"
            if len(ops["ddl"]) > 1:
                check = _t(cfg, "same name declared by several repos — confirm it is one database", "여러 레포가 같은 이름을 선언 — 같은 DB인지 확인")
            elif not ops["ddl"]:
                check = _t(cfg, "no schema found", "스키마 선언 못 찾음")
            else:
                check = "-"
            lines.append(f"| `{tbl}` | {ddl} | {wr} | {rd} | {check} |")
    else:
        lines.append(_t(cfg, "*(No SQL tables shared across 2+ repositories detected — isolated DB per service)*", "*(2개 이상 레포가 직접 공유하는 SQL 테이블이 탐지되지 않았습니다 — 서비스별 독립 DB 구조)*"))

    lines.extend([
        "",
        f"## 2. {_t(cfg, 'Per-Service Datastores & Migration Directories', '서비스별 데이터스토어 & 마이그레이션 위치')}",
        "",
        _t(cfg, "| Repo | Datastores | Migration Directories (files) |", "| 레포 | 데이터스토어 | 마이그레이션 디렉토리 (파일 수) |"),
        "|---|---|---|",
    ])
    for o in owners:
        ds = ", ".join(o["datastores"]) or "-"
        mg = ", ".join(o["migrations"]) or "-"
        lines.append(f"| `{o['repo']}` | {ds} | {mg} |")

    lines.append("")
    return "\n".join(lines)


def render_http_contracts_md(cfg: SysmapConfig, http_data: dict, generated_at: str) -> str:
    idx_dir = cfg.output_dir / "index"
    lines = [
        f"# {_t(cfg, 'HTTP, OpenAPI, gRPC Contracts & Frontend Proxies', 'HTTP · OpenAPI · gRPC 계약 & 프론트엔드 연동 색인')} (`index/http-contracts.md`)",
        "",
        f"> {_t(cfg, 'Auto-generated', '자동 생성')}: `{generated_at}` (`polyrepo-map`)",
        "> " + _t(
            cfg,
            "Security: `.env` values are never read; webhook/token URL paths are stripped.",
            "보안: 실제 `.env` 값은 읽지 않으며, 토큰 경로를 제거한 사내 호스트와 환경변수 키 이름만 기록합니다.",
        ),
        "",
    ]

    if http_data.get("links"):
        manual_pairs = {(me["from"], me["to"]) for me in cfg.manual_edges}
        lines.extend([
            f"## {_t(cfg, 'Cross-Repo HTTP Calls', '저장소 간 HTTP 호출')}",
            "",
            _t(
                cfg,
                "`host`: the caller's code or config names a host owned by the target. `path`: the caller uses paths only the target serves (dashed `HTTP?` in the topology). Open the evidence before relying on a row. Addresses built at runtime are not detected, so a missing row does not mean there is no call.",
                "`host`: 호출 측 코드나 설정에 대상 저장소의 호스트가 있음. `path`: 대상만 제공하는 경로를 사용함(토폴로지에서 점선 `HTTP?`). 근거 파일을 열어 확인한 뒤 사용하세요. 실행 중에 조립되는 주소는 찾지 못하므로, 표에 없다고 호출이 없는 것은 아닙니다.",
            ),
            "",
            _t(cfg, "| Caller | Target | Basis | Matched | Evidence | In `manual_edges` |", "| 호출 | 대상 | 근거 | 일치 항목 | 근거 파일 | `manual_edges` 등록 |"),
            "|---|---|---|---|---|---|",
        ])
        for ln in http_data["links"]:
            matched = [f"`{h}`" for h in ln["hosts"][:3]] or [f"`{p}`" for p in ln["sample_paths"]]
            if ln["path_count"]:
                matched.append(_t(cfg, f"paths: {ln['path_count']}", f"경로 {ln['path_count']}개"))
            registered = "Yes" if (ln["from"], ln["to"]) in manual_pairs else "-"
            ev = "<br>".join(f"`{e}`" for e in ln["evidence"])
            lines.append(f"| `{ln['from']}` | `{ln['to']}` | {ln['basis']} | {', '.join(matched)} | {ev} | {registered} |")
        lines.append("")

    if http_data["openapi_specs"]:
        lines.extend([
            f"## 1. {_t(cfg, 'OpenAPI Contracts', 'OpenAPI 계약 파일 현황')}",
            "",
            "| Repo | Spec File | Title | Version | Paths | Role |",
            "|---|---|---|---|---|---|",
        ])
        for sp in http_data["openapi_specs"]:
            link = rel_link(idx_dir, cfg.workspace_root / sp["repo"] / sp["file"])
            lines.append(
                f"| `{sp['repo']}` | [`{sp['file']}`]({link}) | {sp['title']} | `{sp['version']}` | {sp['paths']} | {sp['role']} |"
            )
        lines.append("")

    if http_data.get("proto_services"):
        lines.extend([
            f"## 2. {_t(cfg, 'Protobuf / gRPC Services', 'Protobuf / gRPC 서비스 계약')}",
            "",
            "| Repo | Proto File | Package | Service | RPCs | Sample Methods |",
            "|---|---|---|---|---|---|",
        ])
        for pr in http_data["proto_services"]:
            link = rel_link(idx_dir, cfg.workspace_root / pr["repo"] / pr["file"])
            sample = ", ".join(f"`{m}`" for m in pr["rpcs"]) or "-"
            lines.append(
                f"| `{pr['repo']}` | [`{pr['file']}`]({link}) | `{pr['package']}` | `{pr['service']}` | {pr['rpc_count']} | {sample} |"
            )
        lines.append("")

    if http_data["canonical_docs"]:
        lines.extend([f"## {_t(cfg, 'Canonical Cross-Repo API Docs', '정본 API 역색인 문서')}", ""])
        for doc in http_data["canonical_docs"]:
            link = rel_link(idx_dir, cfg.workspace_root / doc["path"])
            lines.append(
                f"- **[{doc['title']}]({link})** — layouts {doc['layout_sections']} · screens {doc['screen_sections']} · unique APIs **{doc['unique_apis']}**"
            )
            lines.append(f"  - Ref: {doc['ref_line']}")
            if doc["refresh_cmd"]:
                lines.append(f"  - Refresh: `{doc['refresh_cmd']}`")
        lines.append("")

    routed = [s for s in http_data["services"] if s["route_count"] > 0]
    if routed:
        lines.extend([
            f"## {_t(cfg, 'Backend Route Prefixes (FastAPI / NestJS / Express / Spring / Go / Rust)', '백엔드 라우트 Prefix 요약 (FastAPI / NestJS / Express / Spring / Go / Rust)')}",
            "",
            "| Service | Frameworks | Est. Endpoints | Top Route Prefixes |",
            "|---|---|---|---|",
        ])
        for s in routed:
            fw = ", ".join(s.get("frameworks", [])) or "-"
            pfxs = ", ".join(f"`{p}`({n})" for p, n in s["top_prefixes"])
            lines.append(f"| `{s['rel']}` | {fw} | {s['route_count']} | {pfxs} |")
        lines.append("")

    if http_data["frontends"]:
        lines.extend([f"## {_t(cfg, 'Frontend API Proxies & Upstream Prefixes', '프론트엔드 앱 API 프록시 & 호출 Prefix')}", ""])
        for fe in http_data["frontends"]:
            lines.extend([f"### `{fe['rel']}`", ""])
            env_s = ", ".join(f"`{k}`" for k in fe["env_keys"][:10]) or "-"
            lines.append(f"- **Backend URL Env Keys**: {env_s}")
            lines.append(f"- **Next.js `app/api/**/route.ts` Proxies**: {fe['route_handler_count']}")
            if fe["route_handler_prefixes"]:
                rp = ", ".join(f"`{p}`({n})" for p, n in fe["route_handler_prefixes"])
                lines.append(f"- **Proxy Prefixes**: {rp}")
            if fe["top_api_prefixes"]:
                ap = ", ".join(f"`{p}`({n})" for p, n in fe["top_api_prefixes"])
                lines.append(f"- **Top Upstream Call Prefixes**: {ap}")
            lines.append("")

    lines.extend([
        f"## {_t(cfg, 'Internal Hosts & URL Env Keys by Repo', '레포별 사내 호스트 & URL 환경변수 키')}",
        "",
        "| Repo | Detected Internal Hosts | URL/Endpoint Env Keys (top 10) |",
        "|---|---|---|",
    ])
    for s in http_data["services"]:
        if not s["env_keys"] and not s["target_hosts"]:
            continue
        hosts = ", ".join(f"`{h}`" for h in s["target_hosts"][:6]) or "-"
        keys = ", ".join(f"`{k}`" for k in s["env_keys"][:10])
        if len(s["env_keys"]) > 10:
            keys += f" (+{len(s['env_keys']) - 10} more)"
        lines.append(f"| `{s['rel']}` | {hosts} | {keys or '-'} |")

    lines.append("")
    return "\n".join(lines)


def render_blind_spots_md(cfg: SysmapConfig, blind: dict, generated_at: str) -> str:
    lines = [
        f"# {_t(cfg, 'Blind Spots: What the Scan Could Not See', '지도가 확인하지 못한 곳')} (`index/blind-spots.md`)",
        "",
        f"> {_t(cfg, 'Auto-generated', '자동 생성')}: `{generated_at}` (`polyrepo-map`)",
        "> " + _t(
            cfg,
            "Check these places in the source instead of searching every repo again.",
            "모든 레포를 다시 검색하지 말고 여기 적힌 곳만 원본에서 확인하세요.",
        ),
        "",
        f"## {_t(cfg, 'Checkouts That Lack Fetched Commits', '받아 둔 커밋보다 뒤처진 체크아웃')}",
        "",
    ]
    none = _t(cfg, "*(none)*", "*(없음)*")
    if blind["stale"]:
        lines.extend([
            _t(cfg, "The map was built from the checked-out branch. Nothing is fetched, so the real gap can be larger.", "지도는 체크아웃된 브랜치로 만듭니다. 새로 fetch하지 않으므로 실제 차이는 더 클 수 있습니다."),
            "",
            _t(cfg, "| Repo | Branch | Missing commits | Last fetch |", "| 레포 | 브랜치 | 빠진 커밋 | 마지막 fetch |"),
            "|---|---|---|---|",
        ])
        for s in blind["stale"]:
            gaps = ", ".join(f"{b['commits']} (`{b['ref']}`)" for b in s["behind"])
            lines.append(f"| `{s['repo']}` | `{s['branch']}` | {gaps} | {s['fetched']} |")
    else:
        lines.append(none)

    lines.extend([
        "",
        f"## {_t(cfg, 'Addresses Set Outside the Repo', '레포 밖에서 정해지는 주소')}",
        "",
        _t(
            cfg,
            "The code reads these settings, but no value is in the repo, so the target is unknown. Datastores, brokers, mail, telemetry, and webhooks are left out.",
            "코드가 읽는 설정이지만 레포에 값이 없어 호출 대상을 알 수 없습니다. DB·브로커·메일·모니터링·웹훅 주소는 제외했습니다.",
        ),
        "",
    ])
    if blind["unresolved"]:
        lines.extend([_t(cfg, "| Repo | Setting (first use) |", "| 레포 | 설정 (처음 나온 곳) |"), "|---|---|"])
        for u in blind["unresolved"]:
            lines.append(f"| `{u['repo']}` | " + "<br>".join(f"`{k['key']}` (`{k['at']}`)" for k in u["keys"][:8])
                + (f"<br>+{len(u['keys']) - 8} more" if len(u["keys"]) > 8 else "") + " |")
    else:
        lines.append(none)

    lines.extend(["", f"## {_t(cfg, 'Possible Calls With Too Little Evidence', '근거가 부족한 호출 후보')}", ""])
    if blind["weak_links"]:
        lines.extend([_t(cfg, "| Caller | Possible target | Shared path | Evidence |", "| 호출 | 대상 후보 | 일치한 경로 | 근거 파일 |"), "|---|---|---|---|"])
        for w in blind["weak_links"]:
            lines.append(f"| `{w['from']}` | `{w['to']}` | `{w['sample_paths'][0]}` | `{w['evidence'][0]}` |")
    else:
        lines.append(none)

    lines.extend(["", f"## {_t(cfg, 'Addresses Built at Runtime', '실행 중에 조립하는 주소')}", ""])
    if blind["assembled"]:
        lines.extend([
            _t(
                cfg,
                "The code names another repo as a plain string and also builds an address, so it may call that repo.",
                "코드에 다른 레포 이름이 문자열로 있고 주소도 직접 조립하므로, 그 레포를 호출할 수 있습니다.",
            ),
            "",
            _t(cfg, "| Repo | Possible target | Named at | Address built at |", "| 레포 | 대상 후보 | 이름이 나온 곳 | 주소를 조립하는 곳 |"),
            "|---|---|---|---|",
            *(f"| `{a['from']}` | `{a['to']}` | `{a['at']}` | `{a['built_at']}` |" for a in blind["assembled"]),
        ])
    else:
        lines.append(none)

    lines.extend(["", f"## {_t(cfg, 'Services With No Known Domain', '도메인을 모르는 서비스')}", ""])
    if blind["no_address"]:
        lines.extend([
            _t(
                cfg,
                "Calls to a public address of these services are missed. Add it to `services.<rel>.hosts` in `sysmap.json`.",
                "이 서비스의 공개 주소로 가는 호출은 찾지 못합니다. `sysmap.json`의 `services.<레포>.hosts`에 추가하세요.",
            ),
            "",
            *(f"- `{r}`" for r in blind["no_address"]),
        ])
    else:
        lines.append(none)
    return "\n".join(lines) + "\n"


def render_packages_md(cfg: SysmapConfig, pkg_data: dict, generated_at: str) -> str:
    idx_dir = cfg.output_dir / "index"
    lines = [
        f"# {_t(cfg, 'Internal Packages, Wheels & Workspaces', '내부 패키지 · 휠 · 워크스페이스 의존성')} (`index/packages.md`)",
        "",
        f"> {_t(cfg, 'Auto-generated', '자동 생성')}: `{generated_at}` (`polyrepo-map`)",
        "",
    ]

    for wg in pkg_data["wheel_groups"]:
        lines.append(f"## Python Wheels (`{wg['source_repo']}` → `{wg['path']}`)")
        if wg["manifest_doc"]:
            link = rel_link(idx_dir, cfg.workspace_root / wg["manifest_doc"])
            lines.append(f"> Manifest: [`{wg['manifest_doc']}`]({link})")
        lines.extend(["", "| Package | Version | Wheel File |", "|---|---|---|"])
        for w in wg["wheels"]:
            lines.append(f"| `{w['dist']}` | `{w['version']}` | `{w['file']}` |")
        if wg["source_modules"]:
            lines.extend(["", "| Source Module | Buildable |", "|---|---|"])
            for m in wg["source_modules"]:
                lines.append(f"| `{m['name']}` | {'Yes' if m['buildable'] else 'No'} |")
        lines.append("")

    if pkg_data["npm_matrix"]:
        apps = pkg_data["npm_apps"]
        lines.extend([
            "## Scoped npm Packages",
            "",
            "| Package | " + " | ".join(apps) + " |",
            "|---|" + "|".join(["---"] * len(apps)) + "|",
        ])
        for pkg, ver_map in pkg_data["npm_matrix"].items():
            row = " | ".join(f"`{ver_map.get(a, '-')}`" for a in apps)
            lines.append(f"| `{pkg}` | {row} |")
        lines.append("")

    if pkg_data["rust_crates"]:
        lines.extend(["## Rust Workspace Crates", "", "| Repo | Crates |", "|---|---|"])
        for rc in pkg_data["rust_crates"]:
            lines.append(f"| `{rc['repo']}` | " + ", ".join(f"`{c}`" for c in rc["crates"]) + " |")
        lines.append("")

    if pkg_data["go_replaces"]:
        lines.extend(["## Go Module Replace", "", "| Repo | Module | Target |", "|---|---|---|"])
        for gr in pkg_data["go_replaces"]:
            lines.append(f"| `{gr['repo']}` | `{gr['module']}` | `{gr['target']}` |")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def render_infra_md(cfg: SysmapConfig, infra_data: dict, generated_at: str) -> str:
    lines = [
        f"# {_t(cfg, 'Central GitOps & Infrastructure Deployments', '중앙 GitOps · 인프라 배포 역매핑')} (`index/infra-deployments.md`)",
        "",
        f"> {_t(cfg, 'Auto-generated', '자동 생성')}: `{generated_at}` (`polyrepo-map`)",
        "> " + _t(cfg, "SOPS encrypted files (`.enc.yaml`) are skipped.", "SOPS 암호화 파일(`.enc.yaml`)은 건너뜁니다."),
        "",
    ]
    for rep in infra_data["repos"]:
        lines.extend([f"## `{rep['repo']}`", ""])

        if rep["linked_services"]:
            lines.extend([
                f"### {_t(cfg, 'Service Repo ↔ Deployment Manifests', '배포 매니페스트 ↔ 서비스 레포 매핑')}",
                "",
                "| Service Repo | Manifest Paths |",
                "|---|---|",
            ])
            for svc_rel, manifests in rep["linked_services"].items():
                m_str = ", ".join(f"`{m}`" for m in manifests[:6])
                if len(manifests) > 6:
                    m_str += f" (+{len(manifests) - 6} more)"
                lines.append(f"| `{svc_rel}` | {m_str} |")
            lines.append("")

        if rep["caddy_routes"]:
            lines.extend([
                f"### {_t(cfg, 'Caddy Reverse Proxy Routes', 'Caddy 리버스 프록시 라우팅')}",
                "",
                "| Host / Pattern | Upstream | File |",
                "|---|---|---|",
            ])
            for cr in rep["caddy_routes"]:
                lines.append(f"| `{cr['host']}` | " + ", ".join(f"`{u}`" for u in cr["upstreams"]) + f" | `{cr['file']}` |")
            lines.append("")

        if rep["k8s_workloads"]:
            lines.extend([
                f"### {_t(cfg, 'Kubernetes Workloads & Images', 'K8s 워크로드 & 이미지 목록')}",
                "",
                "| Manifest | Linked Services | Images | Hosts |",
                "|---|---|---|---|",
            ])
            for wl in rep["k8s_workloads"][:40]:
                svcs = ", ".join(f"`{s}`" for s in wl["matched_services"]) or "-"
                imgs = ", ".join(f"`{i}`" for i in wl["images"][:2]) or "-"
                hosts = ", ".join(f"`{h}`" for h in wl["hosts"][:2]) or "-"
                lines.append(f"| `{wl['file']}` | {svcs} | {imgs} | {hosts} |")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _build_auto_mermaid(
    cfg: SysmapConfig,
    services: List[dict],
    http_data: dict,
    event_data: dict,
    infra_data: dict,
) -> List[str]:
    lines = ["```mermaid", "flowchart LR"]

    visible = [s for s in services if s["status"] in {"active", "design", "infra"}]
    svc_by_rel = {s["rel"]: s for s in services}

    groups = list(cfg.groups)
    known_gids = {g["id"] for g in groups}
    by_group: Dict[str, List[dict]] = collections.defaultdict(list)
    for s in visible:
        gid = s["group"] if s["group"] in known_gids else "other"
        by_group[gid].append(s)
    if by_group.get("other") and "other" not in known_gids:
        groups.append({"id": "other", "title": _t(cfg, "Other (Auto-discovered)", "기타 (자동 발견)")})

    emitted_nodes: Set[str] = set()
    for g in groups:
        items = by_group.get(g["id"], [])
        if not items:
            continue
        lines.append(f'    subgraph {_mermaid_id(g["id"])}["{g["title"]}"]')
        for s in items:
            nid = _mermaid_id(s["rel"])
            emitted_nodes.add(s["rel"])
            lines.append(f'        {nid}["{s["name"]}"]')
        lines.append("    end")

    edges: Set[Tuple[str, str, str, str]] = set()
    for me in cfg.manual_edges:
        edges.add((me["from"], me["to"], me.get("label", ""), me.get("style", "solid")))

    # Auto edges from HTTP calls; a hand-written edge for the same pair wins
    manual_pairs = {(me["from"], me["to"]) for me in cfg.manual_edges}
    for ln in http_data.get("links", []):
        pair = (ln["from"], ln["to"])
        if pair not in manual_pairs and set(pair) <= emitted_nodes:
            edges.add((*pair, "HTTP", "solid") if ln["basis"] == "host" else (*pair, "HTTP?", "dashed"))

    # Auto edges from declarative event contracts
    for grp in event_data.get("declarative", []):
        consumer = grp["consumer_repo"]
        for c in grp["consumers"]:
            for prod_loc in c["producers"]:
                raw = prod_loc.strip("`").split(":")[0]
                for rel in emitted_nodes:
                    if raw.startswith(rel + "/"):
                        edges.add((rel, consumer, "outbox/event", "solid"))

    # Auto edges from auto-detected broker topics (cross-repo Producer -> Consumer)
    for b in event_data.get("brokers", []):
        if not b["matched"]:
            continue
        for pr in b["prod_repos"]:
            for cr in b["cons_repos"]:
                if pr != cr and pr in emitted_nodes and cr in emitted_nodes:
                    edges.add((pr, cr, b["broker"], "solid"))

    # Auto edges from central infra -> linked services
    if infra_data.get("enabled"):
        for rep in infra_data["repos"]:
            infra_rel = rep["repo"]
            for svc_rel in rep["linked_services"]:
                if infra_rel in emitted_nodes and svc_rel in emitted_nodes:
                    edges.add((infra_rel, svc_rel, "GitOps deploy", "dashed"))

    ext_nodes: Set[str] = set()
    for src, dst, label, style in sorted(edges):
        for ep in (src, dst):
            if ep not in emitted_nodes and ep not in ext_nodes:
                if ep in svc_by_rel:
                    lines.append(f'    {_mermaid_id(ep)}["{svc_by_rel[ep]["name"]}"]')
                else:
                    lines.append(f'    {_mermaid_id(ep)}[("{ep}")]')
                ext_nodes.add(ep)
        arrow = "-.->" if style == "dashed" else "-->"
        lbl = f'|"{label}"|' if label else ""
        lines.append(f"    {_mermaid_id(src)} {arrow}{lbl} {_mermaid_id(dst)}")

    lines.append("```")
    return lines


def render_system_map_md(
    cfg: SysmapConfig,
    services: List[dict],
    http_data: dict,
    db_data: dict,
    event_data: dict,
    pkg_data: dict,
    infra_data: dict,
    blind: dict,
    generated_files: List[str],
    generated_at: str,
    refresh_cmd: str,
) -> str:
    flows_dir = cfg.output_dir / "flows"
    flow_files = sorted(
        p.name for p in flows_dir.glob("*.md") if p.name != "README.md"
    ) if flows_dir.is_dir() else []

    active_count = sum(1 for s in services if s["status"] == "active")
    shared_tbl_count = len(db_data["shared_tables"])
    openapi_count = len(http_data["openapi_specs"])
    proto_count = len(http_data.get("proto_services", []))
    decl_events = sum(len(g["consumers"]) for g in event_data.get("declarative", []))
    broker_topics = len(event_data.get("brokers", []))

    lines = [
        f"# {cfg.name} {_t(cfg, 'Cross-Repo System Map', '크로스-레포 시스템 맵')} (`SYSTEM_MAP.md`)",
        "",
        f"> {_t(cfg, 'Auto-generated', '자동 생성')}: `{generated_at}` | {_t(cfg, 'Refresh', '갱신')}: `{refresh_cmd}`",
        "> " + _t(
            cfg,
            "Read this map first to locate cross-repo seams in seconds. Query `index/*.md` with `rg` for details.",
            "목적: 여러 레포를 뒤지기 전에 **연동 경계와 진입 파일**을 10초 안에 찾는다. 세부 목록은 `index/`에서 필요한 항목만 `rg`로 조회한다.",
        ),
        "",
        f"## 1. {_t(cfg, 'Topology Overview', '전체 연동 토폴로지')}",
        "",
        *_build_auto_mermaid(cfg, services, http_data, event_data, infra_data),
        "",
        f"## 2. {_t(cfg, 'Quick Router (Where to Look First)', '작업 유형별 먼저 볼 곳 (Quick Router)')}",
        "",
        _t(cfg, "| Task | Start Here |", "| 하려는 작업 | 먼저 확인할 색인 / 문서 |"),
        "|---|---|",
    ]

    if cfg.quick_routes:
        for qr in cfg.quick_routes:
            lines.append(f"| **{qr['task']}** | {qr['target']} |")
    else:
        http_meta = f"OpenAPI {openapi_count}" + (f", gRPC {proto_count}" if proto_count else "") + f", FE {len(http_data['frontends'])}"
        lines.append(
            f"| **{_t(cfg, 'HTTP / OpenAPI / gRPC & Frontend API Impact', 'HTTP · OpenAPI · gRPC 계약 & 프론트엔드 연동 확인')}** | [`index/http-contracts.md`](index/http-contracts.md) ({http_meta}) |"
        )
        lines.append(
            f"| **{_t(cfg, 'Shared DB Tables & Migration Ownership', 'DB 테이블 공유 & 마이그레이션 소유 확인')}** | [`index/db-tables.md`](index/db-tables.md) ({_t(cfg, f'{shared_tbl_count} shared tables', f'공유 테이블 {shared_tbl_count}개')}) |"
        )
        if "index/event-contracts.md" in generated_files:
            ev_meta = f"outbox/rules {decl_events}, broker topics {broker_topics}" if broker_topics else f"events {decl_events}"
            lines.append(
                f"| **{_t(cfg, 'Async Events, Outbox & Message Brokers', '비동기 이벤트 · Outbox · 브로커 계약 변경')}** | [`index/event-contracts.md`](index/event-contracts.md) ({ev_meta}) |"
            )
        if "index/infra-deployments.md" in generated_files:
            lines.append(
                f"| **{_t(cfg, 'GitOps, Caddy & K8s Deployments', 'GitOps · Caddy · K8s 배포 및 도메인 라우팅')}** | [`index/infra-deployments.md`](index/infra-deployments.md) |"
            )
        if "index/packages.md" in generated_files:
            lines.append(
                f"| **{_t(cfg, 'Internal Packages, Wheels & Workspaces', '내부 패키지 · 휠 · 워크스페이스 의존성')}** | [`index/packages.md`](index/packages.md) |"
            )
        unsure = len({u["repo"] for u in blind["unresolved"]})
        lines.append(
            f"| **{_t(cfg, 'What the Map Could Not See', '지도가 확인하지 못한 곳')}** | [`index/blind-spots.md`](index/blind-spots.md) ("
            + _t(cfg, f"{len(blind['stale'])} stale checkouts, {unsure} repos with unknown targets", f"뒤처진 체크아웃 {len(blind['stale'])}개, 대상 모르는 주소가 있는 레포 {unsure}개")
            + ") |"
        )
        lines.append(
            f"| **{_t(cfg, 'Full Repo Inventory (Branches, Ports, Entry Docs)', '전체 레포 인벤토리 (브랜치·포트·진입 문서)')}** | [`index/services.md`](index/services.md) ({len(services)} repos, {active_count} active) |"
        )

    lines.extend([
        "",
        f"## 3. {_t(cfg, 'Active Services Quick Table', '핵심 서비스 빠른 조회표 (Active / Infra / Design)')}",
        "",
        _t(cfg, "| Repo | Role | Primary Datastores | Entry Doc |", "| 레포 | 역할 | 주 데이터스토어 | 진입 문서 |"),
        "|---|---|---|---|",
    ])
    for s in services:
        if s["status"] not in ("active", "design", "infra"):
            continue
        ds = ", ".join(s["datastores"][:3]) if s["datastores"] else "-"
        doc_link = (
            f"[{s['existing_docs'][0]}]({rel_link(cfg.output_dir, s['path'] / s['existing_docs'][0])})"
            if s["existing_docs"]
            else "-"
        )
        lines.append(f"| `{s['rel']}` | {s['role']} | {ds} | {doc_link} |")

    if flow_files:
        lines.extend([
            "",
            f"## 4. {_t(cfg, 'Distilled Cross-Repo Flow Notes (`flows/`)', '증류된 크로스-레포 흐름 노트 (`flows/`)')}",
            "",
            _t(
                cfg,
                "Accumulate cross-repo domain flows in 15-35 lines under [`flows/README.md`](flows/README.md).",
                "여러 레포를 걸쳐 파악한 도메인 흐름은 [`flows/README.md`](flows/README.md) 규칙에 따라 15~35줄로 누적합니다.",
            ),
            "",
        ])
        for ff in flow_files:
            first_h = ""
            for ln in (flows_dir / ff).read_text("utf-8", "ignore").splitlines():
                if ln.startswith("# "):
                    first_h = ln[2:].strip()
                    break
            lines.append(f"- [`flows/{ff}`](flows/{ff}) — {first_h}")

    lines.extend([
        "",
        f"## 5. {_t(cfg, 'Operating Rules', '운영 규칙')}",
        "",
        _t(
            cfg,
            "- **Do not edit manually**: `SYSTEM_MAP.md` and `index/*.md` are overwritten by `polyrepo-map build`.",
            "- **수동 편집 금지**: `SYSTEM_MAP.md`와 `index/*.md`는 모두 `polyrepo-map`이 덮어씁니다.",
        ),
        _t(
            cfg,
            "- **Metadata & overrides**: Edit [`sysmap.json`](sysmap.json) and rebuild.",
            "- **메타데이터 수정**: 서비스 설명·제외 목록·수동 엣지는 [`sysmap.json`](sysmap.json)에서 수정 후 재실행합니다.",
        ),
        _t(
            cfg,
            "- **Agent workflow**: Run `polyrepo-map query <repo|table|event>` first. Without the command, `rg` the relevant `index/*.md`, then open only the files it names.",
            "- **에이전트 활용 팁**: 먼저 `polyrepo-map query <레포|테이블|이벤트>`를 실행합니다. 명령이 없으면 해당 `index/*.md`를 `rg`로 조회하고 지목된 파일만 읽습니다.",
        ),
        "",
    ])
    return "\n".join(lines)
