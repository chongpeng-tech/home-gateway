# 栖流 Home Gateway 项目学习导读

这份文档不是安装手册，而是给第一次接触这个仓库的人看的“项目说明书”。读完它，你应该能回答三个问题：

- 这个项目到底解决什么问题？
- 代码、脚本、系统服务分别负责什么？
- 如果我要使用、排错、二次开发或让新的 AI 接手，应该从哪里开始？

如果你只是想马上部署，请先看 [QUICKSTART.md](../QUICKSTART.md)。如果你想系统理解项目，再回到这份导读。

## 1. 一句话理解这个项目

栖流 Home Gateway 是一个部署在 Ubuntu 服务器上的家庭软路由管理系统。它让家里的 J4125、N100、迷你主机、旧笔记本等设备变成“可用网页管理的家庭网关”：国内服务直连，国际服务走你自己配置的代理节点，同时把 Tailscale 远程回家、AdGuard Home 广告拦截、ShellCrash 节点切换、设备在线和流量统计放进一个 8088 管理页面里。

它的重点不是替代所有路由器功能，而是让普通家庭网络在不刷 OpenWrt、不换主路由的情况下，多出一台“更聪明的旁路网关”。

## 2. 适合谁使用

这个项目适合这些场景：

- 家里已经有一台 Ubuntu 服务器，想让手机、iPad、电脑连接 Wi-Fi 后自动获得更好的分流体验；
- 不想每台设备单独配置代理、DNS 或 App；
- 想继续用原来的 Wi-Fi 路由器，只把“默认网关”交给 Ubuntu 服务器；
- 已经在用 ShellCrash 或 Mihomo，希望在网页里测节点延迟、一键切换节点；
- 想在外面通过 Tailscale 安全打开家里的 8088 管理页；
- 想把 AdGuard Home 的拦截统计、设备在线状态和流量排行做成家庭网络仪表盘。

不适合这些场景：

- 需要企业级多 WAN、复杂 VLAN、深度防火墙审计；
- 希望这个项目提供节点、订阅或第三方网络服务；
- 不愿意理解“默认网关 / DHCP / DNS / TUN”这些家庭网络基础概念。

## 3. 它在家庭网络里的位置

推荐拓扑是“主路由继续负责 Wi-Fi，Ubuntu 服务器负责智能转发”。

```text
手机 / iPad / 电脑
        │ 连接原来的 Wi-Fi
        ▼
主路由器：负责 Wi-Fi、拨号、基础 DHCP
        │
        │ 把默认网关指向 Ubuntu 服务器 IP
        ▼
Ubuntu 服务器：Home Gateway + sing-box + ShellCrash
        ├─ 国内服务：百度网盘、哔哩哔哩、抖音等直连
        ├─ 国际服务：ChatGPT、Google、YouTube、GitHub 等走代理
        ├─ DNS：可接入 AdGuard Home 过滤广告
        └─ 远程：可通过 Tailscale 回家打开 8088
```

第一次测试时，不建议直接让全家设备都切过去。最安全的方式是先只改一台 iPad 或电脑的默认网关，确认国内、国际、DNS、节点切换都正常，再考虑在主路由 DHCP 里统一下发。

## 4. 核心功能地图

| 功能 | 用户看到的样子 | 背后主要模块 |
|---|---|---|
| 8088 管理页 | iPad 浏览器打开网页，登录后管理软路由 | `gateway/server.py`、`static/` |
| 智能分流 | 国内直连，国际代理 | `gateway/config.py`、`gateway/singbox.py`、`gateway/catalog.py` |
| sing-box 透明代理 | 不需要每台设备设置代理 App | `gateway/singbox.py`、`systemd/`、`scripts/home-gateway-routing.sh` |
| ShellCrash 节点管理 | 节点列表、延迟测试、一键切换 | `gateway/clash.py`、`gateway/subscription.py` |
| 机场订阅导入 | 网页粘贴订阅链接，交给受保护的本机助手处理 | `scripts/home-gateway-subscription-import.py`、`systemd/home-gateway-subscription.*` |
| Tailscale 远程回家 | 外面也能访问家里 8088 | `gateway/network.py`、`tools/telemetry_collector.py`、`scripts/install-integrations.sh` |
| AdGuard Home | 广告拦截统计进入 8088 | `gateway/network.py`、`systemd/AdGuardHome.service` |
| 设备和流量统计 | 在线设备、实时网速、排行榜 | `tools/telemetry_collector.py`、`gateway/network.py` |
| 发布打包 | 生成 GitHub Release 压缩包 | `tools/make_release.py` |

## 5. 请求是怎么走的

你在浏览器里点击“保存配置”时，大致会发生这些事：

```text
浏览器
  │ POST /api/apply + CSRF Token
  ▼
gateway.server.Handler
  │ 校验登录、Host、Content-Type、请求大小
  ▼
gateway.config
  │ 校验域名、CIDR、节点参数、规则冲突
  ▼
gateway.singbox
  │ 渲染 sing-box JSON 到临时文件
  │ 先执行 sing-box check
  ▼
受限 systemd / polkit 动作
  │ 原子替换配置并重启服务
  ▼
浏览器收到成功或错误信息
```

这里有一个很重要的设计原则：Web 进程不直接拿 root 权限乱执行 shell。它只做配置校验、文件生成、状态读取，然后把必须提权的动作交给 systemd、polkit 或受保护的本机助手。

## 6. 主要目录怎么读

```text
home-gateway/
├─ README.md                  项目首页，给搜索和第一次访问者看
├─ QUICKSTART.md              三分钟快速上手
├─ install.sh                 根目录一键安装入口
├─ gateway/                   Python 后端
├─ static/                    8088 前端页面、样式、动效、图标和字体
├─ scripts/                   Ubuntu 安装、卸载、路由、订阅导入脚本
├─ systemd/                   systemd 服务、path unit、polkit 规则
├─ tools/                     检查、打包、遥测采集、部署验证工具
├─ docs/                      面向用户、运维、开发、发布的完整文档
├─ tests/                     后端、配置、发布打包和结构测试
├─ qa/                        前端、性能、安全、长稳运行的验证记录
├─ enhanced/                  可选 v2rayA 增强工作流
├─ upstream/                  第三方上游快照
└─ third_party/               前端字体、图标、动效来源声明
```

如果你是第一次看源码，建议按这个顺序：

1. `README.md`：理解项目定位和搜索关键词；
2. `QUICKSTART.md`：理解用户安装路径；
3. `docs/NETWORKING.md`：理解默认网关、固定 IP、DNS 和旁路由；
4. `docs/ARCHITECTURE.md`：理解信任边界；
5. `gateway/server.py`：看 8088 API 是怎么组织的；
6. `gateway/config.py`：看配置模型和校验规则；
7. `gateway/singbox.py`：看配置如何变成 sing-box 可执行配置；
8. `static/app.js`：看前端状态和交互如何调用 API；
9. `scripts/install.sh`：看部署到 Ubuntu 时发生了什么；
10. `tools/make_release.py`：看发布包如何保证干净。

## 7. 后端模块导览

### `gateway/settings.py`

负责读取环境变量，决定 8088 监听地址、配置文件路径、ShellCrash API 地址、状态缓存时间、Cookie 安全策略等。生产环境里的主要入口是 `/etc/home-gateway.env`。

### `gateway/server.py`

这是 8088 管理页的 HTTP 后端。项目没有引入大型 Web 框架，而是使用 Python 标准库的 `ThreadingHTTPServer`。这样部署轻、依赖少，也更容易在低功耗小主机上长期运行。

它主要负责登录、登出、Session、CSRF、静态资源服务、安全响应头、API 路由、请求大小限制和并发限制。

### `gateway/auth.py`

负责密码哈希、登录限速、会话管理。密码使用 PBKDF2，不把明文密码存进配置文件。登录后使用 HttpOnly Cookie，变更类请求还需要 CSRF Token。

### `gateway/config.py`

这是配置模型的“单一事实来源”。它定义哪些字段允许出现，哪些协议类型被支持，域名和 CIDR 怎么验证，哪些规则不能冲突。

目前支持的常见代理类型包括 SOCKS、HTTP、Shadowsocks、VMess、VLESS、Trojan、Hysteria2 和 AnyTLS。

### `gateway/catalog.py`

保存推荐的国内直连域名、国际代理域名和服务目录。README 里提到的百度网盘、哔哩哔哩、抖音、ChatGPT、Google、YouTube、GitHub 等默认规则，主要来自这里和 sing-box 的规则集兜底。

### `gateway/singbox.py`

负责把 Home Gateway 的配置渲染成 sing-box 配置，包括 TUN 入站、mixed 入站、DNS 分流、国内直连、私有网段直连、国际代理、最终兜底、可选 AdGuard Home 接入、服务状态、日志和连通性测试。

一个关键安全点是：新配置会先写入候选文件并执行 `sing-box check`，成功后才替换正式配置。

### `gateway/clash.py`

负责对接 ShellCrash/Mihomo 的本机控制 API。它只访问 loopback 地址，主要读取代理组和节点列表、执行延迟测试、把某个代理组切换到用户选择的节点。

### `gateway/subscription.py`

负责订阅导入的 Web 侧逻辑。订阅 URL 是敏感信息，所以不会长期保存在浏览器，也不会回显到网页。Web 进程只把请求写入受保护的运行时队列，然后由 root oneshot 助手处理真正的 ShellCrash 更新。

### `gateway/network.py`

负责读取 Tailscale、AdGuard Home、设备在线和流量统计的归一化快照。它不直接在请求里做重型扫描，而是读取采集器生成的状态文件，让 8088 页面保持轻快。

## 8. 前端模块导览

前端没有复杂构建链，目标是“打开就能跑，部署时不需要 npm build”。

| 文件 | 作用 |
|---|---|
| `static/index.html` | 页面结构、导航、各功能容器 |
| `static/app.js` | 页面状态、API 调用、表单保存、节点切换、统计刷新 |
| `static/styles.css` | 主视觉、布局、组件样式、响应式适配 |
| `static/effects.css` | 控制面板背景和交互动效 |
| `static/effects.js` | 面板内的渐进式动效和滚动 reveal |
| `static/login-effects.css` | 登录页视觉效果 |
| `static/login-effects.js` | 登录页数据流、几何图形和动效 |
| `static/subscription.css` | 机场订阅和节点列表相关样式 |
| `static/icons.svg` | 本地图标精灵 |
| `static/fonts/` | 本地字体，避免依赖外部 CDN |

前端改动要注意三件事：

1. 不要引入远程 CDN 资源，避免破坏离线可部署和 CSP 安全策略；
2. 新增 JS/CSS 后，需要在 `gateway/server.py` 的静态资源白名单里声明；
3. 动效应该是渐进增强：即使浏览器性能弱或用户关闭动效，核心管理功能也必须可用。

## 9. 安装器在 Ubuntu 上做了什么

根目录 `install.sh` 是给用户的一键入口，真正的安装逻辑在 `scripts/install.sh`。

安装器大致会检查系统和 root 权限、安装依赖、创建低权限运行用户、复制后端和前端、生成 `/etc/home-gateway.env`、启用 IP 转发、安装 systemd 服务、安装 sing-box 配置和路由辅助服务，并根据参数决定是否安装 Tailscale、AdGuard Home 和设备流量统计集成。

项目里还有两个重要脚本：

- `scripts/install-integrations.sh`：补装或修复 Tailscale、AdGuard Home、设备统计集成；
- `scripts/uninstall.sh`：卸载项目服务并尽量恢复系统状态。

## 10. 安全模型

这个项目面对的是家庭局域网，但依然按“不要相信浏览器输入、不要让 Web 进程拿过多权限”的思路设计。

主要安全边界：

- 8088 登录有密码哈希、登录限速、Session 上限；
- 变更类 API 需要 CSRF Token；
- 管理页有安全响应头和静态资源白名单；
- ShellCrash API 默认只访问 `127.0.0.1`；
- 订阅 URL 不回显、不长期存浏览器、不通过命令行参数传递；
- Web 进程低权限运行；
- 需要 root 的动作交给 systemd、polkit 或专门的 oneshot 助手；
- 发布包会扫描常见敏感标记，避免把 `.env`、缓存、临时文件打进去。

如果你要新增功能，优先问自己一句：这个功能是否真的需要 Web 进程直接拥有 root 权限？绝大多数情况下答案都应该是“不需要”。

## 11. 智能分流是怎么判断的

Home Gateway 的分流策略可以粗略理解为：

1. 用户明确写入“国际代理”的域名优先走代理；
2. 用户明确写入“国内直连”的域名和网段优先直连；
3. 私有 IP、局域网、保留地址直连；
4. 中国大陆域名和中国大陆 IP 规则集直连；
5. 其他流量默认走代理。

这套策略适合家庭使用，因为国内视频、网盘、支付、电商和社交类服务通常应该保持低延迟直连；AI、搜索、海外媒体、开发协作等服务则按国际代理处理。

## 12. 如果你想增加一个功能

### 增加一个新的国内直连或国际代理域名

通常改这里：

- `gateway/catalog.py`：加入推荐目录；
- 8088 页面保存后，配置会进入 `gateway/config.py` 校验；
- `gateway/singbox.py` 渲染到 sing-box 路由规则。

改完跑：

```bash
python tools/project_check.py
```

### 增加一个新的后端 API

建议顺序：

1. 在 `gateway/server.py` 增加路由分支；
2. 把业务逻辑放到独立模块，不要全塞进 Handler；
3. 变更类请求必须检查登录和 CSRF；
4. 给 `tests/` 增加覆盖；
5. 更新 `docs/API_REFERENCE.md`。

### 增加一个新的前端页面或卡片

建议顺序：

1. 在 `static/index.html` 增加语义结构；
2. 在 `static/app.js` 增加状态和渲染函数；
3. 在 CSS 中复用已有设计 token；
4. 如果新增静态资源，更新 `gateway/server.py` 的 `STATIC_FILES`；
5. 确保 iPad 横屏和手机窄屏都能用。

### 增加一个新的系统集成

比如集成新的 DNS 服务、监控服务或远程访问工具时，优先采用这个模式：

```text
systemd 服务 / 本机工具
        │
        ▼
采集器生成归一化状态文件
        │
        ▼
gateway/network.py 读取快照
        │
        ▼
8088 API 返回前端需要的字段
```

这样可以避免浏览器每次刷新都触发重型系统命令。

## 13. 排错思路

排错时先分层，不要一上来就改所有东西。

| 症状 | 先看哪里 |
|---|---|
| 8088 打不开 | `systemctl status home-gateway`、防火墙、服务器 IP |
| 登录失败 | 初始密码、`/etc/home-gateway.env`、登录限速 |
| 国内网站慢 | 直连域名、DNS、是否错误走代理 |
| ChatGPT 打不开 | 节点是否可用、代理组是否选对、ShellCrash API |
| 节点列表为空 | ShellCrash/Mihomo 控制 API 地址和 secret |
| 广告统计没有数据 | AdGuard Home 是否安装、DNS 是否经过它 |
| 设备排行为空 | telemetry 服务、nftables 计数器、状态文件 |
| 改完配置服务起不来 | `sing-box check -c /etc/sing-box/config.json` |

更完整的症状表在 [TROUBLESHOOTING.md](TROUBLESHOOTING.md)。

## 14. 推荐学习路线

### 半小时路线：会用

1. 读 `README.md`；
2. 读 `QUICKSTART.md`；
3. 读 `docs/NETWORKING.md` 里固定 IP、默认网关、DNS 的部分；
4. 只拿一台设备测试。

### 一天路线：能排错

1. 完成半小时路线；
2. 读 `docs/TROUBLESHOOTING.md`；
3. 读 `docs/OPERATIONS.md`；
4. 在测试设备上练习服务状态、日志、配置检查和回滚。

### 三天路线：能二次开发

1. 完成一天路线；
2. 读 `docs/ARCHITECTURE.md` 和 `docs/DEVELOPMENT.md`；
3. 通读 `gateway/server.py`、`gateway/config.py`、`gateway/singbox.py`；
4. 通读 `static/app.js` 和 `static/styles.css`；
5. 做一个小改动，比如新增一个推荐域名或前端提示；
6. 跑完整检查并生成发布包。

## 15. 常用术语表

| 术语 | 简单解释 |
|---|---|
| 软路由 | 用普通服务器或小主机承担路由、转发、DNS、代理等网络功能 |
| 旁路由 | 不替代主路由拨号和 Wi-Fi，只让部分或全部设备把默认网关指向它 |
| 默认网关 | 设备不知道怎么走的流量会先交给这个地址 |
| DHCP | 路由器自动给设备下发 IP、网关、DNS 的机制 |
| DNS | 把域名解析成 IP 地址的系统 |
| TUN | 虚拟网卡，sing-box 用它接收和处理设备流量 |
| mixed port | 同时支持 HTTP 和 SOCKS 的本地代理端口 |
| sing-box | 本项目主透明代理和分流核心 |
| ShellCrash | 常见的代理订阅和 Mihomo 管理工具 |
| Mihomo | Clash.Meta 的延续项目，常用作代理核心 |
| Tailscale | 基于 WireGuard 的组网工具，用于安全远程回家 |
| AdGuard Home | 家庭 DNS 广告拦截和统计服务 |
| systemd | Ubuntu 上管理后台服务的系统 |
| polkit | 精细授权普通进程执行特定系统动作的机制 |
| CSRF | 防止网页被其他网站诱导发起敏感请求的保护机制 |

## 16. 给后来接手者的建议

这个项目最值得保护的不是某个炫酷页面，而是三个边界：

1. 用户边界：新手必须能看懂、能回滚、能只用一台设备试错；
2. 安全边界：Web 进程不要变成万能 root shell；
3. 发布边界：开源包不要带本地配置、订阅、缓存或临时文件。

只要这三条守住，功能可以慢慢长，界面也可以继续变漂亮。家庭网关这种东西，最好的体验不是“看起来很强”，而是每天安静地工作，出问题时又能让人迅速知道该看哪里。
