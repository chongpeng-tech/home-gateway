# 8088 API 参考

8088 管理台使用同源 JSON API。它不是公开互联网 API，不建议暴露到公网；远程访问请先通过 Tailscale/WireGuard 回家。

## 通用约定

- Base URL：`http://服务器IP:8088`
- 响应格式：JSON 对象
- 成功响应通常包含 `"ok": true`
- 失败响应通常包含 `"ok": false, "message": "..."`
- mutation 请求必须：
  - 使用 `POST`
  - `Content-Type: application/json`
  - 登录后带 Cookie
  - 除 `/api/login` 外带 `X-CSRF-Token`

登录成功后服务端设置：

- HTTP Cookie：`HGSID`，若 `HG_SECURE_COOKIE=1` 则为 `__Host-HGSID`
- CSRF token：响应体里的 `csrf`

## 认证流程

### `POST /api/login`

请求：

```json
{"password":"你的管理密码"}
```

响应：

```json
{"ok":true,"csrf":"..."}
```

错误：

- `401` 密码错误；
- `429` 5 分钟内失败次数过多；
- `415` Content-Type 不是 JSON。

### `GET /api/session`

检查当前 Cookie 是否有效。

成功：

```json
{"ok":true,"csrf":"..."}
```

未登录：

```json
{"ok":false}
```

### `POST /api/logout`

需要 CSRF。成功后清除 Cookie。

```json
{"ok":true}
```

### `POST /api/password`

需要 CSRF。

请求：

```json
{"current":"旧密码","password":"新密码"}
```

成功后会清空所有会话，要求重新登录。

## 配置与规则

### `GET /api/config`

返回去掉 `admin` 哈希后的公开配置：

```json
{
  "ok": true,
  "config": {
    "version": 1,
    "gateway": {},
    "proxy": {},
    "routing": {}
  }
}
```

字段含义见 `CONFIGURATION.md`。

### `GET /api/catalog`

返回内置推荐目录：

```json
{
  "ok": true,
  "catalog": {
    "direct_domains": [],
    "proxy_domains": [],
    "direct_groups": {},
    "proxy_groups": {}
  }
}
```

### `GET /api/preview`

返回当前 Web 配置渲染出的 sing-box JSON。用于确认保存前/保存后的最终配置。

### `POST /api/apply`

需要 CSRF。请求：

```json
{"config": {"version":1, "gateway":{}, "proxy":{}, "routing":{}}}
```

服务端会：

1. 保留现有 `admin` 密码哈希；
2. 校验配置；
3. 渲染 sing-box；
4. `sing-box check`；
5. 重启 sing-box；
6. 成功后保存 Web 状态。

失败时不会保存新配置，重启失败时尝试恢复旧 sing-box 配置。

## 服务状态与日志

### `GET /api/status`

返回 sing-box 安装、版本、服务状态、IP 转发和演示模式：

```json
{
  "ok": true,
  "status": {
    "installed": true,
    "version": "sing-box ...",
    "active": true,
    "service": "active",
    "ip_forward": true,
    "demo": false
  }
}
```

### `GET /api/logs`

返回 sing-box 最近 120 行 journal，最大约 24 KB。

### `POST /api/service`

需要 CSRF。请求：

```json
{"action":"restart"}
```

`action` 只能是 `start`、`stop`、`restart`。

### `POST /api/test`

需要 CSRF。使用当前 mixed port 通过 `socks5h://127.0.0.1:<port>` 访问 `https://www.gstatic.com/generate_204`。

## ShellCrash 节点

### `GET /api/nodes`

读取 ShellCrash/Mihomo 控制接口并归一化策略组与节点。

可选 query：

```text
?group=手动切换
```

响应包含：

- `available`
- `primary`
- `selected_group`
- `groups`
- `nodes`

节点只返回名称、类型、是否存活、最近延迟、是否选中，不返回订阅链接。

### `POST /api/nodes/test`

需要 CSRF。请求：

```json
{"group":"手动切换"}
```

后端调用 Mihomo group delay endpoint，返回可用节点延迟：

```json
{"ok":true,"group":"手动切换","delays":{"节点A":123},"tested":1,"total":10}
```

### `POST /api/nodes/select`

需要 CSRF。请求：

```json
{"group":"手动切换","node":"节点A","activate":true}
```

如果主策略组包含该手动组，后端会同步把主策略组切到手动组，确保节点真正生效。

### `POST /api/nodes/subscription`

需要 CSRF。请求：

```json
{"url":"https://example.com/subscription"}
```

限制：

- 仅接受 HTTPS；
- 拒绝内网、localhost、保留地址；
- 请求体最大 8 KB；
- 同一时间只允许一个导入任务；
- 响应不会回显订阅链接。

## 家庭网络

### `GET /api/network`

返回三块信息：

- `tailscale`：安装、在线状态、Tailscale IP、子网路由是否批准；
- `adguard`：安装、运行、查询数、拦截数、Top 项；
- `traffic`：接口、速率、设备列表、在线数量。

该接口只读，不改变网络配置。

## 安全头与限制

所有响应附带安全头，包括：

- `X-Content-Type-Options: nosniff`
- `X-Frame-Options: DENY`
- `Content-Security-Policy`
- `Referrer-Policy: no-referrer`

请求限制：

- URL 长度最大 2048；
- 不支持 `Transfer-Encoding`；
- 不支持重复 `Content-Length`；
- POST 仅接受 JSON；
- 拒绝明显跨站请求。
