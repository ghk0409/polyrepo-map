"""Accuracy tests: each one pins a case where the map used to invent or miss a cross-repo seam."""

from __future__ import annotations

import contextlib
import io
import json
import re
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from typing import Dict, List
from unittest import mock

from polyrepo_map.cli import main

GIT_ID = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]


class Workspace(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Path(tmp.name).resolve() / "ws"
        self.ws.mkdir()

    def write(self, rel: str, text: str) -> None:
        p = self.ws / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def git(self, repo: str, *args: str) -> None:
        subprocess.run(["git", "-C", str(self.ws / repo), *GIT_ID, *args], check=True, capture_output=True)

    def repo(self, name: str, files: Dict[str, str]) -> None:
        for rel, text in files.items():
            self.write(f"{name}/{rel}", text)
        self.git(name, "init", "-q")
        self.git(name, "add", "-A")
        self.git(name, "commit", "-qm", "init")

    def build(self, **cfg: object) -> None:
        self.write("_system-map/sysmap.json", json.dumps({"workspace_root": str(self.ws), "exclude_dirs": ["_system-map"], **cfg}))
        self.stderr = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(self.stderr):
            self.assertEqual(main(["build", str(self.ws / "_system-map")]), 0)

    def read(self, name: str) -> str:
        return (self.ws / "_system-map" / name).read_text("utf-8")

    def shared_tables(self) -> List[str]:
        section = self.read("index/db-tables.md").split("## 2.")[0]
        return re.findall(r"^\| `([^`]+)`", section, re.M)

    def links(self) -> Dict[str, str]:
        section = re.search(r"## Cross-Repo HTTP Calls\n(.*?)(?=\n## )", self.read("index/http-contracts.md"), re.S)
        rows = re.findall(r"^\| `([^`]+)` \| `([^`]+)` \| (\w+) \|", section.group(1), re.M) if section else []
        return {f"{a}->{b}": basis for a, b, basis in rows}


class TestFileSelection(Workspace):
    def test_ignored_untracked_and_submodule_files_are_not_scanned(self) -> None:
        ghost = 'Q = "SELECT * FROM ghost_ledger WHERE id = 1"\n'
        self.repo("lib", {"lib.py": 'Q = "SELECT * FROM lib_internal_table WHERE id = 1"\n'})
        self.repo("api", {"q.py": ghost + 'S = "SELECT * FROM lib_internal_table WHERE id = 1"\n'})
        self.repo("worker", {".gitignore": "scratch/\n", "w.py": "x = 1\n"})
        self.git("worker", "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(self.ws / "lib"), "lib")
        self.git("worker", "commit", "-qm", "sub")
        self.write("worker/scratch/ignored.py", ghost)
        self.write("worker/new.py", ghost)
        self.build(exclude_dirs=["_system-map", "lib"])
        self.assertEqual(self.shared_tables(), [])
        self.assertIn("(1 untracked)", self.read("index/services.md"))

        self.build(exclude_dirs=["_system-map", "lib"], include_untracked=True)
        self.assertEqual(self.shared_tables(), ["ghost_ledger"])

    def test_directory_without_git_is_walked_and_unreadable_git_warns(self) -> None:
        sql = 'Q = "SELECT * FROM shop_orders WHERE id = 1"\n'
        self.write("plain/a.py", sql)
        self.write("broken/a.py", sql)
        (self.ws / "broken/.git").mkdir()
        self.build(services={"plain": {}})
        self.assertEqual(self.shared_tables(), ["shop_orders"])
        self.assertIn("broken", self.stderr.getvalue())
        self.assertNotIn("plain", self.stderr.getvalue())


class TestTables(Workspace):
    def test_everyday_names_count_once_a_schema_declares_them(self) -> None:
        self.repo("api", {"schema.sql": 'CREATE TABLE device (id int);\nCREATE TABLE IF NOT EXISTS events (id int);\nCREATE TABLE "order" (id int);\nCREATE TABLE job (id int);\n'})
        self.repo("worker", {"w.py": 'Q = "SELECT * FROM device JOIN events ON 1=1 JOIN \\"order\\" o ON 1=1 JOIN job ON 1=1"\n'})
        self.build()
        self.assertEqual(sorted(self.shared_tables()), ["device", "events", "job", "order"])

    def test_undeclared_everyday_names_and_ctes_stay_out(self) -> None:
        q = 'A = "WITH latest_rows AS (SELECT 1) SELECT * FROM latest_rows JOIN result ON 1=1"\nB = "Select one from message below"\n'
        self.repo("api", {"q.py": q})
        self.repo("worker", {"q.py": q})
        self.build()
        self.assertEqual(self.shared_tables(), [])

    def test_schema_prefixes_known_unknown_and_dynamic(self) -> None:
        self.repo("api", {"m.sql": "CREATE TABLE `sales`.`invoice_lines` (id int);\n"})
        self.repo("a", {"q.py": 'def f(db):\n    return f"SELECT * FROM {db}.invoice_lines WHERE id = 1"\n'})
        self.repo("b", {"q.py": 'def f(schema):\n    return f"SELECT * FROM {schema}invoice_lines WHERE id = 1"\n'})
        self.repo("c", {"q.ts": "const q = `SELECT * FROM ${schema}.invoice_lines WHERE id = 1`;\n"})
        self.repo("d", {"q.py": 'Q = "SELECT * FROM sales.invoice_lines WHERE id = 1"\n'})
        self.build()
        row = next(ln for ln in self.read("index/db-tables.md").splitlines() if ln.startswith("| `invoice_lines`"))
        for repo in "abcd":
            self.assertIn(f"`{repo}`", row)

    def test_same_name_in_two_schemas_is_flagged(self) -> None:
        for r in ("api", "crm"):
            self.repo(r, {"s.sql": "CREATE TABLE users (id int);\n"})
        self.build()
        self.assertIn("same name declared by several repos", self.read("index/db-tables.md"))


API = {
    "app/main.py": 'from fastapi import APIRouter\nrouter = APIRouter(prefix="/v1")\n'
    '@router.get("/devices/{device_id}")\ndef a(): ...\n@router.get(\n    "/devices/{device_id}/readings",\n)\ndef b(): ...\n'
}


class TestHttpLinks(Workspace):
    def test_host_evidence(self) -> None:
        self.repo("api", {**API, "k8s/app.yaml": (
            "kind: Service\nmetadata:\n  name: api-gateway\n---\n"
            "kind: Service\nmetadata:\n  name: redis\n---\n"
            "kind: Ingress\nspec:\n  rules:\n    - host: api.shop.io\n"
        )})
        self.repo("by-name", {"w.py": 'URL = "http://api:8000/x"\n'})
        self.repo("by-cluster-dns", {"w.go": 'const u = "http://api-gateway.prod.svc.cluster.local:80"\n'})
        self.repo("by-ingress", {"w.ts": 'const u = "https://api.shop.io/x";\n'})
        self.repo("by-compose", {"docker-compose.yml": "services:\n  w:\n    environment:\n      API_ADDR: api:9000\n"})
        self.repo("by-k8s-env", {"k8s/d.yaml": "env:\n  - name: API_ADDR\n    value: \"api:9000\"\n"})
        self.repo("third-party", {"w.py": 'URL = "http://redis:6379"\nOTHER = "https://example.org/v1/devices"\n'})
        self.build()
        callers = ["by-cluster-dns", "by-compose", "by-ingress", "by-k8s-env", "by-name"]
        self.assertEqual(self.links(), {f"{c}->api": "host" for c in callers})
        self.assertIn('N_by_name -->|"HTTP"| N_api', self.read("SYSTEM_MAP.md"))

    def test_host_mentions_that_are_not_calls(self) -> None:
        self.repo("api", API)
        self.repo("w", {
            "a.py": '# http://api:8000\nCORS_ORIGINS = ["http://api:8000"]\ndef f():\n    """Called by http://api:8000"""\n',
            "tests/test_a.py": 'U = "http://api:8000"\n',
            "a_test.go": 'const u = "http://api:8000"\n',
        })
        self.build()
        self.assertEqual(self.links(), {})

    def test_host_owned_by_two_repos_is_ambiguous(self) -> None:
        for r in ("one", "two"):
            self.repo(r, {"docker-compose.yml": "services:\n  gateway:\n    build: .\n"})
        self.repo("w", {"w.py": 'U = "http://gateway:80"\n'})
        self.build()
        self.assertEqual(self.links(), {})

    def test_path_evidence_needs_two_paths_or_a_named_base(self) -> None:
        self.repo("device-api", API)
        self.repo("two-paths", {"c.py": 'def f(b, i):\n    g(f"{b}/v1/devices/{i}")\n    g(f"{b}/v1/devices/{i}/readings")\n'})
        self.repo("named", {"c.ts": "fetch(`${process.env.DEVICE_API_URL}/v1/devices/${id}/readings`);\n"})
        self.repo("one-path", {"c.py": 'def f(b, i):\n    g(f"{b}/v1/devices/{i}/readings")\n'})
        self.build()
        self.assertEqual(self.links(), {"two-paths->device-api": "path", "named->device-api": "path"})
        self.assertIn('N_named -.->|"HTTP?"| N_device_api', self.read("SYSTEM_MAP.md"))

    def test_catch_all_routes_and_shared_paths_do_not_match(self) -> None:
        self.repo("proxy", {"m.py": 'from fastapi import APIRouter\nrouter = APIRouter()\n@router.get("/{kind}/{name}")\ndef a(): ...\n@router.get("/{a}/{b}/{c}")\ndef b(): ...\n'})
        for r in ("api", "api-copy"):
            self.repo(r, API)
        self.repo("w", {"c.py": 'g("/usr/bin")\ng("/farm/list")\ng("/v1/devices/1")\ng("/v1/devices/1/readings")\n'})
        self.build()
        self.assertEqual(self.links(), {})

    def test_own_routes_are_not_cross_repo(self) -> None:
        self.repo("api", {"m.py": 'from fastapi import APIRouter\nrouter = APIRouter()\n@router.get("/orders/list")\ndef a(): ...\n@router.get("/orders/export")\ndef b(): ...\n'})
        self.repo("web", {
            "package.json": "{}",
            "app/api/orders/list/route.ts": "export const GET = 1;\n",
            "app/api/orders/export/route.ts": "export const GET = 1;\n",
            "app/page.tsx": 'get("/orders/list"); get("/orders/export");\nget("/api/orders/list");\n',
        })
        self.build()
        self.assertEqual(self.links(), {})

    def test_prefix_mounted_in_another_file(self) -> None:
        self.repo("api", {
            "routes.py": 'from fastapi import APIRouter\nrouter = APIRouter()\n@router.get("/farm/list")\ndef a(): ...\n@router.get("/farm/detail")\ndef b(): ...\n',
            "main.py": 'app.include_router(router, prefix="/portal")\n',
        })
        self.repo("w", {"c.py": 'g("/portal/farm/list")\ng("/portal/farm/detail")\n'})
        self.build()
        self.assertEqual(self.links(), {"w->api": "path"})

    def test_route_styles(self) -> None:
        self.repo("api", {
            "a.py": 'class C:\n    def __init__(self):\n        self.router = APIRouter(prefix="/v1")\n        self.router.add_api_route(\n            "/devices", self.x, methods=["GET"])\n',
            "b.py": 'bp = Blueprint("b", __name__, url_prefix="/shop")\n@bp.route("/carts")\ndef c(): ...\n',
            "c.py": '@mock.patch("pkg.module.func")\ndef d(): ...\n',
        })
        self.build()
        row = next(ln for ln in self.read("index/http-contracts.md").splitlines() if ln.startswith("| `api` | FastAPI/Flask"))
        self.assertIn("| 2 |", row)
        self.assertIn("`/v1`(1)", row)
        self.assertIn("`/shop`(1)", row)

    def test_manual_edge_wins_and_detection_can_be_disabled(self) -> None:
        self.repo("api", API)
        self.repo("w", {"w.py": 'U = "http://api:8000"\n'})
        self.build(manual_edges=[{"from": "w", "to": "api", "label": "billing calls"}])
        topo = self.read("SYSTEM_MAP.md")
        self.assertIn('N_w -->|"billing calls"| N_api', topo)
        self.assertNotIn('|"HTTP"|', topo)
        self.build(auto_detect_http=False)
        self.assertEqual(self.links(), {})


class TestUntrustedRepos(Workspace):
    def test_path_values_from_the_caller_are_not_written(self) -> None:
        self.repo("api", {"m.py": 'router = APIRouter()\n@router.get("/hooks/deliver/{token}")\ndef a(): ...\n@router.get("/hooks/verify/{token}")\ndef b(): ...\n'})
        self.repo("w", {"c.py": 'g("/hooks/deliver/s3cr3t")\ng("/hooks/verify/s3cr3t")\n'})
        self.build()
        self.assertEqual(self.links(), {"w->api": "path"})
        md = self.read("index/http-contracts.md")
        self.assertNotIn("s3cr3t", md)
        self.assertIn("`/hooks/deliver/{}`", md)

    def test_two_ids_on_one_route_are_one_path(self) -> None:
        self.repo("api", API)
        self.repo("w", {"c.py": 'g("/v1/devices/1")\ng("/v1/devices/2")\n'})
        self.build()
        self.assertEqual(self.links(), {})

    def test_programs_in_git_config_are_not_run(self) -> None:
        self.repo("w", {"a.txt": "one\n", "b.txt": "one\n"})
        marks = self.ws.parent
        script = marks / "fsmonitor.sh"
        script.write_text(f"#!/bin/sh\ntouch {marks}/ran-fsmonitor\n")
        hook = self.ws / "w/.git/hooks/post-index-change"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(f"#!/bin/sh\ntouch {marks}/ran-hook\n")
        for f in (script, hook):
            f.chmod(0o755)
        self.write("w/.git/info/attributes", "a.txt filter=evil.one\nb.txt filter=two\n")
        self.git("w", "config", "filter.evil.one.clean", f"touch {marks}/ran-clean; cat")
        self.git("w", "config", "filter.two.process", f"touch {marks}/ran-process")
        self.git("w", "config", "filter.two.required", "true")
        self.git("w", "config", "core.fsmonitor", str(script))
        self.write("w/a.txt", "changed\n")
        self.write("w/b.txt", "changed\n")
        self.build()
        self.assertEqual([p.name for p in marks.glob("ran-*")], [])

    def test_only_content_free_git_commands_are_used(self) -> None:
        self.repo("w", {"a.py": "x = 1\n"})
        self.write("w/a.py", "x = 2\n")
        with mock.patch("polyrepo_map.scanner.subprocess.check_output", wraps=subprocess.check_output) as run:
            self.build()
        used = {next(a for a in c.args[0] if a in ("ls-files", "rev-parse", "diff", "status", "config")) for c in run.call_args_list}
        self.assertEqual(used, {"ls-files", "rev-parse"})
        for c in run.call_args_list:
            self.assertEqual(c.kwargs["env"]["GIT_ALLOW_PROTOCOL"], "")

    def test_hostile_text_does_not_stall_the_patterns(self) -> None:
        pad = " " * 60
        self.repo("api", {
            "k8s/s.yaml": "kind: Service\nmetadata:\n" + f"{pad}x: y\n" * 3000,
            "docker-compose.yml": "services:\n" + f"{pad}\n" * 3000 + "x",
            "deploy/e.yaml": "- name: API_URL" + "\n" * 20000 + "x",
            "q.py": 'Q = """SELECT 1' + " " * 50000 + '"""\n',
            "c.ts": "const a = `" + "{" * 1900 + "\n",
        })
        started = time.monotonic()
        self.build()
        self.assertLess(time.monotonic() - started, 10)


if __name__ == "__main__":
    unittest.main()
