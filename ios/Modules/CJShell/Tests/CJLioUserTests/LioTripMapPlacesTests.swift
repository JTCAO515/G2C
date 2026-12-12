import Foundation
import Testing
@testable import CJLioUser

/// #2695: the places the full-screen map's sheet and card show, numbered as the map numbers them.
@MainActor struct LioTripMapPlacesTests {
    private var canvas: LioTripCanvas { LioTripCanvas(plan: LioTripCanvasTests.plan()) }

    @Test func drawerCanBuildRowsOffMainActorAndSelectOnMainActor() async {
        let places = Array(LioTripMapPlaces.from(canvas: canvas).prefix(3))
        var selected: String?
        let select: @MainActor @Sendable (String) -> Void = { selected = $0 }
        let ids = await Task.detached {
            let rows = LioTripMapPlaceRow.rows(places, showsDay: false, language: .chinese, select: select)
            let items = rows.data.map(rows.content)
            return await MainActor.run {
                if let last = items.last { last.select(last.place.id) }
                return items.map { $0.place.id }
            }
        }.value
        #expect(ids == places.map(\.id))
        #expect(ids.count == 3)
        #expect(selected == places.last?.id)
    }

    @Test func canvasPlacesMatchTheMapsDaysNumbersAndIDs() {
        let places = LioTripMapPlaces.from(canvas: canvas)
        let map = LioTripMapInput(canvas: canvas, language: .chinese)
        #expect(places.map(\.id) == map.days.flatMap(\.points).map(\.id))
        #expect(places.map(\.day) == map.days.flatMap { day in day.points.map { _ in day.number } })
        #expect(places.map(\.number) == map.days.flatMap(\.points).map(\.number))
        #expect(places[0].nameZH == "天安门广场" && places[0].secondName == "Tiananmen Square")
        #expect(places[0].coordinate != nil && places[2].coordinate == nil)
    }

    @Test func aDayFiltersAndNilKeepsEveryPlace() {
        let places = LioTripMapPlaces.from(canvas: canvas)
        #expect(LioTripMapPlaces.places(places, day: 2).map(\.id) == ["d", "e"])
        #expect(LioTripMapPlaces.places(places, day: nil).count == places.count)
        #expect(LioTripMapPlaces.places(places, day: 9).isEmpty)
    }

    @Test func positionHeadingAndSpokenTextInBothLanguages() {
        let place = LioTripMapPlace(id: "x", nameZH: "故宫博物院", nameEN: "The Palace Museum", address: "景山前街4号",
                                    latitude: 39.9, longitude: 116.4, day: 2, number: 3, time: "09:00")
        #expect(place.position(.chinese) == "第 2 天 · 第 3 站" && place.position(.english) == "Day 2 · Stop 3")
        #expect(LioTripMapPlaces.heading(day: 2, count: 4, language: .chinese) == "第 2 天 · 4 个地点")
        #expect(LioTripMapPlaces.heading(day: nil, count: 1, language: .english) == "Every day · 1 place")
        #expect(LioTripMapPlaces.spoken(place, language: .chinese) == "第 2 天第 3 站，故宫博物院，The Palace Museum，09:00")
    }

    @Test func secondNameOnlyWhenItSaysSomethingElse() {
        func place(_ en: String) -> LioTripMapPlace {
            .init(id: "x", nameZH: "南锣鼓巷", nameEN: en, address: nil, latitude: nil, longitude: nil, day: 1, number: 1, time: nil)
        }
        #expect(place("  ").secondName == nil && place("南锣鼓巷").secondName == nil)
        #expect(place("Nanluoguxiang").secondName == "Nanluoguxiang")
    }

    @Test func aPlaceWithoutPositionSearchesMapsByNameAndAddress() throws {
        let place = LioTripMapPlace(id: "x", nameZH: "南锣鼓巷", nameEN: "", address: "东城区南锣鼓巷",
                                    latitude: nil, longitude: nil, day: 1, number: 1, time: nil)
        let url = try #require(LioTripMapPlaces.mapsSearchURL(place))
        #expect(url.host == "maps.apple.com")
        #expect(URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems?.first?.value == "南锣鼓巷 东城区南锣鼓巷")
        #expect(url.absoluteString.contains("daddr="))
        let plus = LioTripMapPlace(id: "y", nameZH: "A+B", nameEN: "", address: nil, latitude: nil, longitude: nil,
                                   day: 1, number: 1, time: nil)
        let plusURL = try #require(LioTripMapPlaces.mapsSearchURL(plus))
        #expect(plusURL.absoluteString.contains("A%2BB") && !plusURL.absoluteString.contains("A+B"))
    }

    @Test func savedPlanPlacesKeepOnlyCheckedAddressesAndPositions() {
        let itinerary = LioRichItinerary(title: "t", undated: true, days: [.init(number: 1, date: nil, theme: "", area: "", stops: [
            .init(id: "s1", kind: .sight, text: "a", time: "10:00",
                  place: .init(nameZH: "故宫", nameEN: "Palace", address: "地址", matched: true, point: .init(latitude: 39.9, longitude: 116.4)),
                  note: nil, tip: nil),
            .init(id: "s2", kind: .sight, text: "b", time: nil,
                  place: .init(nameZH: "某处", nameEN: "Somewhere", address: "猜的", matched: false, point: .init(latitude: 1, longitude: 1)),
                  note: nil, tip: nil),
        ], legs: [])], lodgingArea: "", hotels: [])
        let places = LioTripMapPlaces.from(itinerary: itinerary)
        #expect(places.map(\.number) == [1, 2] && places[0].address == "地址" && places[0].coordinate != nil)
        #expect(places[1].address == nil && places[1].coordinate == nil)
    }
}
