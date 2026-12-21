"""Internal packages, Python wheels, npm scopes, and Go module replace extractor."""

from __future__ import annotations

import collections
import json
import re
from pathlib import Path
from typing import Dict, List

from polyrepo_map.config import SysmapConfig


def extract_packages(cfg: SysmapConfig, services: List[dict]) -> dict:
    rules = cfg.package_rules or {}
    npm_scopes: List[str] = list(rules.get("npm_scopes", []))
    wheel_dirs: List[dict] = list(rules.get("wheel_dirs", []))

    # 1. Python wheels
    wheel_groups = []
    for wd in wheel_dirs:
        target_dir = cfg.workspace_root / wd["path"]
        source_repo = wd.get("source_repo", "")
        wheels = []
        if target_dir.is_dir():
            for w in sorted(target_dir.glob("*.whl")):
                parts = w.name.split("-")
                dist = parts[0].replace("_", "-") if parts else w.name
                ver = parts[1] if len(parts) > 1 else "?"
                wheels.append({"dist": dist, "version": ver, "file": w.name})
        source_modules = []
        if source_repo and (cfg.workspace_root / source_repo).is_dir():
            for d in sorted((cfg.workspace_root / source_repo).iterdir()):
                if d.is_dir() and not d.name.startswith(".") and d.name not in ("wheels", "__pycache__"):
                    buildable = (d / "pyproject.toml").exists() or (d / "setup.py").exists()
                    source_modules.append({"name": f"{source_repo}/{d.name}", "buildable": buildable})
        wheel_groups.append({
            "path": wd["path"],
            "source_repo": source_repo,
            "manifest_doc": wd.get("manifest_doc", ""),
            "wheels": wheels,
            "source_modules": source_modules,
        })

    # 2. Scoped npm packages across all repos with package.json
    npm_matrix: Dict[str, Dict[str, str]] = collections.defaultdict(dict)
    npm_apps: List[str] = []
    if npm_scopes:
        for svc in services:
            for pkg_cand in (svc["path"] / "package.json", svc["path"] / "web/package.json", svc["path"] / "apps/web/package.json"):
                if not pkg_cand.is_file():
                    continue
                try:
                    data = json.loads(pkg_cand.read_text("utf-8"))
                except Exception:
                    continue
                matched = False
                for sec in ("dependencies", "devDependencies"):
                    for k, v in (data.get(sec) or {}).items():
                        if any(k.startswith(sc) for sc in npm_scopes):
                            npm_matrix[k][svc["name"]] = str(v)
                            matched = True
                if matched and svc["name"] not in npm_apps:
                    npm_apps.append(svc["name"])

    # 3. Go module local replace / internal imports & Cargo workspace crates
    go_replaces: List[dict] = []
    rust_crates: List[dict] = []
    for svc in services:
        gomod = svc["path"] / "go.mod"
        if gomod.is_file():
            txt = gomod.read_text("utf-8", "ignore")
            for m in re.finditer(r"replace\s+(\S+)\s+=>\s+(\S+)", txt):
                go_replaces.append({"repo": svc["rel"], "module": m.group(1), "target": m.group(2)})
        cargo = svc["path"] / "Cargo.toml"
        if cargo.is_file():
            txt = cargo.read_text("utf-8", "ignore")
            if "[workspace]" in txt:
                members = re.findall(r'members\s*=\s*\[([^\]]+)\]', txt, re.S)
                if members:
                    crates = re.findall(r'"([^"]+)"', members[0])
                    rust_crates.append({"repo": svc["rel"], "crates": crates})

    return {
        "wheel_groups": wheel_groups,
        "npm_apps": npm_apps,
        "npm_matrix": dict(sorted(npm_matrix.items())),
        "go_replaces": go_replaces,
        "rust_crates": rust_crates,
    }
