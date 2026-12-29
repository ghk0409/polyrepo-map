"""What the scan could not see, so an agent re-checks those places instead of every repo."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Set, Tuple

from polyrepo_map.config import SysmapConfig
from polyrepo_map.extractors.http_links import CODE_EXTS, COMMENT_PREFIXES, CONFIG_EXTS, URL_HOST_RE, is_runtime_source
from polyrepo_map.scanner import LOCAL_IGNORED_HOSTS, iter_source_files

ADDRESS_KEY_RE = re.compile(r"\b[A-Z][A-Z0-9_]*_(?:URL|URI|ENDPOINT|HOST|HOSTNAME|ADDR|ADDRESS)\b")
# A constant that merely looks like a key is not configuration; the line has to read or declare it
ENV_READ_RE = re.compile(r"\.env\b|environ|getenv|\benv::var|\benv(?:\.\w+)?\(|\bconfig\([\"']|@Value", re.I)
SETTINGS_FIELD_RE = re.compile(r"^\s+[A-Z][A-Z0-9_]*\s*:\s*[A-Za-z]")  # pydantic: `API_URL: str = ""`
# `ORDERS_ENDPOINT=/v1/orders` or `=orders/{id}` is a path under some other base address
PATH_VALUE_RE = re.compile(r"_(?:URL|URI|ENDPOINT)[\"']?\s*(?::\s*\w+\s*)?[:=]\s*[\"']?(?:/[A-Za-z{]|[A-Za-z0-9_{}-]+/[^/])")
CONFIG_VALUE_RE = re.compile(r"^\s*(?:-\s*)?[\"']?[A-Z][A-Z0-9_]*[\"']?\s*[:=]\s*[\"']?([a-z0-9](?:[a-z0-9.-]*[a-z0-9])?)(?::\d+)?[\"']?\s*(?:#.*)?$")
K8S_VALUE_RE = re.compile(r"^\s*value:\s*[\"']?(?:[a-z]+://)?([a-zA-Z0-9](?:[a-zA-Z0-9.-]*[a-zA-Z0-9])?)")

# Addresses that are never another service's HTTP API, or are the service's own
NOT_A_SERVICE = {
    "DB", "DATABASE", "MYSQL", "MARIADB", "POSTGRES", "POSTGRESQL", "PG", "MONGO", "MONGODB", "REDIS", "CLICKHOUSE",
    "INFLUX", "INFLUXDB", "ORACLE", "MSSQL", "SQLITE", "ELASTICSEARCH", "MEMCACHED", "KAFKA", "RABBITMQ", "AMQP",
    "NATS", "MQTT", "ZOOKEEPER", "CASSANDRA", "SCYLLA", "QDRANT", "STORAGE", "SMTP", "IMAP", "MAIL", "S3", "MINIO", "SENTRY", "OTEL", "OTLP", "METRICS",
    "PROMETHEUS", "LOKI", "WEBHOOK", "HOOK", "PROXY", "SOCKS5", "LOCAL", "E2E", "TEST", "SITE", "CALLBACK", "REDIRECT", "NEXTAUTH", "BIND", "LISTEN",
}
OWN_HOST_KEYS = {"APP_HOST", "SERVER_HOST", "HTTP_HOST", "WEB_HOST", "APP_URL", "MASTER_ADDR"}


# `"http://" + host` or `f"http://{host}"`: the target is only known at runtime
ASSEMBLED_RE = re.compile(r"\b(?:https?|grpc)://(?=[\"'`]|\$?\{|%s)")
# `url.startsWith("http://")` checks an address, and an import names a package
NOT_ASSEMBLED_RE = re.compile(r"(?:starts_?with|includes|has_?prefix|indexOf|matches|replace|strip|trim)\w*\(", re.I)
IMPORT_RE = re.compile(r"^\s*(?:import|from|export)\b|\brequire\(")


def _assembled_calls(svc: dict, names: Dict[str, str]) -> List[dict]:
    """Repos this one names as a plain string while it also builds an address at runtime: maybe a call the scan missed.

    `names` maps each short host name to the repo that owns it.
    """
    if not names:
        return []
    name_re = re.compile(r"[\"'`](" + "|".join(map(re.escape, sorted(names, key=len, reverse=True))) + r")[\"'`]")
    built_at, named = "", {}
    for p in iter_source_files(svc["path"], CODE_EXTS):
        rel = p.relative_to(svc["path"])
        if not is_runtime_source(rel):
            continue
        for n, line in enumerate(p.read_text("utf-8", "ignore").splitlines(), 1):
            if len(line) > 2000 or line.lstrip().startswith(COMMENT_PREFIXES):
                continue
            if not built_at and ASSEMBLED_RE.search(line) and not NOT_ASSEMBLED_RE.search(line):
                built_at = f"{rel.as_posix()}:{n}"
            if not IMPORT_RE.search(line):
                for name in name_re.findall(line):
                    named.setdefault(names[name], f"{rel.as_posix()}:{n}")
    return [{"from": svc["rel"], "to": to, "at": at, "built_at": built_at} for to, at in sorted(named.items())] if built_at else []


def _is_remote(host: str) -> bool:
    host = host.lower()
    return host not in LOCAL_IGNORED_HOSTS and host not in ("true", "false", "null", "none")


def _unresolved_keys(repo: Path) -> List[Tuple[str, str]]:
    """Address settings whose value never appears in the repo: [(KEY, "file:line")]."""
    seen: Dict[str, str] = {}
    resolved: Set[str] = set()
    for p in iter_source_files(repo, CODE_EXTS + CONFIG_EXTS):
        rel = p.relative_to(repo)
        if not is_runtime_source(rel):
            continue
        is_code = p.suffix in CODE_EXTS
        lines = p.read_text("utf-8", "ignore").splitlines()
        for n, line in enumerate(lines, 1):
            if len(line) > 2000 or line.lstrip().startswith(COMMENT_PREFIXES):
                continue
            keys = set(ADDRESS_KEY_RE.findall(line))
            if not keys:
                continue
            hosts = URL_HOST_RE.findall(line)
            if not is_code:
                m = CONFIG_VALUE_RE.match(line)
                if not m and "name:" in line and n < len(lines):
                    m = K8S_VALUE_RE.match(lines[n])
                if m:
                    hosts.append(m.group(1))
            if any(_is_remote(h) for h in hosts) or PATH_VALUE_RE.search(line):
                resolved |= keys
            elif not is_code or ENV_READ_RE.search(line) or SETTINGS_FIELD_RE.match(line):
                for k in keys:
                    seen.setdefault(k, f"{rel.as_posix()}:{n}")
    return sorted(
        (k, loc) for k, loc in seen.items()
        if k not in resolved and k not in OWN_HOST_KEYS and not set(k.split("_")) & NOT_A_SERVICE
    )


def extract_blind_spots(cfg: SysmapConfig, services: List[dict], http_data: dict) -> dict:
    served = {h["rel"] for h in http_data["services"] if h["route_count"] > 0}
    linked = {(ln["from"], ln["to"]) for ln in (*http_data["links"], *http_data.get("weak_links", []))}
    frontends = {s["rel"] for s in services if s["is_frontend_only"]}
    names = {h: rel for rel, hosts in http_data["known_hosts"].items() if rel not in frontends for h in hosts if "." not in h}
    unresolved, assembled = [], []
    for svc in services:
        if svc["rel"] in cfg.infra_repos:
            continue
        others = {h: rel for h, rel in names.items() if rel != svc["rel"] and (svc["rel"], rel) not in linked}
        assembled += _assembled_calls(svc, others)
        keys = _unresolved_keys(svc["path"])
        if keys:
            unresolved.append({"repo": svc["rel"], "keys": [{"key": k, "at": loc} for k, loc in keys]})
    return {
        "unresolved": unresolved,
        "weak_links": http_data.get("weak_links", []),
        "assembled": assembled,
        "stale": [{"repo": s["rel"], "branch": s["branch"], **s["gap"]} for s in services if s["gap"]["behind"]],
        "no_address": sorted(r for r in served if not any("." in h for h in http_data["known_hosts"].get(r, []))),
    }
