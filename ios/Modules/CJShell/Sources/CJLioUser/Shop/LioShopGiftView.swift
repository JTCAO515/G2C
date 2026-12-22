#if os(iOS)
import SwiftUI

/// Pure in-memory gift picker mounted inside `LioScanView.shopWorkspace`.
/// Returns 1 primary suggestion + 1 alternative with a distinct tradeoff, and never writes to Lio memory.
struct LioShopGiftView: View {
    let language: LioLanguage
    @Binding var draft: LioShopDraft

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            Text(LioShopGiftPlan.privacyNotice(language))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
                .padding(LioTheme.Spacing.xs)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                .accessibilityIdentifier("lio.scan.shop.gift.privacy")

            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Text(LioShopCopy.giftWhoFor(language))
                    .font(.subheadline.weight(.semibold))
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 96), spacing: 8)], spacing: 8) {
                    ForEach(LioShopGiftRequest.RecipientRelation.allCases) { relation in
                        selectionChip(
                            title: relation.title(language),
                            selected: draft.giftRequest.relation == relation,
                            identifier: "lio.scan.shop.gift.relation.\(relation.rawValue)"
                        ) {
                            draft.giftRequest.relation = relation
                        }
                    }
                }
            }

            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Text(LioShopCopy.giftBudget(language))
                    .font(.subheadline.weight(.semibold))
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 110), spacing: 8)], spacing: 8) {
                    ForEach(LioShopGiftRequest.BudgetBand.allCases) { band in
                        selectionChip(
                            title: band.title(language),
                            selected: draft.giftRequest.budget == band,
                            identifier: "lio.scan.shop.gift.budget.\(band.rawValue)"
                        ) {
                            draft.giftRequest.budget = band
                        }
                    }
                }
            }

            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Text(LioShopCopy.giftPackingLimits(language))
                    .font(.subheadline.weight(.semibold))
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 120), spacing: 8)], spacing: 8) {
                    ForEach(LioShopGiftRequest.LuggageConstraint.allCases) { limit in
                        let selected = draft.giftRequest.constraints.contains(limit)
                        selectionChip(
                            title: limit.title(language),
                            selected: selected,
                            identifier: "lio.scan.shop.gift.limit.\(limit.rawValue)"
                        ) {
                            if selected {
                                draft.giftRequest.constraints.remove(limit)
                            } else {
                                draft.giftRequest.constraints.insert(limit)
                            }
                        }
                    }
                }
            }

            HStack(spacing: LioTheme.Spacing.xs) {
                Button {
                    draft.giftPlan = LioShopGiftRecommender.suggest(for: draft.giftRequest)
                } label: {
                    Text(LioShopCopy.giftSuggestButton(language))
                        .frame(maxWidth: .infinity)
                }
                .buttonStyle(LioPrimaryButtonStyle())
                .accessibilityIdentifier("lio.scan.shop.gift.generate")

                if draft.giftPlan != nil {
                    Button(LioShopCopy.giftClear(language)) {
                        draft.giftPlan = nil
                    }
                    .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
                    .accessibilityIdentifier("lio.scan.shop.gift.clear")
                }
            }

            if let plan = draft.giftPlan {
                suggestionCard(
                    badge: LioShopCopy.giftPrimaryPick(language),
                    accent: LioTheme.jade,
                    suggestion: plan.primary,
                    identifier: "lio.scan.shop.gift.primary"
                )
                suggestionCard(
                    badge: LioShopCopy.giftAlternativePick(language),
                    accent: LioTheme.porcelain,
                    suggestion: plan.alternative,
                    identifier: "lio.scan.shop.gift.alternative"
                )
            }
        }
    }

    private func selectionChip(
        title: String,
        selected: Bool,
        identifier: String,
        action: @escaping () -> Void
    ) -> some View {
        Button(action: action) {
            Text(title)
                .font(.caption.weight(selected ? .semibold : .regular))
                .foregroundStyle(selected ? LioTheme.onVermilion : LioTheme.ink)
                .frame(maxWidth: .infinity, minHeight: 36)
                .padding(.horizontal, 8)
                .background(selected ? LioTheme.vermilion : LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                .overlay {
                    RoundedRectangle(cornerRadius: LioTheme.Radius.small)
                        .stroke(selected ? LioTheme.vermilion : LioTheme.hairline, lineWidth: 1)
                }
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(selected ? [.isSelected] : [])
        .accessibilityIdentifier(identifier)
    }

    private func suggestionCard(
        badge: String,
        accent: Color,
        suggestion: LioShopGiftSuggestion,
        identifier: String
    ) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(badge)
                    .font(.caption.weight(.bold))
                    .foregroundStyle(accent)
                Spacer()
                Text(suggestion.budgetHint(language))
                    .font(.caption2.monospacedDigit())
                    .foregroundStyle(LioTheme.inkSecondary)
            }
            Text(suggestion.title(language))
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
            Text(suggestion.why(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
            Text(LioShopCopy.giftTradeoffLine(suggestion.tradeoff(language), language: language))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            Text(LioShopCopy.giftPackingLine(suggestion.packingNote(language), language: language))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
        .accessibilityIdentifier(identifier)
    }
}
#endif
