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

    @Test func nowStripArrivalNeverClaimsLandedAndDepartureAddsLiveCheckNote() throws {
        let arrival = try #require(LioTripDay("2026-03-10"))
        let profile = LioTripProfile(arrival: arrival, stayDays: 3, cityID: "shanghai", startedAt: arrival.start(in: zone))
        let arrivalList = LioTripChecklist(.init(now: arrival.start(in: zone), timeZone: zone, profile: profile))
        let arrivalEN = try #require(LioNowStripCopy(checklist: arrivalList, city: "Shanghai",
                                                     now: arrival.start(in: zone), timeZone: zone, language: .english))
        let arrivalZH = try #require(LioNowStripCopy(checklist: arrivalList, city: "上海",
                                                     now: arrival.start(in: zone), timeZone: zone, language: .chinese))
        #expect(!arrivalEN.leading.localizedStandardContains("landed"))
        #expect(!arrivalZH.leading.contains("已落地"))
        #expect(arrivalEN.note != nil && arrivalZH.note != nil)

        let departureNow = arrival.adding(days: 2).start(in: zone).addingTimeInterval(8 * 3_600)
        let depList = LioTripChecklist(.init(now: departureNow, timeZone: zone, profile: profile))
        let depEN = try #require(LioNowStripCopy(checklist: depList, city: "Shanghai",
                                                 now: departureNow, timeZone: zone, language: .english))
        let depZH = try #require(LioNowStripCopy(checklist: depList, city: "上海",
                                                 now: departureNow, timeZone: zone, language: .chinese))
        #expect(depEN.note?.localizedStandardContains("live status") == true)
        #expect(depZH.note?.contains("实时") == true)
    }

    @Test func tabBarOrderIdentifiersAndBilingualRefresh() {
        #expect(LioTabCopy.displayOrder == [.trips, .tools, .me, .chat])
        #expect(LioTabCopy.displayOrder.map(LioTabCopy.identifier) == [
            "lio.tab.trips", "lio.tab.tools", "lio.tab.me", "lio.tab.chat"
        ])
        #expect(LioTabCopy.displayOrder.map { LioTabCopy.title($0, language: .english) } == [
            "Trips", "Toolkit", "Me", "Lio"
        ])
        #expect(LioTabCopy.displayOrder.map { LioTabCopy.title($0, language: .chinese) } == [
            "行程", "工具箱", "我的", "Lio"
        ])
    }

    @Test func toolkitSixQuickSlotsPicksAndCompactGridIsolation() {
        #expect(LioToolkitLayout.QuickSlot.allCases.map { $0.title(.english) } == [
            "Translate", "Shop", "Ride", "Transport", "Roadbook", "Nearby"
        ])
        #expect(LioToolkitLayout.QuickSlot.allCases.map { $0.title(.chinese) } == [
            "翻译", "购物", "打车", "交通", "路书", "附近"
        ])

        let withoutTransport: Set<LioTool> = [.scan, .translation, .taxi, .metro, .roadbook, .nearby]
        #expect(LioToolkitLayout.QuickSlot.transport.tool(visible: withoutTransport) == .metro)
        #expect(LioToolkitLayout.QuickSlot.translate.route(visible: withoutTransport)?.tool == .translation)
        let shopRoute = LioToolkitLayout.QuickSlot.shop.route(visible: withoutTransport)
        #expect(shopRoute?.tool == .scan)
        #expect(shopRoute?["mode"] == "shop")
        #expect(LioToolkitLayout.QuickSlot.shop.identifier(visible: withoutTransport) == "lio.tools.shop")
        #expect(LioToolkitLayout.QuickSlot.ride.route(visible: withoutTransport)?.tool == .taxi)
        #expect(LioToolkitLayout.QuickSlot.roadbook.route(visible: withoutTransport)?.tool == .roadbook)
        #expect(LioToolkitLayout.QuickSlot.nearby.route(visible: withoutTransport)?.tool == .nearby)

        let withTransport = withoutTransport.union([.transport])
        #expect(LioToolkitLayout.QuickSlot.transport.tool(visible: withTransport) == .transport)

        #expect(LioToolkitLayout.PicksSlot.allCases.map(\.category) == ["hotels", "food", "sights", "for-you"])
        for slot in LioToolkitLayout.PicksSlot.allCases {
            #expect(slot.route?.tool == .picks)
            #expect(slot.route?["category"] == slot.category)
        }

        let visible: [LioTool] = [
            .showCards, .translation, .faceToFace, .taxi, .metro, .transport, .hotels, .nearby,
            .menuOrder, .attractionBooking, .reminders, .convenience, .money, .payment, .currency,
            .returnHotel, .roadbook, .localSupport, .scan, .picks
        ]
        let compact = LioToolkitLayout.compactTools(visible: visible)
        #expect(compact == [
            .payment, .currency, .menuOrder, .attractionBooking,
            .showCards, .faceToFace, .reminders, .convenience, .localSupport
        ])
        #expect(compact.map { LioToolkitLayout.compactTitle($0, language: .english) } == [
            "Pay", "FX", "Menu", "Tickets", "Cards", "Face-to-Face", "Reminders", "Essentials", "SOS"
        ])
        #expect(!compact.contains(.metro), "Metro is merged into Transport and not duplicated below")
        #expect(!compact.contains(.returnHotel))
        #expect(!compact.contains(.hotels))
        for tool in compact {
            #expect(!LioToolkitLayout.compactTitle(tool, language: .chinese).isEmpty)
            #expect(!LioToolkitLayout.compactSymbol(tool).isEmpty)
        }
        let sections = LioToolkitLayout.sections(visible: visible)
        let allSectionTools = sections.flatMap(\.tools)
        #expect(!allSectionTools.contains(.metro))
        #expect(!allSectionTools.contains(.returnHotel))
        #expect(!allSectionTools.contains(.hotels))
    }

    @Test func welcomeEntriesAreSkippableAndHiddenOnRestoredHistory() {
        #expect(LioWelcomeEntry.allCases.count == 3)
        #expect(LioWelcomeEntry.shouldShow(hasRestoredHistory: false, hasTrip: false, dismissed: false))
        #expect(!LioWelcomeEntry.shouldShow(hasRestoredHistory: true, hasTrip: false, dismissed: false))
        #expect(!LioWelcomeEntry.shouldShow(hasRestoredHistory: false, hasTrip: true, dismissed: false))
        #expect(!LioWelcomeEntry.shouldShow(hasRestoredHistory: false, hasTrip: false, dismissed: true))
        for entry in LioWelcomeEntry.allCases {
            #expect(!entry.title(.english).isEmpty && !entry.title(.chinese).isEmpty)
            #expect(!entry.starterDraft(.english).isEmpty && !entry.starterDraft(.chinese).isEmpty)
        }
    }
}
