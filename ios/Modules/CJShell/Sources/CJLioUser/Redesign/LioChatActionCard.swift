import SwiftUI

/// Frosted status badge tokens for magazine-style Ask Lio chat action cards (Wave U2).
public enum LioChatActionBadge: String, CaseIterable, Equatable, Sendable {
    case foreignGuestsVerified
    case partner
    case officialOnly

    public enum Tone: Equatable, Sendable {
        case jade, porcelain, gold
    }

    public var tone: Tone {
        switch self {
        case .foreignGuestsVerified: .jade
        case .partner: .porcelain
        case .officialOnly: .gold
        }
    }

    public var symbol: String {
        switch self {
        case .foreignGuestsVerified: "checkmark.seal.fill"
        case .partner: "handshake.fill"
        case .officialOnly: "building.columns.fill"
        }
    }

    public func label(_ language: LioLanguage) -> String {
        switch self {
        case .foreignGuestsVerified:
            language.pick(
                en: "Foreign Guests Verified",
                zh: "外宾接待已核验",
                fr: "Accueil étranger confirmé",
                ja: "海外ゲスト受入確認済み",
                ru: "Приём иностранцев подтверждён",
                es: "Huéspedes extranjeros verificados",
                ko: "외국인 투숙 확인됨",
                de: "Internationale Gäste bestätigt"
            )
        case .partner:
            language.pick(
                en: "Partner",
                zh: "合作方",
                fr: "Partenaire",
                ja: "提携先",
                ru: "Партнёр",
                es: "Socio",
                ko: "제휴사",
                de: "Partner"
            )
        case .officialOnly:
            language.pick(
                en: "Official Only",
                zh: "仅官方渠道",
                fr: "Canal officiel uniquement",
                ja: "公式窓口のみ",
                ru: "Только официальный канал",
                es: "Solo canal oficial",
                ko: "공식 채널 전용",
                de: "Nur offizieller Kanal"
            )
        }
    }

    /// Mirrors `LioTheme.swatches` sRGB hex values so unit tests verify WCAG AA (>= 4.5:1) deterministically.
    public func foregroundHex(for colorScheme: ColorScheme) -> UInt32 {
        switch (tone, colorScheme) {
        case (.jade, .light): 0x145C42
        case (.jade, .dark): 0x4FB893
        case (.porcelain, .light): 0x1F3A68
        case (.porcelain, .dark): 0x8FB0E8
        case (.gold, .light): 0x866116
        case (.gold, .dark): 0xD4AE5C
        case (_, _): 0x145C42
        }
    }

    public var foregroundColor: Color {
        switch tone {
        case .jade: LioTheme.jade
        case .porcelain: LioTheme.porcelain
        case .gold: LioTheme.gold
        }
    }
}

/// Supported category icons for unified magazine-style Ask Lio action cards.
public enum LioChatActionKind: String, CaseIterable, Equatable, Sendable {
    case tripProposal, hotel, esim, airportTransfer, attraction, dining

    public var defaultSymbol: String {
        switch self {
        case .tripProposal: "map.fill"
        case .hotel: "bed.double.fill"
        case .esim: "simcard.fill"
        case .airportTransfer: "car.fill"
        case .attraction: "building.columns.fill"
        case .dining: "fork.knife"
        }
    }
}

/// Shared layout and contrast metrics for `LioChatActionCard` (Wave U2).
public enum LioChatActionCardMetrics {
    public static let headerAspectRatio: CGFloat = 16.0 / 10.0
    public static let headerMinHeight: CGFloat = 112
    public static let badgeBackingLightHex: UInt32 = 0xFFFFFF
    public static let badgeBackingLightOpacity: Double = 0.94
    public static let badgeBackingDarkHex: UInt32 = 0x241D2B
    public static let badgeBackingDarkOpacity: Double = 0.90

    public static func badgeBackingHex(for colorScheme: ColorScheme) -> UInt32 {
        colorScheme == .dark ? badgeBackingDarkHex : badgeBackingLightHex
    }

    public static func badgeBackingOpacity(for colorScheme: ColorScheme, reduceTransparency: Bool) -> Double {
        if reduceTransparency { return 1.0 }
        return colorScheme == .dark ? badgeBackingDarkOpacity : badgeBackingLightOpacity
    }

    public static func isValidSingleAction(primaryActionTitle: String, policyNote: String) -> Bool {
        !primaryActionTitle.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            && !policyNote.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }
}

/// Presentation model for a unified Ask Lio magazine action card.
public struct LioChatActionCardModel: Equatable, Identifiable, Sendable {
    public let id: String
    public let kind: LioChatActionKind
    public let title: String
    public let subtitle: String?
    public let headerSymbol: String
    public let badge: LioChatActionBadge?
    public let priceText: String?
    public let priceCaption: String?
    public let primaryActionTitle: String
    public let policyNote: String
    public let accessibilityIdentifier: String

    public init(
        id: String,
        kind: LioChatActionKind,
        title: String,
        subtitle: String? = nil,
        headerSymbol: String? = nil,
        badge: LioChatActionBadge? = nil,
        priceText: String? = nil,
        priceCaption: String? = nil,
        primaryActionTitle: String,
        policyNote: String,
        accessibilityIdentifier: String? = nil
    ) {
        self.id = id
        self.kind = kind
        self.title = title
        self.subtitle = subtitle
        self.headerSymbol = headerSymbol ?? kind.defaultSymbol
        self.badge = badge
        self.priceText = priceText
        self.priceCaption = priceCaption
        self.primaryActionTitle = primaryActionTitle
        self.policyNote = policyNote
        self.accessibilityIdentifier = accessibilityIdentifier ?? "lio.chat.action-card.\(id)"
    }
}

#if os(iOS)
/// Magazine-style unified action card for Ask Lio conversations:
/// `.lioElevatedCard(...)` translucent glass + `LioPressableCardStyle` physical press feedback +
/// 16:10 header media/emblem + frosted status badge + tabular `.lioNumericStyle` total price +
/// single vermilion primary action button + one-line transparent cancellation/condition note.
struct LioChatActionCard<HeaderMedia: View>: View {
    let model: LioChatActionCardModel
    let language: LioLanguage
    let primaryAction: () -> Void
    @ViewBuilder let headerMedia: () -> HeaderMedia

    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.lioHaptics) private var haptics

    init(
        model: LioChatActionCardModel,
        language: LioLanguage,
        primaryAction: @escaping () -> Void,
        @ViewBuilder headerMedia: @escaping () -> HeaderMedia
    ) {
        self.model = model
        self.language = language
        self.primaryAction = primaryAction
        self.headerMedia = headerMedia
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            header
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    Text(verbatim: model.title)
                        .font(LioTheme.display(.headline))
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityAddTraits(.isHeader)
                    if let subtitle = model.subtitle, !subtitle.isEmpty {
                        Text(verbatim: subtitle)
                            .font(.subheadline)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }

                if let priceText = model.priceText, !priceText.isEmpty {
                    HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.xs) {
                        Text(verbatim: priceText)
                            .font(.title3.weight(.semibold))
                            .foregroundStyle(LioTheme.ink)
                            .lioNumericStyle(value: priceText)
                        if let priceCaption = model.priceCaption, !priceCaption.isEmpty {
                            Text(verbatim: priceCaption)
                                .font(.caption)
                                .foregroundStyle(LioTheme.inkSecondary)
                        }
                    }
                    .accessibilityElement(children: .combine)
                }

                Button {
                    haptics.play(.lightTap)
                    primaryAction()
                } label: {
                    Text(verbatim: model.primaryActionTitle)
                        .font(.headline)
                        .foregroundStyle(LioTheme.onVermilion)
                        .multilineTextAlignment(.center)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(.horizontal, LioTheme.Spacing.md)
                        .padding(.vertical, LioTheme.Spacing.sm)
                        .frame(maxWidth: .infinity, minHeight: 48)
                        .background(LioTheme.vermilion, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                }
                .buttonStyle(.lioPressableCard)
                .accessibilityIdentifier("\(model.accessibilityIdentifier).action")

                Text(verbatim: model.policyNote)
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .lineLimit(typeSize.isAccessibilitySize ? nil : 2)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("\(model.accessibilityIdentifier).policy")
            }
            .padding(LioTheme.Spacing.md)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .clipShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .lioElevatedCard(cornerRadius: LioTheme.Radius.card)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier(model.accessibilityIdentifier)
    }

    private var header: some View {
        ZStack(alignment: .topLeading) {
            Group {
                if typeSize.isAccessibilitySize {
                    headerMedia()
                        .frame(maxWidth: .infinity, minHeight: LioChatActionCardMetrics.headerMinHeight)
                        .clipped()
                } else {
                    Color.clear
                        .aspectRatio(LioChatActionCardMetrics.headerAspectRatio, contentMode: .fit)
                        .overlay { headerMedia() }
                        .clipped()
                }
            }
            if let badge = model.badge {
                LioActionCardGlassBadge(badge: badge, language: language)
                    .padding(LioTheme.Spacing.sm)
            }
        }
        .background(LioTheme.wash(colorScheme))
    }
}

extension LioChatActionCard where HeaderMedia == LioChatActionEmblemHeader {
    init(
        model: LioChatActionCardModel,
        language: LioLanguage,
        primaryAction: @escaping () -> Void
    ) {
        self.init(model: model, language: language, primaryAction: primaryAction) {
            LioChatActionEmblemHeader(symbol: model.headerSymbol, badge: model.badge)
        }
    }
}

/// Refined emblem header used when an action card has no photographic cover.
struct LioChatActionEmblemHeader: View {
    let symbol: String
    var badge: LioChatActionBadge? = nil
    @Environment(\.colorScheme) private var colorScheme

    var body: some View {
        let accent = badge?.foregroundColor ?? LioTheme.vermilion
        ZStack {
            LinearGradient(
                colors: [
                    accent.opacity(colorScheme == .dark ? 0.24 : 0.14),
                    LioTheme.surfaceSunken.opacity(colorScheme == .dark ? 0.55 : 0.72)
                ],
                startPoint: .topLeading,
                endPoint: .bottomTrailing
            )
            Image(systemName: symbol)
                .font(.system(size: 36, weight: .medium))
                .foregroundStyle(accent)
                .accessibilityHidden(true)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

/// Frosted status badge maintaining >= 4.5:1 AA contrast in Light/Dark & Reduce Transparency modes.
struct LioActionCardGlassBadge: View {
    let badge: LioChatActionBadge
    let language: LioLanguage

    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency

    var body: some View {
        let hex = LioChatActionCardMetrics.badgeBackingHex(for: colorScheme)
        let opacity = LioChatActionCardMetrics.badgeBackingOpacity(
            for: colorScheme,
            reduceTransparency: reduceTransparency
        )
        let backing = LioElevatedCardPalette.color(hex: hex, opacity: opacity)
        Label(badge.label(language), systemImage: badge.symbol)
            .font(.caption.weight(.semibold))
            .foregroundStyle(badge.foregroundColor)
            .padding(.horizontal, LioTheme.Spacing.xs)
            .padding(.vertical, 5)
            .background {
                Capsule().fill(backing)
            }
            .overlay {
                Capsule()
                    .strokeBorder(
                        LioElevatedCardPalette.solidBorderColor(for: colorScheme),
                        lineWidth: LioElevatedCardPalette.rimWidth
                    )
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
            }
            .accessibilityIdentifier("lio.chat.action-card.badge.\(badge.rawValue)")
    }
}
#endif
