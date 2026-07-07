import json
import os
import shutil
import subprocess
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from gateway.catalog import DIRECT_DOMAINS, PROXY_DOMAINS


ROOT = Path(__file__).resolve().parents[1]


def find_bash() -> str | None:
    found = shutil.which("bash")
    if found:
        return found
    candidate = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "bin" / "bash.exe"
    return str(candidate) if candidate.exists() else None


class MockV2rayAHandler(BaseHTTPRequestHandler):
    applied_setting = None
    applied_routing = None

    def log_message(self, _format, *_args):
        return

    def _read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        return json.loads(self.rfile.read(length) or b"{}")

    def _write(self, value):
        payload = json.dumps(value).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        self.assert_path("/api/login")
        credentials = self._read_json()
        if credentials != {"username": "admin", "password": "test-pass"}:
            self._write({"code": "FAILED", "message": "bad credentials"})
            return
        self._write({"code": "SUCCESS", "data": {"token": "mock-token"}})

    def do_GET(self):
        self.assert_path("/api/setting")
        self._write({
            "code": "SUCCESS",
            "data": {
                "setting": {
                    "logLevel": "warn",
                    "pacMode": "whitelist",
                    "transparent": "close",
                    "transparentType": "redirect",
                    "ipforward": False,
                    "portSharing": False,
                    "routeOnly": False,
                    "inboundSniffing": "disable",
                    "muxOn": "no",
                    "mux": 8,
                }
            },
        })

    def do_PUT(self):
        if self.path == "/api/routingA":
            type(self).applied_routing = self._read_json()
        elif self.path == "/api/setting":
            type(self).applied_setting = self._read_json()
        else:
            self.send_error(404)
            return
        self._write({"code": "SUCCESS", "data": None})

    def assert_path(self, expected):
        if self.path != expected:
            self.send_error(404)
            raise AssertionError(f"expected {expected}, got {self.path}")
        if expected != "/api/login" and self.headers.get("Authorization") != "mock-token":
            self.send_error(401)
            raise AssertionError("missing token")


class EnhancedEditionTests(unittest.TestCase):
    def setUp(self):
        MockV2rayAHandler.applied_setting = None
        MockV2rayAHandler.applied_routing = None

    def test_profile_contains_expected_smart_routes(self):
        profile = (ROOT / "enhanced" / "profiles" / "smart-cn-routing-a.txt").read_text(encoding="utf-8")
        self.assertIn("default: proxy", profile)
        self.assertIn("domain:chatgpt.com", profile)
        self.assertIn("domain:bilibili.com", profile)
        self.assertIn("domain:douyin.com", profile)
        self.assertIn("domain(geosite:cn)->direct", profile)
        self.assertIn("ip(geoip:private, geoip:cn)->direct", profile)
        self.assertFalse([domain for domain in DIRECT_DOMAINS if f"domain:{domain}" not in profile])
        self.assertFalse([domain for domain in PROXY_DOMAINS if f"domain:{domain}" not in profile])

    @unittest.skipUnless(find_bash(), "bash is required for the integration test")
    def test_profile_helper_uses_v2raya_api(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), MockV2rayAHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            script = (ROOT / "enhanced" / "apply-smart-profile.sh").as_posix()
            result = subprocess.run(
                [find_bash(), script, f"http://127.0.0.1:{server.server_port}"],
                input=b"admin\ntest-pass\n",
                capture_output=True,
                timeout=30,
                check=False,
            )
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)
        stdout = result.stdout.decode("utf-8", errors="replace")
        stderr = result.stderr.decode("utf-8", errors="replace")
        self.assertEqual(result.returncode, 0, f"stdout:\n{stdout}\nstderr:\n{stderr}")
        self.assertIn("智能分流已应用", stdout)
        self.assertIn("domain:chatgpt.com", MockV2rayAHandler.applied_routing["routingA"])
        setting = MockV2rayAHandler.applied_setting
        self.assertEqual(setting["transparent"], "pac")
        self.assertEqual(setting["transparentType"], "tproxy")
        self.assertEqual(setting["pacMode"], "routingA")
        self.assertTrue(setting["ipforward"])


if __name__ == "__main__":
    unittest.main()
