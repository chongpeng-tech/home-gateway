import copy
import gzip
import hashlib
import hmac
import ipaddress
import json
import mimetypes
import re
import threading
import time
from dataclasses import dataclass
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .auth import SessionStore, hash_password, password_needs_rehash, verify_password
from .catalog import DIRECT_DOMAINS, DIRECT_SERVICE_GROUPS, PROXY_DOMAINS, PROXY_SERVICE_GROUPS
from .clash import ClashController, ClashError
from .config import ConfigStore, public_config, redact_sensitive, restore_redacted_config, validate_config
from .network import NetworkOverview
from .singbox import SystemController, render_singbox
from .subscription import SubscriptionBusy, SubscriptionError, SubscriptionImporter


ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
# Explicit allowlist: adding a browser asset is a security-sensitive operation.
# tests/test_project_structure.py keeps index.html references synchronized.
STATIC_FILES = frozenset({
    "index.html", "app.js", "effects.js", "login-effects.js", "styles.css", "subscription.css", "effects.css",
    "login-effects.css", "favicon.svg", "icons.svg",
    "fonts/MonaSans.woff2", "fonts/MonaSansMono.woff2",
})
HOSTNAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9._-]{0,251}[a-z0-9])?$", re.I)
ALLOWED_HOST_SUFFIXES = (".local", ".lan", ".home.arpa", ".ts.net")
ALLOWED_HOST_NETWORKS = tuple(map(ipaddress.ip_network, (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10",
    "127.0.0.0/8", "169.254.0.0/16", "::1/128", "fc00::/7", "fe80::/10",
)))


def _parse_authority(value: str) -> tuple[str, int | None]:
    if not isinstance(value, str) or not value or len(value) > 255:
        raise ValueError("authority is empty or too long")
    if any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError("authority contains whitespace or control characters")
    try:
        parsed = urlparse("//" + value)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise ValueError("authority is malformed") from exc
    if (
        not hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path
        or parsed.params
        or parsed.query
        or parsed.fragment
        or (port is not None and not 1 <= port <= 65535)
    ):
        raise ValueError("authority is malformed")
    hostname = hostname.rstrip(".")
    try:
        normalized = str(ipaddress.ip_address(hostname))
    except ValueError:
        try:
            normalized = hostname.encode("idna").decode("ascii").lower()
        except UnicodeError as exc:
            raise ValueError("hostname is malformed") from exc
        if not HOSTNAME_RE.fullmatch(normalized):
            raise ValueError("hostname is malformed") from None
    return normalized, port


@dataclass(frozen=True)
class StaticAsset:
    raw: bytes
    gzip: bytes | None
    content_type: str
    etag: str


def load_static_assets() -> dict[str, StaticAsset]:
    assets = {}
    for name in STATIC_FILES:
        path = STATIC / name
        if not path.exists():
            continue
        raw = path.read_bytes()
        content_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
        if content_type.startswith("text/") or name.endswith((".js", ".svg")):
            content_type += "; charset=utf-8"
        compressible = content_type.startswith("text/") or name.endswith((".js", ".svg"))
        compressed = gzip.compress(raw, compresslevel=6, mtime=0) if compressible and len(raw) >= 1024 else None
        etag = '"' + hashlib.sha256(raw).hexdigest()[:24] + '"'
        assets[name] = StaticAsset(raw, compressed, content_type, etag)
    return assets


class App:
    def __init__(
        self,
        state_path: str,
        singbox_path: str,
        initial_password: str,
        execute: bool,
        secure_cookie: bool = False,
        allowed_hosts: tuple[str, ...] = (),
    ):
        self.store = ConfigStore(state_path, initial_password)
        self.system = SystemController(singbox_path, execute)
        self.clash = ClashController()
        self.subscription = SubscriptionImporter()
        self.network = NetworkOverview()
        self.sessions = SessionStore()
        self.secure_cookie = secure_cookie
        self.allowed_hosts: set[str] = set()
        for value in allowed_hosts:
            host, port = _parse_authority(value)
            if port is not None:
                raise ValueError("HG_ALLOWED_HOSTS 只能填写主机名或 IP，不能包含端口")
            self.allowed_hosts.add(host)
        self.static_assets = load_static_assets()
        self.catalog = {
            "direct_domains": list(DIRECT_DOMAINS),
            "proxy_domains": list(PROXY_DOMAINS),
            "direct_groups": DIRECT_SERVICE_GROUPS,
            "proxy_groups": PROXY_SERVICE_GROUPS,
        }
        self.login_attempts: dict[str, list[float]] = {}
        self.password_attempts: dict[str, list[float]] = {}
        self.attempt_lock = threading.RLock()
        # Password verification is intentionally serialized.  Besides bounding
        # PBKDF2 CPU use, this makes password rotation and session creation an
        # atomic security boundary.
        self.auth_lock = threading.Lock()
        self.apply_lock = threading.Lock()

    def host_allowed(self, host: str) -> bool:
        if host in self.allowed_hosts:
            return True
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            return host == "localhost" or "." not in host or host.endswith(ALLOWED_HOST_SUFFIXES)
        return any(address in network for network in ALLOWED_HOST_NETWORKS)

    def _reserve_attempt(self, bucket: dict[str, list[float]], key: str, limit: int) -> bool:
        with self.attempt_lock:
            now = time.monotonic()
            for existing in list(bucket):
                recent = [stamp for stamp in bucket[existing] if now - stamp < 300]
                if recent:
                    bucket[existing] = recent
                else:
                    bucket.pop(existing, None)
            if key not in bucket and len(bucket) >= 1024:
                oldest = min(bucket, key=lambda item: bucket[item][-1])
                bucket.pop(oldest, None)
            attempts = bucket.get(key, [])
            if len(attempts) >= limit:
                return False
            bucket[key] = [*attempts, now]
            return True

    def reserve_login_attempt(self, ip: str) -> bool:
        return self._reserve_attempt(self.login_attempts, ip, 8)

    def reserve_password_attempt(self, session_token: str) -> bool:
        return self._reserve_attempt(self.password_attempts, session_token, 5)

    def clear_login_attempts(self, ip: str) -> None:
        with self.attempt_lock:
            self.login_attempts.pop(ip, None)

    def clear_password_attempts(self, session_token: str) -> None:
        with self.attempt_lock:
            self.password_attempts.pop(session_token, None)


class Handler(BaseHTTPRequestHandler):
    server_version = "HomeGateway"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    def setup(self) -> None:
        super().setup()
        self.connection.settimeout(5)

    @property
    def app(self) -> App:
        return self.server.app  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args) -> None:
        message = fmt % args
        message = re.sub(
            r"[\x00-\x1f\x7f-\x9f]",
            lambda match: f"\\x{ord(match.group(0)):02x}",
            message,
        )[:2048]
        print(f"{self.client_address[0]} - {message}")

    def end_headers(self) -> None:
        # A bounded worker belongs to the connection for its entire keep-alive
        # lifetime in http.server.  Closing after every low-volume dashboard
        # request prevents a few idle sockets from exhausting every worker.
        self.close_connection = True
        self.send_header("Connection", "close")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Permitted-Cross-Domain-Policies", "none")
        self.send_header("X-Robots-Tag", "noindex, nofollow, noarchive")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Origin-Agent-Cluster", "?1")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=(), usb=(), serial=(), bluetooth=(), interest-cohort=()")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            "connect-src 'self'; object-src 'none'; frame-src 'none'; frame-ancestors 'none'; "
            "base-uri 'none'; form-action 'self'; manifest-src 'self'; media-src 'none'; "
            "worker-src 'none'; require-trusted-types-for 'script'",
        )
        super().end_headers()

    def do_GET(self) -> None:
        if not self._guard_request("GET"):
            return
        parsed = self._parsed_target
        path = parsed.path
        if path == "/api/session":
            session = self._session()
            if not session:
                return self._json(HTTPStatus.UNAUTHORIZED, {"ok": False})
            return self._json(HTTPStatus.OK, {"ok": True, "csrf": session.csrf})
        if path == "/api/config":
            if not self._require_auth():
                return
            return self._json(HTTPStatus.OK, {"ok": True, "config": public_config(self.app.store.load())})
        if path == "/api/catalog":
            if not self._require_auth():
                return
            return self._json(HTTPStatus.OK, {
                "ok": True,
                "catalog": {
                    **self.app.catalog,
                },
            })
        if path == "/api/status":
            if not self._require_auth():
                return
            return self._json(HTTPStatus.OK, {"ok": True, "status": self.app.system.status()})
        if path == "/api/network":
            if not self._require_auth():
                return
            return self._json(HTTPStatus.OK, {"ok": True, **self.app.network.snapshot()})
        if path == "/api/logs":
            if not self._require_auth():
                return
            return self._json(HTTPStatus.OK, {"ok": True, "logs": self.app.system.logs()})
        if path == "/api/preview":
            if not self._require_auth():
                return
            preview = redact_sensitive(render_singbox(self.app.store.load()))
            return self._json(HTTPStatus.OK, {"ok": True, "preview": preview})
        if path == "/api/nodes":
            if not self._require_auth():
                return
            try:
                query = parse_qs(parsed.query, max_num_fields=4)
                group = query.get("group", [None])[0]
                return self._json(HTTPStatus.OK, {"ok": True, **self.app.clash.snapshot(group)})
            except (ClashError, ValueError) as exc:
                return self._json(HTTPStatus.BAD_GATEWAY, {"ok": False, "message": str(exc)})
        self._static(path)

    def do_POST(self) -> None:
        # Mutations are infrequent. Closing after each POST prevents unread
        # rejected bodies from being interpreted as a second pipelined request.
        self.close_connection = True
        if not self._guard_request("POST"):
            return
        path = self._parsed_target.path
        if path == "/api/login":
            return self._login()
        if not self._require_auth(csrf=True):
            return
        if path == "/api/logout":
            token = self._session_token()
            self.app.sessions.remove(token)
            return self._json(HTTPStatus.OK, {"ok": True}, clear_cookie=True)
        if path == "/api/apply":
            return self._apply()
        if path == "/api/service":
            body = self._body()
            if body is None:
                return
            action = str(body.get("action", ""))
            if action in {"wifi-smart", "wifi-direct"}:
                return self._wifi_mode(action.removeprefix("wifi-"))
            ok, message = self.app.system.service(action)
            return self._json(HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST, {"ok": ok, "message": message})
        if path == "/api/test":
            cfg = self.app.store.load()
            ok, message = self.app.system.connectivity_test(cfg["gateway"]["mixed_port"])
            return self._json(HTTPStatus.OK if ok else HTTPStatus.BAD_GATEWAY, {"ok": ok, "message": message})
        if path == "/api/nodes/test":
            body = self._body()
            if body is None:
                return
            try:
                result = self.app.clash.test_group(body.get("group"))
                return self._json(HTTPStatus.OK, {"ok": True, **result})
            except ClashError as exc:
                return self._json(HTTPStatus.BAD_GATEWAY, {"ok": False, "message": str(exc)})
        if path == "/api/nodes/select":
            body = self._body()
            if body is None:
                return
            try:
                result = self.app.clash.select(body.get("group"), body.get("node"), body.get("activate") is not False)
                return self._json(HTTPStatus.OK, {"ok": True, **result})
            except ClashError as exc:
                return self._json(HTTPStatus.BAD_GATEWAY, {"ok": False, "message": str(exc)})
        if path == "/api/nodes/subscription":
            body = self._body(max_bytes=8 * 1024)
            if body is None:
                return
            try:
                result = self.app.subscription.import_url(body.get("url"))
                snapshot = self.app.clash.snapshot()
                return self._json(HTTPStatus.OK, {
                    "ok": True,
                    **result,
                    "node_count": snapshot["selected_group"]["count"],
                    "group": snapshot["selected_group"]["name"],
                })
            except ValueError as exc:
                return self._json(HTTPStatus.BAD_REQUEST, {"ok": False, "message": str(exc)})
            except SubscriptionBusy as exc:
                return self._json(HTTPStatus.CONFLICT, {"ok": False, "message": str(exc)})
            except (SubscriptionError, ClashError) as exc:
                return self._json(HTTPStatus.BAD_GATEWAY, {"ok": False, "message": str(exc)})
        if path == "/api/password":
            return self._password()
        self._json(HTTPStatus.NOT_FOUND, {"ok": False, "message": "接口不存在"})

    def do_OPTIONS(self) -> None:
        if not self._guard_request("OPTIONS"):
            return
        self._json(HTTPStatus.METHOD_NOT_ALLOWED, {"ok": False, "message": "不支持的方法"})

    def do_TRACE(self) -> None:
        if not self._guard_request("TRACE"):
            return
        self._json(HTTPStatus.METHOD_NOT_ALLOWED, {"ok": False, "message": "不支持的方法"})

    def _guard_request(self, method: str) -> bool:
        if len(self.path) > 2048 or any(ord(char) < 32 or ord(char) == 127 for char in self.path):
            self._json(HTTPStatus.REQUEST_URI_TOO_LONG, {"ok": False, "message": "请求地址过长或不合法"})
            return False
        try:
            parsed_target = urlparse(self.path)
        except ValueError:
            self._json(HTTPStatus.BAD_REQUEST, {"ok": False, "message": "请求地址格式不合法"})
            return False
        if parsed_target.scheme or parsed_target.netloc or not parsed_target.path.startswith("/") or parsed_target.fragment:
            self._json(HTTPStatus.BAD_REQUEST, {"ok": False, "message": "仅接受规范的站内请求地址"})
            return False
        hosts = self.headers.get_all("Host", [])
        try:
            host_authority = _parse_authority(hosts[0]) if len(hosts) == 1 else None
        except ValueError:
            host_authority = None
        if host_authority is None:
            self._json(HTTPStatus.BAD_REQUEST, {"ok": False, "message": "Host 请求头不合法"})
            return False
        if not self.app.host_allowed(host_authority[0]):
            self._json(HTTPStatus.MISDIRECTED_REQUEST, {"ok": False, "message": "Host 不在家庭网关允许范围内"})
            return False
        if self.headers.get("Transfer-Encoding"):
            self._json(HTTPStatus.BAD_REQUEST, {"ok": False, "message": "不支持 Transfer-Encoding"})
            return False
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) > 1:
            self._json(HTTPStatus.BAD_REQUEST, {"ok": False, "message": "Content-Length 重复"})
            return False
        if lengths and (not re.fullmatch(r"[0-9]{1,10}", lengths[0]) or int(lengths[0]) > 256 * 1024):
            self._json(HTTPStatus.BAD_REQUEST, {"ok": False, "message": "Content-Length 不合法或过大"})
            return False
        if len(self.headers.get_all("Cookie", [])) > 1:
            self._json(HTTPStatus.BAD_REQUEST, {"ok": False, "message": "Cookie 请求头重复"})
            return False
        if self.headers.get("Expect"):
            self._json(HTTPStatus.EXPECTATION_FAILED, {"ok": False, "message": "不支持 Expect 请求头"})
            return False
        if method == "POST":
            content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if content_type != "application/json":
                self._discard_request_body()
                self._json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"ok": False, "message": "仅接受 application/json"})
                return False
            if self.headers.get("Sec-Fetch-Site", "").lower() == "cross-site":
                self._discard_request_body()
                self._json(HTTPStatus.FORBIDDEN, {"ok": False, "message": "拒绝跨站请求"})
                return False
            origins = self.headers.get_all("Origin", [])
            if len(origins) > 1:
                self._discard_request_body()
                self._json(HTTPStatus.BAD_REQUEST, {"ok": False, "message": "Origin 请求头重复"})
                return False
            if origins:
                try:
                    parsed_origin = urlparse(origins[0])
                    origin_authority = _parse_authority(parsed_origin.netloc)
                    origin_is_well_formed = (
                        parsed_origin.scheme in {"http", "https"}
                        and not parsed_origin.path
                        and not parsed_origin.params
                        and not parsed_origin.query
                        and not parsed_origin.fragment
                    )
                except ValueError:
                    origin_is_well_formed = False
                    origin_authority = None
                if not origin_is_well_formed:
                    self._discard_request_body()
                    self._json(HTTPStatus.BAD_REQUEST, {"ok": False, "message": "Origin 请求头不合法"})
                    return False
                if origin_authority != host_authority:
                    self._discard_request_body()
                    self._json(HTTPStatus.FORBIDDEN, {"ok": False, "message": "请求来源不匹配"})
                    return False
                expected_scheme = "https" if self._secure_browser_request() else "http"
                if parsed_origin.scheme != expected_scheme:
                    self._discard_request_body()
                    self._json(HTTPStatus.FORBIDDEN, {"ok": False, "message": "请求来源协议不匹配"})
                    return False
        self._parsed_target = parsed_target
        return True

    def _discard_request_body(self, max_bytes: int = 64 * 1024) -> None:
        """Drain a small rejected body so TCP clients receive the error response, not a reset."""
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return
        if 0 < length <= max_bytes:
            self.rfile.read(length)

    def _login(self) -> None:
        ip = self.client_address[0]
        if not self.app.reserve_login_attempt(ip):
            return self._json(HTTPStatus.TOO_MANY_REQUESTS, {"ok": False, "message": "尝试次数过多，请 5 分钟后再试"})
        body = self._body()
        if body is None:
            return
        if not self.app.auth_lock.acquire(timeout=0.5):
            return self._json(HTTPStatus.TOO_MANY_REQUESTS, {"ok": False, "message": "认证服务繁忙，请稍后重试"})
        try:
            password = str(body.get("password", ""))
            record = self.app.store.load().get("admin", {})
            if not verify_password(password, record):
                return self._json(HTTPStatus.UNAUTHORIZED, {"ok": False, "message": "密码不正确"})
            if password_needs_rehash(record):
                # Preserve compatibility for a valid shorter legacy password;
                # the stronger minimum applies when choosing a new password.
                upgraded = hash_password(password, enforce_policy=False)
                if not self.app.store.replace_admin(record, upgraded):
                    return self._json(HTTPStatus.CONFLICT, {"ok": False, "message": "密码状态已变化，请重新登录"})
            token, session = self.app.sessions.create()
        finally:
            self.app.auth_lock.release()
        self.app.clear_login_attempts(ip)
        self._json(HTTPStatus.OK, {"ok": True, "csrf": session.csrf}, cookie=token)

    def _apply(self) -> None:
        if not self.app.apply_lock.acquire(blocking=False):
            return self._json(HTTPStatus.CONFLICT, {"ok": False, "message": "已有配置正在应用，请稍后重试"})
        body = self._body(max_bytes=256 * 1024)
        if body is None:
            self.app.apply_lock.release()
            return
        try:
            incoming = body.get("config")
            if not isinstance(incoming, dict):
                raise ValueError("配置必须是 JSON 对象")
            current = self.app.store.load()
            restored = restore_redacted_config(incoming, current)
            candidate = validate_config({**restored, "admin": current["admin"]})
            candidate["admin"] = current["admin"]
            ok, message = self.app.system.apply(candidate)
            if ok:
                self.app.store.save_preserving_admin(candidate)
            self._json(HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST, {"ok": ok, "message": message})
        except (TypeError, ValueError, KeyError) as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"ok": False, "message": str(exc)})
        finally:
            self.app.apply_lock.release()

    def _wifi_mode(self, mode: str) -> None:
        if mode not in {"smart", "direct"}:
            return self._json(HTTPStatus.BAD_REQUEST, {"ok": False, "message": "不支持的热点模式"})
        if not self.app.apply_lock.acquire(blocking=False):
            return self._json(HTTPStatus.CONFLICT, {"ok": False, "message": "已有配置正在应用，请稍后重试"})
        try:
            current = self.app.store.load()
            candidate = copy.deepcopy(current)
            interface = str(candidate.get("gateway", {}).get("wifi_interface", ""))
            if not interface:
                return self._json(HTTPStatus.BAD_REQUEST, {"ok": False, "message": "Wi-Fi 热点尚未接入分流配置"})
            candidate["gateway"]["wifi_mode"] = mode
            candidate = validate_config(candidate)
            ok, message = self.app.system.apply(candidate)
            if ok:
                self.app.store.save_preserving_admin(candidate)
                label = "智能分流" if mode == "smart" else "手动代理"
                message = f"已切换为{label}模式"
            self._json(
                HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST,
                {"ok": ok, "message": message, "mode": mode if ok else ""},
            )
        except (TypeError, ValueError, KeyError) as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"ok": False, "message": str(exc)})
        finally:
            self.app.apply_lock.release()

    def _password(self) -> None:
        body = self._body()
        if body is None:
            return
        token = self._session_token()
        if not token or not self.app.reserve_password_attempt(token):
            return self._json(HTTPStatus.TOO_MANY_REQUESTS, {"ok": False, "message": "当前密码验证次数过多，请稍后再试"})
        try:
            with self.app.auth_lock:
                cfg = self.app.store.load()
                if not verify_password(str(body.get("current", "")), cfg["admin"]):
                    return self._json(HTTPStatus.UNAUTHORIZED, {"ok": False, "message": "当前密码不正确"})
                self.app.clear_password_attempts(token)
                replacement = hash_password(str(body.get("password", "")))
                if not self.app.store.replace_admin(cfg["admin"], replacement):
                    return self._json(HTTPStatus.CONFLICT, {"ok": False, "message": "密码状态已变化，请重试"})
                self.app.sessions.clear()
            self._json(HTTPStatus.OK, {"ok": True, "message": "管理密码已更新，请重新登录"}, clear_cookie=True)
        except ValueError as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"ok": False, "message": str(exc)})

    def _body(self, max_bytes: int = 64 * 1024) -> dict | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > max_bytes:
                raise ValueError("请求内容为空或过大")
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError("请求内容不完整")
            value = json.loads(raw, parse_constant=lambda value: (_ for _ in ()).throw(ValueError(f"不允许 {value}")))
            if not isinstance(value, dict):
                raise ValueError("请求必须是 JSON 对象")
            return value
        except (ValueError, json.JSONDecodeError) as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"ok": False, "message": str(exc)})
            return None

    def _session_token(self) -> str | None:
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
        except CookieError:
            return None
        for name in ("__Host-HGSID", "HGSID"):
            morsel = cookie.get(name)
            if morsel:
                return morsel.value
        return None

    def _secure_browser_request(self) -> bool:
        if self.app.secure_cookie:
            return True
        try:
            trusted_proxy = ipaddress.ip_address(self.client_address[0]).is_loopback
        except ValueError:
            return False
        forwarded = self.headers.get_all("X-Forwarded-Proto", [])
        return trusted_proxy and len(forwarded) == 1 and forwarded[0].strip().lower() == "https"

    def _session(self):
        return self.app.sessions.get(self._session_token())

    def _require_auth(self, csrf: bool = False) -> bool:
        session = self._session()
        if not session:
            self._json(HTTPStatus.UNAUTHORIZED, {"ok": False, "message": "请先登录"})
            return False
        if csrf and not hmac.compare_digest(self.headers.get("X-CSRF-Token", ""), session.csrf):
            self._json(HTTPStatus.FORBIDDEN, {"ok": False, "message": "安全令牌无效，请刷新页面"})
            return False
        return True

    def _json(self, status: int, value: dict, cookie: str | None = None, clear_cookie: bool = False) -> None:
        data = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        if cookie:
            secure_request = self._secure_browser_request()
            name = "__Host-HGSID" if secure_request else "HGSID"
            secure = "; Secure" if secure_request else ""
            self.send_header("Set-Cookie", f"{name}={cookie}; Path=/; HttpOnly; SameSite=Strict; Max-Age=43200{secure}")
        if clear_cookie:
            self.send_header("Set-Cookie", "HGSID=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0")
            self.send_header("Set-Cookie", "__Host-HGSID=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0; Secure")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _static(self, path: str) -> None:
        relative = "index.html" if path in {"/", "/index.html"} else path.lstrip("/")
        asset = self.app.static_assets.get(relative)
        if asset is None:
            return self._json(HTTPStatus.NOT_FOUND, {"ok": False, "message": "资源不存在"})
        if self.headers.get("If-None-Match") == asset.etag:
            self.send_response(HTTPStatus.NOT_MODIFIED)
            self.send_header("ETag", asset.etag)
            self.send_header("Cache-Control", "private, no-cache")
            self.end_headers()
            return
        use_gzip = asset.gzip is not None and "gzip" in self.headers.get("Accept-Encoding", "").lower()
        data = asset.gzip if use_gzip else asset.raw
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", asset.content_type)
        self.send_header("Cache-Control", "private, no-cache")
        self.send_header("ETag", asset.etag)
        self.send_header("Vary", "Accept-Encoding")
        if use_gzip:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass


class BoundedThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 32

    def __init__(self, server_address, handler, max_workers: int = 16):
        worker_count = max(8, min(max_workers, 64))
        self._worker_slots = threading.BoundedSemaphore(worker_count)
        self._per_client_limit = min(8, max(4, worker_count - 4))
        self._client_lock = threading.Lock()
        self._client_workers: dict[str, int] = {}
        super().__init__(server_address, handler)

    def _acquire_client(self, client_address) -> bool:
        address = str(client_address[0])
        with self._client_lock:
            current = self._client_workers.get(address, 0)
            if current >= self._per_client_limit:
                return False
            self._client_workers[address] = current + 1
            return True

    def _release_client(self, client_address) -> None:
        address = str(client_address[0])
        with self._client_lock:
            current = self._client_workers.get(address, 0)
            if current <= 1:
                self._client_workers.pop(address, None)
            else:
                self._client_workers[address] = current - 1

    def process_request(self, request, client_address) -> None:
        if not self._worker_slots.acquire(timeout=1):
            try:
                request.sendall(b"HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
            finally:
                self.shutdown_request(request)
            return
        if not self._acquire_client(client_address):
            self._worker_slots.release()
            try:
                request.sendall(b"HTTP/1.1 429 Too Many Requests\r\nConnection: close\r\nRetry-After: 1\r\nContent-Length: 0\r\n\r\n")
            finally:
                self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._release_client(client_address)
            self._worker_slots.release()
            raise

    def process_request_thread(self, request, client_address) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._release_client(client_address)
            self._worker_slots.release()


def run(
    host: str,
    port: int,
    state_path: str,
    singbox_path: str,
    initial_password: str,
    execute: bool,
    max_workers: int = 16,
    secure_cookie: bool = False,
    allowed_hosts: tuple[str, ...] = (),
) -> None:
    app = App(state_path, singbox_path, initial_password, execute, secure_cookie, allowed_hosts)
    server = BoundedThreadingHTTPServer((host, port), Handler, max_workers)
    server.app = app  # type: ignore[attr-defined]
    print(f"Home Gateway 管理台已启动：http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
