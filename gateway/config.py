import copy
import ipaddress
import json
import os
import re
import tempfile
import threading
import uuid
from pathlib import Path

from .auth import hash_password
from .catalog import DIRECT_DOMAINS, PROXY_DOMAINS


DOMAIN_RE = re.compile(r"^(?:\*\.)?(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$", re.I)
SUPPORTED_TYPES = {"socks", "http", "shadowsocks", "vmess", "vless", "trojan", "hysteria2", "anytls"}
SHADOWSOCKS_METHODS = {
    "2022-blake3-aes-128-gcm", "2022-blake3-aes-256-gcm", "aes-128-gcm",
    "aes-256-gcm", "chacha20-ietf-poly1305",
}
RESERVED_ADVANCED_KEYS = {"type", "tag", "server", "server_port"}


def default_config(initial_password: str) -> dict:
    return {
        "version": 1,
        "admin": hash_password(initial_password),
        "gateway": {
            "lan_interface": "",
            "enable_ipv6": False,
            "mixed_port": 7890,
            "log_level": "info",
            "exclude_uid": [],
        },
        "proxy": {
            "type": "socks",
            "tag": "proxy",
            "server": "127.0.0.1",
            "server_port": 1080,
            "version": "5",
        },
        "routing": {
            "direct_domains": list(DIRECT_DOMAINS),
            "proxy_domains": list(PROXY_DOMAINS),
            "direct_cidrs": [],
            "block_quic": False,
        },
    }


def _domain(value: str) -> str:
    value = value.strip().lower().lstrip(".")
    if not DOMAIN_RE.fullmatch(value):
        raise ValueError(f"无效域名：{value}")
    return value.removeprefix("*.")


def _host(value: object) -> str:
    host = str(value).strip()
    if not host or len(host) > 253 or any(char.isspace() or ord(char) < 32 for char in host):
        raise ValueError("代理服务器地址不合法")
    try:
        ipaddress.ip_address(host.strip("[]"))
        return host.strip("[]")
    except ValueError:
        if not DOMAIN_RE.fullmatch(host):
            raise ValueError("代理服务器地址必须是有效域名或 IP")
        return host.lower()


def _validate_json_tree(value: object, depth: int = 0) -> None:
    if depth > 12:
        raise ValueError("高级节点参数嵌套过深")
    if value is None or isinstance(value, (bool, int, float)):
        if isinstance(value, float) and (value != value or value in {float("inf"), float("-inf")}):
            raise ValueError("高级节点参数不能包含非有限数字")
        return
    if isinstance(value, str):
        if len(value) > 8192 or any(ord(char) < 9 for char in value):
            raise ValueError("高级节点参数字符串不合法或过长")
        return
    if isinstance(value, list):
        if len(value) > 512:
            raise ValueError("高级节点参数数组过长")
        for item in value:
            _validate_json_tree(item, depth + 1)
        return
    if isinstance(value, dict):
        if len(value) > 256:
            raise ValueError("高级节点参数字段过多")
        for key, item in value.items():
            if not isinstance(key, str) or not key or len(key) > 128 or any(ord(char) < 32 for char in key):
                raise ValueError("高级节点参数键名不合法")
            _validate_json_tree(item, depth + 1)
        return
    raise ValueError("高级节点参数包含不支持的类型")


def validate_config(raw: dict) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("配置必须是 JSON 对象")
    cfg = copy.deepcopy(raw)
    gateway = cfg.get("gateway")
    proxy = cfg.get("proxy")
    routing = cfg.get("routing")
    if not all(isinstance(x, dict) for x in (gateway, proxy, routing)):
        raise ValueError("配置缺少 gateway、proxy 或 routing")

    interface = str(gateway.get("lan_interface", "")).strip()
    if interface and not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,32}", interface):
        raise ValueError("LAN 网卡名称不合法")
    gateway["lan_interface"] = interface
    gateway["enable_ipv6"] = bool(gateway.get("enable_ipv6", False))
    port = int(gateway.get("mixed_port", 7890))
    if not 1024 <= port <= 65535:
        raise ValueError("本地代理端口需在 1024–65535 之间")
    gateway["mixed_port"] = port
    exclude_uid = gateway.get("exclude_uid", [])
    if not isinstance(exclude_uid, list) or len(exclude_uid) > 32:
        raise ValueError("exclude_uid 必须是最多 32 项的 UID 列表")
    if any(isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 4_294_967_295 for value in exclude_uid):
        raise ValueError("exclude_uid 包含无效 UID")
    gateway["exclude_uid"] = sorted(set(exclude_uid))
    if gateway.get("log_level") not in {"debug", "info", "warn", "error"}:
        gateway["log_level"] = "info"

    ptype = str(proxy.get("type", ""))
    if ptype not in SUPPORTED_TYPES:
        raise ValueError(f"暂不支持的节点类型：{ptype}")
    proxy["server"] = _host(proxy.get("server", ""))
    proxy["server_port"] = int(proxy.get("server_port", 0))
    if not 1 <= proxy["server_port"] <= 65535:
        raise ValueError("代理服务器端口不合法")
    proxy["tag"] = "proxy"
    proxy["name"] = str(proxy.get("name", "")).strip()[:80]
    for secret_key in ("password", "username", "uuid", "server_name"):
        if len(str(proxy.get(secret_key, ""))) > 1024:
            raise ValueError(f"{secret_key} 内容过长")
    advanced = proxy.get("advanced", {})
    if not isinstance(advanced, dict) or len(json.dumps(advanced, ensure_ascii=False)) > 64 * 1024:
        raise ValueError("高级节点参数必须是小于 64 KB 的 JSON 对象")
    _validate_json_tree(advanced)
    if RESERVED_ADVANCED_KEYS & set(advanced):
        raise ValueError("高级节点参数不能覆盖 type、tag、server 或 server_port")
    proxy["advanced"] = advanced
    if ptype in {"vmess", "vless"}:
        try:
            proxy["uuid"] = str(uuid.UUID(str(proxy.get("uuid", "")).strip()))
        except ValueError as exc:
            raise ValueError("VMess/VLESS 节点需要有效 UUID") from exc
    if ptype in {"trojan", "hysteria2", "anytls", "shadowsocks"} and not str(proxy.get("password", "")):
        raise ValueError(f"{ptype} 节点需要密码")
    if ptype == "shadowsocks" and proxy.get("method") not in SHADOWSOCKS_METHODS:
        raise ValueError("Shadowsocks 加密方式不受支持")

    for key in ("direct_domains", "proxy_domains"):
        values = routing.get(key, [])
        if not isinstance(values, list) or len(values) > 500:
            raise ValueError(f"{key} 必须是最多 500 项的列表")
        routing[key] = sorted({_domain(str(v)) for v in values if str(v).strip()})
    conflicts = []
    for direct in routing["direct_domains"]:
        for proxied in routing["proxy_domains"]:
            if direct == proxied or direct.endswith("." + proxied) or proxied.endswith("." + direct):
                conflicts.append(f"{direct} / {proxied}")
                if len(conflicts) == 5:
                    break
        if len(conflicts) == 5:
            break
    if conflicts:
        raise ValueError(f"直连和代理规则存在域名层级冲突：{', '.join(conflicts)}")
    cidrs = routing.get("direct_cidrs", [])
    if not isinstance(cidrs, list) or len(cidrs) > 200:
        raise ValueError("直连网段必须是最多 200 项的列表")
    try:
        routing["direct_cidrs"] = sorted({str(ipaddress.ip_network(str(v), strict=False)) for v in cidrs})
    except ValueError as exc:
        raise ValueError(f"无效直连网段：{exc}") from exc
    routing["block_quic"] = bool(routing.get("block_quic", False))
    cfg["version"] = 1
    return cfg


def public_config(cfg: dict) -> dict:
    value = copy.deepcopy(cfg)
    value.pop("admin", None)
    return value


class ConfigStore:
    def __init__(self, path: str, initial_password: str):
        self.path = Path(path)
        self._lock = threading.RLock()
        self._cache: dict | None = None
        if not self.path.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.save(default_config(initial_password))
        else:
            with self.path.open("r", encoding="utf-8") as handle:
                self._cache = json.load(handle)

    def load(self) -> dict:
        with self._lock:
            if self._cache is None:
                with self.path.open("r", encoding="utf-8") as handle:
                    self._cache = json.load(handle)
            return copy.deepcopy(self._cache)

    def save(self, cfg: dict) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, temp_path = tempfile.mkstemp(prefix=".config-", dir=self.path.parent)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump(cfg, handle, ensure_ascii=False, indent=2)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.chmod(temp_path, 0o600)
                os.replace(temp_path, self.path)
                self._cache = copy.deepcopy(cfg)
            finally:
                if os.path.exists(temp_path):
                    os.unlink(temp_path)
