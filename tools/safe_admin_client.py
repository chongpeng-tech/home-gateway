#!/usr/bin/env python3
"""Small hardened HTTP client for Home Gateway administrative tools."""

from __future__ import annotations

import http.cookiejar
import ipaddress
import json
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterable
from typing import Any


MAX_RESPONSE_BYTES = 1024 * 1024
_RFC1918 = tuple(
    ipaddress.ip_network(network)
    for network in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)
_TAILSCALE_V4 = ipaddress.ip_network("100.64.0.0/10")
_ULA_V6 = ipaddress.ip_network("fc00::/7")


class AdminClientError(RuntimeError):
    """A safe, non-secret-bearing error from the administrative client."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        return None


def _is_allowed_address(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if address.is_loopback or address.is_link_local:
        return True
    if isinstance(address, ipaddress.IPv4Address):
        return address in _TAILSCALE_V4 or any(address in network for network in _RFC1918)
    return address in _ULA_V6


def _canonical_host(value: str) -> str:
    if not isinstance(value, str):
        raise AdminClientError("主机名格式无效")
    host = value.strip()
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    if not host or any(ord(char) <= 0x20 or ord(char) == 0x7F for char in host):
        raise AdminClientError("主机名为空或包含控制字符")
    if "%" in host:
        raise AdminClientError("不支持带 zone id 的 IPv6 地址")
    try:
        return ipaddress.ip_address(host).compressed.lower()
    except ValueError:
        pass
    if ":" in host or "/" in host or "\\" in host or "@" in host:
        raise AdminClientError("主机名格式无效")
    try:
        ascii_host = host.rstrip(".").encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise AdminClientError("主机名格式无效") from exc
    if not ascii_host or len(ascii_host) > 253:
        raise AdminClientError("主机名格式无效")
    labels = ascii_host.split(".")
    if any(
        not label
        or len(label) > 63
        or label.startswith("-")
        or label.endswith("-")
        or not all(char.isalnum() or char == "-" for char in label)
        for label in labels
    ):
        raise AdminClientError("主机名格式无效")
    return ascii_host


def normalize_base_url(base_url: str, *, allowed_hosts: Iterable[str] = ()) -> str:
    """Validate and normalize a credential-bearing administrative endpoint.

    The safe default is a literal LAN/Tailscale/loopback address or a recognized
    local address.  Every HTTPS hostname, including the multi-tenant ts.net
    namespace, must be explicitly allowed for a user-controlled endpoint.
    Cleartext HTTP hostnames are rejected so
    DNS cannot change between validation and the credential-bearing request.
    """

    if not isinstance(base_url, str) or not base_url:
        raise AdminClientError("必须提供管理地址")
    if any(ord(char) <= 0x20 or ord(char) == 0x7F for char in base_url) or "\\" in base_url:
        raise AdminClientError("管理地址包含非法字符")
    try:
        parsed = urllib.parse.urlsplit(base_url)
        port = parsed.port
    except ValueError as exc:
        raise AdminClientError("管理地址或端口格式无效") from exc
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"}:
        raise AdminClientError("管理地址只允许 http 或 https")
    if parsed.username is not None or parsed.password is not None:
        raise AdminClientError("管理地址不得包含用户名或密码")
    if parsed.query or parsed.fragment or parsed.path not in {"", "/"}:
        raise AdminClientError("管理地址不得包含路径、查询参数或片段")
    if parsed.hostname is None:
        raise AdminClientError("管理地址缺少主机名")
    host = _canonical_host(parsed.hostname)
    port = port or (443 if scheme == "https" else 80)
    if not 1 <= port <= 65535:
        raise AdminClientError("管理端口超出范围")

    exact_allowed = {_canonical_host(value) for value in allowed_hosts}
    if host == "localhost" and scheme == "http":
        host = "127.0.0.1"
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None

    if address is not None:
        local_target = _is_allowed_address(address)
        if not local_target and not (scheme == "https" and host in exact_allowed):
            raise AdminClientError("默认只允许本地、内网或 Tailscale 管理地址")
    else:
        safe_https_name = scheme == "https" and host in exact_allowed
        if not safe_https_name:
            raise AdminClientError("HTTP 管理地址必须使用内网 IP；自定义域名需使用 https 和 --allow-host")

    display_host = f"[{host}]" if ":" in host else host
    default_port = 443 if scheme == "https" else 80
    authority = display_host if port == default_port else f"{display_host}:{port}"
    return f"{scheme}://{authority}"


def _read_bounded(response) -> bytes:  # noqa: ANN001
    declared = response.headers.get("Content-Length")
    if declared:
        if not declared.isascii() or not declared.isdigit():
            raise AdminClientError("管理接口返回了无效的 Content-Length")
        if int(declared, 10) > MAX_RESPONSE_BYTES:
            raise AdminClientError("管理接口响应过大")
    raw = response.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise AdminClientError("管理接口响应过大")
    return raw


def _decode_payload(response) -> dict[str, Any]:  # noqa: ANN001
    raw = _read_bounded(response)
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {"ok": False, "message": "管理接口没有返回有效的 JSON"}
    if not isinstance(payload, dict):
        return {"ok": False, "message": "管理接口没有返回 JSON 对象"}
    return payload


def response_message(payload: dict[str, Any], default: str = "操作失败") -> str:
    value = payload.get("message")
    if not isinstance(value, str):
        return default
    clean = "".join(char if not unicodedata.category(char).startswith("C") else " " for char in value)
    return clean.strip()[:300] or default


class AdminClient:
    """Cookie-aware JSON client with no proxying or redirect following."""

    def __init__(self, base_url: str, *, allowed_hosts: Iterable[str] = ()) -> None:
        self.base_url = normalize_base_url(base_url, allowed_hosts=allowed_hosts)
        self._cookies = http.cookiejar.CookieJar()
        self._opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            _NoRedirect(),
            urllib.request.HTTPCookieProcessor(self._cookies),
        )

    def request_json(
        self,
        path: str,
        *,
        data: dict[str, Any] | None = None,
        csrf: str | None = None,
        timeout: float = 15,
    ) -> tuple[int, dict[str, Any]]:
        if not path.startswith("/") or path.startswith("//") or "?" in path or "#" in path:
            raise AdminClientError("管理接口路径无效")
        headers = {"Accept": "application/json", "Origin": self.base_url}
        body = None
        if data is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if csrf:
            headers["X-CSRF-Token"] = csrf
        request = urllib.request.Request(self.base_url + path, data=body, headers=headers)
        try:
            with self._opener.open(request, timeout=timeout) as response:
                return response.status, _decode_payload(response)
        except urllib.error.HTTPError as exc:
            return exc.code, _decode_payload(exc)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise AdminClientError("无法安全连接管理接口") from exc
