"""Shared read-only filesystem, Git, and secret-safe URL utilities."""

from __future__ import annotations

import os
import re
import subprocess
import warnings
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

warnings.filterwarnings("ignore", category=SyntaxWarning)

SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".next",
    "dist",
    "build",
    "target",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".turbo",
    "coverage",
    "tmp",
    "vendor",
    "wheels",
}

TEST_DIRS = {"tests", "test", "__tests__", "fixtures", "e2e", "spec"}

ENV_URL_KEY_RE = re.compile(
    r"\b((?:NEXT_PUBLIC_|VITE_)?[A-Z][A-Z0-9_]*(?:_URL|_HOST|_ENDPOINT|_BASE_URL|_API_URL|_WEBHOOK_URL|_BROKER))\b"
)

URL_RE = re.compile(r"https?://[^\s\"'`<>)\]}]+")

LOCAL_IGNORED_HOSTS = {
    "localhost",
    "127.0.0.1",
    "0.0.0.0",
    "your_host",
    "example.com",
    "example.invalid",
    "api.example.com",
    "host.docker.internal",
}


# A scanned repo's own .git/config can name programs for Git to run. Reading a map must not run them.
# Beyond these options, only call Git commands that never compare or convert file contents: `diff` and
# `status` run the repo's clean/process filters, and switching those off one by one is easy to get wrong.
SAFE_GIT_OPTIONS = ("-c", "core.fsmonitor=false", "-c", f"core.hooksPath={os.devnull}")
SAFE_GIT_ENV = {
    "GIT_OPTIONAL_LOCKS": "0",
    "GIT_NO_LAZY_FETCH": "1",
    "GIT_ALLOW_PROTOCOL": "",  # no transport at all, also on Git versions without GIT_NO_LAZY_FETCH
    "GIT_TERMINAL_PROMPT": "0",
}


def run_git(repo: Path, args: Sequence[str], timeout: int = 5) -> str:
    try:
        out = subprocess.check_output(
            ["git", *SAFE_GIT_OPTIONS, "-C", str(repo), *args],
            env={**os.environ, **SAFE_GIT_ENV},
            stderr=subprocess.DEVNULL,
            timeout=timeout,
        )
        return out.decode("utf-8", "ignore").strip()
    except Exception:
        return ""


def grep_ref(repo: Path, ref: str, pattern: str) -> Optional[Dict[str, List[str]]]:
    """Search a commit's files for whole words: {file: line numbers}, or None if Git could not search.

    The matching text is dropped, since it can hold a password, and files the scan never reads are left out.
    This reads stored objects, not the working tree, so no filter runs; textconv programs are switched off.
    """
    cmd = ["git", *SAFE_GIT_OPTIONS, "-C", str(repo), "grep", "-nIwEz", "--no-color", "--no-textconv", "--no-recurse-submodules",
           "-e", pattern, ref, "--", ":!*.md"]
    if ref.startswith("-"):
        return None
    try:
        done = subprocess.run(cmd, env={**os.environ, **SAFE_GIT_ENV}, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode not in (0, 1):  # 1 means no match
        return None
    hits: Dict[str, List[str]] = {}
    for row in done.stdout.decode("utf-8", "ignore").split("\n"):
        m = re.match(r"([^\0]+)\0(\d+)[\0:]", row)
        if m and not _never_scanned(m[1].removeprefix(ref + ":")):
            hits.setdefault(m[1].removeprefix(ref + ":"), []).append(m[2])
    return hits


def upstream_gap(repo: Path) -> dict:
    """Commits the checked-out branch lacks, per remote ref, judged by what was last fetched. Never fetches."""
    refs = [run_git(repo, ["rev-parse", "--abbrev-ref", r]) for r in ("@{upstream}", "origin/HEAD")]
    behind = []
    for ref in dict.fromkeys(r for r in refs if r):
        count = run_git(repo, ["rev-list", "--count", f"HEAD..{ref}"])
        if count.isdigit() and int(count):
            behind.append({"ref": ref, "commits": int(count)})
    fetched = "-"
    if behind:
        try:
            fetched = date.fromtimestamp((repo / run_git(repo, ["rev-parse", "--git-path", "FETCH_HEAD"])).stat().st_mtime).isoformat()
        except OSError:
            pass
    return {"behind": behind, "fetched": fetched}


def is_secret_env_file(filename: str) -> bool:
    """Block actual .env files while allowing .env.example / .env.sample templates."""
    if not filename.startswith(".env"):
        return False
    return not (filename.endswith(".example") or filename.endswith(".sample") or filename.endswith(".template"))


def _never_scanned(rel: str, include_tests: bool = False) -> bool:
    *parents, fn = rel.split("/")
    return is_secret_env_file(fn) or any(d in SKIP_DIRS or (not include_tests and d in TEST_DIRS) for d in parents)


@dataclass(frozen=True)
class RepoListing:
    """Files that belong to one repo, plus how the list was obtained."""

    files: Tuple[str, ...]  # repo-relative POSIX paths, sorted
    source: str  # "git" (tracked files) or "walk" (filesystem fallback)
    untracked: int  # new files Git does not know yet; left out of `files` unless include_untracked


_LISTINGS: Dict[Path, RepoListing] = {}
_INCLUDE_UNTRACKED = False


def reset_listings(include_untracked: bool = False) -> None:
    """Drop cached file lists. Called once per build so every extractor sees the same files."""
    global _INCLUDE_UNTRACKED
    _INCLUDE_UNTRACKED = include_untracked
    _LISTINGS.clear()


def _git_lines(repo: Path, args: Sequence[str]) -> List[str]:
    return [ln for ln in run_git(repo, args, timeout=30).split("\0") if ln]


def _walk_files(repo: Path) -> List[str]:
    found: List[str] = []
    for cur, dirs, files in os.walk(repo):
        # A nested .git (directory or submodule pointer file) is another repository
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not (Path(cur) / d / ".git").exists()]
        rel = Path(cur).relative_to(repo)
        found.extend((rel / fn).as_posix() for fn in files)
    return found


def list_repo_files(repo: Path) -> RepoListing:
    """List a repo's own files via Git, so ignored files and submodule contents are left out.

    Falls back to walking the filesystem when the directory is not under Git.
    """
    cached = _LISTINGS.get(repo)
    if cached is not None:
        return cached

    source = "git"
    files = _git_lines(repo, ["ls-files", "-z"])
    untracked = _git_lines(repo, ["ls-files", "-z", "--others", "--exclude-standard"])
    if files:
        if _INCLUDE_UNTRACKED:
            files = files + untracked
    elif untracked:
        # Fresh repo without a first commit: show its files rather than an empty map
        files = untracked
    else:
        source, files = "walk", _walk_files(repo)

    listing = RepoListing(tuple(sorted(set(files))), source, len(untracked))
    _LISTINGS[repo] = listing
    return listing


def iter_source_files(
    repo: Path,
    exts: Tuple[str, ...],
    *,
    include_tests: bool = False,
    extra_filenames: Tuple[str, ...] = (),
    max_bytes: int = 350_000,
) -> Iterable[Path]:
    for rel in list_repo_files(repo).files:
        if _never_scanned(rel, include_tests):
            continue
        p = repo / rel
        fn = p.name
        if p.suffix.lower() not in exts and fn not in extra_filenames and not fn.endswith((".example", ".sample")):
            continue
        try:
            if not p.is_file() or p.stat().st_size > max_bytes:
                continue
        except OSError:
            continue
        yield p


def sanitize_url_to_host(url: str, internal_domains: Sequence[str]) -> Optional[str]:
    """Strip credentials, query strings, and sensitive paths; return scheme://host[:port]."""
    try:
        parsed = urlparse(url)
        if not parsed.hostname:
            return None
        host = parsed.hostname.lower()
        if host in LOCAL_IGNORED_HOSTS or host.endswith(".invalid") or host.endswith(".test"):
            return None
        if internal_domains:
            if not any(dom.lower() in host for dom in internal_domains):
                return None
        elif not host.endswith(".svc.cluster.local"):
            return None
        port = f":{parsed.port}" if parsed.port and parsed.port not in (80, 443) else ""
        return f"{parsed.scheme}://{host}{port}"
    except Exception:
        return None


def rel_link(from_dir: Path, target: Path) -> str:
    try:
        return os.path.relpath(target, from_dir).replace(os.sep, "/")
    except ValueError:
        return str(target)
