import hashlib
import http.client
import json
import socket
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import gateway.server as server_module
from gateway.auth import ITERATIONS, verify_password
from gateway.config import REDACTED_VALUE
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
            "wifi": {"available": True, "active": True, "ssid": "QiLiu-5G", "clients": 1, "mode": "smart"},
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

    def raw_socket_status(self, request: bytes):
        with socket.create_connection(("127.0.0.1", self.server.server_port), timeout=5) as connection:
            connection.sendall(request)
            response = connection.makefile("rb")
            status_line = response.readline().decode("ascii", errors="replace")
        return int(status_line.split()[1])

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

    def test_wifi_mode_switch_is_persistent_and_requires_configured_interface(self):
        original = self.app.store.load()
        cookie, csrf = self.login()
        headers = {"Cookie": cookie, "X-CSRF-Token": csrf}
        try:
            status, data, _ = self.request("POST", "/api/service", {"action": "wifi-direct"}, headers)
            self.assertEqual(status, 400)
            self.assertFalse(data["ok"])
            configured = self.app.store.load()
            configured["gateway"]["wifi_interface"] = "hg-wifi0"
            self.app.store.save(configured)
            status, data, _ = self.request("POST", "/api/service", {"action": "wifi-direct"}, headers)
            self.assertEqual(status, 200)
            self.assertEqual(data["mode"], "direct")
            self.assertEqual(self.app.store.load()["gateway"]["wifi_mode"], "direct")
        finally:
            self.app.store.save(original)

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
        self.assertEqual(data["wifi"]["ssid"], "QiLiu-5G")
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

    def test_config_and_preview_recursively_redact_secrets(self):
        original = self.app.store.load()
        configured = self.app.store.load()
        configured["proxy"].update({
            "password": "node-secret",
            "uuid": "123e4567-e89b-12d3-a456-426614174000",
            "advanced": {"transport": {"token": "nested-secret"}},
        })
        self.app.store.save(configured)
        self.app.sessions.clear()
        try:
            cookie, _ = self.login()
            status, data, _ = self.request("GET", "/api/config", headers={"Cookie": cookie})
            self.assertEqual(status, 200)
            self.assertEqual(data["config"]["proxy"]["password"], REDACTED_VALUE)
            self.assertEqual(data["config"]["proxy"]["uuid"], REDACTED_VALUE)
            self.assertEqual(data["config"]["proxy"]["advanced"]["transport"]["token"], REDACTED_VALUE)
            status, data, _ = self.request("GET", "/api/preview", headers={"Cookie": cookie})
            self.assertEqual(status, 200)
            serialized = json.dumps(data["preview"])
            self.assertNotIn("node-secret", serialized)
            self.assertNotIn("123e4567-e89b-12d3-a456-426614174000", serialized)
            self.assertNotIn("nested-secret", serialized)
            self.assertIn(REDACTED_VALUE, serialized)
        finally:
            self.app.store.save(original)
            self.app.sessions.clear()

    def test_apply_restores_redacted_secret_but_not_after_server_change(self):
        original = self.app.store.load()
        configured = self.app.store.load()
        configured["proxy"].update({
            "password": "node-secret",
            "advanced": {"auth": {"token": "nested-secret"}},
        })
        self.app.store.save(configured)
        self.app.sessions.clear()
        try:
            cookie, csrf = self.login()
            status, data, _ = self.request("GET", "/api/config", headers={"Cookie": cookie})
            self.assertEqual(status, 200)
            public = data["config"]
            headers = {"Cookie": cookie, "X-CSRF-Token": csrf}
            status, _, _ = self.request("POST", "/api/apply", {"config": public}, headers)
            self.assertEqual(status, 200)
            self.assertEqual(self.app.store.load()["proxy"]["password"], "node-secret")

            public["proxy"]["server"] = "new-proxy.example"
            status, data, _ = self.request("POST", "/api/apply", {"config": public}, headers)
            self.assertEqual(status, 400)
            self.assertIn("重新填写", data["message"])
            self.assertEqual(self.app.store.load()["proxy"]["server"], configured["proxy"]["server"])
        finally:
            self.app.store.save(original)
            self.app.sessions.clear()

    def test_successful_login_upgrades_legacy_password_hash(self):
        original = self.app.store.load()
        salt = bytes.fromhex("22" * 16)
        digest = hashlib.pbkdf2_hmac("sha256", b"api-test-password", salt, 310_000)
        legacy = {"salt": salt.hex(), "hash": digest.hex(), "iterations": 310_000}
        configured = self.app.store.load()
        configured["admin"] = legacy
        self.app.store.save(configured)
        self.app.sessions.clear()
        try:
            cookie, _ = self.login()
            self.assertTrue(cookie.startswith("HGSID="))
            upgraded = self.app.store.load()["admin"]
            self.assertEqual(upgraded["iterations"], ITERATIONS)
            self.assertTrue(verify_password("api-test-password", upgraded))
            self.assertNotEqual(upgraded["salt"], legacy["salt"])
        finally:
            self.app.store.save(original)
            self.app.sessions.clear()

    def test_login_attempt_reservation_is_atomic(self):
        ip = "198.51.100.25"
        barrier = threading.Barrier(16)
        outcomes = []

        def reserve():
            barrier.wait(timeout=3)
            outcomes.append(self.app.reserve_login_attempt(ip))

        threads = [threading.Thread(target=reserve) for _ in range(16)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=3)
        self.app.clear_login_attempts(ip)
        self.assertEqual(sum(outcomes), 8)

    def test_password_current_value_is_rate_limited(self):
        cookie, csrf = self.login()
        headers = {"Cookie": cookie, "X-CSRF-Token": csrf}
        for _ in range(5):
            status, _, _ = self.request(
                "POST", "/api/password", {"current": "wrong-password", "password": "new-secure-password"}, headers,
            )
            self.assertEqual(status, 401)
        status, _, _ = self.request(
            "POST", "/api/password", {"current": "wrong-password", "password": "new-secure-password"}, headers,
        )
        self.assertEqual(status, 429)

    def test_password_rotation_invalidates_a_concurrent_old_password_login(self):
        original = self.app.store.load()
        self.app.sessions.clear()
        cookie, csrf = self.login()
        started = threading.Event()
        release = threading.Event()
        results = {}
        real_verify = server_module.verify_password
        delay_lock = threading.Lock()
        delayed = False

        def delayed_verify(password, record):
            nonlocal delayed
            with delay_lock:
                should_delay = not delayed
                if should_delay:
                    delayed = True
            if should_delay:
                started.set()
                self.assertTrue(release.wait(timeout=3))
            return real_verify(password, record)

        def login_request():
            results["login"] = self.request("POST", "/api/login", {"password": "api-test-password"})

        def password_request():
            results["password"] = self.request(
                "POST", "/api/password",
                {"current": "api-test-password", "password": "new-secure-password"},
                {"Cookie": cookie, "X-CSRF-Token": csrf},
            )

        try:
            with patch.object(server_module, "verify_password", side_effect=delayed_verify):
                login_thread = threading.Thread(target=login_request, name="racing-login")
                password_thread = threading.Thread(target=password_request, name="password-rotation")
                login_thread.start()
                self.assertTrue(started.wait(timeout=3))
                password_thread.start()
                release.set()
                login_thread.join(timeout=5)
                password_thread.join(timeout=5)
            self.assertFalse(login_thread.is_alive())
            self.assertFalse(password_thread.is_alive())
            self.assertEqual(results["login"][0], 200)
            self.assertEqual(results["password"][0], 200)
            racing_cookie = results["login"][2]["Set-Cookie"].split(";", 1)[0]
            status, _, _ = self.request("GET", "/api/session", headers={"Cookie": racing_cookie})
            self.assertEqual(status, 401)
        finally:
            release.set()
            self.app.store.save(original)
            self.app.sessions.clear()

    def test_security_headers_are_present(self):
        status, _, headers = self.request("GET", "/api/session")
        self.assertEqual(status, 401)
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        self.assertEqual(headers["Cross-Origin-Opener-Policy"], "same-origin")
        self.assertEqual(headers["Cross-Origin-Resource-Policy"], "same-origin")
        self.assertIn("require-trusted-types-for", headers["Content-Security-Policy"])
        self.assertEqual(headers["X-Permitted-Cross-Domain-Policies"], "none")
        self.assertEqual(headers["Connection"], "close")

    def test_loopback_https_proxy_gets_host_prefixed_secure_cookie(self):
        status, data, headers = self.request(
            "POST", "/api/login", {"password": "api-test-password"},
            headers={"X-Forwarded-Proto": "https"},
        )
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertIn("__Host-HGSID=", headers["Set-Cookie"])
        self.assertIn("; Secure", headers["Set-Cookie"])

    def test_malformed_request_target_host_and_origin_return_400(self):
        requests = [
            b"GET http://[/ HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n",
            b"GET / HTTP/1.1\r\nHost: [::1\r\nConnection: close\r\n\r\n",
            (
                b"POST /api/login HTTP/1.1\r\nHost: localhost\r\n"
                b"Origin: https://[\r\nContent-Type: application/json\r\nContent-Length: 2\r\n"
                b"Connection: close\r\n\r\n{}"
            ),
        ]
        for request in requests:
            with self.subTest(request=request.split(b"\r\n", 1)[0]):
                self.assertEqual(self.raw_socket_status(request), 400)

    def test_mutations_require_json_and_same_origin(self):
        status, _, _ = self.raw_request("POST", "/api/login", b"{}", {"Content-Type": "text/plain"})
        self.assertEqual(status, 415)
        status, _, _ = self.raw_request(
            "POST", "/api/login", b"{}",
            {"Content-Type": "application/json", "Origin": "https://evil.example"},
        )
        self.assertEqual(status, 403)
        status, _, _ = self.raw_request(
            "POST", "/api/login", b"{}",
            {"Content-Type": "application/json", "Host": "localhost", "Origin": "https://localhost"},
        )
        self.assertEqual(status, 403)

    def test_dns_rebinding_and_ambiguous_framing_are_rejected(self):
        status, _, _ = self.raw_request("GET", "/", headers={"Host": "attacker.example"})
        self.assertEqual(status, 421)
        malformed_lengths = (
            b"+2", b"1_0", b"9999999999",
        )
        for length in malformed_lengths:
            request = (
                b"POST /api/login HTTP/1.1\r\nHost: localhost\r\n"
                b"Content-Type: application/json\r\nContent-Length: " + length
                + b"\r\nConnection: close\r\n\r\n{}"
            )
            with self.subTest(length=length):
                self.assertEqual(self.raw_socket_status(request), 400)
        duplicate_cookie = (
            b"GET /api/session HTTP/1.1\r\nHost: localhost\r\n"
            b"Cookie: HGSID=a\r\nCookie: HGSID=b\r\nConnection: close\r\n\r\n"
        )
        self.assertEqual(self.raw_socket_status(duplicate_cookie), 400)

    def test_static_assets_are_gzipped_and_revalidated(self):
        status, data, headers = self.raw_request("GET", "/styles.css", headers={"Accept-Encoding": "gzip"})
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Encoding"], "gzip")
        self.assertLess(len(data), 14_250)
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
