"""HTTP contracts, OpenAPI specs, Protobuf/gRPC, multi-framework routes, and frontend proxy extractor."""

from __future__ import annotations

import collections
import json
import re
from pathlib import Path
from typing import Dict, List, Set

from polyrepo_map.config import SysmapConfig
from polyrepo_map.scanner import ENV_URL_KEY_RE, URL_RE, iter_source_files, sanitize_url_to_host

OPENAPI_PATH_RE = re.compile(r"^\s{2}(/[^\s:]+):\s*$", re.M)
PROTO_PKG_RE = re.compile(r"^\s*package\s+([a-zA-Z0-9_.]+)\s*;", re.M)
PROTO_SVC_RE = re.compile(r"\bservice\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{([^}]*)\}", re.S)
PROTO_RPC_RE = re.compile(r"\brpc\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")


PY_DECORATOR_RE = re.compile(
    r"@((?:self\.)?\w+)\.(?:get|post|put|patch|delete|route|api_route|websocket)\(\s*(?:path\s*=\s*)?[\"']([^\"']*)[\"']"
)
PY_ADD_ROUTE_RE = re.compile(
    r"\b((?:self\.)?\w+)\.(?:add_api_route|add_url_rule|add_api_websocket_route)\(\s*(?:path\s*=\s*)?[\"']([^\"']*)[\"']"
)


# Prefixes added where a router is mounted, usually in another file than the routes themselves
MOUNT_PREFIX_RES = {
    (".py",): re.compile(r"(?:\b(?:url_)?prefix\s*=\s*|\.mount\(\s*)[\"'](/[^\"'{]+)[\"']"),
    (".ts", ".js"): re.compile(r"(?:\.use\(\s*|setGlobalPrefix\(\s*|\bprefix\s*:\s*)[\"'](/?[a-zA-Z][^\"'*]*|/[^\"'*]+)[\"']"),
    (".go",): re.compile(r"\.(?:Group|PathPrefix|Mount|Route)\(\s*\"(/[^\"]+)\""),
    (".rs",): re.compile(r"\.nest\(\s*\"(/[^\"]+)\""),
    (".java", ".kt", ".properties", ".yaml", ".yml"): re.compile(r"context-path\s*[=:]\s*[\"']?(/[A-Za-z0-9_/-]+)"),
}


def _extract_mounts(repo: Path) -> List[str]:
    found: Set[str] = set()
    for exts, rx in MOUNT_PREFIX_RES.items():
        for p in iter_source_files(repo, exts):
            found.update(m.group(1) for m in rx.finditer(p.read_text("utf-8", "ignore")))
    return sorted(m for m in found if " " not in m and m.strip("/"))


def _full_path(base: str, sub: str) -> str:
    return "/" + "/".join(p for p in (base.strip("/"), sub.strip("/")) if p)


def _join_route_prefix(base: str, sub: str) -> str:
    b = base.strip("/")
    s = sub.strip("/")
    full = "/".join(p for p in (b, s) if p)
    segs = [seg for seg in full.split("/") if seg and not seg.startswith(("{", ":"))]
    return "/" + "/".join(segs[:3]) if segs else "/"


def _extract_openapi_specs(repo: Path, rel: str) -> List[dict]:
    specs: List[dict] = []
    for p in iter_source_files(repo, (".json", ".yaml", ".yml"), include_tests=False, max_bytes=2_000_000):
        low = str(p.relative_to(repo)).lower()
        if "openapi" not in low and "swagger" not in low:
            continue
        if any(seg in low for seg in ("node_modules", "dist", "build", ".next")):
            continue
        txt = p.read_text("utf-8", "ignore")
        title = ""
        version = ""
        path_list: List[str] = []
        if p.suffix == ".json":
            try:
                data = json.loads(txt)
                if not isinstance(data, dict) or ("openapi" not in data and "swagger" not in data):
                    continue
                info = data.get("info") or {}
                title = str(info.get("title", ""))
                version = str(info.get("version", ""))
                paths = data.get("paths") or {}
                path_list = [str(k) for k in paths] if isinstance(paths, dict) else []
            except Exception:
                continue
        else:
            if "openapi:" not in txt[:500] and "swagger:" not in txt[:500]:
                continue
            tm = re.search(r"^\s*title:\s*[\"']?([^\"'\n]+)", txt, re.M)
            vm = re.search(r"^\s*version:\s*[\"']?([^\"'\n]+)", txt, re.M)
            title = tm.group(1).strip() if tm else ""
            version = vm.group(1).strip() if vm else ""
            path_list = OPENAPI_PATH_RE.findall(txt)

        spec_rel = str(p.relative_to(repo))
        role = "consumer-copy" if (
            repo.name not in spec_rel.lower()
            and any(k in p.stem.lower() for k in ("source", "cloud", "backend"))
            and p.name not in ("openapi.json", "openapi.yaml", "openapi.yml")
        ) else "spec"

        specs.append({
            "repo": rel,
            "file": spec_rel,
            "title": title or p.stem,
            "version": version or "-",
            "paths": len(path_list),
            "path_list": path_list,
            "role": role,
        })
    return specs


def _extract_proto_services(repo: Path, rel: str) -> List[dict]:
    protos: List[dict] = []
    for p in iter_source_files(repo, (".proto",), include_tests=False):
        txt = p.read_text("utf-8", "ignore")
        pkg_m = PROTO_PKG_RE.search(txt)
        pkg = pkg_m.group(1) if pkg_m else "-"
        for sm in PROTO_SVC_RE.finditer(txt):
            svc_name = sm.group(1)
            rpcs = PROTO_RPC_RE.findall(sm.group(2))
            protos.append({
                "repo": rel,
                "file": str(p.relative_to(repo)),
                "package": pkg,
                "service": svc_name,
                "rpc_count": len(rpcs),
                "rpcs": rpcs[:6],
            })
    return protos


def _extract_routes(repo: Path) -> Dict[str, object]:
    route_count = 0
    prefixes: Dict[str, int] = collections.Counter()
    frameworks: Set[str] = set()
    paths: Set[str] = set()

    # 1. Python FastAPI / Flask
    for p in iter_source_files(repo, (".py",), include_tests=False):
        txt = p.read_text("utf-8", "ignore")
        # Each router variable (`router`, `self.router`, `bp`) carries its own prefix
        var_prefix = {
            m.group(1): m.group(2)
            for m in re.finditer(
                r"((?:self\.)?\w+)\s*(?::\s*\w+\s*)?=\s*(?:\w+\.)?(?:APIRouter|Blueprint)\([^)]*?(?:url_)?prefix\s*=\s*[\"']([^\"']+)[\"']",
                txt,
            )
        }
        eps = [
            (m.group(1), m.group(2))
            for rx in (PY_DECORATOR_RE, PY_ADD_ROUTE_RE)
            for m in rx.finditer(txt)
            if m.group(2).startswith("/") or (not m.group(2) and m.group(1) in var_prefix)
        ]
        if eps:
            frameworks.add("FastAPI/Flask")
            route_count += len(eps)
            for var, ep in eps:
                pfx = var_prefix.get(var, "")
                prefixes[_join_route_prefix(pfx, "" if pfx else ep)] += 1
                paths.add(_full_path(pfx, ep))

    # 2. TypeScript / JavaScript: NestJS + Express / Fastify / Hono
    for p in iter_source_files(repo, (".ts", ".js"), include_tests=False):
        if p.name.endswith((".spec.ts", ".test.ts", ".d.ts", ".spec.js", ".test.js")):
            continue
        txt = p.read_text("utf-8", "ignore")
        # NestJS @Controller(...) + @Get/@Post/...
        if "@Controller(" in txt:
            ctrl_m = re.search(
                r"@Controller\(\s*(?:['\"]([^'\"]*)['\"]|\{[^}]*path\s*:\s*['\"]([^'\"]*)['\"])",
                txt,
            )
            base_path = (ctrl_m.group(1) or ctrl_m.group(2) or "") if ctrl_m else ""
            eps = re.findall(r"@(?:Get|Post|Put|Patch|Delete|All)\(\s*(?:['\"]([^'\"]*)['\"])?\s*\)", txt)
            if eps:
                frameworks.add("NestJS")
                route_count += len(eps)
                for ep in eps:
                    prefixes[_join_route_prefix(base_path, ep)] += 1
                    paths.add(_full_path(base_path, ep))
        # Express / Fastify / Hono
        exp_eps = re.findall(
            r"\b(?:app|router|fastify|server)\.(?:get|post|put|patch|delete)\(\s*['\"](/[^'\"]*)['\"]",
            txt,
        )
        if exp_eps:
            frameworks.add("Express/Fastify")
            route_count += len(exp_eps)
            for ep in exp_eps:
                prefixes[_join_route_prefix("", ep)] += 1
                paths.add(ep)

    # 3. Java / Kotlin: Spring Boot (@RequestMapping + @GetMapping/...)
    for p in iter_source_files(repo, (".java", ".kt"), include_tests=False):
        txt = p.read_text("utf-8", "ignore")
        if "@RestController" not in txt and "@Controller" not in txt and "@RequestMapping" not in txt:
            continue
        cls_m = re.search(r"@RequestMapping\(\s*(?:(?:value|path)\s*=\s*)?\"([^\"]+)\"", txt)
        base_path = cls_m.group(1) if cls_m else ""
        eps = re.findall(
            r"@(?:Get|Post|Put|Patch|Delete)Mapping\(\s*(?:(?:value|path)\s*=\s*)?(?:\"([^\"]*)\")?\s*\)",
            txt,
        )
        # Also handle @GetMapping without parentheses
        bare = len(re.findall(r"@(?:Get|Post|Put|Patch|Delete)Mapping\b(?!\s*\()", txt))
        total_sp = len(eps) + bare
        if total_sp > 0:
            frameworks.add("Spring")
            route_count += total_sp
            for ep in eps:
                prefixes[_join_route_prefix(base_path, ep)] += 1
                paths.add(_full_path(base_path, ep))
            if bare:
                prefixes[_join_route_prefix(base_path, "")] += bare
                paths.add(_full_path(base_path, ""))

    # 4. Go: net/http / Chi / Gin / Echo
    for p in iter_source_files(repo, (".go",), include_tests=False):
        if p.name.endswith("_test.go") or "/gen/" in str(p):
            continue
        txt = p.read_text("utf-8", "ignore")
        eps = re.findall(r'\.(?:HandleFunc|Handle|GET|POST|PUT|PATCH|DELETE|Get|Post|Put|Patch|Delete)\(\s*"([^"]+)"', txt)
        for ep in eps:
            path = ep.split()[-1] if " " in ep else ep
            if not path.startswith("/"):
                continue
            frameworks.add("Go HTTP")
            route_count += 1
            prefixes[_join_route_prefix("", path)] += 1
            paths.add(path)

    # 5. Rust: Axum / Actix
    for p in iter_source_files(repo, (".rs",), include_tests=False):
        txt = p.read_text("utf-8", "ignore")
        eps = re.findall(r'\.route\(\s*"([^"]+)"', txt)
        for ep in eps:
            if not ep.startswith("/"):
                continue
            frameworks.add("Rust Axum")
            route_count += 1
            prefixes[_join_route_prefix("", ep)] += 1
            paths.add(ep)

    return {
        "route_count": route_count,
        "top_prefixes": prefixes.most_common(8),
        "frameworks": sorted(frameworks),
        "paths": sorted(paths),
    }


def _extract_frontend_proxies(repo: Path, api_prefixes: List[str]) -> dict:
    api_routes: List[str] = []
    upstream_paths: Dict[str, int] = collections.Counter()
    env_keys: Set[str] = set()
    pfx_alt = "|".join(re.escape(x) for x in (api_prefixes or ["api", "v1", "v2", "auth", "admin"]))
    path_pat = re.compile(rf'["\'`](/api/[a-zA-Z0-9_/{{}}$?-]+|/(?:{pfx_alt})(?:/[a-zA-Z0-9_/{{}}$?-]*)?)["\'`]')

    for p in iter_source_files(repo, (".ts", ".tsx", ".js", ".mjs", ".yaml", ".yml", ".example"), include_tests=False):
        rel_p = str(p.relative_to(repo))
        txt = p.read_text("utf-8", "ignore")
        for k in ENV_URL_KEY_RE.findall(txt):
            env_keys.add(k)
        if p.suffix not in (".ts", ".tsx", ".js", ".mjs"):
            continue
        if p.name in ("route.ts", "route.js") and "/api/" in f"/{rel_p}":
            m = re.search(r"(?:src/)?app(/api/.*)/route\.[tj]s$", rel_p)
            if m:
                api_routes.append(m.group(1))
        if any(k in p.name.lower() for k in ("fetch", "api", "route", "service", "client", "proxy")) or "/api/" in f"/{rel_p}":
            for m in path_pat.findall(txt):
                clean = re.sub(r"\$\{[^}]+\}", "{}", m).split("?")[0]
                segs = [s for s in clean.strip("/").split("/") if s]
                if segs:
                    upstream_paths["/" + "/".join(segs[:3])] += 1

    return {
        "route_handler_count": len(api_routes),
        "route_handler_prefixes": collections.Counter(
            "/" + "/".join(r.strip("/").split("/")[:3]) for r in api_routes
        ).most_common(12),
        "top_api_prefixes": upstream_paths.most_common(12),
        "env_keys": sorted(env_keys),
    }


def extract_http_and_contracts(cfg: SysmapConfig, services: List[dict]) -> dict:
    service_http: List[dict] = []
    openapi_specs: List[dict] = []
    proto_services: List[dict] = []
    frontends: List[dict] = []
    canonical_summaries: List[dict] = []

    for svc in services:
        repo: Path = svc["path"]
        rel = svc["rel"]

        specs = _extract_openapi_specs(repo, rel)
        openapi_specs.extend(specs)
        proto_services.extend(_extract_proto_services(repo, rel))

        env_keys: Set[str] = set()
        target_hosts: Set[str] = set()
        for p in iter_source_files(
            repo,
            (".py", ".ts", ".tsx", ".js", ".go", ".rs", ".java", ".kt", ".yaml", ".yml", ".toml", ".properties", ".example"),
            extra_filenames=("Caddyfile",),
            include_tests=False,
        ):
            txt = p.read_text("utf-8", "ignore")
            is_cfg_file = (
                any(k in p.name.lower() for k in ("config", "setting", "env", "fetch", "client", "proxy", "compose", "deploy", "k8s", "caddy", "application"))
                or any(d in p.parts for d in ("k3s-manifests", "k8s", "host", "deploy", "manifests"))
            )
            if is_cfg_file:
                for k in ENV_URL_KEY_RE.findall(txt):
                    env_keys.add(k)
                for u in URL_RE.findall(txt):
                    h = sanitize_url_to_host(u, cfg.internal_domains)
                    if h:
                        target_hosts.add(h)

        routes = _extract_routes(repo)
        service_http.append({
            "rel": rel,
            "group": svc["group"],
            "env_keys": sorted(env_keys),
            "target_hosts": sorted(target_hosts),
            "route_count": routes["route_count"],
            "top_prefixes": routes["top_prefixes"],
            "frameworks": routes["frameworks"],
            "mounts": _extract_mounts(repo),
            "paths": sorted({*routes["paths"], *(p for sp in specs if sp["role"] == "spec" for p in sp["path_list"])}),
        })

        if svc["is_frontend_only"] or (repo / "apps/web").exists() or (repo / "web").exists():
            fe = _extract_frontend_proxies(repo, cfg.api_path_prefixes)
            if fe["route_handler_count"] > 0 or fe["top_api_prefixes"]:
                frontends.append({
                    "rel": rel,
                    "role": svc["role"],
                    **fe,
                })

    for doc_cfg in cfg.canonical_docs:
        doc_path = cfg.workspace_root / doc_cfg["path"]
        if not doc_path.exists():
            continue
        txt = doc_path.read_text("utf-8", "ignore")
        ref_m = re.search(r"(?:Ref|Reference|기준):\s*(.+)", txt)
        apis = set(re.findall(r"^\|\s*(GET|POST|PUT|PATCH|DELETE)\s*\|\s*`([^`]+)`\s*\|", txt, re.M))
        layouts = re.findall(r"^###\s+`([^`]+layout\.tsx)`", txt, re.M)
        screens = re.findall(r"^####\s+`([^`]+)`", txt, re.M)
        canonical_summaries.append({
            "title": doc_cfg.get("title", doc_cfg["path"]),
            "path": doc_cfg["path"],
            "refresh_cmd": doc_cfg.get("refresh_cmd", ""),
            "ref_line": ref_m.group(1).strip() if ref_m else "-",
            "unique_apis": len(apis),
            "layout_sections": len(layouts),
            "screen_sections": len(screens),
        })

    return {
        "services": service_http,
        "openapi_specs": openapi_specs,
        "proto_services": proto_services,
        "frontends": frontends,
        "canonical_docs": canonical_summaries,
    }
