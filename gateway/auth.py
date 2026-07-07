import hashlib
import hmac
import os
import secrets
import threading
import time
from dataclasses import dataclass


ITERATIONS = 310_000
MIN_ITERATIONS = 100_000
MAX_ITERATIONS = 2_000_000


def hash_password(password: str, salt: bytes | None = None) -> dict:
    if not isinstance(password, str) or not 8 <= len(password) <= 256:
        raise ValueError("管理密码长度需要在 8–256 个字符之间")
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return {"salt": salt.hex(), "hash": digest.hex(), "iterations": ITERATIONS}


def verify_password(password: str, record: dict) -> bool:
    if not isinstance(password, str) or len(password) > 256:
        return False
    try:
        iterations = int(record.get("iterations", ITERATIONS))
        salt_hex = record["salt"]
        hash_hex = record["hash"]
        if not MIN_ITERATIONS <= iterations <= MAX_ITERATIONS:
            return False
        if not isinstance(salt_hex, str) or len(salt_hex) != 32:
            return False
        if not isinstance(hash_hex, str) or len(hash_hex) != 64:
            return False
        actual = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode(),
            bytes.fromhex(salt_hex),
            iterations,
        )
        return hmac.compare_digest(actual.hex(), hash_hex)
    except (KeyError, TypeError, ValueError):
        return False


@dataclass
class Session:
    csrf: str
    expires_at: float


class SessionStore:
    def __init__(self, ttl: int = 12 * 3600, max_sessions: int = 64):
        self.ttl = ttl
        self.max_sessions = max_sessions
        self._sessions: dict[str, Session] = {}
        self._lock = threading.RLock()

    def create(self) -> tuple[str, Session]:
        with self._lock:
            self.cleanup()
            while len(self._sessions) >= self.max_sessions:
                oldest = min(self._sessions, key=lambda key: self._sessions[key].expires_at)
                self._sessions.pop(oldest, None)
            token = secrets.token_urlsafe(32)
            session = Session(secrets.token_urlsafe(24), time.time() + self.ttl)
            self._sessions[token] = session
            return token, session

    def get(self, token: str | None) -> Session | None:
        if not token:
            return None
        with self._lock:
            session = self._sessions.get(token)
            if not session or session.expires_at <= time.time():
                self._sessions.pop(token, None)
                return None
            return session

    def remove(self, token: str | None) -> None:
        if token:
            with self._lock:
                self._sessions.pop(token, None)

    def clear(self) -> None:
        with self._lock:
            self._sessions.clear()

    def cleanup(self) -> None:
        with self._lock:
            now = time.time()
            for token in [k for k, v in self._sessions.items() if v.expires_at <= now]:
                self._sessions.pop(token, None)
