import Foundation
import Testing
@testable import CJLioUser

@MainActor struct LioOfflineCopyTests {
    private let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)

    @Test func onlyTheKeptRoadbookHasAStoredTimestamp() throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        try LioOfflineFixture.seed(messageDirectory: directory)
        let account = LioOfflineAccount(messageDirectory: directory, accountID: "private-id", isCurrent: { true })
        let saved = account.offlineTrips(language: .english)
        let plan = try #require(saved.books.first)
        #expect(saved.source(plan, .english) == "Saved trip on this phone")
        #expect(saved.source(plan, .chinese) == "本机已保存行程")

        let stamp = Date(timeIntervalSince1970: 1_600_000_000)
        let store = LioRoadbookStore(directory: LioAccountFolders.roadbooks(inMessageDirectory: directory))
        try store.save(plan.kept(at: stamp))
        let trips = account.offlineTrips(language: .chinese)
        #expect(trips.books.map(\.id) == [plan.id])
        let book = try #require(trips.books.first)
        #expect(book.createdAt == stamp)
        #expect(trips.source(book, .english).hasPrefix("Roadbook saved on this phone"))
        #expect(trips.source(book, .chinese).hasPrefix("本机路书 · 保存于"))
        for language in [LioLanguage.english, .chinese] {
            #expect(trips.source(book, language).contains("2020"))
            #expect(!trips.source(book, language).contains(account.accountID))
            #expect(trips.notice(language) == nil)
        }

        let inactive = LioOfflineAccount(messageDirectory: directory, accountID: account.accountID, isCurrent: { false })
        let hidden = inactive.offlineTrips(language: .english)
        #expect(hidden.books.isEmpty && hidden.keptIDs.isEmpty)
    }

    @Test func unreadablePlansDoNotHideAnIndependentRoadbook() throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let account = LioOfflineAccount(messageDirectory: directory, accountID: "a", isCurrent: { true })
        let empty = account.offlineTrips(language: .english)
        #expect(empty.books.isEmpty && !empty.plansUnreadable)
        #expect(empty.notice(.english) == "No trips are available to view on this phone.")
        #expect(empty.notice(.chinese) == "这台手机上暂无可查看的行程。")

        let tripDay = Date(timeIntervalSince1970: 1_600_000_000)
        try LioOfflineFixture.seed(messageDirectory: directory, today: tripDay)
        let saved = account.offlineTrips(language: .english)
        #expect(saved.notice(.english) == nil)
        #expect(saved.notice(.chinese) == nil)
        let book = try #require(account.roadbooks(language: .english).first)
        let file = LioSavedPlans.storageDirectory(inMessageDirectory: directory).appendingPathComponent(LioSavedPlans.fileName)
        try Data("broken".utf8).write(to: file)
        let failed = account.offlineTrips(language: .english)
        #expect(failed.plansUnreadable && failed.books.isEmpty)
        #expect(failed.notice(.english) != empty.notice(.english))
        #expect(failed.notice(.english) == "Couldn’t read saved trips on this phone. No trips are available to view right now.")
        #expect(failed.notice(.chinese) == "无法读取本机保存的行程。当前没有可查看的行程。")

        try LioRoadbookStore(directory: LioAccountFolders.roadbooks(inMessageDirectory: directory)).save(book.kept())
        let withRoadbook = account.offlineTrips(language: .english)
        #expect(withRoadbook.books.map(\.id) == [book.id])
        try Data(#"{"version":999}"#.utf8).write(to: file)
        let partial = account.offlineTrips(language: .chinese)
        #expect(partial.books.map(\.id) == [book.id])
        #expect(partial.plansUnreadable)
        for language in [LioLanguage.english, .chinese] {
            #expect(withRoadbook.notice(language) == partial.notice(language))
        }
        let nextDay = tripDay.addingTimeInterval(86_400)
        #expect(LioOfflineToday.find(in: partial.books, today: nextDay, language: .english) == nil)
        #expect(partial.notice(.english) == "Couldn’t read saved trips on this phone. You can still view roadbooks in “Trips on this phone”.")
        #expect(partial.notice(.chinese) == "无法读取本机保存的行程。仍可在「本机行程」查看路书。")
        #expect(partial.notice(.chinese)?.contains("无法读取") == true)
    }
}
