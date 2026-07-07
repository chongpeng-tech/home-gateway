#!/usr/bin/env python3
"""Root-only ShellCrash subscription updater used by the systemd path unit."""

import ipaddress
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit


QUEUE = Path("/run/home-gateway-subscription")
REQUEST = QUEUE / "request.json"
RESULT = QUEUE / "result.json"
SHELLCRASH = Path("/etc/ShellCrash")
CONFIG = SHELLCRASH / "configs/ShellCrash.cfg"
YAML = SHELLCRASH / "yamls/config.yaml"
ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")


def write_result(request_id: str, ok: bool, message: str) -> None:
    payload = {"id": request_id, "ok": ok, "message": message, "updated_at": int(time.time())}
    descriptor, name = tempfile.mkstemp(prefix=".result-", dir=QUEUE)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(name, 0o640)
        try:
            shutil.chown(name, user="root", group="home-gateway")
        except LookupError:
            pass
        os.replace(name, RESULT)
    finally:
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass


def validate_request(data: object) -> tuple[str, str]:
    if not isinstance(data, dict) or not ID_PATTERN.fullmatch(str(data.get("id", ""))):
        raise ValueError("订阅更新请求无效")
    request_id = str(data["id"])
    url = data.get("url")
    if not isinstance(url, str) or not (1 <= len(url) <= 4096):
        raise ValueError("订阅链接格式不正确")
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError("订阅链接必须是有效的 HTTPS 地址")
    if any(ord(char) < 32 or char == "|" for char in url):
        raise ValueError("订阅链接包含不允许的字符")
    host = parsed.hostname
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
        raise ValueError("订阅链接不能指向本机地址")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None and not literal.is_global:
        raise ValueError("订阅链接不能指向内网地址")
    return request_id, url


def replace_setting(text: str, key: str, value: str) -> str:
    line = f"{key}={value}"
    pattern = re.compile(rf"^{re.escape(key)}=.*$", re.MULTILINE)
    if pattern.search(text):
        return pattern.sub(line, text, count=1)
    return text.rstrip("\n") + "\n" + line + "\n"


def update_shellcrash(url: str) -> None:
    if not CONFIG.is_file() or not (SHELLCRASH / "start.sh").is_file():
        raise RuntimeError("未找到 ShellCrash 安装目录")
    config_backup = CONFIG.with_suffix(".cfg.home-gateway-before-import")
    yaml_backup = YAML.with_suffix(".yaml.home-gateway-before-import")
    config_stat = CONFIG.stat()
    yaml_stat = YAML.stat() if YAML.is_file() else None
    original = CONFIG.read_text(encoding="utf-8", errors="strict")
    shutil.copy2(CONFIG, config_backup)
    os.chmod(config_backup, 0o600)
    if YAML.is_file():
        shutil.copy2(YAML, yaml_backup)
        os.chmod(yaml_backup, 0o600)
    updated = replace_setting(original, "Https", "")
    updated = replace_setting(updated, "Url", shlex.quote(url))
    descriptor, name = tempfile.mkstemp(prefix=".ShellCrash.cfg-", dir=CONFIG.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(updated)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(name, CONFIG.stat().st_mode & 0o777)
        os.chown(name, CONFIG.stat().st_uid, CONFIG.stat().st_gid)
        os.replace(name, CONFIG)
    finally:
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass

    try:
        completed = subprocess.run(
            [str(SHELLCRASH / "start.sh"), "update_config"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=125,
            check=False,
        )
        if completed.returncode != 0:
            raise RuntimeError("ShellCrash 无法读取此订阅")
        active = subprocess.run(
            ["systemctl", "is-active", "--quiet", "shellcrash.service"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8,
        )
        if active.returncode != 0:
            raise RuntimeError("ShellCrash 更新后未正常启动")
    except Exception:
        shutil.copyfile(config_backup, CONFIG)
        os.chmod(CONFIG, config_stat.st_mode & 0o777)
        os.chown(CONFIG, config_stat.st_uid, config_stat.st_gid)
        if yaml_backup.is_file() and yaml_stat is not None:
            shutil.copyfile(yaml_backup, YAML)
            os.chmod(YAML, yaml_stat.st_mode & 0o777)
            os.chown(YAML, yaml_stat.st_uid, yaml_stat.st_gid)
        subprocess.run(
            ["systemctl", "restart", "shellcrash.service"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, check=False,
        )
        raise


def main() -> int:
    request_id = "0" * 32
    try:
        if os.geteuid() != 0:
            raise RuntimeError("订阅更新助手必须由 root 运行")
        request_stat = REQUEST.lstat()
        if not stat.S_ISREG(request_stat.st_mode) or request_stat.st_uid == 0 or request_stat.st_mode & 0o077:
            raise ValueError("订阅请求文件权限不安全")
        data = json.loads(REQUEST.read_text(encoding="utf-8"))
        if isinstance(data, dict) and ID_PATTERN.fullmatch(str(data.get("id", ""))):
            request_id = str(data["id"])
        request_id, url = validate_request(data)
        REQUEST.unlink(missing_ok=True)
        update_shellcrash(url)
        write_result(request_id, True, "订阅已更新，ShellCrash 已重新加载节点")
        return 0
    except Exception as exc:
        REQUEST.unlink(missing_ok=True)
        message = str(exc) if isinstance(exc, (ValueError, RuntimeError)) else "订阅更新失败，已恢复原配置"
        write_result(request_id, False, message)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
