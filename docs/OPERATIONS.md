# 运维手册

这份手册给已经安装好的 Ubuntu 服务器使用。所有命令默认在服务器上运行。

## 服务清单

| 服务 | 作用 |
|---|---|
| `home-gateway.service` | 8088 Web 管理台 |
| `sing-box.service` | TUN、DNS 分流、代理核心 |
| `home-gateway-routing.service` | sing-box 启停时的路由/防火墙兼容 helper |
| `home-gateway-subscription.path` | 监听订阅导入请求 |
| `home-gateway-subscription.service` | root 权限导入 ShellCrash 订阅 |
| `home-gateway-telemetry.service` | 可选，设备与流量统计 |
| `AdGuardHome.service` | 可选，DNS 广告过滤 |

## 常用状态检查

```bash
systemctl status home-gateway.service --no-pager
systemctl status sing-box.service --no-pager
systemctl status home-gateway-subscription.path --no-pager
```

增强包：

```bash
systemctl status home-gateway-telemetry.service --no-pager
systemctl status AdGuardHome.service --no-pager
tailscale status
```

## 日志

8088 管理台：

```bash
journalctl -u home-gateway.service -n 120 --no-pager
```

sing-box：

```bash
journalctl -u sing-box.service -n 120 --no-pager
```

订阅导入：

```bash
journalctl -u home-gateway-subscription.service -n 120 --no-pager
```

流量统计：

```bash
journalctl -u home-gateway-telemetry.service -n 120 --no-pager
```

## 应用配置后的验证

```bash
sudo sing-box check -c /etc/sing-box/config.json
systemctl is-active sing-box.service
curl -fsS http://127.0.0.1:8088/ >/dev/null
```

国际连通性可在网页点“测试国际网络”，也可手动：

```bash
curl -fsS --max-time 12 --proxy socks5h://127.0.0.1:7890 https://www.gstatic.com/generate_204
```

端口号以网页配置的 mixed port 为准。

## 备份

建议至少备份：

```bash
sudo bash -c '
  set -e
  umask 077
  destination="/var/backups/home-gateway-$(date +%Y%m%d%H%M%S).tar.gz"
  temporary="$(mktemp /var/backups/.home-gateway-backup.XXXXXX)"
  trap '\''rm -f -- "$temporary"'\'' EXIT
  tar -czf "$temporary" \
    /etc/home-gateway.env \
    /var/lib/home-gateway/config.json \
    /etc/sing-box/config.json
  chmod 0600 "$temporary"
  mv -fT -- "$temporary" "$destination"
  trap - EXIT
  printf "备份已保存：%s\n" "$destination"
'
```

备份包含管理凭据和节点密钥，必须保持 `root:root 0600`，不要上传到公开网盘或 issue。

如果使用 ShellCrash，还应按 ShellCrash 自身方式备份订阅和配置。

## 恢复

1. 停止服务：

   ```bash
   sudo systemctl stop home-gateway.service sing-box.service
   ```

2. 恢复文件；
3. 确认 owner/mode；
4. 检查 sing-box 配置；
5. 启动服务：

   ```bash
   sudo systemctl start sing-box.service
   sudo systemctl start home-gateway.service
   ```

配置内容正确但权限错，也会导致服务不可用。

## 升级与回滚

升级：

```bash
tar -xzf home-gateway-*.tar.gz
cd home-gateway-*
sudo bash install.sh
```

安装器会备份 `/etc/home-gateway.env` 到 `/var/backups/home-gateway.env.<timestamp>`。如果升级后 8088 无法访问，先看 journal，再恢复上一版发布包并重跑安装脚本。

## 改端口

编辑 `/etc/home-gateway.env`：

```text
HG_LISTEN_PORT=18088
```

重启：

```bash
sudo systemctl restart home-gateway.service
```

如果 UFW 启用，需要放行新端口并考虑删除旧端口规则。

## 重置管理密码

优先在网页“系统设置”里修改。若完全忘记密码，建议：

1. 停止 `home-gateway.service`；
2. 备份 `/var/lib/home-gateway/config.json`；
3. 用一次性脚本生成新的 `admin` 哈希，或移走状态文件重新初始化；
4. 重新登录后立即修改密码。

不要把新密码写进仓库或 issue。
