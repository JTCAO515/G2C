#if os(iOS)
import CJMessageHTTP
import SwiftUI

/// Isolated presenter observing ONLY `controller.activeShowCard` so `LioHome.body`
/// never registers an Observation dependency on `LioV4FocusController`.
struct LioV4PureShowCardHost: View, Equatable {
    let controller: LioV4FocusController
    let language: LioLanguage

    nonisolated static func == (lhs: Self, rhs: Self) -> Bool {
        ObjectIdentifier(lhs.controller) == ObjectIdentifier(rhs.controller)
            && lhs.language == rhs.language
    }

    var body: some View {
        Color.clear
            .frame(width: 0, height: 0)
            .accessibilityHidden(true)
            .sheet(
                item: Binding(
                    get: { controller.activeShowCard },
                    set: { if $0 == nil { controller.dismissPureShowCard() } }
                )
            ) { trigger in
                LioV4PureShowCardView(
                    content: LioV4PureShowCardContent(trigger: trigger),
                    language: language
                ) {
                    controller.dismissPureShowCard()
                }
            }
    }
}

/// Standalone pure ShowCard surface for showing Chinese text to a local driver or restaurant staff (Spec §1.1.6).
///
/// Hard privacy & rendering guarantees:
/// - Accepts ONLY `LioV4PureShowCardContent` (compile-time whitelist — zero chat history, zero Focus Bar,
///   zero personal profile/allergy prose, zero background notification body).
/// - Zero offscreen FBO shadows (flat high-contrast card with hairline border).
/// - Preserves `LioShowCard.swift` as the single screen-awake owner (`LioShowCardToolTests`).
public struct LioV4PureShowCardView: View {
    public let content: LioV4PureShowCardContent
    public let language: LioLanguage
    public let onDismiss: (() -> Void)?

    @Environment(\.dismiss) private var dismiss
    @ScaledMetric(relativeTo: .largeTitle) private var highContrastHeadlineSize: CGFloat = 34
    @ScaledMetric(relativeTo: .title) private var standardHeadlineSize: CGFloat = 28
    @State private var highContrast = true
    @State private var notificationSuppressionToken = UUID()

    public init(
        content: LioV4PureShowCardContent,
        language: LioLanguage,
        onDismiss: (() -> Void)? = nil
    ) {
        self.content = content
        self.language = language
        self.onDismiss = onDismiss
    }

    public var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.lg) {
                    Text(content.headlineZH)
                        .font(.system(size: highContrast ? highContrastHeadlineSize : standardHeadlineSize, weight: .bold))
                        .foregroundStyle(highContrast ? Color.black : LioTheme.ink)
                        .lineSpacing(8)
                        .fixedSize(horizontal: false, vertical: true)
                        .environment(\.locale, Locale(identifier: "zh-Hans"))
                        .accessibilityAddTraits(.isHeader)
                        .accessibilityIdentifier("lio.v4.showcard.headline")

                    if !content.detailLinesZH.isEmpty {
                        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                            ForEach(Array(content.detailLinesZH.enumerated()), id: \.offset) { _, line in
                                Text(line)
                                    .font(.title3.weight(.semibold))
                                    .foregroundStyle(highContrast ? Color.black : LioTheme.ink)
                                    .fixedSize(horizontal: false, vertical: true)
                                    .environment(\.locale, Locale(identifier: "zh-Hans"))
                            }
                        }
                        .accessibilityIdentifier("lio.v4.showcard.details")
                    }

                    if let footerNoteZH = content.footerNoteZH {
                        Text(footerNoteZH)
                            .font(.body.weight(.medium))
                            .foregroundStyle(highContrast ? Color.black.opacity(0.85) : LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                            .padding(LioTheme.Spacing.sm)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(
                                highContrast ? Color.black.opacity(0.06) : LioTheme.surfaceSunken,
                                in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                            )
                            .environment(\.locale, Locale(identifier: "zh-Hans"))
                            .accessibilityIdentifier("lio.v4.showcard.footer")
                    }

                    if !content.travelerSubtitle.isEmpty {
                        Text(content.travelerSubtitle)
                            .font(.subheadline)
                            .foregroundStyle(highContrast ? Color.black.opacity(0.75) : LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                            .environment(\.locale, language.locale)
                            .accessibilityIdentifier("lio.v4.showcard.subtitle")
                    }

                    Text(LioV4FocusCopy.pureShowCardPrivacyHint(language))
                        .font(.caption)
                        .foregroundStyle(highContrast ? Color.black.opacity(0.72) : LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.v4.showcard.privacy")
                }
                .padding(LioTheme.Spacing.lg)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .background((highContrast ? Color.white : LioTheme.paper).ignoresSafeArea())
            .navigationTitle(LioV4FocusCopy.pureShowCardTitle(language))
            .navigationBarTitleDisplayMode(.inline)
            .toolbarBackground(highContrast ? Color.white : LioTheme.paper, for: .navigationBar)
            .toolbarBackground(.visible, for: .navigationBar)
            .toolbarColorScheme(highContrast ? .light : nil, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button(LioV4FocusCopy.highContrastToggle(highContrast, language: language)) {
                        highContrast.toggle()
                    }
                    .foregroundStyle(highContrast ? Color.black : LioTheme.vermilion)
                    .frame(minWidth: 44, minHeight: 44)
                    .accessibilityLabel(LioV4FocusCopy.highContrastToggle(highContrast, language: language))
                    .accessibilityHint(LioV4FocusCopy.showCardContrastAccessibilityHint(highContrast, language: language))
                    .accessibilityIdentifier("lio.v4.showcard.contrast")
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button(LioV4FocusCopy.closeTitle(language)) {
                        onDismiss?()
                        dismiss()
                    }
                    .foregroundStyle(highContrast ? Color.black : LioTheme.vermilion)
                    .frame(minWidth: 44, minHeight: 44)
                    .accessibilityLabel(LioV4FocusCopy.closeTitle(language))
                    .accessibilityHint(LioV4FocusCopy.showCardCloseAccessibilityHint(language))
                    .accessibilityIdentifier("lio.v4.showcard.close")
                }
            }
            .accessibilityIdentifier("lio.v4.showcard.pure")
        }
        .tint(highContrast ? Color.black : LioTheme.vermilion)
        .lioV4BackgroundOcclusion()
        .onAppear {
            LioReminderPresentation.shared.beginPureShowCardSuppression(notificationSuppressionToken)
        }
        .onDisappear {
            LioReminderPresentation.shared.endPureShowCardSuppression(notificationSuppressionToken)
        }
    }
}
#endif
