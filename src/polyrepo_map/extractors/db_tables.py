"""Shared DB table access matrix and per-service migration ownership extractor."""

from __future__ import annotations

import ast
import collections
import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Set

from polyrepo_map.config import SysmapConfig
from polyrepo_map.scanner import iter_source_files

SQL_KEYWORDS = {
    "select", "from", "where", "join", "inner", "left", "right", "outer", "full",
    "cross", "on", "as", "and", "or", "not", "in", "is", "null", "true", "false",
    "into", "values", "set", "update", "delete", "insert", "replace", "create",
    "alter", "drop", "table", "if", "exists", "index", "view", "temporary", "temp",
    "union", "all", "distinct", "group", "order", "by", "having", "limit", "offset",
    "case", "when", "then", "else", "end", "with", "recursive", "over", "partition",
    "dual", "information_schema", "system", "mysql", "performance_schema", "sys",
    "pg_catalog", "pg_class", "pg_tables", "pg_roles", "pg_stat_activity", "sqlite_master",
    "current_timestamp", "now", "utc_timestamp", "coalesce", "count", "sum", "avg",
    "min", "max", "date", "time", "datetime", "timestamp", "interval", "day", "hour",
    "minute", "second", "year", "month", "week", "cast", "convert", "concat",
    "final", "settings", "format", "prewhere", "array", "tuple", "map", "nullable",
    "each", "row", "rows", "only", "first", "next", "using", "natural", "lateral",
    "unnest", "generate_series", "numbers", "one", "zeros", "base", "sub", "src",
    "dst", "cte", "tmp", "latest", "ranked", "filtered", "agg", "summary",
    "target", "source", "result", "results", "data", "items", "joined", "combined",
    "merged", "dedup", "deduped", "windowed", "hourly", "daily", "raw", "clean",
    "valid", "active", "recent", "prev", "curr", "cur", "old", "new", "matched",
    "unmatched", "candidates", "selected", "grouped", "ordered", "counts", "totals",
    "stats", "metrics", "events", "records", "entries", "table_name", "db_name",
    "schema_name", "col_name", "column_name", "cascade", "restrict", "action",
    "actual", "completed", "scoped", "none", "user", "enabled", "environment",
    "username", "for", "share", "lock", "skip", "locked", "nowait", "returning",
}

COMMON_SINGLE_WORDS = {
    "import", "typing", "pathlib", "datetime", "collections", "dataclasses",
    "fastapi", "pydantic", "sqlalchemy", "starlette", "httpx", "asyncio",
    "logging", "unittest", "pytest", "numpy", "pandas", "scipy", "torch",
    "sklearn", "uvicorn", "functools", "itertools", "contextlib", "enum",
    "time", "math", "json", "copy", "uuid", "hashlib", "base64", "shutil",
    "tempfile", "subprocess", "threading", "queue", "socket", "urllib",
    "http", "email", "html", "xml", "csv", "yaml", "toml", "dotenv",
    "redis", "pymysql", "aiomysql", "clickhouse_connect", "openpyxl",
    "react", "next", "lucide", "tailwind", "zod", "axios", "file", "line",
    "string", "bytes", "list", "dict", "tuple", "object", "class", "func",
    "method", "module", "package", "server", "client", "config", "env",
    "path", "host", "port", "header", "body", "query", "param", "params",
    "field", "fields", "value", "item", "node", "edge", "code", "name",
    "type", "state", "mode", "level", "size", "index", "start", "stop",
    "begin", "current", "total", "cache", "store", "pool", "conn", "cursor",
    "session", "token", "secret", "service", "repository", "controller",
    "handler", "router", "worker", "scheduler", "pipeline", "model", "schema",
    "entity", "domain", "adapter", "infrastructure", "application", "core",
    "utils", "common", "shared", "public", "private", "internal", "external",
    "local", "remote", "prod", "dev", "stage", "staging", "admin", "auth",
    "login", "logout", "page", "view", "form", "input", "output", "column",
    "record", "version", "build", "release", "deploy", "docker", "kube",
    "cluster", "master", "slave", "primary", "replica", "backup", "archive",
    "history", "audit", "report", "chart", "graph", "image", "video", "audio",
    "stream", "frame", "camera", "device", "sensor", "values", "range",
    "period", "window", "bucket", "batch", "chunk", "topic", "channel",
    "broker", "message", "payload", "footer", "title", "label", "detail",
    "reason", "note", "notes", "memo", "description", "overview", "dashboard",
    "monitor", "monitoring", "health", "check", "probe", "ping", "alert",
    "alerts", "alarm", "notify", "notification", "mail", "phone", "address",
    "location", "region", "area", "zone", "site", "unit", "group", "member",
    "role", "permission", "policy", "rule", "rules", "plan", "order", "price",
    "cost", "amount", "rate", "ratio", "score", "grade", "rank", "weight",
    "height", "width", "length", "depth", "speed", "temp", "humidity",
    "example", "test", "tests", "dummy", "mock", "sample", "status", "error",
    "errors", "warning", "info", "debug", "request", "response", "text",
    "varchar", "bigint", "decimal", "numeric", "boolean", "bool", "float",
    "int", "default", "comment", "engine", "charset", "collate", "duplicate",
    "ignore", "primary", "foreign", "references", "constraint", "this", "that",
    "here", "there", "below", "above", "after", "before", "between", "within",
}

WRITE_SQL_RE = re.compile(
    r"(?:(?<!ON\s)(?<!KEY\s)\bUPDATE\b|\bINSERT\s+(?:OR\s+\w+\s+)?(?:IGNORE\s+)?INTO|\bREPLACE\s+INTO|\bDELETE\s+FROM|\bTRUNCATE\s+(?:TABLE\s+)?)\s+[\"`]?([a-zA-Z_][a-zA-Z0-9_]*(?:\.[a-zA-Z_][a-zA-Z0-9_]*)?)[\"`]?",
    re.I,
)
READ_SQL_RE = re.compile(
    r"\b(?:FROM|JOIN)\s+[\"`]?([a-zA-Z_][a-zA-Z0-9_]*(?:\.[a-zA-Z_][a-zA-Z0-9_]*)?)[\"`]?",
    re.I,
)
DDL_SQL_RE = re.compile(
    r"\b(?:CREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?|ALTER\s+TABLE)\s+[\"`]?([a-zA-Z_][a-zA-Z0-9_]*(?:\.[a-zA-Z_][a-zA-Z0-9_]*)?)[\"`]?",
    re.I,
)
CTE_RE = re.compile(r"\b(?:WITH|,)\s+([a-zA-Z_][a-zA-Z0-9_]*)\s+AS\s*\(", re.I)


def _normalize_table(raw: str, known_schemas: Set[str], preserve_prefixes: Set[str]) -> Optional[str]:
    t = raw.strip('`"').lower()
    if "." in t:
        db, tbl = t.split(".", 1)
        if db in ("information_schema", "system", "mysql", "performance_schema", "sys", "pg_catalog"):
            return None
        if db in known_schemas or db in ("public", "default"):
            t = f"{db}.{tbl}" if db in preserve_prefixes else tbl
        else:
            return None
    base = t.split(".")[-1]
    if len(base) < 4 or base in SQL_KEYWORDS:
        return None
    if not re.match(r"^[a-z][a-z0-9_]*$", base):
        return None
    if "_" not in base and base in COMMON_SINGLE_WORDS:
        return None
    return t


def _extract_sql_from_python(txt: str) -> List[str]:
    chunks: List[str] = []
    try:
        tree = ast.parse(txt)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                s = node.value
                if len(s) >= 12 and re.search(r"\b(SELECT|INSERT|UPDATE|DELETE|CREATE\s+TABLE|ALTER\s+TABLE)\b", s, re.I):
                    chunks.append(s)
            elif isinstance(node, ast.JoinedStr):
                parts = [
                    v.value if isinstance(v, ast.Constant) and isinstance(v.value, str) else " __EXPR__ "
                    for v in node.values
                ]
                s = "".join(parts)
                if len(s) >= 12 and re.search(r"\b(SELECT|INSERT|UPDATE|DELETE|CREATE\s+TABLE|ALTER\s+TABLE)\b", s, re.I):
                    chunks.append(s)
    except SyntaxError:
        pass
    return chunks


def extract_db_tables(cfg: SysmapConfig, services: List[dict]) -> dict:
    known_schemas = {s.lower() for s in cfg.db_schemas} | {"public", "default"}
    preserve_prefixes = {s.lower() for s in cfg.preserve_schema_prefixes}

    tables: Dict[str, Dict[str, Set[str]]] = collections.defaultdict(
        lambda: {"ddl": set(), "write": set(), "read": set()}
    )
    migration_owners: List[dict] = []

    for svc in services:
        if svc["is_frontend_only"] or svc["rel"] in cfg.infra_repos:
            continue
        repo: Path = svc["path"]
        rel = svc["rel"]

        # Detect migration directories up to depth 3 (SQL / Alembic / Drizzle / Prisma)
        mig_dirs = []
        seen_mig: Set[str] = set()
        for cur, dirs, files in os.walk(repo):
            rel_d = Path(cur).relative_to(repo)
            dirs[:] = [d for d in dirs if d not in (".git", "node_modules", ".venv", "venv", "target", ".next", "dist", "build", "__pycache__", "tests", "fixtures")]
            if len(rel_d.parts) > 4:
                dirs.clear()
                continue
            dname = rel_d.name.lower()
            if dname in ("migrations", "ch_migrations", "versions", "sql", "migration", "migrate") and str(rel_d) not in seen_mig:
                if dname == "versions" and "alembic" not in str(rel_d).lower() and "migration" not in str(rel_d).lower():
                    continue
                cnt = sum(1 for fn in files if fn.endswith((".sql", ".py", ".ts", ".js")) and not fn.startswith("__"))
                if dname == "migrations" and "prisma" in str(rel_d).lower():
                    cnt = max(cnt, len(dirs))
                if cnt > 0:
                    seen_mig.add(str(rel_d))
                    mig_dirs.append(f"`{rel_d}`({cnt})")
        if mig_dirs or svc["datastores"]:
            migration_owners.append({
                "repo": rel,
                "datastores": svc["datastores"],
                "migrations": mig_dirs,
            })

        for p in iter_source_files(repo, (".sql", ".py", ".go", ".rs", ".ts", ".java", ".kt", ".prisma"), include_tests=False):
            txt = p.read_text("utf-8", "ignore")
            chunks: List[str] = []
            if p.suffix == ".sql":
                chunks = [txt]
            elif p.suffix == ".prisma":
                for bm in re.finditer(r"\bmodel\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{([^}]*)\}", txt, re.S):
                    model_name = bm.group(1)
                    body = bm.group(2)
                    map_m = re.search(r'@@map\(\s*"([^"]+)"\s*\)', body)
                    raw_tbl = map_m.group(1) if map_m else re.sub(r"(?<!^)(?=[A-Z])", "_", model_name).lower()
                    norm = _normalize_table(raw_tbl, known_schemas, preserve_prefixes)
                    if norm:
                        tables[norm]["ddl"].add(rel)
            elif p.suffix == ".py":
                chunks = _extract_sql_from_python(txt)
                for m in re.finditer(r'op\.(?:create_table|add_column|alter_column|drop_table)\(\s*["\']([a-zA-Z_][a-zA-Z0-9_]*)["\']', txt):
                    norm = _normalize_table(m.group(1), known_schemas, preserve_prefixes)
                    if norm:
                        tables[norm]["ddl"].add(rel)
                for m in re.finditer(r'__tablename__\s*=\s*["\']([a-zA-Z_][a-zA-Z0-9_]*)["\']', txt):
                    norm = _normalize_table(m.group(1), known_schemas, preserve_prefixes)
                    if norm:
                        tables[norm]["ddl"].add(rel)
            elif p.suffix == ".ts":
                for m in re.finditer(r"@Entity\(\s*(?:['\"]([a-zA-Z_][a-zA-Z0-9_]*)['\"]|\{[^}]*name\s*:\s*['\"]([a-zA-Z_][a-zA-Z0-9_]*)['\"])", txt):
                    raw_tbl = m.group(1) or m.group(2)
                    norm = _normalize_table(raw_tbl, known_schemas, preserve_prefixes)
                    if norm:
                        tables[norm]["ddl"].add(rel)
                chunks = [
                    m.group(1)
                    for m in re.finditer(r"`([^`]{12,})`", txt)
                    if re.search(r"\b(SELECT|INSERT|UPDATE|DELETE|CREATE\s+TABLE)\b", m.group(1), re.I)
                ]
            elif p.suffix in (".java", ".kt"):
                for m in re.finditer(r'@Table\([^)]*name\s*=\s*"([a-zA-Z_][a-zA-Z0-9_]*)"', txt):
                    norm = _normalize_table(m.group(1), known_schemas, preserve_prefixes)
                    if norm:
                        tables[norm]["ddl"].add(rel)
            elif p.suffix == ".go":
                chunks = [
                    m.group(1)
                    for m in re.finditer(r"`([^`]{12,})`", txt)
                    if re.search(r"\b(SELECT|INSERT|UPDATE|DELETE|CREATE\s+TABLE)\b", m.group(1), re.I)
                ]
            elif p.suffix == ".rs":
                chunks = [
                    m.group(1)
                    for m in re.finditer(r'"([^"]{12,})"', txt)
                    if re.search(r"\b(SELECT|INSERT|UPDATE|DELETE|CREATE\s+TABLE)\b", m.group(1), re.I)
                ]

            for chunk in chunks:
                cleaned = re.sub(r"\bON\s+DUPLICATE\s+KEY\s+UPDATE\b.*", "", chunk, flags=re.I | re.S)
                cleaned = re.sub(
                    r"\bON\s+(?:UPDATE|DELETE)\s+(?:CASCADE|SET\s+NULL|RESTRICT|NO\s+ACTION|CURRENT_TIMESTAMP(?:\(\d*\))?)",
                    "",
                    cleaned,
                    flags=re.I,
                )
                ctes = {m.group(1).lower() for m in CTE_RE.finditer(cleaned)}
                for rx, kind in ((DDL_SQL_RE, "ddl"), (WRITE_SQL_RE, "write"), (READ_SQL_RE, "read")):
                    for m in rx.finditer(cleaned):
                        raw = m.group(1)
                        if "__expr__" in raw.lower():
                            continue
                        norm = _normalize_table(raw, known_schemas, preserve_prefixes)
                        if not norm or norm.split(".")[-1] in ctes:
                            continue
                        tables[norm][kind].add(rel)

    shared = {}
    for tbl, ops in tables.items():
        all_repos = ops["ddl"] | ops["write"] | ops["read"]
        if len(all_repos) >= 2:
            shared[tbl] = {
                "ddl": sorted(ops["ddl"]),
                "write": sorted(ops["write"]),
                "read": sorted(ops["read"]),
                "repo_count": len(all_repos),
            }

    return {
        "shared_tables": shared,
        "migration_owners": migration_owners,
    }
