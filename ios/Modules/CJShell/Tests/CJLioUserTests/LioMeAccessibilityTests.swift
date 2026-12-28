import Foundation
import Testing
@testable import CJLioUser

/// Regression tests for #1496:
/// 1. Me / Settings / Account section headers and canvas footers meet WCAG AA (>= 4.5:1)
///    on `paper`, `surface`, `surfaceSunken`, and even peak red/violet glows of `LioAskLioBackground`.
/// 2. `LioMeRowIcon` bounds decorative SF Symbols inside its 36×36 well so AX5 Dynamic Type does not
///    overflow or crush sibling text.
/// 3. `LioLanguagePicker`, `LioMeLanguagePicker`, and `LioAppearancePicker` use `Menu { Picker }`,
///    stack at accessibility Dynamic Type sizes, and keep full-width >= 44pt targets on Me/Settings
///    without altering invitation/sign-in (`showsIcon == false`).
/// 4. Legacy `LioMeView` uses eager `LioSettingsScrollPage` cards instead of lazy `List` so bottom
///    rows stay measurable under Dynamic Type audits.
struct LioMeAccessibilityTests {
    private static let iosURL = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent()
        .deletingLastPathComponent()
        .deletingLastPathComponent()
        .deletingLastPathComponent()
        .deletingLastPathComponent()

    private static let sourcesURL = iosURL.appendingPathComponent("Modules/CJShell/Sources/CJLioUser")

    private func loadSource(_ relativePath: String) throws -> String {
        try String(contentsOf: Self.sourcesURL.appendingPathComponent(relativePath), encoding: .utf8)
    }

    private func slice(_ source: String, from marker: String, until endMarker: String) throws -> String {
        let start = try #require(source.range(of: marker), "Missing start marker: \(marker)")
        let rest = source[start.lowerBound...]
        let end = try #require(rest.range(of: endMarker), "Missing end marker: \(endMarker)")
        return String(rest[..<end.lowerBound])
    }

    private static func swatch(_ name: String) throws -> LioTheme.Swatch {
        try #require(LioTheme.swatches.first { $0.name == name }, "Missing swatch: \(name)")
    }

    private static func rgb(_ hex: UInt32) -> (Double, Double, Double) {
        (Double((hex >> 16) & 0xFF), Double((hex >> 8) & 0xFF), Double(hex & 0xFF))
    }

    private static func blend(_ fg: (Double, Double, Double), alpha: Double,
                              over bg: (Double, Double, Double)) -> (Double, Double, Double) {
        (fg.0 * alpha + bg.0 * (1 - alpha),
         fg.1 * alpha + bg.1 * (1 - alpha),
         fg.2 * alpha + bg.2 * (1 - alpha))
    }

    private static func contrast(_ first: (Double, Double, Double), _ second: (Double, Double, Double)) -> Double {
        func luminance(_ c: (Double, Double, Double)) -> Double {
            func ch(_ v: Double) -> Double {
                let s = v / 255.0
                return s <= 0.04045 ? s / 12.92 : pow((s + 0.055) / 1.055, 2.4)
            }
            return 0.2126 * ch(c.0) + 0.7152 * ch(c.1) + 0.0722 * ch(c.2)
        }
        let (a, b) = (luminance(first), luminance(second))
        return (max(a, b) + 0.05) / (min(a, b) + 0.05)
    }

    @Test func inkMeetsAAOnPaperCardsAndPeakCanvasGlowsInBothAppearances() throws {
        let ink = try Self.swatch("ink")
        let paper = try Self.swatch("paper")
        let surface = try Self.swatch("surface")
        let sunken = try Self.swatch("surfaceSunken")

        let canvasLightBase = Self.rgb(0xF7F2F1)
        let canvasDarkBase = Self.rgb(0x1A1420)
        let redGlow = Self.rgb(0xE0505E)
        let violetGlow = Self.rgb(0x9466D6)
        let restOpacity = (1.0 + 0.15) / 2.0

        let lightRedMax = Self.blend(redGlow, alpha: 0.58, over: canvasLightBase)
        let lightBackgrounds: [(String, (Double, Double, Double))] = [
            ("paper", Self.rgb(paper.light)),
            ("surface", Self.rgb(surface.light)),
            ("surfaceSunken", Self.rgb(sunken.light)),
            ("canvasBase", canvasLightBase),
            ("canvasRedRest", Self.blend(redGlow, alpha: 0.58 * restOpacity, over: canvasLightBase)),
            ("canvasRedMax", lightRedMax),
            ("canvasVioletRest", Self.blend(violetGlow, alpha: 0.56 * restOpacity, over: canvasLightBase)),
            ("canvasVioletMax", Self.blend(violetGlow, alpha: 0.56, over: canvasLightBase)),
            ("canvasBothMax", Self.blend(violetGlow, alpha: 0.56, over: lightRedMax)),
        ]
        for (name, bg) in lightBackgrounds {
            let ratio = Self.contrast(Self.rgb(ink.light), bg)
            #expect(ratio >= 4.5, "LioTheme.ink light on \(name) must meet WCAG AA, got \(ratio)")
        }

        let darkRedMax = Self.blend(redGlow, alpha: 0.38, over: canvasDarkBase)
        let darkBackgrounds: [(String, (Double, Double, Double))] = [
            ("paper", Self.rgb(paper.dark)),
            ("surface", Self.rgb(surface.dark)),
            ("surfaceSunken", Self.rgb(sunken.dark)),
            ("canvasBase", canvasDarkBase),
            ("canvasRedRest", Self.blend(redGlow, alpha: 0.38 * restOpacity, over: canvasDarkBase)),
            ("canvasRedMax", darkRedMax),
            ("canvasVioletRest", Self.blend(violetGlow, alpha: 0.44 * restOpacity, over: canvasDarkBase)),
            ("canvasVioletMax", Self.blend(violetGlow, alpha: 0.44, over: canvasDarkBase)),
            ("canvasBothMax", Self.blend(violetGlow, alpha: 0.44, over: darkRedMax)),
        ]
        for (name, bg) in darkBackgrounds {
            let ratio = Self.contrast(Self.rgb(ink.dark), bg)
            #expect(ratio >= 4.5, "LioTheme.ink dark on \(name) must meet WCAG AA, got \(ratio)")
        }

        // Regression proof: confirm why bare canvas headers/footers cannot use system secondary or glass ink.
        let systemSecondaryLight = Self.blend(Self.rgb(0x3C3C43), alpha: 0.60, over: Self.rgb(paper.light))
        #expect(Self.contrast(systemSecondaryLight, Self.rgb(paper.light)) < 4.5)
        let glassInkLight = Self.rgb(0x544459)
        let lightVioletMax = Self.blend(violetGlow, alpha: 0.56, over: canvasLightBase)
        #expect(Self.contrast(glassInkLight, lightVioletMax) < 4.5)
    }

    @Test func sectionHeadersAndCanvasFootersUseHighContrastInk() throws {
        let glassChrome = try loadSource("LioGlassChrome.swift")
        let sectionHeader = try slice(
            glassChrome,
            from: "struct LioSectionHeader: View {",
            until: "/// The transparent Lio head"
        )
        #expect(sectionHeader.contains(".foregroundStyle(LioTheme.ink)"))
        #expect(!sectionHeader.contains(".secondary"))
        #expect(!sectionHeader.contains("LioGlassPalette.ink"))
        #expect(sectionHeader.contains(".accessibilityAddTraits(.isHeader)"))

        let mePages = try loadSource("LioMePages.swift")
        let sectionTitle = try slice(
            mePages,
            from: "private struct LioMeSectionTitle: View {",
            until: "/// A settings or list row:"
        )
        #expect(sectionTitle.contains("color: LioTheme.ink, secondaryColor: LioTheme.ink"))
        #expect(sectionTitle.contains(".accessibilityAddTraits(.isHeader)"))

        let nameEditor = try slice(mePages, from: "private struct LioMeNameEditor: View {", until: "private struct LioMeBirthEditor: View {")
        let birthEditor = try slice(mePages, from: "private struct LioMeBirthEditor: View {", until: "// MARK: - Settings")
        let accountPage = try slice(mePages, from: "struct LioMeAccountPage: View {", until: "// MARK: - Invite")
        #expect(nameEditor.contains("}\n                    .foregroundStyle(LioTheme.ink)"))
        #expect(birthEditor.contains("}\n                    .foregroundStyle(LioTheme.ink)"))
        #expect(accountPage.contains("Text(LioMePagesCopy.signOutNote(language))\n                        .foregroundStyle(LioTheme.ink)"))
        #expect(accountPage.contains("Text(LioMePagesCopy.deleteAccountNote(language))\n                        .foregroundStyle(LioTheme.ink)"))

        let meView = try loadSource("LioMeView.swift")
        let profilePreview = try slice(meView, from: "private struct LioProfilePreview: View {", until: "struct LioSubscriptionView: View {")
        #expect(profilePreview.contains(".foregroundStyle(LioTheme.ink)"))
    }

    @Test func rowIconAndPickersSupportDynamicTypeWithoutOverflow() throws {
        let appearance = try loadSource("LioAppearance.swift")
        let rowIconStart = try #require(appearance.range(of: "public struct LioMeRowIcon: View {"))
        let rowIcon = String(appearance[rowIconStart.lowerBound...])
        #expect(rowIcon.contains(".dynamicTypeSize(...DynamicTypeSize.xLarge)"))
        #expect(rowIcon.contains(".accessibilityHidden(true)"))

        let mePages = try loadSource("LioMePages.swift")
        let meLangPicker = try slice(mePages, from: "public struct LioMeLanguagePicker: View {", until: "extension EnvironmentValues {")
        #expect(meLangPicker.contains("Menu {"))
        #expect(meLangPicker.contains("showsIcon && typeSize.isAccessibilitySize"))
        #expect(meLangPicker.contains(".frame(maxWidth: showsIcon ? .infinity : nil, minHeight: 44, alignment: .leading)"))

        let probeApp = try String(contentsOf: Self.iosURL.appendingPathComponent("App/CJProbeApp.swift"), encoding: .utf8)
        let appLangPicker = try slice(probeApp, from: "struct LioLanguagePicker: View {", until: "struct LioMenuSettings: View {")
        #expect(appLangPicker.contains("Menu {"))
        #expect(appLangPicker.contains("showsIcon && typeSize.isAccessibilitySize"))
        #expect(appLangPicker.contains(".padding(.vertical, showsIcon ? 4 : 0)"))
        #expect(appLangPicker.contains(".frame(maxWidth: showsIcon ? .infinity : nil, minHeight: 44, alignment: .leading)"))
        #expect(appLangPicker.contains("RunReadableText(text: shell.language.text(\"Language\", \"语言\"), color: LioTheme.ink)"))
        #expect(appLangPicker.contains("RunReadableText(text: shell.language.text(\"English\", \"简体中文\"), color: LioTheme.inkSecondary)"))
    }

    @Test func legacyMeViewUsesEagerScrollCardsAndPlainRows() throws {
        let meView = try loadSource("LioMeView.swift")
        let current = try slice(meView, from: "private var current: some View {", until: "private var previews: some View {")
        #expect(current.contains("LioSettingsScrollPage {"))
        #expect(current.contains("LioSettingsGroupCard"))
        #expect(!current.contains("List {"))
        #expect(!current.contains("LazyVStack"))
        #expect(current.contains(".buttonStyle(.plain)"))
        #expect(current.contains(#".accessibilityIdentifier("lio.me.memory")"#))
        #expect(current.contains(#".accessibilityIdentifier("lio.me.privacy")"#))
        #expect(current.contains(#".accessibilityIdentifier("lio.me.location")"#))

        let inviteSection = try slice(meView, from: "private var inviteSection: some View {", until: "/// The memory page keeps its own")
        #expect(inviteSection.contains("LioArrivalInviteEntry(language: language, trailingChevron: true)"))
        #expect(inviteSection.contains(".buttonStyle(.plain)"))

        let arrivalInvite = try loadSource("Redesign/LioArrivalInvite.swift")
        let inviteEntry = try slice(arrivalInvite, from: "struct LioArrivalInviteEntry: View {", until: "struct LioArrivalInviteArtwork: View {")
        #expect(inviteEntry.contains(".foregroundStyle(LioTheme.ink)"))
        #expect(inviteEntry.contains(".multilineTextAlignment(.leading)"))
        #expect(inviteEntry.contains(".fixedSize(horizontal: false, vertical: true)"))
        #expect(inviteEntry.contains(".frame(maxWidth: .infinity, minHeight: 52, alignment: .leading)"))
        #expect(inviteEntry.contains(".contentShape(Rectangle())"))
        #expect(inviteEntry.contains(#"Image(systemName: "chevron.forward")"#))

        let rowHelper = try slice(meView, from: "private func row(", until: "/// Profile page proposal:")
        #expect(rowHelper.contains(".multilineTextAlignment(.leading)"))
        #expect(rowHelper.contains(".fixedSize(horizontal: false, vertical: true)"))
        #expect(rowHelper.contains(".frame(maxWidth: .infinity, minHeight: 52, alignment: .leading)"))
    }
}
