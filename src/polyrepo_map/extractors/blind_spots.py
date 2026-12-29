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
    unresolved = []
    for svc in services:
        if svc["rel"] in cfg.infra_repos:
            continue
        keys = _unresolved_keys(svc["path"])
        if keys:
            unresolved.append({"repo": svc["rel"], "keys": [{"key": k, "at": loc} for k, loc in keys]})
    return {
        "unresolved": unresolved,
        "weak_links": http_data.get("weak_links", []),
        "stale": [{"repo": s["rel"], "branch": s["branch"], **s["gap"]} for s in services if s["gap"]["behind"]],
        "no_address": sorted(r for r in served if not any("." in h for h in http_data["known_hosts"].get(r, []))),
    }
