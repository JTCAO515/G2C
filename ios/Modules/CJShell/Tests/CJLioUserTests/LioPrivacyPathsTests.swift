import Foundation
import Testing
@testable import CJLioUser

struct LioPrivacyPathsTests {
    private func paths(rebuilt: Bool, ai: Bool = true, memory: Bool = false) -> LioPrivacyPaths {
        LioPrivacyPaths(rebuilt: rebuilt, hasAIConsent: ai, memoryConsentEnabled: memory,
                        canDeleteMemory: true, canDeleteAccount: true)
    }

    @Test func aiAndSamplingNameThePrivacyRowActuallyShown() {
        let legacy = paths(rebuilt: false)
        let ai = paths(rebuilt: true)
        let memory = paths(rebuilt: true, memory: true)
        let samplingOnly = paths(rebuilt: true, ai: false, memory: true)
        let pairs: [(LioPrivacyPaths, String, String)] = [
            (legacy, "Me → Privacy", "「我的」→「隐私」"),
            (ai, "Ask Lio → Settings → Privacy and data → AI processing", "「问 Lio」→「设置」→「隐私与数据」→「AI 处理」"),
            (memory, "Ask Lio → Settings → Privacy and data → AI and memory", "「问 Lio」→「设置」→「隐私与数据」→「AI 处理与记忆开关」"),
            (samplingOnly, "Ask Lio → Settings → Privacy and data → Privacy", "「问 Lio」→「设置」→「隐私与数据」→「隐私」")
        ]
        for (paths, en, zh) in pairs {
            for (language, expected) in [(LioLanguage.english, en), (.chinese, zh)] {
                let old = language == .english ? "Me → Privacy" : "「我的」→「隐私」"
                #expect(paths.privacy(language) == expected)
                #expect(LioConsentCopy.aiOff(language, paths: paths) ==
                        LioConsentCopy.aiOff(language).replacingOccurrences(of: old, with: expected))
                #expect(LioChatReviewConsentCopy.lines(language, paths: paths) ==
                        LioChatReviewConsentCopy.lines(language).map { $0.replacingOccurrences(of: old, with: expected) })
            }
        }
    }

    @Test func locationChangesOnlyTheInAppWithdrawalPath() {
        let legacy = paths(rebuilt: false)
        let current = paths(rebuilt: true)
        for (language, expected) in [
            (LioLanguage.english, "Turn this off anytime in Ask Lio → Settings → Privacy and data → Location, or in iOS Settings."),
            (.chinese, "可随时在「问 Lio」→「设置」→「隐私与数据」→「位置」或系统设置中关闭。")
        ] {
            for whereAmI in [false, true] {
                let original = LioLocationConsentCopy.points(language, whereAmI: whereAmI)
                let old = LioLocationConsentCopy.points(language, whereAmI: whereAmI, paths: legacy)
                let new = LioLocationConsentCopy.points(language, whereAmI: whereAmI, paths: current)
                #expect(old.map(\.text) == original.map(\.text))
                #expect(new.map(\.id) == original.map(\.id))
                #expect(new.map(\.text) == original.map { $0.id == "change" ? expected : $0.text })
            }
        }
    }

    @Test func memoryNoticeChangesOnlyWhereToTurnOffSuggestions() {
        for rebuilt in [false, true] {
            let runtime = paths(rebuilt: rebuilt, memory: true)
            for language in [LioLanguage.english, .chinese] {
                let legacy = language == .english ? "turn this off under Me." : "或在「我的」里关闭。"
                let path = runtime.privacy(language)
                let expected = language == .english ? "turn this off under \(path)." : "或在\(path)里关闭。"
                #expect(LioMemoryConsentCopy.detailsText(language, paths: runtime) ==
                        LioMemoryConsentCopy.detailsText(language).replacingOccurrences(of: legacy, with: expected))
                let offDetail = LioMemoryConsentCopy.settingOffDetail(language)
                #expect(offDetail.contains(language == .english ? "in Me." : "在「我的」里"))
            }
        }
    }
}
