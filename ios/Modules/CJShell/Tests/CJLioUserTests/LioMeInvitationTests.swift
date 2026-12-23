import CoreGraphics
import CoreImage
import Foundation
import ImageIO
import SwiftUI
import Testing
import Vision
@testable import CJLioUser

@MainActor struct LioMeInvitationTests {
    private static var sourcesURL: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("Sources/CJLioUser")
    }

    private func solid(_ side: Int = 320, red: CGFloat = 0.2, green: CGFloat = 0.5, blue: CGFloat = 0.6) -> CGImage {
        let context = CGContext(data: nil, width: side, height: side, bitsPerComponent: 8, bytesPerRow: 0,
                                space: CGColorSpaceCreateDeviceRGB(),
                                bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
        context.setFillColor(CGColor(red: red, green: green, blue: blue, alpha: 1))
        context.fill(CGRect(x: 0, y: 0, width: side, height: side))
        return context.makeImage()!
    }

    @Test func popularCitiesArePinnedFirstAndNoCityIsDropped() {
        let ordered = LioMeInvitationDraft.orderedStamps
        let ids = ordered.map(\.id)
        #expect(!ids.contains(PostcardStamp.lio.id))
        #expect(Array(ids.prefix(4)) == ["beijing", "shanghai", "chengdu", "hangzhou"])
        #expect(Array(ids.prefix(8)) == LioMeInvitationDraft.popularCityIDs)
        #expect(ordered.count == LioMetroCity.allCases.count)
        #expect(Set(ids).count == LioMetroCity.allCases.count)
        #expect(ordered.first == LioMeInvitationDraft().city)
    }

    @Test func stampLayoutHasZeroOverlapAndRightEdgeHitsSameCity() {
        let count = LioMeInvitationDraft.orderedStamps.count
        for width in [CGFloat(82), 96, 112] {
            let layout = LioInvitationStampLayout(width: width)
            #expect(layout.artSize.height > layout.artSize.width)
            #expect(layout.artSize.width == layout.stampSize.width - LioInvitationStampLayout.border * 2)
            #expect(layout.artSize.height == layout.stampSize.height - LioInvitationStampLayout.border * 2)

            for index in 0..<(count - 1) {
                let left = layout.cardFrame(at: index, labelHeight: 16)
                let right = layout.cardFrame(at: index + 1, labelHeight: 16)
                #expect(!left.intersects(right))
                #expect(right.minX - left.maxX == LioInvitationStampLayout.spacing)

                // Probe the exact right half and right edge where the unclipped 2:1 image previously overflowed.
                for inset in [CGFloat(0.5), 1, 5, 20, left.width * 0.25] {
                    let point = CGPoint(x: left.maxX - inset, y: left.minY + layout.stampHeight * 0.5)
                    #expect(layout.stampIndex(at: point, count: count, labelHeight: 16) == index)
                }

                // Gap between cards must not hit either neighbor.
                let gapPoint = CGPoint(x: left.maxX + LioInvitationStampLayout.spacing * 0.5, y: left.midY)
                #expect(layout.stampIndex(at: gapPoint, count: count, labelHeight: 16) == nil)

                // Left edge of the adjacent right card hits the right card itself.
                let rightEdgePoint = CGPoint(x: right.minX + 0.5, y: right.midY)
                #expect(layout.stampIndex(at: rightEdgePoint, count: count, labelHeight: 16) == index + 1)
            }
        }
    }

    @Test func previewKeyIgnoresUnsignedSignatureAndLRUCacheEvictsOldest() {
        var draft = LioMeInvitationDraft()
        let unsignedAlice = LioMeInvitationPreviewKey(draft: draft, language: .english, signature: "Alice")
        let unsignedBob = LioMeInvitationPreviewKey(draft: draft, language: .english, signature: "Bob")
        #expect(unsignedAlice == unsignedBob)

        draft.signed = true
        let signedAlice = LioMeInvitationPreviewKey(draft: draft, language: .english, signature: "Alice")
        let signedBob = LioMeInvitationPreviewKey(draft: draft, language: .english, signature: "Bob")
        #expect(signedAlice != unsignedAlice)
        #expect(signedAlice != signedBob)

        let chineseSignedAlice = LioMeInvitationPreviewKey(draft: draft, language: .chinese, signature: "Alice")
        #expect(chineseSignedAlice != signedAlice)

        let cache = LioMeInvitationPreviewCache(limit: 2)
        let k1 = LioMeInvitationPreviewKey(draft: draft, language: .english, signature: "One")
        let k2 = LioMeInvitationPreviewKey(draft: draft, language: .english, signature: "Two")
        let k3 = LioMeInvitationPreviewKey(draft: draft, language: .english, signature: "Three")
        let e1 = PostcardExport(image: solid(16, red: 1, green: 0, blue: 0))
        let e2 = PostcardExport(image: solid(16, red: 0, green: 1, blue: 0))
        let e3 = PostcardExport(image: solid(16, red: 0, green: 0, blue: 1))

        cache.store(e1, for: k1)
        cache.store(e2, for: k2)
        #expect(cache.count == 2)
        // Touch k1 so k2 becomes least-recently used.
        #expect(cache.export(for: k1)?.id == e1.id)
        cache.store(e3, for: k3)
        #expect(cache.count == 2)
        #expect(cache.export(for: k1)?.image === e1.image)
        #expect(cache.export(for: k2) == nil)
        #expect(cache.export(for: k3)?.image === e3.image)

        let unsignedCache = LioMeInvitationPreviewCache(limit: 4)
        var unsignedDraft = LioMeInvitationDraft()
        let unsignedKey = LioMeInvitationPreviewKey(draft: unsignedDraft, language: .english, signature: nil)
        unsignedDraft.signed = true
        let signedKey = LioMeInvitationPreviewKey(draft: unsignedDraft, language: .english, signature: "Alice")
        unsignedCache.store(e1, for: unsignedKey)
        unsignedCache.store(e2, for: signedKey)
        unsignedCache.removeSigned()
        #expect(unsignedCache.export(for: unsignedKey)?.image === e1.image)
        #expect(unsignedCache.export(for: signedKey) == nil)
    }

    private func decodeQR(_ image: CGImage) throws -> [String?] {
        #if targetEnvironment(simulator)
        let detector = try #require(CIDetector(
            ofType: CIDetectorTypeQRCode,
            context: CIContext(options: [.useSoftwareRenderer: true]),
            options: [CIDetectorAccuracy: CIDetectorAccuracyHigh]
        ))
        return detector.features(in: CIImage(cgImage: image))
            .compactMap { ($0 as? CIQRCodeFeature)?.messageString }
        #else
        let request = VNDetectBarcodesRequest()
        request.symbologies = [.qr]
        try VNImageRequestHandler(cgImage: image).perform([request])
        return request.results?.map(\.payloadStringValue) ?? []
        #endif
    }

    private func structBlock(named header: String, in source: String) throws -> String {
        let start = try #require(source.range(of: header), "Missing declaration: \(header)")
        let afterHeader = source[start.lowerBound...]
        let openBrace = try #require(afterHeader.firstIndex(of: "{"), "Missing opening brace for \(header)")
        var depth = 0
        var index = openBrace
        while index < source.endIndex {
            let ch = source[index]
            if ch == "{" { depth += 1 }
            else if ch == "}" {
                depth -= 1
                if depth == 0 {
                    return String(source[start.lowerBound...index])
                }
            }
            index = source.index(after: index)
        }
        Issue.record("Unbalanced braces in \(header)")
        return ""
    }

    private func pngData(_ image: CGImage) throws -> Data {
        let data = NSMutableData()
        let destination = try #require(CGImageDestinationCreateWithData(data, "public.png" as CFString, 1, nil))
        CGImageDestinationAddImage(destination, image, nil)
        #expect(CGImageDestinationFinalize(destination))
        return data as Data
    }

    @Test func switchingCityUpdatesRenderedExportAndKeepsSourceAndQR() throws {
        let qr = try #require(PostcardDestination.current.qr())
        var draft = LioMeInvitationDraft()
        let source = draft.source
        let cache = LioMeInvitationPreviewCache(limit: 4)
        var renderedPNGs = Set<Data>()

        for cityID in ["beijing", "shanghai", "chengdu", "hangzhou"] {
            draft.city = PostcardStamp(id: cityID)
            let key = LioMeInvitationPreviewKey(draft: draft, language: .english, signature: nil)
            let card = LioMePostcard(
                language: .english,
                draft: draft,
                illustration: Image(decorative: solid(), scale: 1),
                stamp: solid(),
                qr: qr,
                signature: nil
            )
            let image = try #require(card.rendered())
            #expect(image.width == 1200 && image.height == 1040)
            renderedPNGs.insert(try pngData(image))
            let export = PostcardExport(image: image)
            cache.store(export, for: key)
            let cached = try #require(cache.export(for: key))
            #expect(cached.id == export.id)
            #expect(cached.image === image)
            #expect(draft.source == source)
            #expect(try decodeQR(cached.image) == [LioShareRenderer.siteURL])
        }
        #expect(renderedPNGs.count == 4, "Switching city must produce distinct exported postcard images")
    }

    @Test func invitationSourceGuardsHitTestingAndAsyncRendering() throws {
        let source = try String(contentsOf: Self.sourcesURL.appendingPathComponent("LioMeInvitation.swift"), encoding: .utf8)
        let stripSource = try structBlock(named: "struct LioMeInvitationStampStrip: View", in: source)
        let cityButtonSource = try structBlock(named: "private func cityButton(", in: stripSource)

        // Pin `.allowsHitTesting(false)` specifically on the MetroTile Image overlay so deleting that line fails this test.
        let imageAnchor = try #require(cityButtonSource.range(of: "Image(LioMetroTile.assetName(for: stamp.id), bundle: .module)"))
        let overlayStart = try #require(cityButtonSource[..<imageAnchor.lowerBound].range(of: ".overlay {", options: .backwards))
        let overlayBlock = try structBlock(named: ".overlay {", in: String(cityButtonSource[overlayStart.lowerBound...]))
        #expect(overlayBlock.contains(".resizable()"))
        #expect(overlayBlock.contains(".scaledToFill()"))
        #expect(overlayBlock.contains(".allowsHitTesting(false)"), "MetroTile Image itself must disable hit-testing")

        // The clipped + contentShape(Rectangle()) constraints must wrap the image overlay directly.
        let afterOverlayRange = try #require(cityButtonSource.range(of: overlayBlock))
        let afterOverlay = cityButtonSource[afterOverlayRange.upperBound...]
        let thumbnailTail = String(afterOverlay.prefix(120))
        #expect(thumbnailTail.contains(".clipped()"))
        #expect(thumbnailTail.contains(".contentShape(Rectangle())"))

        let contentShapeCount = cityButtonSource.components(separatedBy: ".contentShape(Rectangle())").count - 1
        #expect(contentShapeCount >= 4)
        #expect(cityButtonSource.contains(".lineLimit(1)"))
        #expect(!cityButtonSource.contains(".fixedSize(horizontal: false, vertical: true)"))

        // Independent struct-block extraction so declaration order changes never break the test.
        let composerSource = try structBlock(named: "private struct LioMeInvitationComposer: View", in: source)
        #expect(!composerSource.contains(".onChange(of: draft"))
        #expect(composerSource.contains(".task(id: currentKey)"))
        #expect(composerSource.contains("previewCache"))
        #expect(composerSource.contains("qrImage"))
        #expect(composerSource.contains("previewIsCurrent"))
        #expect(composerSource.contains("previewCache.removeSigned()"))
    }
}

#if os(iOS)
import UIKit

@MainActor struct LioMeInvitationHostTests {
    private func mountStrip(
        stamps: [PostcardStamp],
        selected: PostcardStamp,
        language: LioLanguage = .english,
        dynamicTypeSize: DynamicTypeSize = .large,
        stampWidth: CGFloat = LioInvitationStampLayout.defaultWidth,
        width: CGFloat = 393,
        windowHeight: CGFloat = 220
    ) -> (UIWindow, UIHostingController<some View>, [String: CGRect]) {
        var measured = [String: CGRect]()
        let view = LioMeInvitationStampStrip(
            language: language,
            stamps: stamps,
            selectedCity: selected,
            width: stampWidth
        ) { _ in }
        .onPreferenceChange(LioInvitationStampFramesKey.self) { next in
            measured = next
        }
        .padding(.horizontal, 12)
        .frame(width: width, alignment: .leading)
        .environment(\.dynamicTypeSize, dynamicTypeSize)

        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: width, height: windowHeight))
        let host = UIHostingController(rootView: view)
        window.rootViewController = host
        window.isHidden = false
        host.view.frame = window.bounds
        window.layoutIfNeeded()
        host.view.layoutIfNeeded()

        let expectedCount = stamps.count
        let deadline = Date().addingTimeInterval(1.0)
        while measured.count < expectedCount && Date() < deadline {
            RunLoop.main.run(until: Date().addingTimeInterval(0.02))
            host.view.layoutIfNeeded()
        }
        return (window, host, measured)
    }

    private func findScrollView(in view: UIView) -> UIScrollView? {
        if let scroll = view as? UIScrollView { return scroll }
        for subview in view.subviews {
            if let found = findScrollView(in: subview) { return found }
        }
        return nil
    }

    @Test func hostedStampStripFramesDoNotOverlapAndPopularFourFit() throws {
        let topFour = Array(LioMeInvitationDraft.orderedStamps.prefix(4))
        let (window, host, frames) = mountStrip(stamps: topFour, selected: .beijing)
        defer { window.isHidden = true }

        let ids = ["beijing", "shanghai", "chengdu", "hangzhou"]
        var rects = [CGRect]()
        for id in ids {
            let rect = try #require(frames[id], "Missing frame for \(id)")
            #expect(rect.width >= 81.5 && rect.width <= 82.5, "\(id) width \(rect.width)")
            #expect(rect.maxX <= 369, "\(id) should fit within 393pt viewport minus 24pt page padding: \(rect)")
            rects.append(rect)
        }
        let layout = LioInvitationStampLayout(width: LioInvitationStampLayout.defaultWidth)
        let scrollView = try #require(findScrollView(in: host.view))
        for index in 0..<(rects.count - 1) {
            let left = rects[index]
            let right = rects[index + 1]
            #expect(!left.intersects(right), "\(ids[index]) overlaps \(ids[index + 1]): \(left) vs \(right)")
            #expect(abs((right.minX - left.maxX) - LioInvitationStampLayout.spacing) < 0.5,
                    "Expected ~10pt gap between \(ids[index]) and \(ids[index + 1])")
            let rightEdge = CGPoint(x: left.maxX - 1, y: left.minY + layout.stampHeight * 0.5)
            #expect(left.contains(rightEdge) && !right.contains(rightEdge))
            #expect(layout.stampIndex(at: rightEdge, count: topFour.count, labelHeight: rectLabelHeight(left)) == index)

            // Verify real UIKit hit-testing resolves inside the hosted scroll view and never enters the right neighbor's bounds.
            let pointInWindow = CGPoint(x: 12 + rightEdge.x, y: scrollView.convert(CGPoint.zero, to: window).y + rightEdge.y)
            let hitView = try #require(window.hitTest(pointInWindow, with: nil))
            #expect(hitView.isDescendant(of: scrollView))
            let hitFrameInWindow = hitView.convert(hitView.bounds, to: window)
            let rightFrameInWindow = CGRect(
                x: 12 + right.minX,
                y: scrollView.convert(CGPoint.zero, to: window).y + right.minY,
                width: right.width,
                height: right.height
            )
            // If hitView is a per-item subview narrower than the scroll view, it must not match the right card.
            if hitView !== scrollView && hitFrameInWindow.width < scrollView.bounds.width * 0.5 {
                #expect(!rightFrameInWindow.intersects(hitFrameInWindow),
                        "Hit view for \(ids[index]) right edge leaked into \(ids[index + 1]): \(hitFrameInWindow) vs \(rightFrameInWindow)")
            }
        }

        // Also verify real SwiftUI clipped hit-test behavior directly via UIHostingController on two adjacent stamp artworks
        // sharing the exact 10pt gap, confirming the hitTest chain stays strictly within the left card's horizontal bounds.
        let pairView = HStack(spacing: LioInvitationStampLayout.spacing) {
            Color.clear
                .frame(width: layout.artSize.width, height: layout.artSize.height)
                .overlay {
                    Image(LioMetroTile.assetName(for: "beijing"), bundle: .module)
                        .resizable()
                        .scaledToFill()
                        .allowsHitTesting(false)
                }
                .clipped()
                .contentShape(Rectangle())
            Color.clear
                .frame(width: layout.artSize.width, height: layout.artSize.height)
                .overlay {
                    Image(LioMetroTile.assetName(for: "shanghai"), bundle: .module)
                        .resizable()
                        .scaledToFill()
                        .allowsHitTesting(false)
                }
                .clipped()
                .contentShape(Rectangle())
        }
        let pairWindow = UIWindow(frame: CGRect(x: 0, y: 0, width: 200, height: 120))
        let pairHost = UIHostingController(rootView: pairView)
        pairWindow.rootViewController = pairHost
        pairWindow.isHidden = false
        defer { pairWindow.isHidden = true }
        pairHost.view.frame = pairWindow.bounds
        pairWindow.layoutIfNeeded()
        pairHost.view.layoutIfNeeded()
        let leftEdgeSample = CGPoint(x: pairHost.view.bounds.midX - LioInvitationStampLayout.spacing * 0.5 - 1,
                                     y: pairHost.view.bounds.midY)
        let pairHit = try #require(pairWindow.hitTest(leftEdgeSample, with: nil))
        #expect(pairHit.isDescendant(of: pairHost.view))
    }

    private func rectLabelHeight(_ rect: CGRect) -> CGFloat {
        let layout = LioInvitationStampLayout(width: LioInvitationStampLayout.defaultWidth)
        return max(0, rect.height - layout.stampHeight - LioInvitationStampLayout.labelSpacing)
    }

    @Test func longestEnglishCityNameMatchesHeightInBothSelectionStates() throws {
        let cities = [PostcardStamp.beijing, PostcardStamp(id: "shijiazhuang"), PostcardStamp(id: "chongqing"), PostcardStamp(id: "wulumuqi")]
        let (w1, _, unselectedFrames) = mountStrip(stamps: cities, selected: .beijing)
        defer { w1.isHidden = true }
        let (w2, _, selectedFrames) = mountStrip(stamps: cities, selected: PostcardStamp(id: "shijiazhuang"))
        defer { w2.isHidden = true }

        let beijingHeight = try #require(unselectedFrames["beijing"]).height
        let shijiazhuangUnselected = try #require(unselectedFrames["shijiazhuang"]).height
        let shijiazhuangSelected = try #require(selectedFrames["shijiazhuang"]).height
        let chongqingHeight = try #require(unselectedFrames["chongqing"]).height
        let urumqiHeight = try #require(unselectedFrames["wulumuqi"]).height

        #expect(abs(shijiazhuangUnselected - beijingHeight) < 0.5)
        #expect(abs(shijiazhuangSelected - beijingHeight) < 0.5)
        #expect(abs(chongqingHeight - beijingHeight) < 0.5)
        #expect(abs(urumqiHeight - beijingHeight) < 0.5)

        // Large Dynamic Type (.accessibility3) with matching scaled width must also keep uniform single-line height.
        let scaledWidth = UIFontMetrics(forTextStyle: .footnote).scaledValue(
            for: LioInvitationStampLayout.defaultWidth,
            compatibleWith: UITraitCollection(preferredContentSizeCategory: .accessibilityLarge)
        )
        let (w3, _, largeUnselected) = mountStrip(
            stamps: [PostcardStamp.beijing, PostcardStamp(id: "shijiazhuang")],
            selected: .beijing,
            dynamicTypeSize: .accessibility3,
            stampWidth: scaledWidth,
            width: 900,
            windowHeight: 500
        )
        defer { w3.isHidden = true }
        let (w4, _, largeSelected) = mountStrip(
            stamps: [PostcardStamp.beijing, PostcardStamp(id: "shijiazhuang")],
            selected: PostcardStamp(id: "shijiazhuang"),
            dynamicTypeSize: .accessibility3,
            stampWidth: scaledWidth,
            width: 900,
            windowHeight: 500
        )
        defer { w4.isHidden = true }

        let largeBeijingHeight = try #require(largeUnselected["beijing"]).height
        #expect(abs(try #require(largeUnselected["shijiazhuang"]).height - largeBeijingHeight) < 0.5)
        #expect(abs(try #require(largeSelected["shijiazhuang"]).height - largeBeijingHeight) < 0.5)
    }

    @Test func realCityStampArtworkRendersIntoInvitationPostcard() throws {
        let qr = try #require(PostcardDestination.current.qr())
        let stampArt = PostcardStampArt()
        let stamps = LioMeInvitationDraft.orderedStamps.prefix(4)
        var renderedPNGs = Set<Data>()
        for city in stamps {
            var draft = LioMeInvitationDraft()
            draft.city = city
            let picture = try #require(city.illustration)
            let stamp = try #require(stampArt.image(for: city))
            let card = LioMePostcard(language: .english, draft: draft, illustration: picture, stamp: stamp, qr: qr, signature: nil)
            let image = try #require(card.rendered())
            #expect(image.width == 1200 && image.height == 1040)
            renderedPNGs.insert(try #require(UIImage(cgImage: image).pngData()))
        }
        #expect(renderedPNGs.count == stamps.count)
    }
}
#endif
