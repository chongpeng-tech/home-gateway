import copy
import json
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import gateway.network as network_module
import tools.telemetry_collector as telemetry_module
from gateway.network import NetworkOverview, _iso_epoch
from tools.telemetry_collector import build_devices


def legacy_telemetry_table(cidr: str = "192.168.1.0/24") -> dict:
    address, prefix = cidr.split("/", 1)

    def payload(field: str) -> dict:
        return {"payload": {"protocol": "ip", "field": field}}

    def rule(handle: int, field: str, set_name: str) -> dict:
        return {"rule": {
            "family": "inet", "table": telemetry_module.TABLE, "chain": "account_forward",
            "handle": handle,
            "expr": [
                {"match": {
                    "op": "==", "left": payload(field),
                    "right": {"prefix": {"addr": address, "len": int(prefix)}},
                }},
                {"set": {"op": "update", "set": f"@{set_name}", "elem": payload(field)}},
            ],
        }}

    def nft_set(handle: int, name: str, device: str) -> dict:
        return {"set": {
            "family": "inet", "table": telemetry_module.TABLE, "name": name,
            "handle": handle, "type": "ipv4_addr", "flags": ["dynamic"], "size": 65535,
            "stmt": [{"counter": None}],
            "elem": [{"elem": {"val": device, "counter": {"packets": 7, "bytes": 1024}}}],
        }}

    return {"nftables": [
        {"metainfo": {"version": "1.0.9", "release_name": "Old Doc Yak", "json_schema_version": 1}},
        {"table": {"family": "inet", "name": telemetry_module.TABLE, "handle": 41}},
        nft_set(42, "upload", "192.168.1.20"),
        nft_set(43, "download", "192.168.1.21"),
        {"chain": {
            "family": "inet", "table": telemetry_module.TABLE, "name": "account_forward", "handle": 44,
            "type": "filter", "hook": "forward", "prio": -5, "policy": "accept",
        }},
        rule(45, "saddr", "upload"),
        rule(46, "daddr", "download"),
    ]}


class NetworkIntegrationTests(unittest.TestCase):
    class FakeResponse:
        def __init__(self, payload: bytes, status: int = 200):
            self.payload = payload
            self.status = status
            self.headers = {}

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self, _limit=-1):
            return self.payload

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
            "Self": {
                "Online": True,
                "AllowedIPs": ["100.64.0.5/32"],
                "DNSName": "gateway.private-tailnet.ts.net",
            },
        }
        with patch.dict(network_module.os.environ, {"HG_TAILSCALE_LAN_ROUTE": ""}, clear=False), \
             patch.object(network_module, "_run", return_value=subprocess.CompletedProcess([], 0, json.dumps(raw), "")):
            value = NetworkOverview().tailscale()
        self.assertNotIn("tailnet", value)
        self.assertEqual(value["dns_name"], "gateway")
        self.assertEqual(value["remote_url"], "http://100.64.0.5:8088")
        self.assertEqual(value["lan_route"], "")
        self.assertFalse(value["route_approved"])

    def test_tailscale_remote_url_uses_configured_admin_port(self):
        raw = {"BackendState": "Running", "TailscaleIPs": ["100.64.0.8"], "Self": {"Online": True}}
        with patch.dict(network_module.os.environ, {"HG_LISTEN_PORT": "18088"}, clear=False), \
             patch.object(network_module, "_run", return_value=subprocess.CompletedProcess([], 0, json.dumps(raw), "")):
            value = NetworkOverview().tailscale()
        self.assertEqual(value["remote_url"], "http://100.64.0.8:18088")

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

    def test_adguard_api_url_is_restricted_to_loopback_http(self):
        for value in (
            "https://127.0.0.1:3000", "http://192.168.50.10:3000",
            "http://user:pass@127.0.0.1:3000", "http://127.0.0.1:3000/control",
        ):
            with self.subTest(value=value), patch.dict(
                network_module.os.environ, {"HG_ADGUARD_API_URL": value}, clear=False,
            ), self.assertRaises(ValueError):
                NetworkOverview()
        for value in ("http://127.0.0.1:3000", "http://localhost:3000", "http://[::1]:3000"):
            with self.subTest(value=value), patch.dict(
                network_module.os.environ, {"HG_ADGUARD_API_URL": value}, clear=False,
            ):
                self.assertEqual(NetworkOverview().adguard_url, value)

    def test_adguard_api_response_has_hard_size_limit(self):
        overview = NetworkOverview()
        oversized = self.FakeResponse(b"{" + b" " * (network_module.MAX_ADGUARD_RESPONSE + 1) + b"}")
        with patch.object(network_module.ADGUARD_OPENER, "open", return_value=oversized), self.assertRaisesRegex(ValueError, "响应过大"):
            overview._adguard_get("/control/status")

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

    def test_wifi_status_is_sanitized_and_stale_files_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "wifi.json"
            path.write_text(json.dumps({
                "active": True,
                "interface": "hg-wifi0-extra-text-that-is-truncated",
                "ssid": "QiLiu-5G",
                "subnet": "192.168.88.1/24",
                "band": "5 GHz",
                "channel": 36,
                "clients": 9999,
                "mode": "direct",
                "message": "热点运行正常",
            }), encoding="utf-8")
            overview = NetworkOverview()
            overview.wifi_path = path
            value = overview.wifi()
            self.assertTrue(value["available"])
            self.assertTrue(value["active"])
            self.assertEqual(value["subnet"], "192.168.88.0/24")
            self.assertEqual(value["clients"], 256)
            self.assertEqual(value["mode"], "direct")
            self.assertLessEqual(len(value["interface"]), 32)
            old = time.time() - 30
            path.touch()
            import os
            os.utime(path, (old, old))
            self.assertFalse(overview.wifi()["available"])

    def test_wifi_status_does_not_follow_symlinks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "target.json"
            target.write_text('{"active": true}', encoding="utf-8")
            link = root / "wifi.json"
            try:
                link.symlink_to(target)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            overview = NetworkOverview()
            overview.wifi_path = link
            self.assertFalse(overview.wifi()["available"])

    def test_stale_neighbour_expires_instead_of_refreshing_forever(self):
        totals, previous, seen = {}, {}, {}
        neighbours = {"192.168.1.99": {"state": "STALE", "mac": "AA:BB:CC:DD:EE:FF"}}
        first = build_devices({}, {}, neighbours, totals, previous, seen, "192.168.50.10", 2, 1000)
        second = build_devices({}, {}, neighbours, totals, previous, seen, "192.168.50.10", 2, 1301)
        self.assertTrue(first[0]["online"])
        self.assertFalse(second[0]["online"])
        self.assertEqual(seen["192.168.1.99"], 1000)

    def test_telemetry_nft_ownership_marker_is_strict(self):
        token = "a" * 32
        valid_v1 = "home-gateway-telemetry-v1:192.168.50.0/24"
        valid_v2 = f"home-gateway-telemetry-v2:192.168.50.0/24:{token}"
        self.assertTrue(telemetry_module._owned_comment(valid_v1))
        self.assertTrue(telemetry_module._owned_comment(valid_v2))
        for value in (
            "home-gateway-telemetry-v1:0.0.0.0/0",
            "home-gateway-telemetry-v2:192.168.50.0/24:not-a-token",
            "home-gateway-telemetry-v2:203.0.113.0/24:" + token,
            "home-gateway-telemetry-v1:192.168.50.1/24",
        ):
            with self.subTest(value=value):
                self.assertFalse(telemetry_module._owned_comment(value))

    def test_exact_legacy_telemetry_table_is_adopted_and_rebuilt(self):
        document = json.dumps(legacy_telemetry_table())
        responses = [
            subprocess.CompletedProcess([], 0, "", ""),
            subprocess.CompletedProcess([], 0, document, ""),
            subprocess.CompletedProcess([], 0, "", ""),
            subprocess.CompletedProcess([], 0, "", ""),
        ]
        token = "c" * 32
        with patch.object(telemetry_module, "run", side_effect=responses) as run:
            owner = telemetry_module.install_nft("192.168.1.0/24", token)
        self.assertEqual(owner, f"home-gateway-telemetry-v2:192.168.1.0/24:{token}")
        self.assertEqual(run.call_count, 4)
        self.assertEqual(
            run.call_args_list[2].args[0],
            [telemetry_module.NFT_BINARY, "delete", "table", "inet", telemetry_module.TABLE],
        )
        self.assertIn(owner, run.call_args_list[3].kwargs["input_text"])

    def test_legacy_telemetry_near_matches_are_never_adopted(self):
        valid = legacy_telemetry_table()
        attacks = {}

        attacks["extra rule"] = copy.deepcopy(valid)
        attacks["extra rule"]["nftables"].append(copy.deepcopy(valid["nftables"][-1]))

        attacks["extra expression"] = copy.deepcopy(valid)
        attacks["extra expression"]["nftables"][-2]["rule"]["expr"].append({"counter": None})

        attacks["wrong update set"] = copy.deepcopy(valid)
        attacks["wrong update set"]["nftables"][-2]["rule"]["expr"][1]["set"]["set"] = "@download"

        attacks["additional set flag"] = copy.deepcopy(valid)
        attacks["additional set flag"]["nftables"][2]["set"]["flags"].append("timeout")

        attacks["table comment"] = copy.deepcopy(valid)
        attacks["table comment"]["nftables"][1]["table"]["comment"] = "almost-home-gateway"

        attacks["different cidr"] = copy.deepcopy(valid)
        attacks["different cidr"]["nftables"][-1]["rule"]["expr"][0]["match"]["right"] = {
            "prefix": {"addr": "192.168.2.0", "len": 24},
        }

        for name, attack in attacks.items():
            responses = [
                subprocess.CompletedProcess([], 0, "", ""),
                subprocess.CompletedProcess([], 0, json.dumps(attack), ""),
            ]
            with self.subTest(name=name), patch.object(telemetry_module, "run", side_effect=responses) as run, \
                    self.assertRaisesRegex(RuntimeError, "nftables"):
                telemetry_module.install_nft("192.168.1.0/24", "d" * 32)
            self.assertEqual(run.call_count, 2)

    def test_stopping_old_telemetry_instance_does_not_delete_new_table(self):
        old = "home-gateway-telemetry-v2:192.168.50.0/24:" + "a" * 32
        new = "home-gateway-telemetry-v2:192.168.50.0/24:" + "b" * 32
        document = json.dumps({"nftables": [{"table": {
            "family": "inet", "name": telemetry_module.TABLE, "comment": new,
        }}]})
        with patch.object(telemetry_module, "run", return_value=subprocess.CompletedProcess([], 0, document, "")) as run:
            telemetry_module.remove_nft(old)
        run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
