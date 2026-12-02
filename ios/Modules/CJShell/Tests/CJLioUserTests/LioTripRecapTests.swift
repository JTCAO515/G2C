import Foundation
import Testing
@testable import CJLioUser

struct LioTripRecapTests {
    private let zone = LioTripChecklist.beijing

    @Test func todayOpensAtTwentyOnInChinaDaysOnly() throws {
        let after = try instant("2026-12-09", hour: 20)
        let before = after.addingTimeInterval(-60)
        #expect(!LioTodaysPageData.isAvailable(phase: .inChina(day: 2), at: before, in: zone))
        #expect(LioTodaysPageData.isAvailable(phase: .inChina(day: 2), at: after, in: zone))
        #expect(LioTodaysPageData.isAvailable(phase: .departureDay(day: 3), at: after, in: zone))
        #expect(!LioTodaysPageData.isAvailable(phase: .beforeTrip(daysToGo: 2), at: after, in: zone))
        #expect(!LioTodaysPageData.isAvailable(phase: .arrivalDay, at: after, in: zone))
        #expect(!LioTodaysPageData.isAvailable(phase: .ended, at: after, in: zone))
    }

    @Test func todayPrioritizesVisitMarksAndKeepsPlannedStopsDistinct() throws {
        let now = try instant("2026-12-09", hour: 20)
        let list = try checklist(at: now)
        let mark = try stamp("景山公园", "Jingshan Park", at: now.addingTimeInterval(-3600))
        let old = try stamp("故宫博物院", "Palace Museum", at: now.addingTimeInterval(-86_400))
        let page = try #require(LioTodaysPageData(checklist: list, at: now, in: zone, arrivals: [mark, old]))
        #expect(page.day == 2)
        #expect(page.stamps == 1)
        #expect(page.places.map(\.name.zh) == ["景山公园", "故宫博物院", "南锣鼓巷"])
        #expect(page.places.map(\.visited) == [true, false, false])
    }

    @Test func recapOmitsUnavailablePagesAndDoesNotCountAnAutomaticStatusAsACheck() throws {
        let now = try instant("2026-12-12", hour: 10)
        let list = try checklist(at: now)
        let data = try #require(LioTripRecapData(checklist: list, timeZone: zone, arrivals: nil, ticks: .init()))
        #expect(data.stampsUnavailable)
        #expect(data.pages == [.cover, .overview, .fromLio, .export])
        #expect(data.checkedOff == 0)
        #expect(data.dayCount == 4)
        #expect(list.tasks.contains { $0.done == .automatic })
    }

    @Test func recapCountsOnlyMarksWithinTheTripAndOrdersAllSevenPages() throws {
        let now = try instant("2026-12-12", hour: 10)
        let onTrip = try instant("2026-12-09", hour: 14)
        let outsideTrip = try instant("2026-12-07", hour: 10)
        let park = try stamp("景山公园", "Jingshan Park", at: onTrip)
        let old = try stamp("故宫博物院", "Palace Museum", at: outsideTrip)
        let ticks = LioTripTicks(done: ["payment": onTrip])
        let list = try checklist(at: now, ticks: ticks)
        let data = try #require(LioTripRecapData(checklist: list, timeZone: zone, arrivals: [park, old], ticks: ticks))
        #expect(data.pages == [.cover, .overview, .visited, .stamps, .checkmarks, .fromLio, .export])
        #expect(data.stampCount == 1)
        #expect(data.recordedCityCount == 1)
        #expect(data.places.map(\.name.zh) == ["景山公园"])
        #expect(data.checkedOff == 1)
        let ongoing = try checklist(at: onTrip, ticks: ticks)
        #expect(LioTripRecapData(checklist: ongoing, timeZone: zone, arrivals: [park], ticks: ticks) == nil)
    }

    @Test func shareImagesOnlyUseCheckedOrCanonicalPublicNames() throws {
        let now = try instant("2026-12-09", hour: 20)
        let privateLabel = "Private booking at 18 Example Road, reference TEST-42"
        let privateItem = LioPlanSummary.Item(id: "private", label: privateLabel,
                                              startTime: "08:00", endTime: nil, fixed: nil)
        let privateMark = try stamp(privateLabel, privateLabel, at: now)
        let park = try stamp("景山公园", "Jingshan Park", at: now)
        let today = try checklist(at: now, firstItems: [privateItem])
        let page = try #require(LioTodaysPageData(checklist: today, at: now, in: zone, arrivals: [privateMark, park]))
        #expect(page.places.map(\.name.en) == ["Jingshan Park", "Palace Museum", "Nanluoguxiang"])
        #expect(page.stamps == 2)

        let ended = try checklist(at: instant("2026-12-12", hour: 10), firstItems: [privateItem])
        let recap = try #require(LioTripRecapData(checklist: ended, timeZone: zone,
                                                   arrivals: [privateMark, park], ticks: .init()))
        #expect(recap.places.map(\.name.en) == ["Jingshan Park"])
        #expect(recap.stampCount == 2)
    }

    private func instant(_ text: String, hour: Int) throws -> Date {
        let day = try #require(LioTripDay(text))
        return day.start(in: zone).addingTimeInterval(TimeInterval(hour * 3600))
    }

    private func stamp(_ nameZH: String, _ nameEN: String, at date: Date) throws -> LioPassportStamps.Stamp {
        let key = try #require(LioPassportPlaces.placeKey(city: "beijing", nameZH: nameZH, nameEN: nameEN))
        return .init(placeKey: key, city: "beijing", arrivedAt: date)
    }

    private func checklist(at now: Date, ticks: LioTripTicks = .init(),
                           firstItems: [LioPlanSummary.Item] = []) throws -> LioTripChecklist {
        let arrival = try #require(LioTripDay("2026-12-08"))
        let profile = LioTripProfile(arrival: arrival, stayDays: 4, cityID: "beijing", startedAt: now)
        let plan = LioPlanSummary(tripID: "sample-trip", tripVersion: 1, title: "Sample", startDate: "2026-12-08",
                                  undated: false, days: [.init(number: 2, date: "2026-12-09", items: firstItems + [
            .init(id: "2a", label: "故宫博物院", startTime: "09:00", endTime: nil, fixed: nil),
            .init(id: "2b", label: "景山公园", startTime: "14:00", endTime: nil, fixed: nil),
            .init(id: "2c", label: "南锣鼓巷", startTime: "18:30", endTime: nil, fixed: nil),
            .init(id: "2d", label: "什刹海", startTime: "19:00", endTime: nil, fixed: nil)
        ])])
        return LioTripChecklist(.init(now: now, timeZone: zone, profile: profile, plans: [plan], ticks: ticks))
    }
}
