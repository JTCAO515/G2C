import Foundation
import Testing
@testable import CJLioUser

/// #2853 A-9: halal and vegetarian show cards, kept in step with the menu page. Halal is a religious belief, a
/// private category (659): it stays on this phone, on the cards shown to staff and on the menu page.
@MainActor struct LioDietCardsTests {
    private func store() throws -> (LioShowCardDetailsStore, URL) {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("diet-cards-" + UUID().uuidString)
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return (LioShowCardDetailsStore(directory: url, isCurrent: { true }), url)
    }

    // MARK: - The cards

    @Test func theCardsSayWhatTheMenuSays() {
        #expect(LioShowCardScene.restaurant.cards == [.noChilli, .foodAllergy, .halal, .vegetarian])
        for (kind, need) in [(LioShowCardKind.halal, LioDietaryNeed.halal), (.vegetarian, .vegetarian)] {
            #expect(kind.dietaryNeed == need)
            #expect(kind.title(.chinese) == need.text(.chinese) && kind.title(.english) == need.text(.english))
            let card = kind.content(LioShowCardInput())
            #expect(card.mainZH == need.staffSentenceZH)
            #expect(card.english == [need.staffSentenceEN + " Thank you!"])
            #expect(card.detailsZH == ["谢谢！"])
            #expect(kind.fields == [.rememberDiet])
        }
        #expect(LioShowCardKind.allCases.filter { $0.dietaryNeed != nil } == [.halal, .vegetarian])
        // The wording JT approved (2026-12-10), on the card and on the menu's order card alike.
        #expect(LioShowCardKind.halal.content(LioShowCardInput()).mainZH == "我只吃清真食品，请不要放猪肉和酒，也请不要用猪油。")
        #expect(LioShowCardKind.halal.content(LioShowCardInput()).english
                == ["I only eat halal food: no pork, lard or alcohol, please. Thank you!"])
        #expect(LioShowCardKind.vegetarian.content(LioShowCardInput()).mainZH == "我吃素，请不要放肉、鱼和海鲜，也不要用肉汤和猪油。")
        #expect(LioShowCardKind.vegetarian.content(LioShowCardInput()).english
                == ["I'm vegetarian: no meat, fish, seafood, meat broth or lard, please. Thank you!"])
    }

    /// Stop 6 (coordinator, 12-15): replaces `nothingIsLiftedUntilTheConsentLayerLands`. Its input is kept; its
    /// "everything consented, still nothing" assertion cannot stand next to this feature, so it is split into what
    /// still holds (no consent lifts nothing, and that is the page's default) and the consented cases below.
    @Test func nothingIsLiftedWithoutConsent() {
        var details = LioShowCardDetails()
        details.diet = ["halal"]
        details.foodAllergies = [.peanut]
        #expect(LioShowCardPins.Consent.none == .init())
        #expect(LioShowCardPins.pinned(details: details, consent: .none).isEmpty)
        #expect(LioShowCardPins.pinned(details: details, consent: .init(diet: false, mobility: true)).isEmpty)
    }

    @Test func consentedInfoLiftsItsCardsInOrderAndNothingElse() {
        var details = LioShowCardDetails()
        details.diet = ["vegetarian", "halal"]
        details.foodAllergies = [.peanut]
        #expect(LioShowCardPins.pinned(details: details, consent: .init(diet: true)) == [.halal, .vegetarian, .foodAllergy])
        // Getting around has no card in the catalogue yet, so consent to it lifts nothing.
        #expect(LioShowCardPins.pinned(details: details, consent: .init(diet: false, mobility: true)).isEmpty)
        // Only what the traveller filled in is lifted; an unknown diet is skipped.
        var some = LioShowCardDetails()
        some.diet = ["halal", "keto"]
        #expect(LioShowCardPins.pinned(details: some, consent: .init(diet: true)) == [.halal])
        #expect(LioShowCardPins.pinned(details: LioShowCardDetails(), consent: .init(diet: true)).isEmpty)
    }

    @Test func withdrawingConsentRemovesTheCardsAfterTheyWereLifted() {
        var details = LioShowCardDetails()
        details.diet = ["vegetarian"]
        details.foodAllergies = [.shellfish]
        var consent = LioShowCardPins.Consent(diet: true)
        #expect(LioShowCardPins.pinned(details: details, consent: consent) == [.vegetarian, .foodAllergy])
        consent.diet = false
        #expect(LioShowCardPins.pinned(details: details, consent: consent).isEmpty)
        // The saved details are not touched by the withdrawal: only the lifting stops.
        #expect(details.diet == ["vegetarian"] && details.foodAllergies == [.shellfish])
        // Consent given again lifts them again; un-ticking a detail takes just that card away.
        consent.diet = true
        details.diet = nil
        #expect(LioShowCardPins.pinned(details: details, consent: consent) == [.foodAllergy])
    }

    // MARK: - Kept on this phone

    @Test func aKeptDietComesBackAndAnEmptyOneKeepsNoFile() throws {
        let (store, url) = try store()
        defer { try? FileManager.default.removeItem(at: url) }
        var input = LioShowCardInput()
        input.diet = [.vegetarian, .halal]
        try store.save(LioShowCardDetails(input))
        #expect(try store.load().diet == ["halal", "vegetarian"])
        var back = LioShowCardInput()
        try store.load().apply(to: &back)
        #expect(back.diet == [.halal, .vegetarian])
        // Nothing ticked is the same as nothing remembered, so the cards page removes the file.
        #expect(LioShowCardDetails(LioShowCardInput()) == LioShowCardDetails())
    }

    @Test func olderAndNewerFilesStillRead() throws {
        let (store, url) = try store()
        defer { try? FileManager.default.removeItem(at: url) }
        let file = url.appendingPathComponent(LioShowCardDetailsStore.fileName)
        let older = #"{"version":1,"details":{"bookingName":"SMITH JOHN","drugAllergies":[],"foodAllergies":["peanut"],"conditions":[],"spice":"none","currency":"usd"}}"#
        try Data(older.utf8).write(to: file)
        #expect(try store.load().diet == nil && store.load().foodAllergies == [.peanut])
        // A diet this version does not know (or one the cards do not keep) is skipped, not the whole file.
        let newer = #"{"version":1,"details":{"bookingName":"SMITH JOHN","drugAllergies":[],"foodAllergies":[],"conditions":[],"spice":"none","currency":"usd","diet":["kosher","halal","noPork"]}}"#
        try Data(newer.utf8).write(to: file)
        let details = try store.load()
        #expect(details.bookingName == "SMITH JOHN")
        #expect(details.dietNeeds == [.halal])
    }

    // MARK: - Both ways with the menu page

    @Test func theMenuTicksWhatTheCardsKept() {
        var details = LioShowCardDetails()
        details.diet = ["vegetarian", "halal"]
        details.foodAllergies = [.peanut, .milk]
        #expect(LioDietSync.menuNeeds(details) == [.halal, .vegetarian, .peanut, .dairy])
        let profile = LioTravelProfile.aggregate(tripHome: nil, plans: [], nationality: nil, hotel: nil, showCard: details,
                                                 today: LioTripDay("2026-12-10")!)
        #expect(profile.menuNeeds == [.halal, .vegetarian, .peanut, .dairy])
    }

    private func everything() -> LioShowCardDetails {
        var details = LioShowCardDetails()
        details.bookingName = "SMITH JOHN"
        details.medicineName = "Ibuprofen"
        details.drugAllergies = [.penicillin]
        details.foodAllergies = [.egg]
        details.conditions = [.forChild]
        details.childAge = "6"
        details.spice = .mild
        details.currency = .eur
        details.wallet = .alipay
        details.diet = ["vegetarian"]
        return details
    }

    @Test func theCardsKeepWhatTheMenuChangedAndNothingElse() {
        let before: [LioDietaryNeed] = [.vegetarian, .egg]
        let after = LioDietSync.details(everything(), from: before,
                                        to: [.noSpicy, .halal, .noPork, .gluten, .sesame])
        #expect(after.dietNeeds == [.halal])
        #expect(after.foodAllergies == [.wheat, .sesame])
        var expected = everything()
        expected.diet = after.diet
        expected.foodAllergies = after.foodAllergies
        #expect(after == expected, "every other kept field is unchanged")
    }

    /// Review of #2942: with both pages open, each writes only its own change onto the file as it is now.
    @Test func bothPagesOpenAtOnceLoseNothing() throws {
        let (store, url) = try store()
        defer { try? FileManager.default.removeItem(at: url) }
        // Both pages open on egg.
        var start = LioShowCardDetails()
        start.foodAllergies = [.egg]
        try store.save(start)
        let menuOpened = LioDietSync.menuNeeds(try store.load())
        var cardsPage = try store.load()
        let cardsBaseline = cardsPage
        // The cards page turns halal on.
        cardsPage.diet = ["halal"]
        try store.save(cardsPage.merged(onto: try store.load(), since: cardsBaseline))
        // The menu page, still showing what it opened with, ticks peanut.
        try LioDietSync.keep(from: menuOpened, to: menuOpened + [.peanut], in: store)
        #expect(try store.load().dietNeeds == [.halal] && store.load().foodAllergies == [.peanut, .egg])
        // The cards page, still on its own copy, unticks egg.
        var cardsLater = cardsPage
        cardsLater.foodAllergies = []
        let saved = cardsLater.merged(onto: try store.load(), since: cardsPage)
        try store.save(saved)
        #expect(saved.dietNeeds == [.halal] && saved.foodAllergies == [.peanut])
        #expect(try store.load() == saved)
    }

    /// Review of #2942, fixed in #2853's follow-up: an open cards page shows what the menu page kept meanwhile when
    /// it reads again (page shown again, app back in front), and keeps what was changed on it and not yet saved.
    @Test func readingAgainShowsTheMenusTicksAndKeepsThePagesOwnChanges() throws {
        let (store, url) = try store()
        defer { try? FileManager.default.removeItem(at: url) }
        var start = LioShowCardDetails()
        start.foodAllergies = [.egg]
        try store.save(start)
        let opened = try store.load()
        // The menu page ticks peanut and halal while the cards page is open.
        try LioDietSync.keep(from: [.egg], to: [.egg, .peanut, .halal], in: store)
        let saved = try store.load()
        // Nothing changed on the page: reading again shows the file.
        #expect(opened.merged(onto: saved, since: opened) == saved)
        // A name typed on the page and not yet saved stays, beside the menu's ticks.
        var typed = opened
        typed.bookingName = "LEE ANNA"
        let shown = typed.merged(onto: saved, since: opened)
        #expect(shown.bookingName == "LEE ANNA" && shown.foodAllergies == [.peanut, .egg] && shown.dietNeeds == [.halal])
    }

    /// The cards page reads again when it is shown again and when the app comes back to the front; the read-only
    /// offline view does not.
    @Test func theCardsPageReadsAgainWhenShownOrBackInFront() throws {
        let file = Self.ios.appendingPathComponent("Modules/CJShell/Sources/CJLioUser/LioShowCard.swift")
        let source = try String(contentsOf: file, encoding: .utf8)
        #expect(source.contains(".onAppear { reread() }"))
        #expect(source.contains("if phase == .active { reread() }"))
        #expect(source.contains("guard loaded, !readOnly, let detailsStore else { return }"))
    }

    @Test func theCardsPageKeepsWhatItChangedAndTakesTheRestFromTheFile() {
        let baseline = everything()
        var mine = baseline
        mine.bookingName = "LEE ANNA"
        mine.diet = nil
        var saved = baseline
        saved.foodAllergies = [.peanut, .egg]
        saved.spice = .none
        let merged = mine.merged(onto: saved, since: baseline)
        var expected = saved
        expected.bookingName = "LEE ANNA"
        expected.diet = nil
        #expect(merged == expected)
        #expect(baseline.merged(onto: saved, since: baseline) == saved, "an unchanged page changes nothing")
    }

    @Test func keepingWritesOnlyWhatChangedAndClearsWhenNothingIsLeft() throws {
        let (store, url) = try store()
        defer { try? FileManager.default.removeItem(at: url) }
        let file = url.appendingPathComponent(LioShowCardDetailsStore.fileName)
        // Ticks the cards do not keep write no file, nor does opening the page (no change).
        try LioDietSync.keep(from: [], to: [.noSpicy, .noCoriander], in: store)
        #expect(!FileManager.default.fileExists(atPath: file.path))
        try LioDietSync.keep(from: [.noSpicy], to: [.noSpicy, .halal, .peanut], in: store)
        let written = try FileManager.default.attributesOfItem(atPath: file.path)[.modificationDate] as? Date
        try LioDietSync.keep(from: [.halal, .peanut], to: [.halal, .peanut], in: store)
        #expect(try FileManager.default.attributesOfItem(atPath: file.path)[.modificationDate] as? Date == written)
        #expect(try store.load().dietNeeds == [.halal] && store.load().foodAllergies == [.peanut])
        var input = LioShowCardInput()
        try store.load().apply(to: &input)
        #expect(LioShowCardKind.halal.content(input).mainZH == LioDietaryNeed.halal.staffSentenceZH)
        #expect(input.diet.contains(.halal), "the halal card's switch shows it kept")
        try LioDietSync.keep(from: [.halal, .peanut], to: [], in: store)
        #expect(!FileManager.default.fileExists(atPath: file.path))
    }

    @Test func anotherAccountsFileIsLeftAlone() throws {
        let (mine, url) = try store()
        defer { try? FileManager.default.removeItem(at: url) }
        try LioDietSync.keep(from: [], to: [.halal], in: mine)
        let stale = LioShowCardDetailsStore(directory: url, isCurrent: { false })
        #expect(throws: CancellationError.self) { try LioDietSync.keep(from: [.halal], to: [], in: stale) }
        #expect(try mine.load().dietNeeds == [.halal])
    }

    /// Policy 1.5 §7 (E1): like every show-card detail, a kept diet stays in the signed-out account's folder on this
    /// phone; while signed out and for another account it cannot be read; signing back in brings it back. Removing
    /// the account deletes it (`LioShowCardDetailsCleanup`).
    @Test func signingOutKeepsTheDietInItsOwnAccountOnly() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent("diet-accounts-" + UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let folderA = LioShowCardDetailsStore.storageDirectory(inMessageDirectory: root.appendingPathComponent("a"))
        let folderB = LioShowCardDetailsStore.storageDirectory(inMessageDirectory: root.appendingPathComponent("b"))
        var signedIn = "a"
        try LioDietSync.keep(from: [], to: [.halal],
                             in: LioShowCardDetailsStore(directory: folderA, isCurrent: { signedIn == "a" }))
        signedIn = ""
        let stale = LioShowCardDetailsStore(directory: folderA, isCurrent: { signedIn == "a" })
        #expect(throws: CancellationError.self) { try stale.load() }
        #expect(FileManager.default.fileExists(atPath: folderA.appendingPathComponent(LioShowCardDetailsStore.fileName).path),
                "signing out keeps the file")
        signedIn = "b"
        let other = LioShowCardDetailsStore(directory: folderB, isCurrent: { signedIn == "b" })
        #expect(try other.load().dietNeeds.isEmpty && LioDietSync.menuNeeds(other.load()).isEmpty)
        signedIn = "a"
        #expect(try stale.load().dietNeeds == [.halal])
    }

    /// The menu page writes where the cards read: the signed-in account's show-card details.
    @Test func theMenuPageWritesToTheAccountsShowCardDetails() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent("diet-wiring-" + UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let plans = LioSavedPlans(directory: root.appendingPathComponent("plans"), isCurrent: { true })
        let home = LioTripHomeStore(directory: root.appendingPathComponent("home"), isCurrent: { true })
        let source = LioTravelProfileSource.device(messageDirectory: root, savedPlans: plans, tripHome: home,
                                                   isCurrent: { true })
        let store = try #require(source.showCardDetails())
        #expect(store.directory == LioShowCardDetailsStore.storageDirectory(inMessageDirectory: root))
        try LioDietSync.keep(from: [], to: [.vegetarian], in: store)
        #expect(source.read(LioTripDay("2026-12-10")!).menuNeeds == [.vegetarian])
        #expect(LioTravelProfileSource(read: { _ in LioTravelProfile() }).showCardDetails()?.directory == nil)
    }

    // MARK: - It does not leave the phone (659)

    @Test func theMenuServiceIsGivenThePhotoOnly() {
        // The only thing the menu page hands its service is the photo; a diet cannot ride along.
        let read: KeyPath<LioMenuService, @MainActor @Sendable (Data) async throws -> LioMenuReading> = \.read
        _ = read
    }

    /// Every app source file that reads diets, allergies or the show-card details. Adding a file here is a privacy
    /// review (659): it must stay on the phone. Nothing in these files may reach the network, Lio's conversation
    /// or a log.
    private static let allowed: Set<String> = [
        "Modules/CJShell/Sources/CJLioUser/LioAccountFolders.swift",
        "Modules/CJShell/Sources/CJLioUser/LioAllergyOffer.swift",
        "Modules/CJShell/Sources/CJLioUser/LioDietaryNeed.swift",
        "Modules/CJShell/Sources/CJLioUser/LioMenuOrder.swift",
        "Modules/CJShell/Sources/CJLioUser/LioMenuOrderView.swift",
        "Modules/CJShell/Sources/CJLioUser/LioOfflineView.swift",
        "Modules/CJShell/Sources/CJLioUser/LioReturnHotel.swift",
        "Modules/CJShell/Sources/CJLioUser/LioReturnHotelView.swift",
        "Modules/CJShell/Sources/CJLioUser/LioShowCard.swift",
        "Modules/CJShell/Sources/CJLioUser/LioShowCardDetails.swift",
        "Modules/CJShell/Sources/CJLioUser/LioShowCardScenes.swift",
        "Modules/CJShell/Sources/CJLioUser/LioTravelProfile.swift",
        "Modules/CJShell/Sources/CJLioUser/LioTripHomeTools.swift",
        "Modules/CJShell/Sources/CJShell/LioShowCardDetailsCleanup.swift",
    ]

    /// Regular expressions. `LioShowCardDetailsCleanup` only deletes the folder (account removal), so it does not count.
    private static let touches = [#"\bLioDietaryNeed\b"#, #"\bLioShowCardDetails(Store)?\b"#, #"\bLioDietSync\b"#,
                                  #"\bkeptDiets\b"#, #"\bdietNeeds\b"#, #"\bmenuNeeds\b"#, #"\bshowCardDetails\("#,
                                  #"\binput\.diet\b"#, #"\.dietary\b"#]
    private static let forbidden = ["URLSession", "URLRequest", "LioRelay", "LioConversation", "LioChatSession",
                                    "LioSignedChatSessions", "print(", "Logger(", "os_log", "NSLog", "import OSLog",
                                    "LioDiagnosticLog", "LioTimingLog"]

    /// `ios/`, from this file.
    private static let ios = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent()

    @Test func onlyListedFilesTouchDietsAndNoneOfThemReachesTheNetworkChatOrLogs() throws {
        var found: Set<String> = []
        for root in ["Modules", "App"] {
            let base = Self.ios.appendingPathComponent(root)
            let files = FileManager.default.enumerator(at: base, includingPropertiesForKeys: nil)
            while let url = files?.nextObject() as? URL {
                let path = String(url.path.dropFirst(Self.ios.path.count + 1))
                guard path.hasSuffix(".swift"), !path.contains("/Tests/"), !path.contains("/.build/"),
                      !path.hasPrefix("App/Acceptance/") else { continue }
                let source = try String(contentsOf: url, encoding: .utf8)
                if Self.touches.contains(where: { source.range(of: $0, options: .regularExpression) != nil }) {
                    found.insert(path)
                }
            }
        }
        #expect(found.subtracting(Self.allowed).isEmpty, "unreviewed files read diets: \(found.subtracting(Self.allowed).sorted())")
        #expect(Self.allowed.subtracting(found).isEmpty, "listed but no longer reading diets: \(Self.allowed.subtracting(found).sorted())")
        for path in Self.allowed {
            let source = try String(contentsOf: Self.ios.appendingPathComponent(path), encoding: .utf8)
            for word in Self.forbidden {
                #expect(!source.contains(word), "\(path) uses \(word)")
            }
        }
    }
}
