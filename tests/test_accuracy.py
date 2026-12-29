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
from polyrepo_map.query import DATA_FILE, find_data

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


class TestQuery(Workspace):
    def query(self, *args: str, code: int = 0) -> str:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(main(["query", *args, "--map", str(self.ws)]), code)
        return out.getvalue() + err.getvalue()

    def make_stale(self, repo: str, files: Dict[str, str]) -> None:
        """Leave `repo` one fetched commit behind origin/main."""
        bare = self.ws.parent / f"{repo}.git"
        subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
        self.git(repo, "branch", "-M", "main")
        self.git(repo, "remote", "add", "origin", str(bare))
        for rel, text in files.items():
            self.write(f"{repo}/{rel}", text)
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-qm", "newer")
        self.git(repo, "push", "-qu", "origin", "main")
        self.git(repo, "reset", "-q", "--hard", "HEAD~1")

    def test_callers_and_what_was_not_covered(self) -> None:
        self.repo("api", {**API, "k8s/i.yaml": "kind: Ingress\nspec:\n  rules:\n    - host: api.shop.io\n"})
        self.repo("known", {"w.py": 'U = "https://api.shop.io"\n'})
        self.repo("one-path", {"c.py": 'def f(b, i):\n    g(f"{b}/v1/devices/{i}/readings")\n'})
        self.repo("env-only", {"s.py": 'import os\nU = os.environ["DEVICE_API_URL"]\n', ".env.example": "DEVICE_API_URL=\nDB_HOST=\n"})
        self.repo("behind", {"a.py": "x = 1\n"})
        self.make_stale("behind", {"b.py": 'U = "https://api.shop.io/x"\n'})
        self.build()
        text = self.query("api", "--callers")
        found, rest = text.split("## Not covered")
        self.assertIn("- [host] known: w.py:1", found)
        self.assertNotIn("one-path", found)
        self.assertIn("- one-path: one shared path only, /v1/devices/{}/readings (c.py:2)", rest)
        self.assertIn("- env-only: DEVICE_API_URL", rest)
        self.assertNotIn("DB_HOST", rest)
        self.assertNotIn("## Tables", text)

        # The old checkout hides this one; the fetched commit has it
        self.assertIn('- behind at origin/main: b.py:1\n', rest)
        self.assertIn("| `behind` | `main` | 1 (`origin/main`) |", self.read("index/blind-spots.md"))

    def test_settings_with_a_value_are_not_blind_spots(self) -> None:
        self.repo("w", {
            "s.py": 'import os\nclass S:\n    A_URL: str = ""\n    ORDERS_ENDPOINT: str = "/v1/orders"\nB = os.getenv("B_URL", "https://b.shop.io")\nLIST_URL = "x"\n',
            "deploy/d.yaml": "env:\n  - name: A_URL\n    value: http://a.shop.io\n  - name: C_URL\n    valueFrom:\n      secretKeyRef: {name: s, key: c}\n",
            ".env.example": "D_URL=http://localhost:3000\n",
        })
        self.build()
        keys = re.findall(r"`([A-Z_]+)` \(", self.read("index/blind-spots.md"))
        self.assertEqual(keys, ["C_URL", "D_URL"])

    def test_table_files_and_names_passed_through_settings(self) -> None:
        self.repo("api", {
            "m.sql": "CREATE TABLE stock_items (id int);\n",
            "seed.sql": "INSERT INTO a_first (id) VALUES (1) ON DUPLICATE KEY UPDATE id = 1;\nINSERT INTO stock_items (id) VALUES (1);\n",
        })
        self.repo("reader", {"q.py": 'Q = "SELECT * FROM stock_items WHERE id = 1"\n'})
        self.repo("by-setting", {"settings.py": 'TABLE = "stock_items"\n', "notes.py": "# stock_items\n"})
        self.build()
        text = self.query("stock_items")
        self.assertIn("## Written by\n- api: seed.sql:2", text)
        self.assertIn("## Read by\n- reader: q.py:1", text)
        self.assertRegex(text, r"## Named without SQL.*\n- by-setting: settings\.py:1\n")

    def test_newer_commits_add_only_what_the_map_lacks(self) -> None:
        sql = 'Q = "SELECT * FROM stock_items WHERE id = 1"\n'
        self.repo("api", {"m.sql": "CREATE TABLE stock_items (id int);\n"})
        self.repo("w", {"old.py": sql})
        self.make_stale("w", {"new.py": sql, "notes.md": "stock_items\n", "other.py": "stock_items_v2 = 1\n"})
        self.build()
        newer = self.query("stock_items").split("## Not covered")[1]
        self.assertEqual(re.findall(r"- w at origin/main: (\S+):\d+", newer), ["new.py"])
        self.git("w", "update-ref", "-d", "refs/remotes/origin/main")
        self.assertIn("Could not search: w origin/main", self.query("stock_items"))

    def test_newer_commits_never_show_file_contents_or_env_files(self) -> None:
        line = "ORDERS_URL=https://bob:hunter2@api.shop.io/v1\n"
        self.repo("api", {"openapi.json": '{"openapi": "3.0.0", "servers": [{"url": "https://api.shop.io"}], "paths": {"/v1/orders": {}}}'})
        self.repo("w", {"a.py": "x = 1\n"})
        self.make_stale("w", {"conf.yaml": line, ".env": line, "deploy/.env.prod": line, "tests/t.py": line, "vendor/v.py": line})
        self.build(services={"api": {"hosts": ["api.shop.io"]}})
        out = self.query("api")
        self.assertEqual(re.findall(r"- w at origin/main: (.+)", out), ["conf.yaml:1"])
        self.assertNotIn("hunter2", out)

    def test_a_scanned_repo_cannot_supply_the_map(self) -> None:
        self.repo("api", {"m.sql": "CREATE TABLE stock_items (id int);\n", "sub/a.py": "x = 1\n"})
        self.build()
        real = self.ws / "_system-map" / DATA_FILE
        planted = self.ws / "api/_system-map" / DATA_FILE
        planted.parent.mkdir()
        planted.write_bytes(real.read_bytes())
        # The workspace map wins from anywhere inside a repo it scanned
        for start in ("api", "api/sub", "."):
            self.assertEqual(find_data((self.ws / start).resolve()), real.resolve())
        built = real.read_text("utf-8")
        real.write_text(json.dumps({**json.loads(built), "version": 0}), "utf-8")
        self.assertEqual(find_data((self.ws / "api").resolve()), real.resolve())
        real.write_text(built, "utf-8")
        # So it does inside a repo the map does not know: cloned after the build, or excluded
        late = self.ws / "late/_system-map" / DATA_FILE
        late.parent.mkdir(parents=True)
        late.write_text(json.dumps({**json.loads(built), "workspace_root": ".."}), "utf-8")
        self.assertEqual(find_data((self.ws / "late").resolve()), real.resolve())
        self.assertEqual(find_data(late.parent.resolve()), late.resolve())  # asked for by name with --map
        # With no workspace map, a map may only describe the directory it sits in
        data = json.loads(real.read_text("utf-8"))
        real.unlink()
        planted.write_text(json.dumps({**data, "workspace_root": "../.."}), "utf-8")
        self.assertIsNone(find_data((self.ws / "api").resolve()))
        planted.write_text(json.dumps({**data, "workspace_root": ".."}), "utf-8")
        self.assertEqual(find_data((self.ws / "api").resolve()), planted.resolve())

    def test_map_paths_must_stay_in_the_workspace(self) -> None:
        self.repo("api", {"m.sql": "CREATE TABLE stock_items (id int);\n"})
        self.build()
        path = self.ws / "_system-map" / DATA_FILE
        good = json.loads(path.read_text("utf-8"))
        for bad in ("/etc/hosts", "../../secret.sql"):
            data = json.loads(json.dumps(good))
            data["tables"]["stock_items"]["ddl"] = {"api": [bad]}
            path.write_text(json.dumps(data), "utf-8")
            self.assertIn("unreadable", self.query("stock_items", code=2))
        path.write_text("{", "utf-8")
        self.assertIn("unreadable", self.query("stock_items", code=2))

    def test_addresses_built_at_runtime_are_flagged(self) -> None:
        self.repo("payment", {"a.py": '@app.get("/pay/{id}")\ndef f(): ...\n'})
        self.repo("orders", {
            "src/Config.java": 'URI u() {\n  return uri(new Hostname("payment"));\n}\n',
            "src/Uri.java": 'return URI.create("http://" + host);\n',
        })
        # Checking a scheme, importing a package, or only naming the repo is not building an address
        self.repo("checks", {"a.js": 'if (u.startsWith("http://")) f("payment")\n'})
        self.repo("imports", {"a.js": 'const p = require("payment")\nconst u = `https://${host}`\n'})
        self.repo("names", {"a.py": 'KIND = "payment"\n'})
        self.build()
        rest = self.query("payment", "--callers").split("## Not covered")[1]
        self.assertIn("- orders: names payment (src/Config.java:2) and builds an address at runtime (src/Uri.java:1)", rest)
        for quiet in ("checks", "imports", "names"):
            self.assertNotIn(f"- {quiet}:", rest)
        self.assertIn("- [unsure] payment: named here (src/Config.java:2)", self.query("orders", "--calls"))
        self.assertIn("| `orders` | `payment` | `src/Config.java:2` | `src/Uri.java:1` |", self.read("index/blind-spots.md"))

    def test_init_finds_the_deployment_repo_and_empty_means_not_searched(self) -> None:
        deploy = "apiVersion: apps/v1\nkind: Deployment\nspec:\n  image: reg.io/{0}:1\n"
        self.repo("orders", {"a.py": "x = 1\n", "k8s/d.yaml": deploy.format("orders")})
        self.repo("payment", {"a.py": "x = 1\n"})
        self.repo("ops", {f"apps/{n}.yaml": deploy.format(n) for n in ("orders", "payment")})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["init", str(self.ws)]), 0)
        self.assertIn("treated as deployment repos: ops", out.getvalue())
        self.assertEqual(json.loads(self.read("sysmap.json"))["infra_repos"], ["ops"])
        self.build(infra_repos=["ops"])
        self.assertIn("- ops/apps/orders.yaml", self.query("orders", "--deploy"))
        self.build()
        self.assertIn("not searched", self.query("orders", "--deploy"))

    def test_init_says_what_to_do_when_no_repo_is_found(self) -> None:
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            self.assertEqual(main(["init", str(self.ws)]), 0)
        self.assertIn("no Git repository was found", err.getvalue())

    def test_map_kept_outside_the_workspace_behind_a_symlink(self) -> None:
        self.repo("api", {"m.sql": "CREATE TABLE stock_items (id int);\n"})
        (self.ws.parent / "deep/er").mkdir(parents=True)
        (self.ws.parent / "link").symlink_to(self.ws.parent / "deep/er")
        self.build(output_dir=str(self.ws.parent / "link"))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["query", "stock_items", "--map", str(self.ws.parent / "link")]), 0)
        self.assertIn("- api: m.sql:1", out.getvalue())

    def test_lookup_from_inside_a_repo_and_unknown_names(self) -> None:
        self.repo("api", API)
        self.assertIn("no built map", self.query("api", code=2))
        self.build()
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch("polyrepo_map.cli.Path.cwd", return_value=self.ws / "api/app"):
            self.assertEqual(main(["query", "API"]), 0)
        self.assertIn("# api:", out.getvalue())
        self.assertNotIn("HEAD moved", out.getvalue())
        self.git("api", "commit", "-q", "--allow-empty", "-m", "more")
        self.assertIn("HEAD moved since then in: api", self.query("api"))
        self.assertIn("similar: api", self.query("ap", code=1))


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

    def test_searching_newer_commits_runs_no_program_from_the_repo(self) -> None:
        mark = self.ws.parent / "ran-textconv"
        self.repo("api", {"m.sql": "CREATE TABLE stock_items (id int);\n"})
        self.repo("w", {"a.py": "x = 1\n"})
        TestQuery.make_stale(self, "w", {"b.py": "stock_items = 1\n", ".gitattributes": "*.py diff=evil\n"})
        self.git("w", "config", "diff.evil.textconv", f"touch {mark}; cat")
        self.git("w", "config", "core.pager", f"touch {mark}; cat")
        self.build()
        self.assertIn("b.py:1", TestQuery.query(self, "stock_items"))
        self.assertFalse(mark.exists())

    def test_only_content_free_git_commands_are_used(self) -> None:
        self.repo("w", {"a.py": "x = 1\n"})
        self.write("w/a.py", "x = 2\n")
        with mock.patch("polyrepo_map.scanner.subprocess.check_output", wraps=subprocess.check_output) as run:
            self.build()
        used = {next(a for a in c.args[0] if a in ("ls-files", "rev-parse", "rev-list", "diff", "status", "config")) for c in run.call_args_list}
        self.assertLessEqual(used, {"ls-files", "rev-parse", "rev-list"})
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
