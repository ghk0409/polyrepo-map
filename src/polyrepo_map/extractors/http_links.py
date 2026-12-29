"""Cross-repo HTTP link detection: which repo calls which, and the file that proves it.

Two kinds of evidence, both deterministic:

* ``host`` - the caller's code or config names a host that belongs to exactly one other repo (repo name, alias,
  Compose/Kubernetes service name, ingress host, or a host the infra repo routes to it).
* ``path`` - the caller uses URL paths that only one other repo serves. Weaker, so it needs two
  distinct paths, or one path next to a base-URL variable named after the target.

Neither proves the call happens at runtime (a block-list also names hosts), so every row keeps its
evidence. Addresses assembled at runtime are not found.
"""

from __future__ import annotations

import collections
import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

from polyrepo_map.config import SysmapConfig
from polyrepo_map.scanner import LOCAL_IGNORED_HOSTS, TEST_DIRS, iter_source_files

CODE_EXTS = (".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".go", ".rs", ".java", ".kt")
CONFIG_EXTS = (".yaml", ".yml", ".toml", ".properties", ".example")

URL_HOST_RE = re.compile(r"\b(?:https?|grpc|wss?)://(?:[^\s/@\"'`]*@)?([a-zA-Z0-9](?:[a-zA-Z0-9.-]*[a-zA-Z0-9])?)(?![a-zA-Z0-9.-])")
# ORDERS_ADDR=orders:8080 / ORDERS_HOST: "orders" (Compose, .env.example)
ENV_HOST_RE = re.compile(
    r"\b[A-Z][A-Z0-9_]*(?:_HOST|_HOSTNAME|_ADDR|_ADDRESS|_ENDPOINT|_URL|_URI|_SERVICE)[\"']?\s*[:=]\s*[\"']?"
    r"([a-z0-9](?:[a-z0-9.-]*[a-z0-9])?)(?::\d+)?[\"']?\s*(?:#.*)?$"
)
# Kubernetes splits the same thing over two lines: `- name: ORDERS_ADDR` / `value: orders:8080`
K8S_ENV_RE = re.compile(
    r"name:\s*[\"']?[A-Z][A-Z0-9_]*(?:_HOST|_HOSTNAME|_ADDR|_ADDRESS|_ENDPOINT|_URL|_URI|_SERVICE)[\"']?[ \t]*\n[ \t]*value:[ \t]*[\"']?"
    r"([a-z0-9](?:[a-z0-9.-]*[a-z0-9])?)(?::\d+)?[\"']?\s*$",
    re.M,
)
COMMENT_PREFIXES = ("#", "//", "*", "/*", "--", "<!--")
# Allow-lists name the hosts that call us, which is the opposite direction
INBOUND_LINE_RE = re.compile(r"cors|origin|allowed_?hosts|referer|redirect", re.I)

PATH_LITERAL_RE = re.compile(r"[\"'`](?P<base>[^\"'`\s/]*\$?\{[^}\"'`]*\})?(?P<path>/[A-Za-z0-9_][^\"'`\s?#]*)")
ROUTE_DEF_RE = re.compile(
    r"^\s*@|\.(?:add_api_route|add_url_rule|include_router|HandleFunc|Handle|route)\(|(?:url_)?prefix\s*="
    r"|\b(?:app|router|fastify|server)\.(?:get|post|put|patch|delete|use|all)\("
)
TEST_FILE_RE = re.compile(r"\.(?:spec|test|d|min|stories)\.[a-z]+$|_test\.(?:go|py)$|^test_.*\.py$|^conftest\.py$|Tests?\.(?:java|kt)$")
RESERVED_TLDS = (".invalid", ".test", ".example", ".localhost")
# Segments too common to say anything about who serves the path
GENERIC_SEGMENTS = {
    "api", "apis", "v1", "v2", "v3", "v4", "internal", "public", "admin", "health", "healthz", "live", "livez",
    "readyz", "ready", "status", "metrics", "docs", "login", "logout", "auth", "me", "rest", "graphql",
}
NAME_NOISE = {"api", "app", "service", "svc", "server", "backend", "web", "worker", "client", "url", "base", "public", "next", "http", "host"}


def _yaml_docs(txt: str) -> List[str]:
    return re.split(r"^---\s*$", txt, flags=re.M)


def _doc_name(doc: str) -> Optional[str]:
    inside = False
    for line in doc.splitlines():
        if not line[:1].isspace():
            if inside and line:
                return None
            inside = inside or line.rstrip() == "metadata:"
        elif inside:
            m = re.match(r"name:[ \t]*[\"']?([a-z0-9][a-z0-9.-]*)", line.lstrip())
            if m:
                return m.group(1)
    return None


def _compose_built_services(txt: str) -> Set[str]:
    """Compose services built from this repo. Services that only pull an image (db, redis) are not ours."""
    m = re.search(r"^services:[ \t]*\n((?:[ \t][^\n]*\n|\n)*)", txt + "\n", re.M)
    if not m:
        return set()
    blocks = re.split(r"^(?=  [\"']?[A-Za-z0-9_.-]+[\"']?:\s*$)", m.group(1), flags=re.M)
    return {
        b.split(":", 1)[0].strip().strip("\"'").lower()
        for b in blocks
        if re.search(r"^\s{4,}build:", b, re.M)
    }


def _own_hosts(svc: dict) -> Tuple[Set[str], Set[str]]:
    """Return (names, hosts): short names other containers can use, and full ingress hosts."""
    repo: Path = svc["path"]
    base_names = {svc["name"].lower(), *(a.lower() for a in svc.get("aliases", []))}
    names = set(base_names)
    hosts = {h.lower() for h in svc.get("extra_hosts", [])}
    for p in iter_source_files(repo, (".yaml", ".yml")):
        txt = p.read_text("utf-8", "ignore")
        if "compose" in p.name.lower():
            names |= _compose_built_services(txt)
            hosts.update(h.lower() for h in re.findall(r"Host\(`([a-zA-Z0-9.-]+)`", txt))
        if "kind:" not in txt:
            continue
        for doc in _yaml_docs(txt):
            kind_m = re.search(r"^kind:\s*(\w+)", doc, re.M)
            kind = kind_m.group(1) if kind_m else ""
            if kind == "Service":
                name = _doc_name(doc)
                # A repo may also carry manifests for third-party services such as redis
                if name and any(b in name or name in b for b in base_names):
                    names.add(name)
            elif kind in ("Ingress", "IngressRoute", "HTTPRoute", "VirtualService"):
                hosts.update(h.lower() for h in re.findall(r"(?:\bhost:\s*[\"']?|Host\(`)([a-zA-Z0-9.-]+\.[a-zA-Z0-9-]+)", doc))
    return names, hosts


class _Directory:
    """Maps host names to the single repo that owns them. Names claimed twice are discarded."""

    def __init__(self) -> None:
        self._owners: Dict[str, Set[str]] = collections.defaultdict(set)

    def claim(self, host: str, rel: str) -> None:
        host = host.lower().strip(".")
        if host and host not in LOCAL_IGNORED_HOSTS and not host.endswith(RESERVED_TLDS):
            self._owners[host].add(rel)

    def resolve(self, host: str) -> Optional[str]:
        host = host.lower()
        candidates = [host]
        first, _, rest = host.partition(".")
        # In-cluster DNS: orders.shop.svc.cluster.local, orders.shop.svc, orders.shop
        if rest.endswith((".svc", ".svc.cluster.local")) or (rest and "." not in rest):
            candidates.append(first)
        for name in candidates:
            owners = self._owners.get(name, set())
            if len(owners) == 1:
                return next(iter(owners))
        return None

    def owned_by(self, rel: str) -> List[str]:
        return sorted(h for h, owners in self._owners.items() if owners == {rel})


def _build_directory(cfg: SysmapConfig, services: List[dict], infra_data: dict) -> _Directory:
    directory = _Directory()
    for svc in services:
        if svc["rel"] in cfg.infra_repos:
            continue
        names, hosts = _own_hosts(svc)
        for n in names:
            directory.claim(n, svc["rel"])
            directory.claim(f"{n}-service", svc["rel"])
            directory.claim(f"{n}-svc", svc["rel"])
        for h in hosts:
            directory.claim(h, svc["rel"])

    # Public hosts the infra repos route to a service we already know
    routed: List[Tuple[str, str]] = []
    for rep in infra_data.get("repos", []):
        for route in rep["caddy_routes"]:
            targets = {directory.resolve(re.sub(r"^https?://", "", u).split(":")[0]) for u in route["upstreams"]}
            if len(targets) == 1 and None not in targets:
                routed.extend((h.strip(), next(iter(targets))) for h in route["host"].split(","))
    for rel in cfg.infra_repos:
        repo = cfg.workspace_root / rel
        if not repo.is_dir():
            continue
        for p in iter_source_files(repo, (".yaml", ".yml")):
            txt = p.read_text("utf-8", "ignore")
            for doc in _yaml_docs(txt):
                if not re.search(r"^kind:\s*(?:Ingress|IngressRoute|HTTPRoute)\b", doc, re.M):
                    continue
                spec = doc.split("spec:", 1)[-1]
                targets = {directory.resolve(n) for n in re.findall(r"\bname:\s*[\"']?([a-z0-9-]+)", spec)} - {None}
                hosts = re.findall(r"(?:\bhost:\s*[\"']?|Host\(`|^\s*-\s*[\"']?)([a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+)", spec, re.M)
                if len(targets) == 1:
                    routed.extend((h, next(iter(targets))) for h in hosts)
    for host, rel in routed:
        directory.claim(host, rel)
    return directory


def _segments(path: str) -> Tuple[str, ...]:
    """Split a path; any segment holding a placeholder ({id}, :id, ${x}, <int:id>) becomes `{}`."""
    out = []
    for seg in re.sub(r"\$?\{[^}]*\}", "{}", path.split("?")[0]).strip("/").split("/"):
        if seg:
            out.append("{}" if "{}" in seg or seg.startswith((":", "<", "*")) else seg)
    return tuple(out)


def _is_specific(segs: Iterable[str]) -> bool:
    literal = [s for s in segs if s != "{}"]
    return len(literal) >= 2 and any(s.lower() not in GENERIC_SEGMENTS for s in literal)


class _RouteIndex:
    def __init__(self) -> None:
        self._routes: Dict[str, Dict[Tuple[int, str], Set[Tuple[str, ...]]]] = {}
        self._mounts: Dict[str, List[Tuple[str, ...]]] = {}

    def add(self, rel: str, paths: Iterable[str], mounts: Iterable[str]) -> None:
        table: Dict[Tuple[int, str], Set[Tuple[str, ...]]] = collections.defaultdict(set)
        for path in paths:
            segs = _segments(path)
            if segs:
                table[(len(segs), segs[0])].add(segs)
        self._routes[rel] = table
        self._mounts[rel] = sorted({_segments(m) for m in mounts} - {()})

    def _match(self, rel: str, segs: Tuple[str, ...], fixed: Tuple[str, ...] = (), mounts_left: int = 2) -> Optional[Tuple[str, ...]]:
        """Return the route template of `rel` that serves `segs`, if it agrees on enough literal text.

        A catch-all such as `/{kind}/{id}` accepts every path, so parameters never count as agreement.
        `fixed` holds the literal segments already matched by a mount prefix.
        """
        table = self._routes[rel]
        for first in (segs[0], "{}"):
            for route in sorted(table.get((len(segs), first), ())):
                if all(a == b or b == "{}" for a, b in zip(segs, route)) and _is_specific(fixed + route):
                    return fixed + route
        # Routers are often mounted under a prefix declared in another file, at most two deep
        if mounts_left > 0:
            for m in self._mounts[rel]:
                if len(m) < len(segs) and segs[: len(m)] == m:
                    found = self._match(rel, segs[len(m):], fixed + m, mounts_left - 1)
                    if found:
                        return found
        return None

    def owners(self, segs: Tuple[str, ...]) -> Dict[str, Tuple[str, ...]]:
        """Map each repo that serves `segs` to its route template."""
        found = {rel: self._match(rel, segs) for rel in self._routes}
        return {rel: route for rel, route in found.items() if route}


def is_runtime_source(rel: Path) -> bool:
    """Skip tests, docs, and tool directories: they mention hosts and paths the service never calls."""
    if TEST_FILE_RE.search(rel.name):
        return False
    return not any(d.startswith(".") or d in TEST_DIRS or d in ("docs", "testdata", "mocks", "__mocks__") for d in rel.parts[:-1])


def _blank_docstrings(txt: str) -> str:
    """Drop Python block strings that open a line, keeping line numbers. They describe calls, not make them."""
    return re.sub(
        r"^[ \t]*[rRuU]?(\"\"\"|\'\'\')[\s\S]*?\1",
        lambda m: "\n" * m.group(0).count("\n"),
        txt,
        flags=re.M,
    )


def _tails(paths: Set[Tuple[str, ...]]) -> Set[Tuple[str, ...]]:
    """Add each path without its first one or two segments: callers often leave out a mount prefix."""
    return paths | {p[n:] for p in paths for n in (1, 2) if len(p) - n >= 2}


def _own_frontend_paths(repo: Path) -> Set[Tuple[str, ...]]:
    """Next.js route handlers served by the caller itself (`/api/orders` in the browser is not cross-repo)."""
    own = set()
    for p in iter_source_files(repo, (".ts", ".js", ".tsx")):
        m = re.search(r"(?:^|/)(?:app|pages)(/api/.*?)(?:/route)?\.[tj]sx?$", p.relative_to(repo).as_posix())
        if m:
            segs = [s for s in m.group(1).strip("/").split("/") if not s.startswith("(") and s != "index"]
            own.add(tuple("{}" if s.startswith("[") else s for s in segs))
    return own


def _name_tokens(name: str) -> Set[str]:
    return {t.rstrip("s") for t in re.split(r"[^a-z0-9]+", name.lower()) if len(t) > 2} - NAME_NOISE


def extract_http_links(cfg: SysmapConfig, services: List[dict], http_data: dict, infra_data: dict) -> dict:
    """Return one row per (caller, target) with its basis and up to three evidence locations.

    `weak_links` holds pairs that share a single path: too little to draw, but worth a look.
    `known_hosts` lists the names each repo can be reached by, for searching elsewhere.
    """
    if not cfg.auto_detect_http:
        return {"links": [], "weak_links": [], "known_hosts": {}}
    directory = _build_directory(cfg, services, infra_data)
    by_rel = {s["rel"]: s for s in services}
    can_serve = {s["rel"] for s in services if not s["is_frontend_only"] and s["rel"] not in cfg.infra_repos}

    routes = _RouteIndex()
    own_paths: Dict[str, Set[Tuple[str, ...]]] = {}
    for h in http_data["services"]:
        own_paths[h["rel"]] = {_segments(p) for p in h["paths"]}
        if h["rel"] in can_serve:
            routes.add(h["rel"], h["paths"], h["mounts"])

    host_hits: Dict[Tuple[str, str], Dict[str, str]] = collections.defaultdict(dict)
    path_hits: Dict[Tuple[str, str], Dict[Tuple[str, ...], str]] = collections.defaultdict(dict)
    named_hits: Set[Tuple[str, str]] = set()
    owners_of: Dict[Tuple[str, ...], Dict[str, Tuple[str, ...]]] = {}

    for svc in services:
        rel, repo = svc["rel"], svc["path"]
        if rel in cfg.infra_repos:
            continue
        own = _tails(own_paths.get(rel, set()) | _own_frontend_paths(repo))
        for p in iter_source_files(repo, CODE_EXTS + CONFIG_EXTS):
            if not is_runtime_source(p.relative_to(repo)):
                continue
            txt = p.read_text("utf-8", "ignore")
            is_code = p.suffix in CODE_EXTS
            if p.suffix == ".py":
                txt = _blank_docstrings(txt)
            loc_base = f"{rel}/{p.relative_to(repo).as_posix()}"

            def hit_host(host: str, line: int) -> None:
                if host.lower() in LOCAL_IGNORED_HOSTS:
                    return
                target = directory.resolve(host)
                if target and target != rel and target in can_serve:
                    host_hits[(rel, target)].setdefault(host.lower(), f"{loc_base}:{line}")

            if not is_code:
                for m in K8S_ENV_RE.finditer(txt):
                    hit_host(m.group(1), txt.count("\n", 0, m.end()) + 1)

            opens_route = False
            for n, line in enumerate(txt.splitlines(), 1):
                # `@router.get(` with the path on the next line is still a route definition
                continues_route, opens_route = opens_route, bool(ROUTE_DEF_RE.search(line)) and line.rstrip().endswith("(")
                if len(line) > 2000 or line.lstrip().startswith(COMMENT_PREFIXES):
                    continue
                if "://" in line and not INBOUND_LINE_RE.search(line):
                    for m in URL_HOST_RE.finditer(line):
                        hit_host(m.group(1), n)
                elif not is_code:
                    m = ENV_HOST_RE.search(line)
                    if m and not INBOUND_LINE_RE.search(line):
                        hit_host(m.group(1), n)
                if not is_code or "/" not in line or continues_route or ROUTE_DEF_RE.search(line):
                    continue
                for m in PATH_LITERAL_RE.finditer(line):
                    segs = _segments(m.group("path"))
                    if not _is_specific(segs) or segs in own:
                        continue
                    if segs not in owners_of:
                        owners_of[segs] = routes.owners(segs)
                    owners = owners_of[segs]
                    if len(owners) != 1 or rel in owners:
                        continue
                    target = next(iter(owners))
                    # Keep the target's template, never the caller's literal: it can hold an ID or a token
                    path_hits[(rel, target)].setdefault(owners[target], f"{loc_base}:{n}")
                    if _name_tokens(m.group("base") or "") & _name_tokens(by_rel[target]["name"]):
                        named_hits.add((rel, target))

    rows: List[dict] = []
    weak: List[dict] = []
    for pair in sorted({*host_hits, *path_hits}):
        hosts, paths = host_hits.get(pair, {}), path_hits.get(pair, {})
        is_weak = not hosts and len(paths) < 2 and pair not in named_hits
        (weak if is_weak else rows).append({
            "from": pair[0],
            "to": pair[1],
            "basis": "host" if hosts else "path",
            "hosts": sorted(hosts),
            "path_count": len(paths),
            "sample_paths": ["/" + "/".join(s) for s in sorted(paths)[:3]],
            "evidence": (sorted(hosts.values()) + sorted(paths.values()))[:3],
        })
    return {
        "links": rows,
        "weak_links": weak,
        "known_hosts": {s["rel"]: directory.owned_by(s["rel"]) for s in services},
    }
