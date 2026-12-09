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
    }

    @Test func nothingIsLiftedUntilTheConsentLayerLands() {
        var details = LioShowCardDetails()
        details.diet = ["halal"]
        details.foodAllergies = [.peanut]
        #expect(LioShowCardPins.pinned(details: details, consent: .init(diet: true, mobility: true)).isEmpty)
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

    @Test func theCardsKeepWhatTheMenuTicksAndNothingElseChanges() {
        var details = LioShowCardDetails()
        details.bookingName = "SMITH JOHN"
        details.drugAllergies = [.penicillin]
        details.diet = ["vegetarian"]
        details.foodAllergies = [.egg]
        details.spice = .mild
        let after = LioDietSync.details(details, menuNeeds: [.noSpicy, .halal, .noPork, .gluten, .sesame])
        #expect(after.dietNeeds == [.halal])
        #expect(after.foodAllergies == [.wheat, .sesame])
        #expect(after.bookingName == "SMITH JOHN" && after.drugAllergies == [.penicillin] && after.spice == .mild)
    }

    @Test func keepingWritesOnlyWhatChangedAndClearsWhenNothingIsLeft() throws {
        let (store, url) = try store()
        defer { try? FileManager.default.removeItem(at: url) }
        let file = url.appendingPathComponent(LioShowCardDetailsStore.fileName)
        // Ticks the cards do not keep write no file.
        try LioDietSync.keep([.noSpicy, .noCoriander], in: store)
        #expect(!FileManager.default.fileExists(atPath: file.path))
        try LioDietSync.keep([.halal, .peanut], in: store)
        #expect(try store.load().dietNeeds == [.halal] && store.load().foodAllergies == [.peanut])
        var input = LioShowCardInput()
        try store.load().apply(to: &input)
        #expect(LioShowCardKind.halal.content(input).mainZH == LioDietaryNeed.halal.staffSentenceZH)
        #expect(input.diet.contains(.halal), "the halal card's switch shows it kept")
        try LioDietSync.keep([], in: store)
        #expect(!FileManager.default.fileExists(atPath: file.path))
    }

    @Test func anotherAccountsFileIsLeftAlone() throws {
        let (mine, url) = try store()
        defer { try? FileManager.default.removeItem(at: url) }
        try LioDietSync.keep([.halal], in: mine)
        let stale = LioShowCardDetailsStore(directory: url, isCurrent: { false })
        #expect(throws: CancellationError.self) { try LioDietSync.keep([], in: stale) }
        #expect(try mine.load().dietNeeds == [.halal])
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

    private static let touches = ["LioDietaryNeed", "LioShowCardDetailsStore", "LioDietSync", "keptDiets", "dietNeeds",
                                  "menuNeeds", "showCardDetails(", "input.diet"]
    private static let forbidden = ["URLSession", "URLRequest", "LioRelay", "LioConversation", "LioChatSession",
                                    "LioSignedChatSessions", "print(", "Logger(", "os_log", "NSLog", "import OSLog"]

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
                if Self.touches.contains(where: source.contains) { found.insert(path) }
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
