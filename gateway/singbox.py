import copy
import json
import os
import re
import secrets
import stat
import subprocess
import tempfile
import threading
import time
from pathlib import Path


RULE_BASE = "https://raw.githubusercontent.com/SagerNet"
GEOSITE_REVISION = "78b3060edf15391f4eb3df2a4a02e5a18870097e"
GEOIP_REVISION = "a508a0a09d30111e0ab5a0d9a3de1aff832d72b4"
MAX_CONFIG_BYTES = 8 * 1024 * 1024
WIFI_MODE_MARKER_PATH = Path("/var/lib/home-gateway-status/wifi-mode.json")
MAX_WIFI_MODE_MARKER_BYTES = 128
WIFI_INTERFACE_RE = re.compile(r"^[A-Za-z0-9_.-]{1,15}$")


def _fsync_directory(path: Path) -> None:
    if os.name != "posix":
        return
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _atomic_bytes(path: Path, payload: bytes, mode: int = 0o640) -> None:
    descriptor, temporary = tempfile.mkstemp(prefix=".home-gateway-rollback-", dir=path.parent)
    try:
        if hasattr(os, "fchmod"):
            os.fchmod(descriptor, mode)
        else:  # Windows-only compatibility for repository tests.
            os.chmod(temporary, mode)
        view = memoryview(payload)
        while view:
            written = os.write(descriptor, view)
            if written <= 0:
                raise OSError("cannot write sing-box configuration")
            view = view[written:]
        os.fsync(descriptor)
        os.close(descriptor)
        descriptor = -1
        os.replace(temporary, path)
        _fsync_directory(path.parent)
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def _read_existing_config(path: Path) -> bytes | None:
    try:
        current = path.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(current.st_mode) or not stat.S_ISREG(current.st_mode):
        raise ValueError("现有 sing-box 配置不是安全的普通文件")
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    try:
        metadata = os.fstat(descriptor)
        latest = path.lstat()
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1 \
                or metadata.st_size > MAX_CONFIG_BYTES \
                or latest.st_dev != metadata.st_dev or latest.st_ino != metadata.st_ino:
            raise ValueError("现有 sing-box 配置的类型、链接数或大小不安全")
        payload = b""
        while len(payload) <= MAX_CONFIG_BYTES:
            chunk = os.read(descriptor, min(1024 * 1024, MAX_CONFIG_BYTES - len(payload) + 1))
            if not chunk:
                break
            payload += chunk
        if len(payload) > MAX_CONFIG_BYTES:
            raise ValueError("现有 sing-box 配置过大")
        return payload
    finally:
        os.close(descriptor)


def _mode_marker_payload(interface: str, mode: str) -> bytes:
    if not isinstance(interface, str) or not WIFI_INTERFACE_RE.fullmatch(interface):
        raise ValueError("Wi-Fi interface is invalid")
    if mode not in {"smart", "direct"}:
        raise ValueError("Wi-Fi mode must be smart or direct")
    return (
        json.dumps(
            {"interface": interface, "mode": mode, "version": 1},
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        ) + "\n"
    ).encode("ascii")


def _validate_mode_marker_payload(payload: bytes) -> dict:
    if not payload or len(payload) > MAX_WIFI_MODE_MARKER_BYTES:
        raise ValueError("Wi-Fi mode marker has an unsafe size")
    try:
        value = json.loads(payload.decode("ascii"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Wi-Fi mode marker is invalid") from exc
    if not isinstance(value, dict) or set(value) != {"interface", "mode", "version"} \
            or type(value.get("version")) is not int or value["version"] != 1 \
            or not isinstance(value.get("interface"), str) \
            or not WIFI_INTERFACE_RE.fullmatch(value["interface"]) \
            or value.get("mode") not in {"smart", "direct"} \
            or payload != _mode_marker_payload(value["interface"], value["mode"]):
        raise ValueError("Wi-Fi mode marker schema is invalid")
    return value


def _open_mode_marker_directory(path: Path) -> int:
    try:
        current = path.parent.lstat()
    except FileNotFoundError as exc:
        raise ValueError("Wi-Fi mode state directory is missing") from exc
    expected_uid = os.geteuid() if hasattr(os, "geteuid") else current.st_uid
    expected_gid = os.getegid() if hasattr(os, "getegid") else current.st_gid
    if stat.S_ISLNK(current.st_mode) or not stat.S_ISDIR(current.st_mode) \
            or stat.S_IMODE(current.st_mode) != 0o750 \
            or current.st_uid != expected_uid or current.st_gid != expected_gid:
        raise ValueError("Wi-Fi mode state directory is unsafe")
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) \
        | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path.parent, flags)
    try:
        metadata = os.fstat(descriptor)
        latest = path.parent.lstat()
        if not stat.S_ISDIR(metadata.st_mode) \
                or stat.S_IMODE(metadata.st_mode) != 0o750 \
                or metadata.st_uid != expected_uid or metadata.st_gid != expected_gid \
                or (metadata.st_dev, metadata.st_ino) != (current.st_dev, current.st_ino) \
                or (latest.st_dev, latest.st_ino) != (metadata.st_dev, metadata.st_ino):
            raise ValueError("Wi-Fi mode state directory changed while opening")
        return descriptor
    except Exception:
        os.close(descriptor)
        raise


def _read_existing_mode_marker(path: Path) -> bytes | None:
    directory = _open_mode_marker_directory(path)
    try:
        try:
            current = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
        except FileNotFoundError:
            return None
        parent = os.fstat(directory)
        if not stat.S_ISREG(current.st_mode) or current.st_nlink != 1 \
                or stat.S_IMODE(current.st_mode) != 0o640 \
                or current.st_uid != parent.st_uid or current.st_gid != parent.st_gid \
                or current.st_size > MAX_WIFI_MODE_MARKER_BYTES:
            raise ValueError("existing Wi-Fi mode marker is unsafe")
        flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path.name, flags, dir_fd=directory)
        try:
            metadata = os.fstat(descriptor)
            latest = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1 \
                    or stat.S_IMODE(metadata.st_mode) != 0o640 \
                    or metadata.st_uid != parent.st_uid or metadata.st_gid != parent.st_gid \
                    or (metadata.st_dev, metadata.st_ino) != (current.st_dev, current.st_ino) \
                    or (latest.st_dev, latest.st_ino) != (metadata.st_dev, metadata.st_ino) \
                    or metadata.st_size != current.st_size:
                raise ValueError("existing Wi-Fi mode marker changed while opening")
            payload = os.read(descriptor, MAX_WIFI_MODE_MARKER_BYTES + 1)
            after = os.fstat(descriptor)
            latest_after = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
            if os.read(descriptor, 1) or len(payload) != metadata.st_size \
                    or (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns) != \
                    (metadata.st_dev, metadata.st_ino, metadata.st_size,
                     metadata.st_mtime_ns, metadata.st_ctime_ns) \
                    or (latest_after.st_dev, latest_after.st_ino) != \
                    (metadata.st_dev, metadata.st_ino):
                raise ValueError("existing Wi-Fi mode marker changed while reading")
        finally:
            os.close(descriptor)
        _validate_mode_marker_payload(payload)
        return payload
    finally:
        os.close(directory)


def _write_mode_marker(path: Path, payload: bytes) -> None:
    _validate_mode_marker_payload(payload)
    directory = _open_mode_marker_directory(path)
    temporary = ""
    descriptor = -1
    try:
        for _attempt in range(16):
            temporary = f".wifi-mode-{secrets.token_hex(8)}.tmp"
            try:
                descriptor = os.open(
                    temporary,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_CLOEXEC", 0)
                    | getattr(os, "O_NOFOLLOW", 0),
                    0o640,
                    dir_fd=directory,
                )
                break
            except FileExistsError:
                continue
        if descriptor < 0:
            raise OSError("cannot create Wi-Fi mode marker temporary file")
        os.fchmod(descriptor, 0o640)
        view = memoryview(payload)
        while view:
            written = os.write(descriptor, view)
            if written <= 0:
                raise OSError("cannot write Wi-Fi mode marker")
            view = view[written:]
        os.fsync(descriptor)
        metadata = os.fstat(descriptor)
        parent = os.fstat(directory)
        if metadata.st_nlink != 1 or metadata.st_uid != parent.st_uid \
                or metadata.st_gid != parent.st_gid or stat.S_IMODE(metadata.st_mode) != 0o640:
            raise OSError("Wi-Fi mode marker temporary file metadata is unsafe")
        os.close(descriptor)
        descriptor = -1
        os.replace(temporary, path.name, src_dir_fd=directory, dst_dir_fd=directory)
        temporary = ""
        os.fsync(directory)
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        if temporary:
            try:
                os.unlink(temporary, dir_fd=directory)
            except FileNotFoundError:
                pass
        os.close(directory)


def _remove_mode_marker(path: Path, expected_payloads: set[bytes]) -> None:
    directory = _open_mode_marker_directory(path)
    try:
        try:
            before = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
        except FileNotFoundError:
            return
        parent = os.fstat(directory)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 \
                or stat.S_IMODE(before.st_mode) != 0o640 \
                or before.st_uid != parent.st_uid or before.st_gid != parent.st_gid \
                or before.st_size > MAX_WIFI_MODE_MARKER_BYTES:
            raise ValueError("existing Wi-Fi mode marker is unsafe")
        flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path.name, flags, dir_fd=directory)
        try:
            opened = os.fstat(descriptor)
            if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
                raise ValueError("Wi-Fi mode marker changed before removal")
            payload = os.read(descriptor, MAX_WIFI_MODE_MARKER_BYTES + 1)
            after = os.fstat(descriptor)
            if os.read(descriptor, 1) or len(payload) != opened.st_size \
                    or (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns) != \
                    (opened.st_dev, opened.st_ino, opened.st_size,
                     opened.st_mtime_ns, opened.st_ctime_ns):
                raise ValueError("Wi-Fi mode marker changed while reading for removal")
        finally:
            os.close(descriptor)
        _validate_mode_marker_payload(payload)
        if payload not in expected_payloads:
            raise ValueError("Wi-Fi mode marker no longer matches this apply transaction")
        latest = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
        if (latest.st_dev, latest.st_ino, latest.st_mode, latest.st_nlink,
                latest.st_uid, latest.st_gid, latest.st_size, latest.st_mtime_ns,
                latest.st_ctime_ns) != (
                before.st_dev, before.st_ino, before.st_mode, before.st_nlink,
                before.st_uid, before.st_gid, before.st_size, before.st_mtime_ns,
                before.st_ctime_ns,
        ):
            raise ValueError("Wi-Fi mode marker changed before removal")
        os.unlink(path.name, dir_fd=directory)
        os.fsync(directory)
    finally:
        os.close(directory)


def _adguard_dns() -> tuple[str, int] | None:
    value = os.environ.get("HG_ADGUARD_DNS", "").strip()
    if not value:
        return None
    host, separator, port = value.rpartition(":")
    if not separator or not host:
        return value, 53
    try:
        parsed_port = int(port)
    except ValueError:
        return None
    return (host, parsed_port) if 1 <= parsed_port <= 65535 else None


def _tls(proxy: dict) -> dict | None:
    raw = proxy.get("tls", False)
    if isinstance(raw, dict):
        if raw.get("enabled", True) is False:
            return None
        tls = copy.deepcopy(raw)
        tls["enabled"] = True
    elif raw is True:
        tls = {"enabled": True}
    else:
        return None
    if proxy.get("server_name"):
        tls["server_name"] = proxy["server_name"]
    if proxy.get("insecure"):
        tls["insecure"] = True
    return tls


def normalize_outbound(proxy: dict) -> dict:
    p = copy.deepcopy(proxy)
    advanced = p.pop("advanced", {})
    p["tag"] = "proxy"
    for ui_only in ("name", "tls", "server_name", "insecure"):
        p.pop(ui_only, None)
    tls = _tls(proxy)
    if tls:
        p["tls"] = tls
    if p["type"] == "socks":
        p.setdefault("version", "5")
    base = {k: v for k, v in p.items() if v not in ("", None, False)}
    return {**advanced, **base, "type": proxy["type"], "tag": "proxy", "server": proxy["server"], "server_port": proxy["server_port"]}


def render_singbox(cfg: dict) -> dict:
    gateway = cfg["gateway"]
    routing = cfg["routing"]
    tun = {
        "type": "tun",
        "tag": "tun-in",
        "interface_name": "hg-tun0",
        # Keep the TUN point-to-point link away from Docker's commonly allocated
        # 172.17.0.0/16-172.30.0.0/16 bridge ranges.
        "address": ["172.31.255.1/30"],
        "mtu": 1500,
        "auto_route": True,
        "auto_redirect": True,
        "strict_route": True,
        "stack": "system",
    }
    if gateway.get("enable_ipv6"):
        tun["address"].append("fdfe:dcba:9876::1/126")
    lan_interface = gateway.get("lan_interface")
    wifi_interface = gateway.get("wifi_interface")
    wifi_direct = wifi_interface and gateway.get("wifi_mode") == "direct"
    if lan_interface:
        # An explicit LAN allowlist must include the hotspot in smart mode.
        # In direct mode, limiting capture to the wired LAN naturally leaves
        # hotspot clients for Shadowrocket or another device-local proxy.
        tun["include_interface"] = [lan_interface]
        if wifi_interface and not wifi_direct and wifi_interface != lan_interface:
            tun["include_interface"].append(wifi_interface)
    elif wifi_direct:
        tun["exclude_interface"] = [wifi_interface]
    if gateway.get("exclude_uid"):
        tun["exclude_uid"] = gateway["exclude_uid"]

    rules = [
        {"action": "sniff"},
        {"type": "logical", "mode": "or", "rules": [{"protocol": "dns"}, {"port": 53}], "action": "hijack-dns"},
    ]
    # Reject QUIC before route rules can match it. Browsers then fall back to
    # TCP/TLS, which makes domain-based split routing deterministic.
    if routing.get("block_quic"):
        rules.append({"network": "udp", "port": 443, "action": "reject"})
    rules.append({"ip_is_private": True, "action": "route", "outbound": "direct"})
    if routing["proxy_domains"]:
        rules.append({"domain_suffix": routing["proxy_domains"], "action": "route", "outbound": "proxy"})
    if routing["direct_domains"]:
        rules.append({"domain_suffix": routing["direct_domains"], "action": "route", "outbound": "direct"})
    if routing["direct_cidrs"]:
        rules.append({"ip_cidr": routing["direct_cidrs"], "action": "route", "outbound": "direct"})
    rules.extend([
        {"rule_set": "geosite-cn", "action": "route", "outbound": "direct"},
        {"rule_set": "geoip-cn", "action": "route", "outbound": "direct"},
    ])

    adguard = _adguard_dns()
    dns_servers = [
        {"type": "https", "tag": "dns-cn", "server": "223.5.5.5", "tls": {"enabled": True, "server_name": "dns.alidns.com"}},
        {"type": "tls", "tag": "dns-global", "server": "8.8.8.8", "detour": "proxy"},
    ]
    dns_rules = [
        {"domain_suffix": routing["direct_domains"], "action": "route", "server": "dns-cn"},
        {"domain_suffix": routing["proxy_domains"], "action": "route", "server": "dns-global"},
        {"rule_set": "geosite-cn", "action": "route", "server": "dns-cn"},
    ]
    if adguard:
        dns_servers.insert(0, {"type": "udp", "tag": "dns-filter", "server": adguard[0], "server_port": adguard[1]})
        dns_rules.insert(0, {"inbound": ["tun-in"], "action": "route", "server": "dns-filter"})

    inbounds = [
        tun,
        {"type": "mixed", "tag": "mixed-in", "listen": "127.0.0.1", "listen_port": gateway["mixed_port"]},
    ]
    if adguard:
        inbounds.append({"type": "direct", "tag": "dns-upstream-in", "listen": "127.0.0.1", "listen_port": 5353})

    return {
        "log": {"level": gateway["log_level"], "timestamp": True},
        "dns": {
            "servers": dns_servers,
            "rules": dns_rules,
            "final": "dns-global",
            "strategy": "ipv4_only" if not gateway.get("enable_ipv6") else "prefer_ipv4",
        },
        "inbounds": inbounds,
        "outbounds": [normalize_outbound(cfg["proxy"]), {"type": "direct", "tag": "direct"}],
        "route": {
            "rules": rules,
            "rule_set": [
                {"type": "remote", "tag": "geosite-cn", "format": "binary", "url": f"{RULE_BASE}/sing-geosite/{GEOSITE_REVISION}/geosite-geolocation-cn.srs", "download_detour": "proxy"},
                {"type": "remote", "tag": "geoip-cn", "format": "binary", "url": f"{RULE_BASE}/sing-geoip/{GEOIP_REVISION}/geoip-cn.srs", "download_detour": "proxy"},
            ],
            "default_domain_resolver": "dns-cn",
            "auto_detect_interface": True,
            "final": "proxy",
        },
        "experimental": {"cache_file": {"enabled": True, "path": "/var/lib/sing-box/cache.db"}},
    }


class SystemController:
    def __init__(
        self,
        singbox_config: str,
        execute: bool = True,
        wifi_mode_marker: str | Path = WIFI_MODE_MARKER_PATH,
    ):
        self.singbox_config = Path(singbox_config)
        self.wifi_mode_marker = Path(wifi_mode_marker)
        self.execute = execute
        self.status_cache_ttl = max(0.5, min(float(os.environ.get("HG_STATUS_CACHE_TTL", "3")), 30.0))
        self._status_cache: tuple[float, dict] | None = None
        self._lock = threading.RLock()

    def _run(self, args: list[str], timeout: int = 20) -> subprocess.CompletedProcess:
        if not self.execute:
            return subprocess.CompletedProcess(args, 0, stdout="演示模式", stderr="")
        try:
            return subprocess.run(args, text=True, capture_output=True, timeout=timeout, check=False)
        except subprocess.TimeoutExpired as exc:
            return subprocess.CompletedProcess(args, 124, stdout=exc.stdout or "", stderr="命令执行超时")
        except FileNotFoundError:
            return subprocess.CompletedProcess(args, 127, stdout="", stderr=f"命令不存在：{args[0]}")

    def status(self) -> dict:
        with self._lock:
            now = time.monotonic()
            if self._status_cache and now - self._status_cache[0] < self.status_cache_ttl:
                return dict(self._status_cache[1])
            version = self._run(["/usr/bin/sing-box", "version"])
            active = self._run(["/usr/bin/systemctl", "is-active", "sing-box"])
            forwarding = Path("/proc/sys/net/ipv4/ip_forward")
            status = {
                "installed": version.returncode == 0,
                "version": version.stdout.splitlines()[0] if version.returncode == 0 and version.stdout else "未安装",
                "active": active.returncode == 0 and active.stdout.strip() == "active",
                "service": active.stdout.strip() or active.stderr.strip() or "unknown",
                "ip_forward": forwarding.exists() and forwarding.read_text().strip() == "1",
                "demo": not self.execute,
            }
            self._status_cache = (now, status)
            return dict(status)

    def _restore_config(self, previous: bytes | None) -> None:
        if previous is None:
            self.singbox_config.unlink(missing_ok=True)
            _fsync_directory(self.singbox_config.parent)
            recovered = self._run(["/usr/bin/systemctl", "stop", "sing-box"])
        else:
            _atomic_bytes(self.singbox_config, previous)
            recovered = self._run(["/usr/bin/systemctl", "restart", "sing-box"])
        if recovered.returncode != 0:
            detail = recovered.stderr or recovered.stdout or "sing-box rollback failed"
            raise OSError(detail[-1000:])

    def apply(self, cfg: dict) -> tuple[bool, str]:
        with self._lock:
            rendered = render_singbox(cfg)
            gateway = cfg.get("gateway", {})
            wifi_interface = gateway.get("wifi_interface", "")
            marker_payload = None
            if wifi_interface:
                try:
                    marker_payload = _mode_marker_payload(wifi_interface, gateway.get("wifi_mode"))
                except ValueError as exc:
                    return False, str(exc)
            marker_action = self.execute and (
                marker_payload is not None or self.wifi_mode_marker.parent.exists()
            )
            self.singbox_config.parent.mkdir(parents=True, exist_ok=True)
            previous_marker = None
            try:
                previous = _read_existing_config(self.singbox_config)
                if marker_action:
                    previous_marker = _read_existing_mode_marker(self.wifi_mode_marker)
            except (OSError, ValueError) as exc:
                return False, str(exc)
            fd, temp_path = tempfile.mkstemp(prefix=".home-gateway-", suffix=".json", dir=self.singbox_config.parent)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump(rendered, handle, ensure_ascii=False, separators=(",", ":"))
                    handle.flush()
                    os.fsync(handle.fileno())
                check = self._run(["/usr/bin/sing-box", "check", "-c", temp_path])
                if check.returncode != 0:
                    return False, (check.stderr or check.stdout or "sing-box 配置检查失败")[-3000:]
                if self.execute:
                    os.chmod(temp_path, 0o640)
                    os.replace(temp_path, self.singbox_config)
                    _fsync_directory(self.singbox_config.parent)
                restart = self._run(["/usr/bin/systemctl", "restart", "sing-box"])
                if restart.returncode != 0:
                    detail = (restart.stderr or restart.stdout or "sing-box 重启失败")[-3000:]
                    if self.execute:
                        try:
                            self._restore_config(previous)
                        except OSError as rollback_exc:
                            return False, f"{detail}；配置回滚失败：{rollback_exc}"
                    return False, detail
                if marker_action:
                    try:
                        if marker_payload is None:
                            if previous_marker is not None:
                                _remove_mode_marker(self.wifi_mode_marker, {previous_marker})
                        else:
                            _write_mode_marker(self.wifi_mode_marker, marker_payload)
                    except (OSError, ValueError) as exc:
                        rollback_errors = []
                        config_restored = False
                        try:
                            self._restore_config(previous)
                            config_restored = True
                        except OSError as rollback_exc:
                            rollback_errors.append(f"sing-box: {rollback_exc}")
                        try:
                            if config_restored and previous_marker is not None:
                                _write_mode_marker(self.wifi_mode_marker, previous_marker)
                            elif config_restored and marker_payload is not None:
                                _remove_mode_marker(self.wifi_mode_marker, {marker_payload})
                            else:
                                uncertain_payloads = {
                                    payload for payload in (previous_marker, marker_payload)
                                    if payload is not None
                                }
                                if uncertain_payloads:
                                    _remove_mode_marker(self.wifi_mode_marker, uncertain_payloads)
                        except (OSError, ValueError) as rollback_exc:
                            rollback_errors.append(f"Wi-Fi mode: {rollback_exc}")
                        if rollback_errors:
                            return False, (
                                f"无法保存已应用的 Wi-Fi 模式：{exc}；回滚不完整："
                                + "; ".join(rollback_errors)
                            )[-3000:]
                        return False, f"无法保存已应用的 Wi-Fi 模式，已恢复原配置：{exc}"[-3000:]
                self._status_cache = None
                return True, "配置已通过检查并应用"
            finally:
                if os.path.exists(temp_path):
                    os.unlink(temp_path)

    def service(self, action: str) -> tuple[bool, str]:
        if action == "wifi-restart":
            with self._lock:
                result = self._run(["/usr/bin/systemctl", "restart", "home-gateway-wifi-ap.service"])
                return result.returncode == 0, (
                    result.stderr or result.stdout or "Wi-Fi 热点已重启"
                )[-3000:]
        if action not in {"start", "stop", "restart"}:
            return False, "不支持的服务操作"
        with self._lock:
            result = self._run(["/usr/bin/systemctl", action, "sing-box"])
            self._status_cache = None
            return result.returncode == 0, (result.stderr or result.stdout or f"已执行 {action}")[-3000:]

    def logs(self) -> str:
        result = self._run(["/usr/bin/journalctl", "-u", "sing-box", "--no-pager", "-n", "120", "--output", "short-iso"])
        return (result.stdout or result.stderr or "暂无日志")[-24000:]

    def connectivity_test(self, port: int) -> tuple[bool, str]:
        result = self._run([
            "/usr/bin/curl", "--noproxy", "", "-fsS", "--output", "/dev/null",
            "--max-time", "12", "--proxy", f"socks5h://127.0.0.1:{port}",
            "https://www.gstatic.com/generate_204",
        ])
        return result.returncode == 0, "国际网络连通正常" if result.returncode == 0 else (result.stderr.strip() or "连接测试失败")
