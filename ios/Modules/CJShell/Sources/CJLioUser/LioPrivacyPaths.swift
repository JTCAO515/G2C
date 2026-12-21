/// Navigation labels for the controls that the signed-in Lio shell exposes.
public struct LioPrivacyPaths: Sendable {
    let rebuilt: Bool
    let hasAIConsent: Bool
    let memoryConsentEnabled: Bool
    let canDeleteMemory: Bool
    let canDeleteAccount: Bool

    private func settings(_ language: LioLanguage) -> String {
        language.text("Ask Lio → Settings", "「问 Lio」→「设置」")
    }

    private func privacyAndData(_ language: LioLanguage) -> String {
        settings(language) + language.text(" → Privacy and data", "→「隐私与数据」")
    }

    func privacy(_ language: LioLanguage) -> String {
        guard rebuilt else { return language.text("Me → Privacy", "「我的」→「隐私」") }
        let row = if !hasAIConsent {
            language.text(" → Privacy", "→「隐私」")
        } else if memoryConsentEnabled {
            language.text(" → AI and memory", "→「AI 处理与记忆开关」")
        } else {
            language.text(" → AI processing", "→「AI 处理」")
        }
        return privacyAndData(language) + row
    }

    func location(_ language: LioLanguage) -> String {
        guard rebuilt else { return language.text("Me → Location", "「我的 → 位置」") }
        return privacyAndData(language) + language.text(" → Location", "→「位置」")
    }

    package func aiChoices(_ language: LioLanguage) -> String? {
        hasAIConsent ? privacy(language) : nil
    }

    package func locationChoice(_ language: LioLanguage) -> String? {
        LioLocationConsentFeature.enabledInBuild ? location(language) : nil
    }

    public func memoryDeletion(_ language: LioLanguage) -> String? {
        guard canDeleteMemory else { return nil }
        return rebuilt ? language.text("Me → What Lio knows about you", "「我的」→「Lio 对你的了解」")
                       : language.text("Me → My memory", "「我的」→「我的记忆」")
    }

    public func accountDeletion(_ language: LioLanguage) -> String? {
        guard canDeleteAccount else { return nil }
        return settings(language) + language.text(" → Account", "→「账号」")
    }
}

#if os(iOS)
import SwiftUI

extension EnvironmentValues {
    @Entry public internal(set) var lioPrivacyPaths: LioPrivacyPaths?
}
#endif
