import CoreGraphics
#if os(iOS)
import UIKit
#endif

/// The illustrated picture of one Metro city, named by the city id (MetroTile-<id>).
/// Nil when a picture is missing, so the line drawing stays as the fallback.
enum LioMetroTile {
    static func assetName(for cityID: String) -> String { "MetroTile-" + cityID }

    static func image(for cityID: String) -> CGImage? {
        #if os(iOS)
        UIImage(named: assetName(for: cityID), in: .module, compatibleWith: nil)?.cgImage
        #else
        nil
        #endif
    }
}
