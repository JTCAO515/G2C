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
        case .quoted:
            language.pick(en: "Quoted", zh: "已报价", fr: "Tarifé", ja: "見積済み", ru: "Рассчитано", es: "Cotizado", ko: "견적 완료", de: "Angeboten")
        case .paymentPending:
            language.pick(en: "Payment pending", zh: "支付处理中", fr: "Paiement en cours", ja: "決済処理中", ru: "Оплата в обработке", es: "Pago pendiente", ko: "결제 처리 중", de: "Zahlung ausstehend")
        case .paid:
            language.pick(en: "Paid (awaiting booking)", zh: "已支付（待供应商确认）", fr: "Payé (confirmation en attente)", ja: "支払済み（手配待ち）", ru: "Оплачено (ожидание брони)", es: "Pagado (esperando confirmación)", ko: "결제 완료 (예약 확정 대기)", de: "Bezahlt (Buchung ausstehend)")
        case .booking:
            language.pick(en: "Confirming booking", zh: "正在向供应商下单", fr: "Confirmation en cours", ja: "手配確認中", ru: "Подтверждение брони", es: "Confirmando reserva", ko: "예약 확정 중", de: "Buchung wird bestätigt")
        case .confirmed:
            language.pick(en: "Confirmed", zh: "已确认", fr: "Confirmé", ja: "確定済み", ru: "Подтверждено", es: "Confirmado", ko: "확정됨", de: "Bestätigt")
        case .unknown:
            language.pick(en: "Verifying booking", zh: "确认预订中", fr: "Vérification en cours", ja: "予約確認中", ru: "Проверка бронирования", es: "Verificando reserva", ko: "예약 확인 중", de: "Buchung wird geprüft")
        case .failed:
            language.pick(en: "Failed", zh: "未成功", fr: "Échoué", ja: "失敗", ru: "Не удалось", es: "Fallido", ko: "실패", de: "Fehlgeschlagen")
        case .refunding:
            language.pick(en: "Refunding", zh: "退款中", fr: "Remboursement en cours", ja: "返金処理中", ru: "Возврат в обработке", es: "Reembolsando", ko: "환불 진행 중", de: "Erstattung läuft")
        case .refunded:
            language.pick(en: "Refunded", zh: "已退款", fr: "Remboursé", ja: "返金済み", ru: "Возвращено", es: "Reembolsado", ko: "환불 완료", de: "Erstattet")
        case .partiallyRefunded:
            language.pick(en: "Partially refunded", zh: "部分退款", fr: "Partiellement remboursé", ja: "一部返金済み", ru: "Частичный возврат", es: "Reembolsado parcialmente", ko: "부분 환불", de: "Teilweise erstattet")
        }
    }

    static func unknownHoldMessage(_ language: LioLanguage) -> String {
        language.pick(
            en: "Payment received. Verifying your booking — please do not purchase again.",
            zh: "已收到支付结果，正在等待供应商确认，请勿重复购买。",
            fr: "Paiement reçu. Vérification de la réservation en cours — ne rachetez pas.",
            ja: "決済を受領しました。予約を確認中ですので重複購入しないでください。",
            ru: "Оплата получена. Идёт проверка бронирования — пожалуйста, не покупайте повторно.",
            es: "Pago recibido. Verificando tu reserva; por favor, no compres de nuevo.",
            ko: "결제가 접수되었습니다. 예약을 확인 중이니 중복 결제하지 마세요.",
            de: "Zahlung eingegangen. Buchung wird geprüft – bitte nicht erneut kaufen."
        )
    }

    static func paidNotConfirmedNote(_ language: LioLanguage) -> String {
        language.pick(
            en: "Payment is complete, but the supplier has not confirmed this booking yet.",
            zh: "已完成支付，但供应商尚未最终确认出单。",
            fr: "Le paiement est effectué, mais le fournisseur n'a pas encore confirmé cette réservation.",
            ja: "決済は完了していますが、提携先からの最終予約確定待ちです。",
            ru: "Оплата завершена, но поставщик ещё не подтвердил это бронирование.",
            es: "El pago está completo, pero el proveedor aún no ha confirmado la reserva.",
            ko: "결제는 완료되었으나 공급사가 아직 예약을 최종 확정하지 않았습니다.",
            de: "Die Zahlung ist abgeschlossen, aber der Anbieter hat die Buchung noch nicht bestätigt."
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
        language.pick(
            en: "Your orders, vouchers, receipts, and refund tracking remain available even if you cancel your membership.",
            zh: "查单、履约凭证、收据与退款追踪不依赖会员订阅，退订后仍 100% 持续可用。",
            fr: "Vos commandes, bons, reçus et suivis de remboursement restent accessibles même si vous annulez votre abonnement.",
            ja: "注文履歴・バウチャー・領収書・返金状況はメンバーシップ解約後も引き続き利用できます。",
            ru: "Ваши заказы, ваучеры, квитанции и отслеживание возвратов остаются доступными даже после отмены подписки.",
            es: "Tus pedidos, vales, comprobantes y seguimiento de reembolsos siguen disponibles aunque canceles tu suscripción.",
            ko: "주문 내역, 바우처, 영수증 및 환불 추적은 멤버십을 해지해도 계속 이용할 수 있습니다.",
            de: "Deine Bestellungen, Gutscheine, Belege und Erstattungsstatus bleiben auch nach einer Kündigung der Mitgliedschaft verfügbar."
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
        language.pick(
            en: "Travel Wallet & Orders",
            zh: "旅行卡包与订单",
            fr: "Portefeuille voyage et commandes",
            ja: "トラベルウォレット・注文",
            ru: "Кошелёк поездок и заказы",
            es: "Cartera de viaje y pedidos",
            ko: "트래블 월렛 및 주문",
            de: "Reise-Wallet & Bestellungen"
        )
    }

    static func entrySubtitle(_ language: LioLanguage) -> String {
        language.pick(
            en: "eSIM, hotel, pickup, luggage, codes & refunds",
            zh: "上网卡、酒店、接机、行李、核销码与退款",
            fr: "eSIM, hôtel, transfert, bagages, codes et remboursements",
            ja: "eSIM・ホテル・送迎・荷物・コード・返金",
            ru: "eSIM, отель, трансфер, багаж, коды и возвраты",
            es: "eSIM, hotel, traslado, equipaje, códigos y reembolsos",
            ko: "eSIM, 호텔, 픽업, 수하물, 코드 및 환불",
            de: "eSIM, Hotel, Transfer, Gepäck, Codes & Erstattungen"
        )
    }

    static func emptyTitle(_ language: LioLanguage) -> String {
        language.pick(
            en: "No real orders yet",
            zh: "暂无真实订单",
            fr: "Aucune commande réelle pour l'instant",
            ja: "注文履歴はまだありません",
            ru: "Реальных заказов пока нет",
            es: "Aún no hay pedidos reales",
            ko: "아직 실제 주문이 없습니다",
            de: "Noch keine echten Bestellungen"
        )
    }

    static func emptyBody(_ language: LioLanguage) -> String {
        language.pick(
            en: "Confirmed eSIMs, hotel driver cards, pickup signs, SF Express waybills, merchant codes, and receipts will appear here after you book.",
            zh: "下单后，你的 eSIM 安装卡、酒店确认单、接机举牌卡、顺丰行李运单、6 位核销码与收据退款记录会统一保存在这里。",
            fr: "Vos eSIM confirmées, cartes chauffeur d'hôtel, pancartes de prise en charge, bordereaux SF Express, codes commerçants et reçus apparaîtront ici après réservation.",
            ja: "予約後、確定した eSIM、ホテル送迎カード、お迎えボード、SF Express 伝票、店舗コード、領収書がここにまとまります。",
            ru: "После бронирования здесь появятся eSIM, карточки отеля для водителя, таблички встречи, накладные SF Express, коды и квитанции.",
            es: "Tras reservar, aquí aparecerán tus eSIM, tarjetas de hotel para conductor, carteles de recogida, guías SF Express, códigos y comprobantes.",
            ko: "예약 후 확정된 eSIM, 호텔 기사님 카드, 픽업 피켓, SF Express 운송장, 가맹점 코드 및 영수증이 여기에 표시됩니다.",
            de: "Nach einer Buchung erscheinen hier deine bestätigten eSIMs, Hotel-Fahrerkarten, Abholschilder, SF-Express-Frachtbriefe, Händlercodes und Belege."
        )
    }

    static func sfPrivacyNotice(_ language: LioLanguage) -> String {
        language.pick(
            en: "Privacy note: waybills never include hotel room numbers or passport PII.",
            zh: "安全提示：顺丰行李运单不含房号或护照等个人敏感信息（PII）。",
            fr: "Confidentialité : les bordereaux n'incluent jamais de numéro de chambre ni de données de passeport.",
            ja: "プライバシー保護：荷物伝票には客室番号やパスポート情報は一切含まれません。",
            ru: "Конфиденциальность: накладные никогда не содержат номер комнаты или данные паспорта.",
            es: "Privacidad: las guías nunca incluyen número de habitación ni datos del pasaporte.",
            ko: "개인정보 보호: 운송장에는 호텔 객실 번호나 여권 정보가 포함되지 않습니다.",
            de: "Datenschutz: Frachtbriefe enthalten niemals Hotelzimmernummern oder Reisepassdaten."
        )
    }

    static func redemptionConflictNotice(_ language: LioLanguage) -> String {
        language.pick(
            en: "Redemption and refund are in conflict. The issuer's final status governs; commission settlement is frozen.",
            zh: "核销与退款状态存在冲突，以发行方最终状态为准，对应佣金结算已冻结。",
            fr: "Conflit entre utilisation et remboursement. Le statut final de l'émetteur prévaut ; le règlement de commission est gelé.",
            ja: "利用済みと返金の状態が競合しています。発行元の最終ステータスが優先され、手数料精算は一時停止されます。",
            ru: "Конфликт между погашением и возвратом. Приоритет у финального статуса эмитента; расчёт комиссии заморожен.",
            es: "Hay un conflicto entre canje y reembolso. Prevalece el estado final del emisor; la liquidación de comisión está congelada.",
            ko: "사용 처리와 환불 상태가 충돌합니다. 발급사의 최종 상태가 우선하며 수수료 정산이 보류됩니다.",
            de: "Konflikt zwischen Einlösung und Erstattung. Der endgültige Status des Ausstellers gilt; die Provisionsabrechnung ist pausiert."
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
        language.pick(
            en: "Merchant of Record: \(merchantOfRecord) · Seller: \(sellerName)",
            zh: "实际收款方（MoR）：\(merchantOfRecord) · 卖家：\(sellerName)",
            fr: "Commerçant officiel (MoR) : \(merchantOfRecord) · Vendeur : \(sellerName)",
            ja: "決済事業者（MoR）：\(merchantOfRecord)・販売者：\(sellerName)",
            ru: "Получатель платежа (MoR): \(merchantOfRecord) · Продавец: \(sellerName)",
            es: "Comercio registrado (MoR): \(merchantOfRecord) · Vendedor: \(sellerName)",
            ko: "결제 주체(MoR): \(merchantOfRecord) · 판매자: \(sellerName)",
            de: "Zahlungsempfänger (MoR): \(merchantOfRecord) · Anbieter: \(sellerName)"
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
        language.pick(
            en: "Contact without +86: \(nonCNContactMethod) (\(nonCNContactDetail))",
            zh: "无需 +86 联系承运方：\(nonCNContactMethod)（\(nonCNContactDetail)）",
            fr: "Contact sans +86 : \(nonCNContactMethod) (\(nonCNContactDetail))",
            ja: "+86 番号不要の連絡手段：\(nonCNContactMethod)（\(nonCNContactDetail)）",
            ru: "Связь без номера +86: \(nonCNContactMethod) (\(nonCNContactDetail))",
            es: "Contacto sin +86: \(nonCNContactMethod) (\(nonCNContactDetail))",
            ko: "+86 번호 없이 연락: \(nonCNContactMethod) (\(nonCNContactDetail))",
            de: "Kontakt ohne +86: \(nonCNContactMethod) (\(nonCNContactDetail))"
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
            case .payAtVenue:
                language.pick(en: "Pay at venue", zh: "到店付", fr: "Sur place", ja: "現地払い", ru: "Оплата на месте", es: "Pago en el local", ko: "현장 결제", de: "Vor Ort zahlen")
            case .depositPaid:
                language.pick(en: "Deposit paid", zh: "已付订金", fr: "Acompte payé", ja: "デポジット支払済み", ru: "Депозит оплачен", es: "Depósito pagado", ko: "예약금 결제 완료", de: "Anzahlung geleistet")
            case .prepaid:
                language.pick(en: "Prepaid", zh: "已预付", fr: "Prépayé", ja: "事前決済済み", ru: "Предоплачено", es: "Prepagado", ko: "선결제 완료", de: "Vorausbezahlt")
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
