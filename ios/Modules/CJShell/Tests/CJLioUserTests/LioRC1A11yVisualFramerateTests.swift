import CJMessageHTTP
import Foundation
import SwiftUI
import Testing
@testable import CJLioUser

/// Wave U4 RC-1 Final Gate (Refs #3644):
/// Automated regression audit across:
/// 1. Light / Dark theme WCAG AA contrast (`>= 4.5:1`) & semantic token integrity across 4 tabs,
///    elevated glass cards, segmented controls, Live Journey Hero, Flighty Transit Bar, FocusV4 ShowCard,
///    and Lock Screen / Dynamic Island Live Activities.
/// 2. Reduce Motion & Reduce Transparency complete degradation across 5-state `LioMotionPortrait`,
///    single-layer root aurora, floating tab bar, glass surfaces, materials, and secondary sheets.
/// 3. AX5 Dynamic Type responsiveness & zero unscaled hardcoded `Text` fonts across runtime UI views,
///    plus PR #3698 R2 empty-capsule gate verification.
/// 4. VoiceOver 7-language accessibility labels, hints & `>= 44pt` hit targets across 4 tabs + FocusV4 + SOS + Live Activity.
/// 5. Framerate & main-thread health redlines (zero `.compositingGroup().shadow` offscreen FBOs,
///    zero main-thread sync disk I/O in tab/FocusV4/LiveActivity views, PR-A/B/C protection).
@Suite @MainActor
struct LioRC1A11yVisualFramerateTests {
    private static var iosRoot: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent() // CJLioUserTests
            .deletingLastPathComponent() // Tests
            .deletingLastPathComponent() // CJShell
            .deletingLastPathComponent() // Modules
            .deletingLastPathComponent() // ios
    }

    private static var cjLioUserRoot: URL {
        iosRoot.appendingPathComponent("Modules/CJShell/Sources/CJLioUser")
    }

    private static var widgetsRoot: URL {
        iosRoot.appendingPathComponent("Widgets")
    }

    private func loadCJLioUser(_ relativePath: String) throws -> String {
        try String(contentsOf: Self.cjLioUserRoot.appendingPathComponent(relativePath), encoding: .utf8)
    }

    private func allSwiftFiles(under root: URL) throws -> [URL] {
        guard FileManager.default.fileExists(atPath: root.path) else { return [] }
        let enumerator = try #require(
            FileManager.default.enumerator(at: root, includingPropertiesForKeys: nil)
        )
        return enumerator.compactMap { $0 as? URL }
            .filter { $0.pathExtension == "swift" }
            .sorted { $0.path < $1.path }
    }

    // MARK: - WCAG 2.1 Color Math Helpers

    private static func rgb(_ hex: UInt32) -> (Double, Double, Double) {
        (
            Double((hex >> 16) & 0xFF),
            Double((hex >> 8) & 0xFF),
            Double(hex & 0xFF)
        )
    }

    private static func blend(
        _ fg: (Double, Double, Double),
        alpha: Double,
        over bg: (Double, Double, Double)
    ) -> (Double, Double, Double) {
        (
            fg.0 * alpha + bg.0 * (1 - alpha),
            fg.1 * alpha + bg.1 * (1 - alpha),
            fg.2 * alpha + bg.2 * (1 - alpha)
        )
    }

    private static func contrast(
        _ first: (Double, Double, Double),
        _ second: (Double, Double, Double)
    ) -> Double {
        func luminance(_ c: (Double, Double, Double)) -> Double {
            func channel(_ v: Double) -> Double {
                let s = v / 255.0
                return s <= 0.04045 ? s / 12.92 : pow((s + 0.055) / 1.055, 2.4)
            }
            return 0.2126 * channel(c.0) + 0.7152 * channel(c.1) + 0.0722 * channel(c.2)
        }
        let (a, b) = (luminance(first), luminance(second))
        return (max(a, b) + 0.05) / (min(a, b) + 0.05)
    }

    private static func contrast(_ firstHex: UInt32, _ secondHex: UInt32) -> Double {
        contrast(rgb(firstHex), rgb(secondHex))
    }

    // MARK: - 1. Light / Dark Mode Contrast & Semantic Token Matrix

    @Test func lightAndDarkThemeTokensElevatedCardsGlassAndLiveActivityMeetWCAGAA() throws {
        let swatchMap = Dictionary(uniqueKeysWithValues: LioTheme.swatches.map { ($0.name, $0) })
        let ink = try #require(swatchMap["ink"])
        let inkSecondary = try #require(swatchMap["inkSecondary"])
        let paper = try #require(swatchMap["paper"])
        let surface = try #require(swatchMap["surface"])
        let surfaceSunken = try #require(swatchMap["surfaceSunken"])
        let vermilion = try #require(swatchMap["vermilion"])
        let onVermilion = try #require(swatchMap["onVermilion"])
        let jade = try #require(swatchMap["jade"])
        let gold = try #require(swatchMap["gold"])
        let porcelain = try #require(swatchMap["porcelain"])

        // 1A. Core LioTheme text swatches on paper / surface / surfaceSunken across Light & Dark.
        for fg in [ink, inkSecondary, vermilion, jade, gold, porcelain] {
            for bg in [paper, surface, surfaceSunken] {
                let lightRatio = Self.contrast(fg.light, bg.light)
                let darkRatio = Self.contrast(fg.dark, bg.dark)
                #expect(lightRatio >= 4.5, "\(fg.name) on \(bg.name) Light contrast \(lightRatio) < 4.5")
                #expect(darkRatio >= 4.5, "\(fg.name) on \(bg.name) Dark contrast \(darkRatio) < 4.5")
            }
        }
        #expect(Self.contrast(onVermilion.light, vermilion.light) >= 4.5)
        #expect(Self.contrast(onVermilion.dark, vermilion.dark) >= 4.5)

        // 1B. LioGlassPalette tokens on Reduce Transparency solid & translucent glass over aurora canvas.
        let glassLightSolid = Self.rgb(0xF3E8F2)
        let glassDarkSolid = Self.rgb(0x30263A)
        let canvasLightBase = Self.rgb(0xF7F2F1)
        let canvasDarkBase = Self.rgb(0x1A1420)
        let lightGlassOverCanvas = Self.blend(Self.rgb(0xF7EFF7), alpha: 0.52, over: canvasLightBase)
        let darkGlassOverCanvas = Self.blend(Self.rgb(0x352A3B), alpha: 0.52, over: canvasDarkBase)

        let glassPairs: [(String, UInt32, UInt32)] = [
            ("LioGlassPalette.ink", 0x544459, 0xEDE2F0),
            ("LioGlassPalette.muted", 0x5E4D60, 0xCDBDD2),
            ("LioGlassPalette.selected", 0x463549, 0xFFFFFF),
            ("LioGlassPalette.sos", 0xBF2C42, 0xFF7385),
        ]
        for (name, lightHex, darkHex) in glassPairs {
            #expect(Self.contrast(Self.rgb(lightHex), glassLightSolid) >= 4.5, "\(name) Light on solid")
            #expect(Self.contrast(Self.rgb(lightHex), lightGlassOverCanvas) >= 4.5, "\(name) Light on glass")
            #expect(Self.contrast(Self.rgb(darkHex), glassDarkSolid) >= 4.5, "\(name) Dark on solid")
            #expect(Self.contrast(Self.rgb(darkHex), darkGlassOverCanvas) >= 4.5, "\(name) Dark on glass")
        }

        // 1C. Elevated cards over base + peak red/violet aurora glows (Light & Dark, standard & Reduce Transparency).
        let lightRedPeak = Self.blend(Self.rgb(0xE0505E), alpha: 0.58, over: canvasLightBase)
        let lightVioletPeak = Self.blend(Self.rgb(0x9466D6), alpha: 0.56, over: canvasLightBase)
        let darkRedPeak = Self.blend(Self.rgb(0xE0505E), alpha: 0.38, over: canvasDarkBase)
        let darkVioletPeak = Self.blend(Self.rgb(0x9466D6), alpha: 0.44, over: canvasDarkBase)

        for reduceTransparency in [false, true] {
            let lightFill = LioElevatedCardPalette.resolvedFill(for: .light, reduceTransparency: reduceTransparency)
            let darkFill = LioElevatedCardPalette.resolvedFill(for: .dark, reduceTransparency: reduceTransparency)
            for bg in [canvasLightBase, lightRedPeak, lightVioletPeak] {
                let effectiveSurface = Self.blend(Self.rgb(lightFill.hex), alpha: lightFill.opacity, over: bg)
                #expect(Self.contrast(Self.rgb(ink.light), effectiveSurface) >= 4.5)
                #expect(Self.contrast(Self.rgb(inkSecondary.light), effectiveSurface) >= 4.5)
            }
            for bg in [canvasDarkBase, darkRedPeak, darkVioletPeak] {
                let effectiveSurface = Self.blend(Self.rgb(darkFill.hex), alpha: darkFill.opacity, over: bg)
                #expect(Self.contrast(Self.rgb(ink.dark), effectiveSurface) >= 4.5)
                #expect(Self.contrast(Self.rgb(inkSecondary.dark), effectiveSurface) >= 4.5)
            }
        }

        // 1D. Live Activity Lock Screen (Light/Dark) + Dynamic Island (Dark) palette contrast.
        for fg in [
            LioLiveActivityColorPalette.lightInk,
            LioLiveActivityColorPalette.lightInkSecondary,
            LioLiveActivityColorPalette.lightVermilion,
            LioLiveActivityColorPalette.lightPorcelain,
            LioLiveActivityColorPalette.lightJade,
            LioLiveActivityColorPalette.lightAmber,
        ] {
            #expect(Self.contrast(fg, LioLiveActivityColorPalette.lightCardSurface) >= 4.5)
        }
        for fg in [
            LioLiveActivityColorPalette.darkInk,
            LioLiveActivityColorPalette.darkInkSecondary,
            LioLiveActivityColorPalette.darkVermilion,
            LioLiveActivityColorPalette.darkPorcelain,
            LioLiveActivityColorPalette.darkJade,
            LioLiveActivityColorPalette.darkAmber,
        ] {
            #expect(Self.contrast(fg, LioLiveActivityColorPalette.darkCardSurface) >= 4.5)
            #expect(Self.contrast(fg, LioLiveActivityColorPalette.dynamicIslandBlack) >= 4.5)
        }

        // 1E. Pure ShowCard high-contrast mode must force light nav bar appearance so Dark Mode never draws white-on-white.
        let pureShowCard = try loadCJLioUser("FocusV4/LioV4PureShowCardView.swift")
        #expect(pureShowCard.contains(".toolbarColorScheme(highContrast ? .light : nil, for: .navigationBar)"))
        #expect(pureShowCard.contains(".toolbarBackground(highContrast ? Color.white : LioTheme.paper, for: .navigationBar)"))
        #expect(pureShowCard.contains(".foregroundStyle(highContrast ? Color.black : LioTheme.vermilion)"))
        // High-contrast privacy hint opacity 0.72 on white yields > 9.0:1 WCAG AAA contrast.
        let highContrastHint = Self.blend(Self.rgb(0x000000), alpha: 0.72, over: Self.rgb(0xFFFFFF))
        #expect(Self.contrast(highContrastHint, Self.rgb(0xFFFFFF)) >= 7.0)
        #expect(!pureShowCard.contains("Color.black.opacity(0.55)"))
    }

    // MARK: - 2. Reduce Motion & Reduce Transparency Complete Degradation

    @Test func reduceMotionAndReduceTransparencyDegradeRuntimeStatesAndEveryMaterialSurface() throws {
        // 2A. Runtime behavioral gates for Reduce Motion across Theme, Aurora, 5-State Motion Portrait, Tab Bar, Segments & Transit Bar.
        #expect(LioTheme.Motion.animation(LioTheme.Motion.appear, reduceMotion: true) == nil)
        #expect(LioTheme.Motion.animation(LioTheme.Motion.enter, reduceMotion: true) == nil)
        #expect(LioTheme.Motion.animation(LioTheme.Motion.emphasis, reduceMotion: true) == nil)

        #expect(LioBackgroundPlaybackController.shouldRestAtMidpoint(reduceMotion: true, scenePhase: .active))
        #expect(LioBackgroundPlaybackController.shouldPause(reduceMotion: true, scenePhase: .active, isTyping: false, isOccluded: false))

        for state in LioMotionPortraitState.allCases {
            #expect(!LioMotionPortraitState.shouldPlayVideo(
                state: state,
                enabled: true,
                reduceMotion: true,
                isSceneActive: true,
                settingsOpen: false,
                sessionSuspended: false,
                isChatTabVisible: true,
                isOnScreen: true,
                isTyping: false,
                isOccluded: false
            ), "5-state portrait must stop video under Reduce Motion for .\(state.rawValue)")
            #expect(!LioMotionPortraitMetrics.shouldAnimateBreathingRing(
                state: state,
                reduceMotion: true,
                isSceneActive: true,
                settingsOpen: false,
                sessionSuspended: false,
                isChatTabVisible: true,
                isOnScreen: true,
                isOccluded: false
            ), "5-state portrait breathing ring must stop under Reduce Motion for .\(state.rawValue)")
        }
        #expect(LioMotionPortraitMetrics.crossfadeAnimation(reduceMotion: true) == nil)

        // Verify `.listening` never instantiates AVPlayer even with Reduce Motion OFF (WS-5 P0),
        // and active video states (`.thinking`) release AVPlayer immediately when Reduce Motion flips ON.
        let portraitController = LioMotionPortraitController(
            resolveVideoURL: { state in URL(fileURLWithPath: "/tmp/lio-\(state.rawValue).mp4") }
        )
        portraitController.update(
            state: .listening,
            enabled: true,
            reduceMotion: false,
            isSceneActive: true,
            settingsOpen: false,
            sessionSuspended: false,
            isTyping: true
        )
        #expect(!portraitController.isUsingVideo)
        #expect(portraitController.player == nil)
        portraitController.update(
            state: .thinking,
            enabled: true,
            reduceMotion: false,
            isSceneActive: true,
            settingsOpen: false,
            sessionSuspended: false
        )
        #expect(portraitController.isUsingVideo)
        #expect(portraitController.player != nil)
        portraitController.update(
            state: .thinking,
            enabled: true,
            reduceMotion: true,
            isSceneActive: true,
            settingsOpen: false,
            sessionSuspended: false
        )
        #expect(!portraitController.isUsingVideo)
        #expect(portraitController.player == nil)
        #expect(portraitController.releasedPlayerCount == 1)

        #expect(!LioFloatingTabBarMotion.usesMatchedGeometry(reduceMotion: true))
        #expect(LioFloatingTabBarMotion.selectionAnimation(reduceMotion: true) == nil)
        #expect(!LioFloatingTabBarMotion.shouldBreatheHalo(selected: true, reduceMotion: true, isAppActive: true))

        #expect(!LioLiquidSegmentedMetrics.usesMatchedGeometry(reduceMotion: true))
        #expect(LioLiquidSegmentedMetrics.selectionAnimation(reduceMotion: true) == nil)

        for status in [
            LioFlightyTransitModel.Status.scheduled,
            .boarding,
            .inTransit,
            .delayed(minutes: 25),
            .crossDay(arrivalOffsetDays: 1),
            .arrived,
        ] {
            #expect(!LioFlightyTransitModel.shouldPulseIndicator(status: status, reduceMotion: true, isAppActive: true))
        }

        // 2B. Runtime Reduce Transparency opaque fallbacks for Layer-1 cards & segmented controls.
        for scheme in [ColorScheme.light, ColorScheme.dark] {
            let elevated = LioElevatedCardPalette.resolvedFill(for: scheme, reduceTransparency: true)
            #expect(elevated.isOpaqueFallback)
            #expect(elevated.opacity == 1.0)
            #expect(LioLiquidSegmentedPalette.trackFill(for: scheme, reduceTransparency: true).opacity == 1.0)
            #expect(LioLiquidSegmentedPalette.activePillFill(for: scheme, reduceTransparency: true).opacity == 1.0)
        }

        // 2C. Source-wide scan: EVERY file using Material or .glassEffect( MUST handle accessibilityReduceTransparency!
        let materialRegex = try NSRegularExpression(pattern: #"\.(ultraThin|thin|regular|thick)Material|\.glassEffect\("#)
        let sourceFiles = try allSwiftFiles(under: Self.cjLioUserRoot) + [
            Self.iosRoot.appendingPathComponent("App/DemoBetaApp.swift")
        ]
        var missingReduceTransparency: [String] = []
        for file in sourceFiles {
            let text = try String(contentsOf: file, encoding: .utf8)
            let range = NSRange(text.startIndex..., in: text)
            if materialRegex.firstMatch(in: text, range: range) != nil,
               !text.contains("accessibilityReduceTransparency") {
                missingReduceTransparency.append(file.lastPathComponent)
            }
        }
        #expect(
            missingReduceTransparency.isEmpty,
            "Files using Material/.glassEffect without accessibilityReduceTransparency: \(missingReduceTransparency)"
        )

        // 2D. Source-wide scan: EVERY file with .repeatForever or .symbolEffect( MUST honor Reduce Motion,
        //     and our audited views (EmergencySupport, ProfileSetup, SignInHandoff, PicksGlassSegment, TripHome) honor RM/RT.
        let repeatOrSymbolRegex = try NSRegularExpression(pattern: #"\.repeatForever|\.symbolEffect\("#)
        var missingReduceMotion: [String] = []
        for file in try allSwiftFiles(under: Self.cjLioUserRoot) {
            let text = try String(contentsOf: file, encoding: .utf8)
            let range = NSRange(text.startIndex..., in: text)
            if repeatOrSymbolRegex.firstMatch(in: text, range: range) != nil,
               !text.contains("accessibilityReduceMotion") && !text.contains("reduceMotion") {
                missingReduceMotion.append(file.lastPathComponent)
            }
        }
        #expect(missingReduceMotion.isEmpty, "Files with repeatForever/symbolEffect missing Reduce Motion: \(missingReduceMotion)")

        let emergencySupport = try loadCJLioUser("LioEmergencySupport.swift")
        #expect(emergencySupport.contains("accessibilityReduceMotion"))
        let profileSetup = try loadCJLioUser("LioProfileSetupView.swift")
        #expect(profileSetup.contains("accessibilityReduceMotion"))
        let signInHandoff = try loadCJLioUser("LioSignInHandoffViews.swift")
        #expect(signInHandoff.contains("struct LioSignInASpinner: View {\n    @Environment(\\.accessibilityReduceMotion)"))
        let picksGlass = try loadCJLioUser("Picks/LioPicksGlassSegment.swift")
        #expect(picksGlass.contains("if reduceMotion {"))
        #expect(picksGlass.contains("reduceTransparency ? .clear"))
        let tripHome = try loadCJLioUser("LioTripHomeView.swift")
        #expect(tripHome.contains("accessibilityReduceTransparency"))
    }

    // MARK: - 3. AX5 Dynamic Type, Zero Unscaled Text Fonts & PR #3698 R2 Empty Capsule Gate

    @Test func ax5DynamicTypeEmptyCapsuleGateAndZeroUnscaledTextFontsHold() throws {
        // 3A. PR #3698 R2 P2-1 empty capsule gate across all 7 languages.
        let controller = LioV4FocusController(deviceAlias: "ios", accountScope: "acct:u", initialMemoryEpoch: 1)
        let emptyCustomFrame = try controller.transitionFocus(
            episodeId: "ep_empty",
            mode: .preview,
            capsuleKind: .custom(label: "")
        )
        let whitespaceCustomFrame = try controller.transitionFocus(
            episodeId: "ep_ws",
            mode: .preview,
            capsuleKind: .custom(label: "   \n\t ")
        )
        let validPreviewFrame = try controller.focusPreviewCity(
            episodeId: "ep_bj",
            cityKey: "CN_110000",
            cityName: "Beijing"
        )
        for lang in LioLanguage.allCases {
            #expect(!LioV4FocusCopy.hasVisibleCapsuleTitle(for: emptyCustomFrame, language: lang))
            #expect(!LioV4FocusCopy.hasVisibleCapsuleTitle(for: whitespaceCustomFrame, language: lang))
            #expect(LioV4FocusCopy.hasVisibleCapsuleTitle(for: validPreviewFrame, language: lang))
        }

        // 3B. Segmented control stacks vertically at AX5.
        #expect(LioLiquidSegmentedMetrics.usesStackedLayout(isAccessibilitySize: true))
        #expect(!LioLiquidSegmentedMetrics.usesStackedLayout(isAccessibilitySize: false))

        // 3C. FocusV4 + 4 Main Tabs + Core Secondary Views AX5 layout & scaling checks.
        let focusBar = try loadCJLioUser("FocusV4/LioV4FocusBarView.swift")
        #expect(focusBar.contains("hasVisibleCapsuleTitle(for: active, language: language)"))
        #expect(focusBar.contains("@Environment(\\.dynamicTypeSize) private var typeSize"))
        #expect(focusBar.contains("if typeSize.isAccessibilitySize"))
        #expect(focusBar.contains("LioChipFlow(spacing: 6)"))
        #expect(focusBar.contains(".minimumScaleFactor("))

        let pureShowCard = try loadCJLioUser("FocusV4/LioV4PureShowCardView.swift")
        #expect(pureShowCard.contains("@ScaledMetric(relativeTo: .largeTitle) private var highContrastHeadlineSize"))
        #expect(pureShowCard.contains("@ScaledMetric(relativeTo: .title) private var standardHeadlineSize"))
        #expect(!pureShowCard.contains(".font(.system(size: highContrast ? 34 : 28"))

        let emergencyCard = try loadCJLioUser("FocusV4/LioV4OfflineEmergencyCardView.swift")
        #expect(emergencyCard.contains("@Environment(\\.dynamicTypeSize) private var typeSize"))
        #expect(emergencyCard.contains("typeSize.isAccessibilitySize\n            ? [GridItem(.flexible())]"))

        let heroCard = try loadCJLioUser("Trips/LioLiveJourneyHeroCard.swift")
        #expect(heroCard.contains("@ScaledMetric(relativeTo: .caption2) private var ringCaptionSize"))
        #expect(!heroCard.contains(".font(.system(size: 10, weight: .semibold))"))

        let picksGlass = try loadCJLioUser("Picks/LioPicksGlassSegment.swift")
        #expect(picksGlass.contains("let stacked = typeSize.isAccessibilitySize"))

        let toolsView = try loadCJLioUser("LioToolsView.swift")
        #expect(toolsView.contains("private var columnCount: Int { typeSize.isAccessibilitySize ? 1 : 2 }"))

        let tripHome = try loadCJLioUser("LioTripHomeView.swift")
        #expect(tripHome.contains(".lineLimit(typeSize.isAccessibilitySize ? nil : 1)"))

        // 3D. Scan core runtime UI views for unscaled numeric `.font(.system(size: <digits>` attached to `Text(`.
        //     Excludes fixed-pixel export renderers (LioMeInvitation/LioPostcard/LioPostcardStamp), decorative icons,
        //     and @ScaledMetric variables (which use identifier arguments rather than numeric literals).
        let unscaledTextFontTargets = [
            "FocusV4/LioV4FocusBarView.swift",
            "FocusV4/LioV4PureShowCardView.swift",
            "FocusV4/LioV4OfflineEmergencyCardView.swift",
            "Trips/LioLiveJourneyHeroCard.swift",
            "Trips/LioFlightyTransitBar.swift",
            "LioTabContainer.swift",
            "LioHome.swift",
            "LioTripHomeView.swift",
            "LioTripsView.swift",
            "LioToolsView.swift",
            "LioMeView.swift",
            "LioMePages.swift",
            "LioEmergencySupport.swift",
            "LioLiquidSegmentedControl.swift",
            "Picks/LioPicksGlassSegment.swift",
            "Compliance/LioAIContentReportSheet.swift",
            "Commerce/LioVisaStayCountdown.swift",
            "Commerce/LioESIMStoreView.swift",
            "Commerce/LioPaymentReadinessView.swift",
            "Commerce/LioAntiScamGuideView.swift",
            "Commerce/LioTaxRefundCalculator.swift",
            "Commerce/LioTravelWalletView.swift",
        ]
        let numericSystemFontRegex = try NSRegularExpression(pattern: #"\.font\(\.system\(size:\s*[0-9]"#)
        var unscaledTextHits: [String] = []
        for rel in unscaledTextFontTargets {
            let text = try loadCJLioUser(rel)
            let lines = text.components(separatedBy: .newlines)
            for (idx, line) in lines.enumerated() {
                let nsRange = NSRange(line.startIndex..., in: line)
                guard numericSystemFontRegex.firstMatch(in: line, range: nsRange) != nil else { continue }
                let window = lines[max(0, idx - 3)...idx].joined(separator: " ")
                // Decorative SF Symbols (`Image(systemName:)`) intentionally keep fixed glyph bounds inside 44pt wells.
                if !window.contains("Image(systemName:") {
                    unscaledTextHits.append("\(rel):\(idx + 1): \(line.trimmingCharacters(in: .whitespaces))")
                }
            }
        }
        #expect(
            unscaledTextHits.isEmpty,
            "Found unscaled hardcoded numeric font size on Text in runtime UI:\n\(unscaledTextHits.joined(separator: "\n"))"
        )
    }

    // MARK: - 4. VoiceOver 7-Language Accessibility Labels, Hints & >= 44pt Hit Targets

    @Test func voiceOverSevenLanguageLabelsHintsAnd44ptHitTargetsCoverFocusV4SOSTabsAndLiveActivity() throws {
        // 4A. Exhaustive 7-language verification of every new & existing VoiceOver label/hint in LioV4FocusCopy.
        #expect(LioLanguage.allCases.count == 7)
        #expect(LioV4FocusCopy.emergencyHelpAccessibilityLabel(.english) == "Emergency help")
        #expect(LioV4FocusCopy.emergencyHelpAccessibilityLabel(.chinese) == "紧急求助")

        for lang in LioLanguage.allCases {
            let labelsAndHints = [
                LioV4FocusCopy.emergencyHelpAccessibilityLabel(lang),
                LioV4FocusCopy.emergencyHelpAccessibilityHint(lang),
                LioV4FocusCopy.basisButtonTitle(lang),
                LioV4FocusCopy.basisAccessibilityValue(true, language: lang),
                LioV4FocusCopy.basisAccessibilityValue(false, language: lang),
                LioV4FocusCopy.basisAccessibilityHint(true, language: lang),
                LioV4FocusCopy.basisAccessibilityHint(false, language: lang),
                LioV4FocusCopy.detachAccessibilityLabel(lang),
                LioV4FocusCopy.detachAccessibilityHint(lang),
                LioV4FocusCopy.archivedCapsuleAccessibilityHint(lang),
                LioV4FocusCopy.showCardContrastAccessibilityHint(true, language: lang),
                LioV4FocusCopy.showCardContrastAccessibilityHint(false, language: lang),
                LioV4FocusCopy.showCardCloseAccessibilityHint(lang),
                LioV4FocusCopy.emergencyHotlineAccessibilityHint("120", language: lang),
                LioV4FocusCopy.emergencyPhraseAccessibilityHint(lang),
                LioV4FocusCopy.closeTitle(lang),
            ]
            for value in labelsAndHints {
                #expect(!value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, "Empty a11y copy for \(lang)")
                #expect(!value.contains("TODO") && !value.contains("{{"), "Placeholder in a11y copy for \(lang): \(value)")
            }
            if lang != .english {
                #expect(LioV4FocusCopy.emergencyHelpAccessibilityLabel(lang) != "Emergency help")
                #expect(LioV4FocusCopy.emergencyHelpAccessibilityHint(lang) != LioV4FocusCopy.emergencyHelpAccessibilityHint(.english))
                #expect(LioV4FocusCopy.detachAccessibilityHint(lang) != LioV4FocusCopy.detachAccessibilityHint(.english))
                #expect(LioV4FocusCopy.showCardCloseAccessibilityHint(lang) != LioV4FocusCopy.showCardCloseAccessibilityHint(.english))
            }
        }

        // 4B. Structural wiring of labels, hints, and >= 44pt targets across FocusV4, 4-tab SOS, ShowCard & Live Activity.
        let focusBar = try loadCJLioUser("FocusV4/LioV4FocusBarView.swift")
        #expect(focusBar.contains(".frame(width: 44, height: 44)"))
        #expect(focusBar.contains(".frame(minWidth: 44, minHeight: 44)"))
        #expect(focusBar.contains("LioV4FocusCopy.basisAccessibilityValue("))
        #expect(focusBar.contains("LioV4FocusCopy.basisAccessibilityHint("))
        #expect(focusBar.contains("LioV4FocusCopy.detachAccessibilityLabel("))
        #expect(focusBar.contains("LioV4FocusCopy.detachAccessibilityHint("))
        #expect(focusBar.contains("LioV4FocusCopy.archivedCapsuleAccessibilityHint("))

        let pureShowCard = try loadCJLioUser("FocusV4/LioV4PureShowCardView.swift")
        #expect(pureShowCard.contains(".frame(minWidth: 44, minHeight: 44)"))
        #expect(pureShowCard.contains("LioV4FocusCopy.showCardContrastAccessibilityHint("))
        #expect(pureShowCard.contains("LioV4FocusCopy.showCardCloseAccessibilityHint("))

        let emergencyCard = try loadCJLioUser("FocusV4/LioV4OfflineEmergencyCardView.swift")
        #expect(emergencyCard.contains(".frame(minWidth: 44, minHeight: 44)"))
        #expect(emergencyCard.contains("LioV4FocusCopy.emergencyHotlineAccessibilityHint("))
        #expect(emergencyCard.contains("LioV4FocusCopy.emergencyPhraseAccessibilityHint("))

        let emergencySupport = try loadCJLioUser("LioEmergencySupport.swift")
        #expect(emergencySupport.contains("LioV4FocusCopy.emergencyHelpAccessibilityLabel(language)"))
        #expect(emergencySupport.contains("LioV4FocusCopy.emergencyHelpAccessibilityHint(language)"))
        #expect(emergencySupport.contains("LioV4FocusCopy.closeTitle(language)"))

        for tabFile in ["LioTripsView.swift", "LioToolsView.swift", "LioMeView.swift", "LioMePages.swift"] {
            let text = try loadCJLioUser(tabFile)
            #expect(text.contains("LioV4FocusCopy.emergencyHelpAccessibilityHint(language)"), "\(tabFile) SOS missing 7-lang hint")
            #expect(text.contains(".frame(width: 44, height: 44)"), "\(tabFile) SOS missing 44x44 hit target")
        }

        let liveActivityViews = try loadCJLioUser("LiveActivity/LioJourneyLiveActivityViews.swift")
        #expect(liveActivityViews.contains("LioLiveActivityCopy.accessibilitySummary(for: state)"))
        #expect(liveActivityViews.contains("LioLiveActivityCopy.minimalAccessibilityLabel(for: state)"))
        #expect(liveActivityViews.contains(".accessibilityHint("))
    }

    // MARK: - 5. Framerate & Main-Thread Health Redline Audit (PR-A / PR-B / PR-C / Build 109)

    @Test func framerateRedlinesEnsureZeroOffscreenFBOShadowsAndZeroMainThreadSyncDiskIO() throws {
        // 5A. ZERO `.compositingGroup()` paired with `.shadow(` anywhere in CJLioUser or Widgets,
        //     and ZERO `.compositingGroup()` in any 4-tab/FocusV4/Trips/Picks/Commerce/LiveActivity/Surface view.
        let allFiles = try allSwiftFiles(under: Self.cjLioUserRoot) + (try allSwiftFiles(under: Self.widgetsRoot))
        var forbiddenCompositingFiles: [String] = []
        for file in allFiles {
            let text = try String(contentsOf: file, encoding: .utf8)
            guard text.contains(".compositingGroup()") else { continue }
            // Only the one-shot sign-in circular hole mask uses .compositingGroup() (without any .shadow on that mask).
            if file.lastPathComponent != "LioSignInHandoffViews.swift" {
                forbiddenCompositingFiles.append(file.lastPathComponent)
            } else {
                let holeStart = try #require(text.range(of: "private struct LioHandoffHole:"))
                let holeEnd = try #require(text.range(of: "extension View {\n    /// Cuts the hand-off's circle"))
                let holeSlice = String(text[holeStart.lowerBound..<holeEnd.lowerBound])
                #expect(!holeSlice.contains(".shadow("), "LioHandoffHole must never combine .compositingGroup() with .shadow(")
            }
        }
        #expect(
            forbiddenCompositingFiles.isEmpty,
            "Unexpected .compositingGroup() offscreen FBO found in: \(forbiddenCompositingFiles)"
        )

        // 5B. ZERO synchronous `Data(contentsOf:)` or `FileManager.default.` calls inside core tab roots,
        //     FocusV4, LiveActivity, Glass Chrome, Elevated Card, or 5-state Motion Portrait.
        let zeroSyncIOViews = [
            "FocusV4/LioV4FocusBarView.swift",
            "FocusV4/LioV4PureShowCardView.swift",
            "FocusV4/LioV4OfflineEmergencyCardView.swift",
            "LiveActivity/LioJourneyLiveActivityViews.swift",
            "LiveActivity/LioJourneyLiveActivityModel.swift",
            "LioTabContainer.swift",
            "LioFloatingSurface.swift",
            "LioElevatedCard.swift",
            "LioGlassChrome.swift",
            "LioTripHomeView.swift",
            "LioTripsView.swift",
            "LioToolsView.swift",
            "LioMeView.swift",
            "LioMePages.swift",
            "LioEmergencySupport.swift",
            "Redesign/LioMotionPortrait.swift",
            "Trips/LioLiveJourneyHeroCard.swift",
            "Trips/LioFlightyTransitBar.swift",
            "Picks/LioPicksGlassSegment.swift",
        ]
        var syncIOViolations: [String] = []
        for rel in zeroSyncIOViews {
            let text = try loadCJLioUser(rel)
            if text.contains("Data(contentsOf:") || text.contains("FileManager.default") {
                syncIOViolations.append(rel)
            }
        }
        #expect(
            syncIOViolations.isEmpty,
            "Main-thread sync disk I/O detected in core UI views: \(syncIOViolations)"
        )

        // 5C. Verify PR-A (120Hz typing isolation), PR-B (single root CALayer aurora), and PR-C (cached travel profile) stay intact.
        let home = try loadCJLioUser("LioHome.swift")
        #expect(!home.contains("composerState.isComposerFocused"))
        #expect(home.contains("LioV4FocusBarView(controller: focusController, language: language).equatable()"))

        let tools = try loadCJLioUser("LioToolsView.swift")
        #expect(tools.contains("context.cachedTravelProfile("))
        #expect(tools.contains("await context.warmTravelProfile()"))

        let tabContainer = try loadCJLioUser("LioTabContainer.swift")
        #expect(tabContainer.contains("LioAskLioBackground()"))
        #expect(tabContainer.contains("LioFloatingTabBarMotion.instantTabTransaction()"))
    }
}
