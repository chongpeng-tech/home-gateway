import tempfile
import unittest
import json
from pathlib import Path

from gateway.auth import hash_password
from gateway.config import (
    REDACTED_VALUE,
    ConfigStore,
    default_config,
    public_config,
    restore_redacted_config,
    validate_config,
)
from gateway.catalog import DIRECT_DOMAINS, PROXY_DOMAINS


class ConfigTests(unittest.TestCase):
    def test_defaults_validate(self):
        cfg = validate_config(default_config("a-secure-password"))
        self.assertEqual(cfg["proxy"]["tag"], "proxy")
        self.assertIn("bilibili.com", cfg["routing"]["direct_domains"])
        self.assertGreaterEqual(len(cfg["routing"]["direct_domains"]), 80)
        self.assertGreaterEqual(len(cfg["routing"]["proxy_domains"]), 70)
        self.assertEqual(set(cfg["routing"]["direct_domains"]), set(DIRECT_DOMAINS))
        self.assertEqual(set(cfg["routing"]["proxy_domains"]), set(PROXY_DOMAINS))
        self.assertEqual(cfg["gateway"]["wifi_interface"], "")
        self.assertEqual(cfg["gateway"]["wifi_mode"], "smart")

    def test_wifi_mode_and_interface_are_strictly_validated(self):
        cfg = default_config("a-secure-password")
        cfg["gateway"].update(wifi_interface="hg-wifi0", wifi_mode="direct")
        validated = validate_config(cfg)
        self.assertEqual(validated["gateway"]["wifi_interface"], "hg-wifi0")
        self.assertEqual(validated["gateway"]["wifi_mode"], "direct")
        cfg["gateway"]["wifi_mode"] = "disabled"
        with self.assertRaisesRegex(ValueError, "smart 或 direct"):
            validate_config(cfg)
        cfg["gateway"].update(wifi_mode="smart", wifi_interface="bad interface")
        with self.assertRaisesRegex(ValueError, "Wi-Fi 网卡"):
            validate_config(cfg)

    def test_fresh_state_rejects_missing_or_known_default_password(self):
        for password in ("", "change-me-now", "change-this-local-password", "PASSWORD123"):
            with self.subTest(password=password), self.assertRaisesRegex(ValueError, "首次启动"):
                default_config(password)

    def test_existing_state_does_not_need_bootstrap_password_again(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            original = ConfigStore(str(path), "a-secure-password").load()
            reopened = ConfigStore(str(path), "").load()
            self.assertEqual(reopened, original)

    def test_read_only_open_never_creates_a_known_password_state(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missing.json"
            with self.assertRaises(FileNotFoundError):
                ConfigStore(str(path), "unused-bootstrap-password", create=False)
            self.assertFalse(path.exists())
            with self.assertRaises(ValueError):
                ConfigStore(str(path), "unused-bootstrap-password")

    def test_invalid_domain_rejected(self):
        cfg = default_config("a-secure-password")
        cfg["routing"]["proxy_domains"] = ["https://example.com/path"]
        with self.assertRaises(ValueError):
            validate_config(cfg)

    def test_conflicting_domain_rejected(self):
        cfg = default_config("a-secure-password")
        cfg["routing"]["proxy_domains"].append("bilibili.com")
        with self.assertRaisesRegex(ValueError, "层级冲突"):
            validate_config(cfg)

    def test_proxy_server_must_not_be_url(self):
        cfg = default_config("a-secure-password")
        cfg["proxy"]["server"] = "https://proxy.example.com/path"
        with self.assertRaisesRegex(ValueError, "服务器地址"):
            validate_config(cfg)

    def test_proxy_server_must_be_real_host_syntax(self):
        cfg = default_config("a-secure-password")
        cfg["proxy"]["server"] = "<script>.example"
        with self.assertRaisesRegex(ValueError, "有效域名或 IP"):
            validate_config(cfg)

    def test_invalid_uuid_and_protected_advanced_keys_rejected(self):
        cfg = default_config("a-secure-password")
        cfg["proxy"].update(type="vless", uuid="not-a-uuid")
        with self.assertRaisesRegex(ValueError, "有效 UUID"):
            validate_config(cfg)
        cfg = default_config("a-secure-password")
        cfg["proxy"]["advanced"] = {"server": "evil.example"}
        with self.assertRaisesRegex(ValueError, "不能覆盖"):
            validate_config(cfg)

    def test_non_finite_advanced_value_rejected(self):
        cfg = default_config("a-secure-password")
        cfg["proxy"]["advanced"] = {"value": float("nan")}
        with self.assertRaisesRegex(ValueError, "非有限"):
            validate_config(cfg)

    def test_parent_child_routing_conflict_rejected(self):
        cfg = default_config("a-secure-password")
        cfg["routing"]["direct_domains"].append("mail.google.com")
        with self.assertRaisesRegex(ValueError, "层级冲突"):
            validate_config(cfg)

    def test_store_and_public_view(self):
        with tempfile.TemporaryDirectory() as directory:
            store = ConfigStore(str(Path(directory) / "config.json"), "a-secure-password")
            loaded = store.load()
            loaded["proxy"].update({
                "password": "node-secret",
                "uuid": "123e4567-e89b-12d3-a456-426614174000",
                "advanced": {
                    "transport": {
                        "token": "nested-secret",
                        "accessToken": "camel-secret",
                        "X-Api-Key": "header-secret",
                        "Cookie": "session=browser-secret",
                        "Proxy-Authorization": "Basic proxy-secret",
                    },
                    "label": "safe",
                },
            })
            self.assertIn("admin", loaded)
            public = public_config(loaded)
            self.assertNotIn("admin", public)
            self.assertEqual(public["proxy"]["password"], REDACTED_VALUE)
            self.assertEqual(public["proxy"]["uuid"], REDACTED_VALUE)
            self.assertEqual(public["proxy"]["advanced"]["transport"]["token"], REDACTED_VALUE)
            self.assertEqual(public["proxy"]["advanced"]["transport"]["accessToken"], REDACTED_VALUE)
            self.assertEqual(public["proxy"]["advanced"]["transport"]["X-Api-Key"], REDACTED_VALUE)
            self.assertEqual(public["proxy"]["advanced"]["transport"]["Cookie"], REDACTED_VALUE)
            self.assertEqual(public["proxy"]["advanced"]["transport"]["Proxy-Authorization"], REDACTED_VALUE)
            self.assertEqual(public["proxy"]["advanced"]["label"], "safe")

    def test_redacted_values_restore_only_for_same_proxy_identity(self):
        current = default_config("a-secure-password")
        current["proxy"].update({
            "password": "node-secret",
            "tls": True,
            "server_name": "proxy-endpoint.example",
            "advanced": {"auth": {"token": "nested-secret"}},
        })
        public = public_config(current)
        restored = restore_redacted_config(public, current)
        self.assertEqual(restored["proxy"]["password"], "node-secret")
        self.assertEqual(restored["proxy"]["advanced"]["auth"]["token"], "nested-secret")
        public["proxy"]["server"] = "new-proxy.example"
        with self.assertRaisesRegex(ValueError, "必须重新填写"):
            restore_redacted_config(public, current)

        changed_sni = public_config(current)
        changed_sni["proxy"]["server_name"] = "other-endpoint.example"
        with self.assertRaisesRegex(ValueError, "必须重新填写"):
            restore_redacted_config(changed_sni, current)

        changed_transport = public_config(current)
        changed_transport["proxy"]["advanced"]["transport"] = {"type": "ws", "path": "/other"}
        with self.assertRaisesRegex(ValueError, "必须重新填写"):
            restore_redacted_config(changed_transport, current)

        current_with_tls_details = default_config("a-secure-password")
        current_with_tls_details["proxy"].update({
            "password": "node-secret",
            "tls": {"enabled": True, "alpn": ["h2"]},
        })
        changed_tls_details = public_config(current_with_tls_details)
        changed_tls_details["proxy"]["tls"]["alpn"] = ["http/1.1"]
        with self.assertRaisesRegex(ValueError, "必须重新填写"):
            restore_redacted_config(changed_tls_details, current_with_tls_details)

    def test_store_preserves_newer_admin_record_during_stale_apply_save(self):
        with tempfile.TemporaryDirectory() as directory:
            store = ConfigStore(str(Path(directory) / "config.json"), "a-secure-password")
            stale_candidate = store.load()
            old_admin = stale_candidate["admin"]
            new_admin = hash_password("new-secure-password")
            self.assertTrue(store.replace_admin(old_admin, new_admin))
            stale_candidate["gateway"]["mixed_port"] = 9999
            store.save_preserving_admin(stale_candidate)
            loaded = store.load()
            self.assertEqual(loaded["admin"], new_admin)
            self.assertEqual(loaded["gateway"]["mixed_port"], 9999)

    def test_store_load_uses_isolated_memory_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            store = ConfigStore(str(path), "a-secure-password")
            first = store.load()
            first["gateway"]["mixed_port"] = 9999
            self.assertNotEqual(store.load()["gateway"]["mixed_port"], 9999)
            on_disk = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(store.load(), on_disk)

    def test_store_rejects_non_object_or_oversized_state(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text("[]", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "JSON 对象"):
                ConfigStore(str(path), "unused-password")
            path.write_bytes(b"{" + b" " * (8 * 1024 * 1024) + b"}")
            with self.assertRaisesRegex(ValueError, "过大"):
                ConfigStore(str(path), "unused-password")

    def test_excluded_uid_is_bounded_and_normalized(self):
        cfg = default_config("a-secure-password")
        cfg["gateway"]["exclude_uid"] = [1001, 1001, 986]
        self.assertEqual(validate_config(cfg)["gateway"]["exclude_uid"], [986, 1001])
        cfg["gateway"]["exclude_uid"] = [-1]
        with self.assertRaisesRegex(ValueError, "无效 UID"):
            validate_config(cfg)


if __name__ == "__main__":
    unittest.main()
