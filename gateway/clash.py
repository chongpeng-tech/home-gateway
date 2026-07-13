from __future__ import annotations

import json
import os
import threading
import urllib.error
import urllib.parse
import urllib.request


class ClashError(RuntimeError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, _req, _fp, _code, _msg, _headers, _newurl):
        return None


def _safe_name(value: object, label: str) -> str:
    name = str(value or "").strip()
    if not name or len(name) > 256 or any(ord(char) < 32 for char in name):
        raise ClashError(f"{label}不合法")
    return name


def _is_safe_name(value: object) -> bool:
    return isinstance(value, str) and 0 < len(value) <= 256 \
        and not any(ord(char) < 32 or ord(char) == 127 for char in value)


class ClashController:
    def __init__(self, base_url: str | None = None, secret: str | None = None):
        base = (base_url or os.environ.get("HG_CLASH_API_URL", "http://127.0.0.1:9999")).rstrip("/")
        parsed = urllib.parse.urlparse(base)
        try:
            port = parsed.port
        except ValueError as exc:
            raise ValueError("ShellCrash API 端口不合法") from exc
        if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "::1", "localhost"} or parsed.path not in {"", "/"}:
            raise ValueError("ShellCrash API 仅允许使用本机 HTTP 地址")
        if parsed.username or parsed.password or parsed.params or parsed.query or parsed.fragment \
                or (port is not None and not 1 <= port <= 65535):
            raise ValueError("ShellCrash API 地址不能包含凭据、查询参数或片段")
        self.base_url = base
        self.secret = secret if secret is not None else os.environ.get("HG_CLASH_API_SECRET", "")
        if len(self.secret) > 4096 or any(ord(char) < 32 or ord(char) == 127 for char in self.secret):
            raise ValueError("ShellCrash API 密钥格式不合法")
        self.primary_hint = os.environ.get("HG_CLASH_PRIMARY_GROUP", "").strip()
        self.manual_hint = os.environ.get("HG_CLASH_MANUAL_GROUP", "").strip()
        self._test_lock = threading.Lock()
        self._switch_lock = threading.Lock()
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())

    def _request(self, path: str, method: str = "GET", payload: dict | None = None, timeout: float = 10) -> dict:
        headers = {"Accept": "application/json"}
        if self.secret:
            headers["Authorization"] = f"Bearer {self.secret}"
        data = None
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(self.base_url + path, data=data, headers=headers, method=method)
        try:
            with self._opener.open(request, timeout=timeout) as response:
                raw = response.read(2 * 1024 * 1024 + 1)
                if len(raw) > 2 * 1024 * 1024:
                    raise ClashError("ShellCrash API 响应过大")
                if not raw and response.status in {200, 201, 202, 204}:
                    return {}
                value = json.loads(raw.decode("utf-8"))
                if not isinstance(value, dict):
                    raise ClashError("ShellCrash API 响应格式不正确")
                return value
        except urllib.error.HTTPError as exc:
            if exc.code in {401, 403}:
                raise ClashError("ShellCrash API 鉴权失败，请配置控制密钥") from exc
            raise ClashError(f"ShellCrash API 返回错误（{exc.code}）") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise ClashError("无法连接 ShellCrash API") from exc
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ClashError("ShellCrash API 返回了无效数据") from exc

    @staticmethod
    def _selector_groups(proxies: dict) -> list[dict]:
        groups = []
        for name, value in proxies.items():
            if not _is_safe_name(name) or not isinstance(value, dict) or value.get("type") != "Selector" or value.get("hidden"):
                continue
            choices = value.get("all")
            if not isinstance(choices, list) or not choices or len(choices) > 512:
                continue
            safe_choices = [choice for choice in choices if _is_safe_name(choice)]
            if not safe_choices:
                continue
            now = value.get("now") if _is_safe_name(value.get("now")) else ""
            groups.append({"name": name, "now": now, "all": safe_choices})
        return groups

    def _choose_groups(self, groups: list[dict]) -> tuple[dict, dict]:
        if not groups:
            raise ClashError("ShellCrash 中没有可切换的 Selector 策略组")
        primary = next((group for group in groups if group["name"] == self.primary_hint), None)
        primary = primary or next((group for group in groups if "节点选择" in group["name"]), groups[0])
        manual = next((group for group in groups if group["name"] == self.manual_hint), None)
        manual = manual or next((group for group in groups if "手动" in group["name"]), primary)
        return primary, manual

    @staticmethod
    def _last_delay(value: dict) -> int | None:
        history = value.get("history")
        if not isinstance(history, list):
            return None
        for item in reversed(history[-20:]):
            if isinstance(item, dict) and isinstance(item.get("delay"), int) and 0 < item["delay"] < 60_000:
                return item["delay"]
        return None

    def snapshot(self, requested_group: str | None = None) -> dict:
        payload = self._request("/proxies")
        proxies = payload.get("proxies")
        if not isinstance(proxies, dict) or len(proxies) > 2048:
            raise ClashError("ShellCrash 节点数据不完整")
        groups = self._selector_groups(proxies)
        primary, manual = self._choose_groups(groups)
        selected_name = _safe_name(requested_group, "策略组") if requested_group else manual["name"]
        selected = next((group for group in groups if group["name"] == selected_name), None)
        if selected is None:
            raise ClashError("策略组不存在或不可切换")
        nodes = []
        for name in selected["all"]:
            value = proxies.get(name)
            details = value if isinstance(value, dict) else {}
            nodes.append({
                "name": name,
                "type": str(details.get("type") or "Unknown")[:40],
                "alive": details.get("alive") is not False,
                "delay": self._last_delay(details),
                "selected": selected["now"] == name,
            })
        return {
            "available": True,
            "primary": {"name": primary["name"], "now": primary["now"]},
            "selected_group": {
                "name": selected["name"], "now": selected["now"], "count": len(nodes),
                "active": primary["name"] == selected["name"] or primary["now"] == selected["name"],
            },
            "groups": [{"name": group["name"], "now": group["now"], "count": len(group["all"])} for group in groups],
            "nodes": nodes,
        }

    def test_group(self, group_name: object) -> dict:
        group = _safe_name(group_name, "策略组")
        if not self._test_lock.acquire(blocking=False):
            raise ClashError("已有节点测速正在进行，请稍后再试")
        try:
            before = self.snapshot(group)
            names = {node["name"] for node in before["nodes"]}
            query = urllib.parse.urlencode({
                "url": "https://www.gstatic.com/generate_204", "timeout": "5000", "expected": "200/204",
            })
            path = "/group/" + urllib.parse.quote(group, safe="") + "/delay?" + query
            measured = self._request(path, timeout=12)
            delays = {
                name: value for name, value in measured.items()
                if name in names and isinstance(value, int) and 0 < value < 60_000
            }
            return {"group": group, "delays": delays, "tested": len(delays), "total": len(names)}
        finally:
            self._test_lock.release()

    def select(self, group_name: object, node_name: object, activate: bool = True) -> dict:
        group = _safe_name(group_name, "策略组")
        node = _safe_name(node_name, "节点")
        with self._switch_lock:
            before = self.snapshot(group)
            choices = {item["name"] for item in before["nodes"]}
            if node not in choices:
                raise ClashError("节点不属于所选策略组")
            group_path = "/proxies/" + urllib.parse.quote(group, safe="")
            self._request(group_path, method="PUT", payload={"name": node})
            activated = before["primary"]["name"] == group
            if activate and not activated:
                raw = self._request("/proxies")
                proxies = raw.get("proxies") if isinstance(raw.get("proxies"), dict) else {}
                primary = proxies.get(before["primary"]["name"])
                if isinstance(primary, dict) and group in (primary.get("all") or []):
                    primary_path = "/proxies/" + urllib.parse.quote(before["primary"]["name"], safe="")
                    self._request(primary_path, method="PUT", payload={"name": group})
                    activated = True
            result = self.snapshot(group)
            result["activated"] = activated
            result["message"] = f"已切换到 {node}" if activated else f"已更新 {group}，主策略组未包含该组"
            return result
