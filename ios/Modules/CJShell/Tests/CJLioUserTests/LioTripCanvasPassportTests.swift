import Testing
@testable import CJLioUser

@MainActor
struct LioTripCanvasPassportTests {
    @Test func anUnnamedChatSegmentCannotUseTheFirstArrivalCityForAStopInAnotherCity() throws {
        let plan = LioPlanSummary(tripID: "two-cities", tripVersion: 1, title: "Beijing and Shanghai",
                                  startDate: nil, undated: true, days: [
            .init(number: 1, date: nil, items: [
                .init(id: "palace", label: "故宫博物院", startTime: nil, endTime: nil, fixed: nil)
            ]),
            .init(number: 2, date: nil, items: [
                .init(id: "bund", label: "外滩", startTime: nil, endTime: nil, fixed: nil)
            ])
        ])
        let canvas = LioTripCanvas(plan: plan)
        let bund = try #require(canvas.point("bund"))
        #expect(canvas.segments.count == 1)
        #expect(canvas.segments.first?.name == nil)
        #expect(LioTripCanvasStamp(point: bund, in: canvas, dayID: "day-2", templateCity: "beijing") == nil)
    }

    @Test func aTemplateCityAppliesToItsListedStopButNotAnUnplacedEdit() throws {
        let route = try #require(LioRoadbookTemplates.all(.english).first { $0.id == "template.beijing-3d" })
        let plan = LioPlanSummary(template: route)
        let canvas = LioTripCanvas(plan: plan)
        let day = try #require(canvas.days.first)
        let point = try #require(day.points.first)
        let stamp = try #require(LioTripCanvasStamp(point: point, in: canvas, dayID: day.id, templateCity: "beijing"))
        #expect(stamp.city == "beijing")
        #expect(stamp.placeKey.hasPrefix("template:"))

        var edited = point
        edited.placeID = nil
        edited.nameZH = "外滩"
        #expect(LioTripCanvasStamp(point: edited, in: canvas, dayID: day.id, templateCity: "beijing") == nil)
    }
}
