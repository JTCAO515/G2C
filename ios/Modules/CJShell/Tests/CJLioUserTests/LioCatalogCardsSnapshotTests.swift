#if os(iOS) && DEBUG
import SwiftUI
import Testing
import UIKit
@testable import CJLioUser

/// #2836: renders each catalogue card in Chinese and English, light and dark, and at the largest text size. Always
/// renders; writes PNGs only when `LIO_CARD_SHOTS_DIR` is set (pass `TEST_RUNNER_LIO_CARD_SHOTS_DIR` to xcodebuild).
@MainActor struct LioCatalogCardsSnapshotTests {
    private func shot(_ name: String, _ view: some View, dark: Bool, size: DynamicTypeSize) throws {
        let renderer = ImageRenderer(content: view.padding(LioTheme.Spacing.md).frame(width: 393)
            .background(LioTheme.paper)
            .environment(\.colorScheme, dark ? .dark : .light)
            .environment(\.dynamicTypeSize, size))
        renderer.scale = 2
        let image = try #require(renderer.uiImage)
        #expect(image.size.height > 80)
        guard let folder = ProcessInfo.processInfo.environment["LIO_CARD_SHOTS_DIR"] else { return }
        try #require(image.pngData()).write(to: URL(fileURLWithPath: folder).appendingPathComponent(name + ".png"))
    }

    /// The day every card is drawn on, so a later run draws the same pictures.
    private static let shotDay = Date(timeIntervalSince1970: 1_797_200_000)  // 2026-12-14 06:13 Beijing

    private func cards(_ language: LioLanguage) -> [LioCatalogCard] {
        let chinese = language == .chinese
        return [
            .ask(zh: "您好！我是外国游客，中文不太好。我想问怎么去一个地方、怎么坐车。能请您用简单的中文、手势或者指一指，帮帮我吗？谢谢！",
                 gloss: chinese ? "把这张卡给工作人员或身边的人看。" : "Show this card to staff or someone nearby.",
                 original: chinese ? "从这里怎么去外滩？" : "How do I get to the Bund from here?"),
            .driver(destinationZH: "北京糖尿病专科医院", addressZH: "北京市东城区东四北大街", landmark: "地铁5号线张自忠路站旁",
                    pickupNote: "在酒店正门等"),
            .source(title: chinese ? "国家移民管理局：过境免签政策" : "National Immigration Administration: visa-free transit",
                    url: URL(string: "https://www.nia.gov.cn/")!, observedAt: "2026-12-01",
                    publisher: chinese ? "国家移民管理局" : "National Immigration Administration", publishedOn: "2026-11-25"),
            .steps(["坐地铁2号线到南京东路站", "从7号口出站", "沿南京东路往东走10分钟"], destinationZH: "外滩"),
        ]
    }

    /// #2838 box 2: a source card checked long ago carries the past-review notice, in both languages and at the largest size.
    @Test func rendersASourceCardPastItsReview() throws {
        for language in [LioLanguage.chinese, .english] {
            let card = LioCatalogCard.source(
                title: language == .chinese ? "国家移民管理局：过境免签政策" : "National Immigration Administration: visa-free transit",
                url: URL(string: "https://www.nia.gov.cn/")!, observedAt: "2026-01-05",
                publisher: language == .chinese ? "国家移民管理局" : "National Immigration Administration", publishedOn: "2025-12-31")
            let name = "source-past-review-\(language == .chinese ? "zh" : "en")"
            for dark in [false, true] {
                try shot("\(name)-\(dark ? "dark" : "light")", LioCatalogCardView(card: card, language: language, now: Self.shotDay), dark: dark, size: .large)
            }
            try shot("\(name)-largest", LioCatalogCardView(card: card, language: language, now: Self.shotDay), dark: false, size: .accessibility5)
        }
    }

    /// #3303: the local help card is sentences and nothing to press, in both languages, at the usual and the largest size.
    @Test func rendersLocalHelpWithNoButton() throws {
        for language in [LioLanguage.chinese, .english] {
            let chinese = language == .chinese
            let card = LioCatalogCard.localHelp(
                channels: chinese ? ["报警请拨打 110。", "急救请拨打 120。", "外国人政务咨询可拨打 12345。"]
                                  : ["Call 110 for the police.", "Call 120 for an ambulance.", "Call 12345 for city services."],
                numbers: ["110", "120", "12345"])
            let name = "local_help-\(chinese ? "zh" : "en")"
            try shot("\(name)-light", LioCatalogCardView(card: card, language: language, now: Self.shotDay), dark: false, size: .large)
            try shot("\(name)-largest", LioCatalogCardView(card: card, language: language, now: Self.shotDay), dark: false,
                     size: .accessibility5)
        }
    }

    /// #3303: the same card with the server's reviewed sentences, the longest it really gets, at the largest size.
    @Test func rendersLocalHelpWithTheReviewedSentences() throws {
        let repo = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let data = try Data(contentsOf: repo.appendingPathComponent("backend/cj_api/tests/lio_card_examples.v1.json"))
        let root = try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
        let valid = try #require(root["valid"] as? [[String: Any]])
        for (id, language) in [("local-help-fire", LioLanguage.chinese), ("local-help-english-two", .english)] {
            let object = try #require(valid.first { $0["id"] as? String == id }?["card"] as? [String: Any])
            let card = try #require(LioCatalogCard(object))
            try shot("\(id)-largest", LioCatalogCardView(card: card, language: language, now: Self.shotDay), dark: false,
                     size: .accessibility5)
        }
    }

    /// #3303: the same card in a build with calling on, at the usual and the largest size.
    @Test func rendersLocalHelpWithCallButtons() throws {
        for language in [LioLanguage.chinese, .english] {
            let chinese = language == .chinese
            var view = LioCatalogCardView(card: .localHelp(
                channels: [chinese ? "着火请立即拨打 119；有人受伤，同时拨打 120。" : "For a fire call 119 now. If anyone is hurt, also call 120."],
                numbers: ["119", "120"]), language: language, now: Self.shotDay)
            view.dials = true
            let name = "local_help-call-\(chinese ? "zh" : "en")"
            try shot("\(name)-light", view, dark: false, size: .large)
            try shot("\(name)-largest", view, dark: false, size: .accessibility5)
        }
    }

    @Test func rendersEveryKind() throws {
        for language in [LioLanguage.chinese, .english] {
            for card in cards(language) {
                let name = "\(card.kind.rawValue)-\(language == .chinese ? "zh" : "en")"
                for dark in [false, true] {
                    try shot("\(name)-\(dark ? "dark" : "light")", LioCatalogCardView(card: card, language: language, now: Self.shotDay),
                             dark: dark, size: .large)
                }
                try shot("\(name)-largest", LioCatalogCardView(card: card, language: language, now: Self.shotDay), dark: false,
                         size: .accessibility5)
            }
        }
    }
}
#endif
