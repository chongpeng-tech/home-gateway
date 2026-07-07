# 故障排查

先守住一个原则：修改全家 DHCP 网关前，只用一台 iPad 或电脑试。出问题就把那台设备的网关/DNS 改回主路由。

## 8088 打不开

检查服务：

```bash
systemctl status home-gateway.service --no-pager
journalctl -u home-gateway.service -n 100 --no-pager
```

本机测试：

```bash
curl -v http://127.0.0.1:8088/
```

局域网测试：

```bash
hostname -I
```

确认浏览器打开的是 `http://服务器局域网IP:8088`，不是公网 IP。若 UFW 启用，确认私网端口规则存在。

## 登录密码不对

- 安装完成时终端会输出初始密码；
- 首次登录后如果改过密码，以新密码为准；
- 失败太多会触发 5 分钟限速；
- 不要把 `/etc/home-gateway.env` 里的 `HG_INITIAL_PASSWORD` 当作永远有效的密码，它只在首次创建状态文件时使用。

## 保存配置失败

网页错误信息通常来自配置校验或 `sing-box check`。在服务器上运行：

```bash
sudo sing-box check -c /etc/sing-box/config.json
journalctl -u sing-box.service -n 100 --no-pager
```

常见原因：

- 节点服务器写成了 URL，例如 `https://example.com:443/path`；
- VMess/VLESS UUID 不合法；
- Shadowsocks method 不在支持列表；
- `advanced` 覆盖了保留字段；
- 直连/代理域名存在父子冲突。

## 国内网站也变慢

检查：

1. 设备默认网关是否指向 Ubuntu；
2. Ubuntu 是否能正常直连国内网站；
3. 规则里是否把国内域名误放进代理列表；
4. 是否开启了 `block_quic` 影响某些 App 的首连体验。

可在网页恢复内置国内/国际推荐目录。

## ChatGPT 或国外网站打不开

按顺序看：

1. 机场/节点本身是否有效；
2. ShellCrash 是否运行；
3. `HG_CLASH_API_URL` 是否能连接；
4. 网页“机场节点”里是否选中了可用节点；
5. sing-box 是否重启成功；
6. 客户端默认网关是否真的指向 Ubuntu。

手动测试 mixed 端口：

```bash
curl -fsS --max-time 12 --proxy socks5h://127.0.0.1:7890 https://www.gstatic.com/generate_204
```

如果网页配置的 mixed port 不是 7890，请替换端口。

## 节点列表没有出现

8088 读取的是本机 ShellCrash/Mihomo API：

```bash
curl http://127.0.0.1:9999/proxies
```

如果返回 401/403，说明需要控制密钥；在 `/etc/home-gateway.env` 填：

```text
HG_CLASH_API_SECRET=你的密钥
```

然后：

```bash
sudo systemctl restart home-gateway.service
```

## 订阅导入失败

限制：

- 只接受 HTTPS 链接；
- 链接不能指向内网、localhost 或保留地址；
- 同一时间只能导入一个；
- ShellCrash 下载/转换失败会自动恢复旧配置。

看日志：

```bash
journalctl -u home-gateway-subscription.service -n 120 --no-pager
```

导入期间不要关闭页面，通常需要 10–60 秒。

## Tailscale 远程地址不可用

```bash
tailscale status
tailscale ip -4
```

如果服务器未登录 Tailscale，先登录。若要访问整个家庭子网，需要在 Tailscale 管理台批准 advertised routes。

8088 只应该通过 Tailscale/WireGuard 访问，不要公网端口映射。

## AdGuard 统计不可用

```bash
systemctl status AdGuardHome.service --no-pager
curl http://127.0.0.1:3000/control/status
```

如果 DNS 过滤工作但 8088 无统计，可能是 `/etc/home-gateway.env` 缺少：

```text
HG_ADGUARD_API_USER=
HG_ADGUARD_API_PASSWORD=
```

可重跑：

```bash
sudo bash install.sh --with-integrations
```

## 设备流量列表为空

```bash
systemctl status home-gateway-telemetry.service --no-pager
journalctl -u home-gateway-telemetry.service -n 100 --no-pager
cat /run/home-gateway/telemetry.json
```

可能原因：

- 增强包未安装；
- LAN 网卡识别错误；
- 客户端没有把默认网关指向 Ubuntu；
- nftables 计数表还没产生流量。

## 全家断网的快速恢复

1. 把主路由 DHCP 网关改回主路由自己；
2. 或在单台设备上把网关改回主路由 IP；
3. 停止 sing-box 不会恢复客户端网关设置，所以先恢复 DHCP/客户端；
4. 再排查 Ubuntu 服务。
