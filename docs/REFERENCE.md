# 参考文档总览

这份目录面向准备使用、部署、维护或二次开发栖流 Home Gateway 的人。第一次接触项目时，建议先读 [QUICKSTART.md](../QUICKSTART.md)；如果想理解项目整体和代码结构，先读 [项目学习导读](PROJECT_STUDY_GUIDE.md)。

## 用户与部署者

- [快速开始](../QUICKSTART.md)：下载、安装、首次登录、单台设备试用。
- [项目学习导读](PROJECT_STUDY_GUIDE.md)：项目定位、网络模型、代码结构、二次开发路线和术语表。
- [安装与升级](INSTALLATION.md)：系统要求、安装方式、升级、卸载、环境变量覆盖。
- [网络接入指南](NETWORKING.md)：固定 IP、默认网关、DNS、Tailscale、AdGuard、ShellCrash 集成。
- [常见问题](FAQ.md)：新手最容易卡住的概念和排错判断。
- [故障排查](TROUBLESHOOTING.md)：按症状定位 8088、sing-box、订阅、节点、DNS、流量统计。

## 管理员与运维

- [配置参考](CONFIGURATION.md)：`/etc/home-gateway.env`、运行状态文件、Web 配置 JSON。
- [运维手册](OPERATIONS.md)：服务状态、日志、备份、恢复、升级后验证、回滚。
- [隐私与安全模型](PRIVACY_SECURITY_MODEL.md)：信任边界、敏感数据、权限、暴露面。
- [API 参考](API_REFERENCE.md)：8088 管理台 HTTP API、鉴权、CSRF、请求/响应结构。

## 开发者与开源维护者

- [项目学习导读](PROJECT_STUDY_GUIDE.md)：适合第一次接手项目时先读，帮助理解整体脉络。
- [架构文档](ARCHITECTURE.md)：模块边界、数据流和系统设计。
- [开发指南](DEVELOPMENT.md)：本地预览、测试、前端/后端改动方式。
- [部署指南](DEPLOYMENT.md)：Ubuntu 文件映射、发布顺序、回滚纪律。
- [开源发布清单](OPEN_SOURCE_RELEASE.md)：GitHub Release 打包、校验和、发布前检查。
- [贡献指南](../CONTRIBUTING.md)：提交代码前的检查和安全规则。
- [安全策略](../SECURITY.md)：公开报告问题时如何避免泄露凭据。
- [免责声明](../DISCLAIMER.md)：使用边界、法律与断网风险提醒。
- [路线图](../ROADMAP.md)：项目方向和暂不计划的事项。

## 一句话定位

| 我想做什么 | 看哪里 |
|---|---|
| 给家里服务器装上 | `QUICKSTART.md`、`INSTALLATION.md` |
| 先理解这个项目 | `PROJECT_STUDY_GUIDE.md` |
| iPad 怎么改网关 | `NETWORKING.md` |
| 导入机场订阅或切换节点 | `NETWORKING.md`、`FAQ.md` |
| 修改端口、密码、ShellCrash API | `CONFIGURATION.md` |
| 查看所有 8088 后端接口 | `API_REFERENCE.md` |
| 服务挂了怎么恢复 | `TROUBLESHOOTING.md`、`OPERATIONS.md` |
| 给项目提 PR | `CONTRIBUTING.md`、`DEVELOPMENT.md` |
| 发 GitHub Release | `OPEN_SOURCE_RELEASE.md` |
