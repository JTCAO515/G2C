import Testing
@testable import CJLioUser

/// #2353: "Where Am I?" shares the location read and the in-app choice with Taxi and Nearby. When that feature is on,
/// the choice and Me → Location name it in both languages; while it is off they keep naming Taxi and Nearby only.
struct LioLocationCopyTests {
    private func texts(_ language: LioLanguage, whereAmI: Bool) -> [String: String] {
        Dictionary(uniqueKeysWithValues: LioLocationConsentCopy.points(language, whereAmI: whereAmI).map { ($0.id, $0.text) })
    }

    @Test func choiceNamesWhereAmIOnlyWhenTheFeatureIsOn() {
        let en = texts(.english, whereAmI: true), zh = texts(.chinese, whereAmI: true)
        #expect(en["purpose"]?.contains("“Where Am I?”") == true && en["purpose"]?.contains("address in Chinese") == true)
        #expect(zh["purpose"]?.contains("「我在哪」") == true && zh["purpose"]?.contains("中文地址") == true)
        #expect(en["where"]?.contains("for Nearby and “Where Am I?” it is reduced to about 100 m") == true)
        #expect(zh["where"]?.contains("查找附近和「我在哪」时，先降到约 100 米") == true)
        #expect(zh["when"] == "只在你使用这些功能、App 打开期间使用，不在后台使用。")
        for (key, value) in texts(.english, whereAmI: false) { #expect(!value.contains("Where Am I"), "\(key)") }
        for (key, value) in texts(.chinese, whereAmI: false) { #expect(!value.contains("我在哪"), "\(key)") }
        #expect(texts(.chinese, whereAmI: false)["when"] == "只在你使用这两项、App 打开期间使用，不在后台使用。")
        // The other three points read the same either way.
        for key in ["keep", "change", "without"] {
            #expect(texts(.english, whereAmI: true)[key] == texts(.english, whereAmI: false)[key])
            #expect(texts(.chinese, whereAmI: true)[key] == texts(.chinese, whereAmI: false)[key])
        }
    }

    @Test func settingsPageAndMeRowFollowTheSameRule() {
        for allowed in [true, false] {
            #expect(LioLocationConsentCopy.settingsDetail(.english, allowed: allowed, whereAmI: true).contains("“Where Am I?”"))
            #expect(LioLocationConsentCopy.settingsDetail(.chinese, allowed: allowed, whereAmI: true).contains("「我在哪」"))
            #expect(!LioLocationConsentCopy.settingsDetail(.english, allowed: allowed, whereAmI: false).contains("Where Am I"))
            #expect(!LioLocationConsentCopy.settingsDetail(.chinese, allowed: allowed, whereAmI: false).contains("我在哪"))
        }
        #expect(LioLocationConsentCopy.settingsDetail(.chinese, allowed: false, whereAmI: true)
                == "打车、附近和「我在哪」使用位置前会先问你。打车和附近也可以手动输入地点。")
        #expect(LioLocationConsentCopy.meRowOn(.chinese, whereAmI: true) == "打车、附近和「我在哪」可使用")
        #expect(LioLocationConsentCopy.meRowOn(.chinese, whereAmI: false) == "打车和附近可使用")
        #expect(!LioLocalAddressFeature.enabledInBuild, "the test bundle sets no flag, so the default copy is unchanged")
    }
}
