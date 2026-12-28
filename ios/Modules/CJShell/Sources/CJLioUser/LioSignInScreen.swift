import Foundation

/// #1891: the new first screen (email, Apple and Google placeholders, then a small way in to the internal test
/// sign-in), behind `G2CNewSignInScreenEnabled`, off unless the build says YES. The three channels are
/// placeholders until #1883: tapping one only explains that it is coming soon. Nothing is sent and nothing is
/// collected. The invitation sign-in itself is unchanged; only its page is new.
enum LioNewSignInFeature {
    static let infoKey = "G2CNewSignInScreenEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    static var enabledInBuild: Bool {
        if enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) { return true }
        #if DEBUG
        return ProcessInfo.processInfo.arguments.contains("--lio-new-signin-preview")
        #else
        return false
        #endif
    }
}

/// The sign-in channels: placeholders in build 58; with formal sign-in on (#1883), only those the server lists.
public enum LioSignInChannel: String, CaseIterable, Identifiable, Sendable {
    case apple, google, email
    public var id: Self { self }

    /// Titles follow Apple's and Google's own button wording.
    func title(_ language: LioLanguage) -> String {
        switch self {
        case .apple:
            language.pick(
                en: "Sign in with Apple",
                zh: "通过 Apple 登录",
                fr: "Se connecter avec Apple",
                ja: "Apple でサインイン",
                ru: "Войти с Apple",
                es: "Iniciar sesión con Apple",
                ko: "Apple로 로그인",
                de: "Mit Apple anmelden"
            )
        case .google:
            language.pick(
                en: "Sign in with Google",
                zh: "使用 Google 账号登录",
                fr: "Se connecter avec Google",
                ja: "Google でサインイン",
                ru: "Войти через Google",
                es: "Iniciar sesión con Google",
                ko: "Google로 로그인",
                de: "Mit Google anmelden"
            )
        case .email:
            language.pick(
                en: "Sign in with email",
                zh: "使用邮箱登录",
                fr: "Se connecter par e-mail",
                ja: "メールでサインイン",
                ru: "Войти по эл. почте",
                es: "Iniciar sesión con correo",
                ko: "이메일로 로그인",
                de: "Mit E-Mail anmelden"
            )
        }
    }

    func comingSoon(_ language: LioLanguage) -> String {
        switch self {
        case .apple:
            language.pick(
                en: "Sign in with Apple is coming soon. For now, please use your internal test invitation code.",
                zh: "Apple 登录即将开放，请先使用内部测试邀请码。",
                fr: "La connexion avec Apple arrive bientôt. Pour l’instant, utilisez votre code d’invitation de test interne.",
                ja: "Apple でのサインインは近日公開です。現在は内部テスト用の招待コードをご利用ください。",
                ru: "Вход через Apple скоро появится. Пока используйте код приглашения для внутреннего теста.",
                es: "El inicio de sesión con Apple llegará pronto. Por ahora, usa tu código de invitación de prueba interna.",
                ko: "Apple 로그인은 곧 지원됩니다. 지금은 내부 테스트 초대 코드를 사용해 주세요.",
                de: "Die Anmeldung mit Apple kommt bald. Nutze vorerst deinen internen Test-Einladungscode."
            )
        case .google:
            language.pick(
                en: "Sign in with Google is coming soon. For now, please use your internal test invitation code.",
                zh: "Google 登录即将开放，请先使用内部测试邀请码。",
                fr: "La connexion avec Google arrive bientôt. Pour l’instant, utilisez votre code d’invitation de test interne.",
                ja: "Google でのサインインは近日公開です。現在は内部テスト用の招待コードをご利用ください。",
                ru: "Вход через Google скоро появится. Пока используйте код приглашения для внутреннего теста.",
                es: "El inicio de sesión con Google llegará pronto. Por ahora, usa tu código de invitación de prueba interna.",
                ko: "Google 로그인은 곧 지원됩니다. 지금은 내부 테스트 초대 코드를 사용해 주세요.",
                de: "Die Anmeldung mit Google kommt bald. Nutze vorerst deinen internen Test-Einladungscode."
            )
        case .email:
            language.pick(
                en: "Email sign-in is coming soon. For now, please use your internal test invitation code.",
                zh: "邮箱登录即将开放，请先使用内部测试邀请码。",
                fr: "La connexion par e-mail arrive bientôt. Pour l’instant, utilisez votre code d’invitation de test interne.",
                ja: "メールでのサインインは近日公開です。現在は内部テスト用の招待コードをご利用ください。",
                ru: "Вход по эл. почте скоро появится. Пока используйте код приглашения для внутреннего теста.",
                es: "El inicio de sesión por correo llegará pronto. Por ahora, usa tu código de invitación de prueba interna.",
                ko: "이메일 로그인은 곧 지원됩니다. 지금은 내부 테스트 초대 코드를 사용해 주세요.",
                de: "Die Anmeldung per E-Mail kommt bald. Nutze vorerst deinen internen Test-Einladungscode."
            )
        }
    }
}

/// #1934: the sign-in buttons follow the providers' own rules. Google: Roboto Medium title, 10 pt between the "G" and
/// the title. Apple: its own system button (HIG, LioAppleIDButton), not a drawn copy.
enum LioSignInChannelLayout {
    static let googleGap: CGFloat = 10
}

/// #1934: the spoken name of the sign-in pages' back button, in the App language (not the device language).
enum LioSignInBack {
    static func label(_ language: LioLanguage) -> String {
        language.pick(
            en: "Back",
            zh: "返回",
            fr: "Retour",
            ja: "戻る",
            ru: "Назад",
            es: "Atrás",
            ko: "뒤로",
            de: "Zurück"
        )
    }
}

/// Colours of the sign-in screen as numbers, so a host test can check contrast in both appearances. Apple's and
/// Google's button colours come from their brand guidelines and do not follow the Lio theme.
enum LioSignInColors {
    struct Pair: Sendable, Equatable {
        let light: UInt32
        let dark: UInt32
    }

    static let base = Pair(light: 0xF7F6F4, dark: 0x09090B)
    static let ink = Pair(light: 0x0E0E11, dark: 0xF4F4F6)
    static let inkSecondary = Pair(light: 0x3A3A42, dark: 0xD2D2DA)
    /// Decorative outlines only; never used for text.
    static let line = Pair(light: 0xDEDCD8, dark: 0x2A2A30)
    /// The email button, the code field and small cards.
    static let field = Pair(light: 0xFFFFFF, dark: 0x17171B)
    static let ember = Pair(light: 0xFF5B3A, dark: 0xFF5B3A)
    static let amber = Pair(light: 0xFFB34D, dark: 0xF2A23A)
    static let iris = Pair(light: 0x8A6CFF, dark: 0x6E52FF)
    /// The glows' opacity at their centre. Text can sit where all three overlap, so the test checks text against
    /// all three stacked at this opacity.
    static let glowPeakLight = 0.24
    static let glowPeakDark = 0.28

    // Apple: black on light backgrounds, white on dark (Sign in with Apple, Human Interface Guidelines).
    static let appleFill = Pair(light: 0x000000, dark: 0xFFFFFF)
    static let appleText = Pair(light: 0xFFFFFF, dark: 0x000000)
    // Google: the light and dark themes of the Sign in with Google branding guidelines.
    static let googleFill = Pair(light: 0xFFFFFF, dark: 0x131314)
    static let googleStroke = Pair(light: 0x747775, dark: 0x8E918F)
    static let googleText = Pair(light: 0x1F1F1F, dark: 0xE3E3E3)
}

#if os(iOS)
import SwiftUI
import UIKit
import CJRunClient

// MARK: - Palette

/// SwiftUI colours for `LioSignInColors`.
enum LioSignInPalette {
    static func color(_ pair: LioSignInColors.Pair) -> Color {
        Color(uiColor: UIColor { $0.userInterfaceStyle == .dark ? uiColor(pair.dark) : uiColor(pair.light) })
    }

    static func uiColor(_ hex: UInt32) -> UIColor {
        UIColor(red: CGFloat((hex >> 16) & 0xFF) / 255, green: CGFloat((hex >> 8) & 0xFF) / 255,
                blue: CGFloat(hex & 0xFF) / 255, alpha: 1)
    }

    static let base = color(LioSignInColors.base)
    static let ink = color(LioSignInColors.ink)
    static let inkSecondary = color(LioSignInColors.inkSecondary)
    static let line = color(LioSignInColors.line)
    static let field = color(LioSignInColors.field)
    static let ember = color(LioSignInColors.ember)
    static let amber = color(LioSignInColors.amber)
    static let iris = color(LioSignInColors.iris)
    static let appleFill = color(LioSignInColors.appleFill)
    static let appleText = color(LioSignInColors.appleText)
    static let googleFill = color(LioSignInColors.googleFill)
    static let googleStroke = color(LioSignInColors.googleStroke)
    static let googleText = color(LioSignInColors.googleText)
}

// MARK: - Centered label

/// A centered multiline UIKit label. Like `RunReadableText`, it measures in UIKit so long text wraps fully at the
/// largest accessibility size, where a SwiftUI `Text` over the backdrop failed the contrast audit.
struct LioSignInCenteredText: UIViewRepresentable {
    let text: String
    let color: Color
    @Environment(\.dynamicTypeSize) private var size

    func makeUIView(context: Context) -> UILabel {
        let label = UILabel()
        label.numberOfLines = 0
        label.lineBreakMode = .byWordWrapping
        label.textAlignment = .center
        label.setContentCompressionResistancePriority(.required, for: .vertical)
        return label
    }

    func updateUIView(_ label: UILabel, context: Context) {
        label.text = text
        label.textColor = UIColor(color)
        let preferred = UIFont.preferredFont(forTextStyle: .body,
            compatibleWith: UITraitCollection(preferredContentSizeCategory: UIContentSizeCategory(size)))
        let medium = preferred.fontDescriptor.addingAttributes([.traits: [UIFontDescriptor.TraitKey.weight: UIFont.Weight.medium]])
        label.font = UIFont(descriptor: medium, size: preferred.pointSize)
    }

    func sizeThatFits(_ proposal: ProposedViewSize, uiView: UILabel, context: Context) -> CGSize? {
        guard let width = proposal.width, width.isFinite, width > 0 else { return nil }
        let measured = uiView.sizeThatFits(CGSize(width: width, height: .greatestFiniteMagnitude))
        return CGSize(width: width, height: measured.height)
    }
}

enum LioSignInLayout {
    /// Text-only buttons. Above the 44 pt minimum so fractional layout never rounds a frame below it.
    static let textButtonHeight: CGFloat = 48
}

// MARK: - Backdrop

enum LioSignInMotion {
    /// Seconds the entrance takes; after that the screen is still.
    static let settle: Double = 1.6
}

/// Soft glows behind the content. They drift into place once when the page appears and then
/// stay still, so nothing keeps moving behind the text; no motion at all when Reduce Motion is on.
struct LioSignInBackdrop: View {
    var quiet = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.colorScheme) private var colorScheme
    @State private var drift = false

    var body: some View {
        GeometryReader { proxy in
            let width = proxy.size.width
            let height = proxy.size.height
            ZStack {
                LioSignInPalette.base
                glow(LioSignInPalette.ember, size: width * 0.95)
                    .offset(x: drift ? -width * 0.30 : -width * 0.12, y: -height * (drift ? 0.30 : 0.36))
                glow(LioSignInPalette.amber, size: width * 0.70)
                    .offset(x: drift ? width * 0.32 : width * 0.18, y: -height * (drift ? 0.38 : 0.30))
                glow(LioSignInPalette.iris, size: width * 0.80)
                    .offset(x: drift ? width * 0.05 : width * 0.25, y: -height * (drift ? 0.16 : 0.22))
            }
            .frame(width: width, height: height)
        }
        .ignoresSafeArea()
        .accessibilityHidden(true)
        .allowsHitTesting(false)
        .onAppear {
            guard !reduceMotion else { return }
            withAnimation(.easeOut(duration: LioSignInMotion.settle)) { drift = true }
        }
    }

    private var glowOpacity: Double {
        let dark = colorScheme == .dark
        let base = dark ? LioSignInColors.glowPeakDark : LioSignInColors.glowPeakLight
        return quiet ? base * 0.55 : base
    }

    /// A radial gradient rather than a blurred shape: it draws the same soft light without an offscreen blur layer.
    private func glow(_ color: Color, size: CGFloat) -> some View {
        Circle()
            .fill(RadialGradient(colors: [color.opacity(glowOpacity), color.opacity(glowOpacity * 0.45), color.opacity(0)],
                                 center: .center, startRadius: .zero, endRadius: size * 0.75))
            .frame(width: size * 1.5, height: size * 1.5)
    }
}

// MARK: - Emblem

/// Lio's portrait in a gradient ring that turns once as the page appears.
struct LioSignInEmblem: View {
    @ScaledMetric(relativeTo: .largeTitle) private var size: CGFloat = 76
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var turn = false
    private let ringWidth: CGFloat = 2.5

    var body: some View {
        let portrait = min(size, 120)
        ZStack {
            Circle()
                .fill(RadialGradient(colors: [LioSignInPalette.ember.opacity(0.30), LioSignInPalette.ember.opacity(0)],
                                     center: .center, startRadius: portrait * 0.45, endRadius: portrait * 0.62))
                .frame(width: portrait * 1.24, height: portrait * 1.24)
            Circle()
                .stroke(AngularGradient(colors: ringColors, center: .center), lineWidth: ringWidth)
                .frame(width: portrait + 10, height: portrait + 10)
                .rotationEffect(.degrees(turn ? 360 : 0))
            LioPortrait(size: portrait)
        }
        .frame(width: portrait + 14, height: portrait + 14)
        .accessibilityHidden(true)
        .onAppear {
            guard !reduceMotion else { return }
            withAnimation(.easeInOut(duration: LioSignInMotion.settle)) { turn = true }
        }
    }

    private let ringColors = [LioSignInPalette.ember, LioSignInPalette.amber, LioSignInPalette.iris, LioSignInPalette.ember]
}

// MARK: - Buttons

struct LioSignInPressStyle: ButtonStyle {
    @Environment(\.isEnabled) private var isEnabled
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            // Disabled controls change colour instead of fading, so their text keeps its contrast.
            .opacity(isEnabled && configuration.isPressed ? 0.82 : 1)
            .scaleEffect(configuration.isPressed && isEnabled ? 0.985 : 1)
            .animation(LioTheme.Motion.micro, value: configuration.isPressed)
    }
}

/// One channel button. Apple and Google use their own colours, logo and wording; email follows the screen's look.
struct LioSignInChannelButton: View {
    let channel: LioSignInChannel
    let language: LioLanguage
    var placeholder = true
    let action: () -> Void
    @Environment(\.isEnabled) private var isEnabled
    @ScaledMetric(relativeTo: .body) private var height: CGFloat = 52
    @ScaledMetric(relativeTo: .body) private var logo: CGFloat = 19
    private let strokeWidth: CGFloat = 1

    var body: some View {
        if channel == .apple {
            // #1934: Apple's own button (HIG, Sign in with Apple). Its title follows the device language; the spoken
            // name below follows the App language.
            LioAppleIDButton(height: height, action: action)
                .frame(maxWidth: .infinity, minHeight: height, maxHeight: height)
                .accessibilityElement()
                .accessibilityAddTraits(.isButton)
                .accessibilityLabel(channel.title(language))
                .accessibilityHint(hint)
                .accessibilityIdentifier("lio.signin.\(channel.rawValue)")
                .accessibilityAction { if isEnabled { action() } }
        } else {
            drawn
        }
    }

    /// Google's branding: 10 pt between the "G" and the title (#1934).
    private var gap: CGFloat { channel == .google ? LioSignInChannelLayout.googleGap : LioTheme.Spacing.xs }

    private var drawn: some View {
        Button(action: action) {
            HStack(spacing: gap) {
                mark
                Text(channel.title(language))
                    .font(titleFont)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .foregroundStyle(text)
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.vertical, LioTheme.Spacing.xs)
            .frame(maxWidth: .infinity, minHeight: height)
            .background(fill, in: Capsule())
            .overlay { Capsule().stroke(stroke, lineWidth: strokeWidth).accessibilityHidden(true) }
            .contentShape(Capsule())
        }
        .buttonStyle(LioSignInPressStyle())
        .accessibilityLabel(channel.title(language))
        .accessibilityHint(hint)
        .accessibilityIdentifier("lio.signin.\(channel.rawValue)")
    }

    /// "Coming soon" only while the channels are placeholders; a working channel needs no hint (#1883).
    private var hint: String { placeholder ? LioSignInACopy.comingSoonTitle(language) : "" }

    /// Google: Roboto Medium (its branding), scaled with Dynamic Type like the others. Everyone else: the system font.
    private var titleFont: Font {
        if channel == .google, LioSignInFont.available {
            return .custom(LioSignInFont.googleTitle, size: 17, relativeTo: .body)
        }
        return .body.weight(.semibold)
    }

    @ViewBuilder private var mark: some View {
        switch channel {
        case .apple:
            EmptyView()  // Apple's own button draws its logo (LioAppleIDButton)
        case .google:
            Image("GoogleG", bundle: .module).resizable().scaledToFit()
                .frame(width: logo, height: logo).accessibilityHidden(true)
        case .email:
            Image(systemName: "envelope").font(.system(size: logo * 0.92, weight: .medium)).accessibilityHidden(true)
        }
    }

    private var fill: Color {
        switch channel {
        case .apple: LioSignInPalette.appleFill
        case .google: LioSignInPalette.googleFill
        case .email: LioSignInPalette.field
        }
    }
    private var stroke: Color {
        switch channel {
        case .apple: .clear
        case .google: LioSignInPalette.googleStroke
        case .email: LioSignInPalette.line
        }
    }
    private var text: Color {
        switch channel {
        case .apple: LioSignInPalette.appleText
        case .google: LioSignInPalette.googleText
        case .email: LioSignInPalette.ink
        }
    }
}

/// A status line in a soft card, for the format hint and the sign-in notice.
struct LioSignInMessage: View {
    let text: String
    let symbol: String
    let identifier: String

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.xs) {
            Image(systemName: symbol).foregroundStyle(LioTheme.vermilion).accessibilityHidden(true)
            Text(text).font(.subheadline).foregroundStyle(LioSignInPalette.ink)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier(identifier)
            Spacer(minLength: 0)
        }
        .padding(LioTheme.Spacing.sm)
        .background(LioSignInPalette.field.opacity(0.85),
                    in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                .stroke(LioSignInPalette.line, lineWidth: LioTheme.outlineWidth).accessibilityHidden(true)
        }
    }
}

// MARK: - Welcome

/// The first screen: who Lio is, the three channels (placeholders), and the small internal-test entry.
struct LioSignInWelcome<Settings: View>: View {
    let language: LioLanguage
    let notice: String?
    let settings: Settings
    let onInvite: () -> Void
    /// Formal sign-in (#1883): the channels to show and what a tap does. nil keeps the placeholders.
    var channels: [LioSignInChannel]? = nil
    var onChannel: ((LioSignInChannel) -> Void)? = nil
    var busy = false
    @State private var comingSoon: LioSignInChannel?
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        GeometryReader { proxy in
            ScrollView {
                VStack(spacing: 0) {
                    // Top leading: the SOS button floats at the top trailing corner of the signed-out root.
                    if !typeSize.isAccessibilitySize {
                        HStack {
                            settings.fixedSize()
                                .padding(.horizontal, LioTheme.Spacing.sm)
                                .background(LioSignInPalette.field.opacity(0.7), in: Capsule())
                                .overlay { Capsule().stroke(LioSignInPalette.line, lineWidth: LioTheme.outlineWidth).accessibilityHidden(true) }
                            Spacer(minLength: 0)
                        }
                        .padding(.top, LioTheme.Spacing.xs)
                    }
                    Spacer(minLength: LioTheme.Spacing.lg)
                    header
                    Spacer(minLength: LioTheme.Spacing.xl)
                    Spacer(minLength: 0)
                    actions
                }
                .frame(maxWidth: 440)
                .padding(.horizontal, LioTheme.Spacing.lg)
                .padding(.bottom, LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, minHeight: proxy.size.height)
            }
            .scrollBounceBehavior(.basedOnSize)
        }
        .background(LioSignInBackdrop())
        .toolbar(.hidden, for: .navigationBar)
        .alert(LioSignInACopy.comingSoonTitle(language),
               isPresented: Binding(get: { comingSoon != nil }, set: { if !$0 { comingSoon = nil } }),
               presenting: comingSoon) { _ in
            Button(LioSignInACopy.useInviteCode(language)) { onInvite() }
                .accessibilityIdentifier("lio.signin.soon.invite")
            Button(LioSignInACopy.ok(language), role: .cancel) {}
        } message: { channel in
            Text(channel.comingSoon(language))
        }
    }

    private var header: some View {
        VStack(spacing: LioTheme.Spacing.md) {
            LioSignInEmblem()
            ViewThatFits(in: .horizontal) {
                HStack(spacing: LioTheme.Spacing.xs) {
                    wordmark
                    if LioAppStoreReleaseFeature.showsBetaChrome() { betaTag }
                }
                VStack(spacing: LioTheme.Spacing.xxs) {
                    wordmark
                    if LioAppStoreReleaseFeature.showsBetaChrome() { betaTag }
                }
            }
            Text(LioSignInACopy.tagline(language))
                .font(.system(.largeTitle, design: .default, weight: .bold))
                .foregroundStyle(LioSignInPalette.ink)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier("lio.signin.heading")
            LioSignInCenteredText(
                text: language.pick(
                    en: "Plans, transport, translation and everyday errands — just ask Lio.",
                    zh: "行程、交通、翻译和日常小事，随时问 Lio。",
                    fr: "Itinéraires, transports, traduction et petits tracas du quotidien : demandez simplement à Lio.",
                    ja: "旅程、移動、翻訳、日々のちょっとした用事まで、いつでも Lio に聞いてください。",
                    ru: "Маршруты, транспорт, перевод и повседневные мелочи — просто спросите Lio.",
                    es: "Planes, transporte, traducción y gestiones del día a día: solo pregúntale a Lio.",
                    ko: "일정, 교통, 번역, 일상 속 소소한 일까지 언제든 Lio에게 물어보세요.",
                    de: "Pläne, Nahverkehr, Übersetzung und Alltagserledigungen – frag einfach Lio."
                ),
                color: LioSignInPalette.inkSecondary
            )
        }
    }

    // UIKit labels, as on the existing pages, so the wordmark follows every text size.
    private var wordmark: some View {
        RunReadableText(text: "Go2China", style: .subheadlineSemibold, color: LioSignInPalette.ink)
            .fixedSize()
    }

    private var betaTag: some View {
        RunReadableText(text: "BETA", style: .subheadlineSemibold, color: LioSignInPalette.inkSecondary)
            .fixedSize()
            .padding(.horizontal, LioTheme.Spacing.xs).padding(.vertical, LioTheme.Spacing.xxs / 2)
            .overlay { Capsule().stroke(LioSignInPalette.line, lineWidth: LioTheme.outlineWidth).accessibilityHidden(true) }
    }

    private var actions: some View {
        VStack(spacing: LioTheme.Spacing.sm) {
            if let notice {
                LioSignInMessage(text: notice, symbol: "info.circle", identifier: "lio.signin.status")
                    .padding(.bottom, LioTheme.Spacing.xxs)
            }
            ForEach(channels ?? LioSignInChannel.allCases) { channel in
                LioSignInChannelButton(channel: channel, language: language, placeholder: onChannel == nil) {
                    if let onChannel { onChannel(channel) } else { comingSoon = channel }
                }
                .disabled(busy)
            }
            if LioAppStoreReleaseFeature.showsBetaChrome() {
                HStack(spacing: LioTheme.Spacing.sm) {
                    rule
                    Text(
                        language.pick(
                            en: "or",
                            zh: "或",
                            fr: "ou",
                            ja: "または",
                            ru: "или",
                            es: "o",
                            ko: "또는",
                            de: "oder"
                        )
                    ).font(.footnote).foregroundStyle(LioSignInPalette.inkSecondary)
                    rule
                }
                .padding(.vertical, LioTheme.Spacing.xxs)
                .accessibilityHidden(true)
                Button(action: onInvite) {
                    HStack(spacing: LioTheme.Spacing.xs) {
                        Image(systemName: "ticket").accessibilityHidden(true)
                        Text(
                            language.pick(
                                en: "Use an internal test invitation code",
                                zh: "使用内部测试邀请码",
                                fr: "Utiliser un code d’invitation de test interne",
                                ja: "内部テスト用の招待コードを使う",
                                ru: "Использовать код приглашения для теста",
                                es: "Usar un código de invitación de prueba interna",
                                ko: "내부 테스트 초대 코드 사용하기",
                                de: "Internen Test-Einladungscode verwenden"
                            )
                        )
                            .multilineTextAlignment(.center)
                            .fixedSize(horizontal: false, vertical: true)
                        Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).accessibilityHidden(true)
                    }
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioSignInPalette.ink)
                    .frame(maxWidth: .infinity, minHeight: LioSignInLayout.textButtonHeight)
                    .contentShape(Rectangle())
                }
                .buttonStyle(LioSignInPressStyle())
                .accessibilityIdentifier("lio.signin.invite")
            }
            LioSignInLegalNote(language: language)
                .padding(.top, LioTheme.Spacing.xs)
            // At accessibility sizes the language row moves to the end, full width, so it never runs off screen.
            if typeSize.isAccessibilitySize {
                settings
                    .padding(.horizontal, LioTheme.Spacing.md)
                    .background(LioSignInPalette.field.opacity(0.85),
                                in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                    .padding(.top, LioTheme.Spacing.md)
            }
        }
    }

    private var rule: some View {
        Rectangle().fill(LioSignInPalette.line).frame(height: LioTheme.outlineWidth)
    }
}

// MARK: - Internal test page

/// The redesigned invitation page. It only lays out the existing controls: the code, its checks, the consent
/// step and the sign-in stay with `LioInvitationView`.
struct LioInternalTestPage<Settings: View>: View {
    let language: LioLanguage
    let isBusy: Bool
    let notice: String?
    let invalidFormat: Bool
    @Binding var code: String
    var enteringCode: FocusState<Bool>.Binding
    let settings: Settings
    let onContinue: () -> Void
    let onRestore: () -> Void
    @Environment(\.colorScheme) private var colorScheme
    @ScaledMetric(relativeTo: .body) private var fieldHeight: CGFloat = 56
    @ScaledMetric(relativeTo: .body) private var buttonHeight: CGFloat = 52
    private let focusWidth: CGFloat = 1.5

    var body: some View {
        GeometryReader { proxy in
            ScrollView {
                // #2685: the language row sits at the top, where the welcome page has its language control; the form
                // follows it, so the lower half no longer opens up between the buttons and the language row.
                VStack(alignment: .leading, spacing: 0) {
                    settingsRow
                        .padding(.top, LioTheme.Spacing.md)
                    Spacer(minLength: LioTheme.Spacing.lg).frame(maxHeight: LioTheme.Spacing.xl)
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.lg) {
                        header
                        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                            field
                            if invalidFormat {
                                LioSignInMessage(text: LioInvitationInput.formatMessage(language),
                                                 symbol: "exclamationmark.circle", identifier: "demo.invite.format")
                            }
                            if let notice {
                                LioSignInMessage(text: notice, symbol: "info.circle", identifier: "demo.invite.status")
                            }
                        }
                        VStack(spacing: LioTheme.Spacing.xs) {
                            primary
                            restore
                        }
                        LioSignInLegalNote(language: language)
                    }
                    Spacer(minLength: LioTheme.Spacing.xl)
                }
                .frame(maxWidth: 480, alignment: .leading)
                .padding(.horizontal, LioTheme.Spacing.lg)
                .padding(.bottom, LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, minHeight: proxy.size.height)
            }
        }
        .scrollDismissesKeyboard(.interactively)
        .scrollBounceBehavior(.basedOnSize)
        .background(LioSignInBackdrop(quiet: true))
        .navigationTitle(internalTestingTitle)
        .navigationBarTitleDisplayMode(.inline)
        // A chevron-only back button whose spoken name follows the App language (#1934); the system one follows
        // the device language.
        .lioSignInBackButton(language)
        .environment(\.lioSignInBackColor, LioSignInPalette.ink)
        // A solid bar in the page colour, as on the existing page, so the title never sits on the glow.
        .toolbarBackground(LioSignInPalette.base, for: .navigationBar)
        .toolbarBackground(.visible, for: .navigationBar)
        .toolbarColorScheme(colorScheme, for: .navigationBar)
        .toolbar {
            ToolbarItem(placement: .principal) {
                RunReadableText(text: internalTestingTitle, style: .headline,
                                color: LioSignInPalette.ink)
                    .fixedSize()
                    .accessibilityAddTraits(.isHeader)
                    .accessibilityIdentifier("lio.invite.heading")
            }
            if enteringCode.wrappedValue {
                ToolbarItem(placement: .topBarTrailing) {
                    Button(LioSignInACopy.done(language)) { enteringCode.wrappedValue = false }
                        .accessibilityIdentifier("lio.invite.keyboard-done")
                }
            }
        }
    }

    private var internalTestingTitle: String {
        language.pick(
            en: "Internal testing",
            zh: "内部测试",
            fr: "Test interne",
            ja: "内部テスト",
            ru: "Внутренний тест",
            es: "Prueba interna",
            ko: "내부 테스트",
            de: "Interner Test"
        )
    }

    private var enterInviteCodeTitle: String {
        language.pick(
            en: "Enter your invitation code",
            zh: "输入邀请码",
            fr: "Saisissez votre code d’invitation",
            ja: "招待コードを入力",
            ru: "Введите код приглашения",
            es: "Introduce tu código de invitación",
            ko: "초대 코드를 입력하세요",
            de: "Gib deinen Einladungscode ein"
        )
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            HStack(spacing: LioTheme.Spacing.xs) {
                Image(systemName: "sparkles").font(.caption.weight(.bold)).foregroundStyle(LioTheme.vermilion)
                    .accessibilityHidden(true)
                RunReadableText(
                    text: language.pick(
                        en: "Invite only",
                        zh: "仅限受邀测试者",
                        fr: "Sur invitation uniquement",
                        ja: "招待制",
                        ru: "Только по приглашению",
                        es: "Solo con invitación",
                        ko: "초대 전용",
                        de: "Nur auf Einladung"
                    ),
                    style: .subheadlineSemibold,
                    color: LioSignInPalette.ink
                )
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(.horizontal, LioTheme.Spacing.sm).padding(.vertical, LioTheme.Spacing.xxs)
            .background(LioSignInPalette.field, in: Capsule())
            .overlay { Capsule().stroke(LioSignInPalette.line, lineWidth: LioTheme.outlineWidth).accessibilityHidden(true) }
            // #2685: the page title in the display face, like the other Lio pages.
            Text(enterInviteCodeTitle)
                .lioTypeface(language == .chinese ? .hanziTitle : .displayEN,
                             text: enterInviteCodeTitle)
                .foregroundStyle(LioSignInPalette.ink)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
            RunReadableText(
                text: language.pick(
                    en: "Use the code the Go2China team sent you to start chatting with Lio.",
                    zh: "输入 Go2China 团队发给你的邀请码，开始和 Lio 聊你的旅行。",
                    fr: "Utilisez le code envoyé par l’équipe Go2China pour commencer à discuter avec Lio.",
                    ja: "Go2China チームから届いたコードを入力して、Lio とのチャットを始めましょう。",
                    ru: "Введите код от команды Go2China, чтобы начать общаться с Lio.",
                    es: "Usa el código que te envió el equipo de Go2China para empezar a hablar con Lio.",
                    ko: "Go2China 팀이 보낸 코드를 입력하고 Lio와 대화를 시작해 보세요.",
                    de: "Gib den Code vom Go2China-Team ein, um mit Lio zu chatten."
                ),
                color: LioSignInPalette.inkSecondary
            )
        }
    }

    private var field: some View {
        HStack(spacing: LioTheme.Spacing.sm) {
            Image(systemName: "key.fill").foregroundStyle(LioSignInPalette.inkSecondary).accessibilityHidden(true)
            SecureField(
                language.pick(
                    en: "Invitation code",
                    zh: "邀请码",
                    fr: "Code d’invitation",
                    ja: "招待コード",
                    ru: "Код приглашения",
                    es: "Código de invitación",
                    ko: "초대 코드",
                    de: "Einladungscode"
                ),
                text: $code,
                prompt: Text(
                    language.pick(
                        en: "Code",
                        zh: "邀请码",
                        fr: "Code",
                        ja: "コード",
                        ru: "Код",
                        es: "Código",
                        ko: "코드",
                        de: "Code"
                    )
                ).foregroundColor(LioSignInPalette.inkSecondary)
            )
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .keyboardType(.asciiCapable)
                .foregroundColor(LioSignInPalette.ink)
                .focused(enteringCode)
                .submitLabel(.continue)
                .onSubmit { if canContinue { onContinue() } }
                .frame(minHeight: fieldHeight)
                .accessibilityIdentifier("demo.invite.code")
                .background(LioInvitationInputTraits().accessibilityHidden(true))
        }
        .padding(.horizontal, LioTheme.Spacing.md)
        .background(LioSignInPalette.field,
                    in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                .stroke(enteringCode.wrappedValue ? LioTheme.vermilion : LioSignInPalette.line,
                        lineWidth: enteringCode.wrappedValue ? focusWidth : LioTheme.outlineWidth)
                .accessibilityHidden(true)
        }
        .animation(LioTheme.Motion.change, value: enteringCode.wrappedValue)
    }

    private var canContinue: Bool { !code.isEmpty && !isBusy }

    private var primary: some View {
        Button(action: onContinue) {
            HStack(spacing: LioTheme.Spacing.xs) {
                if isBusy { ProgressView().tint(LioTheme.onVermilion).accessibilityHidden(true) }
                Text(
                    language.pick(
                        en: "Continue",
                        zh: "继续",
                        fr: "Continuer",
                        ja: "続ける",
                        ru: "Продолжить",
                        es: "Continuar",
                        ko: "계속",
                        de: "Weiter"
                    )
                )
                    .font(.body.weight(.semibold))
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .foregroundStyle(canContinue || isBusy ? LioTheme.onVermilion : LioSignInPalette.inkSecondary)
            .padding(.vertical, LioTheme.Spacing.xs)
            .frame(maxWidth: .infinity, minHeight: buttonHeight)
            .background(canContinue || isBusy ? LioTheme.vermilion : LioSignInPalette.line, in: Capsule())
            .contentShape(Capsule())
        }
        .buttonStyle(LioSignInPressStyle())
        .disabled(!canContinue)
        .accessibilityIdentifier("demo.invite.continue")
    }

    private var restore: some View {
        Button(action: onRestore) {
            // #2685: an outlined capsule under the primary button, so it reads as a button and not as plain text.
            Text(
                language.pick(
                    en: "Continue with your account",
                    zh: "继续使用账号",
                    fr: "Continuer avec votre compte",
                    ja: "アカウントで続ける",
                    ru: "Продолжить с аккаунтом",
                    es: "Continuar con tu cuenta",
                    ko: "내 계정으로 계속",
                    de: "Mit deinem Konto fortfahren"
                )
            )
                .font(.body.weight(.semibold))
                .foregroundStyle(isBusy ? LioSignInPalette.inkSecondary : LioSignInPalette.ink)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.vertical, LioTheme.Spacing.xs)
                .frame(maxWidth: .infinity, minHeight: buttonHeight)
                .overlay {
                    Capsule().stroke(LioSignInPalette.line, lineWidth: LioTheme.outlineWidth).accessibilityHidden(true)
                }
                .contentShape(Capsule())
        }
        .buttonStyle(LioSignInPressStyle())
        .disabled(isBusy)
        .accessibilityIdentifier("demo.invite.restore")
    }

    private var settingsRow: some View {
        settings
            .padding(.horizontal, LioTheme.Spacing.md)
            .background(LioSignInPalette.field.opacity(0.85),
                        in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
            .overlay {
                RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                    .stroke(LioSignInPalette.line, lineWidth: LioTheme.outlineWidth).accessibilityHidden(true)
            }
    }
}

/// #1934: the back button of the sign-in pages. The system back button names itself in the device language, so a
/// Chinese screen on an English phone would read "Back"; this one reads in the App language. Hiding the system
/// button also turns off the edge swipe, so the page re-enables it while it is on screen.
struct LioSignInBackButton: ViewModifier {
    let language: LioLanguage
    let beforeDismiss: () -> Void
    /// #2685: the internal test page draws the chevron in ink like the other Lio pages; nil keeps the tint (design A).
    @Environment(\.lioSignInBackColor) private var color
    @Environment(\.dismiss) private var dismiss

    func body(content: Content) -> some View {
        content
            .navigationBarBackButtonHidden(true)
            .background(LioSwipeBackEnabler().frame(width: 0, height: 0).accessibilityHidden(true))
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button { beforeDismiss(); dismiss() } label: {
                        if let color {
                            Image(systemName: "chevron.backward").font(.body.weight(.semibold)).foregroundStyle(color)
                        } else {
                            Image(systemName: "chevron.backward").font(.body.weight(.semibold))
                        }
                    }
                    .accessibilityLabel(LioSignInBack.label(language))
                    .accessibilityIdentifier("lio.signin.back")
                }
            }
    }

}

extension View {
    func lioSignInBackButton(_ language: LioLanguage, beforeDismiss: @escaping () -> Void = {}) -> some View {
        modifier(LioSignInBackButton(language: language, beforeDismiss: beforeDismiss))
    }
}

/// #2685: the back chevron's colour on a sign-in page; nil keeps the tint.
private struct LioSignInBackColorKey: EnvironmentKey {
    static let defaultValue: Color? = nil
}

extension EnvironmentValues {
    var lioSignInBackColor: Color? {
        get { self[LioSignInBackColorKey.self] }
        set { self[LioSignInBackColorKey.self] = newValue }
    }
}

/// Keeps the edge swipe back working while the system back button is hidden: the navigation controller's pop
/// gesture refuses to begin without its default delegate, so this clears it on appear and puts it back on leave.
struct LioSwipeBackEnabler: UIViewControllerRepresentable {
    final class Controller: UIViewController {
        private weak var saved: (any UIGestureRecognizerDelegate)?
        private var replaced = false

        override func viewDidAppear(_ animated: Bool) {
            super.viewDidAppear(animated)
            guard !replaced, let gesture = navigationController?.interactivePopGestureRecognizer else { return }
            saved = gesture.delegate
            replaced = true
            gesture.delegate = nil
        }

        override func viewWillDisappear(_ animated: Bool) {
            super.viewWillDisappear(animated)
            guard replaced, let gesture = navigationController?.interactivePopGestureRecognizer else { return }
            gesture.delegate = saved
            replaced = false
        }
    }

    func makeUIViewController(context: Context) -> Controller { Controller() }
    func updateUIViewController(_ controller: Controller, context: Context) {}
}
#endif
