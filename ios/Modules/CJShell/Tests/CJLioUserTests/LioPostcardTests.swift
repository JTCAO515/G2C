import CoreGraphics
import Foundation
import SwiftUI
import Testing
import Vision
@testable import CJLioUser

@MainActor struct LioPostcardTests {
    private func solid(_ side: Int = 320) -> CGImage {
        let context = CGContext(data: nil, width: side, height: side, bitsPerComponent: 8, bytesPerRow: 0,
                                space: CGColorSpaceCreateDeviceRGB(),
                                bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
        context.setFillColor(CGColor(red: 0.8, green: 0.3, blue: 0.2, alpha: 1))
        context.fill(CGRect(x: 0, y: 0, width: side, height: side))
        return context.makeImage()!
    }

    private func decode(_ image: CGImage) throws -> [String?] {
        let request = VNDetectBarcodesRequest()
        request.symbologies = [.qr]
        try VNImageRequestHandler(cgImage: image).perform([request])
        return request.results?.map(\.payloadStringValue) ?? []
    }

    @Test func mePreviewHasOnlyTheWebsiteQR() throws {
        for language in [LioLanguage.english, .chinese] {
            let qr = try #require(PostcardDestination.current.qr())
            let card = LioMePostcard(language: language, draft: LioMeInvitationDraft(),
                                     illustration: Image(decorative: solid(), scale: 1), stamp: solid(),
                                     qr: qr, signature: nil)
            let preview = try #require(card.rendered())
            #expect(preview.width == 1200 && preview.height == 1040)
            #expect(try decode(preview) == [LioShareRenderer.siteURL])
        }
    }

    @Test func sourceStaysWithTheDraftAndCannotSignIn() throws {
        var draft = LioMeInvitationDraft()
        let source = draft.source
        #expect(source.wholeMatch(of: /SRC-[0-9A-F]{12}/) != nil)
        #expect(!LioInvitationInput.accepts(source))
        draft.city = PostcardStamp(id: "shanghai")
        draft.signed = true
        #expect(draft.source == source)
        #expect(LioMeInvitationDraft().source != source)
        for language in [LioLanguage.english, .chinese] {
            let card = LioMePostcard(language: language, draft: draft,
                                     illustration: Image(decorative: solid(), scale: 1), stamp: solid(),
                                     qr: try #require(PostcardDestination.current.qr()), signature: "Preview")
            let preview = PostcardExport(image: try #require(card.rendered()))
            #expect(try decode(preview.image) == [LioShareRenderer.siteURL])
        }
    }

    @Test func meShareRequiresBothBuildFlags() {
        for share in ["YES", "NO"] {
            for postcard in ["YES", "NO"] {
                let flags = LioRedesignFlags(info: ["G2CRDShareEnabled": share, "G2CRDPostcardEnabled": postcard])
                #expect(LioMeInvitationDraft.sharingEnabled(flags) == (share == "YES" && postcard == "YES"))
            }
        }
        #expect(!LioMeInvitationDraft.sharingEnabled(.init(info: [:])))
    }

    @Test func changesOfAccountSessionAndConsentInvalidateTheDraft() throws {
        let owner = LioProfileSetupClient.Owner(environment: UUID(), account: UUID())
        let other = LioProfileSetupClient.Owner(environment: owner.environment, account: UUID())
        let consent = LioConsent.forSignedIn(store: nil)
        let session = LioSessionAvailability(revision: UUID(), available: true)
        func scope(_ account: LioProfileSetupClient.Owner, _ runtime: LioSessionAvailability?,
                   current: Bool = true) -> LioMeInvitationScope? {
            LioMeInvitationScope(owner: account, session: runtime, consent: consent, current: current, preview: false)
        }
        let original = try #require(scope(owner, session))
        #expect(scope(owner, session) == original)
        #expect(scope(other, session) != original)
        #expect(scope(owner, .init(revision: UUID(), available: true)) != original)
        #expect(scope(owner, .init(revision: session.revision, available: false)) == nil)
        #expect(scope(owner, session, current: false) == nil)
        #expect(scope(owner, nil) == nil)
        #expect(LioMeInvitationScope(owner: owner, session: session, consent: nil, current: true, preview: false) == nil)
        #expect(consent.setMemory(true))
        let beforeWithdrawal = try #require(scope(owner, session))
        #expect(beforeWithdrawal != original)
        #expect(consent.setMemory(false))
        #expect(scope(owner, session) != beforeWithdrawal)
    }

    @Test func postcardFlagIsOffUnlessExplicitlyYes() {
        #expect(!LioRedesignFlags(info: [:])[.postcard])
        #expect(!LioRedesignFlags(info: ["G2CRDPostcardEnabled": "NO"])[.postcard])
        #expect(LioRedesignFlags(info: ["G2CRDPostcardEnabled": "YES"])[.postcard])
    }

    @Test func everyStampAndMessageExportsOneQRToTheWebsiteOnly() throws {
        let qr = try #require(LioShareRenderer.siteQRCode())
        for stamp in PostcardStamp.allCases {
            for message in PostcardMessage.allCases {
                for language in [LioLanguage.english, .chinese] {
                    var draft = PostcardDraft()
                    draft.stamp = stamp
                    draft.message = message
                    draft.code = "Sample Code 1"
                    draft.signature = "Mei Lin"
                    let image = try draft.preview(language, stampArt: solid(), qr: qr)
                    #expect(image.width == 1200 && image.height == 630)
                    #expect(try decode(image) == [LioShareRenderer.siteURL])
                }
            }
        }
        #expect(PostcardDestination.current.display == "go2china.space")
    }

    @Test func nameAndCodeNeverEnterTheQRTarget() {
        #expect(!LioShareRenderer.siteURL.contains("?"))
        #expect(URL(string: LioShareRenderer.siteURL)?.query == nil)
    }

    @Test func blankSignatureIsOmittedAndBlankCodeCannotShare() throws {
        let qr = try #require(LioShareRenderer.siteQRCode())
        var session = PostcardSession()
        var draft = PostcardDraft()
        draft.signature = "  \n "
        #expect(draft.signedBy == nil)
        session.update(draft, language: .english, art: solid(), qr: qr)
        #expect(!session.canShare)
        draft.code = " abc "
        session.update(draft, language: .english, art: solid(), qr: qr)
        #expect(session.draft.invite == " abc ")
        #expect(session.canShare)
    }

    @Test func overlongOrMultilineTextIsRejectedInsteadOfTruncated() throws {
        let qr = try #require(LioShareRenderer.siteQRCode())
        var draft = PostcardDraft()
        draft.code = "line one\nline two"
        #expect(throws: PostcardProblem.self) { try draft.preview(.english, stampArt: solid(), qr: qr) }
        draft.code = "ok"
        draft.signature = String(repeating: "W", count: 200)
        #expect(throws: PostcardProblem.self) { try draft.preview(.english, stampArt: solid(), qr: qr) }
    }

    @Test func shareFailureKeepsTheDraftAndCancelClearsTheSheet() throws {
        let qr = try #require(LioShareRenderer.siteQRCode())
        var session = PostcardSession()
        var draft = PostcardDraft()
        draft.code = "abc"
        session.update(draft, language: .english, art: solid(), qr: qr)
        session.present()
        #expect(session.sheet != nil)
        session.finish(.failed)
        #expect(session.sheet == nil && session.problem == .share && session.draft.code == "abc")
        session.present()
        session.finish(.cancel)
        #expect(session.problem == nil && session.canShare)
    }

    @Test func everyMetroCityAndLioHasAStamp() {
        #expect(PostcardStamp.allCases.count == LioMetroCity.allCases.count + 1)
        #expect(Set(PostcardStamp.allCases.map(\.id)).count == PostcardStamp.allCases.count)
        #expect(PostcardStamp.allCases.first == .lio)
        for stamp in PostcardStamp.allCases where stamp != .lio {
            #expect(stamp.city != nil, "\(stamp.id)")
            #expect(!stamp.name(.english).isEmpty && !stamp.label(.english).isEmpty)
        }
        #expect(PostcardStamp.beijing.name(.english) == "Beijing")
        #expect(PostcardStamp.beijing.label(.english) == "北京")
        #expect(PostcardStamp.lio.label(.english) == "醒狮")
    }

    @Test func stampFrameIsPerforatedAndFixedSize() throws {
        let frame = LioPostcardStampFrame(art: solid(), title: "Xi'an", subtitle: "西安")
        let image = try #require(LioShareRenderer.render(frame, pixels: LioPostcardStampFrame.size, colorScheme: .light))
        #expect(image.width == 320 && image.height == 208)
        let data = try #require(image.dataProvider?.data)
        let bytes = try #require(CFDataGetBytePtr(data))
        func alpha(_ x: Int, _ y: Int) -> UInt8 { bytes[y * image.bytesPerRow + x * (image.bitsPerPixel / 8) + 3] }
        #expect(alpha(8, 0) == 0, "a perforation hole at the top edge")
        #expect(alpha(160, 104) == 255)
    }
}

