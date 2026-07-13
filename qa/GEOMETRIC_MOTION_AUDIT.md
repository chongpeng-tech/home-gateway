# 几何动效与动态标志审计

日期：2026-07-06

## 设计依据

- GitHub Primer：界面首先服务效率、可理解性和响应式体验；动效不能成为完成任务的摩擦。
  https://primer.style/product/getting-started/
- Magic UI Animated Grid：采用低透明度、规则尺度和局部结构感，而不是满屏高亮粒子。
  https://magicui.design/docs/components/animated-grid-pattern
- React Bits：参考其“连续场”背景语言，但没有引入 React、WebGL 或第三方运行时。
  https://www.reactbits.dev/
- MDN `prefers-reduced-motion`：系统请求减少动态效果时，停止非必要运动。
  https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/At-rules/@media/prefers-reduced-motion

## 实现

### QILIO 参数化标志

- 删除中文字符 Logo，桌面、iPad 导航轨与登录页统一使用几何标志。
- 主轮廓按“三角形 → 方形 → 六边形 → 圆形”循环，分别表达分流、网关、网络拓扑
  与持续流动；三个彩色节点明确代表直连、代理与私有网络，中心方块代表本机控制面。
- 每个正多边形的径向距离使用
  `r(θ,n) = R cos(π/n) / cos(mod(θ−α,2π/n)−π/n)`，再以 smoothstep 在相邻
  形状之间插值；64 个等角采样点保证变形连续且轮廓清晰。
- 轮廓约每 80ms 更新一次，并在每个形状上短暂停留；系统减少动态效果或用户暂停时
  固定为清晰三角形。
- favicon 同步使用同一几何语言。

### 矢量流场背景

- 使用 Canvas 2D，每个粒子的方向由连续向量场决定：
  `φ(x,y,t) = 1.08 sin(8.4y + 0.00019t) + 0.92 cos(7.1x - 0.00014t) + 0.38 sin(5.2(x+y) + 0.00009t)`。
- 鼠标或触控笔接近时只产生局部角度扰动，不移动正文、不影响点击。
- 普通设备上限 78 个粒子 / 24 FPS；低功耗或省流模式上限 42 个粒子 / 14 FPS；像素比封顶 1.5。
- 标签页进入后台时停止请求动画帧；主题变化时重绘静态层。

### 用户控制与可访问性

- 顶栏新增动效暂停按钮，状态写入 `localStorage`，刷新后保持。
- `prefers-reduced-motion: reduce` 时 Canvas、Logo 与路由脉冲全部静止，按钮显示系统接管状态。
- 页面文字、按钮、表格均不参与连续位移动画。

### 恢复的环境与交互动效（v10）

- 恢复登录页三层极光、控制台透视网格、蓝紫绿环境色团与指针环境光。
- 恢复 Hero 网格漂移、参数化色场、沿边框运动的光束和桌面端路由面板倾斜。
- 恢复卡片指针高光、分段入场、数值更新过渡、按钮与触控点击涟漪。
- 短暂涟漪同时使用 `animationend` 与 700ms 定时兜底清理，登录层隐藏或暂停动效时不会残留。
- 可见动效样式独立为 `effects.css`（约 2.3KB gzip），主 `styles.css` 仍低于 14KB gzip 门槛。

## 验证

- 真实浏览器体验：300/300
  - 响应式、Canvas 覆盖、像素比和粒子预算：100/100
  - 页面导航、主题、动效开关与手机面板：100/100
  - 网络数据、异常内容与状态呈现：100/100
- 三角形、方形、六边形与圆形轮廓持续变形：通过
- 暂停状态刷新后保持：通过
- 环境网格、色团与 Hero 光束持续运动：通过
- 按钮触摸涟漪及自动清理：通过
- iPad 减少动态效果模拟：通过
- 浏览器产品错误：0
- Python 单元测试：43/43
- 安全 / 静态前端 / 性能门禁：各 300/300
- 资源体积：CSS 13,699 bytes gzip；动效脚本 2,574 bytes gzip

## 服务器交付验证

- 部署目标：Ubuntu `<LAN_IP>:8088`，部署前备份记为
  `<DEPLOYMENT_BACKUP>`；公开报告不记录真实地址和服务器路径。
- 本地与服务器的 `index.html`、`styles.css`、`effects.js`、`favicon.svg`
  和 `app.js` SHA-256 全部一致。
- 局域网 `http://<LAN_IP>:8088/` 与 Tailscale
  `http://<TAILSCALE_IP>:8088/` 均返回 HTTP 200 和 v9 页面标记。
- 服务器运行回归：300/300；局域网 HTTP P95 1.712ms、Tailscale HTTP
  P95 1.420ms、DNS P95 0.539ms，AdGuard 查询增长 300。
- `home-gateway`、`sing-box`、`AdGuardHome`、`tailscaled` 与流量遥测服务均在运行；
  部署后日志未出现 traceback、exception、error 或 failed。
- 运行报告：`qa/runtime-server-300-geometric.json`。

### v10 特效恢复部署

- 部署前备份：`<DEPLOYMENT_BACKUP>`。
- 局域网与 Tailscale 页面均加载 `effects.css?v=10`、`effects.js?v=10`，并包含极光、
  环境背景、Hero 光束与网格节点；`effects.css` gzip 为 2,277 bytes。
- 服务器持续验证 300/300：局域网 HTTP P95 1.756ms、Tailscale HTTP P95
  1.669ms、DNS P95 0.552ms，AdGuard 查询增长 300。
- 运行报告：`qa/runtime-server-300-restored-effects.json`。

## v11 GitHub × Matrix 登录场景

- 参考 MIT 开源项目：`Rezmason/matrix`（3.8k stars）、`canvas-nest.js`
  （4.3k stars）和 `tsParticles`（8.9k stars）；来源与取舍记录在
  `third_party/login-effects/README.md`。
- 使用独立 Canvas 2D 数字雨、五条三次贝塞尔数据路径、发光数据头、动态吞吐率与
  路由状态；普通设备最多 92 列 / 24 FPS，低功耗设备最多 58 列 / 15 FPS，DPR
  封顶 1.25。
- 桌面采用 GitHub 式双栏工程主页；iPad 纵向改为数据 Hero 与登录卡片上下布局；
  手机只保留安全登录卡片和较弱的背景数据流。
- 登录成功或标签页进入后台后停止 Canvas；系统开启减少动态效果时绘制静态数据雨。
- 新增资源总计约 6.3KB gzip，不使用 CDN、React、Three.js 或 WebGL。
- 浏览器门禁验证：Matrix 帧号和吞吐率持续变化、iPad / 手机无横向溢出、登录控件
  可用、登录后 Canvas 自动停止、减少动态效果降级正常。
- 生产备份：`<DEPLOYMENT_BACKUP>`；局域网与
  Tailscale 均加载 v11 登录资源，本地与服务器四项 SHA-256 完全一致。
- 服务器持续验证 300/300：局域网 HTTP P95 1.801ms、Tailscale HTTP P95
  1.661ms、DNS P95 0.541ms，AdGuard 查询增长 300。
- 运行报告：`qa/runtime-server-300-matrix-login.json`。

## v12 可辨认几何品牌

- 删除原 Lissajous 曲线与双层旋转线框，改为一个高对比主轮廓、三个网络节点和中央
  控制芯片；32px 导航与登录尺寸仍能清楚辨认。
- 主轮廓按三角形、方形、六边形和圆形循环，每段先停留再以 smoothstep 过渡；三个
  节点始终贴合轮廓，分别使用直连绿、代理蓝与私网紫。
- favicon 同步为静态六边形版本，保留同一节点语义。
- 浏览器 300/300，自动验证三个品牌实例、九个节点、轮廓路径持续变化与减少动态效果。
- 生产备份：`<DEPLOYMENT_BACKUP>`；局域网与
  Tailscale 均加载 v12，本地与服务器四项 SHA-256 完全一致。

视觉证据：

- `qa/browser/frontend-300-login.png`
- `qa/browser/frontend-matrix-login-ipad.png`
- `qa/browser/frontend-matrix-login-phone.png`
- `qa/browser/frontend-300-dashboard.png`
- `qa/browser/frontend-300-ipad.png`
- `qa/browser/frontend-300-ipad-dashboard.png`
- `qa/browser/frontend-300-phone.png`

## v21 iOS 式直接触控反馈（仅本地，待确认部署）

设计依据更新为 Apple HIG 的 Motion、Buttons 与 Materials：动效必须短促、精确并与
操作方向一致；自定义按钮必须有按压态；半透明材质只用于导航和控制层，内容层保持
稳定实体表面。网页实现同时遵循 MDN 对 `prefers-reduced-motion`、合成层动画和
`will-change` 克制使用的建议。

- 页面切换按导航顺序使用 16px 方向位移、透明度和轻微缩放，360ms 内结束；每次重新
  进入均重新触发，但不恢复旧版逐卡片滚动 reveal。
- 按钮、导航、节点卡片、开关、操作行和底部 Sheet 行统一使用“按下压缩—释放单次
  回弹”，只动画 `transform` 与 `opacity`，不会阻塞下一次操作。
- iPad / 桌面全局状态条滚动后形成悬浮控制层；半透明和模糊不应用到内容卡片，且
  `prefers-reduced-transparency` 时退回实体背景。
- 开关滑块使用一次柔和 settling；订阅折叠、确认框、手机底部 Sheet 和 Toast 根据
  各自空间来源进入，避免无意义的统一淡入。
- `prefers-reduced-motion` 或页面内动效暂停启用时，页面转场、按压回弹、对话框和
  折叠动效均停止；状态变化仍通过文字、颜色和位置表达。
- 自动化新增真实触摸按下/释放、页面转场开始与收尾、滚动景深、Sheet 转场以及减少
  动态效果降级检查。
- 本地验收：真实浏览器 300/300（响应式、交互、渲染各 100/100），专家门禁
  900/900（安全、前端、性能各 300/300），浏览器控制台错误与非预期响应均为 0。
- 本节只证明本地 v21；没有连接、复制或重启 Ubuntu 服务器服务。

## v22 Apple 优先字体与 Liquid Glass（仅本地，待确认部署）

设计依据来自 Apple 的 Liquid Glass 技术概览、WWDC25 “Meet Liquid Glass” 与
Typography 指南。另对照了 MIT 许可的 `rdev/liquid-glass-react`、
`shuding/liquid-glass` 等高关注实现，但没有复制其 React、SVG displacement 或
WebGL 代码：这些方案在 Safari 的位移能力不完整，且不符合本项目无框架、无运行时
依赖和 iPad 优先的性能边界。

- 删除 Mona Sans / Mona Sans Mono 的运行时声明和预加载；界面使用
  `-apple-system`、SF Pro、苹方优先的原生系统字体栈，iPad 直接采用系统字体，
  Windows 使用 Segoe UI / 微软雅黑回退。普通指标改用系统字体与 tabular numbers，
  只有代码、日志和规则编辑器保留系统等宽字体。
- Liquid Glass 只用于侧栏、全局状态控制条、顶栏按钮、确认框、手机底部 Sheet 和
  Toast；Hero、指标、设备、网络功能与表单内容卡片继续使用实体表面。
- 材质由本机 CSS 的 `backdrop-filter`、饱和度、半透明 tint、镜面边缘和阴影组成，
  同时提供 `-webkit-backdrop-filter`。精细指针和触摸只让真正可按的 clear-glass
  小控件更新一次高光位置，不移动宿主，也不重绘整块侧栏或弹窗。
- 侧栏和 Toast 使用独立暗色光学参数；退出按钮不再玻璃叠玻璃。粗指针环境下按钮、
  输入、文字按钮与复制按钮的命中区至少 44px，并为深色浮层提供高对比焦点环。
- `prefers-reduced-motion` 停止页面转场、回弹与追光；
  `prefers-reduced-transparency` 关闭玻璃、遮罩与登录面板模糊；
  `prefers-contrast: more`、forced colors 和效率模式均有实体背景降级。
- Toast 显示/关闭改为只切换 `show` / `error` 状态类，避免旧 `className` 赋值移除
  `liquid-glass` 材质类；业务消息、计时和关闭逻辑保持不变。
- 资源仍全部同源，没有 CDN、远程字体、远程脚本、新框架或 CSP 放宽；缓存版本统一
  更新为 v22。本节只涉及本地工作区和本地演示服务，没有连接 Ubuntu 服务器。
- 本地最终验收：真实浏览器 300/300，专家门禁 900/900，Python 单元与 API 集成测试
  118 项通过、1 项因 Windows 不支持测试所需符号链接而跳过；浏览器控制台错误和
  非预期响应均为 0。

参考：

- https://developer.apple.com/documentation/TechnologyOverviews/liquid-glass
- https://developer.apple.com/videos/play/wwdc2025/219/
- https://developer.apple.com/design/human-interface-guidelines/typography
- https://github.com/rdev/liquid-glass-react
- https://github.com/shuding/liquid-glass
