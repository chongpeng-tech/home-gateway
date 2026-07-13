import json
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from gateway.clash import ClashController


class FakeClashHandler(BaseHTTPRequestHandler):
    proxies = {
        "节点选择": {"type": "Selector", "now": "自动选择", "all": ["自动选择", "手动切换"]},
        "手动切换": {"type": "Selector", "now": "东京 A", "all": ["东京 A", "洛杉矶 B"]},
        "自动选择": {"type": "URLTest", "alive": True, "history": [{"delay": 88}]},
        "东京 A": {"type": "Trojan", "alive": True, "history": [{"delay": 72}]},
        "洛杉矶 B": {"type": "VLESS", "alive": False, "history": []},
    }

    def log_message(self, *_args):
        pass

    def do_GET(self):
        path = urllib.parse.unquote(urllib.parse.urlparse(self.path).path)
        if path == "/proxies":
            return self._json(200, {"proxies": self.proxies})
        if path == "/group/手动切换/delay":
            return self._json(200, {"东京 A": 61, "洛杉矶 B": 181})
        self._json(404, {"message": "not found"})

    def do_PUT(self):
        path = urllib.parse.unquote(urllib.parse.urlparse(self.path).path)
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length))
        group = path.removeprefix("/proxies/")
        if group not in self.proxies or body.get("name") not in self.proxies[group].get("all", []):
            return self._json(400, {"message": "invalid"})
        self.proxies[group]["now"] = body["name"]
        self.send_response(204)
        self.end_headers()

    def _json(self, status, payload):
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class ClashControllerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeClashHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.controller = ClashController(f"http://127.0.0.1:{cls.server.server_port}")

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def setUp(self):
        FakeClashHandler.proxies["节点选择"]["now"] = "自动选择"
        FakeClashHandler.proxies["手动切换"]["now"] = "东京 A"

    def test_controller_only_allows_loopback_http(self):
        with self.assertRaises(ValueError):
            ClashController("https://127.0.0.1:9999")
        with self.assertRaises(ValueError):
            ClashController("http://192.168.50.10:9999")
        with self.assertRaises(ValueError):
            ClashController("http://127.0.0.1:not-a-port")
        with self.assertRaises(ValueError):
            ClashController("http://127.0.0.1:9999", "bad\r\nsecret")

    def test_snapshot_detects_manual_group_and_sanitizes_nodes(self):
        result = self.controller.snapshot()
        self.assertEqual(result["primary"]["name"], "节点选择")
        self.assertEqual(result["selected_group"]["name"], "手动切换")
        self.assertEqual(result["selected_group"]["count"], 2)
        self.assertEqual(result["nodes"][0]["delay"], 72)
        self.assertNotIn("history", result["nodes"][0])

    def test_group_delay_uses_official_group_endpoint(self):
        result = self.controller.test_group("手动切换")
        self.assertEqual(result["tested"], 2)
        self.assertEqual(result["delays"]["洛杉矶 B"], 181)

    def test_switch_updates_node_and_activates_manual_group(self):
        result = self.controller.select("手动切换", "洛杉矶 B")
        self.assertEqual(result["selected_group"]["now"], "洛杉矶 B")
        self.assertEqual(result["primary"]["now"], "手动切换")
        self.assertTrue(result["activated"])


if __name__ == "__main__":
    unittest.main()
