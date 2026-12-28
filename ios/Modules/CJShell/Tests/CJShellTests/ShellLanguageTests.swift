import CJLioUser
import Foundation
import Testing
@testable import CJShell

struct ShellLanguageTests {
    @Test func shellLanguageCoversEightLanguagesAndRoundTripsWithLioLanguage() {
        #expect(ShellLanguage.allCases == [.english, .chinese, .french, .japanese, .russian, .spanish, .korean, .german])
        #expect(ShellLanguage.allCases.map(\.bcp47) == ["en", "zh-Hans", "fr-FR", "ja-JP", "ru-RU", "es", "ko-KR", "de-DE"])
        #expect(ShellLanguage.allCases.map(\.wireCode) == ["en", "zh", "fr", "ja", "ru", "es", "ko", "de"])
        #expect(ShellLanguage.allCases.map(\.nativeDisplayName) == [
            "English", "简体中文", "Français", "日本語", "Русский", "Español", "한국어", "Deutsch",
        ])
        #expect(ShellLanguage.allCases.filter(\.isHanScript) == [.chinese])

        for language in ShellLanguage.allCases {
            #expect(ShellLanguage(language.lioLanguage) == language)
            #expect(LioLanguage(language) == language.lioLanguage)
            #expect(language.lioLanguage.shellLanguage == language)
            #expect(language.locale == language.lioLanguage.locale)
            #expect(ShellLanguage(rawValue: language.rawValue) == language)
            #expect(ShellLanguage(normalizing: language.wireCode) == language)
            #expect(ShellLanguage(normalizing: language.bcp47) == language)
        }
        // Raw short code "fr" remains rejected by rawValue (preserving ShellStateTests contract)
        // while normalizing parses it cleanly.
        #expect(ShellLanguage(rawValue: "fr") == nil)
        #expect(ShellLanguage(rawValue: "de") == nil)
        #expect(ShellLanguage(normalizing: "fr") == .french)
        #expect(ShellLanguage(normalizing: "de") == .german)
        #expect(ShellLanguage(normalizing: "ar") == .english)
        #expect(ShellLanguage(normalizing: "pt-BR") == .english)
        #expect(ShellLanguage(normalizing: "zh-Hant") == .english)
        #expect(ShellLanguage(normalizing: "") == .english)
    }

    @Test func shellLanguageBinaryTextFallsBackToEnglishForNonChinese() {
        for language in ShellLanguage.allCases {
            let expected = language == .chinese ? "中文" : "English"
            #expect(language.text("English", "中文") == expected, "\(language.bcp47)")
        }
    }

    @Test func memoryCategoryExamplesFallBackToEnglishForNewLanguages() {
        let english = LioMemoryCopy.examples(.english)
        for language in [ShellLanguage.french, .japanese, .russian, .spanish, .korean, .german] {
            #expect(LioMemoryCopy.examples(language) == english, "\(language.bcp47)")
        }
    }
}
