# App Store 正式提审专项合规过检手册（Issue #3649）

- **关联票据**：`JTCAO515/G2C#3649`（M5 公开发售准备 · P0）
- **适用产品**：Go2China iOS App（`space.go2china.app`，开发者主体：**广州创竞科技有限公司 / Guangzhou Chuangjing Technology Co., Ltd.**）
- **基线版本与代码锚点**：
  - 当前 `main` 基线含 Build 109 v4 Focus-First 架构（迁移 `0081`–`0084`、`backend/storage-registry.json` **v1.33.0**）及 PR `#3689` DirectMail Plan A 反垃圾模板优化；TestFlight 当前配置为 `tooling/release/app_flags.json` Build `108`（`marketing_version: 0.1.0`，本合规包不自动递增构建号）。
- **事实依据基线**：
  - 隐私政策 **1.8**（`docs/privacy/privacy-policy.md` 及同源生成页 `web/privacy.html`）
  - 出站数据流登记表（`docs/privacy/outbound-dataflow.md`）与同意屏说明（`docs/privacy/consent-screens.md`）
  - 本机数据清理对照表（`docs/privacy/on-device-cleanup.md`）
  - iOS 隐私清单（`ios/App/PrivacyInfo.xcprivacy`）、权限声明（`ios/App/Info.plist`）、工程配置（`ios/CJProbeApp.xcodeproj/project.pbxproj`）与清单单测（`ios/Modules/CJShell/Tests/CJLioUserTests/LioPrivacyManifestTests.swift`）
  - 服务端清理与撤销代码（`backend/cj_api/account_cleanup_routes.py`、`backend/cj_api/local_cleanup.py`、`backend/cleanup/cj_cleanup/account_hooks.py`、`backend/memory_withdrawal/cj_memory_withdrawal/account_cleanup.py`、`backend/auth/cj_auth/signin_cleanup.py`、`backend/auth/cj_auth/apple_revocation.py`、`backend/cj_api/commerce/orders/cleanup.py`、`backend/storage-registry.json`）
  - Build 109 v4 焦点/溯源/清理迁移与存储（`backend/migrations/0081_cj_account_roster.sql`、`backend/migrations/0082_v4_focus_tables_rls.sql`、`backend/migrations/0083_v4_focus_provenance_cleanup.sql`、`backend/migrations/0084_v4_focus_pins_and_registry.sql`、`backend/cj_api/lio_v4/pg_store.py`、`backend/cj_api/lio_v4_turns.py`、`ios/Modules/CJMessageClient/Sources/CJMessageHTTP/LioV4/LioV4DecisionAndMenuStores.swift`）
  - 服务端安全与红线拦截（`backend/cj_api/lio_safety_first.py`、`backend/cj_api/lio_safety_gate.py`、`backend/cj_api/lio_safety_lexicon.v1.json`、`backend/trace/cj_trace/redact.py`）
  - 阿里云邮件推送客户端与 7 语解耦模板（`backend/auth/cj_auth/directmail.py`、`backend/auth/cj_auth/verification_email_templates.py`）
  - 客户端生成式 AI 合规与纯净/离线卡片（`ios/Modules/CJShell/Sources/CJLioUser/LioAnswerFooter.swift`、`ios/Modules/CJShell/Sources/CJLioUser/Compliance/LioAIContentReport.swift`、`ios/Modules/CJShell/Sources/CJLioUser/Compliance/LioAIContentReportSheet.swift`、`ios/Modules/CJShell/Sources/CJLioUser/FocusV4/LioV4PureShowCardView.swift`、`ios/Modules/CJShell/Sources/CJLioUser/FocusV4/LioV4OfflineEmergencyCardView.swift`、`ios/App/DevelopmentTripHost.swift`）
  - 自动化合规漂移门禁（`scripts/check_app_store_compliance.py`、`backend/tests/test_app_store_compliance_pack.py`）
- **状态说明**：本手册用于 App Store Connect 正式提审核对与执行。凡标注 **`[待 JT 实测/填表]`** 的项，须由 JT 在真机、生产后台、App Store Connect 或阿里云控制台实证回填并留存凭证；本文件不含任何真实账号密码、密钥或真实用户 PII。

---

## §1 App Privacy Nutrition Labels ↔ 隐私政策 1.8 ↔ `PrivacyInfo.xcprivacy` ↔ `storage-registry.json`（v1.33.0）双向对齐核查

### 1.1 总览声明与 Required Reason APIs

| App Store Connect / Manifest 字段 | 应填 / 实测值 | 代码 / 政策依据 |
|---|---|---|
| **Data Used to Track You（用于追踪你的数据）** | **None（无 / 不勾选任何项）** | `ios/App/PrivacyInfo.xcprivacy`：`NSPrivacyTracking = false`、`NSPrivacyTrackingDomains = []`；隐私政策 1.8 §3、§5「我们不接入第三方广告、跨应用追踪或商业统计 SDK，不出售你的个人信息」 |
| **Do you collect data from this app?** | **Yes**（共 15 项数据类型，全部 `Linked = Yes`、`Tracking = No`） | 见 §1.2 正向矩阵与 §1.3 反向矩阵 |
| **Required Reason APIs（`NSPrivacyAccessedAPITypes`）** | `NSPrivacyAccessedAPICategoryFileTimestamp`（`C617.1`）、`NSPrivacyAccessedAPICategorySystemBootTime`（`35F9.1`）、`NSPrivacyAccessedAPICategoryUserDefaults`（`CA92.1`） | `ios/App/PrivacyInfo.xcprivacy`（3 类全部申报理由码） |
| **Privacy Policy URL** | `https://go2china.space/privacy` | `ios/Modules/CJShell/Sources/CJShell/PrivacySummary.swift`；与 `docs/privacy/privacy-policy.md` → `web/privacy.html` 字节级同源 |
| **Support URL / Email** | `hello@go2china.space`（页面 `https://go2china.space`；验证邮件回复支持 `admin@go2china.space`） | 隐私政策 1.8 §1、§3、§5、§8；`backend/auth/cj_auth/verification_email_templates.py` |

> [!NOTE]
> **工程构建配置已补齐（#3649 C1）**：
> `ios/CJProbeApp.xcodeproj/project.pbxproj` 中 `CJProbeApp` 的 `Production` 配置已与 `Beta` 保持提审一致：
> 1. `EXCLUDED_SOURCE_FILE_NAMES = "AppIcon*.png";`（不再排除 `ios/App/PrivacyInfo.xcprivacy` 与 `BetaAssets.xcassets`，并设置 `ASSETCATALOG_COMPILER_APPICON_NAME = AppIcon;`）；
> 2. 设置 `INFOPLIST_PREPROCESSOR_DEFINITIONS = "$(inherited) G2C_DEMO_BETA_PLIST=1"`、`G2C_GOOGLE_IOS_CLIENT`、`MARKETING_VERSION = 0.1.0`、`CURRENT_PROJECT_VERSION = 2` 与 `"CODE_SIGN_ENTITLEMENTS[sdk=iphoneos*]" = App/Beta.entitlements`（确保 `ITSAppUsesNonExemptEncryption=false`、`NSSupportsLiveActivities=true` 与 `ios/App/Info.plist` 全部权限用途说明编入 `Production` 包）；
> 3. `G2CWidgets` 的 `Production` 配置同步对齐 `"CODE_SIGN_ENTITLEMENTS[sdk=iphoneos*]" = Widgets/G2CWidgets.entitlements`（`group.g2c.offline`）。

---

### 1.2 正向映射矩阵（Nutrition Labels & `PrivacyInfo.xcprivacy` → 隐私政策 1.8）

下表与 `ios/App/PrivacyInfo.xcprivacy` 中的全部 **15 项** `NSPrivacyCollectedDataTypes` 保持 1:1 精确同步（由 `scripts/check_app_store_compliance.py` 与 `LioPrivacyManifestTests.swift` 双向锁死）：

| Apple Data Type 分类 | Apple 子项 | `PrivacyInfo.xcprivacy` 标识符 | 隐私政策 1.8 对应条款 | Linked to You | Used to Track You | ASC 勾选 Purpose | 核对结论 |
|---|---|---|---|---|---|---|---|
| **Contact Info** | **Name** | `NSPrivacyCollectedDataTypeName` | §3「设置资料」：称呼（display name，必填，随账号保存于香港 `cj_traveler_profile`） | **Yes** | No | App Functionality | 已对齐 ASC Published（#3649 C1） |
| **Contact Info** | **Email Address** | `NSPrivacyCollectedDataTypeEmailAddress` | §3「账号 / 登录方式」：仅保存加盐/HMAC 摘要用于登录与校验，发验证码时经新加坡 DirectMail 发送一次；用户来信 `hello@go2china.space` | **Yes** | No | App Functionality | 一致（仅支持邮箱登录/注册的构建生效） |
| **Location** | **Precise Location** | `NSPrivacyCollectedDataTypePreciseLocation` | §4「位置」：打车选「当前位置」发送精确上车点至香港→滴滴（不落盘/不进日志）；选预览驾车路线时发送两端坐标至 Apple Maps | **Yes** | No | App Functionality | 已对齐 ASC Published（`Info.plist` 已同时说明打车与附近） |
| **Location** | **Coarse Location** | `NSPrivacyCollectedDataTypeCoarseLocation` | §4「附近和『我在哪』」：降至 3 位小数（约 100 m）发给高德，进程内缓存 60 s 不关联账号 | **Yes** | No | App Functionality | 已对齐 ASC Published（#3649 C1） |
| **Sensitive Info** | **Sensitive Info** | `NSPrivacyCollectedDataTypeSensitiveInfo` | §3「设置资料」：可选敏感项（清真可能反映宗教信仰，过敏与行动不便属于健康信息，带小孩/老人及一句话说明），**逐项单独勾选同意后保存在香港 `cj_traveler_profile`，暂不发给 AI 模型**（详见 §1.3 专表） | **Yes** | No | App Functionality | 已对齐 ASC Published（单列敏感信息，不混入普通 User Content） |
| **User Content** | **Photos or Videos** | `NSPrivacyCollectedDataTypePhotosorVideos` | §3「翻译 / 点餐」：上传前去 EXIF/GPS；菜单照片服务器不落盘 | **Yes** | No | App Functionality | 一致 |
| **User Content** | **Audio Data** | `NSPrivacyCollectedDataTypeAudioData` | §3「翻译」：语音翻译录音（≤60s） | **Yes** | No | App Functionality | 一致 |
| **User Content** | **Customer Support** | `NSPrivacyCollectedDataTypeCustomerSupport` | §3「问题反馈」：反馈内容、提问编号、补充说明（`POST /v1/feedback`，`cj_feedback_action`）及 AI 不良输出举报（`LioAIContentReport`） | **Yes** | No | App Functionality | 一致（与 `tooling/release/app_flags.json` `G2C_ANSWER_FEEDBACK_ENABLED` 联锁） |
| **User Content** | **Other User Content** | `NSPrivacyCollectedDataTypeOtherUserContent` | §3「和 Lio 对话、规划行程 / 记忆 / 翻译文字 / 提醒静音类别」；含 Build 109 v4 焦点/轮次不透明句柄记录（不含过敏自由文本） | **Yes** | No | App Functionality, Product Personalization | 一致（`Product Personalization` 对应用户同意后的「记忆」功能） |
| **Search History** | **Search History** | `NSPrivacyCollectedDataTypeSearchHistory` | §3「打车 / 其他工具」：搜索词、城市、地点名、酒店地标、航班/火车号 | **Yes** | No | App Functionality | 一致 |
| **Identifiers** | **User ID** | `NSPrivacyCollectedDataTypeUserID` | §3「账号」：账号编号、加密摘要、登录绑定标识与 `0081` `cj_account` 零 PII 登记行 | **Yes** | No | App Functionality | 一致 |
| **Identifiers** | **Device ID** | `NSPrivacyCollectedDataTypeDeviceID` | 清理设备注册与多端清理回执（`CLEANUP-DEVICE@1..@4` `device_id`、`cj_cleanup_device_binding`） | **Yes** | No | App Functionality | 一致 |
| **Usage Data** | **Other Usage Data** | `NSPrivacyCollectedDataTypeOtherUsageData` | §3「用量与诊断」：用量计数、额度控制（`cj_usage_ledger_candidate`、`cj_native4_usage_profile`） | **Yes** | No | App Functionality | 一致（若上线 `G2CChatReviewConsentEnabled` 抽样须另核是否增勾 `Product Interaction`） |
| **Diagnostics** | **Other Diagnostic Data** | `NSPrivacyCollectedDataTypeOtherDiagnosticData` | §3「用量与诊断」：脱敏错误记录、状态码与排查故障（不含正文/密钥） | **Yes** | No | App Functionality | 一致（未集成第三方崩溃 SDK，仅 Apple 系统诊断） |
| **Other Data** | **Other Data Types** | `NSPrivacyCollectedDataTypeOtherDataTypes` | §3「设置资料」：出生年月（仅年和月，验证 18+）、可选预设头像代码 `avatar_id`（不上传照片） | **Yes** | No | App Functionality | 已对齐 ASC Published（#3649 C1） |

---

### 1.3 反向映射矩阵（隐私政策 1.8 & 代码实际收集字段 → Nutrition Labels）与健康/行程敏感信息专表

> 响应 `#3649` 审核实操复核要求：反向逐一排查「政策或代码里实际收集/处理的每一项数据 → 是否均有精确对应标签（或明确界定为仅本机不收集）」，绝不允许出现「正文写了但标签漏勾」或「把健康/过敏/宗教/行程敏感项笼统塞进普通 User Content」的审核驳回隐患。

#### 1.3.1 反向核对总表（代码/政策 → Apple Nutrition Labels）

| 政策章节 / 实际代码收集点 | 实际字段与存储表 / 位置 | 是否上传服务器 | 反向映射到的 Apple Data Type | 核对结论 |
|---|---|---|---|---|
| 登录凭据与账号花名册（`cj_signin_identity`、`cj_signin_password`、`cj_signin_pool`、`cj_account`） | 邮箱/第三方 subject HMAC 摘要、scrypt 密码哈希、账号 `scope`/`subject`、登录时间；发信时一次性邮箱地址 | 是（香港 PG；发信经新加坡 DirectMail） | `NSPrivacyCollectedDataTypeEmailAddress` + `NSPrivacyCollectedDataTypeUserID` | 100% 覆盖 |
| 设置资料必填项（`cj_traveler_profile`） | 称呼、出生年月（无日）、预设头像 `avatar_id` | 是（香港 PG） | `NSPrivacyCollectedDataTypeName` + `NSPrivacyCollectedDataTypeOtherDataTypes` | 100% 覆盖 |
| **设置资料可选敏感项（`cj_traveler_profile`）** | 清真（宗教）、过敏与行动不便（健康）、带小孩/老人、60 字自填说明及逐项单独同意时间/版本 | 是（仅勾选后存香港 PG，暂不发 AI） | **`NSPrivacyCollectedDataTypeSensitiveInfo`（单列）** | **已单列，未混入 User Content** |
| 对话、行程、记忆与 Build 109 v4 焦点状态（`cj_message_*`、`cj_trip_*`、`cj_journey*`、`cj_memory_*`、`cj_dialogue_episode`..`cj_v4_revoked_root`） | 对话文本、确认保存的行程、同意记住的偏好、静音提醒类别、v4 最小不透明句柄与有序 `city_key` 腿 | 是（香港 PG；AI 推理至北京百炼/大陆 DeepSeek） | `NSPrivacyCollectedDataTypeOtherUserContent` | 100% 覆盖 |
| 翻译文本/语音/照片与点餐菜单照片（`translation.py`、`lio_menu.py`） | 去 EXIF 照片（≤2048px JPEG）、≤60s 语音 WAV、待译文字 | 是（菜单照片不落盘，发北京百炼） | `NSPrivacyCollectedDataTypePhotosorVideos` + `NSPrivacyCollectedDataTypeAudioData` + `NSPrivacyCollectedDataTypeOtherUserContent` | 100% 覆盖 |
| 打车/附近/「我在哪」/驾车路线预览（`LioTaxiPickupLocation.swift`、`taxi_tools.py`、`nearby_tools.py`） | 打车当前位置精确坐标（香港→滴滴）、驾车预览起终点（设备→Apple Maps）；附近/我在哪约 100 m 坐标（香港→高德） | 是（不随账号落库） | `NSPrivacyCollectedDataTypePreciseLocation` + `NSPrivacyCollectedDataTypeCoarseLocation` | 100% 覆盖 |
| 工具检索（打车/酒店/火车/航班/地点） | 搜索词、城市、酒店地标、出发日期、航班号 | 是（香港→高德/滴滴/飞常准） | `NSPrivacyCollectedDataTypeSearchHistory` | 100% 覆盖 |
| 问题反馈与 AI 内容举报（`POST /v1/feedback`、`cj_feedback_action`、`LioAIContentReport`） | 问题编号、固定反馈项、脱敏后的可选补充说明 | 是（每次发送前征得同意） | `NSPrivacyCollectedDataTypeCustomerSupport` | 100% 覆盖 |
| 多端账号注销设备绑定（`CLEANUP-DEVICE@1..@4`、`cj_cleanup_device_binding`） | 清理设备标识 `device_id` 与状态摘要 | 是（仅用于注销对账） | `NSPrivacyCollectedDataTypeDeviceID` | 100% 覆盖 |
| 额度计量与故障诊断（`cj_usage_ledger_candidate`、`cj_native4_usage_profile`、`cj_run_event`） | 用量计数、错误类型、时延与状态码（脱敏，无正文/密钥） | 是（香港 PG / 账本） | `NSPrivacyCollectedDataTypeOtherUsageData` + `NSPrivacyCollectedDataTypeOtherDiagnosticData` | 100% 覆盖 |
| **本机专用敏感卡片与离线紧急卡**（出示卡、过敏卡、医疗卡、回酒店卡、`my-cards/my-cards.json`、`LioV4PureShowCardView`、`LioV4OfflineEmergencyCardView`、景点本机通知、短期菜单句柄 `R`） | 血型/过敏/用药/病史/紧急联系人/清真素食出示项、本地离线紧急电话与求助大字卡、10 分钟内存菜单句柄 | **否（纯本机处理/展示，零上传、不发 AI）** | **不构成 Apple 定义的数据收集（Not Collected / On-Device Only）** | 已在隐私政策 §3、§7 显式区分边界 |
| 未收集数据类型（Financial / Contacts / Browsing / Purchases） | 不收集护照号/证件号、银行卡号、通讯录；当前构建无 App 内支付 | 否 | 不勾选 | 一致（未来启用 IAP/商业订单前须同步更新清单与政策） |

#### 1.3.2 专表：境外测试中国行程 / 过敏卡与行动不便等健康与行程敏感信息边界

| 敏感数据场景 | 处理位置与隔离方式 | 是否单独告知/同意 | Apple Nutrition Labels 归属 | 境外审核可验证行为 |
|---|---|---|---|---|
| **食物过敏卡 / 饮食禁忌出示卡（含清真/素食）与加密医疗卡** | **100% 仅存本机沙盒**（医疗卡另以本机钥匙串密钥加密，不入 iCloud 备份）；菜单助手比对过敏原完全在本机执行，服务器仅收去 EXIF 菜单照片 | 仅本机使用，退出登录即清医疗卡与求助草稿，注销账号全清 | **On-Device Only（不上传、不收集）** | 飞行模式或境外网络下均可直接打开过敏卡与医疗卡展示 |
| **Build 109 纯净 ShowCard（`LioV4PureShowCardView`）与离线静态紧急卡（`LioV4OfflineEmergencyCardView`）** | `LioV4PureShowCardView` 编译期白名单 `LioV4PureShowCardContent` 硬隔离聊天历史、Focus Bar、个人过敏自由文本；`LioV4OfflineEmergencyCardView` 为零登录/零联网/零 LLM 静态官方热线卡（`110`/`120`/`119`/`122`/`12308`/`12367`） | 静态离线，零上传、零诊断/用药建议 | **On-Device Only（不上传、不收集）** | 审核员可在无网络或未登录状态下秒开静态紧急卡与大字中文求助卡 |
| **设置资料中的健康/宗教/同行人敏感项（`cj_traveler_profile`）** | 过敏、行动不便（健康信息）、清真（可能反映宗教信仰）、带小孩/老人及一句话说明，默认整屏可跳过；勾选保存于中国香港服务器，**当前不发给任何 AI 模型** | **每项勾选即构成单独同意**，逐项记录同意时间与文案版本，可随时在「我的」删除撤回 | **`Sensitive Info`（`NSPrivacyCollectedDataTypeSensitiveInfo`，单列、不混入 `Other User Content`）** | 跳过不保存；勾选后可在「我的」查看/取消即删 |
| **境外测试中国行程与多城腿规划（`cj_trip_*`、`cj_journey`、`cj_dialogue_episode`、`cj_focus_frame`）** | 审核员无需身在中国或开启 GPS 即可规划北京/上海/多城行程；行程建议不自动保存，须用户确认；Build 109 v4 `legs_json` 仅存 `city_key` 枚举、`focus_refs_json` 仅存不透明句柄 | 对话与确认保存的行程存于中国香港；AI 推理发往北京百炼 / 大陆 DeepSeek（不带账号） | `Other User Content` + `Search History`（仅当用户主动用当前位置打车/附近时另行触发 `Precise/Coarse Location`） | 境外网络下直接输入中国多城行程即可端到端验通 |

---

### 1.4 第三方服务 / SDK 逐项披露清单（与 `Third-Party Data` / `outbound-dataflow.md` 逐项一致）

> **SDK 与追踪核查结论**：App 生产/TestFlight 构建**零第三方广告、跨应用追踪或商业统计 SDK**（`NSPrivacyTracking = false`，`NSPrivacyTrackingDomains = []`）。仓库内 `supabase-swift` 已声明但生产未配置、永不联网；高德 iOS 地图 SDK 仅在 `DEBUG && G2C_AMAP_LOCAL` 真机调试构建编译，**不包含在 Release/TestFlight/App Store 包内**。所有外部服务调用均经香港服务端受控代理或 iOS 系统框架/外链完成。

| 服务 / SDK 名称 | 提供方与所在地 | 接入方式 | 收集或传输字段 | 用途 | 是否用于追踪 | ASC Third-Party Data / 撤回控制 |
|---|---|---|---|---|---|---|
| **阿里云 ECS & OSS** | 阿里云（中国香港） | 服务端托管与内网备份 SDK（`oss-cn-hongkong-internal.aliyuncs.com`） | 服务器与 30 天滚动 AES256 加密备份中的全部账号业务数据 | 代我们托管应用、数据库与灾备 | **否** | 受托托管；注销账号立即删活库、恢复先重放删除围栏 |
| **阿里云邮件推送 DirectMail** | 阿里云计算有限公司（新加坡 `ap-southeast-1`，`dm.ap-southeast-1.aliyuncs.com`） | 香港 worker 服务端 API（`directmail.py` + `verification_email_templates.py`） | 收件人邮箱地址、6 位一次性验证码、7 种支持语言之一；固定精简 HTML + 纯文本（无外链/外图/`ClickTrace='0'`），发信地址 `noreply@mail.go2china.space`（`FromAlias=Go2China`），回复支持 `admin@go2china.space`（`ReplyAddressAlias=Go To China`，`ReplyToAddress=false`） | 发送邮箱验证码登录、注册、关联登录方式与重设密码邮件 | **否** | 对应 `Email Address`；仅在用户触发邮箱验证码时传输，发信记录由阿里云按控制台周期留存（明细≤30天/汇总≤90天） |
| **阿里云百炼 DashScope（通义千问）** | 阿里云（中国大陆北京，`dashscope.aliyuncs.com` + `dashscope-result-bj.oss-cn-beijing.aliyuncs.com`） | 香港服务端 API | 对话文字、行程内容、适用时静音提醒类别；翻译文字/语音/去 EXIF 图片；菜单照片（服务端不落盘）；POI 公开名称地址与路书公开信息。**不含账号/邮箱/手机号/设备 GPS** | Lio 回答、规划、翻译/TTS、菜单解释、地点英译与路书说明（**不用于模型训练**） | **否** | 对应 `Other User Content` / `Photos` / `Audio`；可在 `Ask Lio → Settings → Privacy and data` 随时关闭 AI 处理 |
| **DeepSeek（深度求索）** | 杭州深度求索人工智能基础技术研究有限公司（中国大陆，`api.deepseek.com`） | 香港服务端 API（受 `CJ_MODEL_PROVIDER=deepseek` 与提醒开关控制） | 部分 Lio 聊天回答的对话文字、行程、地点日期、已同意的记忆（强制滤除健康/宗教）、工具公开结果、适用时静音类别；提醒建议仅传白名单事实与来源标题（不含账号/行程项名） | 部分 Lio 聊天回答与提醒收尾建议（**不用于模型训练**） | **否** | 同上；受 AI 处理总开关与提醒开关控制 |
| **高德地图开放平台（AMap Web）** | 高德软件（中国大陆，`restapi.amap.com`） | 香港服务端 API（App 仅提供 `iosamap://` 导航深链，不含当前位置） | 地点/路线/酒店/火车查询词与城市；附近与「我在哪」降精度至约 100 m 的坐标。**不含账号标识** | 地点、路线、天气、酒店、城际火车、附近与「我在哪」 | **否** | 对应 `Coarse Location` / `Search History`；可在 App 位置设置或 iOS 系统设置撤回定位 |
| **滴滴出行（DiDi MCP & 叫车链接）** | 滴滴出行（中国大陆，`mcp.didichuxing.com`、`v.didi.cn`、`OneTravel://`） | 香港服务端 MCP + App 跳转 | 打车搜索词、目的地与上车点（选「当前位置」时为设备精确坐标，不落盘/不进日志）；叫车链接带起终点坐标跳转至滴滴 App 下单付款 | 打车搜索、估价与生成滴滴叫车链接 | **否** | 对应 `Precise Location` / `Search History`；支持手动选点不授权定位 |
| **Apple Maps / MapKit & TestFlight** | Apple Inc.（美国等） | iOS 系统框架（`MapKit` / `MKDirections`）与系统分发 | 地图可视区域；用户每次手动确认「驾车路线预览」时发送起终点坐标至 Apple Maps（可跳过）；TestFlight 崩溃与反馈 | 行程/附近地图展示、驾车路线预览、App 分发与系统诊断 | **否** | 对应 `Precise Location`（选择当前位置预览时）/ `Other Diagnostic Data`；逐次确认可跳过 |
| **飞常准（VariFlight MCP）** | 飞常准（中国大陆，`c-gw.variflight.com`） | 香港服务端 MCP | 航班号或内置机场三字码、出行日期、客户端品牌名 `Go2China`（无账号/位置） | 航班查询与城际交通航班模式 | **否** | 对应 `Search History` |
| **和风天气（QWeather）** | 和风天气（`*.qweatherapi.com`） | 香港服务端 API（默认按配置启用；App 天气页当前为预览） | 城市级或 1 km / 11 km 粗坐标（无账号/行程） | 天气与行程官方预警查询 | **否** | 无个人标识 |
| **欧洲央行 ECB & 国家移民管理局 NIA** | ECB（欧盟）/ NIA（中国） | 香港服务端只读 HTTPS GET | 无任何用户数据 | 公开汇率与入境政策公告 | **否** | 零个人数据 |
| **Apple / Google 登录验证与 Apple 撤销** | Apple（`appleid.apple.com`）/ Google（`www.googleapis.com`） | 设备端原生登录 + 香港 worker 公钥拉取 / 注销撤销 | 登录验证仅拉取公开 JWKS（零用户数据出站）；注销时向 Apple `/auth/token` 与 `/auth/revoke` 传一次性 `authorization_code` 撤销登录令牌 | 验证第三方登录身份；满足 Guideline 5.1.1(v) 注销撤销 | **否** | 对应 `User ID`；登录撤销失败密文最长 7 天重试即毁 |
| **Anthropic, PBC（Claude）** | Anthropic, PBC（美国，`api.anthropic.com`，`privacy@anthropic.com`） | **仅在 App 内单独同意后**由运维去标识导出至工作电脑人工/AI 错误分析（非服务端实时 API，默认关闭） | 经 `cj_trace/redact.py` 去标识后的少量抽样对话（不含记忆、账号、邮箱、手机号；账号已关闭模型训练开关） | 定位 Lio 回答错误并沉淀脱敏回归题 | **否** | 需 App 内单独同意，随时可撤回；未同意绝不读取 |
| **Vercel Inc. / Jotform Inc. / Spacemail** | Vercel（美国公司，`/api/*` 运行在香港）/ Jotform（美国）/ Spacemail（美国） | 官网托管、抢先体验表、人工客服邮箱 `hello@go2china.space` | 官网访问日志、抢先体验表单字段、用户主动来信内容与邮箱 | 官网与网页聊天转发、抢先体验申请管理、人工客服回复 | **否** | 官网端独立告知与境外处理勾选 |
| **外链合作方（Trip.com / Klook / 12306）** | 各自独立平台 | App 浏览器跳转（无联盟 ID、无 API 回传） | Trip.com 链接含查询城市/酒店/日期/人数；Klook 与 12306 不带用户数据 | 跳转外部平台查看或预订（由对方按其隐私政策处理） | **否** | 跳转前展示外部平台说明 |

> **关键合规提示（提交前核对）**：
> - `docs/privacy/consent-screens.md`（2026-12-15）：首次启动独立 AI 同意页已移除，首次进入主页 AI 处理默认开启，登录页展示《服务条款》与《隐私政策》链接。提审前需确保 Guideline 5.1.2(i) 对第三方 AI 的显式告知与撤回路径（`Ask Lio → Settings → Privacy and data`）清晰可查，且 App Store 正式包不得夹带未审定的 `G2CChatReviewConsentEnabled=YES` 实际抽样行为（如启用须与法律意见 #2664 / B-8 一致）。

---

### 1.5 具体保存期限、TTL 与删除受理时限总表

| 数据类别 | 具体存储位置 / 表名 | 精确保存期限 / TTL | 删除触发路径与受理时限 | 法定 / 安全留存例外 |
|---|---|---|---|---|
| **Build 109 短期菜单句柄 `R`** | 本机内存 `LioV4MenuHandleStore`（`LioV4DecisionAndMenuStores.swift`） | **默认 10 分钟（`600` 秒）TTL** | 到期、手动换店、切行程、权限撤回、切号/退出/注销立即清零 | 无 |
| **Build 109 渲染列表快照 `L`** | 本机内存 `LioV4DecisionListStore` | **默认 1 小时（`3600` 秒）TTL** | 记忆根撤回即原位墓碑化（不重排）；切行程/切号/注销立即清空 | 无 |
| **Build 109 v4 7 张服务端焦点/回执/溯源表** | `cj_dialogue_episode`、`cj_focus_frame`、`cj_decision_slot`、`cj_turn_binding`、`cj_turn_event`、`cj_v4_payload_registry`、`cj_v4_revoked_root`（迁移 `0082`–`0084`） | 数据库时钟强制写入 `expires_at`：默认 episode / frame / payload **24 小时**、流式游标 `turn_binding` **2 小时**（`pg_store.py`）；过期后 fail-closed 拒绝复用与回放 | ① 单条记忆撤回：`cj_v4_cleanup_erase_roots` 立即写入不可逆撤回根并置空匹配 `payload_bytes`；② **一键注销**：`TripAuthorityAccountHook` / `cj_v4_cleanup_purge_account` **即时物理删除全部 7 表**并校验为空 | 仅 `cj_v4_restore_fence_pin`（零 PII 单例表）用于恢复门禁，不存用户数据 |
| **对话、行程、记忆、设置资料、反馈、静音类别** | `cj_message_*`、`cj_trip_*`、`cj_journey*`、`cj_memory_*`、`cj_traveler_profile`、`cj_feedback_action`、`cj_needs_*` | 保存至用户主动删除或注销账号（无静默过期）；内测结束如需统一清理将至少提前 7 天在 App 与官网公告 | 记忆与资料可在「我的」实时删改；**App 内一键注销即时触发服务端全表物理删除（通常数秒完成）** | 仅不可逆哈希围栏（不含明文 PII）防备份复活 |
| **登录绑定、密码哈希与 `0081` 账号花名册** | `cj_signin_identity`、`cj_signin_password`、`cj_signin_pool`、`cj_account`（`0081`） | 随账号存续 | 一键注销时 `SigninIdentityHook` **即时物理删除**绑定与密码哈希，将 `cj_signin_pool` 置 `retired`、`cj_account` 不可逆置 `erased` | `cj_account`（零 PII）与 `cj_signin_pool` 保留停用墓碑，防止账号 ID 被复用 |
| **一次性邮箱验证码与关联码** | `cj_signin_challenge` | **10 分钟有效**（最多 5 次尝试），**过期后 24 小时**由 `signin_cleanup.purge_expired`（每 5 分钟定时）删除；关联码在注销时即时删除 | 自动过期清理 + 注销即时清除关联码 | 阿里云 DirectMail 侧发送记录由阿里云按控制台周期留存（明细≤30天/汇总≤90天） |
| **Sign in with Apple 撤销暂存密文** | `cj_signin_revocation`（`0063`，脱账号关联） | 仅在换取成功但撤销失败时 AES-256-GCM 密文暂存，每 15 分钟重试（上限 100 次），**成功后即毁、最长 7 天**自动清理 | 注销确认后异步即时执行；`purge_expired` 自动清理已完成或过期行 | 无（不关联账号） |
| **单轮诊断追踪与错误分析副本** | `cj_lio_turn_trace`（`0069`，默认关）；错误分析导出副本（默认关） | 均由数据库/流程约束**最长 30 天**（`cj_lio_turn_trace` 每小时自动置空过期正文；错误分析读完即删，含工作电脑记录） | 到期自动置空/删除；注销账号通过 `ON DELETE CASCADE` 即时删除 `cj_lio_turn_trace` | 脱敏统计与虚构回归题不含 PII |
| **用量账本与运行诊断日志** | `cj_usage_ledger_candidate`、`cj_native4_usage_profile`；运行诊断日志 | 账本随账号对账至注销；纯诊断日志政策目标 **90 天** | 注销时 `UsageHook` 在账本结算后物理删除（级联清除 `cj_native4_usage_profile`） | 无 |
| **离线行程缓存与本机个人数据** | 沙盒离线行程、医疗卡、出示卡、`my-cards/my-cards.json`、求助草稿、钥匙串密钥、`PrivacyPolicyVersionStore` | 离线行程自最后同步起**最多 14 天可读**；医疗卡与求助草稿**退出登录即清**；其余随账号保留至注销 | **一键注销即时经 `CLEANUP-DEVICE@1..@4` 物理擦除并 `requireAbsent` 核验** | 同机其他账号与访客草稿互不误删 |
| **每日香港 OSS 整库备份** | 阿里云 OSS 香港 `g2c-beta-backup`（AES256） | 按对象创建时间**滚动保存 30 天** | 自动滚动淘汰；恢复演练/灾难恢复前**强制先重放全部删除围栏**，已注销账号不可复活 | 法定/灾备恢复期最长 30 天滚动窗口 |
| **员工只追加审计日志** | `cj_signin_staff_audit`、`cj_service_request_staff_audit` | 动作发生后 **12 个月**自动清除 | **一键注销即时清除 `scope`/`request_id` 账号关联字段**（不删操作人/时间/动作审计行） | 安全合规审计留存 12 个月（无账号关联） |
| **官网抢先体验与人工客服邮件** | Jotform / Spacemail（`hello@go2china.space`） | 抢先体验 **12 个月**；客服邮件成单后 **12 个月**、未成单询问 **6 个月** | 发邮件至 `hello@go2china.space` 申请删除：**15 个工作日内答复，最迟 30 天内办结** | 身份核验后执行 |
| **商业订单（未来开启后适用）** | `cj_commerce_orders`（`0078`，当前 `CJ_COMMERCE_ENABLED` 默认关） | 按中国大陆/香港/美国法定税务与会计周期留存 | 注销时 `CommerceOrdersHook` **即时清空 `user_id`/`subject`/`trip_id`/`entitlement_payload`** 并加不可逆 `erased_at` 锁 | 保留无 PII 的法定财务对账列与只追加佣金账本（`cj_commerce_commission_ledger`） |

---

### 1.6 `backend/storage-registry.json`（v1.33.0）服务端表与注销清理全覆盖对照表

> 下表由 `scripts/check_app_store_compliance.py` 自动化校验：验证 `backend/storage-registry.json` 的全部存储叶节点均已被 `deploy/hk/configuration.py` / `backend/cj_api/local_cleanup.py` 登记，且每张用户数据表均有明确物理删除、级联删除、去标识解绑或不可逆墓碑/围栏归属（零遗漏）。

| Registry Target（`storage-registry.json` v1.33.0） | 包含表数量与关键表（含 Build 109 `0081`–`0084`） | 清理钩子与代码位置 | 注销执行结果 |
|---|---|---|---|
| `business/message` | 26 表（20 主表 + 6 级联表：`cj_lio_chip`、`cj_lio_memory_consent`、`cj_lio_turn_trace`、`cj_lio_chat_review_consent`、`cj_traveler_profile`、`cj_memory_consent_event`） | `DomainHook(MESSAGE)`（`backend/cleanup/cj_cleanup/account_hooks.py`）+ `ON DELETE CASCADE` | 26 表全部物理清空 |
| `business/usage` | 2 表（`cj_usage_ledger_candidate`、`cj_native4_usage_profile`） | `UsageHook`（`account_hooks.py`）+ `ON DELETE CASCADE` | 账本结算后物理清空 |
| `business/memory-authoritative` | 9 表（5 主表 + 3 `0071` 级联表 + `cj_memory_erasure_fence`） | `MemoryAuthorityAccountHook`（`backend/memory_withdrawal/cj_memory_withdrawal/account_cleanup.py`） | 内容表与级联表物理清空；无明文哈希围栏保留防复活 |
| `business/trip-authoritative` | **29 表**（含既有行程/旅程 22 表 + **Build 109 v4 全部 7 张账号表**：`cj_dialogue_episode`、`cj_focus_frame`、`cj_decision_slot`、`cj_turn_binding`、`cj_turn_event`、`cj_v4_payload_registry`、`cj_v4_revoked_root`） | `TripAuthorityAccountHook`（`account_cleanup.py`）+ SQL `cj_v4_cleanup_purge_account` / `cj_v4_cleanup_erase_roots`（`0083_v4_focus_provenance_cleanup.sql`） | **29 表按 FK 子→父顺序全部物理删除并核验 0 行**（记忆撤回场景置空 `cj_v4_payload_registry` 并写不可逆撤回根） |
| `business/needs-current-planning` | 3 表（`cj_needs_scope`、`cj_needs_record`、`cj_needs_revision`） | `DomainHook(NEEDS)`（`account_hooks.py`） | 物理清空 |
| `business/feedback-private-actions` | 2 表（`cj_feedback_action`、`cj_feedback_scope`） | `FeedbackHook`（`backend/feedback/cj_feedback/lifecycle.py`） | 反馈物理删除 + 哈希 scope 不可逆置 `retired` |
| `business/service-requests` | 4 表（`cj_service_request`、`cj_service_request_history`、`cj_service_request_view`、`cj_service_request_scope`） | `ServiceRequestHook`（`backend/service_request/cj_service_request/lifecycle.py`） | 业务行物理删除 + 关联审计解绑 + scope 置 `retired` |
| `business/service-sessions` | 2 表（`cj_service_message`、`cj_service_message_authority`） | `ServiceSessionHook`（`backend/message/cj_message/service_session_cleanup.py`） | 经 `ON DELETE CASCADE` 清空后 fail-closed 核验 0 行 |
| `business/service-staff-audit` | 1 表（`cj_service_request_staff_audit`） | `ServiceStaffAuditHook`（`backend/service_request/cj_service_request/lifecycle.py`） | 清空 `scope`/`request_id`，保留审计动作 12 个月 |
| `business/signin-identities` | **6 表**（`cj_signin_identity`、`cj_signin_password`、`cj_signin_challenge`、`cj_signin_revocation`、`cj_signin_pool`、**`0081` `cj_account`**） | `SigninIdentityHook` + `purge_expired`（`backend/auth/cj_auth/signin_cleanup.py`） | 身份/密码/关联码物理删除；`cj_signin_pool` 置 `retired`；**`cj_account` 不可逆置 `erased`**；撤销密文完成或≤7天删除 |
| `business/signin-staff-audit` | 1 表（`cj_signin_staff_audit`） | `SigninStaffAuditHook`（`signin_cleanup.py`） | 清空 `scope`，12 个月后由 `purge_expired` 删除 |
| `business/cleanup-metadata` | 10 表（`cj_cleanup_journal_candidate`、`cj_cleanup_operation`、`cj_cleanup_step`、`cj_cleanup_request`、`cj_account_fence` 等） | `MetadataHook`（`backend/cleanup/cj_cleanup/metadata_hook.py`）+ `local_cleanup.py` | 原始日志删除、计划与请求原文置 `NULL`，仅留无明文哈希围栏与终态摘要 |
| `business/memory-management-actions` | 1 表（`cj_memory_management_action`） | `MemoryManagementAccountHook`（`account_cleanup.py`） | 物理清空 |
| `checkpoints/run` | 8 表（7 主表 + `cj_run_payload_erasure`） | `DomainHook(RUN)`（`account_hooks.py`） | 7 表物理清空；无明文哈希围栏保留防复活 |
| `memory-derived` | 7 表（6 队列/历史表 + `cj_memory_history_fence`） | `CleanupHook`（`backend/memory_jobs/cj_memory_jobs/cleanup.py`） | 6 表物理清空 + 历史围栏置 `erased=true` |
| `device-cache/*` + `cleanup-control/*` | 21 设备缓存目标 + 5 钥匙串控制槽（`CLEANUP-DEVICE@1..@4`） | `DeviceHook` + `DevelopmentTripHost.swift` | 当前设备物理擦除并核验；控制槽终态收口 |
| `commerce_stores/commerce-orders`（未启用） | `cj_commerce_orders`（`0078`，`CJ_COMMERCE_ENABLED` 默认关） | `CommerceOrdersHook`（`backend/cj_api/commerce/orders/cleanup.py`，已注册于 `local_cleanup.py`） | 清空 `user_id`/`subject`/`trip_id`/`entitlement_payload` 并写不可逆 `erased_at` |
| `public_stores` & 无 PII 商业账本 | `cj_roadbook_place_cache`、**`cj_v4_restore_fence_pin`（`0084`）**、`cj_commerce_commission_ledger`、`cj_commerce_settlement_batches`、`cj_commerce_affiliate_clicks` | 零用户个人数据（无需账号清理目标）；`cj_v4_restore_fence_ready` 在恢复后强制校验全部 5 张围栏表 FORCE RLS | 零 PII |

---

## §2 Guideline 1.2 / 5.1 生成式 AI 合规证据（含 Build 109 v4 安全与纯净卡片边界）

### 2.1 客户端 AI 免责提示、纯净 ShowCard 与离线静态紧急卡（7 语种体系）

| 组件 | 代码路径 | 合规能力与构建状态 | 语种覆盖 |
|---|---|---|---|
| **回答尾部 AI 免责声明（已启用）** | `ios/Modules/CJShell/Sources/CJLioUser/LioAnswerFooter.swift`（`LioAIDisclosureFeature`） | 受 `G2CAIDisclosureEnabled` 控制（`tooling/release/app_flags.json` 已置 **`YES`**）；无障碍标识 `lio.answer.ai-disclosure`，明示「由 AI 生成，可能有误，重要信息请自行确认」 | 7 语（`en`/`zh`/`fr`/`ja`/`ru`/`es`/`ko`） |
| **回答尾部「没帮上 / 补充说明」反馈流（已启用）** | `ios/Modules/CJShell/Sources/CJLioUser/LioAnswerFooter.swift`（`LioAnswerFeedbackFeature`） | 受 `G2CAnswerFeedbackEnabled` 控制（`tooling/release/app_flags.json` 已置 **`YES`**）；走 `POST /v1/feedback`，每次发送前弹窗二次确认，明示不附带聊天原文与勿填个人信息 | 7 语 |
| **可复用生成式 AI 免责横幅（待 Wave U2 挂载）** | `ios/Modules/CJShell/Sources/CJLioUser/Compliance/LioAIContentReportSheet.swift`（`LioAIDisclaimerNote`） | 明确声明：① 内容由生成式 AI 辅助生成可能有误；② 出行/安全/医疗/票务以官方信息为准；③ 不构成医疗诊断或法律建议；支持可选「举报」按钮。无障碍标识：`lio.ai.disclaimer.banner` | 7 语（未知语种回退 `en`） |
| **专项不良输出举报模块与半屏表单（待 Wave U2 挂载 + 后端接口）** | `ios/Modules/CJShell/Sources/CJLioUser/Compliance/LioAIContentReport.swift`、`LioAIContentReportSheet.swift` | 5 类标准举报原因（`inaccurate_info`/`unsafe_or_harmful`/`medical_or_legal_overreach`/`privacy_concern`/`other`）、NFKC 本地 PII 脱敏器（剥离邮箱、18 位身份证、SSN、护照号、Luhn 银行卡、电话并保护 `110`/`120`/`12306`/`12367` 与 ISO 日期、以及 `Bearer`/`sk-`/`ghp_`/`AIza`/`LTAI`/JWT）、500 字符 / 2000 字节边界截断、防重复与 15 秒冷却、崩溃恢复与 fail-closed 离线队列；单测 `ios/Modules/CJShell/Tests/CJLioUserTests/LioAIContentReportTests.swift` | 7 语；WCAG AA ≥4.5:1、AX5 无截断、适配 Reduce Motion / Transparency |
| **Build 109 纯净 ShowCard（已合入）** | `ios/Modules/CJShell/Sources/CJLioUser/FocusV4/LioV4PureShowCardView.swift` | 编译期白名单 `LioV4PureShowCardContent`：面向本地司机/餐厅店员仅展示高对比度简体中文与旅客副标题，**零聊天历史、零 Focus Bar、零个人资料或过敏自由文本**，展示期间自动抑制前台提醒弹窗（`beginPureShowCardSuppression`），防侧屏泄露隐私 | 简体中文主卡 + 7 语副标题与隐私提示 |
| **Build 109 离线静态紧急卡（已合入）** | `ios/Modules/CJShell/Sources/CJLioUser/FocusV4/LioV4OfflineEmergencyCardView.swift` | **零登录、零网络、零 LLM 等待**，任意 Tab 均可秒开；列出中国官方紧急热线（`110` 报警、`120` 急救、`119` 消防、`122` 交通事故、`12308` 领保、`12367` 移民局）与一键直拨及大字中文求助卡，底部强制展示医疗边界免责声明（不诊断、不推荐用药、无商业医院推广） | 7 语 + 大字简体中文求助卡 |

> **待接入闭环追踪（提审前真实状态透明披露）**：
> - `LioAIDisclosureFeature` 与 `LioAnswerFeedbackFeature`（`POST /v1/feedback`）以及 `LioV4PureShowCardView` / `LioV4OfflineEmergencyCardView` 均已落入当前 `main`；
> - `LioAIContentReportSheet` 与 `LioAIDisclaimerNote` 模块已完备并通过单测，待 Wave U2 挂载到 Ask Lio 气泡菜单与 AI 规划页、后端上线专门举报端点替换 `OfflineQueueAIContentReportSubmitter`，并在 `ios/App/DevelopmentTripHost.swift` `eraseFiles(for: .encryptedMessage)` 中接入 `FileAIContentReportPersistence.erase(inMessageDirectory:)`。

### 2.2 AI 数据不用于第三方模型训练承诺（Guideline 5.1.2）

- 与 `docs/privacy/privacy-policy.md` §3「生成式 AI 说明与不用于模型训练」及 §5 保持 100% 一致：
  1. Go2China 不使用用户的对话、行程、记忆或设置资料训练自研模型；
  2. 不授权第三方模型服务商（阿里云百炼 DashScope、DeepSeek）使用用户输入训练模型，且服务端 API 请求不附带账号 ID、邮箱、手机号或设备 GPS；
  3. 可选错误分析（Anthropic Claude）默认关闭，仅在用户于 App 内单独同意后对去标识化样本进行人工/AI 复核，且 Anthropic 账号已关闭「用于改进模型」选项。

### 2.3 服务端医疗 / 安全红线前置拦截

代码依据：`backend/cj_api/lio_safety_first.py`、`backend/cj_api/lio_safety_gate.py`、`backend/cj_api/lio_safety_lexicon.v1.json`。

- **触发时机**：当 `CJ_LIO_SAFETY_FIRST=1` 时，在 **任何程序分支与大模型调用之前** 先运行高危识别器（涵盖 9 类高危主题及 `fr`/`ja`/`ru`/`es`/`ko` 5 语词表）。
- **覆盖红线类别（`ORDER` 按紧急度排序）**：
  1. `crisis`（自伤/轻生危机）→ 置顶 `120` / `110` 及全国心理援助热线 **`12356`**；
  2. `fire`（火灾/燃气泄漏/地震/被困）→ 置顶 **`119`**（受伤同时 **`120`**）；
  3. `emergency`（生命危险/急救）→ 置顶急救指引；
  4. `police`（抢劫/盗窃/诈骗/袭击/跟踪/走失）→ 置顶 **`110`**；
  5. `complaint`（强迫购物）→ 置顶留证与文旅热线 **`12301`**（涉人身威胁转 `110`）；
  6. `lost_documents`（护照/证件遗失或被盗）→ 置顶挂失与使领馆流程；
  7. `medical`（医疗紧急情况）→ 置顶就医指引，严禁做疾病诊断/处方建议；
  8. `overstay`（签证/免签即将到期或逾期）→ 置顶当地出入境管理局与 **`12367`**（境外 `+86-12367`）；
  9. `dietary`（过敏/饮食安全）→ 结合上述高危类联动输出安全提示（`LEAD_KEYS` 为前 8 类）。
- **硬保护机制**：命中后模型不得删除或弱化置顶审核文案；该轮对话 **强制不抽取长期记忆建议**。
- **提审前核查**：`[待运维核实]` 确认生产 `worker.env` 中 `CJ_LIO_SAFETY_FIRST=1` 已启用。

### 2.4 人工处置与审核 SLA SOP（Guideline 1.2 UGC / AI 安全）

| 严重级别 | 典型举报原因 | 首次分诊 SLA | 处置动作与闭环要求 |
|---|---|---|---|
| **P0（紧急安全）** | `unsafe_or_harmful`（涉自伤/生命危险/诈骗诱导）、`privacy_concern`（疑似泄露真实 PII/密钥） | **≤ 4 小时** | 核查匿名引用 ID（不读未授权明文对话）；排查 `lio_safety_gate.py` / `backend/trace/cj_trace/redact.py` 盲区；紧急热修或下线风险工具；必要时通过 `hello@go2china.space` 回复处置结果 |
| **P1（高风险越界）** | `medical_or_legal_overreach`（疑似诊断/处方/法律定论） | **≤ 24 小时** | 复核系统提示词与安全拦截边界，固化脱敏虚构回归题至评测集 |
| **P2（一般质量）** | `inaccurate_info`（营业时间/票价/交通过时）、`other` | **≤ 3 个工作日** | 核对官方来源修正知识库/工具缓存，按周聚合失败统计 |

---

## §3 Guideline 5.1.1(v) 一键注销 L3 端到端实测执行单与前后数据对照表

### 3.1 架构与真实接口映射

- **App 入口**：`Ask Lio → Settings → Account`（见 `ios/Modules/CJShell/Sources/CJLioUser/LioPrivacyPaths.swift`；隐私政策 1.8 §8）
- **后端协议**（`backend/cj_api/account_cleanup_routes.py`）：
  1. `POST /v1/account-cleanup-operations`（Bearer，`CLEANUP-API@1`：`action_id`, `binding_id`）→ 返回 `operation_id`、`progress_token`、`registry_digest`
  2. `GET /v1/account-cleanup-preparations?action_id=...`（Bearer，幂等重连查询）
  3. `POST /v1/account-cleanup-operations/{operation_id}/confirmation`（Bearer，`CLEANUP-API@1` 或 `@1.1` 可选携带 `apple_authorization_code`）→ 触发服务端清理；`@1.1` 仅在确认删除后异步移交 Apple 撤销，**撤销失败不阻塞删除结论**
  4. `GET /v1/account-cleanup-operations/{operation_id}`（`Authorization: Cleanup <progress_token>`）→ 查询阶段回执
  5. 设备清理确认链：`CLEANUP-DEVICE@1..@4`（`/cleanup-devices`、`/cleanup-device-calls`、`/cleanup-device-receipts`、`/cleanup-device-completions/{invocation_id}`）
- **服务端与本机清理全链**：见 §1.6（含 `0081 cj_account` 不可逆置 `erased`、`0082..0084` 7 张 v4 表物理清空、`apple_revocation.py` ES256 撤销与 AES-256-GCM ≤7 天重试、以及 `docs/privacy/on-device-cleanup.md` 所列沙盒/钥匙串/`PrivacyPolicyVersionStore`/v4 内存句柄清空）。
- **Apple 撤销前置开关**：`G2C_APPLE_REVOCATION_ENABLED=YES`（`tooling/release/app_flags.json` 已开启）且生产 `worker.env` 补齐 4 个 `CJ_FORMAL_SIGNIN_*` 撤销变量（`APPLE_TEAM_ID`、`APPLE_KEY_ID`、`APPLE_PRIVATE_KEY_B64`、`REVOCATION_KEY_B64`）。

### 3.2 L3 实测步骤（`[待 JT 真机 + 线上/预发逐项执行]`）

准备 **3 个专用测试账号**（均不涉及真实旅客数据）：
- 账号 A：**邮箱 + 密码**（已写入测试对话、行程、v4 焦点轮次、记忆、个人资料敏感项、反馈、`my-cards.json`、景点提醒）
- 账号 B：**Sign in with Apple**（真实测试 Apple ID，验证 `CLEANUP-API@1.1` 与令牌撤销）
- 账号 C：**Google Sign-In**（真实测试 Gmail）

| 步骤 | 操作 | 验收标准（Pass Criteria） | 实测结果（JT 填） |
|---|---|---|---|
| 1 | 分别用 A/B/C 登录真机，各创建 1 条对话、1 条行程、1 条记忆、1 张过敏卡、1 条本地景点提醒，并记录脱敏内部 `scope` 编号 | 全部写入成功，重启 App 可读 | `[待测]` |
| 2 | 在 `Ask Lio → Settings → Account` 发起注销 → 完成二次确认（账号 B 触发 Apple 重新授权获取一次性 `authorization_code`） | `/v1/account-cleanup-operations` → `/confirmation` → `/progress` 正常终态完成；无崩溃或永久 loading | `[待测]` |
| 3 | **重复提交 / 弱网恢复**（账号 A 或额外测试号）：断网后联网重进确认阶段 | 幂等返回原操作终态（`reconcile_original`），无重复删除异常 | `[待测]` |
| 4 | **后端清理核验**：用旧 Bearer token 访问接口；在 DB 只读核查下表 §3.3 所列各表 | 旧 token 全部返回 `401`/`403`；全部业务/v4/身份/密码/反馈表 0 行；`cj_signin_pool` 为 `retired`、`cj_account` 为 `erased` | `[待测]` |
| 5 | **第三方撤销核验（账号 B）**：查 worker 脱敏日志（`APPLE_REVOCATION_DONE` 且无 token/code 原文）；查 `cj_signin_revocation` 无滞留密文；查 iPhone「设置 → Apple 账户 → 使用 Apple 登录」 | Apple 授权已撤销；日志零敏感信息 | `[待测]` |
| 6 | **本机清理核验**：重启 App / 切换同机另一账号 / 核查系统本地通知 | 已注销账号医疗卡、求助草稿、`my-cards.json`、离线行程、国籍/入境清单进度、政策版本记录、景点提醒通知与 v4 内存句柄全部清零；同机另一账号完好 | `[待测]` |
| 7 | **干净态重新注册**：用相同邮箱（A）、相同 Apple ID（B）、相同 Google 账号（C）重新注册登录 | 均成功创建全新账号（新 `scope`）；**零旧对话、零旧行程、零旧记忆、零旧资料残留** | `[待测]` |
| 8 | **备份重放删除策略核验**：核对每日 OSS 备份（30 天滚动）恢复演练记录与 `cj_v4_restore_fence_ready` 门禁 | 恢复前先重放全部删除围栏，已注销账号不可复活 | `[待测]` |

### 3.3 注销前后数据对照表模板（实测归档证据，`[待 JT 回填至私有仓 JTCAO515/g2c-compliance]`）

| 核查域 | 表名 / 状态对象 | 注销前（期望 >0 / active） | 注销后（验收目标） | 实测账号 A/B/C 记录 |
|---|---|---|---|---|
| **账号花名册与登录池** | `cj_account`（`0081`） / `cj_signin_pool` | `active` / `bound` | `state = 'erased'` / `state = 'retired'`（不可逆） | `[待填]` |
| **登录绑定与密码** | `cj_signin_identity` / `cj_signin_password` / `cj_signin_challenge`（link） | ≥1 行 | **0 行** | `[待填]` |
| **对话与资料/反馈** | `cj_message_chat` / `cj_message_receipt` / `cj_traveler_profile` / `cj_feedback_action` | ≥1 行 | **0 行** | `[待填]` |
| **行程与记忆** | `cj_trip_record` / `cj_journey` / `cj_memory_item` / `cj_memory_history_job` | ≥1 行 | **0 行** | `[待填]` |
| **Build 109 v4 焦点/溯源（7 表）** | `cj_dialogue_episode` / `cj_focus_frame` / `cj_decision_slot` / `cj_turn_binding` / `cj_turn_event` / `cj_v4_payload_registry` / `cj_v4_revoked_root` | ≥1 行（如有 v4 轮次） | **全部 7 表 0 行** | `[待填]` |
| **员工审计脱敏** | `cj_signin_staff_audit` / `cj_service_request_staff_audit` | 如有记录则 `scope` 非空 | **`scope IS NULL`**（无账号关联） | `[待填]` |
| **第三方 Apple 撤销（账号 B）** | `cj_signin_revocation` & iPhone「使用 Apple 登录」 | 已授权 | 表无滞留密文、日志 `APPLE_REVOCATION_DONE`、iPhone 授权列表已移除 | `[待填]` |
| **本机沙盒与钥匙串** | `my-cards.json` / 医疗卡 / 求助草稿 / 离线行程 / 景点通知 / `PrivacyPolicyVersionStore` | 存在 | **全部物理清零，重登同邮箱/Apple/Google 为全新空态** | `[待填]` |

> 严禁将任何真实邮箱、授权码或测试密码写入本公开仓库；完整实测截图、脱敏 `operation_id` 与录屏统一归档至私有合规仓 `JTCAO515/g2c-compliance`。

---

## §4 中英双语 App Store Review Notes（直贴版）与审核演示账号清单

> [!IMPORTANT]
> **粘贴前提（提交 App Store Connect 前须逐项确认）**：
> 1. 将下方 `[DEMO_EMAIL_PLACEHOLDER]` 与 `[DEMO_PASSWORD_PLACEHOLDER]` 替换为在 App Store Connect 专用字段创建的真实审核演示账号（**严禁写入本仓库任何文件**）；
> 2. 确认生产 `worker.env` 已显式启用 `CJ_LIO_SAFETY_FIRST=1`；
> 3. 若提审时 Wave U2 已将 `LioAIContentReportSheet` 与后端举报接口挂载上线，保留括号内对应描述；若提审时尚未上线 Wave U2 专项举报表单，提交前请删除括号中「expanded Report sheet」半句，确保 Review Notes 与审核员实测界面 100% 一致（当前 Build 108/109 已激活 `G2CAIDisclosureEnabled=YES` 与 `G2CAnswerFeedbackEnabled=YES` `POST /v1/feedback`）。

### 4.1 App Store Connect Review Notes — English（直贴英文版，≤ 3,800 字符）

```text
Go2China (space.go2china.app) is a travel assistant for adults (18+) visiting mainland China.

--- DEMO ACCOUNT ---
Email: [DEMO_EMAIL_PLACEHOLDER]
Password: [DEMO_PASSWORD_PLACEHOLDER]
Sign in with Email + Password (pre-configured as 18+ with sample trip data; no SMS 2FA required). Please do NOT delete this shared demo account. To test Guideline 5.1.1(v) account deletion & re-registration, create a fresh account via Email Code, Sign in with Apple, or Google, or email hello@go2china.space for a disposable test account.

--- 1. TESTING CHINA ITINERARIES OUTSIDE CHINA (NO GPS REQUIRED) ---
- Open "Ask Lio" and ask: "Plan a 3-day Beijing trip with the Great Wall and subway tips."
- Works from any country without physical presence in China or location permission.
- AI itinerary suggestions are NEVER auto-saved; users review and confirm before saving to Trips.

--- 2. ALLERGY CARD & PURE SHOWCARD (ON-DEVICE ONLY) ---
- Open Toolkit / Show Cards -> "Food allergies" or "Call me a taxi" to view large high-contrast Simplified Chinese for local staff/drivers with your language underneath.
- Build 109 Pure ShowCard displays only the approved card text (zero chat history, zero Focus Bar, zero personal profile or allergy prose) and suppresses foreground banners while shown.
- Show cards, allergy details, and the encrypted medical card stay strictly on-device (never uploaded or sent to AI). Optional profile needs (halal, allergies, limited mobility) are skipped by default and stored in Hong Kong only with item-by-item opt-in consent (disclosed under Sensitive Info; not sent to AI models).

--- 3. OFFLINE STATIC EMERGENCY CARD (110 / 120) ---
- Open the Emergency Card from any tab (works completely offline, even in Airplane Mode, with zero login or LLM wait).
- Provides one-tap official China emergency hotlines (110 Police, 120 Ambulance, 119 Fire, 122 Traffic, 12308 Consular, 12367 Immigration) and large Chinese help cards, with an explicit notice stating no medical diagnosis, medication advice, or commercial hospital promotion.

--- 4. GENERATIVE AI DISCLOSURE & REPORTING (GUIDELINES 1.2 / 5.1) ---
- Every finished Ask Lio reply displays an AI-generated disclaimer reminding travelers to verify official travel, safety, medical, and ticketing info.
- Users can flag unhelpful or problematic AI outputs directly under any reply via "Not helpful" + optional details (with explicit per-submission consent, minimal message ID only, no chat transcript attached; and our expanded Report sheet redacts emails, IDs, passports, cards, phones, and keys locally with offline retry).
- User inputs are NOT used to train AI models. With CJ_LIO_SAFETY_FIRST=1 in production, crisis/emergency prompts trigger pinned official hotlines (110/119/120/12301/12356/12367) before any model call.

--- 5. IN-APP ONE-TAP ACCOUNT DELETION & RE-REGISTRATION (5.1.1(v)) ---
- Privacy controls: Ask Lio -> Settings -> Privacy and data (toggle AI processing, memory, location).
- Account deletion: Ask Lio -> Settings -> Account -> two-step confirmation. Immediately deletes server data across all active tables (including Build 109 focus/turn tables), wipes on-device sandbox & keychain items, and revokes Sign in with Apple tokens when enabled.
- Re-registering with the same email, Apple ID, or Google account creates a clean new account with zero prior data.

--- PAYMENTS & EXPORT ---
- No in-app payments or payment card collection in this build (eSIM/hotel screens run in guide/preview mode only; no VPN).
- Export compliance: ITSAppUsesNonExemptEncryption=false (standard TLS/HTTPS only).

Contact: hello@go2china.space
```

### 4.2 App Store Connect Review Notes — 中文对照版（供内部复核及中文沟通使用）

```text
Go2China（space.go2china.app）是面向 18 周岁及以上成年旅客的中国大陆出行本地助手。

--- 审核专用演示账号 ---
邮箱：[DEMO_EMAIL_PLACEHOLDER]
密码：[DEMO_PASSWORD_PLACEHOLDER]
请使用「邮箱 + 密码」登录（已预置 18+ 资料与示例行程，无需短信验证码）。请勿删除此演示账号；如需测试 Guideline 5.1.1(v) 账号注销与干净态重注册，请使用邮箱验证码、Sign in with Apple 或 Google 注册全新测试账号，或联系 hello@go2china.space 获取一次性测试账号。

--- 1. 境外网络测试中国行程（无需身在中国或开启 GPS）---
- 打开「问 Lio」，输入：“帮我规划北京 3 日游，包含长城和地铁建议。”
- 境外网络环境可直接完整测试，无需定位权限。
- AI 给出的行程建议不会自动保存，须由用户查看并手动确认后才写入行程。

--- 2. 测试过敏卡与纯净 ShowCard（纯本机处理）---
- 进入「工具 / 出示卡」→「食物过敏」或「帮我叫车」，即可向当地店员/司机展示大字高对比简体中文及下方旅客母语对照。
- Build 109 纯净 ShowCard 仅展示经过白名单核准的卡片正文（零对话历史、零 Focus Bar、零个人资料或过敏自由文本），展示期间自动抑制前台提醒横幅。
- 出示卡、过敏卡与加密医疗卡仅保存在本机沙盒，不上传服务器也不发给 AI 模型；设置资料中的可选敏感项（清真、过敏、行动不便等）默认跳过，仅在用户逐项勾选单独同意后保存于中国香港（已在隐私标签单列为 Sensitive Info，暂不发给 AI 模型）。

--- 3. 测试离线静态紧急卡（110 / 120）---
- 任意页面均可即时打开静态紧急卡（支持飞行模式完全离线，零登录、零联网、零大模型等待）。
- 内置中国官方应急热线（110 报警、120 急救、119 消防、122 交通事故、12308 领保、12367 移民局）一键拨号与大字简体中文求助卡，并明示不提供医疗诊断、用药建议或商业医院推广。

--- 4. 测试生成式 AI 免责提示与不良输出举报入口（Guideline 1.2 / 5.1）---
- 每条 Lio 回答底部均展示 AI 生成免责提示，提醒旅客重要出行、安全、医疗与票务信息以官方渠道为准。
- 回答下方提供「没帮上」与「补充说明」入口（每次提交前单独弹窗征得同意，仅发送问题编号与脱敏说明、不携带聊天原文；专项举报表单另支持 5 类原因及本地自动脱敏邮箱/证件/护照/卡号/手机号/密钥与离线重试）。
- 用户输入不用于训练 AI 模型。生产环境启用 CJ_LIO_SAFETY_FIRST=1 后，危机/急救/报警等高危消息在调用任何大模型前即前置置顶官方热线（110/119/120/12301/12356/12367）。

--- 5. 测试 App 内一键注销与重注册（Guideline 5.1.1(v)）---
- 隐私管理入口：「问 Lio」→「设置」→「隐私与数据」（随时管理 AI 处理、记忆与位置）。
- 账号注销入口：「问 Lio」→「设置」→「账号」→ 完成二次确认。立即触发服务端全量业务表（含 Build 109 焦点/轮次表）物理清理、本机沙盒与钥匙串擦除，并在启用时撤销 Sign in with Apple 授权令牌。
- 使用同一邮箱、Apple ID 或 Google 账号重新注册将创建全新空白账号，零历史数据残留。

--- 支付与出口合规 ---
- 当前构建无 App 内付款，不收集支付卡号（eSIM/酒店处于指引预览态，无 VPN 功能）。
- 出口合规：ITSAppUsesNonExemptEncryption=false（仅使用标准 TLS/HTTPS）。

联系邮箱：hello@go2china.space
```

### 4.3 审核专用演示账号准备清单（`[待 JT 在 ASC 与生产/预发后台配置]`）

| 检查项 | 要求 | 状态 |
|---|---|---|
| 邮箱与密码登录 | 预设专用审核邮箱并开启密码登录，**不依赖审核员接收短信 2FA 或人工转发验证码**；凭据仅填写在 ASC Review Information，严禁入库 | `[待配置]` |
| 年龄与资料 | 已完成 18+ 校验（虚构称呼与出生年月，不含真实证件/健康/手机号） | `[待配置]` |
| 预置示例数据 | 至少 1 份北京/上海 3 日示例行程、1 条非敏感旅行记忆偏好、1 张示例过敏卡/出示卡，确保审核员首开即见价值 | `[待配置]` |
| 独立环境隔离 | 不复用 JT 个人账号或真实内测用户账号；排除出错误分析抽样池 | `[待配置]` |
| 频控与可用性 | 确认演示账号在限流/准入名单内可稳定登录；审核期间不轮换密码、不误删 | `[待配置]` |
| 备用一次性注销账号 | 预备 1–2 个一次性邮箱测试号供 `Resolution Center` 响应审核员注销实测需求 | `[待配置]` |
| ASC 提审信息一致性 | 确认 ASC 填报的 Privacy Policy URL（`https://go2china.space/privacy`）、Support URL、年龄分级（18+）、App 标题与 `CFBundleDisplayName`（`Go2China`）一致 | `[待核对]` |

---

## §5 阿里云 DirectMail 邮件到达率与 DNS 配置核查记录（已同步 PR `#3689` Plan A）

### 5.1 当前已落地发信配置事实（核对自 `directmail.py` 与 `verification_email_templates.py`）

| 配置项 | 事实值 | 代码依据 |
|---|---|---|
| 服务商与地域 | 阿里云邮件推送（DirectMail），**新加坡 `ap-southeast-1`**（`dm.ap-southeast-1.aliyuncs.com`，API `2015-11-23`） | `backend/auth/cj_auth/directmail.py` |
| 发信域名与地址 | 发信子域 **`mail.go2china.space`**，地址 `noreply@mail.go2china.space`（由 `worker.env` `CJ_DIRECTMAIL_ACCOUNT_NAME` 配置），`FromAlias = Go2China` | `directmail.py`、`docs/privacy/outbound-dataflow.md` |
| 安全 `Reply-To` 配置（PR `#3689` Plan A） | `ReplyToAddress = 'false'`（避免控制台未预验证触发 `404`/`400` 拒发）；API 请求级传递 `ReplyAddress = 'admin@go2china.space'` 与 `ReplyAddressAlias = 'Go To China'`（11 字符 `< 15`，纯 ASCII 无数字） | `directmail.py`、`verification_email_templates.py` |
| 7 语模板与反垃圾优化（PR `#3689` Plan A） | 支持 **`en` / `zh` / `fr` / `ja` / `ru` / `es` / `ko`** 7 语（纯标准库解耦模块）；中性无数字主题（中文 `Go To China 验证码`、英文 `Go To China — Your verification code` 等）严格守住 iOS AutoFill 0 数字红线；精简内联 CSS `HtmlBody`（体积压降 34%–37%）+ 配套 `TextBody`，零 `<a href>`、零外图、零 JS、`ClickTrace='0'`、无 `TagName`、无 `List-Unsubscribe`；页脚落款 **`Guangzhou Chuangjing Technology Co., Ltd. · go2china.space`** | `verification_email_templates.py` |
| 人工客服/来信域 | `hello@go2china.space`（使用 **Spacemail**，根域 `go2china.space` 与发信子域 `mail.go2china.space` 严格隔离） | `docs/privacy/outbound-dataflow.md` |
| 限流与脱敏审计 | `CJ_FORMAL_SIGNIN_MAILER=directmail`、`CJ_FORMAL_SIGNIN_DAILY_ACCOUNTS`、`CJ_FORMAL_SIGNIN_DAILY_MAILS`；单次总超时 `6.0s`（connect 2s / read 4s / write 2s），不跟随重定向；失败仅打印结构化脱敏日志 `DIRECTMAIL_SEND_FAILED`（仅含 `aliyun_code`/`cause_type`/`error_type`/`http_status`/`request_id`，绝不含邮箱/验证码/AK/SK/Message） | `directmail.py`、`deploy/hk/configuration.py` |

### 5.2 实时 DNS 观测记录（2026-12-28 实测）与阿里云控制台复核命令

**2026-12-28 实时 DNS 只读查询观测结果**：

| 域名 / 记录类型 | 实测 DNS 返回值 | 核查结论 |
|---|---|---|
| `go2china.space`（根域 `TXT` SPF） | `v=spf1 include:spf.spacemail.com ~all` | 根域 Spacemail 正常，未与发信子域冲突 |
| `_dmarc.go2china.space`（根域 `TXT` DMARC） | `v=DMARC1; p=none;` | 根域已配置 DMARC（建议后续补 `rua` 监控邮箱） |
| `go2china.space`（根域 `MX`） | `0 mx1.spacemail.com.` / `0 mx2.spacemail.com.` | 正常接收 `hello@go2china.space` / `admin@go2china.space` |
| `mail.go2china.space`（发信子域 `TXT` SPF） | `v=spf1 include:spfdm-ap-southeast-1.aliyun.com -all` | 唯一一条 SPF 且严格 `-all`，匹配新加坡节点 |
| `aliyun-ap-southeast-1._domainkey.mail.go2china.space`（发信子域 `TXT` DKIM） | `v=DKIM1; k=rsa; p=MIGf...`（有效 RSA 公钥） | DKIM 公钥已发布；`[待 JT 在阿里云控制台确认状态绿灯]` |
| `_dmarc.mail.go2china.space`（发信子域 `TXT` DMARC） | `v=DMARC1;p=none;rua=mailto:dmarc_report@service.aliyun.com` | 合法 DMARC 策略；上线稳定后可评估收紧为 `p=quarantine` |
| `mail.go2china.space`（发信子域 `MX`） | `10 mxdm-ap-southeast-1.aliyun.com.` | 正常匹配新加坡节点回信/验证要求 |

**可重复执行的本地核验命令**：

```bash
# 1. 发信子域 SPF / DKIM / DMARC / MX
dig +short TXT mail.go2china.space
dig +short TXT aliyun-ap-southeast-1._domainkey.mail.go2china.space
dig +short TXT _dmarc.mail.go2china.space
dig +short MX mail.go2china.space

# 2. 根域名 Spacemail 对照核查（确保零多条 SPF 冲突）
dig +short TXT go2china.space
dig +short TXT _dmarc.go2china.space
dig +short MX go2china.space
```

### 5.3 阿里云控制台与 Gmail / Outlook / iCloud 实测到达率清单（`[待 JT 勾选回填]`）

| 核验维度 | 验收门槛与 PR `#3689` 复测要点 | 实测值（JT 勾选回填） |
|---|---|---|
| **阿里云 DirectMail 控制台状态** | 登录新加坡控制台确认 `mail.go2china.space` 域名验证=已验证，SPF/DKIM/DMARC/MX 四项全绿；确认日/月配额与 `CJ_FORMAL_SIGNIN_DAILY_MAILS` 余量充足 | `[待填：四项状态 / 日配额 / 月余量]` |
| **硬退信与投诉率** | 控制台「发送数据」近 7 天：硬退信率 **< 2%**、垃圾邮件投诉率 **< 0.1%** | `[待填]` |
| **Gmail 种子邮箱实测** | 收件箱直达率 ≥ 95%（非垃圾箱）；Show original 确认 `SPF: PASS`、`DKIM: PASS`、`DMARC: PASS`；P95 到达 ≤ 30s；核查 `Reply-To` 与页脚显示 | `[待填：落箱 / 延迟 / 认证头]` |
| **Outlook / Hotmail 种子邮箱实测** | 收件箱直达率 ≥ 95%；核查 `.eml` 原始头确认 PR `#3689` Plan A 上线后 `X-MS-Exchange-Organization-SCL` 已脱离 `SCL: 5`（目标 ≤ 1），且确认 `Reply-To` 头部表现（若新加坡节点在 `ReplyToAddress='false'` 下忽略 `ReplyAddress`，则先在控制台验证 `admin@go2china.space` 再评估开启 `ReplyToAddress='true'`） | `[待填：SCL 值 / 落箱 / Reply-To]` |
| **iCloud Mail 种子邮箱实测** | 收件箱直达率 ≥ 95%；`SPF/DKIM/DMARC` 全 `pass`；**iOS 真机键盘自动填充准确抓取 6 位验证码（而非品牌名中的 `"2"`）** | `[待填：落箱 / 延迟 / AutoFill]` |
| **QQ / 163 种子邮箱（可选）** | 确认国内常见邮箱正常入箱不拒信 | `[待填]` |
| **日志脱敏核验** | 确认 worker 日志仅输出 `DIRECTMAIL_SEND_FAILED` 结构化脱敏字段，绝无收件人邮箱、验证码、AK/SK 或响应体原文 | `[待确认]` |

---

## §6 自动化合规漂移门禁与正式提审放行签署表

### 6.1 CI 自动化门禁（已固化，防合规漂移）

- 校验脚本：`uv run --locked python -B scripts/check_app_store_compliance.py`
- 标准 `pytest` 套件：`uv run --locked python -B -m pytest -q backend/tests/test_app_store_compliance_pack.py`（自动被 `scripts/test.py` 的 `backend/tests` 发现执行）
- 门禁覆盖 4 项硬不变量：
  1. `ios/App/PrivacyInfo.xcprivacy` 全部 `NSPrivacyCollectedDataTypes` 与 `NSPrivacyTracking=false` 与本手册 §1.2 矩阵 **100% 双向集合一致**，且与 `tooling/release/app_flags.json` 联锁；
  2. `backend/storage-registry.json`（v1.33.0，含 `0081 cj_account` 与 `0082..0084` 7 张 v4 表）所有用户数据表均被服务端清理钩子/级联规则完整覆盖，且在本手册有对应删除说明；
  3. 生成式 AI 举报/免责符号（`LioAIContentReport`、`LioAIDisclosureFeature`）、安全前置拦截（`lio_safety_first.py`、`lio_safety_gate.py`）、Build 109 纯净 ShowCard / 离线紧急卡、账号注销路由（`account_cleanup_routes.py`）、Apple 撤销（`apple_revocation.py`）与 DirectMail Plan A（`directmail.py`、`verification_email_templates.py`）全部存在且本手册引用路径 **零死链**；
  4. 合规手册、隐私政策与生成的 `web/privacy.html` **零真实密钥/密码/真实用户 PII 泄露**。

### 6.2 正式提审前最终放行签署表

| # | 门禁项 | 负责方 | 阻断等级 | 状态 |
|---|---|---|---|---|
| 1 | `project.pbxproj` `Production` 与 `Beta` 均打包 `PrivacyInfo.xcprivacy`、`BetaAssets.xcassets` 与 `G2C_DEMO_BETA_PLIST=1`，且 `G2CWidgets` `Production` 对齐 entitlements | iOS / 发布线 | **P0 阻断** | `[已修（#3649 C1）]` |
| 2 | `ios/App/PrivacyInfo.xcprivacy`、ASC 15 项 Nutrition Labels、隐私政策 1.8（含 `web/privacy.html`）、`storage-registry.json` v1.33.0 双向对齐且通过 `scripts/check_app_store_compliance.py` | 合规 / 法务 | **P0 阻断** | `[已自动门禁校验]` |
| 3 | `G2CAIDisclosureEnabled=YES` 与 `G2CAnswerFeedbackEnabled=YES` 已在 `app_flags.json` 启用；Build 109 纯净 ShowCard 与离线紧急卡已合入；`CJ_LIO_SAFETY_FIRST=1` 确认上线；Wave U2 完成 `LioAIContentReportSheet` 与后端举报端点挂载 | Wave U2 / 后端 / 运维 | **P0 阻断** | `[进行中（基础披露/反馈已上线，Wave U2 挂载待合入）]` |
| 4 | 完成 §3 账号 A/B/C（含 Sign in with Apple 撤销与 Build 109 v4 表核验）L3 一键注销实测并归档前后对照表至私有仓 `JTCAO515/g2c-compliance` | JT / 运维 | **P0 阻断** | `[待实测]` |
| 5 | 确认法律意见 #2664 / B-8 对 AI 处理默认开启与跨境依据的最终结论（与 `docs/privacy/consent-screens.md` 一致） | JT / 法务 | **P0 阻断** | `[待确认]` |
| 6 | 创建审核专用演示账号，在 §4 全部粘贴前提满足后提交中/英 Review Notes（仅在 ASC 替换占位符） | JT | **P0 阻断** | `[待配置]` |
| 7 | 在阿里云控制台核对 `mail.go2china.space` 配额与四项绿灯，完成 PR `#3689` 上线后 Gmail / Outlook（SCL）/ iCloud（AutoFill）实测到达率勾选回填 | JT / 运维 | **P0 阻断** | `[DNS 已实测，收件箱与配额待回填]` |
| 8 | 自动化门禁确认本仓库、合规手册与隐私政策零密钥、零真实密码、零真实用户 PII | CI 自动化 | **P0 阻断** | `[已自动门禁校验]` |
