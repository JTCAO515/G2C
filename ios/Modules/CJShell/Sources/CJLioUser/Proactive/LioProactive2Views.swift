import SwiftUI

// MARK: - 5-Color HSR Dynamic Island Preview Surface (S06)

/// Compact + Expanded 5-color China High-Speed Rail boarding strip with WCAG AA contrast badges
/// and native offline countdown rendering (`Text(timerInterval:)`).
public struct LioProactive2HSRIslandPreview: View {
    public let state: LioProactive2HSRLiveActivityState
    public let language: LioLanguage

    public init(state: LioProactive2HSRLiveActivityState, language: LioLanguage) {
        self.state = state
        self.language = language
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(spacing: LioTheme.Spacing.xs) {
                Image(systemName: "tram.fill")
                    .foregroundStyle(LioTheme.porcelain)
                Text(state.primaryTitle)
                    .font(.headline)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: LioTheme.Spacing.xs)
                if let targetEpoch = state.countdownTargetEpoch {
                    let targetDate = Date(timeIntervalSince1970: targetEpoch)
                    let now = Date()
                    if targetDate > now {
                        let urgent = targetDate.timeIntervalSince(now) <= 10 * 60
                        Text(timerInterval: now...targetDate, countsDown: true)
                            .font(.subheadline.monospacedDigit().weight(.bold))
                            .foregroundStyle(urgent ? LioTheme.vermilion : LioTheme.porcelain)
                    } else if !state.countdownLabel.isEmpty {
                        Text(state.countdownLabel)
                            .font(.subheadline.monospacedDigit().weight(.semibold))
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                }
                if let gate = state.gateCode {
                    Text(gate)
                        .font(.subheadline.weight(.semibold))
                        .padding(.horizontal, LioTheme.Spacing.xs)
                        .padding(.vertical, LioTheme.Spacing.xxs)
                        .background(LioTheme.surfaceSunken, in: Capsule())
                        .foregroundStyle(LioTheme.ink)
                }
            }

            if let color = state.platformColor {
                let palette = LioProactive2PlatformBadgePalette.palette(for: color)
                HStack(spacing: LioTheme.Spacing.xs) {
                    Circle()
                        .fill(palette.foregroundColor)
                        .frame(width: 8, height: 8)
                    Text(LioProactive2Localization.platformColorLabel(color).text(language))
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(palette.foregroundColor)
                }
                .padding(.horizontal, LioTheme.Spacing.sm)
                .padding(.vertical, LioTheme.Spacing.xxs)
                .background(palette.backgroundColor, in: Capsule())
            } else {
                Text(LioProactive2Localization.checkOverheadLEDColor.text(language))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }

            if state.manualLaneHint {
                Label(
                    LioProactive2Localization.manualPassportLaneHint.text(language),
                    systemImage: "door.left.hand.open"
                )
                .font(.footnote.weight(.medium))
                .foregroundStyle(LioTheme.vermilion)
                .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(LioTheme.Spacing.sm)
        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
    }
}

// MARK: - One-Tap Proactive Action Card View

public struct LioProactive2ActionCardView: View {
    public let card: LioProactive2ActionCardModel
    public let language: LioLanguage
    public let onPrimaryAction: () -> Void
    public let onDismiss: () -> Void
    public let onMuteKind: () -> Void

    @State private var showOfflineCard = false

    public init(
        card: LioProactive2ActionCardModel,
        language: LioLanguage,
        onPrimaryAction: @escaping () -> Void = {},
        onDismiss: @escaping () -> Void = {},
        onMuteKind: @escaping () -> Void = {}
    ) {
        self.card = card
        self.language = language
        self.onPrimaryAction = onPrimaryAction
        self.onDismiss = onDismiss
        self.onMuteKind = onMuteKind
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                Image(systemName: card.scenario.symbolName)
                    .font(.title3)
                    .foregroundStyle(card.calendarRedFlag ? LioTheme.vermilion : LioTheme.porcelain)
                    .frame(width: 28, height: 28)

                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    Text(card.title)
                        .font(.headline)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(card.body)
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }

                Spacer(minLength: LioTheme.Spacing.xs)

                Menu {
                    Button(LioProactive2Localization.dismissAction.text(language), action: onDismiss)
                    Button(role: .destructive, action: onMuteKind) {
                        Text(LioProactive2Localization.muteKindAction.text(language))
                    }
                } label: {
                    Image(systemName: "ellipsis")
                        .frame(minWidth: 44, minHeight: 44)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
            }

            if !card.trustBadges.isEmpty {
                HStack(spacing: LioTheme.Spacing.xs) {
                    ForEach(card.trustBadges, id: \.self) { badge in
                        Text(badge)
                            .font(.caption.weight(.medium))
                            .padding(.horizontal, LioTheme.Spacing.xs)
                            .padding(.vertical, LioTheme.Spacing.xxs)
                            .background(LioTheme.surfaceSunken, in: Capsule())
                            .foregroundStyle(LioTheme.jade)
                    }
                }
            }

            if let hsr = card.hsrState {
                LioProactive2HSRIslandPreview(state: hsr, language: language)
            }

            if !card.checklistItems.isEmpty {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    ForEach(card.checklistItems, id: \.self) { item in
                        Text(item)
                            .font(.footnote)
                            .foregroundStyle(LioTheme.ink)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }

            if showOfflineCard, let showCard = card.showCard {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(showCard.chineseHeadline)
                        .font(.headline)
                        .foregroundStyle(LioTheme.ink)
                    Text(showCard.chineseBody)
                        .font(.title3.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(showCard.travelerGloss)
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(LioTheme.Spacing.sm)
                .background(LioTheme.paper, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
            }

            if card.suggestInAppDowngrade {
                Text(LioProactive2Localization.downgradePrompt.text(language))
                    .font(.caption)
                    .foregroundStyle(LioTheme.gold)
                    .fixedSize(horizontal: false, vertical: true)
            }

            Button {
                if card.showCard != nil {
                    showOfflineCard.toggle()
                }
                onPrimaryAction()
            } label: {
                Text(card.primaryActionTitle)
                    .font(.subheadline.weight(.semibold))
                    .frame(maxWidth: .infinity, minHeight: 44)
                    .foregroundStyle(LioTheme.onVermilion)
                    .background(LioTheme.vermilion, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
            }
            .buttonStyle(.plain)
        }
        .padding(LioTheme.Spacing.md)
        .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .overlay(
            RoundedRectangle(cornerRadius: LioTheme.Radius.card)
                .strokeBorder(card.calendarRedFlag ? LioTheme.vermilion : LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
        )
    }
}

// MARK: - Proactive 2.0 Hub View (All 10 One-Tap Cards + Offline Banner)

public struct LioProactive2HubView: View {
    public let store: LioProactive2Store

    public init(store: LioProactive2Store) {
        self.store = store
    }

    public var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                if store.offlineCoordinator.usesOfflineSurvival {
                    Label(
                        LioProactive2Localization.offlineSurvivalBanner.text(store.language),
                        systemImage: "wifi.exclamationmark"
                    )
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .padding(LioTheme.Spacing.sm)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                }

                if store.isInQuietHours(at: .now) {
                    Label(
                        LioProactive2Localization.quietHoursActiveBanner.text(store.language),
                        systemImage: "moon.fill"
                    )
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                }

                ForEach(store.cards) { card in
                    LioProactive2ActionCardView(
                        card: card,
                        language: store.language,
                        onDismiss: { store.dismissCard(card.scenario) },
                        onMuteKind: { _ = store.muteKind(card.scenario) }
                    )
                }
            }
            .padding(LioTheme.Spacing.md)
        }
        .background(LioTheme.paper)
        .navigationTitle(LioProactive2Localization.hubTitle.text(store.language))
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
    }
}
