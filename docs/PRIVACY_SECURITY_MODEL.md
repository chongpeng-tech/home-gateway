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
| 管理密码 | `config.json` 的 PBKDF2-SHA256 哈希 | 600,000 次迭代，不保存明文；旧哈希登录后升级 |
| 会话 Cookie | 浏览器 Cookie | HttpOnly、SameSite=Strict |
| CSRF token | 登录响应与内存会话 | mutation 必需 |
| 订阅链接 | POST 请求与 runtime 队列 | 不回显、不写入浏览器持久存储 |
| ShellCrash API secret | `/etc/home-gateway.env` | root:home-gateway 0640 |
| AdGuard API 凭据 | `/etc/home-gateway.env` | 仅读取统计 |

配置 API 和前端表单只使用敏感字段占位符，不会把已保存的订阅、节点密码或 API 密钥重新发送到浏览器。退出登录会同步清空这些表单、内存状态与尚未完成的异步响应。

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
- Web 服务的 systemd 网络策略只允许回环、RFC1918、Tailscale CGNAT、IPv6 ULA/链路本地对端，即使 UFW 未安装也拒绝公网客户端；
- polkit 只授予需要的固定服务操作；
- 订阅导入通过 root helper 处理 ShellCrash 文件，不把 Web 进程提升成 root。
- 安装包、AdGuard 归档和 APT 密钥在高权限使用前都经过固定摘要或指纹校验；发布包只从 Git 已跟踪文件生成。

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
- Host 白名单与同源协议检查，阻断公共域名 DNS rebinding 对管理台的接管。

生产默认是局域网 HTTP：同一 LAN 内具备中间人能力的设备仍可能观察或篡改未加密流量，因此只应在可信家庭网络使用。推荐远程入口使用 Tailscale Serve HTTPS；来自本机且明确声明 HTTPS 的反向代理会自动得到 `Secure` Cookie。只有当其他 HTTPS 反向代理完整终止 TLS、且所有访问都走 HTTPS 时，才全局设置 `HG_SECURE_COOKIE=1`。

如果使用自己的完整域名反向代理，需要把该域名加入 `HG_ALLOWED_HOSTS`；不要为了省事接受任意 Host。

## 公开提 issue 前

请打码：

- 订阅 URL；
- 节点链接；
- 管理密码；
- API token；
- `/etc/home-gateway.env`；
- 家庭公网 IP；
- 家庭 LAN 私网 IP 和网段；
- Tailscale `100.x` 地址；
- MAC 地址；
- Tailscale DNSName。

可保留：

- 错误类型；
- systemd 服务名；
- 已打码的日志；
- 版本号；
- 操作系统版本；
- 是否使用 ShellCrash/Tailscale/AdGuard。
