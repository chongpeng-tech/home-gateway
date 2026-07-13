#!/usr/bin/env python3
# Managed by Home Gateway
"""Root-only ShellCrash subscription updater used by the systemd path unit."""

import ipaddress
import json
import os
import signal
import socket
import re
import secrets
import shlex
import stat
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

try:
    import pwd
    import grp
except ImportError:  # pragma: no cover - Linux-only helper, imported by tests on Windows
    pwd = None
    grp = None


QUEUE = Path("/run/home-gateway-subscription")
ROOT_RUNTIME = Path("/run/home-gateway-subscription-root")
REQUEST = QUEUE / "request.json"
RESULT = QUEUE / "result.json"
SHELLCRASH = Path("/etc/ShellCrash")
CONFIG = SHELLCRASH / "configs/ShellCrash.cfg"
YAML = SHELLCRASH / "yamls/config.yaml"
ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
MAX_REQUEST_BYTES = 16 * 1024
MAX_SHELLCRASH_FILE_BYTES = 16 * 1024 * 1024
SYSTEMCTL = "/usr/bin/systemctl"


class TerminationRequested(RuntimeError):
    pass


def _handle_termination(signum, _frame) -> None:  # noqa: ANN001
    raise TerminationRequested(f"订阅更新收到终止信号 {signum}，正在回滚")


def _stop_transient(unit_name: str) -> None:
    try:
        subprocess.run(
            [SYSTEMCTL, "stop", f"{unit_name}.service"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        pass


def _atomic_write(destination: Path, payload: bytes, *, uid: int, gid: int, mode: int) -> None:
    """Write without ever applying privileged metadata through a pathname."""
    descriptor, name = tempfile.mkstemp(prefix=f".{destination.name}-", dir=destination.parent)
    try:
        os.fchmod(descriptor, mode)
        os.fchown(descriptor, uid, gid)
        view = memoryview(payload)
        while view:
            written = os.write(descriptor, view)
            if written <= 0:
                raise OSError("无法写入原子临时文件")
            view = view[written:]
        os.fsync(descriptor)
        metadata = os.fstat(descriptor)
        current = Path(name).lstat()
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_nlink != 1
            or current.st_dev != metadata.st_dev
            or current.st_ino != metadata.st_ino
        ):
            raise RuntimeError("原子临时文件在提交前被替换")
        os.replace(name, destination)
        directory_flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_DIRECTORY", 0)
        directory_descriptor = os.open(destination.parent, directory_flags)
        try:
            os.fsync(directory_descriptor)
        finally:
            os.close(directory_descriptor)
    finally:
        os.close(descriptor)
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass


def _read_regular_file(path: Path, *, max_bytes: int) -> bytes:
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    try:
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1 or metadata.st_size > max_bytes:
            raise RuntimeError(f"文件类型、链接数或大小不安全：{path}")
        current = path.lstat()
        if current.st_dev != metadata.st_dev or current.st_ino != metadata.st_ino:
            raise RuntimeError(f"文件在读取时被替换：{path}")
        chunks: list[bytes] = []
        remaining = max_bytes + 1
        while remaining:
            chunk = os.read(descriptor, min(1024 * 1024, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        payload = b"".join(chunks)
        if len(payload) > max_bytes:
            raise RuntimeError(f"文件过大：{path}")
        return payload
    finally:
        os.close(descriptor)


def _secure_file_permissions(path: Path, *, uid: int = 0, gid: int = 0, mode: int = 0o600) -> None:
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    try:
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
            raise RuntimeError(f"文件权限修复目标不安全：{path}")
        os.fchown(descriptor, uid, gid)
        os.fchmod(descriptor, mode)
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def write_result(request_id: str, ok: bool, message: str) -> None:
    payload = {"id": request_id, "ok": ok, "message": message, "updated_at": int(time.time())}
    if grp is None:
        raise RuntimeError("当前系统无法查询 home-gateway 组")
    try:
        gateway_gid = grp.getgrnam("home-gateway").gr_gid
    except KeyError as exc:
        raise RuntimeError("未找到 home-gateway 系统组") from exc
    encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    _atomic_write(RESULT, encoded, uid=0, gid=gateway_gid, mode=0o640)


def _global_addresses(host: str, port: int) -> set[str]:
    try:
        records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise ValueError("订阅域名无法安全解析") from exc
    addresses = {record[4][0].split("%", 1)[0] for record in records if record[4]}
    if not addresses:
        raise ValueError("订阅域名没有可用地址")
    for address in addresses:
        try:
            parsed = ipaddress.ip_address(address)
        except ValueError as exc:
            raise ValueError("订阅域名返回了无效地址") from exc
        if not parsed.is_global:
            raise ValueError("订阅域名解析到了本机或内网地址")
    return addresses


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
    try:
        port = parsed.port or 443
    except ValueError as exc:
        raise ValueError("订阅链接端口不正确") from exc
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
    if literal is None:
        _global_addresses(host, port)
    return request_id, url


def _secure_root_path(path: Path, *, directory: bool = False, executable: bool = False) -> os.stat_result:
    try:
        metadata = path.lstat()
    except FileNotFoundError as exc:
        raise RuntimeError(f"缺少 ShellCrash 路径：{path}") from exc
    expected_type = stat.S_ISDIR(metadata.st_mode) if directory else stat.S_ISREG(metadata.st_mode)
    if not expected_type or stat.S_ISLNK(metadata.st_mode):
        raise RuntimeError(f"ShellCrash 路径类型不安全：{path}")
    if metadata.st_uid != 0 or metadata.st_mode & 0o022:
        raise RuntimeError(f"ShellCrash 路径必须由 root 所有且不可被组/其他用户写：{path}")
    if not directory and metadata.st_nlink != 1:
        raise RuntimeError(f"ShellCrash 文件不能是硬链接：{path}")
    if executable and not metadata.st_mode & 0o100:
        raise RuntimeError(f"ShellCrash 启动脚本不可执行：{path}")
    return metadata


def validate_shellcrash_paths() -> None:
    _secure_root_path(SHELLCRASH, directory=True)
    _secure_root_path(CONFIG.parent, directory=True)
    _secure_root_path(YAML.parent, directory=True)
    _secure_root_path(SHELLCRASH / "start.sh", executable=True)
    _secure_root_path(CONFIG)
    if YAML.exists() or YAML.is_symlink():
        _secure_root_path(YAML)


def read_request_securely() -> tuple[dict, os.stat_result]:
    if pwd is None:
        raise RuntimeError("当前系统无法查询 home-gateway 用户")
    try:
        expected_uid = pwd.getpwnam("home-gateway").pw_uid
    except KeyError as exc:
        raise RuntimeError("未找到 home-gateway 系统用户") from exc
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(REQUEST, flags)
    try:
        metadata = os.fstat(descriptor)
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_uid != expected_uid
            or metadata.st_mode & 0o077
            or metadata.st_nlink != 1
            or metadata.st_size > MAX_REQUEST_BYTES
        ):
            raise ValueError("订阅请求文件权限不安全")
        current = REQUEST.lstat()
        if current.st_dev != metadata.st_dev or current.st_ino != metadata.st_ino:
            raise ValueError("订阅请求文件在读取时被替换")
        with os.fdopen(descriptor, "r", encoding="utf-8", errors="strict") as stream:
            descriptor = -1
            raw = stream.read(MAX_REQUEST_BYTES + 1)
        if len(raw.encode("utf-8")) > MAX_REQUEST_BYTES:
            raise ValueError("订阅请求文件过大")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("订阅更新请求无效")
        return data, metadata
    finally:
        if descriptor >= 0:
            os.close(descriptor)


def _atomic_backup(source: Path, destination: Path) -> None:
    payload = _read_regular_file(source, max_bytes=MAX_SHELLCRASH_FILE_BYTES)
    _atomic_write(destination, payload, uid=0, gid=0, mode=0o600)


def _restore_backup(backup: Path, destination: Path) -> None:
    _atomic_backup(backup, destination)


def replace_setting(text: str, key: str, value: str) -> str:
    line = f"{key}={value}"
    pattern = re.compile(rf"^{re.escape(key)}=.*$", re.MULTILINE)
    found = False
    output = []
    for existing in text.splitlines():
        if pattern.fullmatch(existing):
            if not found:
                output.append(line)
                found = True
            continue
        output.append(existing)
    if not found:
        output.append(line)
    return "\n".join(output) + "\n"


def update_shellcrash(url: str) -> None:
    validate_shellcrash_paths()
    runtime_metadata = _secure_root_path(ROOT_RUNTIME, directory=True)
    if runtime_metadata.st_mode & 0o077:
        raise RuntimeError("订阅更新 root 运行目录权限不安全")
    config_backup = CONFIG.with_suffix(".cfg.home-gateway-before-import")
    yaml_backup = YAML.with_suffix(".yaml.home-gateway-before-import")
    yaml_existed = YAML.is_file()
    original = CONFIG.read_text(encoding="utf-8", errors="strict")
    _atomic_backup(CONFIG, config_backup)
    if yaml_existed:
        _atomic_backup(YAML, yaml_backup)
    updated = replace_setting(original, "Https", "")
    updated = replace_setting(updated, "Url", shlex.quote(url))

    try:
        _atomic_write(CONFIG, updated.encode("utf-8"), uid=0, gid=0, mode=0o600)
        parsed_url = urlsplit(url)
        pinned_host = parsed_url.hostname.encode("idna").decode("ascii").lower().rstrip(".")
        pinned_port = parsed_url.port or 443
        pinned_addresses = sorted(_global_addresses(pinned_host, pinned_port))
        hosts_path = ROOT_RUNTIME / f"hosts-{secrets.token_hex(16)}"
        hosts_lines = ["127.0.0.1 localhost", "::1 localhost"]
        hosts_lines.extend(f"{address} {pinned_host}" for address in pinned_addresses)
        _atomic_write(hosts_path, ("\n".join(hosts_lines) + "\n").encode(), uid=0, gid=0, mode=0o600)
        unit_name = f"home-gateway-subscription-{secrets.token_hex(8)}"
        update_command = [
            "/usr/bin/systemd-run", "--quiet", "--wait", "--collect", "--service-type=exec",
            f"--unit={unit_name}", "--property=IPAddressDeny=any",
            f"--property=BindReadOnlyPaths={hosts_path}:/etc/hosts",
            "--property=PrivateTmp=yes", "--property=ProtectHome=yes",
            "--property=PrivateDevices=yes", "--property=ProtectSystem=strict",
            f"--property=ReadWritePaths={SHELLCRASH}",
            "--property=ProtectClock=yes", "--property=ProtectControlGroups=yes",
            "--property=ProtectHostname=yes", "--property=ProtectKernelLogs=yes",
            "--property=ProtectKernelModules=yes", "--property=ProtectKernelTunables=yes",
            "--property=ProtectProc=invisible", "--property=ProcSubset=pid",
            "--property=RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX AF_NETLINK",
            "--property=RestrictNamespaces=yes", "--property=RestrictRealtime=yes",
            "--property=RestrictSUIDSGID=yes", "--property=LockPersonality=yes",
            "--property=MemoryDenyWriteExecute=yes", "--property=SystemCallArchitectures=native",
            "--property=NoNewPrivileges=yes", "--property=RuntimeMaxSec=130",
            "--property=TimeoutStopSec=5",
        ]
        update_command.extend(f"--property=IPAddressAllow={address}" for address in pinned_addresses)
        update_command.extend(["--", str(SHELLCRASH / "start.sh"), "update_config"])
        try:
            completed = subprocess.run(
                update_command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=140,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            _stop_transient(unit_name)
            raise RuntimeError("ShellCrash 订阅更新超时并已停止") from exc
        hosts_path.unlink(missing_ok=True)
        if completed.returncode != 0:
            raise RuntimeError("ShellCrash 无法在仅允许订阅公网地址的隔离网络中读取此订阅")
        active = subprocess.run(
            [SYSTEMCTL, "is-active", "--quiet", "shellcrash.service"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8,
        )
        if active.returncode != 0:
            raise RuntimeError("ShellCrash 更新后未正常启动")
        _secure_root_path(CONFIG)
        _secure_file_permissions(CONFIG)
        if YAML.exists() or YAML.is_symlink():
            _secure_root_path(YAML)
            _secure_file_permissions(YAML)
    except Exception:
        if "unit_name" in locals():
            _stop_transient(unit_name)
        if "hosts_path" in locals():
            hosts_path.unlink(missing_ok=True)
        _restore_backup(config_backup, CONFIG)
        if yaml_backup.is_file() and yaml_existed:
            _restore_backup(yaml_backup, YAML)
        elif not yaml_existed:
            YAML.unlink(missing_ok=True)
        subprocess.run(
            [SYSTEMCTL, "restart", "shellcrash.service"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, check=False,
        )
        raise


def main() -> int:
    request_id = "0" * 32
    try:
        signal.signal(signal.SIGTERM, _handle_termination)
        signal.signal(signal.SIGINT, _handle_termination)
        if os.geteuid() != 0:
            raise RuntimeError("订阅更新助手必须由 root 运行")
        data, _request_stat = read_request_securely()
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
