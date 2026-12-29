"""`polyrepo-map query`: print only the part of the map one question needs, plus what the map cannot answer."""

from __future__ import annotations

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set

from polyrepo_map.config import SysmapConfig
from polyrepo_map.scanner import grep_ref, run_git

DATA_FILE = ".polyrepo-map.json"  # hidden, so `rg` over the map directory does not return it
DATA_VERSION = 2
SECTIONS = ("callers", "calls", "tables", "events", "deploy")
MAX_FILES = 8
MAX_NEWER = 5


def build_data(
    cfg: SysmapConfig, services: List[dict], http_data: dict, db_data: dict, event_data: dict, infra_data: dict,
    blind: dict, generated_at: str,
) -> dict:
    links = [
        {"from": ln["from"], "to": ln["to"], "basis": ln["basis"], "paths": ln["path_count"], "evidence": ln["evidence"]}
        for ln in http_data["links"]
    ]
    found = {(ln["from"], ln["to"]) for ln in links}
    links += [
        {"from": me["from"], "to": me["to"], "basis": "manual", "label": me.get("label", ""), "paths": 0, "evidence": []}
        for me in cfg.manual_edges
        if (me["from"], me["to"]) not in found
    ]
    events = [
        {"name": c["event_type"], "kind": grp["name"], "producers": [p.strip("`") for p in c["producers"]], "consumers": [c["handler_file"]]}
        for grp in event_data.get("declarative", [])
        for c in grp["consumers"]
    ] + [
        {"name": b["topic"], "kind": b["broker"], "producers": [p.strip("`") for p in b["producers"]], "consumers": [c.strip("`") for c in b["consumers"]]}
        for b in event_data.get("brokers", [])
    ]
    deploy: Dict[str, List[str]] = {}
    for rep in infra_data.get("repos", []):
        for rel, manifests in rep["linked_services"].items():
            deploy.setdefault(rel, []).extend(f"{rep['repo']}/{m}" for m in manifests)
    return {
        "version": DATA_VERSION,
        "generated_at": generated_at,
        "workspace_root": os.path.relpath(cfg.workspace_root.resolve(), cfg.output_dir.resolve()),  # the map can move with its workspace
        "repos": {
            s["rel"]: {
                "name": s["name"], "aliases": s["aliases"], "role": s["role"], "status": s["status"], "branch": s["branch"],
                "sha": s["sha"], "frontend": s["is_frontend_only"], "docs": s["existing_docs"][:3], "hosts": http_data["known_hosts"].get(s["rel"], []),
            }
            for s in services
        },
        "links": links,
        "tables": db_data["tables"],
        "events": events,
        "deploy": deploy,
        "infra_repos": cfg.infra_repos,
        "blind": blind,
    }


def write_data(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _load(path: Path) -> Optional[dict]:
    """Read a data file, or return None if it is damaged or names a path outside its workspace."""
    try:
        data = json.loads(path.read_text("utf-8"))
        if data["version"] != DATA_VERSION:
            return data
        root = (path.parent / data["workspace_root"]).resolve()
        paths = [*data["repos"], *(s["repo"] for s in data["blind"]["stale"])]
        for ops in data["tables"].values():
            for by_repo in ops.values():
                paths += [*by_repo, *(f for files in by_repo.values() for f in files)]
        if any(Path(p).is_absolute() or ".." in Path(p).parts for p in paths):
            return None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    data["workspace_root"] = str(root)
    return data


def find_data(start: Path) -> Optional[Path]:
    """Look in `start`, then in the `_system-map/` of it and each parent, so it works from inside any repo.

    A repo can hold a `_system-map/` of its own, and must not replace the workspace's map with it. So the outermost
    map that covers `start` wins, and it may only describe its own directory. Use `--map` for a nested workspace.
    """
    if (start / DATA_FILE).is_file():
        return start / DATA_FILE
    for d in (*reversed(start.parents), start):
        path = d / "_system-map" / DATA_FILE
        if not path.is_file():
            continue
        data = _load(path)
        if data is None or data["version"] != DATA_VERSION:
            return path  # run_query says to rebuild it; a map further in must not quietly take over
        root = Path(data["workspace_root"])
        if root.is_relative_to(d) and start.is_relative_to(root):
            return path
    return None


def _newer_refs(data: dict, pattern: str, skip: Sequence[str] = (), known: Optional[Dict[str, Set[str]]] = None) -> List[str]:
    """The scan read an older checkout of some repos. Search the commits they lack, and report files not listed yet."""
    root = Path(data["workspace_root"])
    refs = [(s["repo"], b["ref"]) for s in data["blind"]["stale"] if s["repo"] not in skip for b in s["behind"]]
    if not refs:
        return []
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda r: grep_ref(root / r[0], r[1], pattern), refs))
    out, failed = [], []
    for (rel, ref), hits in zip(refs, results):
        if hits is None:
            failed.append(f"{rel} {ref}")
            continue
        new = [f"{file}:{','.join(lines[:3])}" for file, lines in hits.items() if file not in (known or {}).get(rel, ())]
        out += [f"  - {rel} at {ref}: {at}" for at in new[:MAX_NEWER]]
        if len(new) > MAX_NEWER:
            out.append(f"  - {rel} at {ref}: +{len(new) - MAX_NEWER} more files")
    repos = len({r for r, _ in refs})
    head = f"- {repos} checkouts are behind commits already fetched. Their upstream and default branches were searched too; feature branches were not."
    return [head + (" Found only there:" if out else " Nothing new there."), *out] + ([f"- Could not search: {', '.join(failed)}"] if failed else [])


def _callers(data: dict, rel: str) -> List[str]:
    links = [ln for ln in data["links"] if ln["to"] == rel]
    callers = {ln["from"] for ln in links}
    out = [f"## Callers ({len(links)})", "host/path: HTTP call found by the scan, `path` is inferred. manual: written in sysmap.json."]
    out += [_link_line(ln, ln["from"]) for ln in links] or ["- none found"]
    out += ["", "## Not covered by the scan: check these before saying there are no other callers"]
    n = len(out)
    hosts = [h for h in data["repos"][rel]["hosts"] if "." in h or "-" in h]
    if rel in data["blind"]["no_address"]:
        out.append(f"- No domain is known for {rel}, so calls to its public address are missed. Add it to `services.{rel}.hosts` in sysmap.json and rebuild.")
    for ln in data["blind"]["weak_links"]:
        if ln["to"] == rel:
            out.append(f"- {ln['from']}: one shared path only, {ln['sample_paths'][0]} ({ln['evidence'][0].removeprefix(ln['from'] + '/')})")
    for a in data["blind"]["assembled"]:
        if a["to"] == rel:
            out.append(f"- {a['from']}: names {rel} ({a['at']}) and builds an address at runtime ({a['built_at']}), so it may call it")
    unknown = [u for u in data["blind"]["unresolved"] if u["repo"] != rel and u["repo"] not in callers]
    if unknown:
        out.append("- These read an address whose value is not in the repo, so the target is unknown:")
    for u in unknown:
        keys = ", ".join(f"{k['key']} ({k['at']})" for k in u["keys"][:4])
        out.append(f"  - {u['repo']}: {keys}" + (f", +{len(u['keys']) - 4} more" if len(u["keys"]) > 4 else ""))
    if hosts:
        shortest = [h for h in hosts if not any(o != h and o in h for o in hosts)]
        out += _newer_refs(data, "|".join(h.replace(".", r"\.") for h in shortest[:8]), [rel, *callers])
    if len(out) == n:
        out.append("- nothing flagged")
    return out


def _link_line(ln: dict, other: str) -> str:
    detail = [f"{ln['paths']} paths"] if ln["paths"] else []
    detail += [ln["label"]] if ln.get("label") else []
    # Evidence is always in the caller's repo; two hosts can sit on one line
    detail += list(dict.fromkeys(e.removeprefix(ln["from"] + "/") for e in ln["evidence"]))[:2]
    return f"- [{ln['basis']}] {other}" + (": " + ", ".join(detail) if detail else "")


def _calls(data: dict, rel: str) -> List[str]:
    links = [ln for ln in data["links"] if ln["from"] == rel]
    out = [f"## Calls over HTTP ({len(links)})"]
    out += [_link_line(ln, ln["to"]) for ln in links] or ["- none found"]
    for ln in data["blind"]["weak_links"]:
        if ln["from"] == rel:
            out.append(f"- [unsure] {ln['to']}: serves one path used here, {ln['sample_paths'][0]} ({ln['evidence'][0]})")
    for a in data["blind"]["assembled"]:
        if a["from"] == rel:
            out.append(f"- [unsure] {a['to']}: named here ({a['at']}), and an address is built at runtime ({a['built_at']})")
    for u in data["blind"]["unresolved"]:
        if u["repo"] == rel:
            out.append("- [unknown target] " + ", ".join(f"{k['key']} ({k['at']})" for k in u["keys"]))
    return out


def _repo_tables(data: dict, rel: str, full: bool) -> List[str]:
    rows = []
    for name, ops in data["tables"].items():
        kinds = ("ddl", "write", "read")
        mine = [k for k in kinds if rel in ops[k]]
        others = sorted({r for k in kinds for r in ops[k]} - {rel})
        if mine and others:
            rows.append((-len(others), f"- {name}: {'/'.join(mine)} here; also {', '.join(others)}"))
    rows.sort()
    shown = rows if full else rows[:10]
    out = [f"## Tables shared with other repos ({len(rows)})", *(r for _, r in shown)]
    if len(shown) < len(rows):
        out.append(f"- +{len(rows) - len(shown)} more: add `--tables`")
    return out if rows else out + ["- none found"]


def _event_lines(ev: dict) -> str:
    return f"- {ev['name']} ({ev['kind']}): {', '.join(ev['producers'][:4]) or 'no producer found'} -> {', '.join(ev['consumers'][:4]) or 'no consumer found'}"


def _repo_events(data: dict, rel: str) -> List[str]:
    rows = [_event_lines(e) for e in data["events"] if any(x.startswith(rel + "/") for x in e["producers"] + e["consumers"])]
    return [f"## Events ({len(rows)})", *(rows or ["- none found"])]


def _repo_deploy(data: dict, rel: str) -> List[str]:
    if not data["infra_repos"]:
        return ["## Deployment manifests in infra repos: not searched", "- `infra_repos` in sysmap.json is empty. Add the repo that holds your manifests and rebuild."]
    files = data["deploy"].get(rel, [])
    return [f"## Deployment manifests in infra repos ({len(files)})", *(f"- {f}" for f in files)] if files else ["## Deployment manifests in infra repos (0)", "- none found"]


def _repo(data: dict, rel: str, sections: Sequence[str]) -> List[str]:
    info = data["repos"][rel]
    gap = next((s for s in data["blind"]["stale"] if s["repo"] == rel), None)
    behind = "; lacks " + ", ".join(f"{b['commits']} commits of {b['ref']}" for b in gap["behind"]) if gap else ""
    out = [f"# {rel}: {info['role']}", f"branch {info['branch']}{behind} | docs: {', '.join(info['docs']) or '-'}"]
    show = sections or SECTIONS
    for name, lines in (
        ("callers", lambda: _callers(data, rel)),
        ("calls", lambda: _calls(data, rel)),
        ("tables", lambda: _repo_tables(data, rel, "tables" in sections)),
        ("events", lambda: _repo_events(data, rel)),
        ("deploy", lambda: _repo_deploy(data, rel)),
    ):
        if name in show:
            out += ["", *lines()]
    return out


def _locate(root: Path, rel: str, file: str, word: re.Pattern) -> str:
    """Line numbers are looked up now, so they match the files as they are."""
    path = root / rel / file
    if not path.is_file():  # a named pipe would block
        return f"{file} (gone since the build)"
    try:
        with path.open(encoding="utf-8", errors="ignore") as fh:
            hits = [str(n) for n, line in enumerate(fh, 1) if word.search(line)][:3]
    except OSError:
        return f"{file} (gone since the build)"
    return f"{file}:{','.join(hits)}" if hits else file


def _table(data: dict, name: str) -> List[str]:
    root, ops = Path(data["workspace_root"]), data["tables"][name]
    word = re.compile(rf"\b{re.escape(name.split('.')[-1])}\b", re.I)
    out = [f"# table {name}"]
    for kind, title in (("ddl", "Schema declared in"), ("write", "Written by"), ("read", "Read by")):
        out += ["", f"## {title}"]
        for rel, files in ops[kind].items():
            more = f", +{len(files) - MAX_FILES} more files" if len(files) > MAX_FILES else ""
            out.append(f"- {rel}: " + ", ".join(_locate(root, rel, f, word) for f in files[:MAX_FILES]) + more)
        if not ops[kind]:
            out.append("- none found")
    if ops["named"]:
        out += ["", "## Named without SQL: a variable or setting may carry it into a query, so open these"]
        for rel, files in ops["named"].items():
            more = f", +{len(files) - MAX_FILES} more files" if len(files) > MAX_FILES else ""
            out.append(f"- {rel}: " + ", ".join(_locate(root, rel, f, word) for f in files[:MAX_FILES]) + more)
    # Front-end repos are never scanned for SQL, so a newer branch of one changes nothing here
    known: Dict[str, Set[str]] = {}
    for kind in ops:
        for rel, files in ops[kind].items():
            known.setdefault(rel, set()).update(files)
    newer = _newer_refs(data, re.escape(name.split(".")[-1]), [r for r, i in data["repos"].items() if i["frontend"]], known)
    return out + (["", "## Not covered by the scan", *newer] if newer else [])


def _flows(map_dir: Path, term: str) -> List[str]:
    word = re.compile(rf"(?<![\w-]){re.escape(term.rsplit('/', 1)[-1])}(?![\w-])", re.I)
    hits = [f"- flows/{p.name}" for p in sorted((map_dir / "flows").glob("*.md")) if p.name != "README.md" and word.search(p.read_text("utf-8", "ignore"))]
    return ["## Flow notes that mention it", *hits] if hits else []


def _changed_since_build(data: dict) -> List[str]:
    root = Path(data["workspace_root"])
    return [rel for rel, r in data["repos"].items() if r["sha"] != "-" and run_git(root / rel, ["rev-parse", "--short", "HEAD"]) not in ("", r["sha"])]


def run_query(data_path: Path, term: str, sections: Sequence[str]) -> tuple[int, str]:
    data = _load(data_path)
    if data is None:
        return 2, f"{data_path} is unreadable; run `polyrepo-map build` again"
    if data["version"] != DATA_VERSION:
        return 2, "the map was built by another version; run `polyrepo-map build` again"
    low = term.lower().strip("/")
    repos = [r for r, i in data["repos"].items() if low in (r.lower(), i["name"].lower(), *(a.lower() for a in i["aliases"]))]
    tables = [t for t in data["tables"] if low in (t.lower(), t.lower().split(".")[-1]) or low.split(".")[-1] == t.lower()]
    events = [e for e in data["events"] if e["name"].lower() == low]

    blocks = [_repo(data, r, sections) for r in repos]
    if not (sections and repos):
        blocks += [_table(data, t) for t in tables]
        blocks += [[f"# event {events[0]['name']}", *map(_event_lines, events)]] if events else []
    if not blocks:
        names = [*data["repos"], *data["tables"], *(e["name"] for e in data["events"])]
        near = [n for n in names if low in n.lower()][:20]
        return 1, f"no repo, table, or event is named {term!r}" + ("; similar: " + ", ".join(near) if near else "")

    blocks.append(_flows(data_path.parent, term))
    tail = [f"map built {data['generated_at']}; paths are relative to {data['workspace_root']}"]
    changed = _changed_since_build(data)
    if changed:
        tail.append(f"HEAD moved since then in: {', '.join(changed)}")
    return 0, "\n\n".join("\n".join(b) for b in (*blocks, tail) if b)
