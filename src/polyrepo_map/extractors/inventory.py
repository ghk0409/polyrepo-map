"""Service discovery and metadata inventory extractor."""

from __future__ import annotations

import collections
import os
import re
from pathlib import Path
from typing import Dict, List, Set

from polyrepo_map.config import SysmapConfig
from polyrepo_map.scanner import iter_source_files, run_git

DATASTORE_PATTERNS = {
    "MySQL": re.compile(r"(?:\b(?:pymysql|aiomysql|mysqlclient|mysql2|MYSQL_HOST|MYSQL_DB|event_outbox)\b|go-sql-driver/mysql|provider\s*=\s*\"mysql\")"),
    "PostgreSQL": re.compile(r"(?:\b(?:psycopg|asyncpg|pgx|POSTGRES_HOST|POSTGRES_DB)\b|lib/pq|postgresql://|postgres://|provider\s*=\s*\"postgresql\")"),
    "ClickHouse": re.compile(r"\b(clickhouse_connect|CLICKHOUSE_READ|CLICKHOUSE_WRITE|CLICKHOUSE_HTTP_URL|ch_migrations)\b"),
    "SQLite": re.compile(r"(?:\b(?:aiosqlite|better-sqlite3)\b|modernc\.org/sqlite|mattn/go-sqlite3|sqlite3://|provider\s*=\s*\"sqlite\")"),
    "MongoDB": re.compile(r"(?:\b(?:mongoose|pymongo|MONGO_URI|MONGODB_URI)\b|mongodb://|mongodb\+srv://|provider\s*=\s*\"mongodb\")"),
    "Redis": re.compile(r"\b(redis\.asyncio|REDIS_URL|AUTH_REDIS_URL|aioredis|go-redis|ioredis|bullmq|import redis)\b"),
    "Kafka": re.compile(r"(?:\b(?:kafkajs|confluent_kafka|aiokafka|ClientKafka|KafkaTemplate|KAFKA_BROKERS|KAFKA_BOOTSTRAP)\b|spring-kafka|@KafkaListener)"),
    "RabbitMQ": re.compile(r"(?:\b(?:amqplib|aio_pika|ClientRMQ|RABBITMQ_URL)\b|amqp://|@RabbitListener)"),
    "NATS": re.compile(r"(?:\b(?:nats-py|NATS_URL|NATS_SERVERS)\b|nats\.connect)"),
    "Oracle": re.compile(r"\b(oracledb|cx_Oracle|ORACLE_DSN|ORACLE_HOST|tnsnames)\b"),
    "MQTT": re.compile(r"\b(paho\.mqtt|aiomqtt|MQTT_BROKER|MQTT_HOST)\b"),
    "InfluxDB": re.compile(r"\b(influxdb_client|INFLUXDB_URL|INFLUX_HOST)\b"),
}

LANG_EXTS = (".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs", ".java", ".kt", ".sql", ".prisma", ".yaml", ".yml", ".proto")


def discover_services(cfg: SysmapConfig) -> List[dict]:
    root = cfg.workspace_root
    excludes = set(cfg.exclude_dirs)
    configured = cfg.services
    found_paths: Set[str] = set(configured.keys())

    for cur, dirs, _ in os.walk(root):
        rel = Path(cur).relative_to(root)
        rel_str = str(rel) if rel != Path(".") else ""
        if rel_str and (rel_str in excludes or any(rel_str.startswith(ex + "/") for ex in excludes)):
            dirs.clear()
            continue
        if len(rel.parts) > cfg.max_depth:
            dirs.clear()
            continue
        if ".git" in dirs and rel_str:
            found_paths.add(rel_str)
            dirs.clear()
            continue

    services: List[dict] = []
    for rel in sorted(found_paths):
        if rel in excludes:
            continue
        repo_path = root / rel
        if not repo_path.is_dir():
            continue
        meta = configured.get(rel, {})
        services.append({
            "rel": rel,
            "name": repo_path.name,
            "path": repo_path,
            "group": meta.get("group", "other"),
            "role": meta.get("role", "(auto-discovered — add role in sysmap.json)"),
            "status": meta.get("status", "active"),
            "kind": meta.get("kind", "auto"),
            "aliases": list(meta.get("aliases", [])),
            "entry_docs": list(meta.get("entry_docs", [])),
            "is_git": (repo_path / ".git").exists(),
        })
    return services


def _detect_frontend_only(repo: Path, svc: dict, ext_counts: Dict[str, int]) -> bool:
    if svc.get("kind") == "frontend" or svc.get("group") == "frontend":
        return True
    if svc["rel"].startswith("frontend/"):
        return True
    has_backend_code = any(ext_counts.get(e, 0) > 0 for e in (".py", ".go", ".rs", ".java", ".kt"))
    has_fe_code = (ext_counts.get(".tsx", 0) + ext_counts.get(".jsx", 0)) > 0
    return has_fe_code and not has_backend_code and (repo / "package.json").exists()


def inspect_services(cfg: SysmapConfig) -> List[dict]:
    raw_services = discover_services(cfg)
    domain_regex = None
    if cfg.internal_domains:
        escaped = "|".join(re.escape(d) for d in cfg.internal_domains if "." in d)
        if escaped:
            domain_regex = re.compile(rf"([a-zA-Z0-9._-]*(?:{escaped}))")

    enriched: List[dict] = []
    for svc in raw_services:
        repo: Path = svc["path"]
        branch = run_git(repo, ["rev-parse", "--abbrev-ref", "HEAD"]) if svc["is_git"] else "-"
        sha = run_git(repo, ["rev-parse", "--short", "HEAD"]) if svc["is_git"] else "-"

        if svc["is_git"]:
            tracked = run_git(repo, ["ls-files"]).splitlines()
        else:
            tracked = [
                str(p.relative_to(repo))
                for p in iter_source_files(repo, LANG_EXTS + (".md",))
            ]

        ext_counts: Dict[str, int] = collections.Counter()
        for f in tracked:
            ext = Path(f).suffix.lower()
            if ext in LANG_EXTS:
                ext_counts[ext] += 1
        top_langs = ", ".join(f"{k}:{v}" for k, v in ext_counts.most_common(3)) or "-"
        is_fe_only = _detect_frontend_only(repo, svc, ext_counts)

        # Hosts & ports from K8s / Compose / Caddy
        hosts: Set[str] = set()
        ports: Set[str] = set()
        for sub in ("k3s-manifests", "k8s", "deploy", "host", "manifests", "docker-compose.yaml", "docker-compose.yml"):
            p = repo / sub
            if not p.exists():
                continue
            files = [p] if p.is_file() else [
                f for f in p.rglob("*")
                if f.is_file() and (f.suffix in (".yaml", ".yml") or f.name == "Caddyfile")
            ]
            for f in files:
                txt = f.read_text("utf-8", "ignore")
                if domain_regex:
                    for m in re.findall(r"(?:host:\s*|Host\(`)([a-zA-Z0-9.*-]+)", txt):
                        if domain_regex.search(m):
                            hosts.add(m.strip("`"))
                for m in re.findall(r"(?:containerPort|targetPort):\s*(\d+)", txt):
                    ports.add(m)

        # Datastores (skip frontend-only repos to avoid comment false positives)
        datastores: Set[str] = set()
        if not is_fe_only:
            for p in iter_source_files(
                repo,
                (".py", ".go", ".rs", ".ts", ".js", ".java", ".kt", ".prisma", ".yaml", ".yml", ".toml", ".txt", ".mod", ".gradle", ".xml"),
                include_tests=False,
            ):
                if p.name in ("package-lock.json", "pnpm-lock.yaml", "uv.lock", "Cargo.lock", "go.sum"):
                    continue
                txt = p.read_text("utf-8", "ignore")
                for ds_name, pat in DATASTORE_PATTERNS.items():
                    if ds_name not in datastores and pat.search(txt):
                        datastores.add(ds_name)

        # Entry docs
        docs = [d for d in svc["entry_docs"] if (repo / d).exists()]
        if not docs:
            for cand in ("CLAUDE.md", "AGENTS.md", "README.md"):
                if (repo / cand).exists():
                    docs.append(cand)

        enriched.append({
            **svc,
            "branch": branch or "-",
            "sha": sha or "-",
            "file_count": len(tracked),
            "top_langs": top_langs,
            "is_frontend_only": is_fe_only,
            "hosts": sorted(hosts),
            "ports": sorted(ports),
            "datastores": sorted(datastores),
            "existing_docs": docs,
        })

    return enriched
