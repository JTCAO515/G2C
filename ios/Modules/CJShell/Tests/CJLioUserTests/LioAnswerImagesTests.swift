import Foundation
import Testing
@testable import CJLioUser

struct LioAnswerImagesTests {
    @Test func orderAndLimitComeFromKnownUniquePlaces() throws {
        let ids = ["first", "second", "third", "fourth"]
        let data = try JSONSerialization.data(withJSONObject: ids.map { ["id": $0, "name_zh": "地点"] })
        let repository = LioPlaceRepository(data: data)
        let spans = ["missing", "second", "second", "first", "fourth", "third"].enumerated().map {
            LioPlaceSpan(start: $0.offset, end: $0.offset + 1, placeID: $0.element)
        }
        #expect(LioAnswerPlaceSelection.places(spans, repository: repository).map(\.id) == ["second", "first", "fourth"])
    }

    @Test @MainActor func illustratedGuideDecodesAndFindsRegisteredResource() throws {
        let guides = try LioHowToCatalog.decode(catalog(steps: 3))
        let guide = try #require(guides.first)
        #expect(guide.titleZH == "三步说明")
        #expect(guide.titleEN == "Three illustrated steps")
        #expect(guide.steps.allSatisfy { $0.textZH == "文字说明" && $0.textEN == "Written instructions" })
        try validateArtwork(guides)
        #expect(throws: LioHowToCatalog.Invalid.missingArtwork("MissingArtwork")) {
            try validateArtwork(LioHowToCatalog.decode(catalog(steps: 4, asset: "MissingArtwork")))
        }
    }

    @Test func countAndBothLanguagesAreRequired() throws {
        for steps in [2, 5] {
            #expect(throws: LioHowToCatalog.Invalid.guide("sample")) {
                try LioHowToCatalog.decode(catalog(steps: steps))
            }
        }
        for data in [
            try catalog(steps: 3, titleZH: " "),
            try catalog(steps: 4, titleEN: ""),
            try catalog(steps: 3, textZH: ""),
            try catalog(steps: 4, textEN: " "),
            try catalog(steps: 3, asset: "")
        ] {
            #expect(throws: LioHowToCatalog.Invalid.guide("sample")) { try LioHowToCatalog.decode(data) }
        }
    }

    @Test(.enabled(if: LioHowToCatalog.bundleURL != nil, "RA-3 has not shipped its bundled guide catalog"))
    @MainActor func bundledGuidesHaveAllStepArtwork() throws {
        let url = try #require(LioHowToCatalog.bundleURL)
        let guides = try LioHowToCatalog.decode(Data(contentsOf: url))
        #expect(guides.count == 12)
        try validateArtwork(guides)
    }

    @MainActor private func validateArtwork(_ guides: [LioHowToGuide]) throws {
        #if os(iOS)
        try LioHowToCatalog.validateArtwork(guides) { LioRedesignArtworkResource.image(named: $0) != nil }
        #else
        // The Mac package build omits the iPhone's 3x renditions. Check the actual image-set
        // entries and their source files here; the simulator uses the installed catalog.
        struct ImageSet: Decodable {
            struct Entry: Decodable { let filename: String? }
            let images: [Entry]
        }
        let catalog = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Sources/CJLioUser/Resources/Redesign/RedesignAssets.xcassets")
        let files = FileManager.default
        let contents = try #require(files.enumerator(at: catalog, includingPropertiesForKeys: nil))
        let imageSets = contents.compactMap { $0 as? URL }.filter { $0.pathExtension == "imageset" }
        var available: Set<String> = []
        for imageSet in imageSets {
            let data = try Data(contentsOf: imageSet.appendingPathComponent("Contents.json"))
            let entries = try JSONDecoder().decode(ImageSet.self, from: data).images
            if entries.compactMap(\.filename).contains(where: { files.fileExists(atPath: imageSet.appendingPathComponent($0).path) }) {
                available.insert(imageSet.deletingPathExtension().lastPathComponent)
            }
        }
        try LioHowToCatalog.validateArtwork(guides) { available.contains($0) }
        #endif
    }

    private func catalog(steps: Int, titleZH: String = "三步说明", titleEN: String = "Three illustrated steps",
                         textZH: String = "文字说明", textEN: String = "Written instructions",
                         asset: String = "RDAssetFixture") throws -> Data {
        try JSONSerialization.data(withJSONObject: [[
            "id": "sample", "title_zh": titleZH, "title_en": titleEN,
            "steps": Array(repeating: ["text_zh": textZH, "text_en": textEN, "asset": asset], count: steps)
        ]])
    }
}
