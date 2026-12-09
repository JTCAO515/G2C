import Testing
@testable import CJLioUser

/// #2692: the trip home's type roles and day-by-day rows with `RDTripHome` on.
@MainActor
struct LioTripHomeTypeRolesTests {
    @Test func chineseTitlesUseTheDisplayFaceAndEnglishOnesTheCardTitle() {
        #expect(LioTripHomeTypeRoles.nowTitle("落地清单 2/5") == .hanziTitle)
        #expect(LioTripHomeTypeRoles.nowTitle("Arrival checklist: 2 of 5") == .cardTitle)
    }

    @Test func anEnglishOnlyNextStopIsNotSetInTheSongFace() {
        #expect(LioTripHomeTypeRoles.nextStop("景山公园") == .hanziHero)
        #expect(LioTripHomeTypeRoles.nextStop("Jingshan Park") == .displayEN)
        #expect(LioTripHomeTypeRoles.nextStop("Lunch at 四季民福") == .hanziHero)
    }

    @Test func aTemplateDayGetsTheCanvasRowsWithKindAndBothNames() throws {
        let route = try #require(LioRoadbookTemplates.all(.english).first { $0.id == "template.beijing-3d" })
        let plan = LioPlanSummary(template: route)
        let day = try #require(LioTripChecklist.scheduleDays(plan: plan, arrival: nil, today: LioTripDay(date: .now),
                                                             phase: .beforeTrip(daysToGo: nil)).first)
        let points = try #require(LioTripHomeTypeRoles.points(plan: plan, number: day.number, stops: day.stops))
        #expect(points.count == day.stops.count)
        #expect(points.map { $0.time } == day.stops.map { $0.time })
        #expect(points.allSatisfy { !$0.nameZH.isEmpty })
    }

    @Test func aDayThePlanDoesNotHaveKeepsThePlainRows() {
        let plan = LioPlanSummary(tripID: "t", tripVersion: 1, title: "Beijing", startDate: nil, undated: true, days: [
            .init(number: 1, date: nil, items: [.init(id: "a", label: "故宫博物院", startTime: "09:00", endTime: nil, fixed: nil)])
        ])
        #expect(LioTripHomeTypeRoles.points(plan: plan, number: 3, stops: []) == nil)
        // The rows must line up one to one with the stops the home lists.
        #expect(LioTripHomeTypeRoles.points(plan: plan, number: 1, stops: []) == nil)
        #expect(LioTripHomeTypeRoles.points(plan: plan, number: 1,
                                            stops: [LioTripStopRef(name: "故宫博物院", time: "09:00")])?.count == 1)
    }
}

extension LioTripHomeTypeRolesTests {
    @Test func theNextStopPutsTheChineseNameOnTopInTheEnglishInterface() {
        let template = LioTripStopRef(name: "景山公园", time: "14:00", nameEN: "Jingshan Park")
        #expect(LioTripHomeTypeRoles.nextStopNames(template, placeZH: "景山公园", placeEN: "Jingshan Park", language: .english)
                == ("景山公园", "Jingshan Park"))
        #expect(LioTripHomeTypeRoles.nextStopNames(template, placeZH: nil, placeEN: nil, language: .chinese) == ("景山公园", nil))
        // An English label from chat, with the place's Chinese name known.
        let chat = LioTripStopRef(name: "Jingshan Park", time: "14:00")
        #expect(LioTripHomeTypeRoles.nextStopNames(chat, placeZH: "景山公园", placeEN: "Jingshan Park", language: .english)
                == ("景山公园", "Jingshan Park"))
        // No Chinese name anywhere: the English name alone (set in displayEN).
        #expect(LioTripHomeTypeRoles.nextStopNames(chat, placeZH: "", placeEN: "", language: .english) == ("Jingshan Park", nil))
    }
}
