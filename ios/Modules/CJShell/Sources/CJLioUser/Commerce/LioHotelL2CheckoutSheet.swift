import Foundation
import SwiftUI

/// Feature gate for the L2 supplier-hosted hotel prebook/checkout container (ADR-0018 Wave C3b).
/// Defaults to `false` (fail-closed): keeps the existing L1 in-app Safari experience untouched.
enum LioHotelL2Feature {
    static let defaultsKey = "G2CCommerceHotelEnabled"
    static let infoKey = "G2CCommerceHotelEnabled"

    static func isEnabled(
        defaults: UserDefaults = .standard,
        info: [String: Any]? = Bundle.main.infoDictionary
    ) -> Bool {
        #if DEBUG
        if let override = defaults.object(forKey: defaultsKey) as? Bool {
            return override
        }
        #endif
        return info?[infoKey] as? String == "YES"
    }
}

/// Fail-closed foreign-guest verification badge model (ADR-0018 §4.5).
/// Only allows `.verified(source, date)` when status is accepted AND both source and date are non-empty.
/// Missing source or date unconditionally degrades to `.unknown`.
enum LioHotelForeignGuestVerification: Equatable, Sendable {
    case verified(source: String, date: String)
    case unknown

    static func resolve(
        status: LioHotelOffer.ForeignGuests,
        verifiedSource: String?,
        verifiedDate: String?
    ) -> LioHotelForeignGuestVerification {
        guard status == .accepted,
              let source = cleanToken(verifiedSource),
              let date = LioHotelSearchWire.normalizeDate(cleanToken(verifiedDate)),
              !LioWalletPIIGuard.containsForbiddenPII(in: source),
              !LioWalletPIIGuard.containsForbiddenPII(in: date) else {
            return .unknown
        }
        return .verified(source: source, date: date)
    }

    var isVerified: Bool {
        if case .verified = self { return true }
        return false
    }

    func badgeText(_ language: LioLanguage) -> String {
        switch self {
        case let .verified(source, date):
            language.text(
                "Foreign Guests: Verified (\(source), \(date))",
                "外宾接待：已确认（\(source)，\(date)）"
            )
        case .unknown:
            language.text("Foreign Guests: Unconfirmed", "外宾接待：待确认")
        }
    }

    private static func cleanToken(_ raw: String?) -> String? {
        guard let raw else { return nil }
        let scalars = raw.unicodeScalars.filter { !CharacterSet.controlCharacters.contains($0) }
        let trimmed = String(String.UnicodeScalarView(scalars)).trimmingCharacters(in: .whitespacesAndNewlines)
        return trimmed.isEmpty ? nil : trimmed
    }
}

/// Live L2 supplier-hosted MoR hotel quote (ADR-0018 §3 L2, Nuitee / LiteAPI Payment SDK contract).
/// Strictly separated from Apple IAP (3.1.1): uses App Store 3.1.3(e) physical-world travel service checkout.
struct LioHotelL2Quote: Identifiable, Hashable, Sendable {
    static let appleChannelDisclosure = "App Store 3.1.3(e) · Supplier-hosted payment container (separate from Apple IAP 3.1.1)"

    let quoteID: String
    let offerID: String
    let hotelNameZH: String
    let hotelNameEN: String?
    let roomSummary: String
    let checkIn: String
    let checkOut: String
    let nights: Int
    let guests: Int
    let currency: String
    let baseAmountMinor: Int
    let taxesAndFeesMinor: Int
    let extraAtPropertyMinor: Int
    let extraAtPropertyNote: String?
    let merchantOfRecord: String
    let sellerName: String
    let cancellationSummary: String
    let quotedAt: Date
    let expiresAt: Date
    let lateArrivalRisk: Bool
    let lateArrivalNoteRequired: Bool

    var id: String { quoteID }

    /// Total due online including mandatory taxes and fees.
    var totalInclTaxesMinor: Int {
        baseAmountMinor + taxesAndFeesMinor
    }

    func isExpired(at now: Date) -> Bool {
        now >= expiresAt
    }

    func remainingSeconds(at now: Date) -> Int {
        max(0, Int(expiresAt.timeIntervalSince(now).rounded(.down)))
    }

    func formattedMoney(_ minor: Int) -> String {
        LioWalletReceiptRecord.formatMoney(minor: minor, currency: currency)
    }

    func morDisclosure(_ language: LioLanguage) -> String {
        language.text(
            "Merchant of Record: \(merchantOfRecord) · Seller: \(sellerName). Physical travel booking processed by the supplier payment container (App Store 3.1.3(e)), strictly separate from Apple IAP subscriptions.",
            "实际收款方（MoR）：\(merchantOfRecord) · 卖家：\(sellerName)。本笔为线下住宿服务，通过供应商托管支付容器结算（App Store 3.1.3(e)），与 Apple IAP 订阅严格隔离。"
        )
    }

    static func formattedCountdown(seconds: Int) -> String {
        let clamped = max(0, seconds)
        let minutes = clamped / 60
        let secs = clamped % 60
        return String(format: "%02d:%02d", minutes, secs)
    }
}

/// Idempotent payload handed to the L2 prebook/hosted payment bridge.
struct LioHotelL2PrebookRequest: Equatable, Sendable {
    let quoteID: String
    let offerID: String
    let clientRequestID: String
    let acceptedTotalInclTaxesMinor: Int
    let currency: String
    let merchantOfRecord: String
    let confirmedTerms: Bool
    let lateArrivalNote: String?
}

/// Deterministic, unit-testable state machine for `LioHotelL2CheckoutSheet`.
struct LioHotelL2CheckoutState: Equatable, Sendable {
    private(set) var quote: LioHotelL2Quote
    private(set) var clientRequestID: String
    var confirmedTerms: Bool = false
    var lateArrivalNote: String = ""
    private(set) var orderStatus: LioCommerceOrderStatus = .quoted
    private(set) var submissionError: String?

    init(quote: LioHotelL2Quote, clientRequestID: String = UUID().uuidString.lowercased()) {
        self.quote = quote
        self.clientRequestID = clientRequestID
    }

    var hasSafeLateArrivalNote: Bool {
        let trimmed = lateArrivalNote.trimmingCharacters(in: .whitespacesAndNewlines)
        if quote.lateArrivalNoteRequired && trimmed.isEmpty {
            return false
        }
        return !LioWalletPIIGuard.containsForbiddenPII(in: trimmed)
    }

    func canSubmit(at now: Date) -> Bool {
        guard !quote.isExpired(at: now),
              confirmedTerms,
              orderStatus == .quoted,
              !orderStatus.blocksRepurchase,
              !clientRequestID.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
              hasSafeLateArrivalNote else {
            return false
        }
        return true
    }

    /// Refreshes quote and unconditionally invalidates prior explicit confirmation (ADR-0018 §4.3).
    /// Only allowed from `.quoted` or `.failed` so in-flight, uncertain, confirmed, or refunded orders are never reset.
    mutating func refreshQuote(_ next: LioHotelL2Quote, nextClientRequestID: String = UUID().uuidString.lowercased()) {
        guard orderStatus == .quoted || orderStatus == .failed else { return }
        quote = next
        clientRequestID = nextClientRequestID
        confirmedTerms = false
        orderStatus = .quoted
        submissionError = nil
    }

    mutating func beginSubmit(at now: Date) -> LioHotelL2PrebookRequest? {
        guard canSubmit(at: now) else { return nil }
        orderStatus = .paymentPending
        submissionError = nil
        let trimmedNote = lateArrivalNote.trimmingCharacters(in: .whitespacesAndNewlines)
        return LioHotelL2PrebookRequest(
            quoteID: quote.quoteID,
            offerID: quote.offerID,
            clientRequestID: clientRequestID,
            acceptedTotalInclTaxesMinor: quote.totalInclTaxesMinor,
            currency: quote.currency,
            merchantOfRecord: quote.merchantOfRecord,
            confirmedTerms: true,
            lateArrivalNote: trimmedNote.isEmpty ? nil : trimmedNote
        )
    }

    mutating func markPaidAwaitingBooking() {
        guard orderStatus == .paymentPending else { return }
        orderStatus = .paid
    }

    mutating func markBooking() {
        guard orderStatus == .paid else { return }
        orderStatus = .booking
    }

    mutating func markUnknown() {
        guard orderStatus == .paymentPending || orderStatus == .paid || orderStatus == .booking || orderStatus == .unknown else { return }
        orderStatus = .unknown
        submissionError = nil
    }

    mutating func markConfirmed() {
        guard orderStatus == .booking || orderStatus == .unknown else { return }
        orderStatus = .confirmed
        submissionError = nil
    }

    mutating func markFailed(_ message: String) {
        guard orderStatus == .paymentPending || orderStatus == .paid || orderStatus == .booking || orderStatus == .unknown else { return }
        orderStatus = .failed
        submissionError = message
    }
}

#if os(iOS)
/// L2 supplier-hosted hotel prebook & checkout sheet (gated by `G2CCommerceHotelEnabled`, default OFF).
struct LioHotelL2CheckoutSheet: View {
    let language: LioLanguage
    let offer: LioHotelOffer
    let initialQuote: LioHotelL2Quote
    var isPreviewMode: Bool = false
    var onRequestRequote: ((LioHotelOffer) async -> LioHotelL2Quote?)? = nil
    var onSubmitPrebook: ((LioHotelL2PrebookRequest) async -> LioCommerceOrderStatus)? = nil
    var onReconcileUnknown: ((String) async -> LioCommerceOrderStatus)? = nil

    @State private var state: LioHotelL2CheckoutState
    @State private var isWorking = false
    @Environment(\.dismiss) private var dismiss
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    init(
        language: LioLanguage,
        offer: LioHotelOffer,
        initialQuote: LioHotelL2Quote,
        isPreviewMode: Bool = false,
        onRequestRequote: ((LioHotelOffer) async -> LioHotelL2Quote?)? = nil,
        onSubmitPrebook: ((LioHotelL2PrebookRequest) async -> LioCommerceOrderStatus)? = nil,
        onReconcileUnknown: ((String) async -> LioCommerceOrderStatus)? = nil
    ) {
        self.language = language
        self.offer = offer
        self.initialQuote = initialQuote
        self.isPreviewMode = isPreviewMode
        self.onRequestRequote = onRequestRequote
        self.onSubmitPrebook = onSubmitPrebook
        self.onReconcileUnknown = onReconcileUnknown
        _state = State(initialValue: LioHotelL2CheckoutState(quote: initialQuote))
    }

    var body: some View {
        NavigationStack {
            TimelineView(.periodic(from: .now, by: 1)) { context in
                let now = context.date
                let expired = state.quote.isExpired(at: now)
                let remaining = state.quote.remainingSeconds(at: now)
                ScrollView {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                        if isPreviewMode {
                            LioCommercePreviewBanner(language: language)
                        }
                        hotelSummaryCard
                        priceBreakdownCard(expired: expired, remainingSeconds: remaining)
                        merchantOfRecordCard
                        cancellationCard
                        if state.quote.lateArrivalRisk || state.quote.lateArrivalNoteRequired {
                            lateArrivalCard
                        }
                        if state.orderStatus.isUnknown {
                            unknownLockCard
                        } else if state.orderStatus == .paid {
                            paidNotConfirmedCard
                        } else if state.orderStatus == .confirmed {
                            confirmedCard
                        }
                        if let err = state.submissionError {
                            Text(verbatim: err)
                                .font(.footnote)
                                .foregroundStyle(LioTheme.vermilion)
                                .accessibilityIdentifier("lio.hotel-l2.error")
                        }
                        confirmationToggle(expired: expired)
                        actionButtons(expired: expired, now: now)
                        idempotencyFooter
                    }
                    .padding(LioTheme.Spacing.md)
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
            }
            .foregroundStyle(LioTheme.ink)
            .tint(LioTheme.vermilion)
            .lioPageCanvas()
            .navigationTitle(language.text("Supplier checkout", "站内预占结账"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(language.text("Close", "关闭")) { dismiss() }
                        .frame(minHeight: 44)
                        .accessibilityIdentifier("lio.hotel-l2.close")
                }
            }
        }
        .accessibilityIdentifier("lio.hotel-l2.sheet")
    }

    private var hotelSummaryCard: some View {
        let verification = offer.foreignGuestVerification
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(verbatim: language == .chinese ? state.quote.hotelNameZH : (state.quote.hotelNameEN ?? state.quote.hotelNameZH))
                .font(.headline)
            if language != .chinese, state.quote.hotelNameEN != nil {
                Text(verbatim: state.quote.hotelNameZH)
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
            }
            Text(verbatim: state.quote.roomSummary)
                .font(.subheadline)
            Text(language.text(
                "\(state.quote.checkIn) → \(state.quote.checkOut) · \(state.quote.nights) night(s) · \(state.quote.guests) guest(s)",
                "\(state.quote.checkIn) → \(state.quote.checkOut) · \(state.quote.nights) 晚 · \(state.quote.guests) 位"
            ))
            .font(.footnote.monospacedDigit())
            .foregroundStyle(LioTheme.inkSecondary)
            Label(
                verification.badgeText(language),
                systemImage: verification.isVerified ? "checkmark.seal.fill" : "questionmark.circle"
            )
            .font(.caption.weight(.semibold))
            .foregroundStyle(verification.isVerified ? LioTheme.jade : LioTheme.inkSecondary)
            .accessibilityIdentifier("lio.hotel-l2.foreign-guests")
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private func priceBreakdownCard(expired: Bool, remainingSeconds: Int) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack {
                Text(language.text("Total price breakdown", "含税总价明细"))
                    .font(.headline)
                Spacer()
                Text(
                    expired
                        ? language.text("Quote expired", "报价已过期")
                        : language.text(
                            "Valid \(LioHotelL2Quote.formattedCountdown(seconds: remainingSeconds))",
                            "有效期 \(LioHotelL2Quote.formattedCountdown(seconds: remainingSeconds))"
                        )
                )
                .font(.caption.weight(.semibold).monospacedDigit())
                .foregroundStyle(expired ? LioTheme.vermilion : LioTheme.jade)
                .padding(.horizontal, 8)
                .padding(.vertical, 3)
                .background(LioTheme.surfaceSunken, in: Capsule())
                .accessibilityIdentifier("lio.hotel-l2.quote-timer")
            }
            priceRow(language.text("Room subtotal", "房费小计"), state.quote.formattedMoney(state.quote.baseAmountMinor))
            priceRow(language.text("Mandatory taxes & fees", "必缴税费"), state.quote.formattedMoney(state.quote.taxesAndFeesMinor))
            Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth)
            HStack {
                Text(language.text("Total (incl. taxes)", "含税总价"))
                    .font(.subheadline.weight(.bold))
                Spacer()
                Text(verbatim: state.quote.formattedMoney(state.quote.totalInclTaxesMinor))
                    .font(.subheadline.weight(.bold).monospacedDigit())
            }
            if state.quote.extraAtPropertyMinor > 0 {
                priceRow(
                    language.text("Pay at property (extra)", "到店另付项"),
                    state.quote.formattedMoney(state.quote.extraAtPropertyMinor)
                )
            }
            if let note = state.quote.extraAtPropertyNote, !note.isEmpty {
                Text(verbatim: note)
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private func priceRow(_ label: String, _ value: String) -> some View {
        HStack {
            Text(verbatim: label)
                .font(.subheadline)
                .foregroundStyle(LioTheme.inkSecondary)
            Spacer()
            Text(verbatim: value)
                .font(.subheadline.monospacedDigit())
        }
    }

    private var merchantOfRecordCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Label(language.text("Seller & Merchant of Record", "实际卖家与收款方"), systemImage: "building.columns")
                .font(.subheadline.weight(.semibold))
            Text(verbatim: state.quote.morDisclosure(language))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            Text(language.text(
                "Go2China does not collect raw payment card numbers or passport numbers in this screen.",
                "Go2China 不在此界面收集银行卡号、CVV 或护照号。"
            ))
            .font(.caption2)
            .foregroundStyle(LioTheme.inkSecondary)
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.hotel-l2.mor-disclosure")
    }

    private var cancellationCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Label(language.text("Cancellation policy", "退改摘要"), systemImage: "arrow.uturn.backward.circle")
                .font(.subheadline.weight(.semibold))
            Text(verbatim: state.quote.cancellationSummary)
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var lateArrivalCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Label(
                language.text("Late / cross-midnight arrival note", "跨午夜 / 晚到留房备注"),
                systemImage: "moon.stars"
            )
            .font(.subheadline.weight(.semibold))
            .foregroundStyle(LioTheme.gold)
            TextField(
                language.text("e.g. Flight lands 23:40, arriving ~01:00", "例如：航班 23:40 落地，预计 01:00 到店"),
                text: $state.lateArrivalNote,
                axis: .vertical
            )
            .lineLimit(2...4)
            .padding(LioTheme.Spacing.xs)
            .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
            .accessibilityIdentifier("lio.hotel-l2.late-arrival-note")
            if !state.hasSafeLateArrivalNote {
                Text(language.text(
                    "Enter a late-arrival note without passport numbers or card details.",
                    "请填写晚到说明，且不要输入护照号或卡号。"
                ))
                .font(.caption)
                .foregroundStyle(LioTheme.vermilion)
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var unknownLockCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Label(LioCommerceOrderStatus.unknownHoldMessage(language), systemImage: "exclamationmark.triangle.fill")
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.vermilion)
                .fixedSize(horizontal: false, vertical: true)
            if let onReconcileUnknown {
                Button {
                    Task {
                        isWorking = true
                        let resolved = await onReconcileUnknown(state.clientRequestID)
                        let motion = LioTheme.Motion.animation(LioTheme.Motion.change, reduceMotion: reduceMotion)
                        withAnimation(motion) {
                            if resolved == .confirmed { state.markConfirmed() }
                            else if resolved == .failed { state.markFailed(language.text("Booking was not confirmed by supplier.", "供应商未确认该笔预订。")) }
                        }
                        isWorking = false
                    }
                } label: {
                    Label(language.text("Check booking status", "刷新订单状态"), systemImage: "arrow.clockwise")
                        .frame(maxWidth: .infinity, minHeight: 44)
                }
                .buttonStyle(LioSecondaryButtonStyle())
                .disabled(isWorking)
                .accessibilityIdentifier("lio.hotel-l2.refresh-status")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.hotel-l2.pending-banner")
    }

    private var paidNotConfirmedCard: some View {
        Label(LioCommerceOrderStatus.paidNotConfirmedNote(language), systemImage: "clock.badge.exclamationmark")
            .font(.footnote.weight(.semibold))
            .foregroundStyle(LioTheme.gold)
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var confirmedCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            Label(
                isPreviewMode
                    ? language.text("Simulated booking confirmed (Preview).", "模拟确认预订完成（演示 · 不扣款）。")
                    : language.text("Booking confirmed by supplier.", "供应商已确认预订。"),
                systemImage: "checkmark.seal.fill"
            )
            .font(.subheadline.weight(.semibold))
            .foregroundStyle(LioTheme.jade)
            if isPreviewMode {
                Text(verbatim: LioCommercePreviewCopy.simulatedNotice(language))
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.hotel-l2.confirmed")
    }

    private func confirmationToggle(expired: Bool) -> some View {
        Toggle(isOn: $state.confirmedTerms) {
            Text(language.text(
                "I confirm the seller (\(state.quote.merchantOfRecord)), total price incl. taxes, and cancellation policy above.",
                "我已核对并确认实际收款方（\(state.quote.merchantOfRecord)）、含税总价与上述退改规则。"
            ))
            .font(.footnote)
            .fixedSize(horizontal: false, vertical: true)
        }
        .toggleStyle(.switch)
        .disabled(expired || state.orderStatus != .quoted)
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.hotel-l2.confirm-terms")
    }

    private func actionButtons(expired: Bool, now: Date) -> some View {
        VStack(spacing: LioTheme.Spacing.xs) {
            if expired && (state.orderStatus == .quoted || state.orderStatus == .failed) {
                Button {
                    Task {
                        guard let onRequestRequote else { return }
                        isWorking = true
                        if let fresh = await onRequestRequote(offer) {
                            state.refreshQuote(fresh)
                        }
                        isWorking = false
                    }
                } label: {
                    Label(language.text("Quote expired · Get new quote", "报价已过期，重新报价"), systemImage: "arrow.clockwise")
                        .frame(maxWidth: .infinity, minHeight: 44)
                }
                .buttonStyle(LioSecondaryButtonStyle())
                .disabled(isWorking || onRequestRequote == nil)
                .accessibilityIdentifier("lio.hotel-l2.requote")
            }

            Button {
                Task { await submit(at: Date.now) }
            } label: {
                Text(submitTitle(expired: expired))
                    .frame(maxWidth: .infinity, minHeight: 44)
            }
            .buttonStyle(LioPrimaryButtonStyle())
            .disabled(isWorking || !state.canSubmit(at: now) || (!isPreviewMode && onSubmitPrebook == nil))
            .accessibilityIdentifier("lio.hotel-l2.submit")
        }
    }

    private func submitTitle(expired: Bool) -> String {
        if state.orderStatus.isUnknown {
            return language.text("Locked while verifying booking", "确认中，已锁定防重复下单")
        }
        if state.orderStatus == .confirmed {
            return language.text("Booking confirmed", "预订已确认")
        }
        if state.orderStatus.blocksRepurchase {
            return language.text("Processing — do not resubmit", "处理中，请勿重复提交")
        }
        if state.orderStatus == .failed {
            return language.text("Request a new quote first", "预占未成功，请先重新报价")
        }
        if expired {
            return language.text("Quote expired", "报价已过期，禁止提交")
        }
        if !state.confirmedTerms {
            return language.text("Confirm terms above to continue", "请先勾选确认卖家与退改规则")
        }
        if !state.hasSafeLateArrivalNote {
            let trimmed = state.lateArrivalNote.trimmingCharacters(in: .whitespacesAndNewlines)
            if state.quote.lateArrivalNoteRequired && trimmed.isEmpty {
                return language.text("Add late-arrival note to continue", "请先填写晚到留房说明")
            }
            return language.text("Remove sensitive info from note", "晚到说明含敏感信息，请修改")
        }
        if isPreviewMode && onSubmitPrebook == nil {
            return language.text("Simulate booking (Preview · No charge)", "模拟确认预订（演示 · 不扣款）")
        }
        if onSubmitPrebook == nil {
            return language.text("Supplier checkout not connected yet", "供应商托管支付暂未接线")
        }
        return language.text("Continue to supplier payment", "前往供应商托管支付")
    }

    private var idempotencyFooter: some View {
        Text(verbatim: "client_request_id: \(state.clientRequestID)")
            .font(.caption2.monospaced())
            .foregroundStyle(LioTheme.inkSecondary)
            .frame(maxWidth: .infinity, alignment: .center)
            .accessibilityIdentifier("lio.hotel-l2.client-request-id")
    }

    private func submit(at now: Date) async {
        guard let request = state.beginSubmit(at: now) else { return }
        if isPreviewMode && onSubmitPrebook == nil {
            state.markPaidAwaitingBooking()
            state.markBooking()
            state.markConfirmed()
            return
        }
        guard let onSubmitPrebook else { return }
        isWorking = true
        let next = await onSubmitPrebook(request)
        switch next {
        case .unknown:
            state.markUnknown()
        case .paid:
            state.markPaidAwaitingBooking()
        case .booking:
            state.markPaidAwaitingBooking()
            state.markBooking()
        case .confirmed:
            state.markPaidAwaitingBooking()
            state.markBooking()
            state.markConfirmed()
        case .failed:
            state.markFailed(language.text("Prebook did not succeed. Please request a fresh quote.", "预占未成功，请重新报价。"))
        default:
            state.markUnknown()
        }
        isWorking = false
    }
}
#endif
