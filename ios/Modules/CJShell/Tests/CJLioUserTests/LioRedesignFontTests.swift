import CoreFoundation
import CryptoKit
import Foundation
import SwiftUI
import Testing
@testable import CJLioUser

struct LioRedesignFontTests {
    private static let shell = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
    private static let repository = shell.deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent()

    @Test func fontCoversTheAssetListAndPopularRoutes() throws {
        let assetList = try String(contentsOf: Self.repository.appendingPathComponent("docs/design/redesign/assets.md"),
                                   encoding: .utf8)
        let inspirationNames = assetList.split(separator: "\n")
            .filter { $0.hasPrefix("| `idea.") }
            .map { $0.split(separator: "|")[2].trimmingCharacters(in: .whitespaces) }
        #expect(inspirationNames.count == 18)

        let roadbooks = LioRoadbookTemplates.all(.chinese)
        let stops = roadbooks.flatMap { $0.itinerary.days.flatMap(\.stops) }
        let hotels = roadbooks.flatMap { $0.itinerary.hotels }
        let names = ["北京", "上海", "广州"] + inspirationNames
            + stops.map(\.place.nameZH) + hotels.map(\.place.nameZH)
        for name in names {
            #expect(LioRedesignFont.fontName(for: name) == LioRedesignFont.name, "\(name)")
        }
    }

    @Test func allGB2312LevelOneCharactersUseTheDisplayFont() throws {
        let gb2312 = String.Encoding(rawValue: CFStringConvertEncodingToNSStringEncoding(
            CFStringEncoding(CFStringEncodings.EUC_CN.rawValue)
        ))
        let bytes = (0xB0...0xD7).flatMap { row in
            (0xA1...(row == 0xD7 ? 0xF9 : 0xFE)).flatMap { column in [UInt8(row), UInt8(column)] }
        }
        let all = try #require(String(data: Data(bytes), encoding: gb2312))
        #expect(all.unicodeScalars.count == 3755)
        #expect(LioRedesignFont.fontName(for: all) == LioRedesignFont.name)
    }

    @Test func aSingleMissingCharacterSelectsPingFangForTheWholeString() {
        let supported = "广州陈家祠"
        let mixed = supported + "\u{20BB7}"
        #expect(LioRedesignFont.fontName(for: mixed) == LioRedesignFont.fallbackName)
        #expect(LioRedesignFont.fontName(for: nil) == LioRedesignFont.fallbackName)

        let roles: [LioTheme.Typeface] = [.hanziHero, .hanziTitle, .hanziStop, .sealText(.medium),
                                         .glyph(diameter: 24)]
        for role in roles {
            let fallback = role.font(heroSize: 44, text: nil)
            #expect(role.font(heroSize: 44, text: mixed) == fallback)
            #expect(role.font(heroSize: 44, text: supported) != fallback)
        }
    }

    @Test func packagedFontStaysUnderBudgetAndMatchesNotice() throws {
        let url = try #require(LioRedesignFont.fileURL)
        let data = try Data(contentsOf: url)
        #expect(data.count <= 4_000_000)
        let notice = try String(contentsOf: Self.shell.appendingPathComponent(
            "Sources/CJLioUser/Resources/Redesign/NOTICE.md"
        ), encoding: .utf8)
        let digest = SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
        #expect(notice.contains("`\(digest)`"))
        #expect(FileManager.default.fileExists(atPath: url.deletingLastPathComponent()
            .appendingPathComponent("OFL.txt").path))
    }
}
