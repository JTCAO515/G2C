#if os(iOS)
import CJRunClient
import SwiftUI

struct LioPaymentGuideView: View {
    let language: LioLanguage

    var body: some View {
        ScrollView {
            VStack(spacing: LioTheme.Spacing.sm) {
                NavigationLink {
                    LioPaymentReadinessView(language: language)
                } label: {
                    LioPaymentGuideRow(title: language.text("Payment readiness check", "支付开通分步体检")) {
                        LioGlyphBadge("钱", symbol: "checkmark.shield.fill", size: .header, tint: .porcelain)
                    }
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.payment.readiness")
                // R1 (#2677): each row says where it goes (its own pictogram, a chevron), like the hub rows around it.
                ForEach(LioPaymentGuideProvider.allCases) { provider in
                    NavigationLink {
                        LioPaymentProviderGuideView(provider: provider, language: language)
                    } label: {
                        LioPaymentGuideRow(title: provider.title(in: language)) {
                            LioGlyphBadge("钱", symbol: provider.symbol, size: .header, tint: .porcelain)
                        }
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.payment.provider." + provider.rawValue)
                }
                NavigationLink {
                    LioPaymentFailuresView(language: language)
                } label: {
                    LioPaymentGuideRow(title: language.text("If a payment fails", "付款失败排查")) {
                        LioGlyphBadge("钱", symbol: "exclamationmark.bubble.fill", size: .header, tint: .porcelain)
                    }
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.payment.failures")
            }
            .padding(LioTheme.Spacing.md)
        }
        .lioPageCanvas()
        .navigationTitle(language.text("Payment setup guide", "支付开通指南"))
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// What to do when a payment fails (JT, 2026-11-25), each card with the official page it comes from.
private struct LioPaymentFailuresView: View {
    let language: LioLanguage
    @Environment(\.colorScheme) private var colorScheme

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                ForEach(LioPaymentGuideProvider.paymentFailures(in: language)) { item in
                    VStack(alignment: .leading, spacing: 8) {
                        Label(item.title, systemImage: item.icon)
                            .font(.headline)
                            .accessibilityAddTraits(.isHeader)
                        RunReadableText(text: item.detail, color: LioTheme.ink)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .accessibilityIdentifier("lio.payment.failure." + item.id)
                        if let source = item.source {
                            Link(destination: source.url) {
                                Label(language.text("Source: ", "来源：") + source.name, systemImage: "arrow.up.right")
                                    .font(.footnote)
                                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                                    .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)
                            .lioExternalLink()
                            .accessibilityIdentifier("lio.payment.failure-source." + item.id)
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(16)
                    .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                }
            }
            .foregroundStyle(LioTheme.ink)
            .padding(18)
        }
        .lioPageCanvas()
        .navigationTitle(language.text("If a payment fails", "付款失败排查"))
        .navigationBarTitleDisplayMode(.inline)
        .lioNavigationBarBackground()
        .toolbarColorScheme(colorScheme, for: .navigationBar)
        .toolbar {
            ToolbarItem(placement: .principal) {
                RunReadableText(text: language.text("If a payment fails", "付款失败排查"), style: .headline, color: LioTheme.ink)
                    .fixedSize()
                    .accessibilityAddTraits(.isHeader)
            }
        }
    }
}

private struct LioPaymentProviderGuideView: View {
    let provider: LioPaymentGuideProvider
    @Environment(\.colorScheme) private var colorScheme
    let language: LioLanguage

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                // R1 (#2677): the steps are cards numbered in order; the official page and the common problems are
                // cards too, so every row starts its text at the same place.
                Link(destination: provider.officialInstructions) {
                    LioPaymentGuideRow(title: language.text("Official setup guide", "官方开通指南"),
                                       trailingSymbol: "arrow.up.right") {
                        LioGlyphBadge("钱", symbol: "safari.fill", size: .header, tint: .porcelain)
                    }
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.payment.official")

                ForEach(Array(provider.steps(in: language).enumerated()), id: \.element.id) { index, step in
                    NavigationLink {
                        ScrollView {
                            card(step).padding(18)
                        }
                        .lioPageCanvas()
                        .navigationBarTitleDisplayMode(.inline)
                    } label: {
                        LioPaymentGuideRow(title: step.title) { LioPaymentStepNumber(number: index + 1) }
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(language.text("Step \(index + 1): \(step.title)", "第 \(index + 1) 步：\(step.title)"))
                    .accessibilityIdentifier("lio.payment.open-step." + step.id)
                }

                NavigationLink {
                    ScrollView {
                        VStack(alignment: .leading, spacing: 12) {
                            ForEach(LioPaymentGuideProvider.problems(in: language)) { problem in
                                card(problem)
                            }
                        }
                        .foregroundStyle(LioTheme.ink)
                        .padding(18)
                    }
                    .lioPageCanvas()
                    .navigationBarTitleDisplayMode(.inline)
                    .toolbar {
                        ToolbarItem(placement: .principal) {
                            RunReadableText(text: language.text("Common problems", "常见问题"),
                                            style: .headline, color: LioTheme.ink)
                                .fixedSize()
                                .accessibilityAddTraits(.isHeader)
                        }
                    }
                } label: {
                    LioPaymentGuideRow(title: language.text("Common problems", "常见问题")) {
                        LioGlyphBadge("钱", symbol: "questionmark", size: .header, tint: .porcelain)
                    }
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.payment.problems")
            }
            .foregroundStyle(LioTheme.ink)
            .padding(LioTheme.Spacing.md)
        }
        .lioPageCanvas()
        .navigationTitle(provider.title(in: language))
        .navigationBarTitleDisplayMode(.inline)
        .lioNavigationBarBackground()
        .toolbarColorScheme(colorScheme, for: .navigationBar)
        .toolbar {
            ToolbarItem(placement: .principal) {
                RunReadableText(text: provider.title(in: language), style: .headline, color: LioTheme.ink)
                    .fixedSize()
                    .accessibilityAddTraits(.isHeader)
            }
        }
    }

    private func card(_ step: LioPaymentGuideStep) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Label(step.title, systemImage: step.icon)
                .font(.headline)
                .accessibilityAddTraits(.isHeader)
            RunReadableText(text: step.detail, color: LioTheme.ink)
                .frame(maxWidth: .infinity, alignment: .leading)
                .accessibilityIdentifier("lio.payment.step." + step.id)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(16)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }
}
/// A row on the payment guide pages (#2677): a pictogram, the title and where it leads, on a `surface` card.
private struct LioPaymentGuideRow<Leading: View>: View {
    let title: String
    var trailingSymbol = "chevron.right"
    @ViewBuilder let leading: () -> Leading

    var body: some View {
        HStack(spacing: LioTheme.Spacing.sm) {
            leading()
            Text(title)
                .font(.body)
                .foregroundStyle(LioTheme.ink)
                .frame(maxWidth: .infinity, alignment: .leading)
                .fixedSize(horizontal: false, vertical: true)
            Image(systemName: trailingSymbol)
                .font(.footnote.weight(.semibold))
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityHidden(true)
        }
        .padding(.horizontal, LioTheme.Spacing.md)
        .padding(.vertical, LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, minHeight: 56, alignment: .leading)
        .contentShape(Rectangle())
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }
}

/// The step's place in the order (#2677), in the badges' size and `porcelain` outline.
private struct LioPaymentStepNumber: View {
    let number: Int

    var body: some View {
        Text(verbatim: "\(number)")
            .font(.subheadline.weight(.semibold).monospacedDigit())
            .minimumScaleFactor(0.6)
            .lineLimit(1)
            .foregroundStyle(LioTheme.porcelain)
            .frame(width: LioTheme.GlyphBadge.headerDiameter, height: LioTheme.GlyphBadge.headerDiameter)
            .background { Circle().strokeBorder(LioTheme.porcelain, lineWidth: LioTheme.GlyphBadge.stroke) }
            .accessibilityHidden(true)
    }
}
#endif
