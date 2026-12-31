# 出站数据流登记表

- Issue：[#1743](https://github.com/JTCAO515/G2C/issues/1743)（W4-1，总票 [#1714](https://github.com/JTCAO515/G2C/issues/1714)）
- 依据代码：`origin/main` `27388ea7`（逐行核对）；已复查到 `81a47879`，之间的提交没有新增出站主机（新增的 `*.gov.cn` 链接只是入境规则数据里的来源引用，不是网络调用）。行号指 `27388ea7`。
- 方法：只读代码；没有运行任何调用外部服务的脚本。首版只核对了 `backend/`、`deploy/`、`ios/`；官网 `web/` 的出站在 2026-11-26 补入（总表第 20–22 行、附录第 22–24 节）。「未核实」表示只看代码无法确认，原因写在条目里。
- 用途：隐私政策（[#1746](https://github.com/JTCAO515/G2C/issues/1746)）、PIPIA（`docs/privacy/pipia-service-request.md`，[#1745](https://github.com/JTCAO515/G2C/issues/1745)）、App Store 隐私标签和同意界面（[#1747](https://github.com/JTCAO515/G2C/issues/1747)）的事实来源。
- 状态：本表记录**现状**，不是放行结论。现状里有超出 [#225 正式法律相关意见](https://github.com/JTCAO515/G2C/issues/225#issuecomment-6735366219)首轮边界的地方，见第 2 节，对外部测试者开放前须先处理。

## 0. 维护规则

1. 新接入供应商、新增发出字段、或改变精度和留存的 PR，**在同一个 PR 里更新本表**（总表一行 + 附录一节），并在 PR 描述写明「已更新出站数据流登记表」。
2. 本表与 `backend/storage-registry.json` 互相对照：凡是服务端会保存供应商请求或返回的地方（缓存、账本、证据目录、日志），都应在 storage-registry 登记；目前的缺口见第 3 节乙表第 10 行。
3. 新的数据流（例如真人服务请求、健康信息）先登记本表和 PIPIA，再对外部用户开放（ADR-0010 第 4 节）。

## 1. 总表

个人信息类别缩写：**原文**=用户输入原文（对话/搜索词/地标文字）；**媒体**=照片/语音；**GPS**=设备精确坐标；**POI**=供应商或内置地点坐标；**城市**=城市级；**日期**=出行/入住日期；**无**=不含个人信息。所有服务端调用均不带用户/设备/邮箱/手机号标识（App 直接打开的外链会暴露用户自己的 IP/浏览器信息，下表不重复写）。

| # | 供应商 | 方式 | 主机 | 触发 | 发出的个人信息类别 | 代码依据 |
|---|---|---|---|---|---|---|
| 1 | 阿里云百炼 DashScope | 服务端 API | `dashscope.aliyuncs.com`（北京 `cn-beijing`，默认）或 `dashscope-intl.aliyuncs.com`（新加坡 `ap-southeast-1`，按 `CJ_DASHSCOPE_REGION` 可配） | **2026-12-31 起生产全链路默认 100% 统一切换至阿里云百炼 Qwen**（`CJ_MODEL_PROVIDER` 默认 `dashscope`）：Lio 对话/流式回答（STREAM@2，可选 `CJ_DASHSCOPE_ANSWER_MODEL` 5 档白名单）/规划/记忆抽取（主力可选 `CJ_DASHSCOPE_MODEL` 5 档白名单，默认 `qwen3.8-flash`） | 原文（对话）、行程内容、POI、日期 | `backend/agent/cj_agent/provider.py`（`DASHSCOPE_REGIONS`、`DASHSCOPE_ALLOWED_MODELS`、`MeteredDashScopeProvider`）；`backend/cj_api/real_services.py`（`from_environment`） |
| 1e | DeepSeek（深度求索）——**2026-12-31 起已停用生产实时路由，仅保留代码级关闭冷备兼容** | 服务端 API（生产关闭） | `api.deepseek.com`（中国大陆，生产零实时流量） | **已于 2026-12-31 全量切至第 1 行阿里云百炼 Qwen（支持北京/新加坡区域配置），生产实时链路不再向 `api.deepseek.com` 发送用户对话请求**；代码仅保留显式关闭的冷备兼容路径（需手工配置 `CJ_MODEL_PROVIDER=deepseek` 与独立密钥，默认关闭且生产禁用，以兼容历史日志解析与回放测试） | 生产实时链路零出站（冷备仅历史兼容：原 STREAM@2 对话/行程/POI/日期/已记住记忆，且 `CJ_LIO_MEMORY_GUARD=on` 滤掉健康与宗教条目） | `backend/agent/cj_agent/provider.py`（`M4_SUPPLIERS['deepseek']`、`MeteredDashScopeProvider.invoke`）；`backend/cj_api/real_services.py`（`from_environment`）；`backend/agent/cj_agent/worker.py`（`_memory_messages`） |
| 1f | 阿里云百炼 DashScope（通义千问 / Qwen）——**2026-12-31 起已由 DeepSeek 全量切换至百炼 Qwen** | 服务端 API | `dashscope.aliyuncs.com`（北京 `cn-beijing`，默认）或 `dashscope-intl.aliyuncs.com`（新加坡 `ap-southeast-1`，按 `CJ_DASHSCOPE_REGION` 可配）；路径 `/compatible-mode/v1/chat/completions` | **已于 2026-12-31 全量切至阿里云百炼 Qwen（`qwen3.8-flash`，复用 `CJ_MODEL_API_KEY`，不再向 `api.deepseek.com` 发送提醒请求）**；**仅当** HK `api.env` 与 `worker.env` 都写 `CJ_LIO_TRIP_REMINDER_TEXT=1` 和 `CJ_LIO_TRIP_REMINDER_MODEL=1`（默认关闭，A-7 #2851）：旅客读行程提醒后，worker 在后台为放票、闭馆日、末班车、天气预警四类卡写一句收尾建议。api 不直接请求；本机通知不经模型 | 提醒类别、白名单里的事实字段（如参观日、放票时间、末班时刻、官方预警原文）、来源标题（官方来源没有名称时，标题就是它的公开网站域名，如 `www.dpm.org.cn`）、按钮名、语言。天气预警标题、事件名称或发布方检测到链接时不请求模型。行程项名只用于本地展示和校验，不进入模型、缓存键或账本编号。只有再次确认授权和行程未变后才提交生成请求。发给模型的 `item_name` 固定为 `null`。**不发** 对话、记忆、国籍、航班或车次号、完整网址、账号、行程号 | `backend/feasibility/cj_feasibility/reminder_text_writer.py`（`request`、`FACT_KEYS`）；`backend/cj_api/lio_reminder_text.py`（`model_request`、`DashScopeAdvice`）；`backend/usage/cj_usage/reminder_budget.py`；`deploy/hk/reminder_advice_relay.py` |
| 1g | 阿里云百炼 DashScope（生产统一；冷备 1e 关闭） | 香港服务端 API | 见 1 | 当前账号在本机单独选择分享静音类别且允许 AI 处理，相关功能开启 | 关闭的提醒类别，含默认关闭项，不含具体提醒正文 | `LioReminderBoard.swift`、`lio_muted_reminders.py`、`real_services.py`、`lio_harness_host.py` |
| 1a | 同上 | 服务端 API | 同上 + `dashscope-result-bj.oss-cn-beijing.aliyuncs.com`（TTS 结果下载） | 翻译插件（文字/语音/图片/TTS） | 原文、媒体（语音、照片，已去 EXIF） | `backend/cj_api/translation.py:30, 47-49, 304-421` |
| 1b | 同上 | 服务端 API | 同上 | 点餐（OCR + 解释） | 媒体（菜单照片）、OCR 文字 | `backend/cj_api/lio_menu.py:298-330` |
| 1c | 同上 | 服务端 API | 同上 | 路书 | 无（公开地点名/营业时间/地铁站） | `backend/cj_api/lio_roadbook.py:255-258, 343-380` |
| 1d | 同上 | 服务端 API | 同上 | 打车/酒店/地铁周边英文名（附近不走英译） | 无（供应商返回的 POI 名称地址） | `backend/cj_api/taxi_tools.py:301-345` |
| 2 | 高德 Web 服务 | 服务端 API | `restapi.amap.com` | Lio 管线、行政区、天气、路书、**附近**、酒店、地铁周边、城际火车 | **GPS**（附近：坐标转换/周边/逆地理）、原文（Lio 检索词、酒店地标）、POI、城市、日期（火车） | `backend/cj_api/nearby_tools.py:206-270`；`backend/place/cj_place/gaode*.py`；`lio_hotel_search.py:287-330`；`lio_transport_rail.py:34-50` |
| 3 | 滴滴 | 服务端 MCP | `mcp.didichuxing.com` | 打车搜索/预估/叫车链接 | **GPS**（起点、搜索偏置）、原文（搜索词）、POI | `backend/cj_api/didi_mcp.py:45-55`；`taxi_tools.py:252-415` |
| 3a | 滴滴 | 链接跳转（App 打开） | `v.didi.cn` → 滴滴 App；`apps.apple.com` | 叫车 | **GPS**（链接参数中的起点坐标）、POI | `taxi_tools.py:30-34, 230-249`；`LioTaxiEntry.swift:20-27` |
| 4 | 和风天气 QWeather | 服务端 API（需配置；App 未调用） | `<项目>.qweatherapi.com` | `/v1/tools/weather`；行程提醒 `/v1/trip-reminders` 的 `weather_alert`（A-4 #2848，只查预警） | 城市或两位小数坐标（约 1 km）；行程提醒只发行程地点的一位小数坐标（约 11 km），不带账户和行程 | `backend/cj_api/qweather_tools.py:31-45, 146-156`；`backend/trip/cj_trip/reminder_weather.py` |
| 5 | 飞常准 VariFlight | 服务端 MCP | `c-gw.variflight.com` | 城际交通航班、`/v1/tools/flights` | 航班号/机场码、日期 | `backend/cj_api/variflight_tools.py:21, 31-57, 235-260` |
| 6 | 欧洲央行 ECB | 服务端 HTTPS GET | `www.ecb.europa.eu` | 汇率 | 无 | `backend/cj_api/currency_tools.py:20-45` |
| 7 | 国家移民管理局 | 服务端 HTTPS GET | `en.nia.gov.cn` | Lio 公告事实 | 无 | `backend/fact/cj_fact/live_source.py:26-28` |
| 8 | Supabase（新加坡，冻结） | 服务端 PostgreSQL | `aws-0-ap-southeast-1.pooler.supabase.com` | 取决于 `CJ_BETA_DB_TARGET`；运维冻结/演练脚本 | Supabase 目标下为**整库业务数据**；hk-local 下仅运维脚本 | `backend/cj_api/supabase_test_database.py:29`；`deploy/hk/configuration.py:135-139` |
| 9 | 阿里云 OSS 香港 | 服务端 SDK | `oss-cn-hongkong-internal.aliyuncs.com`，桶 `g2c-beta-backup` | 每日备份/恢复 | **整库导出**（全部用户数据），SSE-AES256，未见客户端加密 | `deploy/hk/oss_backup.py:12-75` |
| 10 | GitHub | 服务端只读 API；Actions runner 探测 | `api.github.com`；runner → `api-beta.go2china.space/health/*` | 发布门禁；可用性监测 | 无 | `deploy/hk/application_release.py:213`；`deploy/hk/readiness_monitor.py` |
| 11 | Let's Encrypt | Caddy ACME | `acme-v02.api.letsencrypt.org` | 证书 | 无（域名） | `deploy/hk/Caddyfile:10-11` |
| 12 | Docker / Debian 软件源 | 构建期下载 | `download.docker.com`、`deb.debian.org` | 主机准备/镜像构建 | 无 | `deploy/hk/host-prepare.sh:34, 44`；`deploy/Dockerfile:2` |
| 13 | 高德 iOS 地图 SDK | App SDK（仅 DEBUG + `G2C_AMAP_LOCAL`） | SDK 自定（未核实） | 行程地图「同意并加载高德地图」 | 可视区域、设备/网络信息（闭源，未核实）；不取定位 | `ios/Modules/CJShell/Sources/CJShell/AMapRecordedPlaceMap.swift:1-45` |
| 14 | Apple MapKit / Apple 地图 | 系统框架 + 链接跳转 | `maps.apple.com` 及系统地图服务 | 行程/路线/附近地图、导航、Ride 驾车预览 | Ride 每次确认后发送上车点和目的地坐标（含手填，起点可能为精确位置）。可视区域；POI 坐标（导航终点）；附近地图显示用户位置（系统本地，未核实是否上报） | `LioRideMap.swift:53-86`、`LioTaxiView.swift`、`LioNearbyView.swift:157-165, 401-415`；`LioLocalSupportView.swift:340-358` |
| 15 | 高德地图 App | 深链 | `iosamap://path`、`iosamap://poi` | 附近/地铁导航 | POI 坐标或站名（不含当前位置） | `LioNearbyView.swift:404-407`；`LioMetroMap.swift:314-316` |
| 16 | Trip.com | 链接跳转（酒店经香港 302） | `www.trip.com` | 酒店、火车、机票、景点 | 城市、酒店名、**入住/离店日期、人数**、出行日期；无联盟 ID | `backend/cj_api/lio_hotel_search.py:144-195`；`deploy/hk/hotel_relay.py:109-126`；`lio_transport.py:376-389`；`LioAttractionBookingPartner.swift:41` |
| 17 | Klook | 链接跳转 | `www.klook.com` | 景点预约 | 无（内置景点英文名） | `LioAttractionBookingPartner.swift:42` |
| 18 | 12306 | 链接跳转 | `www.12306.cn` | 交通 | 无（首页链接） | `lio_transport.py:379`；`ios/.../LioTransport.swift:449` |
| 19 | 官方/政府/帮助类静态外链 | 链接跳转 | 故宫、上博、`english.beijing.gov.cn`、`s.nia.gov.cn`、财付通等 | 各信息页 | 无 | 第 19 节 |
| 20 | Vercel Inc. | 官网托管；Vercel 函数（`/api/early-access`、`/api/service-request`） | `go2china.space`（Vercel 平台） | 官网访问；官网表单提交 | 访客 IP、路径等访问信息（平台记录）；表单全部字段（我们的函数代码转发、不保存原文） | `web/vercel.json`；`web/api/early-access.js`；`web/api/service-request.js`（#1862） |
| 21 | Jotform Inc. | 服务端 API（由 Vercel 函数调用） | `api.jotform.com`（美国；Vercel 未设 `JOTFORM_API_BASE`，JT 2026-11-26 核对） | 官网「抢先体验」申请 | **称呼、邮箱**、得知渠道、所在国家、计划出行时间、目的地（含自填）、需求、备注 | `web/api/early-access.js:7-9, 19, 53-65, 135-160` |
| 22 | Spacemail（Spaceship 旗下邮箱服务） | 根域 `go2china.space` 人工支持邮箱 `hello@go2china.space` / `admin@go2china.space`（2026-12-28 实时 DNS：`MX 0 mx1/mx2.spacemail.com.`、`SPF v=spf1 include:spf.spacemail.com ~all`、`DKIM spacemail._domainkey.go2china.space v=DKIM1;k=rsa`、`DMARC _dmarc.go2china.space v=DMARC1; p=none;`） | `spacemail.com` | 用户来信；人工回复抢先体验、客服咨询与（开放后）官网服务请求 | **邮箱地址**与邮件内容；官网服务请求开放后可能含时间、地点、电话 | 2026-12-28 DNS 实时复核（与发信子域 `mail.go2china.space` 严格隔离） |
| — | Airalo | 无 | — | eSIM 预览（无链接） | 无 | `LioESIMPreviewView.swift:64-70` |
| — | 阿里云邮件推送（DirectMail，新加坡） | 服务端 API（香港 worker，发信子域 `mail.go2china.space`） | `dm.ap-southeast-1.aliyuncs.com`（新加坡，ap-southeast-1）；2026-12-28 实时 DNS 核验（与根域 Spacemail 严格分离）：SPF `v=spf1 include:spfdm-ap-southeast-1.aliyun.com -all`（已 PASS）、DKIM `aliyun-ap-southeast-1._domainkey.mail.go2china.space` `v=DKIM1; k=rsa`（公网已 PASS，待阿里云控制台核绿灯）、DMARC `v=DMARC1;p=none;rua=mailto:dmarc_report@service.aliyun.com`（当前 `p=none`，建议稳定后升级 `p=quarantine`）、MX `10 mxdm-ap-southeast-1.aliyun.com.`（已 PASS）；发信地址 `noreply@mail.go2china.space`（由 worker.env `CJ_DIRECTMAIL_ACCOUNT_NAME` 配置，`FromAlias = Go2China`），回复支持地址 `ReplyAddress = admin@go2china.space`、`ReplyAddressAlias = Go To China`、`ReplyToAddress = false`（PR `#3689` Plan A）；账号为阿里云中国站，服务方「阿里云计算有限公司」（照中国站公开条款，签署件待 JT 复核，#2664） | 59 正式登录的邮箱验证码、注册/重设密码与关联验证码（[#1883](https://github.com/JTCAO515/G2C/issues/1883)、[#3649](https://github.com/JTCAO515/G2C/issues/3649)） | **邮箱地址**、6 位验证码和邮件语言（7 语：`en`/`zh`/`fr`/`ja`/`ru`/`es`/`ko`，模板 `backend/auth/cj_auth/verification_email_templates.py`）；固定精简内联 CSS `HtmlBody` + 配套 `TextBody`（无外链、无外部图片、无 JS、`ClickTrace='0'`、无 `TagName`、无 `List-Unsubscribe`，页脚含 `Guangzhou Chuangjing Technology Co., Ltd. · go2china.space`）；失败仅输出脱敏结构化日志 `DIRECTMAIL_SEND_FAILED`（不含邮箱/验证码/AK/SK/Message）；阿里云保留发送记录：控制台「发送详情」单次最多查 30 天、「发送数据」汇总可查 90 天，明细保留期限与能否提前删除未写明（JT 专线 2026-12-09 只读） | **内测期开放（ADR-0017，准入 `open`，到 2026-12-31；香港切换由 C9 按执行单做，切换前仍按原名单准入）**（#1883，59，PR `#3689`）：代码 `backend/auth/cj_auth/directmail.py`、`backend/auth/cj_auth/verification_email_templates.py`、`deploy/hk/formal_signin.py`（`load_worker`）；只有 worker.env 写 `CJ_FORMAL_SIGNIN_MAILER=directmail` 且开了邮箱登录才发信，默认关；按跨境传输处理（邮件推送没有香港地域）；地域由 JT 本人 2026-11-26 确认（此前转述的「杭州」作废）。隐私政策 1.8 第 3、5、6 节已同步 7 语模板、精简 HTML+纯文本与 `admin@go2china.space`；香港 worker.env 已录 DirectMail 凭据（12-09 正式登录 1d/1e）；JT 2026-12-10 定不等补充法律意见（ADR-0017 第 3 节①，#2664） |
| — | Apple（通过 Apple 登录：公钥、令牌撤销） | 服务端 API（香港 worker） | `appleid.apple.com`：`/auth/keys`（公钥）；`/auth/token`、`/auth/revoke`（注销时撤销） | 公钥：Apple 登录验证 ID 令牌时按需拉取，并在签名锁外定时预热；撤销：注销账号时（CLEANUP-API@1.1，#2408） | 公钥：无；撤销：App 交来的一次性授权码、本 App 的 client secret（ES256，5 分钟），换到的令牌立即撤销 | **内测期开放（ADR-0017，准入 `open`，到 2026-12-31；香港切换由 C9 按执行单做，切换前仍按原名单准入）**（改 `open` 的日期：切换后补）；登录部分按上述开放；**撤销部分未上线**，代码默认值仍关，另需 worker.env 四个 `CJ_FORMAL_SIGNIN_*` 撤销变量齐全（默认没有）：`backend/auth/cj_auth/provider_keys.py`、`backend/auth/cj_auth/apple_revocation.py`、`deploy/hk/formal_signin.py`（`load_revocation`、`provider_warmup`）；撤销失败的令牌 AES-GCM 加密后暂存 `cj_signin_revocation`，最多 7 天（迁移 0063）。隐私政策 1.6 第 3 节「登录方式」已写（#2587） |
| — | Google（Google 登录公钥） | 服务端 API（香港 worker） | `www.googleapis.com/oauth2/v3/certs` | Google 登录验证 ID 令牌时按需拉取，并在签名锁外定时预热 | 无（只下载公开密钥） | **内测期开放（ADR-0017，准入 `open`，到 2026-12-31；香港切换由 C9 按执行单做，切换前仍按原名单准入）**（改 `open` 的日期：切换后补）；代码默认值仍关：`backend/auth/cj_auth/provider_keys.py`。隐私政策 1.6 第 3 节「登录方式」已写（#2587） |
| — | OpenAI / Google Gemini / 腾讯混元 Hunyuan（5 家活跃推理白名单中的评测三方，与 DeepSeek、阿里云百炼共同组成 `five-provider-no-anthropic-v1`） | 内部离线评测平台 LioLab（非生产实时用户路由） | `api.openai.com/v1`（美国）、`generativelanguage.googleapis.com/v1beta`（美国）、`tokenhub.tencentmaas.com/v1`（中国大陆） | 内部离线合成题盲评、裁判与报告复核（**不接入香港生产 API/worker 实时用户请求**） | 仅合成题或经脱敏评估数据，无生产用户实时对话或账号标识 | `lab/lib/providers.ts`（`ACTIVE_PROVIDERS = ['openai', 'google', 'dashscope', 'deepseek', 'hunyuan']`，JT 2026-12-23 锁定）、`lab/lib/model-policy.ts`（`EVALUATOR_POLICY = 'five-provider-no-anthropic-v1'`） |
| — | Anthropic, PBC（**已从 LioLab 5 家活跃白名单移除运行时依赖，无生产实时 LLM 出站流量**；历史错误分析入口 `G2C_CHAT_REVIEW_CONSENT_ENABLED` 当前仍在 `tooling/release/app_flags.json` `release.on` 中、但后台导出尚未开启，提审前须 P0 决策，#2649 / 附录第 25 节） | 无生产实时 API；仅历史拟定的去标识人工导出流程（未开启） | `api.anthropic.com`（美国，已从 LioLab 停用） | 零生产实时出站流量；仅在正式开启单独同意导出时方可能触发 | 无生产实时出站（若未来按单独同意开启，仅去标识对话，无账号/邮箱/手机号） | `lab/lib/providers.ts`（`Anthropic（Claude，已停用）`）、`lab/lib/models.ts`（`Anthropic runtime dependency has been removed`）、`tooling/release/app_flags.json`、`backend/trace/cj_trace/redact.py` |

## 2. 定位字段去向

### 2.1 现状（`27388ea7`）

- App 读设备定位的代码只有一处：`ios/Modules/CJShell/Sources/CJLioUser/LioTaxiPickupLocation.swift`（`requestWhenInUseAuthorization` + 一次性 `requestLocation`，WGS-84 原始精度，`:15-46`）。**打车**和**附近**两个功能复用它。
- **打车**：「当前位置」起点 → 香港 `/v1/tools/taxi/*` → 服务端转 GCJ-02、保留 6 位小数（约 0.1 米） → **滴滴 MCP**，只用于该次请求；滴滴返回的 `v.didi.cn` 叫车链接也带这组坐标，App 交给滴滴 App 打开。搜索偏置 `near` 降到 3 位小数（约 100 米）。服务端不落盘、不写日志、不进缓存键（`backend/cj_api/taxi_tools.py`，#1875 合并 c5da5dab 起）。
- **附近**：设备坐标 → 香港 `/v1/tools/nearby/*` → 降到 3 位小数（约 100 米）→ **高德 Web**（坐标转换、周边搜索、逆地理，三类请求都用降精度坐标，转换结果也再降一次）；服务端进程内缓存 60 秒 / 32 条，缓存键用降精度后的坐标（`backend/cj_api/nearby_tools.py` 的 `_coarse`，#1875 合并 c5da5dab 起）。
- **「我在哪」**（本地协助与紧急求助入口，#1260）：复用上面同一次定位读取和 App 内同意，走 `/v1/tools/nearby/reverse`，与「附近」相同，降到约 100 米后发高德逆地理，结果不缓存。受 `G2C_LOCAL_ADDRESS_ENABLED` 控制，默认关；开关打开的构建里，App 内同意弹层和「我的 → 位置」会写明「我在哪」（#2353）。
- **没有**发现设备坐标进入百炼或任何模型、长期记忆、Trip.com、Klook、12306、飞常准、和风、ECB。
- 用户自己在对话、翻译、搜索框里输入的地址和地名，会作为原文发给百炼（对话、翻译）、滴滴（打车搜索词）、高德（酒店地标、Lio 检索词）。
- 两条 GPS 流都只对内部名单 G2C@01–99 开放（M4 授权条目 10、12）。
- App 侧声明状态（2026-12-28 复核，已修复）：`ios/App/Info.plist` `NSLocationWhenInUseUsageDescription` 已由 #1832 更新为同时说明打车与附近（高德、滴滴）；`ios/App/PrivacyInfo.xcprivacy` 已由 #3649 C1 补齐全部 15 项数据类型（含 `PreciseLocation`、`CoarseLocation`、`SensitiveInfo` 等，且 `NSPrivacyTracking = false`）。

### 2.2 与 #225 的关系和已定的边界

#225 正式意见写明首轮「将 GPS 或由 GPS 推出的可关联位置发给香港后端、北京百炼或高德，当前均未放行」。上面两条 GPS 流超出这一边界；对内部名单属于 M4 授权范围。对外部开放前**至少**须完成 [#1832](https://github.com/JTCAO515/G2C/issues/1832)、[#1833](https://github.com/JTCAO515/G2C/issues/1833)、[#1748](https://github.com/JTCAO515/G2C/issues/1748)；这三张票是必要条件，不是放行结论。

统筹 2026-11-26 按 JT 预授权决定的边界。前三行由 #1833 落地，已是现状（#1875 随源提交 47c89be1 在香港上线，切换 2026-11-26 09:43Z；[S 线读回证据](https://github.com/JTCAO515/G2C/issues/1833#issuecomment-7188449226)）；「同意与撤回」一行由 #1748 落地，其开关默认关，打开前仍与实际不一致：

| 流向 | 目标边界 |
|---|---|
| 打车起点 → 滴滴 | 保留精确坐标，只用于该次请求；不写日志、不落盘、不进缓存键 |
| 附近 → 高德 | 发给高德前降到 3 位小数（约 100 米）；缓存键也用降精度后的坐标 |
| 两者 | 不进百炼，不进长期记忆，不和账号一起保存 |
| 同意与撤回（#1748） | 定位单独成页、需要时才弹出，不并进首次启动的总同意（总同意 #1747 只写「定位另行询问」）；撤回入口「我的 → 位置」或系统设置；同意记录按账号存在本机，其他账号读不到，退出登录时保留、注销账号时删除（统筹 2026-11-26 决定，取代此前「退出登录或注销时清除」的说法） |

目标边界落地后，与 #225 首轮边界**仍有差异**：

- 打车仍把设备精确坐标发到香港后端，再转给滴滴；#225 写的是香港后端首轮不收自动获取的 GPS 及其可关联衍生字段。
- 附近仍把由 GPS 推出的约 100 米坐标发给高德，并在香港进程内短暂缓存；#225 写的是高德即使取得书面许可也只接手选 POI、公开路线端点或城市，不带 GPS。
- #225 还要求：联网定位另开契约红线票，取得接收方书面条件，做出境评估和拒绝、撤回等负例验收；MapKit 的用户位置标记是否向 Apple 传送可推知位置的区域先核清；高德 Web 的外部使用另有书面许可门槛。

这些差异对外部测试者是否可以接受、要补哪些条件，见第 3.1 节第 6 项，交 JT 判断。

配套：#1832（A 线）把定位用途说明改为覆盖打车和附近，并在 `PrivacyInfo.xcprivacy` 申报精确位置；同意界面（#1747）把定位单列一项，写明会发给滴滴（打车）和高德（附近）。


## 3. 文档与代码的差异

对照对象：`docs/authorizations/M4.md`（条目 1–19）、`docs/architecture.md`、`backend/storage-registry.json`。表中「第 N 节」指本文附录的编号。

### 甲、文档提到但代码没调用（或只部分实现）

| # | 文档出处 | 文档说法 | 代码现状 | 依据 |
|---|---|---|---|---|
| 1 | M4 条目 8 | Wikidata 只读查询地点中英文名 | 无任何网络调用，只有来源类型标签 `wikidata` | `backend/trip/cj_trip/rich_source.py:31` |
| 2 | M4 条目 16 | Airalo 联盟/合作伙伴目录、服务端限额 | 无后端代码；App 只有无链接预览 | 第 21 节 |
| 3 | M4 条目 17 | Klook 联盟 + Data Feed/API，「玩乐」插件按城市只读展示 | 只有景点预约的公开搜索链接，无 API/Feed、无「玩乐」中转 | `LioAttractionBookingPartner.swift:36-49` |
| 4 | M4 条目 11 | 服务端生成**带联盟标识**的 Trip.com 链接；可能调联盟酒店接口 | 无联盟 ID、无 Trip.com API；仅公开链接（文档本身也写了「凭据交接前用不带联盟 ID 的链接」） | `lio_hotel_search.py:4-5, 144-159`；`lio_transport.py:376-389` |
| 5 | M4 条目 12 ② | 高德 iOS 地图 SDK 用于「附近」地图显示、进入内部 TestFlight | 「附近」地图用的是 **Apple MapKit**（`LioNearbyView.swift:2, 157-165`）；高德 SDK 只在 `DEBUG && G2C_AMAP_LOCAL` 真机编译的行程地图里 | `AMapRecordedPlaceMap.swift:1`；`TripPlaceMapView.swift:46` |
| 6 | M4 条目 9 | 图片原位翻译「含 qwen-mt-image 保留排版」 | 代码不用 `qwen-mt-image`；改为 `qwen-vl-ocr`（advanced_recognition 取文字框）+ `qwen-mt-flash` 逐行翻译，App 端自绘 | `translation.py:351-358, 512-520`；`translation_budget.py:20-23` |
| 7 | M4 条目 15 | 「天气」插件经香港只读查询 | 服务端路由与 QWeather 客户端已在（需配置才启用），但 **App 未调用**（天气页是静态预览） | 第 4 节 |
| 8 | M4 条目 14 | 「航班 / Flights」插件 | `/v1/tools/flights` 服务端存在，App 只经「交通」`/v1/tools/transport/search` 间接使用飞常准；无直接航班页调用 | 第 5 节 |
| 9 | architecture.md 流程图 | 身份服务候选 Supabase Auth | 后端用本方签发者 `https://local.g2c.invalid` + worker 签名密钥；JWKS 传输仅测试引用；App 打包 supabase-swift 但未配置 | 第 8 节 6–7 点 |
| 10 | architecture.md 流程图 | 持久执行候选 DBOS / AgentScope，记忆候选 ReMe | 后端/部署代码中无 `dbos`/`agentscope` 导入（只在 `scripts/provider_m4.py:216` 打印版本）；未发现 ReMe 导入（`git grep -w reme` 无命中）。均不涉及外部网络 | grep 结果 |
| 11 | storage-registry `external-processing` | `status: not_provisioned`，保留期 UNDECIDED、「activation blocked」 | 实际上百炼、高德、滴滴、飞常准、和风（可配）、ECB、OSS 均已在香港代码中启用调用 | 第 1–9 节 |
| 12 | M4 条目 3 | 「只用合成行程与合成查询，不发送真实用户内容」 | 代码开关 `CJ_M4_SYNTHETIC_ONLY=1` 只约束主体名必须形如 `m4-synthetic-*`；但 Demo 名单（`CJ_BETA_DEMO_SUBJECTS_JSON`）里的账号——`G2C@01–99`、`CJ_Tester@01–99` 两组短码和 `D1-` 长码——都被映射为 `m4-synthetic-demo-<后缀>`（`deploy/hk/demo_login.py:36-37, 69-77`），Lio 对话对整个 Demo 名单开放（`deploy/hk/configuration.py:350-358`），所以**Demo 名单 206 个账号（#1051）本人输入的对话原文会照常发给百炼，对话中提到的地名可能进入发给高德的检索词**；JT 2026-11-26 确认均为内部团队账号（`G2C@01–99` 另为原有内部测试名单）。S 线撤销了近 30 天无提问的 `CJ_Tester@` 与 `D1-` 账号登录资格（只撤登录、不删数据），撤销后可登录 104 个：`G2C@01–99` 共 99 个、`CJ_Tester@12`、4 个 `D1-` 长码；名单主体数仍为 206（S 线 2026-11-26 核对，[#1720 评论](https://github.com/JTCAO515/G2C/issues/1720#issuecomment-7182561865)）。其中 5 个（`CJ_Tester@12` 与 4 个 `D1-`）近 30 天仍有内部测试活动，保留，内部测试使用（统筹 2026-11-26 定）。「合成」是主体命名，不是内容保证 | `real_services.py:313-318, 351`；`demo_login.py:36-37, 69-77`；`configuration.py:350-358`。**ADR-0017（2026-12-10）**：内测期准入 `open` 后（到 2026-12-31），池账号（仍叫 `m4-synthetic-demo-*`）属于外部真人用户，他们的对话原文照常发给百炼（2026-12-31 起生产全链路已统一切回百炼 Qwen，不再发往 DeepSeek，见总表第 1/1e/1f 行）和高德；名字里的 `synthetic` 不能作为把这些账号当合成数据导出、评测或采样的依据 |

### 乙、代码调用但文档没提（或未登记）

| # | 出站 / 存储 | 代码依据 | 文档缺口 |
|---|---|---|---|
| 1 | TTS 音频下载主机 `dashscope-result-bj.oss-cn-beijing.aliyuncs.com`（第二个北京主机） | `translation.py:30, 395-421` | M4 条目 9 只写「DashScope 北京端点」，未列该 OSS 结果主机 |
| 2 | 国家移民管理局 `en.nia.gov.cn` 固定公告页 | `cj_fact/live_source.py:26-28` | M4 条目 3 只泛称「公开权威事实页」，未点名站点 |
| 3 | 高德 `/v3/config/district` 行政区目录 | `lio_city.py:18-19` | M4 条目 3 列地点/路线/天气/公交/周边，未列行政区划接口（无用户数据） |
| 4 | 设备 GPS 精确坐标 → 滴滴 MCP（打车起点、搜索偏置 `near`） | `taxi_tools.py:252-261, 356-415`；`LioTaxiPickupLocation.swift` | M4 条目 10 列出了工具名，但未明说会发**设备实时坐标**；条目 12 只讲「附近」读定位 |
| 5 | Apple MapKit 地图 + 「附近」地图 `UserAnnotation` + 打开 Apple 地图（带 POI 坐标） | `LioNearbyView.swift:157-165, 401-415`；`LioLocalSupportView.swift:340-358` | [M4 条目 21](../authorizations/M4.md) 只覆盖 Build 102 内部组 Ride 驾车预览。此处列的其他地图功能不在该授权范围内 |
| 6 | 高德 App 深链 `iosamap://path`、`iosamap://poi`（POI 坐标/站名，`sourceApplication=Go2China`） | `LioNearbyView.swift:404-407`；`LioMetroMap.swift:314-316` | M4 未提 |
| 7 | 飞常准 MCP `initialize` 发送 `clientInfo={name:'Go2China'}` | `variflight_tools.py:240-242` | 未提（无个人信息，仅品牌名） |
| 8 | Let's Encrypt ACME、GitHub API（发布门禁）、GitHub Actions runner 探测健康检查、Docker/Debian 源 | 第 10 节 | 不在 M4（运维出站，无用户数据）；`MONITORING.md` 记录了 runner 探测 |
| 9 | 旧 Supabase：代码默认 `CJ_BETA_DB_TARGET='supabase'`，运维脚本仍有远程分支；变量名 `CJ_SUPABASE_*_URI` 在本机 PG 模式下也沿用 | `deploy/hk/configuration.py:135-139`；`local_postgres.py:80-92`；`checkpoint.py:66-73`；`cloud_rehearsal.py:299-304` | architecture.md 仍画 Supabase Auth；storage-registry 未登记「新加坡冻结副本」这一物理位置 |
| 10 | **storage-registry 未登记的服务端存储**：`m4-outflows.sqlite`（预算账本，哈希/元数据）；ToolEvidence 0700 目录（**完整模型请求体与工具输入/输出原文**）；`plugin_call` SQLite 与 `/plugin-state/{weather,flights}.sqlite`（计次）；翻译/菜单/路书账本；进程内缓存（菜单 5000、路书 5000、附近 60 s 含精确坐标、酒店、英译 4096、天气 120 s、航班 60 s、Trip.com 句柄 24 h）；访问日志 `access-YYYY-MM-DD.jsonl`；OSS 每日整库备份 | `tool_evidence.py:120-180`；`authorization_budget.py:182-190`；`plugin_tools.py:33-56`；`deploy/hk/access_log.py:1-15`；`oss_backup.py` | storage-registry 只有 business / checkpoints / memory-derived / device-cache / cleanup-control / external-processing 六类，以上均无对应 objects |
| 11 | App `PrivacyInfo.xcprivacy` 与 `NSLocationWhenInUseUsageDescription`（**已由 #1832 / #3649 C1 修复**） | `ios/App/PrivacyInfo.xcprivacy`；`ios/App/Info.plist` | 已闭环：`Info.plist` 现已覆盖打车和附近（高德、滴滴），`PrivacyInfo.xcprivacy` 已完整申报全部 15 项数据类型（含 `PreciseLocation` 与 `CoarseLocation`，`NSPrivacyTracking=false`） |
| 12 | 酒店服务端回包 `affiliate_links` 缺省按 `true` 显示推广披露，但代码无联盟 ID | `LioHotelOffers.swift:346, 423`；`lio_hotel_search.py:4-5` | 口径不一致（未核实服务端实际回填值） |
| 13 | 服务端生成的高德公开链接 `uri.amap.com/navigation`（路线起终点坐标）与 `uri.amap.com/marker`（单个地点坐标），随工具结果返回 | `backend/cj_api/real_services.py:1000-1011` | 未登记。坐标来自 POI 或行程地点，不是设备 GPS，但可能反映用户行程；主对话界面是否渲染成可点链接未核实 |

### 3.1 需要统筹 / JT 判断的事项

1. **「合成」只约束账号名，不约束内容**（甲表第 12 行）：Demo 名单里 `G2C@`、`CJ_Tester@` 两组短码和 `D1-` 长码账号都被映射为 `m4-synthetic-demo-*` 主体，他们自己输入的对话原文会照常发给百炼，提到的地名可能进入高德检索词。M4 条目 3、4 写的是「不发送真实用户内容」。统筹已判断属于授权文档写法与事实不一致，已由 #1842 更正（JT 本人 2026-11-26 批准）；持有者身份：JT 2026-11-26 确认均为内部团队账号（`G2C@01–99` 另为原有内部测试名单）。S 线撤销了近 30 天无提问的 `CJ_Tester@` 与 `D1-` 账号登录资格（只撤登录、不删数据），撤销后可登录 104 个：`G2C@01–99` 共 99 个、`CJ_Tester@12`、4 个 `D1-` 长码；名单主体数仍为 206（S 线 2026-11-26 核对，[#1720 评论](https://github.com/JTCAO515/G2C/issues/1720#issuecomment-7182561865)）。其中 5 个（`CJ_Tester@12` 与 4 个 `D1-`）近 30 天仍有内部测试活动，保留，内部测试使用（统筹 2026-11-26 定）。
2. **storage-registry 漏登的服务端存储**（乙表第 10 行），其中 ToolEvidence 目录能保存完整模型请求体和工具原文，附近缓存键含精确坐标。建议开票给 S 线补登或说明，并同 PR 交付清理钩子（ADR-0009 第 6 条）。
3. **旧 Supabase 是否仍在被连**：代码默认 `CJ_BETA_DB_TARGET='supabase'`，实际值在服务器 `common.env`，仓库看不到（附录第 8 节）。
4. **ToolEvidence 在香港是否开启、对哪些主体开启**：由运维 manifest 决定，代码只说明能力（附录 1.1 第 5 点）。
5. **高德 iOS SDK 与 Apple MapKit 实际上报的设备和位置信息**：闭源 SDK 与系统行为，未核实；TestFlight 构建是否带 `G2C_AMAP_LOCAL` 也需核对。
6. **定位边界与 #225 的剩余差异**（第 2.2 节）：#1833 落地后，打车精确坐标仍到香港和滴滴、附近约 100 米坐标仍到高德。对外部测试者开放前，是改 #225 的边界（须 JT 本人），还是进一步收紧（例如打车只在 App 内用、不经香港；附近改为手选地点），由 JT 判断。

## 4. 只到本方服务的新数据流（不出站）

不发给任何第三方或模型、但属于新收集的数据，也在这里登记，供隐私政策和 App 隐私标签核对。

| 功能 | 触发 | 发出的字段 | 接收方 | 开关与状态 | 出处 |
|---|---|---|---|---|---|
| 回答下的反馈入口（W4-9 [#1753](https://github.com/JTCAO515/G2C/issues/1753)） | 用户在一条 Lio 回答下点「没帮上」，可选填「补充说明」 | 复用现有 `POST /v1/feedback`，请求体固定为 `action_id`（客户端生成的提交编号）、`problem`、`expectation`、`references`（只有这条回答所对应提问消息的服务端 message id，不带 run id）。A 线提供的内容：固定文案「这条回答没帮上忙 / This answer didn't help.」与用户选填的补充说明（≤500 字，输入框提示不要填写个人信息），各作为一条独立提交、都放在 `problem`，`expectation` 为空字符串（代码：`ios/Modules/CJShell/Sources/CJShell/LioAnswerFeedbackHost.swift` 的 `submit`、`open`）。不发聊天原文、位置、设备信息 | 只到本方香港服务，不转第三方或模型。服务端凭登录凭据识别账号，**按账号**存入香港 PostgreSQL `cj_feedback_action`：原始请求字节及其 sha256、提交时间，以及从被引用消息读出的会话、generation、sequence、run 编号、原始输入哈希和读取时的 run 状态；不复制对话原文或工具内容。无自动保留期，只在注销（删除）账号时由 `FeedbackHook` 删除；没有删除单条反馈的入口 | 开关 `G2CAnswerFeedbackEnabled`，默认关；**#1753 合并前不生效**，合并后按代码核对本行 | A 线 2026-11-26 提供；统筹 2026-11-26 按 JT 预授权决定。代码依据：`backend/cj_api/feedback_routes.py:53-65`、`backend/cj_api/FEEDBACK-WIRE.md`、`backend/feedback/cj_feedback/postgres.py:101`、`backend/feedback/cj_feedback/lifecycle.py:36-55`、`backend/storage-registry.json:220-232` |
| 官网真人服务请求（W10-3 [#1777](https://github.com/JTCAO515/G2C/issues/1777)，PR #1862） | 访客在官网「广州中英商务陪同」区块提交 | 称呼、邮箱、日期、说明（选填）、页面语言 `lang`（浏览器传，服务器按白名单校验）；四个必勾项：已阅读隐私政策，加三项单独同意（行踪信息、提供给陪同、传到中国香港处理），缺一项返回 400、不转交；服务器写入服务、城市（广州）和收到时间 `receivedAt` | 浏览器 → Vercel 函数 `/api/service-request` → 本方服务请求后端（W9，#1768）；不经第三方表单服务。人工经 Spacemail 邮箱回复（总表第 22 行） | 开关 `SERVICE_REQUEST_ENABLED` 默认关；**未开放**。开放前提（`web/api/service-request.js:5-10`）：隐私政策在 `/privacy` 公开（JT 本人确认）；去向换成 W9 后端；统筹指定收件人并做一次测试请求（#32）。另：`/api/*` 固定到香港（#1872） | 统筹 2026-11-26 按 JT 预授权决定；依据 #1862 head `a8741c63`（`web/api/service-request.js:28-70`）。字段、防滥用、保留期见 PIPIA 增补第 13 节（#1871） |
| Build 109 v4 Focus-First 焦点/回执/溯源表（`0082..0084`）与 `0081` 账号登记表（`cj_account`） | 正式号注册/登录与 `/v2/turns` 焦点轮次、渲染列表快照、SSE 事件回放与记忆撤回 | `cj_account`（零 PII：仅存 `scope`、`subject`、`source`、`state`、生命周期时间戳）；v4 7 张账号表区分存储：`cj_focus_frame` 仅存不透明句柄与有序 `city_key` 腿（禁止原始对话/POI/OCR/过敏正文），`cj_v4_payload_registry` 存带溯源根标签的短期可擦除 JSON 展示载荷，另有 `cj_dialogue_episode`、`cj_decision_slot`、`cj_turn_binding`（32 字节服务端 HMAC）、`cj_turn_event`、`cj_v4_revoked_root` 及零 PII 单例恢复门禁表 `cj_v4_restore_fence_pin` | 只到本方香港 PostgreSQL，不新增任何第三方出站主机。`cj_account` 注销时由 `SigninIdentityHook` 不可逆置 `erased`（零 `DELETE`/`TRUNCATE`）；v4 5 张表带数据库时钟 `expires_at`（4 表默认 24h、`cj_turn_binding` 默认 2h），`cj_turn_event` 无独立 `expires_at` 随父表过期，`cj_v4_revoked_root` 无 `expires_at` 作为不可逆围栏留存至注销；单条记忆撤回经 `cj_v4_revoked_root` + `0044 cj_memory_erasure_fence` 即时阻断可见性与回放（`0083` 另预置 `cj_v4_cleanup_erase_roots` 供独立清理置空，尚未直连 `item_cleanup.py`）；账号注销由 `TripAuthorityAccountHook` 物理删除全部 7 张 v4 表并核验为空 | 已合入 `main`（`backend/storage-registry.json` v1.33.0，`0081`–`0084`）；`CJ_ACCOUNT_ROSTER_ENABLED` 默认 `off`，v4 生产部署需通过 `cj_v4_restore_fence_ready` 恢复门禁 | `backend/migrations/0081_cj_account_roster.sql`、`backend/migrations/0082_v4_focus_tables_rls.sql`、`backend/migrations/0083_v4_focus_provenance_cleanup.sql`、`backend/migrations/0084_v4_focus_pins_and_registry.sql`、`backend/memory_withdrawal/cj_memory_withdrawal/account_cleanup.py`、`backend/auth/cj_auth/signin_cleanup.py`、`backend/storage-registry.json` |

同一张票加的 AI 提示「由 AI 生成，可能有误，重要信息请自行确认」（开关 `G2CAIDisclosureEnabled`，Build 108/109 已置 `YES`）不产生数据，不登记。

## 附录：逐供应商明细

编号沿用底稿：第 2 节高德放在第 3 节滴滴之后；第 11–20 节为 App 侧；A–C 为定位逐跳细节（结论已汇总到正文第 2 节）。

### 1. 阿里云百炼 DashScope（北京 / 新加坡可选区域端点）

总体：默认主机 `dashscope.aliyuncs.com`（北京 `cn-beijing`），支持通过 `CJ_DASHSCOPE_REGION=ap-southeast-1` 切换至新加坡国际站 `dashscope-intl.aliyuncs.com`（非法区域值 fail-closed 拒绝）；另有 TTS 结果下载主机 `dashscope-result-bj.oss-cn-beijing.aliyuncs.com`（见 1.2）。全部为服务端 API，密钥只在香港服务端。2026-12-31 起主对话、流式回答（STREAM@2）、规划、记忆抽取与行程提醒收尾建议全量统一走阿里云百炼 Qwen。下面按功能分小节。

#### 1.1 Lio 对话 / 规划 / 记忆抽取（Chat Completions，OpenAI 兼容模式）

1. 接入：服务端 HTTPS，`POST /compatible-mode/v1/chat/completions`，流式 SSE。默认 `M4_BASE='https://dashscope.aliyuncs.com/compatible-mode/v1'`（`cn-beijing`），可选 `https://dashscope-intl.aliyuncs.com/compatible-mode/v1`（`ap-southeast-1`）；默认模型 `M4_MODEL='qwen3.8-flash'`，主力档位（`CJ_DASHSCOPE_MODEL`）与流式最终回答档位（`CJ_DASHSCOPE_ANSWER_MODEL`）均严格白名单支持 `qwen3.8-flash` / `qwen-plus` / `qwen3.7-plus` / `qwen4-35b-a3b` / `qwen4-max`（非法值 fail-closed 拒绝）。生产路径用手写 h11 连接直连已配置区域主机 443 端口；`DashScopeProvider.stream`（httpx，`CJ_MODEL_API_BASE_URL` 可配）是旧通用路径，`from_environment` 读三项环境变量。
2. 触发功能：Lio 对话回答（`model.answer`）、草稿/工具轮（`model.draft`/`model.tool_turn`）、规划需求理解 intake.1–9、探索式对话（`model.lio_exploration.1`）、记忆抽取（`memory.lio_extract.1`）、运行时反思（`model.runtime_reflection.1`）。注册表见 `backend/cj_api/real_services.py:398-420`，唯一调用点 `real_services.py:658`。
3. 发出字段：请求体 `model, messages, stream, stream_options, enable_thinking=false, max_tokens`，可选 `tools / tool_choice / parallel_tool_calls / response_format`（`provider.py:570-600`）。`messages` 包含：
   - 系统提示（代码内置）；
   - **用户输入原文**：对话文本（`messages` 中 role=user 的内容），不做截断/脱敏（未见任何脱敏代码）；
   - 正式行程上下文 `FORMAL_TRIP_CONTEXT_V1`：行程标题、所选日/项目的条目（地点名、时间等）、来源；引用值含内部 `conversation_id / generation / message_id / run_id`（`backend/message/cj_message/trip_reference.py:140-158`，`travel_reference.py:38-39`）——是内部不透明 ID，不含账户 scope；
   - 工具结果：以 `UNTRUSTED TOOL DATA` 前缀作为 user 消息回灌（`provider.py:536-539`），内容为高德/事实源返回的地点名、地址、**POI 坐标**（来自供应商数据，不是用户设备 GPS）、天气等；
   - **位置**：未发现设备 GPS 坐标进入模型请求的路径（设备定位只在打车起点用，见「定位字段去向」）；地点以 POI/城市名形式出现。
   - **标识**：请求体无 user/账户/设备/邮箱/手机号字段（`provider.py` 全文无 `user_id/account/email/phone/device`，见 grep）；HTTP 头只有 Host、Authorization、Content-Type、Accept 等（`provider.py:335-338`）。
   - 日期时间：行程日期随行程上下文发出；无请求时间戳字段。
4. 鉴权：`Authorization: Bearer <CJ_MODEL_API_KEY>`，密钥服务端从 `CJ_MODEL_API_KEY` 或 `CJ_MODEL_API_KEY_FILE`（须 0600）读取（`real_services.py:340-355`）。App 不持有。
5. 服务端记录：
   - 预算账本 `~/.local/share/g2c/m4-real-services/m4-outflows.sqlite`，只存 `attempt id / kind / input_sha / state / receipt`（哈希与计量元数据，不存正文）（`backend/usage/cj_usage/authorization_budget.py:182-190`）；
   - 审计日志 `cj_usage.audit` / `cj_provider.audit` 只记 `attempt_sha256`、时延、状态码、字符数，代码注释明确「Never log exception text, provider IDs, prompts, deltas or keys」（`provider.py:868-931`）；
   - **ToolEvidence（运维选择性开启）**：`record_model_input` 会把「发送前完整 HTTP 请求体」原文 `wire_input_utf8` 写入 0700 目录下的 JSON，`_record_model` 写模型输出原文 `result_utf8` 与输入原文 `input_utf8`（`backend/cj_api/tool_evidence.py:120-160`）。仅对 manifest 选中的合成主体、在截止时间前生效（`tool_evidence.py:95-104`），由 `app_smoke_capture.py:97`、`runtime_simulator_host.py:135`、`runtime_worker_bindings.py:196` 加载。
   - `backend/storage-registry.json`：**没有**对应条目。唯一相关的是 `external-processing`（`status: not_provisioned`，保留期 UNDECIDED），未列预算账本或 ToolEvidence 目录。
6. 代码依据：`backend/agent/cj_agent/provider.py:172-180, 210-211, 325-345, 412-437, 535-600, 860-931`；`backend/cj_api/real_services.py:306-420, 658`。
7. 开关/限制：`RealServices.from_environment` 要求 `CJ_M4_SYNTHETIC_ONLY=1`，否则抛错（`real_services.py:351`）；主体必须匹配 `m4-synthetic-[a-z0-9-]{1,80}` 且在 `invited.json` 中（`real_services.py:313-318, 352`）；截止日后只允许 Demo 主体（`real_services.py:323-336`）。香港部署 `deploy/hk/common.env.example:3`、`deploy/hk/secret_setup.py:73` 固定写入 `CJ_M4_SYNTHETIC_ONLY=1`。授权：M4.md 条目 4（对话/规划管线）、条目 18（路书 flash 档）、条目 19（点餐）。

#### 1.1 补充 · 对话中的提醒偏好（1g）

App 的「与 Lio 分享静音类别」默认关闭。开启后按当前账号在发消息前读取选择。仅在允许 AI 处理时用 `X-G2C-Muted-Reminder-Kinds` 把关闭类别发送到香港。关闭分享或 AI 处理后新消息不再附带，重开 AI 不恢复分享。此选择不授权模型生成提醒建议（1f）。

香港 API 在 `CJ_LIO_MUTED_REMINDERS=1` 时仅接受合同内的类别，按 0074 随原消息回执保存至注销。重放沿用原值，清空聊天不删除回执。适用的回答模型会收到用于减少主动提醒的类别提示。详见 [消息契约](../../contracts/message/LIO-MUTED-REMINDERS-V1.md)。

#### 1.2 翻译插件：文字翻译 / 语音识别 / 图片 OCR / 图片原位翻译 / 语音合成

1. 接入：服务端 HTTPS → `dashscope.aliyuncs.com`：`/compatible-mode/v1/chat/completions`（文字翻译 `qwen-mt-flash`、语音识别 `qwen3-asr-flash`）与 `/api/v1/services/aigc/multimodal-generation/generation`（OCR `qwen-vl-ocr`、TTS `qwen3-tts-flash`）（`backend/cj_api/translation.py:47-49`；模型名 `backend/usage/cj_usage/translation_budget.py:20-23`）。TTS 返回音频 URL 后，服务端再 `GET` 下载 WAV，限定主机 `dashscope-result-bj.oss-cn-beijing.aliyuncs.com`（`translation.py:30, 395-421`），请求只带 `Accept: audio/wav`，无密钥。
2. 触发：App「插件 → 翻译」（路由 `/v1/tools/translate`、`/v1/tools/translate/image-layout`、`/v1/tools/tts`，`translation.py:25-29`）；香港中继 `deploy/hk/translation_relay.py:262`。点餐（1.3）复用其 OCR。
3. 发出字段：
   - 文字：**用户输入原文**整段（≤4000 字符，`translation.py:39, 191-195`），`translation_options.source_lang/target_lang`（`translation.py:314-321`）；
   - 语音：**用户语音**（App 上传的音频，服务端转 16 kHz WAV，≤60 秒）base64 作为 `input_audio`，`asr_options.language`（`translation.py:44-45, 197-201, 314-320`）；识别出的文本再逐行发给 `qwen-mt-flash`；
   - 图片：**用户照片**（PNG/JPEG，≤约 3 MB）以 data URI 发给 `qwen-vl-ocr`（`translation.py:38, 202-210, 305-312`；原位翻译 `351-358`），OCR 出的每行文本再逐行发 `qwen-mt-flash`（≤24 行，`translation.py:40, 512-533`）；服务端只校验格式与尺寸；App 端上传前统一经 `LioTranslationImageEncoder.jpeg` 从 CGImage 缩略图（长边 ≤2048）重新编码，且未传入任何元数据属性，因此相册原图的 EXIF/GPS 不会随图上传（`ios/Modules/CJShell/Sources/CJLioUser/LioTranslationImageEncoder.swift:6-29`；调用点 `LioTranslationView.swift:615`、`LioMenuOrderView.swift:127`）；
   - TTS：待朗读文本（≤280 字符）、固定音色 `Cherry`、语言（`translation.py:31, 378-382`）；
   - 位置：无。标识：请求体无用户/设备标识；App 生成的 `request_id`（UUID）只用于本方计量，不发往 DashScope（`translation.py:304-322` 请求体中没有它）。
4. 鉴权：`Authorization: Bearer CJ_MODEL_API_KEY`，服务端环境变量（`translation.py:273-274`；`deploy/hk/translation_relay.py:262`）。
5. 服务端记录：`TranslationBudget` 写入香港授权账本，**只存元数据**（scope、request_id、模态、阶段、模型、供应商 request_id、用量），模块文档串即「Metadata-only translation attempts」（`backend/usage/cj_usage/translation_budget.py:1, 89-140`）；失败日志只记 reason 与 HTTP 码（`translation.py` `G2C_TRANSLATION_ASR_FAILURE` / `TTS_AUDIO_FAILURE`）。不缓存原文或结果。storage-registry：无对应条目（仅 `external-processing` 未开通占位）。
6. 代码依据：`backend/cj_api/translation.py:24-52, 165-215, 251-460, 462-557`；`deploy/hk/translation_relay.py:25-39, 255-275`；`deploy/hk/plugin_roster.py`。
7. 限制：准入经 `account_checker_for` + 名单 `configured_translation_subjects`——固定 G2C@01–99 共 99 个邀请主体，外加 2 个哈希锁定的额外主体（`deploy/hk/plugin_roster.py:5-6, 26-39`）；TTS、图片原位翻译分别受 `TRANSLATION_TTS_ENABLED`、`TRANSLATION_IMAGE_LAYOUT_ENABLED` 开关（`translation_relay.py:270-271`）；日限额 text 300 / speech 1800 秒 / image 50 / tts 200（`translation_budget.py:19`）。授权：M4.md 条目 9。

#### 1.3 「工具 → 点餐」菜单解释（MENU.1）

1. 接入：服务端 HTTPS → `dashscope.aliyuncs.com`。两步：①`qwen-vl-ocr` 识别照片（复用 1.2 的 `DashScopeTranslation.recognize_image_layout`，即图片原位翻译的版面识别，返回每行文字和位置框，位置只用于在本地把价格配给菜名，#1691；计入翻译图片额度）；②`qwen3.8-flash` 经 `/compatible-mode/v1/chat/completions` 解释菜品，每份菜单最多 2 次、每次 15 行（`backend/cj_api/lio_menu.py:39-52, 298-330`；模型 `backend/usage/cj_usage/menu_budget.py:30`）。
2. 触发：App「工具 → 点餐」拍照或从相册选图，路由 `/v1/tools/menu/explain`；香港中继 `deploy/hk/menu_relay.py`。
3. 发出字段：
   - 第一步：**用户拍摄/相册菜单照片**（App 端已重编码为 ≤2048 px 的 JPEG、不带 EXIF/GPS，见 1.2；服务端转 data URI，`lio_menu.py:107-124`）；
   - 第二步：OCR 识别出的菜单行文字，JSON 数组 `{"i": 行号, "text": 行文字}`，已在本地去掉行尾价格，每行 ≤60 字符（`lio_menu.py:43, 57, 126-153, 224-226`）+ 固定系统提示 `RULES`；
   - 模块文档串明确：模型看不到用户的饮食需求、账户或位置，只看到识别出的菜单文字（`lio_menu.py:7-8`）。位置：无。标识：无。
4. 鉴权：`Authorization: Bearer CJ_MODEL_API_KEY`（`lio_menu.py:313`），服务端环境变量。
5. 服务端缓存/记录：
   - 进程内 `MemoryMenuCache`：键 = 归一化行文字 + 提示词版本，值 = 已校验的菜品解释，LRU 上限 5000（`lio_menu.py:197-221`）；注释称「public dish knowledge only, never photos or user data」。进程重启即失。
   - 照片只在内存处理、不存不记（`lio_menu.py:9`）；计量写 `MenuBudget` / `TranslationBudget` 账本（元数据）。
   - storage-registry：无对应条目（内存缓存未登记）。
6. 代码依据：`backend/cj_api/lio_menu.py:1-12, 38-53, 107-226, 298-420`；`deploy/hk/menu_relay.py:33-43, 215-242`。
7. 限制：名单 `MENU_INTERNAL_SUBJECTS` 必须是 G2C@01–99 的非空子集（`menu_relay.py:217-228`）；未配置时路由停用（`disabled=raw is None`，`menu_relay.py:242`）。授权：M4.md 条目 19（+ 条目 9 的图片识别）。

#### 1.4 「工具 → 路书」地点内容补充（ROADBOOK.1，模型部分；高德部分见 2.4）

1. 接入：服务端 HTTPS → `dashscope.aliyuncs.com/compatible-mode/v1/chat/completions`，模型 `qwen3.8-flash`，每个地点中、英各 1 次（`backend/cj_api/lio_roadbook.py:55-56, 343-380`；`backend/usage/cj_usage/roadbook_budget.py:29-31`）。
2. 触发：App「工具 → 路书」，路由 `/v1/tools/roadbook/places`（`lio_roadbook.py:39`）；香港中继 `deploy/hk/roadbook_relay.py:188-214`。
3. 发出字段（发给模型）：只有 `name`（地点名，来自高德）、`opening`（高德营业时间）、`metro`（最近 ≤2 个地铁站名 + 距离米数）+ 固定系统提示（`lio_roadbook.py:255-258`）。`_facts` 明确剔除电话和评分（`lio_roadbook.py:222-253`）。模块文档串：「Nothing about the traveller is sent: only public place names and the city」（`lio_roadbook.py:9`）。用户输入原文：无（地点名由 App 从行程带来，但模型看到的是高德返回的名称）。位置：无坐标发给模型。标识：无。
4. 鉴权：`Bearer CJ_MODEL_API_KEY`（`roadbook_relay.py:201`）。
5. 缓存/记录：进程内 `MemoryRoadbookCache`（容量 5000，键 `v{PROMPT_VERSION}:poi:<高德POI>` 或 `name:<城市>:<中文名>`），注释称「public place content (no account data)… a Postgres table replaces it later」（`lio_roadbook.py:182-207`）。#1607 起 worker 开关 `CJ_ROADBOOK_PG_CACHE=1` 时改存 Postgres 表 `cj_roadbook_place_cache`（迁移 0064）：同样的键加提示词版本，值为地点内容，不存账号或请求信息；RLS 只许 runtime 在账号绑定连接里读和插入；保留 90 天（storage-registry `public_stores` 的 `roadbook-place-cache`）。开关默认关，仍用进程内缓存；审计日志 `ROADBOOK_PLACE_UNAVAILABLE` 记 App 的 `request_id`、序号、语言、原因（`lio_roadbook.py:335-337`）；计量 `roadbook.1` 账本（元数据）。storage-registry：进程内缓存无条目；Postgres 表见 `public_stores`。
6. 代码依据：`backend/cj_api/lio_roadbook.py:1-12, 38-60, 134-207, 222-258, 343-470`；`deploy/hk/roadbook_relay.py:3-4, 30-38, 188-214`。
7. 限制：名单 `ROADBOOK_INTERNAL_SUBJECTS`（须为 G2C@01–99 子集，`roadbook_relay.py:188-199`），未配置则停用；每日 60 地点 / 5 本，模型子上限 ¥300，80% 后仅用缓存（`roadbook_budget.py:23-29`）。授权：M4.md 条目 18。

### 3. 滴滴 MCP（`mcp.didichuxing.com`）+ 滴滴打车链接（`v.didi.cn`）

（编号说明：第 2 节留给高德，因其子用途最多，写在后面。）

1. 接入：服务端 MCP（JSON-RPC 2.0 over HTTPS `POST https://mcp.didichuxing.com/mcp-servers?key=<KEY>`），固定 4 个工具：`maps_textsearch`、`maps_regeocode`、`taxi_estimate`、`taxi_generate_ride_app_link`（`backend/cj_api/didi_mcp.py:12-21, 45-55`）。返回的打车链接为 `https://v.didi.cn/XvYQEWe?slng=…&slat=…&dlng=…&dlat=…`，服务端校验主机/路径/坐标后交给 App（`backend/cj_api/taxi_tools.py:30-34, 230-249`）；App 只在装了滴滴（`OneTravel://` 可打开）时用 `UIApplication.open` 打开，否则打开 App Store `apps.apple.com/app/id554499054`（`ios/Modules/CJShell/Sources/CJLioUser/LioTaxiEntry.swift:20-27`）。
2. 触发：App「插件 → 打车」：地点搜索 `/v1/tools/taxi/search`、价格预估 `/v1/tools/taxi/estimate`、生成叫车链接 `/v1/tools/taxi/link`（`taxi_tools.py:27-29`）。
3. 发出字段：
   - `maps_textsearch`：`keywords` = **用户输入的搜索词原文**（≤100 字符，仅 strip），`city` = 城市名，可选 `location` = `near` 偏置点（`taxi_tools.py:147-165, 356-363`）。App 端 `near` 取自上车点坐标，若上车点是「当前位置」则即**设备 GPS 精确坐标**（`ios/.../LioTaxiView.swift:94, 483-484`；`LioTaxiWire.swift:117-127`）。
   - `maps_regeocode`：`location` = 起点/终点坐标（`taxi_tools.py:367-373`）。
   - `taxi_estimate`：`from_lat/from_lng/to_lat/to_lng` + `from_name/to_name`（名称由 regeocode 得来）（`taxi_tools.py:385-389`）。
   - `taxi_generate_ride_app_link`：`from_lat/from_lng/to_lat/to_lng`（`taxi_tools.py:405-415`）。
   - **位置**：起点可以是**设备 GPS（CoreLocation，WGS-84）精确坐标**（`LioTaxiPickupLocation.swift:41-46`），服务端本地 WGS→GCJ 转换后保留 6 位小数（约 0.1 m 精度）发给滴滴，**不做模糊化**（`taxi_tools.py:252-261`）；终点为用户搜索选中的 POI、行程地点或最近使用地点。服务端检查坐标在中国大陆服务区内（`taxi_tools.py:254-259`）。
   - 标识：请求体无用户/设备/邮箱/手机号；JSON-RPC `id` 固定为 1（`didi_mcp.py:47-48`）。
   - 日期时间：无。
4. 鉴权：MCP Key 放在 URL 查询串 `?key=`（服务端环境变量 `DIDI_MCP_KEY`，`deploy/hk/taxi_runtime.py:15, 44`）；异常处理刻意不外泄 endpoint（`didi_mcp.py:93-95`）。App 不持有。
5. 记录：`PluginCalls` SQLite 表 `plugin_call(day, owner=sha256(issuer,subject), operation, used)`，只计次数（`backend/cj_api/plugin_tools.py:33-56`）；日志仅 `ALERT didi_key_rejected tool=<滴滴工具名> via=<http_401|http_403|rpc>`（`taxi_tools.py:77-79`，#2314；不含密钥、坐标或用户标识）。英译结果进程内缓存 `ENGLISH_CACHE_CAPACITY=4096`，键为（中文名, 中文地址）（`taxi_tools.py:265, 280-298`）。App 端在本地保存「最近使用地点」（`LioTaxiRecentPlaces(directory:)`，`LioTaxiEntry.swift:28`）——只记录用户选的目的地，不含当前位置（见附录 C1 第 5 点）。storage-registry：无条目。
6. 代码依据：`backend/cj_api/didi_mcp.py:1-95`；`backend/cj_api/taxi_tools.py:1-35, 98-165, 230-420`；`deploy/hk/taxi_runtime.py:15-66`；App `LioTaxiEntry.swift`、`LioTaxiPickupLocation.swift`、`LioTaxiView.swift`、`LioTaxiWire.swift`。
7. 限制：模块文档串「HK stays disabled until provider verification」（`taxi_tools.py:1`）；需同时配置 `DIDI_MCP_KEY` 与 `TAXI_INTERNAL_SUBJECTS`，名单必须恰为 G2C@01–99（`configured_plugin_subjects`，`deploy/hk/plugin_roster.py:13-23`；`taxi_runtime.py:44-51`）；每人每天每操作 50 次（`taxi_tools.py:31`）。授权：M4.md 条目 10（信息型，只用 `maps_*`、`taxi_estimate`、`taxi_generate_ride_app_link`）。
8. 附带：英文模式下搜索结果的中文名/地址会经本方翻译中继发给 DashScope `qwen-mt-flash` 英译（见 1.2，`taxi_runtime.py:24-40`；`taxi_tools.py:301-345`）——发出的是滴滴返回的 POI 名称与地址，不是用户输入。

### 2. 高德 Web 服务（`restapi.amap.com`，服务端 API）

共通：服务端 HTTPS GET，密钥 `key=<CJ_AMAP_WEB_KEY>` 拼在查询串（各模块均同，如 `backend/cj_api/nearby_tools.py:94`、`backend/place/cj_place/https_transport.py:220`），密钥只在香港服务端/worker。所有模块都检查响应是否回显密钥。请求不带任何用户/设备标识（参数都由代码固定白名单构造）。计量账本只存 scope 哈希、request_id、操作名、日期、响应 sha256（如 `backend/usage/cj_usage/nearby_budget.py:38-67`），不存坐标或原文。storage-registry：各子用途均**无条目**。M4.md 授权：条目 3（地点/路线/天气/公交/周边）、条目 12（①附近 ③酒店 ④火车 ⑤车站周边 + 坐标转换 + 逆地理）、条目 18（路书）。

#### 2.1 Lio 对话/规划管线：地点搜索、详情、周边、路线、公交

1. 端点：`/v3/place/text`、`/v3/place/detail`、`/v3/direction/walking|driving`、`/v3/direction/transit/integrated`、`/v5/place/text|around|detail`（`backend/place/cj_place/https_transport.py:20-23, 199, 298, 386`；`gaode.py:94-108`；`gaode_v2.py:69-79`；`rich_routes.py:52-60`）。
2. 触发：Lio 模型工具调用 `place_search` / `place_route` 及规划管线（`backend/cj_api/real_services.py:385-420`，`lio_poi2_tool.py:63`，`lio_route_tool.py:60`）。
3. 字段：`keywords`（模型从对话生成的检索词——**可能包含用户在对话里写的地名/地址**，属间接用户输入）、`city/region`、`id`（高德 POI）、`location`（周边中心：**POI 坐标**）、路线 `origin/destination`（**POI 坐标** + POI id）、`city`（公交）、`langCode/extensions/show_fields` 等固定值（`gaode.py:93-110`；`gaode_v2.py:69-79`；`rich_routes.py:56-59`）。`request_ref/started_at` 只进本地绑定哈希，不发出（`gaode_v2.py:81-84`）。设备 GPS：无（Lio 管线不接触 CoreLocation）。
4. 记录：`AuthorizationBudget`（`m4-outflows.sqlite`，只存 input_sha）；ToolEvidence 开启时，`record` 会保存工具输入原文 `input_utf8` 与结果原文 `result_utf8`（`backend/cj_api/tool_evidence.py:95-113`）。
5. 限制：同 1.1——`CJ_M4_SYNTHETIC_ONLY=1` + `m4-synthetic-*` 主体（`real_services.py:313-352`）。

#### 2.2 行政区划目录 `/v3/config/district`

- 固定参数 `keywords=100000, subdistrict=3, extensions=base`，不含任何用户数据（`backend/cj_api/lio_city.py:18-19, 150-165`）；城市名比对在本地完成（`real_services.py:446-488`）。仅 `national_subjects` 可触发（`real_services.py:455-458`）。

#### 2.3 天气（Lio 事实源）`/v3/weather/weatherInfo`

- 参数 `key, city=<adcode>, extensions=all`（`backend/fact/cj_fact/live_source.py:27, 113-125`）——城市级行政编码，无坐标、无标识。由 `real_services.py:29` 引入，属 Lio 管线，同 1.1 的合成主体限制。

#### 2.4 路书（ROADBOOK.1）高德部分

- 端点 `/v5/place/detail`（`id=<App 传来的 POI id>`）或 `/v5/place/text`（`keywords=<地点中文名>, region=<城市>`），再 `/v5/place/around`（`location=<该 POI 坐标>`, 餐饮|地铁站, 1000 m）（`backend/cj_api/lio_roadbook.py:417-436`；`backend/usage/cj_usage/roadbook_budget.py:37-41`）。地点名/城市来自 App 行程（`PlaceRequest`，`lio_roadbook.py:134-160`）。无设备位置、无标识。上限 2000 次（`roadbook_budget.py:41`）。名单与开关见 1.4。

#### 2.5 「附近 / Nearby」（NEARBY.1/2）——**设备 GPS 精确坐标外发**

1. 端点：`/v3/assistant/coordinate/convert`（`coordsys=gps`）、`/v5/place/around`、`/v3/geocode/regeo`（`backend/usage/cj_usage/nearby_budget.py:16-20`）。路由 `/v1/tools/nearby/search`、`/v1/tools/nearby/reverse`（`nearby_tools.py:27-28`）。
2. 字段：`locations`/`location` = **设备 GPS 坐标**，App 用 CoreLocation 取得（`ios/.../LioNearbyView.swift:15-19` → `LioTaxiPickupLocation.pickup()`），以 WGS-84 原精度上传香港，服务端格式化为 6 位小数（`nearby_tools.py:214, 268`），WGS-84 时先发给高德做坐标转换（`nearby_tools.py:206-210`），再用转换后坐标做周边搜索或逆地理；`types`/`keywords=行李寄存`、`radius`（500/1000/3000）、`sortrule`（`nearby_tools.py:212-235`）。无标识、无时间。
3. 缓存：进程内 60 秒、32 条，**键含精确坐标**（`nearby_tools.py:38-39, 218-227, 258-262`）——不含用户标识，但在内存中短暂保存坐标→结果；未登记 storage-registry。日志 `G2C_NEARBY_POI_PROJECTION` 只记行数与原因。
4. 限制：每人每天 100 次、总计 3000 次（`nearby_budget.py:21-22`）；名单变量 `CJ_NEARBY_INTERNAL_SUBJECTS_JSON`（`deploy/hk/configuration.py:47`；`deploy/hk/nearby_relay.py:31-32` 引用 `generate_plugin_subjects`，即 G2C@01–99 范围）。授权：M4.md 条目 12 ①（含逆地理编码）。

#### 2.6 酒店搜索（HOTEL.2）高德部分

- 端点：`/v3/geocode/geo`（`address=<用户输入的地标/附近文字>`, `city`）、`/v5/place/around`（`location=<地理编码得到的坐标>`, 酒店类型）或 `/v5/place/text`（`region=<城市>`），再 `/v5/place/around` 查最近地铁站（`backend/usage/cj_usage/hotel_budget.py:20-27`；`backend/cj_api/lio_hotel_search.py:287-330`）。
- 用户输入原文：`near` 地标文字（App `LioHotelOffers.swift:273-291` 的 `near.query`）。设备 GPS：无（App 请求只有 city/near 文本/日期/人数/价格/语言，`LioHotelOffers.swift:277-291`）。入住日期等**不发给高德**（只用于 Trip.com 链接，见第 9 节）。
- 缓存：进程内 `self.cache`，键含城市与 near 文本（`lio_hotel_search.py:345-368`，键构成**未逐字核实**）。英文名经翻译中继 → DashScope（`lio_hotel_search.py:368-371`）。授权：M4.md 条目 12 ③、条目 9。

#### 2.7 地铁站周边（METRO-NEARBY.1）

- `/v5/place/around`，`location` = App 内置地铁图生成的**车站坐标**；App 只发 `city_id + station_id`，模块文档串明言「this route can never receive the traveller's location」（`backend/cj_api/metro_nearby.py:1-9, 130-133`；`backend/usage/cj_usage/metro_nearby_budget.py:20-21`）。结果按车站+类别缓存 1 天、全账户共享。授权：M4.md 条目 12 ⑤。

#### 2.8 城际火车（TRANSPORT.1 rail）

- `/v3/direction/transit/integrated`（跨城），参数 `origin/destination` = 代码内置的**城市中心坐标**、`city/cityd` = 城市中文名、`date` = 用户选的出发日期、`time` = 用户选的时段对应的固定值 08:00、13:00 或 18:00（#1657，不传为 08:00；`backend/cj_api/lio_transport_rail.py:34-50`；城市表 `lio_transport.py:68-80`）。无用户位置、无标识。每人每天 30 次、总计 1500 次（`lio_transport.py` 文件头常量）。授权：M4.md 条目 12 ④。

### 4. 和风天气 QWeather（项目专属主机 `*.qweatherapi.com`）

1. 接入：服务端 HTTPS GET `https://<weather_host>/weather/v1/current|hourly|daily` 与 `/weatheralert/v1/current`，路径末尾拼 `/<lat>/<lng>`（`backend/cj_api/qweather_tools.py:20-24, 146-156`）。主机名不写死，由 `/control/travel-providers.json` 的 `weather_host` 提供，代码只校验正则 `[a-z0-9-]{4,50}(\.yun)?\.qweatherapi\.com`（`qweather_tools.py:20, 132-134`；`deploy/hk/travel_runtime.py:23, 99`）——实际主机名**未核实**（配置文件不在仓库）。传输用 `travel_provider.ProviderClient`（无重定向、不读环境代理、不记 URL，`backend/cj_api/travel_provider.py:112-133`）。
2. 触发：服务端路由 `/v1/tools/weather`（`qweather_tools.py:17`）。**App 在 27388ea7 未调用此路由**：`ios/**` 无 `tools/weather` 引用，`LioWeatherPreviewView.swift` 是静态预览，不联网（grep 结果）。
3. 字段：位置二选一——城市枚举 `beijing/chengdu/shanghai` 映射到代码内置坐标，或 App 传 `lat/lng`；服务端统一**截断为 2 位小数（约 1 km，城市街区级）**后放进 URL 路径（`qweather_tools.py:31-45`）；`lang`、`localTime=true`、`hours=24`/`days=7`（`qweather_tools.py:146-150`）。无用户输入原文、无标识、无日期。
4. 鉴权：请求头 `X-QW-Api-Key`（`qweather_tools.py:156`），服务端环境变量 `CJ_QWEATHER_KEY`（`deploy/hk/configuration.py:57`）。
5. 缓存/记录：`ShortCache(120)` 进程内 120 秒，键 =（类别, 语言, 两位小数坐标），注释「Only projected public data … never an owner or raw response」（`travel_provider.py:68-69`；`qweather_tools.py:137-143`）；调用计数 `/plugin-state/weather.sqlite`（`travel_runtime.py:114`，结构同 PluginCalls 推定，**未逐行核实**）。storage-registry：无条目。
6. 代码依据：`backend/cj_api/qweather_tools.py:1-160`；`deploy/hk/travel_runtime.py:90-122`。
7. 限制：需 `weather_host` 与 `CJ_QWEATHER_KEY` 同时存在才注册，否则注册为停用（`travel_runtime.py:111-122`）；名单固定 G2C@01–99（`travel_runtime.py:102`）；每人每天 200 次（`qweather_tools.py:18`）。授权：M4.md 条目 15（「只发送城市或经纬度，不发送用户身份」）。

### 5. 飞常准 VariFlight MCP（`c-gw.variflight.com`）

1. 接入：服务端 MCP（Streamable HTTP，JSON-RPC）`POST https://c-gw.variflight.com/chat_message/mcp/api`（`backend/cj_api/variflight_tools.py:21`）。先 `initialize`（`clientInfo={name:'Go2China', version:'1'}`）、`notifications/initialized`，再 `tools/call`，只允许 `getFlightList`、`getFlightStatus`（`variflight_tools.py:23, 235-260`）。会话头 `Mcp-Session-Id`、`MCP-Protocol-Version`。
2. 触发：`/v1/tools/flights`（FLIGHTS.1）与「交通」`/v1/tools/transport/search` 的航班模式（`backend/cj_api/lio_transport.py:392-400, 449`）。App 端调用的是 `v1/tools/transport/search`（`ios/.../LioTransportRelay.swift:49`）；**App 未发现直接调用 `/v1/tools/flights`**。
3. 字段：`getFlightStatus{fnum, date}` 或 `getFlightList{dep, arr, date}`（`variflight_tools.py:31-57`）；交通模式下 `dep/arr` 为代码内置城市的机场三字码（逗号分隔，最多 3 个），「codes come from CITIES, never from input」（`lio_transport.py:392-400`）。用户输入：航班号或机场码（格式受正则限制）、出行日期。无位置、无标识。客户端名 `Go2China` 会发给供应商。
4. 鉴权：`Authorization: Bearer <CJ_VARIFLIGHT_MCP_KEY>`（`variflight_tools.py:235`；`deploy/hk/configuration.py:58`）。
5. 缓存/记录：`ShortCache(60)`，键 =（工具名, 参数）（`variflight_tools.py:208-217`）；计数 `/plugin-state/flights.sqlite`（`travel_runtime.py:129-131`）；遇 402 写 `flights.payment-hold` 停用（`travel_runtime.py:126-131`）。storage-registry：无条目。
6. 代码依据：`backend/cj_api/variflight_tools.py:1-60, 200-265`；`backend/cj_api/lio_transport.py:1-30, 392-470`；`deploy/hk/travel_runtime.py:124-160`。
7. 限制：需 `CJ_VARIFLIGHT_MCP_KEY` 且 `/control/travel-providers.json` 中 `flights_enabled` 或 `transport_enabled` 为 true（`travel_runtime.py:128-160`）；名单 G2C@01–99；每人每天合计 50 次（`variflight_tools.py:20`）。授权：M4.md 条目 14。

### 6. 欧洲央行 ECB 参考汇率（`www.ecb.europa.eu`）

1. 接入：服务端 HTTPS `GET /stats/eurofxref/eurofxref-daily.xml`，请求头只有 `Accept: application/xml`（`backend/cj_api/currency_tools.py:20-21, 33-45`）。公开数据，无鉴权。
2. 触发：App「汇率」调用本方 `/v1/tools/currency/rates`（`ios/.../LioCurrencyRelay.swift:25, 42`，请求体只有 `{"version":"CURRENCY.1"}`），服务端读取并缓存 ECB 数据。App 侧有构建开关 `G2CCurrencyEnabled`（`ios/App/Info.plist:15`）。
3. 字段：无任何用户数据、位置、标识（固定 GET）。ECB 只能看到香港服务器出口 IP。
4. 鉴权：无。
5. 缓存：缓存 ECB 快照（模块文档串「Read and cache the ECB's published euro reference rates」，`currency_tools.py:1`）；配额状态文件要求私有（`deploy/hk/currency_runtime.py:41`）。storage-registry：无条目（公开数据，影响小）。
6. 代码依据：`backend/cj_api/currency_tools.py:1-60`；`deploy/hk/currency_runtime.py:1-45`。代码里的 `http://www.ecb.int/...` 只是 XML 命名空间常量（`currency_tools.py:23`），不是网络请求。
7. 限制：「Closed-by-default」，需 `CJ_ECB_INTERNAL_SUBJECTS_JSON` 名单（`currency_runtime.py:1, 30`；`deploy/hk/configuration.py:59`）。授权：M4.md 条目 13。

### 7. 国家移民管理局英文公告页（`en.nia.gov.cn`）

1. 接入：服务端 HTTPS GET 固定页面 `https://en.nia.gov.cn/n147418/n147463/c183412/content.html`（免签/入境政策公告），DNS 解析后按 IP 钉住连接（`backend/fact/cj_fact/live_source.py:26-28, 60-110`；`backend/fact/cj_fact/https_transport.py:80-110`）。
2. 触发：Lio 工具 `fact`（公告事实源），`backend/cj_api/real_services.py:29, 806-827`。
3. 字段：只有固定 URL 与 `Host/Accept/Accept-Encoding/Connection` 头（`https_transport.py:105-108`），无用户数据、位置、标识。
4. 鉴权：无。
5. 记录：结果进入 Lio 工具结果（ToolEvidence 开启时保存原文，见 1.1）；budget 账本只记哈希。storage-registry：无条目。
6. 限制：同 Lio 管线（`CJ_M4_SYNTHETIC_ONLY=1`、合成主体）。授权：M4.md 条目 3「公开权威事实页」。
- 附注：M4.md 条目 8（Wikidata）在代码中**没有网络调用**；`backend/trip/cj_trip/rich_source.py:31` 只有来源类型标签 `wikidata`。

### 8. 旧 Supabase 新加坡项目（ref `sajkhvjpllldfyfryalx`，`aws-0-ap-southeast-1.pooler.supabase.com`）

结论先行：**代码仍保留完整的 Supabase 连接路径，是否真的在连，取决于服务器 `common.env` 中 `CJ_BETA_DB_TARGET` 的值——该值不在仓库，未核实。** 代码默认值是 `'supabase'`（`deploy/hk/configuration.py:135-139`），切到本机 PG 需显式设 `hk-local`（`deploy/hk/README.md:459-470` 说明为「已批准的 (b2) 切换」）。

1. 接入：PostgreSQL 协议（不是 HTTP），会话模式 pooler，`sslmode=verify-full` + CA 指纹钉扎（`backend/cj_api/supabase_test_database.py:1-31, 53-90`）。
2. 触发 / 角色：
   - API、worker 运行时数据库：`CJ_SUPABASE_RUNTIME_URI`（`deploy/hk/configuration.py:26-27, 296-300`）。`hk-local` 时，同名变量被改写为本机 Unix socket `/run/g2c-pg` 的连接串（`deploy/hk/local_postgres.py:80-92`；`supabase_test_database.py:31, 61-70`）——**变量名仍叫 SUPABASE，但目标已是本机**，登记表需注意别被名字误导。
   - 运维角色 migrate / recovery / rehearsal / backup / checkpoint：`CJ_SUPABASE_OPERATOR_URI`（`configuration.py:28-33`；`deploy/hk/checkpoint.py:66-73`——同一文件里既有本机 socket 分支 `decode_hk_socket_uri`，也有远程 `decode_uri` + `CJ_SUPABASE_CA_FILE` 分支）。
   - 清理：`CJ_SUPABASE_CLEANUP_URI`（`configuration.py:60, 422-457`；`backend/cj_api/supabase_cleanup.py`）。
   - 云端恢复演练 `deploy/hk/cloud_rehearsal.py:1, 299-304`（文档串「real Supabase recovery rehearsal」）——显式写 Supabase。
   - 冻结：`deploy/hk/local_postgres.py:48-77` `freeze_supabase` 冻结源库应用登录与默认读写，归档名 `b2-supabase-frozen`。
3. 字段：在 Supabase 目标下，**整个业务数据库**（消息、行程、记忆、用量等，即 storage-registry 的 `business` / `checkpoints` / `memory-derived` / `cleanup-control` 各表）都经此连接读写；在 `hk-local` 目标下，只有显式调用 Supabase 的运维脚本（冻结、云端演练、远程分支 checkpoint）才会连。
4. 鉴权：连接串内含角色密码，服务端 0600 secret 文件（`configuration.py:62-70` `load_secret_environment`）。
5. storage-registry：`business` 等存储条目描述的是数据本身，未单独标注「旧 Supabase 新加坡冻结副本」这一物理位置（`backend/storage-registry.json` 中无 `supabase` 字样，grep 结果）。
6. **JWKS**：`backend/auth/cj_auth/https_jwks_transport.py` 的 `HTTPSJWKSTransport` 只被 `backend/auth/tests/` 引用，生产代码无引用（git grep）；`backend/c2-preparation/resource-request.json:58` 中 `jwks_url: null`。香港后端签发者是本方 `ISSUER='https://local.g2c.invalid'`（`backend/cj_api/local_app.py:44`），由 worker 持有签名私钥 `CJ_BETA_SIGNING_PRIVATE_B64`（`configuration.py:27`；`deploy/hk/demo_login.py:1`）。→ **鉴权不调用 Supabase JWKS**。
7. **App 侧**：`ios/Modules/CJAuth` 依赖 `supabase-swift 2.55.4` 的 `Auth`（`ios/Modules/CJAuth/Package.swift:11, 18`），`CJShell/AccountHost.swift:5-6` 引入，但：默认 `AccountHost(shell:)` 用 `UnconfiguredSDKAdapter`（`AccountHost.swift:97-99`）；Supabase 适配器要求显式 `authURL/publicKey`，默认 fetch 直接抛 `notConnectedToInternet`，「No URL/key defaults」（`ios/Modules/CJAuth/Sources/CJAuthSupabase/SupabaseSDKAdapter.swift:5-18, 42-64`）；`ios/App` 中无 Supabase URL/Key。Beta App 登录走本方 `https://api-beta.go2china.space`（`ios/App/DemoBetaConfiguration.swift:11, 23, 34`）。→ **App 不连 Supabase**（SDK 被打进包但未配置）。
8. 授权：M4.md 条目 6（Supabase 测试项目补充操作）、条目 5（香港 ECS/OSS）。

### 9. 阿里云 OSS 香港（桶 `g2c-beta-backup`，`oss-cn-hongkong-internal.aliyuncs.com`）

1. 接入：服务端 SDK `alibabacloud_oss_v2`，区域 `cn-hongkong`，**内网端点** `https://oss-cn-hongkong-internal.aliyuncs.com`，签名 v4，禁止重定向（`deploy/hk/oss_backup.py:7, 12, 17-21`）。
2. 触发：每日备份 systemd 定时器 `g2c-beta-backup.timer` → `deploy/hk/daily-backup.sh` → `deploy/hk/backup.py`（「Daily checkpoint + original OSS object reconciliation」）；恢复 `deploy/hk/recovery.py` 下载。
3. 字段：对象键 `backups/<UTC时间戳>-<sha256>/database.dump`（≤64 MiB）与 `manifest.json`（≤1 MiB）（`oss_backup.py:24-27`）。`database.dump` 是**整库导出**，包含全部用户数据（对话原文、行程、记忆、账户等）。元数据 `sha256`。传输与存储：服务端加密 `server_side_encryption='AES256'`、ACL `private`、`forbid_overwrite`（`oss_backup.py:59-75`）；checkpoint 用 Ed25519 签名（`deploy/hk/checkpoint.py:34-44`），**未见客户端加密**（grep `checkpoint.py` 无 encrypt/AES 调用；结论为「未见」，非穷尽证明）。
4. 鉴权：RAM 用户 AccessKey，`OSS_ACCESS_KEY_ID / OSS_ACCESS_KEY_SECRET` 环境变量（`EnvironmentVariableCredentialsProvider`，`oss_backup.py:20`；`deploy/hk/configuration.py:32-33` backup 角色）。
5. storage-registry：未登记 OSS 备份副本的位置与保留期（`backend/storage-registry.json` 无 `oss` 字样）；保留/删除规则需另查 `deploy/hk/oss_quota.py`（**未核实**）。
6. 授权：M4.md 条目 5（OSS `g2c-beta-backup` 香港私有、RAM 用户 `g2c-backup`）。

### 10. 部署与运维出站

| 目标 | 方式 | 发出内容 | 依据 | 备注 |
|---|---|---|---|---|
| GitHub API `api.github.com/repos/<REPOSITORY>/…` | 服务器上的发布脚本 `urlopen`，无 token | 只读请求仓库路径（CI 结果、PR 审查等发布门禁证据），不发用户数据 | `deploy/hk/application_release.py:213`；`deploy/hk/application_release_host.py:218-229` | 运维元数据，无用户数据 |
| GitHub Actions 托管 runner → `https://api-beta.go2china.space/health/live`、`/health/ready` | 工作流 `hk-readiness.yml` 调 `deploy/hk/readiness_monitor.py` | 只 GET 两个健康检查路由，UA `G2C-readiness-monitor/1`，不鉴权（`readiness_monitor.py:1, 9-10, 33-37`） | `deploy/hk/MONITORING.md:8-21` | 目标是本方域名；GitHub 可见结果（状态码/时延）。需仓库变量 `HK_READINESS_MONITOR_ENABLED=true` 才启用，2027-01-01 后跳过 |
| Let's Encrypt ACME `acme-v02.api.letsencrypt.org` | Caddy 自动签证书 | 域名 `api-beta.go2china.space`、ACME 账户 | `deploy/hk/Caddyfile:10-11` | 不含用户数据；Caddyfile 全文未配置 ACME 联系邮箱，也无 `log` 指令（Caddy 默认不写访问日志） |
| Docker CE 软件源 `download.docker.com`、Debian 源 `deb.debian.org` | 主机准备与镜像构建 | 软件包下载 | `deploy/hk/host-prepare.sh:34, 44`；`deploy/Dockerfile:2` | 构建期，无用户数据 |
| 本机健康检查 `127.0.0.1:8765` | 容器内 | — | `deploy/hk/healthcheck.py:4`；`deploy/healthcheck.py:4` | 非外部 |
| 告警 | 代码中告警为写 stderr 的 `ALERT …` 行（如 `translation_relay.py:266`、`taxi_runtime.py:61`） | — | — | **未发现**任何外部告警渠道（邮件/IM/Webhook/Sentry），grep `smtp`、`webhook`、`feishu`、`dingtalk`、`sentry` 在 deploy/backend 代码中无命中 |
| `169.254.169.254` | — | — | 只出现在测试与 SSRF 拒绝清单（`backend/fact/cj_fact/local_source.py:72` 等） | **不是**出站调用 |

---

**App 侧（`ios/**`）**

### 11. App 的 URLSession：只连本方后端

- 所有非测试 URLSession 客户端（`CJMessageHTTP/Transport.swift:638-655`、`CJRunClient/RunCancellationTransport.swift:55-63`、`CJManualPreviewClient/ScopedTransport.swift:23-32`、`LioCurrencyRelay.swift:100-106`、`LioHotelOffers.swift:513-519`、`LioMenuOrderRelay.swift:219`、`DemoInviteClient.swift:22-54` 等）都用注入的 `baseURL`，Beta 固定为 `https://api-beta.go2china.space`（`ios/App/DemoBetaConfiguration.swift:11`），均为 ephemeral 配置并拦截重定向。
- 在 `ios/**/*.swift`（不含测试/验收/Demo）中未发现指向第三方主机的 URLSession 请求。`restapi.amap.com` 在 App 中只作为**校验/展示白名单字符串**出现（`CJMessageHTTP/LioPublicDisplay.swift:8-10`、`CJTripClient/PlaceResultV1.swift:242`），不是请求。
- 「附近」结果里的高德图片 URL 会被解析（`LioNearbyRelay.swift:109-130, 196, 223-228`，限 `*.autonavi.com`/`*.amap.com`），但 grep 未发现视图里使用 `.photo` 或 `AsyncImage` 加载它——**判断为未加载**（未在真机验证）。
- 「Supabase」：见第 8 节第 7 点，SDK 打包但未配置、不联网。

### 12. 高德 iOS 地图 SDK（MAMapKit / AMapFoundationKit）

1. 接入：App SDK，地图瓦片等由 SDK 自行联网（主机由 SDK 决定，**未核实**）。
2. 触发：行程地点地图 `TripPlaceMapView` 的「显示高德地图」，需用户点「同意并加载高德地图」（`ios/Modules/CJShell/Sources/CJShell/TripPlaceMapView.swift:39-58`）。
3. 发出：界面文案称「高德会处理查看区域及设备、网络信息…不申请你的位置」（`TripPlaceMapView.swift:44`）。代码设置 `showsUserLocation=false`、`analysisAgree=false`、`enableHTTPS=true`、隐私弹窗已展示/已同意（`AMapRecordedPlaceMap.swift:32-45`）。SDK 实际上报的设备信息字段**未核实**（闭源 SDK）。
4. 鉴权：**iOS 平台 Key 在 App 包内**（`AMapLocalKey.plist`，按 Bundle ID 校验，`AMapRecordedPlaceMap.swift:17-20`；`LocalAMapConfiguration.swift`）。
5. **开关：只在 `DEBUG && G2C_AMAP_LOCAL && canImport(MAMapKit) && 真机` 时编译**（`AMapRecordedPlaceMap.swift:1`；`TripPlaceMapView.swift:46`）。SDK 不在 Swift Package 依赖里，由 `ios/App/Acceptance/prepare_m4_amap.py` 本地注入。→ 普通 Release/TestFlight 构建**不包含**高德 SDK（据编译条件判断；TestFlight 构建是否带 `G2C_AMAP_LOCAL` **未核实**）。授权：M4.md 条目 1、条目 12（SDK 进入内部 TestFlight、Key 可随 App 分发）。

### 13. Apple MapKit / Apple 地图

- Ride 驾车预览（[M4 条目 21](../authorizations/M4.md)，仅限 102 原内部组）。每次预览前向旅客说明接收方与两端坐标，手动选点也须确认。选择当前位置还须另获定位许可。拒绝时不向 Apple 请求路线，仍可手动叫车。换点、会话失效或关闭预览后，原选择不能用于下次请求。
- `LioTaxiView.swift` 和 `LioRidePreview.swift` 核对当前会话与端点，`LioRideMap.swift` 用两个坐标构建 `MKMapItem`，调用 `MKDirections.calculate()`，交通方式为驾车。App 用返回的折线、预计时长和距离展示路线。这个请求从设备交给 Apple，不经过香港服务端，不新增服务端缓存或账本。关闭预览不能撤回已发送坐标。系统额外采集与 Apple 保留期限未核实。

- MapKit 视图：`LioItineraryTimelineView`、`LioRouteMap`、`LioTripsView`、`LioNearbyView`、`TripPlaceMapView`（`import MapKit`，grep 结果）。文案：「查看地图会向 Apple 发送查看区域，不申请你的位置」（`TripPlaceMapView.swift:44`）。发出：地图可视区域（由 MapKit 决定）。
- 打开 Apple 地图 App/网页：
  - 附近导航：`https://maps.apple.com/?daddr=<POI 纬度,经度>&q=<地名>`（`LioNearbyView.swift:401-415`）——**目的地 POI 坐标**，不含当前位置；
  - 地铁站导航：`?q=<城市+站名>`，无坐标（`LioMetroMap.swift:312-320`）；
  - 使领馆：`MKMapItem.openInMaps()` 用使领馆坐标，或 `?q=<名称 地址>`（`LioLocalSupportView.swift:340-358`）。
- 无鉴权。App 内无请求日志。

### 14. 高德地图 App 深链 `iosamap://`

- 附近导航 `iosamap://path?sourceApplication=Go2China&dlat=<POI纬度>&dlon=<POI经度>&dname=<地名>&dev=0&t=0`（`LioNearbyView.swift:404-407`）——终点 POI 坐标；起点由高德 App 自行定位，**不由本 App 传出当前位置**。
- 地铁站 `iosamap://poi?sourceApplication=Go2China&name=<城市+站名>&dev=0`（`LioMetroMap.swift:314-316`）。
- 注意 `Info.plist` 的 `LSApplicationQueriesSchemes` 只登记了 `OneTravel`（`ios/App/Info.plist:27`），代码对 `iosamap` 直接 `open` 并以返回值判断，不做 `canOpenURL` 探测。

### 15. 滴滴 App / 网页链接

- 见第 3 节：`v.didi.cn` 链接含起终点 GCJ-02 坐标（起点可能是设备 GPS），App 仅在 `canOpenURL("OneTravel://")` 为真时打开（`LioTaxiEntry.swift:20-25`）；否则打开 App Store 滴滴页 `apps.apple.com/app/id554499054`（`LioTaxiEntry.swift:26-27`）。

### 16. Trip.com（链接跳转）

1. 酒店：服务端生成 `https://www.trip.com/hotels/list?cityId=…&searchWord=<酒店名>&checkin=<日期>&checkout=<日期>&crn=1&adult=<人数>&curr=CNY&locale=en-US`，或首页 `https://www.trip.com/hotels/`（`backend/cj_api/lio_hotel_search.py:64-65, 144-159`）；存进进程内 `HandoffStore`（不透明句柄，24 小时、≤10000 条，重启即失，`lio_hotel_search.py:161-195`），App 打开 `https://api-beta.go2china.space/v1/tools/hotel/out/<handle>`，香港服务器 302 跳转到 Trip.com（`deploy/hk/hotel_relay.py:109-126`；App `LioHotelOffers.swift:271, 537`）。Trip.com 收到：城市、酒店名、**入住/离店日期、成人数**，以及用户浏览器自身的 IP/Cookie。无本方用户标识，**无联盟 ID**（文档串「without an affiliate ID until JT hands over the Trip.com credentials」，`lio_hotel_search.py:4-5, 148-150`）。
2. 火车/航班：`https://www.trip.com/trains/china/route/<城市>-to-<城市>/`、`https://www.trip.com/flights/showfarefirst?dcity=…&acity=…&ddate=<日期>&triptype=ow&class=y&quantity=1`（`backend/cj_api/lio_transport.py:376-389`），经 `wrap_link`（默认原样，`lio_transport.py:421-422`）返回 App。发出：城市代码、**出行日期**。
3. 景点：`https://www.trip.com/things-to-do/list?keyword=<景点英文名>`（App 端静态拼接，`LioAttractionBookingPartner.swift:36-49`），关键词来自内置表，不含用户输入。
4. 授权：M4.md 条目 11（Trip.com 联盟，酒店链接）。`affiliateLinks` App 端景点为 `false`（`LioAttractionBookingPartner.swift:20`）；酒店由服务端回包 `affiliate_links` 决定，缺省按 `true` 显示披露（`LioHotelOffers.swift:346, 423`）——与「暂无联盟 ID」并存，属文案/开关口径差异，**未核实**服务端实际回填值。

### 17. Klook（链接跳转）

- `https://www.klook.com/search/result/?query=<景点英文名>`（`LioAttractionBookingPartner.swift:42`），与 Trip.com 景点链接同一逻辑：关键词来自内置表，无用户数据、无联盟参数。只有服务端/App 的静态链接，**没有任何 Klook API/Data Feed 调用**。授权：M4.md 条目 17。

### 18. 12306（链接跳转）

- `https://www.12306.cn/en/index.html`（服务端，`lio_transport.py:379`）与 App 端 `https://www.12306.cn/index/` / `/en/index.html`（`ios/.../LioTransport.swift:449`）。纯首页链接，不带任何参数。

### 19. 其他静态外链（无用户数据）

- 景点官方预约站（故宫 `ticket.dpm.org.cn`、上博 `reservation.shanghaimuseum.net`、八达岭、慕田峪、熊猫基地、陕历博等）、政府/新闻页（`english.beijing.gov.cn`、`s.nia.gov.cn/ArrivalCardFillingPC/` 入境卡、`www.gd.gov.cn` 等）、微信/财付通帮助页（`LioPaymentGuide.swift:33`）、高德隐私政策 `lbs.amap.com/pages/privacy/`、Apple 地图法律页、使领馆目录（`bmeia.gv.at` 等）。均为 SwiftUI `Link` 打开的固定 URL，不附加用户参数（grep 汇总结果；逐条未逐行核对）。

### 20. 系统框架

- **CoreLocation**：见下节。
- **麦克风 / 相机 / 相册**：用于翻译与点餐（`ios/App/Info.plist:64-66`）；录音/图片只发往本方后端，再由后端转 DashScope（第 1.2、1.3 节）。
- **Speech / Vision 框架：未使用**（grep `import Speech|import Vision|SFSpeechRecognizer|VNRecognizeText` 无命中）；识别全部在服务端（DashScope）。
- **AVFoundation**：录音、播放 TTS（`LioRelayVoiceInput.swift`、`LioSpokenPreviewButton.swift`、`LioTranslationPCM.swift` 等），本地处理。

---

**定位字段去向逐跳细节**（结论见正文第 2 节）

### A. App 是否读取设备定位

- **是，只有一处**：`ios/Modules/CJShell/Sources/CJLioUser/LioTaxiPickupLocation.swift`。`CLLocationManager.requestWhenInUseAuthorization()` + 一次性 `requestLocation()`，12 秒超时，拿到后立即 `stopUpdatingLocation`（`LioTaxiPickupLocation.swift:15-31, 57-76`）。产出 `LioTaxiPlace(nameZH:"当前位置", coordinate: WGS-84 原始经纬度)`，**不降精度**（`:41-46`）。
- 全仓 `CLLocationManager` 只此一处（grep `CLLocationManager|requestLocation|startUpdatingLocation`）。高德 SDK `showsUserLocation=false`（`AMapRecordedPlaceMap.swift:45`），MapKit：只有「附近」地图用了 `UserAnnotation()`（`LioNearbyView.swift:159`），即在 Apple 地图上画出用户当前位置——由系统 MapKit 本地使用定位权限绘制；Apple 是否因此收到位置属系统行为，**未核实**。其他 MapKit 视图未见 `showsUserLocation`/`UserAnnotation`。
- 权限说明 `NSLocationWhenInUseUsageDescription` 只写了「打开打车时使用你的位置设置起点」（`ios/App/Info.plist:61`），**但「附近」也会调用同一定位**（见 C2）——文案与实际用途不一致，值得登记表标注。
- `PrivacyInfo.xcprivacy` 申报的数据类型只有 UserID、DeviceID、OtherUserContent、CustomerSupport，**没有 PreciseLocation / CoarseLocation**（`ios/App/PrivacyInfo.xcprivacy`，grep 结果）——与「设备精确坐标上传到本方服务器再转给高德/滴滴」的事实不一致，需人工复核。

### B. 两个调用方

| 调用方 | 代码 | 用途 |
|---|---|---|
| 打车 | `LioTaxiEntry.swift:13-16` `currentPickup` | 起点「当前位置」；也作为地点搜索偏置 `near`（`LioTaxiView.swift:94, 483-484`） |
| 附近 | `LioNearbyView.swift:15-19` `currentLocation` | 周边搜索中心 / 逆地理「我在哪」 |

其余功能（Lio 对话/规划、酒店、路书、地铁周边、交通、天气、翻译、点餐）**都不读设备定位**：酒店只发城市+地标文字（`LioHotelOffers.swift:277-291`）；地铁周边只发 `city_id+station_id`（`backend/cj_api/metro_nearby.py:4-5`）；天气路由 App 未调用。

### C. 坐标流向（逐跳）

#### C1. 打车

- Ride 驾车路线预览由 App 单独调用 Apple MapKit。经用户逐次确认发送起终点坐标，含手动选点。见附录 13。
- 估价和叫车链接沿用香港与滴滴链路。
1. App → 香港 `/v1/tools/taxi/estimate`、`/v1/tools/taxi/link`：`origin{lat,lng,coordinate_system:"WGS-84"}`；`/v1/tools/taxi/search`：`near`（当城市匹配时）（`LioTaxiWire.swift:74, 117-127`；`backend/cj_api/taxi_tools.py:98-122, 147-152`）。
2. 香港服务端：WGS-84→GCJ-02 本地转换，格式化 6 位小数，检查在中国大陆内（`taxi_tools.py:252-261`）；**不落盘**（`PluginCalls` 只计次数，`plugin_tools.py:33-56`；访问日志不记 body/query，`deploy/hk/access_log.py:1-15`）。
3. 香港 → 滴滴 MCP：`maps_regeocode{location}`、`taxi_estimate{from_lat,from_lng,…,from_name}`、`taxi_generate_ride_app_link{from_lat,…}`、`maps_textsearch{location}`（`taxi_tools.py:356-415`）。
4. 滴滴返回的 `v.didi.cn` 链接 `slat/slng` 即该坐标；App 交给系统打开滴滴 App（`LioTaxiEntry.swift:20-25`）。
5. 本地存储：「最近地点」只记录用户选的**目的地**（`LioTaxiView.swift:96-102`、`LioTaxiPlaces.swift:96-110`），不存当前位置。
6. 英译：滴滴返回的 POI 名/地址（不是坐标）→ 翻译中继 → DashScope（`taxi_tools.py:301-345`）。

#### C2. 附近（设备 GPS → 香港 → 高德）
1. App → 香港 `/v1/tools/nearby/search`、`/v1/tools/nearby/reverse`：`center{lat,lng,coordinate_system:"WGS-84"}`（`LioNearbyRelay.swift:59-74, 270-274`）。
2. 香港 → 高德 `/v3/assistant/coordinate/convert?locations=<lng,lat 6 位>&coordsys=gps`，再 `/v5/place/around?location=…` 或 `/v3/geocode/regeo?location=…`（`backend/cj_api/nearby_tools.py:206-270`）。
3. 服务端进程内缓存 60 秒/32 条，键含精确坐标（`nearby_tools.py:218-262`）；计量账本无坐标（`nearby_budget.py:38-67`）。
4. 之后导航：App 只把**目的地 POI 坐标**放进 `iosamap://path` / `maps.apple.com?daddr=`（`LioNearbyView.swift:401-415`），不带当前位置。

#### C3. 未发现的流向
- **百炼 / 任何模型**：未发现设备坐标进入模型请求。Lio 对话管线不接触 CoreLocation；路书模型只收地点名/营业时间/地铁站（`lio_roadbook.py:255-258`）；点餐模型只收菜单文字（`lio_menu.py:7-8`）；翻译只收用户主动提交的文字/语音/图片（图片已去 EXIF，见 1.2）。
- **Trip.com / Klook / 12306 / 飞常准 / 和风 / ECB**：不收设备坐标。
- 唯一需要注意的「间接位置」：用户在对话、翻译、搜索框里**自己输入**的地址/地名，会原文发给百炼（对话、翻译）、滴滴（打车搜索词）、高德（酒店 `near` 地标、Lio 检索词）。

（C3 已完整，以上为定位专节全部内容。）

---

### 21. Airalo（eSIM）——代码里**无出站**

- `backend/**`、`deploy/**`：无任何 Airalo/Impact 主机、密钥变量或路由（`git grep -i airalo` 只命中 iOS 一个文件）。
- `ios/Modules/CJShell/Sources/CJLioUser/LioESIMPreviewView.swift`：静态「上网卡」预览页，点「在 Airalo 查看」只弹出提示「示例套餐没有购买链接」（`:64-70, 93`），**不打开任何 URL、不发请求**。
- 结论：M4.md 条目 16 已批准但未实现；当前不向 Airalo 发送任何数据。

### 22. Vercel（官网托管与表单函数）

1. 接入：官网 `web/` 部署在 Vercel；`/api/early-access`、`/api/service-request`（#1862，开关默认关）是 Vercel 函数。
2. 触发：访问官网；提交「抢先体验」申请；（开放后）提交官网服务请求。
3. 收到：平台层面的访问信息（IP、路径、时间等，由 Vercel 记录）；函数收到的表单全部字段。我们的函数代码转发时不保存原文，`early-access.js` 只在失败时记「Jotform rejected / request failed」和状态码，`service-request.js` 只记「delivery failed」。
4. 区域：`web/vercel.json` 目前没有 `regions`，函数按 Vercel 默认区域运行；统筹 2026-11-26 决定把 `/api/*` 固定到香港 `hkg1`（#1872，CI 评测线）。落实后本节改为现状。
5. 角色：代我们托管（受托）。数据处理条款【待核对】。

### 23. Jotform（抢先体验申请）

1. 接入：Vercel 函数 `web/api/early-access.js` 用 Jotform 官方 API 提交，访客只与 go2china.space 通信（`:2-4`）。环境变量 `JOTFORM_API_KEY`（必需）、`JOTFORM_FORM_ID`（可选）、`JOTFORM_API_BASE`（可选）在 Vercel（`:7-9, 135-145`）。主机默认 `https://api.jotform.com`，可配 `eu-api.jotform.com` 或 `hipaa-api.jotform.com`（`:13-14, 140`）；实际配置在 Vercel 环境变量，仓库看不到。
2. 发出字段（`:19, 26, 36-65`）：称呼（≤100）、邮箱（≤254）、得知渠道、所在国家（≤80）、计划出行时间、目的地（多选 + 自填 ≤80）、需求（多选）、备注（≤1000）。防滥用同 `service-request.js`：蜜罐 `website`、最短 2.5 秒（`:28, 69-70`）。
3. 区域与出境：Vercel 未设置 `JOTFORM_API_BASE`，使用默认主机 `api.jotform.com`（美国数据中心），申请内容（含称呼、邮箱）传到美国（JT 2026-11-26 在 Vercel 后台核对，统筹转达）。
4. 角色：代我们保存和管理申请（受托）。
5. 日志（`early-access.js`）：只在失败时记「Jotform rejected the submission」及状态码、「Jotform request failed」，以及两条配置错误（未设密钥、主机无效），都不含用户数据。
6. 保存：在 Jotform 账号里；收集后 12 个月删除（统筹 2026-11-26 按 JT 预授权决定，见隐私政策 1.0 定稿口径），删除在 Jotform 后台执行。
7. 状态：**线上在用**。首版登记表遗漏，2026-11-26 补入。

### 24. Spacemail（hello@go2china.space）

1. 接入：域名 `go2china.space` 的 MX 为 `mx1.spacemail.com`、`mx2.spacemail.com`，SPF 为 `include:spf.spacemail.com`（2026-11-26 DNS 查询）。JT 2026-11-26 定回复客户用 `hello@go2china.space`。
2. 内容：用户来信与人工回复；官网服务请求开放后，回复里会有时间、地点、电话（PIPIA 增补第 13 节）。
3. 区域：服务商位于美国，邮件可能存储在中国境外；具体存储区域【待 JT 在 Spacemail 后台确认】。
4. 保存：形成服务的，服务完成后 12 个月删除；未形成服务的询问，最后一次往来后 6 个月删除（统筹 2026-11-26 决定）。

### 25. Anthropic（错误分析，#2649）

1. 接入：不是服务端调用。运维线在香港主机上只读导出一批对话，在香港完成去标识，再把导出文件传到工作人员的电脑，由电脑上的 Claude 会话阅读；Claude 经 `api.anthropic.com` 处理这些文字。所以数据路径是：香港 → 工作人员电脑（中国大陆）→ Anthropic（美国）。JT 2026-12-09 确认电脑在中国大陆（答复「1A」），所以最后一段是从中国大陆向美国提供，隐私政策 1.3 第 6 节已照实写。
2. 发出内容：只取旅客发的文字和 Lio 的回答，不取回答输入里的 `Stored memory data` 段，也就是已记住的记忆。在香港主机上用 `cj_trace.redact` 去标识，只处理常见格式：
   - 邮箱；8 位以上、不带括号的电话号码；证件号；Luhn 校验通过的银行卡号；`sk-` 和 Bearer 密钥。这些换成占位词。
   - 词表认得出的健康句子，以及「我/我们是…」这类自述宗教的句子，整句替换。
   - JSON 里的坐标保留 2 位小数；文本里只认「数,数」写法的坐标。
   - JSON 里 `home_address`、`street_address`、`residential_address` 三个住址键的值换成占位词。
   - 账号和对话 id 由导出脚本换成批次内编号，对照表导出后立即删除，不随导出文件离开香港。

   认不出的内容会原样出境：人名、自由文本里的住址和酒店名、短号或带括号的电话、换了说法的健康和宗教信息、Lio 回答里的「你是…」。隐私政策 1.3 第 3 节已照实写明。
3. 抽样与排除：方案 C（JT 2026-12-09）。排除停用的对话、清过历史的旧代、已擦除的输入、做过记忆暂停、撤回或擦除的账号，以及没有在 App 内单独同意、已撤回同意、或同意的不是当前同意文案版本的账号。只从同意了当前同意文案版本的账号里抽样（总控 reminders 346：按同意文案版本，不按政策版本。政策第 3、5、6 节里弹窗照写的内容一改，同意文案版本必须一起升，否则旧的同意继续有效；与弹窗无关的修订不升）；弹窗对所有账号都弹；内部账号一样，JT 本人的账号也要先点一次同意（总控 reminders 343）。
4. 区域与出境：美国。依据见隐私政策 1.3 第 6 节：开读前在 App 内弹一次单独同意（JT 答复「3A」），同意时告知（与隐私政策第 6 节同一份清单，弹窗文案照写）：Anthropic 的名称、所在国家、联系方式（privacy@anthropic.com）；我们的目的和方式；Anthropic 自己的处理目的和方式（按其隐私政策摘要，开读当天再核一次）；信息种类；向 Anthropic 行使权利的方式；可能含程序认不出的敏感信息、非必需及对个人的影响。不同意的账号不读；只读同意之后的对话。所用 Claude 账号是个人账号（Pro/Max，JT 答复「2C」），所以 Anthropic 按其个人用户条款自行处理，不是受托人；隐私政策第 5 节已照此写，不写「代我们」。账号里的「用于改进模型」已关闭（JT 2026-12-09 原话「已关」，协助线转达）；以后如果重新打开，就停止开读。只用这一个账号阅读：开读当天在 Claude Code 里用 `/status` 确认登录的是这个账号（不是别的账号或 API key），并到网页端隐私设置确认开关仍是关的；换账号或增加阅读人员，要先确认那个账号也关了，并重新核对条款。阅读会话里不要对回复点赞或点踩：按 Anthropic 隐私政策，反馈会连同整段对话保存，并且即使关闭了训练选项，仍可能用于改进模型。
5. 保存：导出文件放在仓库外、**不会同步到云端的目录**（不放 `~/Documents`、`~/Desktop` 等开着 iCloud 同步的位置，否则多了政策里没写的接收方 Apple，也多一份不受 30 天约束的副本），权限 0600；Time Machine 等备份排除这个目录。读完、出表后删除，最长 30 天。删除范围包括这台电脑上 Claude Code 的会话记录（`~/.claude/projects` 下对应会话的文件）、工具输出缓存和 scratchpad。仓库里只放失败类型统计和改写成虚构内容的回归题。Anthropic 一侧的保存期限由 Anthropic 确定。
6. 状态：**未开始**。开读要以下条件都满足：
   - 隐私政策 1.3 经 JT 批准并上线（已满足：1.3 的内容已在官网，2026-12-10 读回 1.5 时核对）；
   - 已按第 11 节提示外部测试者；
   - App 内的单独同意弹窗已上线（A1 做 App 端，复用现有单独同意机制），只读同意了当前同意文案版本的账号；
   - #2722 已合并；
   - JT 已关闭第 4 条的「用于改进模型」（已满足：2026-12-09「已关」）；Anthropic 个人用户条款允许这种用途（已核对，附条件：2026-12-09 按消费者条款 2025-10-08 版，没有禁止商业用途，输入权利由单独同意满足；但条款第 3 节第 1 项禁止违法使用，和出境机制的结论相连，见 PIPIA #2784 第 10 节；律师 B-8 再确认，条款变了就重新核对；开读当天确认账号没有被并入别人的企业账户）；
   - PIPIA 增补完成（第 0 节第 3 条；#2784，总控定为不跳过）（已满足：#2786 于 2026-12-09 合并，JT 原话「批准，接受」，含第 11 节第 6 项）；
   - 存放就绪（PIPIA 第 11 节第 4 项、第 13 节第 7 项）：JT 本机的加密磁盘映像已建好，密码不在钥匙串里，所在目录已排除出 Time Machine；处理记录仓库 `JTCAO515/g2c-compliance` 按“只追加”执行，由本机 pre-push 钩子和每批开始前的祖先核对代替分支保护（总控 reminders 425）；
   - 正式登录账号（`cj_signin_pool` 里有记录的）先不读，#2816 的修复（PR #2841）合并、总控通知后按 PIPIA 第 13 节第 8 项放开（总控 reminders 421/423）。
