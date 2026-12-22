import Testing
@testable import CJLioUser

struct LioToolSuggestionsTests {
    @Test(arguments: [
        (LioTripStage.beforeTrip, 12, [LioTool.payment, .metro, .translation, .currency]),
        (.arrivalDay, 22, [.arrival, .payment, .taxi, .translation]),
        (.inChina, 6, [.metro, .translation, .nearby, .taxi]),
        (.inChina, 10, [.metro, .translation, .nearby, .taxi]),
        (.inChina, 11, [.menuOrder, .showCards, .translation, .nearby]),
        (.inChina, 13, [.menuOrder, .showCards, .translation, .nearby]),
        (.inChina, 14, [.translation, .metro, .nearby, .currency]),
        (.inChina, 16, [.translation, .metro, .nearby, .currency]),
        (.inChina, 17, [.menuOrder, .showCards, .translation, .nearby]),
        (.inChina, 19, [.menuOrder, .showCards, .translation, .nearby]),
        (.inChina, 20, [.showCards, .taxi, .translation]),
        (.inChina, 5, [.showCards, .taxi, .translation]),
        (.departure, 12, [])
    ])
    func ruleTable(stage: LioTripStage, hour: Int, expected: [LioTool]) {
        let result = LioToolSuggestions.pick(stage: stage, hour: hour, available: Set(LioTool.allCases))
        #expect(result == expected)
        #expect(result.count <= 4)
    }

    @Test func unavailableToolsAreSkippedWithoutFillingFromOtherRows() {
        #expect(LioToolSuggestions.pick(stage: .inChina, hour: 11, available: [.translation, .metro]) == [.translation])
        #expect(LioToolSuggestions.pick(stage: .arrivalDay, hour: 11, available: [.metro]).isEmpty)
    }

    @Test func legacyDatedPlanWithoutDayRowsEndsLikeTheTripHome() throws {
        let yesterday = try #require(LioTripDay("2026-12-01"))
        let today = yesterday.adding(days: 1)
        let plan = LioPlanSummary(tripID: "legacy", tripVersion: 1, title: "Beijing",
                                  startDate: yesterday.description, undated: false, days: [])
        let profile = LioTravelProfile.aggregate(tripHome: nil, plans: [plan], nationality: nil, hotel: nil,
                                                 showCard: nil, today: today)
        let phase = try #require(profile.tripPhase)
        #expect(phase == .ended)
        #expect(profile.stayDays == nil, "other tools retain their existing date inputs")
        #expect(LioToolSuggestions.pick(stage: phase.stage, hour: 10, available: [.metro]).isEmpty)
    }

    @Test func mealTimeOpensRestaurantCardsWhileNightOpensTheList() {
        #expect(LioToolSuggestions.route(for: .showCards, stage: .inChina, hour: 17)?[LioShowCardSection.routeKey]
                == LioToolSuggestions.restaurantSection)
        #expect(LioToolSuggestions.route(for: .showCards, stage: .inChina, hour: 20)?.parameters.isEmpty == true)
    }

    @Test func eveningSuggestionsRestoreReturnHotelOnlyWhenStandaloneEntryIsEnabled() {
        let all = Set(LioTool.allCases)
        #expect(LioToolSuggestions.pick(stage: .inChina, hour: 20, available: all) == [.showCards, .taxi, .translation])
        #expect(LioToolSuggestions.pick(stage: .inChina, hour: 20, available: all, standaloneReturnHotel: true)
                == [.returnHotel, .taxi, .showCards, .translation])
    }
}
