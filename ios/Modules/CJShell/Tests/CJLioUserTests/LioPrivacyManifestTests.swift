import Foundation
import Testing

/// 总控 1063: the App's privacy manifest matches what it collects: formal sign-in gives an email address; the
/// TestFlight build has no way to send feedback (answer feedback is switched off), so no customer support data is
/// declared while that switch is off.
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

    /// 总控 1072: the manifest carries the same data types and purposes as the App Store labels
    /// (coord note appstore-privacy-labels-1210), all linked, none used for tracking.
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
        let expected = ["PreciseLocation": app, "UserID": app, "DeviceID": app, "EmailAddress": app,
                        "PhotosorVideos": app, "AudioData": app, "SearchHistory": app, "OtherUsageData": app,
                        "OtherDiagnosticData": app,
                        "OtherUserContent": ["AppFunctionality", "ProductPersonalization"]]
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
}
