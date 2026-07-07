import json
import os
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


class SubscriptionError(RuntimeError):
    pass


class SubscriptionBusy(SubscriptionError):
    pass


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
        host = parsed.hostname.encode("idna").decode("ascii").lower()
        port = parsed.port
    except (UnicodeError, ValueError) as exc:
        raise ValueError("订阅链接的域名或端口不正确") from exc
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
        raise ValueError("订阅链接不能指向本机地址")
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
                    result = json.loads(result_path.read_text(encoding="utf-8"))
                except (FileNotFoundError, PermissionError, json.JSONDecodeError, OSError):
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
