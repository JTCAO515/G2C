import Foundation
import Testing
@testable import CJLioUser

struct LioTranslationVoiceI18nTests {
    @Test func translationLanguageCoversExactlyEightSupportedLanguages() {
        #expect(LioTranslationLanguage.allCases == [
            .english, .chinese, .french, .japanese, .russian, .spanish, .korean, .german,
        ])
        #expect(LioTranslationLanguage.allCases.map(\.rawValue) == [
            "en-US", "zh-CN", "fr-FR", "ja-JP", "ru-RU", "es", "ko-KR", "de-DE",
        ])
        #expect(LioTranslationLanguage.allCases.map(\.bcp47) == [
            "en", "zh-Hans", "fr-FR", "ja-JP", "ru-RU", "es", "ko-KR", "de-DE",
        ])
        #expect(LioTranslationLanguage.allCases.map(\.wireCode) == [
            "en", "zh", "fr", "ja", "ru", "es", "ko", "de",
        ])
        #expect(LioTranslationLanguage.allCases.map(\.visionRecognitionLanguage) == [
            "en-US", "zh-Hans", "fr-FR", "ja-JP", "ru-RU", "es-ES", "ko-KR", "de-DE",
        ])
        for lang in LioLanguage.allCases {
            let translationLang = LioTranslationLanguage(appLanguage: lang)
            #expect(translationLang.appLanguage == lang)
            #expect(translationLang.nativeDisplayName == lang.nativeDisplayName)
            #expect(translationLang.speechSynthesisLanguage == translationLang.rawValue)
            #expect(translationLang.speechRecognitionLanguage == translationLang.rawValue)
            #expect(translationLang.localeLanguage == Locale.Language(identifier: lang.bcp47))
            let pair = LioTranslationLanguage.defaultPair(for: lang)
            if lang == .chinese {
                #expect(pair == (.english, .chinese))
            } else {
                #expect(pair == (translationLang, .chinese))
            }
        }
        // Strictly reject unsupported tags.
        #expect(LioTranslationLanguage(rawValue: "zh-Hant") == nil)
        #expect(LioTranslationLanguage(rawValue: "ar") == nil)
    }

    @Test func enabledCasesRespectI18nPolicyGateAndExcludeUnsupportedLanguages() {
        #expect(LioTranslationLanguage.enabledCases() == LioTranslationLanguage.allCases)
        #expect(LioTranslationLanguage.enabledCases(for: .defaultPolicy) == LioTranslationLanguage.allCases)

        let gateOffWithAll = LioI18nPolicy(sevenLanguageEnabled: false, enabledLanguages: Set(LioLanguage.allCases))
        #expect(LioTranslationLanguage.enabledCases(for: gateOffWithAll) == [.english, .chinese])
        for lang in LioLanguage.allCases {
            #expect(LioTranslationLanguage.defaultPair(for: lang, policy: gateOffWithAll) == (.english, .chinese))
        }

        let allEightPolicy = LioI18nPolicy(sevenLanguageEnabled: true, enabledLanguages: Set(LioLanguage.allCases))
        let allEight = LioTranslationLanguage.enabledCases(for: allEightPolicy)
        #expect(allEight == LioTranslationLanguage.allCases)
        #expect(allEight.count == 8)
        #expect(!allEight.map(\.bcp47).contains("zh-Hant"))
        #expect(!allEight.map(\.bcp47).contains("ar"))
        #expect(!allEight.map(\.rawValue).contains("zh-Hant"))
        #expect(!allEight.map(\.rawValue).contains("ar"))
        #expect(!allEight.map(\.wireCode).contains("zh-Hant"))
        #expect(!allEight.map(\.wireCode).contains("ar"))
        for lang in LioLanguage.allCases {
            let expectedSource: LioTranslationLanguage = lang == .chinese ? .english : LioTranslationLanguage(appLanguage: lang)
            #expect(LioTranslationLanguage.defaultPair(for: lang, policy: allEightPolicy) == (expectedSource, .chinese))
        }

        let pilotPolicy = LioI18nPolicy(sevenLanguageEnabled: true, enabledLanguageList: "ja, ko, de, zh-Hant, ar")
        #expect(LioTranslationLanguage.enabledCases(for: pilotPolicy) == [.english, .chinese, .japanese, .korean, .german])
        #expect(LioTranslationLanguage.defaultPair(for: .japanese, policy: pilotPolicy) == (.japanese, .chinese))
        #expect(LioTranslationLanguage.defaultPair(for: .german, policy: pilotPolicy) == (.german, .chinese))
        #expect(LioTranslationLanguage.defaultPair(for: .french, policy: pilotPolicy) == (.english, .chinese))
    }

    @Test func recentTranslationDecodingSupportsLegacyAndNormalizedTagsAndRejectsUnsupported() throws {
        let legacyJSON = Data("""
        {
          "id": "00000000-0000-0000-0000-000000000010",
          "source": "en-US",
          "target": "zh-CN",
          "input": "Station",
          "output": "车站",
          "offline": false
        }
        """.utf8)
        let legacy = try JSONDecoder().decode(LioRecentTranslation.self, from: legacyJSON)
        #expect(legacy.source == .english)
        #expect(legacy.target == .chinese)
        let reencoded = try JSONDecoder().decode([String: String?].self, from: stripBool(JSONEncoder().encode(legacy)))
        #expect(reencoded["source"] == "en-US")
        #expect(reencoded["target"] == "zh-CN")

        let aliasCases: [(String, LioTranslationLanguage)] = [
            ("en", .english), ("en-GB", .english),
            ("zh", .chinese), ("zh-Hans", .chinese), ("zh_CN", .chinese),
            ("fr", .french), ("fr-FR", .french),
            ("ja", .japanese), ("ja-JP", .japanese),
            ("ru", .russian), ("ru-RU", .russian),
            ("es", .spanish), ("es-419", .spanish), ("es-ES", .spanish),
            ("ko", .korean), ("ko-KR", .korean),
            ("de", .german), ("de-DE", .german),
        ]
        for (raw, expected) in aliasCases {
            let decoded = try JSONDecoder().decode(LioTranslationLanguage.self, from: Data("\"\(raw)\"".utf8))
            #expect(decoded == expected, "\(raw)")
        }

        for unsupported in ["ar", "ar-SA", "pt-BR", "zh-Hant", "zh-TW", "xx"] {
            #expect(throws: DecodingError.self) {
                try JSONDecoder().decode(LioTranslationLanguage.self, from: Data("\"\(unsupported)\"".utf8))
            }
        }
    }

    @Test func relayRequestsEncodeAllSevenWireCodes() throws {
        let id = UUID(uuid: (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 7))
        for traveller in LioTranslationLanguage.allCases where traveller != .chinese {
            let outbound = LioRelayTranslationRequest(id: id, source: traveller, target: .chinese, payload: .text("test"))
            let outJSON = try #require(JSONSerialization.jsonObject(with: outbound.wireBody()) as? [String: String])
            #expect(outJSON["source_lang"] == traveller.wireCode)
            #expect(outJSON["target_lang"] == "zh")

            let inbound = LioRelayTranslationRequest(id: id, source: .chinese, target: traveller, payload: .text("茶"))
            let inJSON = try #require(JSONSerialization.jsonObject(with: inbound.wireBody()) as? [String: String])
            #expect(inJSON["source_lang"] == "zh")
            #expect(inJSON["target_lang"] == traveller.wireCode)
        }
        let same = LioRelayTranslationRequest(id: id, source: .french, target: .french, payload: .text("bonjour"))
        #expect(throws: LioRelayTranslationFailure.invalidInput) { try same.wireBody() }
    }

    @Test func localTranslationMapsVisionLanguagesAndAvailabilityHintsForAllSevenLanguages() async throws {
        #expect(LioTranslationLanguage.visionRecognitionLanguages(source: .chinese, target: .english) == ["zh-Hans", "en-US"])
        #expect(LioTranslationLanguage.visionRecognitionLanguages(source: .spanish, target: .chinese) == ["es-ES", "zh-Hans"])
        #expect(LioTranslationLanguage.visionRecognitionLanguages(source: .french, target: .chinese) == ["fr-FR", "zh-Hans"])
        #expect(LioTranslationLanguage.visionRecognitionLanguages(source: .japanese, target: .chinese) == ["ja-JP", "zh-Hans"])
        #expect(LioTranslationLanguage.visionRecognitionLanguages(source: .russian, target: .chinese) == ["ru-RU", "zh-Hans"])
        #expect(LioTranslationLanguage.visionRecognitionLanguages(source: .korean, target: .chinese) == ["ko-KR", "zh-Hans"])
        #expect(LioTranslationLanguage.visionRecognitionLanguages(source: .japanese, target: .japanese) == ["ja-JP"])

        final class SpyReader: LioLocalTextReading, @unchecked Sendable {
            var seenPair: (LioTranslationLanguage, LioTranslationLanguage)?
            func lines(in image: Data) async throws -> [String] { ["fallback"] }
            func lines(in image: Data, source: LioTranslationLanguage, target: LioTranslationLanguage) async throws -> [String] {
                seenPair = (source, target)
                return ["メニュー"]
            }
        }
        struct EchoTranslator: LioLocalTranslating {
            func translate(_ lines: [String], from source: LioTranslationLanguage, to target: LioTranslationLanguage) async throws -> [String] {
                lines.map { "\(source.wireCode)->\(target.wireCode):\($0)" }
            }
        }
        let spy = SpyReader()
        let output = try await LioLocalTranslation.run(
            text: [], photo: Data([1]), source: .japanese, target: .chinese, translator: EchoTranslator(), reader: spy
        )
        #expect(spy.seenPair?.0 == .japanese && spy.seenPair?.1 == .chinese)
        #expect(output.translated == ["ja->zh:メニュー"])

        for appLang in LioLanguage.allCases {
            let source = LioTranslationLanguage(appLanguage: appLang)
            let target: LioTranslationLanguage = appLang == .chinese ? .english : .chinese
            let failures: [LioLocalTranslationFailure] = [.unsupportedSystem, .languageNotInstalled, .voiceNeedsConnection, .noText, .failed]
            for failure in failures {
                #expect(!failure.message(appLang).isEmpty)
                #expect(!failure.message(appLang, source: source, target: target).isEmpty)
            }
            #expect(LioLocalTranslationAvailability.installed.hint(source: source, target: target, language: appLang) == nil)
            for state in [LioLocalTranslationAvailability.supported, .unsupported, .unavailable] {
                let hint = state.hint(source: source, target: target, language: appLang)
                #expect(hint != nil && !hint!.isEmpty)
            }
            let missingPack = LioLocalTranslationFailure.languageNotInstalled.message(appLang, source: source, target: target)
            #expect(missingPack.contains(source.displayName(in: appLang)))
            #expect(missingPack.contains(target.displayName(in: appLang)))
        }
    }

    @Test @MainActor func spokenClipIsolatesCachePerLanguageAndExposesBCP47Metadata() async throws {
        let fixture = try LioTranslationWAV.encode(pcm: Data(repeating: 0, count: 32))
        var seen: [String] = []
        let clip = LioSpokenClip { phrase, _ in
            seen.append(phrase.bcp47)
            return fixture
        }
        let zh = LioSpokenClip.Phrase(language: .chinese, text: "茶")
        let ja = LioSpokenClip.Phrase(language: .japanese, text: "茶")
        let es = LioSpokenClip.Phrase(language: .spanish, text: "té")
        #expect(zh.bcp47 == "zh-Hans" && zh.speechSynthesisLanguage == "zh-CN" && zh.wireCode == "zh")
        #expect(ja.bcp47 == "ja-JP" && ja.speechSynthesisLanguage == "ja-JP" && ja.wireCode == "ja")
        #expect(es.bcp47 == "es" && es.speechSynthesisLanguage == "es" && es.wireCode == "es")

        _ = try await clip.audio(for: zh)
        _ = try await clip.audio(for: ja)
        #expect(seen == ["zh-Hans", "ja-JP"])
    }

    @Test func translationAndVoiceCopyCoverAllSevenLanguages() {
        let failures: [LioTranslationFailure] = [
            .signInRequired, .accessDenied, .alreadyAccepted, .noRecognizedText(.speech),
            .noRecognizedText(.photo), .invalidRecording, .unreadableImage, .tooLong,
            .service, .network, .quota, .timedOut,
        ]
        for lang in LioLanguage.allCases {
            for spoken in LioTranslationLanguage.allCases {
                #expect(!spoken.displayName(in: lang).isEmpty)
                #expect(!spoken.sentenceName(in: lang).isEmpty)
            }
            #expect(!LioTranslationCopy.title(lang).isEmpty)
            #expect(!LioTranslationCopy.historyTitle(lang).isEmpty)
            #expect(!LioTranslationCopy.done(lang).isEmpty)
            #expect(!LioTranslationCopy.surfaceMode(lang).isEmpty)
            #expect(!LioTranslationCopy.translateTab(lang).isEmpty)
            #expect(!LioTranslationCopy.askLioPrefix(lang).isEmpty)
            #expect(!LioTranslationCopy.from(lang).isEmpty)
            #expect(!LioTranslationCopy.to(lang).isEmpty)
            #expect(!LioTranslationCopy.swapLanguages(lang).isEmpty)
            #expect(!LioTranslationCopy.openSettings(lang).isEmpty)
            #expect(!LioTranslationCopy.inputPlaceholder(lang).isEmpty)
            #expect(!LioTranslationCopy.inputAccessibilityLabel(lang).isEmpty)
            #expect(!LioTranslationCopy.youSaidPrefix(lang).isEmpty)
            #expect(!LioTranslationCopy.onPhoneNotice(lang).isEmpty)
            #expect(!LioTranslationCopy.retry(lang).isEmpty)
            #expect(!LioTranslationCopy.emptyTitle(lang).isEmpty)
            #expect(!LioTranslationCopy.emptyTypeHint(lang).isEmpty)
            #expect(!LioTranslationCopy.emptyVoiceHint(lang).isEmpty)
            #expect(!LioTranslationCopy.emptyPhotoHint(lang).isEmpty)
            #expect(!LioTranslationCopy.historyUnavailable(lang).isEmpty)
            #expect(!LioTranslationCopy.historyEmpty(lang).isEmpty)
            #expect(!LioTranslationCopy.closeHistory(lang).isEmpty)
            #expect(!LioTranslationCopy.clearHistoryPrompt(lang).isEmpty)
            #expect(!LioTranslationCopy.clearHistory(lang).isEmpty)
            #expect(!LioTranslationCopy.photoTranslated(lang).isEmpty)
            #expect(!LioTranslationCopy.photoOriginal(lang).isEmpty)
            #expect(!LioTranslationCopy.photoLines(lang).isEmpty)
            #expect(!LioTranslationCopy.copy(lang).isEmpty)
            #expect(!LioTranslationCopy.listen(lang).isEmpty)
            #expect(!LioTranslationCopy.lineByLine(lang).isEmpty)
            #expect(!LioTranslationCopy.translating(lang).isEmpty)
            for failure in failures {
                #expect(!LioTranslationCopy.problem(failure, lang).isEmpty)
            }
            #expect(LioHoldToTalk.hint(.tooShort, language: lang) != nil)
            #expect(!LioHoldToTalk.recordingPrompt(cancelling: true, language: lang).isEmpty)
            #expect(!LioHoldToTalk.recordingPrompt(cancelling: false, language: lang).isEmpty)
            #expect(!LioEmptyTranslationMedia.speech.recoveryText(lang).isEmpty)
            #expect(!LioEmptyTranslationMedia.photo.recoveryText(lang).isEmpty)
            #expect(!LioVoiceInputCopy.stopAndTranslate(lang).isEmpty)
            #expect(!LioVoiceInputCopy.releaseHint(lang).isEmpty)
            #expect(!LioVoiceInputCopy.recordFailed(lang).isEmpty)
            #expect(!LioVoiceInputCopy.holdToTalk(lang).isEmpty)
            #expect(!LioVoiceInputCopy.micDenied(lang).isEmpty)

            if lang != .chinese {
                #expect(LioTranslationCopy.title(lang) != LioTranslationCopy.title(.chinese))
                #expect(LioVoiceInputCopy.holdToTalk(lang) != LioVoiceInputCopy.holdToTalk(.chinese))
                #expect(LioHoldToTalk.hint(.tooShort, language: lang) != LioHoldToTalk.hint(.tooShort, language: .chinese))
            }
            if lang != .english {
                #expect(LioTranslationCopy.inputPlaceholder(lang) != LioTranslationCopy.inputPlaceholder(.english))
                #expect(LioVoiceInputCopy.micDenied(lang) != LioVoiceInputCopy.micDenied(.english))
            }
        }
    }

    private func stripBool(_ data: Data) throws -> Data {
        var object = try #require(JSONSerialization.jsonObject(with: data) as? [String: Any])
        object.removeValue(forKey: "offline")
        return try JSONSerialization.data(withJSONObject: object)
    }
}
