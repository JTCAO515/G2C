#if os(iOS)
import SwiftUI
import UIKit

/// Register and reset (SPEC §8): email + new password on one page, then a 6-digit code. The password stays in memory
/// and goes with the code in one `password-setup` request (ACCOUNT-SIGNIN@1.1); nothing is written to disk.
enum LioSignInAFlow: String, Hashable, Sendable {
    case register, reset

    func title(_ l: LioLanguage) -> String { self == .register ? LioSignInACopy.registerTitle(l) : LioSignInACopy.resetTitle(l) }
    func lead(_ l: LioLanguage) -> String { self == .register ? LioSignInACopy.registerLead(l) : LioSignInACopy.resetLead(l) }
    func passwordPlaceholder(_ l: LioLanguage) -> String {
        self == .register ? LioSignInACopy.createPassword(l) : LioSignInACopy.newPassword(l)
    }
    func footer(_ l: LioLanguage) -> (lead: String, action: String) {
        self == .register ? LioSignInACopy.haveAccount(l) : LioSignInACopy.remembered(l)
    }
}

/// Where the welcome page sends a register / reset tap: the flow and the email typed there, if any.
struct LioSignInARoute: Hashable, Identifiable {
    let flow: LioSignInAFlow
    let email: String
    var id: String { flow.rawValue }
}

// MARK: - Page frame

/// The frame of the three pages: darker wall, glass back button and language menu, Lio at 120 pt (72 while typing),
/// title, lead, the page's controls, and the legal line at the bottom.
struct LioSignInAPage<Content: View>: View {
    let language: LioLanguage
    let selectLanguage: ((LioLanguage) -> Void)?
    let face: LioSignInAFaceModel
    let title: String
    let lead: Text
    let identifier: String
    /// The keyboard is up: Lio shrinks and the primary button is scrolled into view.
    let compact: Bool
    var beforeDismiss: () -> Void = {}
    @ViewBuilder let content: Content
    @Environment(\.dismiss) private var dismiss
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.dynamicTypeSize) private var typeSize

    static var primaryID: String { "lio.signin.a.page.primary" }

    var body: some View {
        GeometryReader { outer in
            ScrollViewReader { scroller in
                ScrollView {
                    VStack(spacing: 0) {
                        LioSignInAAvatar(size: compact ? LioSignInAMetrics.avatarTyping : LioSignInAMetrics.avatarCompact,
                                         model: face, float: compact ? 3 : LioSignInAMetrics.pageFloat)
                            .animation(.easeOut(duration: 0.2), value: compact)
                        VStack(spacing: 8) {
                            Text(title)
                                .lioSignInAFont(26, .bold, relativeTo: .title)
                                .foregroundStyle(Color.white)
                                .multilineTextAlignment(.center)
                                .fixedSize(horizontal: false, vertical: true)
                                .accessibilityAddTraits(.isHeader)
                                .accessibilityIdentifier(identifier)
                                .lioSignInAProbe(face, reduceMotion: reduceMotion)
                            lead
                                .lioSignInAFont(15, relativeTo: .subheadline)
                                .lineSpacing(3)
                                .foregroundStyle(LioSignInAPalette.white(LioSignInAColors.lead))
                                .multilineTextAlignment(.center)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        .padding(.top, 14)
                        VStack(spacing: LioSignInAMetrics.spacing) { content }
                            .padding(.top, 24)
                        Spacer(minLength: 32)
                        LioSignInALegal(language: language)
                            .padding(.bottom, 24)
                    }
                    .padding(.horizontal, LioSignInAMetrics.side)
                    .frame(maxWidth: 480)
                    .frame(maxWidth: .infinity, minHeight: outer.size.height)
                }
                .scrollBounceBehavior(.basedOnSize)
                .scrollDismissesKeyboard(.interactively)
                // Keep the primary button above the keyboard (SPEC §8), once the keyboard has settled. After a push
                // the keyboard may stay up and only change, so both notices count, and a late fallback for the push.
                .onReceive(NotificationCenter.default.publisher(for: UIResponder.keyboardDidShowNotification)
                    .merge(with: NotificationCenter.default.publisher(for: UIResponder.keyboardDidChangeFrameNotification))) { _ in
                    if compact { showPrimary(scroller) }
                }
                .onChange(of: compact) { _, now in
                    guard now else { return }
                    Task { @MainActor in
                        try? await Task.sleep(for: .milliseconds(700))
                        if compact { showPrimary(scroller) }
                    }
                }
            }
        }
        .safeAreaInset(edge: .top, spacing: 0) { topBar }
        .background(LioSignInABackdrop(dense: true))
        .environment(\.colorScheme, .dark)
        .toolbar(.hidden, for: .navigationBar)
        .background(LioSwipeBackEnabler().frame(width: 0, height: 0).accessibilityHidden(true))
    }

    private func showPrimary(_ scroller: ScrollViewProxy) {
        withAnimation(.easeOut(duration: 0.2)) { scroller.scrollTo(Self.primaryID, anchor: .bottom) }
    }

    /// Back on the leading edge; the language menu beside it, because the SOS button holds the trailing corner of the
    /// signed-out root.
    private var topBar: some View {
        HStack(spacing: 10) {
            Button { beforeDismiss(); dismiss() } label: {
                Image(systemName: "chevron.backward")
                    .font(.system(size: 17, weight: .semibold))
                    .foregroundStyle(Color.white)
                    .frame(width: 44, height: 44)
                    .lioSignInARoundGlass()
                    .contentShape(Circle())
            }
            .buttonStyle(LioSignInPressStyle())
            .accessibilityLabel(LioSignInBack.label(language))
            .accessibilityIdentifier("lio.signin.back")
            // Not at the largest sizes: there iOS 17 loops in layout for good (the App freezes) when the next page is
            // pushed over a page with a menu. The language stays on the welcome page.
            if let selectLanguage, !typeSize.isAccessibilitySize {
                LioSignInALanguagePill(language: language, select: selectLanguage)
            }
            Spacer(minLength: 0)
        }
        .padding(.horizontal, 16)
        .padding(.top, 4)
        .padding(.bottom, 6)
    }
}

/// The footer link of the register and reset pages: "Already have an account? **Sign in**".
private struct LioSignInAFooterLink: View {
    let lead: String
    let action: String
    let identifier: String
    let tap: () -> Void

    var body: some View {
        Button(action: tap) {
            (Text(lead + " ") + Text(action).bold())
                .lioSignInAFont(14, relativeTo: .subheadline)
                .foregroundStyle(LioSignInAPalette.white(LioSignInAColors.helper))
                .multilineTextAlignment(.center)
                .frame(maxWidth: .infinity, minHeight: 44)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier(identifier)
    }
}

// MARK: - Password rules

/// Three rules, judged as the user types (SPEC §8).
struct LioSignInARules: View {
    let language: LioLanguage
    let password: String
    let email: String
    let rejected: LioPasswordRule?
    @ScaledMetric(relativeTo: .footnote) private var mark: CGFloat = 14

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            ForEach(LioPasswordRule.allCases, id: \.self) { rule in
                let state = LioPasswordInput.state(rule, password: password, email: email, rejected: rejected)
                HStack(spacing: 8) {
                    symbol(state)
                    Text(LioSignInACopy.rule(rule, language))
                        .lioSignInAFont(13, relativeTo: .footnote)
                        .foregroundStyle(state == .failed ? LioSignInAPalette.color(LioSignInAColors.failureText)
                                                          : LioSignInAPalette.white(LioSignInAColors.helper))
                        .fixedSize(horizontal: false, vertical: true)
                }
                .accessibilityElement(children: .ignore)
                .accessibilityAddTraits(.isStaticText)
                .accessibilityLabel(LioSignInACopy.rule(rule, language))
                .accessibilityValue(value(state))
                .accessibilityIdentifier("lio.signin.a.rule.\(rule.rawValue)")
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, 6)
        .animation(.easeOut(duration: 0.15), value: password)
    }

    @ViewBuilder private func symbol(_ state: LioPasswordRuleState) -> some View {
        switch state {
        case .pending:
            Circle().strokeBorder(LioSignInAPalette.white(LioSignInAColors.rulePending), lineWidth: 1.5)
                .frame(width: mark, height: mark)
        case .met:
            Circle().fill(LioSignInAPalette.color(LioSignInAColors.ruleMet))
                .frame(width: mark, height: mark)
                .overlay { Image(systemName: "checkmark").font(.system(size: mark * 0.55, weight: .heavy)).foregroundStyle(Color.white) }
        case .failed:
            Circle().fill(LioSignInAPalette.color(LioSignInAColors.ruleFailed))
                .frame(width: mark, height: mark)
                .overlay { Image(systemName: "xmark").font(.system(size: mark * 0.5, weight: .heavy)).foregroundStyle(Color.white) }
        }
    }

    private func value(_ state: LioPasswordRuleState) -> String {
        switch state {
        case .pending: LioSignInACopy.rulePending(language)
        case .met: LioSignInACopy.ruleMet(language)
        case .failed: LioSignInACopy.ruleFailed(language)
        }
    }
}

/// A one-line reason in the failure colour, under the rules or the code boxes.
private struct LioSignInAReason: View {
    let text: String
    let identifier: String

    var body: some View {
        Text(text)
            .lioSignInAFont(13, relativeTo: .footnote)
            .foregroundStyle(LioSignInAPalette.color(LioSignInAColors.failureText))
            .multilineTextAlignment(.center)
            .fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity)
            .accessibilityIdentifier(identifier)
    }
}

// MARK: - Register / reset

/// Step 1: email and the new password. "Send code" goes live once all three rules are met; the answer never says
/// whether the email is known.
struct LioSignInASetupPage: View {
    let language: LioLanguage
    let selectLanguage: ((LioLanguage) -> Void)?
    let flow: LioSignInAFlow
    let actions: LioFormalSignInActions
    var initialEmail = ""
    @State private var email = ""
    @State private var password = ""
    @State private var revealed = false
    @State private var submission = LioFormalSubmission()
    private var busy: Bool { submission.busy }
    @State private var failure: LioFormalFailure?
    /// The rule the server last refused this password for (sent back from the code page).
    @State private var rejected: LioPasswordRule?
    @State private var request: LioFormalCodeRequest?
    @State private var face = LioSignInAFaceModel()
    @State private var emailFocused = false
    @State private var passwordFocused = false
    @Environment(\.dismiss) private var dismiss

    private var broken: LioPasswordRule? { LioPasswordInput.broken(password: password, email: email, rejected: rejected) }
    private var ready: Bool { LioPasswordInput.ready(password: password, email: email, rejected: rejected) && !email.isEmpty }

    var body: some View {
        LioSignInAPage(language: language, selectLanguage: selectLanguage, face: face, title: flow.title(language),
                       lead: Text(flow.lead(language)), identifier: "lio.signin.a.\(flow.rawValue).heading",
                       compact: emailFocused || passwordFocused, beforeDismiss: submission.cancel) {
            LioSignInAEmailField(language: language, text: $email, focused: $emailFocused,
                                 identifier: "lio.signin.a.\(flow.rawValue).email") { passwordFocused = true }
            LioSignInAPasswordField(language: language, text: $password, focused: $passwordFocused, newPassword: true,
                                    placeholder: flow.passwordPlaceholder(language), alert: broken != nil,
                                    identifier: "lio.signin.a.new-password", returnKey: .send,
                                    onReveal: { revealed = $0 }, onSubmit: send)
            LioSignInARules(language: language, password: password, email: email, rejected: rejected)
                .padding(.top, -2)
            if let broken {
                LioSignInAReason(text: broken.reason(language), identifier: "lio.signin.a.rule.reason")
            }
            if let failure {
                LioSignInAMessage(text: failure.message(language), identifier: "lio.formal.status")
            }
            LioSignInAPrimary(title: LioSignInACopy.sendCode(language), busy: busy, enabled: ready,
                              identifier: "lio.signin.a.\(flow.rawValue).send", action: send)
                .padding(.top, 8)
                .id(LioSignInAPage<EmptyView>.primaryID)
            let footer = flow.footer(language)
            LioSignInAFooterLink(lead: footer.lead, action: footer.action,
                                 identifier: "lio.signin.a.\(flow.rawValue).back") { submission.cancel(); dismiss() }
        }
        .onAppear { if email.isEmpty { email = initialEmail } }
        .onDisappear(perform: submission.cancel)
        .onChange(of: email) { _, _ in failure = nil; if rejected == .email { rejected = nil } }
        .onChange(of: password) { _, _ in failure = nil; rejected = nil }
        // Eyes shut while a hidden password is being typed; open again when it is shown (SPEC §8).
        .onChange(of: passwordFocused) { _, _ in face.privacy = passwordFocused && !revealed }
        .onChange(of: revealed) { _, _ in face.privacy = passwordFocused && !revealed }
        .navigationDestination(item: $request) { next in
            LioSignInACodePage(language: language, selectLanguage: selectLanguage, flow: flow, request: next,
                               password: password, actions: actions) { rule in
                // The server refused the password (length, common, or the email itself): back here, rule in red.
                rejected = rule
                request = nil
            }
        }
    }

    private func send() {
        guard !busy, ready else { return }
        guard let address = LioFormalInput.email(email) else { failure = .invalidEmail; emailFocused = true; return }
        emailFocused = false
        passwordFocused = false
        failure = nil
        submission.start({ await actions.email(address) }) { outcome in
            switch outcome {
            case .code(let next): request = next
            case .failed(let reason): failure = reason
            case .signedIn, .cancelled: break
            }
        }
    }
}

// MARK: - Code

/// Step 2: six boxes driven by one hidden `.oneTimeCode` field, so the system code AutoFill works. Success signs in;
/// the root switches on its own.
struct LioSignInACodePage: View {
    let language: LioLanguage
    let selectLanguage: ((LioLanguage) -> Void)?
    let flow: LioSignInAFlow
    @State var request: LioFormalCodeRequest
    let password: String
    let actions: LioFormalSignInActions
    let onRejected: (LioPasswordRule) -> Void
    @State private var code = ""
    @State private var submission = LioFormalSubmission()
    private var busy: Bool { submission.busy || succeeded }
    @State private var failure: LioFormalFailure?
    /// Wrong codes for this challenge, counted here: the server answers one 401 and never says how many are left.
    @State private var wrongTries = 0
    @State private var showsWrong = false
    /// Set while a refused edit puts the old code back, so that change keeps the "Enter the 6-digit code" message.
    @State private var restoring = false
    @State private var succeeded = false
    @State private var face = LioSignInAFaceModel()
    @State private var resendAt = Date.now.addingTimeInterval(Self.resendWait)
    @FocusState private var codeFocused: Bool
    @Environment(\.dismiss) private var dismiss
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.dynamicTypeSize) private var typeSize
    private static let resendWait: TimeInterval = 60

    private var boxState: LioSignInACodeBoxes.Mark { succeeded ? .success : (showsWrong ? .error : .normal) }

    var body: some View {
        LioSignInAPage(language: language, selectLanguage: selectLanguage, face: face, title: LioSignInACopy.codeTitle(language),
                       lead: Text(LioSignInACopy.codeSentTo(language)) + Text(request.email ?? "").bold().foregroundColor(.white)
                           + Text("\n" + LioSignInACopy.codeExpiry(language)),
                       identifier: "lio.signin.a.code.heading", compact: codeFocused, beforeDismiss: submission.cancel) {
            LioSignInACodeBoxes(language: language, code: $code, focused: $codeFocused, mark: boxState)
            if showsWrong {
                LioSignInAReason(text: LioSignInACopy.wrongCode(language, left: LioPasswordInput.codeAttempts - wrongTries),
                                 identifier: "lio.formal.status")
            }
            if let failure {
                LioSignInAMessage(text: failure.message(language), identifier: "lio.formal.status")
            }
            if typeSize.isAccessibilitySize {
                // Stacked at the largest sizes, where the two side by side would not fit.
                VStack(alignment: .leading, spacing: 4) {
                    paste
                    resend
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            } else {
                HStack(spacing: 8) {
                    paste
                    Spacer(minLength: 8)
                    resend
                }
            }
            LioSignInAPrimary(title: succeeded ? LioSignInACopy.signingIn(language) : LioSignInACopy.verify(language),
                              busy: busy, enabled: code.count == 6, identifier: "lio.formal.code.submit", action: submit)
                .padding(.top, 8)
                .id(LioSignInAPage<EmptyView>.primaryID)
            Button { submission.cancel(); dismiss() } label: {
                Text(LioSignInACopy.otherEmail(language))
                    .lioSignInAFont(14, .semibold, relativeTo: .subheadline)
                    .foregroundStyle(Color.white)
                    .frame(maxWidth: .infinity, minHeight: 44)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .disabled(busy)
            .accessibilityIdentifier("lio.signin.a.code.other-email")
            Text(LioSignInACopy.spamHint(language))
                .lioSignInAFont(13, relativeTo: .footnote)
                .foregroundStyle(LioSignInAPalette.white(LioSignInAColors.legal))
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.top, -6)
        }
        .onChange(of: code) { old, typed in
            // Paste or AutoFill may bring spaces, dashes or words: keep the code, or the old value when there is none.
            // One more character than before is a key press; anything larger came from paste or AutoFill.
            guard let digits = LioPasswordInput.codeDigits(typed, typing: typed.count <= old.count + 1) else {
                restoring = true; code = old; failure = .invalidCode; return
            }
            if digits != typed { code = digits; return }
            if restoring { restoring = false; return }
            failure = nil
            showsWrong = false
        }
        .onAppear { codeFocused = true }
        .onDisappear(perform: submission.cancel)
    }

    /// The system paste control: reads the clipboard only when tapped, without the paste prompt.
    private var paste: some View {
        PasteButton(payloadType: String.self) { strings in
            let digits = LioPasswordInput.codeDigits(strings.first ?? "")
            Task { @MainActor in pasted(digits) }
        }
        .buttonBorderShape(.capsule)
        .labelStyle(.titleAndIcon)
        .controlSize(.small)
        .tint(LioSignInAPalette.color(LioSignInAColors.roundGlass.rgb, 0.9))
        .disabled(busy)
        // The system control's label follows the device language; `.environment(\.locale, …)` does not change it
        // (tried on iOS 17.5, 12-08).
        .accessibilityIdentifier("lio.signin.a.paste")
    }

    /// Fills the boxes only with a whole code; never submits by itself.
    private func pasted(_ digits: String?) {
        guard let digits, digits.count == 6 else { failure = .invalidCode; return }
        code = digits
    }

    private var resend: some View {
        TimelineView(.periodic(from: .now, by: 1)) { context in
            let left = Int(resendAt.timeIntervalSince(context.date).rounded(.up))
            Button(action: sendAgain) {
                Group {
                    if left > 0 {
                        Text(LioSignInACopy.resendIn(language, seconds: left))
                            .foregroundStyle(LioSignInAPalette.white(LioSignInAColors.helper))
                    } else {
                        Text(LioSignInACopy.resend(language)).bold().foregroundStyle(Color.white)
                    }
                }
                .lioSignInAFont(14, relativeTo: .subheadline)
                .multilineTextAlignment(.trailing)
                .frame(minHeight: 44)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .disabled(left > 0 || busy)
            .accessibilityIdentifier("lio.signin.a.resend")
        }
    }

    private func sendAgain() {
        guard !busy, let email = request.email else { return }
        failure = nil
        resendAt = .now.addingTimeInterval(Self.resendWait)
        submission.start({ await actions.email(email) }) { outcome in
            switch outcome {
            case .code(let next):
                request = next; code = ""; wrongTries = 0; showsWrong = false; codeFocused = true
            case .failed(let reason): failure = reason
            case .signedIn, .cancelled: break
            }
        }
    }

    private func submit() {
        guard !busy, let setup = actions.password else { return }
        guard let digits = LioFormalInput.code(code) else { failure = .invalidCode; codeFocused = true; return }
        codeFocused = false
        failure = nil; showsWrong = false
        submission.start({ await setup.setPassword(request, digits, password) }) { outcome in
            switch outcome {
            case .signedIn:
                // Green boxes, a happy Lio, "Signing in…" until the root switches (SPEC §8).
                succeeded = true
                face.tap(animate: !reduceMotion)
                UINotificationFeedbackGenerator().notificationOccurred(.success)
            case .failed(.denied):
                wrongTries += 1
                showsWrong = true
                resendAt = .now  // a wrong code makes "Resend" tappable at once
                UINotificationFeedbackGenerator().notificationOccurred(.error)
            case .failed(.passwordRejected(let rule)):
                onRejected(rule)
            case .failed(let reason):
                failure = reason
            case .code(let next):
                request = next
            case .cancelled: break
            }
        }
    }
}

/// Six 46 × 58 boxes over one hidden text field (SPEC §8). The field keeps VoiceOver, typing and AutoFill; the boxes
/// only draw.
struct LioSignInACodeBoxes: View {
    enum Mark { case normal, error, success }

    let language: LioLanguage
    @Binding var code: String
    var focused: FocusState<Bool>.Binding
    let mark: Mark

    var body: some View {
        HStack(spacing: 8) {
            ForEach(0..<6, id: \.self) { index in box(index) }
        }
        // The boxes have a fixed size; their digits stop growing where the box ends. VoiceOver and large-text users
        // get the value from the field underneath.
        .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
        .frame(maxWidth: .infinity)
        .accessibilityHidden(true)
        .overlay {
            // No placeholder: the field is see-through over the boxes, so a prompt would show behind them.
            TextField("", text: $code)
                .textContentType(.oneTimeCode)
                .keyboardType(.numberPad)
                .focused(focused)
                .foregroundStyle(Color.clear)
                .tint(Color.clear)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .contentShape(Rectangle())
                .accessibilityLabel(LioSignInACopy.code(language))
                .accessibilityIdentifier("lio.formal.code")
        }
        .onTapGesture { focused.wrappedValue = true }
    }

    private func box(_ index: Int) -> some View {
        let digits = Array(code)
        let shape = RoundedRectangle(cornerRadius: LioSignInAMetrics.tileRadius, style: .continuous)
        let active = focused.wrappedValue && index == min(digits.count, 5) && mark == .normal
        return ZStack {
            if index < digits.count {
                Text(String(digits[index]))
                    .lioSignInAFont(26, .semibold, relativeTo: .title)
                    .lineLimit(1)
                    .foregroundStyle(Color.white)
            } else if active {
                Rectangle().fill(Color.white).frame(width: 2, height: 24)
            }
        }
        .frame(width: LioSignInAMetrics.codeBox.width, height: LioSignInAMetrics.codeBox.height)
        .modifier(LioSignInAGlass(shape: shape, tint: LioSignInAColors.fieldGlass))
        .overlay {
            switch mark {
            case .error:
                shape.strokeBorder(LioSignInAPalette.color(LioSignInAColors.ruleFailed), lineWidth: 1.5)
            case .success:
                shape.fill(LioSignInAPalette.color(LioSignInAColors.ruleMet, LioSignInAColors.successFill))
                    .overlay { shape.strokeBorder(LioSignInAPalette.color(LioSignInAColors.ruleMet), lineWidth: 1.5) }
            case .normal:
                if active {
                    shape.strokeBorder(LioSignInAPalette.white(LioSignInAColors.fieldFocusStroke), lineWidth: 1)
                    RoundedRectangle(cornerRadius: LioSignInAMetrics.tileRadius + LioSignInAMetrics.ring, style: .continuous)
                        .strokeBorder(LioSignInAPalette.white(LioSignInAColors.fieldFocusRing), lineWidth: LioSignInAMetrics.ring)
                        .padding(-LioSignInAMetrics.ring)
                }
            }
        }
        .allowsHitTesting(false)
    }
}
#endif
