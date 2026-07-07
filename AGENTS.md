# Home Gateway 接管指南

本文件是 AI 与新维护者的第一入口。先读这里，再读 `docs/ARCHITECTURE.md`，不要仅凭文件名猜测运行边界。

## 不可破坏的约束

1. 不在源码、日志、命令行参数或测试报告中保存管理密码、机场订阅、节点密钥和控制密钥。
2. 8088 Web 服务必须继续以 `home-gateway` 低权限用户运行。需要 root 的订阅更新通过 `/run/home-gateway-subscription` 与独立 systemd oneshot 完成。
3. 前端保持无构建运行：本地字体、图标、CSS、JS 均由 Python 服务直接提供；禁止运行时 CDN、内联脚本和放宽 CSP。
4. `upstream/v2raya/` 是带许可证的上游快照，不属于主版本业务代码。除升级上游外不要修改。
5. 配置应用和订阅更新失败必须保留或恢复上一份可用配置。
6. 部署后必须重启 `home-gateway.service`；静态资源在进程启动时读入内存。

## 建议阅读顺序

1. `README.md`：产品能力与用户操作。
2. `docs/ARCHITECTURE.md`：组件、信任边界和数据流。
3. `docs/DEVELOPMENT.md`：本地运行、改功能与测试。
4. `docs/DEPLOYMENT.md`：Ubuntu 文件映射、发布和回滚。
5. 与任务直接相关的实现和测试文件。

## 代码地图

- `app.py` / `gateway/settings.py`：生产兼容入口和统一环境配置。
- `gateway/server.py`：HTTP、认证门禁、API 路由和静态资源白名单。
- `gateway/config.py` / `gateway/singbox.py`：配置校验、渲染、应用与回滚。
- `gateway/clash.py`：只访问本机 Mihomo API 的节点读取、测速和切换。
- `gateway/subscription.py`：低权限 Web 进程的订阅请求队列。
- `scripts/home-gateway-subscription-import.py`：root oneshot；唯一允许改 ShellCrash 订阅的路径。
- `gateway/network.py` / `tools/telemetry_collector.py`：Tailscale、AdGuard 和家庭设备统计。
- `static/index.html` / `static/app.js`：页面结构、状态与主要交互。
- `static/effects.js`：可暂停、尊重 reduced-motion 的非关键动效。
- `scripts/` / `systemd/`：Ubuntu 安装和权限边界。
- `tests/`：确定性单元与 API 集成测试；`qa/`：高成本浏览器和耐久门禁。

## 每次改动的最小闭环

1. 修改实现和同层测试。
2. 新增静态文件时同步 `gateway.server.STATIC_FILES`；结构测试会检查 HTML 引用。
3. 运行 `python tools/project_check.py`。
4. 改前端时启动本地预览，再运行 `python tools/project_check.py --browser`。
5. 涉及 systemd、路由、DNS、订阅或权限时，按 `docs/DEPLOYMENT.md` 在服务器做服务状态与回滚验证。

不要把“测试通过”理解为可以自动改家庭网络。修改默认网关、DNS、UFW、nftables、订阅或 Tailscale 账户状态前，仍需确认任务授权和回退路径。
