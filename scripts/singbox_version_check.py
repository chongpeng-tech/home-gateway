#!/usr/bin/env python3
# Managed by Home Gateway
"""Fail closed when the installed sing-box leaves the audited 1.12 series."""

from __future__ import annotations

import os
import re
import stat
import subprocess
from pathlib import Path


BINARY = Path("/usr/bin/sing-box")


def parse_supported_version(output: str) -> tuple[int, int, int]:
    match = re.search(r"(?<!\d)(\d+)\.(\d+)\.(\d+)(?!\d)", output)
    if not match:
        raise ValueError("无法识别 sing-box 版本")
    version = tuple(map(int, match.groups()))
    if not ((1, 12, 0) <= version < (1, 13, 0)):
        raise ValueError(f"Home Gateway 当前只支持 sing-box 1.12.x，当前为 {version}")
    return version


def main() -> int:
    metadata = BINARY.lstat()
    if not stat.S_ISREG(metadata.st_mode) or stat.S_ISLNK(metadata.st_mode) \
            or metadata.st_uid != 0 or metadata.st_mode & 0o022 or not os.access(BINARY, os.X_OK):
        raise SystemExit("sing-box 二进制属主、权限或类型不安全")
    try:
        completed = subprocess.run(
            [str(BINARY), "version"], text=True, capture_output=True,
            timeout=5, check=False, env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"},
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SystemExit("无法执行 sing-box 版本检查") from exc
    if completed.returncode != 0:
        raise SystemExit("sing-box 版本命令执行失败")
    try:
        parse_supported_version(completed.stdout)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
