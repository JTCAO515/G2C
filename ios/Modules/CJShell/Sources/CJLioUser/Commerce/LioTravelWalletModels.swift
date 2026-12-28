import Foundation
import SwiftUI

/// Unified commerce order lifecycle matching `backend/cj_api/commerce/orders/state_machine.py`
/// (ADR-0018 §5.2 & ADR-0014 semantics).
///
/// Hard invariants:
/// - `PAID` is strictly NOT equal to `CONFIRMED`.
/// - `UNKNOWN` locks repurchase until authoritative supplier reconciliation finishes.
/// - Order lookup, voucher viewing, and refund tracking stay available regardless of membership state.
enum LioCommerceOrderStatus: String, CaseIterable, Codable, Identifiable, Sendable {
    case quoted = "QUOTED"
    case paymentPending = "PAYMENT_PENDING"
    case paid = "PAID"
    case booking = "BOOKING"
    case confirmed = "CONFIRMED"
    case unknown
    case failed = "FAILED"
    case refunding = "REFUNDING"
    case refunded = "REFUNDED"
    case partiallyRefunded = "PARTIALLY_REFUNDED"

    var wireValue: String { rawValue.uppercased() }
    var id: String { wireValue }

    init(from decoder: Decoder) throws {
        let container = try decoder.singleValueContainer()
        let raw = try container.decode(String.self).trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        guard let matched = Self.allCases.first(where: { $0.wireValue == raw }) else {
            throw DecodingError.dataCorruptedError(in: container, debugDescription: "Unsupported order status")
        }
        self = matched
    }

    func encode(to encoder: Encoder) throws {
        var container = encoder.singleValueContainer()
        try container.encode(wireValue)
    }

    /// Strict confirmation check: `PAID`, `PAYMENT_PENDING`, `BOOKING`, and `UNKNOWN` all return `false`.
    var isConfirmed: Bool {
        self == .confirmed
    }

    var isUnknown: Bool {
        self == .unknown
    }

    /// Blocks blind duplicate purchases while payment or supplier confirmation is in flight or uncertain.
    var blocksRepurchase: Bool {
        switch self {
        case .paymentPending, .paid, .booking, .unknown: true
        case .quoted, .confirmed, .failed, .refunding, .refunded, .partiallyRefunded: false
        }
    }

    /// After-sales lookup and refund tracking remain 100% accessible regardless of subscription status.
    var allowsAfterSalesLookup: Bool { true }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .quoted: language.text("Quoted", "已报价")
        case .paymentPending: language.text("Payment pending", "支付处理中")
        case .paid: language.text("Paid (awaiting booking)", "已支付（待供应商确认）")
        case .booking: language.text("Confirming booking", "正在向供应商下单")
        case .confirmed: language.text("Confirmed", "已确认")
        case .unknown: language.text("Verifying booking", "确认预订中")
        case .failed: language.text("Failed", "未成功")
        case .refunding: language.text("Refunding", "退款中")
        case .refunded: language.text("Refunded", "已退款")
        case .partiallyRefunded: language.text("Partially refunded", "部分退款")
        }
    }

    static func unknownHoldMessage(_ language: LioLanguage) -> String {
        language.text(
            "Payment received. Verifying your booking — please do not purchase again.",
            "已收到支付结果，正在等待供应商确认，请勿重复购买。"
        )
    }

    static func paidNotConfirmedNote(_ language: LioLanguage) -> String {
        language.text(
            "Payment is complete, but the supplier has not confirmed this booking yet.",
            "已完成支付，但供应商尚未最终确认出单。"
        )
    }
}

/// Hard policy ensuring Travel Wallet orders, fulfillment vouchers, receipts, and refund tracking
/// never depend on an active Plus / Guardian membership or subscription.
enum LioTravelWalletAccessPolicy {
    static func canViewOrders(subscriptionActive: Bool) -> Bool { true }
    static func canViewVouchers(subscriptionActive: Bool) -> Bool { true }
    static func canTrackRefunds(subscriptionActive: Bool) -> Bool { true }
    static func canViewReceipts(subscriptionActive: Bool) -> Bool { true }

    static func independenceNotice(_ language: LioLanguage) -> String {
        language.text(
            "Your orders, vouchers, receipts, and refund tracking remain available even if you cancel your membership.",
            "查单、履约凭证、收据与退款追踪不依赖会员订阅，退订后仍 100% 持续可用。"
        )
    }
}

/// Lightweight client-side PII guard mirroring `backend/cj_api/commerce/orders/pii_guard.py`
/// and `sf_express.py` room-number rules. Never echoes detected sensitive values.
enum LioWalletPIIGuard {
    static let passportPatterns: [String] = [
        #"(?i)(?:\bpassport(?:\s*(?:no|number|#))?|护照(?:号|号码)?)\s*[:=#：]?\s*([A-Z]{1,2}\d{6,8})\b"#,
        #"(?i)(?<![A-Za-z0-9])([EGDPKSW][0-9]{8}|[A-Z]{2}[0-9]{7})(?![A-Za-z0-9])"#,
    ]
    static let cvvPattern = #"(?i)(?:\b(?:cvv2?|cvc2?|security\s*code)|安全码)\s*[:=#：]?\s*(\d{3,4})\b"#
    static let cardCandidatePattern = #"(?<!\d)(\d(?:[ -]?\d){12,18})(?!\d)"#
    static let roomPatterns: [String] = [
        #"(?i)(?<![A-Za-z0-9])(?:room|rm|suite|ste)\.?\s*(?:_?(?:no\.?|number)|#)?\s*[:=#：]?\s*\d{1,5}[A-Za-z]?(?![A-Za-z0-9])"#,
        #"(?i)(?<!\d)\d{1,5}[A-Za-z]?\s*(?:room|rm|suite|ste)(?![A-Za-z0-9])"#,
        #"(?:房号|房间号|客房号|房间|客房|套房号|套房)\s*[:=#：]?\s*[A-Za-z0-9-]{1,10}"#,
        #"(?<!\d)\d{1,5}\s*(?:号房|房|室)(?![A-Za-z0-9])"#,
    ]
    private static let telecomICCIDPattern = #"^89[0-9]{16,18}$"#

    static func isValidLuhnPAN(_ candidate: String) -> Bool {
        let digits = candidate.filter { $0.isASCII && $0.isNumber }
        guard (13...19).contains(digits.count) else { return false }
        if Set(digits).count == 1 { return false }
        var sum = 0
        for (index, char) in digits.reversed().enumerated() {
            guard let raw = char.wholeNumberValue else { return false }
            if index % 2 == 1 {
                let doubled = raw * 2
                sum += doubled > 9 ? doubled - 9 : doubled
            } else {
                sum += raw
            }
        }
        return sum % 10 == 0
    }

    static func isValidTelecomICCID(_ value: String) -> Bool {
        matches(pattern: telecomICCIDPattern, in: value.trimmingCharacters(in: .whitespacesAndNewlines))
    }

    static func containsForbiddenPII(
        in text: String,
        forbidRoomNumber: Bool = false,
        allowTelecomICCID: Bool = false
    ) -> Bool {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return false }
        if allowTelecomICCID && isValidTelecomICCID(trimmed) {
            return false
        }
        if matches(pattern: cvvPattern, in: trimmed) {
            return true
        }
        for pattern in passportPatterns where matches(pattern: pattern, in: trimmed) {
            return true
        }
        if containsLuhnCardNumber(in: trimmed) {
            return true
        }
        if forbidRoomNumber {
            for pattern in roomPatterns where matches(pattern: pattern, in: trimmed) {
                return true
            }
        }
        return false
    }

    static func cleanSafeText(_ value: String?) -> String? {
        guard let value else { return nil }
        let filtered = value.unicodeScalars.filter { scalar in
            scalar == " " || (!CharacterSet.controlCharacters.contains(scalar))
        }
        let trimmed = String(String.UnicodeScalarView(filtered)).trimmingCharacters(in: .whitespacesAndNewlines)
        return trimmed.isEmpty ? nil : trimmed
    }

    private static func containsLuhnCardNumber(in text: String) -> Bool {
        guard let regex = try? NSRegularExpression(pattern: cardCandidatePattern) else { return false }
        let range = NSRange(text.startIndex..<text.endIndex, in: text)
        for match in regex.matches(in: text, range: range) {
            guard let swiftRange = Range(match.range(at: 1), in: text) else { continue }
            let token = String(text[swiftRange])
            if isValidLuhnPAN(token) {
                return true
            }
        }
        return false
    }

    private static func matches(pattern: String, in text: String) -> Bool {
        guard let regex = try? NSRegularExpression(pattern: pattern) else { return false }
        let range = NSRange(text.startIndex..<text.endIndex, in: text)
        return regex.firstMatch(in: text, range: range) != nil
    }
}

/// Shared copy constants for Travel Wallet & Orders.
enum LioTravelWalletCopy {
    static func title(_ language: LioLanguage) -> String {
        language.text("Travel Wallet & Orders", "旅行卡包与订单")
    }

    static func entrySubtitle(_ language: LioLanguage) -> String {
        language.text(
            "eSIM, hotel, pickup, luggage, codes & refunds",
            "上网卡、酒店、接机、行李、核销码与退款"
        )
    }

    static func emptyTitle(_ language: LioLanguage) -> String {
        language.text("No real orders yet", "暂无真实订单")
    }

    static func emptyBody(_ language: LioLanguage) -> String {
        language.text(
            "Confirmed eSIMs, hotel driver cards, pickup signs, SF Express waybills, merchant codes, and receipts will appear here after you book.",
            "下单后，你的 eSIM 安装卡、酒店确认单、接机举牌卡、顺丰行李运单、6 位核销码与收据退款记录会统一保存在这里。"
        )
    }

    static func sfPrivacyNotice(_ language: LioLanguage) -> String {
        language.text(
            "Privacy note: waybills never include hotel room numbers or passport PII.",
            "安全提示：顺丰行李运单不含房号或护照等个人敏感信息（PII）。"
        )
    }

    static func redemptionConflictNotice(_ language: LioLanguage) -> String {
        language.text(
            "Redemption and refund are in conflict. The issuer's final status governs; commission settlement is frozen.",
            "核销与退款状态存在冲突，以发行方最终状态为准，对应佣金结算已冻结。"
        )
    }
}

// MARK: - 1. My eSIM

struct LioWalletESIMVoucher: Identifiable, Equatable, Sendable {
    let orderID: String
    let status: LioCommerceOrderStatus
    let supplierName: String
    let coverageLabel: String
    let lpaPayload: String
    let remainingDataMB: Int?
    let totalDataMB: Int?
    let expiresAt: Date?
    let renewalAvailable: Bool

    var id: String { orderID }

    var parsedLPA: LioESIMInstallHelper.LPAPayload? {
        LioESIMInstallHelper.parseLPA(lpaPayload)
    }

    /// iOS 17.4+ Apple universal one-tap eSIM provisioning URL (`esimsetup.apple.com`).
    var oneTapInstallURL: URL? {
        LioESIMInstallHelper.appleUniversalInstallURL(lpa: lpaPayload)
    }

    var remainingDataText: String? {
        guard let remaining = remainingDataMB, remaining >= 0 else { return nil }
        if let total = totalDataMB, total > 0 {
            return "\(Self.formatDataMB(remaining)) / \(Self.formatDataMB(total))"
        }
        return Self.formatDataMB(remaining)
    }

    var isPrivacySafe: Bool {
        !LioWalletPIIGuard.containsForbiddenPII(in: supplierName)
            && !LioWalletPIIGuard.containsForbiddenPII(in: coverageLabel)
            && !LioWalletPIIGuard.containsForbiddenPII(in: lpaPayload)
    }

    private static func formatDataMB(_ mb: Int) -> String {
        if mb >= 1024 {
            return String(format: "%.1f GB", Double(mb) / 1024.0)
        }
        return "\(mb) MB"
    }
}

// MARK: - 2. Hotel Confirmation

struct LioWalletHotelConfirmation: Identifiable, Equatable, Sendable {
    let orderID: String
    let confirmationCode: String?
    let status: LioCommerceOrderStatus
    let hotelNameZH: String
    let hotelNameEN: String?
    let addressZH: String
    let addressEN: String?
    let checkInDate: String
    let checkOutDate: String
    let merchantOfRecord: String
    let sellerName: String
    let foreignGuests: LioHotelForeignGuestVerification

    var id: String { orderID }

    /// Full-screen big-text driver card strictly omitting confirmation secrets, room numbers, and PII (R12).
    var driverShowCardContent: LioShowCardContent {
        LioDriverSignSanitizer.content(
            nameZH: hotelNameZH,
            nameEN: hotelNameEN,
            addressZH: addressZH,
            requestZH: LioStayHotel.driverRequestZH
        ) ?? .noFace
    }

    func sellerDisclosure(_ language: LioLanguage) -> String {
        language.text(
            "Merchant of Record: \(merchantOfRecord) · Seller: \(sellerName)",
            "实际收款方（MoR）：\(merchantOfRecord) · 卖家：\(sellerName)"
        )
    }

    var isPrivacySafe: Bool {
        let fields = [hotelNameZH, hotelNameEN, addressZH, addressEN, confirmationCode, merchantOfRecord, sellerName]
        return fields.compactMap { $0 }.allSatisfy { !LioWalletPIIGuard.containsForbiddenPII(in: $0) }
    }
}

// MARK: - 3. Airport Pickup Sign Card

struct LioWalletPickupCard: Identifiable, Equatable, Sendable {
    let orderID: String
    let status: LioCommerceOrderStatus
    let signNameZH: String
    let signNameEN: String
    let flightNumber: String
    let arrivalDate: String
    let arrivalLocalTime: String
    let crossesMidnight: Bool
    let freeWaitMinutes: Int
    let nonCNContactMethod: String
    let nonCNContactDetail: String
    let support24x7EN: String

    var id: String { orderID }

    var driverSignShowCardContent: LioShowCardContent {
        LioShowCardContent(
            leadZH: "接机举牌 · 航班 \(flightNumber)",
            mainZH: signNameZH,
            detailsZH: ["抵达：\(arrivalDate) \(arrivalLocalTime)", "免费等待 \(max(0, freeWaitMinutes)) 分钟"],
            english: [signNameEN, "Flight \(flightNumber) · \(arrivalDate) \(arrivalLocalTime)"],
            noteZH: "无需 +86 手机号联系：\(nonCNContactMethod)",
            noteEN: "No +86 phone required · 24/7 EN support: \(support24x7EN)",
            presentation: .driver
        )
    }

    func noLocalPhoneSummary(_ language: LioLanguage) -> String {
        language.text(
            "Contact without +86: \(nonCNContactMethod) (\(nonCNContactDetail))",
            "无需 +86 联系承运方：\(nonCNContactMethod)（\(nonCNContactDetail)）"
        )
    }

    var isPrivacySafe: Bool {
        let fields = [signNameZH, signNameEN, flightNumber, nonCNContactMethod, nonCNContactDetail, support24x7EN]
        return fields.allSatisfy { !LioWalletPIIGuard.containsForbiddenPII(in: $0) }
    }
}

// MARK: - 4. SF Express Luggage Waybill

struct LioWalletLuggageWaybill: Identifiable, Equatable, Sendable {
    let orderID: String
    let status: LioCommerceOrderStatus
    let waybillNumber: String
    let carrierName: String
    let originLabel: String
    let destinationLabel: String
    let pickupWindowLabel: String
    let promisedDeliveryLabel: String
    let promisedDeliveryAt: Date?
    let hotelCheckoutAt: Date?
    let handoverNote: String

    var id: String { orderID }

    /// Hard guard mirroring Wave C3a `sf_express.py`: promised delivery must be strictly before checkout.
    var isDeliveryBeforeCheckoutVerified: Bool {
        guard let promised = promisedDeliveryAt, let checkout = hotelCheckoutAt else {
            return false
        }
        return promised < checkout
    }

    /// Strict zero-PII and zero-room-number check for SF Express waybills.
    var isPrivacySafe: Bool {
        let fields = [waybillNumber, carrierName, originLabel, destinationLabel, pickupWindowLabel, promisedDeliveryLabel, handoverNote]
        return fields.allSatisfy {
            !LioWalletPIIGuard.containsForbiddenPII(in: $0, forbidRoomNumber: true)
        }
    }
}

// MARK: - 5. 6-Digit Direct Partner Merchant Code

struct LioWalletMerchantVoucher: Identifiable, Equatable, Sendable {
    enum PaymentMode: String, Codable, Sendable {
        case payAtVenue
        case depositPaid
        case prepaid

        func label(_ language: LioLanguage) -> String {
            switch self {
            case .payAtVenue: language.text("Pay at venue", "到店付")
            case .depositPaid: language.text("Deposit paid", "已付订金")
            case .prepaid: language.text("Prepaid", "已预付")
            }
        }
    }

    let orderID: String
    let status: LioCommerceOrderStatus
    let merchantNameZH: String
    let merchantNameEN: String?
    let sixDigitCode: String
    let paymentMode: PaymentMode
    let hasRedemptionRefundConflict: Bool
    let redemptionNote: String?
    let expiresAt: Date?

    var id: String { orderID }

    init?(
        orderID: String,
        status: LioCommerceOrderStatus,
        merchantNameZH: String,
        merchantNameEN: String? = nil,
        sixDigitCode: String,
        paymentMode: PaymentMode,
        hasRedemptionRefundConflict: Bool = false,
        redemptionNote: String? = nil,
        expiresAt: Date? = nil
    ) {
        guard Self.isValidSixDigitCode(sixDigitCode) else { return nil }
        self.orderID = orderID
        self.status = status
        self.merchantNameZH = merchantNameZH
        self.merchantNameEN = merchantNameEN
        self.sixDigitCode = sixDigitCode
        self.paymentMode = paymentMode
        self.hasRedemptionRefundConflict = hasRedemptionRefundConflict
        self.redemptionNote = redemptionNote
        self.expiresAt = expiresAt
    }

    static func isValidSixDigitCode(_ raw: String) -> Bool {
        raw.count == 6 && raw.unicodeScalars.allSatisfy { $0.isASCII && $0.value >= 0x30 && $0.value <= 0x39 }
    }

    var formattedCode: String {
        let prefix = sixDigitCode.prefix(3)
        let suffix = sixDigitCode.suffix(3)
        return "\(prefix) \(suffix)"
    }

    var isPrivacySafe: Bool {
        let fields = [merchantNameZH, merchantNameEN, redemptionNote].compactMap { $0 }
        return fields.allSatisfy { !LioWalletPIIGuard.containsForbiddenPII(in: $0) }
    }
}

// MARK: - 6. Receipt & Independent After-Sales / Refund Record

struct LioWalletReceiptRecord: Identifiable, Equatable, Sendable {
    let orderID: String
    let supplierOrderID: String?
    let clientRequestID: String
    let categoryLabel: String
    let title: String
    let status: LioCommerceOrderStatus
    let grossAmountMinor: Int
    let currency: String
    let merchantOfRecord: String
    let sellerName: String
    let legalEntity: String
    let issuedAt: Date
    let refundedAmountMinor: Int
    let refundStatusNote: String?

    var id: String { orderID }

    var blocksRepurchase: Bool { status.blocksRepurchase }
    var requiresUnknownHoldBanner: Bool { status.isUnknown }
    var allowsRefundLookupWithoutSubscription: Bool { status.allowsAfterSalesLookup }

    var formattedGrossAmount: String {
        Self.formatMoney(minor: grossAmountMinor, currency: currency)
    }

    var formattedRefundedAmount: String {
        Self.formatMoney(minor: refundedAmountMinor, currency: currency)
    }

    var isPrivacySafe: Bool {
        let fields = [orderID, supplierOrderID, clientRequestID, categoryLabel, title, merchantOfRecord, sellerName, legalEntity, refundStatusNote].compactMap { $0 }
        return fields.allSatisfy { !LioWalletPIIGuard.containsForbiddenPII(in: $0) }
    }

    static let zeroDecimalCurrencies: Set<String> = [
        "BIF", "CLP", "DJF", "GNF", "JPY", "KMF", "KRW", "MGA",
        "PYG", "RWF", "UGX", "VND", "VUV", "XAF", "XOF", "XPF",
    ]
    static let threeDecimalCurrencies: Set<String> = [
        "BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND",
    ]

    static func formatMoney(minor: Int, currency: String) -> String {
        let code = currency.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        let sign = minor < 0 ? "-" : ""
        let absMinor = abs(minor)
        if zeroDecimalCurrencies.contains(code) {
            return "\(sign)\(code) \(absMinor)"
        }
        if threeDecimalCurrencies.contains(code) {
            let whole = absMinor / 1000
            let mils = absMinor % 1000
            return String(format: "%@%@ %lld.%03lld", sign, code, Int64(whole), Int64(mils))
        }
        let whole = absMinor / 100
        let cents = absMinor % 100
        return String(format: "%@%@ %lld.%02lld", sign, code, Int64(whole), Int64(cents))
    }
}

// MARK: - Wallet Snapshot & Environment

/// Container for real fulfillment records shown in `Me → Travel Wallet & Orders`.
/// Defaults to `.empty`; never populated with fabricated production orders.
struct LioTravelWalletSnapshot: Equatable, Sendable {
    var esims: [LioWalletESIMVoucher]
    var hotels: [LioWalletHotelConfirmation]
    var pickups: [LioWalletPickupCard]
    var waybills: [LioWalletLuggageWaybill]
    var merchantVouchers: [LioWalletMerchantVoucher]
    var receipts: [LioWalletReceiptRecord]

    static let empty = LioTravelWalletSnapshot()

    init(
        esims: [LioWalletESIMVoucher] = [],
        hotels: [LioWalletHotelConfirmation] = [],
        pickups: [LioWalletPickupCard] = [],
        waybills: [LioWalletLuggageWaybill] = [],
        merchantVouchers: [LioWalletMerchantVoucher] = [],
        receipts: [LioWalletReceiptRecord] = []
    ) {
        self.esims = esims
        self.hotels = hotels
        self.pickups = pickups
        self.waybills = waybills
        self.merchantVouchers = merchantVouchers
        self.receipts = receipts
    }

    var totalItemCount: Int {
        esims.count + hotels.count + pickups.count + waybills.count + merchantVouchers.count + receipts.count
    }

    var isEmpty: Bool {
        totalItemCount == 0
    }

    var unknownReceipts: [LioWalletReceiptRecord] {
        receipts.filter(\.requiresUnknownHoldBanner)
    }

    var hasAnyUnknownStatus: Bool {
        esims.contains { $0.status.isUnknown }
            || hotels.contains { $0.status.isUnknown }
            || pickups.contains { $0.status.isUnknown }
            || waybills.contains { $0.status.isUnknown }
            || merchantVouchers.contains { $0.status.isUnknown }
            || receipts.contains { $0.status.isUnknown }
    }

    var hasSubscriptionIndependentAfterSales: Bool {
        receipts.allSatisfy(\.allowsRefundLookupWithoutSubscription)
            && LioTravelWalletAccessPolicy.canTrackRefunds(subscriptionActive: false)
            && LioTravelWalletAccessPolicy.canViewOrders(subscriptionActive: false)
    }

    func auditContainsNoPII() -> Bool {
        esims.allSatisfy(\.isPrivacySafe)
            && hotels.allSatisfy(\.isPrivacySafe)
            && pickups.allSatisfy(\.isPrivacySafe)
            && waybills.allSatisfy(\.isPrivacySafe)
            && merchantVouchers.allSatisfy(\.isPrivacySafe)
            && receipts.allSatisfy(\.isPrivacySafe)
    }
}

private struct LioTravelWalletSnapshotKey: EnvironmentKey {
    static let defaultValue: LioTravelWalletSnapshot = .empty
}

private struct LioTravelWalletSubscriptionActiveKey: EnvironmentKey {
    static let defaultValue: Bool = false
}

extension EnvironmentValues {
    /// Host-provided real Travel Wallet records. Defaults to `.empty` (never shows fake orders).
    var lioTravelWalletSnapshot: LioTravelWalletSnapshot {
        get { self[LioTravelWalletSnapshotKey.self] }
        set { self[LioTravelWalletSnapshotKey.self] = newValue }
    }

    /// Informational only: Travel Wallet lookup and refund tracking stay enabled even when `false`.
    var lioTravelWalletSubscriptionActive: Bool {
        get { self[LioTravelWalletSubscriptionActiveKey.self] }
        set { self[LioTravelWalletSubscriptionActiveKey.self] = newValue }
    }
}
