import Foundation
import Testing
@testable import CJLioUser

struct LioThemeTests {
    private static let shell = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
    private static let assets = shell.appendingPathComponent("Sources/CJLioUser/Resources/LioAssets.xcassets")

    private struct ColorSet: Decodable {
        struct Entry: Decodable {
            struct Appearance: Decodable { let appearance: String; let value: String }
            struct Value: Decodable {
                let colorSpace: String
                let components: [String: String]
                enum CodingKeys: String, CodingKey { case colorSpace = "color-space", components }
            }
            let appearances: [Appearance]?
            let color: Value
            let idiom: String
        }
        let colors: [Entry]
    }

    private static func swatch(_ name: String) throws -> LioTheme.Swatch {
        try #require(LioTheme.swatches.first { $0.name == name }, "\(name)")
    }

    private static func hex(_ entry: ColorSet.Entry) throws -> UInt32 {
        #expect(entry.color.colorSpace == "srgb")
        #expect(entry.color.components["alpha"] == "1.000")
        var value: UInt32 = 0
        for channel in ["red", "green", "blue"] {
            let text = try #require(entry.color.components[channel], "\(channel)")
            #expect(text.hasPrefix("0x") && text.count == 4, "\(text)")
            value = value << 8 | (try #require(UInt32(text.dropFirst(2), radix: 16), "\(text)"))
        }
        return value
    }

    /// WCAG 2.x relative luminance and contrast ratio.
    private static func contrast(_ first: UInt32, _ second: UInt32) -> Double {
        func luminance(_ color: UInt32) -> Double {
            let channels = [color >> 16 & 0xFF, color >> 8 & 0xFF, color & 0xFF].map { channel -> Double in
                let value = Double(channel) / 255
                return value <= 0.04045 ? value / 12.92 : pow((value + 0.055) / 1.055, 2.4)
            }
            return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]
        }
        let (a, b) = (luminance(first), luminance(second))
        return (max(a, b) + 0.05) / (min(a, b) + 0.05)
    }

    @Test func colorSetsMatchTheSwiftTable() throws {
        #expect(LioTheme.swatches.count == 14)
        #expect(Set(LioTheme.swatches.map(\.name)).count == 14)
        let sets = try FileManager.default.contentsOfDirectory(atPath: Self.assets.path)
            .filter { $0.hasSuffix(".colorset") }
        #expect(Set(sets) == Set(LioTheme.swatches.compactMap(\.asset).map { $0 + ".colorset" }))
        for swatch in LioTheme.swatches {
            guard let asset = swatch.asset else { continue }
            let file = Self.assets.appendingPathComponent("\(asset).colorset/Contents.json")
            let set = try JSONDecoder().decode(ColorSet.self, from: Data(contentsOf: file))
            #expect(set.colors.count == 2, "\(asset)")
            let light = try #require(set.colors.first { $0.appearances == nil }, "\(asset)")
            let dark = try #require(set.colors.first {
                $0.appearances?.count == 1 && $0.appearances?.first?.appearance == "luminosity"
                    && $0.appearances?.first?.value == "dark"
            }, "\(asset)")
            #expect(light.idiom == "universal" && dark.idiom == "universal")
            #expect(try Self.hex(light) == swatch.light, "\(asset) light")
            #expect(try Self.hex(dark) == swatch.dark, "\(asset) dark")
        }
    }

    @Test func textColorsMeetFourAndAHalfToOneInBothAppearances() throws {
        let backgrounds = try ["paper", "surface", "surfaceSunken"].map(Self.swatch)
        let texts = try ["ink", "inkSecondary", "vermilion", "jade", "gold", "porcelain", "danger"].map(Self.swatch)
        for text in texts {
            for background in backgrounds {
                let light = Self.contrast(text.light, background.light)
                let dark = Self.contrast(text.dark, background.dark)
                #expect(light >= 4.5, "\(text.name) on \(background.name) light \(light)")
                #expect(dark >= 4.5, "\(text.name) on \(background.name) dark \(dark)")
            }
        }
        let vermilion = try Self.swatch("vermilion")
        let onVermilion = try Self.swatch("onVermilion")
        #expect(Self.contrast(onVermilion.light, vermilion.light) >= 4.5)
        #expect(Self.contrast(onVermilion.dark, vermilion.dark) >= 4.5)
    }

    @Test func redesignedGraphicColorsMatchTheirRoles() throws {
        let seal = try Self.swatch("seal")
        for background in try ["paper", "surface", "surfaceSunken"].map(Self.swatch) {
            #expect(Self.contrast(seal.light, background.light) >= 3)
            #expect(Self.contrast(seal.dark, background.dark) >= 3)
        }
        let wash = try Self.swatch("wash")
        let vermilion = try Self.swatch("vermilion")
        #expect(wash.light == vermilion.light && wash.dark == vermilion.dark)
        #expect(wash.lightOpacity == 0.09 && wash.darkOpacity == 0.14)
        let onPhoto = try Self.swatch("onPhoto")
        #expect(onPhoto.light == 0xFFFFFF && onPhoto.dark == 0xFFFFFF)
        #expect(LioTheme.photoScrimHeightRatio == 0.55)
    }

    @Test func contrastMatchesKnownWCAGValues() {
        #expect(abs(Self.contrast(0x000000, 0xFFFFFF) - 21) < 0.001)
        #expect(abs(Self.contrast(0x777777, 0xFFFFFF) - 4.478) < 0.01)
        #expect(Self.contrast(0xFFFFFF, 0xE86655) < 4.5)
    }

    @Test func lioShellUsesThemeTokensInsteadOfSystemColorsAndFixedRadii() throws {
        let sources = Self.shell.appendingPathComponent("Sources")
        let enumerator = try #require(FileManager.default.enumerator(at: sources.appendingPathComponent("CJLioUser"),
                                                                     includingPropertiesForKeys: nil))
        let lioFiles = enumerator.compactMap { $0 as? URL }
            .filter { $0.pathExtension == "swift" && $0.lastPathComponent != "LioTheme.swift" }
        #expect(lioFiles.count >= 10)
        let app = Self.shell.deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("App")
        let files = lioFiles + [sources.appendingPathComponent("CJShell/LioSavedMemoryView.swift"),
                                sources.appendingPathComponent("CJShell/LioMemoryCategory.swift"),
                               app.appendingPathComponent("DemoBetaApp.swift")]
        let forbidden = try NSRegularExpression(
            pattern: #"systemBackground|SystemBackground|accentColor|[Rr]adius\s*[:(]\s*[0-9]"#)
        let hits = try files.flatMap { file -> [String] in
            let text = try String(contentsOf: file, encoding: .utf8)
            return forbidden.matches(in: text, range: NSRange(text.startIndex..., in: text)).compactMap { match in
                guard let span = Range(match.range, in: text) else { return nil }
                let line = text[..<span.lowerBound].filter { $0 == "\n" }.count + 1
                return "\(file.lastPathComponent):\(line): \(text[span])"
            }
        }
        #expect(hits.isEmpty, "Use LioTheme instead: \(hits.joined(separator: "\n"))")
        for sample in ["Color(uiColor: .systemBackground)", ".secondarySystemBackground", "Color.accentColor",
                       "RoundedRectangle(cornerRadius: 16)", "topLeadingRadius: 7", ".cornerRadius(8)"] {
            #expect(forbidden.firstMatch(in: sample, range: NSRange(sample.startIndex..., in: sample)) != nil, "\(sample)")
        }
    }

    @Test func launchScreenUsesThePaperColorInBothAppearances() throws {
        let ios = Self.shell.deletingLastPathComponent().deletingLastPathComponent()
        let plist = try String(contentsOf: ios.appendingPathComponent("App/Info.plist"), encoding: .utf8)
        // The surrounding Info.plist uses Xcode preprocessor directives.
        let launchKey = try #require(plist.range(of: "<key>UILaunchScreen</key>"))
        let closingDict = try #require(plist.range(of: "</dict>", range: launchKey.upperBound..<plist.endIndex))
        let launchXML = Data("<plist version=\"1.0\">\(plist[launchKey.upperBound..<closingDict.upperBound])</plist>".utf8)
        let launchScreen = try #require(try PropertyListSerialization.propertyList(from: launchXML, format: nil) as? [String: Any])
        #expect(launchScreen["UIColorName"] as? String == "LaunchPaper")
        #expect(launchScreen["UIImageName"] as? String == "$(G2C_RD_LAUNCH_IMAGE)")
        #expect(launchScreen["UIImageRespectsSafeAreaInsets"] as? Bool == false)
        let file = ios.appendingPathComponent("Branding/LaunchAssets.xcassets/LaunchPaper.colorset/Contents.json")
        let set = try JSONDecoder().decode(ColorSet.self, from: Data(contentsOf: file))
        let paper = try Self.swatch("paper")
        #expect(set.colors.count == 2)
        let light = try #require(set.colors.first { $0.appearances == nil })
        let dark = try #require(set.colors.first { $0.appearances?.first?.value == "dark" })
        #expect(try Self.hex(light) == paper.light)
        #expect(try Self.hex(dark) == paper.dark)
        let project = try String(contentsOf: ios.appendingPathComponent("CJProbeApp.xcodeproj/project.pbxproj"), encoding: .utf8)
        #expect(project.contains("path = Branding/LaunchAssets.xcassets;"))
        // Every configuration ships the launch colour: no exclusion list may name its catalog.
        #expect(!project.contains("LaunchAssets.xcassets\""))
        #expect(!project.contains("LaunchAssets.xcassets "))
    }

    @Test func motionTimingsAndReduceMotion() {
        #expect(LioTheme.Motion.breathingCycle == 1.6)
        #expect(LioTheme.Motion.chatFadeOut == 0.15)
        #expect(LioTheme.Motion.animation(LioTheme.Motion.enter, reduceMotion: true) == nil)
        #expect(LioTheme.Motion.animation(LioTheme.Motion.enter, reduceMotion: false) != nil)
        #expect(LioEntranceStyle.rise.offset == 8 && LioEntranceStyle.fade.offset == 0)
        #expect(LioEntranceStyle.launch.scale == 0.8 && LioEntranceStyle.rise.scale == 1)
    }
}
