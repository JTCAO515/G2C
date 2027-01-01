#if os(iOS)
import SwiftUI

/// Me → Privacy (#1747): AI processing, on or off. Turning it off says what stops and that sent requests cannot be
/// recalled; turning it back on confirms the recipient and place once.
struct LioPrivacyView: View {
    let language: LioLanguage
    let consent: LioConsent
    @State private var confirmingOff = false
    @State private var confirmingOn = false
    @State private var couldNotSave = false
    @State private var couldNotSaveMemory = false
    @Environment(\.lioConsentSessionIsCurrent) private var sessionIsCurrent
    @Environment(\.lioChatReviewConsent) private var chatReview

    var body: some View {
        List {
            Section {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(LioConsentCopy.aiTitle(language)).font(.headline).foregroundStyle(LioTheme.ink)
                    Text(consent.aiProcessing ? LioConsentCopy.aiOnDetail(language, region: consent.activeRegion) : LioConsentCopy.aiOffDetail(language))
                        .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.privacy.ai-detail")
                    Button {
                        if consent.aiProcessing { confirmingOff = true } else { confirmingOn = true }
                    } label: {
                        Text(consent.aiProcessing ? LioConsentCopy.turnOff(language) : LioConsentCopy.turnOn(language))
                            .font(.body.weight(.semibold))
                            .foregroundStyle(LioTheme.vermilion)
                            .frame(minHeight: 44, alignment: .leading)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.privacy.ai-toggle")
                }
                .padding(.vertical, 4)
            }
            .lioRow()
            if LioMemoryConsentFeature.enabledInBuild { memorySection }
            if let chatReview { LioChatReviewSection(language: language, consent: chatReview) }
        }
        .lioPage()
        .navigationTitle(LioConsentCopy.privacyTitle(language))
        .navigationBarTitleDisplayMode(.inline)
        .alert(LioConsentCopy.turnOffConfirm(language, region: consent.activeRegion), isPresented: $confirmingOff) {
            Button(LioConsentCopy.turnOff(language), role: .destructive) { change(to: false) }
            Button(LioConsentCopy.cancel(language), role: .cancel) {}
        }
        .alert(LioConsentCopy.turnOnConfirm(language, region: consent.activeRegion), isPresented: $confirmingOn) {
            Button(LioConsentCopy.turnOn(language)) { change(to: true) }
            Button(LioConsentCopy.cancel(language), role: .cancel) {}
        }
        .alert(language.text("Could not save your choice. Try again.", "没能保存你的选择，请再试一次。"), isPresented: $couldNotSave) {
            Button(language.text("OK", "好")) {}
        }
        .alert(LioMemoryConsentCopy.settingFailed(language), isPresented: $couldNotSaveMemory) {
            Button(language.text("OK", "好")) {}
        }
    }

    private func change(to on: Bool) {
        if !consent.setAIProcessing(on, isCurrent: sessionIsCurrent) { couldNotSave = true }
    }

    /// #1999: whether Lio may offer to remember preferences. Turning it off needs no confirmation (withdrawing is never
    /// harder than agreeing): suggestions stop showing at once, and the choice follows to the server.
    private var memorySection: some View {
        let on = consent.memoryChoice == .granted
        return Section {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Text(LioMemoryConsentCopy.settingTitle(language)).font(.headline).foregroundStyle(LioTheme.ink)
                Text(on ? LioMemoryConsentCopy.settingOnDetail(language) : LioMemoryConsentCopy.settingOffDetail(language))
                    .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.privacy.memory-detail")
                if consent.memoryUnsynced != nil {
                    Text(LioMemoryConsentCopy.syncing(language))
                        .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.privacy.memory-syncing")
                }
                Button {
                    if !consent.setMemory(!on, isCurrent: sessionIsCurrent) { couldNotSaveMemory = true }
                } label: {
                    Text(on ? LioMemoryConsentCopy.turnOff(language) : LioMemoryConsentCopy.turnOn(language))
                        .font(.body.weight(.semibold))
                        .foregroundStyle(LioTheme.vermilion)
                        .frame(minHeight: 44, alignment: .leading)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.privacy.memory-toggle")
            }
            .padding(.vertical, 4)
        }
        .lioRow()
    }
}

/// What a stopped AI feature shows (#1747).
struct LioAIOffNotice: View {
    let language: LioLanguage
    @Environment(\.lioPrivacyPaths) private var privacyPaths

    var body: some View {
        HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
            Image(systemName: "sparkles").foregroundStyle(LioTheme.inkSecondary).accessibilityHidden(true)
            Text(LioConsentCopy.aiOff(language, paths: privacyPaths))
                .font(.subheadline)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("lio.consent.ai-off")
    }
}
#endif
