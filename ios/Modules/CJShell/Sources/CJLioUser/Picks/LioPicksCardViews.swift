#if os(iOS)
import CoreGraphics
import ImageIO
import SwiftUI
import UIKit

/// Dynamic category palettes verified against WCAG AA (≥4.5:1) in both light and dark appearances.
enum LioPicksEditorialPalette {
    static func accent(for category: LioPlace.Category) -> Color {
        switch category {
        case .hotel: dynamic(light: 0x6E4218, dark: 0xF0C493)
        case .food: dynamic(light: 0x8C2C20, dark: 0xF5A89B)
        case .attraction: LioTheme.jade
        case .shopping: LioTheme.porcelain
        case .hub, .other: LioGlassPalette.ink
        }
    }

    static func gradient(for category: LioPlace.Category, colorScheme: ColorScheme) -> LinearGradient {
        let dark = colorScheme == .dark
        let colors: [Color] = switch category {
        case .hotel:
            dark
                ? [Color(red: 0.24, green: 0.19, blue: 0.15), Color(red: 0.18, green: 0.14, blue: 0.13)]
                : [Color(red: 0.97, green: 0.93, blue: 0.88), Color(red: 0.93, green: 0.88, blue: 0.80)]
        case .food:
            dark
                ? [Color(red: 0.26, green: 0.17, blue: 0.16), Color(red: 0.19, green: 0.14, blue: 0.15)]
                : [Color(red: 0.98, green: 0.93, blue: 0.90), Color(red: 0.95, green: 0.85, blue: 0.80)]
        case .attraction:
            dark
                ? [Color(red: 0.16, green: 0.24, blue: 0.21), Color(red: 0.14, green: 0.17, blue: 0.19)]
                : [Color(red: 0.90, green: 0.95, blue: 0.92), Color(red: 0.84, green: 0.91, blue: 0.88)]
        case .shopping, .hub, .other:
            dark
                ? [Color(red: 0.21, green: 0.19, blue: 0.25), Color(red: 0.16, green: 0.14, blue: 0.20)]
                : [Color(red: 0.95, green: 0.92, blue: 0.96), Color(red: 0.91, green: 0.87, blue: 0.92)]
        }
        return LinearGradient(colors: colors, startPoint: .topLeading, endPoint: .bottomTrailing)
    }

    static let stampLightInk = Color(red: 0xB5 / 255.0, green: 0x22 / 255.0, blue: 0x18 / 255.0)

    private static func dynamic(light: UInt32, dark: UInt32) -> Color {
        Color(uiColor: UIColor { traits in
            let hex = traits.userInterfaceStyle == .dark ? dark : light
            return UIColor(
                red: CGFloat((hex >> 16) & 0xFF) / 255.0,
                green: CGFloat((hex >> 8) & 0xFF) / 255.0,
                blue: CGFloat(hex & 0xFF) / 255.0,
                alpha: 1
            )
        })
    }
}

/// Thread-safe `NSCache`-backed cache for decoded local place thumbnails so scrolling stays crisp without
/// repeated disk reads and memory is evicted automatically under system memory pressure.
enum LioPlaceThumbnailCache {
    static let defaultCountLimit = 128
    static let defaultTotalCostLimit = 32 * 1024 * 1024

    private final class CacheStorage: @unchecked Sendable {
        let cache: NSCache<NSString, UIImage>
        init() {
            let cache = NSCache<NSString, UIImage>()
            cache.countLimit = LioPlaceThumbnailCache.defaultCountLimit
            cache.totalCostLimit = LioPlaceThumbnailCache.defaultTotalCostLimit
            self.cache = cache
        }
    }

    private static let storage = CacheStorage()

    static var countLimit: Int { storage.cache.countLimit }
    static var totalCostLimit: Int { storage.cache.totalCostLimit }

    static func cacheKey(for url: URL, maxPixelSize: CGFloat) -> NSString {
        let limit = max(128, Int(maxPixelSize.rounded(.up)))
        return "\(url.absoluteString)#\(limit)" as NSString
    }

    static func image(for url: URL, maxPixelSize: CGFloat = 640) -> UIImage? {
        storage.cache.object(forKey: cacheKey(for: url, maxPixelSize: maxPixelSize))
    }

    static func store(_ image: UIImage, for url: URL, maxPixelSize: CGFloat = 640) {
        let cost: Int
        if let cgImage = image.cgImage {
            cost = max(1, cgImage.bytesPerRow * cgImage.height)
        } else {
            cost = max(1, Int(image.size.width * image.size.height * image.scale * image.scale * 4))
        }
        storage.cache.setObject(image, forKey: cacheKey(for: url, maxPixelSize: maxPixelSize), cost: cost)
    }

    static func removeAll() {
        storage.cache.removeAllObjects()
    }

    static func decode(url: URL, maxPixelSize: CGFloat) async -> UIImage? {
        if let cached = image(for: url, maxPixelSize: maxPixelSize) { return cached }
        let limit = max(128, Int(maxPixelSize.rounded(.up)))
        let cgImage: CGImage? = await Task.detached(priority: .utility) {
            guard !Task.isCancelled else { return nil }
            let options: [CFString: Any] = [kCGImageSourceShouldCache: false]
            guard let source = CGImageSourceCreateWithURL(url as CFURL, options as CFDictionary) else {
                return nil
            }
            let thumbOptions: [CFString: Any] = [
                kCGImageSourceCreateThumbnailFromImageAlways: true,
                kCGImageSourceShouldCacheImmediately: true,
                kCGImageSourceCreateThumbnailWithTransform: true,
                kCGImageSourceThumbnailMaxPixelSize: limit,
            ]
            return CGImageSourceCreateThumbnailAtIndex(source, 0, thumbOptions as CFDictionary)
        }.value
        guard !Task.isCancelled, let cgImage else { return nil }
        let uiImage = UIImage(cgImage: cgImage)
        store(uiImage, for: url, maxPixelSize: maxPixelSize)
        return uiImage
    }
}

/// Asynchronous local thumbnail loader for verified bundled place artwork.
/// Displays a subtle `"Illustration"` / `"示意图"` tag when showing AI-generated artwork (#1987).
struct LioPlaceArtworkView: View {
    let url: URL
    let language: LioLanguage
    var maxPixelSize: CGFloat = 640
    var showsIllustrationLabel = true
    var fallbackCategory: LioPlace.Category = .attraction
    var fallbackSymbol: String = "photo"

    @State private var loadedKey: String?
    @State private var loaded: UIImage?
    @Environment(\.colorScheme) private var colorScheme

    var body: some View {
        let cacheKey = LioPlaceThumbnailCache.cacheKey(for: url, maxPixelSize: maxPixelSize) as String
        let cached = LioPlaceThumbnailCache.image(for: url, maxPixelSize: maxPixelSize)
        let displayed = cached ?? (loadedKey == cacheKey ? loaded : nil)
        ZStack(alignment: .bottomLeading) {
            if let image = displayed {
                Image(uiImage: image)
                    .resizable()
                    .scaledToFill()
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .clipped()
                if showsIllustrationLabel {
                    Text(LioPlaceThumbnailResolver.illustrationLabel(language))
                        .font(.caption2.weight(.medium))
                        .foregroundStyle(Color.white)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(Color.black.opacity(0.48), in: Capsule())
                        .padding(6)
                        .accessibilityHidden(true)
                }
            } else {
                LioPicksEditorialPalette.gradient(for: fallbackCategory, colorScheme: colorScheme)
                    .overlay {
                        Image(systemName: fallbackSymbol)
                            .font(.title3.weight(.medium))
                            .foregroundStyle(LioPicksEditorialPalette.accent(for: fallbackCategory).opacity(0.65))
                            .accessibilityHidden(true)
                    }
            }
        }
        .task(id: cacheKey) {
            if let hit = LioPlaceThumbnailCache.image(for: url, maxPixelSize: maxPixelSize) {
                loadedKey = cacheKey
                loaded = hit
                return
            }
            let decoded = await LioPlaceThumbnailCache.decode(url: url, maxPixelSize: maxPixelSize)
            guard !Task.isCancelled else { return }
            loadedKey = cacheKey
            loaded = decoded
        }
    }
}

private enum LioPicksCardMetrics {
    static let stampShadowBlur: CGFloat = 6
    static let previewCorner: CGFloat = 16
    static let heroMediaCorner: CGFloat = 18
    static let heroEmblemCorner: CGFloat = 14
    static let altCorner: CGFloat = 18
    static let altThumbCorner: CGFloat = LioTheme.Radius.small
}

/// Circular editorial stamp matching the approved concept art (`LIO RECOMMENDED ★`).
/// Dark mode uses `LioTheme.surface` + `LioTheme.seal` (5.50:1); light mode uses white disk + deep seal `#B52218` (≥5.92:1).
/// Shown ONLY when `editorialRecommended == true` and never substituted for verification or personal match.
struct LioPicksRecommendedStamp: View {
    let language: LioLanguage
    var size: CGFloat = 68

    @Environment(\.colorScheme) private var colorScheme

    private var stampFill: Color {
        colorScheme == .dark ? LioTheme.surface : Color.white.opacity(0.96)
    }

    private var stampInk: Color {
        colorScheme == .dark ? LioTheme.seal : LioPicksEditorialPalette.stampLightInk
    }

    var body: some View {
        ZStack {
            Circle()
                .fill(stampFill)
                .shadow(color: Color.black.opacity(colorScheme == .dark ? 0.35 : 0.12),
                        radius: LioPicksCardMetrics.stampShadowBlur, y: 2)
            Circle()
                .stroke(stampInk, lineWidth: 1.5)
                .padding(4)
            VStack(spacing: 1) {
                Text("LIO")
                    .font(.system(size: size * 0.14, weight: .bold))
                    .tracking(0.6)
                Text(LioPicksCopy.stampTitle(language))
                    .font(.system(size: size * (language == .chinese ? 0.15 : 0.095), weight: .heavy))
                    .multilineTextAlignment(.center)
                    .minimumScaleFactor(0.65)
                Image(systemName: "star.fill")
                    .font(.system(size: size * 0.12))
            }
            .foregroundStyle(stampInk)
            .padding(8)
        }
        .frame(width: size, height: size)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(LioPicksCopy.lioRecommended(language))
    }
}

/// Responsive 3-part horizontal preview card for Toolkit's inline `Lio's Picks` showcase:
/// 1. Uniform-height top media zone (real bundled artwork when present, else editorial gradient cover).
/// 2. Name & key info (category/district/price/duration).
/// 3. Concise 2-line intro (`lineLimit(2)`), keeping peer cards equal width and height.
struct LioPicksPreviewCard: View {
    let model: LioPicksCardModel
    var usesFlexibleWidth = false
    var fixedWidth: CGFloat? = nil
    let onOpen: () -> Void

    @Environment(\.dynamicTypeSize) private var typeSize

    private var resolvedFixedWidth: CGFloat {
        if let fixedWidth { return fixedWidth }
        return LioPicksCarouselLayout.cardWidth(
            containerWidth: 0,
            isAccessibilitySize: typeSize.isAccessibilitySize
        )
    }

    var body: some View {
        let place = model.item.place
        let presentation = LioPlacePresentation(
            place,
            language: model.language,
            developmentData: model.item.entry.isDevelopment
        )
        let accent = LioPicksEditorialPalette.accent(for: place.category)

        Button(action: onOpen) {
            VStack(alignment: .leading, spacing: 0) {
                LioPicksPreviewMedia(
                    model: model,
                    presentation: presentation,
                    accent: accent
                )
                LioPicksPreviewBody(
                    model: model,
                    presentation: presentation
                )
            }
            .frame(maxWidth: usesFlexibleWidth ? .infinity : nil, alignment: .topLeading)
            .frame(width: usesFlexibleWidth ? nil : resolvedFixedWidth, alignment: .topLeading)
            .frame(maxHeight: .infinity, alignment: .topLeading)
            .lioElevatedCard(cornerRadius: LioPicksCardMetrics.previewCorner)
            .clipShape(RoundedRectangle(cornerRadius: LioPicksCardMetrics.previewCorner, style: .continuous))
            .contentShape(RoundedRectangle(cornerRadius: LioPicksCardMetrics.previewCorner, style: .continuous))
        }
        .buttonStyle(LioPressableCardStyle(haptic: .lightTap))
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("lio.tools.picks.card." + model.item.id)
    }
}

private struct LioPicksPreviewMedia: View {
    let model: LioPicksCardModel
    let presentation: LioPlacePresentation
    let accent: Color

    var body: some View {
        ZStack(alignment: .topTrailing) {
            if let url = model.thumbnailURL {
                LioPlaceArtworkView(
                    url: url,
                    language: model.language,
                    maxPixelSize: 480,
                    showsIllustrationLabel: true,
                    fallbackCategory: model.item.place.category,
                    fallbackSymbol: presentation.symbol
                )
                .frame(height: LioPicksCarouselLayout.mediaHeight)
                .frame(maxWidth: .infinity)
                .clipped()
            } else {
                LioPicksPreviewCover(
                    model: model,
                    presentation: presentation,
                    accent: accent
                )
            }
            if model.hasEditorialBadge {
                LioPicksRecommendedStamp(language: model.language, size: 36)
                    .padding(6)
            }
        }
        .frame(height: LioPicksCarouselLayout.mediaHeight)
        .frame(maxWidth: .infinity)
        .clipped()
    }
}

private struct LioPicksPreviewCover: View {
    let model: LioPicksCardModel
    let presentation: LioPlacePresentation
    let accent: Color

    @Environment(\.colorScheme) private var colorScheme

    var body: some View {
        let place = model.item.place
        let kindDisplay = place.kind.map { LioPicksCopy.kindLabel($0, model.language) } ?? presentation.kindLabel
        ZStack(alignment: .bottomLeading) {
            LioPicksEditorialPalette.gradient(for: place.category, colorScheme: colorScheme)
            Circle()
                .fill(accent.opacity(colorScheme == .dark ? 0.16 : 0.10))
                .frame(width: 96, height: 96)
                .offset(x: 78, y: -28)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 6) {
                HStack {
                    ZStack {
                        RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                            .fill(accent.opacity(colorScheme == .dark ? 0.28 : 0.16))
                            .frame(width: 34, height: 34)
                        Image(systemName: presentation.symbol)
                            .font(.system(size: 15, weight: .semibold))
                            .foregroundStyle(accent)
                            .accessibilityHidden(true)
                    }
                    Spacer(minLength: 4)
                }
                Spacer(minLength: 0)
                HStack(spacing: 4) {
                    Text(kindDisplay)
                        .font(.caption2.weight(.semibold))
                        .foregroundStyle(accent)
                        .lineLimit(1)
                    Spacer(minLength: 2)
                    if let tag = model.previewCoverTag {
                        Text(tag)
                            .font(.caption2.weight(.medium))
                            .foregroundStyle(LioTheme.inkSecondary)
                            .lineLimit(1)
                    }
                }
            }
            .padding(.horizontal, 10)
            .padding(.vertical, 9)
        }
        .frame(height: LioPicksCarouselLayout.mediaHeight)
        .frame(maxWidth: .infinity)
    }
}

private struct LioPicksPreviewBody: View {
    let model: LioPicksCardModel
    let presentation: LioPlacePresentation

    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        let place = model.item.place
        VStack(alignment: .leading, spacing: 4) {
            if model.item.entry.isDevelopment {
                Text(LioPlaceCopy.devData.text(model.language))
                    .font(.caption2.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
            }
            VStack(alignment: .leading, spacing: 2) {
                Text(place.name(model.language))
                    .font(.subheadline.weight(.bold))
                    .foregroundStyle(LioTheme.ink)
                    .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
                    .multilineTextAlignment(.leading)
                if let keyInfo = model.previewKeyInfo {
                    Text(verbatim: keyInfo)
                        .font(.caption.weight(.medium))
                        .foregroundStyle(LioGlassPalette.ink.opacity(0.82))
                        .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
                        .multilineTextAlignment(.leading)
                }
            }
            if let intro = model.previewIntro {
                Text(verbatim: intro)
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .lineLimit(typeSize.isAccessibilitySize ? nil : 2)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
            } else {
                Color.clear
                    .frame(height: typeSize.isAccessibilitySize ? 0 : 14)
                    .accessibilityHidden(true)
            }
            Spacer(minLength: 0)
            LioPicksPreviewBadges(model: model)
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 9)
        .frame(maxWidth: .infinity, minHeight: typeSize.isAccessibilitySize ? nil : 92, maxHeight: .infinity, alignment: .topLeading)
    }
}

private struct LioPicksPreviewBadges: View {
    let model: LioPicksCardModel
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        if model.hasVerifiedBadge || model.personalMatch != nil {
            if typeSize.isAccessibilitySize {
                VStack(alignment: .leading, spacing: 4) {
                    badgePills
                }
            } else {
                ViewThatFits(in: .horizontal) {
                    HStack(spacing: 4) {
                        badgePills
                    }
                    VStack(alignment: .leading, spacing: 4) {
                        badgePills
                    }
                }
            }
        }
    }

    @ViewBuilder
    private var badgePills: some View {
        if model.hasVerifiedBadge {
            miniPill(
                text: LioPicksCopy.verifiedShort(model.language),
                symbol: "checkmark.seal.fill",
                tint: LioTheme.jade
            )
        }
        if model.personalMatch != nil {
            miniPill(
                text: LioPicksCopy.bestMatchShort(model.language),
                symbol: "sparkles",
                tint: LioTheme.porcelain
            )
        }
    }

    private func miniPill(text: String, symbol: String, tint: Color) -> some View {
        Label(text, systemImage: symbol)
            .font(.caption2.weight(.semibold))
            .foregroundStyle(tint)
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(tint.opacity(0.11), in: Capsule())
            .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
            .minimumScaleFactor(0.8)
    }
}

/// Trailing carousel tile that navigates directly into `LioPicksView` with current city + current category.
struct LioPicksSeeMoreCard: View {
    let category: LioPicksCategory
    let city: String?
    let language: LioLanguage
    var usesFlexibleWidth = false

    @Environment(\.colorScheme) private var colorScheme

    var body: some View {
        VStack(spacing: 10) {
            ZStack {
                Circle()
                    .fill(LioGlassPalette.ink.opacity(colorScheme == .dark ? 0.22 : 0.10))
                    .frame(width: 40, height: 40)
                Image(systemName: "arrow.right")
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioGlassPalette.ink)
                    .accessibilityHidden(true)
            }
            Text(LioPicksNavigation.seeMoreTitle(for: category, language))
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
            if let city {
                Text(LioPicksNavigation.cityLabel(id: city, language))
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .lineLimit(1)
            }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 14)
        .frame(width: usesFlexibleWidth ? nil : 160)
        .frame(maxWidth: usesFlexibleWidth ? .infinity : nil, minHeight: 184, maxHeight: .infinity)
        .background(
            colorScheme == .dark ? Color.white.opacity(0.06) : LioGlassPalette.tint.opacity(0.65),
            in: RoundedRectangle(cornerRadius: LioPicksCardMetrics.previewCorner, style: .continuous)
        )
        .overlay {
            RoundedRectangle(cornerRadius: LioPicksCardMetrics.previewCorner, style: .continuous)
                .strokeBorder(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                .allowsHitTesting(false)
        }
        .contentShape(RoundedRectangle(cornerRadius: LioPicksCardMetrics.previewCorner, style: .continuous))
    }
}

/// Upgraded Hero recommendation card for `LioPicksView`, aligned with the approved concept art.
/// Strictly isolates `Lio Recommended`, `Verified by Lio`, and `Best match for you`.
struct LioPicksHeroCard: View {
    let model: LioPicksCardModel
    let onPrimaryAction: () -> Void
    let onOpenDetail: () -> Void
    var onAddToTrip: (@MainActor () -> LioWishlistReceipt)? = nil

    @State private var receipt: LioWishlistReceipt?
    @Environment(\.colorScheme) private var colorScheme
    @Environment(LioRouter.self) private var router: LioRouter?

    var body: some View {
        let place = model.item.place
        let presentation = LioPlacePresentation(place, language: model.language,
                                                developmentData: model.item.entry.isDevelopment)
        let accent = LioPicksEditorialPalette.accent(for: place.category)

        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            // Artwork / refined editorial header wrapped in Button for proper VoiceOver semantics
            Button(action: onOpenDetail) {
                if let url = model.thumbnailURL {
                    ZStack(alignment: .topTrailing) {
                        LioPlaceArtworkView(
                            url: url,
                            language: model.language,
                            maxPixelSize: 960,
                            showsIllustrationLabel: true,
                            fallbackCategory: place.category,
                            fallbackSymbol: presentation.symbol
                        )
                        .frame(height: 214)
                        .frame(maxWidth: .infinity)
                        .clipShape(RoundedRectangle(cornerRadius: LioPicksCardMetrics.heroMediaCorner, style: .continuous))
                        if model.hasEditorialBadge {
                            LioPicksRecommendedStamp(language: model.language, size: 70)
                                .padding(12)
                        }
                    }
                    .contentShape(RoundedRectangle(cornerRadius: LioPicksCardMetrics.heroMediaCorner, style: .continuous))
                } else {
                    editorialHeroHeader(presentation: presentation, accent: accent)
                }
            }
            .buttonStyle(.plain)
            .accessibilityLabel(LioPicksCopy.openDetails(model.language) + ", " + place.name(model.language))

            // Title + optional bookmark/save action
            HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                Button(action: onOpenDetail) {
                    VStack(alignment: .leading, spacing: 3) {
                        if model.item.entry.isDevelopment {
                            Text(LioPlaceCopy.devData.text(model.language))
                                .font(.caption.weight(.semibold))
                                .foregroundStyle(LioTheme.inkSecondary)
                        }
                        HStack(alignment: .firstTextBaseline, spacing: 6) {
                            Text(place.name(model.language))
                                .font(LioTheme.display(.title2).bold())
                                .foregroundStyle(LioTheme.ink)
                                .multilineTextAlignment(.leading)
                        }
                        if let other = place.secondaryName(model.language) {
                            Text(other)
                                .font(.subheadline)
                                .foregroundStyle(LioTheme.inkSecondary)
                                .multilineTextAlignment(.leading)
                        }
                        if let meta = model.metadataLine {
                            Text(meta)
                                .font(.subheadline)
                                .foregroundStyle(LioTheme.inkSecondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.picks.open." + model.item.id)

                if let onAddToTrip {
                    let isSaved = receipt != nil && receipt != .failed
                    Button {
                        let result = onAddToTrip()
                        receipt = result
                        AccessibilityNotification.Announcement(result.text(model.language)).post()
                    } label: {
                        Image(systemName: isSaved ? "bookmark.fill" : "bookmark")
                            .font(.title3)
                            .foregroundStyle(isSaved ? LioGlassPalette.ink : LioTheme.inkSecondary)
                            .frame(width: 44, height: 44)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(LioPlaceCopy.addToTrip.text(model.language))
                    .accessibilityIdentifier("lio.picks.add." + model.item.id)
                }
            }

            if let receipt {
                let failed = receipt == .failed
                VStack(alignment: .leading, spacing: 4) {
                    Label(receipt.text(model.language),
                          systemImage: failed ? "exclamationmark.circle" : "checkmark.circle.fill")
                        .font(.footnote)
                        .foregroundStyle(failed ? LioTheme.danger : LioTheme.jade)
                        .accessibilityIdentifier(failed ? "lio.place.add.failed" : "lio.place.added")
                    if !failed, let router {
                        Button {
                            router.openTripsWishlist()
                        } label: {
                            Label(LioWishlistCopy.viewInWantToGo(model.language), systemImage: "heart")
                                .font(.footnote.weight(.semibold))
                                .foregroundStyle(LioTheme.vermilion)
                                .frame(minHeight: 36)
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.picks.view-wishlist")
                    }
                }
            }

            // Strictly isolated Badge 3: Best match for you
            if let match = model.personalMatch {
                VStack(alignment: .leading, spacing: 3) {
                    Label(LioPicksCopy.bestMatchForYou(model.language), systemImage: "sparkles")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.porcelain)
                        .padding(.horizontal, 9)
                        .padding(.vertical, 4)
                        .background(LioTheme.porcelain.opacity(0.10), in: Capsule())
                        .overlay { Capsule().stroke(LioTheme.porcelain.opacity(0.30), lineWidth: LioTheme.outlineWidth) }
                        .accessibilityIdentifier("lio.picks.badge.match." + model.item.id)
                    Text(verbatim: match.summary(model.language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }

            // Editorial reason or concise intro
            if let summary = model.summaryText {
                Text(verbatim: summary)
                    .font(.body)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
            }

            // Honest trade-off (only when backed by verified unsatisfied fact or explicit booking requirement)
            if let tradeOff = model.tradeOffLine {
                Text(verbatim: tradeOff)
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.picks.tradeoff." + model.item.id)
            }

            // Strictly isolated Badge 2: Verified by Lio (never rendered when missing or expired)
            verificationSection

            // Scenario primary CTA (LioTheme.onVermilion on LioTheme.vermilion: 5.55:1 light, 5.70:1 dark) + secondary action
            HStack(spacing: LioTheme.Spacing.xs) {
                Button(action: onPrimaryAction) {
                    Label(model.cta.title(model.language), systemImage: model.cta.systemImage)
                        .font(.headline)
                        .foregroundStyle(LioTheme.onVermilion)
                        .frame(maxWidth: .infinity, minHeight: 50)
                        .background(LioTheme.vermilion, in: Capsule())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.picks.cta." + model.item.id)

                if model.category == .food || model.category == .sights || model.category == .forYou {
                    Button(action: onOpenDetail) {
                        Image(systemName: "paperplane")
                            .font(.body.weight(.semibold))
                            .foregroundStyle(LioGlassPalette.ink)
                            .frame(width: 50, height: 50)
                            .background(LioTheme.surface, in: Circle())
                            .overlay {
                                Circle().stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                            }
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(LioPicksCopy.openDetails(model.language))
                    .accessibilityIdentifier("lio.picks.detail." + model.item.id)
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.hero, style: .continuous))
        .accessibilityIdentifier("lio.picks.hero." + model.item.id)
    }

    private func editorialHeroHeader(presentation: LioPlacePresentation, accent: Color) -> some View {
        let place = model.item.place
        let kindDisplay = place.kind.map { LioPicksCopy.kindLabel($0, model.language) } ?? presentation.kindLabel
        return HStack(alignment: .center, spacing: LioTheme.Spacing.sm) {
            ZStack {
                RoundedRectangle(cornerRadius: LioPicksCardMetrics.heroEmblemCorner, style: .continuous)
                    .fill(accent.opacity(colorScheme == .dark ? 0.25 : 0.14))
                    .frame(width: 54, height: 54)
                Image(systemName: presentation.symbol)
                    .font(.title2.weight(.semibold))
                    .foregroundStyle(accent)
                    .accessibilityHidden(true)
            }
            VStack(alignment: .leading, spacing: 3) {
                Text(kindDisplay.uppercased())
                    .font(.caption.weight(.bold))
                    .tracking(0.8)
                    .foregroundStyle(accent)
                if let city = place.city {
                    Text(LioPicksCopy.cityLabel(id: city, model.language))
                        .font(.subheadline.weight(.medium))
                        .foregroundStyle(LioTheme.inkSecondary)
                }
            }
            Spacer(minLength: 8)
            if model.hasEditorialBadge {
                LioPicksRecommendedStamp(language: model.language, size: 60)
            }
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            LioPicksEditorialPalette.gradient(for: place.category, colorScheme: colorScheme),
            in: RoundedRectangle(cornerRadius: LioPicksCardMetrics.heroMediaCorner, style: .continuous)
        )
        .overlay {
            RoundedRectangle(cornerRadius: LioPicksCardMetrics.heroMediaCorner, style: .continuous)
                .stroke(accent.opacity(0.18), lineWidth: 1)
                .allowsHitTesting(false)
        }
        .contentShape(RoundedRectangle(cornerRadius: LioPicksCardMetrics.heroMediaCorner, style: .continuous))
    }

    @ViewBuilder private var verificationSection: some View {
        if model.hasVerifiedBadge, let caption = model.verifiedCaption {
            VStack(alignment: .leading, spacing: 6) {
                Divider().overlay(LioTheme.hairline)
                HStack(alignment: .center) {
                    Label(LioPicksCopy.verifiedByLio(model.language), systemImage: "checkmark.seal.fill")
                        .font(.subheadline.weight(.bold))
                        .foregroundStyle(LioTheme.jade)
                        .accessibilityIdentifier("lio.picks.badge.verified." + model.item.id)
                    Spacer(minLength: 8)
                    Text(caption)
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                // Deduplicate the exact `.unsatisfied` reason already displayed in `tradeOffLine`.
                let displayedFacts = model.verifiedFacts.filter { fact in
                    if case .unsatisfied = fact.state, fact.key == model.tradeOffFactKey {
                        return false
                    }
                    return true
                }
                ForEach(displayedFacts) { fact in
                    verifiedFactRow(fact)
                }
            }
        } else if model.hasExpiredVerification {
            VStack(alignment: .leading, spacing: 4) {
                Divider().overlay(LioTheme.hairline)
                Label(
                    LioPicksCopy.verificationExpired(model.language),
                    systemImage: "clock.badge.exclamationmark"
                )
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityIdentifier("lio.picks.expired." + model.item.id)
            }
        } else {
            VStack(alignment: .leading, spacing: 4) {
                Divider().overlay(LioTheme.hairline)
                Label(
                    LioPicksCopy.detailsPendingVerification(model.language),
                    systemImage: "questionmark.circle"
                )
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityIdentifier("lio.picks.unverified." + model.item.id)
            }
        }
    }

    @ViewBuilder private func verifiedFactRow(_ fact: LioVerifiedFact) -> some View {
        let label = fact.key.title(model.language)
        switch fact.state {
        case .satisfied(let detail):
            let extra = detail.detail.map { " · \($0)" } ?? ""
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Image(systemName: "checkmark")
                    .font(.caption.weight(.bold))
                    .foregroundStyle(LioTheme.jade)
                    .accessibilityHidden(true)
                Text("\(label)\(extra)")
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
            }
        case .unsatisfied(let reason):
            let extra = reason.map { " · \($0)" } ?? ""
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Image(systemName: "info.circle")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityHidden(true)
                Text("\(label)\(extra)")
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        case .unknown:
            EmptyView()
        }
    }
}

/// Compact differentiated alternative row placed beneath the Hero card (`picks-hotels/food/sights.jpg`).
struct LioPicksAlternativeRow: View {
    let model: LioPicksCardModel
    let tag: String?
    let onOpen: () -> Void

    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        let place = model.item.place
        let presentation = LioPlacePresentation(place, language: model.language,
                                                developmentData: model.item.entry.isDevelopment)
        let accent = LioPicksEditorialPalette.accent(for: place.category)
        let subtitle = LioPicksCardModel.alternativeSubtitle(for: model.item, language: model.language)

        Button(action: onOpen) {
            HStack(spacing: LioTheme.Spacing.sm) {
                Group {
                    if let url = model.thumbnailURL {
                        LioPlaceArtworkView(
                            url: url,
                            language: model.language,
                            maxPixelSize: 220,
                            showsIllustrationLabel: false,
                            fallbackCategory: place.category,
                            fallbackSymbol: presentation.symbol
                        )
                    } else {
                        LioPicksEditorialPalette.gradient(for: place.category, colorScheme: colorScheme)
                            .overlay {
                                Image(systemName: presentation.symbol)
                                    .font(.headline.weight(.semibold))
                                    .foregroundStyle(accent)
                                    .accessibilityHidden(true)
                            }
                    }
                }
                .frame(width: 68, height: 52)
                .clipShape(RoundedRectangle(cornerRadius: LioPicksCardMetrics.altThumbCorner, style: .continuous))

                VStack(alignment: .leading, spacing: 2) {
                    if let tag {
                        Text(tag)
                            .font(.subheadline.weight(.bold))
                            .foregroundStyle(LioTheme.ink)
                            .lineLimit(1)
                        Text([place.name(model.language), subtitle].filter { !$0.isEmpty }.joined(separator: " · "))
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .lineLimit(2)
                    } else {
                        Text(place.name(model.language))
                            .font(.subheadline.weight(.bold))
                            .foregroundStyle(LioTheme.ink)
                            .lineLimit(1)
                        if !subtitle.isEmpty {
                            Text(subtitle)
                                .font(.caption)
                                .foregroundStyle(LioTheme.inkSecondary)
                                .lineLimit(1)
                        }
                    }
                    if model.hasEditorialBadge || model.hasVerifiedBadge || model.personalMatch != nil {
                        if typeSize.isAccessibilitySize {
                            VStack(alignment: .leading, spacing: 4) {
                                alternativeBadges
                            }
                        } else {
                            ViewThatFits(in: .horizontal) {
                                HStack(spacing: 6) {
                                    alternativeBadges
                                }
                                VStack(alignment: .leading, spacing: 4) {
                                    alternativeBadges
                                }
                            }
                        }
                    }
                }
                Spacer(minLength: 4)
                Image(systemName: "chevron.right")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityHidden(true)
            }
            .padding(LioTheme.Spacing.sm)
            .frame(maxWidth: .infinity, minHeight: 68, alignment: .leading)
            .lioElevatedCard(cornerRadius: LioPicksCardMetrics.altCorner)
            .contentShape(RoundedRectangle(cornerRadius: LioPicksCardMetrics.altCorner, style: .continuous))
        }
        .buttonStyle(LioPressableCardStyle(haptic: .lightTap))
        .accessibilityIdentifier("lio.picks.open." + model.item.id)
    }

    @ViewBuilder
    private var alternativeBadges: some View {
        if model.hasEditorialBadge {
            Text(LioPicksCopy.lioRecommended(model.language))
                .font(.caption2.weight(.semibold))
                .foregroundStyle(colorScheme == .dark ? LioTheme.seal : LioPicksEditorialPalette.stampLightInk)
                .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
                .minimumScaleFactor(0.8)
        }
        if model.hasVerifiedBadge {
            Label(LioPicksCopy.verifiedShort(model.language), systemImage: "checkmark.seal.fill")
                .font(.caption2.weight(.semibold))
                .foregroundStyle(LioTheme.jade)
                .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
                .minimumScaleFactor(0.8)
        }
        if model.personalMatch != nil {
            Text(LioPicksCopy.bestMatchShort(model.language))
                .font(.caption2.weight(.semibold))
                .foregroundStyle(LioTheme.porcelain)
                .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
                .minimumScaleFactor(0.8)
        }
    }
}

extension View {
    /// Marks a Lio's Picks card as the spatial zoom origin on iOS 18+ when Reduce Motion is off.
    @ViewBuilder
    func lioPicksZoomSource<ID: Hashable>(_ id: ID, in namespace: Namespace.ID, reduceMotion: Bool) -> some View {
        if #available(iOS 18, *), LioPicksCarouselMotion.usesZoomTransition(reduceMotion: reduceMotion) {
            matchedTransitionSource(id: id, in: namespace)
        } else {
            self
        }
    }

    /// Applies spatial zoom transition on iOS 18+ detail presentation when Reduce Motion is off.
    @ViewBuilder
    func lioPicksZoomDestination<ID: Hashable>(_ id: ID, in namespace: Namespace.ID, reduceMotion: Bool) -> some View {
        if #available(iOS 18, *), LioPicksCarouselMotion.usesZoomTransition(reduceMotion: reduceMotion) {
            navigationTransition(.zoom(sourceID: id, in: namespace))
        } else {
            self
        }
    }
}
#endif
