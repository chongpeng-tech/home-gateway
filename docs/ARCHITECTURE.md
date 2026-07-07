# 架构与信任边界

## 总览

```mermaid
flowchart LR
  B["iPad / 浏览器"] -->|"HTTP 8088 · Session + CSRF"| W["home-gateway Web\n低权限用户"]
  W --> C["配置校验与 sing-box 渲染"]
  C -->|"受限 polkit / 固定文件"| S["sing-box + 路由服务"]
  W -->|"127.0.0.1:9999"| M["ShellCrash / Mihomo API"]
  W -->|"0600 请求文件"| Q["/run 订阅队列"]
  Q --> P["root systemd oneshot"]
  P -->|"备份 · 更新 · 失败回滚"| M
  W --> N["Tailscale / AdGuard / 设备统计\n只读归一化快照"]
```

主进程不使用 Web 框架和数据库。配置保存在 JSON 文件，静态资源在启动时压缩并读入内存，适合 J4125 这类低功耗常驻设备。

## 请求生命周期

1. `gateway.server.Handler` 拒绝异常 Host、跨站 POST、非 JSON 变更请求和非法长度。
2. 登录成功后，HttpOnly `SameSite=Strict` Cookie 标识会话；所有变更接口还要求 CSRF Token。
3. API 只返回浏览器需要的归一化字段，订阅 URL、控制密钥和节点凭据不回显。
4. `ThreadingHTTPServer` 由有界信号量限制并发，避免管理页与转发核心争抢资源。

## 配置与路由

- `gateway/config.py` 是输入模式和业务约束的单一事实来源。
- `gateway/catalog.py` 保存推荐国内直连与国际代理目录。
- `gateway/singbox.py` 生成完整配置，先校验候选文件，成功后原子替换。
- `scripts/home-gateway-routing.sh` 与 systemd unit 负责固定的主机路由动作；Web 进程不能执行任意 shell。

## ShellCrash 两条路径

- 普通节点操作：`gateway/clash.py` 仅允许访问 loopback HTTP API，负责读取、测速、选择。
- 订阅导入：`gateway/subscription.py` 把敏感链接写入 `0600` 运行时请求；root oneshot 备份 ShellCrash 配置，调用其原生更新入口，并在失败时恢复内容、属主和权限。

不要把 root 更新逻辑合并回 Web 进程，也不要通过 URL 查询参数、进程参数或 journal 传递订阅链接。

## 前端

前端没有打包步骤：

- `index.html` 是语义结构和全部页面容器；
- `app.js` 管理 API、页面状态和用户操作；
- `effects.js` 与 `login-effects.js` 只做渐进增强，关闭后不影响功能；
- `styles.css` 是基础与业务样式，功能专属样式可独立成小文件；
- `icons.svg`、`fonts/` 与所有第三方来源均在本地。

严格 CSP 是架构约束。新增脚本或样式应加入静态资源白名单和 HTML 外链，不应引入 inline 或远程资源。

## 主版本与增强版

根目录的 Python + sing-box + ShellCrash 集成是主版本。`enhanced/` 是可选 v2rayA 工作流，`upstream/v2raya/` 是其上游源码快照。两套透明路由不可同时启用。
