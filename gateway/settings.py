"""Typed process settings for the web service.

Keep environment parsing here. Controllers may own integration-specific options,
but the process entry point should never grow another collection of ad-hoc
``os.environ.get`` calls.
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from typing import Mapping


def _integer(env: Mapping[str, str], name: str, default: int, minimum: int, maximum: int) -> int:
    raw = env.get(name, str(default))
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} 必须是整数") from exc
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} 必须在 {minimum}–{maximum} 之间")
    return value


def _allowed_hosts(env: Mapping[str, str]) -> tuple[str, ...]:
    values = tuple(item.strip() for item in env.get("HG_ALLOWED_HOSTS", "").split(",") if item.strip())
    if len(values) > 32 or any(len(item) > 255 or any(ord(char) < 32 for char in item) for item in values):
        raise ValueError("HG_ALLOWED_HOSTS 最多包含 32 个合法主机名或 IP")
    return values


@dataclass(frozen=True)
class Settings:
    host: str = "0.0.0.0"
    port: int = 8088
    state_path: str = "/var/lib/home-gateway/config.json"
    singbox_path: str = "/etc/sing-box/config.json"
    # No known fallback password: a fresh state must be bootstrapped explicitly.
    # Existing state files remain startable because ConfigStore only consumes
    # this value when it creates the file for the first time.
    initial_password: str = ""
    execute: bool = True
    max_workers: int = 16
    secure_cookie: bool = False
    allowed_hosts: tuple[str, ...] = ()

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        source = os.environ if env is None else env
        host = source.get("HG_LISTEN_HOST", cls.host).strip()
        if not host or any(ord(char) < 32 for char in host):
            raise ValueError("HG_LISTEN_HOST 不能为空或包含控制字符")
        return cls(
            host=host,
            port=_integer(source, "HG_LISTEN_PORT", cls.port, 1, 65535),
            state_path=source.get("HG_STATE_PATH", cls.state_path),
            singbox_path=source.get("HG_SINGBOX_CONFIG", cls.singbox_path),
            initial_password=source.get("HG_INITIAL_PASSWORD", cls.initial_password),
            execute=source.get("HG_DEMO", "0") != "1",
            max_workers=_integer(source, "HG_MAX_WORKERS", cls.max_workers, 8, 64),
            secure_cookie=source.get("HG_SECURE_COOKIE", "0") == "1",
            allowed_hosts=_allowed_hosts(source),
        )

    def run_kwargs(self) -> dict:
        return asdict(self)


def main() -> None:
    from .server import run

    run(**Settings.from_env().run_kwargs())
