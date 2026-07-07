# GitHub 开源发布清单

这份清单用于把项目发到 GitHub，并生成适合新手下载的一键部署包。

## 发布前确认

1. 如果仓库不是 `chongpeng-tech/home-gateway`，先修改根目录 `install.sh` 里的 `DEFAULT_GITHUB_REPO`，并同步更新 `QUICKSTART.md` 的示例命令。
2. 同步检查 `.github/ISSUE_TEMPLATE/config.yml` 里的 GitHub 链接是否指向真实仓库。
3. 确认没有真实密码、订阅链接、`.env`、SSH 凭据或家庭网络截图。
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
tar -xzf home-gateway-*.tar.gz
cd home-gateway-*
sudo bash install.sh
```

从 GitHub main 分支一行安装：

```bash
curl -fsSL https://raw.githubusercontent.com/chongpeng-tech/home-gateway/main/install.sh | sudo bash
```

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
- 浏览器截图和临时 QA 产物。

`upstream/` 和 `third_party/` 会保留，用于许可证和来源审计。

## Release 描述模板

~~~markdown
## 栖流 Home Gateway v0.1.0

### 安装

```bash
tar -xzf home-gateway-0.1.0.tar.gz
cd home-gateway-0.1.0
sudo bash install.sh
```

完整增强包：

```bash
sudo bash install.sh --with-integrations
```

### 校验

下载 `home-gateway-0.1.0.sha256` 后校验：

```bash
sha256sum -c home-gateway-0.1.0.sha256
```

### 重要提醒

- 项目不提供节点或订阅；
- 不要把 8088 或代理端口暴露到公网；
- 首次只建议让一台设备试用默认网关；
- 完整文档见 `docs/REFERENCE.md`。
~~~
