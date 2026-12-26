#if os(iOS)
import SwiftUI
import UIKit
import CJRunClient

@MainActor
private enum LioPortraitCache {
    private struct Key: Hashable {
        let pixelSide: Int
        let scaleTenths: Int
    }

    private static let cgCache = LioPortraitCGImageCache {
        UIImage(named: "LioAvatar", in: .module, compatibleWith: nil)?.cgImage
    }
    private static var uiCache: [Key: UIImage] = [:]

    static func image(pointSize: CGFloat, displayScale: CGFloat) -> UIImage? {
        let scale = max(displayScale, 1)
        let pixelSide = LioPortraitDownsampler.targetPixelSide(pointSize: pointSize, displayScale: scale)
        let key = Key(pixelSide: pixelSide, scaleTenths: Int((scale * 10).rounded()))
        if let cached = uiCache[key] {
            return cached
        }
        guard let cgImage = cgCache.image(pointSize: pointSize, displayScale: scale) else {
            return nil
        }
        let uiImage = UIImage(cgImage: cgImage, scale: scale, orientation: .up)
        if uiCache.count >= 24 {
            uiCache.removeAll(keepingCapacity: true)
        }
        uiCache[key] = uiImage
        return uiImage
    }
}

public struct LioPortrait: View {
    let size: CGFloat
    @Environment(\.displayScale) private var displayScale

    public init(size: CGFloat) { self.size = size }

    public var body: some View {
        Group {
            if let downsampled = LioPortraitCache.image(pointSize: size, displayScale: displayScale) {
                Image(uiImage: downsampled)
                    .resizable()
                    .scaledToFill()
            } else {
                Image("LioAvatar", bundle: .module)
                    .resizable()
                    .scaledToFill()
            }
        }
        .frame(width: size, height: size)
        .clipShape(Circle())
        .accessibilityHidden(true)
    }
}

public struct LioInvitationView<Settings: View>: View {
    private enum SignInAction: String, Identifiable {
        case invite, continueAccount, apple, google, email
        /// Design A: sign in with email and password, or start registering / resetting a password.
        case password, register, reset
        var id: Self { self }
        var channel: LioSignInChannel? { LioSignInChannel(rawValue: rawValue) }
    }

    private let language: LioLanguage
    private let isBusy: Bool
    private let notice: String?
    private let onInvite: (String) -> Void
    private let onRestore: () -> Void
    private let settings: Settings
    @State private var code = ""
    @Environment(\.colorScheme) private var colorScheme
    @FocusState private var enteringCode: Bool
    @State private var invalidFormat = false
    @ScaledMetric(relativeTo: .body) private var codeHeight = 44
    @State private var showingInvite = false
    private let formal: LioFormalSignInActions?
    @State private var formalMethods: [LioSignInChannel]?
    @State private var formalBusy = false
    @State private var formalFailure: LioFormalFailure?
    @State private var showingEmail = false
    @State private var formalCode: LioFormalCodeRequest?
    private let selectLanguage: ((LioLanguage) -> Void)?
    /// Design A: whether the server lists `password` (nil until read).
    @State private var passwordListed: Bool?
    @State private var refreshingMethods = false
    @Environment(\.scenePhase) private var scenePhase
    /// Design A: the email and password held for the sign-in request; cleared as soon as they are used.
    @State private var pendingPassword: LioPendingPassword?
    @State private var passwordFlow: LioSignInARoute?
    /// Design A: the email typed on the welcome page, carried into register / reset.
    @State private var pendingEmail = ""
    @Environment(\.lioSignInHandoff) private var handoff

    public init(language: LioLanguage, isBusy: Bool, notice: String?,
                onInvite: @escaping (String) -> Void, onRestore: @escaping () -> Void,
                formal: LioFormalSignInActions? = nil,
                selectLanguage: ((LioLanguage) -> Void)? = nil,
                @ViewBuilder settings: () -> Settings) {
        self.formal = formal
        self.selectLanguage = selectLanguage
        self.language = language
        self.isBusy = isBusy
        self.notice = notice
        self.onInvite = onInvite
        self.onRestore = onRestore
        self.settings = settings()
    }

    public var body: some View {
        if LioNewSignInFeature.enabledInBuild {
            newScreen
        } else {
            legacyScreen
        }
    }

    /// #1891: the new first screen and internal test page. Same state, checks and callbacks as below.
    private var newScreen: some View {
        NavigationStack {
            welcome
                .task {
                    // Formal sign-in (#1883): only the methods the server lists; none while it is off or unreachable.
                    guard let formal, formalMethods == nil else { return }
                    formalMethods = await formal.methods()
                    passwordListed = await formal.password?.listed() ?? false
                }
                .onChange(of: scenePhase) { _, phase in
                    // Nothing listed (server off or unreachable after the client's retries): ask again on return.
                    guard phase == .active, let formal, formalMethods?.isEmpty == true, !refreshingMethods else { return }
                    refreshingMethods = true
                    Task {
                        formalMethods = await formal.methods()
                        passwordListed = await formal.password?.listed() ?? false
                        refreshingMethods = false
                    }
                }
                .navigationDestination(item: $passwordFlow) { route in
                    if let formal {
                        LioSignInASetupPage(language: language, selectLanguage: selectLanguage, flow: route.flow,
                                            actions: formal, initialEmail: route.email)
                    }
                }
                .navigationDestination(isPresented: $showingEmail) {
                    if let formal {
                        LioFormalEmailPage(language: language, actions: formal) { formalCode = $0 }
                    }
                }
                .navigationDestination(item: $formalCode) { request in
                    if let formal { LioFormalCodePage(language: language, request: request, actions: formal) }
                }
                .navigationDestination(isPresented: $showingInvite) {
                    LioInternalTestPage(language: language, isBusy: isBusy, notice: notice,
                                        invalidFormat: invalidFormat, code: $code, enteringCode: $enteringCode,
                                        settings: settings, onContinue: continueWithCode,
                                        onRestore: continueWithAccount)
                }
        }
        .tint(LioTheme.vermilion)
        .onChange(of: code) { _, _ in invalidFormat = false }
        // SPEC §10: signed in on a pushed page; back to the welcome page (fields as they were) for the hand-off.
        .onChange(of: handoff?.returning == true) { _, back in
            guard back else { return }
            showingInvite = false
            showingEmail = false
            formalCode = nil
            passwordFlow = nil
        }
        // A request that ends without signing in disarms the hand-off (#2567 review): an invitation or account
        // check that came back with a notice, or going back to the welcome page from a pushed page.
        .onChange(of: isBusy) { was, now in
            if was, !now, notice != nil { handoff?.disarm() }
        }
        .onChange(of: onWelcomePage) { _, back in
            if back { handoff?.disarm() }
        }
        // Design A looks the same in light and dark mode: white text on photos, light status bar (SPEC §1).
        .preferredColorScheme(LioSignInAFeature.enabledInBuild ? .dark : nil)
        // Splash E (SPEC §9): the director sits outside the NavigationStack so the SOS fallback hides from frame one.
        .lioSplashStage(enabled: LioSignInAFeature.enabledInBuild && LioSplashFeature.enabledInBuild)
    }

    @ViewBuilder private var welcome: some View {
        if LioSignInAFeature.enabledInBuild {
            // Splash E + T1 (SPEC §9): plays once, on a cold start while signed out; otherwise passes through.
            LioSplashHost(language: language) {
                LioSignInAWelcome(language: language, notice: showingInvite ? nil : welcomeNotice,
                                  formalOn: formal != nil,
                                  channels: formal == nil ? [.apple, .google] : (formalMethods ?? []).filter { $0 != .email },
                                  showsPassword: formal == nil || (formal?.password != nil && passwordListed == true),
                                  busy: formal == nil ? false : (isBusy || formalBusy),
                                  selectLanguage: selectLanguage,
                                  onInvite: { showingInvite = true },
                                  onRequest: request,
                                  onEdit: { formalFailure = nil },
                                  settings: AnyView(settings))
                    // SPEC §10: no taps anywhere on the page while signing in.
                    .allowsHitTesting(formal == nil || !(isBusy || formalBusy))
            }
        } else {
            LioSignInWelcome(language: language, notice: showingInvite ? nil : welcomeNotice,
                             settings: settings, onInvite: { showingInvite = true },
                             channels: formal == nil ? nil : (formalMethods ?? []),
                             onChannel: formal == nil ? nil : { channel in
                                 formalFailure = nil
                                 if let action = SignInAction(rawValue: channel.rawValue) { start(action) }
                             },
                             busy: formal == nil ? false : (isBusy || formalBusy))  // off: buttons behave as before #1883
        }
    }

    /// Design A, formal sign-in on: a tap starts the sign-in at once; the terms and privacy line on the page is the notice.
    private func request(_ request: LioSignInARequest) {
        guard formal != nil, !isBusy, !formalBusy else { return }
        formalFailure = nil
        switch request {
        case .channel(let channel): if let action = SignInAction(rawValue: channel.rawValue) { start(action) }
        case .password(let email, let password):
            pendingPassword = LioPendingPassword(email: email, password: password)
            start(.password)
        case .register(let email): pendingEmail = email; start(.register)
        case .reset(let email): pendingEmail = email; start(.reset)
        }
    }

    private var legacyScreen: some View {
        NavigationStack {
            Form {
                Group {
                    Section {
                        HStack(spacing: 14) {
                            LioPortrait(size: 58)
                            VStack(alignment: .leading, spacing: 4) {
                                Text(language.text("Meet Lio", "和 Lio 聊聊"))
                                .font(LioTheme.display(.headline))
                                .fixedSize(horizontal: false, vertical: true)
                                RunReadableText(text: language.text("Use your invitation to start chatting.", "输入邀请码，开始聊你的旅行。"), color: LioTheme.ink)
                            }
                        }
                        .padding(.vertical, 8)
                    }
                    Section {
                        SecureField(language.text("Invitation code", "邀请码"), text: $code,
                                    prompt: Text(language.text("Code", "邀请码")).foregroundColor(LioTheme.inkSecondary))
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                            .keyboardType(.asciiCapable)
                            .foregroundColor(LioTheme.ink)
                            .focused($enteringCode)
                            .frame(minHeight: codeHeight)
                            .accessibilityIdentifier("demo.invite.code")
                            .background(LioInvitationInputTraits().accessibilityHidden(true))
                        Button(action: continueWithCode) {
                            RunReadableText(text: language.text("Continue", "继续"),
                                color: code.isEmpty || isBusy ? LioTheme.inkSecondary : LioTheme.vermilion)
                        }
                        .buttonStyle(LioInvitationActionStyle())
                        .disabled(code.isEmpty || isBusy)
                        .accessibilityIdentifier("demo.invite.continue")
                        Button(action: continueWithAccount) {
                            RunReadableText(text: language.text("Continue with your account", "继续使用账号"),
                                color: isBusy ? LioTheme.inkSecondary : LioTheme.vermilion)
                        }
                        .buttonStyle(LioInvitationActionStyle())
                        .disabled(isBusy)
                        .accessibilityIdentifier("demo.invite.restore")
                    }
                    if invalidFormat {
                        Section {
                            RunReadableText(text: LioInvitationInput.formatMessage(language), color: LioTheme.ink)
                                .accessibilityIdentifier("demo.invite.format")
                        }
                    }
                    if let notice {
                        Section {
                            RunReadableText(text: notice, color: LioTheme.ink)
                                .accessibilityIdentifier("demo.invite.status")
                        }
                    }
                    Section { LioSignInLegalNote(language: language) }
                    Section { settings }
                }
                .lioRow()
            }
            .scrollDismissesKeyboard(.interactively)
            .lioPage()
            .navigationTitle(language.text("Internal demo", "内部演示"))
            .navigationBarTitleDisplayMode(.inline)
            .lioNavigationBarBackground()
            .toolbarColorScheme(colorScheme, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .principal) {
                    RunReadableText(text: language.text("Internal demo", "内部演示"), style: .headline, color: LioTheme.ink)
                        .fixedSize()
                        .accessibilityAddTraits(.isHeader)
                        .accessibilityIdentifier("lio.invite.heading")
                }
                if enteringCode {
                    ToolbarItem(placement: .topBarTrailing) {
                        Button(language.text("Done", "完成")) { enteringCode = false }
                            .accessibilityIdentifier("lio.invite.keyboard-done")
                    }
                }
            }

        }
        .tint(LioTheme.vermilion)
        .onChange(of: code) { _, _ in invalidFormat = false }
    }

    private func continueWithCode() {
        enteringCode = false
        guard LioInvitationInput.accepts(code) else { invalidFormat = true; return }
        invalidFormat = false
        start(.invite)
    }

    private func continueWithAccount() {
        enteringCode = false
        start(.continueAccount)
    }

    /// No page pushed over the welcome page.
    private var onWelcomePage: Bool { !showingInvite && !showingEmail && formalCode == nil && passwordFlow == nil }

    private func start(_ action: SignInAction) {
        guard !isBusy, !formalBusy else { pendingPassword = nil; return }
        // "Lio comes home" (SPEC §10): only a sign-in started on this page hands over to Chat.
        handoff?.arm()
        switch action {
        case .invite:
            let invitation = code
            guard LioInvitationInput.accepts(invitation) else { invalidFormat = true; handoff?.disarm(); return }
            code = ""
            onInvite(invitation)
        case .continueAccount:
            code = ""
            onRestore()
        case .email:
            showingEmail = true
        case .register:
            passwordFlow = LioSignInARoute(flow: .register, email: pendingEmail)
        case .reset:
            passwordFlow = LioSignInARoute(flow: .reset, email: pendingEmail)
        case .password:
            guard let password = formal?.password, let pending = pendingPassword else { pendingPassword = nil; handoff?.disarm(); return }
            pendingPassword = nil
            formalBusy = true
            Task {
                let outcome = await password.signIn(pending.email, pending.password)
                formalBusy = false
                switch outcome {
                case .code(let request): formalCode = request
                case .failed(let reason): formalFailure = reason; handoff?.disarm()
                case .cancelled: handoff?.disarm()
                case .signedIn: break
                }
            }
        case .apple, .google:
            guard let formal, let channel = action.channel else { handoff?.disarm(); return }
            formalBusy = true
            Task {
                let outcome = await formal.provider(channel)
                formalBusy = false
                switch outcome {
                case .code(let request): formalCode = request  // 409: the email already holds an account
                case .failed(let reason): formalFailure = reason; handoff?.disarm()
                case .cancelled: handoff?.disarm()
                case .signedIn: break
                }
            }
        }
    }

    private var welcomeNotice: String? { formalFailure?.message(language) ?? notice }
}
#endif

#if os(iOS)
private struct LioInvitationActionStyle: ButtonStyle {
    @Environment(\.isEnabled) private var isEnabled
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
            .contentShape(Rectangle())
            .opacity(configuration.isPressed && isEnabled ? 0.85 : 1)
    }
}
#endif

/// Held only between the Sign in tap and the request that uses it.
struct LioPendingPassword: Equatable {
    let email: String
    let password: String
}

