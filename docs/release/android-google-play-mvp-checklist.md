# Go2China (G2C) Android Google Play MVP 提审与合规核对清单（Build 110 / B110-6）

- **目标包名（Release Application ID）**：`space.go2china.app`
- **正式生产 API 域名（Release `BuildConfig.G2C_API_HOST` 默认值）**：`api.go2china.space`（支持外部 `-Pg2cApiHost` / `G2C_API_HOST` 白名单注入；Release 严禁切回 `api-beta.go2china.space`）
- **技术底座**：原生 Kotlin 2.1.21 + Jetpack Compose (Material3)，`minSdk 26` / `targetSdk 35` / `compileSdk 35`（零 KMP 重写、零 TWA 套壳）
- **发布主体**：香港有限公司（Google Play Organization 组织企业开发者账号）
- **适用范围**：Android Google Play MVP 上架前工程、安全、合规、商业与运营全量核验（严禁在未获人工封包指令前自动上传 Play Console）

---

## 零、Google Play 提审前必过硬阻断前置门禁（Pre-Submission Hard Blockers）

- [ ] **【硬阻断 #1】`api.go2china.space` 正式 DNS / TLS 证书与 `/health/ready` HTTP 200 验收**：
  - 当前实测 `https://api.go2china.space/health/ready` 存在 TLS 握手失败（`curl` exit code `35`），正式域证书/网关尚待运维就位；
  - **绝对红线**：严禁为跑测或提审将 Release 默认域名切回 `api-beta.go2china.space`！`android/app/build.gradle.kts` 已锁定 Release 默认 `G2C_API_HOST = "api.go2china.space"`，支持外部通过环境变量 `G2C_API_HOST` 或 Gradle 属性 `-Pg2cApiHost=<host>` 注入白名单 `*.go2china.space` 域名，并在 Release 变体代码级 fail-closed 拦截 `api-beta.go2china.space` 误注入；
  - **放行条件**：须由运维完成 `api.go2china.space` 正式 DNS 解析、有效公信 CA TLS 证书签发与部署，并实测 `curl -fsS https://api.go2china.space/health/ready` 稳定返回 `HTTP 200` 且真机 Release 包登录/对话/行程链路全通后，方可提交 Google Play 审核。
- [ ] **【硬阻断 #2】Google Play MVP 登录流无空壳/死入口核验**：
  - Release 生产包主登录链路为全功能可用「邮箱密码 / 6 位邮箱验证码」登录；
  - 当未注入外部第三方 OAuth 适配器（`HkSignInProviderRegistry.adapters` 为空）时，`SignInOptionsModel.visibleThirdPartyProviders(isDebugBuild = false)` 自动隐藏不可用的第三方按钮，**绝不在生产登录页展示「Google / Apple · 暂不可用」死按钮或空壳入口**；
  - Release 生产包同时自动隐藏 `BETA` 测试角标、内部测试邀请码入口及「请使用测试资料」文案，避免触发 Google Play 机审/人工审「测试版/残缺功能」拒审。

---

## 一、香港有限公司企业 Google Play 开发者号与签名配置

- [ ] **组织账号主体核验**：
  - 使用香港有限公司（Hong Kong Limited Company）营业执照 / 商业登记证（BR）与 D-U-N-S 编号完成 Google Play Organization 开发者账号身份验证；
  - 确认账号类型为 **Organization（组织）**——可合法豁免新注册个人开发者账号的「14 天 12 名测试者封闭测试」前置门槛，审核通过后可直接发布正式版；
  - 绑定香港公司收款账户（HKD / USD），同步完成税务资料提交。
- [ ] **Google Play App Signing 与外部 Keystore 注入（严禁密钥入仓）**：
  - 仓库内 **绝对不提交** 任何 `.jks` / `.keystore` / `google-services.json` 密钥文件或硬编码口令；
  - 正式构建通过外部环境变量或 Gradle 属性注入上传签名（Upload Key）：
    - `G2C_RELEASE_STORE_FILE`（或 `-Pg2cReleaseStoreFile=...`）
    - `G2C_RELEASE_STORE_PASSWORD`（或 `-Pg2cReleaseStorePassword=...`）
    - `G2C_RELEASE_KEY_ALIAS`（或 `-Pg2cReleaseKeyAlias=...`）
    - `G2C_RELEASE_KEY_PASSWORD`（或 `-Pg2cReleaseKeyPassword=...`）
  - 首次上传 `.aab` 时启用 **Google Play App Signing**，并从 Play Console → Setup → App signing 导出正式 **App signing key certificate SHA-256 fingerprint**。
- [ ] **R8 / ProGuard 混淆与映射文件**：
  - `release` 构建已启用 `isMinifyEnabled = true` 与 `isShrinkResources = true`，规则位于 `android/app/proguard-rules.pro`；
  - 每次提交 `.aab` 同步上传 `mapping.txt`（符号映射文件）至 Play Console 以便排查崩溃；
  - 验证 Release 包内 `android:debuggable="false"`、`android:allowBackup="false"`、`android:usesCleartextTraffic="false"`。
- [ ] **Android App Links (`go2china.space`) 验证**：
  - `release` 清单已配置 `<intent-filter android:autoVerify="true">`（覆盖 `go2china.space` 与 `www.go2china.space` 的 `/t/`、`/plan`、`/wallet`、`/start`、`/tickets/`、`/tools/`）；
  - 上架前在官网发布 `https://go2china.space/.well-known/assetlinks.json`，填入 `package_name: "space.go2china.app"` 与 Play App Signing SHA-256 指纹，并使用 `adb shell pm verify-app-links --re-verify space.go2china.app` 验证返回 `verified`。

---

## 二、Google Play Data Safety（数据安全表单）核对矩阵

| 数据类别 | 是否收集 | 是否与第三方共享 | 加密传输 | 端侧存储与隔离说明 |
|---|---|---|---|---|
| 邮箱地址 / 账号凭证 | 是（仅用于登录同步） | 否（绝不出售或用于广告） | 是（TLS / HTTPS） | Android Keystore AES-GCM 加密持久化（`EncryptedSessionStore`），`allowBackup="false"` |
| 对话与翻译内容（用户输入） | 是（仅开启 AI 授权后） | 仅按用户明示授权发往白名单 AI 推理服务商 | 是（TLS / HTTPS） | 客户端 AI 授权开关默认关闭；严守 ADR-0020 零模型权重训练、零 Anthropic |
| 精确/粗略位置 | 可选（按需申请） | 否 | 是（仅主动调用附近搜索时） | 拒绝定位权限时可按地名搜索，绝不后台静默采集位置 |
| 麦克风语音 | 可选（按住说触发） | 仅语音转写 | 是 | 仅在用户主动触发语音工具时按需申请 `RECORD_AUDIO` |
| 护照号 / 房号 / 手机号 / 过敏原话 | **禁止进入公开面/推送/日志/分享链** | **绝不共享** | N/A | R12 `PublicShowCardSanitizer`、`G2CPushMessageRouter` 与 `LioV4FocusBasis` 代码级强拦截 |
| 诊断与崩溃 | 仅最小技术状态（无 PII） | 否 | 是 | Release 构建 R8 裁剪 `Log.d`/`Log.v`，HTTP 层严禁打印请求体与凭证 |

- [ ] 隐私政策链接已指向正式线上页面（`https://go2china.space/privacy`），且与 App 内「设置 → 隐私与授权」说明保持一致。
- [ ] Play Console 权限声明检查：`POST_NOTIFICATIONS`（行程与放票提醒）、`ACCESS_COARSE_LOCATION`/`ACCESS_FINE_LOCATION`（仅前台地图与附近工具）、`RECORD_AUDIO`（仅按住说话翻译），**无后台定位、无通讯录、无短信读取权限**。

---

## 三、Google Play AI-Generated Content Policy（生成式 AI 合规）核对

- [ ] **显著 AI 生成内容免责提示**：
  - Lio 每条已完成的回复下方均展示 8 语本地化免责声明（`ai_content_disclaimer`："AI-generated and may be wrong. Double-check important travel rules and bookings."）。
- [ ] **站内用户举报 / 反馈入口（Google Play 强制要求）**：
  - 每条已完成的 Lio 回复均附带显式 **「举报 / 反馈 AI 内容 / Report AI reply」** 操作入口，直接关联 `messageId` 跳转至 `HkMeScreen` 的 `FeedbackPanel` 提交问题内容举报。
- [ ] **防幻觉与非医疗边界**：
  - `AnswerBlock.v2` 严格执行封闭 Schema 校验（未知块类型 fail-closed，过期限时报价/实时卡片自动降级为明确过期提示 prose，不展示旧价格）；
  - 离线紧急求助卡（110/120/119/122/12308/12367）明确声明仅提供官方紧急电话，不作医学诊断、不推荐药物或商业诊所；
  - 所有 AI 供应商严格遵循 ADR-0020 白名单（零 Anthropic、零高德数据入训）。

---

## 四、Google Play Account Deletion Policy（账号与数据注销入口）核对

- [ ] **App 内注销与撤回入口**：
  - 入口路径 1：`设置 → 注销账号与删除数据`（`SettingsScreen.kt`）明确告知注销流程并引导至 `我的 → 隐私与记忆` 与官方网页删除入口；
  - 入口路径 2：`我的 → 隐私与记忆` 支持随时撤回记忆/对话审阅授权、停用或管理已存记忆，底层已完整实现 `CLEANUP-API@1`（`CleanupHost.kt` / `Erasure.kt`）与登出清理全部本机 Keystore/提醒状态；
- [ ] **Play Console 必填外部网页注销 URL**：
  - 在 Play Console → App content → Account deletion 填写公开可访问网页入口：`https://go2china.space/account-deletion`（无需打开 App 即可由用户发起或了解完整账号与关联数据删除步骤，保留期与不可逆说明清晰可见）。

---

## 五、商业化开关、10 大官方场馆零返佣与硬件防呆核对

- [ ] **默认 Fail-Closed 商业开关**：
  - `BuildConfig.G2C_COMMERCE_ESIM_ENABLED` 默认 `false`（未通过外部构建参数开启时仅展示信息指引 + 兼容性自检 + 离线 LPA 解析）；
  - `BuildConfig.G2C_COMMERCE_L1_AFFILIATE_ENABLED` 默认 `false`（未开启时不附带任何联盟追踪参数；开启后经 Chrome Custom Tabs 仅放行显式 HTTPS 合作伙伴白名单主机，并附带零 PII 匿名 HMAC `sub_id`）。
- [ ] **10 大官方独家场馆零返佣中立红线（ADR-0018 R11）**：
  - 故宫博物院、中国国家博物馆、毛主席纪念堂、天安门城楼、天安门广场、陕西历史博物馆、恭王府博物馆、西安碑林博物馆、成都博物馆、上海博物馆东馆均由 `AnswerBlockV2Validator` 与 `CustomTabsL1Router` 双重代码级锁定：严禁出现 `commerce_action_card` 或任何返佣参数，仅展示零返佣官方预约渠道；
  - 地点推荐排序 `NeutralPlaceRanker` 物理隔离一切佣金/利润字段。
- [ ] **Android eUICC 硬件防呆（零流失）**：
  - 进入 eSIM 页面自动调用 `EuiccManager`（`PackageManager.FEATURE_TELEPHONY_EUICC` + `EuiccManager.isEnabled`）；
  - 不支持 eSIM 或运营商锁网的 Android 机型强阻断 eSIM 下单并自动切换展示中国主要入境机场实体 SIM 柜台（PEK/PKX/PVG/SHA/CAN/SZX/TFU/CTU/XIY）与合规 `+86` 副号指引；
  - 全部 8 语文案均经单测扫描，零违规网络连接措辞。
- [ ] **Google Play Payments 政策边界**：
  - eSIM、酒店、接机等现实世界/线下实体旅行服务适用 Google Play Payments Policy 现实世界商品豁免；
  - 若后续 Android v1.1 引入站内数字 Trip Pass 购买，须另行接入 Google Play Billing Library 并以香港公司申请 15% 小微费率档（MVP 阶段不提供站内数字商品支付，仅支持跨端账号权益同步）。

---

## 六、中国大陆 / 非 GMS 设备降级与提审前必跑自动化门禁

- [ ] **无 GMS 环境兜底**：
  - 无 `google-services.json` 或无 GMS 环境下可安全编译与运行（`G2CPushHost` 自动保持 fail-closed 未配置态）；
  - 无 Chrome 浏览器时 `CustomTabsLauncher` 自动降级为系统默认浏览器 `ACTION_VIEW`；
  - 登录保留邮箱验证码/密码主链路，离线紧急卡、离线路书、R12 中文出示卡、地铁图 100% 断网可用。
- [ ] **提审前必跑本地/CI 验证命令**：
  1. `cd android && ./gradlew testDebugUnitTest`（含 `AnswerBlock.v2` 黄金语料、v4 Focus、Trip Plan E、R12 ShowCard、8 语 XML 完整性、eUICC 防呆、Custom Tabs L1、FCM 骨架、App Links 全量单测）
  2. `cd android && ./gradlew -Pg2cHk=true testHkUnitTest testHkProbeUnitTest`
  3. `cd android && ./gradlew testReleaseUnitTest assembleRelease`（验证 Release 编译 + R8 混淆与资源裁剪零错误）
  4. `uv run --locked python -B scripts/check_contract.py`（确保仓库既有契约 100% 绿灯，零破坏）
  5. 真机抽测（Pixel + Samsung + 小米国际版）：验证冷启动、8 语切换、Trip Plan E 此刻/全程切换、R12 司机出示卡、eUICC 检测分支、`go2china.space` App Links 唤起。
