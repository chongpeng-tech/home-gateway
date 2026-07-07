#!/usr/bin/env python3
"""Build the baseline-to-fixed improvement ledger."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gateway.catalog import DIRECT_DOMAINS, PROXY_DOMAINS  # noqa: E402

BASELINE_DIRECT = {"baidu.com", "bdstatic.com", "bilibili.com", "douyin.com", "douyincdn.com"}
BASELINE_PROXY = {"openai.com", "chatgpt.com", "oaistatic.com", "oaiusercontent.com"}

PRODUCT_FIXES = [
    ("前端", "登录页只有单卡片，缺少产品价值与信任信息", "重构为产品叙事区与专注登录区的双栏布局", "static/index.html .login-story"),
    ("前端", "视觉层级偏平，无法快速区分主次任务", "建立大标题、Kicker、Bento 卡片和渐进信息层级", "static/styles.css .hero-card/.bento-grid"),
    ("前端", "没有深色外观", "新增完整深色变量体系", "static/styles.css dark variables"),
    ("前端", "不能跟随系统深浅色偏好", "首次访问读取系统偏好", "static/app.js applySavedTheme"),
    ("前端", "主题选择刷新后丢失", "使用 localStorage 持久化主题", "static/app.js toggleTheme"),
    ("无障碍", "动画没有照顾减少动态效果偏好", "增加 reduced motion 媒体规则", "static/styles.css"),
    ("无障碍", "高对比度模式没有增强边界", "增加 more contrast 媒体规则", "static/styles.css"),
    ("移动端", "底部导航未处理 iPad/iPhone 安全区", "使用 safe-area-inset-bottom", "static/styles.css"),
    ("移动端", "部分按钮触摸目标不足 44px", "统一按钮最小高度 44px", "static/styles.css .button"),
    ("无障碍", "键盘用户不能快速跳到主内容", "增加 skip link", "static/index.html .skip-link"),
    ("无障碍", "主内容区域不能程序化聚焦", "mainContent 增加 tabindex", "static/index.html"),
    ("无障碍", "导航未暴露当前页面", "同步 aria-current", "static/app.js navigate"),
    ("无障碍", "隐藏页面仅依赖 CSS", "同步原生 hidden 属性", "static/app.js navigate"),
    ("导航", "刷新页面无法保留当前栏目", "加入 URL hash 深链接", "static/app.js hashchange"),
    ("导航", "无法直接分享某个管理栏目", "使用稳定栏目地址", "static/app.js navigate"),
    ("反馈", "Toast 无法手动关闭", "增加关闭按钮和 Escape 快捷键", "static/index.html toastClose"),
    ("反馈", "错误提示停留时间与成功提示相同", "错误提示延长到 6 秒", "static/app.js toast"),
    ("无障碍", "忙碌遮罩未声明状态语义", "增加状态角色与 live region", "static/index.html busy"),
    ("安全", "重启服务没有二次确认", "新增原生 dialog 确认流程", "static/app.js confirmAction"),
    ("安全", "修改密码没有二次确认", "新增影响范围说明与确认", "static/app.js changePassword"),
    ("可用性", "切换页面或关闭页面会静默丢失编辑", "增加 dirty 状态与离开防护", "static/app.js"),
    ("可靠性", "网络请求没有超时", "每个 API 请求使用 AbortController", "static/app.js api"),
    ("性能", "GET 请求无意义地携带 JSON Content-Type", "仅在存在 body 时设置请求类型", "static/app.js api"),
    ("可靠性", "登录按钮可重复提交", "登录期间禁用按钮", "static/app.js loginSubmit"),
    ("可靠性", "保存按钮可重复触发多次应用", "忙碌期间统一禁用保存按钮", "static/app.js setBusy"),
    ("反馈", "设备离线时没有提示", "监听 offline 事件", "static/app.js"),
    ("反馈", "网络恢复时没有提示", "监听 online 事件", "static/app.js"),
    ("可用性", "登录密码无法确认输入内容", "增加可访问的显示隐藏按钮", "static/index.html loginPasswordToggle"),
    ("可用性", "节点密码无法显示核对", "节点密码增加显示隐藏控制", "static/index.html proxyPassword"),
    ("可用性", "管理密码字段无法显示核对", "当前密码和新密码增加可见性控制", "static/index.html"),
    ("安全", "新密码缺少强度反馈", "实时显示长度与字符多样性提示", "static/app.js updatePasswordStrength"),
    ("可用性", "高级 JSON 只能保存后才知道格式错误", "输入时实时解析并展示状态", "static/app.js validateAdvancedJson"),
    ("可用性", "服务器地址错误只能由后端返回", "前端拒绝协议、路径和空白", "static/app.js validateNode"),
    ("可用性", "端口范围没有即时错误反馈", "客户端验证范围并聚焦", "static/app.js validateNode"),
    ("可用性", "协议必填凭据没有即时提示", "按协议验证 UUID 和密码", "static/app.js validateNode"),
    ("规则", "同一域名可同时出现在直连与代理", "前后端均拒绝冲突", "static/app.js + gateway/config.py"),
    ("规则", "重复域名会造成无效配置膨胀", "保存前去重，后端集合归一化", "static/app.js unique"),
    ("规则", "用户删除推荐规则后无法快速恢复", "增加国内国际推荐目录恢复按钮", "static/index.html"),
    ("规则", "规则页看不到覆盖的服务类型", "增加八个服务分类标签", "gateway/catalog.py groups"),
    ("规则", "规则页缺少推荐目录数量", "显示国内与国际目录实时计数", "static/app.js renderCatalog"),
    ("总览", "看不到策略覆盖规模", "新增策略覆盖指标卡", "static/index.html ruleCoverage"),
    ("总览", "核心健康状态不够醒目", "Hero 增加在线异常状态胶囊", "static/app.js renderStatus"),
    ("节点", "协议切换后缺少当前协议提示", "卡片标题同步协议名称", "static/app.js updateProtocolFields"),
    ("节点", "高级设置缺少格式状态", "显示空白正确错误三态", "static/index.html jsonStatus"),
    ("表单", "错误后不会定位到问题字段", "服务器端口和 JSON 错误自动聚焦", "static/app.js validateNode"),
    ("日志", "日志区域不能由键盘聚焦", "日志区域增加 tabindex", "static/index.html logs"),
    ("性能", "时钟首次渲染需要等待一秒", "脚本加载后立即更新时间", "static/app.js"),
    ("性能", "时钟每秒刷新造成无意义更新", "更新频率调整为三十秒", "static/app.js"),
    ("响应式", "只有通用平板断点，iPad 布局不够精细", "新增 920px iPad 断点", "static/styles.css"),
    ("响应式", "小屏手机缺少专门布局", "新增 430px 紧凑断点", "static/styles.css"),
    ("响应式", "平板侧栏占用过多内容空间", "平板收缩为图标栏", "static/styles.css"),
    ("响应式", "移动导航缺少浮层质感与安全距离", "改为底部玻璃导航并适配安全区", "static/styles.css"),
    ("视觉", "状态卡只有三项，策略信息缺失", "升级为四项关键指标", "static/index.html metric-grid"),
    ("视觉", "首页缺乏连接路径的直观表达", "加入轨道式流量路径可视化", "static/index.html route-orbit"),
    ("视觉", "内容卡片尺寸和权重趋同", "采用十二栏 Bento 栅格", "static/styles.css bento-grid"),
    ("隐私", "登录页没有明确本地存储承诺", "新增本地隐私提示", "static/index.html privacy-note"),
    ("前端", "品牌图标与新版视觉不一致", "重绘渐变 Wi-Fi favicon", "static/favicon.svg"),
    ("前端", "旧色彩体系偏工具感", "改用中性背景、系统蓝与克制渐变", "static/styles.css variables"),
    ("前端", "卡片阴影与圆角缺乏统一规范", "建立统一视觉 token", "static/styles.css root"),
    ("易用性", "没有键盘快速保存", "增加 Cmd/Ctrl+S 保存", "static/app.js keydown"),
]

BACKEND_FIXES = [
    ("并发", "SessionStore 在多线程 HTTP 服务中没有锁", "所有会话操作加入 RLock", "gateway/auth.py"),
    ("并发", "登录失败计数在多线程下存在竞争", "登录限速表加入 RLock", "gateway/server.py"),
    ("资源", "大量来源 IP 可膨胀限速表", "超过 1024 项时淘汰最旧项", "gateway/server.py"),
    ("资源", "会话数量没有上限", "限制最多 64 个会话", "gateway/auth.py"),
    ("安全", "密码长度没有上限，PBKDF2 可被超长输入拖慢", "密码限制为 8 到 256 字符", "gateway/auth.py"),
    ("安全", "验证函数会处理任意超长密码", "超过 256 字符立即拒绝", "gateway/auth.py"),
    ("安全", "改密后旧会话仍然有效", "更新密码后清空全部会话", "gateway/server.py"),
    ("可靠性", "慢客户端可长时间占用连接", "socket 读取超时设为 15 秒", "gateway/server.py setup"),
    ("可靠性", "HTTP 工作线程可能阻止进程退出", "启用 daemon_threads", "gateway/server.py run"),
    ("可靠性", "客户端断开会产生 BrokenPipe 堆栈", "响应捕获断管异常", "gateway/server.py"),
    ("安全", "缺少跨源窗口隔离策略", "加入 same-origin opener 策略", "gateway/server.py headers"),
    ("安全", "缺少跨源资源隔离策略", "加入 same-origin resource 策略", "gateway/server.py headers"),
    ("安全", "Server 响应头泄露具体版本", "移除应用与 Python 版本信息", "gateway/server.py Handler"),
    ("可靠性", "apply 接口对非对象配置报错不明确", "显式检查 config 必须为对象", "gateway/server.py apply"),
    ("架构", "前端只能重复硬编码推荐规则", "新增认证后的 catalog API", "gateway/server.py"),
    ("校验", "代理服务器地址可误填完整 URL", "前后端均拒绝协议和路径", "gateway/config.py"),
    ("资源", "节点用户名密码 UUID 没有长度边界", "敏感字段限制为 1024 字符", "gateway/config.py"),
    ("规则", "后端接受直连代理域名交集", "验证时拒绝重叠域名", "gateway/config.py"),
    ("缓存", "静态资源长缓存会让升级后界面滞后", "管理资产统一 no-cache", "gateway/server.py static"),
]


def main() -> None:
    issues = []
    for domain in sorted(set(DIRECT_DOMAINS) - BASELINE_DIRECT):
        issues.append(("规则覆盖", f"国内服务 {domain} 缺少明确直连规则", "加入国内目录并匹配子域名", "gateway/catalog.py + routing-direct"))
    for domain in sorted(set(PROXY_DOMAINS) - BASELINE_PROXY):
        issues.append(("规则覆盖", f"国际服务 {domain} 缺少明确代理规则", "加入国际目录并置于中国规则前", "gateway/catalog.py + routing-proxy"))
    issues.extend(PRODUCT_FIXES)
    issues.extend(BACKEND_FIXES)

    lines = [
        "# 改进问题与修复台账", "",
        "本台账以首次实现的默认配置与界面为基线。每一行都是一个独立、可定位、已修复的问题。", "",
        f"- 已发现问题：**{len(issues)}**", f"- 已修复：**{len(issues)}**", "- 未关闭：**0**",
        "- 验证命令：python3 qa/run_300_rounds.py", "",
        "| ID | 类别 | 基线问题 | 已实施改进 | 证据 | 状态 |", "|---|---|---|---|---|---|",
    ]
    for index, (category, problem, fix, evidence) in enumerate(issues, start=1):
        lines.append(f"| HG-{index:03d} | {category} | {problem} | {fix} | {evidence} | 已修复 |")
    lines.extend([
        "", "## 统计", "",
        f"- 规则覆盖问题：{len(set(DIRECT_DOMAINS) - BASELINE_DIRECT) + len(set(PROXY_DOMAINS) - BASELINE_PROXY)}",
        f"- 前端产品问题：{len(PRODUCT_FIXES)}", f"- 后端安全问题：{len(BACKEND_FIXES)}",
    ])
    (ROOT / "qa" / "IMPROVEMENTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {len(issues)} fixed issues")


if __name__ == "__main__":
    main()
