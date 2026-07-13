import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gateway.config import default_config, validate_config
from gateway.singbox import (
    SystemController,
    _mode_marker_payload,
    _read_existing_mode_marker,
    _validate_mode_marker_payload,
    _write_mode_marker,
    normalize_outbound,
    render_singbox,
)


class SingBoxTests(unittest.TestCase):
    def setUp(self):
        self.cfg = validate_config(default_config("a-secure-password"))

    def test_render_has_smart_routing(self):
        rendered = render_singbox(self.cfg)
        self.assertTrue(rendered["inbounds"][0]["auto_redirect"])
        self.assertEqual(rendered["inbounds"][0]["address"], ["172.31.255.1/30"])
        self.assertEqual(rendered["route"]["final"], "proxy")
        tags = {item["tag"] for item in rendered["route"]["rule_set"]}
        self.assertEqual(tags, {"geosite-cn", "geoip-cn"})
        self.assertEqual(rendered["dns"]["final"], "dns-global")

    def test_quic_rejection_precedes_route_rules(self):
        self.cfg["routing"]["block_quic"] = True
        rules = render_singbox(self.cfg)["route"]["rules"]
        reject_index = rules.index({"network": "udp", "port": 443, "action": "reject"})
        private_index = rules.index({"ip_is_private": True, "action": "route", "outbound": "direct"})
        self.assertLess(reject_index, private_index)

    def test_hotspot_can_bypass_transparent_routing_without_stopping_singbox(self):
        self.cfg["gateway"].update(wifi_interface="hg-wifi0", wifi_mode="direct")
        tun = render_singbox(self.cfg)["inbounds"][0]
        self.assertEqual(tun["exclude_interface"], ["hg-wifi0"])
        self.assertNotIn("include_interface", tun)

        self.cfg["gateway"].update(lan_interface="eno1", wifi_mode="smart")
        tun = render_singbox(self.cfg)["inbounds"][0]
        self.assertEqual(tun["include_interface"], ["eno1", "hg-wifi0"])
        self.cfg["gateway"]["wifi_mode"] = "direct"
        tun = render_singbox(self.cfg)["inbounds"][0]
        self.assertEqual(tun["include_interface"], ["eno1"])
        self.assertNotIn("exclude_interface", tun)

    def test_wifi_service_action_maps_to_exact_unit(self):
        controller = SystemController("unused.json", execute=True)
        completed = subprocess.CompletedProcess([], 0, "", "")
        with patch.object(controller, "_run", return_value=completed) as command:
            ok, _message = controller.service("wifi-restart")
        self.assertTrue(ok)
        command.assert_called_once_with([
            "/usr/bin/systemctl", "restart", "home-gateway-wifi-ap.service",
        ])

    def test_wifi_mode_marker_has_a_strict_minimal_schema(self):
        payload = _mode_marker_payload("hg-wifi0", "smart")
        self.assertEqual(
            payload,
            b'{"interface":"hg-wifi0","mode":"smart","version":1}\n',
        )
        self.assertEqual(_validate_mode_marker_payload(payload)["mode"], "smart")
        for invalid in (
            b'{"interface":"hg-wifi0","mode":"smart","version":true}\n',
            b'{"interface":"hg-wifi0","mode":"smart","version":1,"token":"x"}\n',
            b'{"mode":"smart","interface":"hg-wifi0","version":1}\n',
            b'{"interface":"bad interface","mode":"smart","version":1}\n',
        ):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    _validate_mode_marker_payload(invalid)

    @unittest.skipUnless(os.name == "posix", "secure dir_fd marker operations require POSIX")
    def test_wifi_mode_marker_is_atomic_and_apply_rolls_back_if_it_cannot_persist(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            status = root / "status"
            status.mkdir(mode=0o750)
            status.chmod(0o750)
            marker = status / "wifi-mode.json"
            payload = _mode_marker_payload("hg-wifi0", "direct")
            _write_mode_marker(marker, payload)
            self.assertEqual(_read_existing_mode_marker(marker), payload)
            self.assertEqual(marker.stat().st_mode & 0o777, 0o640)

            config = root / "config.json"
            previous = b'{"previous":true}\n'
            config.write_bytes(previous)
            controller = SystemController(str(config), execute=True, wifi_mode_marker=marker)
            self.cfg["gateway"].update(wifi_interface="hg-wifi0", wifi_mode="smart")
            completed = subprocess.CompletedProcess([], 0, "", "")
            with patch.object(controller, "_run", return_value=completed), \
                    patch(
                        "gateway.singbox._write_mode_marker",
                        side_effect=[OSError("disk full"), None],
                    ):
                ok, message = controller.apply(self.cfg)
            self.assertFalse(ok)
            self.assertIn("已恢复原配置", message)
            self.assertEqual(config.read_bytes(), previous)
            self.assertEqual(_read_existing_mode_marker(marker), payload)

    @unittest.skipUnless(os.name == "posix", "secure dir_fd marker operations require POSIX")
    def test_uncertain_config_rollback_removes_marker_and_no_wifi_clears_it(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            status = root / "status"
            status.mkdir(mode=0o750)
            status.chmod(0o750)
            marker = status / "wifi-mode.json"
            previous_marker = _mode_marker_payload("hg-wifi0", "direct")
            _write_mode_marker(marker, previous_marker)
            config = root / "config.json"
            config.write_bytes(b'{"previous":true}\n')
            controller = SystemController(str(config), execute=True, wifi_mode_marker=marker)
            self.cfg["gateway"].update(wifi_interface="hg-wifi0", wifi_mode="smart")
            completed = subprocess.CompletedProcess([], 0, "", "")
            with patch.object(controller, "_run", return_value=completed), \
                    patch("gateway.singbox._write_mode_marker", side_effect=OSError("disk full")), \
                    patch.object(controller, "_restore_config", side_effect=OSError("restart failed")):
                ok, message = controller.apply(self.cfg)
            self.assertFalse(ok)
            self.assertIn("回滚不完整", message)
            self.assertFalse(marker.exists())

            _write_mode_marker(marker, previous_marker)
            self.cfg["gateway"].update(wifi_interface="", wifi_mode="smart")
            with patch.object(controller, "_run", return_value=completed):
                ok, _message = controller.apply(self.cfg)
            self.assertTrue(ok)
            self.assertFalse(marker.exists())

    def test_tls_is_normalized(self):
        outbound = normalize_outbound({
            "type": "trojan", "tag": "ignored", "name": "Tokyo", "server": "example.com",
            "server_port": 443, "password": "secret", "tls": True, "server_name": "example.com"
        })
        self.assertEqual(outbound["tag"], "proxy")
        self.assertEqual(outbound["tls"]["server_name"], "example.com")
        self.assertNotIn("name", outbound)

    def test_disabled_tls_dict_stays_disabled(self):
        cfg = default_config("a-secure-password")
        cfg["proxy"]["tls"] = {"enabled": False, "server_name": "ignored.example"}
        outbound = render_singbox(validate_config(cfg))["outbounds"][0]
        self.assertNotIn("tls", outbound)

    def test_advanced_outbound_fields_are_merged_safely(self):
        proxy = self.cfg["proxy"]
        proxy["advanced"] = {"network_strategy": "prefer_ipv4", "tag": "unsafe", "server": "ignored"}
        outbound = normalize_outbound(proxy)
        self.assertEqual(outbound["network_strategy"], "prefer_ipv4")
        self.assertEqual(outbound["tag"], "proxy")
        self.assertEqual(outbound["server"], "127.0.0.1")

    def test_tun_can_exclude_upstream_proxy_user(self):
        self.cfg["gateway"]["exclude_uid"] = [986]
        rendered = render_singbox(self.cfg)
        self.assertEqual(rendered["inbounds"][0]["exclude_uid"], [986])


if __name__ == "__main__":
    unittest.main()
