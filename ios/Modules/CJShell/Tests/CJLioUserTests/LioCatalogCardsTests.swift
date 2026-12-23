import CJMessageHTTP
import Foundation
import Testing
@testable import CJLioUser

/// #2836: the app reads the card catalogue's cards (cards.1) as the server's examples describe them; a card it cannot
/// read whole is left out on its own, an unknown kind included.
struct LioCatalogCardsTests {
    /// #3303: VoiceOver reads each local help sentence in the language it is written in.
    @Test(arguments: [("报警请拨打 110。", "zh-Hans"), ("遇到紧急情况可拨 12345 或找酒店前台。", "zh-Hans"),
                      ("Call 110 for the police.", "en"), ("Call 120 for an ambulance.", "en"), ("110", "en")])
    func aLocalHelpSentenceIsSpokenInItsOwnLanguage(sentence: String, locale: String) {
        #expect(LioCatalogCardCopy.spokenLocale(of: sentence).identifier == locale)
    }

    private struct Example {
        let id: String
        let card: [String: Any]
        let code: String?
    }

    /// The server's own examples (`backend/cj_api/tests/lio_card_examples.v1.json`), so both sides read one file.
    private static func examples() throws -> (version: String, valid: [Example], invalid: [Example]) {
        let repo = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let data = try Data(contentsOf: repo.appendingPathComponent("backend/cj_api/tests/lio_card_examples.v1.json"))
        let root = try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
        func list(_ key: String) throws -> [Example] {
            try #require(root[key] as? [[String: Any]]).map {
                Example(id: try #require($0["id"] as? String), card: try #require($0["card"] as? [String: Any]),
                        code: $0["code"] as? String)
            }
        }
        return (try #require(root["version"] as? String), try list("valid"), try list("invalid"))
    }

    /// #3303: the same, on the reviewed sentences in the server's own examples.
    @Test func theReviewedSentencesAreSpokenInTheirOwnLanguage() throws {
        let cards = try Self.examples().valid.compactMap { example in
            LioCatalogCard(example.card).map { (example.id, $0) }
        }
        var spoken: [String: [String]] = [:]
        for case let (id, .localHelp(channels, _)) in cards {
            spoken[id] = channels.map { LioCatalogCardCopy.spokenLocale(of: $0).identifier }
        }
        #expect(spoken["local-help-fire"] == ["zh-Hans"])
        #expect(spoken["local-help-english-two"] == ["en", "en"])
    }

    /// #3303: calling from a local help card.
    @Test func theDialSwitchIsOffUnlessTheBuildSaysYes() {
        #expect(!LioLocalHelpDial.enabled(infoValue: nil))
        #expect(!LioLocalHelpDial.enabled(infoValue: ""))
        #expect(!LioLocalHelpDial.enabled(infoValue: "NO"))
        #expect(LioLocalHelpDial.enabled(infoValue: "YES"))
        #expect(LioLocalHelpDial.calls(["110", "120"], enabled: false).isEmpty)
    }

    @Test func eachNumberOnTheCardIsOneCallToExactlyThatNumber() {
        let calls = LioLocalHelpDial.calls(["119", "120", "12301", "110", "119"], enabled: true)
        #expect(calls.map(\.number) == ["119", "120", "12301", "110"])
        #expect(calls.map(\.url.absoluteString) == ["tel:119", "tel:120", "tel:12301", "tel:110"])
    }

    @Test(arguments: ["", "11", "1234567890123", "110,9", "*21#", "110 120", "+86110", "１１０", "١١٠", "tel:110", "110;ext=1"])
    func anythingButPlainDigitsIsNotDialled(number: String) {
        #expect(LioLocalHelpDial.calls([number], enabled: true).isEmpty)
    }

    @Test func everyValidExampleIsDrawn() throws {
        let examples = try Self.examples()
        #expect(examples.version == "cards.1")
        for example in examples.valid {
            #expect(LioCatalogCard(example.card) != nil, "\(example.id)")
        }
        let kinds = Set(examples.valid.compactMap { LioCatalogCard($0.card)?.kind })
        #expect(kinds == Set(LioCatalogCard.Kind.allCases), "every kind has an example the app draws")
    }

    /// The problems the app can see without the server's character and masking rules: those the server alone checks.
    @Test func aCardTheAppCannotReadWholeIsLeftOut() throws {
        let structural = ["card:unknown_kind", "card:missing:", "card:type:", "card:count:", "card:url:url", "card:date:",
                          "card:blank:steps"]
        let checked = try Self.examples().invalid.filter { example in
            structural.contains { example.code?.hasPrefix($0) == true }
        }
        #expect(checked.count >= 12)
        for example in checked {
            #expect(LioCatalogCard(example.card) == nil, "\(example.id)")
        }
    }

    @Test func anUnknownKindIsSkippedAndTheOthersStay() {
        let list: [Any] = [
            ["kind": "business", "name": "x"],
            ["kind": "steps", "steps": ["坐地铁2号线", "从7号口出站"]],
            "not an object",
            ["kind": "steps", "steps": ["第二张", "同类"]],
            ["kind": "source", "title": "国家移民管理局", "url": "https://www.nia.gov.cn/", "observed_at": "2026-12-01",
             "publisher": "国家移民管理局", "published_on": "2026-11-25"],
        ]
        let cards = LioCatalogCard.cards(list)
        #expect(cards.map(\.kind) == [.steps, .source], "one card a kind, in order; the unknown one skipped")
        #expect(cards.first == .steps(["坐地铁2号线", "从7号口出站"], destinationZH: nil))
    }

    @Test func optionalFieldsMayBeAbsentOrNullButNotAnotherType() {
        #expect(LioCatalogCard(["kind": "ask", "zh": "您好", "gloss": "g", "original": NSNull()])
            == .ask(zh: "您好", gloss: "g", original: nil))
        #expect(LioCatalogCard(["kind": "ask", "zh": "您好", "gloss": "g", "original": 5]) == nil)
        #expect(LioCatalogCard(["kind": "driver", "destination_zh": "外滩", "landmark": ["x"]]) == nil)
    }

    @Test func aSourceLinkFollowsTheServersRule() {
        for link in ["https://www.nia.gov.cn", "https://www.gov.cn/a?x=1", "https://WWW.Gov.CN:443/"] {
            #expect(LioCatalogCard.https(link) != nil, "\(link)")
        }
        for link in ["https://1.2.3.4/", "https://a./", "https://www.gov.cn?x=1", "https://www.gov.cn:/",
                     "https://www.gov.cn:70000/", "https://u@www.gov.cn/", "https://аpple.com/", "http://www.gov.cn/"] {
            #expect(LioCatalogCard.https(link) == nil, "\(link)")
        }
    }

    /// The full-screen card is shown to someone else: the traveler's own words stay off it, and a request that
    /// already says 您好 is not greeted twice.
    @Test func theFaceShownToOthersHasNoOwnWordsAndGreetsOnce() throws {
        let card = LioCatalogCard.ask(zh: "您好！我想请您帮个忙。", gloss: "Show this card.", original: "my secret words")
        let face = try #require(card.faceContent)
        #expect(!String(describing: face).contains("my secret words"))
        #expect(face.brightFace.greeting == nil)
    }

    /// A source card needs its publisher and publication day, and a card with a field the catalogue does not have
    /// is dropped.
    @Test func aSourceNeedsItsPublisherAndNoCardCarriesExtraFields() {
        var source: [String: Any] = ["kind": "source", "title": "t", "url": "https://www.nia.gov.cn/",
                                     "observed_at": "2026-12-01", "publisher": "国家移民管理局", "published_on": "2026-11-25"]
        #expect(LioCatalogCard(source) != nil)
        for (key, value) in [("publisher", String(repeating: "局", count: 61)), ("published_on", "2026-02-30")] {
            var bad = source
            bad[key] = value
            #expect(LioCatalogCard(bad) == nil, "\(key)")
        }
        source["extra"] = "x"
        #expect(LioCatalogCard(source) == nil)
        #expect(LioCatalogCardCopy.published(by: "国家移民管理局", on: "2026-11-25", language: .chinese,
                                             now: LioAttractionBookingRule.day("2026-12-10")!) == "国家移民管理局 · 11月25日发布")
    }

    /// #2836: a rich.2 row's cards reach the turn the chat draws; the traveler's words and gloss stay off the face
    /// shown to others.
    @Test func aRowsShowCardsReachTheTurn() throws {
        let card = try JSONSerialization.data(withJSONObject: ["kind": "ask", "zh": "您好！", "gloss": "Show this card.",
                                                               "original": "my words"])
        let message = LioTimelineWire.Message(id: "m1", question: "q", answer: "a", state: .completed, activity: nil,
                                              sources: [], trip: nil, memoryTags: [], rich: .init(show: [card]))
        let row = LioTimelineTurn(message, richEnabled: true)
        #expect(row.showCards.map(\.kind) == [.ask])
        #expect(LioTimelineTurn(message, richEnabled: false).showCards.isEmpty)
        let face = try #require(row.showCards.first?.faceContent)
        #expect(!String(describing: face).contains("Show this card.") && !String(describing: face).contains("my words"))
    }

    /// #2838 box 2: a source card read from the history says when its check has run out (30 days, the entry rules'
    /// review period), counted on the Beijing calendar, and says nothing before.
    @Test func aSourceCardPastItsReviewPeriodSaysSo() throws {
        func at(_ text: String, hour: Int = 12) throws -> Date {
            var calendar = Calendar(identifier: .gregorian)
            calendar.timeZone = TimeZone(identifier: "Asia/Shanghai")!
            let day = try #require(LioCatalogCard.day(text))
            return try #require(calendar.date(from: DateComponents(year: day.year, month: day.month, day: day.day, hour: hour)))
        }
        #expect(LioCatalogCardCopy.reviewDays == 30)
        #expect(try !LioCatalogCardCopy.isPastReview("2026-12-01", now: at("2026-12-01")))
        #expect(try !LioCatalogCardCopy.isPastReview("2026-12-01", now: at("2026-12-30", hour: 23)))
        #expect(try LioCatalogCardCopy.isPastReview("2026-12-01", now: at("2026-12-31", hour: 0)))
        #expect(try LioCatalogCardCopy.isPastReview("2026-12-01", now: at("2027-03-01")))
        // The year turns, and a leap day counts.
        #expect(try !LioCatalogCardCopy.isPastReview("2027-12-20", now: at("2028-01-18")))
        #expect(try LioCatalogCardCopy.isPastReview("2027-12-20", now: at("2028-01-19")))
        #expect(try !LioCatalogCardCopy.isPastReview("2028-02-01", now: at("2028-03-01")))
        #expect(try LioCatalogCardCopy.isPastReview("2028-02-01", now: at("2028-03-02")))
        // A date the card cannot read is not "past review": such a card is not drawn at all.
        #expect(LioCatalogCardCopy.isPastReview("soon") == false)
        #expect(LioCatalogCardCopy.isPastReview("2026-02-30") == false)
        let note = LioCatalogCardCopy.pastReview(.english) + LioCatalogCardCopy.pastReview(.chinese)
        #expect(note.contains("30") && note.contains("official") && note.contains("官方"))
        #expect(!note.contains("expired"), "the notice never claims the policy changed")
    }

    @Test func theCheckedDayIsWrittenForTheTraveler() {
        let now = LioAttractionBookingRule.day("2026-12-10")!
        #expect(LioCatalogCardCopy.checked("2026-12-01", language: .chinese, now: now) == "核对于 12月1日")
        #expect(LioCatalogCardCopy.checked("2026-12-01", language: .english, now: now) == "Checked on 1 Dec")
        #expect(LioCatalogCardCopy.checked("2025-03-09", language: .english, now: now) == "Checked on 9 Mar 2025")
        #expect(LioCatalogCardCopy.checked("2025-03-09", language: .chinese, now: now) == "核对于 2025年3月9日")
    }

    /// W1-0: every pick_choice and save_phrase_hint invalid example in the shared catalogue file is rejected.
    @Test func everyW1InvalidExampleIsLeftOut() throws {
        let invalid = try Self.examples().invalid.filter {
            let kind = $0.card["kind"] as? String
            return kind == "pick_choice" || kind == "save_phrase_hint"
        }
        #expect(invalid.count == 20)
        for example in invalid {
            #expect(LioCatalogCard(example.card) == nil, "\(example.id) (\(example.code ?? ""))")
        }
    }

    /// W1-0: pick_choice and save_phrase_hint decode exact fields, keep unknown/invalid cards isolated, and never
    /// produce full-screen show-the-staff face content.
    @Test func pickChoiceAndSavePhraseHintDecodeStrictlyAndStayIsolated() throws {
        let pickFull = try #require(LioCatalogCard([
            "kind": "pick_choice",
            "primary_id": "pl_bj_sample_stay_a",
            "primary_reason_keys": ["english_front_desk", "near_metro_line_2"],
            "tradeoff": "Older bathroom than newer business hotels nearby.",
            "alt_id": "pl_bj_sample_stay_b",
            "alt_when": "Choose this if you prefer a quieter courtyard room.",
            "verified_status": "verified",
        ]))
        #expect(pickFull == .pickChoice(
            primaryID: "pl_bj_sample_stay_a",
            primaryReasonKeys: ["english_front_desk", "near_metro_line_2"],
            tradeoff: "Older bathroom than newer business hotels nearby.",
            altID: "pl_bj_sample_stay_b",
            altWhen: "Choose this if you prefer a quieter courtyard room.",
            verifiedStatus: .verified
        ))
        #expect(pickFull.faceContent == nil)

        // alt_id without alt_when is valid; alt_when without alt_id or blank/invalid optional fields are rejected.
        let pickAltIDOnly = try #require(LioCatalogCard([
            "kind": "pick_choice",
            "primary_id": "pl_sh_a1",
            "primary_reason_keys": ["near_metro"],
            "tradeoff": "Busy at lunch.",
            "alt_id": "pl_sh_b2",
            "verified_status": "stale",
        ]))
        #expect(pickAltIDOnly == .pickChoice(
            primaryID: "pl_sh_a1",
            primaryReasonKeys: ["near_metro"],
            tradeoff: "Busy at lunch.",
            altID: "pl_sh_b2",
            altWhen: nil,
            verifiedStatus: .stale
        ))
        #expect(LioCatalogCard([
            "kind": "pick_choice",
            "primary_id": "pl_sh_a1",
            "primary_reason_keys": ["near_metro"],
            "tradeoff": "Busy at lunch.",
            "alt_id": "",
            "verified_status": "unknown",
        ]) == nil)
        #expect(LioCatalogCard([
            "kind": "pick_choice",
            "primary_id": "pl_sh_a1",
            "primary_reason_keys": ["near_metro"],
            "tradeoff": "Busy at lunch.",
            "alt_id": "pl_sh_b2",
            "alt_when": "",
            "verified_status": "unknown",
        ]) == nil)

        let phrase = try #require(LioCatalogCard([
            "kind": "save_phrase_hint",
            "zh": "请不要放香菜，谢谢。",
            "gloss": "No cilantro, please.",
            "phrase_kind": "custom_phrase",
        ]))
        #expect(phrase == .savePhraseHint(zh: "请不要放香菜，谢谢。", gloss: "No cilantro, please.", phraseKind: .customPhrase))
        #expect(phrase.faceContent == nil)

        // Place ID bounds.
        #expect(LioCatalogCard.placeID("pl_bj_" + String(repeating: "a", count: 58)))
        #expect(!LioCatalogCard.placeID("pl_bj_" + String(repeating: "a", count: 59)))
        #expect(!LioCatalogCard.placeID("pl_b1_a"))
        #expect(!LioCatalogCard.placeID("pl_bj_a_"))
        #expect(!LioCatalogCard.placeID("pl_bj_a-b"))
        #expect(!LioCatalogCard.placeID("pl_bj_故宫"))

        // Bad/unknown cards are dropped singly without breaking valid cards in the same list.
        let list: [Any] = [
            ["kind": "unknown_future", "foo": "bar"],
            ["kind": "pick_choice", "primary_id": "pl_bj_a", "primary_reason_keys": ["r"], "tradeoff": "t",
             "verified_status": "verified", "price": "¥500"],
            ["kind": "pick_choice", "primary_id": "pl_bj_a", "primary_reason_keys": ["r"], "tradeoff": "t",
             "verified_status": "verified"],
            ["kind": "save_phrase_hint", "zh": "你好", "gloss": "Hi", "phrase_kind": "inquiry", "save_to_memory": true],
            ["kind": "save_phrase_hint", "zh": "你好", "gloss": "Hi", "phrase_kind": "inquiry"],
            ["kind": "save_phrase_hint", "zh": "重复", "gloss": "Dup", "phrase_kind": "custom_phrase"],
            ["kind": "steps", "steps": ["第一步", "第二步"]],
        ]
        #expect(LioCatalogCard.cards(list).map(\.kind) == [.pickChoice, .savePhraseHint, .steps])
    }

    /// W1-6 / REV-3463 P2-1: Swift `singleLine` matches `cards._line_problem` / `cards._bad_char` on
    /// subdivision flags, noncharacters, and invisible/no-visible-LNPS strings.
    @Test func singleLineMatchesServerBadCharRules() {
        // Allowed subdivision flags (England, Scotland, Wales).
        let englandFlag = "\u{1F3F4}\u{E0067}\u{E0062}\u{E0065}\u{E006E}\u{E0067}\u{E007F}"
        let scotlandFlag = "\u{1F3F4}\u{E0067}\u{E0062}\u{E0073}\u{E0063}\u{E0074}\u{E007F}"
        let walesFlag = "\u{1F3F4}\u{E0067}\u{E0062}\u{E0077}\u{E006C}\u{E0073}\u{E007F}"
        #expect(LioCatalogCard.singleLine(englandFlag, maxChars: 80) == englandFlag)
        #expect(LioCatalogCard.singleLine("Visit \(scotlandFlag) & \(walesFlag)", maxChars: 80) != nil)

        // Rejected invalid tag sequence or missing cancel tag.
        let badFlag = "\u{1F3F4}\u{E0067}\u{E0062}\u{E0078}\u{E0078}\u{E0078}\u{E007F}"
        let openFlag = "\u{1F3F4}\u{E0067}\u{E0062}\u{E0065}\u{E006E}\u{E0067}"
        #expect(LioCatalogCard.singleLine(badFlag, maxChars: 80) == nil)
        #expect(LioCatalogCard.singleLine(openFlag, maxChars: 80) == nil)

        // Rejected noncharacters.
        for code: UInt32 in [0xFFFE, 0xFDD0, 0x1FFFF] {
            let text = "a" + String(Unicode.Scalar(code)!)
            #expect(LioCatalogCard.singleLine(text, maxChars: 80) == nil)
        }

        // Rejected invisible fillers / strings with no visible L/N/P/S scalar.
        for invisible in ["\u{3164}", "\u{2800}", "\u{200D}", "\u{FE0F}", "\u{0301}", "\u{E0100}", "\u{115F}", "\u{180B}"] {
            #expect(LioCatalogCard.singleLine(invisible, maxChars: 80) == nil, "should reject \(invisible.debugDescription)")
        }

        // Standard ZWJ emoji sequence with visible symbol passes.
        let emoji = "👨\u{200D}👩\u{200D}👧"
        #expect(LioCatalogCard.singleLine("Family \(emoji)", maxChars: 80) != nil)
    }

    /// W1-6: `pick_choice` resolves bilingual names from the catalog, degrades safely when missing, and enforces
    /// three distinct verification badge states without ever fabricating verification.
    @Test func pickChoicePresentationResolvesCatalogFallsBackSafelyAndSeparatesBadgeStates() throws {
        let catalogData = Data("""
        {
          "places": [
            { "id": "pl_bj_sample_a", "city": "beijing", "category": "hotel", "name_zh": "示例酒店甲", "name_en": "Sample Hotel A" },
            { "id": "pl_bj_sample_b", "city": "beijing", "category": "hotel", "name_zh": "示例酒店乙", "name_en": "Sample Hotel B" }
          ]
        }
        """.utf8)
        let catalog = LioPlaceCatalog(library: catalogData)

        let resolvedEN = LioPickChoicePresentation(
            primaryID: "pl_bj_sample_a",
            primaryReasonKeys: ["english_front_desk", "near_metro_line_2"],
            tradeoff: "Smaller lobby.",
            altID: "pl_bj_sample_b",
            altWhen: "If you prefer quieter rooms.",
            verifiedStatus: .verified,
            language: .english,
            catalog: catalog
        )
        #expect(resolvedEN.primary.isResolved)
        #expect(resolvedEN.primary.title == "Sample Hotel A")
        #expect(resolvedEN.primary.subtitle == "示例酒店甲")
        #expect(resolvedEN.alternative?.title == "Sample Hotel B")
        #expect(resolvedEN.alternative?.subtitle == "示例酒店乙")
        #expect(resolvedEN.reasons == ["English front desk", "Near metro line 2"])
        #expect(resolvedEN.badge.isVerified)
        #expect(!resolvedEN.badge.needsReview)
        #expect(resolvedEN.badge.label == "Verified")

        let resolvedZH = LioPickChoicePresentation(
            primaryID: "pl_bj_sample_a",
            primaryReasonKeys: ["english_front_desk", "custom reviewed sentence"],
            tradeoff: "大堂偏小。",
            altID: nil,
            altWhen: nil,
            verifiedStatus: .stale,
            language: .chinese,
            catalog: catalog
        )
        #expect(resolvedZH.primary.title == "示例酒店甲")
        #expect(resolvedZH.primary.subtitle == "Sample Hotel A")
        #expect(resolvedZH.reasons == ["英语前台", "custom reviewed sentence"])
        #expect(!resolvedZH.badge.isVerified)
        #expect(resolvedZH.badge.needsReview)
        #expect(resolvedZH.badge.label == "需复核")
        #expect(!resolvedZH.badge.symbol.contains("seal"))

        let missing = LioPickChoicePresentation(
            primaryID: "pl_gz_missing_place",
            primaryReasonKeys: ["step_free_entry"],
            tradeoff: "Not yet checked.",
            altID: "pl_gz_missing_alt",
            altWhen: "When arriving late.",
            verifiedStatus: .unknown,
            language: .chinese,
            catalog: catalog
        )
        #expect(!missing.primary.isResolved)
        #expect(missing.primary.title == "推荐地点")
        #expect(missing.primary.subtitle == "当前版本暂无此地点详情")
        #expect(missing.alternative?.isResolved == false)
        #expect(!missing.badge.isVerified)
        #expect(!missing.badge.needsReview)
        #expect(missing.badge.label == "未核对")
        #expect(!missing.badge.symbol.contains("seal"))
        #expect(!missing.badge.symbol.contains("checkmark"))
    }

    /// W1-6: `save_phrase_hint` builds full-screen `LioShowCardContent` on demand without changing `faceContent == nil`,
    /// and `renderableCards` preserves every supported card for non-empty mounting (REV-3463 P2-4).
    @Test func savePhraseHintBuildsShowSheetContentSeparatelyFromFaceContent() {
        let card = LioCatalogCard.savePhraseHint(
            zh: "请不要放香菜，谢谢。",
            gloss: "No cilantro, please.",
            phraseKind: .customPhrase
        )
        #expect(card.faceContent == nil)
        let sheet = LioCatalogCard.phraseShowCardContent(zh: "请不要放香菜，谢谢。", gloss: "No cilantro, please.")
        #expect(sheet.mainZH == "请不要放香菜，谢谢。")
        #expect(sheet.english == ["No cilantro, please."])
        #expect(LioCatalogCardCopy.phraseTitle(.customPhrase, .english) == "Useful phrase")
        #expect(LioCatalogCardCopy.phraseTitle(.inquiry, .chinese) == "询问短句")
        #expect(LioCatalogCardCopy.savePhraseConfirmMessage(.english).contains("not be added to Lio’s memory"))
        #expect(LioCatalogCardCopy.savePhraseConfirmMessage(.chinese).contains("不会写入 Lio 的长期记忆"))
        #expect(LioCatalogCardCopy.savePhraseFailedNotice(.english) == "Not saved to Chinese Cards. Please try again.")
        #expect(LioCatalogCardCopy.savePhraseFailedNotice(.chinese) == "未能存到「中文出示卡」，请重试。")
        #expect(LioCatalogCard.renderableCards([card]).count == 1)
        #expect(LioCatalogCard.renderableCards([]).isEmpty)
    }

    /// W1-6-FIX / P1-1: `save_phrase_hint` never marks saved when the session is invalid, the host handler is
    /// missing, or the host returns `false`; retry stays enabled until the host explicitly returns `true`.
    @MainActor
    @Test func savePhraseActionAndStateNeverFakeSuccessAndAllowRetry() throws {
        let request = LioSavePhraseRequest(
            zh: "请问洗手间在哪里？",
            gloss: "Where is the restroom?",
            phraseKind: .inquiry
        )
        let other = LioSavePhraseRequest(
            zh: "谢谢。",
            gloss: "Thank you.",
            phraseKind: .customPhrase
        )

        // No host handler -> guarded action is nil (button stays hidden), and state still fails closed.
        #expect(LioSavePhraseAction.guarded(isSessionValid: { true }, handler: nil) == nil)
        var nilState = LioSavePhraseState()
        let nilSaved = nilState.confirmSave(request, using: nil)
        #expect(!nilSaved)
        #expect(!nilState.isSaved(request))
        #expect(nilState.didFail(request))

        // Session invalid -> returns false without invoking host, never marks saved, allows retry after recovery.
        @MainActor final class SaveSpy {
            var sessionValid = false
            var hostCalls = 0
            var hostResult = false
        }
        let spy = SaveSpy()
        let hostAction = LioSavePhraseAction { _ in
            spy.hostCalls += 1
            return spy.hostResult
        }
        let maybeGuarded = LioSavePhraseAction.guarded(
            isSessionValid: { spy.sessionValid },
            handler: hostAction
        )
        let guarded = try #require(maybeGuarded)

        var state = LioSavePhraseState()
        let savedWhileInvalid = state.confirmSave(request, using: guarded)
        #expect(!savedWhileInvalid)
        #expect(spy.hostCalls == 0)
        #expect(!state.isSaved(request))
        #expect(state.didFail(request))

        // Session recovers, but host persistence returns false -> still unsaved and retry remains enabled.
        spy.sessionValid = true
        let savedWhenHostFails = state.confirmSave(request, using: guarded)
        #expect(!savedWhenHostFails)
        #expect(spy.hostCalls == 1)
        #expect(!state.isSaved(request))
        #expect(state.didFail(request))
        #expect(!state.didFail(other))

        // Retry succeeds -> marked saved, failure clears, and another request stays unaffected.
        spy.hostResult = true
        let savedOnRetry = state.confirmSave(request, using: guarded)
        #expect(savedOnRetry)
        #expect(spy.hostCalls == 2)
        #expect(state.isSaved(request))
        #expect(!state.didFail(request))
        #expect(!state.isSaved(other))

        // Re-confirming an already saved request is a no-op and does not invoke the host again.
        let savedAgain = state.confirmSave(request, using: guarded)
        #expect(savedAgain)
        #expect(spy.hostCalls == 2)

        // Equatable wrapper identity keeps the same action equal without closure comparison.
        #expect(hostAction == hostAction)
        #expect(hostAction != LioSavePhraseAction { _ in true })
    }

    /// W1-6-FIX / P1-1 & P2-5: content-derived card identities stay stable when cards are inserted or removed.
    @Test func catalogCardIdentitiesStayStableAcrossInsertionsAndRemovals() {
        let phrase = LioCatalogCard.savePhraseHint(zh: "请结账。", gloss: "Check, please.", phraseKind: .customPhrase)
        let steps = LioCatalogCard.steps(["进站", "安检"], destinationZH: "地铁")
        let duplicatePhrase = LioCatalogCard.savePhraseHint(zh: "请结账。", gloss: "Check, please.", phraseKind: .customPhrase)

        let original = LioCatalogCard.identify([phrase, duplicatePhrase])
        let shifted = LioCatalogCard.identify([steps, phrase, duplicatePhrase])

        #expect(original.count == 2)
        #expect(original[0].id != original[1].id)
        #expect(shifted[1].id == original[0].id)
        #expect(shifted[2].id == original[1].id)
    }

    /// W2-1: every `shop_assist` invalid example in the shared catalogue file is rejected.
    @Test func everyShopAssistInvalidExampleIsLeftOut() throws {
        let invalid = try Self.examples().invalid.filter {
            ($0.card["kind"] as? String) == "shop_assist"
        }
        #expect(invalid.count == 20)
        for example in invalid {
            #expect(LioCatalogCard(example.card) == nil, "\(example.id) (\(example.code ?? ""))")
        }
    }

    /// W2-1: `shop_assist` decodes strictly, keeps `faceContent == nil`, opens a pure Chinese inquiry show card only
    /// on demand, rejects unknown fields (including `questions_zh`, `url`, `is_fake`, `is_scam`, `authenticity`),
    /// and isolates malformed/duplicate cards from valid siblings.
    @Test func shopAssistDecodesStrictlyMatchesServerRulesAndKeepsPureChineseShowSheet() throws {
        let full = try #require(LioCatalogCard([
            "kind": "shop_assist",
            "item_label": "Jasmine Tea Tin 100g",
            "price_verdict_scope": "sample_compared",
            "spec_checks": ["brand:match", "model:unknown", "variant:mismatch", "qty:match", "warranty:unknown"],
            "barcode": "6901234567890",
            "quoted_price_cny": "198.50",
            "search_keywords_zh": ["茉莉花茶 100g 礼盒", "品牌 茉莉花茶 规格"],
            "inquiry_zh": "请问含税吗？有正式小票和退换规则说明吗？",
        ]))
        #expect(full == .shopAssist(
            itemLabel: "Jasmine Tea Tin 100g",
            priceVerdictScope: .sampleCompared,
            specChecks: [
                .init(key: .brand, status: .match),
                .init(key: .model, status: .unknown),
                .init(key: .variant, status: .mismatch),
                .init(key: .qty, status: .match),
                .init(key: .warranty, status: .unknown),
            ],
            barcode: "6901234567890",
            quotedPriceCNY: "198.50",
            searchKeywordsZH: ["茉莉花茶 100g 礼盒", "品牌 茉莉花茶 规格"],
            inquiryZH: "请问含税吗？有正式小票和退换规则说明吗？"
        ))
        #expect(full.faceContent == nil)
        #expect(full.isRenderable)
        #expect(LioCatalogCard.renderableCards([full]).count == 1)

        // On-demand inquiry show card contains pure Chinese text only.
        let sheet = LioCatalogCard.shopAssistShowCardContent(inquiryZH: "请问含税吗？有正式小票和退换规则说明吗？")
        #expect(sheet.mainZH == "请问含税吗？有正式小票和退换规则说明吗？")
        #expect(sheet.detailsZH.isEmpty)
        #expect(sheet.english.isEmpty)
        #expect(sheet.noteZH == nil)
        #expect(sheet.noteEN == nil)
        #expect(sheet.brightFace.greeting == "您好：")

        // Optional fields may be NSNull, never wrong types.
        let nulls = try #require(LioCatalogCard([
            "kind": "shop_assist",
            "item_label": "Silk Scarf",
            "price_verdict_scope": "local_only",
            "spec_checks": ["brand:unknown"],
            "barcode": NSNull(),
            "quoted_price_cny": NSNull(),
            "search_keywords_zh": NSNull(),
            "inquiry_zh": NSNull(),
        ]))
        #expect(nulls == .shopAssist(
            itemLabel: "Silk Scarf",
            priceVerdictScope: .localOnly,
            specChecks: [.init(key: .brand, status: .unknown)],
            barcode: nil,
            quotedPriceCNY: nil,
            searchKeywordsZH: nil,
            inquiryZH: nil
        ))
        #expect(LioCatalogCard([
            "kind": "shop_assist", "item_label": "Tea", "price_verdict_scope": "local_only",
            "spec_checks": ["brand:match"], "barcode": 6901234567890,
        ]) == nil)
        #expect(LioCatalogCard([
            "kind": "shop_assist", "item_label": "Tea", "price_verdict_scope": "local_only",
            "spec_checks": ["brand:match"], "quoted_price_cny": 198.5,
        ]) == nil)
        #expect(LioCatalogCard([
            "kind": "shop_assist", "item_label": "Tea", "price_verdict_scope": "local_only",
            "spec_checks": ["brand:match"], "search_keywords_zh": "茉莉花茶",
        ]) == nil)
        #expect(LioCatalogCard([
            "kind": "shop_assist", "item_label": "Tea", "price_verdict_scope": "local_only",
            "spec_checks": ["brand:match"], "inquiry_zh": ["请问含税吗？"],
        ]) == nil)

        // Exact boundaries for barcode, quoted_price_cny (13 integer digits max), lengths, and spec_checks.
        let maxValid = LioCatalogCard([
            "kind": "shop_assist",
            "item_label": String(repeating: "A", count: 80),
            "price_verdict_scope": "unverified",
            "spec_checks": ["brand:match", "model:mismatch", "variant:unknown", "qty:match", "warranty:unknown"],
            "barcode": "AbC0123456789" + String(repeating: "X", count: 19),
            "quoted_price_cny": "9999999999999.99",
            "search_keywords_zh": [
                String(repeating: "词", count: 40),
                String(repeating: "茶", count: 40),
                String(repeating: "礼", count: 40),
                String(repeating: "盒", count: 40),
            ],
            "inquiry_zh": String(repeating: "询", count: 120),
        ])
        #expect(maxValid != nil)

        for okPrice in ["0", "0.5", "0.50", "12", "199.5", "199.50", "1234567890123", "1234567890123.45"] {
            #expect(LioCatalogCard.isQuotedPriceCNY(okPrice), "\(okPrice)")
        }
        for badPrice in ["", "-1", "+1", "00", "007", "01.5", "10.", ".5", "10.123", "¥10", "abc",
                         "12345678901234", "12345678901234.5", "1234567890123456", "1.2.3", " 10", "10 ", "１０"] {
            #expect(!LioCatalogCard.isQuotedPriceCNY(badPrice), "\(badPrice)")
            #expect(LioCatalogCard([
                "kind": "shop_assist", "item_label": "Tea", "price_verdict_scope": "local_only",
                "spec_checks": ["brand:match"], "quoted_price_cny": badPrice,
            ]) == nil, "\(badPrice)")
        }

        #expect(LioCatalogCard.isASCIIAlnum("A"))
        #expect(LioCatalogCard.isASCIIAlnum(String(repeating: "Z", count: 32)))
        for badBarcode in ["", String(repeating: "Z", count: 33), "690-123", "690 123", "６９０", "abc_123"] {
            #expect(!LioCatalogCard.isASCIIAlnum(badBarcode), "\(badBarcode)")
        }

        for badSpec in [["brand"], ["brand:"], [":match"], ["brand:match:extra"], ["price:match"], ["brand:ok"],
                        ["brand:match", "brand:mismatch"], []] {
            #expect(LioCatalogCard([
                "kind": "shop_assist", "item_label": "Tea", "price_verdict_scope": "local_only",
                "spec_checks": badSpec,
            ]) == nil, "\(badSpec)")
        }
        // Length overflows and duplicates.
        #expect(LioCatalogCard([
            "kind": "shop_assist", "item_label": String(repeating: "A", count: 81),
            "price_verdict_scope": "local_only", "spec_checks": ["brand:match"],
        ]) == nil)
        #expect(LioCatalogCard([
            "kind": "shop_assist", "item_label": "Tea", "price_verdict_scope": "local_only",
            "spec_checks": ["brand:match"], "inquiry_zh": String(repeating: "询", count: 121),
        ]) == nil)
        #expect(LioCatalogCard([
            "kind": "shop_assist", "item_label": "Tea", "price_verdict_scope": "local_only",
            "spec_checks": ["brand:match"], "search_keywords_zh": ["茉莉花茶", "茉莉花茶"],
        ]) == nil)
        #expect(LioCatalogCard([
            "kind": "shop_assist", "item_label": "Tea", "price_verdict_scope": "local_only",
            "spec_checks": ["brand:match"], "search_keywords_zh": [String(repeating: "词", count: 41)],
        ]) == nil)

        // Forbidden claim parity with backend `test_shop_assist_boundaries_claims_and_forbidden_fields`.
        for badClaim in [
            "假货茶叶", "疑似诈骗", "正品保证", "fake bag", "total scam", "guaranteed authentic",
            "f\u{200D}ake bag", "假\u{200D}货", "正\u{FE0F}品保证", "is_fake", "tea_scam", "fake_bag",
            "fake\u{200D}bag", "tea\u{200D}fake", "fake\u{FE0F}bag",
            "guaranteed_authentic", "guaranteed__authentic", "guaranteed_genuine",
            "100%_authentic", "100%_genuine", "100%_real",
            "knock_off", "rip_off", "knock\u{200D}off", "rip\u{200D}off",
            "definitely_authentic", "definitely_real", "verified_authentic", "certified_authentic",
            "\u{FF46}\u{200D}\u{FF41}\u{FF4B}\u{FF45}", "fakes", "scams", "scammer",
            "100% genuine", "100% real", "guaranteed genuine", "guaranteed real",
            "definitely authentic", "certified authentic",
        ] {
            #expect(LioCatalogCard.hasForbiddenShopClaim(badClaim), "\(badClaim.debugDescription)")
            #expect(LioCatalogCard([
                "kind": "shop_assist", "item_label": badClaim,
                "price_verdict_scope": "sample_compared", "spec_checks": ["brand:unknown"],
            ]) == nil, "item_label: \(badClaim.debugDescription)")
            #expect(LioCatalogCard([
                "kind": "shop_assist", "item_label": "Tea",
                "price_verdict_scope": "sample_compared", "spec_checks": ["brand:unknown"],
                "search_keywords_zh": [badClaim],
            ]) == nil, "keyword: \(badClaim.debugDescription)")
            #expect(LioCatalogCard([
                "kind": "shop_assist", "item_label": "Tea",
                "price_verdict_scope": "sample_compared", "spec_checks": ["brand:unknown"],
                "inquiry_zh": badClaim,
            ]) == nil, "inquiry: \(badClaim.debugDescription)")
        }
        for okClaim in [
            "Jasmine Tea Tin 100g", "tea_house_gift_box", "100%_cotton_tote",
            "茶\u{200D}叶", "茶\u{FE0F}叶", "authentic_craft_tea", "real_silk_scarf",
        ] {
            #expect(!LioCatalogCard.hasForbiddenShopClaim(okClaim), "\(okClaim.debugDescription)")
            #expect(LioCatalogCard([
                "kind": "shop_assist", "item_label": okClaim,
                "price_verdict_scope": "sample_compared", "spec_checks": ["brand:unknown"],
            ]) != nil, "\(okClaim.debugDescription)")
        }

        // Unknown fields (including questions_zh) and duplicates are dropped singly while valid cards remain.
        let list: [Any] = [
            ["kind": "shop_assist", "item_label": "Tea", "price_verdict_scope": "local_only",
             "spec_checks": ["brand:match"], "url": "https://example.com/"],
            ["kind": "shop_assist", "item_label": "Tea", "price_verdict_scope": "local_only",
             "spec_checks": ["brand:match"], "is_fake": false],
            ["kind": "shop_assist", "item_label": "Tea", "price_verdict_scope": "local_only",
             "spec_checks": ["brand:match"], "is_scam": true],
            ["kind": "shop_assist", "item_label": "Tea", "price_verdict_scope": "local_only",
             "spec_checks": ["brand:match"], "authenticity": "verified"],
            ["kind": "shop_assist", "item_label": "Tea", "price_verdict_scope": "local_only",
             "spec_checks": ["brand:match"], "questions_zh": ["含税吗？"]],
            ["kind": "shop_assist", "item_label": "Jasmine Tea", "price_verdict_scope": "local_only",
             "spec_checks": ["brand:match"]],
            ["kind": "shop_assist", "item_label": "Duplicate", "price_verdict_scope": "unverified",
             "spec_checks": ["qty:unknown"]],
            ["kind": "steps", "steps": ["进店核对标签", "保留小票"]],
        ]
        #expect(LioCatalogCard.cards(list).map(\.kind) == [.shopAssist, .steps])

        // Bilingual copy stays neutral with no authenticity/fraud verdicts or seal icons.
        #expect(LioCatalogCardCopy.shopAssistTitle(.english) == "Shopping check")
        #expect(LioCatalogCardCopy.shopAssistTitle(.chinese) == "购物核对")
        for basis in [LioCatalogCard.PriceVerdictScope.localOnly, .sampleCompared, .unverified] {
            for lang in [LioLanguage.english, .chinese] {
                let badge = LioCatalogCardCopy.shopPriceBasisBadge(basis, lang)
                #expect(!badge.symbol.contains("seal"))
                #expect(!LioCatalogCard.hasForbiddenShopClaim(badge.label))
            }
        }
        #expect(LioCatalogCardCopy.shopNeutralNote(.english).contains("Does not judge authenticity"))
        #expect(LioCatalogCardCopy.shopNeutralNote(.chinese).contains("不作真假鉴定"))
        #expect(LioCatalogCardCopy.shopSpecKeyLabel(.warranty, .chinese) == "保修")
        #expect(LioCatalogCardCopy.shopSpecStatus(.mismatch, .english).label == "Differs")
    }
}
