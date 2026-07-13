import copy
import json
import os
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
    def __init__(self, singbox_config: str, execute: bool = True):
        self.singbox_config = Path(singbox_config)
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

    def apply(self, cfg: dict) -> tuple[bool, str]:
        with self._lock:
            rendered = render_singbox(cfg)
            self.singbox_config.parent.mkdir(parents=True, exist_ok=True)
            try:
                previous = _read_existing_config(self.singbox_config)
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
                    if self.execute and previous is not None:
                        _atomic_bytes(self.singbox_config, previous)
                        self._run(["/usr/bin/systemctl", "restart", "sing-box"])
                    elif self.execute:
                        self.singbox_config.unlink(missing_ok=True)
                        _fsync_directory(self.singbox_config.parent)
                    return False, (restart.stderr or restart.stdout or "sing-box 重启失败")[-3000:]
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
