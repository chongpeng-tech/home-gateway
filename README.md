# 栖流 Home Gateway

Ubuntu 软路由 / 家庭网关 / 旁路由管理面板。用 iPad 或手机浏览器管理家里的 Ubuntu 服务器，让国内服务直连、国际服务走你自己的代理节点。

English: an iPad-friendly Ubuntu soft router and smart home gateway manager powered by sing-box, ShellCrash, Tailscale and AdGuard Home.

[![Release](https://img.shields.io/github/v/release/chongpeng-tech/home-gateway?label=download)](https://github.com/chongpeng-tech/home-gateway/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![CI](https://github.com/chongpeng-tech/home-gateway/actions/workflows/ci.yml/badge.svg)](https://github.com/chongpeng-tech/home-gateway/actions/workflows/ci.yml)
[![Ubuntu](https://img.shields.io/badge/Ubuntu-22.04%20%7C%2024.04-E95420)](docs/INSTALLATION.md)
[![sing-box](https://img.shields.io/badge/core-sing--box-1677ff)](https://github.com/SagerNet/sing-box)

> 项目不提供节点或订阅服务。请只使用合法取得且有权使用的网络服务，并遵守所在地法律、服务条款和单位网络政策。

## 立即下载 / 一键安装

如果你只是想安装，直接下载最新 Release：

[下载 home-gateway-0.1.0.tar.gz](https://github.com/chongpeng-tech/home-gateway/releases/download/v0.1.0/home-gateway-0.1.0.tar.gz)

在 Ubuntu 服务器上运行：

~~~bash
tar -xzf home-gateway-0.1.0.tar.gz
cd home-gateway-0.1.0
sudo bash install.sh
~~~

也可以一行安装：

~~~bash
curl -fsSL https://raw.githubusercontent.com/chongpeng-tech/home-gateway/main/install.sh | sudo bash
~~~

完整增强包会同时安装/修复 Tailscale 远程回家、AdGuard Home 广告过滤、设备在线和流量统计：

~~~bash
sudo bash install.sh --with-integrations
~~~

安装完成后，用 iPad、手机或电脑浏览器打开：

~~~text
http://服务器局域网IP:8088
~~~

## 这个项目适合谁

- 家里有一台 J4125、N100、旧笔记本、迷你主机或 Ubuntu 服务器；
- 想做 Linux 软路由、家庭网关、旁路由、透明代理或智能分流；
- 不想刷 OpenWrt，想继续用现有 Wi-Fi 路由器；
- 希望在 iPad/手机上用网页管理节点、规则、远程访问和广告过滤；
- 已经使用 ShellCrash，想在 8088 管理页里看节点、测速和一键切换；
- 想把 Tailscale、AdGuard Home、设备在线状态和流量排行放到一个面板里。

## 它能做什么

- 国内服务直连：百度网盘、哔哩哔哩、抖音、爱奇艺、淘宝、微信等；
- 国际服务代理：ChatGPT、OpenAI、Claude、Google、YouTube、GitHub 等；
- sing-box TUN 透明代理、DNS 分流、nftables 路由；
- ShellCrash/Mihomo 节点列表、整组延迟测试、一键切换；
- HTTPS 机场订阅导入到 ShellCrash；
- Tailscale 安全远程回家；
- AdGuard Home 广告拦截统计；
- 设备在线状态、实时网速和流量排行榜；
- 登录限速、PBKDF2、CSRF、安全响应头和 systemd 沙箱。

## 搜索关键词

Ubuntu 软路由、Linux 软路由、家庭网关、旁路由、透明代理、智能分流、sing-box TUN、ShellCrash 管理面板、机场节点切换、AdGuard Home 统计、Tailscale 远程访问、iPad 管理软路由、home gateway、soft router、transparent proxy、smart routing、home network dashboard。

## 快速文档入口

| 我想做什么 | 看这里 |
|---|---|
| 3 分钟装起来 | [QUICKSTART.md](QUICKSTART.md) |
| 下载、安装、升级、卸载 | [docs/INSTALLATION.md](docs/INSTALLATION.md) |
| 固定 IP、默认网关、DNS、Tailscale、AdGuard、ShellCrash | [docs/NETWORKING.md](docs/NETWORKING.md) |
| 8088 环境变量和配置文件 | [docs/CONFIGURATION.md](docs/CONFIGURATION.md) |
| 8088 后端 API | [docs/API_REFERENCE.md](docs/API_REFERENCE.md) |
| 出问题怎么查 | [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) |
| 完整文档地图 | [docs/REFERENCE.md](docs/REFERENCE.md) |

## 给新手的一句话说明

你不需要每台手机都手动设置。正式上线时，只要让主路由 DHCP 把“默认网关”下发为 Ubuntu 服务器 IP，或让 Ubuntu 接管 DHCP，设备连上 Wi-Fi 后就会自动走软路由。首次测试请只改一台设备，确认没问题再全家切换。

## 维护者入口

第一次部署请看 [3 分钟快速开始](QUICKSTART.md)。完整参考文档入口是 [docs/REFERENCE.md](docs/REFERENCE.md)，里面按“新手、管理员、开发者、开源维护者”整理了安装、网络、配置、API、排障、隐私安全和发布流程。

准备增加功能或让新的 AI 接管时，请先阅读 [AGENTS.md](AGENTS.md)。组件边界、开发流程和 Ubuntu 发布/回滚分别记录在 [架构文档](docs/ARCHITECTURE.md)、[开发指南](docs/DEVELOPMENT.md) 与 [部署指南](docs/DEPLOYMENT.md)。统一的低风险检查入口是：

~~~bash
python tools/project_check.py
~~~

准备开源或上传 GitHub Release 时，请看 [开源发布清单](docs/OPEN_SOURCE_RELEASE.md)。生成干净发布包：

~~~bash
python tools/make_release.py
~~~

开源协作相关文件：

- [贡献指南](CONTRIBUTING.md)
- [行为准则](CODE_OF_CONDUCT.md)
- [支持与求助](SUPPORT.md)
- [安全策略](SECURITY.md)
- [免责声明](DISCLAIMER.md)
- [变更日志](CHANGELOG.md)
- [路线图](ROADMAP.md)
- [第三方声明](NOTICE.md)

## 文档地图

| 主题 | 文档 |
|---|---|
| 小白安装 | [QUICKSTART.md](QUICKSTART.md) |
| 完整安装/升级/卸载 | [docs/INSTALLATION.md](docs/INSTALLATION.md) |
| 固定 IP、网关、DNS、Tailscale、AdGuard、ShellCrash | [docs/NETWORKING.md](docs/NETWORKING.md) |
| 环境变量、状态文件、配置 JSON | [docs/CONFIGURATION.md](docs/CONFIGURATION.md) |
| 8088 后端接口 | [docs/API_REFERENCE.md](docs/API_REFERENCE.md) |
| 服务、日志、备份、恢复、升级验证 | [docs/OPERATIONS.md](docs/OPERATIONS.md) |
| 常见故障 | [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) |
| 隐私与安全模型 | [docs/PRIVACY_SECURITY_MODEL.md](docs/PRIVACY_SECURITY_MODEL.md) |
| FAQ | [docs/FAQ.md](docs/FAQ.md) |

## 核心能力

- GitHub Primer Brand 风格、易用优先的中文管理界面，采用 Mona Sans、本地动态背景与细腻微交互，针对桌面、iPad 和手机响应式优化；
- 81 个明确国内直连域名，覆盖影音、云盘、办公、电商、生活和社交；
- 71 个明确国际代理域名，覆盖 AI、开发、搜索、媒体、社交和协作；
- SagerNet 中国域名和中国大陆 IP 规则集作为智能兜底；
- ChatGPT、OpenAI、Claude、Google、YouTube、GitHub 等默认代理；
- 百度网盘、哔哩哔哩、抖音、爱奇艺、淘宝、微信等默认直连；
- sing-box TUN、DNS 分流、nftables 自动路由和配置失败回滚；
- 独立低权限账户、精确 polkit 授权、systemd 沙箱和 128 MiB 内存硬限制；
- 登录限速、PBKDF2 密码、CSRF、会话上限、严格输入验证和安全响应头；
- 在 8088 网页中导入 ShellCrash 机场订阅，支持整组延迟测试和一键切换生效；
- 服务重启、日志查看、深色模式和完整键盘操作。

完整服务目录位于 gateway/catalog.py。

## 推荐网络拓扑

~~~text
iPad / 手机 / 电脑
        │  默认网关指向 Ubuntu 固定局域网 IP
        ▼
栖流 + sing-box ── 中国大陆服务 ──► 家庭宽带直连
        │
        └──────── 国际服务 ───────► 你的代理节点 ──► Internet
~~~

Ubuntu 服务器必须使用固定局域网 IP。最安全的做法是在主路由中为它配置 DHCP 地址保留。

## 安装主版本

支持 Ubuntu 22.04/24.04 或更新版本：

~~~bash
cd home-gateway
sudo bash install.sh
~~~

如果从 GitHub Release 下载压缩包，解压后同样运行 `sudo bash install.sh`。需要同时安装 Tailscale 远程回家、AdGuard Home 和设备流量统计时运行：

~~~bash
sudo bash install.sh --with-integrations
~~~

安装器会：

1. 从 sing-box 官方 APT 软件源安装核心；
2. 开启 IPv4/IPv6 转发；
3. 安装并启动 home-gateway.service；
4. 为 UFW 添加仅限私有网段的管理端口规则；
5. 输出随机管理密码和访问地址。

安装完成后在 iPad Safari 打开：

~~~text
http://服务器局域网IP:8088
~~~

首次登录后：

1. 在“代理节点”填写你自己的节点并保存；
2. 先点击“测试国际网络”确认节点可用；
3. 只在一台 iPad 上把默认网关改为 Ubuntu IP；
4. DNS 可填 223.5.5.5，不要填 Ubuntu IP；
5. 重新连接 Wi-Fi，分别测试哔哩哔哩和 ChatGPT；
6. 验证正常后，再从主路由 DHCP 向其他设备下发新网关。

如果设备无法联网，立即恢复原来的默认网关和 DNS。

### J4125 推荐配置

安装器默认使用 `HG_MAX_WORKERS=12`，适合 J4125 的 4 核 4 线程与低功耗定位。常用配置和静态资源常驻内存，sing-box 状态默认缓存 3 秒，CSS/JS/SVG 支持 gzip 与 ETag；systemd 同时设置 `TasksMax=64`、`MemoryHigh=96M`、`MemoryMax=128M`，避免管理面板与转发核心争抢资源。

可在 `/etc/home-gateway.env` 调整：

~~~text
HG_MAX_WORKERS=12
HG_STATUS_CACHE_TTL=3
HG_SECURE_COOKIE=0
~~~

只有在前端已由 HTTPS 反向代理完整终止 TLS 时才设置 `HG_SECURE_COOKIE=1`，否则浏览器不会回传安全 Cookie。

## 分流策略

规则按以下顺序匹配：

1. 用户明确指定的国际代理域名；
2. 用户明确指定的国内直连域名和网段；
3. 私有 IP 绕过；
4. SagerNet 中国域名和 GeoIP 直连；
5. 其他流量默认代理。

管理页可以一键恢复维护过的国内/国际推荐目录。后端会拒绝无效域名、重复冲突规则和带协议路径的服务器地址。

## 订阅管理备选：v2rayA 增强版

如果你更需要多订阅批量管理和 v2rayA 生态，可使用项目内的增强版：

~~~bash
sudo bash enhanced/install.sh
~~~

然后打开 http://服务器IP:2017 创建账号、导入订阅，并执行：

~~~bash
sudo home-gateway-profile
~~~

它会通过 v2rayA API 应用同类的大陆直连、国际代理、TProxy 和自动更新设置。上游源码快照位于 upstream/v2raya，来源与改动见 enhanced/UPSTREAM.md。

不要同时启用 sing-box 主版本和 v2rayA 版本的透明路由功能。

## 复用已有 ShellCrash 节点

如果服务器已由 ShellCrash 管理订阅，可让 ShellCrash 保持“纯净模式”，仅提供本机 mixed/SOCKS 端口，再由栖流的 sing-box 负责 TUN 与国内/国际分流：

~~~bash
python3 tools/configure_shellcrash_upstream.py http://服务器IP:8088 \
  --upstream-port 7890 --mixed-port 7891 \
  --upstream-uid "$(id -u shellcrash)"
~~~

安装器会部署随 sing-box 启停的 UFW 兼容服务，只放行私网来源到 sing-box 动态内部端口及 `hg-tun0` 转发；ShellCrash 用户 UID 会从 TUN 路由中排除，避免上游代理环路。

管理页默认连接 `http://127.0.0.1:9999` 的 ShellCrash/Mihomo 控制接口。在“机场节点”页可以粘贴一个 HTTPS 机场订阅链接、查看全部手动节点、执行整组延迟测试，并点击节点卡片立即切换；切换手动节点时，系统也会自动把主策略组切到手动组，确保选择真正生效。若控制接口设置了密钥，在 `/etc/home-gateway.env` 填写 `HG_CLASH_API_SECRET` 后重启 `home-gateway`。

订阅链接作为敏感凭据处理：浏览器不持久化、不回显；链接只通过受保护的本机运行队列交给 root 更新助手。助手沿用 ShellCrash 的订阅转换模式，更新前备份 `ShellCrash.cfg` 和当前 YAML，下载、校验或重启失败时自动恢复旧配置。导入期间不要关闭页面，通常需要 10–60 秒。

## 运维

### 家庭网络集成

管理页的“家庭网络”包含三项本机集成：

- Tailscale 安全远程访问：发布家庭子网，并允许通过 Tailscale 专用地址打开 8088；
- AdGuard Home：在 sing-box 智能 DNS 分流之前过滤广告与追踪域名；
- 隐私友好的设备统计：使用独立 nftables 计数表，仅保存设备 IP、MAC 和流量大小，不记录访问内容。

在已有主版本上安装或修复这些集成：

~~~bash
sudo bash scripts/install-integrations.sh
~~~

安装后还需要在 Tailscale 管理台完成两项账户级操作：为服务器批准家庭子网路由，并关闭该服务器的密钥过期。iPad 安装 Tailscale、登录同一账户后，即可访问管理页显示的 `100.x.x.x:8088` 专用地址。

AdGuard 管理接口只监听 `127.0.0.1:3000`，不直接暴露给局域网或公网；8088 面板只读取经过归一化的统计数据。客户端即使仍填写公共 DNS，只要流量经过 sing-box TUN，也会被转交给 AdGuard 过滤。

主版本：

~~~bash
systemctl status home-gateway
systemctl status sing-box
journalctl -u home-gateway -n 100 --no-pager
journalctl -u sing-box -n 100 --no-pager
sudo sing-box check -c /etc/sing-box/config.json
~~~

v2rayA 增强版：

~~~bash
sudo home-gateway-diagnose
sudo home-gateway-backup
sudo home-gateway-restore /path/to/backup.tar.gz
~~~

## 质量验证

本轮专业审计识别并修复了 222 个独立改进问题，台账见 qa/IMPROVEMENTS.md。

家庭网络集成另有三条独立 300 轮门禁、一条真实浏览器 300 轮门禁，以及部署服务器 300 轮端到端耐久验证：

~~~bash
python3 qa/run_integrations_900.py

# 需要 Playwright 与本机预览服务
node qa/run_frontend_300.mjs

# 在已部署的 Ubuntu 服务器上运行
python3 qa/runtime_soak_300.py
~~~

验收结论与实际修复的问题见 `qa/NETWORK_INTEGRATION_AUDIT.md`。

在此基础上又完成三条互相独立的确定性改进轨道，每条恰好 300 轮：安全 300、前端 300、J4125 性能 300，共 900 轮。逐轮证据见 `qa/EXPERT_900_IMPROVEMENTS.md`，独立报告见 `qa/security-300.md`、`qa/frontend-300.md`、`qa/performance-300.md`，完成审计见 `qa/EXPERT_COMPLETION_AUDIT.md`。

~~~bash
python3 qa/run_expert_900.py
~~~

最近一次三轨门禁结果均为 `300/300`。性能基准中，配置缓存读取中位数约 `0.035 ms`，渲染中位数约 `0.007 ms`，内存静态资源请求中位数约 `0.35 ms`，CSS gzip 后约为原大小的 `24.9%`。

300 轮确定性质量门禁：

~~~bash
python3 qa/run_300_rounds.py
~~~

测试构成：

- 152 轮国内/国际域名路由验证；
- 48 轮配置有效性与异常输入验证；
- 30 轮密码、会话和资源上限验证；
- 35 轮前端、无障碍和响应式契约验证；
- 20 轮安装、备份、恢复与诊断验证；
- 15 轮 sing-box TUN、DNS 和安全合并验证。

最近结果见 qa/latest-results.md 和 qa/latest-results.json。

完整单元与 API 集成测试：

~~~bash
python3 -m unittest discover -s tests -v
bash -n scripts/*.sh enhanced/*.sh
node --check static/app.js
~~~

浏览器验收覆盖：

- 1280×720 桌面；
- 820×1180 iPad 纵向；
- 390×844 手机；
- 登录、导航、规则目录、深色模式、确认对话框和横向溢出。

最后一次真实浏览器验收中，三种尺寸均无横向溢出，Lucide SVG 图标尺寸有效，深色主题成功切换，浏览器控制台为零错误。

## 安全说明

- 不要把 8088、2017 或本地代理端口映射到公网；
- 管理页默认使用局域网 HTTP，只适合可信家庭网络；
- 应用仅获得重启 `sing-box.service` 所需的精确 polkit 权限；sing-box 仅可启停固定的路由兼容服务，两者均不能执行任意 root 命令；
- 远程管理请先通过 WireGuard 或 Tailscale 回到家庭网络；
- “跳过证书验证”只用于临时排错；
- 更改家庭 DHCP 前务必先用单台设备验证；
- 服务器同时运行 Docker、Kubernetes、VPN 或复杂防火墙时，需要检查 nftables 兼容性。

## 开源来源

- [sing-box 官方项目](https://github.com/SagerNet/sing-box)
- [sing-box APT 安装文档](https://sing-box.sagernet.org/installation/package-manager/)
- [v2rayA 官方项目](https://github.com/v2rayA/v2rayA)
- [v2rayA RoutingA 文档](https://v2raya.org/en/docs/manual/routinga/)
- [Lucide 图标项目](https://github.com/lucide-icons/lucide)
- [GitHub Primer Brand UI](https://primer.style/brand/)
- [GitHub Mona Sans](https://github.com/github/mona-sans)
- [Magic UI](https://github.com/magicuidesign/magicui)

v2rayA 上游使用 GNU AGPL-3.0，许可证完整保留在 `upstream/v2raya/LICENSE`。界面使用本地构建的 Lucide SVG 精灵、Primer Brand 官方 Mona Sans 字体，以及基于 Magic UI MIT 组件模式的框架无关动效；来源与许可证保留在 `third_party/`，运行时不连接字体、图标或动效 CDN。
