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
    static func tagline(_ l: LioLanguage) -> String { l.text("Your local helper in China", "你在中国的本地助手") }
    static func email(_ l: LioLanguage) -> String { l.text("Email", "邮箱") }
    static func password(_ l: LioLanguage) -> String { l.text("Password", "密码") }
    static func newPassword(_ l: LioLanguage) -> String { l.text("New password", "新密码") }
    static func forgot(_ l: LioLanguage) -> String { l.text("Forgot password?", "忘记密码？") }
    static func newHere(_ l: LioLanguage) -> String { l.text("New here?", "还没有账号？") }
    static func register(_ l: LioLanguage) -> String { l.text("Register", "注册") }
    static func invite(_ l: LioLanguage) -> String { l.text("Use an invite code", "使用内部测试邀请码") }
    static func signIn(_ l: LioLanguage) -> String { l.text("Sign in", "登录") }
    static func divider(_ l: LioLanguage) -> String { l.text("or continue with", "或使用以下方式") }
    static func legalLead(_ l: LioLanguage) -> String { l.text("By continuing you agree to the ", "继续即表示你同意 ") }
    static func terms(_ l: LioLanguage) -> String { l.text("Terms of Service", "服务条款") }
    static func legalJoin(_ l: LioLanguage) -> String { l.text(" and the ", " 和 ") }
    static func privacy(_ l: LioLanguage) -> String { l.text("Privacy Policy", "隐私政策") }
    static func legalEnd(_ l: LioLanguage) -> String { l.text(".", "") }
    static func showPassword(_ l: LioLanguage) -> String { l.text("Show password", "显示密码") }
    static func hidePassword(_ l: LioLanguage) -> String { l.text("Hide password", "隐藏密码") }
    static func photoCredits(_ l: LioLanguage) -> String { l.text("Photo credits", "照片来源") }
    static func language(_ l: LioLanguage) -> String { l.text("Language", "语言") }
    static func comingSoonPassword(_ l: LioLanguage) -> String {
        l.text("Signing in with email and password is coming soon. For now, please use your internal test invitation code.",
               "邮箱密码登录即将开放，请先使用内部测试邀请码。")
    }

    // Register, reset and code pages (SPEC §8).
    static func registerTitle(_ l: LioLanguage) -> String { l.text("Create your account", "创建账号") }
    static func resetTitle(_ l: LioLanguage) -> String { l.text("Reset your password", "重设密码") }
    static func registerLead(_ l: LioLanguage) -> String {
        l.text("Sign up with email. We’ll send a code to make sure it’s you.", "用邮箱注册，我们会发验证码确认是你本人。")
    }
    static func resetLead(_ l: LioLanguage) -> String {
        l.text("Enter your email and a new password. It takes effect once you verify, and signs you out on other devices.",
               "输入注册邮箱和新密码，验证后生效。其他设备上的登录会退出。")
    }
    static func createPassword(_ l: LioLanguage) -> String { l.text("Create a password", "设置密码") }
    static func rule(_ rule: LioPasswordRule, _ l: LioLanguage) -> String {
        switch rule {
        case .length: l.text("At least 8 characters", "至少 8 个字符")
        case .email: l.text("Not the same as your email", "不能和邮箱相同")
        case .common: l.text("Not a common password", "不是常见密码")
        }
    }
    static func sendCode(_ l: LioLanguage) -> String { l.text("Send code", "发送验证码") }
    static func haveAccount(_ l: LioLanguage) -> (lead: String, action: String) {
        (l.text("Already have an account?", "已有账号？"), l.text("Sign in", "登录"))
    }
    static func remembered(_ l: LioLanguage) -> (lead: String, action: String) {
        (l.text("Remembered it?", "想起来了？"), l.text("Back to sign in", "返回登录"))
    }
    static func codeTitle(_ l: LioLanguage) -> String { l.text("Enter the code", "输入验证码") }
    static func codeSentTo(_ l: LioLanguage) -> String { l.text("Sent to ", "已发送到 ") }
    static func codeExpiry(_ l: LioLanguage) -> String { l.text("It expires in 10 minutes", "10 分钟内有效") }
    static func code(_ l: LioLanguage) -> String { l.text("6-digit code", "6 位验证码") }
    static func paste(_ l: LioLanguage) -> String { l.text("Paste", "粘贴") }
    static func resend(_ l: LioLanguage) -> String { l.text("Resend", "重新发送") }
    static func resendIn(_ l: LioLanguage, seconds: Int) -> String {
        l.text("Resend in \(seconds)s", "\(seconds) 秒后可重新发送")
    }
    static func verify(_ l: LioLanguage) -> String { l.text("Verify and sign in", "验证并登录") }
    static func signingIn(_ l: LioLanguage) -> String { l.text("Signing in…", "正在登录…") }
    static func otherEmail(_ l: LioLanguage) -> String { l.text("Use a different email", "换个邮箱") }
    static func spamHint(_ l: LioLanguage) -> String { l.text("Didn’t get it? Check your spam folder.", "没收到？看看垃圾邮件文件夹。") }
    /// A wrong code (the server's one 401 for wrong, expired or spent): tries left out of the code's 5
    /// (ACCOUNT-SIGNIN@1), counted on this device; none left means a new code is needed.
    static func wrongCode(_ l: LioLanguage, left: Int) -> String {
        left > 0 ? l.text(left == 1 ? "That code isn’t right. 1 try left." : "That code isn’t right. \(left) tries left.",
                          "验证码不对，还可以再试 \(left) 次。")
                 : l.text("That code no longer works. Send a new one.", "这个验证码已失效，请重新发送。")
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
