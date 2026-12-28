/// Navigation labels for the controls that the signed-in Lio shell exposes.
public struct LioPrivacyPaths: Sendable {
    let rebuilt: Bool
    let hasAIConsent: Bool
    let memoryConsentEnabled: Bool
    let canDeleteMemory: Bool
    let canDeleteAccount: Bool

    private func askLio(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Ask Lio"
        case .chinese: "「问 Lio」"
        case .french: "Demander à Lio"
        case .japanese: "Lio に聞く"
        case .russian: "Спросить Lio"
        case .spanish: "Preguntar a Lio"
        case .korean: "Lio에게 물어보기"
        case .german: "Lio fragen"
        }
    }

    private func join(_ language: LioLanguage, _ parts: [String]) -> String {
        if language == .chinese {
            return parts.joined(separator: "→")
        }
        return parts.joined(separator: " → ")
    }

    private func segment(_ language: LioLanguage, _ text: String) -> String {
        language == .chinese ? "「\(text)」" : text
    }

    private func settings(_ language: LioLanguage) -> String {
        join(language, [askLio(language), segment(language, LioMePagesCopy.settings(language))])
    }

    private func privacyAndData(_ language: LioLanguage) -> String {
        join(language, [settings(language), segment(language, LioMePagesCopy.privacyAndData.value(language))])
    }

    func privacy(_ language: LioLanguage) -> String {
        guard rebuilt else {
            return join(language, [segment(language, LioMePagesCopy.me(language)),
                                   segment(language, LioMePagesCopy.privacy.value(language))])
        }
        let row = if !hasAIConsent {
            LioMePagesCopy.privacy.value(language)
        } else if memoryConsentEnabled {
            LioMePagesCopy.aiAndMemory.value(language)
        } else {
            LioMePagesCopy.aiProcessing.value(language)
        }
        return join(language, [privacyAndData(language), segment(language, row)])
    }

    func location(_ language: LioLanguage) -> String {
        guard rebuilt else {
            if language == .chinese { return "「我的 → 位置」" }
            return join(language, [LioMePagesCopy.me(language), LioMePagesCopy.location.value(language)])
        }
        return join(language, [privacyAndData(language), segment(language, LioMePagesCopy.location.value(language))])
    }

    package func aiChoices(_ language: LioLanguage) -> String? {
        hasAIConsent ? privacy(language) : nil
    }

    package func locationChoice(_ language: LioLanguage) -> String? {
        LioLocationConsentFeature.enabledInBuild ? location(language) : nil
    }

    public func memoryDeletion(_ language: LioLanguage) -> String? {
        guard canDeleteMemory else { return nil }
        if rebuilt {
            switch language {
            case .english: return "Me → What Lio knows about you"
            case .chinese: return "「我的」→「Lio 对你的了解」"
            case .french, .japanese, .russian, .spanish, .korean, .german:
                return join(language, [LioMePagesCopy.me(language), LioMePagesCopy.understandingTitle.value(language)])
            }
        }
        switch language {
        case .english: return "Me → My memory"
        case .chinese: return "「我的」→「我的记忆」"
        case .french: return "Moi → Ma mémoire"
        case .japanese: return "マイページ → 記憶"
        case .russian: return "Профиль → Моя память"
        case .spanish: return "Yo → Mi memoria"
        case .korean: return "내 정보 → 내 기억"
        case .german: return "Ich → Meine Erinnerungen"
        }
    }

    public func accountDeletion(_ language: LioLanguage) -> String? {
        guard canDeleteAccount else { return nil }
        return join(language, [settings(language), segment(language, LioMePagesCopy.account.value(language))])
    }
}

#if os(iOS)
import SwiftUI

extension EnvironmentValues {
    @Entry public internal(set) var lioPrivacyPaths: LioPrivacyPaths?
}
#endif
