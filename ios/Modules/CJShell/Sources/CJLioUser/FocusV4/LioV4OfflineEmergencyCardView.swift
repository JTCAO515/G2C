#if os(iOS)
import SwiftUI

/// Equatable trigger allowing ANY of the 4 tabs (Trip, Toolkit, Me, Lio) to open
/// `LioV4OfflineEmergencyCardView` instantly without auth, network, or LLM wait.
public struct LioOpenOfflineEmergencyAction: Equatable {
    private let id: UUID
    private let handler: @MainActor () -> Void

    public init(id: UUID = UUID(), _ handler: @escaping @MainActor () -> Void) {
        self.id = id
        self.handler = handler
    }

    @MainActor
    public func callAsFunction() {
        handler()
    }

    public static func == (lhs: Self, rhs: Self) -> Bool {
        lhs.id == rhs.id
    }
}

public extension EnvironmentValues {
    @Entry var lioOpenOfflineEmergencyCard: LioOpenOfflineEmergencyAction? = nil
}

/// Zero-auth, zero-network, zero-LLM static emergency card (Spec §1.1.7, Case #20).
/// Lists official China numbers (`110`, `120`, `119`, `122`, `12308`, `12367`) and large Chinese help cards,
/// explicitly stating no diagnosis, no medication advice, and no commercial hospital promotion.
/// Zero offscreen FBO shadows (PR-B compliant).
public struct LioV4OfflineEmergencyCardView: View {
    public let language: LioLanguage
    public let onDismiss: (() -> Void)?
    private let moreDirectoryAction: (() -> Void)?

    @Environment(\.dismiss) private var dismiss
    @Environment(\.openURL) private var openURL
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var selectedShowCard: LioV4PureShowCardContent?

    public init(
        language: LioLanguage,
        onDismiss: (() -> Void)? = nil,
        moreDirectoryAction: (() -> Void)? = nil
    ) {
        self.language = language
        self.onDismiss = onDismiss
        self.moreDirectoryAction = moreDirectoryAction
    }

    public var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                    instantOfflineHeader
                    hotlinesSection
                    chineseHelpCardsSection
                    medicalBoundaryNotice
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .background(LioTheme.paper.ignoresSafeArea())
            .navigationTitle(LioV4FocusCopy.emergencyTitle(language))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(LioV4FocusCopy.closeTitle(language)) {
                        onDismiss?()
                        dismiss()
                    }
                    .frame(minWidth: 44, minHeight: 44)
                    .accessibilityLabel(LioV4FocusCopy.closeTitle(language))
                    .accessibilityIdentifier("lio.v4.emergency.close")
                }
                if let moreDirectoryAction {
                    ToolbarItem(placement: .topBarTrailing) {
                        Button(LioV4FocusCopy.emergencyMoreDirectoryTitle(language)) {
                            moreDirectoryAction()
                        }
                        .frame(minWidth: 44, minHeight: 44)
                        .accessibilityLabel(LioV4FocusCopy.emergencyMoreDirectoryTitle(language))
                        .accessibilityIdentifier("lio.v4.emergency.more-directory")
                    }
                }
            }
            .sheet(item: $selectedShowCard) { card in
                LioV4PureShowCardView(content: card, language: language)
            }
            .accessibilityIdentifier("lio.v4.emergency.card")
        }
        .lioV4BackgroundOcclusion()
    }

    private var instantOfflineHeader: some View {
        HStack(spacing: 8) {
            Image(systemName: "bolt.shield.fill")
                .foregroundStyle(LioTheme.vermilion)
                .accessibilityHidden(true)
            Text(LioV4FocusCopy.emergencyInstantBadge(language))
                .font(.footnote.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.horizontal, LioTheme.Spacing.sm)
        .padding(.vertical, 10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                .allowsHitTesting(false)
                .accessibilityHidden(true)
        }
        .accessibilityIdentifier("lio.v4.emergency.offline-badge")
    }

    private var hotlinesSection: some View {
        let columns = typeSize.isAccessibilitySize
            ? [GridItem(.flexible())]
            : [GridItem(.flexible()), GridItem(.flexible())]
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(LioV4FocusCopy.emergencyNumbersSection(language))
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)

            LazyVGrid(columns: columns, spacing: LioTheme.Spacing.xs) {
                ForEach(LioV4OfflineEmergencyCatalog.hotlines) { hotline in
                    Button {
                        openURL(hotline.telURL)
                    } label: {
                        VStack(alignment: .leading, spacing: 4) {
                            HStack(spacing: 6) {
                                Image(systemName: "phone.fill")
                                    .font(.caption.weight(.bold))
                                    .foregroundStyle(LioTheme.vermilion)
                                    .accessibilityHidden(true)
                                Text(hotline.number)
                                    .font(.title2.weight(.bold).monospacedDigit())
                                    .foregroundStyle(LioTheme.ink)
                                    .lineLimit(1)
                                    .minimumScaleFactor(0.85)
                            }
                            Text(hotline.titleZH)
                                .font(.subheadline.weight(.semibold))
                                .foregroundStyle(LioTheme.ink)
                                .fixedSize(horizontal: false, vertical: true)
                                .environment(\.locale, Locale(identifier: "zh-Hans"))
                            if language != .chinese {
                                Text(hotline.localizedTitle(language))
                                    .font(.caption)
                                    .foregroundStyle(LioTheme.inkSecondary)
                                    .lineLimit(typeSize.isAccessibilitySize ? nil : 2)
                                    .fixedSize(horizontal: false, vertical: true)
                                    .environment(\.locale, language.locale)
                            }
                        }
                        .padding(LioTheme.Spacing.sm)
                        .frame(maxWidth: .infinity, minHeight: 84, alignment: .topLeading)
                        .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
                        .overlay {
                            RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                                .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                                .allowsHitTesting(false)
                                .accessibilityHidden(true)
                        }
                        .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel("\(LioV4FocusCopy.emergencyCallButton(hotline.number, language: language)), \(hotline.localizedTitle(language))")
                    .accessibilityHint(LioV4FocusCopy.emergencyHotlineAccessibilityHint(hotline.number, language: language))
                    .accessibilityIdentifier("lio.v4.emergency.hotline.\(hotline.number)")
                }
            }
        }
    }

    private var chineseHelpCardsSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(LioV4FocusCopy.emergencyChineseCardsSection(language))
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
                .accessibilityAddTraits(.isHeader)

            VStack(spacing: LioTheme.Spacing.xs) {
                ForEach(LioV4OfflineEmergencyCatalog.helpPhrases) { phrase in
                    Button {
                        selectedShowCard = phrase.asPureShowCard(language: language)
                    } label: {
                        HStack(alignment: .center, spacing: LioTheme.Spacing.sm) {
                            VStack(alignment: .leading, spacing: 4) {
                                Text(phrase.headlineZH)
                                    .font(.body.weight(.semibold))
                                    .foregroundStyle(LioTheme.ink)
                                    .fixedSize(horizontal: false, vertical: true)
                                    .environment(\.locale, Locale(identifier: "zh-Hans"))
                                Text(phrase.localizedLabel(language))
                                    .font(.caption)
                                    .foregroundStyle(LioTheme.inkSecondary)
                                    .fixedSize(horizontal: false, vertical: true)
                                    .environment(\.locale, language.locale)
                            }
                            Spacer(minLength: 4)
                            Image(systemName: "arrow.up.left.and.arrow.down.right")
                                .font(.caption.weight(.semibold))
                                .foregroundStyle(LioTheme.vermilion)
                                .accessibilityHidden(true)
                        }
                        .padding(LioTheme.Spacing.sm)
                        .frame(maxWidth: .infinity, minHeight: 56, alignment: .leading)
                        .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                        .overlay {
                            RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                                .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                                .allowsHitTesting(false)
                                .accessibilityHidden(true)
                        }
                        .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel("\(phrase.localizedLabel(language)), \(phrase.headlineZH)")
                    .accessibilityHint(LioV4FocusCopy.emergencyPhraseAccessibilityHint(language))
                    .accessibilityIdentifier("lio.v4.emergency.phrase.\(phrase.id)")
                }
            }
        }
    }

    private var medicalBoundaryNotice: some View {
        Text(LioV4FocusCopy.emergencyMedicalBoundaryNotice(language))
            .font(.footnote)
            .foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)
            .padding(LioTheme.Spacing.sm)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
            .accessibilityIdentifier("lio.v4.emergency.boundary")
    }
}
#endif
