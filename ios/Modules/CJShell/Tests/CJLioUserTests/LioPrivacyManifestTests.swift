import Foundation
import Testing

/// Build 102 restores the customer support declaration with opt-in answer feedback.
/// Keep the full purpose list and the independent release-switch check in sync.
struct LioPrivacyManifestTests {
    private static let root = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()

    private func collected() throws -> [[String: Any]] {
        let data = try Data(contentsOf: Self.root.appendingPathComponent("ios/App/PrivacyInfo.xcprivacy"))
        let manifest = try #require(try PropertyListSerialization.propertyList(from: data, format: nil) as? [String: Any])
        return try #require(manifest["NSPrivacyCollectedDataTypes"] as? [[String: Any]])
    }

    @Test func declaresEmailAddressLinkedForAppFunctionalityAndNothingForTracking() throws {
        let entries = try collected()
        let email = try #require(entries.first {
            $0["NSPrivacyCollectedDataType"] as? String == "NSPrivacyCollectedDataTypeEmailAddress"
        })
        #expect(email["NSPrivacyCollectedDataTypeLinked"] as? Bool == true)
        #expect(email["NSPrivacyCollectedDataTypePurposes"] as? [String]
                == ["NSPrivacyCollectedDataTypePurposeAppFunctionality"])
        for entry in entries { #expect(entry["NSPrivacyCollectedDataTypeTracking"] as? Bool == false) }
    }

    /// #3649 C1: the manifest carries the exact 15 data types and purposes published in
    /// App Store Connect, all linked, none used for tracking.
    @Test func declaresTheSameTypesAndPurposesAsTheStoreLabels() throws {
        var declared: [String: [String]] = [:]
        for entry in try collected() {
            let type = try #require(entry["NSPrivacyCollectedDataType"] as? String)
            #expect(declared[type] == nil, "\(type) declared once")
            let purposes = try #require(entry["NSPrivacyCollectedDataTypePurposes"] as? [String])
            declared[type] = purposes.map { $0.replacingOccurrences(of: "NSPrivacyCollectedDataTypePurpose", with: "") }
            #expect(entry["NSPrivacyCollectedDataTypeLinked"] as? Bool == true, "\(type)")
            #expect(entry["NSPrivacyCollectedDataTypeTracking"] as? Bool == false, "\(type)")
        }
        let app = ["AppFunctionality"]
        let expected = ["Name": app, "EmailAddress": app, "PreciseLocation": app, "CoarseLocation": app,
                        "SensitiveInfo": app, "PhotosorVideos": app, "AudioData": app, "CustomerSupport": app,
                        "OtherUserContent": ["AppFunctionality", "ProductPersonalization"],
                        "SearchHistory": app, "UserID": app, "DeviceID": app, "OtherUsageData": app,
                        "OtherDiagnosticData": app, "OtherDataTypes": app]
        #expect(expected.count == 15)
        #expect(declared == Dictionary(uniqueKeysWithValues: expected.map { ("NSPrivacyCollectedDataType" + $0.key, $0.value) }))
    }

    @Test func customerSupportIsDeclaredExactlyWhenTheBuildCanSendAnswerFeedback() throws {
        let url = Self.root.appendingPathComponent("tooling/release/app_flags.json")
        let flags = try #require(try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any])
        let release = try #require(flags["release"] as? [String: Any])
        let on = try #require(release["on"] as? [String])
        let declared = try collected().contains {
            $0["NSPrivacyCollectedDataType"] as? String == "NSPrivacyCollectedDataTypeCustomerSupport"
        }
        #expect(declared == on.contains("G2C_ANSWER_FEEDBACK_ENABLED"))
    }

    @Test func appAndWidgetPrivacyManifestsDeclareAppGroupUserDefaults1C8F1AndWidgetBundlePackaging() throws {
        let appData = try Data(contentsOf: Self.root.appendingPathComponent("ios/App/PrivacyInfo.xcprivacy"))
        let appManifest = try #require(try PropertyListSerialization.propertyList(from: appData, format: nil) as? [String: Any])
        let appAccessed = try #require(appManifest["NSPrivacyAccessedAPITypes"] as? [[String: Any]])
        let appUserDefaults = try #require(appAccessed.first {
            $0["NSPrivacyAccessedAPIType"] as? String == "NSPrivacyAccessedAPICategoryUserDefaults"
        })
        let appReasons = Set(try #require(appUserDefaults["NSPrivacyAccessedAPITypeReasons"] as? [String]))
        #expect(appReasons.contains("CA92.1"))
        #expect(appReasons.contains("1C8F.1"))

        let widgetData = try Data(contentsOf: Self.root.appendingPathComponent("ios/Widgets/PrivacyInfo.xcprivacy"))
        let widgetManifest = try #require(try PropertyListSerialization.propertyList(from: widgetData, format: nil) as? [String: Any])
        #expect(widgetManifest["NSPrivacyTracking"] as? Bool == false)
        #expect((widgetManifest["NSPrivacyTrackingDomains"] as? [String])?.isEmpty == true)
        #expect((widgetManifest["NSPrivacyCollectedDataTypes"] as? [[String: Any]])?.isEmpty == true)
        let widgetAccessed = try #require(widgetManifest["NSPrivacyAccessedAPITypes"] as? [[String: Any]])
        let widgetUserDefaults = try #require(widgetAccessed.first {
            $0["NSPrivacyAccessedAPIType"] as? String == "NSPrivacyAccessedAPICategoryUserDefaults"
        })
        let widgetReasons = Set(try #require(widgetUserDefaults["NSPrivacyAccessedAPITypeReasons"] as? [String]))
        #expect(widgetReasons == ["1C8F.1"])

        let pbxproj = try String(contentsOf: Self.root.appendingPathComponent("ios/CJProbeApp.xcodeproj/project.pbxproj"), encoding: .utf8)
        #expect(pbxproj.contains("path = Widgets/PrivacyInfo.xcprivacy;"))
        #expect(pbxproj.contains("000000000000000000000209 = {isa = PBXResourcesBuildPhase; buildActionMask = 2147483647; files = (00000000000000000000020B);"))
    }
}
