import CJMessageHTTP
import Foundation
import Observation
import Testing
#if canImport(UserNotifications)
import UserNotifications
#endif
@testable import CJLioUser

/// Build 109 Phase 2-A iOS UI, 7-Language Localization, Pure ShowCard Notification Suppression,
/// Offline Static Emergency Card (4-Tab + Suspended/Offline Access), PR-A 120Hz Typing Isolation
/// & PR-B Occlusion Lease / Zero-Offscreen-FBO Behavioral Regression Suite.
@Suite @MainActor struct LioV4FocusBarAndCardsTests {
    private static var sourcesURL: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("Sources/CJLioUser")
    }

    private func loadSource(_ relativePath: String) throws -> String {
        try String(contentsOf: Self.sourcesURL.appendingPathComponent(relativePath), encoding: .utf8)
    }

    // MARK: - 1. 7-Language Exhaustive Localization & Zero Raw City Codes / Hardcoded English (Case #27, P1-2)

    @Test func allSevenLanguagesCoverFocusBarDisambiguationOptionsCityCodesArchiveShowCardAndEmergency() throws {
        #expect(LioLanguage.allCases.count == 7)

        let controller = LioV4FocusController(deviceAlias: "ios", accountScope: "acct:u", initialMemoryEpoch: 1)
        let previewFrame = try controller.focusPreviewCity(
            episodeId: "ep_gz",
            cityKey: "CN_440100",
            cityName: "CN_440100", // Verify raw canonical city key localizes cleanly instead of showing "CN_440100"!
            copiedPaceRef: "pace:relaxed"
        )
        let compareFrame = try controller.focusCompareCities(
            episodeId: "ep_cmp",
            leftCityKey: "CN_110000",
            leftCityName: "Beijing",
            rightCityKey: "CN_440100",
            rightCityName: "Guangzhou"
        )
        let tripFrame = try controller.focusTripSlot(
            episodeId: "ep_trip",
            journeyId: "J1",
            cityKey: "CN_110000",
            cityName: "Beijing",
            dateSlotLabel: "Dec 27"
        )

        let semanticOptions: [LioV4DisambiguationOption] = [
            LioV4DisambiguationOption(id: "o1", title: .chooseAnotherBranch),
            LioV4DisambiguationOption(id: "o2", title: .refreshOptions),
            LioV4DisambiguationOption(id: "o3", title: .pickAnotherArea),
            LioV4DisambiguationOption(id: "o4", title: .switchToActiveCity(cityKey: "CN_440100", displayName: nil)),
            LioV4DisambiguationOption(id: "o5", title: .listItem(ordinal: 2, venueName: "B店")),
        ]

        for lang in LioLanguage.allCases {
            let previewLabel = LioV4FocusCopy.capsuleTitle(for: previewFrame, language: lang)
            #expect(!previewLabel.isEmpty)
            #expect(!previewLabel.contains("CN_440100"))
            #expect(!LioV4FocusCopy.capsuleTitle(for: compareFrame, language: lang).isEmpty)
            #expect(!LioV4FocusCopy.capsuleTitle(for: tripFrame, language: lang).isEmpty)
            #expect(!LioV4FocusCopy.basisButtonTitle(lang).isEmpty)
            #expect(!LioV4FocusCopy.detachAccessibilityLabel(lang).isEmpty)
            #expect(!LioV4FocusCopy.basisPaceCopiedOnlyNotice(lang).isEmpty)
            #expect(!LioV4FocusCopy.basisPrivacyFootnote(lang).isEmpty)
            #expect(!LioV4FocusCopy.archivedCapsuleTitle(count: 2, language: lang).isEmpty)
            #expect(!LioV4FocusCopy.archiveReadOnlyNotice(lang).isEmpty)
            #expect(!LioV4FocusCopy.pureShowCardTitle(lang).isEmpty)
            #expect(!LioV4FocusCopy.pureShowCardPrivacyHint(lang).isEmpty)
            #expect(!LioV4FocusCopy.emergencyTitle(lang).isEmpty)
            #expect(!LioV4FocusCopy.emergencyInstantBadge(lang).isEmpty)
            #expect(!LioV4FocusCopy.emergencyMedicalBoundaryNotice(lang).isEmpty)
            #expect(!LioV4FocusCopy.emergencyMoreDirectoryTitle(lang).isEmpty)

            for option in semanticOptions {
                let localized = LioV4FocusCopy.disambiguationOptionLabel(option, language: lang)
                #expect(!localized.isEmpty)
                #expect(!localized.contains("CN_440100"))
                if lang != .english {
                    #expect(localized != "Choose another branch")
                    #expect(localized != "Refresh options")
                    #expect(localized != "Pick another area")
                }
            }

            for cat in LioV4PreferenceCategory.allCases {
                #expect(!LioV4FocusCopy.preferenceCategoryLabel(cat, language: lang).isEmpty)
            }
            for reason in [
                LioV4DisambiguationReason.explicitVsImplicitConflict,
                .multipleListsAmbiguous,
                .crossDeviceOtherVenue,
                .missingBranchEvidence,
                .cityMismatch,
                .rankInvalidatedRepick,
            ] {
                #expect(!LioV4FocusCopy.disambiguationPromptTitle(reason, language: lang).isEmpty)
            }
        }

        // Exact Chinese capsule wording checks from spec §1.1
        #expect(LioV4FocusCopy.capsuleTitle(for: previewFrame, language: .chinese) == "广州 · 仅预览")
        let zhCompare = try controller.focusCompareCities(
            episodeId: "ep_cmp_zh",
            leftCityKey: "CN_110000",
            leftCityName: "北京",
            rightCityKey: "CN_440100",
            rightCityName: "广州"
        )
        #expect(LioV4FocusCopy.capsuleTitle(for: zhCompare, language: .chinese) == "比较：北京 vs 广州")
    }

    // MARK: - 2. Pure ShowCard Runtime Sanitization & Foreground Notification Banner Suppression (P1-3, P2-2)

    @Test func pureShowCardSanitizesSensitiveProseAndSuppressesForegroundNotificationsWhilePresented() {
        // 1. Runtime sensitive prose stripping on ShowCard whitelist content.
        let card = LioV4PureShowCardContent(
            kind: .driver,
            headlineZH: "师傅您好，请送我到北京路步行街",
            detailLinesZH: [
                "越秀区北京路步行街北段",
                "我有花生过敏，离婚后独自旅行", // Must be stripped!
            ],
            travelerSubtitle: "Please take me to Beijing Road Pedestrian Street",
            footerNoteZH: "谢谢师傅"
        )
        #expect(card.headlineZH == "师傅您好，请送我到北京路步行街")
        #expect(card.detailLinesZH == ["越秀区北京路步行街北段"])

        let staffCheck = LioV4PureShowCardContent.allergenStaffCheck(
            venueNameZH: "A店（国贸分店）",
            dishNamesZH: ["松鼠桂鱼", "蒜蓉菜心"],
            language: .chinese
        )
        #expect(staffCheck.kind == .allergenCheck)
        #expect(staffCheck.headlineZH.contains("花生"))
        #expect(staffCheck.detailLinesZH == ["A店（国贸分店）", "松鼠桂鱼", "蒜蓉菜心"])

        // 2. Real behavioral test of `LioReminderPresentation` foreground banner suppression gate (P1-3)!
        #if canImport(UserNotifications)
        let presenter = LioReminderPresentation()
        let reminderID = LioAttractionReminderItem.prefix + "acct1:booking_1"
        let nonReminderID = "other.notification.id"

        // Baseline: Go2China reminder shows in foreground, non-reminder does not.
        #expect(!presenter.isSuppressingForegroundBanners)
        #expect(presenter.foregroundPresentationOptions(for: reminderID) == [.banner, .list, .sound])
        #expect(presenter.foregroundPresentationOptions(for: nonReminderID).isEmpty)

        // Nested Pure ShowCard presentations suppress foreground banners until ALL cards dismiss!
        let token1 = presenter.beginPureShowCardSuppression()
        #expect(presenter.isSuppressingForegroundBanners)
        #expect(presenter.foregroundPresentationOptions(for: reminderID).isEmpty)

        let token2 = presenter.beginPureShowCardSuppression()
        presenter.endPureShowCardSuppression(token1)
        #expect(presenter.isSuppressingForegroundBanners)
        #expect(presenter.foregroundPresentationOptions(for: reminderID).isEmpty)

        presenter.endPureShowCardSuppression(token2)
        #expect(!presenter.isSuppressingForegroundBanners)
        #expect(presenter.foregroundPresentationOptions(for: reminderID) == [.banner, .list, .sound])
        #endif
    }

    // MARK: - 3. Offline Static Emergency Catalog & 4-Tab / Suspended Direct Open Verification (Case #20, P1-4)

    @Test func offlineEmergencyCatalogProvidesSixNumbersChineseHelpCardsAndMedicalBoundaries() {
        let numbers = LioV4OfflineEmergencyCatalog.hotlines.map(\.number)
        #expect(numbers == ["110", "120", "119", "122", "12308", "12367"])
        for hotline in LioV4OfflineEmergencyCatalog.hotlines {
            #expect(hotline.telURL.absoluteString == "tel:\(hotline.number)")
            for lang in LioLanguage.allCases {
                #expect(!hotline.localizedTitle(lang).isEmpty)
            }
        }

        #expect(LioV4OfflineEmergencyCatalog.helpPhrases.count >= 4)
        for phrase in LioV4OfflineEmergencyCatalog.helpPhrases {
            for lang in LioLanguage.allCases {
                let showCard = phrase.asPureShowCard(language: lang)
                #expect(showCard.kind == .emergencyHelp)
                #expect(!showCard.headlineZH.isEmpty)
            }
        }

        let zhNotice = LioV4FocusCopy.emergencyMedicalBoundaryNotice(.chinese)
        #expect(zhNotice.contains("不提供疾病诊断"))
        #expect(zhNotice.contains("不推荐用药"))
        #expect(zhNotice.contains("不推荐商业医院"))
        let enNotice = LioV4FocusCopy.emergencyMedicalBoundaryNotice(.english)
        #expect(enNotice.contains("does not diagnose"))
        #expect(enNotice.contains("recommend medications"))
        #expect(enNotice.contains("commercial hospitals"))
    }

    // MARK: - 4. PR-A 120Hz Typing Isolation, PR-B Occlusion Lease & 4-Tab / Suspended SOS Structural Guards

    @Test func prA120HzTypingIsolationPRBOcclusionLeaseAndFourTabOfflineEmergencyHold() throws {
        let draftState = LioComposerDraftState(initialText: "")
        let focusController = LioV4FocusController(deviceAlias: "ios", accountScope: "acct:u", initialMemoryEpoch: 1)
        _ = try focusController.focusPreviewCity(episodeId: "ep_1", cityKey: "CN_440100", cityName: "广州")

        final class Flag: @unchecked Sendable { var fired = false }
        let focusInvalidated = Flag()
        withObservationTracking {
            _ = focusController.activeFrame
            _ = focusController.isBasisExpanded
            _ = focusController.disambiguationPrompt
            _ = focusController.revision
        } onChange: {
            focusInvalidated.fired = true
        }

        // Rapid 120Hz keystrokes in LioComposerDraftState emit ZERO Focus Bar / FocusController invalidations!
        draftState.setFocused(true)
        for i in 1...120 {
            draftState.syncFromComposer("Plan Guangzhou 3 days \(i)")
        }
        #expect(!focusInvalidated.fired)

        // Structural guards for PR-A, PR-B occlusion lease, P1-3 notification suppression, and P1-4 4-tab/suspended SOS.
        let home = try loadSource("LioHome.swift")
        let focusBar = try loadSource("FocusV4/LioV4FocusBarView.swift")
        let pureShowCard = try loadSource("FocusV4/LioV4PureShowCardView.swift")
        let emergencyCard = try loadSource("FocusV4/LioV4OfflineEmergencyCardView.swift")
        let emergencySupport = try loadSource("LioEmergencySupport.swift")
        let tabContainer = try loadSource("LioTabContainer.swift")
        let tripsView = try loadSource("LioTripsView.swift")
        let tripHomeView = try loadSource("LioTripHomeView.swift")
        let toolsView = try loadSource("LioToolsView.swift")
        let mePages = try loadSource("LioMePages.swift")
        let meView = try loadSource("LioMeView.swift")

        // LioHome.body must NEVER observe focusController properties directly.
        let homeBodyStart = try #require(home.range(of: "public var body: some View {"))
        let homeBodyEnd = try #require(home.range(of: "private var chat: some View {"))
        let homeBodySlice = String(home[homeBodyStart.lowerBound..<homeBodyEnd.lowerBound])
        #expect(!homeBodySlice.contains("focusController.activeFrame"))
        #expect(!homeBodySlice.contains("focusController.archivedEpisodes"))
        #expect(!homeBodySlice.contains("focusController.activeShowCard"))
        #expect(home.contains("LioV4FocusBarView(controller: focusController, language: language).equatable()"))
        #expect(home.contains("LioV4ArchivedHistoryCapsule(controller: focusController, language: language).equatable()"))
        #expect(home.contains("LioV4PureShowCardHost(controller: focusController, language: language).equatable()"))
        #expect(home.contains("focusController.syncAccount(to:"))
        #expect(home.contains("focusController.cancelAllInFlightStreams()"))

        // P1-4: Suspended SOS overlay works on ALL tabs even when `showsTools == false`, and `LioEmergencySupportSheet`
        // opens `LioV4OfflineEmergencyCardView` directly (zero sync disk/Keychain read on open!).
        #expect(homeBodySlice.contains("if chatControlsSuspended {"))
        #expect(!homeBodySlice.contains("if showsTools && tab == .chat && chatControlsSuspended"))
        #expect(emergencySupport.contains("LioV4OfflineEmergencyCardView("))
        #expect(tripsView.contains("lio.v4.trips.sos"))
        #expect(tripHomeView.contains("openOfflineEmergencyCard"))
        #expect(toolsView.contains("lio.v4.tools.sos"))
        #expect(mePages.contains("lio.v4.me.sos"))
        #expect(meView.contains("lio.v4.me.sos"))
        #expect(tabContainer.contains("LioV4OfflineEmergencyCardView(language: language)"))

        // P1-3: Pure ShowCard wires paired notification banner suppression on appear/disappear.
        #expect(pureShowCard.contains("LioReminderPresentation.shared.beginPureShowCardSuppression("))
        #expect(pureShowCard.contains("LioReminderPresentation.shared.endPureShowCardSuppression("))

        // P2-1 + PR-B: All 3 new sheets pause root aurora via `LioBackgroundOcclusionLease` and add zero offscreen FBOs.
        #expect(focusBar.contains("LioBackgroundOcclusionLease()"))
        #expect(focusBar.contains(".lioV4BackgroundOcclusion()"))
        #expect(pureShowCard.contains(".lioV4BackgroundOcclusion()"))
        #expect(emergencyCard.contains(".lioV4BackgroundOcclusion()"))
        for fileText in [focusBar, pureShowCard, emergencyCard] {
            #expect(!fileText.contains(".compositingGroup()"))
            #expect(!fileText.contains("isIdleTimerDisabled"))
        }
        #expect(focusBar.contains("struct LioV4FocusBarView: View, Equatable"))
    }
}
