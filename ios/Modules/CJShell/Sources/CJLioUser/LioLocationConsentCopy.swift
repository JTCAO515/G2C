import Foundation

/// #1748 (W4-4): what the traveller reads before choosing to use location. Wording approved by the coordinator
/// under JT's pre-authorisation (2026-11-26).
enum LioLocationConsentCopy {
    struct Point: Identifiable {
        let id: String
        let symbol: String
        let title: String
        let text: String
    }

    static func title(_ language: LioLanguage) -> String { language.text("Use your location?", "使用你的位置？") }

    /// #2353: the "Where am I?" wording is shown only in builds where that feature is on, so the copy never names a
    /// feature the traveller cannot see. The wording is the coordinator's draft of 2026-12-03 on the ticket.
    static func points(_ language: LioLanguage,
                       whereAmI: Bool = LioLocalAddressFeature.enabledInBuild,
                       paths: LioPrivacyPaths? = nil) -> [Point] {
        let path = paths?.location(language) ?? language.text("Me → Location", "「我的 → 位置」")
        return [
            Point(id: "purpose", symbol: "mappin.and.ellipse", title: language.text("What for", "用途"),
                  text: whereAmI
                  ? language.text("To set your taxi pickup point, find places near you and show your current address in Chinese (“Where Am I?”).",
                                  "用于设置打车起点、查找附近的地点、显示你所在位置的中文地址（「我在哪」）。")
                  : language.text("To set your taxi pickup point and find places near you.",
                                  "用于设置打车起点、查找附近的地点。")),
            Point(id: "when", symbol: "clock", title: language.text("When", "何时"),
                  text: language.text("Only when you use these, while the app is open. Never in the background.",
                                      whereAmI ? "只在你使用这些功能、App 打开期间使用，不在后台使用。"
                                               : "只在你使用这两项、App 打开期间使用，不在后台使用。")),
            Point(id: "where", symbol: "arrow.up.forward.app", title: language.text("Where it goes", "去向"),
                  text: whereAmI
                  ? language.text("Your precise location is sent to our service in Hong Kong. For Taxi it is passed to DiDi; for Nearby and “Where Am I?” it is reduced to about 100 m before it goes to Amap.",
                                  "精确位置会发送到我们在香港的服务。打车时转给滴滴；查找附近和「我在哪」时，先降到约 100 米的精度再发给高德。")
                  : language.text("Your precise location is sent to our service in Hong Kong. For Taxi it is passed to DiDi; for Nearby it is reduced to about 100 m before it goes to Amap.",
                                  "精确位置会发送到我们在香港的服务。打车时转给滴滴；查找附近时，先降到约 100 米的精度再发给高德。")),
            Point(id: "keep", symbol: "tray", title: language.text("What is kept", "留存"),
                  text: language.text("We don't keep your location with your account. Amap and DiDi handle it under their own privacy policies.",
                                      "我们不会把你的位置和账号一起保存。高德和滴滴按各自的隐私政策处理。")),
            Point(id: "change", symbol: "switch.2", title: language.text("Change your mind", "撤回"),
                  text: language.text("Turn this off anytime in \(path), or in iOS Settings.",
                                      "可随时在\(path)或系统设置中关闭。")),
            Point(id: "without", symbol: "keyboard", title: language.text("Without it", "不同意"),
                  text: language.text("You can type a place instead; everything else still works.",
                                      "不同意也可以手动输入地点，其他功能不受影响。")),
        ]
    }

    static func allow(_ language: LioLanguage) -> String { language.text("Allow location", "允许使用位置") }
    static func decline(_ language: LioLanguage) -> String { language.text("Not now, I'll type a place", "暂不，我手动输入") }
    static func useMyLocation(_ language: LioLanguage) -> String { language.text("Use my location", "使用我的位置") }

    /// Me → Location, explaining the current choice (#2353: names "Where Am I?" only when the feature is on).
    static func settingsDetail(_ language: LioLanguage, allowed: Bool,
                               whereAmI: Bool = LioLocalAddressFeature.enabledInBuild) -> String {
        switch (allowed, whereAmI) {
        case (true, true):
            language.text("Taxi, Nearby and “Where Am I?” can use your location while the app is open.",
                          "打车、附近和「我在哪」可以在 App 打开期间使用你的位置。")
        case (true, false):
            language.text("Taxi and Nearby can use your location while the app is open.",
                          "打车和附近可以在 App 打开期间使用你的位置。")
        case (false, true):
            language.text("Taxi, Nearby and “Where Am I?” ask before using your location. For Taxi and Nearby you can type a place instead.",
                          "打车、附近和「我在哪」使用位置前会先问你。打车和附近也可以手动输入地点。")
        case (false, false):
            language.text("Taxi and Nearby ask before using your location. You can type a place instead.",
                          "打车和附近会先询问再使用位置，也可以手动输入地点。")
        }
    }

    /// The Me row's short state when location is on.
    static func meRowOn(_ language: LioLanguage, whereAmI: Bool = LioLocalAddressFeature.enabledInBuild) -> String {
        whereAmI ? language.text("On for Taxi, Nearby and Where Am I?", "打车、附近和「我在哪」可使用")
                 : language.text("On for Taxi and Nearby", "打车和附近可使用")
    }
}
