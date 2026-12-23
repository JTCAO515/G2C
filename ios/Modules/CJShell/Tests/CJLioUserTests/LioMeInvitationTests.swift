import CoreGraphics
import CoreImage
import Foundation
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

    @Test func switchingCityUpdatesRenderedExportAndKeepsSourceAndQR() throws {
        let qr = try #require(PostcardDestination.current.qr())
        var draft = LioMeInvitationDraft()
        let source = draft.source
        let cache = LioMeInvitationPreviewCache(limit: 4)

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
            let export = PostcardExport(image: image)
            cache.store(export, for: key)
            let cached = try #require(cache.export(for: key))
            #expect(cached.id == export.id)
            #expect(cached.image === image)
            #expect(draft.source == source)
            #expect(try decodeQR(cached.image) == [LioShareRenderer.siteURL])
        }
    }

    @Test func invitationSourceGuardsHitTestingAndAsyncRendering() throws {
        let source = try String(contentsOf: Self.sourcesURL.appendingPathComponent("LioMeInvitation.swift"), encoding: .utf8)
        let stripStart = try #require(source.range(of: "struct LioMeInvitationStampStrip: View"))
        let stripSource = String(source[stripStart.lowerBound...])
        let contentShapeCount = stripSource.components(separatedBy: ".contentShape(Rectangle())").count - 1
        #expect(contentShapeCount >= 4)
        #expect(stripSource.contains(".allowsHitTesting(false)"))
        #expect(stripSource.contains(".clipped()"))
        #expect(stripSource.contains(".lineLimit(1)"))
        #expect(!stripSource.contains(".fixedSize(horizontal: false, vertical: true)"))

        let composerStart = try #require(source.range(of: "private struct LioMeInvitationComposer: View"))
        let composerSource = String(source[composerStart.lowerBound..<stripStart.lowerBound])
        #expect(!composerSource.contains(".onChange(of: draft"))
        #expect(composerSource.contains(".task(id: currentKey)"))
        #expect(composerSource.contains("previewCache"))
        #expect(composerSource.contains("qrImage"))
        #expect(composerSource.contains("previewIsCurrent"))
    }
}

#if os(iOS)
import UIKit

@MainActor struct LioMeInvitationHostTests {
    private func mountStrip(
        stamps: [PostcardStamp],
        selected: PostcardStamp,
        language: LioLanguage = .english,
        width: CGFloat = 393
    ) -> (UIWindow, UIHostingController<some View>, [String: CGRect]) {
        var measured = [String: CGRect]()
        let view = LioMeInvitationStampStrip(
            language: language,
            stamps: stamps,
            selectedCity: selected,
            width: LioInvitationStampLayout.defaultWidth
        ) { _ in }
        .onPreferenceChange(LioInvitationStampFramesKey.self) { next in
            measured = next
        }
        .padding(.horizontal, 12)
        .frame(width: width, alignment: .leading)

        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: width, height: 180))
        let host = UIHostingController(rootView: view)
        window.rootViewController = host
        window.isHidden = false
        host.view.frame = window.bounds
        window.layoutIfNeeded()
        host.view.layoutIfNeeded()
        RunLoop.main.run(until: Date().addingTimeInterval(0.08))
        return (window, host, measured)
    }

    @Test func hostedStampStripFramesDoNotOverlapAndPopularFourFit() throws {
        let topFour = Array(LioMeInvitationDraft.orderedStamps.prefix(4))
        let (window, _, frames) = mountStrip(stamps: topFour, selected: .beijing)
        defer { window.isHidden = true }

        let ids = ["beijing", "shanghai", "chengdu", "hangzhou"]
        var rects = [CGRect]()
        for id in ids {
            let rect = try #require(frames[id], "Missing frame for \(id)")
            #expect(rect.width >= 81.5 && rect.width <= 82.5, "\(id) width \(rect.width)")
            #expect(rect.maxX <= 369, "\(id) should fit within 393pt viewport minus 24pt page padding: \(rect)")
            rects.append(rect)
        }
        for index in 0..<(rects.count - 1) {
            let left = rects[index]
            let right = rects[index + 1]
            #expect(!left.intersects(right), "\(ids[index]) overlaps \(ids[index + 1]): \(left) vs \(right)")
            #expect(abs((right.minX - left.maxX) - LioInvitationStampLayout.spacing) < 0.5,
                    "Expected ~10pt gap between \(ids[index]) and \(ids[index + 1])")
            let rightEdge = CGPoint(x: left.maxX - 1, y: left.midY)
            #expect(left.contains(rightEdge) && !right.contains(rightEdge))
            let expected = LioInvitationStampLayout(width: LioInvitationStampLayout.defaultWidth)
            #expect(expected.stampIndex(at: rightEdge, count: topFour.count, labelHeight: rectLabelHeight(left)) == index)
        }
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
    }

    @Test func realCityStampArtworkRendersIntoInvitationPostcard() throws {
        let qr = try #require(PostcardDestination.current.qr())
        let stampArt = PostcardStampArt()
        let stamps = LioMeInvitationDraft.orderedStamps.prefix(4)
        for city in stamps {
            var draft = LioMeInvitationDraft()
            draft.city = city
            let picture = try #require(LioRedesignAssets.image(id: city == .beijing ? "idea.beijing.wall" : (LioPosterLion.coverID(city: city.id, prefersTall: false) ?? "")).map { $0 } ?? LioMetroTile.image(for: city.id).map { Image(decorative: $0, scale: 1) })
            let stamp = try #require(stampArt.image(for: city))
            let card = LioMePostcard(language: .english, draft: draft, illustration: picture, stamp: stamp, qr: qr, signature: nil)
            let image = try #require(card.rendered())
            #expect(image.width == 1200 && image.height == 1040)
        }
    }
}
#endif
