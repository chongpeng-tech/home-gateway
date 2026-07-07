# 安装与升级

栖流 Home Gateway 面向 Ubuntu 家庭服务器。默认安装主版本：8088 管理台 + sing-box TUN 智能分流；可选增强包会加入 Tailscale、AdGuard Home 和设备流量统计。

## 系统要求

| 项目 | 要求 |
|---|---|
| 操作系统 | Ubuntu 22.04/24.04 或 Debian 系 |
| 权限 | 需要 `sudo`，因为会安装 systemd 服务、APT 软件源、nftables/polkit 规则 |
| 网络 | 服务器能访问 APT 软件源、sing-box 软件源和项目发布包 |
| 硬件 | J4125、N100、旧笔记本、迷你主机均可；建议有线连接 |
| 浏览器 | iPad Safari、Chrome、Edge、Firefox 等现代浏览器 |

安装前建议先在主路由里给服务器做 DHCP 地址保留。若你无法配置主路由，至少先确认服务器当前 IP，并只让单台设备试用。

## 方法 A：GitHub Release 发布包

```bash
tar -xzf home-gateway-*.tar.gz
cd home-gateway-*
sudo bash install.sh
```

完整增强安装：

```bash
sudo bash install.sh --with-integrations
```

## 方法 B：GitHub 一行安装

把仓库名替换成真实仓库：

```bash
curl -fsSL https://raw.githubusercontent.com/chongpeng-tech/home-gateway/main/install.sh | sudo bash
```

完整增强安装：

```bash
curl -fsSL https://raw.githubusercontent.com/chongpeng-tech/home-gateway/main/install.sh | sudo bash -s -- --with-integrations
```

如果发布在别的分支或 tag：

```bash
curl -fsSL https://raw.githubusercontent.com/chongpeng-tech/home-gateway/main/install.sh \
  | sudo bash -s -- --repo your-name/home-gateway --ref v0.1.0
```

## 安装器会做什么

主安装器：

1. 安装 `ca-certificates`、`curl`、`nftables`、`polkitd`、`python3`；
2. 添加 sing-box 官方 APT 源并安装 sing-box；
3. 创建 `home-gateway` 低权限系统用户；
4. 复制 `app.py`、`gateway/`、`static/` 到 `/opt/home-gateway`；
5. 写入 `/etc/home-gateway.env`；
6. 安装 systemd、polkit 和路由 helper；
7. 开启 IPv4/IPv6 转发；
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
sudo HG_LISTEN_PORT=18088 HG_ADMIN_PASSWORD='change-me-now' bash install.sh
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

卸载脚本只移除栖流管理服务、运行队列、环境文件和 `/opt/home-gateway`。它不会卸载 sing-box、ShellCrash、Tailscale 或 AdGuard Home，避免误删你已有的网络环境。

## 安装失败时

优先看：

```bash
journalctl -u home-gateway.service -n 100 --no-pager
systemctl status home-gateway.service --no-pager
```

如果是网络源下载失败，先确认服务器能正常访问 Ubuntu APT 源、sing-box APT 源和 GitHub Release。
