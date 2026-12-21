#if os(iOS) && DEBUG
import SwiftUI
import Testing
import UIKit
@testable import CJLioUser

/// The allergy offer, the choosing page and the staff card in Chinese and English, light and dark, at the largest text
/// size and at iPhone SE width. Always renders; writes PNGs only when `LIO_CARD_SHOTS_DIR` is set.
@MainActor struct LioAllergyOfferSnapshotTests {
    private func shot(_ name: String, _ view: some View, dark: Bool, size: DynamicTypeSize, width: CGFloat = 393) throws {
        let renderer = ImageRenderer(content: view.padding(LioTheme.Spacing.md).frame(width: width)
            .background(LioTheme.paper)
            .environment(\.colorScheme, dark ? .dark : .light)
            .environment(\.dynamicTypeSize, size))
        renderer.scale = 2
        let image = try #require(renderer.uiImage)
        #expect(image.size.height > 80)
        guard let folder = ProcessInfo.processInfo.environment["LIO_CARD_SHOTS_DIR"] else { return }
        try #require(image.pngData()).write(to: URL(fileURLWithPath: folder).appendingPathComponent(name + ".png"))
    }

    private func name(_ base: String, _ language: LioLanguage) -> String { "\(base)-\(language == .chinese ? "zh" : "en")" }

    @Test func rendersTheOfferCard() throws {
        for language in [LioLanguage.chinese, .english] {
            let card = LioCatalogCardView(card: .allergyOffer(items: [.peanut, .sesame]), language: language)
            for dark in [false, true] {
                try shot("\(name("allergy-offer", language))-\(dark ? "dark" : "light")", card, dark: dark, size: .large)
            }
            try shot("\(name("allergy-offer", language))-largest", card, dark: false, size: .accessibility5)
            try shot("\(name("allergy-offer", language))-se", card, dark: false, size: .large, width: 375)
        }
    }

    @Test func rendersTheChoosingPage() throws {
        for language in [LioLanguage.chinese, .english] {
            // The page's content on its own: a snapshot cannot draw the scroll view and navigation around it.
            let page = LioAllergyConfirmContent(language: language, offered: [.peanut, .treeNuts, .sesame], store: nil)
            for dark in [false, true] {
                try shot("\(name("allergy-choose", language))-\(dark ? "dark" : "light")", page, dark: dark, size: .large)
            }
            try shot("\(name("allergy-choose", language))-largest", page, dark: false, size: .accessibility5)
            try shot("\(name("allergy-choose", language))-se", page, dark: false, size: .large, width: 375)
        }
    }

    @Test func rendersTheStaffCard() throws {
        for language in [LioLanguage.chinese, .english] {
            for (label, chosen) in [("one", [LioFoodAllergen.peanut]), ("three", [.peanut, .treeNuts, .sesame]),
                                     ("all", LioFoodAllergen.allCases)] {
                let content = try #require(LioAllergyStaffCard.content(chosen))
                let face = LioShowCardFace(content: content, compact: true, identifierPrefix: "lio.allergy.card")
                    .padding(LioTheme.Spacing.md)
                    .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                for dark in [false, true] {
                    try shot("\(name("allergy-card-\(label)", language))-\(dark ? "dark" : "light")", face, dark: dark, size: .large)
                }
                try shot("\(name("allergy-card-\(label)", language))-largest", face, dark: false, size: .accessibility5)
                try shot("\(name("allergy-card-\(label)", language))-se", face, dark: false, size: .large, width: 375)
            }
        }
    }

    /// ImageRenderer leaves the scrolling fallback blank at accessibility sizes. Render the actual view in a window.
    private func flippedShot(_ name: String, content: LioShowCardContent, dark: Bool, size: DynamicTypeSize) throws {
        let view = LioShowCardBrightFace(content: content, language: .chinese,
                                         identifierPrefix: "lio.allergy.sheet", flipBack: {})
            .environment(\.colorScheme, dark ? .dark : .light)
            .environment(\.dynamicTypeSize, size)
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 375, height: 667))
        let host = UIHostingController(rootView: view)
        window.rootViewController = host
        window.isHidden = false
        defer { window.isHidden = true }
        host.view.frame = window.bounds
        window.layoutIfNeeded()
        host.view.layoutIfNeeded()
        let image = UIGraphicsImageRenderer(bounds: host.view.bounds).image { renderer in
            host.view.layer.render(in: renderer.cgContext)
        }
        let face = try #require(image.cgImage)
        var pixels = [UInt8](repeating: 255, count: face.width * face.height)
        pixels.withUnsafeMutableBytes { buffer in
            let context = CGContext(data: buffer.baseAddress, width: face.width, height: face.height,
                                    bitsPerComponent: 8, bytesPerRow: face.width, space: CGColorSpaceCreateDeviceGray(),
                                    bitmapInfo: CGImageAlphaInfo.none.rawValue)
            context?.draw(face, in: CGRect(x: 0, y: 0, width: face.width, height: face.height))
        }
        #expect(pixels.contains { $0 < 64 } && pixels.contains { $0 > 192 }, "Blank face: \(name)")
        guard let folder = ProcessInfo.processInfo.environment["LIO_CARD_SHOTS_DIR"] else { return }
        try #require(image.pngData()).write(to: URL(fileURLWithPath: folder).appendingPathComponent(name + ".png"))
    }

    @Test func rendersTheFlippedStaffCardAtSEWidth() throws {
        for (label, chosen) in [("one", [LioFoodAllergen.peanut]), ("all", LioFoodAllergen.allCases)] {
            let content = try #require(LioAllergyStaffCard.content(chosen))
            for dark in [false, true] {
                try flippedShot("allergy-flipped-\(label)-\(dark ? "dark" : "light")", content: content,
                                dark: dark, size: .large)
            }
            try flippedShot("allergy-flipped-\(label)-largest", content: content, dark: false, size: .accessibility5)
        }
    }
}
#endif
