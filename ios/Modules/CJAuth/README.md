# CJAuth 与 App 登录

[Package.swift](Package.swift) 分别导出登录流程 `CJAuth`、[Supabase 适配器](SDK-ADAPTER.md)、会话 `CJSession` 和消息密钥 `CJMessageKeys`。包中包含适配器不能证明某个构建正在使用它。

Beta 正式登录从 [DemoBetaApp](../../App/DemoBetaApp.swift) 进入 [AccountSignInClient](../../App/AccountSignInClient.swift)，可用方式取决于构建开关、客户端配置和服务端返回。见 [ADR-0011](../../../docs/adr/0011-formal-sign-in.md)、[邮箱与密码](../../../docs/adr/0013-password-sign-in.md) 和 [App 本地验收](../../App/README.md)。模拟提供方无法验证真实登录。

## 可用接口与边界

下列约束描述核心登录流程（原候选 `4836dff`），适配器、会话存储和 App 接入各有独立边界。

- AuthAction：邮箱登录/注册/验证/请求恢复/重置密码，以及 Google/Apple 登录。
- AuthSDKAdapter：SDK 实现的边界。adapter 自己管理安全输入、平台 UI、
  秘密、回调合法性、nonce/state/PKCE、凭据存储及脱敏错误；核心流程不接收密码/token/URL。
- 核心 product 提供的 UnconfiguredSDKAdapter 对所有入口返回 missingConfiguration，
  run 不调用 perform。没有可设置为“已配置”的默认开关或生产假登录出口。
- AuthFlow：MainActor 上捕获 per-instance/per-generation/per-operation attempt，
  await 后复核；取消/替换/失效后的回调与重复回调无效。purpose 不匹配显式失败，
  恢复结果不能当登录结果。identityNeedsServerCheck 只是待服务端验证，所有状态下
  canUseRestrictedBusiness 恒 false；Google/Apple 返回身份不等于受邀。
- begin/accept 提供受控 SDK callback 接缝，不是 URL parser。adapter 必须保存原
  attempt，验证原 provider/purpose 后提交，禁止用当前 attempt 给旧 URL 贴标。
  本地 UUID 是关联标识，绝非 OAuth state、nonce、业务 ID 或凭据。
- cancel(attempt) 是本地取消；host 要在关闭流程时显式调用，不能只取消 Swift Task。
  invalidateIdentity 用于退出/切号/新身份生命周期/明确失效。它不持有也不删除
  会话、缓存或 UI；未来 host 必须同步执行 AUTH/UI 双重屏障。语言不属于身份输入。
- 网络未知不变成明确拒绝或远端撤销。核心流程不持有凭据，因此不可能把网络未知当作
  删除凭据的指令；仍需真实 SDK adapter 证明此行为。

## 复现与证据

从仓库根目录运行 `swift test --force-resolved-versions --package-path ios/Modules/CJAuth`。测试目标与覆盖范围见[包清单](Package.swift)，CI 的主机测试与 App 验收分开，详见 [iOS 指南](../../README.md)。

### 早期核心流程记录

2026-10-21，本机 macOS/arm64，Swift 6.4：build PASS，Swift Testing 8/8 PASS。
输出见[归档](https://github.com/JTCAO515/G2C/blob/evidence-archive-2026-10-27/ios/Modules/CJAuth/evidence/swift-test.txt)；XCTest 的 0 tests 是另一 runner，实际 Swift Testing
输出为 8 项。首次默认缓存因 sandbox 不可写失败，随后指定可写临时缓存修复；
只读全局 SwiftPM 缓存警告保留。未更改全局配置。
测试 adapter 仅存在测试 target，无网络、账号、SDK；覆盖缺配置零调用、取消/重复、
回调用途、跨 provider 替换、跨实例、身份失效、独立邮箱结果及真实 async 挂起晚到。
既有 Python 契约未改，证据复用。

4836dff 当时未验项（SDK 本地编译现由新差额补齐）：iOS simulator/device、实际页面/host 注册、浏览器 OAuth、
Apple 能力、nonce/state/PKCE 校验、邮件、真实注册/恢复、服务端邀请、数据库隔离。
没有发布完整 AUTH@1.0 或 AUTH-SEMANTICS 子版本；后续状态见 [#8](https://github.com/JTCAO515/G2C/issues/8)。

独立 SessionStore/生命周期候选与真实 Keychain 未验项见 [SESSION-STORE](SESSION-STORE.md)。
它尚未接入 SDK host；自动恢复未启用，不能据本地读写授予业务权限。

独立消息密钥 provider 与未执行的签名提案见 [MESSAGE-KEYS](MESSAGE-KEYS.md)；
不使用 SessionMaterial/token 作为密钥，不默认自动创建或轮换。

官方 SDK Session 编码/再验证与显式安全保存桥接候选见 [SESSION-BRIDGE](SESSION-BRIDGE.md)；默认无验证 hook、不自动激活。

C2 email callback 的显式配置分离及尚未启用的 PKCE/host 接点见 [EMAIL-CALLBACK-CONFIGURATION](EMAIL-CALLBACK-CONFIGURATION.md)。
