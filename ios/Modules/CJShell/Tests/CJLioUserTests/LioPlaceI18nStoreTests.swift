import Foundation
import Testing
@testable import CJLioUser

struct LioPlaceI18nStoreTests {
    private static func makePlace(
        id: String = "pl_bj_gugong",
        nameZH: String = "故宫博物院",
        nameEN: String = "The Palace Museum",
        aliasesZH: [String] = ["故宫", "紫禁城"],
        aliasesEN: [String] = ["Forbidden City"],
        introShortZH: String? = "明清两代皇宫。",
        introShortEN: String? = "The imperial palace of the Ming and Qing dynasties."
    ) -> LioPlace {
        let payload: [String: Any] = [
            "id": id,
            "city": "beijing",
            "category": "attraction",
            "subcategory": "history",
            "name_zh": nameZH,
            "name_en": nameEN,
            "aliases_zh": aliasesZH,
            "aliases_en": aliasesEN,
            "intro_short_zh": introShortZH as Any,
            "intro_short_en": introShortEN as Any,
        ]
        let data = try! JSONSerialization.data(withJSONObject: [payload])
        return LioPlaceRepository.places(in: data).first!
    }

    @Test func decodesValidSidecarsForAllSixLanguagesAndStatuses() throws {
        let cases: [(LioPlaceI18nStore.SidecarLanguage, LioPlaceI18nStore.ReviewStatus, String, String)] = [
            (.fr, .aiDraft, "Musée du Palais", "Ancien palais impérial."),
            (.ja, .spotChecked, "故宮博物院（紫禁城）", "明・清時代の皇宮。"),
            (.ru, .nativeReviewed, "Запретный город", "Императорский дворец династий Мин и Цин."),
            (.es, .aiDraft, "Museo del Palacio", "Antiguo palacio imperial."),
            (.ko, .spotChecked, "고궁박물원(자금성)", "명·청 시대의 황궁."),
            (.de, .aiDraft, "Verbotene Stadt (Palastmuseum)", "Kaiserpalast der Ming- und Qing-Dynastie."),
        ]

        for (lang, status, name, intro) in cases {
            let json = Data("""
            {
              "schema": "g2c-places-i18n.1",
              "base_version": "g2c-places-app.1",
              "lang": "\(lang.rawValue)",
              "generated_on": "2026-12-22",
              "entries": {
                "pl_bj_gugong": {
                  "name": "\(name)",
                  "aliases": ["Alias A", "Alias A", " "],
                  "intro_short": "\(intro)",
                  "review_status": "\(status.rawValue)"
                }
              }
            }
            """.utf8)
            let sidecar = try LioPlaceI18nStore.decodeSidecar(from: json, expectedLanguage: lang)
            #expect(sidecar.language == lang)
            #expect(sidecar.generatedOn == LioCalendarDay(isoDate: "2026-12-22"))
            let entry = try #require(sidecar.entries["pl_bj_gugong"])
            #expect(entry.name == name)
            #expect(entry.aliases == ["Alias A"])
            #expect(entry.introShort == intro)
            #expect(entry.reviewStatus == status)
        }
    }

    @Test func rejectsDuplicateKeysUnknownKeysWrongVersionsControlCharsOversizeAndDeepNesting() throws {
        // Duplicate key
        let duplicateRoot = Data(#"""
        {"schema":"g2c-places-i18n.1","schema":"g2c-places-i18n.1","base_version":"g2c-places-app.1","lang":"ja","generated_on":"2026-12-22","entries":{}}
        """#.utf8)
        #expect(throws: LioPlaceI18nStore.DecodeError.invalidJSON) {
            try LioPlaceI18nStore.decodeSidecar(from: duplicateRoot)
        }

        let duplicateEntryKey = Data(#"""
        {"schema":"g2c-places-i18n.1","base_version":"g2c-places-app.1","lang":"ja","generated_on":"2026-12-22","entries":{"pl_bj_gugong":{"name":"A","name":"B","aliases":[],"intro_short":null,"review_status":"ai_draft"}}}
        """#.utf8)
        #expect(throws: LioPlaceI18nStore.DecodeError.invalidJSON) {
            try LioPlaceI18nStore.decodeSidecar(from: duplicateEntryKey)
        }

        // Trailing garbage & NUL byte
        let validMinimal = Data(#"""
        {"schema":"g2c-places-i18n.1","base_version":"g2c-places-app.1","lang":"ja","generated_on":"2026-12-22","entries":{}}
        """#.utf8)
        #expect(throws: LioPlaceI18nStore.DecodeError.invalidJSON) {
            try LioPlaceI18nStore.decodeSidecar(from: validMinimal + Data("{}".utf8))
        }
        #expect(throws: LioPlaceI18nStore.DecodeError.invalidJSON) {
            try LioPlaceI18nStore.decodeSidecar(from: validMinimal + Data([0]))
        }

        // Unknown top-level key & entry key
        let extraRoot = Data(#"""
        {"schema":"g2c-places-i18n.1","base_version":"g2c-places-app.1","lang":"ja","generated_on":"2026-12-22","entries":{},"extra":1}
        """#.utf8)
        #expect(throws: LioPlaceI18nStore.DecodeError.unexpectedKey) {
            try LioPlaceI18nStore.decodeSidecar(from: extraRoot)
        }

        let extraEntry = Data(#"""
        {"schema":"g2c-places-i18n.1","base_version":"g2c-places-app.1","lang":"ja","generated_on":"2026-12-22","entries":{"pl_bj_gugong":{"name":"A","aliases":[],"intro_short":null,"review_status":"ai_draft","extra":true}}}
        """#.utf8)
        #expect(throws: LioPlaceI18nStore.DecodeError.unexpectedKey) {
            try LioPlaceI18nStore.decodeSidecar(from: extraEntry)
        }

        // Missing required key
        let missingRoot = Data(#"""
        {"schema":"g2c-places-i18n.1","base_version":"g2c-places-app.1","lang":"ja","entries":{}}
        """#.utf8)
        #expect(throws: LioPlaceI18nStore.DecodeError.missingField) {
            try LioPlaceI18nStore.decodeSidecar(from: missingRoot)
        }

        let missingEntryField = Data(#"""
        {"schema":"g2c-places-i18n.1","base_version":"g2c-places-app.1","lang":"ja","generated_on":"2026-12-22","entries":{"pl_bj_gugong":{"name":"A","aliases":[],"intro_short":null}}}
        """#.utf8)
        #expect(throws: LioPlaceI18nStore.DecodeError.missingField) {
            try LioPlaceI18nStore.decodeSidecar(from: missingEntryField)
        }

        // Wrong schema / base_version / lang / date / review_status
        let wrongSchema = Data(#"""
        {"schema":"g2c-places-i18n.9","base_version":"g2c-places-app.1","lang":"ja","generated_on":"2026-12-22","entries":{}}
        """#.utf8)
        #expect(throws: LioPlaceI18nStore.DecodeError.unsupportedSchema) {
            try LioPlaceI18nStore.decodeSidecar(from: wrongSchema)
        }

        let wrongBase = Data(#"""
        {"schema":"g2c-places-i18n.1","base_version":"g2c-places-app.2","lang":"ja","generated_on":"2026-12-22","entries":{}}
        """#.utf8)
        #expect(throws: LioPlaceI18nStore.DecodeError.unsupportedBaseVersion) {
            try LioPlaceI18nStore.decodeSidecar(from: wrongBase)
        }

        for unsupported in ["zh", "en", "ar", "pt", "ja-JP"] {
            let badLang = Data("""
            {"schema":"g2c-places-i18n.1","base_version":"g2c-places-app.1","lang":"\(unsupported)","generated_on":"2026-12-22","entries":{}}
            """.utf8)
            #expect(throws: LioPlaceI18nStore.DecodeError.unsupportedLanguage) {
                try LioPlaceI18nStore.decodeSidecar(from: badLang)
            }
        }
        #expect(throws: LioPlaceI18nStore.DecodeError.unsupportedLanguage) {
            try LioPlaceI18nStore.decodeSidecar(from: validMinimal, expectedLanguage: .ko)
        }

        let badDate = Data(#"""
        {"schema":"g2c-places-i18n.1","base_version":"g2c-places-app.1","lang":"ja","generated_on":"2026-02-30","entries":{}}
        """#.utf8)
        #expect(throws: LioPlaceI18nStore.DecodeError.invalidDate) {
            try LioPlaceI18nStore.decodeSidecar(from: badDate)
        }

        let badStatus = Data(#"""
        {"schema":"g2c-places-i18n.1","base_version":"g2c-places-app.1","lang":"ja","generated_on":"2026-12-22","entries":{"pl_bj_gugong":{"name":"A","aliases":[],"intro_short":null,"review_status":"approved"}}}
        """#.utf8)
        #expect(throws: LioPlaceI18nStore.DecodeError.invalidValue) {
            try LioPlaceI18nStore.decodeSidecar(from: badStatus)
        }

        // Control characters in place_id, name, aliases, intro_short
        let controlInName = Data(#"""
        {"schema":"g2c-places-i18n.1","base_version":"g2c-places-app.1","lang":"ja","generated_on":"2026-12-22","entries":{"pl_bj_gugong":{"name":"A\nB","aliases":[],"intro_short":null,"review_status":"ai_draft"}}}
        """#.utf8)
        #expect(throws: LioPlaceI18nStore.DecodeError.invalidValue) {
            try LioPlaceI18nStore.decodeSidecar(from: controlInName)
        }

        let controlInAlias = Data(#"""
        {"schema":"g2c-places-i18n.1","base_version":"g2c-places-app.1","lang":"ja","generated_on":"2026-12-22","entries":{"pl_bj_gugong":{"name":"A","aliases":["Bad\tAlias"],"intro_short":null,"review_status":"ai_draft"}}}
        """#.utf8)
        #expect(throws: LioPlaceI18nStore.DecodeError.invalidValue) {
            try LioPlaceI18nStore.decodeSidecar(from: controlInAlias)
        }

        let controlInIntro = Data(#"""
        {"schema":"g2c-places-i18n.1","base_version":"g2c-places-app.1","lang":"ja","generated_on":"2026-12-22","entries":{"pl_bj_gugong":{"name":"A","aliases":[],"intro_short":"Line1\u0007Line2","review_status":"ai_draft"}}}
        """#.utf8)
        #expect(throws: LioPlaceI18nStore.DecodeError.invalidValue) {
            try LioPlaceI18nStore.decodeSidecar(from: controlInIntro)
        }

        let badPlaceID = Data(#"""
        {"schema":"g2c-places-i18n.1","base_version":"g2c-places-app.1","lang":"ja","generated_on":"2026-12-22","entries":{" pl_bj_gugong":{"name":"A","aliases":[],"intro_short":null,"review_status":"ai_draft"}}}
        """#.utf8)
        #expect(throws: LioPlaceI18nStore.DecodeError.invalidValue) {
            try LioPlaceI18nStore.decodeSidecar(from: badPlaceID)
        }

        // Over-deep nesting
        let tooDeep = Data(#"""
        {"schema":"g2c-places-i18n.1","base_version":"g2c-places-app.1","lang":"ja","generated_on":"2026-12-22","entries":{"pl_bj_gugong":{"name":"A","aliases":[["nested"]],"intro_short":null,"review_status":"ai_draft"}}}
        """#.utf8)
        #expect(throws: LioPlaceI18nStore.DecodeError.invalidJSON) {
            try LioPlaceI18nStore.decodeSidecar(from: tooDeep)
        }

        // Oversized payload (> 1_048_576 B)
        let oversized = Data(repeating: 0x20, count: LioPlaceI18nStore.maxBytes + 1)
        #expect(throws: LioPlaceI18nStore.DecodeError.tooLarge) {
            try LioPlaceI18nStore.decodeSidecar(from: oversized)
        }
    }

    @Test func gracefullyDegradesOnMissingCorruptEmptyFieldsAndNeverOverridesNameZH() throws {
        let place = Self.makePlace()
        let otherPlace = Self.makePlace(id: "pl_bj_tiantan", nameZH: "天坛公园", nameEN: "Temple of Heaven",
                                        introShortZH: "古代祭天建筑群。", introShortEN: "Imperial sacrificial complex.")

        // Missing or corrupted payloads degrade cleanly to empty store
        #expect(LioPlaceI18nStore.load(from: nil) == .empty)
        #expect(LioPlaceI18nStore.load(from: Data("not-json".utf8)) == .empty)
        #expect(LioPlaceI18nStore.bundled() == .empty)
        #expect(place.name(languageCode: "ja", i18nStore: .empty) == "The Palace Museum")
        #expect(place.introShort(languageCode: "ja", i18nStore: .empty) == "The imperial palace of the Ming and Qing dynasties.")
        #expect(place.name(languageCode: "zh", i18nStore: .empty) == "故宫博物院")

        // Sidecar with valid entry + empty-field entry; missing pl_bj_tiantan entry
        let jaData = Data(#"""
        {
          "schema": "g2c-places-i18n.1",
          "base_version": "g2c-places-app.1",
          "lang": "ja",
          "generated_on": "2026-12-22",
          "entries": {
            "pl_bj_gugong": {
              "name": "故宮博物院（紫禁城）",
              "aliases": ["故宮"],
              "intro_short": "明・清時代の皇宮。",
              "review_status": "spot_checked"
            },
            "pl_bj_tiantan": {
              "name": "  ",
              "aliases": [],
              "intro_short": null,
              "review_status": "ai_draft"
            }
          }
        }
        """#.utf8)

        let store = LioPlaceI18nStore.load(from: jaData, expectedLanguage: .ja)
        // Populated Japanese fields resolve via BCP-47 tags too
        #expect(place.name(languageCode: "ja", i18nStore: store) == "故宮博物院（紫禁城）")
        #expect(place.name(languageCode: "ja-JP", i18nStore: store) == "故宮博物院（紫禁城）")
        #expect(place.aliases(languageCode: "ja", i18nStore: store) == ["故宮"])
        #expect(place.introShort(languageCode: "ja", i18nStore: store) == "明・清時代の皇宮。")
        #expect(place.secondaryName(languageCode: "ja", i18nStore: store) == "故宫博物院")

        // Empty fields degrade to nameEN / introShortEN / aliasesEN
        #expect(otherPlace.name(languageCode: "ja", i18nStore: store) == "Temple of Heaven")
        #expect(otherPlace.aliases(languageCode: "ja", i18nStore: store) == ["Forbidden City"])
        #expect(otherPlace.introShort(languageCode: "ja", i18nStore: store) == "Imperial sacrificial complex.")

        // Missing entry in sidecar degrades to EN
        let missingPlace = Self.makePlace(id: "pl_sh_waitan", nameZH: "外滩", nameEN: "The Bund",
                                          introShortZH: "沿江老建筑。", introShortEN: "Historic waterfront.")
        #expect(missingPlace.name(languageCode: "ja", i18nStore: store) == "The Bund")
        #expect(missingPlace.introShort(languageCode: "ja", i18nStore: store) == "Historic waterfront.")

        // Disabled language or missing language file degrades to EN
        #expect(place.name(languageCode: "fr-FR", i18nStore: store) == "The Palace Museum")
        let gatedStore = LioPlaceI18nStore.load(from: jaData, expectedLanguage: .ja, enabledLanguages: [.ko])
        #expect(place.name(languageCode: "ja", i18nStore: gatedStore) == "The Palace Museum")
        #expect(place.introShort(languageCode: "ja", i18nStore: gatedStore) == "The imperial palace of the Ming and Qing dynasties.")

        // Unknown / unsupported languages (ar, pt, zh-Hant) fall back to EN
        for code in ["ar", "pt", "zh-Hant", "zh-TW", "xx", nil, ""] {
            #expect(place.name(languageCode: code, i18nStore: store) == "The Palace Museum")
            #expect(place.introShort(languageCode: code, i18nStore: store) == "The imperial palace of the Ming and Qing dynasties.")
        }

        // Chinese track is locked to nameZH and never overridden by any sidecar
        #expect(place.nameZH == "故宫博物院")
        #expect(place.name(.chinese) == "故宫博物院")
        #expect(place.name(languageCode: "zh", i18nStore: store) == "故宫博物院")
        #expect(place.name(languageCode: "zh-Hans", i18nStore: store) == "故宫博物院")
        #expect(place.name(languageCode: "zh-CN", i18nStore: store) == "故宫博物院")
        #expect(place.secondaryName(languageCode: "zh-Hans", i18nStore: store) == "The Palace Museum")
    }

    @Test func normalizesEightCanonicalLanguagesAndRejectsUnsupportedTagsToEN() {
        #expect(LioPlaceI18nStore.normalizeLanguage("zh") == .zh)
        #expect(LioPlaceI18nStore.normalizeLanguage("zh-Hans") == .zh)
        #expect(LioPlaceI18nStore.normalizeLanguage("zh-CN") == .zh)
        #expect(LioPlaceI18nStore.normalizeLanguage("zh_Hans_CN") == .zh)
        #expect(LioPlaceI18nStore.normalizeLanguage("en") == .en)
        #expect(LioPlaceI18nStore.normalizeLanguage("en-US") == .en)
        #expect(LioPlaceI18nStore.normalizeLanguage("fr-FR") == .sidecar(.fr))
        #expect(LioPlaceI18nStore.normalizeLanguage("ja-JP") == .sidecar(.ja))
        #expect(LioPlaceI18nStore.normalizeLanguage("ru-RU") == .sidecar(.ru))
        #expect(LioPlaceI18nStore.normalizeLanguage("es-419") == .sidecar(.es))
        #expect(LioPlaceI18nStore.normalizeLanguage("es-ES") == .sidecar(.es))
        #expect(LioPlaceI18nStore.normalizeLanguage("ko-KR") == .sidecar(.ko))
        #expect(LioPlaceI18nStore.normalizeLanguage("de") == .sidecar(.de))
        #expect(LioPlaceI18nStore.normalizeLanguage("de-DE") == .sidecar(.de))
        // Unsupported tags fall back to en
        #expect(LioPlaceI18nStore.normalizeLanguage("zh-Hant") == .en)
        #expect(LioPlaceI18nStore.normalizeLanguage("zh-TW") == .en)
        #expect(LioPlaceI18nStore.normalizeLanguage("ar") == .en)
        #expect(LioPlaceI18nStore.normalizeLanguage("pt-BR") == .en)
        #expect(LioPlaceI18nStore.normalizeLanguage(nil) == .en)
    }
}
