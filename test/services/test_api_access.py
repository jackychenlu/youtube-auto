import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from app import asgi
from app.config import config
from app.controllers import base

TASKS_URL = "/api/v1/tasks"


def _client(host="127.0.0.1", base_url="http://127.0.0.1:8080"):
    return TestClient(asgi.app, base_url=base_url, client=(host, 50000))


class TestApiAccess(unittest.TestCase):
    def setUp(self):
        app_config = patch.dict(config.app, {"api_key": ""})
        app_config.start()
        self.addCleanup(app_config.stop)

    def test_every_api_route_checks_access(self):
        routes = [
            route
            for route in asgi.app.routes
            if getattr(route, "path", "").startswith("/api/v1")
        ]

        self.assertTrue(routes)
        for route in routes:
            with self.subTest(path=route.path, methods=route.methods):
                calls = [dependency.call for dependency in route.dependant.dependencies]
                self.assertIn(base.verify_token, calls)

    def test_configured_key_is_required(self):
        config.app["api_key"] = "test-key"

        for host in ("127.0.0.1", "192.0.2.10"):
            with self.subTest(host=host):
                client = _client(host)
                self.assertEqual(client.get(TASKS_URL).status_code, 401)
                self.assertEqual(
                    client.get(TASKS_URL, headers={"X-API-Key": "wrong"}).status_code,
                    401,
                )
                self.assertEqual(
                    client.get(TASKS_URL, headers={"X-API-Key": "test-key"}).status_code,
                    200,
                )

    def test_llm_routes_require_key_before_calling_provider(self):
        config.app["api_key"] = "test-key"
        body = {"video_subject": "test"}

        with patch("app.services.llm.generate_script", return_value="ok") as generate:
            rejected = _client().post("/api/v1/scripts", json=body)
            self.assertEqual(rejected.status_code, 401)
            generate.assert_not_called()

            accepted = _client().post(
                "/api/v1/scripts", json=body, headers={"X-API-Key": "test-key"}
            )
            self.assertEqual(accepted.status_code, 200)
            generate.assert_called_once()

    def test_without_key_only_local_requests_are_accepted(self):
        cases = [
            ("ipv4", "127.0.0.1", "http://127.0.0.1:8080", {}, 200),
            ("localhost", "127.0.0.1", "http://localhost:8080", {}, 200),
            # TestClient 無法解析 IPv6 的 base_url，改用 Host 標頭指定。
            ("ipv6", "::1", "http://127.0.0.1:8080", {"Host": "[::1]:8080"}, 200),
            ("local page", "127.0.0.1", "http://localhost:8080",
             {"Origin": "http://localhost:3000"}, 200),
            ("other device", "192.0.2.10", "http://127.0.0.1:8080", {}, 401),
            ("empty key", "192.0.2.10", "http://127.0.0.1:8080", {"X-API-Key": ""}, 401),
            ("other host name", "127.0.0.1", "http://example.com", {}, 401),
            ("other site", "127.0.0.1", "http://127.0.0.1:8080",
             {"Origin": "https://example.com"}, 401),
            ("opaque origin", "127.0.0.1", "http://127.0.0.1:8080",
             {"Origin": "null"}, 401),
        ]
        for name, host, base_url, headers, expected in cases:
            with self.subTest(name):
                response = _client(host, base_url).get(TASKS_URL, headers=headers)
                self.assertEqual(response.status_code, expected)

    def test_docs_describe_the_key_header(self):
        schemes = asgi.app.openapi()["components"]["securitySchemes"]
        self.assertIn("X-API-Key", [scheme.get("name") for scheme in schemes.values()])


class TestApiDefaults(unittest.TestCase):
    def test_cross_origin_access_is_opt_in(self):
        with patch.dict(os.environ):
            os.environ.pop("CORS_ALLOWED_ORIGINS", None)
            self.assertEqual(asgi.get_cors_origins(), [])

            os.environ["CORS_ALLOWED_ORIGINS"] = "https://a.example, https://b.example,"
            self.assertEqual(
                asgi.get_cors_origins(), ["https://a.example", "https://b.example"]
            )

    def test_listen_host_defaults_to_loopback(self):
        with patch.dict(os.environ):
            os.environ.pop("MPT_API_HOST", None)
            self.assertEqual(config.get_listen_host({}), "127.0.0.1")
            self.assertEqual(
                config.get_listen_host({"listen_host": "192.0.2.10"}), "192.0.2.10"
            )

            os.environ["MPT_API_HOST"] = "0.0.0.0"
            self.assertEqual(config.get_listen_host({}), "0.0.0.0")


if __name__ == "__main__":
    unittest.main()
