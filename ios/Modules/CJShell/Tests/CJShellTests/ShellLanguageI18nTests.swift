@testable import CJLioUser
import Foundation
import Testing
@testable import CJShell

struct ShellLanguageI18nTests {
    private let newLanguages: [ShellLanguage] = [.french, .japanese, .russian, .spanish, .korean]
    private let allLanguages = ShellLanguage.allCases

    @Test func memoryCategoriesAndCopyCoverAllSevenLanguages() throws {
        let stamp = try #require(ISO8601DateFormatter().date(from: "2026-11-27T10:30:00Z"))
        let zone = try #require(TimeZone(identifier: "Asia/Shanghai"))

        for language in allLanguages {
            for category in LioMemoryCategory.allCases {
                #expect(!category.title(language).isEmpty, "\(language.bcp47): \(category.rawValue)")
            }
            let values = [
                LioMemoryCopy.pageTitle(language),
                LioMemoryCopy.pageDescription(language),
                LioMemoryCopy.usageNote(language),
                LioMemoryCopy.emptyTitle(language),
                LioMemoryCopy.emptyDescription(language),
                LioMemoryCopy.remembersHeading(language),
                LioMemoryCopy.remembers(language),
                LioMemoryCopy.examplesHeading(language),
                LioMemoryCopy.examplesTip(language),
                LioMemoryCopy.sourceText(longTerm: true, language: language),
                LioMemoryCopy.sourceText(longTerm: false, language: language),
                LioMemoryCopy.summary(recordedAt: stamp, longTerm: true, language: language, timeZone: zone),
            ]
            #expect(values.allSatisfy { !$0.isEmpty }, "\(language.bcp47)")
        }

        // Non-EN/ZH languages must not fall back to Chinese locale dates or Chinese titles.
        let zhSaved = LioMemoryCopy.savedOn(stamp, language: .chinese, timeZone: zone)
        for language in newLanguages {
            #expect(LioMemoryCopy.pageTitle(language) != LioMemoryCopy.pageTitle(.chinese))
            #expect(LioMemoryCopy.pageTitle(language) != LioMemoryCopy.pageTitle(.english))
            let saved = LioMemoryCopy.savedOn(stamp, language: language, timeZone: zone)
            #expect(saved != zhSaved, "\(language.bcp47)")
            #expect(saved.contains("2026"), "\(language.bcp47): \(saved)")
        }
    }

    @Test func publicInformationCoversAllSevenLanguages() {
        for language in allLanguages {
            let values = [
                ShellBetaInformation.plans(language),
                ShellContact.support.title(language),
                ShellPublicInfoCopy.plansHeading(language),
                ShellPublicInfoCopy.mailHint(language),
                ShellPublicInfoCopy.mailUnavailable(language),
                ShellPublicInfoCopy.supportIntro(language),
                ShellPublicInfoCopy.supportSection(language),
                ShellPublicInfoCopy.help(language),
                ShellPublicInfoCopy.support(language),
                ShellPublicInfoCopy.amapSection(language),
                ShellPublicInfoCopy.amapDetail(language),
                ShellPublicInfoCopy.amapPolicy(language),
            ]
            #expect(values.allSatisfy { !$0.isEmpty }, "\(language.bcp47)")
        }
        for language in newLanguages {
            #expect(ShellBetaInformation.plans(language) != ShellBetaInformation.plans(.english))
            #expect(ShellBetaInformation.plans(language) != ShellBetaInformation.plans(.chinese))
            #expect(ShellContact.support.title(language) != ShellContact.support.title(.english))
        }
    }

    @Test func privacySummaryCoversAllSevenLanguagesWithoutChineseMisFallback() throws {
        let expectedIDs = ["process", "where", "not", "keep", "choices", "adults"]
        let paths = LioPrivacyPaths(rebuilt: true, hasAIConsent: true, memoryConsentEnabled: true,
                                    canDeleteMemory: true, canDeleteAccount: true)

        for language in allLanguages {
            let paragraphs = PrivacySummary.paragraphs(language)
            #expect(paragraphs.map(\.id) == expectedIDs, "\(language.bcp47)")
            let allText = ([PrivacySummary.title(language), PrivacySummary.updateNotice(language),
                            PrivacySummary.operatorLine(language), PrivacySummary.intro(language)]
                           + paragraphs.flatMap { [$0.title, $0.text] }).joined(separator: "\n")
            for required in ["2.0", "go2china.space/privacy", "30", "7", "18",
                             "admin@go2china.space"] {
                #expect(allText.contains(required), "\(language.bcp47) missing \(required)")
            }
            #expect(!allText.localizedStandardContains("DeepSeek"), "\(language.bcp47) must not mention DeepSeek")
            let providers = language == .chinese
                ? ["阿里云", "阿里云百炼", "高德", "滴滴", "飞常准"]
                : ["Alibaba Cloud", "Model Studio", "AMap", "DiDi", "VariFlight"]
            for provider in providers {
                #expect(allText.contains(provider), "\(language.bcp47) missing \(provider)")
            }
            let choicesWithPaths = try #require(PrivacySummary.paragraphs(language, lioPaths: paths)
                .first { $0.id == "choices" }?.text)
            #expect(!choicesWithPaths.isEmpty)
        }

        for language in newLanguages {
            #expect(PrivacySummary.title(language) != PrivacySummary.title(.english))
            #expect(PrivacySummary.title(language) != PrivacySummary.title(.chinese))
            let choices = try #require(PrivacySummary.paragraphs(language, lioPaths: paths)
                .first { $0.id == "choices" }?.text)
            // Previously `language == .english ? .english : .chinese` leaked Chinese LioPrivacyPaths here.
            #expect(!choices.contains("「问 Lio」"), "\(language.bcp47) leaked Chinese privacy path: \(choices)")
            #expect(!choices.contains("「我的」"), "\(language.bcp47) leaked Chinese privacy path: \(choices)")
        }
    }
}
