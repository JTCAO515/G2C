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
                Text(verbatim: language.text("Preview", "预览"))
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
                    ? language.text("Exit demo · restore real state", "退出演示恢复真实状态")
                    : language.text("Load 6 demo vouchers", "一键加载 6 类演示凭证"),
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
                        language.text("Load 6 demo vouchers", "一键加载 6 类演示凭证"),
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
        section(title: language.text("My eSIM", "我的 eSIM"), symbol: "esim") {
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
            Text(language.text("Supplier: \(esim.supplierName)", "供应商：\(esim.supplierName)"))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
            if let dataText = esim.remainingDataText {
                Label(language.text("Remaining data: \(dataText)", "剩余流量：\(dataText)"), systemImage: "antenna.radiowaves.left.and.right")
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
                                ? language.text("Hide offline QR & manual setup", "收起离线二维码与手工参数")
                                : language.text("Show offline QR & manual setup", "离线二维码 / 手工参数"),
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
                        Label(language.text("Renew data plan", "续费流量包"), systemImage: "arrow.clockwise")
                            .frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(LioSecondaryButtonStyle())
                    .accessibilityIdentifier("lio.travel-wallet.esim.renew.\(esim.orderID)")
                } else if esim.renewalAvailable && previewModeEnabled && showingDemoSnapshot {
                    Button {
                        previewNotice = LioCommercePreviewCopy.simulatedNotice(language)
                    } label: {
                        Label(language.text("Preview renewal (no charge)", "预览续费（不扣款）"), systemImage: "arrow.clockwise")
                            .frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(LioSecondaryButtonStyle())
                }
            } else {
                Label(
                    language.text("Install and renewal unlock after the order is confirmed.", "订单确认出单后开放安装与续费操作。"),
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
        section(title: language.text("Hotel confirmations", "酒店确认单"), symbol: "bed.double") {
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
                            Text(language.text("Confirmation: \(code)", "确认号：\(code)"))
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
                                title: language.text("Show driver", "给司机看"),
                                content: hotel.driverShowCardContent,
                                identifierPrefix: "lio.travel-wallet.hotel.sheet"
                            )
                        } label: {
                            Label(language.text("Show driver", "给司机看"), systemImage: "car.fill")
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
        section(title: language.text("Airport pickup signs", "接机举牌卡"), symbol: "car.side") {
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
                        Text(language.text(
                            "Arrival: \(pickup.arrivalDate) \(pickup.arrivalLocalTime) · Free wait: \(pickup.freeWaitMinutes) min",
                            "抵达：\(pickup.arrivalDate) \(pickup.arrivalLocalTime) · 免费等待 \(pickup.freeWaitMinutes) 分钟"
                        ))
                        .font(.footnote.monospacedDigit())
                        .foregroundStyle(LioTheme.inkSecondary)
                        if pickup.crossesMidnight {
                            Label(
                                language.text("Crosses midnight — confirm late arrival date", "跨日抵达，请核对落地日期"),
                                systemImage: "moon.stars"
                            )
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(LioTheme.gold)
                        }
                        Text(verbatim: pickup.noLocalPhoneSummary(language))
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                        Text(language.text("24/7 English support: \(pickup.support24x7EN)", "24/7 英文兜底支持：\(pickup.support24x7EN)"))
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
                        Button {
                            shownCard = WalletPresentedCard(
                                title: language.text("Pickup sign", "接机举牌卡"),
                                content: pickup.driverSignShowCardContent,
                                identifierPrefix: "lio.travel-wallet.pickup.sheet"
                            )
                        } label: {
                            Label(language.text("Show pickup sign", "全屏出示举牌卡"), systemImage: "rectangle.portrait.and.arrow.right")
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
        section(title: language.text("SF Express luggage waybills", "顺丰行李运单"), symbol: "shippingbox") {
            VStack(spacing: LioTheme.Spacing.xs) {
                ForEach(displayedSnapshot.waybills) { waybill in
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        HStack(alignment: .firstTextBaseline) {
                            Text(verbatim: waybill.carrierName)
                                .font(.headline)
                            Spacer(minLength: 8)
                            orderStatusChip(waybill.status)
                        }
                        Text(language.text("Waybill: \(waybill.waybillNumber)", "运单号：\(waybill.waybillNumber)"))
                            .font(.subheadline.monospaced())
                            .textSelection(.enabled)
                        Text(verbatim: "\(waybill.originLabel) → \(waybill.destinationLabel)")
                            .font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                        Text(language.text(
                            "Pickup: \(waybill.pickupWindowLabel) · Drop-off: \(waybill.promisedDeliveryLabel)",
                            "取件：\(waybill.pickupWindowLabel) · 预计送达：\(waybill.promisedDeliveryLabel)"
                        ))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        if !waybill.isDeliveryBeforeCheckoutVerified {
                            Label(
                                language.text(
                                    "Warning: Drop-off before hotel checkout is not confirmed.",
                                    "告警：尚未确认可在退房前送达，请核对取送时间。"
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
                                language.text(
                                    "Privacy warning: Potential room number or sensitive info detected. Do not share this waybill.",
                                    "隐私告警：检测到可能包含房号或敏感个人信息（PII），请勿对外分享此运单。"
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
        section(title: language.text("Partner redemption codes", "合作商户核销码"), symbol: "number.square") {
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
                                Label(language.text("Frozen", "已冻结"), systemImage: "lock.fill")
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
        section(title: language.text("Receipts & refunds", "收据与售后退款"), symbol: "doc.text") {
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
                        Text(language.text(
                            "Merchant of Record: \(entry.merchantOfRecord) · Entity: \(entry.legalEntity)",
                            "收款方（MoR）：\(entry.merchantOfRecord) · 主体：\(entry.legalEntity)"
                        ))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        Text(language.text("Order ID: \(entry.orderID)", "订单号：\(entry.orderID)"))
                            .font(.caption.monospaced())
                            .foregroundStyle(LioTheme.inkSecondary)
                        if entry.refundedAmountMinor > 0 {
                            Text(language.text(
                                "Refunded: \(entry.formattedRefundedAmount)",
                                "已退金额：\(entry.formattedRefundedAmount)"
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
                                    Label(language.text("Check booking status", "刷新订单状态"), systemImage: "arrow.clockwise")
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
                                Label(language.text("After-sales & refund help", "售后与退款帮助"), systemImage: "lifepreserver")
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
                    .accessibilityLabel(language.text("Offline eSIM QR code", "离线 eSIM 二维码"))
            }
            copyableRow(label: "SM-DP+", value: smdp, key: "\(orderID).smdp")
            copyableRow(label: language.text("Activation Code", "激活码"), value: activationCode, key: "\(orderID).code")
            if let confirmationCode {
                copyableRow(label: language.text("Confirmation Code", "确认码"), value: confirmationCode, key: "\(orderID).confirm")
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
                    copiedField == key ? language.text("Copied", "已复制") : language.text("Copy", "复制"),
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
