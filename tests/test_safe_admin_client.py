import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from tools.safe_admin_client import (
    MAX_RESPONSE_BYTES,
    AdminClient,
    AdminClientError,
    normalize_base_url,
    response_message,
)


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        if self.path == "/redirect":
            body = json.dumps({"ok": False, "message": "redirect blocked"}).encode()
            self.send_response(302)
            self.send_header("Location", "/target")
        elif self.path == "/too-large":
            body = b"{}"
            self.send_response(200)
            self.send_header("Content-Length", str(MAX_RESPONSE_BYTES + 1))
            self.end_headers()
            self.wfile.write(body)
            return
        else:
            body = json.dumps({"ok": True, "path": self.path}).encode()
            self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, _format, *_args):
        return


class SafeAdminUrlTests(unittest.TestCase):
    def test_accepts_literal_local_and_tailscale_addresses(self):
        self.assertEqual(
            normalize_base_url("http://192.168.50.10:8088/"),
            "http://192.168.50.10:8088",
        )
        self.assertEqual(
            normalize_base_url("https://100.64.0.8:8443"),
            "https://100.64.0.8:8443",
        )
        self.assertEqual(normalize_base_url("http://[::1]:8088"), "http://[::1]:8088")

    def test_rejects_public_cleartext_and_unapproved_domains(self):
        unsafe = (
            "http://8.8.8.8:8088",
            "http://example.com",
            "http://gateway.local:8088",
            "https://example.com",
            "ftp://192.168.50.10",
            "http://user:secret@192.168.50.10",
            "http://192.168.50.10/admin",
            "http://192.168.50.10/?next=evil",
            "http://192.168.50.10/#fragment",
            "http://192.168.50.10\\@example.com",
        )
        for value in unsafe:
            with self.subTest(value=value), self.assertRaises(AdminClientError):
                normalize_base_url(value)
        with self.assertRaises(AdminClientError):
            normalize_base_url("http://example.com", allowed_hosts=["example.com"])

    def test_allows_only_an_exact_opted_in_https_domain(self):
        self.assertEqual(
            normalize_base_url("https://gateway.example.com", allowed_hosts=["gateway.example.com"]),
            "https://gateway.example.com",
        )
        with self.assertRaises(AdminClientError):
            normalize_base_url("https://other.example.com", allowed_hosts=["gateway.example.com"])
        with self.assertRaises(AdminClientError):
            normalize_base_url("https://attacker-tailnet.ts.net")
        self.assertEqual(
            normalize_base_url(
                "https://my-gateway.example-tailnet.ts.net",
                allowed_hosts=["my-gateway.example-tailnet.ts.net"],
            ),
            "https://my-gateway.example-tailnet.ts.net",
        )

    def test_cleartext_localhost_is_pinned_to_loopback_literal(self):
        self.assertEqual(normalize_base_url("http://localhost:8088"), "http://127.0.0.1:8088")

    def test_sanitizes_server_messages(self):
        self.assertEqual(response_message({"message": "bad\r\nforged\x7f\u202e"}), "bad  forged")
        self.assertEqual(response_message({"message": 123}, "failed"), "failed")


class SafeAdminClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def test_disables_environment_proxy_handler(self):
        proxy_environment = {
            "HTTP_PROXY": "http://127.0.0.1:1",
            "http_proxy": "http://127.0.0.1:1",
            "NO_PROXY": "",
            "no_proxy": "",
        }
        with mock.patch.dict(os.environ, proxy_environment, clear=False):
            status, payload = AdminClient(self.base).request_json("/target")
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])

    def test_does_not_follow_redirects(self):
        status, payload = AdminClient(self.base).request_json("/redirect")
        self.assertEqual(status, 302)
        self.assertFalse(payload["ok"])

    def test_bounds_response_before_reading_body(self):
        with self.assertRaisesRegex(AdminClientError, "响应过大"):
            AdminClient(self.base).request_json("/too-large")

    def test_rejects_unsafe_api_paths(self):
        client = AdminClient(self.base)
        for path in ("api/session", "//evil.example/api", "/api/session?x=1", "/api/#x"):
            with self.subTest(path=path), self.assertRaises(AdminClientError):
                client.request_json(path)


if __name__ == "__main__":
    unittest.main()
