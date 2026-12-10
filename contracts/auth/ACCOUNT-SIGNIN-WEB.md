# Web 客户端使用正式登录（拟议增补）

**状态：proposed，待审。** 供身份、香港发布和 Web 负责人审定测试及上线范围。基础契约为 [ACCOUNT-SIGNIN@1](ACCOUNT-SIGNIN-V1.md) 和 [账户密码增补 @1.1](ACCOUNT-SIGNIN-V1.1.md)，身份绑定按 [ADR-0011](../../docs/adr/0011-formal-sign-in.md)，密码按 [ADR-0013](../../docs/adr/0013-password-sign-in.md)。本提议增加 Apple 和 Google 身份令牌可面向的 Web 客户端。现有请求、回执版本、账号签发方、已验证邮箱规则、准入、同一账号的额度和撤销检查继续适用。

## 客户端和回调

每个提供方用现有 `CJ_FORMAL_SIGNIN_*_AUDIENCE` 指定原生客户端。以下 worker 键各允许一个明确且区别于该原生客户端的值。缺少 Web 键时只接受相应的原生客户端。不用 Web 受众时整行删掉该键；键存在但值为空（`KEY=`）或格式不对时，worker 拒绝启动，不会退回只用原生客户端。浏览器不能通过请求参数决定 worker 的受众列表。

| 提供方 | 香港 worker 的 Web 键 | 网站匹配配置 | 拟开放的登录来源 |
| --- | --- | --- | --- |
| Apple | `CJ_FORMAL_SIGNIN_APPLE_WEB_AUDIENCE` | `G2C_WEB_APPLE_CLIENT_ID` | 与原生主 App ID 正确关联的 Services ID。官方后台登记精确 HTTPS Return URL `https://go2china.space/chat/provider-login`。 |
| Google | `CJ_FORMAL_SIGNIN_GOOGLE_WEB_AUDIENCE` | `G2C_WEB_GOOGLE_CLIENT_ID` | 同一产品的 Google Web OAuth 客户端。登记 JavaScript Origin `https://go2china.space`，网站 SDK 在该来源处理 credential 回调。 |

上线前核对最终域名和应用注册记录。Web 端在提供方的正式方式及该 Web 客户端都就绪时展示相应按钮。浏览器与同源服务保持短时登录事务，关联提供方、随机 state 和本次 nonce。Apple 回调的 state 必须匹配；Google 的 credential 同样必须通过原事务及 nonce 的服务端校验。

## 验证、账号归属与回收

- 使用相应提供方的官方密钥集校验 RS256 签名、kid、签发时间和期限。Apple 的 issuer 为 `https://appleid.apple.com`，Google 仅接受基础契约约定的两种 issuer。令牌的 `aud` 必须是一个字符串，且严格等于**该提供方**的原生或登记的 Web 客户端；数组和另一提供方的 audience 均拒绝。Google 有 `azp` 时它必须等于这枚令牌的已验证 `aud`。
- 继续调用现有 `POST /v2/account-signin-nonces`，提供方收到 nonce 的 SHA-256；会话请求使用原 nonce、nonce_id 和 ID token。worker 先验签和 nonce claim，再按现有数据库规则原子消费未使用且未过期的挑战。token 或挑战错误沿用统一拒绝，依赖故障沿用不可用响应。
- 绑定键仍是提供方和该提供方的 `sub` 摘要。App 与 Web 的同一提供方身份必须给出相同 `sub`、回到同一个 G2C subject/owner；两端各自持有该账号签发的会话。若是**不同提供方**的新身份，对应已绑定的验证邮箱时，按 @1 的 409 换绑流程验证邮箱后才能绑定，还须满足账号有效且尚未绑定该提供方。邮箱未验证、Apple 中转邮箱、非受信 Google 邮箱均按 @1 处理。
- 一个账号每种提供方最多一个身份。若同一提供方为两端返回不同 `sub`，即使邮箱相同并完成邮箱验证，也可能在绑定阶段因已有该提供方身份而被拒。若没有可关联的验证邮箱，在开放准入下还可能取到不同账号。两种情况都不满足跨端验收，须关闭对应 Web 入口，核对客户端关联；不按邮箱、设备、报名表记录或本地缓存自动合并。
- 网页退出清除该浏览器的会话。已签发令牌仍受原有效期、session floor、停用和账号退役约束。账号注销及 Apple 令牌撤销沿用 App 的重新授权：只用原生客户端新取的授权码和原生主 audience。不能用 Web Services ID 的授权码调用此路径。Google 登入只校验 ID token，不获取其离线授权。网页端独立执行提供方授权撤销不在本增补范围内。

## 实施、验收和回滚

1. 在合成环境覆盖原生单值兼容、Web 显式受众、同提供方同 `sub`、跨受众 `azp`、数组 `aud`、错 issuer/签名、nonce 重放与退役账号。检查 Apple 的撤销 client ID 仍是原生值。
2. 真实试验按已批准的环境、账号名单、期限、一次性验证与清理方式执行。正式账号外测前须明确覆盖浏览器身份提供方、网站中转和香港后端的凭据及业务数据流、实际处理地域、保留和隐私告知；沿用获准的同意、限额及日志脱敏规则。现有 App、官网报名或代码候选的授权不自动延伸到真实 Web 聊天与外部用户。身份令牌、授权码、密码、会话密钥和可识别的账号信息不写入公开验收证据。
3. 各提供方分别验证 App→Web、Web→App：用同一受邀账号继续同一段聊天、读回同一份已确认的行程、退出/换号隔离，并验证撤销后两端旧会话按原规则失效。同一设备登录成功只覆盖该次会话。验收记录区分合成验证、真实提供方登录与真实跨端数据。
4. 关闭 Web 增量及换镜像是两个操作。按[运维说明](../../deploy/release-tools/README.md)先关网页按钮、移除该提供方新增的 worker 键，保留现役镜像并核对原生登录。另行回滚镜像或 quick-restore 前，执行完整配置检查，两个既有 rollback-check 均须退出 0，满足完整发布门禁后才可切换。
