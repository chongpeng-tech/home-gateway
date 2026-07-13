import ipaddress
import json
import os
import re
import secrets
import stat
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


class SubscriptionError(RuntimeError):
    pass


class SubscriptionBusy(SubscriptionError):
    pass


NUMERIC_HOST_RE = re.compile(r"^(?:0x[0-9a-f]+|[0-9]+)(?:\.(?:0x[0-9a-f]+|[0-9]+))*$", re.I)
DNS_HOST_RE = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$", re.I)


def validate_subscription_url(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("订阅链接格式不正确")
    value = value.strip()
    if not value or len(value) > 4096:
        raise ValueError("订阅链接不能为空，且不能超过 4096 个字符")
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError("订阅链接包含不允许的控制字符")
    parsed = urlsplit(value)
    if parsed.scheme.lower() != "https":
        raise ValueError("为保护订阅凭据，只接受 HTTPS 链接")
    if not parsed.hostname or parsed.username is not None or parsed.password is not None:
        raise ValueError("订阅链接必须包含有效域名，且不能包含网址账号密码")
    if parsed.fragment:
        raise ValueError("订阅链接不能包含 # 片段")
    if "|" in value:
        raise ValueError("一次只能导入一个订阅链接")
    try:
        host = parsed.hostname.encode("idna").decode("ascii").lower().rstrip(".")
        port = parsed.port
    except (UnicodeError, ValueError) as exc:
        raise ValueError("订阅链接的域名或端口不正确") from exc
    if not host or len(host) > 253:
        raise ValueError("订阅链接的域名或端口不正确")
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
        raise ValueError("订阅链接不能指向本机地址")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if not literal.is_global:
            raise ValueError("订阅链接不能指向内网、本机或保留地址")
    else:
        # curl and similar clients accept historical IPv4 spellings such as
        # 127.1, 2130706433 and 0x7f.0.0.1.  ipaddress deliberately rejects
        # these, so reject them as ambiguous rather than treating them as DNS.
        if NUMERIC_HOST_RE.fullmatch(host):
            raise ValueError("订阅链接不能使用模糊的数字主机地址")
        if not DNS_HOST_RE.fullmatch(host):
            raise ValueError("订阅链接必须使用有效的公网域名或 IP")
    netloc = f"[{host}]" if ":" in host else host
    if port is not None:
        netloc += f":{port}"
    return urlunsplit(("https", netloc, parsed.path or "/", parsed.query, ""))


class SubscriptionImporter:
    """Hands a sensitive URL to the root helper through a private runtime queue."""

    def __init__(self, queue_dir: str = "/run/home-gateway-subscription", timeout: float = 175.0):
        self.queue_dir = Path(queue_dir)
        self.timeout = timeout
        self.lock = threading.Lock()
        self._production_queue = self.queue_dir == Path("/run/home-gateway-subscription")

    def _read_result(self, path: Path) -> dict:
        flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path, flags)
        try:
            metadata = os.fstat(descriptor)
            current = path.lstat()
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1 or metadata.st_size > 16 * 1024 \
                    or current.st_dev != metadata.st_dev or current.st_ino != metadata.st_ino:
                raise SubscriptionError("订阅更新结果文件不安全")
            if self._production_queue and (metadata.st_uid != 0 or metadata.st_mode & 0o027):
                raise SubscriptionError("订阅更新结果的属主或权限不安全")
            chunks: list[bytes] = []
            remaining = 16 * 1024 + 1
            while remaining:
                chunk = os.read(descriptor, remaining)
                if not chunk:
                    break
                chunks.append(chunk)
                remaining -= len(chunk)
            payload = b"".join(chunks)
            if len(payload) > 16 * 1024:
                raise SubscriptionError("订阅更新结果过大")
            value = json.loads(payload.decode("utf-8", errors="strict"))
            if not isinstance(value, dict):
                raise SubscriptionError("订阅更新结果格式不正确")
            return value
        finally:
            os.close(descriptor)

    def import_url(self, value: object) -> dict:
        url = validate_subscription_url(value)
        if not self.lock.acquire(blocking=False):
            raise SubscriptionBusy("已有订阅正在更新，请稍后再试")
        request_id = secrets.token_hex(16)
        request_path = self.queue_dir / "request.json"
        result_path = self.queue_dir / "result.json"
        temporary_path = self.queue_dir / f".request-{request_id}.tmp"
        try:
            self.queue_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            if request_path.exists():
                raise SubscriptionBusy("服务器正在处理另一条订阅，请稍后再试")
            try:
                result_path.unlink(missing_ok=True)
            except PermissionError:
                pass
            payload = json.dumps({"id": request_id, "url": url}, ensure_ascii=False).encode()
            descriptor = os.open(temporary_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary_path, request_path)

            deadline = time.monotonic() + self.timeout
            while time.monotonic() < deadline:
                time.sleep(0.2)
                try:
                    result = self._read_result(result_path)
                except (FileNotFoundError, PermissionError, UnicodeError, json.JSONDecodeError, OSError):
                    continue
                if result.get("id") != request_id:
                    continue
                result_path.unlink(missing_ok=True)
                if not result.get("ok"):
                    raise SubscriptionError(str(result.get("message") or "订阅更新失败，已保留原配置"))
                return {
                    "message": str(result.get("message") or "订阅已更新"),
                    "updated_at": int(result.get("updated_at") or time.time()),
                }
            raise SubscriptionError("订阅更新超时；后台可能仍在处理，请稍后刷新节点列表")
        finally:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass
            self.lock.release()
