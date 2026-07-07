import json
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import gateway.network as network_module
from gateway.network import NetworkOverview, _iso_epoch
from tools.telemetry_collector import build_devices


class NetworkIntegrationTests(unittest.TestCase):
    def test_iso_epoch_accepts_timezone_and_rejects_invalid(self):
        self.assertEqual(_iso_epoch("2026-07-06T05:32:52Z"), 1783315972)
        self.assertEqual(_iso_epoch("2026-07-06T13:32:52+08:00"), 1783315972)
        self.assertIsNone(_iso_epoch("not-a-date"))

    def test_tailscale_non_object_json_degrades_cleanly(self):
        overview = NetworkOverview()
        for payload in ("[]", "null", "true"):
            with self.subTest(payload=payload), patch.object(
                network_module, "_run", return_value=subprocess.CompletedProcess([], 0, payload, "")
            ):
                value = overview.tailscale()
                self.assertFalse(value["online"])
                self.assertTrue(value["installed"])

    def test_tailscale_does_not_expose_tailnet_identity(self):
        raw = {
            "BackendState": "Running",
            "TailscaleIPs": ["100.64.0.5"],
            "CurrentTailnet": {"Name": "private@example.com"},
            "Self": {"Online": True, "AllowedIPs": ["100.64.0.5/32"]},
        }
        with patch.object(network_module, "_run", return_value=subprocess.CompletedProcess([], 0, json.dumps(raw), "")):
            value = NetworkOverview().tailscale()
        self.assertNotIn("tailnet", value)
        self.assertEqual(value["remote_url"], "http://100.64.0.5:8088")

    def test_adguard_malformed_counts_are_bounded(self):
        overview = NetworkOverview()
        overview._adguard_get = lambda path: {"dns_port": "bad"} if path.endswith("status") else {
            "num_dns_queries": "bad",
            "num_blocked_filtering": 10**100,
            "avg_processing_time": float("nan"),
        }
        value = overview.adguard()
        self.assertEqual(value["queries"], 0)
        self.assertEqual(value["blocked"], 0)
        self.assertEqual(value["dns_port"], 53)
        self.assertEqual(value["avg_processing_ms"], 0)

    def test_adguard_api_and_install_probe_fail_closed(self):
        overview = NetworkOverview()
        overview._adguard_get = lambda _path: (_ for _ in ()).throw(OSError("api unavailable"))
        with patch.object(network_module.Path, "is_file", side_effect=PermissionError("denied")):
            value = overview.adguard()
        self.assertFalse(value["installed"])
        self.assertFalse(value["running"])
        self.assertIn("尚未安装", value["message"])

    def test_telemetry_snapshot_is_sanitized(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "telemetry.json"
            path.write_text(json.dumps({
                "interface": "eno1",
                "online_count": 99,
                "devices": [
                    {"ip": "bad", "online": True},
                    {"ip": "192.168.1.10", "online": False, "tx_bytes": -1, "mac": "aa:bb:cc:dd:ee:ff-extra"},
                ],
            }), encoding="utf-8")
            overview = NetworkOverview()
            overview.telemetry_path = path
            value = overview.telemetry()
        self.assertTrue(value["available"])
        self.assertEqual(len(value["devices"]), 1)
        self.assertEqual(value["online_count"], 0)
        self.assertEqual(value["devices"][0]["tx_bytes"], 0)
        self.assertEqual(len(value["devices"][0]["mac"]), 17)

    def test_stale_neighbour_expires_instead_of_refreshing_forever(self):
        totals, previous, seen = {}, {}, {}
        neighbours = {"192.168.1.99": {"state": "STALE", "mac": "AA:BB:CC:DD:EE:FF"}}
        first = build_devices({}, {}, neighbours, totals, previous, seen, "192.168.1.5", 2, 1000)
        second = build_devices({}, {}, neighbours, totals, previous, seen, "192.168.1.5", 2, 1301)
        self.assertTrue(first[0]["online"])
        self.assertFalse(second[0]["online"])
        self.assertEqual(seen["192.168.1.99"], 1000)


if __name__ == "__main__":
    unittest.main()
