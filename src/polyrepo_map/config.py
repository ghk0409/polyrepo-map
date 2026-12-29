"""Configuration loader and schema defaults for sysmap.json."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List


@dataclass
class SysmapConfig:
    name: str
    workspace_root: Path
    output_dir: Path
    max_depth: int = 3
    exclude_dirs: List[str] = field(default_factory=list)
    internal_domains: List[str] = field(default_factory=list)
    db_schemas: List[str] = field(default_factory=list)
    preserve_schema_prefixes: List[str] = field(default_factory=list)
    groups: List[Dict[str, str]] = field(default_factory=list)
    services: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    infra_repos: List[str] = field(default_factory=list)
    event_rules: List[Dict[str, Any]] = field(default_factory=list)
    package_rules: Dict[str, Any] = field(default_factory=dict)
    canonical_docs: List[Dict[str, Any]] = field(default_factory=list)
    manual_edges: List[Dict[str, str]] = field(default_factory=list)
    quick_routes: List[Dict[str, str]] = field(default_factory=list)
    api_path_prefixes: List[str] = field(default_factory=lambda: ["api", "v1", "v2", "auth", "admin", "internal"])
    auto_detect_brokers: bool = True
    auto_detect_http: bool = True
    include_untracked: bool = False
    language: str = "en"


def load_config(config_path: Path) -> SysmapConfig:
    raw = json.loads(config_path.read_text("utf-8"))
    cfg_dir = config_path.resolve().parent

    ws_raw = raw.get("workspace_root", "..")
    ws_path = Path(ws_raw)
    if not ws_path.is_absolute():
        ws_path = (cfg_dir / ws_path).resolve()

    out_raw = raw.get("output_dir", ".")
    out_path = Path(out_raw)
    if not out_path.is_absolute():
        out_path = (cfg_dir / out_path).resolve()

    return SysmapConfig(
        name=raw.get("name", ws_path.name),
        workspace_root=ws_path,
        output_dir=out_path,
        max_depth=int(raw.get("max_depth", 3)),
        exclude_dirs=list(raw.get("exclude_dirs", [])),
        internal_domains=list(raw.get("internal_domains", [])),
        db_schemas=list(raw.get("db_schemas", [])),
        preserve_schema_prefixes=list(raw.get("preserve_schema_prefixes", [])),
        groups=list(raw.get("groups", [])),
        services=dict(raw.get("services", {})),
        infra_repos=list(raw.get("infra_repos", [])),
        event_rules=list(raw.get("event_rules", [])),
        package_rules=dict(raw.get("package_rules", {})),
        canonical_docs=list(raw.get("canonical_docs", [])),
        manual_edges=list(raw.get("manual_edges", [])),
        quick_routes=list(raw.get("quick_routes", [])),
        api_path_prefixes=list(raw.get("api_path_prefixes", ["api", "v1", "v2", "auth", "admin", "internal"])),
        auto_detect_brokers=bool(raw.get("auto_detect_brokers", True)),
        auto_detect_http=bool(raw.get("auto_detect_http", True)),
        include_untracked=bool(raw.get("include_untracked", False)),
        language=str(raw.get("language", "en")),
    )
