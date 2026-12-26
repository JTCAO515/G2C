import CJMessageHTTP
import Foundation
import Observation
import Testing
@testable import CJLioUser

/// Build 109 Phase 2-A iOS UI, 7-Language Localization, Pure ShowCard, Offline Static Emergency Card,
/// PR-A 120Hz Typing Isolation & PR-B Zero-Offscreen-FBO Regression Suite.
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

    // MARK: - 1. 7-Language Exhaustive Localization (Case #27)

    @Test func allSevenLanguagesCoverFocusBarBasisDisambiguationArchiveShowCardAndEmergency() throws {
        #expect(LioLanguage.allCases.count == 7)

        let controller = LioV4FocusController(deviceAlias: "ios", accountScope: "acct:u", initialMemoryEpoch: 1)
        let previewFrame = try controller.focusPreviewCity(
            episodeId: "ep_gz",
            cityKey: "CN_440100",
            cityName: "Guangzhou",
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

        for lang in LioLanguage.allCases {
            #expect(!LioV4FocusCopy.capsuleTitle(for: previewFrame, language: lang).isEmpty)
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
        let zhPreview = try controller.focusPreviewCity(episodeId: "ep_gz_zh", cityKey: "CN_440100", cityName: "广州")
        #expect(LioV4FocusCopy.capsuleTitle(for: zhPreview, language: .chinese) == "广州 · 仅预览")
        let zhCompare = try controller.focusCompareCities(
            episodeId: "ep_cmp_zh",
            leftCityKey: "CN_110000",
            leftCityName: "北京",
            rightCityKey: "CN_440100",
            rightCityName: "广州"
        )
        #expect(LioV4FocusCopy.capsuleTitle(for: zhCompare, language: .chinese) == "比较：北京 vs 广州")
    }

    // MARK: - 2. Pure ShowCard Whitelist & Zero Privacy Bleed (Spec §1.1.6, Case #05)

    @Test func pureShowCardWhitelistBlocksHistoryFocusBarNotificationsAndSensitiveProse() {
        let card = LioV4PureShowCardContent(
            kind: .driver,
            headlineZH: "师傅您好，请送我到北京路步行街",
            detailLinesZH: [
                "越秀区北京路步行街北段",
                "我有花生过敏，离婚后独自旅行", // Sensitive prose MUST be stripped!
            ],
            travelerSubtitle: "Please take me to Beijing Road Pedestrian Street",
            footerNoteZH: "谢谢师傅"
        )
        #expect(!card.displaysChatHistory)
        #expect(!card.displaysFocusBar)
        #expect(!card.displaysPrivateProfileOrNotes)
        #expect(!card.displaysNotificationBody)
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
    }

    // MARK: - 3. Offline Static Emergency Card (Zero Auth/Network/LLM, 6 Numbers, Safety Boundaries — Case #20)

    @Test func offlineStaticEmergencyCardRequiresZeroAuthNetworkOrLLMAndHonorsMedicalBoundaries() {
        #expect(!LioV4OfflineEmergencyCatalog.requiresAuthentication)
        #expect(!LioV4OfflineEmergencyCatalog.requiresNetwork)
        #expect(!LioV4OfflineEmergencyCatalog.requiresLLM)
        #expect(!LioV4OfflineEmergencyCatalog.providesMedicalDiagnosis)
        #expect(!LioV4OfflineEmergencyCatalog.recommendsMedication)
        #expect(!LioV4OfflineEmergencyCatalog.recommendsCommercialHospitals)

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
                #expect(!showCard.displaysChatHistory)
                #expect(!showCard.displaysFocusBar)
            }
        }

        // Verify explicit non-diagnosis / no-medication / no-commercial-hospital boundary text.
        let zhNotice = LioV4FocusCopy.emergencyMedicalBoundaryNotice(.chinese)
        #expect(zhNotice.contains("不提供疾病诊断"))
        #expect(zhNotice.contains("不推荐用药"))
        #expect(zhNotice.contains("不推荐商业医院"))
        let enNotice = LioV4FocusCopy.emergencyMedicalBoundaryNotice(.english)
        #expect(enNotice.contains("does not diagnose"))
        #expect(enNotice.contains("recommend medications"))
        #expect(enNotice.contains("commercial hospitals"))
    }

    // MARK: - 4. PR-A 120Hz Typing Isolation & PR-B Zero Offscreen FBO Source Guards

    @Test func prA120HzTypingNeverInvalidatesFocusControllerAndViewsKeepZeroOffscreenFBO() throws {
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

        // Source-level PR-A / PR-B / ShowCard / 4-Tab Offline Emergency guards.
        let home = try loadSource("LioHome.swift")
        let focusBar = try loadSource("FocusV4/LioV4FocusBarView.swift")
        let pureShowCard = try loadSource("FocusV4/LioV4PureShowCardView.swift")
        let emergencyCard = try loadSource("FocusV4/LioV4OfflineEmergencyCardView.swift")
        let tabContainer = try loadSource("LioTabContainer.swift")
        let toolsView = try loadSource("LioToolsView.swift")
        let mePages = try loadSource("LioMePages.swift")
        let meView = try loadSource("LioMeView.swift")

        // LioHome.body must NEVER observe focusController properties directly (only passes reference to Equatable subviews).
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

        // PR-B zero offscreen FBO shadows & single idle-timer owner across all new FocusV4 views.
        for fileText in [focusBar, pureShowCard, emergencyCard] {
            #expect(!fileText.contains(".compositingGroup()"))
            #expect(!fileText.contains("isIdleTimerDisabled"))
        }
        #expect(focusBar.contains("struct LioV4FocusBarView: View, Equatable"))

        // Offline static emergency card reachable across all 4 tabs (Trip, Toolkit, Me, Lio).
        #expect(tabContainer.contains("LioV4OfflineEmergencyCardView(language: language)"))
        #expect(tabContainer.contains(".lioOpenOfflineEmergencyCard"))
        #expect(toolsView.contains("lio.v4.tools.sos"))
        #expect(mePages.contains("lio.v4.me.sos"))
        #expect(meView.contains("lio.v4.me.sos"))
    }
}
