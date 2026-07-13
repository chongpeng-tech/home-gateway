# 安装与升级

栖流 Home Gateway 面向 Ubuntu 家庭服务器。默认安装主版本：8088 管理台 + sing-box TUN 智能分流；可选增强包会加入 Tailscale、AdGuard Home 和设备流量统计。

## 系统要求

| 项目 | 要求 |
|---|---|
| 操作系统 | Ubuntu 22.04/24.04 或 Debian 12+（Python 3.10+、systemd） |
| 权限 | 需要 `sudo`，因为会安装 systemd 服务、APT 软件源、nftables/polkit 规则 |
| 网络 | 服务器能访问 APT 软件源、sing-box 软件源和项目发布包 |
| 硬件 | J4125、N100、旧笔记本、迷你主机均可；建议有线连接 |
| 浏览器 | iPad Safari、Chrome、Edge、Firefox 等现代浏览器 |

路由配置当前按 sing-box 1.12.x–1.13.x 验证；新安装固定到稳定的 1.13.x，安装器会拒绝自动采用尚未审计的 1.14+ 配置语义，避免软件源升级直接改变家庭网关行为。

安装前建议先在主路由里给服务器做 DHCP 地址保留。若你无法配置主路由，至少先确认服务器当前 IP，并只让单台设备试用。

## 方法 A：GitHub Release 发布包

```bash
sha256sum --ignore-missing -c home-gateway-*.sha256
tar -xzf home-gateway-*.tar.gz
cd home-gateway-*
sudo bash install.sh
```

必须先看到 `.tar.gz: OK`。校验文件与压缩包必须来自同一个版本的 GitHub Release。

完整增强安装：

```bash
sudo bash install.sh --with-integrations
```

## 为什么不再推荐 `curl | sudo bash`

`main` 分支会持续变化；把它直接交给 root 执行，意味着执行前没有稳定版本和本地校验点。栖流只支持上面的完整、版本化 Release 目录；单独复制 `install.sh` 或通过标准输入执行会直接拒绝。自动化部署也应先把压缩包下载到磁盘、校验 SHA-256，再运行解压目录中的本地安装器。

## 安装器会做什么

主安装器：

1. 安装 `ca-certificates`、`curl`、`nftables`、`polkitd`、`python3`；
2. 添加 sing-box 官方 APT 源并安装 sing-box；
3. 创建 `home-gateway` 低权限系统用户；
4. 复制 `app.py`、`gateway/`、`static/` 到 `/opt/home-gateway`；
5. 写入 `/etc/home-gateway.env`；
6. 安装 systemd、polkit 和路由 helper；
7. 开启 IPv4 转发；不会默认改变全局 IPv6 forwarding/RA 行为；
8. 启动 `home-gateway.service` 与 `home-gateway-subscription.path`；
9. 如果 UFW 已启用，只对私有网段放行 8088。

增强安装器：

1. 配置 Tailscale 子网路由提示；
2. 安装或复用 AdGuard Home；
3. 将 AdGuard DNS 接入 sing-box 智能 DNS；
4. 安装设备在线与流量统计服务；
5. 重启 8088 管理台。

## 常用安装参数

这些变量可在安装时临时传入：

```bash
sudo HG_LISTEN_PORT=18088 bash install.sh
```

| 变量 | 默认值 | 说明 |
|---|---|---|
| `HG_LISTEN_HOST` | `0.0.0.0` | 8088 管理台监听地址 |
| `HG_LISTEN_PORT` | `8088` | 管理台端口 |
| `HG_ADMIN_PASSWORD` | 自动生成 | 初始管理密码；安装后请在网页里修改 |
| `HG_MAX_WORKERS` | `12` | Web 工作线程，J4125 推荐 12 |
| `HG_INSTALL_INTEGRATIONS` | `0` | 设为 `1` 等价于 `--with-integrations` |
| `HG_YES` | `0` | 设为 `1` 跳过交互确认 |

## 升级

从新 Release 包升级：

```bash
tar -xzf home-gateway-*.tar.gz
cd home-gateway-*
sudo bash install.sh
```

安装器检测到 `/etc/home-gateway.env` 时会保留可复用配置，并在 `/var/backups/` 创建环境文件备份。Web 配置存放在 `/var/lib/home-gateway/config.json`，不会被源码升级覆盖。

升级后验证：

```bash
systemctl is-active home-gateway.service
systemctl is-active home-gateway-subscription.path
curl -fsS http://127.0.0.1:8088/ >/dev/null
```

如果改动涉及 sing-box：

```bash
sudo sing-box check -c /etc/sing-box/config.json
systemctl is-active sing-box
```

## 卸载

```bash
sudo bash uninstall.sh
```

卸载脚本会停止并移除栖流服务，撤销项目添加的 UFW、iptables、遥测 nftables 与持久 sysctl 设置，并移除 `/opt/home-gateway`。新安装会记录原始转发状态，以便卸载时准确恢复；从旧版本升级但没有快照时，脚本只移除持久规则，不会猜测当前值。

默认保留 `/etc/home-gateway.env` 和 `/var/lib/home-gateway`，方便以后重装。确认栖流自身的登录、面板配置与环境备份都不再需要时：

```bash
sudo bash uninstall.sh --purge
```

默认保留模式也会保留无登录权限的 `home-gateway` 服务账户，以维持配置文件的稳定 UID；安装器记录的 sing-box 目录权限和组成员关系会先恢复。`--purge` 在删除配置后，还会安全删除由本项目首次创建且身份未被管理员改造的账户/组。

两种模式都不会卸载 sing-box、ShellCrash、Tailscale 或 AdGuard Home，也不会删除这些外部组件自己的节点、订阅和过滤数据。增强包随机创建的 AdGuard 恢复凭据保留为 root-only 的 `/etc/adguardhome-home-gateway.env`，避免卸载面板后把现有 AdGuard 锁死；确认不再需要 AdGuard 时应按 AdGuard 官方流程单独处理。

## 安装失败时

优先看：

```bash
journalctl -u home-gateway.service -n 100 --no-pager
systemctl status home-gateway.service --no-pager
```

如果是网络源下载失败，先确认服务器能正常访问 Ubuntu APT 源、sing-box APT 源和 GitHub Release。
