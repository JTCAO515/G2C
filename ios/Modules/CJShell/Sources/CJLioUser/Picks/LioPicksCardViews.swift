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

/// Main-actor cache for decoded local place thumbnails so scrolling stays crisp without repeated disk reads.
@MainActor
private enum LioPlaceThumbnailCache {
    private static var images: [URL: UIImage] = [:]
    private static var order: [URL] = []
    private static let maxEntries = 96

    static func image(for url: URL) -> UIImage? { images[url] }

    static func store(_ image: UIImage, for url: URL) {
        if images[url] == nil {
            order.append(url)
            if order.count > maxEntries, let evicted = order.first {
                order.removeFirst()
                images.removeValue(forKey: evicted)
            }
        }
        images[url] = image
    }

    static func decode(url: URL, maxPixelSize: CGFloat) async -> UIImage? {
        if let cached = image(for: url) { return cached }
        let limit = max(128, Int(maxPixelSize.rounded(.up)))
        let cgImage: CGImage? = await Task.detached(priority: .utility) {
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
        guard let cgImage else { return nil }
        let uiImage = UIImage(cgImage: cgImage)
        store(uiImage, for: url)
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

    @State private var loaded: UIImage?
    @Environment(\.colorScheme) private var colorScheme

    var body: some View {
        ZStack(alignment: .bottomLeading) {
            if let image = loaded ?? LioPlaceThumbnailCache.image(for: url) {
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
        .task(id: url) {
            loaded = await LioPlaceThumbnailCache.decode(url: url, maxPixelSize: maxPixelSize)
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

/// Compact horizontal preview card for Toolkit's inline `Lio's Picks` showcase.
/// Keeps a refined dual-state layout:
/// - With real bundled `thumb`: displays artwork banner + subtle illustration label.
/// - Without bundled image: sleek magazine-style no-image header (accent tint + category emblem + city/price tag), zero gray box!
struct LioPicksPreviewCard: View {
    let model: LioPicksCardModel
    let onOpen: () -> Void

    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.dynamicTypeSize) private var typeSize

    private var cardWidth: CGFloat {
        typeSize.isAccessibilitySize ? 280 : 210
    }

    var body: some View {
        let place = model.item.place
        let presentation = LioPlacePresentation(place, language: model.language,
                                                developmentData: model.item.entry.isDevelopment)
        let accent = LioPicksEditorialPalette.accent(for: place.category)

        Button(action: onOpen) {
            VStack(alignment: .leading, spacing: 0) {
                if let url = model.thumbnailURL {
                    ZStack(alignment: .topTrailing) {
                        LioPlaceArtworkView(
                            url: url,
                            language: model.language,
                            maxPixelSize: 480,
                            showsIllustrationLabel: true,
                            fallbackCategory: place.category,
                            fallbackSymbol: presentation.symbol
                        )
                        .frame(height: 82)
                        .frame(maxWidth: .infinity)
                        .clipped()
                        if model.hasEditorialBadge {
                            LioPicksRecommendedStamp(language: model.language, size: 42)
                                .padding(6)
                        }
                    }
                } else {
                    noImageHeader(presentation: presentation, accent: accent)
                }

                VStack(alignment: .leading, spacing: 3) {
                    if model.item.entry.isDevelopment {
                        Text(LioPlaceCopy.devData.text(model.language))
                            .font(.caption2.weight(.semibold))
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                    Text(place.name(model.language))
                        .font(.subheadline.weight(.bold))
                        .foregroundStyle(LioTheme.ink)
                        .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
                    if let other = place.secondaryName(model.language) {
                        Text(other)
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .lineLimit(1)
                    }
                    if let line = previewSummary(presentation: presentation) {
                        Text(verbatim: line)
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .lineLimit(typeSize.isAccessibilitySize ? nil : 2)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    Spacer(minLength: 2)
                    compactFooterBadges(accent: accent)
                }
                .padding(.horizontal, 11)
                .padding(.vertical, 9)
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            }
            .frame(width: cardWidth, alignment: .topLeading)
            .frame(minHeight: model.thumbnailURL != nil ? 172 : 126, maxHeight: .infinity, alignment: .topLeading)
            .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioPicksCardMetrics.previewCorner, style: .continuous))
            .overlay {
                RoundedRectangle(cornerRadius: LioPicksCardMetrics.previewCorner, style: .continuous)
                    .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                    .allowsHitTesting(false)
            }
            .clipShape(RoundedRectangle(cornerRadius: LioPicksCardMetrics.previewCorner, style: .continuous))
            .contentShape(RoundedRectangle(cornerRadius: LioPicksCardMetrics.previewCorner, style: .continuous))
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("lio.tools.picks.card." + model.item.id)
    }

    private func noImageHeader(presentation: LioPlacePresentation, accent: Color) -> some View {
        let place = model.item.place
        let kindDisplay = place.kind.map { LioPicksCopy.kindLabel($0, model.language) } ?? presentation.kindLabel
        let secondaryTag: String? = {
            if let band = model.item.entry.extras.priceBand {
                return LioPicksCopy.guidePrice(band, model.language)
            }
            if let minutes = place.visitMinutes, minutes > 0 {
                return LioPicksCopy.durationText(minutes: minutes, model.language)
            }
            if model.language == .chinese, let district = place.districtZH {
                return district
            }
            if let city = place.city {
                return LioPicksCopy.cityLabel(id: city, model.language)
            }
            return nil
        }()

        return HStack(spacing: 6) {
            ZStack {
                Circle()
                    .fill(accent.opacity(colorScheme == .dark ? 0.25 : 0.14))
                    .frame(width: 22, height: 22)
                Image(systemName: presentation.symbol)
                    .font(.system(size: 11, weight: .semibold))
                    .foregroundStyle(accent)
                    .accessibilityHidden(true)
            }
            Text(kindDisplay)
                .font(.caption2.weight(.semibold))
                .foregroundStyle(accent)
                .lineLimit(1)
            Spacer(minLength: 4)
            if let secondaryTag {
                Text(secondaryTag)
                    .font(.caption2.weight(.medium))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .lineLimit(1)
            }
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 7)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(LioPicksEditorialPalette.gradient(for: place.category, colorScheme: colorScheme))
    }

    private func previewSummary(presentation: LioPlacePresentation) -> String? {
        if let summary = model.summaryText {
            return summary
        }
        return model.metadataLine
    }

    @ViewBuilder private func compactFooterBadges(accent: Color) -> some View {
        let showEditorial = model.hasEditorialBadge && model.thumbnailURL == nil
        let showVerified = model.hasVerifiedBadge
        let showMatch = model.personalMatch != nil
        if showEditorial || showVerified || showMatch {
            HStack(spacing: 5) {
                if showEditorial {
                    miniPill(
                        text: LioPicksCopy.lioRecommendedShort(model.language),
                        symbol: "star.fill",
                        tint: colorScheme == .dark ? LioTheme.seal : LioPicksEditorialPalette.stampLightInk
                    )
                }
                if showVerified {
                    miniPill(
                        text: LioPicksCopy.verifiedShort(model.language),
                        symbol: "checkmark.seal.fill",
                        tint: LioTheme.jade
                    )
                }
                if showMatch {
                    miniPill(
                        text: LioPicksCopy.bestMatchShort(model.language),
                        symbol: "sparkles",
                        tint: LioTheme.porcelain
                    )
                }
            }
        } else if let star = model.starRating {
            Text(LioPicksCopy.starRating(star, model.language))
                .font(.caption2.weight(.semibold))
                .foregroundStyle(accent)
        } else if let city = model.item.place.city, model.thumbnailURL != nil {
            Text(LioPicksCopy.cityLabel(id: city, model.language))
                .font(.caption2.weight(.medium))
                .foregroundStyle(LioTheme.inkSecondary)
        }
    }

    private func miniPill(text: String, symbol: String, tint: Color) -> some View {
        Label(text, systemImage: symbol)
            .font(.caption2.weight(.semibold))
            .foregroundStyle(tint)
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(tint.opacity(0.11), in: Capsule())
    }
}

/// Trailing carousel tile that navigates directly into `LioPicksView` with current city + current category.
struct LioPicksSeeMoreCard: View {
    let category: LioPicksCategory
    let city: String?
    let language: LioLanguage
    var compactHeight = false

    @Environment(\.colorScheme) private var colorScheme

    var body: some View {
        VStack(spacing: 8) {
            ZStack {
                Circle()
                    .fill(LioGlassPalette.ink.opacity(colorScheme == .dark ? 0.22 : 0.10))
                    .frame(width: 34, height: 34)
                Image(systemName: "arrow.right")
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioGlassPalette.ink)
                    .accessibilityHidden(true)
            }
            Text(LioPicksNavigation.seeMoreTitle(for: category, language))
                .font(.caption.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
            if let city {
                Text(LioPicksNavigation.cityLabel(id: city, language))
                    .font(.caption2)
                    .foregroundStyle(LioTheme.inkSecondary)
            }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 12)
        .frame(width: 132)
        .frame(minHeight: compactHeight ? 126 : 172, maxHeight: .infinity)
        .background(
            colorScheme == .dark ? Color.white.opacity(0.06) : LioGlassPalette.tint.opacity(0.65),
            in: RoundedRectangle(cornerRadius: LioPicksCardMetrics.previewCorner, style: .continuous)
        )
        .overlay {
            RoundedRectangle(cornerRadius: LioPicksCardMetrics.previewCorner, style: .continuous)
                .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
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
                Label(receipt.text(model.language),
                      systemImage: failed ? "exclamationmark.circle" : "checkmark.circle.fill")
                    .font(.footnote)
                    .foregroundStyle(failed ? LioTheme.danger : LioTheme.jade)
                    .accessibilityIdentifier(failed ? "lio.place.add.failed" : "lio.place.added")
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
                        HStack(spacing: 6) {
                            if model.hasEditorialBadge {
                                Text(LioPicksCopy.lioRecommended(model.language))
                                    .font(.caption2.weight(.semibold))
                                    .foregroundStyle(colorScheme == .dark ? LioTheme.seal : LioPicksEditorialPalette.stampLightInk)
                            }
                            if model.hasVerifiedBadge {
                                Label(LioPicksCopy.verifiedShort(model.language), systemImage: "checkmark.seal.fill")
                                    .font(.caption2.weight(.semibold))
                                    .foregroundStyle(LioTheme.jade)
                            }
                            if model.personalMatch != nil {
                                Text(LioPicksCopy.bestMatchShort(model.language))
                                    .font(.caption2.weight(.semibold))
                                    .foregroundStyle(LioTheme.porcelain)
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
            .lioCard(RoundedRectangle(cornerRadius: LioPicksCardMetrics.altCorner, style: .continuous))
            .contentShape(RoundedRectangle(cornerRadius: LioPicksCardMetrics.altCorner, style: .continuous))
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("lio.picks.open." + model.item.id)
    }
}
#endif
