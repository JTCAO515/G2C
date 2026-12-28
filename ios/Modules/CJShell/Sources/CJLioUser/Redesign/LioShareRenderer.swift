import CoreImage.CIFilterBuiltins
import CryptoKit
import SwiftUI

/// Strictly non-PII short attribution parameters attached to share-card QR codes (Build 110 / B110-3).
/// Every field passes a tight ASCII allowlist AND R12 / `LioWalletPIIGuard` leak checks; any violation
/// fails closed so raw user IDs, names, passports, room numbers, phones, emails, or PNRs NEVER enter a QR.
public struct LioShareAttribution: Equatable, Hashable, Sendable {
    public enum CardKind: String, CaseIterable, Sendable {
        case poster = "p"
        case powerBank3C = "3c"
        case rail12306 = "r12"
        case recap = "rc"
        case guide = "g"
    }

    public let card: CardKind
    public let language: LioLanguage
    /// Optional allowlisted ASCII city slug (e.g. "beijing", "shanghai"); max 24 chars, `[a-z0-9-]`.
    public let citySlug: String?
    /// Optional anonymous opaque attribution hash (8..16 lowercase hex chars, zero PII).
    public let anonymousRef: String?

    public init(
        card: CardKind,
        language: LioLanguage,
        citySlug: String? = nil,
        anonymousRef: String? = nil
    ) {
        self.card = card
        self.language = language
        self.citySlug = Self.sanitizeCitySlug(citySlug)
        self.anonymousRef = Self.sanitizeAnonymousRef(anonymousRef)
    }

    /// Derives a one-way 12-char lowercase hex anonymous referral tag (zero raw account/device PII).
    public static func anonymousTag(salt: String, card: CardKind) -> String {
        let digest = SHA256.hash(data: Data("g2c.share.v1:\(card.rawValue):\(salt)".utf8))
        return String(digest.map { String(format: "%02x", $0) }.joined().prefix(12))
    }

    static func sanitizeCitySlug(_ raw: String?) -> String? {
        guard let raw else { return nil }
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        // Strict ASCII letters & hyphens only (no digits, preventing room/phone/passport leaks).
        guard (2...24).contains(trimmed.count),
              trimmed.unicodeScalars.allSatisfy({
                  $0.isASCII && (($0.value >= 0x61 && $0.value <= 0x7A) || $0 == "-")
              }),
              !LioTripPublicShowCardSanitizer.containsPrivateLeak(trimmed),
              !LioLiveActivityPrivacyGuard.containsForbiddenPII(trimmed),
              !LioWalletPIIGuard.containsForbiddenPII(in: trimmed, forbidRoomNumber: true) else {
            return nil
        }
        return trimmed
    }

    static func sanitizeAnonymousRef(_ raw: String?) -> String? {
        guard let raw else { return nil }
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        guard (8...16).contains(trimmed.count),
              trimmed.unicodeScalars.allSatisfy({
                  ($0.value >= 0x30 && $0.value <= 0x39) || ($0.value >= 0x61 && $0.value <= 0x66)
              }),
              !LioTripPublicShowCardSanitizer.containsPrivateLeak(trimmed),
              !LioWalletPIIGuard.containsForbiddenPII(in: trimmed, forbidRoomNumber: true) else {
            return nil
        }
        return trimmed
    }
}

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

    public static func pngData(from image: CGImage, contentID: String = UUID().uuidString) -> Data? {
        LioSharePNGMetadata.encodePNG(from: image, contentID: contentID)
    }

    nonisolated static let siteURL = "https://go2china.space"

    static func siteQRCode() -> CGImage? {
        qrCode(for: siteURL)
    }

    /// Builds a strictly non-PII short attribution URL on `https://go2china.space`, failing closed to `siteURL`.
    public nonisolated static func attributionURL(for attribution: LioShareAttribution?) -> String {
        guard let attribution else { return siteURL }
        guard var components = URLComponents(string: siteURL) else { return siteURL }
        var items: [URLQueryItem] = [
            URLQueryItem(name: "c", value: attribution.card.rawValue),
            URLQueryItem(name: "l", value: attribution.language.wireCode),
        ]
        if let city = LioShareAttribution.sanitizeCitySlug(attribution.citySlug) {
            items.append(URLQueryItem(name: "city", value: city))
        }
        if let ref = LioShareAttribution.sanitizeAnonymousRef(attribution.anonymousRef) {
            items.append(URLQueryItem(name: "r", value: ref))
        }
        components.queryItems = items
        guard let built = components.url?.absoluteString,
              built.utf8.count <= 96,
              !LioTripPublicShowCardSanitizer.containsPrivateLeak(built),
              !LioWalletPIIGuard.containsForbiddenPII(in: built, forbidRoomNumber: true) else {
            return siteURL
        }
        return built
    }

    /// Renders a QR code encoding the sanitized non-PII attribution URL (or bare `siteURL` when nil).
    public static func attributionQRCode(for attribution: LioShareAttribution?) -> CGImage? {
        qrCode(for: attributionURL(for: attribution))
    }

    private static func qrCode(for payload: String) -> CGImage? {
        let filter = CIFilter.qrCodeGenerator()
        filter.message = Data(payload.utf8)
        filter.correctionLevel = "M"
        guard let image = filter.outputImage else { return nil }
        return CIContext().createCGImage(image, from: image.extent)
    }
}

#if os(iOS)
import UIKit
import UniformTypeIdentifiers

public struct LioSharedImage: Identifiable {
    public let id = UUID()
    let image: UIImage
    public let pngData: Data?

    public init(_ image: CGImage) {
        self.image = UIImage(cgImage: image)
        self.pngData = LioSharePNGMetadata.encodePNG(from: image, contentID: id.uuidString.lowercased())
    }
}

private final class LioSharedPNGActivityItemSource: NSObject, UIActivityItemSource {
    private let item: LioSharedImage

    init(_ item: LioSharedImage) { self.item = item }

    func activityViewControllerPlaceholderItem(_ activityViewController: UIActivityViewController) -> Any {
        item.image
    }

    func activityViewController(_ activityViewController: UIActivityViewController,
                                itemForActivityType activityType: UIActivity.ActivityType?) -> Any? {
        item.pngData ?? item.image
    }

    func activityViewController(_ activityViewController: UIActivityViewController,
                                dataTypeIdentifierForActivityType activityType: UIActivity.ActivityType?) -> String {
        UTType.png.identifier
    }
}

public struct LioShareSheet: UIViewControllerRepresentable {
    private let item: LioSharedImage
    private let onFinish: ((_ completed: Bool, _ failed: Bool) -> Void)?

    public init(_ item: LioSharedImage, onFinish: ((_ completed: Bool, _ failed: Bool) -> Void)? = nil) {
        self.item = item
        self.onFinish = onFinish
    }

    public func makeUIViewController(context: Context) -> UIActivityViewController {
        let controller = UIActivityViewController(
            activityItems: [LioSharedPNGActivityItemSource(item)],
            applicationActivities: nil
        )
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
