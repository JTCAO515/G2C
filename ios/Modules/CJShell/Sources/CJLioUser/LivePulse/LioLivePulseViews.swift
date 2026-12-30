import SwiftUI

// MARK: - 1-Second Non-Intrusive Prompt Bar (Spec §8.1 & ADR-0020 §4)

/// Compact single-card 1-tap prompt bar with >= 44pt touch targets, AX5 adaptive layout,
/// instant 10-minute undo confirmation, and zero free-text fields or emotional nudges.
public struct LioLivePulsePromptBar: View {
    public let placeID: String
    public let signalType: LioLivePulseSignalType
    public let language: LioLanguage
    public let isMedicalEntity: Bool
    public let isSavedOffline: Bool
    public let onSelect: (LioLivePulseSignalValue) -> Void
    public let onUndo: (() -> Void)?
    public let onDismiss: () -> Void

    @State private var selectedValue: LioLivePulseSignalValue?

    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency

    public init(
        placeID: String,
        signalType: LioLivePulseSignalType,
        language: LioLanguage,
        isMedicalEntity: Bool = false,
        isSavedOffline: Bool = false,
        onSelect: @escaping (LioLivePulseSignalValue) -> Void,
        onUndo: (() -> Void)? = nil,
        onDismiss: @escaping () -> Void
    ) {
        self.placeID = placeID
        self.signalType = signalType
        self.language = language
        self.isMedicalEntity = isMedicalEntity
        self.isSavedOffline = isSavedOffline
        self.onSelect = onSelect
        self.onUndo = onUndo
        self.onDismiss = onDismiss
    }

    public static func confirmationMessage(savedOffline: Bool, language: LioLanguage) -> String {
        savedOffline
            ? LioLivePulseCopy.queuedOfflineNotice(language)
            : LioLivePulseCopy.thanksConfirmation(language)
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            if let _ = selectedValue {
                confirmationRow
            } else {
                headerRow
                chipsRow
            }

            if isMedicalEntity {
                Text(LioLivePulseCopy.medicalEmergencyFootnote(language))
                    .font(.caption2)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.livepulse.medical.footnote")
            }
        }
        .padding(.horizontal, LioTheme.Spacing.sm)
        .padding(.vertical, LioTheme.Spacing.xs)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(cardFill, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                .allowsHitTesting(false)
                .accessibilityHidden(true)
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.livepulse.prompt.\(signalType.rawValue)")
    }

    private var headerRow: some View {
        HStack(alignment: .center, spacing: LioTheme.Spacing.xs) {
            Text(LioLivePulseCopy.promptQuestion(for: signalType, language: language))
                .font(.footnote.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)

            Button(action: onDismiss) {
                Image(systemName: "xmark")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .frame(minWidth: 44, minHeight: 44)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(LioLivePulseCopy.dismissAccessibilityLabel(language))
            .accessibilityIdentifier("lio.livepulse.prompt.dismiss")
        }
    }

    private var chipsRow: some View {
        let layout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: LioTheme.Spacing.xs))
            : AnyLayout(HStackLayout(spacing: LioTheme.Spacing.xs))

        return layout {
            ForEach(signalType.allowedValues, id: \.self) { value in
                Button {
                    selectedValue = value
                    onSelect(value)
                } label: {
                    Text(LioLivePulseCopy.chipLabel(for: value, language: language))
                        .font(.footnote.weight(.medium))
                        .foregroundStyle(LioTheme.ink)
                        .lineLimit(2)
                        .multilineTextAlignment(.center)
                        .padding(.horizontal, LioTheme.Spacing.sm)
                        .frame(minWidth: 44, minHeight: 44)
                        .background(
                            LioTheme.surface,
                            in: Capsule(style: .continuous)
                        )
                        .overlay {
                            Capsule(style: .continuous)
                                .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                        }
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.livepulse.chip.\(value.rawValue)")
            }
        }
    }

    private var confirmationRow: some View {
        HStack(alignment: .center, spacing: LioTheme.Spacing.xs) {
            Image(systemName: "checkmark.circle.fill")
                .foregroundStyle(LioTheme.jade)
            Text(Self.confirmationMessage(savedOffline: isSavedOffline, language: language))
                .font(.footnote.weight(.medium))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)

            if let onUndo {
                Button {
                    selectedValue = nil
                    onUndo()
                } label: {
                    Text(LioLivePulseCopy.undoAction(language))
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.vermilion)
                        .padding(.horizontal, LioTheme.Spacing.xs)
                        .frame(minWidth: 44, minHeight: 44)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.livepulse.prompt.undo")
            }
        }
    }

    private var cardFill: Color {
        reduceTransparency ? LioTheme.surface : LioTheme.surfaceSunken
    }
}

// MARK: - Read-Only AnswerBlock.v2 / PlacePage Badge Row (Max 2 Compact Pills)

/// Read-only overlay badge strip displaying at most 2 non-expired Live Pulse pills per place card.
/// Never modifies locked `AnswerBlock.v2` payloads; hides expired 3-hour queue signals automatically.
public struct LioLivePulseBadgeRow: View {
    public let overlay: LioLivePulsePlaceOverlay
    public let language: LioLanguage
    public let now: Date

    @Environment(\.dynamicTypeSize) private var typeSize

    public init(
        overlay: LioLivePulsePlaceOverlay,
        language: LioLanguage,
        now: Date = Date()
    ) {
        self.overlay = overlay
        self.language = language
        self.now = now
    }

    public var body: some View {
        let active = overlay.activePills(at: now, limit: 2)
        if !active.isEmpty {
            let layout = typeSize.isAccessibilitySize
                ? AnyLayout(VStackLayout(alignment: .leading, spacing: LioTheme.Spacing.xxs))
                : AnyLayout(HStackLayout(spacing: LioTheme.Spacing.xs))

            layout {
                if overlay.verifiedThisWeek {
                    pillChip(
                        icon: "checkmark.seal.fill",
                        text: LioLivePulseCopy.verifiedThisWeek(language),
                        foreground: LioTheme.jade
                    )
                    .accessibilityIdentifier("lio.livepulse.badge.verified_week")
                }

                if let top = active.first {
                    pillChip(
                        icon: symbolName(for: top),
                        text: LioLivePulseCopy.badgePillLabel(for: top.dominantValue, language: language),
                        foreground: toneColor(for: top.tone)
                    )
                    .accessibilityIdentifier("lio.livepulse.badge.\(top.signalType.rawValue)")
                }
            }
            .accessibilityElement(children: .contain)
            .accessibilityIdentifier("lio.livepulse.badge.row")
        }
    }

    private func pillChip(icon: String, text: String, foreground: Color) -> some View {
        HStack(spacing: LioTheme.Spacing.xxs) {
            Image(systemName: icon)
                .font(.caption2.weight(.semibold))
            Text(text)
                .font(.caption.weight(.medium))
                .fixedSize(horizontal: false, vertical: true)
        }
        .foregroundStyle(foreground)
        .padding(.horizontal, LioTheme.Spacing.xs)
        .padding(.vertical, LioTheme.Spacing.xxs)
        .background(LioTheme.surfaceSunken, in: Capsule(style: .continuous))
    }

    private func toneColor(for tone: LioLivePulsePillTone) -> Color {
        switch tone {
        case .positive: LioTheme.jade
        case .neutral: LioTheme.inkSecondary
        case .caution: LioTheme.vermilion
        }
    }

    private func symbolName(for pill: LioLivePulsePill) -> String {
        switch pill.signalType {
        case .venueUnexpectedlyClosed: "exclamationmark.triangle.fill"
        case .queueBand: "clock.fill"
        case .passportGateSmooth: "person.text.rectangle.fill"
        case .foreignCardOK: "creditcard.fill"
        case .englishMenuAvailable: "menucard.fill"
        case .wifiOrSignalDeadZone: "wifi.exclamationmark"
        }
    }
}

// MARK: - Collapsible Active Contribution Strip for PlacePage

public struct LioLivePulsePlaceStrip: View {
    public let placeID: String
    public let category: LioLivePulsePlaceCategory
    public let language: LioLanguage
    public let onSelect: (LioLivePulseSignalType, LioLivePulseSignalValue) -> Void

    @State private var expanded = false

    public init(
        placeID: String,
        category: LioLivePulsePlaceCategory,
        language: LioLanguage,
        onSelect: @escaping (LioLivePulseSignalType, LioLivePulseSignalValue) -> Void
    ) {
        self.placeID = placeID
        self.category = category
        self.language = language
        self.onSelect = onSelect
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Button {
                expanded.toggle()
            } label: {
                HStack(spacing: LioTheme.Spacing.xs) {
                    Image(systemName: "waveform.path.ecg")
                        .foregroundStyle(LioTheme.jade)
                    Text(LioLivePulseCopy.shareCheckButton(language))
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                    Spacer()
                    Image(systemName: expanded ? "chevron.up" : "chevron.down")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                .padding(.horizontal, LioTheme.Spacing.sm)
                .frame(minHeight: 44)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.livepulse.strip.toggle")

            if expanded {
                ForEach(LioLivePulseSignalType.eligibleSignals(for: category), id: \.self) { signal in
                    LioLivePulsePromptBar(
                        placeID: placeID,
                        signalType: signal,
                        language: language,
                        isMedicalEntity: false,
                        onSelect: { value in onSelect(signal, value) },
                        onDismiss: { expanded = false }
                    )
                }

                Text(LioLivePulseCopy.communityNonOfficialFootnote(language))
                    .font(.caption2)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .padding(.horizontal, LioTheme.Spacing.sm)
            }
        }
        .accessibilityIdentifier("lio.livepulse.strip")
    }
}
