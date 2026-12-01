import CoreImage
import SwiftUI
import Testing
import Vision
@testable import CJLioUser

struct LioShareRendererTests {
    @Test func quoteUsesWholeDisplayedCharactersAndOnlyAddsEllipsisAfterTheLimit() {
        let excerpt = String(repeating: "👩🏽‍🦽", count: 280)
        #expect(LioShareCopy.quoteExcerpt(excerpt) == excerpt)
        #expect(LioShareCopy.quoteExcerpt(excerpt + "游") == excerpt + "…")
    }

    @Test @MainActor func exportsExactPixelDimensions() throws {
        for pixels in [CGSize(width: 1080, height: 1920), CGSize(width: 1080, height: 1350), CGSize(width: 1200, height: 630)] {
            let image = try #require(LioShareRenderer.render(Color.red, pixels: pixels, colorScheme: .light))
            #expect(image.width == Int(pixels.width))
            #expect(image.height == Int(pixels.height))
        }
    }

    @Test @MainActor func qrDecodesToTheFixedSite() throws {
        let qr = try #require(LioShareRenderer.siteQRCode())
        let context = try #require(CGContext(data: nil, width: 150, height: 150, bitsPerComponent: 8,
                                            bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                                            bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue))
        context.setFillColor(CGColor(gray: 1, alpha: 1))
        context.fill(CGRect(x: 0, y: 0, width: 150, height: 150))
        context.interpolationQuality = .none
        let size = qr.width * (130 / qr.width)
        let inset = (150 - size) / 2
        context.draw(qr, in: CGRect(x: inset, y: inset, width: size, height: size))
        let request = VNDetectBarcodesRequest()
        request.symbologies = [.qr]
        try VNImageRequestHandler(cgImage: #require(context.makeImage())).perform([request])
        #expect(request.results?.map(\.payloadStringValue) == ["https://go2china.space"])
    }
}
