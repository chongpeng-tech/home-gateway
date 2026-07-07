# Notices

栖流 Home Gateway 主体代码使用 MIT License，见 `LICENSE`。

本项目包含或参考以下第三方组件、字体、图标、规则/上游项目。它们保留各自许可证和版权声明。

## Runtime / upstream

- sing-box  
  项目：<https://github.com/SagerNet/sing-box>  
  本项目默认通过官方 APT 源安装，不在发布包内携带 sing-box 二进制。

- SagerNet sing-geosite / sing-geoip rule sets  
  用途：生成 sing-box 远程规则集 URL，用于中国域名/IP 直连兜底。

- v2rayA  
  项目：<https://github.com/v2rayA/v2rayA>  
  上游快照：`upstream/v2raya`  
  许可证：GNU AGPL-3.0，见 `upstream/v2raya/LICENSE`。

- AdGuard Home  
  项目：<https://github.com/AdguardTeam/AdGuardHome>  
  增强安装器按需下载官方 Linux amd64 发布包，不在本仓库携带二进制。

- Tailscale  
  项目：<https://tailscale.com/>  
  本项目只读取/配置本机 `tailscale` CLI 状态，不携带 Tailscale 二进制。

## Frontend assets

- Lucide Icons  
  项目：<https://github.com/lucide-icons/lucide>  
  本地许可证：`third_party/lucide/LICENSE`。

- GitHub Primer Brand / Mona Sans  
  项目：<https://primer.style/brand/>、<https://github.com/github/mona-sans>  
  本地许可证：`third_party/primer-brand/LICENSE`。

- Magic UI patterns  
  项目：<https://github.com/magicuidesign/magicui>  
  本地许可证：`third_party/magicui/LICENSE.md`。本项目使用其动效设计模式的框架无关实现，不在运行时加载 CDN。

## User-provided data

用户自行提供的代理节点、订阅链接、API token、路由规则和家庭网络配置不属于本项目许可证授权范围，也不应提交到仓库。
