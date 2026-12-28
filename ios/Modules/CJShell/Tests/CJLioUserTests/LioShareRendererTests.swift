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

    @Test @MainActor func pngExportEmbedsValidCRCAigcTextAndItxtMetadataChunks() throws {
        let image = try #require(LioShareRenderer.render(Color.red, pixels: CGSize(width: 64, height: 64), colorScheme: .light))
        let png = try #require(LioShareRenderer.pngData(from: image, contentID: "share-card-42"))
        #expect(Array(png.prefix(8)) == LioSharePNGMetadata.pngSignature)

        let chunks = LioSharePNGMetadata.parseMetadataChunks(from: png)
        #expect(!chunks.isEmpty)
        let allValid = chunks.allSatisfy { $0.crcValid }
        #expect(allValid, "every PNG chunk must carry a valid IEEE 802.3 CRC32")
        #expect(chunks.last?.type == "IEND")

        let aigc = try #require(chunks.first { $0.type == "tEXt" && $0.keyword == "AIGC" })
        let aigcRaw = try #require(aigc.value)
        let parsedJSON = try #require(JSONSerialization.jsonObject(with: Data(aigcRaw.utf8)) as? [String: Any])
        #expect(parsedJSON["Label"] as? String == "1")
        #expect(parsedJSON["ContentProducer"] as? String == "Go2China")
        #expect(parsedJSON["ProduceID"] as? String == "share-card-42")
        #expect(parsedJSON["ReservedCode1"] as? String == "EU-AI-ACT-ART50-2")
        #expect(parsedJSON["ai_generated"] as? Bool == true)

        let software = try #require(chunks.first { $0.type == "tEXt" && $0.keyword == "Software" })
        #expect(software.value == "Go2China iOS")

        let desc = try #require(chunks.first { $0.type == "iTXt" && $0.keyword == "Description" })
        #expect(desc.value?.contains("GB 45438-2025") == true)
        #expect(desc.value?.contains("EU AI Act Art. 50(2)") == true)

        // Idempotent re-injection replaces prior managed chunks without duplicating them.
        let restamped = try #require(LioSharePNGMetadata.injectMetadataChunks(into: png, contentID: "share-card-99"))
        let restampedChunks = LioSharePNGMetadata.parseMetadataChunks(from: restamped)
        #expect(restampedChunks.filter { $0.keyword == "AIGC" }.count == 1)
        let restampedValid = restampedChunks.allSatisfy { $0.crcValid }
        #expect(restampedValid)
        #expect(restampedChunks.first { $0.keyword == "AIGC" }?.value?.contains("share-card-99") == true)

        // Resulting PNG still decodes cleanly via CoreGraphics / ImageIO.
        let source = try #require(CGImageSourceCreateWithData(restamped as CFData, nil))
        let decoded = try #require(CGImageSourceCreateImageAtIndex(source, 0, nil))
        #expect(decoded.width == 64 && decoded.height == 64)

        // P2-2: Non-ASCII contentID is escaped to strict 7-bit ASCII / ISO-8859-1 in PNG tEXt and round-trips losslessly.
        let unicodeID = "北京行程-2026-🏮"
        let unicodePNG = try #require(LioShareRenderer.pngData(from: image, contentID: unicodeID))
        let unicodeChunks = LioSharePNGMetadata.parseMetadataChunks(from: unicodePNG)
        let unicodeValid = unicodeChunks.allSatisfy { $0.crcValid }
        #expect(unicodeValid)
        let unicodeAIGC = try #require(unicodeChunks.first { $0.type == "tEXt" && $0.keyword == "AIGC" }?.value)
        let allASCII = unicodeAIGC.unicodeScalars.allSatisfy { $0.value >= 0x20 && $0.value <= 0x7E }
        #expect(allASCII, "PNG tEXt AIGC payload must stay strictly ISO-8859-1 / ASCII")
        let unicodeJSON = try #require(JSONSerialization.jsonObject(with: Data(unicodeAIGC.utf8)) as? [String: Any])
        #expect(unicodeJSON["ProduceID"] as? String == unicodeID)
    }
}
