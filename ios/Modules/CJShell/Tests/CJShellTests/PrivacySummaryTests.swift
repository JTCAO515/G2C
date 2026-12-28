import Foundation
import Testing
@testable import CJLioUser
@testable import CJShell

/// #1880: the in-app privacy summary matches the Go2China Privacy Policy 1.0 and drops the beta notice's claims that
/// #225 found untrue (old provider, Singapore hosting, email sign-in, 30/30/30/180 days).
struct PrivacySummaryTests {
    private func everything(_ language: ShellLanguage) -> String {
        ([PrivacySummary.title(language), PrivacySummary.operatorLine(language), PrivacySummary.intro(language)]
            + PrivacySummary.paragraphs(language).flatMap { [$0.title, $0.text] }).joined(separator: "\n")
    }

    @Test func namesTheOperatorAndLinksTheFullPolicyInBothLanguages() {
        #expect(PrivacySummary.operatorLine(.english) == "Go2China is operated by Guangzhou Chuangjing Technology Co., Ltd.")
        #expect(PrivacySummary.operatorLine(.chinese) == "Go2China 由广州创竞科技有限公司运营。")
        #expect(PrivacySummary.policyURL == "https://go2china.space/privacy")
        for language in [ShellLanguage.english, .chinese] {
            #expect(PrivacySummary.intro(language).contains(PrivacySummary.policyURL))
        }
        #expect(PrivacySummary.title(.english) == "Privacy summary" && PrivacySummary.title(.chinese) == "隐私摘要")
    }

    @Test func coversTheApprovedPointsInBothLanguages() {
        let ids = PrivacySummary.paragraphs(.english).map(\.id)
        #expect(ids == ["process", "where", "not", "keep", "choices", "adults"])
        #expect(PrivacySummary.paragraphs(.chinese).map(\.id) == ids)
        let english = everything(.english), chinese = everything(.chinese)
        for word in ["invite code", "Hong Kong", "Model Studio", "DeepSeek", "AMap", "DiDi", "VariFlight", "Anthropic", "identifying details", "system prompt", "18", "hello@go2china.space"] {
            #expect(english.contains(word), "\(word)")
        }
        for word in ["邀请码", "中国香港", "阿里云百炼", "DeepSeek", "高德", "滴滴", "飞常准", "Anthropic", "标识信息", "系统弹窗", "18 周岁", "hello@go2china.space"] {
            #expect(chinese.contains(word), "\(word)")
        }
    }

    @Test func policyUpdateNamesTheOptionalFlowsWithoutImplyingPermission() {
        for language in [ShellLanguage.english, .chinese] {
            let summary = everything(language)
            let notice = PrivacySummary.updateNotice(language)
            for word in ["1.8", language.text("Avatars", "头像"), language.text("reminders", "提醒"),
                         language.text("feedback", "反馈"), language.text("route previews", "路线预览"),
                         language.text("muted reminders, even defaults", "静音类别，含默认关闭项")] {
                #expect(notice.contains(word))
            }
            for word in ["1.8", language.text("preset ID", "预设图编号"), language.text("No photo is uploaded", "不上传照片"),
                         language.text("not what Lio used", "不能说明回答用过"),
                         language.text("including defaults", "含默认关闭项"),
                         language.text("even if you clear chat history", "清空聊天不会删除"),
                         language.text("each feedback submission needs your agreement", "每次发送前都征求你的同意"),
                         language.text("both coordinates to Apple Maps", "起点和终点坐标发给 Apple 地图"),
                         language.text("manually selected points", "手动选点"), language.text("Where am I?", "我在哪")] {
                #expect(summary.contains(word))
            }
        }
    }

    @Test func currentPrivacyInstructionsFollowTheAvailableControls() throws {
        for rebuilt in [false, true] {
            for ai in [false, true] {
                let paths = LioPrivacyPaths(rebuilt: rebuilt, hasAIConsent: ai, memoryConsentEnabled: true,
                                            canDeleteMemory: false, canDeleteAccount: false)
                for language in [ShellLanguage.english, .chinese] {
                    let lio: LioLanguage = language == .english ? .english : .chinese
                    let choices = try #require(PrivacySummary.paragraphs(language, lioPaths: paths)
                        .first { $0.id == "choices" }?.text)
                    #expect(choices.contains(paths.privacy(lio)) == ai)
                    #expect(choices.contains(paths.location(lio)) == LioLocationConsentFeature.enabledInBuild)
                }
            }
        }
    }

    /// #2946: policy 1.5 says what stays only on the phone, and the one exception (taxi back to the hotel).
    @Test func saysWhatStaysOnlyOnThePhoneInBothLanguages() {
        let english = PrivacySummary.paragraphs(.english).first { $0.id == "process" }?.text ?? ""
        let chinese = PrivacySummary.paragraphs(.chinese).first { $0.id == "process" }?.text ?? ""
        for word in ["show cards", "medical card", "back-to-hotel card", "stays only on this phone",
                     "not uploaded", "sent as the destination"] {
            #expect(english.contains(word), "\(word)")
        }
        for word in ["出示卡", "医疗卡", "回酒店卡", "只存在这台手机上", "不上传", "作为目的地发出"] {
            #expect(chinese.contains(word), "\(word)")
        }
    }

    /// #3017: policy 1.6 sections 3 and 7. The summary names the sign-in methods and what may happen after the beta,
    /// and does not say that registration is open, which only the server decides.
    @Test func saysHowToSignInAndWhatMayHappenAfterTheBeta() {
        func text(_ id: String, _ language: ShellLanguage) -> String {
            PrivacySummary.paragraphs(language).first { $0.id == id }?.text ?? ""
        }
        #expect(text("process", .english).hasPrefix("You sign in with an invite code, or with Apple, Google or your email,"))
        #expect(text("process", .chinese).hasPrefix("你用邀请码，或用 Apple、Google、邮箱登录，"))
        for word in ["After the beta ends (31 December 2026), we may delete all accounts and their data",
                     "a notice in the app and on go2china.space, at least 7 days in advance"] {
            #expect(text("keep", .english).contains(word), "\(word)")
        }
        for word in ["内测期（到 2026 年 12 月 31 日）结束后，我们可能删除全部账号及其数据",
                     "在 App 里和官网 go2china.space 发公告通知，至少提前 7 天"] {
            #expect(text("keep", .chinese).contains(word), "\(word)")
        }
        for language in [ShellLanguage.english, .chinese] {
            #expect(!everything(language).contains("不需要邀请码"))
            #expect(!everything(language).contains("without an invite code"))
        }
    }

    /// #2672: policy 1.7 section 3, the setup profile.
    @Test func saysWhatTheSetupProfileIsInBothLanguages() {
        let english = PrivacySummary.paragraphs(.english).first { $0.id == "process" }?.text ?? ""
        let chinese = PrivacySummary.paragraphs(.chinese).first { $0.id == "process" }?.text ?? ""
        for word in ["what to call you", "birth year and month", "only if you tick it", "view, change and delete",
                     "not sent to AI models"] {
            #expect(english.contains(word), "\(word)")
        }
        for word in ["称呼和出生年月", "只有你勾选了才保存", "查看、修改和删除", "还不会发给 AI 模型"] {
            #expect(chinese.contains(word), "\(word)")
        }
    }

    @Test func dropsTheBetaNoticeClaimsFoundUntrue() throws {
        let file = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Sources/CJShell/PublicInformation.swift")
        let source = try String(contentsOf: file, encoding: .utf8)
        for claim in ["Context Jump", "Singapore", "新加坡", "email service for sign-in", "登录验证的邮件服务",
                      "within a further 30 days", "up to 180 days", "最多保留 180 天", "Privacy notice (beta)", "隐私说明（内测版）"] {
            #expect(!source.contains(claim), "\(claim)")
        }
        for language in [ShellLanguage.english, .chinese] {
            #expect(!everything(language).localizedStandardContains("separate consent"), "the in-app location consent is off in build 58")
            #expect(!everything(language).contains("单独同意"))
        }
    }

    @Test func lioChoicesFollowBothShellsAndOmitUnavailableControls() throws {
        for rebuilt in [false, true] {
            for (memoryAvailable, accountAvailable) in [(false, false), (false, true), (true, false), (true, true)] {
                let paths = LioPrivacyPaths(rebuilt: rebuilt, hasAIConsent: true, memoryConsentEnabled: true,
                                            canDeleteMemory: memoryAvailable, canDeleteAccount: accountAvailable)
                for language in [ShellLanguage.english, .chinese] {
                    let original = PrivacySummary.paragraphs(language)
                    let shown = PrivacySummary.paragraphs(language, lioPaths: paths)
                    #expect(original.map(\.id) == shown.map(\.id))
                    #expect(original.map(\.title) == shown.map(\.title))
                    #expect(original.filter { $0.id != "choices" }.map(\.text) ==
                            shown.filter { $0.id != "choices" }.map(\.text))
                    let choices = try #require(shown.first { $0.id == "choices" }?.text)
                    let account = language.text("Ask Lio → Settings → Account", "「问 Lio」→「设置」→「账号」")
                    let memory = rebuilt ? language.text("Me → What Lio knows about you", "「我的」→「Lio 对你的了解」")
                                         : language.text("Me → My memory", "「我的」→「我的记忆」")
                    #expect(choices.contains(account) == accountAvailable)
                    #expect(choices.contains(memory) == memoryAvailable)
                    #expect(choices.contains(language.text("system Settings", "系统设置")))
                    #expect(choices.contains("hello@go2china.space"))
                }
            }
        }
    }

    @Test func privacySummaryChoicesDoNotLeakEnglishNavigationPathsInFiveNewLanguages() throws {
        let paths = LioPrivacyPaths(
            rebuilt: true,
            hasAIConsent: true,
            memoryConsentEnabled: true,
            canDeleteMemory: true,
            canDeleteAccount: true
        )
        let fiveNew: [ShellLanguage] = [.french, .japanese, .russian, .spanish, .korean]
        for language in fiveNew {
            let choices = try #require(
                PrivacySummary.paragraphs(language, lioPaths: paths).first { $0.id == "choices" }?.text
            )
            #expect(!choices.contains("Ask Lio → Settings"), "\(language.rawValue) leaked EN settings path: \(choices)")
            #expect(!choices.contains("Privacy and data"), "\(language.rawValue) leaked EN privacy path: \(choices)")
            #expect(!choices.contains("What Lio knows about you"), "\(language.rawValue) leaked EN memory path: \(choices)")
            #expect(!choices.contains("→ Account"), "\(language.rawValue) leaked EN account path: \(choices)")
            #expect(choices.contains("hello@go2china.space"))
        }
    }
}
