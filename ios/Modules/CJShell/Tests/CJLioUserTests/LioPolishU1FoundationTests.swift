import Foundation
import SwiftUI
import Testing
@testable import CJLioUser

/// Wave U1 foundation tests (Refs #3641):
/// - `lioElevatedCard` Light/Dark WCAG AA contrast (>= 4.5:1) over base & peak aurora glows + Reduce Transparency fallback
/// - `LioPressableCardStyle` physical press parameters & Reduce Motion safe degradation
/// - `LioFloatingTabBar` liquid sliding capsule, symbol bounce, selection haptics, halo pause & identifier invariants
/// - `LioLiquidSegmentedControl`, `LioMonospacedNumericText`, `LioHaptics` semantic roles & `LioToolsView` adoption
struct LioPolishU1FoundationTests {
    private static var sourcesURL: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent() // CJLioUserTests
            .deletingLastPathComponent() // Tests
            .deletingLastPathComponent() // CJShell
            .appendingPathComponent("Sources/CJLioUser")
    }

    private func loadSource(_ relativePath: String) throws -> String {
        try String(contentsOf: Self.sourcesURL.appendingPathComponent(relativePath), encoding: .utf8)
    }

    private func slice(_ source: String, from marker: String, until endMarker: String) throws -> String {
        let start = try #require(source.range(of: marker), "Missing start marker: \(marker)")
        let rest = source[start.lowerBound...]
        let end = try #require(rest.range(of: endMarker), "Missing end marker: \(endMarker)")
        return String(rest[..<end.lowerBound])
    }

    // MARK: - sRGB alpha compositing & WCAG 2.x contrast helpers

    private static func blend(_ foreground: UInt32, alpha: Double, over background: UInt32) -> UInt32 {
        func channel(_ color: UInt32, shift: UInt32) -> Double {
            Double((color >> shift) & 0xFF)
        }
        let r = UInt32((channel(foreground, shift: 16) * alpha + channel(background, shift: 16) * (1 - alpha)).rounded())
        let g = UInt32((channel(foreground, shift: 8) * alpha + channel(background, shift: 8) * (1 - alpha)).rounded())
        let b = UInt32((channel(foreground, shift: 0) * alpha + channel(background, shift: 0) * (1 - alpha)).rounded())
        return (min(r, 255) << 16) | (min(g, 255) << 8) | min(b, 255)
    }

    private static func contrast(_ first: UInt32, _ second: UInt32) -> Double {
        func luminance(_ color: UInt32) -> Double {
            let channels = [(color >> 16) & 0xFF, (color >> 8) & 0xFF, color & 0xFF].map { raw -> Double in
                let value = Double(raw) / 255
                return value <= 0.04045 ? value / 12.92 : pow((value + 0.055) / 1.055, 2.4)
            }
            return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]
        }
        let (a, b) = (luminance(first), luminance(second))
        return (max(a, b) + 0.05) / (min(a, b) + 0.05)
    }

    private static func swatch(_ name: String) throws -> LioTheme.Swatch {
        try #require(LioTheme.swatches.first { $0.name == name }, "Missing swatch \(name)")
    }

    // MARK: - 1. Elevated Card Material & WCAG AA Contrast

    @Test func elevatedCardMeetsWCAGAAAcrossBaseAndPeakAuroraGlows() throws {
        let lightFill = LioElevatedCardPalette.resolvedFill(for: .light, reduceTransparency: false)
        let darkFill = LioElevatedCardPalette.resolvedFill(for: .dark, reduceTransparency: false)
        #expect(lightFill.hex == LioElevatedCardPalette.lightFillHex)
        #expect(lightFill.opacity == 0.88 && !lightFill.isOpaqueFallback)
        #expect(darkFill.hex == LioElevatedCardPalette.darkFillHex)
        #expect(darkFill.opacity == 0.88 && !darkFill.isOpaqueFallback)
        #expect(LioElevatedCardPalette.rimWidth == 0.5)

        // Exact canvas & aurora colors from `LioGlassPalette` (light warm off-white, dark deep violet night).
        let lightBase: UInt32 = 0xF7F2F1
        let lightRedPeak = Self.blend(0xE0505E, alpha: 0.58, over: lightBase)
        let lightVioletPeak = Self.blend(0x9466D6, alpha: 0.56, over: lightBase)
        let lightTopVeil = Self.blend(0xFCF7FB, alpha: 0.22, over: lightRedPeak)
        let lightBottomVeil = Self.blend(0xF2E9F3, alpha: 0.14, over: lightVioletPeak)

        let darkBase: UInt32 = 0x1A1420
        let darkRedPeak = Self.blend(0xE0505E, alpha: 0.38, over: darkBase)
        let darkVioletPeak = Self.blend(0x9466D6, alpha: 0.44, over: darkBase)
        let darkTopVeil = Self.blend(0x261B36, alpha: 0.20, over: darkVioletPeak)
        let darkBottomVeil = Self.blend(0x130E1A, alpha: 0.24, over: darkRedPeak)

        let themeTextNames = ["ink", "inkSecondary", "vermilion", "jade", "gold", "porcelain"]
        let themeTexts = try themeTextNames.map(Self.swatch)
        let glassLightTexts: [(String, UInt32)] = [
            ("glassInk", 0x544459), ("glassSelected", 0x463549), ("glassMuted", 0x5E4D60)
        ]
        let glassDarkTexts: [(String, UInt32)] = [
            ("glassInk", 0xEDE2F0), ("glassSelected", 0xFFFFFF), ("glassMuted", 0xCDBDD2)
        ]

        let lightBackdrops = [
            ("base", lightBase), ("redPeak", lightRedPeak), ("violetPeak", lightVioletPeak),
            ("topVeil", lightTopVeil), ("bottomVeil", lightBottomVeil)
        ]
        for (name, backdrop) in lightBackdrops {
            let surface = Self.blend(lightFill.hex, alpha: lightFill.opacity, over: backdrop)
            for swatch in themeTexts {
                let ratio = Self.contrast(swatch.light, surface)
                #expect(ratio >= 4.5, "Light \(swatch.name) on \(name) elevated card was \(ratio)")
            }
            for (label, color) in glassLightTexts {
                let ratio = Self.contrast(color, surface)
                #expect(ratio >= 4.5, "Light \(label) on \(name) elevated card was \(ratio)")
            }
        }

        let darkBackdrops = [
            ("base", darkBase), ("redPeak", darkRedPeak), ("violetPeak", darkVioletPeak),
            ("topVeil", darkTopVeil), ("bottomVeil", darkBottomVeil)
        ]
        for (name, backdrop) in darkBackdrops {
            let surface = Self.blend(darkFill.hex, alpha: darkFill.opacity, over: backdrop)
            for swatch in themeTexts {
                let ratio = Self.contrast(swatch.dark, surface)
                #expect(ratio >= 4.5, "Dark \(swatch.name) on \(name) elevated card was \(ratio)")
            }
            for (label, color) in glassDarkTexts {
                let ratio = Self.contrast(color, surface)
                #expect(ratio >= 4.5, "Dark \(label) on \(name) elevated card was \(ratio)")
            }
        }
    }

    @Test func elevatedCardReduceTransparencyFallsBackToOpaqueSafeSolid() throws {
        let lightSolid = LioElevatedCardPalette.resolvedFill(for: .light, reduceTransparency: true)
        let darkSolid = LioElevatedCardPalette.resolvedFill(for: .dark, reduceTransparency: true)
        #expect(lightSolid.isOpaqueFallback && lightSolid.opacity == 1)
        #expect(darkSolid.isOpaqueFallback && darkSolid.opacity == 1)

        for name in ["ink", "inkSecondary", "vermilion", "jade", "gold", "porcelain"] {
            let swatch = try Self.swatch(name)
            #expect(Self.contrast(swatch.light, lightSolid.hex) >= 4.5, "Light solid \(name)")
            #expect(Self.contrast(swatch.dark, darkSolid.hex) >= 4.5, "Dark solid \(name)")
        }

        let source = try loadSource("LioElevatedCard.swift")
        #expect(source.contains("@Environment(\\.accessibilityReduceTransparency)"))
        #expect(source.contains("LioTheme.surface.opacity(resolved.opacity)"))
        #expect(!source.contains("import UIKit"))
        #expect(!source.contains("import AppKit"))
        #expect(!source.contains(".padding(0)"))
        // Shadow lives on the background shape layer to avoid text bleed-through and offscreen rasterization.
        let nonRT = try slice(source, from: "} else {\n            base\n                .background {", until: ".overlay {")
        #expect(nonRT.contains(".shadow("))
    }

    // MARK: - 2. Pressable Card Style

    @Test func pressableCardStyleUsesSpringScaleAndDegradesUnderReduceMotion() {
        #expect(LioPressableCardMetrics.pressedScale == 0.975)
        #expect(LioPressableCardMetrics.springResponse == 0.24)
        #expect(LioPressableCardMetrics.springDamping == 0.72)

        #expect(LioPressableCardMetrics.scale(isPressed: false, reduceMotion: false) == 1)
        #expect(LioPressableCardMetrics.scale(isPressed: true, reduceMotion: false) == 0.975)
        #expect(LioPressableCardMetrics.scale(isPressed: true, reduceMotion: true) == 1)

        #expect(LioPressableCardMetrics.opacity(isPressed: false, reduceMotion: false) == 1)
        #expect(LioPressableCardMetrics.opacity(isPressed: false, reduceMotion: true) == 1)
        #expect(LioPressableCardMetrics.opacity(isPressed: true, reduceMotion: false) < 1)
        #expect(LioPressableCardMetrics.opacity(isPressed: true, reduceMotion: true) < 1)

        #expect(LioPressableCardMetrics.animation(reduceMotion: false) != nil)
        #expect(LioPressableCardMetrics.animation(reduceMotion: true) == nil)

        #expect(LioPressableCardStyle.card.haptic == nil)
        #expect(LioPressableCardStyle.hapticCard.haptic == .lightTap)
    }

    // MARK: - 3. Floating Tab Bar Liquid Capsule & Motion

    @Test func floatingTabBarMotionConstantsAndGuards() {
        #expect(LioFloatingTabBarMotion.activePillID == "lio.tab.active")
        #expect(LioFloatingTabBarMotion.springResponse == 0.22)
        #expect(LioFloatingTabBarMotion.springDamping == 0.78)
        #expect(LioFloatingTabBarMotion.instantTabTransaction().disablesAnimations)
        #expect(LioFloatingTabBarMotion.usesMatchedGeometry(reduceMotion: false))
        #expect(!LioFloatingTabBarMotion.usesMatchedGeometry(reduceMotion: true))
        #expect(LioFloatingTabBarMotion.selectionAnimation(reduceMotion: false) != nil)
        #expect(LioFloatingTabBarMotion.selectionAnimation(reduceMotion: true) == nil)
        #expect(LioFloatingTabBarMotion.haloPeakScale > LioFloatingTabBarMotion.haloRestingScale)
        #expect(LioFloatingTabBarMotion.haloPeakScale <= 1.08)

        #expect(LioFloatingTabBarMotion.shouldBreatheHalo(selected: true, reduceMotion: false, isAppActive: true))
        #expect(!LioFloatingTabBarMotion.shouldBreatheHalo(selected: false, reduceMotion: false, isAppActive: true))
        #expect(!LioFloatingTabBarMotion.shouldBreatheHalo(selected: true, reduceMotion: true, isAppActive: true))
        #expect(!LioFloatingTabBarMotion.shouldBreatheHalo(selected: true, reduceMotion: false, isAppActive: false))
    }

    @Test func floatingTabBarStructurePreservesIdentifiersAndMotionGuards() throws {
        let chrome = try loadSource("LioGlassChrome.swift")

        // Aurora background refinements and background auto-pause (PR-B: 15 fps CALayer, zero TimelineView/GeometryReader).
        let bg = try slice(chrome, from: "struct LioAskLioBackground: View {", until: "// MARK: - Page canvas")
        #expect(bg.contains("reduceMotion || scenePhase == .background"))
        #expect(bg.contains("canvasAmbientTop"))
        #expect(bg.contains("canvasAmbientBottom"))
        #expect(bg.contains("location: 0.36"))
        #expect(bg.contains("location: 0.68"))
        #expect(bg.contains("frameInterval: TimeInterval = 1.0 / 15.0"))

        // Floating tab bar liquid capsule, symbol bounce, selection haptics, halo & transparency fallback.
        let bar = try slice(chrome, from: "struct LioFloatingTabBar: View {", until: "#endif")
        #expect(bar.contains("@Namespace private var tabNamespace"))
        #expect(bar.contains(".matchedGeometryEffect(id: LioFloatingTabBarMotion.activePillID, in: tabNamespace)"))
        #expect(bar.contains("LioFloatingTabBarMotion.usesMatchedGeometry(reduceMotion: reduceMotion)"))
        #expect(bar.contains("LioFloatingTabBarMotion.selectionAnimation(reduceMotion: reduceMotion)"))
        #expect(bar.contains(".symbolEffect(.bounce.byLayer, value: iconBounceCounts[tab, default: 0])"))
        #expect(bar.contains("haptics.play(.selection)"))
        #expect(bar.contains("haptics.prepare(.selection)"))
        #expect(bar.contains("disablesAnimations = true"))
        #expect(bar.contains("selectedPillSurface(horizontalInset: 4)"))
        #expect(bar.contains("LioFloatingTabBarMotion.shouldBreatheHalo("))
        #expect(bar.contains("@Environment(\\.accessibilityReduceTransparency)"))
        #expect(bar.contains("@Environment(\\.accessibilityReduceMotion)"))
        #expect(bar.contains(".accessibilityIdentifier(LioTabCopy.identifier(tab))"))
        #expect(bar.contains(".accessibilityIdentifier(LioTabCopy.identifier(.chat))"))

        // Existing tab identifiers invariant.
        #expect(chrome.contains(#"accessibilityIdentifier = "lio.tabBar""#))
        #expect(LioTabCopy.displayOrder.map(LioTabCopy.identifier) == [
            "lio.tab.trips", "lio.tab.tools", "lio.tab.me", "lio.tab.chat"
        ])
    }

    // MARK: - 4. Liquid Segmented Control & Monospaced Numeric Typography

    @Test func liquidSegmentedControlMetricsAndAccessibilityGates() throws {
        #expect(LioLiquidSegmentedMetrics.activePillID == "lio.segment.active")
        #expect(LioLiquidSegmentedMetrics.springResponse == 0.32)
        #expect(LioLiquidSegmentedMetrics.springDamping == 0.78)
        #expect(LioLiquidSegmentedMetrics.minTouchHeight >= 44)
        #expect(LioLiquidSegmentedMetrics.usesMatchedGeometry(reduceMotion: false))
        #expect(!LioLiquidSegmentedMetrics.usesMatchedGeometry(reduceMotion: true))
        #expect(LioLiquidSegmentedMetrics.selectionAnimation(reduceMotion: false) != nil)
        #expect(LioLiquidSegmentedMetrics.selectionAnimation(reduceMotion: true) == nil)
        #expect(!LioLiquidSegmentedMetrics.usesStackedLayout(isAccessibilitySize: false))
        #expect(LioLiquidSegmentedMetrics.usesStackedLayout(isAccessibilitySize: true))

        let source = try loadSource("LioLiquidSegmentedControl.swift")
        #expect(source.contains("@Namespace private var namespace"))
        #expect(source.contains(".matchedGeometryEffect(id: namespaceID, in: namespace)"))
        #expect(source.contains("haptics.play(.selection)"))
        #expect(source.contains("haptics.prepare(.selection)"))
        #expect(source.contains("VStackLayout("))
        #expect(source.contains("@Environment(\\.accessibilityReduceMotion)"))
        #expect(source.contains("@Environment(\\.accessibilityReduceTransparency)"))
    }

    @Test func liquidSegmentedControlMeetsWCAGAAAcrossSingleDualOverlapAndSolidFallbacks() {
        let lightBase: UInt32 = 0xF7F2F1
        let lightRedPeak = Self.blend(0xE0505E, alpha: 0.58, over: lightBase)
        let lightVioletPeak = Self.blend(0x9466D6, alpha: 0.56, over: lightBase)
        let lightBothRV = Self.blend(0x9466D6, alpha: 0.56, over: lightRedPeak)
        let lightBothVR = Self.blend(0xE0505E, alpha: 0.58, over: lightVioletPeak)
        let lightBackdrops: [(String, UInt32)] = [
            ("base", lightBase),
            ("redPeak", lightRedPeak),
            ("violetPeak", lightVioletPeak),
            ("bothRV", lightBothRV),
            ("bothVR", lightBothVR),
            ("redTopVeil", Self.blend(0xFCF7FB, alpha: 0.22, over: lightRedPeak)),
            ("violetTopVeil", Self.blend(0xFCF7FB, alpha: 0.22, over: lightVioletPeak)),
            ("bothRVTopVeil", Self.blend(0xFCF7FB, alpha: 0.22, over: lightBothRV)),
            ("bothVRTopVeil", Self.blend(0xFCF7FB, alpha: 0.22, over: lightBothVR)),
            ("bothRVBottomVeil", Self.blend(0xF2E9F3, alpha: 0.14, over: lightBothRV)),
            ("bothVRBottomVeil", Self.blend(0xF2E9F3, alpha: 0.14, over: lightBothVR)),
        ]

        let darkBase: UInt32 = 0x1A1420
        let darkRedPeak = Self.blend(0xE0505E, alpha: 0.38, over: darkBase)
        let darkVioletPeak = Self.blend(0x9466D6, alpha: 0.44, over: darkBase)
        let darkBothRV = Self.blend(0x9466D6, alpha: 0.44, over: darkRedPeak)
        let darkBothVR = Self.blend(0xE0505E, alpha: 0.38, over: darkVioletPeak)
        let darkBackdrops: [(String, UInt32)] = [
            ("base", darkBase),
            ("redPeak", darkRedPeak),
            ("violetPeak", darkVioletPeak),
            ("bothRV", darkBothRV),
            ("bothVR", darkBothVR),
            ("redTopVeil", Self.blend(0x261B36, alpha: 0.20, over: darkRedPeak)),
            ("violetTopVeil", Self.blend(0x261B36, alpha: 0.20, over: darkVioletPeak)),
            ("bothRVTopVeil", Self.blend(0x261B36, alpha: 0.20, over: darkBothRV)),
            ("bothVRTopVeil", Self.blend(0x261B36, alpha: 0.20, over: darkBothVR)),
            ("bothRVBottomVeil", Self.blend(0x130E1A, alpha: 0.24, over: darkBothRV)),
            ("bothVRBottomVeil", Self.blend(0x130E1A, alpha: 0.24, over: darkBothVR)),
        ]

        for (scheme, backdrops) in [(ColorScheme.light, lightBackdrops), (ColorScheme.dark, darkBackdrops)] {
            let trackSpec = LioLiquidSegmentedPalette.trackFill(for: scheme, reduceTransparency: false)
            let pillSpec = LioLiquidSegmentedPalette.activePillFill(for: scheme, reduceTransparency: false)
            let muted = LioLiquidSegmentedPalette.mutedInkHex(for: scheme)
            let selected = LioLiquidSegmentedPalette.selectedInkHex(for: scheme)

            for (name, backdrop) in backdrops {
                let trackSurface = Self.blend(trackSpec.hex, alpha: trackSpec.opacity, over: backdrop)
                let nestedPillSurface = Self.blend(pillSpec.hex, alpha: pillSpec.opacity, over: trackSurface)
                let directPillSurface = Self.blend(pillSpec.hex, alpha: pillSpec.opacity, over: backdrop)

                let unselectedRatio = Self.contrast(muted, trackSurface)
                let selectedNestedRatio = Self.contrast(selected, nestedPillSurface)
                let selectedDirectRatio = Self.contrast(selected, directPillSurface)
                #expect(unselectedRatio >= 4.5, "\(scheme) unselected on \(name) was \(unselectedRatio)")
                #expect(selectedNestedRatio >= 4.5, "\(scheme) selected (nested) on \(name) was \(selectedNestedRatio)")
                #expect(selectedDirectRatio >= 4.5, "\(scheme) selected (direct) on \(name) was \(selectedDirectRatio)")
            }

            let solidTrack = LioLiquidSegmentedPalette.trackFill(for: scheme, reduceTransparency: true)
            let solidPill = LioLiquidSegmentedPalette.activePillFill(for: scheme, reduceTransparency: true)
            #expect(solidTrack.opacity == 1 && solidPill.opacity == 1)
            #expect(Self.contrast(muted, solidTrack.hex) >= 4.5, "\(scheme) solid unselected")
            #expect(Self.contrast(selected, solidPill.hex) >= 4.5, "\(scheme) solid selected")
        }
    }

    @Test func numericTypographyGatesTransitionsOnReduceMotion() throws {
        #expect(LioNumericTypography.usesNumericTransition(reduceMotion: false))
        #expect(!LioNumericTypography.usesNumericTransition(reduceMotion: true))
        #expect(LioNumericTypography.transitionAnimation(reduceMotion: false) != nil)
        #expect(LioNumericTypography.transitionAnimation(reduceMotion: true) == nil)

        let source = try loadSource("LioNumericTypography.swift")
        #expect(source.contains(".monospacedDigit()"))
        #expect(source.contains(".contentTransition(.numericText(countsDown: countsDown))"))
        #expect(source.contains(".contentTransition(.identity)"))
        let structSlice = try slice(source, from: "public struct LioMonospacedNumericText:", until: "private struct LioNumericStyleModifier:")
        #expect(!structSlice.contains("reduceMotion"))
    }

    // MARK: - 5. Haptics Semantic Tiers

    @MainActor @Test func hapticsCoversAllSemanticRolesWithoutBlocking() {
        var played: [LioHaptics.Event] = []
        var prepared: [LioHaptics.Event] = []
        let recorder = LioHaptics(
            emit: { played.append($0) },
            prepare: { prepared.append($0) }
        )

        #expect(LioHaptics.Event.lightTap == .sent)
        #expect(LioHaptics.Event.success == .pressDone)
        #expect(Set(LioHaptics.Event.allCases) == Set([
            .sent, .selection, .pressDown, .pressDone, .flip, .wake, .warning, .error
        ]))

        let sequence: [LioHaptics.Event] = [
            .selection, .lightTap, .pressDown, .pressDone, .success, .flip, .wake, .warning, .error
        ]
        for event in sequence {
            recorder.prepare(event)
            recorder.play(event)
        }
        #expect(prepared == sequence)
        #expect(played == sequence)
    }

    @MainActor @Test func hapticsDebouncesHighFrequencySelectionAndLightTapOnly() {
        @MainActor final class TestClock {
            var now: TimeInterval = 10.0
        }
        let clock = TestClock()
        var played: [LioHaptics.Event] = []
        let haptics = LioHaptics(
            emit: { played.append($0) },
            cooldown: 0.03,
            now: { clock.now }
        )

        #expect(LioHaptics.defaultCooldown == 0.03)
        #expect(LioHaptics.Event.selection.isDebounced)
        #expect(LioHaptics.Event.lightTap.isDebounced)
        #expect(!LioHaptics.Event.pressDone.isDebounced)
        #expect(!LioHaptics.Event.error.isDebounced)

        haptics.play(.selection)
        clock.now = 10.015
        haptics.play(.selection) // suppressed (< 30ms)
        haptics.play(.lightTap)  // independent event bucket, emitted
        clock.now = 10.025
        haptics.play(.lightTap)  // suppressed (< 30ms)
        clock.now = 10.031
        haptics.play(.selection) // allowed (>= 30ms)
        clock.now = 10.046
        haptics.play(.lightTap)  // allowed (>= 30ms)
        // Non-debounced semantic feedback is never dropped even back-to-back.
        haptics.play(.pressDone)
        haptics.play(.success)
        haptics.play(.error)

        #expect(played == [.selection, .lightTap, .selection, .lightTap, .pressDone, .success, .error])
    }

    // MARK: - 6. Toolkit Adoption Check

    @Test func toolsViewAdoptsElevatedCardPressableCardAndLiquidSegmentedControl() throws {
        let tools = try loadSource("LioToolsView.swift")
        #expect(tools.contains(".lioElevatedCard(cornerRadius: LioTheme.Radius.card)"))
        #expect(tools.contains(".lioElevatedCard(Capsule())"))
        #expect(tools.contains(".buttonStyle(LioPressableCardStyle(haptic: .lightTap))"))
        #expect(tools.contains("LioLiquidSegmentedControl("))
        #expect(!tools.contains("LioPicksGlassSegment("))
        #expect(tools.contains(".lioNumericStyle(value: progress.doneCount)"))
        #expect(!tools.contains(".buttonStyle(.plain)"))
        #expect(!tools.contains(".lioCard("))
        #expect(!tools.contains("LioToolCardStyle"))
        #expect(tools.contains(#".accessibilityIdentifier("lio.tools.arrival.restore")"#))
        #expect(tools.contains(#".accessibilityIdentifier("lio.tools.compact.grid")"#))
        #expect(tools.contains(#".accessibilityIdentifier("lio.tools.picks.segments")"#))
        #expect(tools.contains(#"identifier: { "lio.tools.picks." + $0.rawValue }"#))
        #expect(tools.contains(#".accessibilityIdentifier("lio.tools.picks.carousel")"#))
        #expect(!tools.contains(".safeAreaInset(edge: .top"))
    }
}
