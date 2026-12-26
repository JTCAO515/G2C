import Foundation
import Testing

/// Source-level regression guards for #3608 (Build 106 UI canvas & floating Ask Lio header):
/// 1. Ask Lio's NavigationStack root attaches `.lioPageCanvas()`, uses a full-height ScrollView with
///    transparent `ZStack(alignment: .top)` floating controls and top content margins, and removes the
///    visual `"Lio"` label under the avatar while preserving `lio.name` on the avatar container.
/// 2. Me screens reuse `.lioPageCanvas()` instead of the retired `LioMeCanvas`.
/// 3. Toolkit removes the top `.bar` `safeAreaInset` white strip behind the status bar.
struct LioCanvasFloatingHeaderTests {
    private static var iosURL: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
    }

    private static var sourcesURL: URL {
        iosURL.appendingPathComponent("Modules/CJShell/Sources/CJLioUser")
    }

    private func normalizedWhitespace(_ text: String) -> String {
        text.replacingOccurrences(of: #"\s+"#, with: " ", options: .regularExpression)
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

    @Test func askLioChatUsesPageCanvasAndTransparentFloatingHeader() throws {
        let home = try loadSource("LioHome.swift")

        let stack = try slice(
            home,
            from: "let tabs = LioTabContainer(language: language, router: router, prefillTripDraft: prefillTripDraft) {",
            until: "} trips: {"
        )
        #expect(normalizedWhitespace(stack).contains("chat .lioPageCanvas()"))

        let chat = try slice(
            home,
            from: "private var chat: some View {",
            until: "private var archive: LioChatArchive? {"
        )
        #expect(chat.contains("ZStack(alignment: .top) {"))
        #expect(chat.contains(".contentMargins(.top, headerTopMargin, for: .scrollContent)"))
        #expect(chat.contains(".contentMargins(.top, headerTopMargin, for: .scrollIndicators)"))
        #expect(chat.contains(".scrollContentBackground(.hidden)"))
        #expect(!chat.contains(".clipped()"))
        #expect(!chat.contains(".scrollClipDisabled(false)"))
        #expect(chat.contains("positionSaveNotice(continuity)"))
        #expect(chat.contains("LioAIOffNotice(language: language)"))
        #expect(chat.contains("composer.lioHandoffEntrance(.composer)"))

        let header = try slice(
            home,
            from: "private var floatingControls: some View {",
            until: "/// SOS keeps its rule:"
        )
        #expect(!header.contains(#"Text("Lio")"#))
        #expect(header.contains(#".accessibilityLabel("Lio")"#))
        #expect(header.contains(#".accessibilityIdentifier("lio.name")"#))
        #expect(header.contains(".lioHandoffTarget()"))
    }

    @Test func meScreensUseSharedPageCanvasInsteadOfRetiredMeCanvas() throws {
        let files = [
            "LioMeStory.swift",
            "LioMePages.swift",
            "LioMeInvitation.swift",
            "MyCards/LioMyCardsView.swift",
        ]
        for path in files {
            let source = try loadSource(path)
            #expect(!source.contains("LioMeCanvas"), "\(path) must not reference retired LioMeCanvas")
        }
        #expect(try loadSource("LioMePages.swift").components(separatedBy: ".lioPageCanvas()").count - 1 >= 4)
        #expect(try loadSource("LioMeInvitation.swift").contains(".lioPageCanvas()"))
        #expect(try loadSource("MyCards/LioMyCardsView.swift").contains(".lioPageCanvas()"))
    }

    @Test func toolkitHasNoTopBarSafeAreaInset() throws {
        let tools = try loadSource("LioToolsView.swift")
        let body = try slice(
            tools,
            from: "var body: some View {",
            until: "private func toolkitQuickGrid"
        )
        #expect(body.contains(".lioPageCanvas()"))
        #expect(!body.contains(".safeAreaInset(edge: .top"))
        #expect(!body.contains("ignoresSafeAreaEdges: .top"))
    }

    @Test func acceptanceTestsQueryLioNameInsteadOfRetiredStaticText() throws {
        let uiTestsURL = Self.iosURL.appendingPathComponent("App/Acceptance/LioHomeUITests.swift")
        let uiTests = try String(contentsOf: uiTestsURL, encoding: .utf8)
        #expect(!uiTests.contains(#"app.staticTexts["Lio"]"#))
        #expect(!uiTests.contains(#"app.staticTexts["lio.name"]"#))
    }

    @Test func chatTopHeaderVeilMasksScrolledContentWithReduceTransparencyAndSafeAreaCoverage() throws {
        let home = try loadSource("LioHome.swift")
        let chrome = try loadSource("LioGlassChrome.swift")

        let chat = try slice(
            home,
            from: "private var chat: some View {",
            until: "private var archive: LioChatArchive? {"
        )
        #expect(chat.contains("let headerTopMargin = LioGlassMetrics.portrait + LioGlassMetrics.headerBottomSpacing"))
        #expect(chat.contains("LioStatusBarSoftener()"))

        let softener = try slice(
            home,
            from: "private struct LioStatusBarSoftener: View {",
            until: "private extension View {"
        )
        #expect(softener.contains("@Environment(\\.accessibilityReduceTransparency)"))
        #expect(softener.contains("@Environment(\\.lioAskLioCanvas)"))
        #expect(softener.contains("LioGlassPalette.headerVeil"))
        #expect(softener.contains("LioGlassMetrics.headerVeilSolidBand"))
        #expect(softener.contains("LioGlassMetrics.headerVeilFadeBand"))
        #expect(softener.contains("ignoresSafeAreaEdges: .top"))
        #expect(softener.contains(".allowsHitTesting(false)"))
        #expect(softener.contains(".accessibilityHidden(true)"))

        #expect(chrome.contains("static let headerVeil = dynamic("))
        #expect(chrome.contains("static let portrait: CGFloat = 72"))
        #expect(chrome.contains("static let headerCircle: CGFloat = 48"))
        #expect(chrome.contains("static let edge: CGFloat = 29"))
        #expect(chrome.contains("static let headerBottomSpacing: CGFloat"))
        #expect(chrome.contains("static let headerVeilSolidBand: CGFloat = 48"))
        #expect(chrome.contains("static let headerVeilFadeBand: CGFloat = 42"))

        // Build 109 72pt portrait geometry invariants: zero status-bar / message / 48pt button overlap.
        let portrait: CGFloat = 72
        let headerCircle: CGFloat = 48
        let edge: CGFloat = 29
        let bottomSpacing: CGFloat = 12
        let firstMessagePadding: CGFloat = 8
        let veilSolid: CGFloat = 48
        let veilFade: CGFloat = 42
        let breathOutset: CGFloat = 3

        let headerTopMargin = portrait + bottomSpacing // 84pt
        let firstMessageTop = headerTopMargin + firstMessagePadding // 92pt
        #expect(veilSolid + veilFade < firstMessageTop, "Header veil (\(veilSolid + veilFade)pt) must finish above first message (\(firstMessageTop)pt)")
        #expect(portrait + breathOutset < headerTopMargin, "72pt portrait + breathing ring must stay above headerTopMargin")

        // Even on narrowest 320pt viewport, 48pt Settings/SOS circles keep generous clearance from 72pt portrait + ring.
        let narrowestWidth: CGFloat = 320
        let sideClearance = (narrowestWidth - 2 * (edge + headerCircle) - (portrait + breathOutset * 2)) / 2
        #expect(sideClearance >= 40, "Side clearance on 320pt screen (\(sideClearance)pt) must prevent button/avatar collision")
    }
}
