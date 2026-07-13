# 开发工作流

## 环境

- Python 3.10+
- Node.js（只用于语法检查和浏览器 QA）
- Microsoft Edge/Chromium + Playwright（只在浏览器 QA 时需要）
- Bash（检查 Ubuntu 脚本时建议安装）

后端运行时只依赖 Python 标准库。不要为了单个工具函数引入常驻第三方依赖。

## 本地预览

PowerShell：

```powershell
$env:HG_DEMO='1'
$env:HG_LISTEN_HOST='127.0.0.1'
$env:HG_LISTEN_PORT='18088'
$env:HG_STATE_PATH="$env:TEMP\home-gateway-state.json"
$env:HG_INITIAL_PASSWORD=[Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(16))
python -m gateway
```

Bash：

```bash
HG_DEMO=1 \
HG_LISTEN_HOST=127.0.0.1 \
HG_LISTEN_PORT=18088 \
HG_STATE_PATH=/tmp/home-gateway-state.json \
HG_INITIAL_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')" \
python3 -m gateway
```

`HG_DEMO=1` 禁止执行真实 sing-box/systemd 变更；ShellCrash 和主机集成不可用时，页面应显示降级状态而不是崩溃。

## 检查层级

快速、每次必跑：

```bash
python tools/project_check.py
```

前端改动：先启动本地预览，并确保已安装 Playwright，然后运行：

```bash
npm install --no-save --no-package-lock playwright
HG_UI_URL=http://127.0.0.1:18088 \
HG_UI_PASSWORD=change-this-local-password \
python tools/project_check.py --browser
```

高成本专项门禁仍可单独执行：

```bash
python qa/run_300_rounds.py
python qa/run_expert_900.py
python qa/run_integrations_900.py
python qa/runtime_soak_300.py
```

## 增加功能

### 增加 API

1. 在对应 controller/store 中实现可单测的业务方法。
2. 在 `Handler` 中加薄路由，只做认证、输入读取、状态码映射。
3. 默认要求登录；变更接口必须要求 CSRF 和 JSON。
4. 在 `tests/test_server.py` 覆盖未登录、无 CSRF、成功和失败响应。
5. 不把秘密、原始系统日志或不受限路径返回给浏览器。

### 增加页面或静态资源

1. 在 `index.html` 增加语义结构和无障碍标签。
2. 在 `app.js` 增加状态与事件；不要用 `innerHTML` 拼接外部数据。
3. 在 `gateway/server.py` 的 `STATIC_FILES` 加入新资源。
4. 更新资源查询版本，避免 iPad Safari 继续使用旧缓存。
5. 为新交互增加一个聚焦的 `qa/verify_*.mjs`，再跑 300 轮前端门禁。

### 增加特权操作

不要给 Web 服务 sudo、root 或宽泛 capability。仿照订阅导入：固定数据格式、私有 `/run` 队列、root-owned helper、独立 systemd unit、超时、备份、回滚和脱敏结果。

## 生成物

`qa/*.md` 和稳定 JSON 可以作为历史验收证据；`qa/browser/`、`*-live.*` 与聚焦脚本产生的 `*-report.json` 是可重建临时产物，已被 `.gitignore` 排除。
