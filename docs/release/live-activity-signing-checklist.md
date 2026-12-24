# Live Activity & Dynamic Island 签名与上线配置清单（Wave U4 / #3644）

> 目标：在 **不破坏现有无签名 CI、SwiftPM 单测与 Build 106/107 归档** 的前提下，为 JT 提供 5 分钟一键完成 `space.go2china.app.widgets` 签名、App Group 与 Widget Extension Target 接线的可执行清单。
>
> 当前代码状态：**底座与视图已交付，默认 `fail-closed`（开关未开时安全空操作，不会向锁屏写入任何数据）**。

---

## 一、Apple Developer Portal 配置清单（约 3 分钟）

团队账号：**广州创竞科技有限公司**（与主 App `space.go2china.app` 同一 Developer Team）。

- [ ] **1. 注册 Widget Extension App ID**
  - Identifiers → `+` → **App IDs** → **App**
  - Bundle ID（Explicit）：`space.go2china.app.widgets`
  - Description：`Go2China Live Activities Widget Extension`
  - Capabilities：
    - [x] **App Groups**（若需要与主 App 共享离线容器，复用主 App `ios/App/Beta.entitlements` 中已有的 `group.g2c.offline`；如希望隔离 Live Activity 缓存，可另建 `group.space.go2china.app` 并同时挂入主 App 与 Extension）
    - [ ] 不需要 Push Notifications / Sign in with Apple / iCloud（当前采用本地 `pushType: nil` 更新，零远端 PII 推送）
- [ ] **2. 确认主 App App ID (`space.go2china.app`)**
  - 确认 **App Groups** 已包含所选 group（默认 `group.g2c.offline`）
  - 确认主 App 无新增敏感权限
- [ ] **3. 创建 Distribution Provisioning Profile**
  - 若继续使用 **Automatic Signing**（当前 `Beta` 配置为 `CODE_SIGN_STYLE = Automatic`）：只需确认 Xcode 已登录该团队，archive 时自动签发。
  - 若改为 **Manual Signing**：在 Profiles → `+` → **App Store** 为 `space.go2china.app.widgets` 创建并下载 `Go2China Widgets Distribution` Profile，配置到 Extension Target 的 `PROVISIONING_PROFILE_SPECIFIER`。
- [ ] **4. 确认导出与 iPhone-only 约束**
  - 主 App 与 Extension 的 `TARGETED_DEVICE_FAMILY` 均保持 `1`（iPhone-only，遵守 `tooling/release/test_release.py` 检查）。
  - `MARKETING_VERSION` 与 `CURRENT_PROJECT_VERSION` 必须与主 App 一致（例如 `0.1.0` / `107`）。

---

## 二、Xcode Target & 开关接线步骤（约 2 分钟，RC-1 单独 PR 合入）

> 本 PR（#3644）刻意 **未修改** `ios/CJProbeApp.xcodeproj/project.pbxproj`、`ios/App/Info.plist` 和 `tooling/release/app_flags.json`，避免与并行 PR 冲突或破坏无签名 CI。

- [ ] **1. 在 `ios/CJProbeApp.xcodeproj` 添加 Widget Extension Target**
  - File → New → Target → **Widget Extension**（取消勾选 Include Live Activity 示例模板与 Configuration App Intent）。
  - Product Name：`G2CWidgets`
  - Bundle Identifier：`space.go2china.app.widgets`
  - Deployment Target：`iOS 17.0`
  - 删除 Xcode 自动生成的占位源码与 plist，改为引用仓库现有文件：
    - `ios/Widgets/G2CWidgetsBundle.swift`
    - `ios/Widgets/Info.plist`
  - 在 **Frameworks, Libraries, and Embedded Content** 中链接本地 Swift Package 产品 **`CJLioUser`**。
  - 如需共享容器，为该 Target 添加 Entitlements 文件并填入同一 `com.apple.security.application-groups` 数组（如 `group.g2c.offline`）。
  - 确保 `Embed App Extensions` / `Embed Foundation Extensions` 仅挂在主 App `CJProbeApp` 目标下，且无签名 `Beta` 模拟器构建（`CODE_SIGNING_ALLOWED=NO`）仍可通过。
- [ ] **2. 原子新增 feature flag（三处必须同 PR 改动，否则 `tooling/release/test_release.py` 会拦截）**
  1. `tooling/release/app_flags.json` → `flags` 数组新增：
     ```json
     { "setting": "G2C_LIVE_ACTIVITY_ENABLED", "plist": "G2CLiveActivityEnabled" }
     ```
     （仅在 JT 确认真机验收通过后，再加入 `release.on`。）
  2. `ios/App/Info.plist` → `#if G2C_DEMO_BETA_PLIST` 分支新增：
     ```xml
     <key>NSSupportsLiveActivities</key><true/>
     <key>G2CLiveActivityEnabled</key><string>$(G2C_LIVE_ACTIVITY_ENABLED)</string>
     ```
     （**注意**：`NSSupportsLiveActivities` 必须加在主 App 的 `Info.plist`，而非 Widget Extension。）
     同时在同分支的 `CFBundleURLTypes` 数组中 **保留原有 Google 登录 scheme**（`com.googleusercontent.apps.$(G2C_GOOGLE_IOS_CLIENT)`），并注册 `go2china` URL Scheme：
     ```xml
     <dict>
     <key>CFBundleTypeRole</key><string>Editor</string>
     <key>CFBundleURLSchemes</key><array><string>go2china</string></array>
     </dict>
     ```
     （安全边界：仅处理白名单无参数路径，严禁接受 query/fragment/userinfo/port。）
  3. Swift 接线点 → 实例化 `LioJourneyLiveActivityController` 时注入：
     ```swift
     let liveActivityController = LioJourneyLiveActivityController(
         runtime: LioSystemLiveActivityRuntime(),
         isFeatureEnabled: {
             Bundle.main.object(forInfoDictionaryKey: "G2CLiveActivityEnabled") as? String == "YES"
         }
     )
     ```
- [ ] **3. 接入退出登录与账号注销强制清理**
  - 在主 App **Sign out** 回调（对应 `LioMePages` `pages.signOut` / `AccountSignInClient` 登出入口）调用：`await liveActivityController.handleSignOut()`
  - 在 **Delete account** 完成回调（对应注销成功路径）调用：`await liveActivityController.handleAccountDeletion()`
  - 该方法即使开关已关闭也会强制执行 `endAll(immediate: true)`，确保换号或注销后锁屏绝无残留。
- [ ] **4. 接入深链路由（`go2china://`）**
  - 先确认主 App `ios/App/Info.plist` 的 `CFBundleURLTypes` / `CFBundleURLSchemes` 已注册 `go2china`（见上文第 2 步，否则点击锁屏/灵动岛卡片无法唤起主 App）。
  - 主 App `.onOpenURL` 必须先经 `LioLiveActivityDeepLink.validated(_:)` 校验，仅处理以下白名单无参数路径（**严禁读取任何 query 参数**）：
    - `go2china://show-card/driver` → 直出当前下一站中文司机卡
    - `go2china://live-activity/next-stop` → 跳转 Trips → Today 下一站
    - `go2china://live-activity/transit` → 跳转 Trips → 交通详情
    - `go2china://live-activity/visa-stay` → 跳转免签 / 240h 停留倒计时卡
- [ ] **5. 离线门禁自检**
  ```bash
  python3 -B -m unittest -v tooling.release.test_release
  cd ios/Modules/CJShell && swift test --filter LioLiveActivityTests
  ```

---

## 三、锁屏零 PII 安全红线（审核必查）

锁屏与灵动岛对任何人可见。`LioJourneyLiveActivitySnapshot` 与 `LioJourneyLiveActivityContentState` 构造及反序列化期均强制拦截/剥离以下字段：

| 允许展示 | 严禁出现（已由 `LioLiveActivityPrivacyGuard` 拦截） |
|---|---|
| 下一站中文名 / 英文简名（如 `故宫博物院` / `Forbidden City`） | 护照号 / 身份证号 |
| 航班号 / 高铁车次（如 `MU5101`、`G1234`）与起降倒计时进度条 | 酒店房间号 / 门牌房号 |
| 240h / 免签停留期剩余天数及超期显式警示 | 订单确认号 / PNR / 预订码 / 电子票码 |
| 白名单无参数深链（如 `go2china://show-card/driver`） | 旅客全名 / 手机号 / 邮箱 / 支付卡号 / 过敏或医疗明细 |

---

## 四、真机验收清单（iPhone 15 Pro / 16 Pro / 17 Pro 灵动岛机型）

- [ ] **Lock Screen 锁屏横幅**：浅色与深色壁纸下朱砂/青瓷/鎏金/翡翠徽章清晰易读，对比度目视舒适。
- [ ] **Dynamic Island Compact**：左侧显示场景图标（定位/高铁/飞机/日历），右侧等宽数字显示倒计时或剩余天数，无截断。
- [ ] **Dynamic Island Minimal**：与其它后台活动共存时仍清晰显示场景图标；超期态显式切换为警示三角。
- [ ] **Dynamic Island Expanded**：长按展开展示完整中文大字、副标题、进度条、状态标签及「给司机看 / Show driver card」行动提示。
- [ ] **深链直达**：锁屏与 Expanded 点击后直接跳转 `go2china://show-card/driver` 打开中文司机卡（冷启动与热启动均通过）。
- [ ] **超期高亮**：模拟 `rawRemainingStayDays = -2` 时显示朱砂红超期警示与 `Check exit date / 请核对离境日期`。
- [ ] **系统设置关闭降级**：在 iOS 设置中关闭 Go2China「实时活动」后，App 优雅返回 `.disabled(.systemActivitiesDisabled)`，无弹窗报错或崩溃。
- [ ] **退出登录 / 注销清除**：触发 Sign out 与 Delete account 后，锁屏与灵动岛上的卡片 **立即消失**（`dismissalPolicy: .immediate`）。
- [ ] **Reduce Motion**：开启「减弱动态效果」后进度条与数字无弹跳/滚动动画。
- [ ] **AX5 Dynamic Type & VoiceOver**：最大字号不溢出遮挡；VoiceOver 按 7 语种（`en`/`zh`/`fr`/`ja`/`ru`/`es`/`ko`）完整朗读摘要与操作提示。

---

## 五、RC-1 合并前全站视觉 / 无障碍 / 性能总检矩阵（Wave U1–U4）

| 检查项 | 覆盖范围 | 浅色 | 深色 | Reduce Motion | Reduce Transparency | AX5 | 帧率 / 电耗 | 当前状态 |
|---|---|---|---|---|---|---|---|---|
| **Wave U1 基座**（`lioElevatedCard` / 液态底栏 / 按压卡片 / 等宽数字 / 分段 / Haptics） | 4 主 Tab（Ask Lio / Trips / Toolkit / Me） | 待真机截图 | 待真机截图 | 单测已覆盖 | 单测已覆盖 | 待真机截图 | 单测已覆盖 | 代码已合入 `main`（PR #3657） |
| **Wave U2 Ask Lio**（流式隔离 / 呼吸胶囊 / 回到底部 / 附件菜单 / 行动卡 / 顶栏柔化） | Ask Lio 主屏 | 待合入后验 | 待合入后验 | 待合入后验 | 待合入后验 | 待合入后验 | 待 120Hz 压测 | 随 Wave U2 PR 推进 |
| **Wave U3 核心页动效**（旅程头卡 / 交通进度 / Picks 磁吸 / 卡叠 / 提亮 / 落印） | Trips / Toolkit / Me & Wallet | 待合入后验 | 待合入后验 | 待合入后验 | 待合入后验 | 待合入后验 | 待录屏压测 | 随 Wave U3 PR 推进 |
| **Wave U4 Live Activity**（锁屏横幅 / 灵动岛 4 形态 / 零 PII / 注销清除 / 7 语种） | Lock Screen / Dynamic Island / 预览卡片 | WCAG 单测通过 | WCAG 单测通过 | 代码已尊重 | 实色卡片兜底 | 弹性截断已配 | 15s 节流 + 去重 | 底座已就绪；**待 JT 注册签名并真机验收** |

> 诚实记录：当前 macOS 开发环境已完成纯 Swift 模型、零 PII 卫士、7 语种文案、WCAG AA 对比度及状态机/注销清理全量单测；**真机灵动岛 4 形态渲染、冷启动深链与 Build 107 归档签名必须在 JT 完成 §1–§2 后于 iPhone 灵动岛真机实测确认。**
