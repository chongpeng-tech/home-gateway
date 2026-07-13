import subprocess
import unittest
from unittest.mock import patch

from gateway.config import default_config, validate_config
from gateway.singbox import SystemController, normalize_outbound, render_singbox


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
