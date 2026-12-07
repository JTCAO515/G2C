import Foundation

/// #1796 Face-to-face translation: two people share one phone and take turns. Each turn is spoken in one language and
/// shown, and read aloud, in the other. This file touches neither the network nor the disk; the conversation lives in
/// memory for as long as the page is open. The page itself sends each recording through the Translation tool's relay
/// and, as that tool does, keeps the recent translations (at most 20) in its history on this phone; "Clear" here
/// empties the conversation on screen, and the history is cleared in the Translation tool.
enum LioFaceToFaceSide: Hashable, Sendable {
    case me, other

    var opposite: Self { self == .me ? .other : .me }
}

struct LioFaceToFaceTurn: Identifiable, Equatable, Sendable {
    let id: UUID
    let speaker: LioFaceToFaceSide
    /// What was said, as heard.
    let original: String
    /// The same, in the other person's language.
    let translated: String

    /// The turn in `side`'s own language: its words when that side spoke, the translation when the other did.
    func text(for side: LioFaceToFaceSide) -> String {
        side == speaker ? original : translated
    }
}

struct LioFaceToFaceConversation: Equatable, Sendable {
    /// Only the latest turns are kept: a long chat never grows without bound.
    static let maximumTurns = 40

    private(set) var turns: [LioFaceToFaceTurn] = []
    /// The language the person holding the phone speaks. The other person speaks the other one.
    private(set) var meLanguage: LioTranslationLanguage

    init(meLanguage: LioTranslationLanguage) {
        self.meLanguage = meLanguage
    }

    /// The traveller speaks the app's language; the person across speaks the other of the two.
    init(appLanguage: LioLanguage) {
        self.init(meLanguage: appLanguage == .chinese ? .chinese : .english)
    }

    func language(of side: LioFaceToFaceSide) -> LioTranslationLanguage {
        side == .me ? meLanguage : Self.counterpart(of: meLanguage)
    }

    /// What a turn by `speaker` is translated from and into.
    func route(for speaker: LioFaceToFaceSide) -> (source: LioTranslationLanguage, target: LioTranslationLanguage) {
        (language(of: speaker), language(of: speaker.opposite))
    }

    var latest: LioFaceToFaceTurn? { turns.last }

    @discardableResult
    mutating func add(speaker: LioFaceToFaceSide, original: String, translated: String) -> LioFaceToFaceTurn {
        let turn = LioFaceToFaceTurn(id: UUID(), speaker: speaker, original: original, translated: translated)
        turns.append(turn)
        if turns.count > Self.maximumTurns { turns.removeFirst(turns.count - Self.maximumTurns) }
        return turn
    }

    /// Swaps who speaks which language. The turns so far are cleared: they would no longer read the right way round.
    mutating func swapLanguages() {
        meLanguage = Self.counterpart(of: meLanguage)
        turns.removeAll()
    }

    mutating func clear() { turns.removeAll() }

    static func counterpart(of language: LioTranslationLanguage) -> LioTranslationLanguage {
        language == .english ? .chinese : .english
    }
}

enum LioFaceToFaceCopy {
    static func title(_ language: LioLanguage) -> String { language.text("Face to Face", "面对面翻译") }

    static func summary(_ language: LioLanguage) -> String {
        language.text("Take turns; each hears their own language", "轮流说话，各听各的语言")
    }

    /// Shown on a side's talk button.
    static func holdToTalk(_ spoken: LioTranslationLanguage, _ language: LioLanguage) -> String {
        switch spoken {
        case .english: language.text("Hold to speak English", "按住说英文")
        case .chinese: language.text("Hold to speak Chinese", "按住说中文")
        }
    }

    /// The same, in the words of the language that side speaks, so the person across can read their own button.
    static func holdToTalkInOwnLanguage(_ spoken: LioTranslationLanguage) -> String {
        switch spoken {
        case .english: "Hold to speak"
        case .chinese: "按住说话"
        }
    }

    static func languageName(_ spoken: LioTranslationLanguage, _ language: LioLanguage) -> String {
        switch spoken {
        case .english: language.text("English", "英文")
        case .chinese: language.text("Chinese", "中文")
        }
    }

    /// The hint in the traveller's own panel, in the app's language.
    static func waitingForYou(_ language: LioLanguage, spoken: LioTranslationLanguage) -> String {
        language.text("Hold the button and speak \(languageName(spoken, .english)). The other person’s words appear here.",
                      "按住按钮说\(languageName(spoken, .chinese))，对方的话会显示在这里。")
    }

    static func listen(_ spoken: LioTranslationLanguage) -> String {
        spoken == .chinese ? "朗读" : "Listen"
    }

    static func translating(_ language: LioLanguage) -> String {
        language.text("Translating…", "正在翻译…")
    }

    static func waiting(_ spoken: LioTranslationLanguage) -> String {
        switch spoken {
        case .english: "Hold the button and speak. The other person’s words appear here."
        case .chinese: "按住按钮说话，对方的话会显示在这里。"
        }
    }

    static func problem(_ failure: LioTranslationFailure, _ language: LioLanguage) -> String {
        switch failure {
        case .signInRequired:
            language.text("Sign in again to use online translation.", "请重新登录后使用在线翻译。")
        case .accessDenied:
            language.text("Online translation isn’t available for this account.", "此账号暂未开通在线翻译。")
        case .alreadyAccepted:
            language.text("This translation was already sent.", "这次翻译已发送。")
        case .noRecognizedText:
            language.text("Didn't catch that. Please try again.", "没有听清，请再说一遍")
        case .invalidRecording:
            language.text("Couldn’t use this recording. Try recording again.", "无法使用这段录音，请重新录制。")
        case .service, .unreadableImage, .tooLong:
            language.text("Translation is temporarily unavailable. Try again.", "翻译暂时不可用，请重试。")
        case .network:
            language.text("You're offline. Connect to the internet to translate.", "网络不可用，翻译需要联网。")
        case .quota:
            language.text("Translation limit reached. Try again later.", "翻译额度已用完，请稍后重试。")
        case .timedOut:
            language.text("Translation timed out. Try again.", "翻译超时，请重试。")
        }
    }
}

/// #1796: the registry's switch for the tool. Off unless the build says YES.
enum LioFaceToFaceFeature {
    static let infoKey = "G2CFaceToFaceEnabled"
}
