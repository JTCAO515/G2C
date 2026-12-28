import Foundation
import Testing

/// #1832: the system location prompt and the privacy manifest say what the app does with location: Taxi and
/// Nearby use it, it goes to our service and to the map and taxi providers, and it is declared as precise
/// location for app functionality, not tracking (outbound data register #1743).
struct LioLocationDisclosureTests {
    private static let app = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent()
        .appendingPathComponent("App")

    private static func localizedInfoPlistStrings(locale: String) throws -> [String: String] {
        let url = Self.app
            .appendingPathComponent("\(locale).lproj")
            .appendingPathComponent("InfoPlist.strings")
        let data = try Data(contentsOf: url)
        return try #require(
            try PropertyListSerialization.propertyList(from: data, format: nil) as? [String: String],
            "\(locale).lproj/InfoPlist.strings must parse as a string dictionary"
        )
    }

    @Test func locationPurposeNamesBothUsesAndWhereItGoesInBothLanguages() throws {
        let plist = try String(contentsOf: Self.app.appendingPathComponent("Info.plist"), encoding: .utf8)
        let key = "<key>NSLocationWhenInUseUsageDescription</key><string>"
        #expect(plist.components(separatedBy: key).count == 2, "one location purpose string")
        let start = try #require(plist.range(of: key))
        let end = try #require(plist.range(of: "</string>", range: start.upperBound..<plist.endIndex))
        let plistEnglish = String(plist[start.upperBound..<end.lowerBound])

        let enStrings = try Self.localizedInfoPlistStrings(locale: "en")
        let enLocalized = try #require(enStrings["NSLocationWhenInUseUsageDescription"])
        #expect(enLocalized == plistEnglish, "en.lproj/InfoPlist.strings must match Info.plist English purpose")

        let zhStrings = try Self.localizedInfoPlistStrings(locale: "zh-Hans")
        let chinese = try #require(zhStrings["NSLocationWhenInUseUsageDescription"])

        for word in ["Taxi", "Nearby", "Where Am I?", "our service", "Amap", "DiDi"] {
            #expect(plistEnglish.contains(word), "Info.plist missing \(word)")
            #expect(enLocalized.contains(word), "en.lproj missing \(word)")
        }
        for word in ["打车", "附近", "我在哪", "我们的服务", "高德", "滴滴"] {
            #expect(chinese.contains(word), "zh-Hans.lproj missing \(word)")
        }
    }

    @Test func allEightLanguagesProvideLocalizedInfoPlistPermissionStrings() throws {
        let requiredKeys = [
            "NSLocationWhenInUseUsageDescription",
            "NSMicrophoneUsageDescription",
            "NSCameraUsageDescription",
            "NSPhotoLibraryUsageDescription",
            "NSPhotoLibraryAddUsageDescription",
        ]
        let locales = ["en", "zh-Hans", "fr", "ja", "ru", "es", "ko", "de"]
        let enStrings = try Self.localizedInfoPlistStrings(locale: "en")
        for locale in locales {
            let strings = try Self.localizedInfoPlistStrings(locale: locale)
            for key in requiredKeys {
                let value = try #require(strings[key], "\(locale).lproj/InfoPlist.strings missing \(key)")
                let trimmed = value.trimmingCharacters(in: .whitespacesAndNewlines)
                #expect(!trimmed.isEmpty, "\(locale).lproj \(key) must not be empty")
                if locale != "en" {
                    #expect(trimmed != enStrings[key], "\(locale).lproj \(key) fell back to English")
                }
            }
            let location = try #require(strings["NSLocationWhenInUseUsageDescription"])
            if locale == "zh-Hans" {
                #expect(location.contains("高德") && location.contains("滴滴"))
            } else {
                #expect(location.contains("Amap") && location.contains("DiDi"), "\(locale).lproj location disclosure missing Amap/DiDi")
            }
            if locale == "de" {
                #expect(location.contains("Standort"), "de.lproj location description should be German")
                #expect(strings["NSCameraUsageDescription"]?.contains("Kamera") == true)
                #expect(strings["NSMicrophoneUsageDescription"]?.contains("Mikrofon") == true)
            }
        }
    }

    @Test func privacyManifestDeclaresBothLocationsForAppFunctionalityOnly() throws {
        let data = try Data(contentsOf: Self.app.appendingPathComponent("PrivacyInfo.xcprivacy"))
        let manifest = try #require(try PropertyListSerialization.propertyList(from: data, format: nil) as? [String: Any])
        #expect(manifest["NSPrivacyTracking"] as? Bool != true)
        let collected = try #require(manifest["NSPrivacyCollectedDataTypes"] as? [[String: Any]])
        let locations = collected.filter {
            ($0["NSPrivacyCollectedDataType"] as? String)?.hasSuffix("Location") == true
        }
        #expect(locations.count == 2, "both precise (Taxi) and coarse (Nearby / Where am I?) locations are declared")
        let types = Set(locations.compactMap { $0["NSPrivacyCollectedDataType"] as? String })
        #expect(types == ["NSPrivacyCollectedDataTypePreciseLocation", "NSPrivacyCollectedDataTypeCoarseLocation"])
        for entry in locations {
            #expect(entry["NSPrivacyCollectedDataTypeLinked"] as? Bool == true)
            #expect(entry["NSPrivacyCollectedDataTypeTracking"] as? Bool == false)
            #expect(entry["NSPrivacyCollectedDataTypePurposes"] as? [String] == ["NSPrivacyCollectedDataTypePurposeAppFunctionality"])
        }
    }
}
