import Foundation

/// Step identifiers for the zero-dependency Payment Readiness self-check tool (L0 trust infra).
enum LioPaymentReadinessStep: String, CaseIterable, Identifiable, Sendable {
    case alipayLinked
    case wechatLinked
    case feeThresholdKnown
    case atmBackupReady
    case fxBackupReady

    var id: String { rawValue }

    var symbol: String {
        switch self {
        case .alipayLinked: "wallet.pass.fill"
        case .wechatLinked: "message.fill"
        case .feeThresholdKnown: "percent"
        case .atmBackupReady: "banknote"
        case .fxBackupReady: "arrow.left.arrow.right"
        }
    }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .alipayLinked:
            language.pick(
                en: "Alipay linked & passport verified",
                zh: "支付宝已绑定外卡并完成实名",
                fr: "Alipay lié et passeport vérifié",
                ja: "Alipayにカード登録・パスポート認証済み",
                ru: "Alipay привязан и паспорт подтверждён",
                es: "Alipay vinculado y pasaporte verificado",
                ko: "알리페이 해외카드 등록 및 여권 인증 완료",
                de: "Alipay verknüpft & Pass bestätigt"
            )
        case .wechatLinked:
            language.pick(
                en: "WeChat Pay linked & passport verified",
                zh: "微信支付已绑定外卡并完成实名",
                fr: "WeChat Pay lié et passeport vérifié",
                ja: "WeChat Payにカード登録・パスポート認証済み",
                ru: "WeChat Pay привязан и паспорт подтверждён",
                es: "WeChat Pay vinculado y pasaporte verificado",
                ko: "위챗페이 해외카드 등록 및 여권 인증 완료",
                de: "WeChat Pay verknüpft & Pass bestätigt"
            )
        case .feeThresholdKnown:
            language.pick(
                en: "Know the ¥200 fee-free threshold",
                zh: "了解单笔 ¥200 免 3% 手续费规则",
                fr: "Connaître le seuil sans frais de ¥200",
                ja: "1回¥200以下の手数料無料ルールを把握",
                ru: "Понимать порог ¥200 без комиссии 3%",
                es: "Conocer el umbral de ¥200 sin comisión",
                ko: "건당 ¥200 이하 수수료 면제 기준 숙지",
                de: "Gebührenfreie ¥200-Grenze kennen"
            )
        case .atmBackupReady:
            language.pick(
                en: "Backup cash / ATM plan ready",
                zh: "已备好现金与中行/工行取现方案",
                fr: "Plan espèces / DAB de secours prêt",
                ja: "予備の現金・ATM出金手段を準備済み",
                ru: "Готов запасной план: наличные / банкомат",
                es: "Plan de respaldo en efectivo / cajero listo",
                ko: "비상 현금 및 ATM 출금 대안 준비 완료",
                de: "Bargeld- & Geldautomaten-Backup bereit"
            )
        case .fxBackupReady:
            language.pick(
                en: "Multi-currency FX backup ready",
                zh: "已了解汇率换算与跨境转账备选",
                fr: "Solution de change multi-devises prête",
                ja: "外貨両替・送金の予備手段を確認済み",
                ru: "Готов запасной вариант обмена валют",
                es: "Opción de respaldo para cambio de divisas lista",
                ko: "환전 및 해외 송금 대안 확인 완료",
                de: "Fremdwährungs-Backup vorbereitet"
            )
        }
    }

    func detail(_ language: LioLanguage) -> String {
        switch self {
        case .alipayLinked:
            language.pick(
                en: "In Alipay: Me → Bank Cards → Add your Visa/Mastercard and complete passport verification if prompted.",
                zh: "路径：支付宝 → 我的 → 银行卡 → 绑定 Visa/Mastercard 等境外卡，并按提示完成护照实名核验。",
                fr: "Dans Alipay : Moi → Cartes bancaires → Ajoutez votre Visa/Mastercard et validez votre passeport si demandé.",
                ja: "Alipayの「Me → Bank Cards」から Visa / Mastercard を登録し、求められた場合はパスポート認証を完了します。",
                ru: "В Alipay: Me → Bank Cards → добавьте Visa/Mastercard и при запросе пройдите проверку по паспорту.",
                es: "En Alipay: Yo → Tarjetas bancarias → añade tu Visa/Mastercard y completa la verificación de pasaporte si se solicita.",
                ko: "Alipay에서 「Me → Bank Cards」로 이동해 Visa/Mastercard를 등록하고 안내 시 여권 인증을 완료하세요.",
                de: "In Alipay: Ich → Bankkarten → Visa/Mastercard hinzufügen und bei Aufforderung die Passbestätigung abschließen."
            )
        case .wechatLinked:
            language.pick(
                en: "In WeChat: Me → Services → Wallet → Bank Cards → Add your international card. Note: transfers & red packets aren't supported on foreign cards.",
                zh: "路径：微信 → 我 → 服务 → 钱包 → 银行卡 → 添加境外卡。注意：外卡暂不支持转账和发红包。",
                fr: "Dans WeChat : Moi → Services → Portefeuille → Cartes bancaires → ajoutez votre carte internationale. Virements et enveloppes rouges non pris en charge.",
                ja: "WeChatの「Me → Services → Wallet → Bank Cards」から海外カードを登録します。海外カードは送金・紅包に非対応です。",
                ru: "В WeChat: Я → Сервисы → Кошелёк → Банковские карты → добавьте международную карту. Переводы и красные конверты недоступны.",
                es: "En WeChat: Yo → Servicios → Cartera → Tarjetas bancarias → añade tu tarjeta internacional. No admite transferencias ni sobres rojos.",
                ko: "WeChat에서 「Me → Services → Wallet → Bank Cards」로 해외카드를 등록하세요. 해외카드는 송금과 홍바오를 지원하지 않습니다.",
                de: "In WeChat: Ich → Dienste → Wallet → Bankkarten → internationale Karte hinzufügen. Hinweis: Überweisungen & rote Umschläge werden nicht unterstützt."
            )
        case .feeThresholdKnown:
            language.pick(
                en: "Single international card payments up to ¥200 carry no service fee; above ¥200 a 3% fee applies. Check the final fee on the payment screen.",
                zh: "支付宝/微信外卡单笔不超过 ¥200 免收 3% 服务费，超过 ¥200 加收 3%。最终费用以付款页为准。",
                fr: "Les paiements par carte internationale jusqu'à ¥200 sont sans frais ; au-delà de ¥200, des frais de 3 % s'appliquent. Vérifiez l'écran de paiement.",
                ja: "海外カード決済は1回¥200以下で手数料無料、¥200超で3%が加算されます。最終金額は決済画面で確認してください。",
                ru: "Платежи международной картой до ¥200 — без комиссии; свыше ¥200 взимается 3%. Итоговая комиссия показана на экране оплаты.",
                es: "Los pagos únicos con tarjeta internacional de hasta ¥200 no tienen comisión; por encima de ¥200 se aplica un 3 %. Comprueba el importe final al pagar.",
                ko: "해외카드 단일 결제 ¥200 이하는 수수료 무료, ¥200 초과는 3% 수수료가 부과됩니다. 최종 수수료는 결제 화면에서 확인하세요.",
                de: "Einzelzahlungen mit internationaler Karte bis ¥200 sind gebührenfrei; darüber fallen 3 % Servicegebühr an. Maßgeblich ist die Anzeige im Zahlungsfenster."
            )
        case .atmBackupReady:
            language.pick(
                en: "Bank of China (中国银行) and ICBC (中国工商银行) ATMs widely accept foreign Visa/Mastercard debit cards displaying the matching network logo.",
                zh: "中国银行、中国工商银行等多数网点 ATM 带有 Visa/Mastercard 标识，可用于外卡提取人民币备用。",
                fr: "Les distributeurs Bank of China (中国银行) et ICBC (中国工商银行) acceptent largement les cartes Visa/Mastercard étrangères portant le logo correspondant.",
                ja: "中国銀行（中国银行）や中国工商銀行（中国工商银行）のATMは、Visa/Mastercard対応表示があれば海外デビットカードでの現金引き出しに対応しています。",
                ru: "Банкоматы Bank of China (中国银行) и ICBC (中国工商银行) с логотипами Visa/Mastercard широко принимают зарубежные карты для снятия юаней.",
                es: "Los cajeros de Bank of China (中国银行) e ICBC (中国工商银行) con logotipo Visa/Mastercard suelen aceptar tarjetas extranjeras para retirar yuanes.",
                ko: "중국은행(中国银行)과 중국공상은행(中国工商银行) ATM 중 Visa/Mastercard 로고가 있는 기기에서 해외 카드로 현금을 출금할 수 있습니다.",
                de: "Geldautomaten der Bank of China (中国银行) und ICBC (中国工商银行) mit Visa-/Mastercard-Logo akzeptieren in der Regel ausländische Karten für RMB-Abhebungen."
            )
        case .fxBackupReady:
            language.pick(
                en: "Check live reference rates before converting. You can also inspect Wise below (opened in-app).",
                zh: "换汇前可先核对参考汇率，也可在下方应用内打开 Wise 查看费率。",
                fr: "Consultez les taux de référence avant de convertir. Vous pouvez aussi ouvrir Wise ci-dessous dans l'app.",
                ja: "両替前に参考レートを確認しましょう。下からアプリ内で Wise の手数料も確認できます。",
                ru: "Перед обменом сверьтесь с ориентировочным курсом. Ниже также можно открыть Wise прямо в приложении.",
                es: "Revisa los tipos de cambio de referencia antes de convertir. También puedes abrir Wise abajo dentro de la app.",
                ko: "환전 전 기준 환율을 확인하세요. 아래에서 앱 내로 Wise 요율도 확인할 수 있습니다.",
                de: "Prüfe vor dem Umtausch die aktuellen Referenzkurse. Unten kannst du Wise direkt in der App öffnen."
            )
        }
    }
}

/// Pure progress state for the Payment Readiness self-check checklist (stored locally only).
struct LioPaymentReadinessState: Equatable, Sendable {
    static let storageKey = "lio.paymentReadiness.completed"
    static let directoryName = LioAccountFolders.paymentReadinessDirectoryName
    static let filename = LioAccountFolders.paymentReadinessFileName

    static func storageDirectory(inMessageDirectory directory: URL) -> URL {
        LioAccountFolders.paymentReadiness(inMessageDirectory: directory)
    }

    private(set) var completed: Set<LioPaymentReadinessStep>

    init(completed: Set<LioPaymentReadinessStep> = []) {
        self.completed = completed
    }

    var completedCount: Int { completed.count }
    var totalCount: Int { LioPaymentReadinessStep.allCases.count }

    var fraction: Double {
        guard totalCount > 0 else { return 0 }
        return Double(completedCount) / Double(totalCount)
    }

    var isReady: Bool {
        completedCount == totalCount
    }

    var hasCoreWalletReady: Bool {
        completed.contains(.alipayLinked) || completed.contains(.wechatLinked)
    }

    mutating func toggle(_ step: LioPaymentReadinessStep) {
        if completed.contains(step) {
            completed.remove(step)
        } else {
            completed.insert(step)
        }
    }

    func isCompleted(_ step: LioPaymentReadinessStep) -> Bool {
        completed.contains(step)
    }

    static func load(defaults: UserDefaults = .standard) -> LioPaymentReadinessState {
        let saved = defaults.stringArray(forKey: storageKey) ?? []
        let parsed = Set(saved.compactMap(LioPaymentReadinessStep.init(rawValue:)))
        return LioPaymentReadinessState(completed: parsed)
    }

    func save(defaults: UserDefaults = .standard) {
        let values = completed.map(\.rawValue).sorted()
        defaults.set(values, forKey: Self.storageKey)
    }

    /// Account-scoped persistence with `.completeFileProtection` and `isExcludedFromBackup = true` (zero iCloud backup / zero cross-account leak).
    static func load(from directory: URL) -> LioPaymentReadinessState {
        let url = directory.appendingPathComponent(filename, isDirectory: false)
        guard let data = try? Data(contentsOf: url),
              let saved = try? JSONDecoder().decode([String].self, from: data) else {
            return LioPaymentReadinessState()
        }
        return LioPaymentReadinessState(completed: Set(saved.compactMap(LioPaymentReadinessStep.init(rawValue:))))
    }

    func save(in directory: URL) throws {
        try FileManager.default.createDirectory(
            at: directory,
            withIntermediateDirectories: true,
            attributes: [.posixPermissions: 0o700]
        )
        var folder = directory
        var dirValues = URLResourceValues()
        dirValues.isExcludedFromBackup = true
        try folder.setResourceValues(dirValues)

        let values = completed.map(\.rawValue).sorted()
        let data = try JSONEncoder().encode(values)
        var url = directory.appendingPathComponent(Self.filename, isDirectory: false)
        #if os(iOS)
        try data.write(to: url, options: [.atomic, .completeFileProtection])
        #else
        try data.write(to: url, options: [.atomic])
        #endif
        try? FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: url.path)
        var fileValues = URLResourceValues()
        fileValues.isExcludedFromBackup = true
        try url.setResourceValues(fileValues)
    }

    static func clear(in directory: URL) {
        try? FileManager.default.removeItem(at: directory.appendingPathComponent(filename, isDirectory: false))
    }
}

#if os(iOS)
import SwiftUI

/// Interactive payment readiness checklist for Toolkit & Payment Guide (L0 trust infra).
struct LioPaymentReadinessView: View {
    let language: LioLanguage
    var affiliateConfig: LioAffiliateConfig = .fromBundle()
    var defaults: UserDefaults = .standard

    @Environment(\.lioMessageDirectory) private var messageDirectory
    @Environment(\.lioRoadbookDirectory) private var roadbookDirectory
    @State private var state = LioPaymentReadinessState()
    @State private var safariTarget: LioSafariDestination?

    private var paymentDirectory: URL? {
        let root = messageDirectory ?? LioReturnHotelTools.messageDirectory(roadbookDirectory: roadbookDirectory)
        return root.map(LioPaymentReadinessState.storageDirectory(inMessageDirectory:))
    }

    private var wiseLink: LioAffiliateLinkResult {
        LioAffiliateLinkBuilder.buildWiseURL(config: affiliateConfig)
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                progressCard
                checklistCard
                atmAndFeeTipsCard
                LioPaymentFeeSplitRescueCard(language: language)
                wiseCard
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .lioPageCanvas()
        .lioNavigationBarBackground()
        .navigationTitle(language.pick(
            en: "Payment readiness",
            zh: "支付开通体检",
            fr: "Préparation des paiements",
            ja: "決済準備チェック",
            ru: "Готовность к оплате",
            es: "Preparación de pagos",
            ko: "결제 준비 점검",
            de: "Zahlungsbereitschaft"
        ))
        .navigationBarTitleDisplayMode(.inline)
        .onAppear { reloadState() }
        .onChange(of: paymentDirectory) { _, _ in reloadState() }
        .lioInAppSafari(item: $safariTarget, language: language)
    }

    private func reloadState() {
        if let paymentDirectory {
            state = LioPaymentReadinessState.load(from: paymentDirectory)
        } else {
            state = LioPaymentReadinessState.load(defaults: defaults)
        }
    }

    private func persistState() {
        if let paymentDirectory {
            try? state.save(in: paymentDirectory)
        } else {
            state.save(defaults: defaults)
        }
    }

    private var progressCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: .firstTextBaseline) {
                Text(
                    state.isReady
                        ? language.pick(
                            en: "All payment checks complete",
                            zh: "支付体检已全部就绪",
                            fr: "Toutes les vérifications sont terminées",
                            ja: "すべての決済準備が完了しました",
                            ru: "Все проверки оплаты пройдены",
                            es: "Todas las comprobaciones de pago listas",
                            ko: "모든 결제 준비 점검 완료",
                            de: "Alle Zahlungsprüfungen abgeschlossen"
                        )
                        : language.pick(
                            en: "Payment setup score",
                            zh: "支付准备进度",
                            fr: "Progression de la configuration",
                            ja: "決済準備の進捗",
                            ru: "Прогресс настройки оплаты",
                            es: "Progreso de configuración",
                            ko: "결제 설정 진행도",
                            de: "Zahlungs-Check-Fortschritt"
                        )
                )
                .font(.headline)
                .accessibilityAddTraits(.isHeader)
                Spacer(minLength: 8)
                Text("\(state.completedCount)/\(state.totalCount)")
                    .font(.headline.monospacedDigit())
                    .foregroundStyle(state.isReady ? LioTheme.jade : LioTheme.ink)
                    .accessibilityIdentifier("lio.payment-readiness.score")
            }
            ProgressView(value: state.fraction)
                .tint(state.isReady ? LioTheme.jade : LioTheme.vermilion)
            Text(
                state.hasCoreWalletReady
                    ? language.pick(
                        en: "At least one mobile wallet is linked. Keep a backup physical card and small cash just in case.",
                        zh: "至少已绑定一个移动支付钱包，建议同时备一张实体外卡与少量人民币现金。",
                        fr: "Au moins un portefeuille mobile est lié. Gardez une carte physique de secours et un peu d'espèces.",
                        ja: "モバイル決済が1つ以上登録済みです。念のため予備の物理カードと少額の現金も用意しておくと安心です。",
                        ru: "Привязан хотя бы один мобильный кошелёк. На всякий случай держите при себе карту и немного наличных.",
                        es: "Al menos un monedero móvil está vinculado. Lleva una tarjeta física de respaldo y algo de efectivo por si acaso.",
                        ko: "모바일 지갑이 1개 이상 연결되었습니다. 만약을 대비해 실물 카드와 소액 현금을 함께 준비하세요.",
                        de: "Mindestens eine mobile Wallet ist verknüpft. Halte sicherheitshalber eine physische Karte und etwas Bargeld bereit."
                    )
                    : language.pick(
                        en: "Link Alipay or WeChat Pay before your first ride, metro gate, or meal in China.",
                        zh: "建议落地前先绑定支付宝或微信支付，方便乘车、扫码点餐与日常消费。",
                        fr: "Liez Alipay ou WeChat Pay avant votre premier trajet, passage au métro ou repas en Chine.",
                        ja: "中国到着前に Alipay または WeChat Pay を登録しておくと、移動や食事の支払いがスムーズです。",
                        ru: "Привяжите Alipay или WeChat Pay до первой поездки, входа в метро или оплаты еды в Китае.",
                        es: "Vincula Alipay o WeChat Pay antes de tu primer trayecto, entrada al metro o comida en China.",
                        ko: "중국에서의 첫 이동, 지하철 이용 또는 식사 전에 Alipay나 WeChat Pay를 연결해 두세요.",
                        de: "Verknüpfe Alipay oder WeChat Pay vor deiner ersten Fahrt, U-Bahn-Nutzung oder Mahlzeit in China."
                    )
            )
            .font(.footnote)
            .foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var checklistCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            ForEach(Array(LioPaymentReadinessStep.allCases.enumerated()), id: \.element.id) { index, step in
                if index > 0 { Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth) }
                let checked = state.isCompleted(step)
                Button {
                    state.toggle(step)
                    persistState()
                } label: {
                    HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                        Image(systemName: checked ? "checkmark.circle.fill" : "circle")
                            .font(.title3)
                            .foregroundStyle(checked ? LioTheme.jade : LioTheme.inkSecondary)
                            .padding(.top, 2)
                            .accessibilityHidden(true)
                        VStack(alignment: .leading, spacing: 3) {
                            Label(step.title(language), systemImage: step.symbol)
                                .font(.subheadline.weight(.semibold))
                                .foregroundStyle(LioTheme.ink)
                                .fixedSize(horizontal: false, vertical: true)
                            Text(step.detail(language))
                                .font(.caption)
                                .foregroundStyle(LioTheme.inkSecondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        Spacer(minLength: 0)
                    }
                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(checked ? [.isSelected] : [])
                .accessibilityIdentifier("lio.payment-readiness.step.\(step.rawValue)")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var atmAndFeeTipsCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Label(
                language.pick(
                    en: "¥200 fee rule & ATM cash",
                    zh: "¥200 手续费阈值与 ATM 取现",
                    fr: "Règle des ¥200 et retrait DAB",
                    ja: "¥200手数料ルールとATM出金",
                    ru: "Правило ¥200 и снятие наличных",
                    es: "Regla de ¥200 y efectivo en cajeros",
                    ko: "¥200 수수료 기준 및 ATM 출금",
                    de: "¥200-Gebührenregel & Geldautomaten"
                ),
                systemImage: "info.circle"
            )
            .font(.headline)
            .accessibilityAddTraits(.isHeader)
            Text(language.pick(
                en: "• ≤ ¥200 per foreign-card scan: 0% service fee.\n• > ¥200 per foreign-card scan: 3% service fee added by Alipay / WeChat Pay.\n• ATM withdrawal: look for Bank of China (中国银行) or ICBC (中国工商银行) ATMs with Visa/Mastercard logos.",
                zh: "• 外卡扫码单笔 ≤ ¥200：免收 3% 服务费。\n• 外卡扫码单笔 > ¥200：支付宝 / 微信支付加收 3% 服务费。\n• 外卡取现：认准带有 Visa/Mastercard 标识的中国银行或中国工商银行 ATM。",
                fr: "• ≤ ¥200 par paiement par carte étrangère : 0 % de frais.\n• > ¥200 par paiement : 3 % de frais ajoutés par Alipay / WeChat Pay.\n• Retrait DAB : cherchez les distributeurs Bank of China (中国银行) ou ICBC (中国工商银行) avec logo Visa/Mastercard.",
                ja: "• 海外カードQR決済 1回 ≤ ¥200：手数料 0%。\n• 海外カードQR決済 1回 > ¥200：Alipay / WeChat Pay で 3% の手数料。\n• ATM出金：Visa/Mastercard 標識のある中国銀行（中国银行）または中国工商銀行（中国工商银行）のATMを利用。",
                ru: "• ≤ ¥200 за платёж иностранной картой: комиссия 0%.\n• > ¥200 за платёж: Alipay / WeChat Pay добавляют комиссию 3%.\n• Снятие в банкомате: ищите банкоматы Bank of China (中国银行) или ICBC (中国工商银行) с логотипом Visa/Mastercard.",
                es: "• ≤ ¥200 por pago QR con tarjeta extranjera: 0 % de comisión.\n• > ¥200 por pago: Alipay / WeChat Pay añaden un 3 % de comisión.\n• Retiro en cajero: busca cajeros de Bank of China (中国银行) o ICBC (中国工商银行) con logotipo Visa/Mastercard.",
                ko: "• 해외카드 QR 결제 건당 ≤ ¥200: 수수료 0%.\n• 해외카드 QR 결제 건당 > ¥200: Alipay / WeChat Pay에서 3% 수수료 부과.\n• ATM 출금: Visa/Mastercard 로고가 있는 중국은행(中国银行) 또는 중국공상은행(中国工商银行) ATM 이용.",
                de: "• ≤ ¥200 pro Zahlung mit ausländischer Karte: 0 % Servicegebühr.\n• > ¥200 pro Zahlung: 3 % Gebühr über Alipay / WeChat Pay.\n• Geldautomat: Achte auf Automaten der Bank of China (中国银行) oder ICBC (中国工商银行) mit Visa-/Mastercard-Logo."
            ))
            .font(.footnote)
            .foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var wiseCard: some View {
        let link = wiseLink
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(spacing: LioTheme.Spacing.xs) {
                Text(language.pick(
                    en: "Currency conversion (Wise)",
                    zh: "换汇入口（Wise）",
                    fr: "Change de devises (Wise)",
                    ja: "外貨両替（Wise）",
                    ru: "Обмен валюты (Wise)",
                    es: "Cambio de divisas (Wise)",
                    ko: "환전 (Wise)",
                    de: "Währungsumrechnung (Wise)"
                ))
                .font(.headline)
                Spacer(minLength: 4)
                LioChannelDisclosureBadge(
                    isOfficial: link.isOfficial,
                    language: language,
                    affiliateActive: link.affiliateActive
                )
            }
            Text(link.disclosure(language))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            Button {
                safariTarget = LioSafariDestination.make(from: link, language: language)
            } label: {
                Label(
                    language.pick(
                        en: "Open Wise in-app",
                        zh: "应用内打开 Wise",
                        fr: "Ouvrir Wise dans l'app",
                        ja: "アプリ内で Wise を開く",
                        ru: "Открыть Wise в приложении",
                        es: "Abrir Wise en la app",
                        ko: "앱 내에서 Wise 열기",
                        de: "Wise in der App öffnen"
                    ),
                    systemImage: "safari"
                )
                .frame(maxWidth: .infinity)
            }
            .buttonStyle(LioSecondaryButtonStyle())
            .accessibilityIdentifier("lio.payment-readiness.wise")
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }
}
#endif
