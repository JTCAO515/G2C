#if os(iOS)
import SwiftUI
import UIKit

/// Entry row mounted inside `LioMyCardsView` leading to `Travel Wallet & Orders`.
/// Displays only title, subtitle, and real item count (omitted when empty).
struct LioTravelWalletEntryTile: View {
    let language: LioLanguage
    let itemCount: Int
    var previewModeEnabled: Bool = LioCommercePreviewModeFeature.isEnabled()

    var body: some View {
        let title = LioTravelWalletCopy.title(language)
        let subtitle = LioTravelWalletCopy.entrySubtitle(language)
        HStack(spacing: LioTheme.Spacing.sm) {
            LioMeRowIcon("wallet.pass")
            VStack(alignment: .leading, spacing: 2) {
                Text(verbatim: title)
                    .font(.headline)
                    .foregroundStyle(LioTheme.ink)
                Text(verbatim: subtitle)
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
            }
            .multilineTextAlignment(.leading)
            .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: LioTheme.Spacing.xs)
            if itemCount > 0 {
                Text(verbatim: "\(itemCount)")
                    .font(.subheadline.weight(.medium))
                    .monospacedDigit()
                    .foregroundStyle(LioGlassPalette.muted)
                    .accessibilityIdentifier("lio.my-cards.travel-wallet.count")
            } else if previewModeEnabled {
                Text(verbatim: language.pick(
                    en: "Preview",
                    zh: "预览",
                    fr: "Aperçu",
                    ja: "プレビュー",
                    ru: "Предпросмотр",
                    es: "Vista previa",
                    ko: "미리보기",
                    de: "Vorschau"
                ))
                .font(.caption2.weight(.semibold))
                .foregroundStyle(LioTheme.gold)
                .padding(.horizontal, 8)
                .padding(.vertical, 3)
                .background(LioTheme.surfaceSunken, in: Capsule())
            }
            Image(systemName: "chevron.forward")
                .font(.footnote.weight(.semibold))
                .foregroundStyle(LioGlassPalette.muted)
                .accessibilityHidden(true)
        }
        .padding(.horizontal, LioTheme.Spacing.md)
        .padding(.vertical, LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, minHeight: 60, alignment: .leading)
        .meGlassCard()
        .contentShape(Rectangle())
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("\(title), \(subtitle)")
        .accessibilityValue(itemCount > 0 ? "\(itemCount)" : "")
        .accessibilityAddTraits(.isButton)
        .accessibilityIdentifier("lio.my-cards.travel-wallet")
    }
}

/// Unified `Me → Travel Wallet & Orders` surface (ADR-0018 §5.4).
/// Covers all 6 fulfillment categories without fabricating orders or tying access to subscription status.
struct LioTravelWalletView: View {
    let language: LioLanguage
    let snapshot: LioTravelWalletSnapshot
    var subscriptionActive: Bool = false
    var previewModeEnabled: Bool = LioCommercePreviewModeFeature.isEnabled()
    var onRenewESIM: ((LioWalletESIMVoucher) -> Void)? = nil
    var onCheckOrderStatus: ((LioWalletReceiptRecord) -> Void)? = nil
    var onOpenAfterSales: ((LioWalletReceiptRecord) -> Void)? = nil

    @State private var shownCard: WalletPresentedCard?
    @State private var copiedField: String?
    @State private var expandedQRID: String?
    @State private var showingDemoSnapshot = false
    @State private var previewNotice: String?
    @Environment(\.openURL) private var openURL
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var displayedSnapshot: LioTravelWalletSnapshot {
        (previewModeEnabled && showingDemoSnapshot)
            ? LioCommercePreviewData.demoWalletSnapshot()
            : snapshot
    }

    private struct WalletPresentedCard: Identifiable {
        let id = UUID()
        let title: String
        let content: LioShowCardContent
        let identifierPrefix: String
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                header
                if previewModeEnabled {
                    LioCommercePreviewBanner(language: language)
                    previewToggleCard
                }
                if let previewNotice {
                    Text(verbatim: previewNotice)
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.gold)
                        .padding(LioTheme.Spacing.sm)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .meGlassCard()
                }
                afterSalesIndependenceBanner

                if displayedSnapshot.isEmpty {
                    emptyStateCard
                } else {
                    if displayedSnapshot.hasAnyUnknownStatus {
                        unknownAlertBanner
                    }
                    if !displayedSnapshot.esims.isEmpty {
                        esimSection
                    }
                    if !displayedSnapshot.hotels.isEmpty {
                        hotelSection
                    }
                    if !displayedSnapshot.pickups.isEmpty {
                        pickupSection
                    }
                    if !displayedSnapshot.waybills.isEmpty {
                        waybillSection
                    }
                    if !displayedSnapshot.merchantVouchers.isEmpty {
                        merchantVoucherSection
                    }
                    if !displayedSnapshot.receipts.isEmpty {
                        receiptsSection
                    }
                }
                businessExpenseExportTile
            }
            .frame(maxWidth: LioGlassMetrics.maxBarWidth)
            .padding(.horizontal, LioTheme.Spacing.sm)
            .padding(.bottom, LioTheme.Spacing.xl)
            .frame(maxWidth: .infinity)
        }
        .lioPageCanvas()
        .foregroundStyle(LioTheme.ink)
        .toolbar(.hidden, for: .navigationBar)
        .lioHidesTabBar()
        .fullScreenCover(item: $shownCard) { card in
            LioShowCardSheet(
                language: language,
                content: card.content,
                title: card.title,
                identifierPrefix: card.identifierPrefix
            ) {
                EmptyView()
            }
        }
    }

    private var header: some View {
        HStack(spacing: LioTheme.Spacing.xs) {
            LioMeBackButton(language: language)
            Text(verbatim: LioTravelWalletCopy.title(language))
                .font(.title2.weight(.heavy))
                .foregroundStyle(LioGlassPalette.selected)
                .accessibilityAddTraits(.isHeader)
            Spacer(minLength: 0)
        }
        .padding(.top, LioTheme.Spacing.xs)
    }

    private var afterSalesIndependenceBanner: some View {
        let accessible = LioTravelWalletAccessPolicy.canTrackRefunds(subscriptionActive: subscriptionActive)
        return HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
            Image(systemName: accessible ? "checkmark.shield" : "shield")
                .font(.footnote.weight(.semibold))
                .foregroundStyle(LioTheme.jade)
                .accessibilityHidden(true)
            Text(verbatim: LioTravelWalletAccessPolicy.independenceNotice(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.horizontal, LioTheme.Spacing.sm)
        .padding(.vertical, LioTheme.Spacing.xs)
        .frame(maxWidth: .infinity, alignment: .leading)
        .meGlassCard()
        .accessibilityIdentifier("lio.travel-wallet.after-sales-policy")
    }

    private var previewToggleCard: some View {
        Button {
            let motion = LioTheme.Motion.animation(LioTheme.Motion.change, reduceMotion: reduceMotion)
            withAnimation(motion) {
                showingDemoSnapshot.toggle()
                previewNotice = nil
                expandedQRID = nil
            }
        } label: {
            Label(
                showingDemoSnapshot
                    ? language.pick(
                        en: "Exit demo · restore real state",
                        zh: "退出演示恢复真实状态",
                        fr: "Quitter la démo · rétablir l'état réel",
                        ja: "デモを終了・実際の状態に戻す",
                        ru: "Выйти из демо · вернуть реальные данные",
                        es: "Salir de la demo · restaurar estado real",
                        ko: "데모 종료 · 실제 상태로 복원",
                        de: "Demo beenden · echten Stand laden"
                    )
                    : language.pick(
                        en: "Load 6 demo vouchers",
                        zh: "一键加载 6 类演示凭证",
                        fr: "Charger 6 bons de démo",
                        ja: "6種類のデモバウチャーを読み込む",
                        ru: "Загрузить 6 демо-ваучеров",
                        es: "Cargar 6 vales de demostración",
                        ko: "6가지 데모 바우처 불러오기",
                        de: "6 Demo-Gutscheine laden"
                    ),
                systemImage: showingDemoSnapshot ? "arrow.uturn.backward.circle" : "sparkles"
            )
            .frame(maxWidth: .infinity, minHeight: 44)
        }
        .buttonStyle(LioSecondaryButtonStyle())
        .accessibilityIdentifier(
            showingDemoSnapshot
                ? "lio.travel-wallet.preview.exit"
                : "lio.travel-wallet.preview.load"
        )
    }

    private var emptyStateCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Label(LioTravelWalletCopy.emptyTitle(language), systemImage: "wallet.pass")
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
            Text(verbatim: LioTravelWalletCopy.emptyBody(language))
                .font(.subheadline)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            if previewModeEnabled && !showingDemoSnapshot {
                Button {
                    let motion = LioTheme.Motion.animation(LioTheme.Motion.change, reduceMotion: reduceMotion)
                    withAnimation(motion) {
                        showingDemoSnapshot = true
                    }
                } label: {
                    Label(
                        language.pick(
                            en: "Load 6 demo vouchers",
                            zh: "一键加载 6 类演示凭证",
                            fr: "Charger 6 bons de démo",
                            ja: "6種類のデモバウチャーを読み込む",
                            ru: "Загрузить 6 демо-ваучеров",
                            es: "Cargar 6 vales de demostración",
                            ko: "6가지 데모 바우처 불러오기",
                            de: "6 Demo-Gutscheine laden"
                        ),
                        systemImage: "sparkles"
                    )
                    .frame(maxWidth: .infinity, minHeight: 44)
                }
                .buttonStyle(LioPrimaryButtonStyle())
                .accessibilityIdentifier("lio.travel-wallet.empty.load-demo")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .meGlassCard()
        .accessibilityIdentifier("lio.travel-wallet.empty")
    }

    private var unknownAlertBanner: some View {
        HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
            Image(systemName: "exclamationmark.triangle.fill")
                .font(.body)
                .foregroundStyle(LioTheme.vermilion)
                .accessibilityHidden(true)
            Text(verbatim: LioCommerceOrderStatus.unknownHoldMessage(language))
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .meGlassCard()
        .accessibilityIdentifier("lio.travel-wallet.pending-warning")
    }

    // MARK: - 1. My eSIM

    private var esimSection: some View {
        section(
            title: language.pick(
                en: "My eSIM",
                zh: "我的 eSIM",
                fr: "Mon eSIM",
                ja: "マイ eSIM",
                ru: "Моя eSIM",
                es: "Mi eSIM",
                ko: "내 eSIM",
                de: "Meine eSIM"
            ),
            symbol: "esim"
        ) {
            VStack(spacing: LioTheme.Spacing.xs) {
                ForEach(displayedSnapshot.esims) { esim in
                    esimCard(esim)
                }
            }
        }
    }

    private func esimCard(_ esim: LioWalletESIMVoucher) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: .firstTextBaseline) {
                Text(verbatim: esim.coverageLabel)
                    .font(.headline)
                Spacer(minLength: 8)
                orderStatusChip(esim.status)
            }
            Text(language.pick(
                en: "Supplier: \(esim.supplierName)",
                zh: "供应商：\(esim.supplierName)",
                fr: "Fournisseur : \(esim.supplierName)",
                ja: "提供元：\(esim.supplierName)",
                ru: "Поставщик: \(esim.supplierName)",
                es: "Proveedor: \(esim.supplierName)",
                ko: "공급사: \(esim.supplierName)",
                de: "Anbieter: \(esim.supplierName)"
            ))
            .font(.caption)
            .foregroundStyle(LioTheme.inkSecondary)
            if let dataText = esim.remainingDataText {
                Label(
                    language.pick(
                        en: "Remaining data: \(dataText)",
                        zh: "剩余流量：\(dataText)",
                        fr: "Données restantes : \(dataText)",
                        ja: "残データ容量：\(dataText)",
                        ru: "Остаток трафика: \(dataText)",
                        es: "Datos restantes: \(dataText)",
                        ko: "남은 데이터: \(dataText)",
                        de: "Verbleibendes Datenvolumen: \(dataText)"
                    ),
                    systemImage: "antenna.radiowaves.left.and.right"
                )
                .font(.subheadline.monospacedDigit())
                .foregroundStyle(LioTheme.ink)
            }
            if esim.status.isConfirmed {
                if let installURL = esim.oneTapInstallURL {
                    Button {
                        openURL(installURL)
                    } label: {
                        Label(LioESIMCopy.oneTapInstallLabel(language), systemImage: "esim")
                            .frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(LioPrimaryButtonStyle())
                    .accessibilityIdentifier("lio.travel-wallet.esim.install.\(esim.orderID)")
                }
                if let parsed = esim.parsedLPA {
                    Button {
                        let motion = LioTheme.Motion.animation(LioTheme.Motion.change, reduceMotion: reduceMotion)
                        withAnimation(motion) {
                            expandedQRID = expandedQRID == esim.orderID ? nil : esim.orderID
                        }
                    } label: {
                        Label(
                            expandedQRID == esim.orderID
                                ? language.pick(
                                    en: "Hide offline QR & manual setup",
                                    zh: "收起离线二维码与手工参数",
                                    fr: "Masquer le QR hors ligne et les codes",
                                    ja: "オフラインQR・手動設定を隠す",
                                    ru: "Скрыть офлайн QR и ручные параметры",
                                    es: "Ocultar QR sin conexión y ajuste manual",
                                    ko: "오프라인 QR 및 수동 설정 숨기기",
                                    de: "Offline-QR & manuelle Daten ausblenden"
                                )
                                : language.pick(
                                    en: "Show offline QR & manual setup",
                                    zh: "离线二维码 / 手工参数",
                                    fr: "Afficher le QR hors ligne et les codes",
                                    ja: "オフラインQR・手動設定を表示",
                                    ru: "Показать офлайн QR и ручные параметры",
                                    es: "Mostrar QR sin conexión y ajuste manual",
                                    ko: "오프라인 QR / 수동 설정 보기",
                                    de: "Offline-QR & manuelle Daten anzeigen"
                                ),
                            systemImage: "qrcode"
                        )
                        .frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(LioSecondaryButtonStyle())
                    .accessibilityIdentifier("lio.travel-wallet.esim.qr-toggle.\(esim.orderID)")

                    if expandedQRID == esim.orderID {
                        LioWalletESIMQRBlock(
                            lpa: parsed.rawLPA,
                            smdp: parsed.smdpAddress,
                            activationCode: parsed.activationCode,
                            confirmationCode: parsed.confirmationCode,
                            language: language,
                            copiedField: $copiedField,
                            orderID: esim.orderID
                        )
                    }
                }
                if esim.renewalAvailable, let onRenewESIM {
                    Button {
                        onRenewESIM(esim)
                    } label: {
                        Label(
                            language.pick(
                                en: "Renew data plan",
                                zh: "续费流量包",
                                fr: "Renouveler le forfait",
                                ja: "データプランを延長",
                                ru: "Продлить пакет данных",
                                es: "Renovar plan de datos",
                                ko: "데이터 요금제 연장",
                                de: "Datentarif verlängern"
                            ),
                            systemImage: "arrow.clockwise"
                        )
                        .frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(LioSecondaryButtonStyle())
                    .accessibilityIdentifier("lio.travel-wallet.esim.renew.\(esim.orderID)")
                } else if esim.renewalAvailable && previewModeEnabled && showingDemoSnapshot {
                    Button {
                        previewNotice = LioCommercePreviewCopy.simulatedNotice(language)
                    } label: {
                        Label(
                            language.pick(
                                en: "Preview renewal (no charge)",
                                zh: "预览续费（不扣款）",
                                fr: "Aperçu du renouvellement (sans frais)",
                                ja: "延長プレビュー（課金なし）",
                                ru: "Предпросмотр продления (бесплатно)",
                                es: "Vista previa de renovación (sin cargo)",
                                ko: "연장 미리보기 (청구 없음)",
                                de: "Verlängerungsvorschau (kostenlos)"
                            ),
                            systemImage: "arrow.clockwise"
                        )
                        .frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(LioSecondaryButtonStyle())
                }
            } else {
                Label(
                    language.pick(
                        en: "Install and renewal unlock after the order is confirmed.",
                        zh: "订单确认出单后开放安装与续费操作。",
                        fr: "L'installation et le renouvellement se débloquent après confirmation de la commande.",
                        ja: "注文確定後にインストールと延長が利用できます。",
                        ru: "Установка и продление откроются после подтверждения заказа.",
                        es: "La instalación y renovación se activan al confirmarse el pedido.",
                        ko: "주문 확정 후 설치와 연장 기능이 열립니다.",
                        de: "Installation und Verlängerung werden nach Bestätigung der Bestellung freigeschaltet."
                    ),
                    systemImage: "clock.badge.exclamationmark"
                )
                .font(.caption.weight(.semibold))
                .foregroundStyle(LioTheme.gold)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("lio.travel-wallet.esim.pending.\(esim.orderID)")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .meGlassCard()
        .accessibilityIdentifier("lio.travel-wallet.esim.\(esim.orderID)")
    }

    // MARK: - 2. Hotel Confirmation

    private var hotelSection: some View {
        section(
            title: language.pick(
                en: "Hotel confirmations",
                zh: "酒店确认单",
                fr: "Confirmations d'hôtel",
                ja: "ホテル予約確認書",
                ru: "Бронирования отелей",
                es: "Confirmaciones de hotel",
                ko: "호텔 예약 확인서",
                de: "Hotelbestätigungen"
            ),
            symbol: "bed.double"
        ) {
            VStack(spacing: LioTheme.Spacing.xs) {
                ForEach(displayedSnapshot.hotels) { hotel in
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        HStack(alignment: .firstTextBaseline) {
                            Text(verbatim: language == .chinese ? hotel.hotelNameZH : (hotel.hotelNameEN ?? hotel.hotelNameZH))
                                .font(.headline)
                            Spacer(minLength: 8)
                            orderStatusChip(hotel.status)
                        }
                        if language != .chinese, hotel.hotelNameEN != nil {
                            Text(verbatim: hotel.hotelNameZH)
                                .font(.subheadline)
                                .foregroundStyle(LioTheme.inkSecondary)
                        }
                        Text(verbatim: language == .chinese ? hotel.addressZH : (hotel.addressEN ?? hotel.addressZH))
                            .font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                        Label("\(hotel.checkInDate) → \(hotel.checkOutDate)", systemImage: "calendar")
                            .font(.footnote.monospacedDigit())
                        if let code = hotel.confirmationCode, !code.isEmpty {
                            Text(language.pick(
                                en: "Confirmation: \(code)",
                                zh: "确认号：\(code)",
                                fr: "Confirmation : \(code)",
                                ja: "確認番号：\(code)",
                                ru: "Подтверждение: \(code)",
                                es: "Confirmación: \(code)",
                                ko: "확인 번호: \(code)",
                                de: "Bestätigung: \(code)"
                            ))
                            .font(.caption.monospaced())
                            .foregroundStyle(LioTheme.inkSecondary)
                        }
                        Text(verbatim: hotel.foreignGuests.badgeText(language))
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(hotel.foreignGuests.isVerified ? LioTheme.jade : LioTheme.inkSecondary)
                        Text(verbatim: hotel.sellerDisclosure(language))
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                        Button {
                            shownCard = WalletPresentedCard(
                                title: language.pick(
                                    en: "Show driver",
                                    zh: "给司机看",
                                    fr: "Montrer au chauffeur",
                                    ja: "運転手に見せる",
                                    ru: "Показать водителю",
                                    es: "Mostrar al conductor",
                                    ko: "기사님께 보여주기",
                                    de: "Fahrer zeigen"
                                ),
                                content: hotel.driverShowCardContent,
                                identifierPrefix: "lio.travel-wallet.hotel.sheet"
                            )
                        } label: {
                            Label(
                                language.pick(
                                    en: "Show driver",
                                    zh: "给司机看",
                                    fr: "Montrer au chauffeur",
                                    ja: "運転手に見せる",
                                    ru: "Показать водителю",
                                    es: "Mostrar al conductor",
                                    ko: "기사님께 보여주기",
                                    de: "Fahrer zeigen"
                                ),
                                systemImage: "car.fill"
                            )
                            .frame(maxWidth: .infinity, minHeight: 44)
                        }
                        .buttonStyle(LioPrimaryButtonStyle())
                        .accessibilityIdentifier("lio.travel-wallet.hotel.show.\(hotel.orderID)")
                    }
                    .padding(LioTheme.Spacing.md)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .meGlassCard()
                    .accessibilityIdentifier("lio.travel-wallet.hotel.\(hotel.orderID)")
                }
            }
        }
    }

    // MARK: - 3. Pickup Sign Card

    private var pickupSection: some View {
        section(
            title: language.pick(
                en: "Airport pickup signs",
                zh: "接机举牌卡",
                fr: "Pancartes d'accueil aéroport",
                ja: "空港お迎えボード",
                ru: "Таблички встречи в аэропорту",
                es: "Carteles de recogida en aeropuerto",
                ko: "공항 픽업 피켓 카드",
                de: "Flughafen-Abholschilder"
            ),
            symbol: "car.side"
        ) {
            VStack(spacing: LioTheme.Spacing.xs) {
                ForEach(displayedSnapshot.pickups) { pickup in
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        HStack(alignment: .firstTextBaseline) {
                            Text(verbatim: pickup.flightNumber)
                                .font(.headline.monospaced())
                            Spacer(minLength: 8)
                            orderStatusChip(pickup.status)
                        }
                        Text(verbatim: "\(pickup.signNameZH) · \(pickup.signNameEN)")
                            .font(.subheadline.weight(.semibold))
                        Text(language.pick(
                            en: "Arrival: \(pickup.arrivalDate) \(pickup.arrivalLocalTime) · Free wait: \(pickup.freeWaitMinutes) min",
                            zh: "抵达：\(pickup.arrivalDate) \(pickup.arrivalLocalTime) · 免费等待 \(pickup.freeWaitMinutes) 分钟",
                            fr: "Arrivée : \(pickup.arrivalDate) \(pickup.arrivalLocalTime) · Attente gratuite : \(pickup.freeWaitMinutes) min",
                            ja: "到着：\(pickup.arrivalDate) \(pickup.arrivalLocalTime)・無料待機 \(pickup.freeWaitMinutes)分",
                            ru: "Прилёт: \(pickup.arrivalDate) \(pickup.arrivalLocalTime) · Бесплатное ожидание: \(pickup.freeWaitMinutes) мин",
                            es: "Llegada: \(pickup.arrivalDate) \(pickup.arrivalLocalTime) · Espera gratis: \(pickup.freeWaitMinutes) min",
                            ko: "도착: \(pickup.arrivalDate) \(pickup.arrivalLocalTime) · 무료 대기 \(pickup.freeWaitMinutes)분",
                            de: "Ankunft: \(pickup.arrivalDate) \(pickup.arrivalLocalTime) · Kostenlose Wartezeit: \(pickup.freeWaitMinutes) Min."
                        ))
                        .font(.footnote.monospacedDigit())
                        .foregroundStyle(LioTheme.inkSecondary)
                        if pickup.crossesMidnight {
                            Label(
                                language.pick(
                                    en: "Crosses midnight — confirm late arrival date",
                                    zh: "跨日抵达，请核对落地日期",
                                    fr: "Arrivée après minuit — vérifiez la date",
                                    ja: "日付またぎ到着・到着日をご確認ください",
                                    ru: "Прилёт после полуночи — проверьте дату",
                                    es: "Llega tras medianoche — confirma la fecha",
                                    ko: "자정 이후 도착 · 도착 날짜를 확인하세요",
                                    de: "Ankunft nach Mitternacht – Datum prüfen"
                                ),
                                systemImage: "moon.stars"
                            )
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(LioTheme.gold)
                        }
                        Text(verbatim: pickup.noLocalPhoneSummary(language))
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                        Text(language.pick(
                            en: "24/7 English support: \(pickup.support24x7EN)",
                            zh: "24/7 英文兜底支持：\(pickup.support24x7EN)",
                            fr: "Assistance anglaise 24h/24 : \(pickup.support24x7EN)",
                            ja: "24時間英語サポート：\(pickup.support24x7EN)",
                            ru: "Поддержка 24/7 (EN): \(pickup.support24x7EN)",
                            es: "Soporte 24/7 en inglés: \(pickup.support24x7EN)",
                            ko: "24/7 영어 지원: \(pickup.support24x7EN)",
                            de: "24/7-Support (EN): \(pickup.support24x7EN)"
                        ))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        Button {
                            shownCard = WalletPresentedCard(
                                title: language.pick(
                                    en: "Pickup sign",
                                    zh: "接机举牌卡",
                                    fr: "Pancarte d'accueil",
                                    ja: "お迎えボード",
                                    ru: "Табличка встречи",
                                    es: "Cartel de recogida",
                                    ko: "픽업 피켓",
                                    de: "Abholschild"
                                ),
                                content: pickup.driverSignShowCardContent,
                                identifierPrefix: "lio.travel-wallet.pickup.sheet"
                            )
                        } label: {
                            Label(
                                language.pick(
                                    en: "Show pickup sign",
                                    zh: "全屏出示举牌卡",
                                    fr: "Afficher la pancarte",
                                    ja: "お迎えボードを全画面表示",
                                    ru: "Показать табличку",
                                    es: "Mostrar cartel de recogida",
                                    ko: "픽업 피켓 전체 화면 보기",
                                    de: "Abholschild anzeigen"
                                ),
                                systemImage: "rectangle.portrait.and.arrow.right"
                            )
                            .frame(maxWidth: .infinity, minHeight: 44)
                        }
                        .buttonStyle(LioPrimaryButtonStyle())
                        .accessibilityIdentifier("lio.travel-wallet.pickup.show.\(pickup.orderID)")
                    }
                    .padding(LioTheme.Spacing.md)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .meGlassCard()
                    .accessibilityIdentifier("lio.travel-wallet.pickup.\(pickup.orderID)")
                }
            }
        }
    }

    // MARK: - 4. SF Express Luggage Waybills

    private var waybillSection: some View {
        section(
            title: language.pick(
                en: "SF Express luggage waybills",
                zh: "顺丰行李运单",
                fr: "Bordereaux bagages SF Express",
                ja: "SF Express 荷物伝票",
                ru: "Накладные багажа SF Express",
                es: "Guías de equipaje SF Express",
                ko: "SF Express 수하물 운송장",
                de: "SF-Express-Gepäckfrachtbriefe"
            ),
            symbol: "shippingbox"
        ) {
            VStack(spacing: LioTheme.Spacing.xs) {
                ForEach(displayedSnapshot.waybills) { waybill in
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        HStack(alignment: .firstTextBaseline) {
                            Text(verbatim: waybill.carrierName)
                                .font(.headline)
                            Spacer(minLength: 8)
                            orderStatusChip(waybill.status)
                        }
                        Text(language.pick(
                            en: "Waybill: \(waybill.waybillNumber)",
                            zh: "运单号：\(waybill.waybillNumber)",
                            fr: "Bordereau : \(waybill.waybillNumber)",
                            ja: "伝票番号：\(waybill.waybillNumber)",
                            ru: "Накладная: \(waybill.waybillNumber)",
                            es: "Guía: \(waybill.waybillNumber)",
                            ko: "운송장 번호: \(waybill.waybillNumber)",
                            de: "Frachtbrief: \(waybill.waybillNumber)"
                        ))
                        .font(.subheadline.monospaced())
                        .textSelection(.enabled)
                        Text(verbatim: "\(waybill.originLabel) → \(waybill.destinationLabel)")
                            .font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                        Text(language.pick(
                            en: "Pickup: \(waybill.pickupWindowLabel) · Drop-off: \(waybill.promisedDeliveryLabel)",
                            zh: "取件：\(waybill.pickupWindowLabel) · 预计送达：\(waybill.promisedDeliveryLabel)",
                            fr: "Collecte : \(waybill.pickupWindowLabel) · Dépôt : \(waybill.promisedDeliveryLabel)",
                            ja: "集荷：\(waybill.pickupWindowLabel)・到着予定：\(waybill.promisedDeliveryLabel)",
                            ru: "Забор: \(waybill.pickupWindowLabel) · Передача: \(waybill.promisedDeliveryLabel)",
                            es: "Recogida: \(waybill.pickupWindowLabel) · Entrega: \(waybill.promisedDeliveryLabel)",
                            ko: "수거: \(waybill.pickupWindowLabel) · 도착 예정: \(waybill.promisedDeliveryLabel)",
                            de: "Abholung: \(waybill.pickupWindowLabel) · Übergabe: \(waybill.promisedDeliveryLabel)"
                        ))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        if !waybill.isDeliveryBeforeCheckoutVerified {
                            Label(
                                language.pick(
                                    en: "Warning: Drop-off before hotel checkout is not confirmed.",
                                    zh: "告警：尚未确认可在退房前送达，请核对取送时间。",
                                    fr: "Attention : la remise avant le départ de l'hôtel n'est pas confirmée.",
                                    ja: "注意：チェックアウト前の到着が未確認です。時間をご確認ください。",
                                    ru: "Внимание: передача до выезда из отеля не подтверждена.",
                                    es: "Aviso: la entrega antes del check-out del hotel no está confirmada.",
                                    ko: "주의: 호텔 체크아웃 전 도착이 확인되지 않았습니다.",
                                    de: "Warnung: Übergabe vor dem Hotel-Check-out ist nicht bestätigt."
                                ),
                                systemImage: "exclamationmark.triangle.fill"
                            )
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(LioTheme.vermilion)
                            .fixedSize(horizontal: false, vertical: true)
                            .accessibilityIdentifier("lio.travel-wallet.waybill.dropoff-warning.\(waybill.orderID)")
                        }
                        if waybill.isPrivacySafe {
                            Label(LioTravelWalletCopy.sfPrivacyNotice(language), systemImage: "lock.shield")
                                .font(.caption)
                                .foregroundStyle(LioTheme.jade)
                                .fixedSize(horizontal: false, vertical: true)
                                .accessibilityIdentifier("lio.travel-wallet.waybill.privacy.\(waybill.orderID)")
                        } else {
                            Label(
                                language.pick(
                                    en: "Privacy warning: Potential room number or sensitive info detected. Do not share this waybill.",
                                    zh: "隐私告警：检测到可能包含房号或敏感个人信息（PII），请勿对外分享此运单。",
                                    fr: "Alerte confidentialité : numéro de chambre ou donnée sensible détectée. Ne partagez pas ce bordereau.",
                                    ja: "プライバシー警告：客室番号または個人情報が含まれる可能性があります。共有しないでください。",
                                    ru: "Предупреждение: обнаружен возможный номер комнаты или личные данные. Не делитесь этой накладной.",
                                    es: "Aviso de privacidad: se detectó un posible número de habitación o dato sensible. No compartas esta guía.",
                                    ko: "개인정보 경고: 객실 번호 또는 민감 정보가 감지되었습니다. 이 운송장을 공유하지 마세요.",
                                    de: "Datenschutzwarnung: Mögliche Zimmernummer oder sensible Daten erkannt. Teile diesen Frachtbrief nicht."
                                ),
                                systemImage: "exclamationmark.shield.fill"
                            )
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(LioTheme.vermilion)
                            .fixedSize(horizontal: false, vertical: true)
                            .accessibilityIdentifier("lio.travel-wallet.waybill.privacy-warning.\(waybill.orderID)")
                        }
                    }
                    .padding(LioTheme.Spacing.md)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .meGlassCard()
                    .accessibilityIdentifier("lio.travel-wallet.waybill.\(waybill.orderID)")
                }
            }
        }
    }

    // MARK: - 5. 6-Digit Partner Merchant Codes

    private var merchantVoucherSection: some View {
        section(
            title: language.pick(
                en: "Partner redemption codes",
                zh: "合作商户核销码",
                fr: "Codes de retrait partenaires",
                ja: "提携店バウチャーコード",
                ru: "Коды погашения у партнёров",
                es: "Códigos de canje de socios",
                ko: "제휴 매장 사용 코드",
                de: "Partner-Einlösecodes"
            ),
            symbol: "number.square"
        ) {
            VStack(spacing: LioTheme.Spacing.xs) {
                ForEach(displayedSnapshot.merchantVouchers) { voucher in
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        HStack(alignment: .firstTextBaseline) {
                            Text(verbatim: language == .chinese ? voucher.merchantNameZH : (voucher.merchantNameEN ?? voucher.merchantNameZH))
                                .font(.headline)
                            Spacer(minLength: 8)
                            Text(verbatim: voucher.paymentMode.label(language))
                                .font(.caption.weight(.semibold))
                                .foregroundStyle(LioTheme.porcelain)
                                .padding(.horizontal, 8)
                                .padding(.vertical, 3)
                                .background(LioTheme.surfaceSunken, in: Capsule())
                        }
                        VStack(spacing: LioTheme.Spacing.xxs) {
                            if voucher.hasRedemptionRefundConflict {
                                Label(
                                    language.pick(
                                        en: "Frozen",
                                        zh: "已冻结",
                                        fr: "Gelé",
                                        ja: "一時停止",
                                        ru: "Заморожен",
                                        es: "Congelado",
                                        ko: "동결됨",
                                        de: "Gesperrt"
                                    ),
                                    systemImage: "lock.fill"
                                )
                                .font(.caption.weight(.bold))
                                .foregroundStyle(LioTheme.vermilion)
                                .padding(.horizontal, 8)
                                .padding(.vertical, 2)
                                .background(LioTheme.surface, in: Capsule())
                                .overlay(Capsule().stroke(LioTheme.vermilion, lineWidth: 1))
                                .accessibilityIdentifier("lio.travel-wallet.voucher.frozen.\(voucher.orderID)")
                            }
                            Text(verbatim: voucher.formattedCode)
                                .font(.largeTitle.weight(.heavy).monospacedDigit())
                                .foregroundStyle(LioTheme.ink)
                                .strikethrough(voucher.hasRedemptionRefundConflict, color: LioTheme.vermilion)
                                .opacity(voucher.hasRedemptionRefundConflict ? 0.45 : 1.0)
                                .tracking(2)
                                .accessibilityIdentifier("lio.travel-wallet.voucher.code.\(voucher.orderID)")
                        }
                        .frame(maxWidth: .infinity, alignment: .center)
                        .padding(.vertical, LioTheme.Spacing.xs)
                        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                        if voucher.hasRedemptionRefundConflict {
                            Label(LioTravelWalletCopy.redemptionConflictNotice(language), systemImage: "exclamationmark.triangle.fill")
                                .font(.caption.weight(.semibold))
                                .foregroundStyle(LioTheme.vermilion)
                                .fixedSize(horizontal: false, vertical: true)
                                .accessibilityIdentifier("lio.travel-wallet.voucher.conflict.\(voucher.orderID)")
                        }
                        if let note = voucher.redemptionNote, !note.isEmpty {
                            Text(verbatim: note)
                                .font(.caption)
                                .foregroundStyle(LioTheme.inkSecondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    .padding(LioTheme.Spacing.md)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .meGlassCard()
                    .accessibilityIdentifier("lio.travel-wallet.voucher.\(voucher.orderID)")
                }
            }
        }
    }

    // MARK: - 6. Receipts & Independent After-Sales / Refunds

    private var receiptsSection: some View {
        section(
            title: language.pick(
                en: "Receipts & refunds",
                zh: "收据与售后退款",
                fr: "Reçus et remboursements",
                ja: "領収書・返金",
                ru: "Квитанции и возвраты",
                es: "Comprobantes y reembolsos",
                ko: "영수증 및 환불",
                de: "Belege & Erstattungen"
            ),
            symbol: "doc.text"
        ) {
            VStack(spacing: LioTheme.Spacing.xs) {
                ForEach(displayedSnapshot.receipts) { entry in
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        HStack(alignment: .firstTextBaseline) {
                            Text(verbatim: entry.title)
                                .font(.headline)
                            Spacer(minLength: 8)
                            orderStatusChip(entry.status)
                        }
                        Text(verbatim: "\(entry.categoryLabel) · \(entry.formattedGrossAmount)")
                            .font(.subheadline.monospacedDigit())
                        Text(language.pick(
                            en: "Merchant of Record: \(entry.merchantOfRecord) · Entity: \(entry.legalEntity)",
                            zh: "收款方（MoR）：\(entry.merchantOfRecord) · 主体：\(entry.legalEntity)",
                            fr: "Commerçant officiel (MoR) : \(entry.merchantOfRecord) · Entité : \(entry.legalEntity)",
                            ja: "決済事業者（MoR）：\(entry.merchantOfRecord)・法人：\(entry.legalEntity)",
                            ru: "Получатель (MoR): \(entry.merchantOfRecord) · Юрлицо: \(entry.legalEntity)",
                            es: "Comercio (MoR): \(entry.merchantOfRecord) · Entidad: \(entry.legalEntity)",
                            ko: "결제 주체(MoR): \(entry.merchantOfRecord) · 법인: \(entry.legalEntity)",
                            de: "Zahlungsempfänger (MoR): \(entry.merchantOfRecord) · Gesellschaft: \(entry.legalEntity)"
                        ))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        Text(language.pick(
                            en: "Order ID: \(entry.orderID)",
                            zh: "订单号：\(entry.orderID)",
                            fr: "N° de commande : \(entry.orderID)",
                            ja: "注文番号：\(entry.orderID)",
                            ru: "Номер заказа: \(entry.orderID)",
                            es: "ID de pedido: \(entry.orderID)",
                            ko: "주문 번호: \(entry.orderID)",
                            de: "Bestellnummer: \(entry.orderID)"
                        ))
                        .font(.caption.monospaced())
                        .foregroundStyle(LioTheme.inkSecondary)
                        if entry.refundedAmountMinor > 0 {
                            Text(language.pick(
                                en: "Refunded: \(entry.formattedRefundedAmount)",
                                zh: "已退金额：\(entry.formattedRefundedAmount)",
                                fr: "Remboursé : \(entry.formattedRefundedAmount)",
                                ja: "返金済み：\(entry.formattedRefundedAmount)",
                                ru: "Возвращено: \(entry.formattedRefundedAmount)",
                                es: "Reembolsado: \(entry.formattedRefundedAmount)",
                                ko: "환불 금액: \(entry.formattedRefundedAmount)",
                                de: "Erstattet: \(entry.formattedRefundedAmount)"
                            ))
                            .font(.caption.weight(.semibold).monospacedDigit())
                            .foregroundStyle(LioTheme.jade)
                        }
                        if entry.status == .paid {
                            Text(verbatim: LioCommerceOrderStatus.paidNotConfirmedNote(language))
                                .font(.caption.weight(.semibold))
                                .foregroundStyle(LioTheme.gold)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        if entry.requiresUnknownHoldBanner {
                            Label(LioCommerceOrderStatus.unknownHoldMessage(language), systemImage: "exclamationmark.triangle.fill")
                                .font(.caption.weight(.semibold))
                                .foregroundStyle(LioTheme.vermilion)
                                .fixedSize(horizontal: false, vertical: true)
                                .accessibilityIdentifier("lio.travel-wallet.order.pending.\(entry.orderID)")
                            if let onCheckOrderStatus {
                                Button {
                                    onCheckOrderStatus(entry)
                                } label: {
                                    Label(
                                        language.pick(
                                            en: "Check booking status",
                                            zh: "刷新订单状态",
                                            fr: "Vérifier l'état de la réservation",
                                            ja: "予約状況を確認",
                                            ru: "Проверить статус брони",
                                            es: "Comprobar estado de la reserva",
                                            ko: "예약 상태 확인",
                                            de: "Buchungsstatus prüfen"
                                        ),
                                        systemImage: "arrow.clockwise"
                                    )
                                    .frame(maxWidth: .infinity, minHeight: 44)
                                }
                                .buttonStyle(LioSecondaryButtonStyle())
                                .accessibilityIdentifier("lio.travel-wallet.order.refresh-status.\(entry.orderID)")
                            }
                        }
                        if let note = entry.refundStatusNote, !note.isEmpty {
                            Text(verbatim: note)
                                .font(.caption)
                                .foregroundStyle(LioTheme.inkSecondary)
                        }
                        if entry.allowsRefundLookupWithoutSubscription, let onOpenAfterSales {
                            Button {
                                onOpenAfterSales(entry)
                            } label: {
                                Label(
                                    language.pick(
                                        en: "After-sales & refund help",
                                        zh: "售后与退款帮助",
                                        fr: "Aide après-vente et remboursement",
                                        ja: "アフターサポート・返金案内",
                                        ru: "Поддержка и помощь по возврату",
                                        es: "Ayuda posventa y reembolsos",
                                        ko: "사후 지원 및 환불 안내",
                                        de: "Kundenservice & Erstattungshilfe"
                                    ),
                                    systemImage: "lifepreserver"
                                )
                                .frame(maxWidth: .infinity, minHeight: 44)
                            }
                            .buttonStyle(LioSecondaryButtonStyle())
                            .accessibilityIdentifier("lio.travel-wallet.order.after-sales.\(entry.orderID)")
                        }
                    }
                    .padding(LioTheme.Spacing.md)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .meGlassCard()
                    .accessibilityIdentifier("lio.travel-wallet.order.\(entry.orderID)")
                }
            }
        }
    }

    private var businessExpenseExportTile: some View {
        NavigationLink {
            LioExpenseExportPackView(
                language: language,
                initialReceipts: displayedSnapshot.receipts
            )
        } label: {
            HStack(spacing: LioTheme.Spacing.sm) {
                Image(systemName: "doc.plaintext")
                    .font(.body.weight(.semibold))
                    .foregroundStyle(LioTheme.vermilion)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 2) {
                    Text(verbatim: LioExpensePackCopy.title(language))
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                    Text(verbatim: LioExpensePackCopy.subtitle(language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 4)
                Image(systemName: "chevron.forward")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(LioGlassPalette.muted)
                    .accessibilityHidden(true)
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, minHeight: 56, alignment: .leading)
            .meGlassCard()
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("lio.travel-wallet.expense-pack")
    }

    private func orderStatusChip(_ status: LioCommerceOrderStatus) -> some View {
        let tint: Color = switch status {
        case .confirmed, .refunded: LioTheme.jade
        case .unknown, .failed: LioTheme.vermilion
        case .paymentPending, .paid, .booking, .refunding, .partiallyRefunded: LioTheme.gold
        case .quoted: LioTheme.inkSecondary
        }
        return Text(verbatim: status.title(language))
            .font(.caption.weight(.semibold))
            .foregroundStyle(tint)
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .background(LioTheme.surfaceSunken, in: Capsule())
    }

    private func section<Content: View>(
        title: String,
        symbol: String,
        @ViewBuilder content: () -> Content
    ) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Label(title, systemImage: symbol)
                .font(.headline)
                .foregroundStyle(LioGlassPalette.selected)
                .padding(.horizontal, 4)
                .accessibilityAddTraits(.isHeader)
            content()
        }
    }
}

private struct LioWalletESIMQRBlock: View {
    let lpa: String
    let smdp: String
    let activationCode: String
    let confirmationCode: String?
    let language: LioLanguage
    @Binding var copiedField: String?
    let orderID: String
    @State private var qrImage: UIImage?

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            if let qrImage {
                Image(uiImage: qrImage)
                    .interpolation(.none)
                    .resizable()
                    .scaledToFit()
                    .frame(maxWidth: 160, maxHeight: 160)
                    .padding(LioTheme.Spacing.xs)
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
            }
            copyableRow(label: "SM-DP+", value: smdp, key: "\(orderID).smdp")
            copyableRow(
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
                value: activationCode,
                key: "\(orderID).code"
            )
            if let confirmationCode {
                copyableRow(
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
                    value: confirmationCode,
                    key: "\(orderID).confirm"
                )
            }
        }
        .onAppear {
            qrImage = LioESIMInstallHelper.qrCodeImage(for: lpa)
        }
        .onChange(of: lpa) { _, next in
            qrImage = LioESIMInstallHelper.qrCodeImage(for: next)
        }
    }

    private func copyableRow(label: String, value: String, key: String) -> some View {
        HStack(spacing: LioTheme.Spacing.xs) {
            VStack(alignment: .leading, spacing: 2) {
                Text(verbatim: label)
                    .font(.caption2)
                    .foregroundStyle(LioTheme.inkSecondary)
                Text(verbatim: value)
                    .font(.caption.monospaced())
                    .textSelection(.enabled)
            }
            Spacer(minLength: 8)
            Button {
                UIPasteboard.general.string = value
                copiedField = key
            } label: {
                Label(
                    copiedField == key
                        ? language.pick(en: "Copied", zh: "已复制", fr: "Copié", ja: "コピー済み", ru: "Скопировано", es: "Copiado", ko: "복사됨", de: "Kopiert")
                        : language.pick(en: "Copy", zh: "复制", fr: "Copier", ja: "コピー", ru: "Копировать", es: "Copiar", ko: "복사", de: "Kopieren"),
                    systemImage: copiedField == key ? "checkmark" : "doc.on.doc"
                )
                .font(.caption.weight(.semibold))
                .frame(minHeight: 44)
            }
            .buttonStyle(.plain)
        }
        .padding(.horizontal, LioTheme.Spacing.xs)
        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
    }
}
#endif
