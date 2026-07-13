# 前端产品化改进审计

日期：2026-07-06

## 参考基线

- GitHub Primer UI Patterns：以清晰导航、渐进披露、降级体验和可确认的保存反馈为基线。
  https://primer.style/product/ui-patterns/
- GitHub Primer Components：借鉴 NavList、ActionList、Banner、Dialog 与表单的层级关系，不复制品牌外观。
  https://primer.style/product/components/
- Apple Human Interface Guidelines：采用自适应导航、清晰阅读顺序、逻辑分组、足够触控空间和安全区域处理。
  https://developer.apple.com/design/human-interface-guidelines/layout
- Radix Primitives Accessibility：对话框、菜单、键盘操作与焦点管理遵循熟悉的 WAI-ARIA 行为。
  https://www.radix-ui.com/primitives/docs/overview/accessibility

项目保持无前端框架和无运行时 CDN；参考的是组件行为与信息架构，而不是引入一套模板皮肤。

## 实际发现并解决的问题

1. 大量说明文字、设备表格和状态标签只有 8–10px，iPad 上信息密度看似精致，实际阅读负担过高。关键正文提升到 12–14px，保留紧凑布局但不再依赖微型字体。
2. 820px iPad 使用六项固定底栏，持续遮挡内容且入口拥挤。现在 621–920px 使用固定导航轨；手机只保留“总览 / 家庭网络 / 机场节点 / 更多”四个入口，高级页面进入原生底部对话框。
3. 英文标语、发光球、粒子、按钮扫光、点击涟漪和渐显叠加，形成明显演示模板感。已删除相关 DOM、脚本加载和 CSS，保留短促、功能性的状态变化。
4. 页面切换时 0.72 秒渐显会让整页呈禁用灰态。已移除，页面切换立即清晰可读。
5. 服务未运行时主标题仍显示“网关正在稳定运行”，会误导用户。主标题、状态徽标和问候提示现与真实 `active + ip_forward` 状态一致。
6. Tailscale 已关闭密钥过期时显示“未提供”，用户无法判断是缺数据还是长期有效。现在明确显示“长期有效”。
7. 新样式一度令 gzip 后 CSS 增至 15,123 bytes，超过 14KB 性能门禁。删除遗留特效代码后降至 13,380 bytes，没有放宽测试阈值。
8. 线上复验发现 AdGuard API 失败后的安装探测可能再次触发 `PermissionError`，拖垮整个网络概览。回退探测现会安全降级，并新增回归测试。
9. 旧 DNS 门禁通过“响应最后四字节”判断 `0.0.0.0`，遇到附加记录会误报。现完整遍历 DNS Question / Answer，并直接查询家庭设备实际使用的 DNS；文档示例使用 `192.0.2.53:53`，不记录真实家庭地址。

## 验证证据

- 真实 Edge / Playwright 前端门禁：300/300
  - 响应式与字号下限：100/100
  - 导航、主题、手机更多面板、状态一致性：100/100
  - Tailscale、AdGuard、设备流量与异常数据渲染：100/100
- 浏览器控制台错误：0
- 非预期 HTTP 错误：0
- Python 单元测试：43/43
- 专家门禁：安全 300/300、静态前端 300/300、性能 300/300
- CSS：63,899 bytes raw / 13,380 bytes gzip
- Ubuntu 实机端到端：300/300
  - LAN 8088 P95：1.681ms
  - Tailscale 8088 P95：1.344ms
  - DNS P95：0.527ms
  - AdGuard 查询增长：300
  - Tailscale 密钥即将过期：否

视觉证据：

- `qa/browser/frontend-300-dashboard.png`
- `qa/browser/frontend-300-ipad.png`
- `qa/browser/frontend-300-phone.png`
- `qa/browser/frontend-300-phone-more.png`

## v21 交互层补充

上一轮删除的是 720ms 整页灰态和逐卡片 reveal；v21 没有恢复这类等待型动画。新的
页面转场在 300–360ms 内完成，只用于说明导航方向和维持空间连续性。直接触摸控件具备
清晰按压态与一次释放回弹；导航、状态条和底部 Sheet 使用材质层，业务内容仍保持高
对比实体背景。所有交互在动效脚本缺失时仍可正常工作，也不改变 API、CSP 或表单语义。

## v22 字体与材质层补充

界面字体改为 Apple 平台原生系统字体优先：iPad 使用 SF Pro / 苹方，Windows 和其他
平台使用各自的 UI 字体回退，不再为页面预加载品牌字体。Liquid Glass 被定义为
“操作层”而不是卡片皮肤，只覆盖导航、全局控制、按钮和瞬时浮层；内容层继续保持
稳定、高对比和高信息密度。实现完全基于本机 HTML / CSS / JavaScript，并对 Safari
前缀、减少动态、降低透明度、增强对比度、forced colors、粗指针 44px 命中区和低性能
模式提供明确降级。当前变更只在本地演示环境中验证，未部署服务器。
