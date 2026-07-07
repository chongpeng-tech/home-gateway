# 支持与求助

## 先读这些

- 新手安装：`QUICKSTART.md`
- 完整文档入口：`docs/REFERENCE.md`
- 故障排查：`docs/TROUBLESHOOTING.md`
- 常见问题：`docs/FAQ.md`
- 安全与隐私：`SECURITY.md`

## 提问前请准备

- 操作系统版本：`lsb_release -a`
- 项目版本或 Git commit；
- 安装方式：Release 包 / GitHub 一行安装 / 源码；
- 是否使用 ShellCrash、Tailscale、AdGuard Home；
- 相关服务状态：

  ```bash
  systemctl status home-gateway.service --no-pager
  systemctl status sing-box.service --no-pager
  ```

- 已打码日志：

  ```bash
  journalctl -u home-gateway.service -n 80 --no-pager
  journalctl -u sing-box.service -n 80 --no-pager
  ```

## 不要公开贴

- 管理密码；
- 订阅链接；
- 节点链接；
- `/etc/home-gateway.env` 原文；
- ShellCrash/Mihomo API secret；
- 家庭公网 IP；
- MAC 地址和完整家庭拓扑截图。

## 哪些问题适合 issue

- 安装脚本失败；
- 8088 页面或 API 报错；
- 明确可复现的分流错误；
- 文档不清楚或步骤过期；
- 安全边界、权限、回滚机制相关问题。

## 哪些问题可能无法支持

- 第三方机场节点不可用；
- 违反所在地法律、服务条款或单位网络政策的用途；
- 把管理端口暴露到公网后造成的问题；
- 大幅修改过系统防火墙、Docker/Kubernetes/VPN 后无法复现的混合环境。
