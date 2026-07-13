# 配置参考

栖流有三类配置：进程环境、Web 状态配置、生成的 sing-box 配置。开源用户最常改的是 `/etc/home-gateway.env` 和网页里的代理/规则。

## 文件位置

| 路径 | 用途 | 权限建议 |
|---|---|---|
| `/etc/home-gateway.env` | systemd 环境变量 | `root:home-gateway 0640` |
| `/var/lib/home-gateway/config.json` | Web 保存的业务配置和管理员密码哈希 | `home-gateway 0600` |
| `/etc/sing-box/config.json` | 生成的 sing-box 运行配置 | `root:home-gateway 0640` |
| `/run/home-gateway-subscription/` | 订阅导入运行队列 | runtime directory |
| `/run/home-gateway/telemetry.json` | 设备流量统计快照 | runtime file |

不要把这些生产文件复制回仓库。

## `/etc/home-gateway.env`

主进程变量：

| 变量 | 默认值 | 范围 | 说明 |
|---|---|---|---|
| `HG_LISTEN_HOST` | `0.0.0.0` | 非空主机名/IP | 管理台监听地址 |
| `HG_LISTEN_PORT` | `8088` | `1–65535`，安装器限制 `1024–65535` | 管理台端口 |
| `HG_STATE_PATH` | `/var/lib/home-gateway/config.json` | 文件路径 | Web 状态配置 |
| `HG_SINGBOX_CONFIG` | `/etc/sing-box/config.json` | 文件路径 | sing-box 输出配置 |
| `HG_INITIAL_PASSWORD` | 无代码默认值 | `12–256` 字符且不能是保留示例值 | 仅直接开发启动且首次创建状态文件时使用；安装器改用随机生成的 `HG_ADMIN_PASSWORD` |
| `HG_MAX_WORKERS` | 代码默认 `16`，安装器默认 `12` | `8–64` | Web 并发上限；每个客户端还有限额 |
| `HG_STATUS_CACHE_TTL` | `3` | `1–60` 秒 | sing-box 状态缓存时间 |
| `HG_SECURE_COOKIE` | `0` | `0/1` | 仅 HTTPS 反向代理完整终止 TLS 时设为 `1` |
| `HG_ALLOWED_HOSTS` | 空 | 逗号分隔、最多 32 项 | 额外允许的自定义反向代理域名；默认只接受私网/本机/Tailscale IP、单标签主机名及 `.local`、`.lan`、`.home.arpa`、`.ts.net` |
| `HG_DEMO` | `0` | `0/1` | 本地演示模式，不执行 systemd/sing-box 命令 |

ShellCrash/Mihomo：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `HG_CLASH_API_URL` | `http://127.0.0.1:9999` | 只允许本机 HTTP 地址 |
| `HG_CLASH_API_SECRET` | 空 | API Bearer token |
| `HG_CLASH_PRIMARY_GROUP` | 自动猜测 | 主策略组名称提示 |
| `HG_CLASH_MANUAL_GROUP` | 自动猜测 | 手动节点组名称提示 |

家庭网络增强：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `HG_ADGUARD_DNS` | 空 | 例如 `127.0.0.1:53`，启用 AdGuard DNS 转发 |
| `HG_ADGUARD_API_URL` | `http://127.0.0.1:3000` | AdGuard 控制接口 |
| `HG_ADGUARD_API_USER` | 空 | 8088 读取统计用 |
| `HG_ADGUARD_API_PASSWORD` | 空 | 8088 读取统计用 |
| `HG_TELEMETRY_PATH` | `/run/home-gateway/telemetry.json` | 流量统计快照 |
| `HG_TAILSCALE_LAN_ROUTE` | 空 | 增强安装器写入实际 LAN 网段；面板只用于展示和批准检查 |

修改后重启：

```bash
sudo systemctl restart home-gateway.service
```

## Web 状态配置结构

`/var/lib/home-gateway/config.json` 顶层：

```json
{
  "version": 1,
  "admin": {},
  "gateway": {},
  "proxy": {},
  "routing": {}
}
```

`admin` 是 PBKDF2 密码哈希，不要手工编辑。忘记密码时更安全的做法是临时移走状态文件并重新初始化，或编写一次性工具重置哈希。

### gateway

| 字段 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `lan_interface` | string | 空 | 指定 TUN include interface；通常留空 |
| `enable_ipv6` | bool | `false` | 是否启用 IPv6 TUN 地址和 DNS 策略 |
| `mixed_port` | int | `7890` | 本机 mixed 入站端口 |
| `log_level` | string | `info` | `debug/info/warn/error` |
| `exclude_uid` | int[] | `[]` | 从 TUN 自动路由排除的 Linux UID，避免代理环路 |

### proxy

支持类型：

- `socks`
- `http`
- `shadowsocks`
- `vmess`
- `vless`
- `trojan`
- `hysteria2`
- `anytls`

通用字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `type` | string | 节点类型 |
| `name` | string | UI 展示名 |
| `server` | string | 有效域名或 IP，不能是 URL |
| `server_port` | int | `1–65535` |
| `username`/`password` | string | 需要鉴权的协议使用 |
| `uuid` | string | VMess/VLESS 必填 |
| `tls` | bool | 是否启用 TLS |
| `server_name` | string | TLS SNI |
| `insecure` | bool | 跳过证书验证，仅临时排错 |
| `advanced` | object | 透传到 sing-box outbound 的高级参数 |

`advanced` 不能覆盖 `type`、`tag`、`server`、`server_port`，大小限制 64 KB，嵌套和数组长度也有限制。

### routing

| 字段 | 类型 | 限制 | 说明 |
|---|---|---|---|
| `direct_domains` | string[] | 最多 500 | 国内直连域名后缀 |
| `proxy_domains` | string[] | 最多 500 | 国际代理域名后缀 |
| `direct_cidrs` | string[] | 最多 200 | 直连网段 |
| `block_quic` | bool | - | 拒绝 UDP/443，减少 QUIC 干扰 |

直连和代理域名不能存在父子层级冲突，例如 `example.com` 与 `api.example.com` 不能分别放到两边。

## 生成的 sing-box 配置

`render_singbox()` 会生成：

- `tun-in`：`hg-tun0` TUN 入站；
- `mixed-in`：本机 mixed 端口；
- 可选 `dns-upstream-in`：AdGuard 上游接入口；
- `proxy` outbound：由 Web 配置转换；
- `direct` outbound；
- `geosite-cn` 和 `geoip-cn` 远程规则集；
- DNS 规则：国内域名走阿里 DNS，国际域名走代理 detour。

不要直接长期编辑 `/etc/sing-box/config.json`，下次 Web 保存会覆盖它。需要永久能力时应改 Web 配置或代码生成逻辑。
