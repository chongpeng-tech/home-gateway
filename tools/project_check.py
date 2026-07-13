#!/usr/bin/env python3
"""One predictable local quality gate for humans and coding agents."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")


def run(label: str, command: list[str], *, required: bool = True) -> bool:
    print(f"\n== {label} ==", flush=True)
    try:
        completed = subprocess.run(command, cwd=ROOT, env=os.environ.copy(), check=False)
    except FileNotFoundError:
        if required:
            print(f"缺少命令：{command[0]}", file=sys.stderr)
            return False
        print(f"跳过：未安装 {command[0]}")
        return True
    if completed.returncode:
        print(f"失败：{' '.join(command)}", file=sys.stderr)
        return False
    return True


def browser_ready(node: str) -> bool:
    dependency = subprocess.run(
        [node, "-e", "require.resolve('playwright')"], cwd=ROOT,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
    )
    if dependency.returncode:
        print("浏览器检查缺少 Playwright；先运行：npm install --no-save --no-package-lock playwright", file=sys.stderr)
        return False
    url = os.environ.get("HG_UI_URL", "http://127.0.0.1:18088").rstrip("/") + "/"
    try:
        with urllib.request.urlopen(url, timeout=3) as response:
            return response.status == 200
    except (OSError, urllib.error.URLError):
        print(f"浏览器检查无法连接预览服务：{url}；请先按 docs/DEVELOPMENT.md 启动 HG_DEMO=1。", file=sys.stderr)
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="运行 Home Gateway 维护检查")
    parser.add_argument("--browser", action="store_true", help="追加真实浏览器 300 轮与聚焦交互验收")
    args = parser.parse_args()

    checks = [
        run("Python 语法编译", [sys.executable, "-m", "compileall", "-q", "gateway", "scripts", "tests", "tools"]),
        run("Python 单元与 API 集成测试", [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]),
        run("GitHub 发布包检查", [sys.executable, "tools/make_release.py", "--check", "--allow-dirty"]),
    ]
    node = shutil.which("node")
    if node:
        for script in ("static/app.js", "static/effects.js", "static/login-effects.js"):
            checks.append(run(f"JavaScript 语法：{script}", [node, "--check", script]))
    else:
        print("\n跳过 JavaScript 语法检查：未安装 Node.js")

    bash = shutil.which("bash")
    if bash:
        shell_files = [str(path.relative_to(ROOT)) for folder in ("scripts", "enhanced") for path in (ROOT / folder).glob("*.sh")]
        checks.append(run("Shell 语法", [bash, "-n", *shell_files]))
    else:
        print("\n跳过 Shell 语法检查：未安装 Bash")

    if args.browser:
        if not node:
            print("浏览器检查需要 Node.js", file=sys.stderr)
            checks.append(False)
        elif not browser_ready(node):
            checks.append(False)
        else:
            for label, script in (
                ("订阅导入 iPad 交互", "qa/verify_subscription_ui.mjs"),
                ("重复进入页面的滚动动画", "qa/verify_reveal_replay.mjs"),
                ("真实浏览器 300 轮", "qa/run_frontend_300.mjs"),
            ):
                checks.append(run(label, [node, script]))

    passed = all(checks)
    print(f"\n{'全部检查通过' if passed else '存在失败项'}。")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
