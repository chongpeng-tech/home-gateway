#!/usr/bin/env python3
"""Verify a deployed Home Gateway without storing or printing its password."""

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
    parser.add_argument(
        "--check-service-stop",
        action="store_true",
        help="破坏性验证：停止 sing-box；可能立即中断联网",
    )
    parser.add_argument("--yes", action="store_true", help="确认执行 --check-service-stop 的破坏性操作")
    parser.add_argument(
        "--allow-host",
        action="append",
        default=[],
        metavar="HOST",
        help="精确授权一个自有 HTTPS 管理域名；可重复使用",
    )
    args = parser.parse_args()
    if args.check_service_stop and not args.yes:
        parser.error("--check-service-stop 会停止 sing-box；如确定执行，请同时传入 --yes")
    try:
        client = AdminClient(args.base_url, allowed_hosts=args.allow_host)
    except AdminClientError as exc:
        print(json.dumps({"login": None, "ok": False, "message": str(exc)}, ensure_ascii=False))
        return 2
    password = getpass.getpass("管理密码：")
    if not password:
        print(json.dumps({"login": None, "ok": False, "message": "管理密码不能为空"}, ensure_ascii=False))
        return 1

    try:
        status, login = client.request_json("/api/login", data={"password": password})
    except AdminClientError as exc:
        print(json.dumps({"login": None, "ok": False, "message": str(exc)}, ensure_ascii=False))
        return 1
    password = ""
    csrf = login.get("csrf")
    if status != 200 or not login.get("ok") or not isinstance(csrf, str) or not csrf:
        print(json.dumps({"login": status, "ok": False, "message": response_message(login, "登录失败")}, ensure_ascii=False))
        return 1

    report = {"login": status, "session": None, "service_stop": None, "ok": True}
    try:
        session_status, session = client.request_json("/api/session")
        report["session"] = session_status
        report["ok"] = report["ok"] and session_status == 200 and bool(session.get("ok"))

        if args.check_service_stop:
            service_status, service = client.request_json(
                "/api/service", data={"action": "stop"}, csrf=csrf
            )
            report["service_stop"] = service_status
            report["service_message"] = response_message(service)
            report["ok"] = report["ok"] and service_status == 200 and bool(service.get("ok"))

        print(json.dumps(report, ensure_ascii=False))
        return 0 if report["ok"] else 1
    except AdminClientError as exc:
        report["ok"] = False
        report["message"] = str(exc)
        print(json.dumps(report, ensure_ascii=False))
        return 1
    finally:
        try:
            client.request_json("/api/logout", data={}, csrf=csrf, timeout=5)
        except AdminClientError:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
