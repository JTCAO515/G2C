import Foundation
import Testing
@testable import CJLioUser

/// Sign-in design A (coord/design-signin-A/SPEC.md §7.3): Lio's expressions, blinks, the photo wall and its credits,
/// the switch, contrast and the password input rules.
struct LioSignInATests {
    private static let shell = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
    private static let ios = shell.deletingLastPathComponent().deletingLastPathComponent()
    private static let repo = ios.deletingLastPathComponent()
    private static let resources = shell.appendingPathComponent("Sources/CJLioUser/Resources")

    // MARK: Switch

    @Test func switchIsOnOnlyForYesAndSetPerRelease() throws {
        #expect(LioSignInAFeature.infoKey == "G2CSignInAEnabled")
        #expect(LioSignInAFeature.enabled(infoValue: "YES"))
        for value: Any? in [nil, "", "NO", "yes", "1", true, 1, "$(G2C_SIGN_IN_A_ENABLED)"] {
            #expect(!LioSignInAFeature.enabled(infoValue: value), "\(String(describing: value))")
        }
        let plist = try String(contentsOf: Self.ios.appendingPathComponent("App/Info.plist"), encoding: .utf8)
        #expect(plist.contains("<key>G2CSignInAEnabled</key><string>$(G2C_SIGN_IN_A_ENABLED)</string>"))
        let project = try String(contentsOf: Self.ios.appendingPathComponent("CJProbeApp.xcodeproj/project.pbxproj"),
                                 encoding: .utf8)
        #expect(!project.contains("G2C_SIGN_IN_A_ENABLED"), "the setting stays unset in the project")
        let manifest = try #require(JSONSerialization.jsonObject(with: Data(contentsOf:
            Self.repo.appendingPathComponent("tooling/release/app_flags.json"))) as? [String: Any])
        let flags = try #require(manifest["flags"] as? [[String: String]])
        #expect(flags.contains(["setting": "G2C_SIGN_IN_A_ENABLED", "plist": "G2CSignInAEnabled"]))
        let on = try #require((manifest["release"] as? [String: Any])?["on"] as? [String])
        // Turning design A on for a TestFlight build is a per-build decision: 总控 12-08 为内部构建 61 定，用于 JT 真机验收正式登录；只发 TestFlight 内部组.
        #expect(on.contains("G2C_SIGN_IN_A_ENABLED"))
    }

    // MARK: Expressions

    @Test func expressionTableMatchesTheSpec() {
        typealias E = LioSignInAExpressions
        #expect(E.face(.normal) == .init(closed: 0, lower: 0, blush: 0, rotation: 0, drop: 0))
        #expect(E.face(.privacy) == .init(closed: 1, lower: 0, blush: 0, rotation: 0, drop: 0))
        #expect(E.face(.blink).closed == 1)
        #expect(E.face(.happy) == .init(closed: 0.5, lower: 0.32, blush: 0, rotation: 0, drop: 0))
        #expect(E.face(.shy) == .init(closed: 0.45, lower: 0.15, blush: 1, rotation: -8, drop: 4))
    }

    @Test func privacyWinsOverBlinkAndBlinkOverMoods() {
        typealias E = LioSignInAExpressions
        for blinking in [false, true] {
            for mood: LioSignInAMood? in [nil, .happy, .shy] {
                #expect(E.resolve(privacy: true, blinking: blinking, mood: mood) == .privacy)
                #expect(E.shownFace(privacy: true, blinking: blinking, mood: mood) == E.face(.privacy))
            }
        }
        #expect(E.resolve(privacy: false, blinking: true, mood: .happy) == .blink)
        #expect(E.resolve(privacy: false, blinking: true, mood: nil) == .blink)
        #expect(E.resolve(privacy: false, blinking: false, mood: .happy) == .happy)
        #expect(E.resolve(privacy: false, blinking: false, mood: .shy) == .shy)
        #expect(E.resolve(privacy: false, blinking: false, mood: nil) == .normal)
        // A blink over a mood closes the upper lid and keeps the rest of that mood ("lower: —").
        let shyBlink = E.shownFace(privacy: false, blinking: true, mood: .shy)
        #expect(shyBlink.closed == 1 && shyBlink.lower == 0.15 && shyBlink.blush == 1 && shyBlink.rotation == -8)
        #expect(E.shownFace(privacy: false, blinking: true, mood: nil) == .init(closed: 1, lower: 0, blush: 0, rotation: 0, drop: 0))
    }

    @Test func blinkIntervalsStayIn2Point4To5Point6Seconds() {
        typealias E = LioSignInAExpressions
        #expect(E.blinkDelay(random: 0) == 2.4)
        #expect(abs(E.blinkDelay(random: 1) - 5.6) < 1e-9)
        #expect(E.blinkDelay(random: -3) == 2.4)
        #expect(abs(E.blinkDelay(random: 7) - 5.6) < 1e-9)
        for _ in 0..<1000 {
            let delay = E.blinkDelay(random: Double.random(in: 0..<1))
            #expect(E.blinkInterval.contains(delay))
        }
        #expect(E.blinkClosed == 0.13 && E.doubleBlinkGap == 0.17 && E.doubleBlinkClosed == 0.12)
        #expect(E.doubles(random: 0.29) && !E.doubles(random: 0.3) && !E.doubles(random: 0.9))
        #expect(E.longPress == 0.55 && E.happyDuration == 1.4 && E.shyDuration == 2.2)
        #expect(E.bounceDuration == 0.62 && E.sparkleDuration == 1.2 && E.reducedFade == 0.15)
        #expect(E.upperLidAnimation == 0.11 && E.lowerLidAnimation == 0.22 && E.blushAnimation == 0.3)
    }

    @Test func eyelidOffsetsFollowTheSVG() {
        typealias L = LioSignInAEyelids
        #expect(L.upperOffset(closed: 0) == -320 && L.upperOffset(closed: 1) == 0)
        #expect(L.lowerOffset(lower: 0) == 260 && L.lowerOffset(lower: 1) == 0)
        #expect(L.eyes.map(\.x) == [640, 1417] && L.eyes.map(\.y) == [1223, 1223])
        #expect(L.eyeRadius.x == 162 && L.eyeRadius.y == 152)
    }

    // MARK: Photo wall

    @Test func wallHas42DifferentPhotosIn7RowsOf6() {
        let names = LioSignInAPhotos.all.map(\.name)
        #expect(names.count == 42)
        #expect(Set(names).count == 42)
        let rows = LioSignInAWall.rowPhotos()
        #expect(rows.count == 7)
        #expect(rows.allSatisfy { $0.count == 6 })
        #expect(Set(rows.flatMap { $0 }) == Set(names))
    }

    @Test func rowsLoopAt9PointsASecondInAlternatingDirections() {
        typealias W = LioSignInAWall
        #expect(W.step == 124)
        #expect(abs(W.period() - 6 * 124 / 9.0) < 1e-9)
        let width = 6 * 124.0
        // Row 0 starts at phase 0 and moves left; row 1 starts 1/7 of a loop in and moves right.
        #expect(W.offset(row: 0, time: 0) == 0)
        #expect(abs(W.offset(row: 0, time: 1) - 9) < 1e-9)
        #expect(abs(W.offset(row: 1, time: 0) - (1 - 1 / 7.0) * width) < 1e-9)
        #expect(abs(W.offset(row: 1, time: 1) - ((1 - 1 / 7.0) * width - 9)) < 1e-9)
        for row in 0..<7 {
            for time in stride(from: 0.0, to: 400, by: 7.3) {
                let value = W.offset(row: row, time: time)
                #expect(value >= 0 && value < width + 1e-9)
            }
            // Seamless: one full loop later the row is back where it was.
            #expect(abs(W.offset(row: row, time: 10) - W.offset(row: row, time: 10 + W.period())) < 1e-6)
        }
    }

    @Test func maskMatchesTheSpec() {
        typealias W = LioSignInAWall
        #expect(W.maskAlpha(at: 0) == 0.15)
        #expect(W.maskAlpha(at: 0.22) == 0)
        #expect(abs(W.maskAlpha(at: 0.52) - 0.72) < 1e-9)
        #expect(abs(W.maskAlpha(at: 1) - 0.90) < 1e-9)
        #expect(abs(W.maskAlpha(at: 0.37) - 0.36) < 1e-9)
    }

    /// Every photo has its asset and a CREDITS.md row with the same author, licence and source; the licence is
    /// CC BY, CC BY-SA or CC0; and the web copy exists.
    @Test func everyPhotoIsCreditedAndBundled() throws {
        let credits = try String(contentsOf: Self.repo.appendingPathComponent("web/assets/sights/CREDITS.md"), encoding: .utf8)
        var rows: [String: [String]] = [:]
        for line in credits.split(separator: "\n") where line.hasPrefix("| ") && line.contains(".webp |") {
            let cells = line.split(separator: "|", omittingEmptySubsequences: false).dropFirst().dropLast()
                .map { $0.trimmingCharacters(in: .whitespaces) }
            rows[String(cells[0].dropLast(5))] = Array(cells)
        }
        #expect(rows.count == 42, "CREDITS.md rows: \(rows.count)")
        let allowed = ["https://creativecommons.org/licenses/by/", "https://creativecommons.org/licenses/by-sa/",
                       "https://creativecommons.org/publicdomain/zero/"]
        for photo in LioSignInAPhotos.all {
            let row = try #require(rows[photo.name], "\(photo.name) missing from CREDITS.md")
            #expect(row[1] == photo.title, "\(photo.name) title")
            #expect(row[2] == photo.author, "\(photo.name) author")
            #expect(row[3] == "[\(photo.licence)](\(photo.licenceURL))", "\(photo.name) licence")
            #expect(row[4] == photo.source, "\(photo.name) source")
            #expect(allowed.contains { photo.licenceURL.hasPrefix($0) }, "\(photo.name): \(photo.licenceURL)")
            #expect(!photo.licence.contains("NC") && !photo.licence.contains("ND"))
            let set = Self.resources.appendingPathComponent("LioSignInPhotos.xcassets/\(photo.asset).imageset")
            let contents = try Data(contentsOf: set.appendingPathComponent("Contents.json"))
            let images = try #require((JSONSerialization.jsonObject(with: contents) as? [String: Any])?["images"] as? [[String: Any]])
            let file = try #require(images.first?["filename"] as? String)
            #expect(FileManager.default.fileExists(atPath: set.appendingPathComponent(file).path), "\(photo.name) image")
            #expect(FileManager.default.fileExists(atPath:
                Self.repo.appendingPathComponent("web/assets/sights/\(photo.name).webp").path), "\(photo.name) web copy")
        }
        let head = Self.resources.appendingPathComponent("LioAssets.xcassets/LioSignInHead.imageset/lio-head-660.png")
        #expect(FileManager.default.fileExists(atPath: head.path))
    }

    // MARK: Contrast (white text on photos, worst case a pure white photo under the scrim)

    @Test func textKeepsContrastOverAWhitePhoto() {
        typealias C = LioSignInAColors
        let photo: [Double] = [1, 1, 1]
        func scrim(_ height: Double) -> [Double] {
            Self.blend(Self.rgb(0x0C080E), over: photo, alpha: LioSignInAWall.maskAlpha(at: height))
        }
        func white(_ alpha: Double, over background: [Double]) -> [Double] {
            Self.blend([1, 1, 1], over: background, alpha: alpha)
        }
        // Tagline (and wordmark): scrim plus the brand halo.
        let brand = Self.blend([0, 0, 0], over: scrim(C.taglineHeight), alpha: C.brandHalo)
        #expect(Self.contrast(white(C.tagline, over: brand), brand) >= 4.5)
        #expect(Self.contrast([1, 1, 1], brand) >= 4.5)
        // Placeholder and typed text on a field: glass tint over the scrim.
        let field = Self.blend(Self.rgb(C.fieldGlass.rgb), over: scrim(C.fieldHeight), alpha: C.fieldGlass.alpha)
        #expect(Self.contrast(white(C.placeholder, over: field), field) >= 4.5)
        // Helper row, divider, invite and legal lines on the scrim.
        for (name, alpha, height) in [("helper", C.helper, C.helperHeight), ("divider", C.divider, C.helperHeight + 0.08),
                                      ("invite", C.invite, C.legalHeight - 0.04), ("legal", C.legal, C.legalHeight)] {
            let background = scrim(height)
            let ratio = Self.contrast(white(alpha, over: background), background)
            #expect(ratio >= 4.5, "\(name): \(ratio)")
        }
        // The primary button.
        #expect(Self.contrast([1, 1, 1], Self.rgb(C.primary)) >= 4.5)
    }

    // MARK: Copy and input

    @Test func copyMatchesTheSpecInBothLanguages() {
        typealias T = LioSignInACopy
        #expect(T.tagline(.chinese) == "你在中国的本地助手" && T.tagline(.english) == "Your local helper in China")
        #expect(T.email(.chinese) == "邮箱" && T.email(.english) == "Email")
        #expect(T.password(.chinese) == "密码" && T.password(.english) == "Password")
        #expect(T.forgot(.chinese) == "忘记密码？" && T.forgot(.english) == "Forgot password?")
        #expect(T.newHere(.chinese) + T.register(.chinese) == "还没有账号？注册")
        #expect(T.newHere(.english) + " " + T.register(.english) == "New here? Register")
        #expect(T.invite(.chinese) + " ›" == "使用内部测试邀请码 ›" && T.invite(.english) + " ›" == "Use an invite code ›")
        #expect(T.signIn(.chinese) == "登录" && T.signIn(.english) == "Sign in")
        #expect(T.divider(.chinese) == "或使用以下方式" && T.divider(.english) == "or continue with")
        func legal(_ l: LioLanguage) -> String { T.legalLead(l) + T.terms(l) + T.legalJoin(l) + T.privacy(l) + T.legalEnd(l) }
        #expect(legal(.chinese) == "继续即表示你同意 服务条款 和 隐私政策")
        #expect(legal(.english) == "By continuing you agree to the Terms of Service and the Privacy Policy.")
        #expect(LioSignInChannel.apple.title(.chinese) == "通过 Apple 登录")
        #expect(LioSignInChannel.google.title(.english) == "Sign in with Google")
    }

    @Test func passwordRulesAreJudgedAsTheUserTypes() {
        typealias P = LioPasswordInput
        let email = "lin@example.com"
        func state(_ rule: LioPasswordRule, _ password: String, rejected: LioPasswordRule? = nil) -> LioPasswordRuleState {
            P.state(rule, password: password, email: email, rejected: rejected)
        }
        #expect(P.rules == "minlength: 8; maxlength: 128;")
        // Nothing typed: three empty circles, and "Send code" stays dimmed.
        for rule in LioPasswordRule.allCases { #expect(state(rule, "") == .pending) }
        #expect(!P.ready(password: "", email: email, rejected: nil))
        // Six characters: too short so far (not an error yet); the other two already met (SPEC §8 drawing).
        #expect(state(.length, "abcdef") == .pending)
        #expect(state(.email, "abcdef") == .met && state(.common, "abcdef") == .met)
        #expect(state(.length, "abcdefgh") == .met)
        #expect(state(.length, String(repeating: "x", count: 128)) == .met)
        #expect(state(.length, String(repeating: "x", count: 129)) == .failed)
        // Counted as the server counts: code points after NFKC (an "ﬁ" ligature is two).
        #expect(P.length("ﬁ") == 2 && P.length("👍🏽") == 2)
        // The email itself, in any case and with spaces around it.
        #expect(state(.email, "Lin@Example.com") == .failed)
        #expect(P.sameAsEmail(" lin@example.com", email: "lin@example.com ") && !P.sameAsEmail("lin@example.co", email: email))
        // Common passwords, case-insensitively and after NFKC (full-width letters fold).
        #expect(state(.common, "Password123") == .failed && state(.common, "ｐａｓｓｗｏｒｄ") == .failed)
        #expect(state(.common, "lantern-river-42") == .met)
        #expect(P.broken(password: "password123", email: email, rejected: nil) == .common)
        #expect(P.ready(password: "lantern-river-42", email: email, rejected: nil))
        // The server's verdict wins until the password changes.
        #expect(state(.common, "lantern-river-42", rejected: .common) == .failed)
        #expect(!P.ready(password: "lantern-river-42", email: email, rejected: .common))
        #expect(P.broken(password: "lantern-river-42", email: email, rejected: .email) == .email)
        // Every list entry is at least 8 characters (shorter ones fail on length anyway) and lower case.
        for word in P.common { #expect(word.count >= 8 && word == word.lowercased(), "\(word)") }
    }

    @Test func codeInput() {
        typealias P = LioPasswordInput
        #expect(P.codeAttempts == 5)
        #expect(P.codeDigits("123 456") == "123456")
        #expect(P.codeDigits("Code: 123-456.") == "123456")
        #expect(P.codeDigits("Go2China 验证码 123456") == "123456")
        #expect(P.codeDigits("Your Go2China code is 012 345") == "012345")
        #expect(P.codeDigits("1234567", typing: true) == "123456")
        #expect(P.codeDigits("1234567") == nil)
        // Opus review L4: phone, order numbers and dates never fill the boxes.
        #expect(P.codeDigits("13800138000") == nil)
        #expect(P.codeDigits("2026-12-08") == nil)
        #expect(P.codeDigits("123-456-789") == nil)
        #expect(P.codeDigits("123456 789") == nil)
        #expect(P.codeDigits("on 2026-12-08 your code is 654321") == "654321")
        #expect(P.codeDigits("01 2") == "012")
        #expect(P.codeDigits("") == "")
        #expect(P.codeDigits("abc") == nil)
        #expect(P.codeDigits("Go2China") == nil)
        #expect(P.codeDigits("111111 or 222222") == nil)
        #expect(P.codeDigits("111111, again 111111") == "111111")
        #expect(LioFormalInput.code(P.codeDigits(" 12 34 56 ") ?? "") == "123456")
        #expect(LioSignInACopy.wrongCode(.chinese, left: 3) == "验证码不对，还可以再试 3 次。")
        #expect(LioSignInACopy.wrongCode(.english, left: 1) == "That code isn’t right. 1 try left.")
        #expect(LioSignInACopy.wrongCode(.english, left: 4) == "That code isn’t right. 4 tries left.")
        #expect(LioSignInACopy.wrongCode(.chinese, left: 0).contains("重新发送"))
    }

    @Test func passwordPagesCopyMatchesTheSpec() {
        typealias T = LioSignInACopy
        #expect(T.registerTitle(.chinese) == "创建账号" && T.registerTitle(.english) == "Create your account")
        #expect(T.resetTitle(.chinese) == "重设密码" && T.resetTitle(.english) == "Reset your password")
        #expect(T.registerLead(.chinese) == "用邮箱注册，我们会发验证码确认是你本人。")
        #expect(T.resetLead(.english).hasSuffix("signs you out on other devices."))
        #expect(T.createPassword(.chinese) == "设置密码" && T.createPassword(.english) == "Create a password")
        #expect(LioPasswordRule.allCases.map { T.rule($0, .chinese) } == ["至少 8 个字符", "不能和邮箱相同", "不是常见密码"])
        #expect(LioPasswordRule.allCases.map { T.rule($0, .english) }
                == ["At least 8 characters", "Not the same as your email", "Not a common password"])
        #expect(T.codeTitle(.chinese) == "输入验证码" && T.verify(.english) == "Verify and sign in")
        #expect(T.resendIn(.chinese, seconds: 42) == "42 秒后可重新发送" && T.resendIn(.english, seconds: 42) == "Resend in 42s")
        #expect(T.otherEmail(.chinese) == "换个邮箱" && T.spamHint(.chinese) == "没收到？看看垃圾邮件文件夹。")
        #expect(T.haveAccount(.chinese) == ("已有账号？", "登录") && T.remembered(.english) == ("Remembered it?", "Back to sign in"))
    }

    @Test func passwordFailuresInBothLanguages() {
        // One message for every refused password sign-in (wrong email, wrong password, cooling down): SPEC §8.
        #expect(LioFormalFailure.passwordDenied.message(.chinese) == "邮箱或密码不对。")
        #expect(LioFormalFailure.passwordDenied.message(.english) == "Email or password is incorrect.")
        #expect(LioFormalFailure.passwordRejected(.common).message(.chinese) == "这个密码太常见，容易被猜到，换一个吧。")
        for rule in LioPasswordRule.allCases {
            #expect(!rule.reason(.english).isEmpty && !rule.reason(.chinese).isEmpty)
        }
        #expect(LioPasswordRule(rawValue: "length") == .length && LioPasswordRule(rawValue: "common") == .common)
    }

    @Test func pageScrimIsDarkerAndKeepsContrast() {
        typealias W = LioSignInAWall
        typealias C = LioSignInAColors
        #expect(W.maskAlpha(at: 0, stops: W.pageMask) == 0.45)
        #expect(abs(W.maskAlpha(at: 0.18, stops: W.pageMask) - 0.55) < 1e-9)
        #expect(abs(W.maskAlpha(at: 0.40, stops: W.pageMask) - 0.80) < 1e-9)
        #expect(abs(W.maskAlpha(at: 1, stops: W.pageMask) - 0.92) < 1e-9)
        for f in stride(from: 0.0, through: 1.0, by: 0.05) {
            #expect(W.maskAlpha(at: f, stops: W.pageMask) >= W.maskAlpha(at: f))
        }
        let photo: [Double] = [1, 1, 1]
        func scrim(_ height: Double) -> [Double] {
            Self.blend(Self.rgb(0x0C080E), over: photo, alpha: W.maskAlpha(at: height, stops: W.pageMask))
        }
        // The lead under the title (highest at about 28% of the height), rules, reasons and the spam hint.
        let checks: [(String, [Double], Double)] = [
            ("lead", Self.blend([1, 1, 1], over: scrim(0.28), alpha: C.lead), 0.28),
            ("rule", Self.blend([1, 1, 1], over: scrim(0.45), alpha: C.helper), 0.45),
            ("reason", Self.rgb(C.failureText), 0.45),
            ("hint", Self.blend([1, 1, 1], over: scrim(0.55), alpha: C.legal), 0.55),
        ]
        for (name, text, height) in checks {
            let ratio = Self.contrast(text, scrim(height))
            #expect(ratio >= 4.5, "\(name): \(ratio)")
        }
    }

    @Test func probeIsOffUnlessAsked() {
        #expect(!LioSignInAProbe.on)
        #expect(LioSignInAProbe.value(privacy: true, paused: false) == "privacy=1 paused=0")
    }

    // MARK: Helpers

    static func rgb(_ hex: UInt32) -> [Double] {
        [Double((hex >> 16) & 0xFF) / 255, Double((hex >> 8) & 0xFF) / 255, Double(hex & 0xFF) / 255]
    }

    static func blend(_ top: [Double], over bottom: [Double], alpha: Double) -> [Double] {
        zip(top, bottom).map { $0 * alpha + $1 * (1 - alpha) }
    }

    static func contrast(_ a: [Double], _ b: [Double]) -> Double {
        func luminance(_ c: [Double]) -> Double {
            let l = c.map { $0 <= 0.03928 ? $0 / 12.92 : pow(($0 + 0.055) / 1.055, 2.4) }
            return 0.2126 * l[0] + 0.7152 * l[1] + 0.0722 * l[2]
        }
        let (x, y) = (luminance(a), luminance(b))
        return (max(x, y) + 0.05) / (min(x, y) + 0.05)
    }
}
