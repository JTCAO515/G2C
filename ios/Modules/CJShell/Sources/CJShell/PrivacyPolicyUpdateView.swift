#if os(iOS)
import CJLioUser
import SwiftUI

private struct PrivacyPolicyVersionStoreKey: EnvironmentKey {
    static let defaultValue: PrivacyPolicyVersionStore? = nil
}

private struct PrivacyPolicyAccountKeyEnvironmentKey: EnvironmentKey {
    static let defaultValue: String? = nil
}

public extension EnvironmentValues {
    /// Account-scoped privacy policy version store (#2947).
    var privacyPolicyVersionStore: PrivacyPolicyVersionStore? {
        get { self[PrivacyPolicyVersionStoreKey.self] }
        set { self[PrivacyPolicyVersionStoreKey.self] = newValue }
    }

    /// Raw account scope key matching the signed-in session (`nil` while signed out).
    var privacyPolicyAccountKey: String? {
        get { self[PrivacyPolicyAccountKeyEnvironmentKey.self] }
        set { self[PrivacyPolicyAccountKeyEnvironmentKey.self] = newValue }
    }
}

/// Top banner shown when the active privacy policy release is a major change or requires reconsent
/// and has not yet been handled for the current account (#2947).
public struct PrivacyPolicyUpdateBanner: View {
    let language: ShellLanguage
    let store: PrivacyPolicyVersionStore
    let accountKey: String?
    let onReview: () -> Void
    @State private var saveFailed = false

    public init(language: ShellLanguage,
                store: PrivacyPolicyVersionStore,
                accountKey: String?,
                onReview: @escaping () -> Void) {
        self.language = language
        self.store = store
        self.accountKey = accountKey
        self.onReview = onReview
    }

    public var body: some View {
        let release = store.policy.activeRelease
        if store.shouldPresentUpdate(for: accountKey) {
            HStack(spacing: LioTheme.Spacing.xs) {
                Image(systemName: "hand.raised")
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.vermilion)
                    .accessibilityHidden(true)
                Button(action: onReview) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(PrivacyPolicyVersionCopy.bannerTitle(language, release: release))
                            .font(.footnote.weight(.semibold))
                            .foregroundStyle(LioTheme.ink)
                            .fixedSize(horizontal: false, vertical: true)
                        Text(PrivacyPolicyVersionCopy.bannerAction(language))
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(LioTheme.vermilion)
                    }
                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.privacy.policy-update.banner")

                if !release.requiresReconsent {
                    Button {
                        if !store.recordAcknowledged(for: accountKey) { saveFailed = true }
                    } label: {
                        Image(systemName: "xmark")
                            .font(.footnote.weight(.semibold))
                            .foregroundStyle(LioTheme.inkSecondary)
                            .frame(width: 44, height: 44)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(PrivacyPolicyVersionCopy.dismissBanner(language))
                    .accessibilityIdentifier("lio.privacy.policy-update.dismiss")
                }
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.vertical, LioTheme.Spacing.xxs)
            .background(LioTheme.surface)
            .overlay(alignment: .bottom) {
                Rectangle()
                    .fill(LioTheme.hairline)
                    .frame(height: LioTheme.outlineWidth)
                    .allowsHitTesting(false)
            }
            .alert(PrivacyPolicyVersionCopy.saveFailed(language), isPresented: $saveFailed) {
                Button(PrivacyPolicyVersionCopy.ok(language), role: .cancel) {}
            }
        }
    }
}

/// Sheet presenting a major privacy policy update with a direct link to the matching privacy summary
/// and either an acknowledgement action or explicit Agree / Decline reconsent choices (#2947).
public struct PrivacyPolicyUpdateSheet: View {
    let language: ShellLanguage
    let store: PrivacyPolicyVersionStore
    let accountKey: String?
    let onFinish: () -> Void
    @State private var saveFailed = false

    public init(language: ShellLanguage,
                store: PrivacyPolicyVersionStore,
                accountKey: String?,
                onFinish: @escaping () -> Void) {
        self.language = language
        self.store = store
        self.accountKey = accountKey
        self.onFinish = onFinish
    }

    public var body: some View {
        let release = store.policy.activeRelease
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        Image(systemName: "hand.raised.circle")
                            .font(.title2)
                            .foregroundStyle(LioTheme.vermilion)
                            .accessibilityHidden(true)
                        Text(PrivacyPolicyVersionCopy.sheetTitle(language))
                            .font(.title3.weight(.semibold))
                            .foregroundStyle(LioTheme.ink)
                            .fixedSize(horizontal: false, vertical: true)
                            .accessibilityAddTraits(.isHeader)
                            .accessibilityIdentifier("lio.privacy.policy-update.title")
                        Text(PrivacyPolicyVersionCopy.effectiveDateLine(language, date: release.effectiveDate))
                            .font(.footnote.weight(.semibold))
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                            .accessibilityIdentifier("lio.privacy.policy-update.effective-date")
                    }

                    Text(PrivacyPolicyVersionCopy.sheetMessage(language, release: release))
                        .font(.body)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.privacy.policy-update.message")

                    if release.requiresReconsent {
                        Text(PrivacyPolicyVersionCopy.reconsentRequiredNote(language))
                            .font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                            .accessibilityIdentifier("lio.privacy.policy-update.reconsent-note")
                    }

                    NavigationLink {
                        PrivacyNoticeView(language: language, showsSupportLink: false, lioStyled: true, release: release)
                    } label: {
                        HStack(spacing: LioTheme.Spacing.sm) {
                            Image(systemName: "doc.text")
                                .foregroundStyle(LioTheme.porcelain)
                                .accessibilityHidden(true)
                            Text(PrivacyPolicyVersionCopy.openSummary(language))
                                .font(.body.weight(.semibold))
                                .foregroundStyle(LioTheme.porcelain)
                                .multilineTextAlignment(.leading)
                                .frame(maxWidth: .infinity, alignment: .leading)
                            Image(systemName: "chevron.forward")
                                .font(.footnote.weight(.semibold))
                                .foregroundStyle(LioTheme.inkSecondary)
                                .accessibilityHidden(true)
                        }
                        .padding(LioTheme.Spacing.md)
                        .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                        .overlay {
                            RoundedRectangle(cornerRadius: LioTheme.Radius.card)
                                .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                                .allowsHitTesting(false)
                        }
                        .frame(minHeight: 44)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.privacy.policy-update.summary")

                    VStack(spacing: LioTheme.Spacing.xs) {
                        if release.requiresReconsent {
                            equalChoiceButton(PrivacyPolicyVersionCopy.accept(language),
                                              id: "lio.privacy.policy-update.accept") {
                                if store.recordDecision(.accepted, for: accountKey) { onFinish() }
                                else { saveFailed = true }
                            }
                            equalChoiceButton(PrivacyPolicyVersionCopy.decline(language),
                                              id: "lio.privacy.policy-update.decline") {
                                if store.recordDecision(.declined, for: accountKey) { onFinish() }
                                else { saveFailed = true }
                            }
                        } else {
                            Button {
                                if store.recordAcknowledged(for: accountKey) { onFinish() }
                                else { saveFailed = true }
                            } label: {
                                Text(PrivacyPolicyVersionCopy.acknowledge(language))
                                    .font(.body.weight(.semibold))
                                    .foregroundStyle(LioTheme.onVermilion)
                                    .frame(maxWidth: .infinity, minHeight: 48)
                                    .background(LioTheme.vermilion, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                                    .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)
                            .accessibilityIdentifier("lio.privacy.policy-update.acknowledge")
                        }
                    }
                    .padding(.top, LioTheme.Spacing.xs)
                }
                .padding(LioTheme.Spacing.md)
            }
            .lioPageCanvas()
            .lioNavigationBarBackground()
            .navigationTitle(PrivacyPolicyVersionCopy.sheetTitle(language))
            .navigationBarTitleDisplayMode(.inline)
        }
        .interactiveDismissDisabled(release.requiresReconsent)
        .tint(LioTheme.vermilion)
        .alert(PrivacyPolicyVersionCopy.saveFailed(language), isPresented: $saveFailed) {
            Button(PrivacyPolicyVersionCopy.ok(language), role: .cancel) {}
        }
        .accessibilityIdentifier("lio.privacy.policy-update.sheet")
    }

    /// Presents Agree and Decline with equal visual weight so neither reads as coerced.
    private func equalChoiceButton(_ title: String, id: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(title)
                .font(.body.weight(.semibold))
                .foregroundStyle(LioTheme.vermilion)
                .multilineTextAlignment(.center)
                .frame(maxWidth: .infinity, minHeight: 48)
                .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                .overlay {
                    RoundedRectangle(cornerRadius: LioTheme.Radius.card)
                        .stroke(LioTheme.vermilion, lineWidth: LioTheme.outlineWidth)
                        .allowsHitTesting(false)
                }
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier(id)
    }
}

/// View modifier presenting `PrivacyPolicyUpdateSheet` once automatically for an account when a major
/// change or reconsent-required release has not yet been decided (#2947).
public struct PrivacyPolicyUpdateHost: ViewModifier {
    let language: ShellLanguage
    let store: PrivacyPolicyVersionStore
    let accountKey: String?
    let visible: Bool
    @Binding var isPresented: Bool
    @State private var autoPresentedKey: String?

    public init(language: ShellLanguage,
                store: PrivacyPolicyVersionStore,
                accountKey: String?,
                visible: Bool,
                isPresented: Binding<Bool>) {
        self.language = language
        self.store = store
        self.accountKey = accountKey
        self.visible = visible
        self._isPresented = isPresented
    }

    private var presentationIdentity: String {
        "\(PrivacyPolicyVersionPolicy.hashedAccountScope(for: accountKey))|\(store.policy.activeRelease.version)|\(store.policy.activeRelease.requiresReconsent)"
    }

    public func body(content: Content) -> some View {
        let shouldPrompt = visible && store.shouldPresentUpdate(for: accountKey)
        content
            .onChange(of: shouldPrompt, initial: true) { _, active in
                guard active else {
                    isPresented = false
                    return
                }
                let identity = presentationIdentity
                if autoPresentedKey != identity {
                    autoPresentedKey = identity
                    isPresented = true
                }
            }
            .onChange(of: presentationIdentity) { _, identity in
                guard shouldPrompt else {
                    isPresented = false
                    return
                }
                if autoPresentedKey != identity {
                    autoPresentedKey = identity
                    isPresented = true
                }
            }
            .sheet(isPresented: $isPresented) {
                PrivacyPolicyUpdateSheet(language: language, store: store, accountKey: accountKey) {
                    isPresented = false
                }
            }
    }
}
#endif
