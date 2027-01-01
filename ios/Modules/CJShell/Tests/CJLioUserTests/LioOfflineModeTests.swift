import Foundation
import Testing
@testable import CJLioUser

/// #2854 (A-10): offline use — the hotel's phone kept on this device, and translation done on this phone.
@MainActor struct LioOfflineModeTests {
    private let place = LioTaxiPlace(nameZH: "北京王府井希尔顿酒店", nameEN: "Hilton Beijing Wangfujing",
                                     addressZH: "北京市东城区王府井东街8号", addressEN: "8 Wangfujing East St",
                                     coordinate: .init(latitude: 39.9139, longitude: 116.4143, referenceSystem: .gcj02))

    @Test func theSwitchIsOffUnlessTheBuildSaysYes() {
        for value: Any? in [nil, "", "NO", "yes", "$(G2C_OFFLINE_MODE_ENABLED)", true, 1] {
            #expect(!LioOfflineModeFeature.enabled(infoValue: value))
        }
        #expect(LioOfflineModeFeature.enabled(infoValue: "YES"))
    }

    @Test func thePhoneKeepsDigitsAndPhonePunctuationOnly() {
        #expect(LioStayHotel.cleanPhone(" +86 10-6512 8899 ") == "+86 10-6512 8899")
        #expect(LioStayHotel.cleanPhone("(010) 6512-8899 ext") == "(010) 6512-8899")
        #expect(LioStayHotel.cleanPhone("12") == nil, "fewer than three digits is no phone")
        #expect(LioStayHotel.cleanPhone("   ") == nil)
        #expect(LioStayHotel.cleanPhone(nil) == nil)
        #expect(LioStayHotel.cleanPhone(String(repeating: "1", count: 40))?.count == LioStayHotel.maximumPhoneLength)
    }

    @Test func theDialNumberIsDigitsWithALeadingPlus() {
        let hotel = LioStayHotel(place: place, roomNumber: nil, phone: "+86 (10) 6512-8899", source: .manual)
        #expect(hotel.dialURL?.absoluteString == "tel:+861065128899")
        #expect(LioStayHotel(place: place, roomNumber: nil, phone: "010 6512 8899", source: .manual).dialURL?.absoluteString
                == "tel:01065128899")
        #expect(LioStayHotel(place: place, roomNumber: nil, source: .manual).dialURL == nil)
    }

    @Test func thePhoneIsSavedOnThisDeviceAndAnOlderFileStillReads() throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent("offline-" + UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioReturnHotelStore(directory: directory, isCurrent: { true })
        let hotel = LioStayHotel(place: place, roomNumber: "1208", phone: "010 6512 8899", source: .hotelSearch)
        try store.save(hotel)
        #expect(try store.load() == hotel)

        // A file from a build without the phone field.
        let older = try JSONSerialization.data(withJSONObject: [
            "version": 1,
            "hotel": ["place": try JSONSerialization.jsonObject(with: JSONEncoder().encode(place)),
                      "roomNumber": "1208", "source": "manual"],
        ])
        try older.write(to: directory.appendingPathComponent(LioReturnHotelStore.fileName))
        let read = try #require(try store.load())
        #expect(read.roomNumber == "1208" && read.phone == nil)
    }

    @Test func changingTheRoomKeepsThePhoneAndSettingTheSameHotelAgainKeepsBoth() {
        let hotel = LioStayHotel(place: place, roomNumber: "1208", phone: "010 6512 8899", source: .manual)
        let moved = hotel.with(roomNumber: "905", phone: hotel.phone)
        #expect(moved.phone == "010 6512 8899" && moved.roomNumber == "905" && moved.source == .manual)
    }

    // MARK: Translation on this phone

    private struct Translator: LioLocalTranslating {
        var failure: LioLocalTranslationFailure?
        func translate(_ lines: [String], from source: LioTranslationLanguage,
                       to target: LioTranslationLanguage) async throws -> [String] {
            if let failure { throw failure }
            return lines.map { "[\(target.rawValue)] " + $0 }
        }
    }

    private struct Reader: LioLocalTextReading {
        var lines: [String]
        func lines(in image: Data) async throws -> [String] { LioLocalTranslation.cleaned(lines) }
    }

    @Test func onlyTheOfflineSwitchWithNoConnectionUsesThePhone() {
        #expect(LioLocalTranslation.usesPhone(offlineMode: true, isOffline: true))
        #expect(!LioLocalTranslation.usesPhone(offlineMode: true, isOffline: false), "online: the service, as before")
        #expect(!LioLocalTranslation.usesPhone(offlineMode: false, isOffline: true), "switch off: as before")
    }

    @Test func typedTextIsTranslatedAsOnePiece() async throws {
        let output = try await LioLocalTranslation.run(text: ["你好\n请问洗手间在哪里？"], photo: nil, source: .chinese,
                                                       target: .english, translator: Translator(), reader: Reader(lines: []))
        #expect(output.source == ["你好\n请问洗手间在哪里？"])
        #expect(output.translated == ["[en-US] 你好\n请问洗手间在哪里？"])
    }

    @Test func aPhotoIsReadLineByLineThenTranslated() async throws {
        let output = try await LioLocalTranslation.run(text: [], photo: Data([1]), source: .chinese, target: .english,
                                                       translator: Translator(), reader: Reader(lines: ["宫保鸡丁", "  ", "米饭"]))
        #expect(output.source == ["宫保鸡丁", "米饭"])
        #expect(output.translated.count == 2)
    }

    @Test func noTextAndAMissingLanguageSayWhatToDo() async {
        await #expect(throws: LioLocalTranslationFailure.noText) {
            try await LioLocalTranslation.run(text: ["  "], photo: nil, source: .english, target: .chinese,
                                              translator: Translator(), reader: Reader(lines: []))
        }
        await #expect(throws: LioLocalTranslationFailure.languageNotInstalled) {
            try await LioLocalTranslation.run(text: ["Hello"], photo: nil, source: .english, target: .chinese,
                                              translator: Translator(failure: .languageNotInstalled), reader: Reader(lines: []))
        }
        #expect(LioLocalTranslationFailure.languageNotInstalled.message(.chinese).contains("已下载的语言"))
        #expect(LioLocalTranslationFailure.voiceNeedsConnection.message(.english).contains("Voice"))
    }

    // MARK: The offline view's data

    private func folder() throws -> URL {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("offline-view-" + UUID().uuidString)
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return url
    }

    @Test func todayIsTheSavedTripsDayDatedTodayAndPopularRoutesAreLeftOut() throws {
        let directory = try folder()
        defer { try? FileManager.default.removeItem(at: directory) }
        let account = LioOfflineAccount(messageDirectory: directory, accountID: "a", isCurrent: { true })
        #expect(account.roadbooks(language: .english).isEmpty, "nothing saved: no trips, and no popular routes either")
        try LioOfflineFixture.seed(messageDirectory: directory)
        let books = account.roadbooks(language: .english)
        #expect(books.count == 1 && books.allSatisfy { $0.source != .template })
        let today = try #require(LioOfflineToday.find(in: books, language: .english))
        #expect(today.day.stops.map(\.place.nameZH) == [LioOfflineFixture.stopName])
        let tomorrow = Calendar.current.date(byAdding: .day, value: 1, to: .now)!
        #expect(LioOfflineToday.find(in: books, today: tomorrow, language: .english) == nil)
        #expect(try account.hotelStore.load()?.phone == "010 6512 8899")
    }

    @Test func anAccountThatIsNoLongerCurrentReadsNothing() throws {
        let directory = try folder()
        defer { try? FileManager.default.removeItem(at: directory) }
        try LioOfflineFixture.seed(messageDirectory: directory)
        let account = LioOfflineAccount(messageDirectory: directory, accountID: "a", isCurrent: { false })
        #expect(account.roadbooks(language: .english).isEmpty)
        #expect(throws: CancellationError.self) { try account.hotelStore.load() }
        #expect(throws: CancellationError.self) { try account.detailsStore.load() }
    }

    @Test func readingTheOfflineViewWritesNothing() throws {
        let directory = try folder()
        defer { try? FileManager.default.removeItem(at: directory) }
        try LioOfflineFixture.seed(messageDirectory: directory)
        func snapshot() throws -> [String: Date] {
            var files: [String: Date] = [:]
            for case let url as URL in FileManager.default.enumerator(at: directory, includingPropertiesForKeys: [.contentModificationDateKey])! {
                files[url.path] = try url.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate
            }
            return files
        }
        let before = try snapshot()
        let account = LioOfflineAccount(messageDirectory: directory, accountID: "a", isCurrent: { true })
        _ = account.roadbooks(language: .chinese)
        _ = try account.hotelStore.load()
        _ = try account.detailsStore.load()
        _ = account.allowsTranslation
        #expect(try snapshot() == before, "no file is created or changed by reading")
    }

    @Test @MainActor func theOfflineNationalityIsReadButNeverWrittenOrMigrated() throws {
        let suite = "offline-nationality-" + UUID().uuidString
        let defaults = try #require(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        defaults.set("FR", forKey: LioNationalityStore.legacyKey)
        let legacy = LioNationalityStore.readOnly(account: "a", defaults: defaults)
        #expect(legacy.value == "FR")
        legacy.value = "DE"
        #expect(defaults.string(forKey: LioNationalityStore.legacyKey) == "FR", "not migrated")
        #expect(defaults.object(forKey: LioNationalityStore.key(account: "a")) == nil, "not written")
        defaults.set("JP", forKey: LioNationalityStore.key(account: "a"))
        #expect(LioNationalityStore.readOnly(account: "a", defaults: defaults).value == "JP")
    }

    @Test func todayIsTheDayInBeijingWhateverThePhonesZone() throws {
        // 2026-12-10 16:30 UTC is 00:30 on 11 December in Beijing, still the 10th in London or New York.
        let moment = try #require(ISO8601DateFormatter().date(from: "2026-12-10T16:30:00Z"))
        let place = LioRichItinerary.Place(nameZH: "天坛", nameEN: "Temple of Heaven", address: nil, matched: true, point: nil)
        let book = LioRoadbook(savedPlan: LioPlanSummary(tripID: "tz", tripVersion: 1, source: .chat, startDate: "2026-12-10",
            itinerary: LioRichItinerary(title: "北京", undated: false, days: [
                .init(number: 1, date: "2026-12-10", theme: "", area: "", stops: [], legs: []),
                .init(number: 2, date: "2026-12-11", theme: "", area: "", stops: [
                    .init(id: "s", kind: .unspecified, text: "", time: nil, place: place, note: nil, tip: nil)], legs: []),
            ], lodgingArea: "", hotels: [])))
        let today = try #require(LioOfflineToday.find(in: [book], today: moment, language: .english))
        #expect(today.day.number == 2)
    }

    @Test func translationOnThePhoneNeverAsksTheConnectionWithTheSwitchOff() {
        var asked = false
        let used = LioLocalTranslation.usesPhone(offlineMode: false, isOffline: { asked = true; return true }())
        #expect(!used)
        #expect(!asked)
    }

    /// P0-1 (EX-02 / RT-01): offline translation MUST fail closed when no consent file exists yet,
    /// when the file is unreadable/legacy/cross-region, or when AI processing was declined.
    @Test @MainActor func offlineAllowsTranslationFailsClosedUntilExplicitCurrentRegionOptIn() throws {
        let directory = try folder()
        defer { try? FileManager.default.removeItem(at: directory) }
        let account = LioOfflineAccount(messageDirectory: directory, accountID: "a", isCurrent: { true })

        // 1. Fresh account with NO consent file -> fail closed (never silently allow AI translation).
        #expect(!account.allowsTranslation)

        // 2. Legacy v1 consent file lacking version/region -> fail closed.
        let consentDir = LioConsentStore.storageDirectory(inMessageDirectory: directory)
        try FileManager.default.createDirectory(at: consentDir, withIntermediateDirectories: true)
        let consentFile = consentDir.appendingPathComponent(LioConsentStore.fileName)
        try Data(#"{"version":1,"storageAgreedAt":0,"aiProcessing":true,"aiChangedAt":0}"#.utf8).write(to: consentFile)
        #expect(!account.allowsTranslation)

        // 3. Cross-region consent (Singapore when active default is Beijing) -> fail closed.
        try Data(#"{"version":1,"storageAgreedAt":0,"aiProcessing":true,"aiChangedAt":0,"aiDisclosureVersion":"2027-01-sg-v2","aiProcessingRegion":"ap-southeast-1","aiChoiceExplicit":true}"#.utf8).write(to: consentFile)
        #expect(!account.allowsTranslation)

        // 4. Corrupt consent file -> fail closed.
        try Data("not-json".utf8).write(to: consentFile)
        #expect(!account.allowsTranslation)

        // 5. Explicit Opt-In for current region -> allows translation; turning off disables it again.
        let consent = LioConsent.forSignedIn(store: LioConsentStore(directory: consentDir))
        #expect(consent.setAIProcessing(true))
        #expect(account.allowsTranslation)
        #expect(consent.setAIProcessing(false))
        #expect(!account.allowsTranslation)
    }
}
