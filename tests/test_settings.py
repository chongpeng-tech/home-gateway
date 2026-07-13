import unittest

from gateway.settings import Settings


class SettingsTests(unittest.TestCase):
    def test_defaults_match_production_entry_point(self):
        settings = Settings.from_env({})
        self.assertEqual(settings.host, "0.0.0.0")
        self.assertEqual(settings.port, 8088)
        self.assertTrue(settings.execute)
        self.assertFalse(settings.secure_cookie)
        self.assertEqual(settings.initial_password, "")

    def test_environment_values_are_typed(self):
        settings = Settings.from_env({
            "HG_LISTEN_HOST": "127.0.0.1",
            "HG_LISTEN_PORT": "18088",
            "HG_STATE_PATH": "state.json",
            "HG_SINGBOX_CONFIG": "sing-box.json",
            "HG_INITIAL_PASSWORD": "local-password",
            "HG_DEMO": "1",
            "HG_MAX_WORKERS": "12",
            "HG_SECURE_COOKIE": "1",
            "HG_ALLOWED_HOSTS": "gateway.example, gateway.internal",
        })
        self.assertEqual(settings.port, 18088)
        self.assertEqual(settings.max_workers, 12)
        self.assertFalse(settings.execute)
        self.assertTrue(settings.secure_cookie)
        self.assertEqual(settings.allowed_hosts, ("gateway.example", "gateway.internal"))

    def test_invalid_numeric_values_fail_early(self):
        for env in ({"HG_LISTEN_PORT": "abc"}, {"HG_LISTEN_PORT": "70000"}, {"HG_MAX_WORKERS": "7"}):
            with self.subTest(env=env), self.assertRaises(ValueError):
                Settings.from_env(env)
        with self.assertRaises(ValueError):
            Settings.from_env({"HG_ALLOWED_HOSTS": ",".join(f"host-{index}" for index in range(33))})


if __name__ == "__main__":
    unittest.main()
