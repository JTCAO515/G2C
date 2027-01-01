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
        for word in ["Apple, Google or your email", "Hong Kong", "Model Studio", "Beijing", "AMap", "DiDi", "VariFlight", "system prompt", "18", "admin@go2china.space"] {
            #expect(english.contains(word), "\(word)")
        }
        for word in ["Apple、Google 或邮箱", "中国香港", "阿里云百炼", "北京", "高德", "滴滴", "飞常准", "系统弹窗", "18 周岁", "admin@go2china.space"] {
            #expect(chinese.contains(word), "\(word)")
        }
        for language in ShellLanguage.allCases {
            let text = everything(language)
            #expect(!text.localizedStandardContains("DeepSeek"), "\(language.bcp47) still contains DeepSeek")
            for unexpectedSingapore in ["Singapore", "新加坡", "Singapour", "シンガポール", "Сингапур", "Singapur", "싱가포르"] {
                #expect(!text.contains(unexpectedSingapore), "\(language.bcp47) default BJ summary leaked \(unexpectedSingapore)")
            }
        }
    }

    @Test func supportsBothSingaporeAndBeijingRegionsInAll8LanguagesWithoutDeepSeek() throws {
        let singaporeMarkers: [ShellLanguage: String] = [
            .english: "Singapore", .chinese: "新加坡", .french: "Singapour", .japanese: "シンガポール",
            .russian: "Сингапур", .spanish: "Singapur", .korean: "싱가포르", .german: "Singapur",
        ]
        let beijingMarkers: [ShellLanguage: String] = [
            .english: "Beijing", .chinese: "北京", .french: "Pékin", .japanese: "北京",
            .russian: "Пекин", .spanish: "Pekín", .korean: "베이징", .german: "Peking",
        ]
        for language in ShellLanguage.allCases {
            let sgWhere = try #require(PrivacySummary.paragraphs(language, aiRegion: .singaporeInternational).first { $0.id == "where" }?.text)
            let bjWhere = try #require(PrivacySummary.paragraphs(language, aiRegion: .beijing).first { $0.id == "where" }?.text)
            #expect(!sgWhere.localizedStandardContains("DeepSeek"))
            #expect(!bjWhere.localizedStandardContains("DeepSeek"))
            #expect(sgWhere.contains(singaporeMarkers[language]!))
            #expect(!sgWhere.contains(beijingMarkers[language]!))
            #expect(bjWhere.contains(beijingMarkers[language]!))
            #expect(!bjWhere.contains(singaporeMarkers[language]!))
        }
    }

    @Test func policyUpdateNamesTheOptionalFlowsWithoutImplyingPermission() {
        for language in [ShellLanguage.english, .chinese] {
            let summary = everything(language)
            let notice = PrivacySummary.updateNotice(language)
            for word in ["2.0", "admin@go2china.space", language.text("App Store v1.0", "App Store v1.0"),
                         language.text("muted reminder categories", "静音提醒类别")] {
                #expect(notice.contains(word), "\(word)")
            }
            for word in ["2.0", language.text("preset ID", "预设图编号"), language.text("No photo is uploaded", "不上传照片"),
                         language.text("not what Lio used", "不能说明回答用过"),
                         language.text("including defaults", "含默认关闭项"),
                         language.text("even if you clear chat history", "清空聊天不会删除"),
                         language.text("each feedback submission needs your agreement", "每次发送前都征求你的同意"),
                         language.text("both coordinates to Apple Maps", "起点和终点坐标发给 Apple 地图"),
                         language.text("manually selected points", "手动选点"), language.text("Where am I?", "我在哪")] {
                #expect(summary.contains(word), "\(word)")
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

    /// Policy 2.0 sections 3 and 7: formal sign-in methods and zero stale TestFlight end-of-beta deletion copy.
    @Test func saysHowToSignInAndOmitsStaleBetaEndDate() {
        func text(_ id: String, _ language: ShellLanguage) -> String {
            PrivacySummary.paragraphs(language).first { $0.id == id }?.text ?? ""
        }
        #expect(text("process", .english).hasPrefix("You sign in with Apple, Google or your email,"))
        #expect(text("process", .chinese).hasPrefix("你用 Apple、Google 或邮箱登录，"))
        #expect(!text("keep", .english).contains("31 December 2026"))
        #expect(!text("keep", .chinese).contains("2026 年 12 月 31 日"))
        #expect(text("keep", .english).contains("7 calendar days"))
        #expect(text("keep", .chinese).contains("7 个自然日"))
        for language in [ShellLanguage.english, .chinese] {
            #expect(!everything(language).contains("不需要邀请码"))
            #expect(!everything(language).contains("without an invite code"))
            #expect(!everything(language).contains("Anthropic"))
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
                    #expect(choices.contains("admin@go2china.space"))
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
        let sixNew: [ShellLanguage] = [.french, .japanese, .russian, .spanish, .korean, .german]
        for language in sixNew {
            let choices = try #require(
                PrivacySummary.paragraphs(language, lioPaths: paths).first { $0.id == "choices" }?.text
            )
            #expect(!choices.contains("Ask Lio → Settings"), "\(language.rawValue) leaked EN settings path: \(choices)")
            #expect(!choices.contains("Privacy and data"), "\(language.rawValue) leaked EN privacy path: \(choices)")
            #expect(!choices.contains("What Lio knows about you"), "\(language.rawValue) leaked EN memory path: \(choices)")
            #expect(!choices.contains("→ Account"), "\(language.rawValue) leaked EN account path: \(choices)")
            #expect(choices.contains("admin@go2china.space"))
        }
    }
}
