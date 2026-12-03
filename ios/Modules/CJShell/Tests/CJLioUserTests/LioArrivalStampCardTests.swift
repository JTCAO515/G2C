import Foundation
import Testing
@testable import CJLioUser

@MainActor
struct LioArrivalStampCardTests {
    private let day = Date(timeIntervalSince1970: 1_800_000_000)

    private var beijing: LioPassportPlaces.City {
        get throws { try #require(LioPassportPlaces.cities.first { $0.id == "beijing" }) }
    }

    @Test func numbersAListedStopByFirstArrivalInItsCityOutOfTheCityList() throws {
        let city = try beijing
        let stops = Array(city.stops.prefix(3))
        try #require(stops.count == 3)
        let stamps: [LioPassportStamps.Stamp] = [
            .init(placeKey: stops[2].id, city: "beijing", arrivedAt: day.addingTimeInterval(7_200)),
            .init(placeKey: "place:bund", city: "shanghai", arrivedAt: day.addingTimeInterval(60)),
            .init(placeKey: stops[0].id, city: "beijing", arrivedAt: day),
            .init(placeKey: stops[1].id, city: "beijing", arrivedAt: day.addingTimeInterval(3_600))
        ]
        let card = try #require(LioArrivalStampCardData(stamp: .init(city: "beijing", placeKey: stops[2].id),
                                                        nameZH: "edited", nameEN: "edited", stamps: stamps))
        #expect(card.number == 3)
        #expect(card.total == city.stops.count)
        #expect(card.placeZH == stops[2].nameZH)
        #expect(card.placeEN == stops[2].nameEN)
        #expect(card.cityEN == "Beijing")
        #expect(card.stampLine(.chinese) == "第 3 枚章 · STAMP 3 / \(city.stops.count)")
        #expect(card.stampLine(.english) == "STAMP 3 / \(city.stops.count)")
        #expect(card.subtitle == "\(stops[2].nameEN) · BEIJING".uppercased())
    }

    @Test func anUnlistedPlaceKeepsItsOwnNamesAndShowsNoTotal() throws {
        let stamps: [LioPassportStamps.Stamp] = [.init(placeKey: "place:p1", city: "beijing", arrivedAt: day)]
        let card = try #require(LioArrivalStampCardData(stamp: .init(city: "beijing", placeKey: "place:p1"),
                                                        nameZH: " 南锣鼓巷 ", nameEN: "Nanluoguxiang", stamps: stamps))
        #expect(card.headline == "南锣鼓巷")
        #expect(card.total == nil)
        #expect(card.stampLine(.english) == "STAMP 1")
    }

    @Test func noCardWithoutTheStampOrAnyName() {
        let stamps: [LioPassportStamps.Stamp] = [.init(placeKey: "place:p1", city: "beijing", arrivedAt: day)]
        #expect(LioArrivalStampCardData(stamp: .init(city: "beijing", placeKey: "place:p2"),
                                        nameZH: "A", nameEN: "A", stamps: stamps) == nil)
        #expect(LioArrivalStampCardData(stamp: .init(city: "beijing", placeKey: "place:p1"),
                                        nameZH: " ", nameEN: "", stamps: stamps) == nil)
    }

    @Test func theDateReadsTheSameInBothLanguagesInThePhoneCalendar() throws {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = try #require(TimeZone(identifier: "Asia/Shanghai"))
        let stamps: [LioPassportStamps.Stamp] = [.init(placeKey: "place:p1", city: "beijing", arrivedAt: day)]
        let card = try #require(LioArrivalStampCardData(stamp: .init(city: "beijing", placeKey: "place:p1"),
                                                        nameZH: "", nameEN: "Hutong", stamps: stamps))
        #expect(card.dateLine(calendar: calendar) == "2027 · 01 · 15")
        #expect(card.headline == "Hutong")
        #expect(card.subtitle == "BEIJING")
    }

    @Test func theShareLionSwitchIsOffByDefaultAndOnlyReadsItsOwnKey() {
        #expect(!LioRedesignFlags(info: [:])[.shareLion])
        #expect(!LioRedesignFlags(info: ["G2CRDLionStatesEnabled": "YES", "G2CRDShareEnabled": "YES"])[.shareLion])
        #expect(LioRedesignFlags(info: ["G2CRDShareLionEnabled": "YES"])[.shareLion])
        #expect(LioRedesignAssets.asset(id: "lio.sticker.stamp")?.kind == .sticker)
        #expect(LioRedesignAssets.asset(id: "lio.sticker.cheer")?.kind == .sticker)
    }

    @Test func aStoredStampReadsBackAsItsCard() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: false,
                                                attributes: [.posixPermissions: 0o700])
        defer { try? FileManager.default.removeItem(at: root) }
        let store = LioPassportStamps(messageDirectory: root, isCurrent: { true })
        let stamp = LioTripCanvasStamp(city: "beijing", placeKey: "place:p1")
        var passport = LioTripCanvasPassport()
        #expect(passport.card(for: stamp, nameZH: "胡同", nameEN: "Hutong", in: store) == nil)
        let marked = passport.mark(stamp, in: store)
        #expect(marked)
        let card = try #require(passport.card(for: stamp, nameZH: "胡同", nameEN: "Hutong", in: store))
        #expect(card.number == 1)
        #expect(card.headline == "胡同")
    }
}
