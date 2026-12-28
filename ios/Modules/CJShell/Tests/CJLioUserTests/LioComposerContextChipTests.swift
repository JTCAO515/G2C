import Foundation
import Testing
@testable import CJLioUser

/// W1-6: invariants for the cross-page removable `LioComposerContextChip` and its ephemeral store.
@MainActor
struct LioComposerContextChipTests {
    @Test func validatesFieldsAndFallsBackAcrossMissingSingleLanguageLabel() throws {
        #expect(LioComposerContextChip(kind: .place, id: "", labelZH: "故宫", labelEN: "Forbidden City", ownerAccountID: "acct-a") == nil)
        #expect(LioComposerContextChip(kind: .place, id: "pl_bj_gugong", labelZH: "故宫", labelEN: "Forbidden City", ownerAccountID: "") == nil)
        #expect(LioComposerContextChip(kind: .place, id: "pl_bj_gugong", labelZH: "   ", labelEN: "\n\t", ownerAccountID: "acct-a") == nil)
        #expect(LioComposerContextChip(kind: .place, id: "bad\nid", labelZH: "故宫", labelEN: "Forbidden City", ownerAccountID: "acct-a") == nil)

        let zhOnly = try #require(LioComposerContextChip(
            kind: .tripStop,
            id: "stop-1",
            labelZH: " 景山公园\n ",
            labelEN: "",
            ownerAccountID: "acct-a"
        ))
        #expect(zhOnly.label(.chinese) == "景山公园")
        #expect(zhOnly.label(.english) == "景山公园")

        let enOnly = try #require(LioComposerContextChip(
            kind: .scanAsset,
            id: "scan-1",
            labelZH: "",
            labelEN: "Menu photo",
            ownerAccountID: "acct-a"
        ))
        #expect(enOnly.label(.chinese) == "Menu photo")
        #expect(enOnly.label(.english) == "Menu photo")
    }

    @Test func replaceRemoveEndTripAndAccountSwitchClearImmediately() throws {
        let store = LioComposerContextChipStore()
        let placeA = try #require(LioComposerContextChip(
            kind: .place,
            id: "pl_bj_sample_a",
            labelZH: "示例景点",
            labelEN: "Sample Sight",
            ownerAccountID: "acct-a"
        ))
        let hotelA = try #require(LioComposerContextChip(
            kind: .hotel,
            id: "hotel-123",
            labelZH: "示例酒店",
            labelEN: "Sample Hotel",
            ownerAccountID: "acct-a"
        ))

        // Attach & replace (换对象覆盖).
        #expect(store.attach(placeA, currentAccountID: "acct-a"))
        #expect(store.visibleChip(forAccountID: "acct-a") == placeA)
        #expect(store.attach(hotelA, currentAccountID: "acct-a"))
        #expect(store.visibleChip(forAccountID: "acct-a") == hotelA)

        // Manual remove (点 × 手动移除).
        store.remove()
        #expect(store.visibleChip(forAccountID: "acct-a") == nil)

        // End trip via explicit call (结束旅行).
        #expect(store.attach(placeA, currentAccountID: "acct-a"))
        store.endTrip()
        #expect(store.visibleChip(forAccountID: "acct-a") == nil)

        // End trip via trip state transition (active -> inactive).
        store.syncTripState(hasActiveTrip: true, endedPlanIDs: [])
        #expect(store.attach(hotelA, currentAccountID: "acct-a"))
        store.syncTripState(hasActiveTrip: false, endedPlanIDs: [])
        #expect(store.visibleChip(forAccountID: "acct-a") == nil)

        // End trip via newly ended plan ID while another plan remains active.
        store.syncTripState(hasActiveTrip: true, endedPlanIDs: ["plan-old"])
        #expect(store.attach(placeA, currentAccountID: "acct-a"))
        store.syncTripState(hasActiveTrip: true, endedPlanIDs: ["plan-old", "plan-current"])
        #expect(store.visibleChip(forAccountID: "acct-a") == nil)

        // Account switch clears immediately even if owner matches later.
        #expect(store.attach(placeA, currentAccountID: "acct-a"))
        store.syncAccount(to: "acct-b")
        #expect(store.visibleChip(forAccountID: "acct-b") == nil)
        #expect(store.visibleChip(forAccountID: "acct-a") == nil)

        // Sign-out clears immediately.
        #expect(store.attach(try #require(LioComposerContextChip(
            kind: .tripStop,
            id: "stop-b",
            labelZH: "外滩",
            labelEN: "The Bund",
            ownerAccountID: "acct-b"
        )), currentAccountID: "acct-b"))
        store.signOut()
        #expect(store.visibleChip(forAccountID: "acct-b") == nil)
        #expect(store.visibleChip(forAccountID: nil) == nil)
    }

    @Test func syncAccountAndAttachTrimWhitespaceConsistentlyWithInit() throws {
        let store = LioComposerContextChipStore()
        let chipA = try #require(LioComposerContextChip(
            kind: .place,
            id: "pl_bj_sample_trim",
            labelZH: "示例地点",
            labelEN: "Sample Place",
            ownerAccountID: "  acct-a \n"
        ))
        #expect(chipA.ownerAccountID == "acct-a")

        // Leading/trailing whitespace matches the normalized account ID.
        #expect(store.attach(chipA, currentAccountID: "  acct-a\t"))
        store.syncAccount(to: "\nacct-a  ")
        #expect(store.visibleChip(forAccountID: "acct-a") == chipA)

        // Whitespace-only account ID clears state just like signed-out `nil`.
        store.syncAccount(to: "   \t\n")
        #expect(store.visibleChip(forAccountID: "acct-a") == nil)
        #expect(store.boundAccountID == nil)

        // Embedded newline/control fails closed and clears state.
        #expect(store.attach(chipA, currentAccountID: "acct-a"))
        store.syncAccount(to: "acct-a\nspoof")
        #expect(store.visibleChip(forAccountID: "acct-a") == nil)
        #expect(store.boundAccountID == nil)
    }

    @Test func mismatchedOwnerNeverAttachesRendersOrComposesIntoSend() throws {
        let store = LioComposerContextChipStore()
        let chipA = try #require(LioComposerContextChip(
            kind: .place,
            id: "pl_sh_sample_a",
            labelZH: "外滩",
            labelEN: "The Bund",
            ownerAccountID: "acct-a"
        ))

        // Reject attaching another account's chip or attaching while signed out.
        #expect(!store.attach(chipA, currentAccountID: "acct-b"))
        #expect(!store.attach(chipA, currentAccountID: nil))
        #expect(!store.attach(chipA, currentAccountID: ""))
        #expect(store.chip == nil)

        // Even if a chip is owned by acct-a, querying as acct-b / nil / "" never renders or leaks into outgoing text.
        #expect(store.attach(chipA, currentAccountID: "acct-a"))
        #expect(store.visibleChip(forAccountID: "acct-b") == nil)
        #expect(store.visibleChip(forAccountID: nil) == nil)
        #expect(store.visibleChip(forAccountID: "") == nil)
        #expect(store.explicitReference(forAccountID: "acct-b") == nil)
        #expect(store.composedMessage(draft: "How do I get there?", language: .english, currentAccountID: "acct-b")
            == "How do I get there?")
        #expect(store.composedMessage(draft: "怎么去？", language: .chinese, currentAccountID: nil) == "怎么去？")

        // Matching owner gets only the minimal explicit reference once.
        let composedEN = store.composedMessage(draft: "How do I get there?", language: .english, currentAccountID: "acct-a")
        #expect(composedEN == "[About Place: The Bund]\nHow do I get there?")
        #expect(!composedEN.contains("acct-a"))
        let composedZH = store.composedMessage(draft: "怎么去？", language: .chinese, currentAccountID: "acct-a")
        #expect(composedZH == "【当前引用 · 地点：外滩】\n怎么去？")
        #expect(!composedZH.contains("acct-a"))

        // Double-composition does not duplicate the prefix; blank draft is untouched.
        #expect(store.composedMessage(draft: composedEN, language: .english, currentAccountID: "acct-a") == composedEN)
        #expect(store.composedMessage(draft: "   ", language: .english, currentAccountID: "acct-a") == "   ")
    }

    @Test func hotelAndPlaceFactoriesExcludeRoomNumberPhoneAddressAndCoordinates() throws {
        let taxiPlace = LioTaxiPlace(
            nameZH: "示例静安酒店",
            nameEN: "Sample Jing'an Hotel",
            addressZH: "静安区示例路88号",
            addressEN: "88 Sample Rd, Jing'an",
            coordinate: .init(latitude: 31.2243, longitude: 121.4451, referenceSystem: .gcj02)
        )
        let stayHotel = LioStayHotel(
            place: taxiPlace,
            roomNumber: "1809",
            phone: "+86-21-5555-0199",
            source: .manual
        )
        let hotelChip = try #require(LioComposerContextChip.hotel(stayHotel, ownerAccountID: "acct-a"))
        let hotelDump = "\(hotelChip) \(hotelChip.composedMessage(draft: "Take me back", language: .english, currentAccountID: "acct-a"))"
        #expect(hotelChip.kind == .hotel)
        #expect(hotelChip.labelZH == "示例静安酒店")
        #expect(hotelChip.labelEN == "Sample Jing'an Hotel")
        #expect(!hotelDump.contains("1809"))
        #expect(!hotelDump.contains("5555"))
        #expect(!hotelDump.contains("88号"))
        #expect(!hotelDump.contains("31.2243"))
        #expect(!hotelDump.contains("121.4451"))

        let ref = try #require(hotelChip.explicitReference(forAccountID: "acct-a"))
        #expect(ref.kind == .hotel)
        #expect(ref.labelZH == "示例静安酒店")
        #expect(ref.labelEN == "Sample Jing'an Hotel")
        #expect(!String(describing: ref).contains("acct-a"))
    }

    @Test func placeFactoryUsesOnlyPlaceIDAndBilingualNames() throws {
        let json = """
        {
          "id": "pl_bj_sample_park",
          "city": "beijing",
          "category": "attraction",
          "name_zh": "示例公园",
          "name_en": "Sample Park",
          "address_zh": "私密测试地址 1 号",
          "foreigner_tips_zh": ["不要带入引用"]
        }
        """
        let place = try JSONDecoder().decode(LioPlace.self, from: Data(json.utf8))
        let chip = try #require(LioComposerContextChip.place(place, ownerAccountID: "acct-z"))
        #expect(chip.kind == .place)
        #expect(chip.id == "pl_bj_sample_park")
        #expect(chip.labelZH == "示例公园")
        #expect(chip.labelEN == "Sample Park")
        let composed = chip.composedMessage(draft: "Is it open?", language: .english, currentAccountID: "acct-z")
        #expect(composed == "[About Place: Sample Park]\nIs it open?")
        #expect(!composed.contains("私密测试地址"))
        #expect(!composed.contains("不要带入引用"))
        #expect(!composed.contains("acct-z"))
    }

    @Test func allSevenLanguagesProduceLocalizedKindTitlesPromptReferencesAndAccessibilityCopy() throws {
        let chip = try #require(LioComposerContextChip(
            kind: .place,
            id: "pl_sh_bund",
            labelZH: "外滩",
            labelEN: "The Bund",
            ownerAccountID: "acct-7"
        ))

        let expectedKindTitles: [LioLanguage: [LioComposerContextChip.Kind: String]] = [
            .english: [.place: "Place", .hotel: "Hotel", .tripStop: "Trip stop", .scanAsset: "Scan", .city: "City", .trip: "Trip"],
            .chinese: [.place: "地点", .hotel: "酒店", .tripStop: "行程站", .scanAsset: "扫描", .city: "城市", .trip: "行程"],
            .french: [.place: "Lieu", .hotel: "Hôtel", .tripStop: "Étape", .scanAsset: "Scan", .city: "Ville", .trip: "Voyage"],
            .japanese: [.place: "場所", .hotel: "ホテル", .tripStop: "立ち寄り先", .scanAsset: "スキャン", .city: "都市", .trip: "旅行"],
            .russian: [.place: "Место", .hotel: "Отель", .tripStop: "Пункт маршрута", .scanAsset: "Скан", .city: "Город", .trip: "Поездка"],
            .spanish: [.place: "Lugar", .hotel: "Hotel", .tripStop: "Parada", .scanAsset: "Escaneo", .city: "Ciudad", .trip: "Viaje"],
            .korean: [.place: "장소", .hotel: "호텔", .tripStop: "경유지", .scanAsset: "스캔", .city: "도시", .trip: "여행"],
            .german: [.place: "Ort", .hotel: "Hotel", .tripStop: "Reisestopp", .scanAsset: "Scan", .city: "Stadt", .trip: "Reise"],
        ]

        let expectedPromptRefs: [LioLanguage: String] = [
            .english: "[About Place: The Bund]",
            .chinese: "【当前引用 · 地点：外滩】",
            .french: "[À propos · Lieu : The Bund]",
            .japanese: "【参照 · 場所：The Bund】",
            .russian: "[Тема · Место: The Bund]",
            .spanish: "[Sobre · Lugar: The Bund]",
            .korean: "[관련 장소: The Bund]",
            .german: "[Bezug · Ort: The Bund]",
        ]

        let expectedHints: [LioLanguage: String] = [
            .english: "Sent with this message only. Never saved to memory.",
            .chinese: "仅随本条消息发送，不会写入长期记忆。",
            .french: "Envoyé uniquement avec ce message. Jamais enregistré dans la mémoire.",
            .japanese: "このメッセージにのみ添付して送信され、長期記憶には保存されません。",
            .russian: "Отправляется только с этим сообщением. Не сохраняется в памяти.",
            .spanish: "Se envía solo con este mensaje. Nunca se guarda en la memoria.",
            .korean: "이 메시지와 함께만 전송되며 장기 기억에 저장되지 않습니다.",
            .german: "Wird nur mit dieser Nachricht gesendet. Nicht im Speicher abgelegt.",
        ]

        let expectedRemoveLabels: [LioLanguage: String] = [
            .english: "Remove attached reference",
            .chinese: "移除当前引用",
            .french: "Supprimer la référence jointe",
            .japanese: "添付した参照を削除",
            .russian: "Удалить прикреплённую ссылку",
            .spanish: "Eliminar referencia adjunta",
            .korean: "첨부된 참조 제거",
            .german: "Angehängten Bezug entfernen",
        ]

        #expect(Set(LioLanguage.allCases).count == 8)
        for language in LioLanguage.allCases {
            for kind in LioComposerContextChip.Kind.allCases {
                let title = kind.title(language)
                #expect(!title.isEmpty)
                #expect(title == expectedKindTitles[language]?[kind], "\(language.bcp47) \(kind.rawValue)")
            }

            let expectedLabel = language == .chinese ? "外滩" : "The Bund"
            #expect(chip.label(language) == expectedLabel)
            #expect(chip.kindTitle(language) == expectedKindTitles[language]?[.place])
            #expect(chip.promptReference(for: language) == expectedPromptRefs[language], "\(language.bcp47)")

            let composed = chip.composedMessage(draft: "Open now?", language: language, currentAccountID: "acct-7")
            #expect(composed == "\(expectedPromptRefs[language]!)\nOpen now?")
            #expect(chip.composedMessage(draft: composed, language: language, currentAccountID: "acct-7") == composed)
            #expect(!composed.contains("acct-7"))

            let hint = LioComposerContextChip.accessibilityHint(language)
            #expect(!hint.isEmpty)
            #expect(hint == expectedHints[language], "\(language.bcp47)")

            let removeLabel = LioComposerContextChip.removeAccessibilityLabel(language)
            #expect(!removeLabel.isEmpty)
            #expect(removeLabel == expectedRemoveLabels[language], "\(language.bcp47)")
        }
    }
}
