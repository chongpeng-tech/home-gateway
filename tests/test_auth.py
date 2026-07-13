import hashlib
import unittest

from gateway.auth import ITERATIONS, SessionStore, hash_password, password_needs_rehash, verify_password


class AuthTests(unittest.TestCase):
    def test_password_round_trip(self):
        record = hash_password("correct horse battery staple")
        self.assertTrue(verify_password("correct horse battery staple", record))
        self.assertFalse(verify_password("wrong password", record))
        self.assertNotIn("correct", record["hash"])
        self.assertEqual(record["iterations"], 600_000)
        self.assertEqual(record["iterations"], ITERATIONS)
        self.assertFalse(password_needs_rehash(record))

    def test_legacy_pbkdf2_record_is_accepted_and_marked_for_upgrade(self):
        password = "legacy-password"
        salt = bytes.fromhex("11" * 16)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310_000)
        record = {"salt": salt.hex(), "hash": digest.hex(), "iterations": 310_000}
        self.assertTrue(verify_password(password, record))
        self.assertTrue(password_needs_rehash(record))

    def test_short_password_rejected(self):
        with self.assertRaises(ValueError):
            hash_password("short")
        with self.assertRaises(ValueError):
            hash_password("eight888")
        legacy = hash_password("eight888", enforce_policy=False)
        self.assertTrue(verify_password("eight888", legacy))
        with self.assertRaises(ValueError):
            hash_password("change-this-local-password")

    def test_excessively_long_password_rejected(self):
        with self.assertRaises(ValueError):
            hash_password("x" * 257)
        self.assertFalse(verify_password("x" * 257, hash_password("normal-password")))

    def test_tampered_pbkdf2_record_rejected_before_work(self):
        record = hash_password("normal-password")
        record["iterations"] = 99_999_999
        self.assertFalse(verify_password("normal-password", record))
        record = hash_password("normal-password")
        record["salt"] = "00"
        self.assertFalse(verify_password("normal-password", record))

    def test_session_creation(self):
        store = SessionStore()
        token, session = store.create()
        self.assertIs(store.get(token), session)
        store.remove(token)
        self.assertIsNone(store.get(token))

    def test_session_store_is_bounded(self):
        store = SessionStore(max_sessions=3)
        for _ in range(8):
            store.create()
        self.assertEqual(len(store._sessions), 3)
        store.clear()
        self.assertEqual(len(store._sessions), 0)


if __name__ == "__main__":
    unittest.main()
