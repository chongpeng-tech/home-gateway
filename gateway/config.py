import copy
import ipaddress
import json
import os
import re
import stat
import tempfile
import threading
import uuid
from pathlib import Path

from .auth import INSECURE_PASSWORDS, hash_password
from .catalog import DIRECT_DOMAINS, PROXY_DOMAINS


DOMAIN_RE = re.compile(r"^(?:\*\.)?(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$", re.I)
SUPPORTED_TYPES = {"socks", "http", "shadowsocks", "vmess", "vless", "trojan", "hysteria2", "anytls"}
SHADOWSOCKS_METHODS = {
    "2022-blake3-aes-128-gcm", "2022-blake3-aes-256-gcm", "aes-128-gcm",
    "aes-256-gcm", "chacha20-ietf-poly1305",
}
RESERVED_ADVANCED_KEYS = {"type", "tag", "server", "server_port"}
REDACTED_VALUE = "__REDACTED__"
MAX_STATE_BYTES = 8 * 1024 * 1024
SENSITIVE_FIELD_NAMES = {
    "access_token", "api_key", "api_secret", "auth_token", "authorization",
    "bearer_token", "client_secret", "credential", "credentials", "password",
    "cookie", "cookies", "passphrase", "passwd", "pre_shared_key", "private_key",
    "proxy_authorization", "psk", "refresh_token", "secret", "secret_key",
    "set_cookie", "shared_secret", "token", "uuid",
}
SENSITIVE_FIELD_COMPACT = {item.replace("_", "") for item in SENSITIVE_FIELD_NAMES}
SENSITIVE_FIELD_SUFFIXES = (
    "_api_key", "_api_secret", "_auth_token", "_authorization", "_cookie", "_cookies",
    "_credential", "_credentials", "_password", "_passphrase", "_passwd",
    "_pre_shared_key", "_private_key", "_psk", "_refresh_token", "_secret",
    "_secret_key", "_shared_secret", "_token", "_uuid",
)
def default_config(initial_password: str) -> dict:
    if not isinstance(initial_password, str) or not initial_password \
            or initial_password.casefold() in INSECURE_PASSWORDS:
        raise ValueError("首次启动必须通过 HG_INITIAL_PASSWORD 设置非默认的管理密码")
    return {
        "version": 1,
        "admin": hash_password(initial_password),
        "gateway": {
            "lan_interface": "",
            "wifi_interface": "",
            "wifi_mode": "smart",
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
            raise ValueError("代理服务器地址必须是有效域名或 IP") from None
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


def _sensitive_key(value: object) -> bool:
    if not isinstance(value, str):
        return False
    # Sing-box extensions and imported node formats are not consistent about
    # snake_case.  Split camelCase/PascalCase before normalizing so values such
    # as privateKey, accessToken and X-Api-Key cannot slip into API responses.
    separated = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", value.strip())
    normalized = re.sub(r"[^a-z0-9]+", "_", separated.lower()).strip("_")
    compact = normalized.replace("_", "")
    return (
        normalized in SENSITIVE_FIELD_NAMES
        or compact in SENSITIVE_FIELD_COMPACT
        or any(normalized.endswith(suffix) for suffix in SENSITIVE_FIELD_SUFFIXES)
    )


def redact_sensitive(value: object) -> object:
    """Return a browser-safe deep copy with secrets replaced by a sentinel."""
    if isinstance(value, dict):
        redacted = {}
        for key, item in value.items():
            if _sensitive_key(key) and item not in (None, ""):
                redacted[key] = REDACTED_VALUE
            else:
                redacted[key] = redact_sensitive(item)
        return redacted
    if isinstance(value, list):
        return [redact_sensitive(item) for item in value]
    return copy.deepcopy(value)


def _contains_redacted(value: object) -> bool:
    if value == REDACTED_VALUE:
        return True
    if isinstance(value, dict):
        return any(_contains_redacted(item) for item in value.values())
    if isinstance(value, list):
        return any(_contains_redacted(item) for item in value)
    return False


def _proxy_binding(value: object) -> object:
    """Bind credentials to every non-secret connection parameter."""
    if not isinstance(value, dict):
        raise ValueError("配置缺少有效的 proxy")
    # SNI, TLS verification, transports and advanced options can change the
    # logical peer even when host and port stay the same.  Redacting both sides
    # keeps credential values comparable without exposing them while requiring
    # every non-secret endpoint semantic to remain identical.
    binding = copy.deepcopy(value)
    binding.pop("name", None)
    binding.pop("tag", None)
    advanced = binding.pop("advanced", {})
    tls_value = binding.pop("tls", False)
    server_name = binding.pop("server_name", "")
    insecure = binding.pop("insecure", False)
    tls_details = {}
    if isinstance(tls_value, dict):
        tls_enabled = tls_value.get("enabled", True) is not False
        tls_details = copy.deepcopy(tls_value)
        server_name = server_name or tls_details.get("server_name", "")
        insecure = bool(insecure or tls_details.get("insecure", False))
    else:
        tls_enabled = bool(tls_value)
    binding = {
        key: item for key, item in binding.items()
        if item is not None and item != "" and item is not False and item != [] and item != {}
    }
    if binding.get("type") == "socks":
        binding.setdefault("version", "5")
    if advanced:
        binding["advanced"] = advanced
    if tls_enabled:
        tls_details["enabled"] = True
        if server_name:
            tls_details["server_name"] = server_name
        if insecure:
            tls_details["insecure"] = True
        binding["tls"] = tls_details
    return redact_sensitive(binding)


def restore_redacted_config(incoming: dict, current: dict) -> dict:
    """Restore sentinels only for the same proxy and the exact secret path.

    A browser may round-trip the redacted public configuration.  Reusing an old
    credential after the user changes any endpoint semantics is unsafe, so a
    non-secret proxy parameter change requires every secret again.
    """
    if not isinstance(incoming, dict) or not isinstance(current, dict):
        raise ValueError("配置必须是 JSON 对象")
    candidate = copy.deepcopy(incoming)
    if not _contains_redacted(candidate):
        return candidate
    same_proxy = _proxy_binding(candidate.get("proxy")) == _proxy_binding(current.get("proxy"))

    def restore(new: object, old: object, key: str | None = None) -> object:
        if new == REDACTED_VALUE:
            if not _sensitive_key(key):
                raise ValueError("脱敏占位符只能用于敏感字段")
            if not same_proxy:
                raise ValueError("更换代理端点或任一非敏感连接参数时必须重新填写敏感字段")
            if old is None or old == REDACTED_VALUE:
                raise ValueError("敏感字段没有可恢复的原值，请重新填写")
            return copy.deepcopy(old)
        if isinstance(new, dict):
            old_dict = old if isinstance(old, dict) else {}
            return {item_key: restore(item, old_dict.get(item_key), item_key) for item_key, item in new.items()}
        if isinstance(new, list):
            old_list = old if isinstance(old, list) else []
            return [restore(item, old_list[index] if index < len(old_list) else None) for index, item in enumerate(new)]
        return copy.deepcopy(new)

    return restore(candidate, current)  # type: ignore[return-value]


def validate_config(raw: dict) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("配置必须是 JSON 对象")
    if _contains_redacted(raw):
        raise ValueError("配置中仍有未恢复的脱敏占位符")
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
    wifi_interface = str(gateway.get("wifi_interface", "")).strip()
    if wifi_interface and not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,32}", wifi_interface):
        raise ValueError("Wi-Fi 网卡名称不合法")
    gateway["wifi_interface"] = wifi_interface
    wifi_mode = str(gateway.get("wifi_mode", "smart")).strip().lower()
    if wifi_mode not in {"smart", "direct"}:
        raise ValueError("Wi-Fi 模式只能是 smart 或 direct")
    gateway["wifi_mode"] = wifi_mode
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
    tls_value = proxy.get("tls", False)
    if not isinstance(tls_value, (bool, dict)):
        raise ValueError("tls 必须是布尔值或 JSON 对象")
    if isinstance(tls_value, dict):
        if not isinstance(tls_value.get("enabled", True), bool) \
                or "insecure" in tls_value and not isinstance(tls_value["insecure"], bool):
            raise ValueError("tls.enabled 与 tls.insecure 必须是布尔值")
        if len(json.dumps(tls_value, ensure_ascii=False)) > 64 * 1024:
            raise ValueError("tls 配置必须小于 64 KB")
        _validate_json_tree(tls_value)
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
    return redact_sensitive(value)  # type: ignore[return-value]


class ConfigStore:
    def __init__(self, path: str, initial_password: str, *, create: bool = True):
        self.path = Path(path)
        self._lock = threading.RLock()
        self._cache: dict | None = None
        if not self.path.exists():
            if not create:
                raise FileNotFoundError("Home Gateway 状态文件不存在")
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.save(default_config(initial_password))
        else:
            self._cache = self._read_file()

    def _read_file(self) -> dict:
        flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(self.path, flags)
        try:
            metadata = os.fstat(descriptor)
            current = self.path.lstat()
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1 \
                    or current.st_dev != metadata.st_dev or current.st_ino != metadata.st_ino:
                raise ValueError("状态文件类型或链接数不安全")
            if metadata.st_size > MAX_STATE_BYTES:
                raise ValueError("状态文件过大")
            payload = b""
            while len(payload) <= MAX_STATE_BYTES:
                chunk = os.read(descriptor, min(1024 * 1024, MAX_STATE_BYTES - len(payload) + 1))
                if not chunk:
                    break
                payload += chunk
            if len(payload) > MAX_STATE_BYTES:
                raise ValueError("状态文件过大")
            value = json.loads(payload.decode("utf-8", errors="strict"))
            if not isinstance(value, dict):
                raise ValueError("状态文件必须是 JSON 对象")
            return value
        finally:
            os.close(descriptor)

    def load(self) -> dict:
        with self._lock:
            self._load_locked()
            return copy.deepcopy(self._cache)

    def save(self, cfg: dict) -> None:
        with self._lock:
            self._write_locked(cfg)

    def save_preserving_admin(self, cfg: dict) -> None:
        """Save a configuration mutation without overwriting a newer password."""
        with self._lock:
            current = self._load_locked()
            candidate = copy.deepcopy(cfg)
            candidate["admin"] = copy.deepcopy(current["admin"])
            self._write_locked(candidate)

    def replace_admin(self, expected: dict, replacement: dict) -> bool:
        """Atomically replace the password record if it is still current."""
        with self._lock:
            current = self._load_locked()
            if current.get("admin") != expected:
                return False
            candidate = copy.deepcopy(current)
            candidate["admin"] = copy.deepcopy(replacement)
            self._write_locked(candidate)
            return True

    def _load_locked(self) -> dict:
        if self._cache is None:
            self._cache = self._read_file()
        return self._cache

    def _write_locked(self, cfg: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_path = tempfile.mkstemp(prefix=".config-", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                if hasattr(os, "fchmod"):
                    os.fchmod(handle.fileno(), 0o600)
                json.dump(cfg, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            if not hasattr(os, "fchmod"):
                os.chmod(temp_path, 0o600)
            os.replace(temp_path, self.path)
            if os.name == "posix":
                directory = os.open(self.path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
            self._cache = copy.deepcopy(cfg)
        finally:
            if os.path.exists(temp_path):
                os.unlink(temp_path)
