enum LioArrivalInviteCopy {
    static let heading = "ARRIVAL CARD · 入境卡"
    static let seal = (zh: "准入", en: "ADMIT ONE")

    static func title(_ language: LioLanguage) -> String {
        language.text("Invite a friend", "邀请朋友")
    }

    static func greeting(_ language: LioLanguage) -> String {
        language.text("You're invited to China, with Lio.", "和 Lio 一起来中国吧。")
    }

    static func code(_ language: LioLanguage) -> String {
        language.text("Invitation code", "邀请码")
    }

    static func paste(_ language: LioLanguage) -> String {
        language.text("Paste your invitation code", "粘贴你收到的邀请码")
    }

    static func preview(_ language: LioLanguage) -> String {
        language.text("Arrival card preview", "入境卡预览")
    }

    static func share(_ language: LioLanguage) -> String {
        language.text("Share", "分享")
    }

    static func failure(_ language: LioLanguage) -> String {
        language.text("Couldn’t make the arrival card.", "暂时无法生成入境卡。")
    }
}
