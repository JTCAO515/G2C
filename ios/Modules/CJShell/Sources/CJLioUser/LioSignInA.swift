import Foundation

/// Sign-in design A, "photo wall + floating Lio" (JT 2026-12-08; coord/design-signin-A/SPEC.md). It replaces the
/// #1891 welcome page only when the build says `G2CSignInAEnabled = YES` (and the #1891 screen itself is on). Off by
/// default and not in the release list: `G2CNewSignInScreenEnabled` is already on in TestFlight builds, so design A
/// needs its own switch to stay hidden until JT turns it on.
enum LioSignInAFeature {
    static let infoKey = "G2CSignInAEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    static var enabledInBuild: Bool {
        if enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) { return true }
        #if DEBUG
        return ProcessInfo.processInfo.arguments.contains("--lio-signin-a-preview")
        #else
        return false
        #endif
    }
}

// MARK: - Lio's face

/// Lio's expressions on the sign-in page (SPEC §4). Priority, highest first: privacy > blink > happy / shy > normal.
/// DEBUG UI tests only (`--lio-signin-a-probe`): Lio's state as the heading's accessibility value, because the
/// face itself is hidden from VoiceOver. Never on in release builds.
enum LioSignInAProbe {
    static var on: Bool {
        #if DEBUG
        ProcessInfo.processInfo.arguments.contains("--lio-signin-a-probe")
        #else
        false
        #endif
    }

    static func value(privacy: Bool, paused: Bool) -> String { "privacy=\(privacy ? 1 : 0) paused=\(paused ? 1 : 0)" }
}

enum LioSignInAExpression: Sendable, Equatable {
    case normal, privacy, blink, happy, shy
}

/// A mood started by touching Lio. Only one at a time; a new one replaces the old.
enum LioSignInAMood: Sendable, Equatable {
    case happy, shy
}

/// What the eyelids, blush and head do for one expression. `closed` and `lower` are 0…1 (SPEC §4 table);
/// `rotation` is in degrees and `drop` in points at 220 pt (scaled with the avatar).
struct LioSignInAFace: Sendable, Equatable {
    var closed: Double
    var lower: Double
    var blush: Double
    var rotation: Double
    var drop: Double
}

enum LioSignInAExpressions {
    /// The pure mapping from expression to face (SPEC §4 table).
    static func face(_ expression: LioSignInAExpression) -> LioSignInAFace {
        switch expression {
        case .normal: .init(closed: 0, lower: 0, blush: 0, rotation: 0, drop: 0)
        case .privacy: .init(closed: 1, lower: 0, blush: 0, rotation: 0, drop: 0)
        // A blink keeps the lower lid where it was; the caller passes the underlying face's lower value.
        case .blink: .init(closed: 1, lower: 0, blush: 0, rotation: 0, drop: 0)
        case .happy: .init(closed: 0.5, lower: 0.32, blush: 0, rotation: 0, drop: 0)
        case .shy: .init(closed: 0.45, lower: 0.15, blush: 1, rotation: -8, drop: 4)
        }
    }

    /// Which expression wins. A blink never happens while Lio is not looking (privacy).
    static func resolve(privacy: Bool, blinking: Bool, mood: LioSignInAMood?) -> LioSignInAExpression {
        if privacy { return .privacy }
        if blinking { return .blink }
        switch mood {
        case .happy: return .happy
        case .shy: return .shy
        case nil: return .normal
        }
    }

    /// The face actually drawn: a blink closes the upper lid over whatever mood is showing and keeps its lower lid,
    /// blush and tilt ("lower: —" in the SPEC table).
    static func shownFace(privacy: Bool, blinking: Bool, mood: LioSignInAMood?) -> LioSignInAFace {
        let expression = resolve(privacy: privacy, blinking: blinking, mood: mood)
        guard expression == .blink else { return face(expression) }
        var under = face(resolve(privacy: false, blinking: false, mood: mood))
        under.closed = 1
        return under
    }

    // Timings (seconds).
    static let blinkInterval: ClosedRange<Double> = 2.4...5.6
    static let blinkClosed = 0.13
    static let doubleBlinkChance = 0.3
    static let doubleBlinkGap = 0.17
    static let doubleBlinkClosed = 0.12
    static let longPress = 0.55
    static let happyDuration = 1.4
    static let shyDuration = 2.2
    static let bounceDuration = 0.62
    static let sparkleDuration = 1.2
    static let upperLidAnimation = 0.11
    static let lowerLidAnimation = 0.22
    static let blushAnimation = 0.3
    /// With Reduce Motion the lids and blush fade instead of moving.
    static let reducedFade = 0.15

    /// The wait before the next blink for a uniform random number in 0..<1.
    static func blinkDelay(random unit: Double) -> Double {
        let clamped = min(max(unit, 0), 1)
        return blinkInterval.lowerBound + clamped * (blinkInterval.upperBound - blinkInterval.lowerBound)
    }

    /// Whether a blink is followed by a second one, for a uniform random number in 0..<1.
    static func doubles(random unit: Double) -> Bool { unit < doubleBlinkChance }
}

// MARK: - Eyelid geometry (eyelids-2048.svg, 2048 space)

enum LioSignInAEyelids {
    static let canvas: Double = 2048
    static let eyes: [(x: Double, y: Double)] = [(640, 1223), (1417, 1223)]
    static let eyeRadius = (x: 162.0, y: 152.0)
    /// Upper lid: translateY = −(1 − closed) × 320. Lower lid: translateY = (1 − lower) × 260.
    static func upperOffset(closed: Double) -> Double { -(1 - closed) * 320 }
    static func lowerOffset(lower: Double) -> Double { (1 - lower) * 260 }
    static let blush: [(x: Double, y: Double)] = [(470, 1530), (1578, 1530)]
    static let blushSize = (width: 170.0, height: 110.0)
    static let lidColors: [UInt32] = [0xE5403F, 0xC21D24, 0x9E1219]
    static let furColors: [UInt32] = [0xFFF6EC, 0xEBD6C1]
    static let furEdge: UInt32 = 0xFFF8F0
    static let blushColor: UInt32 = 0xFF7B8A
    static let sparkle: UInt32 = 0xFFD36E
}

// MARK: - Photo wall (SPEC §1)

enum LioSignInAWall {
    static let rows = 7
    static let perRow = 6
    static let tile = (width: 112.0, height: 134.0)
    static let gap = 12.0
    static let step = tile.width + gap  // 124
    static let rowGap = 12.0
    static let speed = 9.0  // pt/s
    static let stage = (width: 760.0, height: 1080.0)
    static let angle = -10.0
    static let base: UInt32 = 0x141414

    /// Seconds for one full loop of a row with `count` photos.
    static func period(count: Int = perRow) -> Double { Double(count) * step / speed }

    /// How far a row's strip has moved left of its start, in 0..<rowWidth, after `time` seconds. Even rows move left,
    /// odd rows right; row r starts r/7 of a loop later.
    static func offset(row: Int, time: Double, count: Int = perRow) -> Double {
        let width = Double(count) * step
        let loops = time / period(count: count) + Double(row) / Double(rows)
        let phase = loops - loops.rounded(.down)
        return row.isMultiple(of: 2) ? phase * width : (1 - phase) * width
    }

    /// The photos of each row, 7 × 6, all different: photo i goes to row i mod 7.
    static func rowPhotos(_ names: [String] = LioSignInAPhotos.all.map(\.name)) -> [[String]] {
        (0..<rows).map { row in names.enumerated().filter { $0.offset % rows == row }.map(\.element) }
    }

    /// The scrim over the wall, top to bottom: (location, colour, alpha).
    static let mask: [(location: Double, rgb: UInt32, alpha: Double)] = [
        (0, 0x000000, 0.15), (0.22, 0x000000, 0), (0.52, 0x0C080E, 0.72), (1, 0x0C080E, 0.90),
    ]

    /// The darker scrim of the register, reset and code pages, which carry more text (SPEC §8).
    static let pageMask: [(location: Double, rgb: UInt32, alpha: Double)] = [
        (0, 0x0C080E, 0.45), (0.18, 0x0C080E, 0.55), (0.40, 0x0C080E, 0.80), (1, 0x0C080E, 0.92),
    ]

    /// The scrim's alpha at a height fraction (0 top, 1 bottom).
    static func maskAlpha(at fraction: Double, stops: [(location: Double, rgb: UInt32, alpha: Double)] = mask) -> Double {
        let f = min(max(fraction, 0), 1)
        for (a, b) in zip(stops, stops.dropFirst()) where f <= b.location {
            let t = (f - a.location) / (b.location - a.location)
            return a.alpha + (b.alpha - a.alpha) * t
        }
        return stops.last!.alpha
    }
}

// MARK: - Colours and contrast (SPEC §1, §3)

/// The page is the same in light and dark mode: white text on photos under a dark scrim.
enum LioSignInAColors {
    static let fieldGlass: (rgb: UInt32, alpha: Double) = (0x28202C, 0.45)
    static let roundGlass: (rgb: UInt32, alpha: Double) = (0x1C161E, 0.42)
    static let materialOpacity = 0.6
    static let primary: UInt32 = 0xC0352B
    /// White at these opacities.
    static let placeholder = 0.78
    static let tagline = 0.88
    static let helper = 0.85
    static let divider = 0.70
    static let invite = 0.70
    static let legal = 0.65
    static let fieldStroke = 0.22
    static let fieldFocusStroke = 0.60
    static let fieldFocusRing = 0.12
    /// A soft dark halo behind the wordmark and tagline. They sit where the scrim is still thin (about 35% of the
    /// height), so on a near-white photo white text would fall below 4.5:1 without it.
    static let brandHalo = 0.40
    /// Where each text sits on a 390 × 844 screen, as a height fraction (for the contrast check).
    static let taglineHeight = 0.37
    static let fieldHeight = 0.56
    static let helperHeight = 0.70
    static let legalHeight = 0.95

    // Register, reset and code pages (SPEC §8).
    /// Rule ticks and code boxes: met / success green, failure red, failure text.
    static let ruleMet: UInt32 = 0x5BC98A
    static let ruleFailed: UInt32 = 0xFF8A80
    static let failureText: UInt32 = 0xFFB3AB
    static let rulePending = 0.45
    static let lead = 0.80
    static let successFill = 0.16
    /// The primary button while its conditions are not met.
    static let primaryDimmed = 0.45
    static let primaryDimmedText = 0.60
}

// MARK: - Copy (SPEC §5)

enum LioSignInACopy {
    static func tagline(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Your local helper in China"
        case .chinese: "你在中国的本地助手"
        case .french: "Votre aide locale en Chine"
        case .japanese: "中国でのローカルアシスタント"
        case .russian: "Ваш местный помощник в Китае"
        case .spanish: "Tu asistente local en China"
        case .korean: "중국에서의 현지 도우미"
        case .german: "Dein lokaler Helfer in China"
        }
    }
    static func email(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Email"
        case .chinese: "邮箱"
        case .french: "E-mail"
        case .japanese: "メールアドレス"
        case .russian: "Эл. почта"
        case .spanish: "Correo electrónico"
        case .korean: "이메일"
        case .german: "E-Mail"
        }
    }
    static func password(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Password"
        case .chinese: "密码"
        case .french: "Mot de passe"
        case .japanese: "パスワード"
        case .russian: "Пароль"
        case .spanish: "Contraseña"
        case .korean: "비밀번호"
        case .german: "Passwort"
        }
    }
    static func newPassword(_ l: LioLanguage) -> String {
        switch l {
        case .english: "New password"
        case .chinese: "新密码"
        case .french: "Nouveau mot de passe"
        case .japanese: "新しいパスワード"
        case .russian: "Новый пароль"
        case .spanish: "Nueva contraseña"
        case .korean: "새 비밀번호"
        case .german: "Neues Passwort"
        }
    }
    static func forgot(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Forgot password?"
        case .chinese: "忘记密码？"
        case .french: "Mot de passe oublié ?"
        case .japanese: "パスワードをお忘れですか？"
        case .russian: "Забыли пароль?"
        case .spanish: "¿Olvidaste tu contraseña?"
        case .korean: "비밀번호를 잊으셨나요?"
        case .german: "Passwort vergessen?"
        }
    }
    static func newHere(_ l: LioLanguage) -> String {
        switch l {
        case .english: "New here?"
        case .chinese: "还没有账号？"
        case .french: "Nouveau ici ?"
        case .japanese: "初めてですか？"
        case .russian: "Впервые здесь?"
        case .spanish: "¿Nuevo aquí?"
        case .korean: "처음이신가요?"
        case .german: "Neu hier?"
        }
    }
    static func register(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Register"
        case .chinese: "注册"
        case .french: "Créer un compte"
        case .japanese: "新規登録"
        case .russian: "Регистрация"
        case .spanish: "Registrarse"
        case .korean: "회원가입"
        case .german: "Registrieren"
        }
    }
    static func invite(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Use an invite code"
        case .chinese: "使用内部测试邀请码"
        case .french: "Utiliser un code d’invitation"
        case .japanese: "招待コードを使う"
        case .russian: "Войти по коду приглашения"
        case .spanish: "Usar un código de invitación"
        case .korean: "초대 코드 사용하기"
        case .german: "Einladungscode verwenden"
        }
    }
    static func signIn(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Sign in"
        case .chinese: "登录"
        case .french: "Se connecter"
        case .japanese: "サインイン"
        case .russian: "Войти"
        case .spanish: "Iniciar sesión"
        case .korean: "로그인"
        case .german: "Anmelden"
        }
    }
    static func divider(_ l: LioLanguage) -> String {
        switch l {
        case .english: "or continue with"
        case .chinese: "或使用以下方式"
        case .french: "ou continuer avec"
        case .japanese: "または別の方法で続行"
        case .russian: "или продолжить через"
        case .spanish: "o continúa con"
        case .korean: "또는 다음으로 계속"
        case .german: "oder weiter mit"
        }
    }
    static func legalLead(_ l: LioLanguage) -> String {
        switch l {
        case .english: "By continuing you agree to the "
        case .chinese: "继续即表示你同意 "
        case .french: "En continuant, vous acceptez les "
        case .japanese: "続行することで、"
        case .russian: "Продолжая, вы принимаете "
        case .spanish: "Al continuar, aceptas los "
        case .korean: "계속하면 다음 약관에 동의하게 됩니다: "
        case .german: "Mit dem Fortfahren stimmst du den "
        }
    }
    static func terms(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Terms of Service"
        case .chinese: "服务条款"
        case .french: "Conditions d’utilisation"
        case .japanese: "利用規約"
        case .russian: "Условия использования"
        case .spanish: "Términos del servicio"
        case .korean: "서비스 이용약관"
        case .german: "Nutzungsbedingungen"
        }
    }
    static func legalJoin(_ l: LioLanguage) -> String {
        switch l {
        case .english: " and the "
        case .chinese: " 和 "
        case .french: " et la "
        case .japanese: " および "
        case .russian: " и "
        case .spanish: " y la "
        case .korean: " 및 "
        case .german: " und der "
        }
    }
    static func privacy(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Privacy Policy"
        case .chinese: "隐私政策"
        case .french: "Politique de confidentialité"
        case .japanese: "プライバシーポリシー"
        case .russian: "Политику конфиденциальности"
        case .spanish: "Política de privacidad"
        case .korean: "개인정보 처리방침"
        case .german: "Datenschutzerklärung"
        }
    }
    static func legalEnd(_ l: LioLanguage) -> String {
        switch l {
        case .english: "."
        case .chinese: ""
        case .french: "."
        case .japanese: "に同意したことになります。"
        case .russian: "."
        case .spanish: "."
        case .korean: "."
        case .german: " zu."
        }
    }
    static func showPassword(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Show password"
        case .chinese: "显示密码"
        case .french: "Afficher le mot de passe"
        case .japanese: "パスワードを表示"
        case .russian: "Показать пароль"
        case .spanish: "Mostrar contraseña"
        case .korean: "비밀번호 보기"
        case .german: "Passwort anzeigen"
        }
    }
    static func hidePassword(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Hide password"
        case .chinese: "隐藏密码"
        case .french: "Masquer le mot de passe"
        case .japanese: "パスワードを隠す"
        case .russian: "Скрыть пароль"
        case .spanish: "Ocultar contraseña"
        case .korean: "비밀번호 숨기기"
        case .german: "Passwort ausblenden"
        }
    }
    static func photoCredits(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Photo credits"
        case .chinese: "照片来源"
        case .french: "Crédits photo"
        case .japanese: "写真クレジット"
        case .russian: "Источники фото"
        case .spanish: "Créditos de fotos"
        case .korean: "사진 출처"
        case .german: "Bildnachweise"
        }
    }
    static func language(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Language"
        case .chinese: "语言"
        case .french: "Langue"
        case .japanese: "言語"
        case .russian: "Язык"
        case .spanish: "Idioma"
        case .korean: "언어"
        case .german: "Sprache"
        }
    }
    static func comingSoonPassword(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Signing in with email and password is coming soon. For now, please use your internal test invitation code."
        case .chinese: "邮箱密码登录即将开放，请先使用内部测试邀请码。"
        case .french: "La connexion par e-mail et mot de passe arrive bientôt. Pour l’instant, utilisez votre code d’invitation."
        case .japanese: "メールとパスワードでのサインインは近日公開です。現在は招待コードをご利用ください。"
        case .russian: "Вход по почте и паролю скоро появится. Пока используйте код приглашения для теста."
        case .spanish: "El inicio con correo y contraseña llegará pronto. Por ahora, usa tu código de invitación."
        case .korean: "이메일과 비밀번호 로그인은 곧 지원됩니다. 지금은 초대 코드를 사용해 주세요."
        case .german: "Die Anmeldung mit E-Mail und Passwort kommt bald. Nutze vorerst deinen internen Test-Einladungscode."
        }
    }
    static func comingSoonTitle(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Coming soon"
        case .chinese: "即将开放"
        case .french: "Bientôt disponible"
        case .japanese: "近日公開"
        case .russian: "Скоро"
        case .spanish: "Próximamente"
        case .korean: "곧 제공"
        case .german: "Demnächst"
        }
    }
    static func useInviteCode(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Use invitation code"
        case .chinese: "使用邀请码"
        case .french: "Utiliser un code d’invitation"
        case .japanese: "招待コードを使う"
        case .russian: "Использовать код приглашения"
        case .spanish: "Usar código de invitación"
        case .korean: "초대 코드 사용"
        case .german: "Einladungscode nutzen"
        }
    }
    static func ok(_ l: LioLanguage) -> String {
        switch l {
        case .english: "OK"
        case .chinese: "好"
        case .french: "OK"
        case .japanese: "OK"
        case .russian: "ОК"
        case .spanish: "OK"
        case .korean: "확인"
        case .german: "OK"
        }
    }
    static func close(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Close"
        case .chinese: "关闭"
        case .french: "Fermer"
        case .japanese: "閉じる"
        case .russian: "Закрыть"
        case .spanish: "Cerrar"
        case .korean: "닫기"
        case .german: "Schließen"
        }
    }
    static func done(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Done"
        case .chinese: "完成"
        case .french: "Terminé"
        case .japanese: "完了"
        case .russian: "Готово"
        case .spanish: "Listo"
        case .korean: "완료"
        case .german: "Fertig"
        }
    }
    static func creditsIntro(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Photos on the sign-in screen, resized and cropped; otherwise unchanged."
        case .chinese: "登录页照片，仅缩放和裁切，未做其他修改。"
        case .french: "Photos de l’écran de connexion, redimensionnées et recadrées ; sinon inchangées."
        case .japanese: "サインイン画面の写真はサイズ調整と切り抜きのみで、その他の編集は行っていません。"
        case .russian: "Фотографии на экране входа изменены только по размеру и кадрированию."
        case .spanish: "Fotos de la pantalla de inicio, redimensionadas y recortadas; sin otros cambios."
        case .korean: "로그인 화면 사진은 크기 조정과 자르기만 했으며 그 외에는 변경하지 않았습니다."
        case .german: "Fotos auf dem Anmeldebildschirm, nur skaliert und zugeschnitten; ansonsten unverändert."
        }
    }
    static func source(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Source"
        case .chinese: "出处"
        case .french: "Source"
        case .japanese: "出典"
        case .russian: "Источник"
        case .spanish: "Fuente"
        case .korean: "출처"
        case .german: "Quelle"
        }
    }
    static func rulePending(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Not yet"
        case .chinese: "未满足"
        case .french: "Pas encore"
        case .japanese: "未達"
        case .russian: "Пока нет"
        case .spanish: "Aún no"
        case .korean: "미충족"
        case .german: "Noch offen"
        }
    }
    static func ruleMet(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Met"
        case .chinese: "已满足"
        case .french: "Rempli"
        case .japanese: "達成"
        case .russian: "Выполнено"
        case .spanish: "Cumplido"
        case .korean: "충족"
        case .german: "Erfüllt"
        }
    }
    static func ruleFailed(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Not met"
        case .chinese: "不符合"
        case .french: "Non conforme"
        case .japanese: "条件外"
        case .russian: "Не соответствует"
        case .spanish: "No cumple"
        case .korean: "조건 불충족"
        case .german: "Nicht erfüllt"
        }
    }
    static func languageShortTag(_ l: LioLanguage) -> String {
        switch l {
        case .english: "EN"
        case .chinese: "中文"
        case .french: "FR"
        case .japanese: "日本語"
        case .russian: "RU"
        case .spanish: "ES"
        case .korean: "한국어"
        case .german: "DE"
        }
    }

    // Register, reset and code pages (SPEC §8).
    static func registerTitle(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Create your account"
        case .chinese: "创建账号"
        case .french: "Créez votre compte"
        case .japanese: "アカウントを作成"
        case .russian: "Создайте аккаунт"
        case .spanish: "Crea tu cuenta"
        case .korean: "계정 만들기"
        case .german: "Konto erstellen"
        }
    }
    static func resetTitle(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Reset your password"
        case .chinese: "重设密码"
        case .french: "Réinitialisez votre mot de passe"
        case .japanese: "パスワードを再設定"
        case .russian: "Сбросьте пароль"
        case .spanish: "Restablece tu contraseña"
        case .korean: "비밀번호 재설정"
        case .german: "Passwort zurücksetzen"
        }
    }
    static func registerLead(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Sign up with email. We’ll send a code to make sure it’s you."
        case .chinese: "用邮箱注册，我们会发验证码确认是你本人。"
        case .french: "Inscrivez-vous par e-mail. Nous enverrons un code pour confirmer que c’est bien vous."
        case .japanese: "メールで登録します。ご本人確認のため確認コードを送ります。"
        case .russian: "Зарегистрируйтесь по почте. Мы отправим код для подтверждения."
        case .spanish: "Regístrate con tu correo. Te enviaremos un código para confirmar que eres tú."
        case .korean: "이메일로 가입하세요. 본인 확인을 위해 인증 코드를 보내드립니다."
        case .german: "Registriere dich per E-Mail. Wir senden dir einen Code zur Bestätigung."
        }
    }
    static func resetLead(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Enter your email and a new password. It takes effect once you verify, and signs you out on other devices."
        case .chinese: "输入注册邮箱和新密码，验证后生效。其他设备上的登录会退出。"
        case .french: "Saisissez votre e-mail et un nouveau mot de passe. Il s’applique après confirmation et déconnecte vos autres appareils."
        case .japanese: "登録メールと新しいパスワードを入力してください。確認後に反映され、他の端末からはサインアウトされます。"
        case .russian: "Введите почту и новый пароль. Он вступит в силу после подтверждения и выйдет из аккаунта на других устройствах."
        case .spanish: "Introduce tu correo y una nueva contraseña. Se aplicará al confirmar y cerrará sesión en otros dispositivos."
        case .korean: "이메일과 새 비밀번호를 입력하세요. 인증 후 적용되며 다른 기기에서는 로그아웃됩니다."
        case .german: "Gib deine E-Mail-Adresse und ein neues Passwort ein. Es gilt nach der Bestätigung und meldet dich auf anderen Geräten ab."
        }
    }
    static func createPassword(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Create a password"
        case .chinese: "设置密码"
        case .french: "Créer un mot de passe"
        case .japanese: "パスワードを設定"
        case .russian: "Придумайте пароль"
        case .spanish: "Crea una contraseña"
        case .korean: "비밀번호 설정"
        case .german: "Passwort erstellen"
        }
    }
    static func rule(_ rule: LioPasswordRule, _ l: LioLanguage) -> String {
        switch rule {
        case .length:
            switch l {
            case .english: "At least 8 characters"
            case .chinese: "至少 8 个字符"
            case .french: "Au moins 8 caractères"
            case .japanese: "8 文字以上"
            case .russian: "Не менее 8 символов"
            case .spanish: "Al menos 8 caracteres"
            case .korean: "8자 이상"
            case .german: "Mindestens 8 Zeichen"
            }
        case .email:
            switch l {
            case .english: "Not the same as your email"
            case .chinese: "不能和邮箱相同"
            case .french: "Différent de votre e-mail"
            case .japanese: "メールアドレスと同じではないこと"
            case .russian: "Не совпадает с эл. почтой"
            case .spanish: "Distinta de tu correo"
            case .korean: "이메일과 같지 않음"
            case .german: "Nicht identisch mit deiner E-Mail"
            }
        case .common:
            switch l {
            case .english: "Not a common password"
            case .chinese: "不是常见密码"
            case .french: "Pas un mot de passe courant"
            case .japanese: "よくあるパスワードではないこと"
            case .russian: "Не распространённый пароль"
            case .spanish: "No es una contraseña común"
            case .korean: "흔한 비밀번호가 아님"
            case .german: "Kein gebräuchliches Passwort"
            }
        }
    }
    static func sendCode(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Send code"
        case .chinese: "发送验证码"
        case .french: "Envoyer le code"
        case .japanese: "コードを送信"
        case .russian: "Отправить код"
        case .spanish: "Enviar código"
        case .korean: "코드 보내기"
        case .german: "Code senden"
        }
    }
    static func haveAccount(_ l: LioLanguage) -> (lead: String, action: String) {
        switch l {
        case .english: ("Already have an account?", "Sign in")
        case .chinese: ("已有账号？", "登录")
        case .french: ("Déjà un compte ?", "Se connecter")
        case .japanese: ("すでにアカウントをお持ちですか？", "サインイン")
        case .russian: ("Уже есть аккаунт?", "Войти")
        case .spanish: ("¿Ya tienes cuenta?", "Iniciar sesión")
        case .korean: ("이미 계정이 있으신가요?", "로그인")
        case .german: ("Schon ein Konto?", "Anmelden")
        }
    }
    static func remembered(_ l: LioLanguage) -> (lead: String, action: String) {
        switch l {
        case .english: ("Remembered it?", "Back to sign in")
        case .chinese: ("想起来了？", "返回登录")
        case .french: ("Retrouvé ?", "Retour à la connexion")
        case .japanese: ("思い出しましたか？", "サインインに戻る")
        case .russian: ("Вспомнили?", "Вернуться ко входу")
        case .spanish: ("¿La recordaste?", "Volver a iniciar sesión")
        case .korean: ("기억나셨나요?", "로그인으로 돌아가기")
        case .german: ("Wieder eingefallen?", "Zurück zur Anmeldung")
        }
    }
    static func codeTitle(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Enter the code"
        case .chinese: "输入验证码"
        case .french: "Saisissez le code"
        case .japanese: "確認コードを入力"
        case .russian: "Введите код"
        case .spanish: "Introduce el código"
        case .korean: "인증 코드 입력"
        case .german: "Code eingeben"
        }
    }
    static func codeSentTo(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Sent to "
        case .chinese: "已发送到 "
        case .french: "Envoyé à "
        case .japanese: "送信先："
        case .russian: "Отправлено на "
        case .spanish: "Enviado a "
        case .korean: "전송 대상: "
        case .german: "Gesendet an "
        }
    }
    static func codeExpiry(_ l: LioLanguage) -> String {
        switch l {
        case .english: "It expires in 10 minutes"
        case .chinese: "10 分钟内有效"
        case .french: "Il expire dans 10 minutes"
        case .japanese: "10 分間有効です"
        case .russian: "Действует 10 минут"
        case .spanish: "Caduca en 10 minutos"
        case .korean: "10분 동안 유효합니다"
        case .german: "Gültig für 10 Minuten"
        }
    }
    static func code(_ l: LioLanguage) -> String {
        switch l {
        case .english: "6-digit code"
        case .chinese: "6 位验证码"
        case .french: "Code à 6 chiffres"
        case .japanese: "6 桁のコード"
        case .russian: "6-значный код"
        case .spanish: "Código de 6 dígitos"
        case .korean: "6자리 코드"
        case .german: "6-stelliger Code"
        }
    }
    static func paste(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Paste"
        case .chinese: "粘贴"
        case .french: "Coller"
        case .japanese: "貼り付け"
        case .russian: "Вставить"
        case .spanish: "Pegar"
        case .korean: "붙여넣기"
        case .german: "Einfügen"
        }
    }
    static func resend(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Resend"
        case .chinese: "重新发送"
        case .french: "Renvoyer"
        case .japanese: "再送"
        case .russian: "Отправить снова"
        case .spanish: "Reenviar"
        case .korean: "다시 보내기"
        case .german: "Erneut senden"
        }
    }
    static func resendIn(_ l: LioLanguage, seconds: Int) -> String {
        switch l {
        case .english: "Resend in \(seconds)s"
        case .chinese: "\(seconds) 秒后可重新发送"
        case .french: "Renvoyer dans \(seconds) s"
        case .japanese: "\(seconds) 秒後に再送できます"
        case .russian: "Повторно через \(seconds) с"
        case .spanish: "Reenviar en \(seconds) s"
        case .korean: "\(seconds)초 후 다시 보내기"
        case .german: "Erneut senden in \(seconds) s"
        }
    }
    static func verify(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Verify and sign in"
        case .chinese: "验证并登录"
        case .french: "Confirmer et se connecter"
        case .japanese: "確認してサインイン"
        case .russian: "Подтвердить и войти"
        case .spanish: "Confirmar e iniciar sesión"
        case .korean: "확인 후 로그인"
        case .german: "Bestätigen und anmelden"
        }
    }
    static func signingIn(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Signing in…"
        case .chinese: "正在登录…"
        case .french: "Connexion…"
        case .japanese: "サインイン中…"
        case .russian: "Вход…"
        case .spanish: "Iniciando sesión…"
        case .korean: "로그인 중…"
        case .german: "Anmeldung läuft…"
        }
    }
    static func otherEmail(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Use a different email"
        case .chinese: "换个邮箱"
        case .french: "Utiliser un autre e-mail"
        case .japanese: "別のメールアドレスを使う"
        case .russian: "Другая эл. почта"
        case .spanish: "Usar otro correo"
        case .korean: "다른 이메일 사용"
        case .german: "Andere E-Mail verwenden"
        }
    }
    static func spamHint(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Didn’t get it? Check your spam folder."
        case .chinese: "没收到？看看垃圾邮件文件夹。"
        case .french: "Rien reçu ? Vérifiez vos spams."
        case .japanese: "届きませんか？迷惑メールフォルダをご確認ください。"
        case .russian: "Не пришло? Проверьте папку «Спам»."
        case .spanish: "¿No lo recibiste? Revisa la carpeta de spam."
        case .korean: "받지 못하셨나요? 스팸함을 확인해 주세요."
        case .german: "Nichts erhalten? Schau in deinen Spam-Ordner."
        }
    }
    /// A wrong code (the server's one 401 for wrong, expired or spent): tries left out of the code's 5
    /// (ACCOUNT-SIGNIN@1), counted on this device; none left means a new code is needed.
    static func wrongCode(_ l: LioLanguage, left: Int) -> String {
        guard left > 0 else {
            return switch l {
            case .english: "That code no longer works. Send a new one."
            case .chinese: "这个验证码已失效，请重新发送。"
            case .french: "Ce code n’est plus valide. Envoyez-en un nouveau."
            case .japanese: "このコードは無効になりました。新しいコードを送信してください。"
            case .russian: "Этот код больше не действует. Отправьте новый."
            case .spanish: "Ese código ya no sirve. Envía uno nuevo."
            case .korean: "이 코드는 더 이상 유효하지 않습니다. 새 코드를 보내 주세요."
            case .german: "Dieser Code ist nicht mehr gültig. Fordere einen neuen an."
            }
        }
        return switch l {
        case .english:
            LioLocalizer.interpolate(
                LioPluralForms(
                    one: "That code isn’t right. 1 try left.",
                    other: "That code isn’t right. {count} tries left."
                ).resolve(count: left, for: .english),
                arguments: ["count": String(left)]
            )
        case .chinese:
            "验证码不对，还可以再试 \(left) 次。"
        case .french:
            LioLocalizer.interpolate(
                LioPluralForms(
                    one: "Code incorrect. Il reste {count} essai.",
                    other: "Code incorrect. Il reste {count} essais."
                ).resolve(count: left, for: .french),
                arguments: ["count": String(left)]
            )
        case .japanese:
            "コードが違います。あと \(left) 回試せます。"
        case .russian:
            LioLocalizer.interpolate(
                LioPluralForms(
                    one: "Неверный код. Осталась {count} попытка.",
                    few: "Неверный код. Осталось {count} попытки.",
                    many: "Неверный код. Осталось {count} попыток.",
                    other: "Неверный код. Осталось {count} попыток."
                ).resolve(count: left, for: .russian),
                arguments: ["count": String(left)]
            )
        case .spanish:
            LioLocalizer.interpolate(
                LioPluralForms(
                    one: "Ese código no es correcto. Queda {count} intento.",
                    other: "Ese código no es correcto. Quedan {count} intentos."
                ).resolve(count: left, for: .spanish),
                arguments: ["count": String(left)]
            )
        case .korean:
            "코드가 맞지 않습니다. \(left)회 더 시도할 수 있습니다."
        case .german:
            LioLocalizer.interpolate(
                LioPluralForms(
                    one: "Dieser Code stimmt nicht. Noch {count} Versuch.",
                    other: "Dieser Code stimmt nicht. Noch {count} Versuche."
                ).resolve(count: left, for: .german),
                arguments: ["count": String(left)]
            )
        }
    }
}

// MARK: - Password input (local checks only; the server decides, ACCOUNT-SIGNIN@1.1)

/// How one password rule looks on the register and reset pages (SPEC §8): an empty circle until it can be judged,
/// a green tick once met, a red cross when broken (locally, or by the server's answer).
enum LioPasswordRuleState: Sendable, Equatable { case pending, met, failed }

enum LioPasswordInput {
    static let minimum = 8
    static let maximum = 128
    /// iOS password AutoFill rules for new passwords (`passwordRules`): length only, no composition rules (NIST
    /// 800-63B, PASSWORD-REQUIREMENTS.md).
    static let rules = "minlength: 8; maxlength: 128;"
    /// The code's attempts (ACCOUNT-SIGNIN@1: at most 5 per code).
    static let codeAttempts = 5

    /// Length as the server counts it: code points after NFKC.
    static func length(_ password: String) -> Int { password.precomposedStringWithCompatibilityMapping.unicodeScalars.count }

    /// A short built-in list, compared case-insensitively. The server has the full list and the last word.
    static let common: Set<String> = [
        "password", "password1", "password12", "password123", "password!", "passw0rd", "p@ssw0rd", "p@ssword",
        "12345678", "123456789", "1234567890", "0123456789", "87654321", "987654321", "11111111", "00000000",
        "88888888", "66666666", "99999999", "12121212", "11223344", "12341234", "123123123", "147258369",
        "qwertyui", "qwertyuiop", "qwerty123", "qwer1234", "1234qwer", "qwe123456", "123qweasd", "1q2w3e4r",
        "q1w2e3r4", "1qaz2wsx", "zaq12wsx", "asdfghjkl", "asdf1234", "zxcvbnm1", "abc12345", "abcd1234",
        "abc123456", "123456abc", "a1234567", "a12345678", "a123456789", "aa123456", "qq123456", "iloveyou",
        "iloveyou1", "woaini1314", "5201314520", "1314520520", "sunshine", "princess", "football", "baseball",
        "basketball", "superman", "batman123", "starwars", "whatever", "computer", "internet", "trustno1",
        "letmein1", "welcome1", "welcome123", "admin123", "administrator", "monkey123", "dragon123", "shadow123",
        "michael1", "jennifer", "master123", "football1", "charlie1", "changeme", "default1", "login123",
        "go2china", "go2china1", "go2china123", "lio12345",
    ]

    static func isCommon(_ password: String) -> Bool {
        common.contains(password.precomposedStringWithCompatibilityMapping.lowercased())
    }

    static func sameAsEmail(_ password: String, email: String) -> Bool {
        let address = email.trimmingCharacters(in: .whitespacesAndNewlines)
        return !address.isEmpty && password.precomposedStringWithCompatibilityMapping.trimmingCharacters(in: .whitespaces)
            .caseInsensitiveCompare(address) == .orderedSame
    }

    /// One rule's state for the typed password. `rejected` is the rule the server last refused this password for.
    static func state(_ rule: LioPasswordRule, password: String, email: String, rejected: LioPasswordRule?) -> LioPasswordRuleState {
        guard !password.isEmpty else { return .pending }
        if rejected == rule { return .failed }
        switch rule {
        case .length:
            let count = length(password)
            return count > maximum ? .failed : (count >= minimum ? .met : .pending)
        case .email: return sameAsEmail(password, email: email) ? .failed : .met
        case .common: return isCommon(password) ? .failed : .met
        }
    }

    /// The first broken rule, for the one-line reason under the list.
    static func broken(password: String, email: String, rejected: LioPasswordRule?) -> LioPasswordRule? {
        LioPasswordRule.allCases.first { state($0, password: password, email: email, rejected: rejected) == .failed }
    }

    /// "Send code" is live only once all three rules are met (SPEC §8).
    static func ready(password: String, email: String, rejected: LioPasswordRule?) -> Bool {
        LioPasswordRule.allCases.allSatisfy { state($0, password: password, email: email, rejected: rejected) == .met }
    }

    /// The code in typed, pasted or AutoFilled text, or nil when there is none to trust.
    /// - One six-digit group, single spaces or dashes allowed inside, standing alone (no digit next to it, not even
    ///   across one space or dash): "Go2China code 123 456" gives "123456", never the "2" of the brand name, and a
    ///   date such as "2026-12-08" or a phone number gives no group.
    /// - Otherwise only digits, spaces and dashes, at most six digits ("01 2" gives "012"). More than six is nil, so a
    ///   pasted phone or order number never fills the boxes; only `typing` (one key at a time) drops a 7th digit.
    /// - Anything else ("Go2China", two different codes) is nil.
    static func codeDigits(_ raw: String, typing: Bool = false) -> String? {
        let groups = codeGroup.matches(in: raw, range: NSRange(raw.startIndex..., in: raw)).compactMap { match in
            Range(match.range, in: raw).map { asciiDigits(raw[$0]) }
        }
        if Set(groups).count == 1, let only = groups.first { return only }
        guard groups.isEmpty,
              raw.unicodeScalars.allSatisfy({ (48...57).contains($0.value) || $0 == "-" || $0.properties.isWhitespace })
        else { return nil }
        let digits = asciiDigits(Substring(raw))
        guard digits.count <= 6 || typing else { return nil }
        return String(digits.prefix(6))
    }

    private static let codeGroup = try! NSRegularExpression(
        pattern: "(?<![0-9][ -]?)[0-9](?:[ -]?[0-9]){5}(?![ -]?[0-9])")

    private static func asciiDigits(_ text: Substring) -> String {
        String(text.unicodeScalars.filter { (48...57).contains($0.value) }.map { Character($0) })
    }
}
