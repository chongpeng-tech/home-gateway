#!/usr/bin/env python3
"""Configure Home Gateway to use a local ShellCrash mixed port as upstream."""

from __future__ import annotations

import argparse
import getpass
import json

if __package__:
    from .safe_admin_client import AdminClient, AdminClientError, response_message
else:
    from safe_admin_client import AdminClient, AdminClientError, response_message


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("base_url", help="例如 http://192.168.50.10:8088")
    parser.add_argument("--upstream-port", type=int, default=7890)
    parser.add_argument("--mixed-port", type=int, default=7891)
    parser.add_argument("--upstream-uid", type=int, required=True)
    parser.add_argument(
        "--allow-host",
        action="append",
        default=[],
        metavar="HOST",
        help="精确授权一个自有 HTTPS 管理域名；可重复使用",
    )
    args = parser.parse_args()
    if not 1 <= args.upstream_port <= 65535 or not 1 <= args.mixed_port <= 65535:
        parser.error("代理端口必须在 1 到 65535 之间")
    if args.upstream_port == args.mixed_port:
        parser.error("ShellCrash 上游端口与 Home Gateway 混合端口不能相同")
    if not 1 <= args.upstream_uid <= 2_147_483_647:
        parser.error("上游进程 UID 必须是非 root 的有效 UID")
    try:
        client = AdminClient(args.base_url, allowed_hosts=args.allow_host)
    except AdminClientError as exc:
        print(json.dumps({"ok": False, "stage": "address", "message": str(exc)}, ensure_ascii=False))
        return 2
    password = getpass.getpass("管理密码：")
    if not password:
        print(json.dumps({"ok": False, "stage": "login", "message": "管理密码不能为空"}, ensure_ascii=False))
        return 1

    try:
        status, login = client.request_json(
            "/api/login", data={"password": password}, timeout=15
        )
    except AdminClientError as exc:
        print(json.dumps({"ok": False, "stage": "login", "message": str(exc)}, ensure_ascii=False))
        return 1
    password = ""
    csrf = login.get("csrf")
    if status != 200 or not isinstance(csrf, str) or not csrf:
        print(json.dumps({"ok": False, "stage": "login", "status": status, "message": response_message(login, "登录失败")}, ensure_ascii=False))
        return 1

    try:
        status, payload = client.request_json("/api/config")
        config = payload.get("config")
        if status != 200 or not isinstance(config, dict) or not isinstance(config.get("gateway"), dict):
            print(json.dumps({"ok": False, "stage": "read", "status": status}, ensure_ascii=False))
            return 1

        config["gateway"]["mixed_port"] = args.mixed_port
        config["gateway"]["exclude_uid"] = [args.upstream_uid]
        config["proxy"] = {
            "type": "socks",
            "tag": "proxy",
            "name": "ShellCrash 本机上游",
            "server": "127.0.0.1",
            "server_port": args.upstream_port,
            "version": "5",
            "advanced": {},
        }
        status, applied = client.request_json(
            "/api/apply", data={"config": config}, csrf=csrf, timeout=75
        )
        report = {
            "ok": status == 200 and bool(applied.get("ok")),
            "stage": "apply",
            "status": status,
            "message": response_message(applied),
            "mixed_port": args.mixed_port,
            "upstream_port": args.upstream_port,
            "excluded_uid": args.upstream_uid,
        }
        print(json.dumps(report, ensure_ascii=False))
        return 0 if report["ok"] else 1
    except AdminClientError as exc:
        print(json.dumps({"ok": False, "stage": "request", "message": str(exc)}, ensure_ascii=False))
        return 1
    finally:
        try:
            client.request_json("/api/logout", data={}, csrf=csrf, timeout=5)
        except AdminClientError:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
