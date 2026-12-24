#if os(iOS)
import SwiftUI

// MARK: - Semantic Color Mapping

private extension LioRecoveryAccentRole {
    var themeColor: Color {
        switch self {
        case .porcelain: LioTheme.porcelain
        case .gold: LioTheme.gold
        case .jade: LioTheme.jade
        case .vermilion: LioTheme.vermilion
        }
    }
}

private struct LioColdStartIconWell: View {
    let symbol: String
    let tint: Color
    let reduceTransparency: Bool

    var body: some View {
        let wellShape = RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
        Image(systemName: symbol)
            .font(.title3.weight(.semibold))
            .symbolRenderingMode(.hierarchical)
            .foregroundStyle(tint)
            .frame(width: 44, height: 44)
            .background {
                if reduceTransparency {
                    wellShape
                        .fill(LioTheme.surfaceSunken)
                        .overlay {
                            wellShape.strokeBorder(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                        }
                } else {
                    wellShape
                        .fill(LioTheme.surfaceSunken)
                        .overlay {
                            wellShape.strokeBorder(tint.opacity(0.28), lineWidth: 0.75)
                        }
                }
            }
            .accessibilityHidden(true)
    }
}

// MARK: - First-3-Minutes Value Card View

/// Wave U1 elevated value showcase card presented to cold-start overseas travelers
/// before any optional location or notification permission prompt is triggered.
public struct LioColdStartValueCardView: View {
    public let cards: [LioOnboardingValueCard]
    public let language: LioLanguage
    public let onComplete: () -> Void
    public let onSkip: () -> Void

    @State private var currentIndex = 0
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    @Environment(\.lioHaptics) private var haptics

    public init(
        cards: [LioOnboardingValueCard] = LioOnboardingValueDeck.cards,
        language: LioLanguage,
        onComplete: @escaping () -> Void,
        onSkip: @escaping () -> Void
    ) {
        self.cards = cards.isEmpty ? LioOnboardingValueDeck.cards : cards
        self.language = language
        self.onComplete = onComplete
        self.onSkip = onSkip
    }

    private var safeIndex: Int {
        min(max(currentIndex, 0), cards.count - 1)
    }

    private var activeCard: LioOnboardingValueCard {
        cards[safeIndex]
    }

    private var isLastStep: Bool {
        safeIndex >= cards.count - 1
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            HStack(alignment: .center, spacing: LioTheme.Spacing.sm) {
                LioColdStartIconWell(
                    symbol: activeCard.symbol,
                    tint: LioTheme.porcelain,
                    reduceTransparency: reduceTransparency
                )
                Text(verbatim: activeCard.eyebrow(for: language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.porcelain)
                    .padding(.horizontal, LioTheme.Spacing.sm)
                    .padding(.vertical, 6)
                    .background(LioTheme.surfaceSunken, in: Capsule())
                    .overlay {
                        Capsule()
                            .strokeBorder(LioTheme.hairline, lineWidth: reduceTransparency ? 1 : 0.5)
                            .allowsHitTesting(false)
                            .accessibilityHidden(true)
                    }
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
            }

            Text(verbatim: activeCard.title(for: language))
                .font(LioTheme.display(.title3).weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)

            Text(verbatim: activeCard.body(for: language))
                .font(.subheadline)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)

            stepIndicators

            actionControls
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioElevatedCard(cornerRadius: LioTheme.Radius.card)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier(LioColdStartIdentifiers.valueCard)
    }

    private var stepIndicators: some View {
        HStack(spacing: LioTheme.Spacing.xs) {
            ForEach(Array(cards.enumerated()), id: \.element.id) { index, _ in
                let selected = index == safeIndex
                Capsule()
                    .fill(selected ? LioTheme.vermilion : LioTheme.hairline)
                    .frame(width: selected ? 24 : 8, height: 6)
                    .animation(
                        LioTheme.Motion.animation(LioTheme.Motion.change, reduceMotion: reduceMotion),
                        value: safeIndex
                    )
            }
            Spacer(minLength: 0)
            Text(verbatim: "\(safeIndex + 1)/\(cards.count)")
                .font(.caption.weight(.medium))
                .foregroundStyle(LioTheme.inkSecondary)
                .lioNumericStyle(value: safeIndex)
        }
        .accessibilityHidden(true)
    }

    @ViewBuilder
    private var actionControls: some View {
        let primaryButton = Button {
            if isLastStep {
                haptics.play(.success)
                onComplete()
            } else {
                haptics.play(.selection)
                let nextIndex = safeIndex + 1
                if let animation = LioTheme.Motion.animation(LioTheme.Motion.change, reduceMotion: reduceMotion) {
                    withAnimation(animation) { currentIndex = nextIndex }
                } else {
                    currentIndex = nextIndex
                }
            }
        } label: {
            Text(verbatim: activeCard.primaryActionTitle(for: language, isLast: isLastStep))
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.onVermilion)
                .multilineTextAlignment(.center)
                .frame(maxWidth: .infinity, minHeight: 44)
                .padding(.horizontal, LioTheme.Spacing.md)
                .background(LioTheme.vermilion, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
        }
        .buttonStyle(LioPressableCardStyle(haptic: .lightTap))
        .accessibilityIdentifier(LioColdStartIdentifiers.valueContinue)

        let skipButton = Button {
            onSkip()
        } label: {
            Text(verbatim: activeCard.skipActionTitle(for: language))
                .font(.subheadline.weight(.medium))
                .foregroundStyle(LioTheme.ink)
                .multilineTextAlignment(.center)
                .frame(maxWidth: dynamicTypeSize.isAccessibilitySize ? .infinity : nil, minHeight: 44)
                .padding(.horizontal, LioTheme.Spacing.md)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                .overlay {
                    RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                        .strokeBorder(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                        .allowsHitTesting(false)
                        .accessibilityHidden(true)
                }
        }
        .buttonStyle(LioPressableCardStyle(haptic: .lightTap))
        .accessibilityIdentifier(LioColdStartIdentifiers.valueSkip)

        if dynamicTypeSize.isAccessibilitySize {
            VStack(spacing: LioTheme.Spacing.xs) {
                primaryButton
                skipButton
            }
        } else {
            HStack(spacing: LioTheme.Spacing.xs) {
                skipButton
                primaryButton
            }
        }
    }
}

// MARK: - Contextual Permission Pre-Prompt View

/// Pre-explanation card shown strictly before invoking the native iOS location or notification dialog.
public struct LioPermissionPrePromptView: View {
    public let copy: LioPermissionPrePromptCopy
    public let language: LioLanguage
    public let onAllow: () -> Void
    public let onNotNow: () -> Void

    @Environment(\.dynamicTypeSize) private var dynamicTypeSize
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    @Environment(\.lioHaptics) private var haptics

    public init(
        copy: LioPermissionPrePromptCopy,
        language: LioLanguage,
        onAllow: @escaping () -> Void,
        onNotNow: @escaping () -> Void
    ) {
        self.copy = copy
        self.language = language
        self.onAllow = onAllow
        self.onNotNow = onNotNow
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                LioColdStartIconWell(
                    symbol: copy.symbol,
                    tint: LioTheme.jade,
                    reduceTransparency: reduceTransparency
                )
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    Text(verbatim: copy.title(for: language))
                        .font(.headline)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(verbatim: copy.reason(for: language))
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }

            Text(verbatim: copy.privacyNote(for: language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)

            if dynamicTypeSize.isAccessibilitySize {
                VStack(spacing: LioTheme.Spacing.xs) {
                    allowButton
                    notNowButton
                }
            } else {
                HStack(spacing: LioTheme.Spacing.xs) {
                    notNowButton
                    allowButton
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioElevatedCard(cornerRadius: LioTheme.Radius.card)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier(LioColdStartIdentifiers.permissionPrePrompt)
    }

    private var allowButton: some View {
        Button {
            haptics.play(.success)
            onAllow()
        } label: {
            Text(verbatim: copy.allowTitle(for: language))
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.onVermilion)
                .multilineTextAlignment(.center)
                .frame(maxWidth: .infinity, minHeight: 44)
                .padding(.horizontal, LioTheme.Spacing.md)
                .background(LioTheme.vermilion, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
        }
        .buttonStyle(LioPressableCardStyle(haptic: .lightTap))
        .accessibilityIdentifier(LioColdStartIdentifiers.permissionAllow)
    }

    private var notNowButton: some View {
        Button {
            onNotNow()
        } label: {
            Text(verbatim: copy.notNowTitle(for: language))
                .font(.subheadline.weight(.medium))
                .foregroundStyle(LioTheme.ink)
                .multilineTextAlignment(.center)
                .frame(maxWidth: dynamicTypeSize.isAccessibilitySize ? .infinity : nil, minHeight: 44)
                .padding(.horizontal, LioTheme.Spacing.md)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                .overlay {
                    RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                        .strokeBorder(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                        .allowsHitTesting(false)
                        .accessibilityHidden(true)
                }
        }
        .buttonStyle(LioPressableCardStyle(haptic: .lightTap))
        .accessibilityIdentifier(LioColdStartIdentifiers.permissionNotNow)
    }
}

// MARK: - Recoverable Empty / Error State View

/// Friendly, recoverable empty state for offline, rate-limited, quota-exhausted,
/// degraded, and paused guide states. Keeps core offline trust tools one tap away.
public struct LioColdStartRecoveryView: View {
    public let state: LioRecoveryState
    public let language: LioLanguage
    public let onRetry: () -> Void
    public let onSelectOfflineTool: (LioOfflineFallbackTool) -> Void

    @State private var remainingSeconds = 0
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency

    public init(
        state: LioRecoveryState,
        language: LioLanguage,
        onRetry: @escaping () -> Void,
        onSelectOfflineTool: @escaping (LioOfflineFallbackTool) -> Void
    ) {
        self.state = state
        self.language = language
        self.onRetry = onRetry
        self.onSelectOfflineTool = onSelectOfflineTool
        _remainingSeconds = State(initialValue: state.descriptor(for: language).initialCountdownSeconds)
    }

    private var descriptor: LioRecoveryDescriptor {
        state.descriptor(for: language)
    }

    private var retryAllowed: Bool {
        descriptor.retryAllowed(remainingSeconds: remainingSeconds)
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            headerSection

            Text(verbatim: descriptor.title(for: language))
                .font(LioTheme.display(.title3).weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)

            Text(verbatim: descriptor.message(for: language))
                .font(.subheadline)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)

            retryButton

            Divider()
                .overlay(LioTheme.hairline)

            offlineToolsSection
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioElevatedCard(cornerRadius: LioTheme.Radius.card)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier(LioColdStartIdentifiers.recoveryCard)
        .task(id: state) {
            await runCountdownIfNeeded()
        }
    }

    private var headerSection: some View {
        let tint = descriptor.accentRole.themeColor
        return HStack(alignment: .center, spacing: LioTheme.Spacing.sm) {
            LioColdStartIconWell(
                symbol: descriptor.symbol,
                tint: tint,
                reduceTransparency: reduceTransparency
            )
            Text(verbatim: descriptor.badge(for: language))
                .font(.caption.weight(.semibold))
                .foregroundStyle(tint)
                .padding(.horizontal, LioTheme.Spacing.sm)
                .padding(.vertical, 6)
                .background(LioTheme.surfaceSunken, in: Capsule())
                .overlay {
                    Capsule()
                        .strokeBorder(
                            reduceTransparency ? LioTheme.hairline : tint.opacity(0.28),
                            lineWidth: reduceTransparency ? 1 : 0.5
                        )
                        .allowsHitTesting(false)
                        .accessibilityHidden(true)
                }
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
        }
    }

    private var retryButton: some View {
        let buttonShape = RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
        return Button {
            guard retryAllowed else { return }
            onRetry()
        } label: {
            HStack(spacing: LioTheme.Spacing.xs) {
                Image(systemName: retryAllowed ? "arrow.clockwise" : "hourglass")
                    .font(.subheadline.weight(.semibold))
                    .accessibilityHidden(true)
                Text(verbatim: descriptor.retryTitle(for: language, remainingSeconds: remainingSeconds))
                    .font(.subheadline.weight(.semibold))
                    .lioNumericStyle(value: remainingSeconds, countsDown: true)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .foregroundStyle(retryAllowed ? LioTheme.onVermilion : LioTheme.ink)
            .frame(maxWidth: .infinity, minHeight: 44)
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.vertical, 6)
            .background(retryAllowed ? LioTheme.vermilion : LioTheme.surfaceSunken, in: buttonShape)
            .overlay {
                if !retryAllowed {
                    buttonShape
                        .strokeBorder(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                        .allowsHitTesting(false)
                        .accessibilityHidden(true)
                }
            }
        }
        .buttonStyle(LioPressableCardStyle(haptic: .lightTap))
        .disabled(!retryAllowed)
        .accessibilityIdentifier(LioColdStartIdentifiers.recoveryRetry)
    }

    private var offlineToolsSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(verbatim: descriptor.offlineSectionTitle(for: language))
                .font(.footnote.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)

            ForEach(descriptor.recommendedOfflineTools) { tool in
                offlineToolRow(tool)
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier(LioColdStartIdentifiers.recoveryOfflineTools)
    }

    @ViewBuilder
    private func offlineToolRow(_ tool: LioOfflineFallbackTool) -> some View {
        let content = Group {
            if dynamicTypeSize.isAccessibilitySize {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Image(systemName: tool.symbol)
                        .font(.body.weight(.semibold))
                        .foregroundStyle(LioTheme.porcelain)
                        .accessibilityHidden(true)
                    Text(verbatim: tool.title(for: language))
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(verbatim: tool.subtitle(for: language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            } else {
                HStack(alignment: .center, spacing: LioTheme.Spacing.sm) {
                    Image(systemName: tool.symbol)
                        .font(.body.weight(.semibold))
                        .foregroundStyle(LioTheme.porcelain)
                        .frame(width: 28, alignment: .center)
                        .accessibilityHidden(true)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(verbatim: tool.title(for: language))
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(LioTheme.ink)
                            .fixedSize(horizontal: false, vertical: true)
                        Text(verbatim: tool.subtitle(for: language))
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    Spacer(minLength: 0)
                    Image(systemName: "chevron.right")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityHidden(true)
                }
            }
        }

        Button {
            onSelectOfflineTool(tool)
        } label: {
            content
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                .padding(.horizontal, LioTheme.Spacing.sm)
                .padding(.vertical, LioTheme.Spacing.xs)
                .lioElevatedCard(cornerRadius: LioTheme.Radius.small)
        }
        .buttonStyle(LioPressableCardStyle(haptic: .lightTap))
        .accessibilityIdentifier(LioColdStartIdentifiers.offlineTool(tool))
    }

    private func runCountdownIfNeeded() async {
        let initial = state.descriptor(for: language).initialCountdownSeconds
        if let animation = LioTheme.Motion.animation(LioTheme.Motion.micro, reduceMotion: reduceMotion) {
            withAnimation(animation) { remainingSeconds = initial }
        } else {
            remainingSeconds = initial
        }
        guard initial > 0 else { return }
        while remainingSeconds > 0 {
            try? await Task.sleep(for: .seconds(1))
            guard !Task.isCancelled else { return }
            let next = max(0, remainingSeconds - 1)
            if let animation = LioTheme.Motion.animation(LioTheme.Motion.micro, reduceMotion: reduceMotion) {
                withAnimation(animation) { remainingSeconds = next }
            } else {
                remainingSeconds = next
            }
        }
    }
}
#endif
