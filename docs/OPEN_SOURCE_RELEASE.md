# GitHub 开源发布清单

这份清单用于把项目发到 GitHub，并生成适合新手下载的一键部署包。

## 发布前确认

1. 如果仓库不是 `chongpeng-tech/home-gateway`，同步修改 README、下载文档、Issue 模板和安全报告链接中的仓库地址。
2. 在 GitHub Security 设置中启用 Private vulnerability reporting；未启用前，`SECURITY.md` 只能提供不含细节的公开联络 fallback。
3. 确认没有真实密码、订阅链接、`.env`、SSH 凭据、家庭网络截图或真实 LAN/Tailscale 地址；扫描当前树、Release 资产和 Git 历史，而不只检查最新文件。
4. 确认这些开源健康文件存在：

   - `LICENSE`
   - `NOTICE.md`
   - `README.md`
   - `QUICKSTART.md`
   - `CONTRIBUTING.md`
   - `CODE_OF_CONDUCT.md`
   - `SECURITY.md`
   - `DISCLAIMER.md`
   - `SUPPORT.md`
   - `CHANGELOG.md`
   - `ROADMAP.md`
   - `.github/ISSUE_TEMPLATE/*`
   - `.github/pull_request_template.md`
   - `.github/workflows/ci.yml`
   - `.github/workflows/codeql.yml`

5. 运行本地检查：

   ```bash
   python tools/project_check.py
   python tools/make_release.py --check
   ```

6. 生成发布包：

   ```bash
   python tools/make_release.py
   ```

7. 到 `dist/` 里取这些文件上传 GitHub Release：

   - `home-gateway-<版本>.tar.gz`
   - `home-gateway-<版本>.zip`
   - `home-gateway-<版本>.sha256`
   - `home-gateway-<版本>.MANIFEST.txt`

## 给用户的最短安装说明

下载 Release 后：

```bash
sha256sum --ignore-missing -c home-gateway-*.sha256
tar -xzf home-gateway-*.tar.gz
cd home-gateway-*
sudo bash install.sh
```

不要在发布说明中推荐从 `main` 分支执行 `curl | sudo bash`。面向用户的唯一推荐流程是：下载同版本 Release 压缩包和 `.sha256`、先校验，再运行包内 `install.sh`。

如果要把 Tailscale、AdGuard Home 和设备流量统计也装上：

```bash
sudo bash install.sh --with-integrations
```

## 版本号

版本号来自 `pyproject.toml` 的 `[project].version`。发布新版本前先改这里，再重新打包。

## 不放进发布包的东西

发布脚本会自动排除：

- `.git/`、`dist/`、`node_modules/`、`__pycache__/`、`.pytest_cache/`；
- `.env`、`.env.*`、`*.local.json`；
- 浏览器截图、测试与临时 QA 产物；
- 已停用的 `enhanced/` 安装路径和仅用于来源审计的 `upstream/` 快照。

`third_party/` 的运行时许可证、说明和实际图标会保留；仅供设计溯源的 TypeScript 示例源码不会进入安装包。完整源码仓库仍保留 `upstream/` 供来源审计，但它不会进入面向安装者的运行时压缩包。

## Release 描述模板

~~~markdown
## 栖流 Home Gateway v0.1.1

### 安装

```bash
sha256sum --ignore-missing -c home-gateway-0.1.1.sha256
tar -xzf home-gateway-0.1.1.tar.gz
cd home-gateway-0.1.1
sudo bash install.sh
```

完整增强包：

```bash
sudo bash install.sh --with-integrations
```

只有先看到 `home-gateway-0.1.1.tar.gz: OK` 才继续解压。

### 重要提醒

- 项目不提供节点或订阅；
- 不要把 8088 或代理端口暴露到公网；
- 首次只建议让一台设备试用默认网关；
- 完整文档见 `docs/REFERENCE.md`。
~~~
