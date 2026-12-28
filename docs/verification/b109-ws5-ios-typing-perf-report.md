# Build 109 Option A — WS-5：iOS 打字流畅度与 Tab 切换性能根治验证报告

- **工作流 / 分支**：Build 109 四柱改造终版（Option A）— WS-5（`feat/b109-ws5-ios-typing-perf`）
- **基线提交**：`main @ 725ca89e2`
- **视觉与架构红线**：
  - **完整保留**「3 Tab 浮动胶囊 + 独立 Lio 气泡」底部导航视觉设计（`LioFloatingTabBar` / `LioTabContainer`），不改回系统 `UITabBarController`；
  - **不做** `UICollectionView` 聊天流底层重写（若后续真机超长对话滚动实测仍出现掉帧，顺延至 **Build 110** 专项评估）；
  - **零越界**：未触碰 `ios/Modules/CJMessageClient/`（WS-0）、`#3645` 独占文件（`LioVisaStayCountdown.swift`、`LioArrivalChecklist.swift`、`LioPrivacyPaths.swift`、`LocalSupportDirectory.swift`）、`backend/`、`web/`、`lab/`、`tooling/`。
- **自动化性能门禁套件**：`ios/Modules/CJShell/Tests/CJLioUserTests/LioWS5TypingTabPerfGateTests.swift`（覆盖跨平台单元测试 + 静态回归守卫 + `#if os(iOS)` 真机模拟器微基准）

---

## 1. 根因清单与逐项根治总览

| 优先级 | 问题域 | 根因定位（改造前） | 根治方案（改造后） | 关键文件 |
|---|---|---|---|---|
| **P0** | **PR `#3694` 打字视频与呼吸环回归** | `LioMotionPortrait.swift:125` 存在 `state == .listening \|\|`，导致键盘聚焦与输入期持续运行 H.264 `AVPlayer` 视频解码，同时触发 `repeatForever` 呼吸光环，与输入法键盘动画/每次按键主线程争抢 GPU 与解码管线 | `LioMotionPortraitState.playsVideo` 将 `.idle` 与 `.listening` 均置为 `false`；移除 `state == .listening \|\|` 且显式门控 `!isTyping`；`shouldAnimateBreathingRing(..., isTyping:)` 在 `.listening` 或打字期严禁 `repeatForever`；新增 `LioListeningMicroMotion.swift` 后台预解码 **2 张静态 `.listening` 帧**（`.resting` 来自 `lio-listening.png`，`.blink` 经 `AVAssetImageGenerator` 从 `lio-listening.mp4` 第 `97/30s` 帧后台单次提取，零 `AVPlayer`、保持 10 个资源文件 SHA-256 契约不变），聚焦瞬间一次性 `140ms` 极轻点头，静止 `2.5s` 后执行单次离散 `130ms` 眨眼（均遵循 Reduce Motion） | `Redesign/LioMotionPortrait.swift`<br>`Redesign/LioListeningMicroMotion.swift` |
| **P1** | **`LioHomeView` 巨石状态树污染与逐 Token 重排** | `LioHome.body` 直接读取 `conversation.turns`、`router.tab` 与输入态相关依赖；流式 SSE 每 1–2 个 token 直接写回整个 `turns` 数组，导致打字与流式阶段高频 invalidate 历史列表与导航层 | 1. 明确 `LioComposerStore`（`typealias LioComposerStore = LioComposerDraftState`）并将 `@State draft` 与 `@FocusState typing` 下沉至独立叶子 `LioComposerInputRow`，每次按键**仅 invalidate 输入框与发送按钮**，对 `LioV4FocusBarView`、`LioScrollToBottomPill`、`LioHome.body`、历史消息与底栏零污染；<br>2. 将 `LioConversation` 拆分为历史稳定数组 `stableTurns` 与单条活跃流式状态 `LioLiveStreamingTurnStore`（`liveTurnStore`），辅以边缘缓存属性（`hasTurns`、`latestTurnID`、`latestTurnStatus`、`itineraries`、`latestTripCard`、`memoryCandidateTurns`、`motionPortraitServerState`），保持计算属性 `turns` 100% 向后兼容；<br>3. 拆出 `LioChatHistoryListView`、`LioLiveStreamingBubbleView`、`LioChatHeaderPortraitSlot`、`LioRouterSideEffectsBridge`、`LioServerTripsReadBridge`，并将 `router.tab` 可见性读取下沉到 `LioStreamingText`；<br>4. 新增 `LioStreamingChunkBatcher`（40ms 合批窗口、首 token 0ms 直出保 TTFB、非文本/终态事件无损 `flushImmediately()`）接入 `LioConversation.receive(_:)` | `LioHome.swift`<br>`LioConversation.swift`<br>`LioStreamingText.swift`<br>`Redesign/LioStreamingChunkBatcher.swift` |
| **P1** | **主线程同步磁盘 I/O、全量 JSON 编码与任务风暴** | 草稿键入每次创建/取消新 `Task` 并在 `@MainActor` 执行 `JSONEncoder().encode(...)`；`LocalSupportDraft` / `LocalSupportKeychainDraft` 在主线程同步读写加密文件与 Keychain；`LioTimingLog` 发送/回复路径同步写 `UserDefaults`；Tab 切换首帧同步调用 `reload()` 读取磁盘 | 1. `LioChatPosition` + `LioChatContinuity` 引入 `Sendable` `LioChatPositionSnapshot`，将 `JSONEncoder().encode(...)` 迁至 `Task.detached` 后台线程，并将 `scheduleDraftFlush()` 改为**单任务截止时间驱动防抖**（快速 80 键仅 1 个防抖任务）；<br>2. `LocalSupportDraftFileStore` / `LocalSupportKeychainDraft` / `LocalSupportDraft` 新增串行后台队列 `LocalSupportDraftSerialQueue`、`Sendable` `LocalSupportDraftFileIO` 与 400ms 防抖异步落盘（保留同步 `init` 与清理围栏契约），`LioLocalSupportDraftEditor` 切为异步加载并在退出/退后台 `flush()`；<br>3. `LioTimingLog` 增加内存缓存与 `persistAsynchronously: Bool`（`LioHome` 启用 `true`，后台串行队列落盘；默认 `false` 兼容旧单测）；<br>4. `LioTripHomeModel`、`LioReturnHotelModel`、`LioMyCardsModel` 新增竞态围栏保护的后台 `reloadAsync()`，`LioHome` / `LioTripHomeView` / `LioMePages` 生命周期改走异步加载 | `LioChatPosition.swift`<br>`LioChatLibrary.swift`<br>`LocalSupportDraft*.swift`<br>`LioLocalSupportDraftEditor.swift`<br>`LioTimingLog.swift`<br>`LioTripHomeModel.swift`<br>`LioTripHomeView.swift`<br>`LioReturnHotel.swift`<br>`MyCards/LioMyCardsStore.swift`<br>`LioMePages.swift` |
| **P1** | **玻璃模糊 / 动态阴影离屏重绘 & 浮动胶囊切换隔离** | 浮动底栏选中态胶囊与独立 Lio 气泡叠加嵌套 `.shadow(...)` 并同树订阅呼吸态；pre-iOS 26 `.clear` 浮面叠加双层 `.background`；`LioPicksGlassSegment` / `LioLiquidSegmentedControl` 将 `.shadow(...)` 挂在含 `Material` + 文本的外层容器上触发离屏 FBO 光栅化；中文拼音输入法候选栏重复触发键盘通知引发无谓视图刷新；`LioPicksCatalog.cities(for:)` 每次渲染线性扫描 474 条地点 | 1. 完整保留「3 Tab 浮动胶囊 + 独立 Lio 气泡」视觉设计；<br>2. `LioGlassChrome.swift` 去除 `selectedPillSurface` 嵌套动态阴影，拆出独立叶子 `LioTabBarLioAvatar` 将光环呼吸与 3-Tab 胶囊隔离并去除未选中态阴影；<br>3. `LioFloatingSurface.swift` 合并 pre-iOS 26 `.clear` 双层 `.background` 为单层 `ZStack`；<br>4. `LioTabContainer.swift` 过滤重复键盘显隐通知（防拼音候选条抖动）并缓存 `clearContainerBackgrounds`；<br>5. `LioPicksGlassSegment.swift` / `LioLiquidSegmentedControl.swift` 将外层容器阴影迁至底层纯色/背景形状，消除滑块动画逐帧动态阴影；<br>6. `LioPicksCatalog.swift` 对静态内置 `LioPlaceCatalog.current` 缓存 `cities(for:)` 实现 O(1) 读取 | `LioGlassChrome.swift`<br>`LioFloatingSurface.swift`<br>`LioTabContainer.swift`<br>`Picks/LioPicksGlassSegment.swift`<br>`LioLiquidSegmentedControl.swift`<br>`Picks/LioPicksCatalog.swift` |

---

## 2. 改造前后核心路径隔离与性能对比

### 2.1 状态与重绘边界对比

| 场景 | 改造前行为 | 改造后行为（已由自动化门禁校验） |
|---|---|---|
| **键盘聚焦与连续输入（80 键）** | 激活 H.264 `AVPlayer` 播放 `lio-listening.mp4` + `repeatForever` 呼吸环；每次按键触发 `LioComposerView` / 父级与防抖 `Task` 取消重建，并在主线程执行全量 JSON 编码 | **`AVPlayer = 0`，`repeatForever = 0`**；静态 2 帧（140ms 单次点头 + 2.5s 静止单次眨眼）；键入仅更新 `LioComposerInputRow` 叶子，**父级 / `LioV4FocusBarView` / 历史列表 / 导航失效次数 = 0**；单防抖任务（`debounce_tasks = 1`）；后台 `Task.detached` 编码 |
| **AI 流式输出（100 token 突发）** | 每 1–2 个 token 写回 `conversation.turns` 全量数组，触发整表重算与滚动布局抖动 | 历史消息锁定在 `stableTurns`（**流式期间 `stableTurns` 变更 = 0**）；仅 `liveTurnStore` 单独刷新；40ms `LioStreamingChunkBatcher` 将 100 次 token 突发收敛为 **11 次批量刷新（减少 89% 布局重算）**，且首 token **0ms** 立即呈现 |
| **4 Tab 浮动胶囊切换** | 切换首帧触发 `LioTripHomeModel` / `LioReturnHotelModel` / `LioMyCardsModel` 主线程同步文件读盘；`LioHome.body` 直接订阅 `router.tab`；选中滑块叠加嵌套动态阴影 | `LioHome.body` 零直接读取 `router.tab`；三大 Model 全部异步竞态围栏 `reloadAsync()`；`LioTabBarLioAvatar` 与 3-Tab 胶囊隔离；零嵌套动态阴影；保留 3-Tab 浮动胶囊 + 独立 Lio 气泡完整视觉 |
| **本地支持草稿与计时日志持久化** | `LocalSupportDraft` 每次修改同步加密落盘/访问 Keychain；`LioTimingLog` 发送路径同步写 `UserDefaults` | `LocalSupportDraft` 400ms 防抖串行后台落盘 + 清理围栏（无竞态复活）；`LioTimingLog` 内存缓存 + 后台串行队列落盘 |

### 2.2 iOS 模拟器实测微基准（`[WS5-SIM-BENCH]`）

- **运行环境**：`iPhone 18 Pro` Simulator（`id=63ACEAD9-D076-44A8-8560-3356BBE86944`，iOS 27.2，Apple Silicon `arm64-apple-ios17.0-simulator`，Debug 构建）
- **测试入口**：`LioWS5TypingTabPerfGateTests.iosSimulatorRuntimeBenchmarkTypingStreamingTabSwitchAndStaticListeningFrames()`
- **实测日志原样**：
  ```text
  [WS5-SIM-BENCH] prewarm_2frames_ms=303.41 avg_keystroke_ms=0.0052 debounce_tasks=1 stream_100tok_flushes=11 stream_cpu_ms=0.022 avg_tab_switch_ms=0.0008 listening_avplayers=0
  ```

| 指标 | 实测值 | 门禁阈值 / 工程含义 |
|---|---|---|
| 2 帧 `.listening` 静态图首次后台预解码（`prewarm_2frames_ms`） | **`303.41 ms`**（全在后台线程执行，主线程阻塞 `0 ms`） | `.resting`（216×216）+ `.blink`（216×216，提取自 `97/30s` 帧）双图一次预热入缓存，打字期零解码 |
| `.listening` / 打字期活跃 `AVPlayer` 数（`listening_avplayers`） | **`0`** | 门禁 `== 0`，彻底根除 PR `#3694` 打字视频回归 |
| 80 次连续键入平均主线程耗时（`avg_keystroke_ms`） | **`0.0052 ms`**（`5.2 µs/键`） | 远低于 120Hz 单帧预算 `8.33 ms`（占比 `< 0.07%`），历史消息与导航观察失效均为 `0` |
| 80 次连续键入创建的防抖任务数（`debounce_tasks`） | **`1`** | 单任务截止时间驱动防抖，彻底消除每键 Task 取消/重建风暴 |
| 100 token 流式突发合批刷新次数（`stream_100tok_flushes`） | **`11`**（从 100 次收敛至 11 次，降幅 **89%**） | 40ms 合批窗口收敛，首 token 0ms 直出；总主线程处理耗时仅 **`0.022 ms`** |
| 40 次跨 4 Tab 切换平均主线程耗时（`avg_tab_switch_ms`） | **`0.0008 ms`**（`0.8 µs/次`） | 零同步磁盘 I/O，零全页状态重建 |

---

## 3. 自动化性能门禁与全量验证结果

### 3.1 新增门禁测试覆盖（`LioWS5TypingTabPerfGateTests.swift`）

1. `listeningAndTypingStatesNeverPlayVideoOrAnimateBreathingRing`：断言 `.idle`/`.listening` 及任意态 `isTyping == true` 下 `shouldPlayVideo == false`、`shouldAnimateBreathingRing == false`、活跃 `AVPlayer == 0`、`showsActiveRing(.listening) == true`（保持视觉静态环），并验证离开输入态平滑恢复；
2. `listeningMicroMotionPerformsOneShot140msNodAndSingleDiscreteBlinkAfter2500msStillness`：注入确定性时钟，验证进入 `.listening` 一次性 140ms 轻点头、键入推迟眨眼且无每键任务抖动、静止 2.5s 后单次 130ms 离散眨眼后自动终止、Reduce Motion 完全抑制；
3. `listeningStaticFrameDecoderProducesTwoDistinctPredecodedFramesWithoutAVPlayer`：验证真资源包双帧预解码（精确 `216×216` 像素、非全同帧、零 `AVPlayer`）；
4. `streamingChunkBatcherEmitsFirstTokenImmediatelyCoalescesBurstAndFlushesLosslessly`：验证首 token 0ms 直出、40ms 窗口突发合批收敛、终态无损 flush；
5. `conversationIsolatesLiveStreamingTurnFromHistoricalStableTurnsAndCoalescesBursts`：验证流式回复期间 `stableTurns` 零变更、`liveTurnStore` 独立更新且合并突发 chunk；
6. `composerStoreIsolatesKeystrokesFromParentObservationAndTracksKeystrokeInstant`：验证 60 键输入零父级观察失效且单调刷新 `lastKeystrokeInstant`；
7. `chatContinuityCoalescesRapidKeystrokesIntoSingleTaskAndEncodesOffMainThread`：验证 `LioChatContinuity` 30 键防抖任务数恒为 `1` 且编码在后台线程完成；
8. `localSupportDraftDebouncesRapidEditsOffMainThreadAndClearCancelsPendingSave`：验证 `LocalSupportDraft` 后台串行防抖与清理取消在途写盘；
9. `timingLogAsyncPersistenceCachesImmediatelyAndPersistsOffMainThread`：验证 `LioTimingLog(persistAsynchronously: true)` 内存即时可见与后台队列持久化；
10. `tabSwitchModelsReloadOffMainThreadWithoutBlockingAndKeepRaceSafety`：验证 `LioTripHomeModel`、`LioReturnHotelModel`、`LioMyCardsModel` 后台 `reloadAsync()` 及并发失效安全；
11. `ws5StaticSourceGuardsPreventRegressionsAcrossPortraitHomeChromeAndDiskIO`：全仓静态源码守卫（防 `state == .listening` 回流视频播放、防 `LioHome.body` 回读 `router.tab`/`conversation.turns`、防 `LioGlassChrome` / `LioPicksGlassSegment` / `LioLiquidSegmentedControl` 嵌套阴影回归、确保保留 `LioFloatingTabBar` 浮动胶囊视觉、防热路径主线程同步写盘回流）；
12. `iosSimulatorRuntimeBenchmarkTypingStreamingTabSwitchAndStaticListeningFrames`（`#if os(iOS)`）：iOS 模拟器真实运行上述全链路并输出 `[WS5-SIM-BENCH]` 实测数据。

### 3.2 验证执行清单（全部 PASS，修改文件 0 warning / 0 failure）

| # | 验证命令 | 平台 | 结果 | 实测详情 |
|---|---|---|---|---|
| 1 | `xcodebuild test -scheme CJShell-Package -destination 'platform=iOS Simulator,id=63ACEAD9-D076-44A8-8560-3356BBE86944' -only-testing:CJLioUserTests/{12 suites} CODE_SIGNING_ALLOWED=NO` | iOS 27.2 Simulator (`arm64`) | **PASS** | **113 / 113 tests（12 suites）在 1.441s 全绿**，涵盖 `LioWS5TypingTabPerfGateTests`（含 `[WS5-SIM-BENCH]`）、`LioMotionPortraitTests`、`LioPerfPrATests`、`LioPerfRenderChromeMotionTests`、`LioPerfPRCTests`、`LioRC1A11yVisualFramerateTests`、`LioCanvasFloatingHeaderTests`、`LioPolishU1FoundationTests`、`LioPolishU2AskLioTests`、`LocalSupportDraftTests`、`LocalSupportDraftFileStoreTests`、`LioThinkingTests`；全部修改文件 **0 warnings** |
| 2 | `xcodebuild build -project ios/CJProbeApp.xcodeproj -scheme CJProbeApp -destination 'platform=iOS Simulator,id=63ACEAD9-D076-44A8-8560-3356BBE86944' ARCHS=arm64 ONLY_ACTIVE_ARCH=YES CODE_SIGNING_ALLOWED=NO` | iOS 27.2 Simulator (`arm64`) | **PASS** | `** BUILD SUCCEEDED **`（含 `CJProbeApp` + `G2CWidgets` 完整目标）；全部修改文件 **0 warnings** |
| 3 | `LioTabBarColorUnitTests`（通过 `ios/App/Acceptance/check_lio_tab_bar.py --unit` 挂载真实 `LioHome` 于 `UIWindow`） | iOS 27.2 Simulator (`arm64`) | **PASS** | `testNativeTabBarIsHiddenInBothLanguagesAndAppearances` **1 / 1 PASS**（5.306s，覆盖 EN/ZH × 浅/深色，确认 3-Tab 浮动胶囊 + 独立 Lio 气泡正常托管且原生 `UITabBar` 保持隐藏） |
| 4 | `python3 -B ios/App/Acceptance/check_lio_chat_position_store.py`（`LioChatPositionStoreTests`） | macOS SwiftPM | **PASS** | **18 / 18 tests PASS**（0.044s，验证加密落盘、异步 FIFO 序列化、`leaveBlank` 同步围栏与防复活） |
| 5 | `swift test --package-path ios/Modules/CJShell --no-parallel` | macOS SwiftPM | **PASS** | **3,335 / 3,335 tests 全绿**（`CJShellTests` 445 + `CJLioUserTests` 2,854 Swift Testing + 36 XCTest，0 failures，全部修改文件 **0 warnings**） |
| 6 | `swift test --package-path ios/App` | macOS SwiftPM | **PASS** | **59 / 59 tests（8 suites）全绿** |

---

## 4. 顺延与边界声明（Build 110 评估项）

1. **长对话滚动 `UICollectionView` 评估留待 Build 110**：本次严格遵循 Build 109 Option A 顺延红线，**未做** `UICollectionView` 聊天流底层重写；通过 `stableTurns` / `liveTurnStore` 隔离、40ms 流式合批、Equatable 行与离屏阴影瘦身，已解决常规会话与打字/流式期卡顿。若后续真机回归压测在超长富媒体对话（如 100+ 轮含卡片/地图/图片）滚动中仍观测到明显掉帧，将于 **Build 110** 启动 `UICollectionView` 专项评估与改造。
2. **底部导航视觉冻结保留**：严格保留「3 Tab 浮动胶囊 + 独立 Lio 气泡」设计，未改回系统 `UITabBarController`。
3. **跨 PR 并发边界干净**：零触碰 `ios/Modules/CJMessageClient/`、`LioVisaStayCountdown.swift`、`LioArrivalChecklist.swift`、`LioPrivacyPaths.swift`、`LocalSupportDirectory.swift` 及后端/前端/发布配置。

---

## 5. PR `#3709` R1 独立对抗审查退回整改收口（1 P0 + 3 P1 + 4 P2）

独立审查线程 `73af59c2` 针对首版提交提出 1 项隐私竞态 P0、3 项 P1 与 4 项 P2，已全部修复并补充自动化回归门禁：

| 级别 | 修复项 | 代码改动 | 回归测试覆盖 |
|---|---|---|---|
| **P0** | `LocalSupportKeychainDraft` 退出/注销/换号后台写盘 TOCTOU 竞态（防复活 `draft.aesgcm` / Keychain 密钥及防跨会话误删） | `LocalSupportDraftSerialQueue` 新增线程安全单调 per-scope `clearEpochs`（`currentEpoch(for:)` / `advanceEpoch(for:)`）；`clear(_ scope:)` 在 `queue.sync` 内推进 epoch；`loadAsync` / `saveAsync` / `clearAsync` 在 `@MainActor` 与 `isCurrent()` 同块捕获 `capturedEpoch`，并在 `queue.run` 内原子校验不匹配即抛 `Failure.inactiveScope` 且零触碰磁盘/Keychain | `localSupportSerialQueueEpochFenceBlocksStaleAsyncSaveAndClearAfterScopeCleanup`（跨平台）+ `localSupportKeychainDraftEpochFencePreventsResurrectionAndCrossSessionWipe`（`#if os(iOS)` 实测生产 `makeStorage` / `clearScoped`） |
| **P1-1** | `LioChatContinuity.scheduleDraftFlush` 与 `LocalSupportDraft.scheduleDebouncedAsyncSave` `defer` 缺任务 token 导致 cancel-then-reschedule 误清最新防抖 `Task` | 新增单调 `draftFlushTaskID` / `debounceTaskID`；`cancel*` 推进 token；`defer` 与 `while` 循环仅在 token 匹配当前任务时操作/置 `nil` | `debounceCancelThenRescheduleNeverClearsNewerTaskInContinuityAndLocalSupportDraft` |
| **P1-2** | `LioConversation.loadEarlier()` 在 `liveTurnStore.turn` 活跃时重复插入 Turn ID 及错位 `liveInsertionIndex` | 统一基于组合序列执行 `loadEarlier()` 合并并通过共享 `applyCombinedTurns(_:activeLiveID:)` 无重复回写 `stableTurns`、`liveTurnStore` 与 `liveInsertionIndex` | `conversationLoadEarlierDuringTailAndMidListStreamingNeverDuplicatesOrMisplacesLiveTurn`（覆盖尾流正常前插、重叠 ID 搬移零重复、中部重发 `liveInsertionIndex` 平移） |
| **P1-3** | `LioResultEntrance` 同步感知 Chat Tab 可见性 | 注入 `@Environment(LioRouter.self) private var router: LioRouter?`，将 `(router?.tab ?? .chat) == .chat` 纳入 `active` 门控 | `ws5StaticGuardsEnforceTypingIsolationZeroVideoRegressionAndSlimGlassArchitecture` |
| **P2-5** | `LioMyCardsModel.bind(sources:)` 变更 `currentCity` / `hotelStore` 及 `reload()` / `resetContents()` 围栏 | 递增 `mutationGeneration`，并在 `reloadAsync()` 回包校验 `currentCity` 与 `hotelStore` 标准化目录一致 | `myCardsBindCityAndHotelStoreChangeFencesStaleReloadAsync` |
| **P2-6** | `LioTripHomeModel.reload()` / `LioReturnHotelModel.reload()` 同步重载围栏 | 同步 `reload()` 递增 `mutationGeneration`，阻止早先在途 `reloadAsync()` 覆盖 | `tabSwitchModelsReloadOffMainThreadWithoutBlockingAndKeepRaceSafety` |
| **P2-7** | `LioConversation` 40ms 稳态纯文本追加跳过 O(N) `syncDerivedMetadata()` | 当 `turn.status == .answering && !turn.answer.isEmpty` 时跳过全量历史扫描，保持 O(1) 增量更新 | `conversationIsolatesLiveStreamingTurnFromHistoricalStableTurnsAndCoalescesBursts` |
| **P2-8** | `LioHome.continueChat` 保留命令式 `router.tab == .chat` 门控 | 在命令式 `continueChat(_:review:)` 中校验 `router.tab == .chat`（不污染 `body` 观察） | `ws5StaticGuardsEnforceTypingIsolationZeroVideoRegressionAndSlimGlassArchitecture` |

### R2 复测全绿摘要
- **iOS 27.2 Simulator (`CJShell-Package`)**：`LioWS5TypingTabPerfGateTests`（含 `#if os(iOS)` `LocalSupportKeychainDraft` TOCTOU 竞态与 `[WS5-SIM-BENCH]`）及全部 12 套件 **118 / 118 PASS**（`LioPolishU2AskLioTests` 9/9 单独复跑 0.099s PASS，其余 11 套件 109/109 并行 PASS）；最新 `[WS5-SIM-BENCH]`：`prewarm_2frames_ms=41.12 avg_keystroke_ms=0.0064 debounce_tasks=1 stream_100tok_flushes=11 stream_cpu_ms=0.025 avg_tab_switch_ms=0.0015 listening_avplayers=0`
- **iOS 27.2 Simulator (`CJProbeApp` build)**：`BUILD SUCCEEDED`（修改文件 0 warnings）
- **macOS `swift test --package-path ios/Modules/CJShell --no-parallel`**：**3,339 / 3,339 PASS**（含 `LioCopyTests` 0 forbidden terms in 744 files、`LioI18nGatesTests`、`LioWS5TypingTabPerfGateTests` 全绿，修改文件 0 warnings）
- **macOS `LioChatPositionStoreTests`**：**18 / 18 PASS**（0.032s）
- **macOS `swift test --package-path ios/App`**：**59 / 59 PASS**（0.017s）
