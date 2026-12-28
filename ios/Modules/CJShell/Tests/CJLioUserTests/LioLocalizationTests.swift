import Foundation
import Testing
@testable import CJLioUser

struct LioLocalizationTests {
    @Test func languageMetadataAndRoundTripCoverAllEightLanguages() {
        #expect(LioLanguage.allCases == [.english, .chinese, .french, .japanese, .russian, .spanish, .korean, .german])
        #expect(LioLanguage.allCases.map(\.bcp47) == ["en", "zh-Hans", "fr-FR", "ja-JP", "ru-RU", "es", "ko-KR", "de-DE"])
        #expect(LioLanguage.allCases.map(\.wireCode) == ["en", "zh", "fr", "ja", "ru", "es", "ko", "de"])
        #expect(LioLanguage.allCases.map(\.nativeDisplayName) == [
            "English", "简体中文", "Français", "日本語", "Русский", "Español", "한국어", "Deutsch",
        ])
        #expect(LioLanguage.allCases.filter(\.isHanScript) == [.chinese])
        for language in LioLanguage.allCases {
            #expect(LioLanguage(rawValue: language.rawValue) == language)
            #expect(LioLanguage(normalizing: language.bcp47) == language)
            #expect(LioLanguage(normalizing: language.wireCode) == language)
            #expect(language.locale == Locale(identifier: language.bcp47))
            let encoded = try? JSONEncoder().encode(language)
            let decoded = encoded.flatMap { try? JSONDecoder().decode(LioLanguage.self, from: $0) }
            #expect(decoded == language)
            let set: Set<LioLanguage> = [language, language]
            #expect(set.count == 1)
        }
    }

    @Test func normalizingFallsBackToEnglishForUnsupportedOrMalformedTags() {
        let valid: [(String, LioLanguage)] = [
            ("zh", .chinese), ("zh-Hans", .chinese), ("zh-hans-CN", .chinese),
            ("zh_CN", .chinese), ("ZH-sg", .chinese), ("zh-Hans-HK", .chinese),
            ("en", .english), ("en-US", .english), ("en_GB", .english),
            ("fr", .french), ("fr-FR", .french), ("fr_CA", .french),
            ("ja", .japanese), ("ja-JP", .japanese), (" ja_jp ", .japanese),
            ("ru", .russian), ("ru-RU", .russian), ("ru-KZ", .russian),
            ("es", .spanish), ("es-ES", .spanish), ("es-419", .spanish), ("es_MX", .spanish),
            ("ko", .korean), ("ko-KR", .korean), ("ko_kr", .korean),
            ("de", .german), ("de-DE", .german), ("de_AT", .german), ("de-CH", .german),
        ]
        for (raw, expected) in valid {
            #expect(LioLanguage(normalizing: raw) == expected, "\(raw)")
        }
        let fallback: [String] = [
            "", "   ", "ar", "ar-SA", "pt-BR", "xx", "zh-Hant",
            "zh-Hant-TW", "zh-Hant-CN", "zh-TW", "zh-HK", "zh-MO", "zh-Latn",
            "fr-", "-fr", "fr--FR", "en123",
        ]
        for raw in fallback {
            #expect(LioLanguage(normalizing: raw) == .english, "\(raw)")
        }
    }

    @Test func binaryTextHelperNeverDefaultsNonChineseToChinese() {
        for language in LioLanguage.allCases {
            let expected = language == .chinese ? "中文" : "English"
            #expect(language.text("English", "中文") == expected, "\(language.bcp47)")
        }
    }

    @Test func policyUnlocksAllEightLanguagesByDefaultAndLocksShowCardFaceToChinese() {
        let policy = LioI18nPolicy.defaultPolicy
        #expect(policy.sevenLanguageEnabled)
        #expect(policy.eightLanguageEnabled)
        #expect(policy.enabledLanguages == Set(LioLanguage.allCases))
        #expect(policy.orderedEnabledLanguages == LioLanguage.allCases)
        #expect(LioI18nPolicy.showCardFaceLanguage == .chinese)

        for enabled in LioLanguage.allCases {
            #expect(policy.isEnabled(enabled))
            #expect(policy.effectiveLanguage(for: enabled) == enabled)
            #expect(policy.effectiveLanguage(forTag: enabled.wireCode) == enabled)
        }
        #expect(policy.effectiveLanguage(forTag: "ar") == .english)
        #expect(policy.effectiveLanguage(forTag: "zh-Hant") == .english)

        let gatedOff = LioI18nPolicy(sevenLanguageEnabled: false, enabledLanguageList: "ja,ko,ru,de")
        #expect(gatedOff.enabledLanguages == [.english, .chinese])
        #expect(gatedOff.effectiveLanguage(for: .german) == .english)

        let pilot = LioI18nPolicy(sevenLanguageEnabled: true, enabledLanguageList: " ja , ko, de, ar, zh-Hant, bad ")
        #expect(pilot.enabledLanguages == [.english, .chinese, .japanese, .korean, .german])
        #expect(pilot.orderedEnabledLanguages == [.english, .chinese, .japanese, .korean, .german])
        #expect(pilot.effectiveLanguage(for: .japanese) == .japanese)
        #expect(pilot.effectiveLanguage(for: .german) == .german)
        #expect(pilot.effectiveLanguage(for: .russian) == .english)
    }

    @Test func russianAndCrossLanguageCldrPluralRules() {
        for n in [1, 21, 31, 101, 121] {
            #expect(LioPluralCategory.integer(n, for: .russian) == .one, "ru \(n)")
        }
        for n in [2, 3, 4, 22, 23, 24, 102, 124] {
            #expect(LioPluralCategory.integer(n, for: .russian) == .few, "ru \(n)")
        }
        for n in [0, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 20, 25, 100, 111, 112, 113, 114] {
            #expect(LioPluralCategory.integer(n, for: .russian) == .many, "ru \(n)")
        }
        #expect(LioPluralCategory.decimal(integerPart: 1, fractionDigits: 1, for: .russian) == .other)
        #expect(LioPluralCategory.decimal(integerPart: 2, fractionDigits: 1, for: .russian) == .other)

        #expect(LioPluralCategory.integer(0, for: .english) == .other)
        #expect(LioPluralCategory.integer(1, for: .english) == .one)
        #expect(LioPluralCategory.integer(2, for: .english) == .other)
        #expect(LioPluralCategory.decimal(integerPart: 1, fractionDigits: 1, hasNonZeroFraction: false, for: .english) == .other)

        #expect(LioPluralCategory.integer(0, for: .french) == .one)
        #expect(LioPluralCategory.integer(1, for: .french) == .one)
        #expect(LioPluralCategory.integer(2, for: .french) == .other)
        #expect(LioPluralCategory.integer(1_000_000, for: .french) == .many)

        #expect(LioPluralCategory.integer(0, for: .spanish) == .other)
        #expect(LioPluralCategory.integer(1, for: .spanish) == .one)
        #expect(LioPluralCategory.integer(1_000_000, for: .spanish) == .many)
        #expect(LioPluralCategory.decimal(integerPart: 1, fractionDigits: 1, hasNonZeroFraction: false, for: .spanish) == .one)
        #expect(LioPluralCategory.decimal(integerPart: 1, fractionDigits: 1, hasNonZeroFraction: true, for: .spanish) == .other)

        #expect(LioPluralCategory.integer(0, for: .german) == .other)
        #expect(LioPluralCategory.integer(1, for: .german) == .one)
        #expect(LioPluralCategory.integer(2, for: .german) == .other)

        for language in [LioLanguage.chinese, .japanese, .korean] {
            for n in [0, 1, 2, 5, 11, 21] {
                #expect(LioPluralCategory.integer(n, for: language) == .other, "\(language.bcp47) \(n)")
            }
        }

        let ruForms = LioPluralForms(one: "{count} день", few: "{count} дня", many: "{count} дней", other: "{count} дня")
        #expect(ruForms.resolve(count: 1, for: .russian) == "{count} день")
        #expect(ruForms.resolve(count: 2, for: .russian) == "{count} дня")
        #expect(ruForms.resolve(count: 5, for: .russian) == "{count} дней")
        #expect(ruForms.resolve(count: 11, for: .russian) == "{count} дней")
        #expect(ruForms.resolve(count: 21, for: .russian) == "{count} день")
        #expect(ruForms.resolveDecimal(integerPart: 1, fractionDigits: 1, for: .russian) == "{count} дня")
        #expect(LioPluralCategory.integer(Int.min, for: .english) == .other)
    }

    @Test func localizerRespectsPolicyFallbackAndSinglePassInterpolation() {
        var tables = LioLocalizer.foundationTables
        tables[.russian] = LioStringTable(
            language: .russian,
            entries: [.commonCancel: "Отмена"],
            pluralEntries: [
                .tripDayCount: LioPluralForms(
                    one: "{count} день",
                    few: "{count} дня",
                    many: "{count} дней",
                    other: "{count} дня"
                ),
            ]
        )
        tables[.french] = LioStringTable(language: .french, entries: [:], pluralEntries: [:])

        let closed = LioLocalizer(tables: tables, policy: LioI18nPolicy(sevenLanguageEnabled: false))
        #expect(closed.string(.commonCancel, for: .russian) == "Cancel")
        #expect(closed.plural(.tripDayCount, count: 5, for: .russian) == "5 days")

        let enabled = LioLocalizer(
            tables: tables,
            policy: LioI18nPolicy(sevenLanguageEnabled: true, enabledLanguages: [.russian, .french, .german])
        )
        #expect(enabled.string(.commonCancel, for: .russian) == "Отмена")
        #expect(enabled.string(.commonDone, for: .russian) == "Done")
        #expect(enabled.string(.commonCancel, for: .french) == "Cancel")
        #expect(enabled.string(.commonCancel, for: .german) == "Abbrechen")
        #expect(enabled.plural(.tripDayCount, count: 1, for: .german) == "1 Tag")
        #expect(enabled.plural(.tripDayCount, count: 3, for: .german) == "3 Tage")
        #expect(enabled.plural(.tripDayCount, count: 1, for: .russian) == "1 день")
        #expect(enabled.plural(.tripDayCount, count: 2, for: .russian) == "2 дня")
        #expect(enabled.plural(.tripDayCount, count: 5, for: .russian) == "5 дней")
        #expect(enabled.plural(.tripDayCount, count: 21, for: .russian) == "21 день")
        // Missing French plural falls back to English forms using English plural rules (0 -> "0 days").
        #expect(enabled.plural(.tripDayCount, count: 0, for: .french) == "0 days")
        #expect(enabled.plural(.tripDayCount, count: 1, for: .french) == "1 day")

        let interpolated = LioLocalizer.interpolate(
            "A={a}, B={b}",
            arguments: ["a": "{b}", "b": "final"]
        )
        #expect(interpolated == "A={b}, B=final")
    }

    @Test func localizedFormatWrapsDatesAndListsWithExplicitLocales() throws {
        let utc = try #require(TimeZone(identifier: "UTC"))
        let sample = Date(timeIntervalSince1970: 1_767_225_600) // 2026-01-01T00:00:00Z
        for language in LioLanguage.allCases {
            #expect(!LioLocalizedFormat.date(sample, language: language, timeZone: utc).isEmpty)
            #expect(!LioLocalizedFormat.monthDay(sample, language: language, timeZone: utc).isEmpty)
            #expect(!LioLocalizedFormat.time(sample, language: language, timeZone: utc).isEmpty)
            #expect(LioLocalizedFormat.list([], language: language).isEmpty)
            #expect(LioLocalizedFormat.list(["A"], language: language) == "A")
            let joined = LioLocalizedFormat.list(["A", "B", "C"], language: language)
            #expect(joined.contains("A") && joined.contains("B") && joined.contains("C"), "\(language.bcp47): \(joined)")
        }
        #expect(LioLocalizedFormat.list(["A", "B"], kind: .or, language: .english).contains("or"))
    }
}
