import Foundation
import Testing
@testable import CJLioUser

struct LioMetroTileTests {
    private static let assets = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        .appendingPathComponent("Sources/CJLioUser/Resources/LioAssets.xcassets")

    /// PNG width and height from the IHDR chunk.
    private func size(_ url: URL) throws -> (Int, Int) {
        let data = try Data(contentsOf: url)
        let bytes = [UInt8](data.prefix(24))
        #expect(Array(bytes[0..<4]) == [0x89, 0x50, 0x4E, 0x47])
        func word(_ at: Int) -> Int { bytes[at..<at + 4].reduce(0) { $0 << 8 | Int($1) } }
        return (word(16), word(20))
    }

    @Test func everyMetroCityHasATwoToOnePicture() throws {
        for city in LioMetroCity.allCases {
            let folder = Self.assets.appendingPathComponent(LioMetroTile.assetName(for: city.id) + ".imageset")
            for scale in [2, 3] {
                let (w, h) = try size(folder.appendingPathComponent("tile@\(scale)x.png"))
                #expect(w == 124 * scale && h == 62 * scale, "\(city.id) @\(scale)x is \(w)x\(h)")
            }
        }
    }

    @Test func noPictureWithoutACity() throws {
        let names = try FileManager.default.contentsOfDirectory(atPath: Self.assets.path)
            .filter { $0.hasPrefix("MetroTile-") }
        #expect(names.count == LioMetroCity.allCases.count)
    }

    @Test func tilesFlagIsOffUnlessYes() {
        #expect(!LioRedesignFlags(info: [:])[.metroTiles])
        #expect(LioRedesignFlags(info: ["G2CRDMetroTilesEnabled": "YES"])[.metroTiles])
    }
}
