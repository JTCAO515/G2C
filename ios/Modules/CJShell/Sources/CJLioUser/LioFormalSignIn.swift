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
        case .denied:
            language.pick(
                en: "We couldn’t sign you in. Check the code and try again.",
                zh: "登录失败，请检查验证码后重试。",
                fr: "Connexion impossible. Vérifiez le code et réessayez.",
                ja: "サインインできませんでした。コードを確認してもう一度お試しください。",
                ru: "Не удалось войти. Проверьте код и попробуйте снова.",
                es: "No pudimos iniciar sesión. Revisa el código e inténtalo de nuevo.",
                ko: "로그인할 수 없습니다. 코드를 확인하고 다시 시도해 주세요.",
                de: "Anmeldung fehlgeschlagen. Prüfe den Code und versuche es erneut."
            )
        case .providerDenied:
            language.pick(
                en: "We couldn’t sign you in. Please try again, or use another way to sign in.",
                zh: "这次没能登录，请重试或换一种方式登录。",
                fr: "Connexion impossible. Veuillez réessayer ou utiliser une autre méthode.",
                ja: "サインインできませんでした。もう一度お試しいただくか、別の方法をご利用ください。",
                ru: "Не удалось войти. Попробуйте снова или выберите другой способ входа.",
                es: "No pudimos iniciar sesión. Inténtalo de nuevo o usa otra forma de acceso.",
                ko: "로그인할 수 없습니다. 다시 시도하거나 다른 로그인 방법을 이용해 주세요.",
                de: "Anmeldung fehlgeschlagen. Bitte versuche es erneut oder nutze eine andere Anmeldeart."
            )
        case .notOpen:
            language.pick(
                en: "Sign-up isn’t open yet. For now, please use your internal test invitation code.",
                zh: "暂未开放注册，请先使用内部测试邀请码。",
                fr: "L’inscription n’est pas encore ouverte. Pour l’instant, utilisez votre code d’invitation de test interne.",
                ja: "新規登録はまだ開始していません。現在は内部テスト用の招待コードをご利用ください。",
                ru: "Регистрация пока закрыта. Сейчас используйте код приглашения для внутреннего теста.",
                es: "El registro aún no está abierto. Por ahora, usa tu código de invitación de prueba interna.",
                ko: "아직 회원가입이 열리지 않았습니다. 지금은 내부 테스트 초대 코드를 사용해 주세요.",
                de: "Die Registrierung ist noch nicht geöffnet. Nutze vorerst deinen internen Test-Einladungscode."
            )
        case .unavailable:
            language.pick(
                en: "Sign-in is temporarily unavailable. Please try again later.",
                zh: "登录服务暂不可用，请稍后再试。",
                fr: "La connexion est temporairement indisponible. Veuillez réessayer plus tard.",
                ja: "サインインは一時的に利用できません。しばらくしてからもう一度お試しください。",
                ru: "Вход временно недоступен. Попробуйте позже.",
                es: "El inicio de sesión no está disponible temporalmente. Inténtalo más tarde.",
                ko: "현재 로그인을 이용할 수 없습니다. 잠시 후 다시 시도해 주세요.",
                de: "Die Anmeldung ist vorübergehend nicht verfügbar. Bitte versuche es später erneut."
            )
        case .invalidEmail:
            language.pick(
                en: "Enter a valid email address.",
                zh: "请输入有效的邮箱地址。",
                fr: "Saisissez une adresse e-mail valide.",
                ja: "有効なメールアドレスを入力してください。",
                ru: "Введите корректный адрес эл. почты.",
                es: "Introduce una dirección de correo válida.",
                ko: "올바른 이메일 주소를 입력해 주세요.",
                de: "Gib eine gültige E-Mail-Adresse ein."
            )
        case .invalidCode:
            language.pick(
                en: "Enter the 6-digit code.",
                zh: "请输入 6 位验证码。",
                fr: "Saisissez le code à 6 chiffres.",
                ja: "6 桁のコードを入力してください。",
                ru: "Введите 6-значный код.",
                es: "Introduce el código de 6 dígitos.",
                ko: "6자리 코드를 입력해 주세요.",
                de: "Gib den 6-stelligen Code ein."
            )
        case .providerUnreachable:
            language.pick(
                en: "Google can’t be reached on this network. Try Apple or email instead.",
                zh: "当前网络无法连接 Google，请改用 Apple 或邮箱登录。",
                fr: "Google est inaccessible sur ce réseau. Essayez avec Apple ou par e-mail.",
                ja: "このネットワークでは Google に接続できません。Apple またはメールをお試しください。",
                ru: "В этой сети нет доступа к Google. Попробуйте войти через Apple или по почте.",
                es: "No se puede acceder a Google en esta red. Prueba con Apple o correo.",
                ko: "이 네트워크에서는 Google에 연결할 수 없습니다. Apple 또는 이메일을 이용해 주세요.",
                de: "Google ist in diesem Netzwerk nicht erreichbar. Versuche es stattdessen mit Apple oder E-Mail."
            )
        case .passwordDenied:
            language.pick(
                en: "Email or password is incorrect.",
                zh: "邮箱或密码不对。",
                fr: "L’e-mail ou le mot de passe est incorrect.",
                ja: "メールアドレスまたはパスワードが正しくありません。",
                ru: "Неверный адрес эл. почты или пароль.",
                es: "El correo o la contraseña son incorrectos.",
                ko: "이메일 또는 비밀번호가 올바르지 않습니다.",
                de: "E-Mail-Adresse oder Passwort ist falsch."
            )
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
        case .length:
            language.pick(
                en: "Use 8 to 128 characters.",
                zh: "密码需要 8 到 128 个字符。",
                fr: "Utilisez entre 8 et 128 caractères.",
                ja: "8〜128 文字で入力してください。",
                ru: "Используйте от 8 до 128 символов.",
                es: "Usa entre 8 y 128 caracteres.",
                ko: "8~128자로 입력해 주세요.",
                de: "Verwende 8 bis 128 Zeichen."
            )
        case .email:
            language.pick(
                en: "Your password can’t be your email.",
                zh: "密码不能和邮箱相同。",
                fr: "Votre mot de passe ne peut pas être votre e-mail.",
                ja: "パスワードにメールアドレスは使えません。",
                ru: "Пароль не должен совпадать с адресом эл. почты.",
                es: "Tu contraseña no puede ser tu correo.",
                ko: "비밀번호는 이메일과 같을 수 없습니다.",
                de: "Dein Passwort darf nicht deiner E-Mail-Adresse entsprechen."
            )
        case .common:
            language.pick(
                en: "This password is too common and easy to guess. Try another one.",
                zh: "这个密码太常见，容易被猜到，换一个吧。",
                fr: "Ce mot de passe est trop courant et facile à deviner. Essayez-en un autre.",
                ja: "このパスワードは一般的すぎて推測されやすいです。別のものにしてください。",
                ru: "Этот пароль слишком простой и распространённый. Придумайте другой.",
                es: "Esta contraseña es demasiado común y fácil de adivinar. Prueba con otra.",
                ko: "이 비밀번호는 너무 흔해 추측하기 쉽습니다. 다른 비밀번호를 사용해 주세요.",
                de: "Dieses Passwort ist zu gebräuchlich und leicht zu erraten. Wähle ein anderes."
            )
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
        LioFormalPage(
            language: language,
            title: language.pick(
                en: "Sign in with email",
                zh: "使用邮箱登录",
                fr: "Se connecter par e-mail",
                ja: "メールでサインイン",
                ru: "Войти по эл. почте",
                es: "Iniciar sesión con correo",
                ko: "이메일로 로그인",
                de: "Mit E-Mail anmelden"
            ),
            lead: language.pick(
                en: "We’ll email you a 6-digit code. It expires in 10 minutes.",
                zh: "我们会给你的邮箱发送 6 位验证码，10 分钟内有效。",
                fr: "Nous vous enverrons un code à 6 chiffres par e-mail. Il expire dans 10 minutes.",
                ja: "6 桁の確認コードをメールでお送りします。10 分間有効です。",
                ru: "Мы отправим на вашу почту 6-значный код. Он действует 10 минут.",
                es: "Te enviaremos un código de 6 dígitos por correo. Caduca en 10 minutos.",
                ko: "6자리 인증 코드를 이메일로 보내드립니다. 10분 동안 유효합니다.",
                de: "Wir senden dir einen 6-stelligen Code per E-Mail. Er ist 10 Minuten gültig."
            ),
            failure: failure,
            beforeDismiss: submission.cancel
        ) {
            TextField(
                language.pick(
                    en: "Email address",
                    zh: "邮箱地址",
                    fr: "Adresse e-mail",
                    ja: "メールアドレス",
                    ru: "Адрес эл. почты",
                    es: "Dirección de correo",
                    ko: "이메일 주소",
                    de: "E-Mail-Adresse"
                ),
                text: $address
            )
                .textContentType(.emailAddress).keyboardType(.emailAddress)
                .textInputAutocapitalization(.never).autocorrectionDisabled()
                .focused($focused).submitLabel(.send).onSubmit(send)
                .lioFormalField()
                .accessibilityIdentifier("lio.formal.email")
            LioFormalPrimary(
                title: language.pick(
                    en: "Send code",
                    zh: "发送验证码",
                    fr: "Envoyer le code",
                    ja: "コードを送信",
                    ru: "Отправить код",
                    es: "Enviar código",
                    ko: "코드 보내기",
                    de: "Code senden"
                ),
                busy: busy,
                action: send
            )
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
        LioFormalPage(
            language: language,
            title: language.pick(
                en: "Enter the code",
                zh: "输入验证码",
                fr: "Saisissez le code",
                ja: "確認コードを入力",
                ru: "Введите код",
                es: "Introduce el código",
                ko: "인증 코드 입력",
                de: "Code eingeben"
            ),
            lead: lead,
            failure: failure,
            beforeDismiss: submission.cancel
        ) {
            TextField(
                language.pick(
                    en: "6-digit code",
                    zh: "6 位验证码",
                    fr: "Code à 6 chiffres",
                    ja: "6 桁のコード",
                    ru: "6-значный код",
                    es: "Código de 6 dígitos",
                    ko: "6자리 코드",
                    de: "6-stelliger Code"
                ),
                text: $digits
            )
                .textContentType(.oneTimeCode).keyboardType(.numberPad)
                .focused($focused)
                .lioFormalField()
                .accessibilityIdentifier("lio.formal.code")
            LioFormalPrimary(
                title: request.link
                ? language.pick(
                    en: "Link and sign in",
                    zh: "关联并登录",
                    fr: "Associer et se connecter",
                    ja: "連携してサインイン",
                    ru: "Связать и войти",
                    es: "Vincular e iniciar sesión",
                    ko: "연결하고 로그인",
                    de: "Verknüpfen und anmelden"
                )
                : language.pick(
                    en: "Sign in",
                    zh: "登录",
                    fr: "Se connecter",
                    ja: "サインイン",
                    ru: "Войти",
                    es: "Iniciar sesión",
                    ko: "로그인",
                    de: "Anmelden"
                ),
                busy: busy,
                action: submit
            )
                .accessibilityIdentifier("lio.formal.code.submit")
        }
        .onChange(of: digits) { _, _ in failure = nil }
        .onAppear { focused = true }
        .onDisappear(perform: submission.cancel)
    }

    private var lead: String {
        if request.link {
            return language.pick(
                en: "This email already belongs to a Go2China account. Enter the code we sent to it to link this sign-in to that account.",
                zh: "这个邮箱已经有 Go2China 账号。请输入发到该邮箱的验证码，把这次登录关联到那个账号。",
                fr: "Cet e-mail appartient déjà à un compte Go2China. Saisissez le code envoyé à cette adresse pour associer cette connexion à ce compte.",
                ja: "このメールアドレスはすでに Go2China アカウントに登録されています。送信されたコードを入力して、このサインインを連携してください。",
                ru: "Эта почта уже привязана к аккаунту Go2China. Введите отправленный на неё код, чтобы связать этот вход с тем аккаунтом.",
                es: "Este correo ya pertenece a una cuenta de Go2China. Introduce el código que enviamos para vincular este inicio de sesión a esa cuenta.",
                ko: "이 이메일은 이미 Go2China 계정에 연결되어 있습니다. 이메일로 전송된 코드를 입력해 이번 로그인을 해당 계정에 연결하세요.",
                de: "Diese E-Mail-Adresse gehört bereits zu einem Go2China-Konto. Gib den dorthin gesendeten Code ein, um diese Anmeldung damit zu verknüpfen."
            )
        }
        guard let email = request.email else {
            return language.pick(
                en: "Enter the code we emailed you.",
                zh: "请输入邮件中的验证码。",
                fr: "Saisissez le code reçu par e-mail.",
                ja: "メールで届いたコードを入力してください。",
                ru: "Введите код из письма.",
                es: "Introduce el código que te enviamos por correo.",
                ko: "이메일로 받은 코드를 입력해 주세요.",
                de: "Gib den Code ein, den wir dir per E-Mail gesendet haben."
            )
        }
        return language.pick(
            en: "If \(email) can sign in, a code is on its way. Check your inbox and spam folder.",
            zh: "如果 \(email) 可以登录，验证码已发出。请查看收件箱和垃圾邮件。",
            fr: "Si \(email) peut se connecter, un code est en route. Vérifiez votre boîte de réception et vos spams.",
            ja: "\(email) でサインインできる場合、コードを送信しています。受信トレイと迷惑メールフォルダをご確認ください。",
            ru: "Если для \(email) доступен вход, код уже в пути. Проверьте «Входящие» и «Спам».",
            es: "Si \(email) puede iniciar sesión, hay un código en camino. Revisa tu bandeja de entrada y spam.",
            ko: "\(email)로 로그인할 수 있다면 코드가 발송되었습니다. 받은편지함과 스팸함을 확인해 주세요.",
            de: "Wenn sich \(email) anmelden kann, ist ein Code unterwegs. Prüfe dein Postfach und den Spam-Ordner."
        )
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
