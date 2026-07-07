# Ubuntu 部署与回滚

## 文件映射

| 源码 | 服务器位置 | 身份 |
|---|---|---|
| `app.py`, `gateway/`, `static/` | `/opt/home-gateway/` | root-owned，Web 只读 |
| 运行配置 | `/var/lib/home-gateway/config.json` | `home-gateway` 私有 |
| 环境变量 | `/etc/home-gateway.env` | `root:home-gateway 0640` |
| systemd units | `/etc/systemd/system/` | root-owned |
| 固定 helper | `/usr/local/libexec/` | root-owned executable |
| 订阅运行队列 | `/run/home-gateway-subscription/` | `home-gateway 0700` |

`scripts/install.sh` 是全新安装的事实来源；`scripts/install-integrations.sh` 负责 Tailscale、AdGuard 和遥测集成。

## 发布顺序

1. 本地完成快速检查；前端改动再完成浏览器门禁。
2. 在服务器创建带时间戳的 `/var/backups/home-gateway-*` 备份。
3. 使用 `install -m` 写入固定目标，保持 owner/mode；不要直接在 `/opt` 内在线编辑。
4. Python 文件先运行 `python3 -m py_compile`，systemd 文件先运行 `systemd-analyze verify`。
5. `systemctl daemon-reload`（仅 unit 变化时），再重启受影响服务。
6. 等待 8088 就绪，检查静态资源版本、API 鉴权和 journal。

静态资源由 `App` 初始化时载入内存，所以只复制 CSS/JS 而不重启不会生效。

## 发布后检查

```bash
systemctl is-active home-gateway.service
systemctl is-active shellcrash.service
systemctl is-active home-gateway-subscription.path
curl -fsS http://127.0.0.1:8088/ >/dev/null
journalctl -u home-gateway.service -n 50 --no-pager
```

涉及 sing-box 或路由时追加：

```bash
sudo sing-box check -c /etc/sing-box/config.json
systemctl status home-gateway-routing.service --no-pager
```

## 回滚

1. 从发布前备份恢复源码和 unit。
2. 恢复原 owner/mode；配置内容正确但权限错误同样会造成服务不可用。
3. `systemctl daemon-reload`，重启服务。
4. 检查 8088、ShellCrash、sing-box 和家庭设备的国内/国际连通性。

订阅更新本身有独立备份与自动回滚。不要在失败后手工覆盖 `ShellCrash.cfg` 而忽略 YAML、属主和权限。

## 密钥纪律

- 管理密码只通过安装环境或交互输入传入；
- 订阅链接只通过网页 POST 与私有运行队列传递；
- SSH 密码、管理密码、订阅和 API secret 不进入仓库、命令行历史、截图或 QA 报告；
- `/etc/home-gateway.env` 不复制回开发机。
