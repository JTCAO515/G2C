import Foundation
import Testing
@testable import CJLioUser

struct LioRedesignAssetsTests {
    @Test func bundleLoadsTheRegisteredFixture() {
        #expect(LioRedesignAssets.asset(id: "fixture.ra1.placeholder")?.asset == "RDAssetFixture")
    }

    @Test func manifestRejectsAmbiguousAssetName() throws {
        let valid = #"""
        [{
            "id":"fixture.ra1.placeholder",
            "kind":"option",
            "asset":"RDAssetFixture",
            "width":48,
            "height":48,
            "dominant":"#123456",
            "alt_zh":"示例",
            "alt_en":"Sample"
        }]
        """#
        let manifest = try LioRedesignAssets.decodeManifest(Data(valid.utf8))
        #expect(manifest.map(\.asset) == ["RDAssetFixture"])

        let duplicate = valid.replacingOccurrences(
            of: #""asset":"RDAssetFixture""#,
            with: #""asset":"RDMissingArtwork","asset":"RDAssetFixture""#
        )
        #expect(throws: (any Error).self) {
            try LioRedesignAssets.decodeManifest(Data(duplicate.utf8))
        }
    }
}
