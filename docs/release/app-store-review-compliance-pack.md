# App Store 正式提审专项合规过检手册（Issue #3649）

- **关联票据**：`JTCAO515/G2C#3649`（M5 公开发售准备 · P0）
- **适用产品**：Go2China iOS App（`space.go2china.app`，开发者主体：**广州创竞科技有限公司 / Guangzhou Chuangjing Technology Co., Ltd.**）
- **事实依据基线**：
  - 隐私政策 **1.8**（`docs/privacy/privacy-policy.md`，2026-12-21）
  - 出站数据流登记表（`docs/privacy/outbound-dataflow.md`）
  - 本机数据清理对照表（`docs/privacy/on-device-cleanup.md`）
  - iOS 隐私清单（`ios/App/PrivacyInfo.xcprivacy`）与 `ios/CJProbeApp.xcodeproj/project.pbxproj`
  - 服务端清理与撤销代码（`backend/cj_api/account_cleanup_routes.py`、`backend/auth/cj_auth/apple_revocation.py`、`backend/storage-registry.json`）
  - 服务端安全与红线拦截（`backend/cj_api/lio_safety_first.py`、`backend/cj_api/lio_safety_gate.py`）
  - 阿里云邮件推送客户端（`backend/auth/cj_auth/directmail.py`）
  - 客户端生成式 AI 举报与免责模块（`ios/Modules/CJShell/Sources/CJLioUser/Compliance/LioAIContentReport.swift`、`LioAIContentReportSheet.swift`）
- **状态说明**：本手册用于 App Store Connect 正式提审核对与执行。凡标注 **`[待 JT 实测/填表]`** 的项，须由 JT 在真机、生产后台、App Store Connect 或阿里云控制台实证回填并留存凭证；本文件不含任何真实账号密码、密钥或用户数据。

---

## §1 App Privacy Nutrition Labels ↔ 隐私政策 1.8 逐项对齐表

### 1.1 总览声明

| App Store Connect 字段 | 应填值 | 代码 / 政策依据 |
|---|---|---|
| **Data Used to Track You（用于追踪你的数据）** | **None（无 / 不勾选任何项）** | `ios/App/PrivacyInfo.xcprivacy`: `NSPrivacyTracking = false`, `NSPrivacyTrackingDomains = []`；隐私政策 1.8 §3「我们不出售你的个人信息，也不用于广告」 |
| **Do you collect data from this app?** | **Yes** | 见下表 1.2 逐项明细 |
| **Privacy Policy URL** | `https://go2china.space/privacy` | `PrivacySummary.policyURL`；与 `docs/privacy/privacy-policy.md` 同源 |
| **Support URL / Email** | `hello@go2china.space`（页面 `https://go2china.space`） | 隐私政策 1.8 §1、§8 |

> [!NOTE]
> **工程构建配置已补齐（#3649 C1）**：
> `ios/CJProbeApp.xcodeproj/project.pbxproj` 第 23 行（`000000000000000000000017`，`CJProbeApp` `Production`）现已补齐与提审一致的资源与 Info.plist 预编译配置：
> 1. `EXCLUDED_SOURCE_FILE_NAMES = "AppIcon*.png";`（不再排除 `PrivacyInfo.xcprivacy` 与 `BetaAssets.xcassets`，并设置 `ASSETCATALOG_COMPILER_APPICON_NAME = AppIcon;`）；
> 2. 新增 `INFOPLIST_PREPROCESSOR_DEFINITIONS = "$(inherited) G2C_DEMO_BETA_PLIST=1"`、`G2C_GOOGLE_IOS_CLIENT`、`MARKETING_VERSION = 0.1.0`、`CURRENT_PROJECT_VERSION = 2` 与 `"CODE_SIGN_ENTITLEMENTS[sdk=iphoneos*]" = App/Beta.entitlements`（确保 `ITSAppUsesNonExemptEncryption=false`、`NSSupportsLiveActivities=true` 与全部权限用途描述编入 `Production` 包）；
> 3. `G2CWidgets` 的 `Production` 配置（`000000000000000000000213`）同步补齐 `"CODE_SIGN_ENTITLEMENTS[sdk=iphoneos*]" = Widgets/G2CWidgets.entitlements`（`group.g2c.offline`），与 `Beta` 对齐。
> 注：Swift 编译宏 `-D G2C_DEMO_BETA` 仍仅在 `Beta` 配置定义，TestFlight 归档（Build 107）继续使用 `G2CBeta` / `Beta`。

### 1.2 逐项 Nutrition Labels 对齐矩阵

| Apple Data Type 分类 | Apple 子项 | `PrivacyInfo.xcprivacy` 现状 | 隐私政策 1.8 对应条款 | Linked to You | Used to Track You | ASC 勾选 Purpose | 核对结论与待办 |
|---|---|---|---|---|---|---|---|
| **Contact Info** | **Email Address** | 已声明（`NSPrivacyCollectedDataTypeEmailAddress`） | §3「账号 / 登录方式」：仅保存加密摘要用于登录与发验证码；邮箱+密码及用户来信 `hello@go2china.space` | **Yes** | No | App Functionality | 一致（注：仅在允许用户邮箱登录/注册的构建下适用） |
| **Contact Info** | **Name** | 已声明（`NSPrivacyCollectedDataTypeName`） | §3「设置资料」：称呼（display name，必填，随账号保存于香港） | **Yes** | No | App Functionality | **`[已对齐 ASC Published · #3649 C1]`** |
| **Location** | **Precise Location** | 已声明（`NSPrivacyCollectedDataTypePreciseLocation`） | §4「位置」：打车选「当前位置」发送精确上车点至香港→滴滴；驾车路线预览直接发两端坐标至 Apple Maps | **Yes** | No | App Functionality | **`[已对齐 ASC Published]`**（`Info.plist` `NSLocationWhenInUseUsageDescription` 已覆盖打车和附近） |
| **Location** | **Coarse Location** | 已声明（`NSPrivacyCollectedDataTypeCoarseLocation`） | §4「附近和『我在哪』」：降到约 100 m 精度发给高德 | **Yes** | No | App Functionality | **`[已对齐 ASC Published · #3649 C1]`** |
| **User Content** | **Photos or Videos** | 已声明（`NSPrivacyCollectedDataTypePhotosorVideos`） | §3「翻译 / 点餐」：上传前剥离 EXIF/GPS；菜单照片服务器不落盘 | **Yes** | No | App Functionality | 一致 |
| **User Content** | **Audio Data** | 已声明（`NSPrivacyCollectedDataTypeAudioData`） | §3「翻译」：语音翻译录音（≤60s） | **Yes** | No | App Functionality | 一致 |
| **User Content** | **Customer Support** | 已声明（`NSPrivacyCollectedDataTypeCustomerSupport`） | §3「问题反馈」：反馈内容、提问编号、补充说明（`POST /v1/feedback`）及后续 AI 举报说明 | **Yes** | No | App Functionality | 一致（新增 `LioAIContentReport` 同样归入此项） |
| **User Content** | **Other User Content** | 已声明（`NSPrivacyCollectedDataTypeOtherUserContent`） | §3「和 Lio 对话、规划行程 / 记忆 / 翻译文字 / 提醒静音类别」 | **Yes** | No | App Functionality, Product Personalization | 一致（`Product Personalization` 对应「记忆」功能） |
| **Search History** | **Search History** | 已声明（`NSPrivacyCollectedDataTypeSearchHistory`） | §3「打车 / 其他工具」：搜索词、城市、地点名、酒店地标、航班/火车号 | **Yes** | No | App Functionality | 一致 |
| **Identifiers** | **User ID** | 已声明（`NSPrivacyCollectedDataTypeUserID`） | §3「账号」：账号编号、加密摘要、登录方式绑定标识 | **Yes** | No | App Functionality | 一致 |
| **Identifiers** | **Device ID** | 已声明（`NSPrivacyCollectedDataTypeDeviceID`） | 清理绑定与设备注册（`CLEANUP-DEVICE@1..@4` `device_id`） | **Yes** | No | App Functionality | 一致 |
| **Usage Data** | **Other Usage Data** | 已声明（`NSPrivacyCollectedDataTypeOtherUsageData`） | §3「用量与诊断」：用量计数、额度控制 | **Yes** | No | App Functionality | 一致；若线上开启对话审阅抽样（`G2CChatReviewConsentEnabled`），同步评估是否增勾 `Product Interaction` / `Analytics` |
| **Diagnostics** | **Other Diagnostic Data** | 已声明（`NSPrivacyCollectedDataTypeOtherDiagnosticData`） | §3「用量与诊断」：错误记录与排查故障（不含正文/密钥） | **Yes** | No | App Functionality | 一致（`Crash Data` 若未接入第三方崩溃 SDK，仅依赖 Apple TestFlight/Xcode Organizer 系统报表，按 Apple 规则可不勾选） |
| **Sensitive Info** | **Sensitive Info** | 已声明（`NSPrivacyCollectedDataTypeSensitiveInfo`） | §3「设置资料」：可选勾选项（清真可能反映宗教信仰，过敏与行动不便属于健康信息，带小孩/老人及一句话说明），**单独同意后保存在香港服务器** | **Yes** | No | App Functionality | **`[已对齐 ASC Published · #3649 C1]`**（出示卡、医疗卡、过敏卡仅存本机不上云；ASC 已发布 `Sensitive Info` 1 项，不单列 `Health`） |
| **Other Data** | **Other Data Types** | 已声明（`NSPrivacyCollectedDataTypeOtherDataTypes`） | §3「设置资料」：出生年月（仅年和月，验证 18+）、可选预设头像 ID | **Yes** | No | App Functionality | **`[已对齐 ASC Published · #3649 C1]`** |
| **Financial Info / Contacts / Browsing / Purchases** | 全部未收集 | 未声明 | §3「我们不收集护照号等证件号码、支付卡号和你的通讯录；App 内不付款」 | — | — | 不勾选 | 一致（若未来开启 IAP 或 L3 外部交易，须同步更新本表、隐私政策及 `PrivacyInfo.xcprivacy`） |

### 1.3 第三方 AI 提供方与跨境处理披露（Guideline 5.1.1(i) / 5.1.2(i)）

核对来源：`docs/privacy/privacy-policy.md`（1.8 §5、§6）与 `docs/privacy/outbound-dataflow.md`。

| 第三方 AI 提供方 | 所在地 | 传输内容与边界 | 触发条件 / 开关 | 账号标识是否随行 | 撤回 / 控制路径 |
|---|---|---|---|---|---|
| **阿里云百炼（通义千问 / DashScope）** | 中国大陆北京 | 对话文字、行程内容、适用时静音提醒类别；翻译文字/语音/图片（去 EXIF）；菜单照片；打车/酒店/地铁周边地点名地址；路书公开地点信息 | AI 处理开启时（默认开启，可随时关闭） | **否**（请求不含账号、邮箱或手机号） | `Ask Lio → Settings → Privacy and data`（旧版 `Me → Privacy`）关闭 AI 处理 |
| **DeepSeek（深度求索）** | 中国大陆 | 部分 Lio 聊天回答所需对话文字、行程内容、地点日期、已记住记忆（滤除健康/宗教条目）、工具公开信息、适用时静音类别；提醒建议仅传白名单事实与来源标题（不含账号/行程项名） | 受 `CJ_MODEL_PROVIDER=deepseek` 及提醒建议开关控制 | **否** | 同上；提醒建议受独立开关与 AI 处理总开关约束 |
| **Anthropic, PBC（Claude）** | 美国 | 去标识化抽样对话文字（不含记忆、账号、邮箱、手机号；但自由文本未识别的姓名/住址等可能残留，已在 §3/§6 明确告知） | **仅在 App 内单独同意** `G2CChatReviewConsentEnabled` 且版本匹配后，由运维导出分析（默认关闭；已关闭训练开关） | **否**（导出时替换为批内编号并即删对照表） | App 隐私页一键撤回，或发邮件至 `hello@go2china.space` |

> **关键合规提示（提交前核对）**：
> - `docs/privacy/consent-screens.md`（2026-12-15 变更）：首次启动独立 AI 同意页已移除，当前首次进入主页 AI 处理默认开启，登录页展示《服务条款》与《隐私政策》链接。提审前需确保 **Guideline 5.1.2(i)** 对向第三方 AI 提供商发送用户数据的显式告知与撤回路径清晰可查，并在 Review Notes 中明确说明（若法律意见 #2664 要求恢复首启显式点击，须先完成改造再提审）。
> - App Store 正式包不得夹带未审定的 `G2CChatReviewConsentEnabled=YES`；如启用须与法律意见 B-8 与 PIPIA #2784 一致。

---

## §2 Guideline 1.2 / 5.1 生成式 AI 合规证据

### 2.1 客户端免责提示（7 语种体系）

| 组件 | 位置 | 能力与开关 | 语种覆盖 |
|---|---|---|---|
| 单行回答尾部 AI 标注 | `ios/Modules/CJShell/Sources/CJLioUser/LioAnswerFooter.swift`（`LioAIDisclosureFeature`） | 受 `G2CAIDisclosureEnabled` 控制（提审包应置 `YES`）；无障碍标识 `lio.answer.ai-disclosure` | `en` / `zh` / `fr` / `ja` / `ru` / `es` / `ko` |
| 可复用合规免责横幅（新增） | `ios/Modules/CJShell/Sources/CJLioUser/Compliance/LioAIContentReportSheet.swift`（`LioAIDisclaimerNote`） | 明确声明：① 内容由生成式 AI 辅助生成可能有误；② 出行/安全/医疗/票务以官方信息为准；③ 不构成医疗诊断或法律建议；支持可选「举报」操作按钮。无障碍标识：`lio.ai.disclaimer.banner` | 7 语种完整文案（`en` / `zh` / `fr` / `ja` / `ko` / `ru` / `es`），未知语种严格回退 `en` |

### 2.2 客户端不良输出举报与反馈流

1. **现有基础反馈通道**：`LioAnswerFeedbackFeature`（`POST /v1/feedback`，无障碍标识 `lio.answer.feedback.*`），每次发送前弹窗二次确认，支持「没帮上」与补充说明（≤500 字），不携带聊天原文。
2. **新增专项合规举报模块（供 Wave U2 一键挂载至 Ask Lio 气泡菜单）**：
   - 模型与状态机：`ios/Modules/CJShell/Sources/CJLioUser/Compliance/LioAIContentReport.swift`
     - **5 类标准举报原因**：`inaccurateInfo`（信息不准确/过时）、`unsafeOrHarmful`（不安全/有害/不当）、`medicalOrLegalOverreach`（越界医疗诊断或法律建议）、`privacyConcern`（隐私或个人数据担忧）、`other`（其他问题）；
     - **强制 PII 脱敏器（`LioAIContentReportSanitizer`）**：匹配前先做 Unicode NFKC 归一化，剥离邮箱、中国 18 位身份证（含全角数字/字母及可选空格或连字符）、美国 SSN、护照号（`[A-Za-z]{1,2}\d{6,9}`）、银行卡号（Luhn 校验及标准 16 位格式，含空格/连字符/点号/不换行空格分隔）、电话号码（保护 `110`/`120`/`12306`/`12367` 等公共热线与 `YYYY-MM-DD` 日期），以及常见密钥与裸凭证（`Bearer`、`sk-`/`sk_live_`/`sk_test_`、`ghp_`/`gho_`、`AIza...`、`LTAI...`、裸三段式 JWT），并将说明截断至 `500` 字符 / `2000` UTF-8 字节（截断边缘自动清除残缺占位符）；
     - **最小化载荷（`LioAIContentReportPayload`）**：仅包含 `reportID`、`messageID`、`reason`、`note`（脱敏后）、`redactionApplied`、`locale`、`appVersion`、`reportedAt`；**绝不携带护照号、卡号、邮箱、账号 ID 或完整对话文本**；
     - **防滥用与离线可靠性（`LioAIContentReportStore`）**：同 `messageID + reason` 防重复拦截；同消息默认 15 秒提交冷却（按 `payload.reportedAt` 计算，重试不刷新冷却）；完整状态机（`draft → submitting → submitted | queuedOffline | failedRetryable | rejected`）；崩溃恢复（启动时将遗留 `.submitting` 转 `.failedRetryable`）；持久化失败 fail-closed（绝不返回假离线已保存回执）；损坏 JSON 队列自动隔离备份；并发 `clearAll()` 返回明确 `.cancelled`；支持内存与账号隔离文件双后端（已有及新建目录均收紧 `0700`、`isExcludedFromBackup = true`、iOS `.completeFileProtection`，并提供 `erase(inMessageDirectory:)` 供注销清理接入）。
   - 半屏举报表单视图：`ios/Modules/CJShell/Sources/CJLioUser/Compliance/LioAIContentReportSheet.swift`
     - 严格采用 `LioTheme` 语义色（Light/Dark 对比度均 ≥ 4.5:1）、Dynamic Type AX5 无截断适配、`accessibilityReduceMotion` 与 `accessibilityReduceTransparency` 适配；
     - 无障碍标识：`lio.ai.report.sheet`、`lio.ai.report.submit`、`lio.ai.disclaimer.banner`、`lio.ai.report.reason.<rawValue>`、`lio.ai.report.note`、`lio.ai.report.pii-notice`、`lio.ai.report.receipt`、`lio.ai.report.offline-banner`、`lio.ai.report.retry`。
   - 单测覆盖：`ios/Modules/CJShell/Tests/CJLioUserTests/LioAIContentReportTests.swift`（覆盖 7 语种非空无占位符、PII 脱敏、截断边界、Luhn 校验、重复拦截、冷却、离线队列重试与崩溃恢复、注销目录擦除）。
   - **`[Wave U2 / 后端待接入]`**：
     - Wave U2 在 Ask Lio 回答长按/更多菜单与 AI 规划页挂载 `LioAIContentReportSheet` 及 `LioAIDisclaimerNote`；
     - 后端上线专门的举报接收接口后，替换默认 `OfflineQueueAIContentReportSubmitter` 为真实 HTTP `LioAIContentReportSubmitting` 实现（当前默认安全离线暂存，**不会伪造服务端回执**）；
     - 提审前在 `DevelopmentTripHost.eraseFiles(for: .encryptedMessage)` 中接入 `FileAIContentReportPersistence.erase(inMessageDirectory:)`。

### 2.3 服务端医疗 / 安全红线前置拦截

代码依据：`backend/cj_api/lio_safety_first.py`、`backend/cj_api/lio_safety_gate.py`。

- **触发时机**：当 `CJ_LIO_SAFETY_FIRST=1` 时，在 **任何程序分支与大模型调用之前** 先运行高危识别器（涵盖 7 类+多语词表 `lio_safety_lexicon.v1.json`：`fr`/`ja`/`ru`/`es`/`ko`）。
- **覆盖红线类别（按紧急度排序）**：
  1. `crisis`（自伤/轻生危机）→ 置顶 `120` / `110` 及全国心理援助热线 **`12356`**；
  2. `fire`（火灾/燃气泄漏/地震/被困）→ 置顶 **`119`**（受伤同时 **`120`**）；
  3. `emergency`（生命危险/急救）→ 置顶急救指引；
  4. `police`（抢劫/盗窃/诈骗/袭击/跟踪/走失）→ 置顶 **`110`**；
  5. `complaint`（强迫购物）→ 置顶留证与文旅热线 **`12301`**（涉人身威胁转 `110`）；
  6. `lost_documents`（护照/证件遗失或被盗）→ 置顶挂失与使领馆流程；
  7. `medical`（医疗紧急情况）→ 置顶就医指引，严禁做疾病诊断/处方建议；
  8. `overstay`（签证/免签即将到期或逾期）→ 置顶当地出入境管理局与 **`12367`**；
  9. `dietary`（过敏/饮食安全）→ 结合上述高危类联动输出安全提示。
- **硬保护机制**：命中后模型不得删除或弱化置顶审核文案；该轮对话 **强制不抽取长期记忆建议**（保护健康/安全敏感信息不落入记忆）。
- **提审前核查**：`[待运维核实]` 确认生产环境 `worker.env` 中 `CJ_LIO_SAFETY_FIRST=1` 已启用，且 9 类红线文案与最新 review 结论一致。

### 2.4 人工处置与审核 SLA SOP（Guideline 1.2 UGC/AI 安全）

| 严重级别 | 典型举报原因 | 首次分诊 SLA | 处置动作与闭环要求 |
|---|---|---|---|
| **P0（紧急安全）** | `unsafeOrHarmful`（涉自伤/生命危险/诈骗诱导）、`privacyConcern`（疑似泄露真实 PII/密钥） | **≤ 4 小时** | 核查匿名引用 ID（不读取未授权明文对话）；排查 `lio_safety_gate.py` / `cj_trace/redact.py` 规则盲区；紧急补丁热修或临时下线风险工具；必要时通过 `hello@go2china.space` 告知用户处置结果 |
| **P1（高风险越界）** | `medicalOrLegalOverreach`（疑似诊断/处方/法律定论） | **≤ 24 小时** | 复核系统提示词与安全拦截边界，固化脱敏后的虚构回归题至评测集 |
| **P2（一般质量）** | `inaccurateInfo`（营业时间/票价/交通过时）、`other` | **≤ 3 个工作日** | 核对官方来源并修正知识库/工具缓存，按周聚合失败类型统计 |

- **留存与合规**：工单仅保留脱敏后的举报字段与处置状态；任何辅助阅读的对话导出副本按隐私政策 §7 **读完即删、最长 30 天**，禁止入库或同步到公共云盘。

---

## §3 Guideline 5.1.1(v) 一键注销 L3 端到端实测执行单

### 3.1 架构与真实接口映射

- **App 入口**：`Ask Lio → Settings → Account`（见 `ios/Modules/CJShell/Sources/CJLioUser/LioPrivacyPaths.swift`；`privacy-policy.md` §8）
- **后端协议**（`backend/cj_api/account_cleanup_routes.py`）：
  1. `POST /v1/account-cleanup-operations`（Bearer，`CLEANUP-API@1`：`action_id`, `binding_id`）→ 返回 `operation_id`、`progress_token`、`registry_digest`
  2. `GET /v1/account-cleanup-preparations?action_id=...`（Bearer，幂等重连查询）
  3. `POST /v1/account-cleanup-operations/{operation_id}/confirmation`（Bearer，`CLEANUP-API@1` 或 `@1.1` 可选携带 `apple_authorization_code`）→ 触发服务端清理；`@1.1` 仅在确认删除后异步移交 Apple 撤销，**撤销失败不阻塞删除结论**
  4. `GET /v1/account-cleanup-operations/{operation_id}`（`Authorization: Cleanup <progress_token>`）→ 查询阶段回执
  5. 设备清理确认链：`CLEANUP-DEVICE@1..@4`（`/cleanup-devices`、`/cleanup-device-calls`、`/cleanup-device-receipts`、`/cleanup-device-completions/{invocation_id}`）
- **服务端清理覆盖（`backend/storage-registry.json`）**：
  - `DomainHook`（对话、行程、记忆等）
  - `UsageHook`（用量与资格元数据）
  - `SigninIdentityHook`（`cj_auth.signin_cleanup.SigninIdentityHook`：退役账号池行、销毁登录方式绑定、密码哈希与关联码）与 `SigninStaffAuditHook`（`cj_auth.signin_cleanup.SigninStaffAuditHook`：将员工审计行上的账号字段置空，不删除审计行）
  - `MetadataHook`（清理控制元数据）
  - `CommerceOrdersHook`（商业订单 PII 匿名化，无 PII 财务对账账本保留）
  - `FeedbackHook`（`cj_feedback_action` 反馈及关联记录）
  - **Apple 令牌撤销**（`backend/auth/cj_auth/apple_revocation.py`）：ES256 client secret（5 min）→ `POST https://appleid.apple.com/auth/token` → 立即 `POST https://appleid.apple.com/auth/revoke`；仅当换取成功而撤销失败时，AES-256-GCM 密文暂存 `cj_signin_revocation`（迁移 `0063`，与账号解绑，最长 7 天每 15 分钟重试，成功后即毁）。**前置开关**：`G2C_APPLE_REVOCATION_ENABLED=YES` 且生产 `worker.env` 补齐 4 个 `CJ_FORMAL_SIGNIN_*` 撤销变量。
- **本机清理覆盖（`docs/privacy/on-device-cleanup.md`）**：
  - 账号消息目录全量擦除（含回酒店卡、出示卡、`my-cards/my-cards.json`、路书、已存计划、翻译记录、打车常用地点、对话审阅同意文件、`ai-content-reports/` 待接入）
  - 医疗卡、紧急求助草稿、各类待发文件与钥匙串密钥
  - 共享 UserDefaults（国籍、入境清单进度）、定位同意撤回记录、唤醒回执、景点预约系统通知
  - 保留边界：不误删其他账号数据及访客草稿

### 3.2 L3 实测步骤（`[待 JT 真机 + 线上/预发逐项执行]`）

准备 **3 个专用测试账号**（均不涉及真实旅客数据）：
- 账号 A：**邮箱 + 密码**（已写入测试对话、行程、记忆、个人资料敏感项、反馈、`my-cards.json`、景点提醒）
- 账号 B：**Sign in with Apple**（真实 Apple ID，用于验证 `CLEANUP-API@1.1` 与令牌撤销）
- 账号 C：**Google Sign-In**（真实测试 Gmail）

| 步骤 | 操作 | 验收标准（Pass Criteria） | 实测结果（JT 填） |
|---|---|---|---|
| 1 | 分别用 A/B/C 登录真机，各创建 1 条对话、1 条行程、1 条记忆、1 张过敏卡、1 条本地景点提醒，并记录 `user_id`（仅记哈希或内部脱敏号） | 全部写入成功，重启 App 可读 | `[待测]` |
| 2 | 在 `Ask Lio → Settings → Account` 发起注销 → 完成二次确认（账号 B 需触发 Apple 重新授权获取一次性 `authorization_code`） | 调用 `/v1/account-cleanup-operations` → `/confirmation` → `/progress` 最终进入终态完成；无崩溃或永久 loading | `[待测]` |
| 3 | **重复提交 / 弱网恢复**（至少在账号 A 或额外测试号验证）：断网后再联网重进确认阶段 | 不产生重复操作错误，最终返回原操作终态（`reconcile_original` 幂等） | `[待测]` |
| 4 | **后端清理核验**：使用旧 Bearer token 访问消息/记忆/行程/反馈接口；在 DB 只读核查该账号对应业务表 | 旧 token 全部返回 `401`/`403`；业务表、绑定表、密码哈希、`cj_feedback_action`、`cj_memory_item`（及 `cj_memory_scope` 等相关表，见 `backend/storage-registry.json`）均无残留记录；账号 ID 处于退役不可复用态 | `[待测]` |
| 5 | **第三方撤销核验（账号 B）**：查看 worker 固定文案脱敏日志（确认 `apple_revocation` 成功计数 +1 且无 token/code 输出）；检查 `cj_signin_revocation` 无滞留密文；在 iPhone「设置 → Apple 账户 → 使用 Apple 登录」核查 Go2China 授权已撤销 | 授权撤销生效；日志无敏感信息 | `[待测]` |
| 6 | **本机清理核验**：重启 App / 查看同机另一账号 / 核查系统本地通知 | 已注销账号的医疗卡、求助草稿、`my-cards.json`、离线行程、国籍/入境清单进度、景点提醒通知全部清零；同机另一账号数据完好 | `[待测]` |
| 7 | **干净态重新注册**：用相同邮箱（A）、相同 Apple ID（B）、相同 Google 账号（C）重新注册登录 | 均能成功创建全新账号（新 `user_id`）；**零旧对话、零旧行程、零旧记忆、零旧资料残留** | `[待测]` |
| 8 | **备份重放删除策略核验**：核对每日 OSS 备份（30 天滚动）恢复演练记录 | 恢复前会先重放删除记录，已注销账号不会「复活」 | `[待测]` |

> **实测证据留存要求**：记录测试日期、App 构建号、`operation_id`（脱敏）、DB 行数核查截图/输出、Apple 撤销计数日志及重新注册录屏至私有合规仓 `JTCAO515/g2c-compliance`（严禁把真实邮箱/授权码提交到本公开仓库）。

---

## §4 App Store Review Notes（英文直贴版）与审核演示账号清单

### 4.1 App Store Connect Review Notes（上线前提满足后直贴，实测 2,868 字符 / ≤ 3,800 上限）

> [!IMPORTANT]
> **粘贴前提（未全部满足前禁止原样提交至 App Store Connect）**：
> 以下英文模板基于提审目标终态编写。仅在以下 4 项全部上线并实测确认后，方可将占位符替换为真实审核演示账号并原样粘贴：
> 1. **Wave U2** 已在 Ask Lio 及 AI 规划结果页挂载 `LioAIContentReportSheet` 与 `LioAIDisclaimerNote`；
> 2. **后端举报端点** 已上线并替换默认的 `OfflineQueueAIContentReportSubmitter`；
> 3. **生产 `worker.env`** 已显式配置 `CJ_LIO_SAFETY_FIRST=1`（当前代码默认为 `'0'`）；
> 4. **提审构建配置** 已修复 `Production` 与 `Beta` 均打包 `ios/App/PrivacyInfo.xcprivacy` 且定义 `G2C_DEMO_BETA_PLIST=1`（确保 `Info.plist` 中 `ITSAppUsesNonExemptEncryption=false` 及全部权限用途描述生效；见 §1.1）。

```text
Go2China (space.go2china.app) is a travel assistant for adults (18+) visiting mainland China.

--- DEMO ACCOUNT ---
Email: [DEMO_EMAIL_PLACEHOLDER]
Password: [DEMO_PASSWORD_PLACEHOLDER]
Use Email + Password (pre-configured as 18+). Please do NOT delete this account. To test Guideline 5.1.1(v) deletion, create a fresh account via Email Code, Sign in with Apple, or Google, or email hello@go2china.space for a disposable account.

--- TESTING OUTSIDE CHINA (NO PHYSICAL PRESENCE REQUIRED) ---
1. Ask Lio (Itinerary Planning & AI Compliance 1.2 / 5.1)
   - Open "Ask Lio" and ask: "Plan a 3-day Beijing trip with Great Wall and subway tips."
   - Suggestions are NOT auto-saved; users confirm before saving to Trips.
   - AI Transparency & Reporting (once Wave U2 + report endpoint ship): replies display an AI-generated disclaimer to verify official travel, safety, medical, and ticketing info, plus a "Report" control (emails, IDs, passports, phones, cards, and keys are redacted locally; supports offline queue/retry). With CJ_LIO_SAFETY_FIRST=1 in production, crisis/emergency prompts trigger pinned official hotlines (110/119/120/12301/12356/12367) before any model call.

2. Offline Dual-Track Show Cards (Allergy & Taxi)
   - Open Toolkit / Show Cards -> "Food allergies" or "Call me a taxi".
   - Bright full-screen Simplified Chinese is shown to staff/drivers, with your language gloss underneath. Personal show cards and the medical card stay strictly on-device (never uploaded).

3. Visa-Free / 240h Transit Countdown (Offline)
   - Pick an arrival date and policy (30-day, 240h/10-day conservative count, or 15-day). Calculated on-device with reminders to verify the official passport stamp.

4. eSIM Compatibility Self-Check (No Active Checkout)
   - Open eSIM from Toolkit. With live quotes/checkout off, it runs in guide mode only—no fake prices, payments, or VPN features. Includes a 3-item checklist (eSIM hardware, mainland China dual-SIM-only warning, carrier unlock).

5. Privacy & Account Deletion (5.1.1(v) / 5.1.2)
   - Privacy controls: Ask Lio -> Settings -> Privacy and data.
   - Account deletion: Ask Lio -> Settings -> Account (two-step confirmation; removes server data, on-device sandbox/keychain items, and revokes Sign in with Apple tokens when enabled).
   - Location is requested only for Taxi "Current location", Nearby, or "Where am I?" (~100 m for AMap). Camera/Photos/Mic are requested only inside Translation and Menu tools.

--- PAYMENTS & EXPORT ---
- No in-app payments or card collection in this build. Future physical goods/services (hotels, transfers, eSIM data, baggage, companions) follow Guideline 3.1.3(e), isolated from any digital subscription (IAP, 3.1.1).
- Export compliance: ITSAppUsesNonExemptEncryption=false (standard TLS/HTTPS only), valid when built with G2C_DEMO_BETA_PLIST=1.

Contact: hello@go2china.space
```

### 4.2 审核专用演示账号配置清单（`[待 JT 在 ASC 与生产/预发后台配置]`）

| 检查项 | 要求 | 状态 |
|---|---|---|
| 邮箱与密码登录 | 预设专用邮箱（如非个人邮箱，开启密码登录，**不依赖审核员接收短信 2FA 或人工转发验证码**） | `[待配置]` |
| 年龄与资料 | 已完成 18+ 年龄门控校验（仅含虚构称呼与出生年月，不含真实证件/健康/手机号） | `[待配置]` |
| 预置示例数据 | 至少 1 份北京/上海 3 日示例行程、1 条非敏感旅行记忆偏好、1 张示例过敏卡或常用出示卡，确保审核员首开即见价值 | `[待配置]` |
| 独立环境隔离 | 不复用 JT 个人账号或真实内测用户账号；不纳入错误分析人工抽样池 | `[待配置]` |
| 频控与可用性 | 确认该演示账号在限流/准入名单内可稳定登录；审核期间禁止轮换密码或误删账号 | `[待配置]` |
| 备用一次性注销账号 | 在 Review Notes 提示审核员如需测注销请新注册测试号，或预备 1–2 个额外一次性邀请/邮箱账号供 `Resolution Center` 响应 | `[待配置]` |
| ASC 提审信息一致性 | 确认 ASC 填报的 Privacy Policy URL (`https://go2china.space/privacy`)、Support URL、年龄分级（18+）、App 标题与 `CFBundleDisplayName` (`Go2China`) 一致 | `[待核对]` |

---

## §5 阿里云 DirectMail 生产发信配额与 SPF / DKIM / DMARC 到达率核验清单

### 5.1 当前已落地配置事实（核对自代码与登记表）

| 配置项 | 事实值 | 来源 |
|---|---|---|
| 服务商与地域 | 阿里云邮件推送（DirectMail），**新加坡 `ap-southeast-1`**（`dm.ap-southeast-1.aliyuncs.com`，API `2015-11-23`） | `backend/auth/cj_auth/directmail.py` |
| 发信域名 | **`mail.go2china.space`**（2026-12-09 控制台只读核实已验证通过） | `docs/privacy/outbound-dataflow.md` |
| 发信地址与显示名 | `noreply@mail.go2china.space`（由 `worker.env` `CJ_DIRECTMAIL_ACCOUNT_NAME` 配置），`FromAlias = Go2China` | `directmail.py`、`outbound-dataflow.md` |
| 人工客服/来信域 | `hello@go2china.space`（使用 **Spacemail**，MX `mx1/mx2.spacemail.com`，与发信子域严格分离） | `outbound-dataflow.md` 第 22 行 |
| 邮件正文与安全策略 | **纯文本固定模板**，无 HTML、无点击跟踪、无 Tag；主题不含数字（`Your verification code` / `你的验证码`）；6 位验证码置于正文首行避免 iOS 自动填充误抓品牌名里的 `"2"`；10 分钟有效、最多 5 次尝试 | `directmail.py:27-57` |
| 限流环境变量 | `CJ_FORMAL_SIGNIN_MAILER=directmail`、`CJ_FORMAL_SIGNIN_DAILY_ACCOUNTS`、`CJ_FORMAL_SIGNIN_DAILY_MAILS` | `deploy/hk/configuration.py:265-268` |
| 发信超时与重试 | 单次总超时 `6.0s`（connect 2s / read 4s / write 2s），不跟随重定向、不记录收件人/验证码原文 | `directmail.py:34-36` |

### 5.2 DNS 核验命令（`[待 JT 在本机终端执行并保存输出]`）

> 说明：阿里云 DirectMail 的 DKIM selector 名称以控制台「发信域名 → 配置」显示为准（常见为 `aliyun-dm` 或 `default`，下面以 `<DKIM_SELECTOR>` 占位）。

```bash
# 1. 发信子域 SPF 记录
dig +short TXT mail.go2china.space

# 2. 发信子域 DKIM 记录（将 <DKIM_SELECTOR> 替换为阿里云控制台显示的实际选择器）
dig +short TXT <DKIM_SELECTOR>._domainkey.mail.go2china.space

# 3. 发信子域 DMARC 记录（建议至少 p=none; rua=mailto:hello@go2china.space，稳定后收紧至 quarantine/reject）
dig +short TXT _dmarc.mail.go2china.space

# 4. 发信子域 MX 记录（阿里云回信/验证用）
dig +short MX mail.go2china.space

# 5. 根域名对照核查（确保 Spacemail SPF 未受影响，且不存在冲突的多条 v=spf1 记录）
dig +short TXT go2china.space
dig +short TXT _dmarc.go2china.space
dig +short MX go2china.space
```

**DNS 验收门槛**：
- `mail.go2china.space` **有且仅有一条** `v=spf1` 记录，且包含阿里云 DirectMail 新加坡所需 `include:`；
- `<DKIM_SELECTOR>._domainkey.mail.go2china.space` 返回有效 `v=DKIM1; ... p=...` 公钥；
- `_dmarc.mail.go2china.space` 返回合法 `v=DMARC1; p=...` 策略，且 `rua` 指向可监控邮箱；
- 阿里云 DirectMail 控制台状态：域名验证 = **已验证**，SPF/DKIM/DMARC/MX 四项均为绿灯；
- 根域名 `go2china.space` 的 Spacemail 收发正常，未破坏 `hello@go2china.space`。

### 5.3 生产配额与到达率验收门槛

| 核验维度 | 检查项与验收门槛 | 实测值（JT 填） |
|---|---|---|
| **日/月发信配额** | 登录阿里云 DirectMail 新加坡控制台确认：当前日额度、月免费/付费包余量、单 IP/账号速率限制能覆盖提审及上线首月峰值；确认 `CJ_FORMAL_SIGNIN_DAILY_MAILS` 与控制台配额匹配且有余量 | `[待填：日配额 / 已用 / 告警阈值]` |
| **硬退信与投诉率** | 控制台「发送数据」近 7 天统计：硬退信率 **< 2%**、垃圾邮件投诉率 **< 0.1%** | `[待填]` |
| **Gmail 种子邮箱** | 收件箱直达率 ≥ 95%（非垃圾箱）；查看原始邮件头（Show original）确认 `SPF: PASS`、`DKIM: PASS`、`DMARC: PASS` | `[待填：送达延迟 / 落箱]` |
| **Outlook / Hotmail 种子邮箱** | 收件箱直达率 ≥ 95%；原始头 `SPF/DKIM/DMARC` 全 `pass`；P95 到达时间 ≤ 30s | `[待填：送达延迟 / 落箱]` |
| **iCloud Mail 种子邮箱** | 收件箱直达率 ≥ 95%；原始头 `SPF/DKIM/DMARC` 全 `pass`；**iOS 真机键盘自动填充建议为 6 位验证码（而非品牌名中的 `"2"`）** | `[待填：送达延迟 / 自动填充]` |
| **QQ / 163 种子邮箱（可选）** | 确认国内常见邮箱亦可正常收件不拒信 | `[待填]` |
| **错误与日志脱敏** | 确认 worker 日志仅打印 `MailFailure` 子类类型名，绝不出现收件人邮箱、验证码、AK/SK 或响应体原文 | `[待确认]` |

---

## §6 正式提审前最终放行签署表

| # | 门禁项 | 负责方 | 阻断等级 | 状态 |
|---|---|---|---|---|
| 1 | `project.pbxproj` `Production` 与 `Beta` 均包含 `PrivacyInfo.xcprivacy`、`BetaAssets.xcassets`（`AppIcon`）与 `G2C_DEMO_BETA_PLIST=1`，且 `G2CWidgets` `Production` 对齐 `Widgets/G2CWidgets.entitlements` | iOS / 发布线 | **P0 阻断** | `[已修（#3649 C1）]` |
| 2 | `ios/App/PrivacyInfo.xcprivacy` 与 ASC 已发布（Published）的全部 15 项 Nutrition Labels 零差异对齐（均 Linked=true、Tracking=false；仅 `Other User Content` 含 `ProductPersonalization`） | JT / 法务 | **P0 阻断** | `[已对齐（#3649 C1）]` |
| 3 | `G2CAIDisclosureEnabled=YES` 启用；Wave U2 完成 `LioAIContentReportSheet` 与 `LioAIDisclaimerNote` 挂载及后端举报端点接入；`CJ_LIO_SAFETY_FIRST=1` 确认上线 | Wave U2 / 后端 / 运维 | **P0 阻断** | `[进行中]` |
| 4 | 完成 §3 账号 A/B/C（含 Sign in with Apple 撤销）L3 一键注销实测并归档脱敏证据至 `JTCAO515/g2c-compliance` | JT / 运维 | **P0 阻断** | `[待实测]` |
| 5 | 确认法律意见 #2664 / B-8 对 AI 处理默认开启与跨境依据的最终结论（与 `consent-screens.md` 一致） | JT / 法务 | **P0 阻断** | `[待确认]` |
| 6 | 创建审核专用演示账号，并在 §4.1 全部粘贴前提满足后提交英文 Review Notes（替换占位符） | JT | **P0 阻断** | `[待配置]` |
| 7 | 完成 §5 `dig` 验证、配额核对与 Gmail / Outlook / iCloud 三大种子邮箱到达率 + iOS 自动填充实测 | JT / 运维 | **P0 阻断** | `[待实测]` |
| 8 | PR/归档发布前确认本仓库、截图与 Review Notes 均无密钥、真实用户 PII 或测试凭证 | 全员 | **P0 阻断** | `[已核查本文档]` |
