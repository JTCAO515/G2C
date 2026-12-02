import SwiftUI

#if canImport(UIKit)
import UIKit
#elseif canImport(AppKit)
import AppKit
#endif

/// Reads an asset-catalog resource from the same package as the R1 manifest.
enum LioRedesignArtworkResource {
    @MainActor static func image(named name: String) -> Image? {
        #if canImport(UIKit)
        UIImage(named: name, in: .module, compatibleWith: nil).map(Image.init(uiImage:))
        #elseif canImport(AppKit)
        Bundle.module.image(forResource: NSImage.Name(name)).map(Image.init(nsImage:))
        #endif
    }
}

struct LioRedesignArtwork<Placeholder: View>: View {
    let assetName: String?
    let dominant: String?
    let animateOnEntry: Bool
    @ViewBuilder let placeholder: () -> Placeholder
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var revealed = false

    var body: some View {
        let image = assetName.flatMap(LioRedesignArtworkResource.image(named:))
        Rectangle()
            .fill(placeholderColor)
            .overlay {
                if let image {
                    image.resizable().scaledToFill()
                        .opacity(!animateOnEntry || reduceMotion || revealed ? 1 : 0)
                } else {
                    placeholder()
                }
            }
            .clipped()
            .accessibilityHidden(true)
            .onAppear {
                guard image != nil, animateOnEntry, !reduceMotion, !revealed else { return }
                withAnimation(LioTheme.Motion.redesignImageFade) { revealed = true }
            }
    }

    private var placeholderColor: Color {
        guard let dominant, dominant.count == 7, dominant.first == "#",
              let rgb = UInt32(dominant.dropFirst(), radix: 16) else { return LioTheme.surfaceSunken }
        return Color(.sRGB, red: Double(rgb >> 16) / 255,
                     green: Double((rgb >> 8) & 0xff) / 255, blue: Double(rgb & 0xff) / 255)
    }
}

extension LioTheme.Motion {
    fileprivate static let redesignImageFade = Animation.easeOut(duration: 0.3)
}
