# 变更日志

本项目遵循“面向用户可理解”的变更记录：优先说明安装、网络行为、安全边界、配置和 UI 变化。

## [0.1.0] - 2026-07-07

### Added

- Ubuntu 家庭服务器一键安装器 `install.sh`；
- 8088 中文 Web 管理台；
- sing-box TUN、DNS 分流和 nftables 路由集成；
- 国内直连与国际代理推荐域名目录；
- ShellCrash/Mihomo 节点列表、整组延迟测试、一键切换；
- HTTPS 订阅导入到 ShellCrash 的受保护 root helper；
- Tailscale 远程回家、AdGuard Home 统计、设备在线和流量排行榜集成；
- iPad/手机/桌面响应式前端；
- 登录限速、PBKDF2、CSRF、会话上限、安全响应头；
- GitHub Release 打包脚本、校验和、发布清单；
- 完整开源参考文档、Issue/PR 模板和 CI。

### Security

- Web 进程低权限运行；
- 订阅链接不在浏览器持久化、不回显；
- ShellCrash API 仅允许本机 HTTP；
- 管理台默认仅适合局域网或私有 VPN。

### Notes

- 项目不提供节点或订阅服务；
- 发布包包含第三方来源与许可证说明；
- v2rayA 上游快照保留在 `upstream/v2raya`，许可证见其目录。
