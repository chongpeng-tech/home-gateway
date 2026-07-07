# 3 分钟开始：给第一次部署的人

栖流 Home Gateway 是装在 Ubuntu 家庭服务器上的软路由管理面板。你只需要会复制命令、看见网页、粘贴自己的订阅或节点。

> 项目不提供节点或订阅。请只使用你合法取得且有权使用的网络服务。

## 你需要准备什么

- 一台 Ubuntu 22.04/24.04 服务器，能联网；
- 服务器最好接网线；
- 服务器有固定局域网 IP，或者你知道它当前 IP；
- 一台 iPad、手机或电脑，用浏览器打开管理页面；
- 你自己的代理节点或机场订阅。

## 方法 A：下载发布包后安装

```bash
tar -xzf home-gateway-*.tar.gz
cd home-gateway-*
sudo bash install.sh
```

如果你还想顺手装远程回家、广告拦截和设备流量统计：

```bash
sudo bash install.sh --with-integrations
```

## 方法 B：从 GitHub 一行安装

发布到你的 GitHub 仓库后，把下面命令里的 `chongpeng-tech/home-gateway` 换成你的真实仓库：

```bash
curl -fsSL https://raw.githubusercontent.com/chongpeng-tech/home-gateway/main/install.sh | sudo bash
```

完整安装：

```bash
curl -fsSL https://raw.githubusercontent.com/chongpeng-tech/home-gateway/main/install.sh | sudo bash -s -- --with-integrations
```

## 安装成功后做什么

1. 记住终端输出的 `http://服务器IP:8088` 和初始密码；
2. 在 iPad Safari 打开这个地址；
3. 登录后马上改管理密码；
4. 在“机场节点”或“代理节点”里导入你自己的订阅/节点；
5. 先只让一台 iPad 把“路由器/默认网关”改成 Ubuntu 服务器 IP；
6. 测试国内网站和国际网站都正常后，再考虑让全家设备使用它。

如果改完网关后上不了网，把 iPad 的网关和 DNS 改回原来的路由器地址即可。

## 卸载

在源码或发布包目录运行：

```bash
sudo bash uninstall.sh
```

卸载脚本只移除栖流管理服务，不会帮你删除 sing-box、ShellCrash、Tailscale 或 AdGuard Home，避免误伤你已有的网络环境。
