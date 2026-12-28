import Foundation
import Testing
@testable import CJLioUser
#if canImport(AppIntents)
import AppIntents
#endif

/// Build 110 B110-4 — Unified AppIntents, ControlWidget, Lock/Home Screen Widgets,
/// Watch Smart Stack Mirror & Interactive Live Activity Store tests (Refs #35, #3651).
struct LioAppIntentsAndWidgetsTests {
    private static var repoRoot: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent() // CJLioUserTests
            .deletingLastPathComponent() // Tests
            .deletingLastPathComponent() // CJShell
            .deletingLastPathComponent() // Modules
            .deletingLastPathComponent() // ios
            .deletingLastPathComponent() // repo root
    }

    private actor RecordingSpeechPlayer: LioChineseSpeechPlayer {
        private var spokenPhrases: [String] = []

        var phrases: [String] { spokenPhrases }

        func speakMandarin(_ text: String) async {
            spokenPhrases.append(text)
        }
    }

    // MARK: - 1. Unified Zero-PII Quick Actions & 7-Language Copy Completeness

    @Test func quickActionsCoverThreeHighFrequencyOnSiteFlowsWithZeroPIIDeepLinksAndSevenLangCopy() {
        #expect(LioQuickActionKind.allCases == [.scanMenu, .faceToFace, .returnHotelDriverCard])
        #expect(LioQuickActionKind.scanMenu.deepLinkURL.absoluteString == "go2china://tool/menu-order")
        #expect(LioQuickActionKind.faceToFace.deepLinkURL.absoluteString == "go2china://tool/face-to-face")
        #expect(LioQuickActionKind.returnHotelDriverCard.deepLinkURL == LioLiveActivityDeepLink.driverCard)

        for action in LioQuickActionKind.allCases {
            #expect(action.deepLinkURL.query == nil, "Quick action deep link must never embed query PII")
            #expect(action.deepLinkURL.fragment == nil)
            #expect(!action.systemImageName.isEmpty)
            #expect(action.controlIdentifier.hasPrefix("space.go2china.app.control."))
        }

        let forbiddenTokens = ["TODO", "TBD", "FIXME", "%@", "%d", "{", "}"]
        let nonEnglishLanguages: [LioLanguage] = [.chinese, .french, .japanese, .russian, .spanish, .korean]

        for lang in LioLanguage.allCases {
            var texts: [String] = [
                LioQuickActionCopy.widgetDisplayName(lang),
                LioQuickActionCopy.widgetDescription(lang),
                LioQuickActionCopy.readyInChina(lang)
            ]
            for action in LioQuickActionKind.allCases {
                texts.append(LioQuickActionCopy.title(action, language: lang))
                texts.append(LioQuickActionCopy.shortTitle(action, language: lang))
                texts.append(LioQuickActionCopy.subtitle(action, language: lang))
            }
            for text in texts {
                #expect(!text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, "Empty copy for \(lang.wireCode)")
                for token in forbiddenTokens {
                    #expect(!text.contains(token), "Placeholder \(token) in \(text)")
                }
            }
            if nonEnglishLanguages.contains(lang) {
                #expect(LioQuickActionCopy.widgetDescription(lang) != LioQuickActionCopy.widgetDescription(.english))
                #expect(LioQuickActionCopy.readyInChina(lang) != LioQuickActionCopy.readyInChina(.english))
                for action in LioQuickActionKind.allCases {
                    #expect(
                        LioQuickActionCopy.subtitle(action, language: lang)
                            != LioQuickActionCopy.subtitle(action, language: .english),
                        "Untranslated subtitle for \(action.rawValue) in \(lang.wireCode)"
                    )
                }
            }
        }
    }

    // MARK: - 2. Interactive App Group Store: Zero-PII Sanitization, Advance Stop & Sign-Out Purge

    @Test func interactiveStoreEnforcesZeroPIIAdvancesNextStopSpeaksSafeMandarinAndClearsOnSignOut() async {
        let backing = LioInMemorySharedKeyValueStore()
        let store = LioLiveActivityInteractiveStore(store: backing)

        let taintedState = LioSharedQuickJourneyState(
            language: .english,
            cityLabel: "Beijing",
            stops: [
                LioSharedJourneyStop(
                    kind: .attractionEntry,
                    titleZH: "故宫博物院",
                    titleEN: "Forbidden City",
                    secondarySubtitle: "Meridian Gate · 08:30",
                    countdownLabel: "25m",
                    progress: 0.3
                ),
                LioSharedJourneyStop(
                    kind: .nextStop,
                    titleZH: "天坛公园",
                    titleEN: "Temple of Heaven",
                    countdownLabel: "1h",
                    progress: 0.6
                ),
                LioSharedJourneyStop(
                    kind: .pickupArrival,
                    titleZH: "首都机场 T3 Passport E12345678",
                    titleEN: "PEK T3 Room 1208",
                    secondarySubtitle: "Call +86 13800138000",
                    transitCode: "CA981",
                    countdownLabel: "40m"
                )
            ],
            currentStopIndex: 0,
            rawRemainingStayDays: 6,
            hotelDisplayNameZH: "北京瑰丽酒店 Room 1502",
            hotelDisplayNameEN: "Rosewood Beijing",
            updatedAt: Date(timeIntervalSince1970: 1_000)
        )

        // Hotel ZH with room number must fail-closed to nil while clean EN brand name survives.
        #expect(taintedState.hotelDisplayNameZH == nil)
        #expect(taintedState.hotelDisplayNameEN == "Rosewood Beijing")
        // Third stop had PII in titleZH, titleEN, secondarySubtitle -> all stripped fail-closed, safe transit code preserved.
        #expect(taintedState.stops[2].titleZH.isEmpty)
        #expect(taintedState.stops[2].titleEN.isEmpty)
        #expect(taintedState.stops[2].secondarySubtitle == nil)
        #expect(taintedState.stops[2].transitCode == "CA981")

        store.saveJourneyState(taintedState)
        let loaded = store.loadJourneyState()
        #expect(loaded == taintedState)

        // Advance from Stop 0 -> Stop 1 via interactive intent executor.
        let step1 = await LioAppIntentExecutor.performAdvanceNextStop(
            store: store,
            now: Date(timeIntervalSince1970: 2_000)
        )
        #expect(step1?.didAdvance == true)
        #expect(step1?.state.currentStopIndex == 1)
        #expect(step1?.snapshot?.primaryTitle == "Temple of Heaven")
        #expect(step1?.snapshot?.deepLinkURL == LioLiveActivityDeepLink.driverCard)

        // Speak Chinese intent strictly prefers sanitized Chinese `titleZH` (containing Han characters)
        // and NEVER feeds English names into `zh-CN` Mandarin TTS.
        let speechPlayer = RecordingSpeechPlayer()
        let spoken = await LioAppIntentExecutor.performSpeakChinese(
            store: store,
            player: speechPlayer,
            now: Date(timeIntervalSince1970: 2_010)
        )
        #expect(await speechPlayer.phrases == [spoken])
        #expect(spoken.contains("天坛公园"))
        #expect(!spoken.contains("Temple of Heaven"))
        #expect(!LioLiveActivityPrivacyGuard.containsForbiddenPII(spoken))

        // English-only stop without Chinese `titleZH` must fall back to polite generic Mandarin (never English).
        let englishOnlyStore = LioLiveActivityInteractiveStore(store: LioInMemorySharedKeyValueStore())
        englishOnlyStore.saveJourneyState(LioSharedQuickJourneyState(
            language: .english,
            stops: [LioSharedJourneyStop(kind: .nextStop, titleZH: "", titleEN: "Temple of Heaven")]
        ))
        let spokenEnglishOnly = await LioAppIntentExecutor.performSpeakChinese(
            store: englishOnlyStore,
            player: speechPlayer
        )
        #expect(!spokenEnglishOnly.contains("Temple of Heaven"))
        #expect(spokenEnglishOnly == "您好，请问可以帮我指一下路吗？谢谢！")

        // Advance to Stop 2 (which had PII stripped): spoken directive must never contain PII.
        let step2 = await LioAppIntentExecutor.performAdvanceNextStop(
            store: store,
            now: Date(timeIntervalSince1970: 2_020)
        )
        #expect(step2?.didAdvance == true)
        #expect(step2?.state.currentStopIndex == 2)
        let spokenPickup = await LioAppIntentExecutor.performSpeakChinese(
            store: store,
            player: speechPlayer,
            now: Date(timeIntervalSince1970: 2_030)
        )
        #expect(!spokenPickup.contains("12345678"))
        #expect(!spokenPickup.contains("1208"))
        #expect(!spokenPickup.contains("13800138000"))

        // Advancing at the final stop saturates cleanly without crashing.
        let step3 = await LioAppIntentExecutor.performAdvanceNextStop(
            store: store,
            now: Date(timeIntervalSince1970: 2_040)
        )
        #expect(step3?.didAdvance == false)
        #expect(step3?.state.currentStopIndex == 2)

        // Pending quick action handoff is consume-once.
        _ = LioAppIntentExecutor.performQuickAction(.scanMenu, store: store, now: Date(timeIntervalSince1970: 2_050))
        #expect(store.peekPendingQuickAction()?.action == .scanMenu)
        let consumed = store.consumePendingQuickAction()
        #expect(consumed?.action == .scanMenu)
        #expect(consumed?.deepLinkPath == "go2china://tool/menu-order")
        #expect(store.consumePendingQuickAction() == nil)

        // Sign-out / account deletion purge wipes all App Group keys.
        store.clearAll()
        #expect(store.loadJourneyState() == nil)
        #expect(store.peekPendingQuickAction() == nil)
    }

    @Test func tamperedSharedStateJSONDecodesFailClosedWithoutPIILeaks() throws {
        let tamperedJSON = """
        {
          "languageCode": "zh-Hans",
          "cityLabel": "Shanghai Conf #XY9988",
          "stops": [
            {
              "kind": "pickup_arrival",
              "titleZH": "浦东机场 房号 908",
              "titleEN": "PVG Guest: Alice Smith",
              "secondarySubtitle": "alice@example.com",
              "transitCode": "PASS123456",
              "countdownLabel": "13912345678",
              "progress": 9.5,
              "deepLinkPath": "https://evil.example/?token=secret"
            }
          ],
          "currentStopIndex": 99,
          "remainingStayDays": -2,
          "hotelDisplayNameZH": "外滩华尔道夫 1208室",
          "hotelDisplayNameEN": "Waldorf Room 1208",
          "updatedAtEpoch": 1700000000
        }
        """.data(using: .utf8)!

        let decoded = try JSONDecoder().decode(LioSharedQuickJourneyState.self, from: tamperedJSON)
        #expect(decoded.cityLabel.isEmpty)
        #expect(decoded.currentStopIndex == 0)
        #expect(decoded.isStayOverdue == true)
        #expect(decoded.overdueDays == 2)
        #expect(decoded.hotelDisplayNameZH == nil)
        #expect(decoded.hotelDisplayNameEN == nil)
        let stop = try #require(decoded.currentStop)
        #expect(stop.titleZH.isEmpty)
        #expect(stop.titleEN.isEmpty)
        #expect(stop.secondarySubtitle == nil)
        #expect(stop.transitCode == nil)
        #expect(stop.countdownLabel.isEmpty)
        #expect(stop.progress == 1.0)
        #expect(stop.deepLinkURL == LioLiveActivityDeepLink.pickupArrival)

        let widgetSnapshot = LioQuickLaunchWidgetSnapshot(date: Date(timeIntervalSince1970: 100), state: decoded)
        #expect(!LioLiveActivityPrivacyGuard.containsForbiddenPII(widgetSnapshot.headline))
        #expect(!LioLiveActivityPrivacyGuard.containsForbiddenPII(widgetSnapshot.cityLabel))
        #expect(widgetSnapshot.isStayOverdue == true)
    }

    @Test @MainActor func appIntentRouteBridgeRoutesAllThreeActionsIntoRouterAndLiveActivityRoute() {
        let backing = LioInMemorySharedKeyValueStore()
        let store = LioLiveActivityInteractiveStore(store: backing)
        let router = LioRouter(tab: .chat, toolsShown: true)
        let liveRoute = LioLiveActivityRoute(interactiveStore: store)

        _ = LioAppIntentExecutor.performQuickAction(.scanMenu, store: store)
        let r1 = LioAppIntentRouteBridge.consumePendingAction(store: store, router: router, liveActivityRoute: liveRoute)
        #expect(r1 == .scanMenu)
        #expect(router.tab == .tools)
        #expect(router.toolsPath.first?.tool == .menuOrder)

        _ = LioAppIntentExecutor.performQuickAction(.faceToFace, store: store)
        let r2 = LioAppIntentRouteBridge.consumePendingAction(store: store, router: router, liveActivityRoute: liveRoute)
        #expect(r2 == .faceToFace)
        #expect(router.toolsPath.first?.tool == .faceToFace)

        _ = LioAppIntentExecutor.performQuickAction(.returnHotelDriverCard, store: store)
        let r3 = LioAppIntentRouteBridge.consumePendingAction(store: store, router: router, liveActivityRoute: liveRoute)
        #expect(r3 == .returnHotelDriverCard)
        #expect(liveRoute.pending == .driverCard)
        #expect(liveRoute.pendingURL == LioLiveActivityDeepLink.driverCard)

        // End-to-end drain via public LioLiveActivityRoute.consumePendingQuickActionFromSharedStore().
        liveRoute.clear()
        _ = LioAppIntentExecutor.performQuickAction(.returnHotelDriverCard, store: store)
        #expect(LioAppIntentRouteBridge.drainPendingQuickAction(into: liveRoute) == .returnHotelDriverCard)
        #expect(liveRoute.pending == .driverCard)

        var handled: [LioQuickActionKind] = []
        _ = LioAppIntentExecutor.performQuickAction(.scanMenu, store: store)
        #expect(liveRoute.consumePendingQuickActionFromSharedStore() == .scanMenu)
        #expect(liveRoute.pendingQuickAction == .scanMenu)
        liveRoute.bindQuickActionHandler { action in
            handled.append(action)
            return true
        }
        #expect(handled == [.scanMenu])
        #expect(liveRoute.pendingQuickAction == nil)
    }

    @Test @MainActor func accountScopeFencingWidgetReloadsAndAppGroupFailClosedHold() async throws {
        final class ReloadCounter: @unchecked Sendable {
            private let lock = NSLock()
            private var value = 0
            var count: Int { lock.lock(); defer { lock.unlock() }; return value }
            func increment() { lock.lock(); value += 1; lock.unlock() }
        }

        let scopeA = LioAttractionReminderScope(account: "account-alpha").segment
        let scopeB = LioAttractionReminderScope(account: "account-beta").segment
        let reloads = ReloadCounter()
        let backing = LioInMemorySharedKeyValueStore()
        let store = LioLiveActivityInteractiveStore(store: backing, onWidgetReload: { reloads.increment() })

        // Reject invalid / PII scope segments fail-closed.
        #expect(LioSharedQuickJourneyState.validatedScopeSegment("not-hex-passport-E12345678") == nil)
        #expect(LioSharedQuickJourneyState.validatedScopeSegment(scopeA) == scopeA)

        let stateA = LioSharedQuickJourneyState(
            accountScopeSegment: scopeA,
            language: .english,
            cityLabel: "Beijing",
            stops: [LioSharedJourneyStop(kind: .nextStop, titleZH: "故宫博物院", titleEN: "Forbidden City")]
        )
        store.saveJourneyState(stateA)
        #expect(reloads.count == 1)

        // Strict scope verification: account A succeeds, account B and nil fail closed.
        #expect(store.loadJourneyState(expectedAccountScopeSegment: scopeA) == stateA)
        #expect(store.loadJourneyState(expectedAccountScopeSegment: scopeB) == nil)
        #expect(store.loadJourneyState(expectedAccountScopeSegment: nil) == nil)

        // LioLiveActivityRoute.clear() synchronously clears App Group state & reloads WidgetKit timelines.
        let route = LioLiveActivityRoute(interactiveStore: store)
        #expect(route.open(LioLiveActivityDeepLink.driverCard))
        route.clear()
        #expect(store.loadJourneyState() == nil)
        #expect(reloads.count == 2)

        // LioJourneyLiveActivityController syncs live snapshot & clears App Group + reloads widgets on sign-out/deletion.
        let runtime = LioNoopLiveActivityRuntime()
        let controller = LioJourneyLiveActivityController(
            runtime: runtime,
            isFeatureEnabled: { true },
            interactiveStore: store,
            accountScopeSegment: scopeA
        )
        store.saveJourneyState(stateA)
        let beforeClear = reloads.count
        controller.invalidateAndCancelPending()
        #expect(store.loadJourneyState() == nil)
        #expect(reloads.count == beforeClear + 1)

        store.saveJourneyState(stateA)
        let beforeSignOut = reloads.count
        _ = await controller.handleSignOut()
        #expect(store.loadJourneyState() == nil)
        #expect(reloads.count > beforeSignOut)

        store.saveJourneyState(stateA)
        let beforeDeletion = reloads.count
        _ = await controller.handleAccountDeletion()
        #expect(store.loadJourneyState() == nil)
        #expect(reloads.count > beforeDeletion)

        // P2-4: Empty/unprovisioned App Group suite fails closed without masquerading via UserDefaults.standard.
        let unavailableGroup = LioAppGroupDefaultsStore(suiteName: "")
        #expect(!unavailableGroup.isCrossProcessAvailable)
        unavailableGroup.set(Data("test".utf8), forKey: "g2c.test.key")
        #expect(unavailableGroup.data(forKey: "g2c.test.key") == nil)

        // 7-language ControlWidget display/description & system language resolution.
        for lang in LioLanguage.allCases {
            for action in LioQuickActionKind.allCases {
                #expect(!LioQuickActionCopy.controlDisplayName(action, language: lang).isEmpty)
                #expect(!LioQuickActionCopy.controlDescription(action, language: lang).isEmpty)
            }
        }
        #expect(LioQuickActionCopy.currentSystemLanguage(preferredLanguages: ["ja-JP", "en-US"]) == .japanese)
        #expect(LioQuickActionCopy.currentSystemLanguage(preferredLanguages: ["de-DE", "ko-KR"]) == .german)
        #expect(LioQuickActionCopy.currentSystemLanguage(preferredLanguages: ["pt-BR", "ko-KR"]) == .korean)
        #expect(LioQuickActionCopy.currentSystemLanguage(preferredLanguages: ["ar-SA"]) == .english)
    }

    // MARK: - 3. AppIntents, ControlWidget, Watch Smart Stack & Extension-Safe Source Gates

    @Test func appIntentsControlWidgetsAndWatchSmartStackWireCleanlyWithZeroExtensionViolations() throws {
        #if canImport(AppIntents)
        #expect(LioQuickActionAppEnum.allCases.count == 3)
        #expect(LioAppShortcutsCatalog.entries.count == 3)
        #expect(LioScanMenuIntent.isDiscoverable)
        #expect(LioFaceToFaceIntent.isDiscoverable)
        #expect(LioReturnHotelDriverCardIntent.isDiscoverable)
        #endif

        let hostShortcuts = try String(
            contentsOf: Self.repoRoot.appendingPathComponent("ios/App/G2CAppShortcuts.swift"),
            encoding: .utf8
        )
        #expect(hostShortcuts.contains("struct G2CAppShortcutsProvider: AppShortcutsProvider"))
        #expect(hostShortcuts.contains("LioScanMenuIntent()"))
        #expect(hostShortcuts.contains("LioFaceToFaceIntent()"))
        #expect(hostShortcuts.contains("LioReturnHotelDriverCardIntent()"))
        #expect(hostShortcuts.contains("G2CAppIntentsPackage: AppIntentsPackage"))

        let pbx = try String(
            contentsOf: Self.repoRoot.appendingPathComponent("ios/CJProbeApp.xcodeproj/project.pbxproj"),
            encoding: .utf8
        )
        #expect(pbx.contains("App/G2CAppShortcuts.swift"))

        let bundle = try String(
            contentsOf: Self.repoRoot.appendingPathComponent("ios/Widgets/G2CWidgetsBundle.swift"),
            encoding: .utf8
        )
        #expect(bundle.contains("@main"))
        #expect(bundle.contains("WidgetBundle"))
        #expect(bundle.contains("LioJourneyLiveActivityWidget"))
        #expect(bundle.contains("LioJourneyLiveActivitySmartStackWidget"))
        #expect(bundle.contains("LioQuickLaunchWidget"))
        #expect(bundle.contains("LioScanMenuControlWidget"))
        #expect(bundle.contains("LioFaceToFaceControlWidget"))
        #expect(bundle.contains("LioHotelDriverCardControlWidget"))
        #expect(bundle.contains("#available(iOS 18.0, *)"))
        #expect(bundle.contains("import CJLioLiveActivity"))

        let views = try String(
            contentsOf: Self.repoRoot.appendingPathComponent("ios/Modules/CJShell/Sources/CJLioUser/LiveActivity/LioJourneyLiveActivityViews.swift"),
            encoding: .utf8
        )
        #expect(views.contains(".supplementalActivityFamilies([.small])"))
        #expect(views.contains("LioWatchSmartStackActivityView"))
        #expect(views.contains("Button(intent: LioAdvanceNextStopLiveActivityIntent())"))
        #expect(views.contains("Button(intent: LioSpeakDestinationChineseIntent())"))
        // P1-3 regression guard: visa stay warning & expanded status badge must NEVER be hidden in `#else`.
        #expect(!views.contains("#else\n                if state.kind != .visaStayCountdown"))
        #expect(!views.contains("#else\n                Text(state.statusBadgeText())"))
        #expect(views.contains("LioLiveActivityCopy.staySummary(for: state)"))
        #expect(views.contains("Text(state.statusBadgeText())"))

        // P1-1 regression guard: speech player awaits AVSpeechSynthesizerDelegate completion with timeout & cancellation.
        let storeSrc = try String(
            contentsOf: Self.repoRoot.appendingPathComponent("ios/Modules/CJShell/Sources/CJLioUser/LiveActivity/LioLiveActivityInteractiveStore.swift"),
            encoding: .utf8
        )
        #expect(storeSrc.contains("AVSpeechSynthesizerDelegate"))
        #expect(storeSrc.contains("didFinish"))
        #expect(storeSrc.contains("didCancel"))
        #expect(storeSrc.contains("withTaskCancellationHandler"))

        let quickWidgets = try String(
            contentsOf: Self.repoRoot.appendingPathComponent("ios/Modules/CJShell/Sources/CJLioUser/LiveActivity/LioQuickLaunchWidgets.swift"),
            encoding: .utf8
        )
        #expect(quickWidgets.contains("ControlWidget"))
        #expect(quickWidgets.contains("ControlWidgetButton"))
        #expect(quickWidgets.contains("StaticControlConfiguration"))
        #expect(quickWidgets.contains("accessoryCircular"))
        #expect(quickWidgets.contains("accessoryRectangular"))
        #expect(quickWidgets.contains("accessoryInline"))
        #expect(quickWidgets.contains("accessibilityReduceMotion"))
        #expect(quickWidgets.contains("accessibilityReduceTransparency"))

        // Extension safety: ZERO UIApplication.shared, ZERO .compositingGroup(), ZERO sync FileManager I/O in executable code.
        let extensionFiles = [
            "ios/Widgets/G2CWidgetsBundle.swift",
            "ios/Modules/CJShell/Sources/CJLioUser/LiveActivity/LioJourneyLiveActivityModel.swift",
            "ios/Modules/CJShell/Sources/CJLioUser/LiveActivity/LioJourneyLiveActivityViews.swift",
            "ios/Modules/CJShell/Sources/CJLioUser/LiveActivity/LioLiveActivityInteractiveStore.swift",
            "ios/Modules/CJShell/Sources/CJLioUser/LiveActivity/LioAppIntents.swift",
            "ios/Modules/CJShell/Sources/CJLioUser/LiveActivity/LioQuickLaunchWidgets.swift"
        ]
        for rel in extensionFiles {
            let raw = try String(contentsOf: Self.repoRoot.appendingPathComponent(rel), encoding: .utf8)
            let codeOnly = raw
                .components(separatedBy: .newlines)
                .filter { !$0.trimmingCharacters(in: .whitespaces).hasPrefix("//") }
                .joined(separator: "\n")
            #expect(!codeOnly.contains("UIApplication.shared"), "Extension-unsafe UIApplication.shared in \(rel)")
            #expect(!codeOnly.contains(".compositingGroup()"), "Forbidden offscreen FBO .compositingGroup() in \(rel)")
            #expect(!codeOnly.contains("FileManager.default"), "Forbidden sync FileManager.default in \(rel)")
            #expect(!codeOnly.contains("Data(contentsOf:"), "Forbidden sync Data(contentsOf:) in \(rel)")
        }
    }
}
