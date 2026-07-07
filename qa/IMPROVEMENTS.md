# 改进问题与修复台账

本台账以首次实现的默认配置与界面为基线。每一行都是一个独立、可定位、已修复的问题。

- 已发现问题：**222**
- 已修复：**222**
- 未关闭：**0**
- 验证命令：python3 qa/run_300_rounds.py

| ID | 类别 | 基线问题 | 已实施改进 | 证据 | 状态 |
|---|---|---|---|---|---|
| HG-001 | 规则覆盖 | 国内服务 12306.cn 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-002 | 规则覆盖 | 国内服务 126.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-003 | 规则覆盖 | 国内服务 163.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-004 | 规则覆盖 | 国内服务 360buyimg.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-005 | 规则覆盖 | 国内服务 alicdn.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-006 | 规则覆盖 | 国内服务 alipay.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-007 | 规则覆盖 | 国内服务 aliyun.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-008 | 规则覆盖 | 国内服务 amap.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-009 | 规则覆盖 | 国内服务 autonavi.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-010 | 规则覆盖 | 国内服务 baidubce.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-011 | 规则覆盖 | 国内服务 baidupcs.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-012 | 规则覆盖 | 国内服务 bcebos.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-013 | 规则覆盖 | 国内服务 biliapi.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-014 | 规则覆盖 | 国内服务 bilicdn1.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-015 | 规则覆盖 | 国内服务 bilivideo.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-016 | 规则覆盖 | 国内服务 bytedance.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-017 | 规则覆盖 | 国内服务 byteimg.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-018 | 规则覆盖 | 国内服务 cctv.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-019 | 规则覆盖 | 国内服务 cctvpic.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-020 | 规则覆盖 | 国内服务 cnki.net 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-021 | 规则覆盖 | 国内服务 csdn.net 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-022 | 规则覆盖 | 国内服务 ctrip.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-023 | 规则覆盖 | 国内服务 dianping.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-024 | 规则覆盖 | 国内服务 dingtalk.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-025 | 规则覆盖 | 国内服务 douyinpic.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-026 | 规则覆盖 | 国内服务 douyu.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-027 | 规则覆盖 | 国内服务 dpfile.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-028 | 规则覆盖 | 国内服务 ele.me 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-029 | 规则覆盖 | 国内服务 feishu.cn 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-030 | 规则覆盖 | 国内服务 gitee.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-031 | 规则覆盖 | 国内服务 gtimg.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-032 | 规则覆盖 | 国内服务 hdslb.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-033 | 规则覆盖 | 国内服务 huawei.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-034 | 规则覆盖 | 国内服务 huya.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-035 | 规则覆盖 | 国内服务 iqiyi.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-036 | 规则覆盖 | 国内服务 ixigua.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-037 | 规则覆盖 | 国内服务 jd.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-038 | 规则覆盖 | 国内服务 jdcloud.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-039 | 规则覆盖 | 国内服务 kingsoft.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-040 | 规则覆盖 | 国内服务 ks-cdn.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-041 | 规则覆盖 | 国内服务 kuaishou.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-042 | 规则覆盖 | 国内服务 kwimgs.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-043 | 规则覆盖 | 国内服务 meituan.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-044 | 规则覆盖 | 国内服务 mgtv.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-045 | 规则覆盖 | 国内服务 mi.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-046 | 规则覆盖 | 国内服务 miui.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-047 | 规则覆盖 | 国内服务 myqcloud.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-048 | 规则覆盖 | 国内服务 netease.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-049 | 规则覆盖 | 国内服务 oppo.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-050 | 规则覆盖 | 国内服务 pinduoduo.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-051 | 规则覆盖 | 国内服务 qiyi.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-052 | 规则覆盖 | 国内服务 qiyipic.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-053 | 规则覆盖 | 国内服务 qpic.cn 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-054 | 规则覆盖 | 国内服务 qq.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-055 | 规则覆盖 | 国内服务 qunar.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-056 | 规则覆盖 | 国内服务 sinaimg.cn 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-057 | 规则覆盖 | 国内服务 snssdk.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-058 | 规则覆盖 | 国内服务 taobao.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-059 | 规则覆盖 | 国内服务 tencent-cloud.net 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-060 | 规则覆盖 | 国内服务 tencent.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-061 | 规则覆盖 | 国内服务 tenpay.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-062 | 规则覆盖 | 国内服务 tmall.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-063 | 规则覆盖 | 国内服务 toutiao.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-064 | 规则覆盖 | 国内服务 toutiaocloud.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-065 | 规则覆盖 | 国内服务 tudou.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-066 | 规则覆盖 | 国内服务 vivo.com.cn 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-067 | 规则覆盖 | 国内服务 vmall.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-068 | 规则覆盖 | 国内服务 wechat.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-069 | 规则覆盖 | 国内服务 weibo.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-070 | 规则覆盖 | 国内服务 wps.cn 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-071 | 规则覆盖 | 国内服务 xhscdn.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-072 | 规则覆盖 | 国内服务 xiaohongshu.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-073 | 规则覆盖 | 国内服务 yangkeduo.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-074 | 规则覆盖 | 国内服务 youku.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-075 | 规则覆盖 | 国内服务 zhihu.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-076 | 规则覆盖 | 国内服务 zhimg.com 缺少明确直连规则 | 加入国内目录并匹配子域名 | gateway/catalog.py + routing-direct | 已修复 |
| HG-077 | 规则覆盖 | 国际服务 anthropic.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-078 | 规则覆盖 | 国际服务 archive.org 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-079 | 规则覆盖 | 国际服务 cdninstagram.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-080 | 规则覆盖 | 国际服务 claude.ai 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-081 | 规则覆盖 | 国际服务 cloudflare.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-082 | 规则覆盖 | 国际服务 cohere.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-083 | 规则覆盖 | 国际服务 discord.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-084 | 规则覆盖 | 国际服务 discord.gg 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-085 | 规则覆盖 | 国际服务 discordapp.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-086 | 规则覆盖 | 国际服务 docker.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-087 | 规则覆盖 | 国际服务 docker.io 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-088 | 规则覆盖 | 国际服务 dropbox.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-089 | 规则覆盖 | 国际服务 facebook.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-090 | 规则覆盖 | 国际服务 fast.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-091 | 规则覆盖 | 国际服务 fbcdn.net 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-092 | 规则覆盖 | 国际服务 ggpht.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-093 | 规则覆盖 | 国际服务 github.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-094 | 规则覆盖 | 国际服务 githubassets.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-095 | 规则覆盖 | 国际服务 githubcopilot.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-096 | 规则覆盖 | 国际服务 githubusercontent.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-097 | 规则覆盖 | 国际服务 gmail.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-098 | 规则覆盖 | 国际服务 google.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-099 | 规则覆盖 | 国际服务 googleapis.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-100 | 规则覆盖 | 国际服务 googlemail.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-101 | 规则覆盖 | 国际服务 googleusercontent.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-102 | 规则覆盖 | 国际服务 googlevideo.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-103 | 规则覆盖 | 国际服务 grok.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-104 | 规则覆盖 | 国际服务 gstatic.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-105 | 规则覆盖 | 国际服务 hf.co 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-106 | 规则覆盖 | 国际服务 huggingface.co 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-107 | 规则覆盖 | 国际服务 instagram.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-108 | 规则覆盖 | 国际服务 medium.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-109 | 规则覆盖 | 国际服务 midjourney.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-110 | 规则覆盖 | 国际服务 netflix.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-111 | 规则覆盖 | 国际服务 nflxvideo.net 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-112 | 规则覆盖 | 国际服务 notion.site 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-113 | 规则覆盖 | 国际服务 notion.so 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-114 | 规则覆盖 | 国际服务 npmjs.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-115 | 规则覆盖 | 国际服务 perplexity.ai 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-116 | 规则覆盖 | 国际服务 poe.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-117 | 规则覆盖 | 国际服务 redd.it 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-118 | 规则覆盖 | 国际服务 reddit.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-119 | 规则覆盖 | 国际服务 redditstatic.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-120 | 规则覆盖 | 国际服务 replicate.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-121 | 规则覆盖 | 国际服务 scdn.co 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-122 | 规则覆盖 | 国际服务 slack.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-123 | 规则覆盖 | 国际服务 speedtest.net 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-124 | 规则覆盖 | 国际服务 spotify.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-125 | 规则覆盖 | 国际服务 t.co 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-126 | 规则覆盖 | 国际服务 t.me 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-127 | 规则覆盖 | 国际服务 telegram.me 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-128 | 规则覆盖 | 国际服务 telegram.org 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-129 | 规则覆盖 | 国际服务 ttvnw.net 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-130 | 规则覆盖 | 国际服务 twimg.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-131 | 规则覆盖 | 国际服务 twitch.tv 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-132 | 规则覆盖 | 国际服务 twitter.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-133 | 规则覆盖 | 国际服务 vercel.app 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-134 | 规则覆盖 | 国际服务 whatsapp.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-135 | 规则覆盖 | 国际服务 wikimedia.org 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-136 | 规则覆盖 | 国际服务 wikipedia.org 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-137 | 规则覆盖 | 国际服务 workers.dev 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-138 | 规则覆盖 | 国际服务 x.ai 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-139 | 规则覆盖 | 国际服务 x.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-140 | 规则覆盖 | 国际服务 youtu.be 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-141 | 规则覆盖 | 国际服务 youtube.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-142 | 规则覆盖 | 国际服务 ytimg.com 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-143 | 规则覆盖 | 国际服务 zoom.us 缺少明确代理规则 | 加入国际目录并置于中国规则前 | gateway/catalog.py + routing-proxy | 已修复 |
| HG-144 | 前端 | 登录页只有单卡片，缺少产品价值与信任信息 | 重构为产品叙事区与专注登录区的双栏布局 | static/index.html .login-story | 已修复 |
| HG-145 | 前端 | 视觉层级偏平，无法快速区分主次任务 | 建立大标题、Kicker、Bento 卡片和渐进信息层级 | static/styles.css .hero-card/.bento-grid | 已修复 |
| HG-146 | 前端 | 没有深色外观 | 新增完整深色变量体系 | static/styles.css dark variables | 已修复 |
| HG-147 | 前端 | 不能跟随系统深浅色偏好 | 首次访问读取系统偏好 | static/app.js applySavedTheme | 已修复 |
| HG-148 | 前端 | 主题选择刷新后丢失 | 使用 localStorage 持久化主题 | static/app.js toggleTheme | 已修复 |
| HG-149 | 无障碍 | 动画没有照顾减少动态效果偏好 | 增加 reduced motion 媒体规则 | static/styles.css | 已修复 |
| HG-150 | 无障碍 | 高对比度模式没有增强边界 | 增加 more contrast 媒体规则 | static/styles.css | 已修复 |
| HG-151 | 移动端 | 底部导航未处理 iPad/iPhone 安全区 | 使用 safe-area-inset-bottom | static/styles.css | 已修复 |
| HG-152 | 移动端 | 部分按钮触摸目标不足 44px | 统一按钮最小高度 44px | static/styles.css .button | 已修复 |
| HG-153 | 无障碍 | 键盘用户不能快速跳到主内容 | 增加 skip link | static/index.html .skip-link | 已修复 |
| HG-154 | 无障碍 | 主内容区域不能程序化聚焦 | mainContent 增加 tabindex | static/index.html | 已修复 |
| HG-155 | 无障碍 | 导航未暴露当前页面 | 同步 aria-current | static/app.js navigate | 已修复 |
| HG-156 | 无障碍 | 隐藏页面仅依赖 CSS | 同步原生 hidden 属性 | static/app.js navigate | 已修复 |
| HG-157 | 导航 | 刷新页面无法保留当前栏目 | 加入 URL hash 深链接 | static/app.js hashchange | 已修复 |
| HG-158 | 导航 | 无法直接分享某个管理栏目 | 使用稳定栏目地址 | static/app.js navigate | 已修复 |
| HG-159 | 反馈 | Toast 无法手动关闭 | 增加关闭按钮和 Escape 快捷键 | static/index.html toastClose | 已修复 |
| HG-160 | 反馈 | 错误提示停留时间与成功提示相同 | 错误提示延长到 6 秒 | static/app.js toast | 已修复 |
| HG-161 | 无障碍 | 忙碌遮罩未声明状态语义 | 增加状态角色与 live region | static/index.html busy | 已修复 |
| HG-162 | 安全 | 重启服务没有二次确认 | 新增原生 dialog 确认流程 | static/app.js confirmAction | 已修复 |
| HG-163 | 安全 | 修改密码没有二次确认 | 新增影响范围说明与确认 | static/app.js changePassword | 已修复 |
| HG-164 | 可用性 | 切换页面或关闭页面会静默丢失编辑 | 增加 dirty 状态与离开防护 | static/app.js | 已修复 |
| HG-165 | 可靠性 | 网络请求没有超时 | 每个 API 请求使用 AbortController | static/app.js api | 已修复 |
| HG-166 | 性能 | GET 请求无意义地携带 JSON Content-Type | 仅在存在 body 时设置请求类型 | static/app.js api | 已修复 |
| HG-167 | 可靠性 | 登录按钮可重复提交 | 登录期间禁用按钮 | static/app.js loginSubmit | 已修复 |
| HG-168 | 可靠性 | 保存按钮可重复触发多次应用 | 忙碌期间统一禁用保存按钮 | static/app.js setBusy | 已修复 |
| HG-169 | 反馈 | 设备离线时没有提示 | 监听 offline 事件 | static/app.js | 已修复 |
| HG-170 | 反馈 | 网络恢复时没有提示 | 监听 online 事件 | static/app.js | 已修复 |
| HG-171 | 可用性 | 登录密码无法确认输入内容 | 增加可访问的显示隐藏按钮 | static/index.html loginPasswordToggle | 已修复 |
| HG-172 | 可用性 | 节点密码无法显示核对 | 节点密码增加显示隐藏控制 | static/index.html proxyPassword | 已修复 |
| HG-173 | 可用性 | 管理密码字段无法显示核对 | 当前密码和新密码增加可见性控制 | static/index.html | 已修复 |
| HG-174 | 安全 | 新密码缺少强度反馈 | 实时显示长度与字符多样性提示 | static/app.js updatePasswordStrength | 已修复 |
| HG-175 | 可用性 | 高级 JSON 只能保存后才知道格式错误 | 输入时实时解析并展示状态 | static/app.js validateAdvancedJson | 已修复 |
| HG-176 | 可用性 | 服务器地址错误只能由后端返回 | 前端拒绝协议、路径和空白 | static/app.js validateNode | 已修复 |
| HG-177 | 可用性 | 端口范围没有即时错误反馈 | 客户端验证范围并聚焦 | static/app.js validateNode | 已修复 |
| HG-178 | 可用性 | 协议必填凭据没有即时提示 | 按协议验证 UUID 和密码 | static/app.js validateNode | 已修复 |
| HG-179 | 规则 | 同一域名可同时出现在直连与代理 | 前后端均拒绝冲突 | static/app.js + gateway/config.py | 已修复 |
| HG-180 | 规则 | 重复域名会造成无效配置膨胀 | 保存前去重，后端集合归一化 | static/app.js unique | 已修复 |
| HG-181 | 规则 | 用户删除推荐规则后无法快速恢复 | 增加国内国际推荐目录恢复按钮 | static/index.html | 已修复 |
| HG-182 | 规则 | 规则页看不到覆盖的服务类型 | 增加八个服务分类标签 | gateway/catalog.py groups | 已修复 |
| HG-183 | 规则 | 规则页缺少推荐目录数量 | 显示国内与国际目录实时计数 | static/app.js renderCatalog | 已修复 |
| HG-184 | 总览 | 看不到策略覆盖规模 | 新增策略覆盖指标卡 | static/index.html ruleCoverage | 已修复 |
| HG-185 | 总览 | 核心健康状态不够醒目 | Hero 增加在线异常状态胶囊 | static/app.js renderStatus | 已修复 |
| HG-186 | 节点 | 协议切换后缺少当前协议提示 | 卡片标题同步协议名称 | static/app.js updateProtocolFields | 已修复 |
| HG-187 | 节点 | 高级设置缺少格式状态 | 显示空白正确错误三态 | static/index.html jsonStatus | 已修复 |
| HG-188 | 表单 | 错误后不会定位到问题字段 | 服务器端口和 JSON 错误自动聚焦 | static/app.js validateNode | 已修复 |
| HG-189 | 日志 | 日志区域不能由键盘聚焦 | 日志区域增加 tabindex | static/index.html logs | 已修复 |
| HG-190 | 性能 | 时钟首次渲染需要等待一秒 | 脚本加载后立即更新时间 | static/app.js | 已修复 |
| HG-191 | 性能 | 时钟每秒刷新造成无意义更新 | 更新频率调整为三十秒 | static/app.js | 已修复 |
| HG-192 | 响应式 | 只有通用平板断点，iPad 布局不够精细 | 新增 920px iPad 断点 | static/styles.css | 已修复 |
| HG-193 | 响应式 | 小屏手机缺少专门布局 | 新增 430px 紧凑断点 | static/styles.css | 已修复 |
| HG-194 | 响应式 | 平板侧栏占用过多内容空间 | 平板收缩为图标栏 | static/styles.css | 已修复 |
| HG-195 | 响应式 | 移动导航缺少浮层质感与安全距离 | 改为底部玻璃导航并适配安全区 | static/styles.css | 已修复 |
| HG-196 | 视觉 | 状态卡只有三项，策略信息缺失 | 升级为四项关键指标 | static/index.html metric-grid | 已修复 |
| HG-197 | 视觉 | 首页缺乏连接路径的直观表达 | 加入轨道式流量路径可视化 | static/index.html route-orbit | 已修复 |
| HG-198 | 视觉 | 内容卡片尺寸和权重趋同 | 采用十二栏 Bento 栅格 | static/styles.css bento-grid | 已修复 |
| HG-199 | 隐私 | 登录页没有明确本地存储承诺 | 新增本地隐私提示 | static/index.html privacy-note | 已修复 |
| HG-200 | 前端 | 品牌图标与新版视觉不一致 | 重绘渐变 Wi-Fi favicon | static/favicon.svg | 已修复 |
| HG-201 | 前端 | 旧色彩体系偏工具感 | 改用中性背景、系统蓝与克制渐变 | static/styles.css variables | 已修复 |
| HG-202 | 前端 | 卡片阴影与圆角缺乏统一规范 | 建立统一视觉 token | static/styles.css root | 已修复 |
| HG-203 | 易用性 | 没有键盘快速保存 | 增加 Cmd/Ctrl+S 保存 | static/app.js keydown | 已修复 |
| HG-204 | 并发 | SessionStore 在多线程 HTTP 服务中没有锁 | 所有会话操作加入 RLock | gateway/auth.py | 已修复 |
| HG-205 | 并发 | 登录失败计数在多线程下存在竞争 | 登录限速表加入 RLock | gateway/server.py | 已修复 |
| HG-206 | 资源 | 大量来源 IP 可膨胀限速表 | 超过 1024 项时淘汰最旧项 | gateway/server.py | 已修复 |
| HG-207 | 资源 | 会话数量没有上限 | 限制最多 64 个会话 | gateway/auth.py | 已修复 |
| HG-208 | 安全 | 密码长度没有上限，PBKDF2 可被超长输入拖慢 | 密码限制为 8 到 256 字符 | gateway/auth.py | 已修复 |
| HG-209 | 安全 | 验证函数会处理任意超长密码 | 超过 256 字符立即拒绝 | gateway/auth.py | 已修复 |
| HG-210 | 安全 | 改密后旧会话仍然有效 | 更新密码后清空全部会话 | gateway/server.py | 已修复 |
| HG-211 | 可靠性 | 慢客户端可长时间占用连接 | socket 读取超时设为 15 秒 | gateway/server.py setup | 已修复 |
| HG-212 | 可靠性 | HTTP 工作线程可能阻止进程退出 | 启用 daemon_threads | gateway/server.py run | 已修复 |
| HG-213 | 可靠性 | 客户端断开会产生 BrokenPipe 堆栈 | 响应捕获断管异常 | gateway/server.py | 已修复 |
| HG-214 | 安全 | 缺少跨源窗口隔离策略 | 加入 same-origin opener 策略 | gateway/server.py headers | 已修复 |
| HG-215 | 安全 | 缺少跨源资源隔离策略 | 加入 same-origin resource 策略 | gateway/server.py headers | 已修复 |
| HG-216 | 安全 | Server 响应头泄露具体版本 | 移除应用与 Python 版本信息 | gateway/server.py Handler | 已修复 |
| HG-217 | 可靠性 | apply 接口对非对象配置报错不明确 | 显式检查 config 必须为对象 | gateway/server.py apply | 已修复 |
| HG-218 | 架构 | 前端只能重复硬编码推荐规则 | 新增认证后的 catalog API | gateway/server.py | 已修复 |
| HG-219 | 校验 | 代理服务器地址可误填完整 URL | 前后端均拒绝协议和路径 | gateway/config.py | 已修复 |
| HG-220 | 资源 | 节点用户名密码 UUID 没有长度边界 | 敏感字段限制为 1024 字符 | gateway/config.py | 已修复 |
| HG-221 | 规则 | 后端接受直连代理域名交集 | 验证时拒绝重叠域名 | gateway/config.py | 已修复 |
| HG-222 | 缓存 | 静态资源长缓存会让升级后界面滞后 | 管理资产统一 no-cache | gateway/server.py static | 已修复 |

## 统计

- 规则覆盖问题：143
- 前端产品问题：60
- 后端安全问题：19
