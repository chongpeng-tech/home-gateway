import base64
import ipaddress
import json
import os
import stat
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


MAX_ADGUARD_RESPONSE = 1024 * 1024
TAILSCALE_BINARY = "/usr/bin/tailscale"


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, _req, _fp, _code, _msg, _headers, _newurl):
        return None


ADGUARD_OPENER = build_opener(ProxyHandler({}), _NoRedirect())


def _loopback_http_base(value: str) -> str:
    value = str(value or "").strip().rstrip("/")
    try:
        parsed = urlparse(value)
        port = parsed.port
    except ValueError as exc:
        raise ValueError("HG_ADGUARD_API_URL 不是有效 URL") from exc
    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"127.0.0.1", "::1", "localhost"}
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.params
        or parsed.query
        or parsed.fragment
        or (port is not None and not 1 <= port <= 65535)
    ):
        raise ValueError("AdGuard API 仅允许使用本机 HTTP 地址")
    return value


def _run(args: list[str], timeout: int = 5) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(args, text=True, capture_output=True, timeout=timeout, check=False)
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return subprocess.CompletedProcess(args, 127, stdout="", stderr=str(exc))


def _iso_epoch(value: str | None) -> int | None:
    if not value:
        return None
    try:
        normalized = value.strip().replace("Z", "+00:00")
        parsed = datetime.fromisoformat(normalized)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return int(parsed.timestamp())
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None


def _bounded_int(value, default: int = 0, maximum: int = (1 << 63) - 1) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return max(0, min(parsed, maximum))


def _bounded_float(value, default: float = 0.0, maximum: float = 3600.0) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if parsed != parsed or parsed in {float("inf"), float("-inf")}:
        return default
    return max(0.0, min(parsed, maximum))


def _valid_ipv4(value) -> str:
    try:
        address = ipaddress.ip_address(str(value))
        return str(address) if address.version == 4 else ""
    except ValueError:
        return ""


def _fresh_json_file(path: Path, *, max_size: int = 64 * 1024, max_age: int = 15) -> dict:
    """Read a small root-produced status file without following symlinks."""
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_size > max_size:
            raise ValueError("invalid status file")
        if time.time() - info.st_mtime > max_age:
            raise ValueError("stale status file")
        raw = os.read(descriptor, max_size + 1)
        if len(raw) > max_size:
            raise ValueError("status file too large")
    finally:
        os.close(descriptor)
    value = json.loads(raw.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("invalid status document")
    return value


class NetworkOverview:
    def __init__(self) -> None:
        self.telemetry_path = Path(os.environ.get("HG_TELEMETRY_PATH", "/run/home-gateway/telemetry.json"))
        self.wifi_path = Path(os.environ.get("HG_WIFI_STATUS_PATH", "/run/home-gateway/wifi.json"))
        self.adguard_url = _loopback_http_base(os.environ.get("HG_ADGUARD_API_URL", "http://127.0.0.1:3000"))
        self.adguard_user = os.environ.get("HG_ADGUARD_API_USER", "")
        self.adguard_password = os.environ.get("HG_ADGUARD_API_PASSWORD", "")
        try:
            listen_port = int(os.environ.get("HG_LISTEN_PORT", "8088"))
        except ValueError:
            listen_port = 8088
        self.listen_port = listen_port if 1 <= listen_port <= 65535 else 8088

    def snapshot(self) -> dict:
        return {
            "generated_at": int(time.time()),
            "tailscale": self.tailscale(),
            "adguard": self.adguard(),
            "wifi": self.wifi(),
            "traffic": self.telemetry(),
        }

    def wifi(self) -> dict:
        try:
            value = _fresh_json_file(self.wifi_path)
            interface = str(value.get("interface") or "")[:32]
            ssid = str(value.get("ssid") or "")[:32]
            subnet = str(value.get("subnet") or "")[:64]
            try:
                subnet = str(ipaddress.ip_network(subnet, strict=False))
            except ValueError:
                subnet = ""
            band = str(value.get("band") or "")
            if band not in {"2.4 GHz", "5 GHz"}:
                band = ""
            mode = str(value.get("mode") or "")
            if mode not in {"smart", "direct"}:
                mode = "unknown"
            return {
                "available": True,
                "active": bool(value.get("active")),
                "interface": interface,
                "ssid": ssid,
                "subnet": subnet,
                "band": band,
                "channel": _bounded_int(value.get("channel"), maximum=196),
                "clients": _bounded_int(value.get("clients"), maximum=256),
                "mode": mode,
                "message": str(value.get("message") or "")[:160],
                "updated_at": _bounded_int(value.get("updated_at")),
            }
        except (OSError, ValueError, UnicodeDecodeError, json.JSONDecodeError):
            return {
                "available": False,
                "active": False,
                "interface": "",
                "ssid": "",
                "subnet": "",
                "band": "",
                "channel": 0,
                "clients": 0,
                "mode": "unknown",
                "message": "Wi-Fi 热点状态采集服务尚未就绪",
            }

    def tailscale(self) -> dict:
        result = _run([TAILSCALE_BINARY, "status", "--json", "--peers=false"])
        if result.returncode != 0:
            installed = Path(TAILSCALE_BINARY).is_file()
            return {
                "installed": installed,
                "online": False,
                "message": "Tailscale 已安装但需要重新登录" if installed else "Tailscale 尚未安装",
            }
        try:
            raw = json.loads(result.stdout)
        except json.JSONDecodeError:
            return {"installed": True, "online": False, "message": "Tailscale 状态无法解析"}
        if not isinstance(raw, dict):
            return {"installed": True, "online": False, "message": "Tailscale 状态格式不正确"}
        self_node = raw.get("Self") or {}
        ips = raw.get("TailscaleIPs") or self_node.get("TailscaleIPs") or []
        ipv4 = next((_valid_ipv4(ip) for ip in ips if _valid_ipv4(ip)), "")
        allowed = self_node.get("AllowedIPs") if isinstance(self_node.get("AllowedIPs"), list) else []
        lan_route = os.environ.get("HG_TAILSCALE_LAN_ROUTE", "").strip()
        expiry = _iso_epoch(self_node.get("KeyExpiry"))
        now = int(time.time())
        backend_running = raw.get("BackendState") == "Running"
        online = backend_running and bool(self_node.get("Online", True)) and bool(ipv4)
        dns_name = str(self_node.get("DNSName") or "").rstrip(".")
        device_name = dns_name.split(".", 1)[0][:63] if dns_name else ""
        return {
            "installed": True,
            "online": online,
            "ip": ipv4,
            "dns_name": device_name,
            "lan_route": lan_route,
            "route_approved": bool(lan_route) and lan_route in allowed,
            "key_expiry": expiry,
            "key_expired": bool(expiry and expiry <= now),
            "key_expires_soon": bool(expiry and now < expiry <= now + 7 * 86400),
            "admin_url": "https://login.tailscale.com/admin/machines",
            "remote_url": f"http://{ipv4}:{self.listen_port}" if ipv4 else "",
            "message": "远程连接可用" if online else "Tailscale 当前不可用于远程连接",
        }

    def _adguard_get(self, path: str) -> dict:
        request = Request(f"{self.adguard_url}{path}", headers={"Accept": "application/json"})
        if self.adguard_user:
            token = base64.b64encode(f"{self.adguard_user}:{self.adguard_password}".encode()).decode()
            request.add_header("Authorization", f"Basic {token}")
        with ADGUARD_OPENER.open(request, timeout=4) as response:
            if response.status != 200:
                raise HTTPError(request.full_url, response.status, "bad status", response.headers, None)
            raw = response.read(MAX_ADGUARD_RESPONSE + 1)
            if len(raw) > MAX_ADGUARD_RESPONSE:
                raise ValueError("AdGuard API 响应过大")
            value = json.loads(raw.decode("utf-8"))
            return value if isinstance(value, dict) else {}

    @staticmethod
    def _top_items(value, limit: int = 5) -> list[dict]:
        if not isinstance(value, list):
            return []
        items = []
        for entry in value[:limit]:
            if not isinstance(entry, dict) or not entry:
                continue
            name, count = next(iter(entry.items()))
            clean_name = str(name).strip()[:253]
            if clean_name:
                items.append({"name": clean_name, "count": _bounded_int(count)})
        return items

    def adguard(self) -> dict:
        try:
            status = self._adguard_get("/control/status")
            stats = self._adguard_get("/control/stats")
        except (OSError, ValueError, HTTPError, URLError, TimeoutError):
            try:
                installed = Path("/opt/AdGuardHome/AdGuardHome").is_file()
            except OSError:
                installed = False
            credentials = bool(self.adguard_user and self.adguard_password)
            return {
                "installed": installed,
                "running": False,
                "credentials_configured": credentials,
                "message": "AdGuard 已安装，但统计接口暂时不可用" if installed else "AdGuard Home 尚未安装",
            }
        queries = _bounded_int(stats.get("num_dns_queries"))
        blocked = min(queries, _bounded_int(stats.get("num_blocked_filtering")))
        dns_port = _bounded_int(status.get("dns_port"), 53, 65535) or 53
        return {
            "installed": True,
            "running": bool(status.get("running", True)),
            "credentials_configured": bool(self.adguard_user and self.adguard_password),
            "version": str(status.get("version") or ""),
            "dns_port": dns_port,
            "queries": queries,
            "blocked": blocked,
            "blocked_percent": round(blocked * 100 / queries, 1) if queries else 0,
            "avg_processing_ms": round(_bounded_float(stats.get("avg_processing_time")) * 1000, 2),
            "top_blocked": self._top_items(stats.get("top_blocked_domains")),
            "top_clients": self._top_items(stats.get("top_clients")),
            "message": "DNS 广告过滤正在工作",
        }

    def telemetry(self) -> dict:
        try:
            stat = self.telemetry_path.stat()
            if stat.st_size > 1024 * 1024 or time.time() - stat.st_mtime > 15:
                raise ValueError("stale")
            value = json.loads(self.telemetry_path.read_text(encoding="utf-8"))
            if not isinstance(value, dict):
                raise ValueError("invalid")
            devices = []
            raw_devices = value.get("devices") if isinstance(value.get("devices"), list) else []
            for item in raw_devices[:64]:
                if not isinstance(item, dict):
                    continue
                ip = _valid_ipv4(item.get("ip"))
                if not ip:
                    continue
                devices.append({
                    "ip": ip,
                    "mac": str(item.get("mac") or "")[:17].upper(),
                    "state": str(item.get("state") or "UNKNOWN")[:16].upper(),
                    "online": bool(item.get("online")),
                    "last_seen": _bounded_int(item.get("last_seen")),
                    "tx_bytes": _bounded_int(item.get("tx_bytes")),
                    "rx_bytes": _bounded_int(item.get("rx_bytes")),
                    "tx_rate": _bounded_int(item.get("tx_rate"), maximum=1 << 50),
                    "rx_rate": _bounded_int(item.get("rx_rate"), maximum=1 << 50),
                })
            return {
                "available": True,
                "interface": str(value.get("interface") or "")[:32],
                "cidr": str(value.get("cidr") or "")[:64],
                "rx_rate": _bounded_int(value.get("rx_rate"), maximum=1 << 50),
                "tx_rate": _bounded_int(value.get("tx_rate"), maximum=1 << 50),
                "rx_bytes": _bounded_int(value.get("rx_bytes")),
                "tx_bytes": _bounded_int(value.get("tx_bytes")),
                "online_count": sum(1 for item in devices if item["online"]),
                "devices": devices,
                "updated_at": _bounded_int(value.get("updated_at")),
                "message": "统计仅包含流量大小，不记录访问内容",
            }
        except (OSError, ValueError, json.JSONDecodeError):
            return {
                "available": False,
                "interface": "",
                "rx_rate": 0,
                "tx_rate": 0,
                "devices": [],
                "message": "流量采集服务尚未就绪",
            }
