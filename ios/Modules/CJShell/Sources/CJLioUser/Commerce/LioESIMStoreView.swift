import CJTripClient
import Foundation

/// Pure resolver preventing normal unlocked non-CH/A iPhones from being falsely labeled as
/// Mainland China CH/A dual-SIM or carrier-locked simply because preflight toggles start unchecked.
/// Fallback guidance displays ONLY on true silent hardware detection OR explicit user declaration.
enum LioESIMStoreFallbackResolver {
    static func resolve(
        silentSnapshot: TripDeviceCapabilitySnapshot = TripDeviceCapabilitySnapshot(),
        declaredIncompatibility: TripDeviceESIMEligibility? = nil
    ) -> TripDeviceESIMEligibility {
        let silent = TripDeviceCapabilityDetector.evaluate(silentSnapshot)
        if !silent.supportsNativeESIM {
            return silent
        }
        if let declaredIncompatibility, !declaredIncompatibility.supportsNativeESIM {
            return declaredIncompatibility
        }
        return .esimReady
    }
}

#if os(iOS)
import SwiftUI
import UIKit

/// Production-ready native eSIM store (ADR-0018 Wave C2b).
/// - When `G2CCommerceESIMEnabled` is `false` (default) or no live quotes exist: shows honest info guide &
///   compatibility self-check mode (never fabricates prices or fake checkout buttons).
/// - When enabled with live quotes: recommends a plan by trip days, enforces the 3-item pre-purchase
///   checklist, and provides iOS 17.4+ one-tap install + offline QR + manual SM-DP+ fallback.
struct LioESIMStoreView: View {
    let language: LioLanguage
    var isEnabled: Bool = LioESIMFeature.isEnabled()
    var previewModeEnabled: Bool = LioCommercePreviewModeFeature.isEnabled()
    var plans: [LioESIMPlan] = []
    var initialTripDays: Int = 7
    var activeLPAPayload: String? = nil
    var onCheckout: ((LioESIMPlan) -> Void)? = nil

    @State private var coverage: LioESIMCoverage = .mainland
    @State private var tripDays: Int
    @State private var checklist = LioESIMPreflightChecklist()
    @State private var declaredIncompatibility: TripDeviceESIMEligibility? = nil
    @State private var manualLPAInput: String
    @State private var copiedField: String?
    @State private var cachedQRLPA: String = ""
    @State private var cachedQRImage: UIImage?
    @State private var previewOrderPlan: LioESIMPlan?
    @State private var now: Date = .now
    @Environment(\.openURL) private var openURL

    init(
        language: LioLanguage,
        isEnabled: Bool = LioESIMFeature.isEnabled(),
        previewModeEnabled: Bool = LioCommercePreviewModeFeature.isEnabled(),
        plans: [LioESIMPlan] = [],
        initialTripDays: Int = 7,
        activeLPAPayload: String? = nil,
        onCheckout: ((LioESIMPlan) -> Void)? = nil
    ) {
        self.language = language
        self.isEnabled = isEnabled
        self.previewModeEnabled = previewModeEnabled
        self.plans = plans
        self.initialTripDays = max(1, min(60, initialTripDays))
        self.activeLPAPayload = activeLPAPayload
        self.onCheckout = onCheckout
        _tripDays = State(initialValue: max(1, min(60, initialTripDays)))
        _manualLPAInput = State(initialValue: activeLPAPayload ?? "")
    }

    private var isUsingPreviewPlans: Bool {
        isEnabled && previewModeEnabled && plans.isEmpty
    }

    private var effectivePlans: [LioESIMPlan] {
        isUsingPreviewPlans ? LioCommercePreviewData.demoESIMPlans(now: now) : plans
    }

    private var matchingPlans: [LioESIMPlan] {
        LioESIMStoreLogic.availablePlans(for: coverage, from: effectivePlans, now: now)
    }

    private var recommendedID: String? {
        LioESIMStoreLogic.recommendedPlanID(for: tripDays, coverage: coverage, plans: effectivePlans, now: now)
    }

    private var hasLiveStore: Bool {
        isEnabled && !matchingPlans.isEmpty
    }

    private var parsedLPA: LioESIMInstallHelper.LPAPayload? {
        LioESIMInstallHelper.parseLPA(manualLPAInput)
    }

    private var resolvedDeviceEligibility: TripDeviceESIMEligibility {
        LioESIMStoreFallbackResolver.resolve(
            silentSnapshot: TripDeviceCapabilitySnapshot(),
            declaredIncompatibility: declaredIncompatibility
        )
    }

    private var bufferedReadinessPlan: TripReadinessESIMPlan {
        TripReadinessESIMPlan.derive(
            tripDays: tripDays,
            device: TripDeviceCapabilitySnapshot(
                carrierLocked: declaredIncompatibility == .carrierLocked,
                hardwareSupportsESIM: declaredIncompatibility != .hardwareUnsupported
            )
        )
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                if isUsingPreviewPlans {
                    LioCommercePreviewBanner(language: language)
                }
                if !isEnabled {
                    infoOnlyBanner
                } else if matchingPlans.isEmpty {
                    noQuotesBanner
                }

                preflightCard

                if !resolvedDeviceEligibility.supportsNativeESIM {
                    LioPhysicalSIMFallbackCard(
                        language: language,
                        eligibility: resolvedDeviceEligibility
                    )
                }

                if isEnabled {
                    coverageAndTripControls
                    if !matchingPlans.isEmpty {
                        planCards
                    }
                }

                installHelperCard
                guideCard
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .lioPageCanvas()
        .lioNavigationBarBackground()
        .navigationTitle(LioESIMCopy.pageTitle(language))
        .navigationBarTitleDisplayMode(.inline)
        .onAppear {
            now = .now
            refreshCachedQR()
        }
        .onChange(of: manualLPAInput) { _, _ in
            refreshCachedQR()
        }
        .sheet(item: $previewOrderPlan) { plan in
            previewOrderSheet(plan)
        }
    }

    // MARK: - Banners (Fail-Closed)

    private var infoOnlyBanner: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Label(LioESIMCopy.infoModeBadge(language), systemImage: "info.circle.fill")
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
            Text(LioESIMCopy.infoModeBody(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.esim.info-banner")
    }

    private var noQuotesBanner: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Label(
                language.pick(
                    en: "Live quotes unavailable",
                    zh: "暂无实时报价",
                    fr: "Tarifs en direct indisponibles",
                    ja: "リアルタイム見積もりなし",
                    ru: "Актуальные цены недоступны",
                    es: "Tarifas en vivo no disponibles",
                    ko: "실시간 요금 없음",
                    de: "Live-Preise nicht verfügbar"
                ),
                systemImage: "clock.badge.exclamationmark"
            )
            .font(.subheadline.weight(.semibold))
            .foregroundStyle(LioTheme.ink)
            Text(LioESIMCopy.noLiveQuotesBody(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.esim.no-quotes")
    }

    // MARK: - Mandatory 3-Item Preflight Checklist

    private var preflightCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            HStack(alignment: .firstTextBaseline) {
                Text(LioESIMCopy.preflightHeading(language))
                    .font(.headline)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.isHeader)
                Spacer(minLength: 8)
                Text("\(checklist.completedCount)/\(LioESIMPreflightChecklist.totalCount)")
                    .font(.subheadline.weight(.semibold).monospacedDigit())
                    .foregroundStyle(checklist.canProceedToCheckout ? LioTheme.jade : LioTheme.inkSecondary)
            }

            checkRow(
                isOn: $checklist.hardwareSupportsESIM,
                title: LioESIMCopy.checkHardwareTitle(language),
                detail: LioESIMCopy.checkHardwareDetail(language),
                id: "lio.esim.check.hardware"
            )
            Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth)
            checkRow(
                isOn: $checklist.notMainlandDualPhysicalSIMOnly,
                title: LioESIMCopy.checkMainlandTitle(language),
                detail: LioESIMCopy.checkMainlandDetail(language),
                id: "lio.esim.check.mainland"
            )
            Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth)
            checkRow(
                isOn: $checklist.carrierUnlocked,
                title: LioESIMCopy.checkUnlockedTitle(language),
                detail: LioESIMCopy.checkUnlockedDetail(language),
                id: "lio.esim.check.unlocked"
            )

            if checklist.canProceedToCheckout {
                Label(
                    language.pick(
                        en: "Ready for eSIM installation.",
                        zh: "已通过基础兼容性自检。",
                        fr: "Prêt pour l'installation de l'eSIM.",
                        ja: "eSIMインストールの基本チェックが完了しました。",
                        ru: "Устройство готово к установке eSIM.",
                        es: "Listo para instalar la eSIM.",
                        ko: "기본 eSIM 호환성 점검을 완료했습니다.",
                        de: "Bereit für die eSIM-Installation."
                    ),
                    systemImage: "checkmark.seal.fill"
                )
                .font(.footnote.weight(.semibold))
                .foregroundStyle(LioTheme.jade)
                .accessibilityIdentifier("lio.esim.check.passed")
            } else {
                Menu {
                    Button(LioReadinessCopy.fallbackHeading(.mainlandChinaDualPhysicalSIM, language)) {
                        declaredIncompatibility = .mainlandChinaDualPhysicalSIM
                    }
                    Button(LioReadinessCopy.fallbackHeading(.carrierLocked, language)) {
                        declaredIncompatibility = .carrierLocked
                    }
                    if declaredIncompatibility != nil {
                        Button(language.pick(
                            en: "My phone supports eSIM (hide fallback)",
                            zh: "我的手机支持 eSIM（收起实体卡方案）",
                            fr: "Mon téléphone supporte l'eSIM",
                            ja: "eSIM対応端末です（閉じる）",
                            ru: "Мой телефон поддерживает eSIM",
                            es: "Mi móvil admite eSIM",
                            ko: "내 기기는 eSIM을 지원합니다",
                            de: "Mein iPhone unterstützt eSIM (ausblenden)"
                        )) {
                            declaredIncompatibility = nil
                        }
                    }
                } label: {
                    Label(
                        language.pick(
                            en: "Using a Mainland China (CH/A) or carrier-locked iPhone? See physical SIM & +86 options",
                            zh: "使用国行双卡（CH/A）或锁网机？查看机场实体卡与 +86 方案",
                            fr: "iPhone Chine continentale (CH/A) ou verrouillé ? Voir les options SIM physique & +86",
                            ja: "中国本土モデル（CH/A）やSIMロック端末ですか？物理SIM・+86案内を見る",
                            ru: "У вас iPhone из материкового Китая (CH/A) или с SIM-локом? Варианты с физической SIM и +86",
                            es: "¿Usas iPhone de China continental (CH/A) o bloqueado? Ver opciones SIM física y +86",
                            ko: "중국 본토(CH/A) 또는 통신사 잠금 아이폰인가요? 물리 SIM·+86 대안 보기",
                            de: "iPhone aus Festlandchina (CH/A) oder mit SIM-Lock? Physische SIM- & +86-Optionen ansehen"
                        ),
                        systemImage: "simcard.2"
                    )
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.vermilion)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, minHeight: 40, alignment: .leading)
                }
                .accessibilityIdentifier("lio.esim.declare-incompatible")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.esim.preflight")
    }

    private func checkRow(isOn: Binding<Bool>, title: String, detail: String, id: String) -> some View {
        Toggle(isOn: isOn) {
            VStack(alignment: .leading, spacing: 2) {
                Text(title)
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                Text(detail)
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .toggleStyle(.switch)
        .frame(minHeight: 44)
        .accessibilityIdentifier(id)
    }

    // MARK: - Live Catalog (Only when enabled AND real quotes supplied)

    private var coverageAndTripControls: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Menu {
                ForEach(LioESIMCoverage.allCases) { option in
                    Button(option.title(language)) { coverage = option }
                }
            } label: {
                HStack {
                    Text(coverage.title(language))
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                    Spacer()
                    Image(systemName: "chevron.down")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                .padding(.horizontal, LioTheme.Spacing.sm)
                .frame(maxWidth: .infinity, minHeight: 44)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
            }
            .accessibilityIdentifier("lio.esim.coverage")

            Stepper(
                language.pick(
                    en: "Travel days · \(tripDays)",
                    zh: "旅行天数 · \(tripDays) 天",
                    fr: "Jours de voyage · \(tripDays)",
                    ja: "旅行日数 · \(tripDays)日",
                    ru: "Дней поездки · \(LioVisaStayCopy.russianDays(tripDays))",
                    es: "Días de viaje · \(tripDays)",
                    ko: "여행 일수 · \(tripDays)일",
                    de: "Reisetage · \(tripDays)"
                ),
                value: $tripDays,
                in: 1...60
            )
            .frame(minHeight: 44)
            .accessibilityIdentifier("lio.esim.trip-days")

            Text(LioReadinessCopy.esimTierSummary(
                tripDays: bufferedReadinessPlan.tripDays,
                bufferDays: bufferedReadinessPlan.bufferedCoverageDays,
                tierDays: bufferedReadinessPlan.recommendedTierDays,
                dataGB: bufferedReadinessPlan.suggestedDataGB,
                language
            ))
            .font(.caption)
            .foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityIdentifier("lio.esim.buffered-tier")
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private func localizedPlanDays(_ days: Int) -> String {
        switch language {
        case .english: days == 1 ? "1 day" : "\(days) days"
        case .chinese: "\(days) 天"
        case .french: days <= 1 ? "\(days) jour" : "\(days) jours"
        case .japanese: "\(days)日間"
        case .russian: LioVisaStayCopy.russianDays(days)
        case .spanish: days == 1 ? "1 día" : "\(days) días"
        case .korean: "\(days)일"
        case .german: days == 1 ? "1 Tag" : "\(days) Tage"
        }
    }

    private var planCards: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            ForEach(matchingPlans) { plan in
                let isRecommended = plan.id == recommendedID
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    HStack(alignment: .firstTextBaseline) {
                        Text("\(localizedPlanDays(plan.days)) · \(plan.gigabytes) GB")
                            .font(.headline)
                        Spacer(minLength: 8)
                        Text(plan.formattedPriceUSD)
                            .font(.headline.monospacedDigit())
                    }
                    HStack(spacing: LioTheme.Spacing.xs) {
                        Text(language.pick(
                            en: "Supplier: \(plan.supplierName)",
                            zh: "供应商：\(plan.supplierName)",
                            fr: "Fournisseur : \(plan.supplierName)",
                            ja: "提供元：\(plan.supplierName)",
                            ru: "Поставщик: \(plan.supplierName)",
                            es: "Proveedor: \(plan.supplierName)",
                            ko: "공급사: \(plan.supplierName)",
                            de: "Anbieter: \(plan.supplierName)"
                        ))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        if isUsingPreviewPlans {
                            Text(verbatim: LioCommercePreviewCopy.demoPlanBadge(language))
                                .font(.caption2.weight(.semibold))
                                .foregroundStyle(LioTheme.gold)
                                .padding(.horizontal, 8)
                                .padding(.vertical, 2)
                                .background(LioTheme.surfaceSunken, in: Capsule())
                        }
                        if isRecommended {
                            Text(language.pick(
                                en: "Matches your trip",
                                zh: "按行程天数推荐",
                                fr: "Adapté à votre séjour",
                                ja: "旅行日数におすすめ",
                                ru: "Подходит под поездку",
                                es: "Ideal para tu viaje",
                                ko: "일정에 맞는 추천",
                                de: "Passend zur Reisedauer"
                            ))
                            .font(.caption2.weight(.semibold))
                            .foregroundStyle(LioTheme.jade)
                            .padding(.horizontal, 8)
                            .padding(.vertical, 2)
                            .background(LioTheme.surfaceSunken, in: Capsule())
                        }
                    }
                    if let region = plan.egressRegion, !region.isEmpty {
                        Text(LioESIMCopy.egressNote(region: region, language))
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                    Text(LioESIMCopy.dataPolicyNote(language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)

                    Button {
                        let currentNow = Date.now
                        now = currentNow
                        guard checklist.canProceedToCheckout, !plan.isExpired(at: currentNow) else { return }
                        if isUsingPreviewPlans {
                            previewOrderPlan = plan
                        } else {
                            onCheckout?(plan)
                        }
                    } label: {
                        Text(
                            checklist.canProceedToCheckout
                                ? (isUsingPreviewPlans
                                    ? language.pick(
                                        en: "Preview checkout (no charge)",
                                        zh: "模拟下单预览（不扣款）",
                                        fr: "Aperçu de commande (sans frais)",
                                        ja: "購入プレビュー（課金なし）",
                                        ru: "Предпросмотр заказа (без списания)",
                                        es: "Vista previa del pago (sin cargo)",
                                        ko: "결제 미리보기 (청구 없음)",
                                        de: "Bestellvorschau (ohne Abbuchung)"
                                    )
                                    : language.pick(
                                        en: "Continue to checkout",
                                        zh: "继续下单",
                                        fr: "Continuer vers le paiement",
                                        ja: "購入手続きへ進む",
                                        ru: "Перейти к оплате",
                                        es: "Continuar al pago",
                                        ko: "결제 계속하기",
                                        de: "Weiter zur Kasse"
                                    ))
                                : language.pick(
                                    en: "Confirm all 3 checks first (\(checklist.completedCount)/3)",
                                    zh: "请先完成 3 项购前确认（\(checklist.completedCount)/3）",
                                    fr: "Confirmez d'abord les 3 vérifications (\(checklist.completedCount)/3)",
                                    ja: "先に3項目を確認してください（\(checklist.completedCount)/3）",
                                    ru: "Сначала подтвердите все 3 пункта (\(checklist.completedCount)/3)",
                                    es: "Confirma primero las 3 comprobaciones (\(checklist.completedCount)/3)",
                                    ko: "먼저 3가지 항목을 모두 확인하세요 (\(checklist.completedCount)/3)",
                                    de: "Zuerst alle 3 Prüfungen bestätigen (\(checklist.completedCount)/3)"
                                )
                        )
                        .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(LioPrimaryButtonStyle())
                    .disabled(!checklist.canProceedToCheckout || (!isUsingPreviewPlans && onCheckout == nil))
                    .accessibilityIdentifier("lio.esim.buy.\(plan.id)")
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
            }
        }
    }

    // MARK: - iOS 17.4+ One-Tap Install + Offline QR + Manual SM-DP+

    private var installHelperCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Label(LioESIMCopy.installHeading(language), systemImage: "qrcode")
                .font(.headline)
                .accessibilityAddTraits(.isHeader)
            Text(language.pick(
                en: "Paste an LPA activation string (LPA:1$SM-DP+$Code) to launch Apple's one-tap installer, display an offline QR code, or copy parameters manually.",
                zh: "粘贴 LPA 激活串（LPA:1$SM-DP+$激活码），即可使用 iOS 17.4+ 一键安装、展示离线二维码或复制手工参数。",
                fr: "Collez une chaîne LPA (LPA:1$SM-DP+$Code) pour lancer l'installation Apple en un geste, afficher un QR hors ligne ou copier les paramètres.",
                ja: "LPA文字列（LPA:1$SM-DP+$Code）を貼り付けると、iOS 17.4+ ワンタップ起動、オフラインQR表示、または手動コピーが使えます。",
                ru: "Вставьте строку LPA (LPA:1$SM-DP+$Code), чтобы открыть установку Apple в одно касание, показать офлайн QR-код или скопировать параметры.",
                es: "Pega una cadena LPA (LPA:1$SM-DP+$Code) para iniciar la instalación en un toque de Apple, mostrar el QR sin conexión o copiar los datos.",
                ko: "LPA 문자열(LPA:1$SM-DP+$Code)을 붙여넣으면 iOS 17.4+ 원탭 설치, 오프라인 QR 표시 또는 수동 복사를 사용할 수 있습니다.",
                de: "Füge eine LPA-Zeichenfolge (LPA:1$SM-DP+$Code) ein, um Apples Ein-Tipp-Installation zu starten, einen Offline-QR-Code anzuzeigen oder Daten manuell zu kopieren."
            ))
            .font(.caption)
            .foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)

            TextField("LPA:1$smdp.example.com$CODE", text: $manualLPAInput)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .font(.footnote.monospaced())
                .padding(.horizontal, LioTheme.Spacing.sm)
                .frame(minHeight: 44)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                .accessibilityIdentifier("lio.esim.lpa-input")

            if let payload = parsedLPA,
               let installURL = LioESIMInstallHelper.appleUniversalInstallURL(lpa: payload.rawLPA) {
                Button {
                    openURL(installURL)
                } label: {
                    Label(LioESIMCopy.oneTapInstallLabel(language), systemImage: "esim")
                        .frame(maxWidth: .infinity)
                }
                .buttonStyle(LioPrimaryButtonStyle())
                .accessibilityIdentifier("lio.esim.one-tap-install")

                if let qr = cachedQRImage {
                    Image(uiImage: qr)
                        .interpolation(.none)
                        .resizable()
                        .scaledToFit()
                        .frame(maxWidth: 180, maxHeight: 180)
                        .padding(LioTheme.Spacing.sm)
                        .background(Color.white, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                        .frame(maxWidth: .infinity, alignment: .center)
                        .accessibilityLabel(language.pick(
                            en: "Offline eSIM QR code",
                            zh: "离线 eSIM 二维码",
                            fr: "Code QR eSIM hors ligne",
                            ja: "オフラインeSIM QRコード",
                            ru: "Офлайн QR-код eSIM",
                            es: "Código QR eSIM sin conexión",
                            ko: "오프라인 eSIM QR 코드",
                            de: "Offline-eSIM-QR-Code"
                        ))
                        .accessibilityIdentifier("lio.esim.qr")
                }

                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(LioESIMCopy.manualFallbackHeading(language))
                        .font(.subheadline.weight(.semibold))
                    copyRow(
                        label: language.pick(
                            en: "SM-DP+ Address",
                            zh: "SM-DP+ 地址",
                            fr: "Adresse SM-DP+",
                            ja: "SM-DP+ アドレス",
                            ru: "Адрес SM-DP+",
                            es: "Dirección SM-DP+",
                            ko: "SM-DP+ 주소",
                            de: "SM-DP+-Adresse"
                        ),
                        value: payload.smdpAddress,
                        id: "smdp"
                    )
                    copyRow(
                        label: language.pick(
                            en: "Activation Code",
                            zh: "激活码",
                            fr: "Code d'activation",
                            ja: "アクティベーションコード",
                            ru: "Код активации",
                            es: "Código de activación",
                            ko: "활성화 코드",
                            de: "Aktivierungscode"
                        ),
                        value: payload.activationCode,
                        id: "activation"
                    )
                    if let confirmation = payload.confirmationCode {
                        copyRow(
                            label: language.pick(
                                en: "Confirmation Code",
                                zh: "确认码",
                                fr: "Code de confirmation",
                                ja: "確認コード",
                                ru: "Код подтверждения",
                                es: "Código de confirmación",
                                ko: "확인 코드",
                                de: "Bestätigungscode"
                            ),
                            value: confirmation,
                            id: "confirmation"
                        )
                    }
                }
            } else if !manualLPAInput.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                Label(
                    language.pick(
                        en: "Invalid format. Expected LPA:1$<SM-DP+ host>$<ActivationCode>.",
                        zh: "格式无效，应为 LPA:1$<SM-DP+ 域名>$<激活码>。",
                        fr: "Format invalide. Attendu : LPA:1$<hôte SM-DP+>$<CodeActivation>.",
                        ja: "形式が無効です。LPA:1$<SM-DP+ ホスト>$<アクティベーションコード> の形式で入力してください。",
                        ru: "Неверный формат. Ожидается LPA:1$<хост SM-DP+>$<КодАктивации>.",
                        es: "Formato no válido. Se espera LPA:1$<host SM-DP+>$<CódigoActivación>.",
                        ko: "형식이 올바르지 않습니다. LPA:1$<SM-DP+ 호스트>$<활성화코드> 형식이어야 합니다.",
                        de: "Ungültiges Format. Erwartet: LPA:1$<SM-DP+-Host>$<Aktivierungscode>."
                    ),
                    systemImage: "exclamationmark.triangle"
                )
                .font(.caption)
                .foregroundStyle(LioTheme.danger)
                .accessibilityIdentifier("lio.esim.lpa-invalid")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private func refreshCachedQR() {
        guard let payload = parsedLPA else {
            cachedQRLPA = ""
            cachedQRImage = nil
            return
        }
        guard payload.rawLPA != cachedQRLPA else { return }
        cachedQRLPA = payload.rawLPA
        cachedQRImage = LioESIMInstallHelper.qrCodeImage(for: payload.rawLPA)
    }

    private func copyRow(label: String, value: String, id: String) -> some View {
        HStack(spacing: LioTheme.Spacing.xs) {
            VStack(alignment: .leading, spacing: 2) {
                Text(label)
                    .font(.caption2)
                    .foregroundStyle(LioTheme.inkSecondary)
                Text(value)
                    .font(.caption.monospaced())
                    .textSelection(.enabled)
                    .lineLimit(2)
            }
            Spacer(minLength: 8)
            Button {
                UIPasteboard.general.string = value
                copiedField = id
            } label: {
                Label(
                    copiedField == id
                        ? language.pick(en: "Copied", zh: "已复制", fr: "Copié", ja: "コピー済み", ru: "Скопировано", es: "Copiado", ko: "복사됨", de: "Kopiert")
                        : language.pick(en: "Copy", zh: "复制", fr: "Copier", ja: "コピー", ru: "Копировать", es: "Copiar", ko: "복사", de: "Kopieren"),
                    systemImage: copiedField == id ? "checkmark" : "doc.on.doc"
                )
                .font(.caption.weight(.semibold))
            }
            .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
            .accessibilityIdentifier("lio.esim.copy.\(id)")
        }
        .padding(LioTheme.Spacing.xs)
        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
    }

    // MARK: - Step-by-Step Guide

    private var guideCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(language.pick(
                en: "Setup checklist",
                zh: "安装与切换步骤",
                fr: "Étapes d'installation",
                ja: "設定チェックリスト",
                ru: "Пошаговая настройка",
                es: "Pasos de configuración",
                ko: "설치 및 전환 단계",
                de: "Einrichtungsschritte"
            ))
            .font(.headline)
            .accessibilityAddTraits(.isHeader)
            ForEach(Array(LioESIMCopy.guideSteps(language).enumerated()), id: \.offset) { index, step in
                if index > 0 { Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth) }
                HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                    Image(systemName: step.symbol)
                        .font(.body.weight(.semibold))
                        .foregroundStyle(LioTheme.vermilion)
                        .frame(width: 24, alignment: .center)
                        .accessibilityHidden(true)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(step.title).font(.subheadline.weight(.semibold))
                        Text(step.detail)
                            .font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    // MARK: - Preview Simulated Order Confirmation & Demo QR Sheet

    private func previewOrderSheet(_ plan: LioESIMPlan) -> some View {
        let demoLPA = LioCommercePreviewData.demoLPA
        let demoParsed = LioESIMInstallHelper.parseLPA(demoLPA)
        let demoQR = LioESIMInstallHelper.qrCodeImage(for: demoLPA)
        return NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                    LioCommercePreviewBanner(language: language)

                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        Label(
                            language.pick(
                                en: "Simulated order confirmed",
                                zh: "模拟下单确认（演示）",
                                fr: "Commande simulée confirmée",
                                ja: "デモ注文が確定しました",
                                ru: "Тестовый заказ подтверждён",
                                es: "Pedido simulado confirmado",
                                ko: "시뮬레이션 주문 완료",
                                de: "Testbestellung bestätigt"
                            ),
                            systemImage: "checkmark.seal.fill"
                        )
                        .font(.headline)
                        .foregroundStyle(LioTheme.jade)
                        Text(verbatim: "\(plan.coverage.title(language)) · \(localizedPlanDays(plan.days)) · \(plan.gigabytes) GB · \(plan.formattedPriceUSD)")
                            .font(.subheadline.monospacedDigit())
                        Text(verbatim: LioCommercePreviewCopy.simulatedNotice(language))
                            .font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(LioTheme.Spacing.md)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))

                    VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                        Text(language.pick(
                            en: "Sample LPA QR & manual setup",
                            zh: "演示 LPA 二维码与手工参数",
                            fr: "Exemple de QR LPA et saisie manuelle",
                            ja: "サンプルLPA QRと手動設定",
                            ru: "Пример QR-кода LPA и ручной настройки",
                            es: "QR LPA de muestra y ajuste manual",
                            ko: "샘플 LPA QR 및 수동 설정",
                            de: "Beispiel-LPA-QR & manuelle Einrichtung"
                        ))
                        .font(.headline)
                        if let demoQR {
                            Image(uiImage: demoQR)
                                .interpolation(.none)
                                .resizable()
                                .scaledToFit()
                                .frame(maxWidth: 180, maxHeight: 180)
                                .padding(LioTheme.Spacing.sm)
                                .background(Color.white, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                                .frame(maxWidth: .infinity, alignment: .center)
                                .accessibilityLabel(language.pick(
                                    en: "Sample preview eSIM QR code",
                                    zh: "演示预览 eSIM 二维码",
                                    fr: "Exemple de code QR eSIM",
                                    ja: "デモ用eSIM QRコード",
                                    ru: "Тестовый QR-код eSIM",
                                    es: "Código QR eSIM de muestra",
                                    ko: "샘플 eSIM QR 코드",
                                    de: "Beispiel-eSIM-QR-Code"
                                ))
                                .accessibilityIdentifier("lio.esim.preview-sheet.qr")
                        }
                        if let demoParsed {
                            copyRow(
                                label: language.pick(
                                    en: "SM-DP+ Address",
                                    zh: "SM-DP+ 地址",
                                    fr: "Adresse SM-DP+",
                                    ja: "SM-DP+ アドレス",
                                    ru: "Адрес SM-DP+",
                                    es: "Dirección SM-DP+",
                                    ko: "SM-DP+ 주소",
                                    de: "SM-DP+-Adresse"
                                ),
                                value: demoParsed.smdpAddress,
                                id: "preview-smdp"
                            )
                            copyRow(
                                label: language.pick(
                                    en: "Activation Code",
                                    zh: "激活码",
                                    fr: "Code d'activation",
                                    ja: "アクティベーションコード",
                                    ru: "Код активации",
                                    es: "Código de activación",
                                    ko: "활성화 코드",
                                    de: "Aktivierungscode"
                                ),
                                value: demoParsed.activationCode,
                                id: "preview-activation"
                            )
                        }
                        Button {
                            manualLPAInput = demoLPA
                            previewOrderPlan = nil
                        } label: {
                            Label(
                                language.pick(
                                    en: "Load sample LPA into install helper",
                                    zh: "填入安装工具预览",
                                    fr: "Charger l'exemple LPA dans l'assistant",
                                    ja: "サンプルLPAを補助ツールに読み込む",
                                    ru: "Подставить пример LPA в помощник",
                                    es: "Cargar LPA de muestra en el asistente",
                                    ko: "설치 도우미에 샘플 LPA 불러오기",
                                    de: "Beispiel-LPA in Installationshilfe laden"
                                ),
                                systemImage: "arrow.down.doc"
                            )
                            .frame(maxWidth: .infinity)
                        }
                        .buttonStyle(LioSecondaryButtonStyle())
                    }
                    .padding(LioTheme.Spacing.md)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
                }
                .padding(LioTheme.Spacing.md)
            }
            .foregroundStyle(LioTheme.ink)
            .tint(LioTheme.vermilion)
            .lioPageCanvas()
            .navigationTitle(language.pick(
                en: "Preview checkout",
                zh: "模拟下单预览",
                fr: "Aperçu de commande",
                ja: "購入プレビュー",
                ru: "Предпросмотр заказа",
                es: "Vista previa del pago",
                ko: "결제 미리보기",
                de: "Bestellvorschau"
            ))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(language.pick(
                        en: "Close",
                        zh: "关闭",
                        fr: "Fermer",
                        ja: "閉じる",
                        ru: "Закрыть",
                        es: "Cerrar",
                        ko: "닫기",
                        de: "Schließen"
                    )) { previewOrderPlan = nil }
                        .frame(minHeight: 44)
                }
            }
        }
        .accessibilityIdentifier("lio.esim.preview-sheet")
    }
}
#endif
