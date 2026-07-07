package configure

type (
	AutoUpdateMode          string
	ProxyMode               string
	RulePortMode            string
	PacRuleType             string
	PacMatchType            string
	RoutingDefaultProxyMode string
	TouchType               string
	DefaultYesNo            string
	TransparentMode         string
	TransparentType         string
	InboundSniffing         string
)

const (
	TransparentClose      = TransparentMode("close")
	TransparentProxy      = TransparentMode("proxy") // proxy all traffic
	TransparentWhitelist  = TransparentMode("whitelist")
	TransparentGfwlist    = TransparentMode("gfwlist")
	TransparentFollowRule = TransparentMode("pac")

	TransparentTproxy      = TransparentType("tproxy")
	TransparentRedirect    = TransparentType("redirect")
	TransparentSystemProxy = TransparentType("system_proxy")
	TransparentTun         = TransparentType("tun")

	Default = DefaultYesNo("default")
	Yes     = DefaultYesNo("yes")
	No      = DefaultYesNo("no")

	NotAutoUpdate         = AutoUpdateMode("none")
	AutoUpdate            = AutoUpdateMode("auto_update")
	AutoUpdateAtIntervals = AutoUpdateMode("auto_update_at_intervals")

	ProxyModeDirect = ProxyMode("direct")
	ProxyModePac    = ProxyMode("pac")
	ProxyModeProxy  = ProxyMode("proxy")

	WhitelistMode = RulePortMode("whitelist")
	GfwlistMode   = RulePortMode("gfwlist")
	CustomMode    = RulePortMode("custom")
	RoutingAMode  = RulePortMode("routingA")

	DirectRule = PacRuleType("direct")
	ProxyRule  = PacRuleType("proxy")
	BlockRule  = PacRuleType("block")

	DomainMatchRule = PacMatchType("domain")
	IpMatchRule     = PacMatchType("ip")

	DefaultDirectMode = RoutingDefaultProxyMode("direct")
	DefaultProxyMode  = RoutingDefaultProxyMode("proxy")
	DefaultBlockMode  = RoutingDefaultProxyMode("block")

	SubscriptionType       = TouchType("subscription")
	ServerType             = TouchType("server")
	SubscriptionServerType = TouchType("subscriptionServer")

	InboundSniffingDisable     = InboundSniffing("disable")
	InboundSniffingHttpTLS     = InboundSniffing("http,tls")
	InboundSniffingHttpTlsQuic = InboundSniffing("http,tls,quic")
)

const (
	DefaultProbeURL      = "https://www.gstatic.com/generate_204"
	DefaultProbeInterval = "60s"
	DefaultOutboundType  = "leastping"
	DefaultOutboundName  = "proxy"

	RoutingATemplate = `default: proxy
domain(domain:openai.com, domain:chatgpt.com, domain:oaistatic.com, domain:oaiusercontent.com)->proxy
domain(domain:anthropic.com, domain:claude.ai, domain:perplexity.ai, domain:x.ai, domain:grok.com, domain:poe.com, domain:huggingface.co)->proxy
domain(domain:google.com, domain:googleapis.com, domain:gstatic.com, domain:googlevideo.com, domain:youtube.com, domain:youtu.be, domain:ytimg.com)->proxy
domain(domain:github.com, domain:githubusercontent.com, domain:githubassets.com, domain:docker.io, domain:npmjs.com, domain:cloudflare.com)->proxy
domain(domain:twitter.com, domain:x.com, domain:reddit.com, domain:telegram.org, domain:discord.com, domain:facebook.com, domain:instagram.com)->proxy
domain(domain:netflix.com, domain:spotify.com, domain:twitch.tv, domain:notion.so, domain:slack.com, domain:zoom.us)->proxy
domain(domain:baidu.com, domain:baidupcs.com, domain:baidubce.com, domain:bcebos.com, domain:bdstatic.com)->direct
domain(domain:bilibili.com, domain:biliapi.com, domain:bilivideo.com, domain:hdslb.com, domain:douyin.com, domain:douyincdn.com, domain:douyinpic.com)->direct
domain(domain:iqiyi.com, domain:youku.com, domain:mgtv.com, domain:kuaishou.com, domain:huya.com, domain:douyu.com)->direct
domain(domain:taobao.com, domain:tmall.com, domain:jd.com, domain:pinduoduo.com, domain:meituan.com, domain:ctrip.com, domain:12306.cn)->direct
domain(domain:qq.com, domain:wechat.com, domain:weibo.com, domain:xiaohongshu.com, domain:zhihu.com, domain:netease.com)->direct
domain(domain:aliyun.com, domain:tencent.com, domain:huawei.com, domain:wps.cn, domain:dingtalk.com, domain:feishu.cn, domain:gitee.com)->direct
domain(geosite:category-scholar-!cn, geosite:category-scholar-cn)->direct
domain(geosite:geolocation-!cn, geosite:google)->proxy
domain(geosite:cn)->direct
ip(geoip:hk,geoip:mo)->proxy
ip(geoip:private, geoip:cn)->direct`
)
