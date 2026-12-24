#if os(iOS)
import SwiftUI

// MARK: - Reusable Lightweight AI Disclaimer Banner

/// Lightweight generative AI disclaimer banner designed to mount inside Ask Lio answers
/// and AI planning result pages (App Store Review Guidelines 1.2 & 5.1).
///
/// Uses `LioTheme` semantic tokens calibrated for WCAG AA >= 4.5:1 in both Light and Dark modes,
/// supports Dynamic Type up to AX5 without clipping, and honors Reduce Transparency & Reduce Motion.
public struct LioAIDisclaimerNote: View {
    public let language: LioLanguage
    public var onReport: (() -> Void)?

    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency

    public init(language: LioLanguage, onReport: (() -> Void)? = nil) {
        self.language = language
        self.onReport = onReport
    }

    public var body: some View {
        let layout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: LioTheme.Spacing.xs))
            : AnyLayout(HStackLayout(alignment: .top, spacing: LioTheme.Spacing.xs))

        layout {
            (Text(Image(systemName: "sparkles"))
                + Text(" ")
                + Text(LioAIContentReportCopy.disclaimer(for: language)))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .multilineTextAlignment(.leading)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
                .accessibilityLabel(LioAIContentReportCopy.disclaimer(for: language))

            if let onReport {
                Button(action: onReport) {
                    Text(LioAIContentReportCopy.reportAction(language))
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.vermilion)
                        .multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(.horizontal, LioTheme.Spacing.xs)
                        .frame(minWidth: 44, minHeight: 44, alignment: typeSize.isAccessibilitySize ? .leading : .trailing)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(LioAIContentReportCopy.reportAccessibilityLabel(language))
                .accessibilityIdentifier("lio.ai.disclaimer.report")
            }
        }
        .padding(.horizontal, LioTheme.Spacing.sm)
        .padding(.vertical, LioTheme.Spacing.xs)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(bannerFill, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                .allowsHitTesting(false)
                .accessibilityHidden(true)
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.ai.disclaimer.banner")
    }

    private var bannerFill: Color {
        reduceTransparency ? LioTheme.surface : LioTheme.surfaceSunken
    }
}

// MARK: - Half-Sheet Report Form

/// Half-sheet form allowing travellers to report inaccurate, unsafe, medical/legal overreach,
/// privacy-related, or other issues in a generative AI response.
public struct LioAIContentReportSheet: View {
    public let language: LioLanguage
    public let messageID: String
    public let store: LioAIContentReportStore
    public var appVersion: String = LioAIContentReportPayload.currentAppVersion()
    public var onCompleted: ((LioAIContentReportStore.SubmissionOutcome) -> Void)?

    @State private var selectedReason: LioAIContentReportReason = .inaccurateInfo
    @State private var noteText = ""
    @State private var didTruncateNoteForBytes = false
    @State private var isSubmitting = false
    @State private var activeOutcome: LioAIContentReportStore.SubmissionOutcome?
    @State private var inlineMessage: String?

    private static let noteByteWarningThreshold = 1_600

    @FocusState private var isNoteFocused: Bool
    @Environment(\.dismiss) private var dismiss
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency

    public init(
        language: LioLanguage,
        messageID: String,
        store: LioAIContentReportStore,
        appVersion: String = LioAIContentReportPayload.currentAppVersion(),
        onCompleted: ((LioAIContentReportStore.SubmissionOutcome) -> Void)? = nil
    ) {
        self.language = language
        self.messageID = messageID
        self.store = store
        self.appVersion = appVersion
        self.onCompleted = onCompleted
    }

    private var hasSensitiveDraft: Bool {
        !noteText.isEmpty && LioAIContentReportSanitizer.containsSensitivePattern(noteText)
    }

    private var noteUTF8Bytes: Int {
        noteText.utf8.count
    }

    private var isApproachingByteLimit: Bool {
        noteUTF8Bytes >= Self.noteByteWarningThreshold
    }

    private var surfaceFill: Color {
        reduceTransparency ? LioTheme.surface : LioTheme.surface.opacity(0.96)
    }

    private var backgroundFill: Color {
        LioTheme.paper
    }

    public var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                    if let activeOutcome {
                        outcomeView(for: activeOutcome)
                    } else {
                        formContent
                    }
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .background(backgroundFill.ignoresSafeArea())
            .navigationTitle(LioAIContentReportCopy.sheetTitle(language))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button {
                        dismiss()
                    } label: {
                        Text(activeOutcome == nil
                             ? LioAIContentReportCopy.cancelButton(language)
                             : LioAIContentReportCopy.doneButton(language))
                            .foregroundStyle(LioTheme.vermilion)
                    }
                    .disabled(isSubmitting)
                    .accessibilityIdentifier(activeOutcome == nil ? "lio.ai.report.cancel" : "lio.ai.report.done")
                }
            }
        }
        .background(backgroundFill)
        .tint(LioTheme.vermilion)
        .presentationDetents([.medium, .large])
        .presentationDragIndicator(.visible)
        .interactiveDismissDisabled(isSubmitting)
        .animation(LioTheme.Motion.animation(LioTheme.Motion.change, reduceMotion: reduceMotion), value: activeOutcome)
        .accessibilityIdentifier("lio.ai.report.sheet")
    }

    // MARK: - Form Body

    @ViewBuilder
    private var formContent: some View {
        Text(LioAIContentReportCopy.sheetSubtitle(language))
            .font(.subheadline)
            .foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)

        LioAIDisclaimerNote(language: language)

        if let inlineMessage {
            HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                Image(systemName: "exclamationmark.circle.fill")
                    .foregroundStyle(LioTheme.vermilion)
                    .accessibilityHidden(true)
                Text(inlineMessage)
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(LioTheme.Spacing.sm)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(surfaceFill, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
            .overlay {
                RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                    .stroke(LioTheme.vermilion, lineWidth: LioTheme.outlineWidth)
                    .allowsHitTesting(false)
            }
            .accessibilityIdentifier("lio.ai.report.inline-error")
        }

        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(LioAIContentReportCopy.reasonSectionTitle(language))
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
                .accessibilityAddTraits(.isHeader)
                .fixedSize(horizontal: false, vertical: true)

            ForEach(LioAIContentReportReason.allCases) { reason in
                reasonRow(reason)
            }
        }

        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(LioAIContentReportCopy.noteSectionTitle(language))
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
                .accessibilityAddTraits(.isHeader)
                .fixedSize(horizontal: false, vertical: true)

            TextField(
                LioAIContentReportCopy.notePlaceholder(language),
                text: $noteText,
                axis: .vertical
            )
            .lineLimit(3...6)
            .focused($isNoteFocused)
            .foregroundStyle(LioTheme.ink)
            .padding(LioTheme.Spacing.sm)
            .background(surfaceFill, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
            .overlay {
                RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                    .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                    .allowsHitTesting(false)
            }
            .onChange(of: noteText) { _, value in
                let maxChars = LioAIContentReportSanitizer.maxNoteCharacters
                let maxBytes = LioAIContentReportSanitizer.maxNoteUTF8Bytes
                var clamped = value
                var byteTruncated = false
                if clamped.count > maxChars {
                    clamped = String(clamped.prefix(maxChars))
                }
                while clamped.utf8.count > maxBytes {
                    clamped.removeLast()
                    byteTruncated = true
                }
                if byteTruncated {
                    didTruncateNoteForBytes = true
                } else if clamped.utf8.count < Self.noteByteWarningThreshold {
                    didTruncateNoteForBytes = false
                }
                if clamped != value {
                    noteText = clamped
                }
            }
            .accessibilityIdentifier("lio.ai.report.note")

            let metaLayout = typeSize.isAccessibilitySize
                ? AnyLayout(VStackLayout(alignment: .leading, spacing: LioTheme.Spacing.xxs))
                : AnyLayout(HStackLayout(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.xs))

            metaLayout {
                Text(LioAIContentReportCopy.privacyHint(language))
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, alignment: .leading)

                Text(isApproachingByteLimit
                     ? "\(noteUTF8Bytes)/\(LioAIContentReportSanitizer.maxNoteUTF8Bytes) B"
                     : "\(noteText.count)/\(LioAIContentReportSanitizer.maxNoteCharacters)")
                    .font(.caption.monospacedDigit())
                    .foregroundStyle(isApproachingByteLimit ? LioTheme.vermilion : LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.ai.report.note.count")
            }

            if didTruncateNoteForBytes || isApproachingByteLimit {
                Label(
                    didTruncateNoteForBytes
                        ? LioAIContentReportCopy.noteByteTruncatedHint(language)
                        : LioAIContentReportCopy.noteByteLimitHint(language),
                    systemImage: "exclamationmark.triangle.fill"
                )
                .font(.caption.weight(.semibold))
                .foregroundStyle(LioTheme.vermilion)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.top, LioTheme.Spacing.xxs)
                .accessibilityIdentifier("lio.ai.report.note.byte-warning")
            }

            if hasSensitiveDraft {
                Label(
                    LioAIContentReportCopy.sensitiveDetectedNotice(language),
                    systemImage: "lock.shield.fill"
                )
                .font(.caption.weight(.semibold))
                .foregroundStyle(LioTheme.porcelain)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.top, LioTheme.Spacing.xxs)
                .accessibilityIdentifier("lio.ai.report.pii-notice")
            }
        }

        Button(action: submitReport) {
            HStack(spacing: LioTheme.Spacing.xs) {
                if isSubmitting {
                    ProgressView()
                        .tint(LioTheme.onVermilion)
                }
                Text(isSubmitting
                     ? LioAIContentReportCopy.submittingLabel(language)
                     : LioAIContentReportCopy.submitButton(language))
                    .font(.body.weight(.semibold))
                    .foregroundStyle(LioTheme.onVermilion)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.vertical, LioTheme.Spacing.sm)
            .frame(maxWidth: .infinity, minHeight: 48)
            .background(LioTheme.vermilion, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        }
        .buttonStyle(.plain)
        .disabled(isSubmitting)
        .accessibilityIdentifier("lio.ai.report.submit")
    }

    private func reasonRow(_ reason: LioAIContentReportReason) -> some View {
        let isSelected = selectedReason == reason
        return Button {
            selectedReason = reason
            inlineMessage = nil
        } label: {
            HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                Image(systemName: isSelected ? "largecircle.fill.circle" : "circle")
                    .font(.body)
                    .foregroundStyle(isSelected ? LioTheme.vermilion : LioTheme.inkSecondary)
                    .padding(.top, 2)
                    .accessibilityHidden(true)

                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    Text(reason.title(for: language))
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                        .multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(reason.subtitle(for: language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding(LioTheme.Spacing.sm)
            .frame(maxWidth: .infinity, minHeight: 48, alignment: .leading)
            .background(surfaceFill, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
            .overlay {
                RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                    .stroke(isSelected ? LioTheme.vermilion : LioTheme.hairline, lineWidth: isSelected ? 1.5 : LioTheme.outlineWidth)
                    .allowsHitTesting(false)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(isSelected ? .isSelected : [])
        .accessibilityIdentifier("lio.ai.report.reason.\(reason.rawValue)")
    }

    // MARK: - Outcome / Receipt View

    @ViewBuilder
    private func outcomeView(for outcome: LioAIContentReportStore.SubmissionOutcome) -> some View {
        switch outcome {
        case .submitted(let record):
            statusCard(
                icon: "checkmark.seal.fill",
                iconColor: LioTheme.jade,
                title: LioAIContentReportCopy.receiptTitle(language),
                body: LioAIContentReportCopy.receiptBody(language),
                receiptID: record.receipt?.receiptID ?? record.payload.reportID,
                cardID: "lio.ai.report.confirmation",
                retryRecordID: nil
            )
        case .queuedOffline(let record):
            statusCard(
                icon: "tray.and.arrow.down.fill",
                iconColor: LioTheme.porcelain,
                title: LioAIContentReportCopy.offlineTitle(language),
                body: LioAIContentReportCopy.offlineBody(language),
                receiptID: record.receipt?.receiptID ?? record.payload.reportID,
                cardID: "lio.ai.report.offline-banner",
                retryRecordID: record.id
            )
        case .failedRetryable(let record):
            statusCard(
                icon: "arrow.clockwise.circle.fill",
                iconColor: LioTheme.vermilion,
                title: LioAIContentReportCopy.offlineTitle(language),
                body: LioAIContentReportCopy.failedRetryableBody(language),
                receiptID: record.payload.reportID,
                cardID: "lio.ai.report.offline-banner",
                retryRecordID: record.id
            )
        case .rejected(let record):
            statusCard(
                icon: "exclamationmark.triangle.fill",
                iconColor: LioTheme.vermilion,
                title: LioAIContentReportCopy.sheetTitle(language),
                body: LioAIContentReportCopy.rejectedBody(language),
                receiptID: record.payload.reportID,
                cardID: "lio.ai.report.confirmation",
                retryRecordID: nil
            )
        case .blocked(let error):
            let message = blockedMessage(for: error)
            let isPersistError = error == .persistenceFailed
            statusCard(
                icon: isPersistError ? "exclamationmark.triangle.fill" : "info.circle.fill",
                iconColor: isPersistError ? LioTheme.vermilion : LioTheme.porcelain,
                title: isPersistError
                    ? LioAIContentReportCopy.persistenceFailedTitle(language)
                    : LioAIContentReportCopy.sheetTitle(language),
                body: message,
                receiptID: nil,
                cardID: isPersistError ? "lio.ai.report.persistence-error" : "lio.ai.report.confirmation",
                retryRecordID: nil
            )
        }

        Button {
            dismiss()
        } label: {
            Text(LioAIContentReportCopy.doneButton(language))
                .font(.body.weight(.semibold))
                .foregroundStyle(LioTheme.onVermilion)
                .frame(maxWidth: .infinity, minHeight: 48)
                .background(LioTheme.vermilion, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("lio.ai.report.done.primary")
    }

    private func statusCard(
        icon: String,
        iconColor: Color,
        title: String,
        body: String,
        receiptID: String?,
        cardID: String,
        retryRecordID: String?
    ) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            HStack(alignment: .center, spacing: LioTheme.Spacing.xs) {
                Image(systemName: icon)
                    .font(.title3)
                    .foregroundStyle(iconColor)
                    .accessibilityHidden(true)
                Text(title)
                    .font(.headline)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.isHeader)
            }

            Text(body)
                .font(.subheadline)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)

            if let receiptID {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    Text(LioAIContentReportCopy.receiptIDLabel(language))
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                    Text(verbatim: receiptID)
                        .font(.footnote.monospaced())
                        .foregroundStyle(LioTheme.ink)
                        .textSelection(.enabled)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(LioTheme.Spacing.xs)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
            }

            if let retryRecordID {
                Button {
                    retryReport(id: retryRecordID)
                } label: {
                    HStack(spacing: LioTheme.Spacing.xs) {
                        if isSubmitting {
                            ProgressView()
                                .tint(LioTheme.vermilion)
                        }
                        Text(LioAIContentReportCopy.retryButton(language))
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(LioTheme.vermilion)
                    }
                    .frame(maxWidth: .infinity, minHeight: 44)
                    .overlay {
                        RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                            .stroke(LioTheme.vermilion, lineWidth: LioTheme.outlineWidth)
                    }
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .disabled(isSubmitting)
                .accessibilityIdentifier("lio.ai.report.retry")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(surfaceFill, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                .allowsHitTesting(false)
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier(cardID)
    }

    // MARK: - Actions

    private func submitReport() {
        guard !isSubmitting else { return }
        isNoteFocused = false
        inlineMessage = nil
        isSubmitting = true

        Task { @MainActor in
            let outcome = await store.submit(
                messageID: messageID,
                reason: selectedReason,
                note: noteText,
                language: language,
                appVersion: appVersion
            )
            isSubmitting = false
            switch outcome {
            case .blocked(let error):
                inlineMessage = blockedMessage(for: error)
            default:
                activeOutcome = outcome
                onCompleted?(outcome)
            }
        }
    }

    private func retryReport(id: String) {
        guard !isSubmitting else { return }
        isSubmitting = true
        Task { @MainActor in
            let outcome = await store.retry(reportID: id)
            isSubmitting = false
            activeOutcome = outcome
            onCompleted?(outcome)
        }
    }

    private func blockedMessage(for error: LioAIContentReportError) -> String {
        switch error {
        case .duplicateReport:
            LioAIContentReportCopy.duplicateBody(language)
        case .cooldownActive:
            LioAIContentReportCopy.cooldownBody(language)
        case .invalidMessageID, .invalidTransition:
            LioAIContentReportCopy.invalidMessageBody(language)
        case .persistenceFailed:
            LioAIContentReportCopy.persistenceFailedBody(language)
        case .cancelled:
            LioAIContentReportCopy.cancelledBody(language)
        }
    }
}
#endif
