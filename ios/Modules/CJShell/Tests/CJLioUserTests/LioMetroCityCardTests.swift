import SwiftUI
import Testing
@testable import CJLioUser

struct LioMetroCityCardTests {
    @Test func everyBundledCityHasDistinctArtworkAndBothNames() throws {
        var drawings: [Path] = []
        for city in LioMetroCity.allCases {
            let path = try #require(LioMetroLandmark.drawing(for: city.id), "Missing art for \(city.id)")
            #expect(!path.isEmpty)
            #expect(CGRect(x: 0, y: 0, width: 120, height: 60).contains(path.boundingRect), "\(city.id)")
            #expect(!drawings.contains(path), "Reused art for \(city.id)")
            drawings.append(path)
            #expect(city.cardLabel(.english) == "\(city.nameEN), \(city.nameZH)")
            #expect(city.cardLabel(.chinese) == "\(city.nameZH)，\(city.nameEN)")
        }
        #expect(drawings.count == LioMetroCity.mapFiles.count)
    }
}
