import Foundation
import Testing
@testable import CJLioUser

/// The allergy card the traveller confirms (JT 2026-12-18): the offer carries keys only, the traveller picks and
/// confirms, and the card for the staff is JT's sentence with the confirmed names and nothing else.
struct LioAllergyOfferTests {
    private let all = LioFoodAllergen.allCases

    private func offer(_ items: Any, extra: [String: Any] = [:]) -> [String: Any] {
        ["kind": "allergy_offer", "items": items].merging(extra) { a, _ in a }
    }

    // MARK: the switch and the wire

    @Test func theSwitchIsOffUnlessTheBuildSaysYes() {
        #expect(LioAllergyOfferFeature.infoKey == "G2CAllergyOfferEnabled")
        #expect(!LioAllergyOfferFeature.enabled(infoValue: nil))
        #expect(!LioAllergyOfferFeature.enabled(infoValue: "NO"))
        #expect(!LioAllergyOfferFeature.enabled(infoValue: true))
        #expect(LioAllergyOfferFeature.enabled(infoValue: "YES"))
        #if !DEBUG
        #expect(!LioAllergyOfferFeature.enabledInBuild)
        #endif
    }

    @Test func theWireKeysAreTheAppsOwnNineInTheirOrder() {
        #expect(all.map(\.rawValue) == ["peanut", "treeNuts", "shellfish", "fish", "egg", "milk", "wheat", "soy", "sesame"])
    }

    @Test func anOfferWithKeysIsReadWithKnownKeysOnceEachInListOrder() {
        let cards = LioCatalogCard.cards([offer(["sesame", "peanut", "gluten", "peanut", "Peanut", ""])], allergyOffer: true)
        #expect(cards == [.allergyOffer(items: [.peanut, .sesame])])
        #expect(cards.first?.faceContent == nil)
    }

    @Test func noItemsIsAValidOfferTheTravellerFillsIn() {
        #expect(LioCatalogCard.cards([offer([Any]())], allergyOffer: true) == [.allergyOffer(items: [])])
        #expect(LioCatalogCard.cards([offer(all.map(\.rawValue))], allergyOffer: true) == [.allergyOffer(items: all)])
    }

    @Test func anOfferThatCarriesWordsOrIsMalformedIsLeftOut() {
        // A field the catalogue does not have drops the card: no zh, gloss, original or any other text.
        for extra in [["zh": "花生"], ["gloss": "x"], ["original": "I'm allergic to peanuts"], ["text": "x"]] as [[String: Any]] {
            #expect(LioCatalogCard.cards([offer(["peanut"], extra: extra)], allergyOffer: true).isEmpty)
        }
        #expect(LioCatalogCard.cards([offer("peanut")], allergyOffer: true).isEmpty)
        #expect(LioCatalogCard.cards([offer(["peanut", 3])], allergyOffer: true).isEmpty)
        #expect(LioCatalogCard.cards([["kind": "allergy_offer"]], allergyOffer: true).isEmpty)
        // More than nine entries is not a card the server makes.
        #expect(LioCatalogCard.cards([offer(all.map(\.rawValue) + ["peanut"])], allergyOffer: true).isEmpty)
    }

    @Test func withTheSwitchOffTheOfferIsLeftOutAndOtherCardsStay() {
        let steps: [String: Any] = ["kind": "steps", "steps": ["a", "b"]]
        let cards = LioCatalogCard.cards([offer(["peanut"]), steps], allergyOffer: false)
        #expect(cards.map(\.kind) == [.steps])
        #expect(LioCatalogCard.cards([offer(["peanut"]), steps], allergyOffer: true).map(\.kind) == [.allergyOffer, .steps])
        // One offer per answer.
        #expect(LioCatalogCard.cards([offer(["peanut"]), offer(["fish"])], allergyOffer: true).count == 1)
    }

    // MARK: the card for the staff

    @Test func theFlippedStaffCardHasOnlyTheConfirmedSentence() throws {
        let card = try #require(LioAllergyStaffCard.content([.peanut]))
        #expect(card.brightFace.greeting == nil)
        #expect(card.brightFaceClosing == nil)
        #expect(card.brightFace.main == "我们这桌有人对花生过敏。请不要放，包括调料、酱汁和高汤，也请不要共用锅和油。不确定请告诉我们。")
        let ordinary = LioShowCardContent(mainZH: "请帮我叫车。")
        #expect(ordinary.brightFace.greeting == "您好：")
        #expect(ordinary.brightFaceClosing == "谢谢！")
        #expect(LioShowCardContent(mainZH: "请帮我叫车。", detailsZH: ["谢谢！"]).brightFaceClosing == nil)
    }

    @MainActor @Test func unreadableArchivesCannotBeReplacedOnConfirmation() throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: directory) }
        let file = directory.appendingPathComponent(LioShowCardDetailsStore.fileName)
        let store = LioShowCardDetailsStore(directory: directory, isCurrent: { true })
        for archive in ["{", #"{"version":2}"#, #"{"version":1,"details":null}"#] {
            let original = Data(archive.utf8)
            try original.write(to: file)
            var state = LioAllergyConfirmState(offered: [.egg], store: store)
            #expect(state.readFailed && state.card == nil)
            #expect(throws: (any Error).self) { try state.confirm(in: store) }
            #expect(state.card == LioAllergyStaffCard.content([.egg]))
            #expect(throws: (any Error).self) { try LioAllergyConfirmState.keep([.egg], in: store) }
            #expect(try Data(contentsOf: file) == original)
        }
    }

    @Test func theSentenceIsJTsWordForWord() {
        #expect(LioAllergyStaffCard.chinese([.peanut]) == "我们这桌有人对花生过敏。请不要放，包括调料、酱汁和高汤，也请不要共用锅和油。不确定请告诉我们。")
        #expect(LioAllergyStaffCard.english([.peanut]) == "Someone at our table is allergic to Peanuts. Please leave it out, including in seasonings, sauces and stock, and please don't cook our food in a shared wok or shared oil. If you're not sure, please tell us.")
        #expect(LioAllergyStaffCard.chinese([.fish, .peanut])?.hasPrefix("我们这桌有人对花生、鱼过敏。") == true)
        #expect(LioAllergyStaffCard.english([.fish, .peanut])?.contains("allergic to Peanuts and Fish. Please") == true)
        #expect(LioAllergyStaffCard.content([LioFoodAllergen]()) == nil)
    }

    /// Several allergens run together with the names as the list has them, brackets and all.
    @Test func severalNamesRunTogetherWithBracketsKept() {
        let chosen: [LioFoodAllergen] = [.sesame, .peanut, .treeNuts]
        #expect(LioAllergyStaffCard.chinese(chosen) == "我们这桌有人对花生、坚果（核桃、杏仁、腰果等）、芝麻过敏。请不要放，包括调料、酱汁和高汤，也请不要共用锅和油。不确定请告诉我们。")
        #expect(LioAllergyStaffCard.english(chosen) == "Someone at our table is allergic to Peanuts, Tree nuts (walnuts, almonds, cashews…), and Sesame. Please leave it out, including in seasonings, sauces and stock, and please don't cook our food in a shared wok or shared oil. If you're not sure, please tell us.")
    }

    /// The English joining (JT 2026-12-18), spelled out by hand for one, two, three and all nine, so a change to the
    /// joining has to change these lines too.
    @Test func englishJoiningIsCommasWithAnOxfordAnd() {
        let tail = ". Please leave it out, including in seasonings, sauces and stock, and please don't cook our food in a shared wok or shared oil. If you're not sure, please tell us."
        let head = "Someone at our table is allergic to "
        #expect(LioAllergyStaffCard.english([.peanut]) == head + "Peanuts" + tail)
        #expect(LioAllergyStaffCard.english([.sesame, .peanut]) == head + "Peanuts and Sesame" + tail)
        #expect(LioAllergyStaffCard.english([.sesame, .peanut, .treeNuts]) == head + "Peanuts, Tree nuts (walnuts, almonds, cashews…), and Sesame" + tail)
        #expect(LioAllergyStaffCard.english(all) == head + "Peanuts, Tree nuts (walnuts, almonds, cashews…), Shellfish, Fish, Eggs, Milk and dairy, Wheat (flour, noodles, soy sauce), Soy, and Sesame" + tail)
        // Chinese keeps 、 whatever the count.
        #expect(LioAllergyStaffCard.chinese(all)?.hasPrefix("我们这桌有人对花生、坚果（核桃、杏仁、腰果等）、虾蟹贝类、鱼、鸡蛋、牛奶和奶制品、小麦（面粉、面条、酱油）、大豆和豆制品、芝麻过敏。") == true)
    }

    private func expectedEnglishNames(_ names: [String]) -> String {
        switch names.count {
        case 1: names[0]
        case 2: names[0] + " and " + names[1]
        default: names.dropLast().joined(separator: ", ") + ", and " + names[names.count - 1]
        }
    }

    /// For every non-empty choice of the nine, the card is the template with the chosen names in list order and
    /// nothing else: no lead line, no details, no note, no claim that the list is complete.
    @Test func everyCardIsTheTemplateAndTheNineNamesOnly() throws {
        let zh = LioAllergyStaffCard.chineseTemplate.components(separatedBy: "{}")
        let en = LioAllergyStaffCard.englishTemplate.components(separatedBy: "{}")
        #expect(zh.count == 2 && en.count == 2)
        for mask in 1..<(1 << all.count) {
            let chosen = all.enumerated().filter { mask & (1 << $0.offset) != 0 }.map(\.element)
            let card = try #require(LioAllergyStaffCard.content(chosen.reversed()))
            #expect(card.presentation == .allergy)
            #expect(card.brightFace.greeting == nil && card.brightFaceClosing == nil)
            #expect(card.brightFace.main == card.mainZH)
            #expect(card.leadZH == nil && card.detailsZH.isEmpty && card.noteZH == nil && card.noteEN == nil)
            #expect(card.english.count == 1)
            let lines = LioAllergyStaffCard.faceLines(card)
            #expect(lines.count == 2)
            #expect(card.mainZH.hasPrefix(zh[0]) && card.mainZH.hasSuffix(zh[1]))
            let namesZH = String(card.mainZH.dropFirst(zh[0].count).dropLast(zh[1].count))
            #expect(namesZH == chosen.map(\.chinese).joined(separator: "、"))
            let sentence = card.english[0]
            #expect(sentence.hasPrefix(en[0]) && sentence.hasSuffix(en[1]))
            let namesEN = String(sentence.dropFirst(en[0].count).dropLast(en[1].count))
            #expect(namesEN == expectedEnglishNames(chosen.map(\.english)))
        }
    }

    // MARK: choosing and confirming

    @MainActor @Test func recoveryAfterOpeningCannotOverwriteUnseenAllergies() throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioShowCardDetailsStore(directory: directory, isCurrent: { true })
        var details = LioShowCardDetails()
        details.foodAllergies = [.fish]
        details.bookingName = "Synthetic"
        try store.save(details)
        let file = directory.appendingPathComponent(LioShowCardDetailsStore.fileName)
        let original = try Data(contentsOf: file)
        try Data("{".utf8).write(to: file)
        var state = LioAllergyConfirmState(offered: [.egg], store: store)
        try original.write(to: file)
        #expect(state.readFailed)
        #expect(state.selected == [.egg] && state.card == nil)
        #expect(throws: (any Error).self) { try state.confirm(in: store) }
        #expect(state.card == LioAllergyStaffCard.content([.egg]))
        #expect(try Data(contentsOf: file) == original)
        var reopened = LioAllergyConfirmState(offered: [.egg], store: store)
        #expect(!reopened.readFailed && reopened.selected == [.fish, .egg])
        try reopened.confirm(in: store)
        details.foodAllergies = [.fish, .egg]
        #expect(try store.load() == details)
    }

    @MainActor @Test func aNewFileSupportsEditsButNeverWritesToAnotherAccount() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let a = LioShowCardDetailsStore(directory: root.appendingPathComponent("a"), isCurrent: { true })
        let b = LioShowCardDetailsStore(directory: root.appendingPathComponent("b"), isCurrent: { true })
        var state = LioAllergyConfirmState(offered: [.milk], store: a)
        #expect(!state.readFailed && state.card == nil)
        #expect(!FileManager.default.fileExists(atPath: root.path))
        try state.confirm(in: a)
        #expect(try a.load().foodAllergies == [.milk])
        state.toggle(.sesame)
        #expect(try a.load().foodAllergies == [.milk])
        try state.confirm(in: a)
        #expect(try a.load().foodAllergies == [.milk, .sesame])
        state.toggle(.fish)
        #expect(throws: CancellationError.self) { try state.confirm(in: b) }
        #expect(!FileManager.default.fileExists(atPath: b.directory.path))
        let stale = LioShowCardDetailsStore(directory: a.directory, isCurrent: { false })
        #expect(throws: CancellationError.self) { try state.confirm(in: stale) }
        #expect(try a.load().foodAllergies == [.milk, .sesame])
    }

    @MainActor @Test func confirmationRequiresAReadableAndCurrentSelectionOnDisk() throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioShowCardDetailsStore(directory: directory, isCurrent: { true })
        try store.save(LioShowCardDetails())
        var state = LioAllergyConfirmState(offered: [.milk], store: store)
        let file = directory.appendingPathComponent(LioShowCardDetailsStore.fileName)
        let newer = Data(#"{"version":2,"details":null}"#.utf8)
        try newer.write(to: file)
        #expect(throws: (any Error).self) { try state.confirm(in: store) }
        #expect(try Data(contentsOf: file) == newer)
        var changed = LioShowCardDetails()
        changed.foodAllergies = [.egg]
        try store.save(changed)
        #expect(throws: CancellationError.self) { try state.confirm(in: store) }
        #expect(try store.load() == changed)
    }

    @Test func choosingStartsFromTheOfferAndWhatIsKept() {
        let state = LioAllergyConfirmState(offered: [.peanut, .sesame], kept: [.fish, .peanut])
        #expect(state.selected == [.peanut, .sesame, .fish])
        #expect(state.card == nil && state.confirmed.isEmpty)
        #expect(LioAllergyConfirmState(offered: [], kept: []).selected.isEmpty)
    }

    @Test func confirmIsOffWithNothingChosenAndMakesNoCard() {
        var state = LioAllergyConfirmState(offered: [], kept: [])
        #expect(!state.canConfirm)
        #expect(state.confirm() == nil && state.card == nil)
        state.toggle(.egg)
        #expect(state.canConfirm)
        state.toggle(.egg)
        #expect(!state.canConfirm && state.confirm() == nil)
    }

    @Test func onlyConfirmingMakesOrChangesTheCard() throws {
        var state = LioAllergyConfirmState(offered: [.peanut], kept: [])
        #expect(state.card == nil)
        state.toggle(.milk)
        #expect(state.card == nil)
        #expect(state.confirm() == [.peanut, .milk])
        let first = try #require(state.card)
        #expect(first == LioAllergyStaffCard.content([.peanut, .milk]))
        // Changes that are not confirmed stay off the card.
        state.toggle(.fish)
        state.toggle(.peanut)
        #expect(state.hasUnconfirmedChanges)
        #expect(state.card == first)
        // Un-ticking everything switches confirm off and leaves the confirmed card as it was.
        for allergen in all where state.isSelected(allergen) { state.toggle(allergen) }
        #expect(!state.canConfirm && state.confirm() == nil && state.card == first)
        state.toggle(.fish)
        #expect(state.confirm() == [.fish])
        #expect(state.card == LioAllergyStaffCard.content([.fish]))
        #expect(!state.hasUnconfirmedChanges)
    }

    @MainActor @Test func theConfirmedListIsKeptOnThePhoneBesideTheOtherDetails() throws {
        let directory = FileManager.default.temporaryDirectory
            .appendingPathComponent("allergy-offer-\(UUID().uuidString)", isDirectory: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioShowCardDetailsStore(directory: directory, isCurrent: { true })
        var details = LioShowCardDetails()
        details.bookingName = "Alex"
        details.foodAllergies = [.fish]
        try store.save(details)
        try LioAllergyConfirmState.keep([.sesame, .peanut], in: store)
        let kept = try store.load()
        #expect(kept.foodAllergies == [.peanut, .sesame])
        #expect(kept.bookingName == "Alex")
        // Not the current account any more: nothing is written.
        let stale = LioShowCardDetailsStore(directory: directory, isCurrent: { false })
        #expect(throws: (any Error).self) { try LioAllergyConfirmState.keep([.egg], in: stale) }
        #expect(try store.load().foodAllergies == [.peanut, .sesame])
    }

    @Test func theTravellerOnlyHintIsNotOnTheCard() {
        let hint = LioAllergyOfferCopy.outsideTheList(.chinese)
        #expect(hint == "清单以外的过敏请直接告诉店员。")
        for mask in 1..<(1 << all.count) {
            let chosen = all.enumerated().filter { mask & (1 << $0.offset) != 0 }.map(\.element)
            let card = LioAllergyStaffCard.content(chosen)
            #expect(card?.mainZH.contains(hint) == false)
            #expect(card?.english.joined().contains(LioAllergyOfferCopy.outsideTheList(.english)) == false)
        }
    }

    @Test func theApprovedTitlesAreWordForWord() {
        #expect(LioAllergyOfferCopy.title(.chinese) == "要做一张给店员看的过敏卡吗？")
        #expect(LioAllergyOfferCopy.title(.english) == "Make an allergy card to show restaurant staff?")
    }
}
