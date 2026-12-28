import Foundation
import Testing
@testable import CJLioUser

/// #2005: Explore keeps only the nearby results that are places we have collected, best first.
struct LioExploreGuideTests {
    private func place(_ id: String, _ zh: String, city: String = "beijing", category: String = "food",
                       tier: String = "main", rank: Int? = nil, aliases: [String] = [], amap: String? = nil,
                       lat: Double? = 39.91, lng: Double? = 116.40) -> [String: Any] {
        var row: [String: Any] = ["id": id, "city": city, "category": category, "tier": tier, "name_zh": zh, "name_en": id,
                                  "aliases_zh": aliases, "review": ["status": "approved"]]
        if let rank { row["rank"] = rank }
        var location: [String: Any] = [:]
        if let amap { location["amap_id"] = amap }
        if let lat, let lng { location["gcj02"] = ["lat": lat, "lng": lng] }
        if !location.isEmpty { row["location"] = location }
        return row
    }

    private func catalog(_ rows: [[String: Any]]) throws -> LioPlaceCatalog {
        LioPlaceCatalog(library: try JSONSerialization.data(withJSONObject: ["places": rows]))
    }

    private func poi(_ id: String, _ name: String, _ category: LioNearbyPlace.Category, meters: Int? = 100,
                     lat: Double = 39.91, lng: Double = 116.40,
                     address: String? = "北京市东城区示例街1号", city: String? = "北京") -> LioNearbyPOI {
        LioNearbyPOI(id: id, name: name, address: address, city: city, category: category,
                     coordinate: .init(latitude: lat, longitude: lng, referenceSystem: .gcj02),
                     meters: meters, rating: nil, cost: nil, hours: nil, photo: nil)
    }

    private let all = Set(LioExploreGuide.Kind.allCases)

    @Test func keepsOnlyNearbyResultsThatAreInTheLibrary() throws {
        let library = try catalog([place("pl_bj_a", "全聚德烤鸭店"), place("pl_bj_b", "故宫博物院", category: "attraction")])
        let items = LioExploreGuide.intersect([
            poi("1", "全聚德烤鸭店", .food), poi("2", "路边小店", .food), poi("3", "故宫博物院", .sights),
        ], with: library, kinds: all)
        #expect(Set(items.map(\.id)) == ["pl_bj_a", "pl_bj_b"])
    }

    @Test func matchesByAmapIdBeforeName() throws {
        let library = try catalog([place("pl_bj_a", "完全不同的名字", amap: "B0FFF")])
        #expect(LioExploreGuide.match(poi("B0FFF", "别的名字", .food), in: library)?.id == "pl_bj_a")
        #expect(LioExploreGuide.match(poi("B0000", "别的名字", .food), in: library) == nil)
    }

    @Test func matchesNamesWithoutBranchNotesAndAliases() throws {
        let library = try catalog([place("pl_bj_a", "全聚德(前门店)", aliases: ["Quanjude"]),
                                   place("pl_bj_b", "老北京炸酱面馆")])
        #expect(LioExploreGuide.match(poi("1", "全聚德烤鸭店（王府井店）", .food), in: library)?.id == "pl_bj_a")
        #expect(LioExploreGuide.match(poi("2", "老北京炸酱面馆 (簋街店)", .food), in: library)?.id == "pl_bj_b")
        // Too short to trust, and a different place with a similar start.
        #expect(LioExploreGuide.match(poi("3", "全", .food), in: library) == nil)
        #expect(LioExploreGuide.match(poi("4", "老北京", .food), in: library)?.id == "pl_bj_b") // 3 characters, contained
        #expect(LioExploreGuide.match(poi("5", "北京", .food), in: library) == nil)
        #expect(LioExploreGuide.core("全聚德烤鸭店 (前门店)") == "全聚德烤鸭店")
        #expect(LioExploreGuide.core("A·B  C【x】") == "abc")
    }

    @Test func aFarAwayBranchIsNotOurPlace() throws {
        let library = try catalog([place("pl_bj_a", "全聚德烤鸭店", lat: 39.90, lng: 116.40)])
        #expect(LioExploreGuide.match(poi("1", "全聚德烤鸭店", .food, lat: 39.90, lng: 116.401), in: library)?.id == "pl_bj_a")
        #expect(LioExploreGuide.match(poi("2", "全聚德烤鸭店", .food, lat: 39.99, lng: 116.40), in: library) == nil)
    }

    @Test func neverMatchesHotelsOrHubs() throws {
        let library = try catalog([place("pl_bj_h", "北京示例酒店", category: "hotel"), place("pl_bj_x", "首都机场", category: "hub")])
        #expect(LioExploreGuide.match(poi("1", "北京示例酒店", .food), in: library) == nil)
        #expect(LioExploreGuide.match(poi("2", "首都机场", .sights), in: library) == nil)
    }

    @Test func respectsTheChosenKindsAndTheResultsOwnKind() throws {
        let library = try catalog([place("pl_bj_a", "全聚德烤鸭店"), place("pl_bj_b", "故宫博物院", category: "attraction"),
                                   place("pl_bj_c", "王府井百货", category: "shopping")])
        let results = [poi("1", "全聚德烤鸭店", .food), poi("2", "故宫博物院", .sights), poi("3", "王府井百货", .shopping)]
        #expect(Set(LioExploreGuide.intersect(results, with: library, kinds: [.food]).map(\.id)) == ["pl_bj_a"])
        #expect(Set(LioExploreGuide.intersect(results, with: library, kinds: [.sights, .shopping]).map(\.id)) == ["pl_bj_b", "pl_bj_c"])
        #expect(LioExploreGuide.intersect(results, with: library, kinds: []).isEmpty)
        // A result AMap files as shopping is not our restaurant of the same name.
        #expect(LioExploreGuide.intersect([poi("9", "全聚德烤鸭店", .shopping)], with: library, kinds: all).isEmpty)
    }

    @Test func ordersMainTierThenRankThenNearest() throws {
        let library = try catalog([place("pl_bj_a", "甲餐厅", tier: "backup", rank: 1), place("pl_bj_b", "乙餐厅", rank: 2),
                                   place("pl_bj_c", "丙餐厅", rank: 1), place("pl_bj_d", "丁餐厅"), place("pl_bj_e", "戊餐厅")])
        let results = [poi("1", "甲餐厅", .food, meters: 10), poi("2", "乙餐厅", .food, meters: 50),
                       poi("3", "丙餐厅", .food, meters: 900), poi("4", "丁餐厅", .food, meters: 300),
                       poi("5", "戊餐厅", .food, meters: 100)]
        #expect(LioExploreGuide.intersect(results, with: library, kinds: all).map(\.id)
                == ["pl_bj_c", "pl_bj_b", "pl_bj_e", "pl_bj_d", "pl_bj_a"])
    }

    @Test func aPlaceFoundTwiceKeepsItsNearestResult() throws {
        let library = try catalog([place("pl_bj_a", "全聚德烤鸭店")])
        let items = LioExploreGuide.intersect([poi("1", "全聚德烤鸭店", .food, meters: 700), poi("2", "全聚德烤鸭店", .food, meters: 200)],
                                              with: library, kinds: all)
        #expect(items.map(\.metres) == [200])
    }

    @Test func pinUsesTheCoordinateOfTheKeptResult() throws {
        let library = try catalog([place("pl_bj_a", "甲餐厅", lat: 39.911, lng: 116.40)])
        let far = poi("1", "甲餐厅", .food, meters: 700, lat: 39.910)
        let near = poi("2", "甲餐厅", .food, meters: 200, lat: 39.912)
        let items = LioExploreGuide.intersect([far, near], with: library, kinds: all)
        #expect(items.map(\.coordinate) == [near.coordinate])
    }

    @Test func qingdaoLuXunParkNeverMatchesShanghaiEntryEvenWithoutCatalogCoordinates() throws {
        // D01 regression: Shanghai Lu Xun Park (missing catalog coordinates) must NEVER match Qingdao Lu Xun Park.
        let library = try catalog([
            place("pl_sh_luxun", "鲁迅公园", city: "shanghai", category: "attraction", lat: nil, lng: nil),
            place("pl_sh_luxun_coord", "鲁迅公园", city: "shanghai", category: "attraction", lat: 31.2712, lng: 121.4835),
        ])
        let qingdaoPOI = poi(
            "B0FFQINGDAO", "鲁迅公园", .sights, meters: 150,
            lat: 36.0548, lng: 120.3304,
            address: "山东省青岛市市南区琴屿路1号",
            city: "青岛市"
        )
        #expect(LioExploreGuide.match(qingdaoPOI, in: library, confirmedCity: "青岛") == nil)
        #expect(LioExploreGuide.intersect([qingdaoPOI], with: library, kinds: all, confirmedCity: "青岛").isEmpty)
    }

    @Test func nameFallbackRequiresConfirmedCityCoordinatesAndUniqueMatch() throws {
        // 1. Coordinate-less catalog entry must NOT bypass distance check even in the same city.
        let noCoordLibrary = try catalog([
            place("pl_bj_nocoord", "景山公园", city: "beijing", category: "attraction", lat: nil, lng: nil),
        ])
        let bjPOI = poi("1", "景山公园", .sights, lat: 39.924, lng: 116.397, address: "北京市西城区景山西街44号", city: "北京市")
        #expect(LioExploreGuide.match(bjPOI, in: noCoordLibrary, confirmedCity: "北京") == nil)

        // 2. Missing confirmed city blocks name fallback even when coordinates match.
        let validLibrary = try catalog([
            place("pl_bj_jingshan", "景山公园", city: "beijing", category: "attraction", lat: 39.924, lng: 116.397),
        ])
        let unconfirmedPOI = poi("2", "景山公园", .sights, lat: 39.924, lng: 116.397, address: nil, city: nil)
        #expect(LioExploreGuide.match(unconfirmedPOI, in: validLibrary, confirmedCity: nil) == nil)
        #expect(LioExploreGuide.match(unconfirmedPOI, in: validLibrary, confirmedCity: "北京")?.id == "pl_bj_jingshan")

        // 3. Ambiguous duplicate entries within 500m in the same city return nil instead of guessing.
        let ambiguousLibrary = try catalog([
            place("pl_bj_dup1", "老字号茶馆", city: "beijing", category: "food", lat: 39.9100, lng: 116.4000),
            place("pl_bj_dup2", "老字号茶馆", city: "beijing", category: "food", lat: 39.9102, lng: 116.4002),
        ])
        let teaPOI = poi("3", "老字号茶馆", .food, lat: 39.9101, lng: 116.4001, address: "北京市东城区前门大街1号", city: "北京市")
        #expect(LioExploreGuide.match(teaPOI, in: ambiguousLibrary, confirmedCity: "北京") == nil)

        // 4. Explicit cross-city contradiction blocks even an AMap ID match.
        let crossCityAmap = try catalog([
            place("pl_sh_wrong", "鲁迅公园", city: "shanghai", category: "attraction", amap: "B0CONFLICT", lat: 31.27, lng: 121.48),
        ])
        let qdConflict = poi("B0CONFLICT", "鲁迅公园", .sights, lat: 36.05, lng: 120.33, address: "山东省青岛市市南区琴屿路1号", city: "青岛市")
        #expect(LioExploreGuide.match(qdConflict, in: crossCityAmap, confirmedCity: "青岛") == nil)
    }

    @Test func anEmptyLibraryOrNoResultsGivesNothing() throws {
        #expect(LioExploreGuide.intersect([poi("1", "全聚德烤鸭店", .food)], with: LioPlaceCatalog(library: nil), kinds: all).isEmpty)
        let library = try catalog([place("pl_bj_a", "全聚德烤鸭店")])
        #expect(LioExploreGuide.intersect([], with: library, kinds: all).isEmpty)
    }

    @Test func theQueryAsksAMapForTheChosenKinds() {
        let center = LioTaxiPlace.Coordinate(latitude: 39.9, longitude: 116.4, referenceSystem: .wgs84)
        let query = LioExploreGuide.query(center: center, kinds: [.food, .shopping], radius: 1000)
        #expect(query.categories == [.food, .coffee, .shopping])
        #expect(query.radius == 1000 && !query.nearest)
        // Leisure kinds only: the search stays on the frozen NEARBY.1 request.
        #expect(!query.categories.contains { $0.isEssential })
        #expect(LioNearbyWire.version(for: query.categories) == "NEARBY.1")
        #expect(Set(LioExploreGuide.Kind.allCases.flatMap(\.nearbyCategories)).count == 4)
    }
}
