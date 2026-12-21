"""Shared read-only filesystem, Git, and secret-safe URL utilities."""

from __future__ import annotations

import os
import re
import subprocess
import warnings
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Tuple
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


def run_git(repo: Path, args: Sequence[str]) -> str:
    try:
        out = subprocess.check_output(
            ["git", "-C", str(repo), *args],
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        return out.decode("utf-8", "ignore").strip()
    except Exception:
        return ""


def is_secret_env_file(filename: str) -> bool:
    """Block actual .env files while allowing .env.example / .env.sample templates."""
    if not filename.startswith(".env"):
        return False
    return not (filename.endswith(".example") or filename.endswith(".sample") or filename.endswith(".template"))


def iter_source_files(
    repo: Path,
    exts: Tuple[str, ...],
    *,
    include_tests: bool = False,
    extra_filenames: Tuple[str, ...] = (),
    max_bytes: int = 350_000,
) -> Iterable[Path]:
    for cur, dirs, files in os.walk(repo):
        dirs[:] = [
            d
            for d in dirs
            if d not in SKIP_DIRS and (include_tests or d not in TEST_DIRS)
        ]
        for fn in files:
            if is_secret_env_file(fn):
                continue
            p = Path(cur) / fn
            if p.suffix.lower() not in exts and fn not in extra_filenames and not fn.endswith((".example", ".sample")):
                continue
            try:
                if p.stat().st_size > max_bytes:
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
