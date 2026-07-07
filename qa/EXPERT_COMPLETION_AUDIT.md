# 安全、前端与 J4125 性能完成审计

审计日期：2026-07-05

## 结论

本次要求已拆为三个互相独立、可重复执行的质量轨道。`qa/run_expert_900.py` 对每条轨道生成恰好 300 个具名检查项；最近一次结果为安全 `300/300`、前端 `300/300`、性能 `300/300`，合计 `900/900`。逐项编号、检查目标和结果记录在 `qa/EXPERT_900_IMPROVEMENTS.md` 以及对应 JSON/Markdown 报告中。

这些轮次是确定性的不同输入、不同契约或不同样本，不以重复执行同一条断言凑数。它们补充而不替代原有 `qa/run_300_rounds.py`、单元/API 集成测试、语法检查和真实浏览器验收。

## 1. 安全轨道（300 轮）

主要改进：

- 管理进程改为专用 `home-gateway` 系统账户；systemd 清空能力集，并启用文件系统、内核、设备、命名空间、进程与系统调用防护。
- 新增精确 polkit 规则，只允许管理账户控制 `sing-box.service`，并只允许 sing-box 启停固定的 UFW 兼容服务；代理与管理进程本身均不以 root 身份运行。
- HTTP 层拒绝畸形 Host、跨站 Origin、跨站 `Sec-Fetch-Site`、Transfer-Encoding、重复 Content-Length、异常 Expect、错误 Content-Type、超长/控制字符 URL 和 TRACE。
- 登录使用有边界的 PBKDF2 记录、速率限制、有上限会话表、HttpOnly/SameSite Cookie、CSRF 与可选 HTTPS Secure Cookie。
- 配置验证增加主机/IP、UUID、加密方法、递归 JSON 深度/规模、非有限数值、保留字段、父子域名冲突等边界。
- 写配置采用临时文件、flush、fsync 与原子替换；sing-box 校验失败时回滚。
- 静态资源使用固定白名单，不从请求路径直接访问文件系统；响应包含 CSP、frame-ancestors、nosniff、Referrer-Policy、Permissions-Policy 等安全头。

证据：`qa/security-300.md`、`qa/security-300.json`、`tests/test_auth.py`、`tests/test_config.py`、`tests/test_server.py`、`systemd/home-gateway.service`、`systemd/49-home-gateway.rules`。

## 2. 前端轨道（300 轮）

主要改进：

- 统一为本地 Lucide SVG 精灵；无外部 CDN、无运行时图标库和额外 JavaScript 负担。
- 使用语义化导航、跳转主内容、可见焦点、ARIA 标签、键盘操作、确认对话框和状态播报。
- 清除动态 `innerHTML`，全部改用安全 DOM 构造，并配合 Trusted Types CSP。
- 增强表单即时验证、错误聚焦、异步加载竞态保护、私密浏览模式存储降级和暗色主题图标反馈。
- 响应式覆盖桌面、iPad 纵向和手机；减少半透明/模糊层，四线程及以下设备自动启用效率模式。

真实浏览器验收：

| 尺寸 | 结果 |
| --- | --- |
| 1280×720 桌面 | 登录、图标和总览正常，无横向溢出 |
| 820×1180 iPad | 两列卡片与侧栏正常，无横向溢出 |
| 390×844 手机 | 单列卡片、底部导航和暗色主题正常，无横向溢出 |

浏览器控制台错误数为 0；可见 SVG `use` 元素均有非零尺寸。

证据：`qa/frontend-300.md`、`qa/frontend-300.json`、`static/index.html`、`static/style.css`、`static/app.js`、`static/icons.svg`。

## 3. J4125 性能轨道（300 轮）

目标硬件依据 Intel 官方规格为 4 核 4 线程、10 W TDP。项目默认 12 个管理请求工作线程，并保留环境变量调节能力。

主要改进：

- 配置目录与服务目录保存在内存；读操作返回深拷贝，避免每个 API 请求重复读盘和解析 JSON。
- 静态资源在启动时预载并预压缩；请求直接复用内存中的 gzip 数据、ETag 和内容类型。
- sing-box 状态采用短 TTL 缓存；变更服务或应用配置后立即失效，兼顾时效与减少 systemctl 子进程。
- 请求线程使用有界信号量，默认 16、J4125 安装值 12；队列与 socket 超时有界，过载时快速返回 503。
- ShellCrash 作为本机上游时通过 `exclude_uid` 绕过 TUN，避免递归代理环路；UFW 兼容链随 sing-box 动态端口自动更新。
- systemd 约束 `TasksMax=64`、`MemoryHigh=96M`、`MemoryMax=128M`，降低管理面板挤占路由转发资源的风险。
- 配置渲染使用紧凑 JSON，写盘一次完成；CSS 在低性能设备减少 backdrop-filter 和绘制层。

最近一次基准摘要（同机相对指标）：

| 指标 | 结果 |
| --- | ---: |
| 配置磁盘读取中位数 | 0.195 ms |
| 配置缓存读取中位数 | 0.035 ms |
| 配置缓存读取 P95 | 0.071 ms |
| sing-box 配置渲染中位数 | 0.007 ms |
| 内存静态资源请求中位数 | 0.353 ms |
| 内存静态资源请求 P95 | 0.538 ms |
| CSS gzip/原始大小 | 24.89% |

证据：`qa/performance-300.md`、`qa/performance-300.json`、`gateway/config.py`、`gateway/server.py`、`gateway/singbox.py`、`scripts/install.sh`。

## 可复现命令

```bash
python3 qa/run_expert_900.py
python3 qa/run_300_rounds.py
python3 -m unittest discover -s tests -v
python3 -m compileall -q app.py gateway qa tools
node --check static/app.js
bash -n scripts/*.sh enhanced/*.sh
```

J4125 规格来源：[Intel Processor N4100/N4120/J4105/J4125 Product Brief](https://www.intel.com/content/dam/www/public/us/en/documents/product-briefs/celeron-processors-n-series-j-series-brief.pdf)。
