# 栖流 Home Gateway

Ubuntu 软路由 / 家庭网关 / 旁路由管理面板。用 iPad、手机或电脑浏览器管理家里的 Ubuntu 服务器，让国内服务直连，国际服务走你自己配置的代理节点。

English: an iPad-friendly Ubuntu soft router and smart home gateway dashboard for smart routing, sing-box TUN, ShellCrash/Mihomo node switching, Tailscale remote access, AdGuard Home statistics and home-network traffic monitoring.

[![Release](https://img.shields.io/github/v/release/chongpeng-tech/home-gateway?label=download)](https://github.com/chongpeng-tech/home-gateway/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![CI](https://github.com/chongpeng-tech/home-gateway/actions/workflows/ci.yml/badge.svg)](https://github.com/chongpeng-tech/home-gateway/actions/workflows/ci.yml)
[![Ubuntu](https://img.shields.io/badge/Ubuntu-22.04%20%7C%2024.04-E95420)](docs/INSTALLATION.md)
[![sing-box](https://img.shields.io/badge/core-sing--box-1677ff)](https://github.com/SagerNet/sing-box)

> 安全公告：`v0.1.0` 已停止安全支持，不应继续部署。请使用 `v0.1.1` 或更高版本，并在解压前校验同版本 SHA-256。

> 本项目不提供节点、订阅或第三方网络服务。请只使用合法取得且有权使用的网络服务，并遵守所在地法律、服务条款和单位网络政策。

## 这个项目解决什么问题

家里有一台 J4125、N100、迷你主机、旧笔记本或 Ubuntu 服务器时，你可以把它变成家庭软路由：

- 手机、iPad、电脑连上 Wi-Fi 后，不用每台设备单独配置代理；
- 百度网盘、哔哩哔哩、抖音、微信、淘宝等国内服务直连；
- ChatGPT、OpenAI、Claude、Google、YouTube、GitHub 等国际服务走代理；
- 在 8088 网页里管理节点、测延迟、一键切换；
- 在外面通过 Tailscale 安全打开家里的 8088；
- 用 AdGuard Home 过滤广告，并把统计放进同一个面板；
- 查看设备在线状态、实时网速和流量排行榜。

它适合想做“Ubuntu 旁路由、Linux 软路由、家庭网关、透明代理、智能分流、iPad 管理软路由”的用户。

## 立即下载 / 一键安装

推荐从 GitHub Release 下载稳定包：

[下载最新 Release](https://github.com/chongpeng-tech/home-gateway/releases/latest)

在 Ubuntu 服务器上运行：

```bash
sha256sum --ignore-missing -c home-gateway-0.1.1.sha256
tar -xzf home-gateway-0.1.1.tar.gz
cd home-gateway-0.1.1
sudo bash install.sh
```

安全提示：不要把会持续变化的 `main` 分支脚本直接通过 `curl | sudo bash` 交给 root 执行。请下载 Release 包及同版本的 `.sha256`，完成校验后再运行包内安装器；完整命令见 [安装文档](docs/INSTALLATION.md)。

如果要同时安装或修复 Tailscale、AdGuard Home、设备统计等家庭网络集成：

```bash
sudo bash install.sh --with-integrations
```

安装完成后，在 iPad、手机或电脑浏览器打开：

```text
http://服务器局域网IP:8088
```

## 新手怎么用

第一次使用时，建议按这个顺序：

1. 先给 Ubuntu 服务器固定局域网 IP；
2. 安装 Home Gateway；
3. 打开 `http://服务器IP:8088` 登录；
4. 在“机场节点 / ShellCrash”页面导入或读取你的节点；
5. 先点“延迟测试”，再选择一个可用节点；
6. 只拿一台 iPad 或电脑测试，把它的默认网关改成 Ubuntu 服务器 IP；
7. 分别测试国内网站和国际网站；
8. 确认没问题后，再考虑让主路由 DHCP 给全家设备下发这个网关。

如果你设置不了主路由，也可以只在单台设备上手动设置默认网关；如果以后能改主路由，就可以做到“连上 Wi-Fi 自动走软路由”。

更详细的新手步骤在 [QUICKSTART.md](QUICKSTART.md)。

## 推荐家庭网络拓扑

```text
iPad / 手机 / 电脑
        │ 连接原来的 Wi-Fi
        ▼
主路由器：继续负责 Wi-Fi、拨号、基础 DHCP
        │
        │ 默认网关指向 Ubuntu 固定 IP
        ▼
Ubuntu 服务器：Home Gateway + sing-box + ShellCrash
        ├─ 国内服务直连
        ├─ 国际服务走代理节点
        ├─ AdGuard Home 过滤广告
        └─ Tailscale 远程回家访问 8088
```

Ubuntu 服务器必须尽量使用固定局域网 IP。最稳妥的做法是在主路由里给它做 DHCP 地址保留；如果主路由不能设置，再考虑 Ubuntu 自己配置静态 IP。详细说明见 [docs/NETWORKING.md](docs/NETWORKING.md)。

## 功能概览

| 功能 | 说明 |
|---|---|
| 8088 网页管理 | iPad、手机、电脑浏览器都能打开 |
| 智能分流 | 国内服务直连，国际服务代理 |
| sing-box TUN | 透明接管经过 Ubuntu 网关的设备流量 |
| ShellCrash/Mihomo 集成 | 节点列表、延迟测试、一键切换 |
| 机场订阅导入 | 通过受保护的本机助手导入，不在网页回显敏感链接 |
| Tailscale 远程回家 | 外面也能安全访问家里的 8088 |
| AdGuard Home 统计 | 广告拦截数据进入管理页 |
| 设备和流量排行 | 在线状态、实时网速、流量排行榜 |
| 安全基础 | PBKDF2、CSRF、原子限速、敏感字段脱敏、安全响应头、低权限 systemd 服务 |
| 开源发布 | 自带测试、发布包生成、CI、Issue/PR 模板 |

## 文档入口

| 我想做什么 | 看这里 |
|---|---|
| 3 分钟装起来 | [QUICKSTART.md](QUICKSTART.md) |
| 先理解项目、读代码、二次开发 | [docs/PROJECT_STUDY_GUIDE.md](docs/PROJECT_STUDY_GUIDE.md) |
| 下载、安装、升级、卸载 | [docs/INSTALLATION.md](docs/INSTALLATION.md) |
| 固定 IP、默认网关、DNS、Tailscale、AdGuard、ShellCrash | [docs/NETWORKING.md](docs/NETWORKING.md) |
| 修改端口、密码、配置文件和环境变量 | [docs/CONFIGURATION.md](docs/CONFIGURATION.md) |
| 查看 8088 后端接口 | [docs/API_REFERENCE.md](docs/API_REFERENCE.md) |
| 服务、日志、备份、恢复、升级验证 | [docs/OPERATIONS.md](docs/OPERATIONS.md) |
| 出问题怎么查 | [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) |
| 隐私和安全边界 | [docs/PRIVACY_SECURITY_MODEL.md](docs/PRIVACY_SECURITY_MODEL.md) |
| 完整文档地图 | [docs/REFERENCE.md](docs/REFERENCE.md) |

如果你准备贡献代码、让新的 AI 接手、或者想知道项目为什么这样设计，请先读 [项目学习导读](docs/PROJECT_STUDY_GUIDE.md) 和 [AGENTS.md](AGENTS.md)。

## 常见搜索关键词

中文关键词：

- Ubuntu 软路由
- Linux 软路由
- 家庭网关
- 旁路由
- 透明代理
- 智能分流
- sing-box TUN
- ShellCrash 管理面板
- Mihomo 节点切换
- 机场节点延迟测试
- AdGuard Home 统计
- Tailscale 远程回家
- iPad 管理软路由
- 家庭网络仪表盘

English keywords:

- home gateway
- soft router
- Linux router
- Ubuntu gateway
- transparent proxy
- smart routing
- sing-box TUN
- ShellCrash dashboard
- Mihomo node switcher
- AdGuard Home dashboard
- Tailscale home network
- home network traffic monitor

## 项目结构

```text
gateway/       Python 后端、配置校验、API、sing-box/ShellCrash/Tailscale/AdGuard 集成
static/        8088 前端页面、样式、动效、图标和字体
scripts/       Ubuntu 安装、卸载、路由、订阅导入脚本
systemd/       systemd 服务、path unit、polkit 规则
tools/         项目检查、发布打包、遥测采集、部署验证
docs/          安装、网络、配置、API、运维、排障、安全和学习文档
tests/         后端、配置、发布包和项目结构测试
qa/            前端、性能、安全和长稳运行验证记录
```

## 开发和检查

本地低风险检查入口：

```bash
python tools/project_check.py
```

生成干净的 GitHub Release 发布包：

```bash
python tools/make_release.py
```

贡献前请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。安全问题请看 [SECURITY.md](SECURITY.md)，不要在公开 Issue 里粘贴订阅链接、密钥、服务器密码或完整公网暴露信息。

## 开源协作文件

- [贡献指南](CONTRIBUTING.md)
- [行为准则](CODE_OF_CONDUCT.md)
- [支持与求助](SUPPORT.md)
- [安全策略](SECURITY.md)
- [免责声明](DISCLAIMER.md)
- [变更日志](CHANGELOG.md)
- [路线图](ROADMAP.md)
- [第三方声明](NOTICE.md)

## 许可证

本项目使用 [MIT License](LICENSE) 发布。
