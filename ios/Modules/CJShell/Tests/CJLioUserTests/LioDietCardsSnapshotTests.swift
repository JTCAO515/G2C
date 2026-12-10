#if os(iOS) && DEBUG
import SwiftUI
import Testing
import UIKit
@testable import CJLioUser

/// #2853: renders the halal and vegetarian cards, their remember switch and the menu note, light and dark. Always renders;
/// writes PNGs only when `LIO_DIET_SHOTS_DIR` is set (pass `TEST_RUNNER_LIO_DIET_SHOTS_DIR` to xcodebuild).
@MainActor struct LioDietCardsSnapshotTests {
    private func shot(_ name: String, _ view: some View, dark: Bool) throws {
        let scheme: ColorScheme = dark ? .dark : .light
        let renderer = ImageRenderer(content: view.frame(width: 393)
            .background(LioTheme.paper)
            .environment(\.colorScheme, scheme))
        renderer.scale = 3
        let image = try #require(renderer.uiImage)
        #expect(image.size.height > 150)
        guard let folder = ProcessInfo.processInfo.environment["LIO_DIET_SHOTS_DIR"] else { return }
        try #require(image.pngData()).write(to: URL(fileURLWithPath: folder).appendingPathComponent(name + ".png"))
    }

    @Test func rendersTheCardsEditorsAndMenuNote() throws {
        var input = LioShowCardInput()
        input.diet = [.halal]
        for dark in [false, true] {
            let mode = dark ? "dark" : "light"
            for kind in [LioShowCardKind.halal, .vegetarian] {
                try shot("face-\(kind.rawValue)-\(mode)",
                         LioShowCardFace(content: kind.content(input)).padding(LioTheme.Spacing.md), dark: dark)
                for language in [LioLanguage.chinese, .english] {
                    // The editor scrolls, which ImageRenderer cannot draw; its title, the card and this switch are what
                    // #2853 adds.
                    let editor = VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                        Text(kind.title(language)).font(.headline)
                        LioShowCardFace(content: kind.content(input), compact: true)
                            .padding(LioTheme.Spacing.md)
                            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                        if let need = kind.dietaryNeed {
                            LioShowCardDietSwitch(language: language, need: need, input: .constant(input))
                        }
                    }
                    try shot("editor-\(kind.rawValue)-\(language == .chinese ? "zh" : "en")-\(mode)",
                             editor.padding(LioTheme.Spacing.md), dark: dark)
                }
            }
            for language in [LioLanguage.chinese, .english] {
                let intro = LioMenuIntro(language: language, needs: .constant([.halal, .peanut]), spicyMemory: nil,
                                         keepsTicks: true) { EmptyView() }
                try shot("menu-\(language == .chinese ? "zh" : "en")-\(mode)", intro.padding(18), dark: dark)
            }
        }
    }
}
#endif
