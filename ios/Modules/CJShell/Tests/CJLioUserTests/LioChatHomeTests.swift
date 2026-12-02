import Foundation
import Testing
@testable import CJLioUser

struct LioChatHomeTests {
    private let zone = LioTripChecklist.beijing

    @Test(arguments: ["beijing", "shanghai", "guangzhou"])
    func firstCitiesHaveSixDifferentIdeas(city: String) {
        let cards = LioChatIdea.cards(city: city)
        #expect(cards.count == 6)
        #expect(Set(cards.map(\.id)).count == 6)
        #expect(cards.allSatisfy { $0.id.hasPrefix("idea.\(city).") })
        #expect(LioChatIdea.cards(city: "chengdu").isEmpty)
    }

    @Test func aMissingIllustrationStillGivesABilingualDraft() throws {
        let card = try #require(LioChatIdea.cards(city: "beijing").first)
        #expect(card.prompt(nil, language: .english) == "Can you help me with this idea? Hutongs on foot, half a day")
        #expect(card.prompt(nil, language: .chinese) == "能给我这个旅行灵感的建议吗？走着逛胡同，半天")
    }

    @Test func noCurrentTripAndEndedTripHaveNoStrip() throws {
        let arrival = try #require(LioTripDay("2026-03-10"))
        let now = arrival.adding(days: 10).start(in: zone)
        let noTrip = LioTripChecklist(.init(now: now, timeZone: zone))
        #expect(LioNowStripCopy(checklist: noTrip, city: "Shanghai", now: now, timeZone: zone, language: .english) == nil)

        let profile = LioTripProfile(arrival: arrival, stayDays: 3, cityID: "shanghai", startedAt: now)
        let ended = LioTripChecklist(.init(now: now, timeZone: zone, profile: profile))
        #expect(LioNowStripCopy(checklist: ended, city: "Shanghai", now: now, timeZone: zone, language: .english) == nil)
    }

    @Test func theBeforeTripStripUsesTheNextOpenTask() throws {
        let arrival = try #require(LioTripDay("2026-03-10"))
        let now = arrival.adding(days: -3).start(in: zone)
        let profile = LioTripProfile(arrival: arrival, stayDays: 3, cityID: "shanghai", startedAt: now)
        let checklist = LioTripChecklist(.init(now: now, timeZone: zone, profile: profile))
        let english = try #require(LioNowStripCopy(checklist: checklist, city: "Shanghai", now: now, timeZone: zone, language: .english))
        let chinese = try #require(LioNowStripCopy(checklist: checklist, city: "上海", now: now, timeZone: zone, language: .chinese))
        #expect(english.leading == "Shanghai · 3 days to go")
        #expect(english.next == "Next: Set up Alipay or Weixin Pay")
        #expect(chinese.leading == "上海 · 还有 3 天")
        #expect(chinese.next == "下一步：开通支付宝或微信支付")
    }

    @Test func theInChinaStripUsesTheNextStopFromThePlan() throws {
        let arrival = try #require(LioTripDay("2026-03-10"))
        let date = arrival.adding(days: 1)
        let now = date.start(in: zone).addingTimeInterval(9 * 3_600)
        let profile = LioTripProfile(arrival: arrival, stayDays: 3, cityID: "shanghai", startedAt: now)
        let plan = LioPlanSummary(tripID: "trip", tripVersion: 1, title: "Shanghai", startDate: arrival.description,
                                  undated: false, days: [.init(number: 2, date: date.description, items: [
                                    .init(id: "past", label: "外滩", startTime: "08:00", endTime: nil, fixed: nil),
                                    .init(id: "next", label: "豫园", startTime: "10:00", endTime: nil, fixed: nil)
                                  ])])
        let checklist = LioTripChecklist(.init(now: now, timeZone: zone, profile: profile, plans: [plan]))
        let copy = try #require(LioNowStripCopy(checklist: checklist, city: "上海", now: now, timeZone: zone, language: .chinese))
        #expect(copy.leading.hasPrefix("第 2 天 · "))
        #expect(copy.next == "下一站：豫园")
    }
}
