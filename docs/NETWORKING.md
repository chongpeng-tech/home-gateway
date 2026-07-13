# 网络接入指南

栖流的目标不是替代你的主路由所有功能，而是让 Ubuntu 服务器作为“智能默认网关”：国内服务直连，国际服务走你自己的代理节点。

## 推荐拓扑

```text
手机 / iPad / 电脑
        │ 默认网关：Ubuntu 服务器局域网 IP
        ▼
Ubuntu + 栖流 + sing-box
        ├─ 国内服务：直连家庭宽带
        └─ 国际服务：代理节点 / ShellCrash / 上游 mixed 端口
```

## 固定服务器 IP

最推荐：在主路由器后台给服务器设置 DHCP 地址保留。例如把服务器 MAC 固定分配到 `192.168.50.10`（请按你家的网段修改）。

如果不能设置主路由：

- 短期可以在单台 iPad 上手动填写当前服务器 IP 作为默认网关；
- 服务器 IP 改变后，所有指向旧 IP 的设备都会失去软路由能力，甚至无法上网；
- 不建议在不懂 netplan 的情况下直接改 Ubuntu 静态 IP，避免把服务器改到失联。

## iPad 单台试用

先不要全家切换。只在一台设备上测试：

1. iPad 打开 Wi-Fi 详情；
2. 把“路由器/默认网关”改成 Ubuntu 服务器 IP；
3. DNS 先保持原样，或填 `223.5.5.5`；
4. 重新连接 Wi-Fi；
5. 测试国内站点和国际站点；
6. 有问题立刻把网关改回主路由 IP。

## 分流顺序

生成 sing-box 配置时按这个顺序匹配：

1. 嗅探域名和 DNS 劫持；
2. 私有 IP 直连；
3. 用户明确指定的国际代理域名；
4. 用户明确指定的国内直连域名；
5. 用户直连网段；
6. 可选 QUIC 拒绝；
7. SagerNet `geosite-cn`、`geoip-cn` 直连；
8. 其他流量默认走代理。

这意味着：

- 百度网盘、哔哩哔哩、抖音等默认直连；
- ChatGPT、OpenAI、Claude、Google、YouTube、GitHub 等默认代理；
- 新增规则时，明确规则优先于远程规则集。

## ShellCrash 集成

如果你已经用 ShellCrash 管理订阅，推荐让 ShellCrash 只负责节点订阅和本机 mixed/SOCKS 端口，栖流负责 TUN 与分流。

常见结构：

```text
客户端 → Ubuntu 默认网关 → sing-box TUN → ShellCrash mixed 端口 → 节点
```

管理页默认读取 `http://127.0.0.1:9999` 的 Mihomo/Clash API。可在 `/etc/home-gateway.env` 配置：

```text
HG_CLASH_API_URL=http://127.0.0.1:9999
HG_CLASH_API_SECRET=
HG_CLASH_PRIMARY_GROUP=节点选择
HG_CLASH_MANUAL_GROUP=手动切换
```

如果 ShellCrash API 设置了控制密钥，填写 `HG_CLASH_API_SECRET` 并重启：

```bash
sudo systemctl restart home-gateway.service
```

## Tailscale 远程回家

增强包只检测现有 Tailscale、为 8088 对账项目自己的 UFW 规则；不会覆盖 `accept-dns`、`advertise-routes` 或已有 Serve 配置：

```bash
sudo bash install.sh --with-integrations
```

仅从外面打开 8088 不需要发布或批准家庭子网路由。建议在 Tailscale 管理台检查 ACL 和 key expiry；若还要访问 NAS 等其他家庭设备，再单独评估子网路由。

直接使用 `http://100.x.x.x:8088` 时，Tailscale 隧道本身已加密，但浏览器不是 HTTPS 安全上下文。更完整的方式是先确认没有冲突的 Serve 配置，再由管理员显式启用 Tailscale Serve：

```bash
sudo tailscale serve status
sudo tailscale serve --bg http://127.0.0.1:8088
```

随后使用 Tailscale 输出的 `https://…ts.net/` 地址。Home Gateway 只信任来自本机反向代理的 `X-Forwarded-Proto: https`，并自动改用 `Secure`、`__Host-` 会话 Cookie。不要使用 Funnel；Funnel 会把服务公开到互联网。也不要把 8088 直接做公网端口映射。

## AdGuard Home

增强包会安装或复用 AdGuard Home：

- Web 管理端口默认只监听 `127.0.0.1:3000`；
- DNS 端口是本机 `127.0.0.1:53`；
- 已配置真实代理时，sing-box 将 TUN 内 DNS 先交给 AdGuard，再由 AdGuard 转到 sing-box 智能上游；
- 仍是默认占位代理时，增强包不会启动透明路由，AdGuard 临时使用直连加密 DNS，避免把全家 DNS 指向不存在的代理。

8088 面板只展示归一化统计：查询数、拦截数、Top 域名和客户端。不记录访问内容。

## 设备与流量统计

增强包的 telemetry 服务会读取邻居表和 nftables 计数，只保存：

- IP；
- MAC；
- 在线状态；
- 收发字节和实时速率。

它不保存 URL、HTTP 内容、DNS 查询明细或应用名称。

## 什么时候不要全家切换

这些情况建议只做单台设备测试：

- 服务器 IP 不固定；
- 主路由无法改 DHCP 网关；
- 服务器同时跑 Docker、Kubernetes、其他 VPN 或复杂防火墙；
- 你还没确认 sing-box、ShellCrash 节点和 DNS 都正常；
- 家里有必须稳定联网的摄像头、NAS、电视盒子或工作设备。
