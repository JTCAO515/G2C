#if os(iOS)
import SwiftUI
import UIKit

/// What a tap on design A's welcome page asks for. The page itself never signs in: LioInvitationView decides, so
/// the consent step, "coming soon" and the formal actions stay in one place.
enum LioSignInARequest: Equatable {
    case channel(LioSignInChannel)
    case password(email: String, password: String)
    /// Register / reset start from the email typed on this page, if any.
    case register(email: String)
    case reset(email: String)
}

/// Design A's first screen (SPEC §1–§6): photo wall, floating Lio, glass fields and buttons.
struct LioSignInAWelcome: View {
    let language: LioLanguage
    let notice: String?
    /// nil: formal sign-in is off, so every method only says "coming soon" (#1891 behaviour).
    let formalOn: Bool
    /// Apple / Google buttons to show.
    let channels: [LioSignInChannel]
    /// The email + password group (fields, helper row, Sign in); hidden when the server does not list `password`.
    let showsPassword: Bool
    var busy = false
    var selectLanguage: ((LioLanguage) -> Void)?
    let onInvite: () -> Void
    let onRequest: (LioSignInARequest) -> Void
    /// Told when the email or password changes, so the host can drop a sign-in error that no longer applies.
    var onEdit: () -> Void = {}
    let settings: AnyView

    @State private var email = ""
    @State private var password = ""
    @State private var emailFocused = false
    @State private var passwordFocused = false
    @State private var face = LioSignInAFaceModel()
    @State private var comingSoon: String?
    @State private var localFailure: LioFormalFailure?
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.signInBackdropHosted) private var backdropHosted

    var body: some View {
        GeometryReader { proxy in
            let screenHeight = proxy.size.height + proxy.safeAreaInsets.top + proxy.safeAreaInsets.bottom
            ScrollView {
                VStack(spacing: 0) {
                    if typeSize.isAccessibilitySize {
                        topBar.padding(.top, proxy.safeAreaInsets.top + 4)
                    }
                    brand(screenHeight: screenHeight)
                        .padding(.top, typeSize.isAccessibilitySize ? 8
                                 : (screenHeight <= LioSignInAMetrics.smallScreen ? LioSignInAMetrics.avatarTopSmall
                                                                                  : LioSignInAMetrics.avatarTop))
                    Spacer(minLength: 24)
                    controls
                    Group {
                        if LioAppStoreReleaseFeature.showsBetaChrome() {
                            invite
                        }
                        legal
                            .padding(.top, 6)
                            .padding(.bottom, 30)
                    }
                    .lioSignInEntrance(.legal)
                }
                .padding(.horizontal, LioSignInAMetrics.side)
                .frame(maxWidth: 480)
                .frame(maxWidth: .infinity, minHeight: screenHeight)
            }
            .scrollBounceBehavior(.basedOnSize)
            .scrollDismissesKeyboard(.interactively)
            .ignoresSafeArea(.container, edges: .vertical)
            .overlay(alignment: .topLeading) {
                // Top leading: the SOS button floats at the top trailing corner of the signed-out root.
                if !typeSize.isAccessibilitySize {
                    topBar.padding(.leading, 16).padding(.top, 4)
                }
            }
        }
        .background { if !backdropHosted { LioSignInABackdrop() } }
        // The same in light and dark mode (SPEC §1): materials, menus and the keyboard draw dark.
        .environment(\.colorScheme, .dark)
        .toolbar(.hidden, for: .navigationBar)
        .onChange(of: passwordFocused) { _, now in face.privacy = now }
        .onChange(of: email) { _, _ in localFailure = nil; onEdit() }
        .onChange(of: password) { _, now in localFailure = nil; if !now.isEmpty { onEdit() } }
        .alert(LioSignInACopy.comingSoonTitle(language),
               isPresented: Binding(get: { comingSoon != nil }, set: { if !$0 { comingSoon = nil } }),
               presenting: comingSoon) { _ in
            Button(LioSignInACopy.useInviteCode(language)) { onInvite() }
                .accessibilityIdentifier("lio.signin.soon.invite")
            Button(LioSignInACopy.ok(language), role: .cancel) {}
        } message: { text in
            Text(text)
        }
    }

    // MARK: Top bar

    private var topBar: some View {
        HStack(spacing: 8) {
            languagePill
            Spacer(minLength: 0)
        }
        .lioSignInEntranceLanguage()
    }

    @ViewBuilder private var languagePill: some View {
        if let selectLanguage {
            LioSignInALanguagePill(language: language, select: selectLanguage)
        } else {
            settings
                .padding(.horizontal, 14)
                .lioSignInAPillGlass()
        }
    }

    // MARK: Brand

    private func brand(screenHeight: CGFloat) -> some View {
        let size: CGFloat = typeSize.isAccessibilitySize ? LioSignInAMetrics.avatarCompact
            : (screenHeight <= LioSignInAMetrics.smallScreen ? LioSignInAMetrics.avatarSmall : LioSignInAMetrics.avatar)
        return VStack(spacing: 0) {
            LioSignInAAvatar(size: size, model: face)
                .lioSignInEntranceAvatar()
            VStack(spacing: 6) {
                LioSignInAWordmark()
                    .padding(.top, 2)
                Text(LioSignInACopy.tagline(language))
                    .lioSignInAFont(15, relativeTo: .subheadline)
                    .foregroundStyle(LioSignInAPalette.white(LioSignInAColors.tagline))
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.isHeader)
                    .accessibilityIdentifier("lio.signin.heading")
                    .lioSignInAProbe(face, reduceMotion: reduceMotion)
            }
            .background(LioSignInABrandHalo())
            .lioSignInEntrance(.brand)
        }
    }

    // MARK: Controls

    private var controls: some View {
        VStack(spacing: LioSignInAMetrics.spacing) {
            if let message = localFailure?.message(language) ?? notice {
                LioSignInAMessage(text: message, identifier: "lio.signin.status")
            }
            if showsPassword {
                Group {
                    LioSignInAEmailField(language: language, text: $email, focused: $emailFocused) {
                        passwordFocused = true
                    }
                    .lioSignInEntranceFocus()
                    LioSignInAPasswordField(language: language, text: $password, focused: $passwordFocused,
                                            onSubmit: submitPassword)
                    helperRow
                    LioSignInAPrimary(title: LioSignInACopy.signIn(language), busy: busy,
                                      busyTitle: LioSignInABusy.title(language),
                                      identifier: "lio.signin.a.submit", action: submitPassword)
                }
                .lioSignInEntrance(.fields)
            }
            if !channels.isEmpty {
                Group {
                    if showsPassword { divider }
                    VStack(spacing: 10) {
                        ForEach(channels.filter { $0 != .email }) { channel in
                            providerButton(channel)
                        }
                    }
                    .frame(maxWidth: .infinity)
                }
                .lioSignInEntrance(.social)
            }
        }
        .disabled(busy)
    }

    private var helperRow: some View {
        // Chosen by text size, not ViewThatFits: the accessibility audit measured the hidden copy ViewThatFits keeps.
        Group {
            if typeSize.isAccessibilitySize {
                VStack(alignment: .leading, spacing: 0) { forgot; register }
            } else {
                HStack(spacing: 8) { forgot; Spacer(minLength: 8); register }
            }
        }
        .padding(.horizontal, 4)
        .padding(.vertical, -10)
    }

    private var forgot: some View {
        Button { ask(.reset(email: email)) } label: {
            // Font on the text itself, as on the other links: set on the button, the accessibility audit could not
            // follow its size.
            Text(LioSignInACopy.forgot(language))
                .lioSignInAFont(14, relativeTo: .subheadline)
                .foregroundStyle(LioSignInAPalette.white(LioSignInAColors.helper))
                .fixedSize(horizontal: false, vertical: true)
                .frame(minHeight: 44)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("lio.signin.a.forgot")
    }

    private var register: some View {
        Button { ask(.register(email: email)) } label: {
            (Text(LioSignInACopy.newHere(language) + " ") + Text(LioSignInACopy.register(language)).bold())
                .lioSignInAFont(14, relativeTo: .subheadline)
                .foregroundStyle(LioSignInAPalette.white(LioSignInAColors.helper))
                .fixedSize(horizontal: false, vertical: true)
                .frame(minHeight: 44)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("lio.signin.a.register")
    }

    private var divider: some View {
        HStack(spacing: 12) {
            line
            Text(LioSignInACopy.divider(language))
                .lioSignInAFont(13, relativeTo: .footnote)
                .foregroundStyle(LioSignInAPalette.white(LioSignInAColors.divider))
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
                .layoutPriority(1)
            line
        }
        .accessibilityHidden(true)
    }

    private var line: some View {
        Rectangle().fill(LioSignInAPalette.white(LioSignInAColors.divider * 0.3)).frame(height: 1)
    }

    @ViewBuilder
    private func providerButton(_ channel: LioSignInChannel) -> some View {
        if channel == .apple {
            // Apple Guideline 4.8: use Apple's official ASAuthorizationAppleIDButton rather than a custom icon.
            LioAppleIDButton(height: LioSignInAMetrics.fieldHeight) { ask(.channel(.apple)) }
                .frame(maxWidth: .infinity, minHeight: LioSignInAMetrics.fieldHeight, maxHeight: LioSignInAMetrics.fieldHeight)
                .accessibilityElement()
                .accessibilityAddTraits(.isButton)
                .accessibilityLabel(channel.title(language))
                .accessibilityHint(formalOn ? "" : LioSignInACopy.comingSoonTitle(language))
                .accessibilityIdentifier("lio.signin.\(channel.rawValue)")
                .accessibilityAction { if !busy { ask(.channel(channel)) } }
        } else {
            Button { ask(.channel(channel)) } label: {
                HStack(spacing: LioSignInChannelLayout.googleGap) {
                    Image("GoogleG", bundle: .module)
                        .resizable()
                        .scaledToFit()
                        .frame(width: 20, height: 20)
                        .accessibilityHidden(true)
                    Text(channel.title(language))
                        .lioSignInAFont(16, .semibold)
                        .foregroundStyle(Color.white)
                        .multilineTextAlignment(.center)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(.horizontal, LioSignInAMetrics.fieldPadding)
                .frame(maxWidth: .infinity, minHeight: LioSignInAMetrics.fieldHeight)
                .lioSignInAPillGlass()
                .contentShape(Capsule())
            }
            .buttonStyle(LioSignInPressStyle())
            .accessibilityLabel(channel.title(language))
            .accessibilityHint(formalOn ? "" : LioSignInACopy.comingSoonTitle(language))
            .accessibilityIdentifier("lio.signin.\(channel.rawValue)")
        }
    }

    private var invite: some View {
        Button(action: onInvite) {
            Text(LioSignInACopy.invite(language) + " ›")
                .lioSignInAFont(13, relativeTo: .footnote)
                .foregroundStyle(LioSignInAPalette.white(LioSignInAColors.invite))
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, minHeight: 44)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .padding(.top, -4)
        .padding(.bottom, -14)
        .accessibilityLabel(LioSignInACopy.invite(language))
        .accessibilityIdentifier("lio.signin.invite")
    }

    private var legal: some View { LioSignInALegal(language: language) }

    // MARK: Actions

    private func ask(_ request: LioSignInARequest) {
        emailFocused = false
        passwordFocused = false
        guard formalOn else {
            switch request {
            case .channel(let channel): comingSoon = channel.comingSoon(language)
            case .password, .register, .reset: comingSoon = LioSignInACopy.comingSoonPassword(language)
            }
            return
        }
        // The register and reset pages ask for their own password; none stays behind on this page.
        if case .channel = request {} else { password = "" }
        onRequest(request)
    }

    private func submitPassword() {
        guard formalOn else { ask(.password(email: "", password: "")); return }
        guard let address = LioFormalInput.email(email) else { localFailure = .invalidEmail; emailFocused = true; return }
        guard !password.isEmpty else { localFailure = .passwordDenied; passwordFocused = true; return }
        let typed = password
        password = ""
        ask(.password(email: address, password: typed))
    }
}

// MARK: - Photo credits

/// In-App attribution for the photo wall (CC BY / CC BY-SA ask for it), same rows as web/assets/sights/CREDITS.md.
struct LioSignInACreditsPage: View {
    let language: LioLanguage
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        List {
            Section {
                Text(LioSignInACopy.creditsIntro(language))
                    .font(.footnote)
            }
            ForEach(LioSignInAPhotos.all) { photo in
                VStack(alignment: .leading, spacing: 4) {
                    Text(photo.title).font(.subheadline.weight(.semibold))
                    Text(photo.author).font(.footnote)
                    HStack(spacing: 12) {
                        if let licence = URL(string: photo.licenceURL) { Link(photo.licence, destination: licence) }
                        if let source = URL(string: photo.source) {
                            Link(LioSignInACopy.source(language), destination: source)
                        }
                    }
                    .font(.footnote)
                }
                .padding(.vertical, 2)
                .accessibilityElement(children: .contain)
            }
        }
        .navigationTitle(LioSignInACopy.photoCredits(language))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .confirmationAction) {
                Button(LioSignInACopy.done(language)) { dismiss() }
                    .accessibilityIdentifier("lio.signin.a.credits.done")
            }
        }
        .accessibilityIdentifier("lio.signin.a.credits.list")
    }
}
#endif
