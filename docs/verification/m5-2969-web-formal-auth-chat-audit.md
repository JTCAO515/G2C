# M5 官网正式账号登录、浏览器聊 Lio、行程读回与账号注销工程审计与上线前核对（Issue #2969 / #3048 / #3049）

- **关联 Issue**：`#2969`（`M5 公开发售准备`），统一承接并入的 `#3048`（ADR-0011 网页登录修订）与 `#3049`（网页聊天账号注销入口）
- **基准提交**：`main @ 844f5c0aa`
- **工作分支**：`feat/m5-2969-web-auth-chat-hardening`
- **验证方式与红线声明**：全流程在本地零外部网络依赖下完成源码安全审计、最小化工程加固与自动化回归验证；**未调用任何外部付费 API / LLM / 邮件服务**，未触发线上 Vercel 或香港机部署，未修改 `web/privacy.html`、`web/chat/v4_i18n.js`、`docs/release/`、`lab/`、`liolab_sandbox/`、`ios/`、`tooling/release/app_flags.json`。
- **总体结论**：**L0/L1 工程加固与离线自动化测试全部 PASS**（`web` `npm test` `27/27` + 根目录 `scripts/test_web_*.cjs` `85/85` + `scripts.test_web_vercel_ignore` `6/6` + `scripts/handoff.py check` + `sync-facts.mjs --check`）；已完成 R1 独立审查退回的 **1 项 P0 + 3 项 P1 + 3 项 P2** 全部整改闭环；公网域名、香港正式环境开启、Apple/Google Web OAuth 正式客户端与真实跨端真机实测列于文末上线前人工核对清单（`UNRUN`，不在此 PR 内假装完成）。

---

## 一、审计发现并修复的真实工程缺陷清单

通过逐行审查 `web/api/_chat-session.js`、`web/api/chat.js`、`web/api/_form.js`、`web/chat/chat.js`、`web/chat/journey.js`、`web/chat/providers.js`、`web/chat/provider-login.js`、`web/chat/v4_focus_bar.js`、`web/chat/v4_sse_client.js`、`web/ask-lio.html` 及 `docs/adr/0011-formal-sign-in.md`，发现并修复了以下 **11 项真实缺陷与缺口**：

| # | 缺陷位置 | 真实问题与风险 | 加固修复 | 对应测试 |
|---|---|---|---|---|
| **1** | `web/api/chat.js`、`web/api/_chat-session.js` | **CSRF 防护存在多处薄弱面**：① 缺少 `Sec-Fetch-Mode`（`navigate`/`no-cors`）、`Sec-Fetch-Dest`（`document`/`iframe`）与 `Referer` 同源校验；② `X-Chat-Session`、OAuth `state` 与 `link challenge_id` 使用非常量时间 `!==` 比对；③ 缺失 `X-Chat-Session` 与换号失配混用 `409`，未显式区分 `403 csrf_required`；④ 预览域名 `VERCEL_URL` 未小写规范化。 | 引入 `crypto.timingSafeEqual` 封装 `safeEqual`；严格校验 `Host`、`Origin`、`Sec-Fetch-Site`、`Sec-Fetch-Mode`、`Sec-Fetch-Dest` 与 `Referer`；缺失 `X-Chat-Session` 返回 `403 csrf_required`，失配返回 `409 stale_session`；规范化预览 `host`。 | `formal_auth_chat_hardening.test.mjs` (#2)、`test_web_chat_api.cjs` |
| **2** | `web/api/_form.js` | **表单端点缺少跨源 CSRF 拦截（含 R1 P1-2 fail-closed 整改）**：`/api/early-access` 与 `/api/service-request` 共用的 `readForm()` 未校验 `Origin`、`Host`、`Sec-Fetch-Site`、`Sec-Fetch-Mode`、`Sec-Fetch-Dest` 与 `Referer`。 | 在 `readForm()` 新增与 `web/api/chat.js` 一致的 fail-closed `isSameOriginFormRequest()`：所有 `POST` 必须携带允许的 `Host` 且 `Origin === "https://" + host`，任何缺失、空串或跨源头均返回 `403 origin_denied`。 | `formal_auth_chat_hardening.test.mjs` (#2f)、`test_web_early_access.cjs`、`test_web_service_request.cjs` |
| **3** | `web/api/chat.js` | **401 失效会话遗留“僵尸 Cookie”**：当香港后端因退号、密码重设抬高 `demo_session_floor` 或令牌撤销对已登录请求（`timeline`/`send`/`conversations`/`journey`/`renew` 等）返回 `401` 时，浏览器仍保留未到 7 天 `Max-Age` 的 `__Host-g2c-chat` Cookie，刷新 `/chat` 或访问首页 `/api/chat?op=status` 仍误报 `authenticated: true`。 | 在 `relay(..., { clearSessionOn401: true })` 及 `grantReply()` 的 `renew` 401 分支立即下发 `Max-Age=0` 清除 `__Host-g2c-chat`。 | `formal_auth_chat_hardening.test.mjs` (#3a)、`test_web_chat_api.cjs` |
| **4** | `web/chat/chat.js`、`web/chat/session-isolation.js`、`web/api/_chat-session.js` | **401 会话过期直接销毁未发送草稿，且缺乏跨号隔离保护**：原 `sessionLost()` 触发 `resetAccount()` 会直接清空 `$('message').value` 并丢弃 `sendText()`/`replay` 因 401 失败的原文；若简单保留草稿又会导致 A 过期后 B 登录时看到 A 草稿。 | 服务端在同源响应头输出零 PII 的 HMAC 账号标签 `X-Chat-Account-Tag`（不改动 `status` JSON 结构）；客户端新增内存级 `DraftRecoveryVault`：仅在 `401` 意外过期时按 `accountTag` 暂存草稿，**仅当同一账号重登时单次恢复**，一旦退出、删号或换号为 B 登录则立即销毁（零跨号泄漏）。 | `formal_auth_chat_hardening.test.mjs` (#3d) |
| **5** | `web/chat/v4_sse_client.js`、`web/chat/chat.js`、`web/chat/journey.js` | **403 权限/吊销响应处理不完整**：① `V4SseClient.consumeTurn()` 遇 `403` 会误触发最多 4 次指数退避重试，且未保留响应体 `err.data`；② `chat.js` 与 `journey.js` 未识别认证吊销类 `403`（如 `ACCOUNT_RETIRED`/`csrf_required`/`origin_denied`），仍停留在旧聊天界面。 | `V4SseClient` 遇 `403` 立即停止（0 重试）并附带解析后的 `err.data`；新增 `isAuthRevocationError()` 精确区分会话吊销类 `403`（立即清态重登）与功能未开放类 `403`（如 Journey `feature_disabled`，保留上下文仅提示关闭）。 | `formal_auth_chat_hardening.test.mjs` (#3b, #3c, #7a, #7b) |
| **6** | `web/chat/chat.js`、`web/chat/provider-login.js`、`web/chat/journey.js`、`web/chat/v4_sse_client.js`、`web/chat/session-isolation.js` | **登出与 A→B 换号隔离不彻底（关键红线）**：① `resetAccount()` 未清理 `sessionStorage` 中的 `g2c-web-send:*`、`g2c-web-chat:*`、`g2c.web.journey.*`、`g2c.formal-link` 等账号键；② `ActionReconciler.clear()` 写回 `"[]"` 而非 `removeItem()`；③ `resetAccount()` 未清空 `#chat-choices`、`#thread-name`、`#replay`/`#reconnect`/`#older`/`#empty` DOM；④ 经 `/chat/provider-login` 换号回跳 `/chat` 时因页面重载 `activeActionSessionId` 为 `null`，未清除同标签页上一账号 `sessionStorage`；⑤ `pageshow(persisted)` bfcache 恢复未清 action history。 | 新增 `purgeAccountStorage()` 彻底清除全部账号域 `sessionStorage` 键并保留无关偏好；`ActionReconciler.clear()` 改为 `removeItem()`；`journey.destroy({ clearPending })` 清空内存与存储；`provider-login.js` 登录成功跳回前先清旧号存储；`chat.js` 通过 `g2c.web.active_session` 检测跨导航换号并在 `resetAccount()` 全量清空 DOM、定时轮询、所有 `inflight` 请求/SSE 流、Focus Bar、Journey 与弹窗。 | `formal_auth_chat_hardening.test.mjs` (#4, #8) |
| **7** | `web/chat/chat.js`、`web/chat/session-isolation.js` | **不确定发送恢复与回执校验边界瑕疵**：① `sendText()` 与 `replay` 仅检查 `version` 与 `message_id`，未校验回执 `conversation_id` 格式及与当前 `selectedChat` 一致性；② `replay` 遇到明确拒收（`400/403/413/415/429/503 busy`）时未退出 `pending` 并将草稿退回输入框，而是卡在 `uncertain`；③ 未确认发送气泡在 UI 上缺少待确认状态标识。 | 新增 `validateMessageReceipt()` 严格校验版本、原 `message_id` 与合法/匹配 `conversation_id`；补齐 `replay` 明确拒收恢复草稿逻辑与 401 草稿暂存；为未确认消息气泡增加 `.pending-turn` 与 `.pending-state` 明确提示，绝不假装写入成功。 | `formal_auth_chat_hardening.test.mjs` (#5, #8) |
| **8** | `web/chat/providers.js`、`web/chat/chat.js`、`web/api/chat.js` | **登录选项、语言契约与卸载边界瑕疵**：① `mountProviders()` 未返回 cleanup 函数导致卸载后微任务 `onLink` 无法取消，且依赖全局 `document`/`sessionStorage` 难以独立单测；② `chat.js` `challenge` 直接发送 8 语种 `locale`（含 `de`），未按 7 语种邮件模板降级；③ `boot` 直接绑定为点击回调会收到 `MouseEvent` 首参。 | `mountProviders()` 返回真正可取消微任务的 cleanup 函数并支持依赖注入；`challenge` 改用 `toLegacyWireLocale(locale)` 并在服务端校验邮箱与合法语言标签；重连按钮改为 `() => boot()`。 | `formal_auth_chat_hardening.test.mjs` (#1) |
| **9** | `web/api/chat.js`、`web/api/_chat-session.js` | **缺少网页端账号注销后端中转（#3049，含 R1 P0-1 / P2-1 / P2-3 契约对齐）**：`web/api/chat.js` 无任何注销操作，无法对接香港既有 `CLEANUP-API@1` / `CLEANUP-DEVICE@4` / `CJ-CLEANUP-PROGRESS-READ`。 | 新增 4 个同源受 CSRF 保护操作：`POST ?op=cleanup-prepare`、`GET ?op=cleanup-preparation`、`POST ?op=cleanup-confirm`、`GET ?op=cleanup-progress`；跨端 Bearer 分支严格解包香港 `CurrentAccountCleanupProgressResponse`（`{ request_id, progress: { operation_id, revision, status, steps, reasons } }`），支持 `awaiting_revocation` 与 192 字符 `step.target`；`cleanupError()` 对齐 HK `ErrorResponse` 的 `error.recovery`；`progress_token` 仅密封在 HttpOnly `SameSite=Strict` `__Host-g2c-cleanup` Cookie 永不暴露给前端 JS；跨号提交/查进度拦截 `403 cleanup_account_mismatch`；防路径穿越；确认撤权或 503 回查发现撤权时立即清除 `__Host-g2c-chat`/`__Host-g2c-login` 并升级 24h `progress` Cookie。 | `formal_auth_chat_hardening.test.mjs` (#6a)、`test_web_chat_api.cjs` |
| **10** | `web/chat/account-cleanup.js`、`web/ask-lio.html`、`web/chat/chat.css`、`web/chat/chat.js` | **缺少网页端账号注销 UI 入口与状态机（#3049，含 R1 P0-1 / P1-1 / P2-3 整改）**：登录后的聊天页无账号注销入口，无法完成二次确认、不确定结果回查与如实进度展示。 | 新增纯 ES 模块 `web/chat/account-cleanup.js` 与 `#account-delete-open` / `#account-delete-dialog`（零内联脚本/样式、零不安全 DOM 槽、全部文案通过 `permitsText()`）：① 取消绝不提交；② 需勾选不可逆知情 + 手动输入 `DELETE_ACCOUNT` 二次确认；③ 换号/登出自动关闭并清空状态；④ 准备/确认结果未知时仅按原 `action_id`/`operation_id` 回查，绝不重发或新造 ID；⑤ 修复 `blocked` 后刷新不恢复空白 `progress` 死锁并提供返回 `overview` 入口；⑥ 如实区分 `awaiting_revocation`/等待确认/已暂停/`unknown`（优先于 `online_status: complete`）/受理处理中/线上存储完成，**永不把跨端或本端 `complete` 显示为全链路删完且恒展示 30 天滚动备份、其他设备与外部留存义务**。 | `formal_auth_chat_hardening.test.mjs` (#6b, #6c, #7d, #7e, #7f)、`v4_focus_first.test.mjs` (#2) |
| **11** | `docs/adr/0011-formal-sign-in.md` | **ADR-0011 与已批准的网页登录现状不一致（#3048）**：第 105 行仍写「不做网页登录（因此不需要 Apple Service ID）」，未反映 JT 2026-12-10 批准的网页登录范围与受众配置。 | 修订 ADR-0011 增补头、第 4 条（Apple/Google Web 受众与回调）、第 7 条（网页端 `CLEANUP-API@1` 注销与 Apple 撤销原生边界）、决定来源（JT 2026-12-10 reminders 937/1059/1070/1075/1077）、「不做」与「必须 JT 本人做」段落。 | `formal_auth_chat_hardening.test.mjs` (#1f) |

---

## 二、逐条对照 Issue #2969（含 #3048 / #3049）验证矩阵

| 来源票 | 验收项 | 当前状态 | 工程与测试证据 |
|---|---|---|---|
| `#2969` | 网页只对接香港正式账号选项和登录会话，清晰展示注册、绑定、找回及暂未开放状态，且与演示页严格分离 | **工程 + L0/L1 PASS** | `web/api/chat.js` 仅接受 `ACCOUNT-session.1`（拒收 `DEMO-invite-session.2` 与 `op=invite`）；`options` 按香港返回与 Web OAuth 配置取交集；`providers.js` 与 `chat.js` 清晰展示未开放状态、注册/找回/关联流程；官网首页免登录演示不调用登录/发消息接口。见 `formal_auth_chat_hardening.test.mjs` (#1)。 |
| `#2969` | 验证 CSRF、过期会话（401/403）与换号隔离 | **工程 + L0/L1 PASS** | 完整覆盖 `Host`/`Origin`/Fetch Metadata/`Referer`/`Content-Type`/`X-Chat-Session` 常量时间校验及 `_form.js` 跨源拦截；上游 401 清除僵尸 Cookie、`V4SseClient` 403 零重试停止、同号草稿安全恢复与换号销毁；A→B 内存/DOM/Focus Bar/Decision L/Menu R/Journey/ActionReconciler/`sessionStorage`/Cookie 全量清零隔离。见 `formal_auth_chat_hardening.test.mjs` (#2, #3, #4, #7) 与 `test_web_chat_api.cjs`。 |
| `#2969` | 从官网进入中英聊天，读取同账号会话、来源与服务端规划结果，按原消息恢复不确定发送，确认写入以服务器回执为准 | **工程 + L0/L1 PASS** | 字节级 `LIO-message.4` 透传、原 `message_id` + `input_sha256` 查回、`validateMessageReceipt()` 强校验服务器回执（含 `conversation_id`）、`replay` 明确拒收恢复草稿、`ActionReconciler` 与 `journey.js` 原 `action_id` 对账。见 `formal_auth_chat_hardening.test.mjs` (#5, #7c) 与 `v4_focus_first.test.mjs`。 |
| `#3048` | 修订 ADR-0011 第 105 行及「只有 App 登录」段落，写明网页登录范围（Apple Services ID / Google Web client ID）与 JT 12-10 批准出处 | **已完成 PASS** | [docs/adr/0011-formal-sign-in.md](../adr/0011-formal-sign-in.md) 已完成全部相关段落修订并通过断言校验。 |
| `#3049` | `[L1]` 取消不提交，换号不能操作前一账号，结果未知只回查原请求 | **工程 + L0/L1 PASS** | `web/chat/account-cleanup.js` + `web/api/chat.js` 完整实现并通过全部对抗测试（含跨号重放 `__Host-g2c-cleanup` Cookie 拒绝 `403 cleanup_account_mismatch`）。见 `formal_auth_chat_hardening.test.mjs` (#6, #7d) 与 `test_web_chat_api.cjs`。 |
| `#3049` | `[L1]` 跨端读回清理进度，不把受理显示为删完 | **工程 + L0/L1 PASS** | 支持受限 `Cleanup` 令牌进度回查与已登录 `Bearer` `/v1/account-cleanup-progress` 跨端查询；`describeCleanupProgress()` 与 UI 明确区分受理处理中/线上存储完成，并显式展示 30 天滚动备份、其他设备与外部留存义务。见 `formal_auth_chat_hardening.test.mjs` (#6)。 |
| `#2969` | 同一提交经独审及相关 CI，官网域名验证登录页、聊天页与资源 | **待合并与部署后验证（UNRUN）** | 本 PR 合入后由 `ci.yml` + `deploy-web.yml` 构建上线再核公网域名。 |
| `#2969` / `#3049` | 已准入独立账号从公网登录、提问、App 续聊核对同一行程、真实注销入口与隐私政策第 8 节一致性 | **待人工实测与 JT 签字（UNRUN）** | 见第三节上线前人工核对清单；本 PR 严禁修改 `web/privacy.html`（政策更新须 JT 审定）。 |

---

## 三、本地自动化验证实测记录

```text
cd web && npm test
  -> 27/27 PASS (formal_auth_chat_hardening.test.mjs: 8/8, v4_focus_first.test.mjs: 19/19)

node --test scripts/test_web_*.cjs
  -> 85/85 PASS (含 test_web_chat_api.cjs 12/12, test_web_chat_journey.cjs 3/3, test_web_early_access.cjs 10/10, test_web_service_request.cjs 23/23 等)

python3 -B -m unittest -v scripts.test_web_vercel_ignore
  -> 6/6 OK

python3 -B scripts/handoff.py check
  -> PASS

node web/scripts/sync-facts.mjs --check
  -> PASS (All 6 fact snapshots match canonical sources)
```

---

## 四、公网开放前人工实测与配置核对清单（UNRUN）

以下事项依赖香港生产机、Vercel 生产环境变量、Apple/Google 正式 Web OAuth 后台配置及 JT 签字，须在正式对外开放前逐项完成并分开记录：

1. **香港后端与 Vercel 环境变量核对**：
   - 香港 API / Worker：`CJ_FORMAL_SIGNIN_METHODS`、`CJ_FORMAL_SIGNIN_ADMISSION`、`CJ_FORMAL_SIGNIN_APPLE_WEB_AUDIENCE`（Apple Services ID）、`CJ_FORMAL_SIGNIN_GOOGLE_WEB_AUDIENCE`（Google Web OAuth Client ID）、`CLEANUP-API@1` 宿主清理网关开启状态。
   - Vercel `go2china`（`hkg1`）：`G2C_WEB_CHAT_ENABLED=1`、`G2C_WEB_SESSION_KEY`（32 字节 base64url）、`G2C_WEB_APPLE_CLIENT_ID`、`G2C_WEB_GOOGLE_CLIENT_ID`。
   - 核对 Apple Services ID 已关联原生主 App ID 且 Return URL 精确为 `https://go2china.space/chat/provider-login`；核对 Google Web OAuth Client 已登记 JavaScript Origin `https://go2china.space`。
2. **公网域名与响应头核验**：
   - `GET https://go2china.space/login`、`/chat`、`/chat/provider-login`、`GET /api/chat?op=options` 返回 200 且响应头携带严格 CSP、`Cache-Control: private, no-store`、`Referrer-Policy: no-referrer`、`X-Frame-Options: DENY`、`X-Content-Type-Options: nosniff`。
3. **三种正式身份真实账号公网实测（独立已准入账号）**：
   - 分别用 Apple、Google、邮箱+密码 / 邮箱验证码在公网浏览器登录 `go2china.space/login`，确认：
     - 同一提供方在 Web 与 iOS App 映射至同一 `sub` 与 G2C 账号；
     - 异提供方同已验证邮箱正确触发 `409 ACCOUNT_LINK_REQUIRED` 邮箱验证码关联流程；
     - 在浏览器中英提问并接收真实模型回答、来源与服务端规划结果；
     - 打开 iOS App 续聊同一对话并核对同一份行程（Web→App 与 App→Web 双向验证）；
     - 浏览器内执行 A→B 换号及双标签页切换，确认零消息/行程/Focus Bar/草稿残留。
4. **网页端账号注销真实入口与隐私政策一致（#3049 `[L2]`）**：
   - 另行获授权后，使用专用一次性测试账号验证：取消不提交 → 二次输入 `DELETE_ACCOUNT` 确认 → 业务会话立即失效 → 浏览器与 App 跨端读回真实清理进度（不把受理显示为删完）。
   - 由 JT 审定并签字后，再单独提交隐私政策第 8 节（`docs/privacy/privacy-policy.md` 及生成的 `web/privacy.html`）更新，说明网页端自助注销入口与 Apple 原生撤销说明。
