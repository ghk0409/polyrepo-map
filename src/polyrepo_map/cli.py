"""CLI entry point for polyrepo-map (init / build / query / install-skill)."""

from __future__ import annotations

import argparse
import datetime as dt
import importlib.resources
import json
import sys
from dataclasses import replace
from pathlib import Path
from typing import List, Optional

from polyrepo_map.config import SysmapConfig, load_config
from polyrepo_map.extractors.blind_spots import extract_blind_spots
from polyrepo_map.extractors.contracts import extract_http_and_contracts
from polyrepo_map.extractors.db_tables import extract_db_tables
from polyrepo_map.extractors.events import extract_events
from polyrepo_map.extractors.http_links import extract_http_links
from polyrepo_map.extractors.infra import extract_infra_deployments
from polyrepo_map.extractors.inventory import discover_services, inspect_services
from polyrepo_map.extractors.packages import extract_packages
from polyrepo_map.query import DATA_FILE, SECTIONS, build_data, find_data, run_query, write_data
from polyrepo_map.scanner import reset_listings
from polyrepo_map.renderer import (
    render_blind_spots_md,
    render_db_tables_md,
    render_events_md,
    render_http_contracts_md,
    render_infra_md,
    render_packages_md,
    render_services_md,
    render_system_map_md,
)

SKILL_TARGETS = {
    "agents": Path.home() / ".agents/skills/polyrepo-map/SKILL.md",
    "claude": Path.home() / ".claude/skills/polyrepo-map/SKILL.md",
    "codex": Path.home() / ".codex/skills/polyrepo-map/SKILL.md",
    "cursor": Path.home() / ".cursor/skills/polyrepo-map/SKILL.md",
}


def _guess_infra_repos(cfg: SysmapConfig, services: List[dict]) -> List[str]:
    """Repos whose manifests deploy at least two others, and that serve no API of their own."""
    found = []
    for svc in services:
        reports = extract_infra_deployments(replace(cfg, infra_repos=[svc["rel"]]), services)["repos"]
        if reports and len(reports[0]["linked_services"]) >= 2:
            found.append(svc)
    if found:
        inspected = [s for s in inspect_services(cfg) if s["rel"] in {f["rel"] for f in found}]
        served = {h["rel"] for h in extract_http_and_contracts(cfg, inspected)["services"] if h["route_count"]}
        found = [s for s in found if s["rel"] not in served]
    return [s["rel"] for s in found]


def cmd_init(workspace_root: Path, output_dir: Path, name: Optional[str], language: str) -> int:
    output_dir.mkdir(parents=True, exist_ok=True)
    cfg_path = output_dir / "sysmap.json"
    if cfg_path.exists():
        print(f"already exists: {cfg_path}", file=sys.stderr)
        return 1

    tmp_cfg = SysmapConfig(
        name=name or workspace_root.name,
        workspace_root=workspace_root.resolve(),
        output_dir=output_dir.resolve(),
        exclude_dirs=[output_dir.name],
    )
    discovered = discover_services(tmp_cfg)
    infra = _guess_infra_repos(tmp_cfg, discovered)
    skeleton = {
        "name": tmp_cfg.name,
        "language": language,
        "workspace_root": str(tmp_cfg.workspace_root),
        "output_dir": ".",
        "max_depth": 3,
        "exclude_dirs": [output_dir.name],
        "internal_domains": [],
        "db_schemas": ["public"],
        "preserve_schema_prefixes": [],
        "auto_detect_brokers": True,
        "groups": [
            {"id": "services", "title": "Services"},
            {"id": "frontend", "title": "Frontend"},
            {"id": "infra", "title": "Infrastructure"},
        ],
        "infra_repos": infra,
        "services": {
            s["rel"]: {
                "group": "infra" if s["rel"] in infra else "services",
                "role": "(edit description)",
                "status": "active",
            }
            for s in discovered
        },
        "event_rules": [],
        "package_rules": {"npm_scopes": [], "wheel_dirs": []},
        "canonical_docs": [],
        "manual_edges": [],
    }
    cfg_path.write_text(json.dumps(skeleton, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"initialized {cfg_path} ({len(discovered)} repositories discovered)")
    if not discovered:
        print(
            f"no Git repository was found up to {tmp_cfg.max_depth} levels below {tmp_cfg.workspace_root}. Pass the folder that "
            "holds your repos, or list folders without Git under `services` in sysmap.json.",
            file=sys.stderr,
        )
        return 0
    if infra:
        print(f"treated as deployment repos: {', '.join(infra)} (change `infra_repos` in sysmap.json if this is wrong)")
    else:
        print("no deployment repo was recognized; if you have one, add it to `infra_repos` in sysmap.json")
    print(f"next: polyrepo-map build {output_dir}")
    return 0


def cmd_build(config_path: Path, refresh_cmd: Optional[str] = None) -> int:
    cfg = load_config(config_path)
    reset_listings(cfg.include_untracked)
    idx_dir = cfg.output_dir / "index"
    flows_dir = cfg.output_dir / "flows"
    idx_dir.mkdir(parents=True, exist_ok=True)
    flows_dir.mkdir(parents=True, exist_ok=True)

    generated_at = dt.datetime.now().strftime("%Y-%m-%d %H:%M")

    services = inspect_services(cfg)
    for svc in services:
        if svc["is_git"] and svc["file_source"] != "git":
            print(f"warning: could not list Git files for {svc['rel']}; ignored files may be included", file=sys.stderr)
    http_data = extract_http_and_contracts(cfg, services)
    db_data = extract_db_tables(cfg, services)
    event_data = extract_events(cfg, services)
    pkg_data = extract_packages(cfg, services)
    infra_data = extract_infra_deployments(cfg, services)
    http_data.update(extract_http_links(cfg, services, http_data, infra_data))
    blind = extract_blind_spots(cfg, services, http_data)

    outputs = {
        idx_dir / "services.md": render_services_md(cfg, services, generated_at),
        idx_dir / "http-contracts.md": render_http_contracts_md(cfg, http_data, generated_at),
        idx_dir / "db-tables.md": render_db_tables_md(cfg, db_data, generated_at),
        idx_dir / "blind-spots.md": render_blind_spots_md(cfg, blind, generated_at),
    }

    if event_data.get("declarative") or event_data.get("brokers"):
        outputs[idx_dir / "event-contracts.md"] = render_events_md(cfg, event_data, generated_at)

    if pkg_data["wheel_groups"] or pkg_data["npm_matrix"] or pkg_data["rust_crates"] or pkg_data["go_replaces"]:
        outputs[idx_dir / "packages.md"] = render_packages_md(cfg, pkg_data, generated_at)

    if infra_data.get("enabled"):
        outputs[idx_dir / "infra-deployments.md"] = render_infra_md(cfg, infra_data, generated_at)

    gen_rel_list = sorted(str(p.relative_to(cfg.output_dir)) for p in outputs)
    effective_cmd = refresh_cmd or f"polyrepo-map build {config_path}"
    outputs[cfg.output_dir / "SYSTEM_MAP.md"] = render_system_map_md(
        cfg,
        services,
        http_data,
        db_data,
        event_data,
        pkg_data,
        infra_data,
        blind,
        gen_rel_list,
        generated_at,
        effective_cmd,
    )

    for path, content in outputs.items():
        path.write_text(content, encoding="utf-8")
        print(f"wrote {path.relative_to(cfg.output_dir)} ({len(content.splitlines())} lines)")
    write_data(cfg.output_dir / DATA_FILE, build_data(cfg, services, http_data, db_data, event_data, infra_data, blind, generated_at))

    return 0


def cmd_query(term: str, map_dir: Optional[Path], sections: List[str]) -> int:
    data_path = find_data((map_dir or Path.cwd()).resolve())
    if data_path is None:
        print("no built map found here or in a parent directory; pass --map <dir>, or run `polyrepo-map build` first", file=sys.stderr)
        return 2
    code, text = run_query(data_path, term, sections)
    print(text, file=sys.stderr if code else sys.stdout)
    return code


def _read_bundled_skill() -> str:
    return importlib.resources.files("polyrepo_map.data").joinpath("SKILL.md").read_text("utf-8")


def cmd_install_skill(target: str, custom_dir: Optional[Path], force: bool) -> int:
    skill_content = _read_bundled_skill()
    destinations: List[Path] = []
    if custom_dir is not None:
        destinations.append(custom_dir.resolve() / "polyrepo-map" / "SKILL.md")
    elif target == "all":
        destinations.extend(SKILL_TARGETS.values())
    else:
        destinations.append(SKILL_TARGETS[target])

    for dest in destinations:
        if dest.exists() and not force:
            print(f"skipped (already exists, pass --force to overwrite): {dest}")
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(skill_content, encoding="utf-8")
        print(f"installed skill -> {dest}")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="polyrepo-map",
        description="Zero-LLM cross-repo system map & contract index generator for AI coding agents",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Discover repos and generate a starter sysmap.json")
    p_init.add_argument("workspace", type=Path, help="Workspace root containing multiple repositories")
    p_init.add_argument("-o", "--output", type=Path, default=None, help="Output directory (default: <workspace>/_system-map)")
    p_init.add_argument("--name", type=str, default=None, help="Ecosystem display name")
    p_init.add_argument("--lang", choices=("en", "ko"), default="en", help="Rendered Markdown language (default: en)")

    p_build = sub.add_parser("build", help="Generate SYSTEM_MAP.md and index/*.md from sysmap.json")
    p_build.add_argument("config", type=Path, help="Path to sysmap.json (or directory containing sysmap.json)")
    p_build.add_argument("--refresh-cmd", type=str, default=None, help="Custom refresh command string to display in header")

    p_query = sub.add_parser("query", help="Print what the map knows, and does not know, about one repo, table, or event")
    p_query.add_argument("term", help="Repo, table, or event/topic name")
    p_query.add_argument("--map", type=Path, default=None, help="Map or workspace directory (default: search upwards from here)")
    for name in SECTIONS:
        p_query.add_argument(f"--{name}", dest="sections", action="append_const", const=name, help=f"Repo queries: show only {name}")

    p_skill = sub.add_parser("install-skill", help="Install the bundled SKILL.md into your AI coding agent skills directory")
    p_skill.add_argument(
        "--target",
        choices=("agents", "claude", "codex", "cursor", "all"),
        default="agents",
        help="Agent skill target (default: agents -> ~/.agents/skills)",
    )
    p_skill.add_argument("--dir", type=Path, default=None, help="Custom skills root directory (overrides --target)")
    p_skill.add_argument("--force", action="store_true", help="Overwrite existing SKILL.md")

    args = parser.parse_args(argv)
    if args.command == "init":
        ws = args.workspace.resolve()
        out = args.output.resolve() if args.output else (ws / "_system-map")
        return cmd_init(ws, out, args.name, args.lang)

    if args.command == "query":
        return cmd_query(args.term, args.map, args.sections or [])

    if args.command == "install-skill":
        return cmd_install_skill(args.target, args.dir, args.force)

    cfg_path = args.config.resolve()
    if cfg_path.is_dir():
        cfg_path = cfg_path / "sysmap.json"
    if not cfg_path.is_file():
        print(f"config not found: {cfg_path}", file=sys.stderr)
        return 2
    return cmd_build(cfg_path, refresh_cmd=args.refresh_cmd)


if __name__ == "__main__":
    raise SystemExit(main())
