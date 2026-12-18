import CoreImage.CIFilterBuiltins
import SwiftUI

/// A fixed-pixel SwiftUI export. All share images are created in memory on this device.
@MainActor public enum LioShareRenderer {
    public static func render<Content: View>(_ content: Content, pixels: CGSize, colorScheme: ColorScheme) -> CGImage? {
        let renderer = ImageRenderer(content: content
            .frame(width: pixels.width, height: pixels.height)
            .environment(\.colorScheme, colorScheme)
            .environment(\.dynamicTypeSize, .large))
        renderer.proposedSize = ProposedViewSize(pixels)
        renderer.scale = 1
        return renderer.cgImage
    }

    static let siteURL = "https://go2china.space"

    static func siteQRCode() -> CGImage? {
        let filter = CIFilter.qrCodeGenerator()
        filter.message = Data(siteURL.utf8)
        filter.correctionLevel = "M"
        guard let image = filter.outputImage else { return nil }
        return CIContext().createCGImage(image, from: image.extent)
    }
}

#if os(iOS)
import UIKit

public struct LioSharedImage: Identifiable {
    public let id = UUID()
    let image: UIImage

    public init(_ image: CGImage) { self.image = UIImage(cgImage: image) }
}

public struct LioShareSheet: UIViewControllerRepresentable {
    private let item: LioSharedImage
    private let onFinish: ((_ completed: Bool, _ failed: Bool) -> Void)?

    public init(_ item: LioSharedImage, onFinish: ((_ completed: Bool, _ failed: Bool) -> Void)? = nil) {
        self.item = item
        self.onFinish = onFinish
    }

    public func makeUIViewController(context: Context) -> UIActivityViewController {
        let controller = UIActivityViewController(activityItems: [item.image], applicationActivities: nil)
        if let onFinish {
            controller.completionWithItemsHandler = { _, completed, _, error in
                onFinish(completed, error != nil)
            }
        }
        return controller
    }

    public func updateUIViewController(_ controller: UIActivityViewController, context: Context) {}
}
#endif
