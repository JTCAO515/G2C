# M5 Wave U4 RC-1：浅/深色 × 4 主 Tab + 核心二级页 + Reduce Motion / Reduce Transparency / AX5 无障碍与帧率自动化总检报告

- **关联 Issue**：`#3644`（Wave U4 最后一项未收口验收；前两项 ActivityKit/WidgetKit Live Activity 与 `G2CWidgets.appex` + 签名清单已随 PR `#3666` / `#3670` 合入 Build 107/108）
- **基线提交**：`main @ b0eebc537`（含 Build 108 PR-A/B/C 性能铁律 + Build 109 Lio Bust v2 5 态 Muse 头像 + Build 109 v4 Focus-First 焦点条 / 纯净出示卡 / 离线紧急求助卡）
- **审计范围**：4 主 Tab（Lio / Trip / Toolkit / Me）× 浅色/深色外观 × Reduce Motion / Reduce Transparency / AX5 Dynamic Type × VoiceOver 7 语标签/提示/热区 × 帧率与主线程健康度红线 + Live Activity 锁屏/灵动岛 + PR `#3698` R2 遗留 3 条 P2 收口
- **自动化门禁**：`ios/Modules/CJShell/Tests/CJLioUserTests/LioRC1A11yVisualFramerateTests.swift` + `ios/Modules/CJMessageClient/Tests/CJMessageHTTPTests/LioV4FocusEngineTests.swift`

---

## 1. RC-1 总检矩阵（4 主 Tab + 核心二级页 + FocusV4 + Live Activity）

| 模块 / 页面 | 浅/深色对比度 (WCAG AA >= 4.5:1) | AX5 Dynamic Type | Reduce Motion | Reduce Transparency | VoiceOver (7 语 & >= 44pt) | 帧率 / 主线程红线 | 结论 |
|---|---|---|---|---|---|---|---|
| **Tab 1: Lio 对话主页** (`LioHome`, `LioMotionPortrait`, `LioGlassChrome`, `LioFloatingSurface`) | `LioTheme` 14 令牌 + `LioGlassPalette` 全部 >= 4.5:1（覆盖基础画布/极光峰值/不透明降级面） | 输入栏多行滚动、气泡无固定高度裁剪；悬浮底栏支持 Large Content Viewer | 5 态 `LioMotionPortrait`（`idle`/`listening`/`thinking`/`searching`/`speaking`）全部停播并释放 `AVPlayer`；单层极光停留中点 `0.5`；底栏 `matchedGeometryEffect` / `symbolEffect` / 呼吸光环全停 | `LioFloatingSurface` / 悬浮底栏 / 附件菜单全部切换为高对比不透明 `LioGlassPalette.solid` + 边框 | 设置按钮 / 发送 / 附件 / 键盘 / SOS 全部 `>=44pt`；SOS 升级 7 语 `accessibilityLabel` + `accessibilityHint` | PR-A 120Hz 打字隔离零破坏；单层根 `CALayer` 极光 12–15fps；零 `.compositingGroup().shadow`；零主线程同步磁盘 I/O | **PASS** |
| **Build 109 FocusV4 焦点条 & 归档胶囊** (`LioV4FocusBarView`, `LioV4FocusCopy`, `LioV4FocusController`) | 语义色 `LioTheme.ink`/`surface`/`surfaceSunken` + `LioGlassPalette.selected`，浅/深色均 >= 4.5:1 | **已修复**：AX5 改圆角卡片纵向排布 + 标题换行；依据标签改 `LioChipFlow` 防横向溢出；消歧双按钮 AX5 纵排；旧行程归档胶囊/弹窗 AX5 换行；非 AX 补 `.minimumScaleFactor(0.85)`；**补齐 PR #3698 P2-1 空胶囊门控** | 复用 `LioV4BackgroundOcclusionModifier` 暂停根极光；零额外动画循环 | 复用 `.lioFloatingSurface(..., style: .clear)` 自动降级为不透明实体面 | **已修复**：`×` 剥离 (`44×44`)、依据展开/收起 (`>=44×44` + `accessibilityValue` + 7 语 `accessibilityHint`)、归档胶囊与关闭按钮全部补全 7 语提示 | `Equatable` 隔离不读取 `composerState.currentText`；PR-B 弹窗遮挡租约生效；零离屏 FBO / 零同步磁盘 I/O | **PASS** |
| **Build 109 纯净出示卡** (`LioV4PureShowCardView`) | **已修复深色模式高亮导航栏缺陷**：`highContrast == true` 强制 `.toolbarColorScheme(.light, for: .navigationBar)` + 显式黑色按钮前景（修复深色模式下白底白字风险）；隐私脚注透明度 `0.55 → 0.72`（对比度 > 9:1 AAA） | **已修复**：大字标题由硬编码 `.font(.system(size: 34/28))` 升级为 `@ScaledMetric(relativeTo: .largeTitle/.title)`，滚动容器内完整支持 AX5 缩放 | 零动画循环；打开时暂停根极光 | 纯白高对比/语义 `paper` 实体面，零毛玻璃依赖 | **已修复**：高对比切换与关闭按钮全部 `>=44×44`，补齐 7 语 `accessibilityLabel` 与 `accessibilityHint` | 零离屏 FBO；前景通知抑制令牌配对生效；零同步磁盘 I/O | **PASS** |
| **Build 109 离线紧急求助卡 & 全局 SOS** (`LioV4OfflineEmergencyCardView`, `LioEmergencySupport`) | `LioTheme.paper`/`surface`/`vermilion`/`ink`，浅/深色 >= 4.5:1 | **已修复**：6 个中国紧急电话在 AX5 下由 2 列自动切换为 1 列，号码配 `.minimumScaleFactor(0.85)`，副标题解除 2 行硬截断 | **已修复**：`LioEmergencySupportFallback` 补齐 `accessibilityReduceMotion` 动画门控；卡片本身零动画 | 实体卡面 + hairline 边框，零毛玻璃依赖 | **已修复**：全局 `LioEmergencySupportButton` 及 4 Tab SOS 按钮统一 7 语标签/提示（保持 EN `"Emergency help"` / ZH `"紧急求助"` 零回归）；6 号码与 4 张中文求助卡均补 7 语 `accessibilityHint` | 零鉴权 / 零网络 / 零 LLM / 零磁盘 / 零 Keychain 瞬开；遮挡租约暂停根极光 | **PASS** |
| **Tab 2: Trip 行程主页 & 地图/列表** (`LioTripHomeView`, `LioTripsView`, `LioLiveJourneyHeroCard`, `LioFlightyTransitBar`, `LioVisaStayCountdown`) | `LioLiveJourneyHeroPalette` & `LioFlightyTransitBarPalette` 浅/深色 + 极光峰值全部 >= 4.5:1 | **已修复**：`LioLiveJourneyHeroCard` 环内副标题由硬编码 `10pt` 改 `@ScaledMetric`、AX5 环径扩至 `104pt`、停留摘要/下一站纵向堆叠；`LioTripHomeView` 快捷图标加 `.dynamicTypeSize(...xxLarge)` 防溢出 `28pt` 框、稍后列表与地图地址在 AX5 放开换行 | 停留环、航旅脉冲点、缩放转场、`symbolEffect` 全部门控 `reduceMotion` | **已修复**：`todayMapCard` 胶囊与 `mapBottomStopCard` 在 `reduceTransparency` 下改为不透明 `LioTheme.surface` + 去除阴影；`LioLiquidSegmentedControl` 已原生支持不透明降级 | 4 Tab SOS 统一 7 语提示；头部门店菜单、地图过滤/定位/列表切换/按钮均 `>=44pt` | `LioTripMapSnapshotView` 静态快照缓存；零离屏 FBO；零主线程同步磁盘 I/O | **PASS** |
| **Tab 3: Toolkit 工具箱 & 精选/商旅二级页** (`LioToolsView`, `LioPicksGlassSegment`, `LioPicksCardViews`, `Commerce/*`) | 卡片与精选印章浅/深色均 >= 4.5:1；二维码固定白底符合扫码规范 | `LioToolsView` AX5 单列网格；**已修复**：`LioPicksGlassSegment` 在 AX5 下纵向堆叠为圆角卡片，`LioPicksGlassCityPill` & `LioPicksGlassFilterPillLabel` 补齐 AX5 换行与最小缩放 | **已修复**：`LioPicksGlassSegment` 选中胶囊 `matchedGeometryEffect` 增加 `reduceMotion` 门控 | **已修复**：`LioPicksGlassSegment` 选中胶囊在 `reduceTransparency` 下改用不透明边框且清零阴影 | 快捷卡片、精选筛选、Toolkit SOS (`44×44`) 均具完整 `accessibilityLabel` 与 `accessibilityHint` | PR-C `cachedTravelProfile` + `warmTravelProfile` 与 `PlaceThumbs` 预索引/`NSCache` 保持完好；零离屏 FBO | **PASS** |
| **Tab 4: Me 我的 & 设置/账号/记忆二级页** (`LioMeView`, `LioMePages`, `LioAppearance`, `Compliance/LioAIContentReportSheet`) | `LioSectionHeader` / 表单页脚使用 `LioTheme.ink`（含极光峰值 >= 4.5:1）；举报页遵循语义色 | `LioMeRowIcon` 限幅 `...xLarge`；语言/外观选择器 AX5 纵向堆叠 + 全宽 `>=44pt`；非懒加载滚动卡片确保 AX5 可测 | 举报页与印章动效均门控 `reduceMotion` | 举报横幅与弹窗卡片均门控 `reduceTransparency` | Me 主页与旧版 Me SOS (`44×44`) 均补 7 语提示；7 语页面文案完备 | 零离屏 FBO；零主线程同步磁盘 I/O | **PASS** |
| **核心二级流程：登录 / 资料引导 / 离线模式 / 隐私横幅** (`LioSignInAViews`, `LioSignInHandoffViews`, `LioProfileSetupView`, `LioOfflineView`, `DemoBetaApp`) | 深色欢迎页高对比白字；离线页与隐私横幅遵循 `LioTheme` | `LioProfileSetupView` 已支持 AX5 滚动与按钮纵排 | **已修复**：`LioProfileSetupHost` 步进切换动画、`LioSignInAPrimaryPressed` 按压缩放、`LioSignInASpinner` `TimelineView` 旋转动画全部接入 `accessibilityReduceMotion` | **已修复**：`LioOfflineEntry` (`.regularMaterial`)、`LioSignInAGlass` (`.ultraThinMaterial`)、`DemoBetaApp.PrivacyPolicyBanner` (`.regularMaterial`) 全部补齐 `accessibilityReduceTransparency` 不透明降级 | 登录返回/切换/关闭按钮均 `>=44pt` 且带本地化标签 | `LioHandoffHole` 仅一次性登录过渡圆孔遮罩使用 `.compositingGroup()` 且无 `.shadow`，其余全仓零 `.compositingGroup()` | **PASS** |
| **Wave U4 Live Activity（锁屏 & 灵动岛）** (`LioJourneyLiveActivityViews`, `LioJourneyLiveActivityModel`, `G2CWidgetsBundle`) | `LioLiveActivityColorPalette` 锁屏浅/深色 + 灵动岛纯黑底全部 >= 4.5:1（全色验证） | 全文本采用动态字号 + `.minimumScaleFactor(0.75–0.8)` + `.monospacedDigit()`，无溢出截断 | 进度条动画与 `.contentTransition(.numericText())` 均已门控 `reduceMotion` | 锁屏卡使用不透明 `lightCardSurface` / `darkCardSurface` 实体表面 | 7 语 `accessibilitySummary` / `minimalAccessibilityLabel` / `accessibilityHint` 全覆盖；零 PII 防线保持 | 零离屏 FBO；零主线程磁盘 I/O；`G2CWidgets.appex` 验证通过 | **PASS** |

---

## 2. 本次审计发现并修复的真实缺陷清单

### A. PR `#3698` R2 遗留 3 条 P2 收口
1. **焦点条空胶囊门控** (`ios/Modules/CJShell/Sources/CJLioUser/FocusV4/LioV4FocusCopy.swift`, `LioV4FocusBarView.swift`)：
   - 新增跨平台 `LioV4FocusCopy.hasVisibleCapsuleTitle(for:language:)`，在 `LioV4FocusBarView.body` 中过滤 `.custom(label: "")` 及纯空白标题帧，避免渲染空焦点胶囊。
2. **隐私撤回对决策列表选店 `selection` 的对称清理** (`ios/Modules/CJMessageClient/Sources/CJMessageHTTP/LioV4/LioV4DecisionAndMenuStores.swift`, `LioV4FocusController.swift`)：
   - 新增 `LioV4DecisionListStore.isVenueRevoked(venueId:listId:deniedRoots:)`；
   - `LioV4FocusController.applyPrivacyRevocation(deniedRootIDs:newMemoryEpoch:)` 同步检查 `focusRefs.subject` 与 `focusRefs.selection`，若选店所在槽位命中撤回根集或 tombstoned，原子清除 `focusRefs.selection` 并从 `capsuleKind` / `basis.objectLabel` 中抹除已撤回店名（回退至安全城市或清空焦点），补充单元测试覆盖。
3. **消除 `MockV4URLProtocol` 非 `Sendable` 捕获告警** (`ios/Modules/CJMessageClient/Tests/CJMessageHTTPTests/LioV4FocusEngineTests.swift:1134`)：
   - 引入 `MockV4URLProtocolContext: @unchecked Sendable` 封装 `(proto, client)`，`swift test --package-path ios/Modules/CJMessageClient` 彻底清零 `#SendableClosureCaptures` 编译告警。

### B. 浅/深色对比度修复
4. **纯净出示卡深色模式高亮导航栏不可见风险** (`LioV4PureShowCardView.swift`)：
   - `highContrast == true` 强制白底时同步锁定 `.toolbarColorScheme(.light, for: .navigationBar)`、`.toolbarBackground(Color.white, for: .navigationBar)` 及按钮 `.foregroundStyle(Color.black)`，杜绝深色模式下导航栏出现白底白字；同时将隐私说明文字透明度由 `0.55` 提升至 `0.72`（对比度 > 9:1）。

### C. AX5 Dynamic Type 修复
5. **FocusV4 焦点条 / 依据面板 / 消歧条 / 归档胶囊 AX5 适配** (`LioV4FocusBarView.swift`)：
   - 焦点胶囊在 AX5 下改用圆角卡片纵向布局与多行换行，非 AX 增加 `.minimumScaleFactor(0.85)`；
   - 依据面板偏好标签由 `HStack` 改为 `LioChipFlow(spacing: 6)` 自动换行；
   - 消歧按钮 AX5 纵排且不截断；归档胶囊与弹窗标题/日期 AX5 换行。
6. **纯净出示卡消除硬编码不可缩放字号** (`LioV4PureShowCardView.swift`)：
   - `content.headlineZH` 由 `.font(.system(size: highContrast ? 34 : 28))` 改为 `@ScaledMetric(relativeTo: .largeTitle/.title)`。
7. **离线紧急求助卡热线网格 AX5 单列降级** (`LioV4OfflineEmergencyCardView.swift`)：
   - `LazyVGrid` 在 `typeSize.isAccessibilitySize` 下切为 1 列，解除副标题 2 行截断。
8. **Trip 首页与实况英雄卡 AX5 修复** (`LioLiveJourneyHeroCard.swift`, `LioTripHomeView.swift`)：
   - `LioLiveJourneyHeroCard` 环内副标题 `10pt` 硬编码改 `@ScaledMetric`，AX5 环径扩至 `104pt`，停留摘要与下一站卡片 AX5 纵排；
   - `LioTripHomeView` 快捷工具图标限幅 `...xxLarge` 防撑破 `28pt` 容器，稍后列表与地图地址在 AX5 放开换行，`Let's go` 按钮支持换行与内边距。
9. **精选分段控制与筛选胶囊 AX5 堆叠** (`Picks/LioPicksGlassSegment.swift`)：
   - `LioPicksGlassSegment` 在 AX5 下改用圆角容器纵向堆叠；城市胶囊与筛选胶囊补充 AX5 多行与缩放保护。

### D. Reduce Motion & Reduce Transparency 修复
10. **全局 Material / 毛玻璃补齐 Reduce Transparency 100% 覆盖**：
    - `LioOfflineView.swift` (`LioOfflineEntry`)、`LioSignInAViews.swift` (`LioSignInAGlass`)、`ios/App/DemoBetaApp.swift` (`PrivacyPolicyBanner`)、`LioTripHomeView.swift` (`todayMapCard` / `mapBottomStopCard`)、`Picks/LioPicksGlassSegment.swift` (`selectedPill` 阴影清零) 全部接入 `@Environment(\.accessibilityReduceTransparency)` 高对比不透明降级。
11. **遗漏动画补齐 Reduce Motion 门控**：
    - `LioEmergencySupport.swift` (`LioEmergencySupportFallback`)、`LioProfileSetupView.swift` (`LioProfileSetupHost`)、`LioSignInHandoffViews.swift` (`LioSignInAPrimaryPressed` & `LioSignInASpinner` 静态圆弧降级)、`Picks/LioPicksGlassSegment.swift` (`matchedGeometryEffect` 门控)。

### E. VoiceOver 7 语标签、提示与热区补齐
12. **FocusV4 + 4 Tab SOS 统一 7 语标签与提示** (`LioV4FocusCopy.swift`, `LioEmergencySupport.swift`, `LioV4FocusBarView.swift`, `LioV4PureShowCardView.swift`, `LioV4OfflineEmergencyCardView.swift`, `LioTripsView.swift`, `LioToolsView.swift`, `LioMeView.swift`, `LioMePages.swift`)：
    - 补齐 7 语（`en` / `zh-Hans` / `fr-FR` / `ja-JP` / `ru-RU` / `es` / `ko-KR`）VoiceOver `accessibilityLabel`、`accessibilityValue`、`accessibilityHint`，并统一保证按钮点击热区 `>= 44×44pt`。

---

## 3. 新增自动化门禁套件

- `ios/Modules/CJShell/Tests/CJLioUserTests/LioRC1A11yVisualFramerateTests.swift`（5 大门禁测试）：
  1. `lightAndDarkThemeTokensElevatedCardsGlassAndLiveActivityMeetWCAGAA`：验证 `LioTheme`、`LioGlassPalette`、`LioElevatedCardPalette`（含极光峰值）、`LioLiveActivityColorPalette`（锁屏浅/深色 + 灵动岛）及 `LioV4PureShowCardView` 高对比深色导航栏对比度；
  2. `reduceMotionAndReduceTransparencyDegradeRuntimeStatesAndEveryMaterialSurface`：验证 5 态 `LioMotionPortraitController` 立即释放 `AVPlayer`、单层极光中点停驻、悬浮底栏/分段控制/航旅条降级，并全仓静态扫描确保 **0 个**文件使用 `Material`/`.glassEffect(` 未处理 `accessibilityReduceTransparency`、**0 个** `.repeatForever`/`.symbolEffect(` 漏控 Reduce Motion；
  3. `ax5DynamicTypeEmptyCapsuleGateAndZeroUnscaledTextFontsHold`：验证 PR `#3698` R2 空胶囊门控、AX5 布局响应性，并全仓扫描核心运行时 UI 文件确保 **0 处** `Text` 使用硬编码不可缩放 `.font(.system(size: <literal>))`；
  4. `voiceOverSevenLanguageLabelsHintsAnd44ptHitTargetsCoverFocusV4SOSTabsAndLiveActivity`：穷举 7 语非空无占位符，并校验 FocusV4 / 4 Tab SOS / ShowCard / Live Activity 的标签、提示与 `>= 44pt` 热区；
  5. `framerateRedlinesEnsureZeroOffscreenFBOShadowsAndZeroMainThreadSyncDiskIO`：全仓扫描确保 **0 处** `.compositingGroup().shadow` 离屏 FBO、核心视图 **0 处**主线程同步 `Data(contentsOf:)`/`FileManager.default` I/O，守护 Build 108 PR-A/B/C 性能红线。

---

## 4. 本地实跑验证结果（全部 5/5 通过）

| # | 验证命令 | 结果 | 详情 |
|---|---|---|---|
| 1 | `swift test --package-path ios/Modules/CJMessageClient` | **PASS** | **537 tests / 91 suites 全部通过**（`CJMessageHTTPTests` 475 + `CJMessageClientTests` 62）；`LioV4FocusEngineTests` 非 `Sendable` 捕获告警清零，新增 `selection` 对称撤回测试通过 |
| 2 | `swift test --package-path ios/Modules/CJShell --no-parallel` | **PASS** | **3,289 tests / 390 suites 全部通过**（`CJShellTests` 445 + `CJLioUserTests` 2,844，含新增 `LioRC1A11yVisualFramerateTests` 5 项全绿） |
| 3 | `swift test --package-path ios/App` | **PASS** | **59 tests / 8 suites 全部通过** |
| 4 | `xcodebuild -project ios/CJProbeApp.xcodeproj -scheme CJProbeApp -destination 'generic/platform=iOS Simulator' ARCHS=arm64 ONLY_ACTIVE_ARCH=YES CODE_SIGNING_ALLOWED=NO build` | **PASS** | `** BUILD SUCCEEDED **`，全部修改文件 **0 warnings** |
| 5 | `python3 -B tooling/release/build_app.py simulator --derived-data "$TMPDIR/g2c-rc1-3644-sim-dd"` | **PASS** | `Beta-iphonesimulator/CJProbeApp.app` 全 87 开关编译通过 + `check-app` 通过 + `G2CWidgets.appex` (`space.go2china.app.widgets`, iOS 17.0+) 校验通过 |

---

## 5. 结项判定

Issue `#3644` 全部三项验收目标（Live Activity 基础模型/视图与签名清单、`G2CWidgets.appex` 扩展与构建验证、以及本次 RC-1 浅/深色 × 4 主 Tab + 核心二级页 + Reduce Motion / Reduce Transparency / AX5 无障碍与帧率自动化总检）均已具备可复现自动化测试门禁与全量编译证据，满足关闭条件。
