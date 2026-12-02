enum LioWakeCopy {
    static let title = (en: "Dot the eyes to wake the lion", zh: "点睛，唤醒 Lio")
    static let greeting = (en: "Hi, I'm Lio.", zh: "你好，我是 Lio")

    static func guidance(_ language: LioLanguage) -> String {
        language.text("In lion dance, a new lion wakes when its eyes are dotted.", "醒狮要点了眼睛才算醒。")
    }

    static func activate(_ language: LioLanguage) -> String {
        language.text("Wake Lio", "唤醒 Lio")
    }

    static func leftEye(_ language: LioLanguage) -> String {
        language.text("Dot the left eye", "点左眼")
    }

    static func rightEye(_ language: LioLanguage) -> String {
        language.text("Dot the right eye", "点右眼")
    }

    static func skip(_ language: LioLanguage) -> String {
        language.text("Skip", "跳过")
    }
}
