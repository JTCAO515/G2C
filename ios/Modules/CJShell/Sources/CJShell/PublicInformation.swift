import Foundation

/// JT-approved beta information; display only, never an entitlement grant.
enum ShellBetaInformation {
    static func plans(_ language: ShellLanguage) -> String {
        switch language {
        case .english: "Go2China is free during the invited beta. Waitlist members join as Early Access users and receive the paid-plan benefits at no cost. Plan pricing will be announced later. No purchase or billing is available in this version."
        case .chinese: "受邀内测期间 Go2China 免费使用。候补名单用户将成为 Early Access 用户，免费享有付费档权益。方案价格将另行公布。此版本不提供任何购买或扣费。"
        case .french: "Go2China est gratuit pendant la bêta sur invitation. Les membres sur liste d’attente rejoignent le programme Early Access et bénéficient gratuitement des avantages payants. Les tarifs seront annoncés ultérieurement. Aucun achat ni facturation n’est disponible dans cette version."
        case .japanese: "招待制ベータ期間中、Go2China は無料でご利用いただけます。ウェイティングリストの登録者は Early Access ユーザーとして有料プラン相当の特典を無料で受けられます。料金は後日発表されます。このバージョンに購入・課金機能はありません。"
        case .russian: "Во время закрытого бета-тестирования Go2China бесплатен. Участники листа ожидания получают статус Early Access и пользуются платными возможностями бесплатно. Цены будут объявлены позже. В этой версии нет покупок и списаний."
        case .spanish: "Go2China es gratis durante la beta por invitación. Quienes estén en la lista de espera se unen como usuarios Early Access y reciben sin coste las ventajas del plan de pago. Los precios se anunciarán más adelante. No hay compras ni cobros en esta versión."
        case .korean: "초대 기반 베타 기간 동안 Go2China는 무료입니다. 대기자 명단 회원은 Early Access 사용자로 합류해 유료 플랜 혜택을 무료로 이용할 수 있습니다. 요금은 추후 안내됩니다. 이 버전에는 결제나 청구가 없습니다."
        case .german: "Während der geschlossenen Beta ist Go2China kostenlos. Mitglieder der Warteliste erhalten als Early-Access-Nutzer die Vorteile der bezahlten Tarife kostenlos. Preise werden später bekannt gegeben. In dieser Version gibt es keine Käufe oder Abrechnungen."
        }
    }
}

/// Confirmed contact destinations only. No subject/body, user data or sending action.
enum ShellContact: CaseIterable {
    case support
    var address: String {
        switch self {
        case .support: "admin@go2china.space"
        }
    }
    var emailURL: URL? { URL(string: "mailto:" + address) }
    func title(_ language: ShellLanguage) -> String {
        switch self {
        case .support:
            switch language {
            case .english: "Email support"
            case .chinese: "邮件支持"
            case .french: "Contacter par e-mail"
            case .japanese: "メールで問い合わせ"
            case .russian: "Поддержка по эл. почте"
            case .spanish: "Soporte por correo"
            case .korean: "이메일 지원"
            case .german: "E-Mail-Support"
            }
        }
    }
}

enum ShellPublicInfoCopy {
    static func plansHeading(_ l: ShellLanguage) -> String {
        switch l {
        case .english: "Plans"
        case .chinese: "方案"
        case .french: "Offres"
        case .japanese: "プラン"
        case .russian: "Тарифы"
        case .spanish: "Planes"
        case .korean: "플랜"
        case .german: "Tarife"
        }
    }
    static func mailHint(_ l: ShellLanguage) -> String {
        switch l {
        case .english: "Opens your mail app. Review and send the message there."
        case .chinese: "打开邮件应用，由你审阅并发送邮件。"
        case .french: "Ouvre votre app Mail. Relisez et envoyez le message depuis celle-ci."
        case .japanese: "メールアプリを開きます。内容を確認してから送信してください。"
        case .russian: "Открывает почтовое приложение. Проверьте и отправьте письмо там."
        case .spanish: "Abre tu app de correo. Revisa y envía el mensaje allí."
        case .korean: "메일 앱을 엽니다. 내용을 확인한 뒤 거기에서 전송하세요."
        case .german: "Öffnet deine Mail-App. Prüfe und sende die Nachricht dort."
        }
    }
    static func mailUnavailable(_ l: ShellLanguage) -> String {
        switch l {
        case .english: "Email link unavailable"
        case .chinese: "邮件链接不可用"
        case .french: "Lien e-mail indisponible"
        case .japanese: "メールリンクを利用できません"
        case .russian: "Ссылка на почту недоступна"
        case .spanish: "Enlace de correo no disponible"
        case .korean: "이메일 링크를 사용할 수 없습니다"
        case .german: "E-Mail-Link nicht verfügbar"
        }
    }
    static func supportIntro(_ l: ShellLanguage) -> String {
        switch l {
        case .english: "Email admin@go2china.space. Opening the link starts a draft in your mail app; review and send it there. This screen does not confirm delivery or a reply."
        case .chinese: "发送邮件至 admin@go2china.space。点击链接会在邮件应用中生成草稿，请审阅后自行发送。此页面不确认送达或回复。"
        case .french: "Écrivez à admin@go2china.space. Le lien crée un brouillon dans votre app Mail ; relisez et envoyez-le depuis celle-ci. Cet écran ne confirme ni la réception ni une réponse."
        case .japanese: "admin@go2china.space までメールをお送りください。リンクを開くとメールアプリで下書きが作成されますので、内容を確認して送信してください。この画面では受信や返信を確認しません。"
        case .russian: "Напишите на admin@go2china.space. Ссылка откроет черновик в почтовом приложении; проверьте и отправьте письмо там. Этот экран не подтверждает доставку или ответ."
        case .spanish: "Escribe a admin@go2china.space. El enlace abre un borrador en tu app de correo; revísalo y envíalo allí. Esta pantalla no confirma entrega ni respuesta."
        case .korean: "admin@go2china.space로 이메일을 보내 주세요. 링크를 열면 메일 앱에 초안이 생성되며, 확인 후 직접 전송하면 됩니다. 이 화면은 수신이나 회신을 확인하지 않습니다."
        case .german: "Schreibe an admin@go2china.space. Der Link erstellt einen Entwurf in deiner Mail-App; prüfe und sende ihn dort. Diese Ansicht bestätigt weder Zustellung noch Antwort."
        }
    }
    static func supportSection(_ l: ShellLanguage) -> String {
        switch l {
        case .english: "Support and contact"
        case .chinese: "支持与联系"
        case .french: "Assistance et contact"
        case .japanese: "サポートとお問い合わせ"
        case .russian: "Поддержка и контакты"
        case .spanish: "Soporte y contacto"
        case .korean: "지원 및 연락처"
        case .german: "Support & Kontakt"
        }
    }
    static func help(_ l: ShellLanguage) -> String {
        switch l {
        case .english: "Help"
        case .chinese: "帮助"
        case .french: "Aide"
        case .japanese: "ヘルプ"
        case .russian: "Помощь"
        case .spanish: "Ayuda"
        case .korean: "도움말"
        case .german: "Hilfe"
        }
    }
    static func support(_ l: ShellLanguage) -> String {
        switch l {
        case .english: "Support"
        case .chinese: "支持"
        case .french: "Assistance"
        case .japanese: "サポート"
        case .russian: "Поддержка"
        case .spanish: "Soporte"
        case .korean: "지원"
        case .german: "Support"
        }
    }
    static func amapSection(_ l: ShellLanguage) -> String {
        switch l {
        case .english: "AMap in this build"
        case .chinese: "此构建中的高德地图"
        case .french: "AMap dans cette version"
        case .japanese: "このビルドの AMap"
        case .russian: "AMap в этой сборке"
        case .spanish: "AMap en esta compilación"
        case .korean: "이 빌드의 AMap"
        case .german: "AMap in dieser Version"
        }
    }
    static func amapDetail(_ l: ShellLanguage) -> String {
        switch l {
        case .english: "AMap (北京高德图强科技有限公司) independently processes the viewed map region and device/network information for map display and security. Optional analytics are disabled. Your location is not requested. Loading requires separate explicit consent; the text itinerary remains available without a map."
        case .chinese: "高德（北京高德图强科技有限公司）独立处理查看区域及设备、网络信息，用于地图展示与安全保障。可选统计分析已关闭，不申请你的位置。加载地图需要另行明确同意；不加载也可完整阅读文字行程。"
        case .french: "AMap (北京高德图强科技有限公司) traite indépendamment la zone de carte affichée ainsi que des informations sur l’appareil et le réseau pour l’affichage et la sécurité. Les statistiques facultatives sont désactivées et votre position n’est pas demandée. Le chargement nécessite un accord explicite distinct ; l’itinéraire texte reste accessible sans carte."
        case .japanese: "AMap（北京高德图强科技有限公司）は地図表示と安全性のため、表示中の地図範囲および端末・ネットワーク情報を独立して処理します。任意の分析機能は無効で、位置情報は求めません。地図の読み込みには個別の明示的な同意が必要で、地図なしでも文字の旅程はすべて閲覧できます。"
        case .russian: "AMap (北京高德图强科技有限公司) самостоятельно обрабатывает просматриваемую область карты, а также данные устройства и сети для отображения и безопасности. Необязательная аналитика отключена, геолокация не запрашивается. Для загрузки карты требуется отдельное явное согласие; текстовый маршрут доступен и без карты."
        case .spanish: "AMap (北京高德图强科技有限公司) procesa de forma independiente la zona del mapa visible e información del dispositivo y red para mostrar el mapa y garantizar la seguridad. La analítica opcional está desactivada y no se solicita tu ubicación. Cargar el mapa requiere consentimiento explícito aparte; el itinerario en texto sigue disponible sin mapa."
        case .korean: "AMap(北京高德图强科技有限公司)은 지도 표시 및 보안을 위해 조회 중인 지도 영역과 기기·네트워크 정보를 독립적으로 처리합니다. 선택적 분석은 비활성화되어 있으며 위치를 요청하지 않습니다. 지도 불러오기는 별도의 명시적 동의가 필요하며, 지도 없이도 텍스트 일정을 모두 볼 수 있습니다."
        case .german: "AMap (北京高德图强科技有限公司) verarbeitet den angezeigten Kartenausschnitt sowie Geräte- und Netzwerkinformationen eigenständig für Kartendarstellung und Sicherheit. Optionale Analysen sind deaktiviert; dein Standort wird nicht abgefragt. Das Laden erfordert eine separate ausdrückliche Einwilligung; der Text-Reiseplan bleibt auch ohne Karte vollständig nutzbar."
        }
    }
    static func amapPolicy(_ l: ShellLanguage) -> String {
        switch l {
        case .english: "AMap SDK privacy policy"
        case .chinese: "高德 SDK 隐私政策"
        case .french: "Politique de confidentialité du SDK AMap"
        case .japanese: "AMap SDK プライバシーポリシー"
        case .russian: "Политика конфиденциальности SDK AMap"
        case .spanish: "Política de privacidad del SDK de AMap"
        case .korean: "AMap SDK 개인정보 처리방침"
        case .german: "Datenschutzerklärung des AMap-SDK"
        }
    }
}

#if os(iOS)
import CJLioUser
import SwiftUI

struct LaunchInformationSection: View {
    let language: ShellLanguage
    var body: some View {
        Section {
            Text(ShellBetaInformation.plans(language))
                .fixedSize(horizontal: false, vertical: true)
        } header: { ShellSectionHeading(title: ShellPublicInfoCopy.plansHeading(language)) }
    }
}

private struct ContactRow: View {
    let contact: ShellContact
    let language: ShellLanguage
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            if let destination = contact.emailURL {
                Link(contact.title(language), destination: destination)
                    .accessibilityIdentifier("support.email")
                    .accessibilityLabel(contact.title(language) + ": " + contact.address)
                    .accessibilityHint(ShellPublicInfoCopy.mailHint(language))
            } else {
                Text(ShellPublicInfoCopy.mailUnavailable(language))
            }
            Text(contact.address).textSelection(.enabled)
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}

struct SupportInformationView: View {
    let language: ShellLanguage
    var body: some View {
        List {
            Section {
                Text(ShellPublicInfoCopy.supportIntro(language))
            }
            Section(ShellPublicInfoCopy.supportSection(language)) {
                ContactRow(contact: .support, language: language)
            }
            Section {
                NavigationLink(ShellPublicInfoCopy.help(language), value: MemoryRoute.help)
                NavigationLink(PrivacySummary.title(language), value: MemoryRoute.privacy)
            }
        }.navigationTitle(ShellPublicInfoCopy.support(language))
    }
}

public struct PrivacyNoticeView: View {
    @Environment(\.lioPrivacyPaths) private var privacyPaths
    @Environment(\.lioAIProcessingRegion) private var environmentAIRegion
    let language: ShellLanguage
    /// The engineering shell links on to its Support page; Lio Settings has no such route (#1880).
    let showsSupportLink: Bool
    /// #2684: Lio's warm page and section style. Layout only: every sentence is `PrivacySummary` as approved.
    /// By default it follows `showsSupportLink`: Lio's Me opens this page without the Support link and gets the Lio
    /// style; the engineering shell, which links on to Support, keeps the system look.
    let lioStyled: Bool
    /// Optional release metadata shown when opened from a privacy policy update prompt (#2947).
    let release: PrivacyPolicyRelease?
    /// Optional explicit AI processing region override; falls back to `\.lioAIProcessingRegion` from active consent.
    let aiRegion: LioAIProcessingRegion?
    public init(language: ShellLanguage, showsSupportLink: Bool = true, lioStyled: Bool? = nil,
                release: PrivacyPolicyRelease? = nil, aiRegion: LioAIProcessingRegion? = nil) {
        self.language = language
        self.showsSupportLink = showsSupportLink
        self.lioStyled = lioStyled ?? !showsSupportLink
        self.release = release
        self.aiRegion = aiRegion
    }
    public var body: some View {
        List {
            if let release {
                Section {
                    Text(PrivacySummary.releaseHeading(language, release: release))
                        .font(.subheadline.weight(.semibold))
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("privacy.summary.release")
                    if PrivacySummary.shouldShowReleaseMismatchNote(for: release) {
                        Text(releaseMismatchText(release))
                            .font(.footnote)
                            .fixedSize(horizontal: false, vertical: true)
                            .accessibilityIdentifier("privacy.summary.release-note")
                    }
                }
                .modifier(LioPrivacyRow(on: lioStyled))
            }
            Section {
                Text(PrivacySummary.operatorLine(language))
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("privacy.summary.operator")
                Text(introText)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("privacy.summary.intro")
            }
            .modifier(LioPrivacyRow(on: lioStyled))
            if localAMapConfigured {
                Section(ShellPublicInfoCopy.amapSection(language)) {
                    Text(ShellPublicInfoCopy.amapDetail(language))
                        .fixedSize(horizontal:false,vertical:true)
                    Link(ShellPublicInfoCopy.amapPolicy(language),destination:URL(string:"https://lbs.amap.com/pages/privacy/")!)
                        .accessibilityIdentifier("privacy.amap.policy")
                }
            }
            // #1880: a short summary of the Go2China Privacy Policy 1.0 (approved by the coordinator under JT's
            // pre-authorisation, 2026-11-26). The full page generated from the policy text comes with #1747.
            ForEach(PrivacySummary.paragraphs(language, lioPaths: privacyPaths, aiRegion: aiRegion ?? environmentAIRegion), id: \.id) { paragraph in
                Section {
                    Text(paragraph.text)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("privacy.summary." + paragraph.id)
                } header: {
                    if lioStyled {
                        Text(paragraph.title).font(.headline).foregroundStyle(LioTheme.ink).textCase(nil)
                    } else {
                        Text(paragraph.title)
                    }
                }
                .modifier(LioPrivacyRow(on: lioStyled))
            }
            Section {
                ContactRow(contact: .support, language: language)
                if showsSupportLink {
                    NavigationLink(ShellPublicInfoCopy.support(language), value: MemoryRoute.support)
                }
            }
            .modifier(LioPrivacyRow(on: lioStyled))
        }
        .textSelection(.enabled)
        .modifier(LioPrivacyPage(on: lioStyled))
        .navigationTitle(PrivacySummary.title(language))
    }

    /// The intro sentence as written, with the policy address in it made tappable (#2684).
    private var introText: AttributedString {
        let intro = PrivacySummary.intro(language)
        var text = AttributedString(intro)
        if let range = text.range(of: PrivacySummary.policyURL), let url = URL(string: PrivacySummary.policyURL) {
            text[range].link = url
        }
        return text
    }
    private func releaseMismatchText(_ release: PrivacyPolicyRelease) -> AttributedString {
        var text = AttributedString(PrivacySummary.releaseMismatchNote(language, release: release))
        if let range = text.range(of: PrivacySummary.policyURL), let url = URL(string: PrivacySummary.policyURL) {
            text[range].link = url
        }
        return text
    }
    private var localAMapConfigured: Bool {
        #if DEBUG && G2C_AMAP_LOCAL && canImport(MAMapKit) && !targetEnvironment(simulator)
        AMapRecordedPlaceMap.isConfigured
        #else
        false
        #endif
    }
}
/// Lio rows on `surface` (#2684); the engineering shell keeps the system rows.
private struct LioPrivacyRow: ViewModifier {
    let on: Bool
    func body(content: Content) -> some View {
        if on { content.lioRow() } else { content }
    }
}

/// Lio's page canvas, ink text and porcelain links (#2684); the engineering shell keeps the system look.
private struct LioPrivacyPage: ViewModifier {
    let on: Bool
    func body(content: Content) -> some View {
        if on {
            // R1 (#2782): an inline title like the Lio tool pages, not the system large title.
            content.lioPage().foregroundStyle(LioTheme.ink).tint(LioTheme.porcelain)
                .navigationBarTitleDisplayMode(.inline)
        } else {
            content
        }
    }
}
#endif
