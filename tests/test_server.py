import http.client
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

from gateway.server import App, Handler


class FakeClashController:
    def snapshot(self, group=None):
        selected_group = group or "手动切换"
        return {
            "available": True,
            "primary": {"name": "节点选择", "now": selected_group},
            "selected_group": {"name": selected_group, "now": "东京 A", "count": 1, "active": True},
            "groups": [{"name": selected_group, "now": "东京 A", "count": 1}],
            "nodes": [{"name": "东京 A", "type": "Trojan", "alive": True, "delay": 66, "selected": True}],
        }

    def test_group(self, group):
        return {"group": group, "delays": {"东京 A": 64}, "tested": 1, "total": 1}

    def select(self, group, node, activate=True):
        result = self.snapshot(group)
        result.update({"activated": activate, "message": f"已切换到 {node}"})
        return result


class FakeSubscriptionImporter:
    def __init__(self):
        self.last_url = None

    def import_url(self, url):
        self.last_url = url
        return {"message": "订阅已更新", "updated_at": 1}


class FakeNetworkOverview:
    def snapshot(self):
        return {
            "generated_at": 1,
            "tailscale": {"installed": True, "online": True, "ip": "100.64.0.5"},
            "adguard": {"installed": True, "running": True, "queries": 12, "blocked": 3},
            "traffic": {"available": True, "devices": [{"ip": "192.168.1.10"}]},
        }


class ServerApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        root = Path(cls.temp.name)
        cls.app = App(str(root / "state.json"), str(root / "sing-box.json"), "api-test-password", False)
        cls.app.clash = FakeClashController()
        cls.app.subscription = FakeSubscriptionImporter()
        cls.app.network = FakeNetworkOverview()
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.server.daemon_threads = True
        cls.server.app = cls.app
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)
        cls.temp.cleanup()

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        encoded = json.dumps(body).encode() if body is not None else None
        request_headers = {"Content-Type": "application/json", **(headers or {})}
        connection.request(method, path, body=encoded, headers=request_headers)
        response = connection.getresponse()
        data = json.loads(response.read())
        response_headers = dict(response.getheaders())
        connection.close()
        return response.status, data, response_headers

    def raw_request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        data = response.read()
        response_headers = dict(response.getheaders())
        status = response.status
        connection.close()
        return status, data, response_headers

    def login(self):
        status, data, headers = self.request("POST", "/api/login", {"password": "api-test-password"})
        self.assertEqual(status, 200)
        return headers["Set-Cookie"].split(";", 1)[0], data["csrf"]

    def test_catalog_requires_auth_and_returns_full_defaults(self):
        status, _, _ = self.request("GET", "/api/catalog")
        self.assertEqual(status, 401)
        cookie, _ = self.login()
        status, data, _ = self.request("GET", "/api/catalog", headers={"Cookie": cookie})
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(data["catalog"]["direct_domains"]), 80)
        self.assertGreaterEqual(len(data["catalog"]["proxy_domains"]), 70)

    def test_mutation_requires_csrf(self):
        cookie, _ = self.login()
        status, _, _ = self.request("POST", "/api/service", {"action": "restart"}, {"Cookie": cookie})
        self.assertEqual(status, 403)

    def test_nodes_api_requires_auth_and_supports_test_and_switch(self):
        status, _, _ = self.request("GET", "/api/nodes")
        self.assertEqual(status, 401)
        cookie, csrf = self.login()
        headers = {"Cookie": cookie}
        status, data, _ = self.request("GET", "/api/nodes?group=%E6%89%8B%E5%8A%A8%E5%88%87%E6%8D%A2", headers=headers)
        self.assertEqual(status, 200)
        self.assertEqual(data["selected_group"]["name"], "手动切换")
        headers["X-CSRF-Token"] = csrf
        status, data, _ = self.request("POST", "/api/nodes/test", {"group": "手动切换"}, headers)
        self.assertEqual(status, 200)
        self.assertEqual(data["delays"]["东京 A"], 64)
        status, data, _ = self.request(
            "POST", "/api/nodes/select", {"group": "手动切换", "node": "东京 A", "activate": True}, headers,
        )
        self.assertEqual(status, 200)
        self.assertTrue(data["activated"])

    def test_network_api_requires_auth_and_returns_integrations(self):
        status, _, _ = self.request("GET", "/api/network")
        self.assertEqual(status, 401)
        cookie, _ = self.login()
        status, data, _ = self.request("GET", "/api/network", headers={"Cookie": cookie})
        self.assertEqual(status, 200)
        self.assertTrue(data["tailscale"]["online"])
        self.assertEqual(data["adguard"]["blocked"], 3)
        self.assertEqual(data["traffic"]["devices"][0]["ip"], "192.168.1.10")

    def test_subscription_import_requires_csrf_and_never_echoes_url(self):
        secret_url = "https://airport.example/api/subscribe?token=top-secret"
        cookie, csrf = self.login()
        status, _, _ = self.request(
            "POST", "/api/nodes/subscription", {"url": secret_url}, {"Cookie": cookie},
        )
        self.assertEqual(status, 403)
        status, data, _ = self.request(
            "POST", "/api/nodes/subscription", {"url": secret_url},
            {"Cookie": cookie, "X-CSRF-Token": csrf},
        )
        self.assertEqual(status, 200)
        self.assertEqual(self.app.subscription.last_url, secret_url)
        self.assertNotIn("top-secret", json.dumps(data))
        self.assertEqual(data["node_count"], 1)

    def test_security_headers_are_present(self):
        status, _, headers = self.request("GET", "/api/session")
        self.assertEqual(status, 401)
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        self.assertEqual(headers["Cross-Origin-Opener-Policy"], "same-origin")
        self.assertEqual(headers["Cross-Origin-Resource-Policy"], "same-origin")
        self.assertIn("require-trusted-types-for", headers["Content-Security-Policy"])
        self.assertEqual(headers["X-Permitted-Cross-Domain-Policies"], "none")

    def test_mutations_require_json_and_same_origin(self):
        status, _, _ = self.raw_request("POST", "/api/login", b"{}", {"Content-Type": "text/plain"})
        self.assertEqual(status, 415)
        status, _, _ = self.raw_request(
            "POST", "/api/login", b"{}",
            {"Content-Type": "application/json", "Origin": "https://evil.example"},
        )
        self.assertEqual(status, 403)

    def test_static_assets_are_gzipped_and_revalidated(self):
        status, data, headers = self.raw_request("GET", "/styles.css", headers={"Accept-Encoding": "gzip"})
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Encoding"], "gzip")
        self.assertLess(len(data), 14_000)
        etag = headers["ETag"]
        status, data, _ = self.raw_request("GET", "/styles.css", headers={"If-None-Match": etag})
        self.assertEqual(status, 304)
        self.assertEqual(data, b"")

    def test_local_brand_font_is_served_without_runtime_cdn(self):
        status, data, headers = self.raw_request("GET", "/fonts/MonaSans.woff2", headers={"Accept-Encoding": "gzip"})
        self.assertEqual(status, 200)
        self.assertGreater(len(data), 100_000)
        self.assertNotIn("Content-Encoding", headers)
        self.assertIn(headers["Content-Type"], {"font/woff2", "application/octet-stream"})

    def test_unsupported_methods_and_traversal_denied(self):
        status, _, _ = self.raw_request("TRACE", "/")
        self.assertEqual(status, 405)
        status, _, _ = self.raw_request("GET", "/../app.py")
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
