"""Shared DB table access matrix and per-service migration ownership extractor."""

from __future__ import annotations

import ast
import collections
import re
from pathlib import Path
from typing import Dict, List, Optional, Set

from polyrepo_map.config import SysmapConfig
from polyrepo_map.scanner import SKIP_DIRS, TEST_DIRS, iter_source_files, list_repo_files

# Words that can only be SQL syntax when they appear unquoted in a table position
RESERVED_WORDS = {
    "select", "from", "where", "join", "inner", "left", "right", "outer", "full",
    "cross", "on", "as", "and", "or", "not", "in", "is", "null", "true", "false",
    "into", "values", "set", "update", "delete", "insert", "create", "alter",
    "drop", "table", "if", "exists", "union", "all", "distinct", "group", "order",
    "by", "having", "limit", "offset", "case", "when", "then", "else", "end",
    "with", "lateral", "using", "only", "for", "returning",
}

# Names that are often aliases, CTEs, or plain English. They are also common real table names,
# so they are kept only when a schema declares them or the SQL is unmistakably a write.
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

# Optionally schema-qualified and quoted: orders, sales.orders, `sales`.`orders`, "order"
TABLE_NAME = r"((?:[\"`]?[a-zA-Z_]\w*[\"`]?\.)?[\"`]?[a-zA-Z_]\w*[\"`]?)"

WRITE_SQL_RE = re.compile(
    r"(?:(?<!ON\s)(?<!KEY\s)\bUPDATE\b|\bINSERT\s+(?:OR\s+\w+\s+)?(?:IGNORE\s+)?INTO|\bREPLACE\s+INTO|\bDELETE\s+FROM|\bTRUNCATE\s+(?:TABLE\s+)?)\s+" + TABLE_NAME,
    re.I,
)
READ_SQL_RE = re.compile(
    r"\b(?:FROM|JOIN)\s+" + TABLE_NAME,
    re.I,
)
DECLARED_SQL_RE = re.compile(
    r"\bCREATE\s+(?:TEMP(?:ORARY)?\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?"
    + TABLE_NAME + r"\s*(?:\(|ON\s+CLUSTER\b|AS\b|LIKE\b)",
    re.I,
)
STRONG_WRITE_RE = re.compile(
    r"(?:\bINSERT\s+(?:IGNORE\s+)?INTO\s+" + TABLE_NAME + r"\s*(?:\(|VALUES\b|SELECT\b)"
    r"|\bUPDATE\s+" + TABLE_NAME + r"\s+SET\b)",
    re.I,
)
DDL_SQL_RE = re.compile(
    r"\b(?:CREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?|ALTER\s+TABLE)\s+" + TABLE_NAME,
    re.I,
)
SQL_HINT_RE = re.compile(r"\b(SELECT|INSERT|UPDATE|DELETE|CREATE\s+TABLE|ALTER\s+TABLE)\b", re.I)
# A schema or database name filled in at runtime: f"{db}.orders", `${schema}`.orders
DYNAMIC_SCHEMA_RE = re.compile(r"[\"`]?(?:__EXPR__|\$\{[^}]*\})[\"`]?\.(?=[\"`]?[a-zA-Z_])")
CTE_RE = re.compile(r"\b(?:WITH|,)\s+([a-zA-Z_][a-zA-Z0-9_]*)\s+AS\s*\(", re.I)


def _normalize_table(raw: str, known_schemas: Set[str], preserve_prefixes: Set[str]) -> Optional[str]:
    """Return a canonical table name, or None when `raw` cannot be a table in this workspace."""
    quoted = raw.split(".")[-1][:1] in ("\"", "`")
    t = raw.replace('"', "").replace("`", "").strip().lower()
    if "." in t:
        db, tbl = t.split(".", 1)
        if db in ("information_schema", "system", "mysql", "performance_schema", "sys", "pg_catalog"):
            return None
        if db not in known_schemas:
            return None
        t = f"{db}.{tbl}" if db in preserve_prefixes else tbl
    base = t.split(".")[-1]
    if not re.match(r"^[a-z][a-z0-9_]*$", base):
        return None
    if base in RESERVED_WORDS and not quoted:
        return None
    return t


def _is_ambiguous(table: str) -> bool:
    base = table.split(".")[-1]
    return len(base) < 4 or base in RESERVED_WORDS or base in SQL_KEYWORDS or ("_" not in base and base in COMMON_SINGLE_WORDS)


def _extract_sql_from_python(txt: str) -> List[str]:
    if not SQL_HINT_RE.search(txt):
        return []
    try:
        tree = ast.parse(txt)
    except (SyntaxError, ValueError):
        return []
    chunks: List[str] = []
    fragments: Set[int] = set()  # pieces of f-strings; judged as part of the whole string only
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            fragments.update(id(v) for v in node.values)
            s = "".join(
                v.value if isinstance(v, ast.Constant) and isinstance(v.value, str) else "__EXPR__"
                for v in node.values
            )
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in fragments:
            s = node.value
        else:
            continue
        if len(s) >= 12 and SQL_HINT_RE.search(s):
            chunks.append(s)
    return chunks


# A table name that stands alone in quotes or as a setting's value reaches the SQL through a variable
NAMED_IN_CODE_RE = re.compile(r"[\"'`]([a-z][a-z0-9]*(?:_[a-z0-9]+)+)[\"'`]")
NAMED_IN_CONFIG_RE = re.compile(r"[:=][ \t]*[\"']?([a-z][a-z0-9]*(?:_[a-z0-9]+)+)[\"']?[ \t]*$", re.M)


def _tables_by_name(services: List[dict], infra_repos: List[str], tables: dict) -> Dict[str, Dict[str, List[str]]]:
    """Files that name a known table without SQL around it, where the SQL scan found nothing: table -> repo -> files."""
    by_short: Dict[str, List[str]] = collections.defaultdict(list)
    for t in tables:
        by_short[t.split(".")[-1]].append(t)
    found: Dict[str, Dict[str, List[str]]] = collections.defaultdict(lambda: collections.defaultdict(list))
    for svc in services:
        if svc["is_frontend_only"] or svc["rel"] in infra_repos:
            continue
        for p in iter_source_files(svc["path"], (".py", ".go", ".rs", ".ts", ".java", ".kt", ".yaml", ".yml", ".toml", ".properties", ".example")):
            rx = NAMED_IN_CODE_RE if p.suffix in (".py", ".go", ".rs", ".ts", ".java", ".kt") else NAMED_IN_CONFIG_RE
            file = p.relative_to(svc["path"]).as_posix()
            for name in {m.group(1) for m in rx.finditer(p.read_text("utf-8", "ignore"))} & by_short.keys():
                for t in by_short[name]:
                    if not any(file in tables[t][k].get(svc["rel"], ()) for k in tables[t]):
                        found[t][svc["rel"]].append(file)
    return found


def extract_db_tables(cfg: SysmapConfig, services: List[dict]) -> dict:
    known_schemas = {s.lower() for s in cfg.db_schemas} | {"public", "default"}
    preserve_prefixes = {s.lower() for s in cfg.preserve_schema_prefixes}

    # table -> access kind -> repo -> files, in scan order
    tables: Dict[str, Dict[str, Dict[str, Dict[str, None]]]] = collections.defaultdict(
        lambda: {kind: collections.defaultdict(dict) for kind in ("ddl", "write", "read")}
    )
    migration_owners: List[dict] = []
    declared: Set[str] = set()
    pending: List[tuple[str, str, str, str]] = []
    sql_chunks: List[tuple[str, str, str]] = []

    def add(raw: str, kind: str, rel: str, file: str, *, certain: bool = False) -> None:
        # Quoting is dropped by the ORM forms, so a declared name is never a syntax word
        norm = _normalize_table(f'"{raw}"' if certain and "." not in raw else raw, known_schemas, preserve_prefixes)
        if not norm:
            return
        if certain:
            declared.add(norm)
        elif _is_ambiguous(norm):
            pending.append((norm, kind, rel, file))
            return
        tables[norm][kind][rel][file] = None

    for svc in services:
        if svc["is_frontend_only"] or svc["rel"] in cfg.infra_repos:
            continue
        repo: Path = svc["path"]
        rel = svc["rel"]

        # Detect migration directories up to depth 3 (SQL / Alembic / Drizzle / Prisma)
        by_dir: Dict[str, List[str]] = collections.defaultdict(list)
        for f in list_repo_files(repo).files:
            *parents, fn = f.split("/")
            if parents and not any(d in SKIP_DIRS or d in TEST_DIRS for d in parents):
                by_dir["/".join(parents)].append(fn)
        mig_dirs = []
        for d in sorted(by_dir):
            parts = d.lower().split("/")
            if len(parts) > 4 or parts[-1] not in ("migrations", "ch_migrations", "versions", "sql", "migration", "migrate"):
                continue
            if parts[-1] == "versions" and "alembic" not in d.lower() and "migration" not in d.lower():
                continue
            cnt = sum(1 for fn in by_dir[d] if fn.endswith((".sql", ".py", ".ts", ".js")) and not fn.startswith("__"))
            if parts[-1] == "migrations" and "prisma" in parts:
                cnt = max(cnt, sum(1 for o in by_dir if o.startswith(d + "/")))
            if cnt > 0:
                mig_dirs.append(f"`{d}`({cnt})")
        if mig_dirs or svc["datastores"]:
            migration_owners.append({
                "repo": rel,
                "datastores": svc["datastores"],
                "migrations": mig_dirs,
            })

        for p in iter_source_files(repo, (".sql", ".py", ".go", ".rs", ".ts", ".java", ".kt", ".prisma"), include_tests=False):
            txt = p.read_text("utf-8", "ignore")
            file = p.relative_to(repo).as_posix()
            chunks: List[str] = []
            if p.suffix == ".sql":
                chunks = [txt]
            elif p.suffix == ".prisma":
                for bm in re.finditer(r"\bmodel\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{([^}]*)\}", txt, re.S):
                    model_name = bm.group(1)
                    body = bm.group(2)
                    map_m = re.search(r'@@map\(\s*"([^"]+)"\s*\)', body)
                    raw_tbl = map_m.group(1) if map_m else re.sub(r"(?<!^)(?=[A-Z])", "_", model_name).lower()
                    add(raw_tbl, "ddl", rel, file, certain=True)
            elif p.suffix == ".py":
                chunks = _extract_sql_from_python(txt)
                for m in re.finditer(r'op\.(?:create_table|add_column|alter_column|drop_table)\(\s*["\']([a-zA-Z_][a-zA-Z0-9_]*)["\']', txt):
                    add(m.group(1), "ddl", rel, file, certain=True)
                for m in re.finditer(r'__tablename__\s*=\s*["\']([a-zA-Z_][a-zA-Z0-9_]*)["\']', txt):
                    add(m.group(1), "ddl", rel, file, certain=True)
            elif p.suffix == ".ts":
                for m in re.finditer(r"@Entity\(\s*(?:['\"]([a-zA-Z_][a-zA-Z0-9_]*)['\"]|\{[^}]*name\s*:\s*['\"]([a-zA-Z_][a-zA-Z0-9_]*)['\"])", txt):
                    raw_tbl = m.group(1) or m.group(2)
                    add(raw_tbl, "ddl", rel, file, certain=True)
                chunks = [
                    m.group(1)
                    for m in re.finditer(r"`([^`]{12,})`", txt)
                    if re.search(r"\b(SELECT|INSERT|UPDATE|DELETE|CREATE\s+TABLE)\b", m.group(1), re.I)
                ]
            elif p.suffix in (".java", ".kt"):
                for m in re.finditer(r'@Table\([^)]*name\s*=\s*"([a-zA-Z_][a-zA-Z0-9_]*)"', txt):
                    add(m.group(1), "ddl", rel, file, certain=True)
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
                cleaned = DYNAMIC_SCHEMA_RE.sub(" ", chunk)
                cleaned = re.sub(r"(?<=\s)__EXPR__(?=[A-Za-z])", "", cleaned)  # f"{schema_with_dot}orders"
                cleaned = re.sub(r"\bON\s+DUPLICATE\s+KEY\s+UPDATE\b[^;]*", "", cleaned, flags=re.I)
                cleaned = re.sub(
                    r"\bON\s+(?:UPDATE|DELETE)\s+(?:CASCADE|SET\s+NULL|RESTRICT|NO\s+ACTION|CURRENT_TIMESTAMP(?:\(\d*\))?)",
                    "",
                    cleaned,
                    flags=re.I,
                )
                sql_chunks.append((rel, file, cleaned))
                # `CREATE TABLE sales.orders (` proves `sales` is a schema; no need to configure it
                for rx in (DECLARED_SQL_RE, STRONG_WRITE_RE):
                    for m in rx.finditer(cleaned):
                        raw = next(g for g in m.groups() if g).replace('"', "").replace("`", "").lower()
                        if raw.count(".") == 1 and "__expr__" not in raw:
                            known_schemas.add(raw.split(".")[0])

    for rel, file, cleaned in sql_chunks:
        ctes = {m.group(1).lower() for m in CTE_RE.finditer(cleaned)}
        for rx, kind in ((DECLARED_SQL_RE, "ddl"), (STRONG_WRITE_RE, "write")):
            for m in rx.finditer(cleaned):
                raw = next(g for g in m.groups() if g)
                norm = None if "__expr__" in raw.lower() else _normalize_table(raw, known_schemas, preserve_prefixes)
                if norm and norm.split(".")[-1] not in ctes:
                    declared.add(norm)
                    tables[norm][kind][rel][file] = None
        for rx, kind in ((DDL_SQL_RE, "ddl"), (WRITE_SQL_RE, "write"), (READ_SQL_RE, "read")):
            for m in rx.finditer(cleaned):
                raw = m.group(1)
                if "__expr__" not in raw.lower() and raw.split(".")[-1].strip("\"`").lower() not in ctes:
                    add(raw, kind, rel, file)

    # Everyday words count as tables only if some repo in the workspace proves they are
    for norm, kind, rel, file in pending:
        if norm in declared:
            tables[norm][kind][rel][file] = None

    named = _tables_by_name(services, cfg.infra_repos, tables)
    shared = {}
    for tbl, ops in tables.items():
        all_repos = {*ops["ddl"], *ops["write"], *ops["read"]}
        if len(all_repos) >= 2:
            shared[tbl] = {
                "ddl": sorted(ops["ddl"]),
                "write": sorted(ops["write"]),
                "read": sorted(ops["read"]),
                "repo_count": len(all_repos),
            }

    return {
        "shared_tables": shared,
        "tables": {t: {k: {r: list(f) for r, f in sorted(ops[k].items())} for k in ops} | {"named": named.get(t, {})} for t, ops in sorted(tables.items())},
        "migration_owners": migration_owners,
    }
