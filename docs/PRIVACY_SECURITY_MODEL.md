# 隐私与安全模型

栖流运行在家庭局域网内，会处理网关、DNS、订阅链接和节点信息。它默认按“可信家庭网络 + 不暴露公网”的边界设计。

## 信任边界

| 边界 | 默认假设 |
|---|---|
| 家庭局域网 | 可信但不绝对安全 |
| 8088 管理台 | 仅局域网或 Tailscale/WireGuard 可访问 |
| 服务器 root | 可信管理员 |
| ShellCrash/Mihomo API | 只允许本机 HTTP |
| 订阅链接 | 敏感凭据 |
| GitHub issue/日志截图 | 不可信公开环境 |

## 敏感数据

| 数据 | 存放位置 | 处理方式 |
|---|---|---|
| 管理密码 | `config.json` 的 PBKDF2 哈希 | 不保存明文 |
| 会话 Cookie | 浏览器 Cookie | HttpOnly、SameSite=Strict |
| CSRF token | 登录响应与内存会话 | mutation 必需 |
| 订阅链接 | POST 请求与 runtime 队列 | 不回显、不写入浏览器持久存储 |
| ShellCrash API secret | `/etc/home-gateway.env` | root:home-gateway 0640 |
| AdGuard API 凭据 | `/etc/home-gateway.env` | 仅读取统计 |

## 设备与流量统计

遥测只记录：

- IP；
- MAC；
- 在线状态；
- 最近出现时间；
- 收发字节；
- 实时速率。

不记录：

- URL；
- HTTP body；
- DNS 查询明细；
- App 名称；
- 聊天内容；
- 代理节点订阅内容。

## 权限设计

- Web 进程使用 `home-gateway` 低权限用户；
- 静态资源和代码在 `/opt/home-gateway`，root-owned，Web 只读；
- systemd 使用内存、任务数和沙箱限制；
- polkit 只授予需要的固定服务操作；
- 订阅导入通过 root helper 处理 ShellCrash 文件，不把 Web 进程提升成 root。

## 网络暴露面

不要公网暴露：

- 8088 管理台；
- 2017 v2rayA；
- 7890/7891 本地代理端口；
- 9999 ShellCrash/Mihomo API；
- 3000 AdGuard Home 管理接口。

推荐远程访问方式：

1. Tailscale；
2. WireGuard；
3. 其他你能管理 ACL 的私有 VPN。

## 浏览器安全

8088 返回：

- CSP：只允许同源脚本/样式/请求；
- `X-Frame-Options: DENY`；
- `X-Content-Type-Options: nosniff`；
- `Referrer-Policy: no-referrer`；
- no-store API 响应。

生产默认是局域网 HTTP。只有当你用 HTTPS 反向代理完整终止 TLS，并确认浏览器通过 HTTPS 访问时，才设置 `HG_SECURE_COOKIE=1`。

## 公开提 issue 前

请打码：

- 订阅 URL；
- 节点链接；
- 管理密码；
- API token；
- `/etc/home-gateway.env`；
- 家庭公网 IP；
- MAC 地址；
- Tailscale DNSName。

可保留：

- 错误类型；
- systemd 服务名；
- 已打码的日志；
- 版本号；
- 操作系统版本；
- 是否使用 ShellCrash/Tailscale/AdGuard。
