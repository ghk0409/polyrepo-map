"""Unit tests using synthetic multi-repo fixtures (no private/org data)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from polyrepo_map.cli import main


class TestPolyrepoMap(unittest.TestCase):
    def test_synthetic_microservices_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "shop"
            ws.mkdir()

            # 1. Backend API (FastAPI + OpenAPI + SQL + Event producer)
            api = ws / "order-api"
            (api / "app").mkdir(parents=True)
            (api / ".git").mkdir()
            (api / "README.md").write_text("# Order API\n", encoding="utf-8")
            (api / "openapi.json").write_text(
                json.dumps({
                    "openapi": "3.1.0",
                    "info": {"title": "Order API", "version": "1.0.0"},
                    "paths": {"/api/v1/orders": {"get": {}}, "/api/v1/orders/{id}": {"get": {}}},
                }),
                encoding="utf-8",
            )
            (api / "app/main.py").write_text(
                'import psycopg\n'
                'from fastapi import APIRouter\n'
                'router = APIRouter(prefix="/api/v1/orders")\n'
                'EVENT_TYPE = "order.created"\n'
                '@router.get("/")\n'
                'def list_orders():\n'
                '    sql = "SELECT id FROM shop_orders WHERE status = \'OPEN\'"\n'
                '    ins = "INSERT INTO order_outbox (event_type) VALUES (%s)"\n'
                '    return sql, ins\n',
                encoding="utf-8",
            )
            # Secret .env that must NEVER be leaked
            (api / ".env").write_text("SECRET_TOKEN=dummy_secret_value_for_test_only\n", encoding="utf-8")

            # 2. Worker (Event consumer + shared DB table)
            worker = ws / "order-worker"
            (worker / "app/handlers").mkdir(parents=True)
            (worker / ".git").mkdir()
            (worker / "app/handlers/order_created.py").write_text(
                'import psycopg\n'
                'EVENT_TYPE = "order.created"\n'
                'EVENT_VERSION = 1\n'
                'def handle():\n'
                '    sql = "SELECT * FROM shop_orders JOIN order_outbox ON 1=1"\n'
                '    return sql\n',
                encoding="utf-8",
            )

            # 3. Frontend (Next.js proxy + scoped npm package)
            web = ws / "shop-web"
            (web / "src/app/api/orders").mkdir(parents=True)
            (web / ".git").mkdir()
            (web / "package.json").write_text(
                json.dumps({"dependencies": {"@shop/ui": "1.2.0"}}),
                encoding="utf-8",
            )
            (web / "src/app/api/orders/route.ts").write_text(
                'const url = process.env.ORDER_API_BASE_URL + "/api/v1/orders";\n',
                encoding="utf-8",
            )

            # 4. Central GitOps infra repo
            infra = ws / "shop-infra"
            (infra / "k8s/apps").mkdir(parents=True)
            (infra / "host").mkdir(parents=True)
            (infra / ".git").mkdir()
            (infra / "k8s/apps/order-api.yaml").write_text(
                "kind: Deployment\nspec:\n  containers:\n  - image: registry.shop.internal/order-api:v1\n",
                encoding="utf-8",
            )
            (infra / "host/Caddyfile").write_text(
                "api.shop.internal {\n    reverse_proxy order-api:8000\n}\n",
                encoding="utf-8",
            )

            # Config
            out_dir = ws / "_system-map"
            out_dir.mkdir()
            cfg = {
                "name": "Shop",
                "workspace_root": str(ws),
                "output_dir": str(out_dir),
                "exclude_dirs": ["_system-map"],
                "internal_domains": ["shop.internal"],
                "infra_repos": ["shop-infra"],
                "groups": [
                    {"id": "backend", "title": "Backend"},
                    {"id": "frontend", "title": "Frontend"},
                    {"id": "infra", "title": "Infra"},
                ],
                "services": {
                    "order-api": {"group": "backend", "role": "Order API", "status": "active"},
                    "order-worker": {"group": "backend", "role": "Order Worker", "status": "active"},
                    "shop-web": {"group": "frontend", "role": "Shop Web", "status": "active"},
                    "shop-infra": {"group": "infra", "role": "Shop Infra", "status": "infra"},
                },
                "event_rules": [
                    {
                        "name": "Order Outbox",
                        "consumer_repo": "order-worker",
                        "handler_dir": "app/handlers",
                    }
                ],
                "package_rules": {"npm_scopes": ["@shop/"]},
                "manual_edges": [{"from": "shop-web", "to": "order-api", "label": "HTTP"}],
            }
            cfg_path = out_dir / "sysmap.json"
            cfg_path.write_text(json.dumps(cfg), encoding="utf-8")

            rc = main(["build", str(cfg_path)])
            self.assertEqual(rc, 0)

            sys_map = (out_dir / "SYSTEM_MAP.md").read_text("utf-8")
            self.assertIn("flowchart LR", sys_map)
            self.assertIn("order-api", sys_map)
            self.assertNotIn("dummy_secret_value_for_test_only", sys_map)

            db_md = (out_dir / "index/db-tables.md").read_text("utf-8")
            self.assertIn("`shop_orders`", db_md)
            self.assertIn("`order_outbox`", db_md)

            ev_md = (out_dir / "index/event-contracts.md").read_text("utf-8")
            self.assertIn("`order.created`", ev_md)
            self.assertIn("Matched", ev_md)

            http_md = (out_dir / "index/http-contracts.md").read_text("utf-8")
            self.assertIn("Order API", http_md)
            self.assertIn("/api/orders", http_md)

            infra_md = (out_dir / "index/infra-deployments.md").read_text("utf-8")
            self.assertIn("api.shop.internal", infra_md)
            self.assertIn("`order-api`", infra_md)

            pkg_md = (out_dir / "index/packages.md").read_text("utf-8")
            self.assertIn("`@shop/ui`", pkg_md)

    def test_acme_example_nestjs_spring_prisma_kafka_grpc(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        cfg_path = repo_root / "examples/acme-commerce/_system-map/sysmap.json"
        rc = main(["build", str(cfg_path), "--refresh-cmd", "polyrepo-map build examples/acme-commerce/_system-map/sysmap.json"])
        self.assertEqual(rc, 0)

        out_dir = cfg_path.parent
        http_md = (out_dir / "index/http-contracts.md").read_text("utf-8")
        self.assertIn("NestJS", http_md)
        self.assertIn("Spring", http_md)
        self.assertIn("OrderService", http_md)
        self.assertIn("Acme Orders API", http_md)

        db_md = (out_dir / "index/db-tables.md").read_text("utf-8")
        self.assertIn("`commerce_orders`", db_md)
        self.assertIn("orders-nestjs", db_md)
        self.assertIn("billing-spring", db_md)

        ev_md = (out_dir / "index/event-contracts.md").read_text("utf-8")
        self.assertIn("`order.created`", ev_md)
        self.assertIn("`order-emails`", ev_md)
        self.assertIn("BullMQ", ev_md)

        infra_md = (out_dir / "index/infra-deployments.md").read_text("utf-8")
        self.assertIn("api.acme.internal", infra_md)
        self.assertIn("`orders-nestjs`", infra_md)
        self.assertIn("`billing-spring`", infra_md)

    def test_install_skill_custom_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc = main(["install-skill", "--dir", tmp])
            self.assertEqual(rc, 0)
            installed = Path(tmp) / "polyrepo-map/SKILL.md"
            self.assertTrue(installed.is_file())
            self.assertIn("name: polyrepo-map", installed.read_text("utf-8"))


if __name__ == "__main__":
    unittest.main()
