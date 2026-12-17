import Foundation
import Testing
@testable import CJLioUser

/// #2853: the lifted cards follow what the traveller keeps on this phone, behind `G2CShowCardPinsEnabled`.
@MainActor struct LioShowCardPinsTests {
    private func withStore(_ body: (LioShowCardDetailsStore) throws -> Void) throws {
        let directory = FileManager.default.temporaryDirectory
            .appendingPathComponent("lio-show-card-pins-" + UUID().uuidString, isDirectory: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        try body(LioShowCardDetailsStore(directory: directory, isCurrent: { true }))
    }

    private let on = LioShowCardPins.Consent.onThisPhone(infoValue: "YES")

    private func pins(_ store: LioShowCardDetailsStore) throws -> [LioShowCardKind] {
        LioShowCardPins.pinned(details: try store.load(), consent: on)
    }

    @Test func onlyYESTurnsItOn() {
        #expect(on == .init(diet: true))
        for value: Any? in [nil, "", "NO", "yes", "$(G2C_SHOW_CARD_PINS_ENABLED)", true, false, 1] {
            #expect(LioShowCardPins.Consent.onThisPhone(infoValue: value) == .none)
        }
    }

    @Test func withTheSwitchOffKeptDietsLiftNothing() {
        var details = LioShowCardDetails()
        details.diet = ["halal", "vegetarian"]
        details.foodAllergies = [.peanut]
        #expect(LioShowCardPins.pinned(details: details, consent: .onThisPhone(infoValue: "NO")).isEmpty)
    }

    @Test func eachKindAppearsWhenKeptOnTheMenuPageAndLeavesWhenUnticked() throws {
        let cases: [(LioDietaryNeed, LioShowCardKind)] = [(.halal, .halal), (.vegetarian, .vegetarian), (.peanut, .foodAllergy)]
        for (need, card) in cases {
            try withStore { store in
                #expect(try pins(store).isEmpty)
                try LioDietSync.keep(from: [], to: [need], in: store)
                #expect(try pins(store) == [card])
                try LioDietSync.keep(from: [need], to: [], in: store)
                #expect(try pins(store).isEmpty)
            }
        }
    }

    @Test func theCardsSwitchLiftsTheCardAndTurningItOffTakesItAway() throws {
        try withStore { store in
            var input = LioShowCardInput()
            input.diet = [.vegetarian, .halal]
            let kept = LioShowCardDetails(input)
            try store.save(kept)
            #expect(try pins(store) == [.halal, .vegetarian])
            input.diet.remove(.halal)
            try store.save(LioShowCardDetails(input).merged(onto: try store.load(), since: kept))
            #expect(try pins(store) == [.vegetarian])
            #expect(LioDietSync.menuNeeds(try store.load()) == [.vegetarian])
        }
    }

    @Test func clearingTakesEveryCardAway() throws {
        try withStore { store in
            try LioDietSync.keep(from: [], to: [.halal, .vegetarian, .egg], in: store)
            #expect(try pins(store) == [.halal, .vegetarian, .foodAllergy])
            try store.clear()
            #expect(try pins(store).isEmpty)
        }
    }

    @Test func menuChoicesTheCardsDoNotKeepLiftNothing() throws {
        try withStore { store in
            try LioDietSync.keep(from: [], to: [.noPork, .noSpicy, .noAlcohol], in: store)
            #expect(try pins(store).isEmpty)
        }
    }

    @Test func anOpenEditorKeepsItsRowUntilTheListIsBack() throws {
        try withStore { store in
            for need in [LioDietaryNeed.halal, .peanut] {
                try LioDietSync.keep(from: [], to: [need], in: store)
                let before = try pins(store)
                #expect(before.count == 1)
                try LioDietSync.keep(from: [need], to: [], in: store)
                let kept = try store.load()
                #expect(LioShowCardPins.shown(before, listVisible: false, details: kept, consent: on) == before)
                #expect(LioShowCardPins.shown(before, listVisible: true, details: kept, consent: on).isEmpty)
            }
        }
    }

    @Test func thePageReadsTheSwitchAndLiftsFromWhatIsKept() throws {
        let file = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .appendingPathComponent("../../Sources/CJLioUser/LioShowCard.swift").standardizedFileURL
        let source = try String(contentsOf: file, encoding: .utf8)
        #expect(source.contains("LioShowCardPins.Consent = { .current }"))
        #expect(source.contains("LioShowCardPins.shown(pins, listVisible: listVisible,"))
        #expect(source.contains("details: detailScenes ? baseline : LioShowCardDetails(), consent: pinConsent())"))
        #expect(source.contains(".onDisappear { listVisible = false }"))
    }
}
