import CJStrictJSON
import Foundation
import OSLog
import SwiftUI

#if canImport(UIKit)
import UIKit
#elseif canImport(AppKit)
import AppKit
#endif

/// Read-only lookups for the R1 artwork bundled with CJLioUser.
public enum LioRedesignAssets {
    public enum Kind: String, Decodable, Sendable {
        case cover, idea, option, howto, sticker, launch
    }

    public struct Asset: Decodable, Identifiable, Sendable {
        public let id: String
        public let kind: Kind
        public let city: String?
        public let asset: String
        public let width: Int
        public let height: Int
        public let dominant: String
        public let altZH: String
        public let altEN: String
        public let hookZH: String?
        public let hookEN: String?

        private enum CodingKeys: String, CodingKey {
            case id, kind, city, asset, width, height, dominant
            case altZH = "alt_zh"
            case altEN = "alt_en"
            case hookZH = "hook_zh"
            case hookEN = "hook_en"
        }
    }

    private static let catalog: [Asset] = {
        let logger = Logger(subsystem: "CJLioUser", category: "RedesignAssets")
        guard let url = Bundle.module.url(forResource: "assets.v1", withExtension: "json") else {
            logger.error("R1 artwork manifest missing from resource bundle")
            return []
        }
        do {
            return try decodeManifest(Data(contentsOf: url))
        } catch {
            logger.error("R1 artwork manifest could not be decoded")
            return []
        }
    }()

    static func decodeManifest(_ data: Data) throws -> [Asset] {
        var reader = StrictJSONReader<ArtworkManifestJSONPolicy>(bytes: Array(data))
        try reader.check()
        return try JSONDecoder().decode([Asset].self, from: data)
    }

    public static func asset(id: String) -> Asset? {
        catalog.first { $0.id == id }
    }

    public static func assets(city: String, kind: Kind) -> [Asset] {
        catalog.filter { $0.city == city && $0.kind == kind }
    }

    @MainActor
    public static func image(id: String) -> Image? {
        guard let entry = asset(id: id) else { return nil }
        #if canImport(UIKit)
        return UIImage(named: entry.asset, in: .module, compatibleWith: nil).map(Image.init(uiImage:))
        #elseif canImport(AppKit)
        return Bundle.module.image(forResource: NSImage.Name(entry.asset)).map(Image.init(nsImage:))
        #endif
    }
}

private enum ArtworkManifestJSONPolicy: StrictJSONPolicy {
    enum Failure: Error { case invalidJSON }
    static let failure = Failure.invalidJSON
}
