import Foundation
import Testing
@testable import CJLioUser

/// #1789: shares from map and social apps become a taxi search, read from their text alone.
struct LioSharedPlaceTests {
    private func place(_ shared: String) throws -> LioSharedPlace.Place {
        guard case .place(let place) = try #require(LioSharedPlace.read(shared)) else {
            Issue.record("expected a place from \(shared)")
            throw CancellationError()
        }
        return place
    }

    @Test func offUnlessTheBuildSaysYes() {
        #expect(LioSharedPlace.infoKey == "G2CSharedPlaceEnabled")
        #expect(LioSharedPlace.enabled(infoValue: "YES"))
        for value: Any? in [nil, "", "NO", "$(G2C_SHARED_PLACE_ENABLED)", true] {
            #expect(!LioSharedPlace.enabled(infoValue: value))
        }
    }

    @Test func plainTypingIsNotAShare() {
        #expect(LioSharedPlace.read("故宫") == nil)
        #expect(LioSharedPlace.read("Temple of Heaven") == nil)
        #expect(LioSharedPlace.read("  北京市东城区景山前街4号 ") == nil)
    }

    @Test func amapTextGivesNameAddressAndCity() throws {
        let shared = "【高德地图】故宫博物院\n北京市东城区景山前街4号\nhttps://surl.amap.com/2pQ4xYz1"
        let place = try place(shared)
        #expect(place.name == "故宫博物院")
        #expect(place.address == "北京市东城区景山前街4号")
        #expect(place.city == .beijing)
        #expect(place.source == .amap)
        #expect(place.coordinate == nil)
    }

    @Test func amapMarkerLinkPutsLongitudeFirst() throws {
        let place = try place("https://uri.amap.com/marker?position=121.490317,31.241701&name=%E5%A4%96%E6%BB%A9")
        #expect(place.name == "外滩")
        #expect(place.coordinate == .init(latitude: 31.241701, longitude: 121.490317, referenceSystem: .gcj02))
        // D01: coordinate-only links do not auto-guess city; traveler confirms city explicitly.
        #expect(place.city == nil)
    }

    @Test func appleMapsPlaceLinkGivesNameAndCoordinate() throws {
        let link = "https://maps.apple.com/place?address=%E6%99%AF%E5%B1%B1%E5%89%8D%E8%A1%974%E5%8F%B7&coordinate=39.916345,116.397155&name=The%20Palace%20Museum&place-id=I1234"
        let place = try place("The Palace Museum\n" + link)
        #expect(place.name == "The Palace Museum")
        #expect(place.address == "景山前街4号")
        #expect(place.coordinate == .init(latitude: 39.916345, longitude: 116.397155, referenceSystem: .gcj02))
        #expect(place.city == nil)
        #expect(place.source == .appleMaps)
    }

    @Test func olderAppleMapsLinkUsesQAndLl() throws {
        let place = try place("https://maps.apple.com/?q=Kuanzhai%20Alley&ll=30.6638,104.0537")
        #expect(place.name == "Kuanzhai Alley")
        #expect(place.city == nil)
    }

    @Test func googleMapsPlaceLinkGivesNameAndCoordinate() throws {
        let place = try place("https://www.google.com/maps/place/Canton+Tower/@23.1065,113.3245,17z/data=!3m1")
        #expect(place.name == "Canton Tower")
        #expect(place.coordinate?.latitude == 23.1065)
        #expect(place.city == nil)
        #expect(place.source == .googleMaps)
    }

    @Test func googleMapsShareTextKeepsTheEnglishAddressWhole() throws {
        let shared = "Forbidden City\n4 Jingshan Front St, Dongcheng, Beijing, China, 100009\nhttps://maps.app.goo.gl/AbCdEf123"
        let place = try place(shared)
        #expect(place.name == "Forbidden City")
        #expect(place.address == "4 Jingshan Front St, Dongcheng, Beijing, China, 100009")
        #expect(place.city == .beijing)
    }

    @Test func bareShortLinksCannotBeRead() {
        #expect(LioSharedPlace.read("https://maps.app.goo.gl/AbCdEf123?g_st=ic") == .unreadable(.googleMaps))
        #expect(LioSharedPlace.read("https://surl.amap.com/2pQ4xYz1") == .unreadable(.amap))
    }

    @Test func dianpingTextSkipsPriceAndKeepsTheShop() throws {
        let shared = "【大众点评】四季民福烤鸭店(故宫店)，地址：东城区南池子大街11号，人均¥150 https://m.dianping.com/shopshare/k1Ab2"
        let place = try place(shared)
        #expect(place.name == "四季民福烤鸭店(故宫店)")
        #expect(place.address == "东城区南池子大街11号")
        #expect(place.source == .dianping)
    }

    @Test func xiaohongshuBoilerplateIsNotAPlace() {
        let shared = "小美发布了一篇小红书笔记，快来看吧！😆 4Gx8sXyz 😆 http://xhslink.com/a/AbC123，复制本条信息，打开【小红书】App查看精彩内容！"
        #expect(LioSharedPlace.read(shared) == .unreadable(.xiaohongshu))
    }

    @Test func xiaohongshuWithAPlaceLineUsesIt() throws {
        let shared = "成都｜宽窄巷子半日游\n📍宽窄巷子\nhttp://xhslink.com/a/AbC123，复制本条信息，打开【小红书】App查看精彩内容！"
        let place = try place(shared)
        #expect(place.name == "宽窄巷子")
        #expect(place.city == .chengdu)
    }

    @Test func longNamesAreClippedToTheSearchLimit() throws {
        let name = String(repeating: "长", count: 120)
        let place = try place("【高德地图】\(name)\nhttps://surl.amap.com/x")
        #expect(place.name.count == LioTaxiSearchQuery.maximumLength)
    }

    @Test func cityNamesInAddressesPickTheRightCity() {
        #expect(LioTaxiCity.named(in: "广州市越秀区北京路") == .guangzhou)
        #expect(LioTaxiCity.named(in: "Beijing Road, Yuexiu, Guangzhou") == .guangzhou)
        #expect(LioTaxiCity.named(in: "Bell Tower, Xian") == .xian)
        #expect(LioTaxiCity.named(in: "Nowhere Street") == nil)
    }

    @Test func streetsNamedAfterCitiesAreNotCities() throws {
        #expect(LioTaxiCity.named(in: "北京路步行街") == nil)
        #expect(LioTaxiCity.named(in: "北京路步行街 广州") == .guangzhou)
        #expect(LioTaxiCity.named(in: "上海市黄浦区成都北路1号") == .shanghai)
        #expect(LioTaxiCity.named(in: "重庆南路 上海") == .shanghai)
        #expect(LioTaxiCity.named(in: "Beijing Road East, Yuexiu") == nil)
        #expect(LioTaxiCity.named(in: "Chengdu Rd, Shanghai") == .shanghai)
        let place = try place("【大众点评】北京路步行街，地址：越秀区北京路，人均¥50 https://m.dianping.com/shopshare/k1")
        #expect(place.city == nil)
    }

    @Test func searchBiasKeepsOnlyPointsInTheChosenCity() {
        let bund = LioTaxiPlace.Coordinate(latitude: 31.2417, longitude: 121.4903, referenceSystem: .gcj02)
        let palace = LioTaxiPlace.Coordinate(latitude: 39.9163, longitude: 116.3971, referenceSystem: .gcj02)
        let suzhou = LioTaxiPlace.Coordinate(latitude: 31.3243, longitude: 120.6290, referenceSystem: .gcj02)
        #expect(LioSharedPlace.searchBias(shared: bund, pickup: palace, city: .shanghai) == bund)
        #expect(LioSharedPlace.searchBias(shared: bund, pickup: palace, city: .beijing) == palace)
        #expect(LioSharedPlace.searchBias(shared: nil, pickup: palace, city: .beijing) == palace)
        #expect(LioSharedPlace.searchBias(shared: bund, pickup: nil, city: .chengdu) == nil)
        // D01: Suzhou (~85 km from Shanghai) must never bias a Shanghai taxi search.
        #expect(LioSharedPlace.searchBias(shared: suzhou, pickup: nil, city: .shanghai) == nil)
    }

    @Test func linksStopAtChinesePunctuation() {
        let links = LioSharedPlace.links(in: "看这里 http://xhslink.com/a/AbC123，复制本条信息")
        #expect(links.map(\.absoluteString) == ["http://xhslink.com/a/AbC123"])
    }
}
