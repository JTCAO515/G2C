import Foundation
import Observation

/// #1883 P4: formal sign-in (Apple, Google, email) on the #1891 buttons, behind `G2CFormalSignInEnabled`, off unless
/// the build says YES. When on, the screen shows only the methods the server lists; everything that talks to the
/// network or to Apple/Google lives in the App target (AccountSignInClient), never in this module.
public enum LioFormalSignInFeature {
    public static let infoKey = "G2CFormalSignInEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    public static var enabledInBuild: Bool {
        enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey))
    }
}

/// A code the user must type: an email sign-in code, or a link code after a 409 (the verified email already holds
/// an account, and the server never merges by itself).
public struct LioFormalCodeRequest: Sendable, Hashable, Identifiable {
    public let challenge: String
    public let link: Bool
    public let email: String?
    public var id: String { challenge }

    public init(challenge: String, link: Bool, email: String?) {
        self.challenge = challenge; self.link = link; self.email = email
    }
}

public enum LioFormalFailure: Sendable, Equatable {
    case denied, notOpen, unavailable, invalidEmail, invalidCode, providerUnreachable
    /// Apple or Google sign-in refused (401): no code was involved, so the message does not mention one (C8 review).
    case providerDenied
    /// Design A, password sign-in: wrong email or password (one answer for every case, also while cooling down);
    /// a new password the server refuses, with the rule it broke (ACCOUNT-SIGNIN@1.1).
    case passwordDenied
    case passwordRejected(LioPasswordRule)

    public func message(_ language: LioLanguage) -> String {
        switch self {
        case .denied: language.text("We couldn’t sign you in. Check the code and try again.", "登录失败，请检查验证码后重试。")
        case .providerDenied: language.text("We couldn’t sign you in. Please try again, or use another way to sign in.",
                                            "这次没能登录，请重试或换一种方式登录。")
        case .notOpen: language.text("Sign-up isn’t open yet. For now, please use your internal test invitation code.",
                                     "暂未开放注册，请先使用内部测试邀请码。")
        case .unavailable: language.text("Sign-in is temporarily unavailable. Please try again later.", "登录服务暂不可用，请稍后再试。")
        case .invalidEmail: language.text("Enter a valid email address.", "请输入有效的邮箱地址。")
        case .invalidCode: language.text("Enter the 6-digit code.", "请输入 6 位验证码。")
        case .providerUnreachable: language.text("Google can’t be reached on this network. Try Apple or email instead.",
                                                 "当前网络无法连接 Google，请改用 Apple 或邮箱登录。")
        case .passwordDenied: language.text("Email or password is incorrect.", "邮箱或密码不对。")
        case .passwordRejected(let rule): rule.reason(language)
        }
    }
}

/// The rules a new password must meet (ACCOUNT-SIGNIN@1.1 `password_rule`): 8–128 characters, not the account
/// email, not on the common-password list.
public enum LioPasswordRule: String, CaseIterable, Sendable {
    case length, email, common

    /// The one-line reason shown when the rule is broken (SPEC §8).
    public func reason(_ language: LioLanguage) -> String {
        switch self {
        case .length: language.text("Use 8 to 128 characters.", "密码需要 8 到 128 个字符。")
        case .email: language.text("Your password can’t be your email.", "密码不能和邮箱相同。")
        case .common: language.text("This password is too common and easy to guess. Try another one.",
                                    "这个密码太常见，容易被猜到，换一个吧。")
        }
    }
}

public enum LioFormalOutcome: Sendable, Equatable {
    /// The App has handed the session to the account host; the root view switches on its own.
    case signedIn
    case code(LioFormalCodeRequest)
    case failed(LioFormalFailure)
    case cancelled
}

/// One submit per page. Leaving synchronously cancels that page's outstanding action; a late response
/// cannot update navigation or clear a newer submission.
@MainActor @Observable final class LioFormalSubmission {
    private var task: Task<Void, Never>?
    var busy: Bool { task != nil }

    func start(_ action: @escaping @MainActor () async -> LioFormalOutcome,
               then receive: @escaping @MainActor (LioFormalOutcome) -> Void) {
        guard task == nil else { return }
        task = Task {
            guard !Task.isCancelled else { return }
            let result = await action()
            guard !Task.isCancelled else { return }
            task = nil
            receive(result)
        }
    }

    func cancel() {
        task?.cancel()
        task = nil
    }
}

/// What the App supplies. The screen never sees a provider token or a session.
@MainActor
public struct LioFormalSignInActions {
    public let methods: @MainActor () async -> [LioSignInChannel]
    public let provider: @MainActor (LioSignInChannel) async -> LioFormalOutcome
    public let email: @MainActor (String) async -> LioFormalOutcome
    public let code: @MainActor (LioFormalCodeRequest, String) async -> LioFormalOutcome
    /// Design A password sign-in (ACCOUNT-SIGNIN@1.1). nil until the App has the endpoint; the screen then hides the
    /// email and password fields as if the server did not list `password`.
    public let password: LioPasswordSignInActions?

    public init(methods: @escaping @MainActor () async -> [LioSignInChannel],
                provider: @escaping @MainActor (LioSignInChannel) async -> LioFormalOutcome,
                email: @escaping @MainActor (String) async -> LioFormalOutcome,
                code: @escaping @MainActor (LioFormalCodeRequest, String) async -> LioFormalOutcome,
                password: LioPasswordSignInActions? = nil) {
        self.methods = methods; self.provider = provider; self.email = email; self.code = code
        self.password = password
    }
}

/// Password sign-in, App side. Registration and reset both send a code with `LioFormalSignInActions.email`, then
/// `setPassword` proves the email with the code, sets the password and signs in (`password-setup`).
@MainActor
public struct LioPasswordSignInActions {
    /// Whether the server lists `password` (read with the same options answer as `methods`).
    public let listed: @MainActor () async -> Bool
    public let signIn: @MainActor (_ email: String, _ password: String) async -> LioFormalOutcome
    public let setPassword: @MainActor (_ request: LioFormalCodeRequest, _ code: String, _ password: String) async -> LioFormalOutcome

    public init(listed: @escaping @MainActor () async -> Bool,
                signIn: @escaping @MainActor (String, String) async -> LioFormalOutcome,
                setPassword: @escaping @MainActor (LioFormalCodeRequest, String, String) async -> LioFormalOutcome) {
        self.listed = listed; self.signIn = signIn; self.setPassword = setPassword
    }
}

/// Local shape checks only; the server decides.
enum LioFormalInput {
    static func email(_ raw: String) -> String? {
        let value = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        let parts = value.split(separator: "@", omittingEmptySubsequences: false)
        guard (3...254).contains(value.utf8.count), parts.count == 2, !parts[0].isEmpty, parts[1].contains("."),
              !parts[1].hasPrefix("."), !parts[1].hasSuffix("."), !value.contains(where: \.isWhitespace) else { return nil }
        return value
    }

    static func code(_ raw: String) -> String? {
        let digits = raw.filter { !$0.isWhitespace }
        guard digits.count == 6, digits.unicodeScalars.allSatisfy({ (48...57).contains($0.value) }) else { return nil }
        return digits
    }
}

#if os(iOS)
import SwiftUI
import CJRunClient

/// Email step: the address, then the code page. The answer never says whether a code was sent.
struct LioFormalEmailPage: View {
    let language: LioLanguage
    let actions: LioFormalSignInActions
    let onCode: (LioFormalCodeRequest) -> Void
    @State private var address = ""
    @State private var submission = LioFormalSubmission()
    private var busy: Bool { submission.busy }
    @State private var failure: LioFormalFailure?
    @FocusState private var focused: Bool

    var body: some View {
        LioFormalPage(language: language, title: language.text("Sign in with email", "使用邮箱登录"),
                      lead: language.text("We’ll email you a 6-digit code. It expires in 10 minutes.",
                                          "我们会给你的邮箱发送 6 位验证码，10 分钟内有效。"),
                      failure: failure, beforeDismiss: submission.cancel) {
            TextField(language.text("Email address", "邮箱地址"), text: $address)
                .textContentType(.emailAddress).keyboardType(.emailAddress)
                .textInputAutocapitalization(.never).autocorrectionDisabled()
                .focused($focused).submitLabel(.send).onSubmit(send)
                .lioFormalField()
                .accessibilityIdentifier("lio.formal.email")
            LioFormalPrimary(title: language.text("Send code", "发送验证码"), busy: busy, action: send)
                .accessibilityIdentifier("lio.formal.email.send")
        }
        .onChange(of: address) { _, _ in failure = nil }
        .onAppear { focused = true }
        .onDisappear(perform: submission.cancel)
    }

    private func send() {
        guard !busy else { return }
        guard let value = LioFormalInput.email(address) else { failure = .invalidEmail; return }
        failure = nil
        submission.start({ await actions.email(value) }) { outcome in
            switch outcome {
            case .code(let request): onCode(request)
            case .failed(let reason): failure = reason
            case .signedIn, .cancelled: break
            }
        }
    }
}

/// Code step, for an email code or a link code.
struct LioFormalCodePage: View {
    let language: LioLanguage
    let request: LioFormalCodeRequest
    let actions: LioFormalSignInActions
    @State private var digits = ""
    @State private var submission = LioFormalSubmission()
    private var busy: Bool { submission.busy }
    @State private var failure: LioFormalFailure?
    @FocusState private var focused: Bool

    var body: some View {
        LioFormalPage(language: language, title: language.text("Enter the code", "输入验证码"), lead: lead, failure: failure, beforeDismiss: submission.cancel) {
            TextField(language.text("6-digit code", "6 位验证码"), text: $digits)
                .textContentType(.oneTimeCode).keyboardType(.numberPad)
                .focused($focused)
                .lioFormalField()
                .accessibilityIdentifier("lio.formal.code")
            LioFormalPrimary(title: request.link ? language.text("Link and sign in", "关联并登录")
                                                 : language.text("Sign in", "登录"), busy: busy, action: submit)
                .accessibilityIdentifier("lio.formal.code.submit")
        }
        .onChange(of: digits) { _, _ in failure = nil }
        .onAppear { focused = true }
        .onDisappear(perform: submission.cancel)
    }

    private var lead: String {
        if request.link {
            return language.text("This email already belongs to a Go2China account. Enter the code we sent to it to link this sign-in to that account.",
                                 "这个邮箱已经有 Go2China 账号。请输入发到该邮箱的验证码，把这次登录关联到那个账号。")
        }
        guard let email = request.email else { return language.text("Enter the code we emailed you.", "请输入邮件中的验证码。") }
        return language.text("If \(email) can sign in, a code is on its way. Check your inbox and spam folder.",
                             "如果 \(email) 可以登录，验证码已发出。请查看收件箱和垃圾邮件。")
    }

    private func submit() {
        guard !busy else { return }
        guard let value = LioFormalInput.code(digits) else { failure = .invalidCode; return }
        failure = nil
        submission.start({ await actions.code(request, value) }) { outcome in
            if case .failed(let reason) = outcome { failure = reason; digits = "" }
        }
    }
}

private struct LioFormalPage<Content: View>: View {
    let language: LioLanguage
    let title: String
    let lead: String
    let failure: LioFormalFailure?
    let beforeDismiss: () -> Void
    @ViewBuilder let content: Content

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                RunReadableText(text: lead, color: LioSignInPalette.inkSecondary)
                content
                if let failure {
                    LioSignInMessage(text: failure.message(language), symbol: "exclamationmark.circle", identifier: "lio.formal.status")
                }
            }
            .frame(maxWidth: 480, alignment: .leading)
            .padding(.horizontal, LioTheme.Spacing.lg)
            .padding(.top, LioTheme.Spacing.lg)
            .frame(maxWidth: .infinity)
        }
        .scrollDismissesKeyboard(.interactively)
        .background(LioSignInBackdrop(quiet: true))
        .navigationTitle(title)
        .navigationBarTitleDisplayMode(.inline)
        .lioSignInBackButton(language, beforeDismiss: beforeDismiss)
        .toolbarBackground(LioSignInPalette.base, for: .navigationBar)
        .toolbarBackground(.visible, for: .navigationBar)
    }
}

private struct LioFormalPrimary: View {
    let title: String
    let busy: Bool
    let action: () -> Void
    @ScaledMetric(relativeTo: .body) private var height: CGFloat = 52

    var body: some View {
        Button(action: action) {
            HStack(spacing: LioTheme.Spacing.xs) {
                if busy { ProgressView().accessibilityHidden(true) }
                Text(title).font(.body.weight(.semibold))
            }
            .frame(maxWidth: .infinity, minHeight: height)
        }
        .buttonStyle(.borderedProminent)
        .buttonBorderShape(.capsule)
        .tint(LioTheme.vermilion)
        .disabled(busy)
    }
}

private extension View {
    func lioFormalField() -> some View {
        padding(.horizontal, LioTheme.Spacing.md)
            .frame(minHeight: 52)
            .background(LioSignInPalette.field, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
            .overlay { RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous).stroke(LioSignInPalette.line, lineWidth: LioTheme.outlineWidth) }
            .foregroundStyle(LioSignInPalette.ink)
    }
}
#endif
