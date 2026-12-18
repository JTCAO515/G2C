import SwiftUI

// Only the postcard uses this choice. Add a store case once its listing is verified.
@MainActor enum PostcardDestination {
    case website
    static let current = Self.website

    var display: String {
        switch self {
        case .website: String(LioShareRenderer.siteURL.dropFirst("https://".count))
        }
    }

    func label(_ language: LioLanguage) -> String {
        switch self {
        case .website: language.text("Scan to visit", "扫码访问官网")
        }
    }

    @MainActor func qr() -> CGImage? {
        switch self {
        case .website: LioShareRenderer.siteQRCode()
        }
    }
}

/// A stamp is Lio or one of the Metro cities; a city's stamp is made from its Metro picture.
struct PostcardStamp: Hashable, Identifiable {
    let id: String
    static let lio = PostcardStamp(id: "lio")
    static let beijing = PostcardStamp(id: "beijing")
    static let allCases: [PostcardStamp] = [lio] + LioMetroCity.allCases.map { PostcardStamp(id: $0.id) }

    var city: LioMetroCity? { LioMetroCity.named(id) }

    func name(_ lang: LioLanguage) -> String { city?.name(in: lang) ?? "Lio" }
    func label(_ lang: LioLanguage) -> String { city.map { lang == .english ? $0.nameZH : $0.nameEN } ?? "醒狮" }
}

enum PostcardProblem: Error {
    case signature, code, render, share
    func notice(_ lang: LioLanguage) -> String {
        switch self {
        case .signature: lang.text("Use a shorter signature on one line.", "请缩短署名，写在一行内。")
        case .code: lang.text("The full code won’t fit. Check the pasted text.", "邀请码无法完整显示，请核对粘贴内容。")
        case .render: lang.text("Couldn’t create the postcard. Try again.", "明信片生成失败，请重试。")
        case .share: lang.text("Sharing failed. Your draft is still here.", "分享失败，已保留当前草稿。")
        }
    }
}

struct PostcardDraft: Equatable {
    var stamp = PostcardStamp.beijing
    var message = PostcardMessage.arrival
    var signature = ""
    var code = ""

    var invite: String? { LioArrivalInviteDraft(code: code).renderableCode }

    var signedBy: String? {
        let name = signature.trimmingCharacters(in: .whitespacesAndNewlines)
        return name.isEmpty ? nil : name
    }

    @MainActor func preview(_ language: LioLanguage, stampArt: CGImage?, qr: CGImage?) throws(PostcardProblem) -> CGImage {
        guard let stampArt, let qr else { throw .render }
        if let name = signedBy {
            guard name.rangeOfCharacter(from: .newlines) == nil,
                  fits(LioPostcard.signature(name), scale: 0.55) else { throw .signature }
        }
        if let invite {
            guard invite.rangeOfCharacter(from: .newlines) == nil,
                  fits(LioPostcard.invite(invite), scale: 0.5) else { throw .code }
        }
        let card = LioPostcard(language: language, stamp: stampArt, message: message, signedBy: signedBy,
                               code: invite ?? "—", qr: qr, destination: .current)
        guard let output = LioShareRenderer.render(card, pixels: CGSize(width: 1200, height: 630), colorScheme: .light)
        else { throw .render }
        return output
    }

    // Measure the same typeface at its minimum scale, leaving room for italic overhang.
    @MainActor private func fits(_ text: Text, scale: CGFloat) -> Bool {
        let renderer = ImageRenderer(content: text.fixedSize().environment(\.dynamicTypeSize, .large))
        var width: CGFloat?
        renderer.render { size, _ in width = size.width }
        guard let width else { return false }
        return width * scale <= 652
    }
}

struct PostcardExport: Identifiable {
    let id = UUID()
    let image: CGImage
}

struct PostcardSession {
    private(set) var draft = PostcardDraft()
    private(set) var preview: CGImage?
    var sheet: PostcardExport?
    private(set) var problem: PostcardProblem?

    @MainActor mutating func update(_ next: PostcardDraft, language: LioLanguage, art: CGImage?, qr: CGImage?) {
        draft = next
        sheet = nil
        preview = nil
        problem = nil
        do {
            preview = try draft.preview(language, stampArt: art, qr: qr)
        } catch {
            problem = error
        }
    }

    var canShare: Bool { draft.invite != nil && preview != nil && sheet == nil }

    mutating func present() {
        guard canShare, let preview else { return }
        problem = nil
        sheet = PostcardExport(image: preview)
    }

    enum Outcome { case cancel, failed }
    mutating func finish(_ outcome: Outcome) {
        sheet = nil
        problem = outcome == .failed ? .share : nil
    }
}
