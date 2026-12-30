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
        guard !LioAppStoreReleaseFeature.isAppStoreRelease(info: info) else {
            return false
        }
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
            language.pick(
                en: "Foreign Guests: Verified (\(source), \(date))",
                zh: "外宾接待：已确认（\(source)，\(date)）",
                fr: "Clients étrangers : vérifié (\(source), \(date))",
                ja: "外国人宿泊：確認済み（\(source)、\(date)）",
                ru: "Иностранные гости: подтверждено (\(source), \(date))",
                es: "Huéspedes extranjeros: verificado (\(source), \(date))",
                ko: "외국인 투숙: 확인됨 (\(source), \(date))",
                de: "Ausländische Gäste: bestätigt (\(source), \(date))"
            )
        case .unknown:
            language.pick(
                en: "Foreign Guests: Unconfirmed",
                zh: "外宾接待：待确认",
                fr: "Clients étrangers : non confirmé",
                ja: "外国人宿泊：未確認",
                ru: "Иностранные гости: не подтверждено",
                es: "Huéspedes extranjeros: sin confirmar",
                ko: "외국인 투숙: 미확인",
                de: "Ausländische Gäste: unbestätigt"
            )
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
        language.pick(
            en: "Merchant of Record: \(merchantOfRecord) · Seller: \(sellerName). Physical travel booking processed by the supplier payment container (App Store 3.1.3(e)), strictly separate from Apple IAP subscriptions.",
            zh: "实际收款方（MoR）：\(merchantOfRecord) · 卖家：\(sellerName)。本笔为线下住宿服务，通过供应商托管支付容器结算（App Store 3.1.3(e)），与 Apple IAP 订阅严格隔离。",
            fr: "Commerçant officiel (MoR) : \(merchantOfRecord) · Vendeur : \(sellerName). Réservation de voyage physique traitée par le module de paiement du fournisseur (App Store 3.1.3(e)), distincte des abonnements Apple IAP.",
            ja: "決済事業者（MoR）：\(merchantOfRecord)・販売者：\(sellerName)。本予約は現地宿泊サービスとして提携事業者の決済画面で処理され（App Store 3.1.3(e)）、Apple IAP サブスクリプションとは分離されています。",
            ru: "Получатель платежа (MoR): \(merchantOfRecord) · Продавец: \(sellerName). Физическая туристическая услуга оплачивается через платёжный модуль поставщика (App Store 3.1.3(e)), отдельно от подписок Apple IAP.",
            es: "Comercio registrado (MoR): \(merchantOfRecord) · Vendedor: \(sellerName). Reserva física de viaje procesada en el contenedor de pago del proveedor (App Store 3.1.3(e)), separada de las suscripciones Apple IAP.",
            ko: "결제 주체(MoR): \(merchantOfRecord) · 판매자: \(sellerName). 오프라인 숙박 예약으로 공급사 결제 컨테이너를 통해 처리되며(App Store 3.1.3(e)), Apple IAP 구독과 엄격히 분리됩니다.",
            de: "Zahlungsempfänger (MoR): \(merchantOfRecord) · Anbieter: \(sellerName). Physische Reisebuchung über den Zahlungscontainer des Anbieters (App Store 3.1.3(e)), strikt getrennt von Apple-IAP-Abos."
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
            .navigationTitle(language.pick(
                en: "Supplier checkout",
                zh: "站内预占结账",
                fr: "Paiement fournisseur",
                ja: "提携先チェックアウト",
                ru: "Оформление у поставщика",
                es: "Pago con proveedor",
                ko: "공급사 결제",
                de: "Anbieter-Checkout"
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
                    )) { dismiss() }
                        .frame(minHeight: 44)
                        .accessibilityIdentifier("lio.hotel-l2.close")
                }
            }
        }
        .accessibilityIdentifier("lio.hotel-l2.sheet")
    }

    private func localizedStayLine(checkIn: String, checkOut: String, nights: Int, guests: Int) -> String {
        switch language {
        case .english:
            "\(checkIn) → \(checkOut) · \(nights) \(nights == 1 ? "night" : "nights") · \(guests) \(guests == 1 ? "guest" : "guests")"
        case .chinese:
            "\(checkIn) → \(checkOut) · \(nights) 晚 · \(guests) 位"
        case .french:
            "\(checkIn) → \(checkOut) · \(nights) \(nights <= 1 ? "nuit" : "nuits") · \(guests) \(guests <= 1 ? "voyageur" : "voyageurs")"
        case .japanese:
            "\(checkIn) → \(checkOut) · \(nights)泊 · \(guests)名"
        case .russian: {
            let nWord = switch LioPluralCategory.integer(nights, for: .russian) {
            case .one: "ночь"
            case .few: "ночи"
            default: "ночей"
            }
            let gWord = switch LioPluralCategory.integer(guests, for: .russian) {
            case .one: "гость"
            case .few: "гостя"
            default: "гостей"
            }
            return "\(checkIn) → \(checkOut) · \(nights) \(nWord) · \(guests) \(gWord)"
        }()
        case .spanish:
            "\(checkIn) → \(checkOut) · \(nights) \(nights == 1 ? "noche" : "noches") · \(guests) \(guests == 1 ? "huésped" : "huéspedes")"
        case .korean:
            "\(checkIn) → \(checkOut) · \(nights)박 · \(guests)명"
        case .german:
            "\(checkIn) → \(checkOut) · \(nights) \(nights == 1 ? "Nacht" : "Nächte") · \(guests) \(guests == 1 ? "Gast" : "Gäste")"
        }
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
            Text(localizedStayLine(
                checkIn: state.quote.checkIn,
                checkOut: state.quote.checkOut,
                nights: state.quote.nights,
                guests: state.quote.guests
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
        let timerText = LioHotelL2Quote.formattedCountdown(seconds: remainingSeconds)
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack {
                Text(language.pick(
                    en: "Total price breakdown",
                    zh: "含税总价明细",
                    fr: "Détail du prix total",
                    ja: "税込合計の内訳",
                    ru: "Детализация итоговой цены",
                    es: "Desglose del precio total",
                    ko: "세금 포함 총액 내역",
                    de: "Gesamtpreis-Übersicht"
                ))
                .font(.headline)
                Spacer()
                Text(
                    expired
                        ? language.pick(
                            en: "Quote expired",
                            zh: "报价已过期",
                            fr: "Devis expiré",
                            ja: "見積期限切れ",
                            ru: "Цена истекла",
                            es: "Tarifa caducada",
                            ko: "견적 만료",
                            de: "Angebot abgelaufen"
                        )
                        : language.pick(
                            en: "Valid \(timerText)",
                            zh: "有效期 \(timerText)",
                            fr: "Valide \(timerText)",
                            ja: "有効 \(timerText)",
                            ru: "Действует \(timerText)",
                            es: "Válido \(timerText)",
                            ko: "유효 \(timerText)",
                            de: "Gültig \(timerText)"
                        )
                )
                .font(.caption.weight(.semibold).monospacedDigit())
                .foregroundStyle(expired ? LioTheme.vermilion : LioTheme.jade)
                .padding(.horizontal, 8)
                .padding(.vertical, 3)
                .background(LioTheme.surfaceSunken, in: Capsule())
                .accessibilityIdentifier("lio.hotel-l2.quote-timer")
            }
            priceRow(
                language.pick(
                    en: "Room subtotal",
                    zh: "房费小计",
                    fr: "Sous-total chambre",
                    ja: "客室小計",
                    ru: "Стоимость номера",
                    es: "Subtotal habitación",
                    ko: "객실 요금",
                    de: "Zimmerpreis"
                ),
                state.quote.formattedMoney(state.quote.baseAmountMinor)
            )
            priceRow(
                language.pick(
                    en: "Mandatory taxes & fees",
                    zh: "必缴税费",
                    fr: "Taxes et frais obligatoires",
                    ja: "必須の税金・手数料",
                    ru: "Обязательные налоги и сборы",
                    es: "Impuestos y tasas obligatorias",
                    ko: "필수 세금 및 수수료",
                    de: "Pflichtsteuern & Gebühren"
                ),
                state.quote.formattedMoney(state.quote.taxesAndFeesMinor)
            )
            Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth)
            HStack {
                Text(language.pick(
                    en: "Total (incl. taxes)",
                    zh: "含税总价",
                    fr: "Total (taxes incluses)",
                    ja: "合計（税込）",
                    ru: "Итого (с налогами)",
                    es: "Total (impuestos incl.)",
                    ko: "총액 (세금 포함)",
                    de: "Gesamt (inkl. Steuern)"
                ))
                .font(.subheadline.weight(.bold))
                Spacer()
                Text(verbatim: state.quote.formattedMoney(state.quote.totalInclTaxesMinor))
                    .font(.subheadline.weight(.bold).monospacedDigit())
            }
            if state.quote.extraAtPropertyMinor > 0 {
                priceRow(
                    language.pick(
                        en: "Pay at property (extra)",
                        zh: "到店另付项",
                        fr: "À régler sur place (en sus)",
                        ja: "現地払い（別途）",
                        ru: "Оплата на месте (доп.)",
                        es: "Pago en el alojamiento (extra)",
                        ko: "현장 추가 결제",
                        de: "Vor Ort zahlbar (extra)"
                    ),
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
            Label(
                language.pick(
                    en: "Seller & Merchant of Record",
                    zh: "实际卖家与收款方",
                    fr: "Vendeur et commerçant officiel",
                    ja: "販売者・決済事業者",
                    ru: "Продавец и получатель платежа",
                    es: "Vendedor y comercio registrado",
                    ko: "판매자 및 결제 주체",
                    de: "Anbieter & Zahlungsempfänger"
                ),
                systemImage: "building.columns"
            )
            .font(.subheadline.weight(.semibold))
            Text(verbatim: state.quote.morDisclosure(language))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            Text(language.pick(
                en: "Go2China does not collect raw payment card numbers or passport numbers in this screen.",
                zh: "Go2China 不在此界面收集银行卡号、CVV 或护照号。",
                fr: "Go2China ne collecte ni numéro de carte bancaire ni numéro de passeport sur cet écran.",
                ja: "Go2China はこの画面でカード番号・CVV・パスポート番号を収集しません。",
                ru: "Go2China не собирает на этом экране номера банковских карт, CVV или паспортов.",
                es: "Go2China no recopila números de tarjeta, CVV ni pasaporte en esta pantalla.",
                ko: "Go2China는 이 화면에서 카드 번호, CVV 또는 여권 번호를 수집하지 않습니다.",
                de: "Go2China erfasst auf diesem Bildschirm weder Kartennummern, CVV noch Passnummern."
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
            Label(
                language.pick(
                    en: "Cancellation policy",
                    zh: "退改摘要",
                    fr: "Politique d'annulation",
                    ja: "キャンセル規定",
                    ru: "Условия отмены",
                    es: "Política de cancelación",
                    ko: "취소 규정",
                    de: "Stornierungsbedingungen"
                ),
                systemImage: "arrow.uturn.backward.circle"
            )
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
                language.pick(
                    en: "Late / cross-midnight arrival note",
                    zh: "跨午夜 / 晚到留房备注",
                    fr: "Note d'arrivée tardive / après minuit",
                    ja: "深夜・日付またぎ到着メモ",
                    ru: "Примечание о позднем заезде",
                    es: "Nota de llegada tardía / tras medianoche",
                    ko: "심야 / 자정 이후 도착 메모",
                    de: "Hinweis für späte Anreise / nach Mitternacht"
                ),
                systemImage: "moon.stars"
            )
            .font(.subheadline.weight(.semibold))
            .foregroundStyle(LioTheme.gold)
            TextField(
                language.pick(
                    en: "e.g. Flight lands 23:40, arriving ~01:00",
                    zh: "例如：航班 23:40 落地，预计 01:00 到店",
                    fr: "ex. Vol à 23h40, arrivée vers 01h00",
                    ja: "例：23:40着便、ホテル到着 01:00頃",
                    ru: "напр. Рейс в 23:40, заезд около 01:00",
                    es: "ej. Vuelo aterriza 23:40, llegada ~01:00",
                    ko: "예: 항공편 23:40 도착, 호텔 ~01:00 도착 예정",
                    de: "z. B. Flug landet 23:40, Ankunft ca. 01:00"
                ),
                text: $state.lateArrivalNote,
                axis: .vertical
            )
            .lineLimit(2...4)
            .padding(LioTheme.Spacing.xs)
            .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
            .accessibilityIdentifier("lio.hotel-l2.late-arrival-note")
            if !state.hasSafeLateArrivalNote {
                Text(language.pick(
                    en: "Enter a late-arrival note without passport numbers or card details.",
                    zh: "请填写晚到说明，且不要输入护照号或卡号。",
                    fr: "Saisissez une note d'arrivée tardive sans numéro de passeport ni de carte.",
                    ja: "パスポート番号やカード情報を含めずに深夜到着メモを入力してください。",
                    ru: "Укажите примечание о позднем заезде без номера паспорта и данных карты.",
                    es: "Escribe una nota de llegada tardía sin pasaporte ni datos de tarjeta.",
                    ko: "여권 번호나 카드 정보를 제외하고 심야 도착 메모를 입력하세요.",
                    de: "Gib einen Hinweis zur späten Anreise ohne Passnummer oder Kartendaten ein."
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
                            else if resolved == .failed {
                                state.markFailed(language.pick(
                                    en: "Booking was not confirmed by supplier.",
                                    zh: "供应商未确认该笔预订。",
                                    fr: "La réservation n'a pas été confirmée par le fournisseur.",
                                    ja: "提携先により予約が確定されませんでした。",
                                    ru: "Поставщик не подтвердил бронирование.",
                                    es: "El proveedor no confirmó la reserva.",
                                    ko: "공급사가 예약을 확정하지 않았습니다.",
                                    de: "Die Buchung wurde vom Anbieter nicht bestätigt."
                                ))
                            }
                        }
                        isWorking = false
                    }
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
                    ? language.pick(
                        en: "Simulated booking confirmed (Preview).",
                        zh: "模拟确认预订完成（演示 · 不扣款）。",
                        fr: "Réservation simulée confirmée (Aperçu).",
                        ja: "デモ予約が確定しました（プレビュー）。",
                        ru: "Тестовое бронирование подтверждено (Предпросмотр).",
                        es: "Reserva simulada confirmada (Vista previa).",
                        ko: "시뮬레이션 예약 확정 완료 (미리보기).",
                        de: "Testbuchung bestätigt (Vorschau)."
                    )
                    : language.pick(
                        en: "Booking confirmed by supplier.",
                        zh: "供应商已确认预订。",
                        fr: "Réservation confirmée par le fournisseur.",
                        ja: "提携先により予約が確定しました。",
                        ru: "Бронирование подтверждено поставщиком.",
                        es: "Reserva confirmada por el proveedor.",
                        ko: "공급사가 예약을 확정했습니다.",
                        de: "Buchung vom Anbieter bestätigt."
                    ),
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
            Text(language.pick(
                en: "I confirm the seller (\(state.quote.merchantOfRecord)), total price incl. taxes, and cancellation policy above.",
                zh: "我已核对并确认实际收款方（\(state.quote.merchantOfRecord)）、含税总价与上述退改规则。",
                fr: "Je confirme le vendeur (\(state.quote.merchantOfRecord)), le prix total taxes comprises et les conditions d'annulation ci-dessus.",
                ja: "上記の決済事業者（\(state.quote.merchantOfRecord)）、税込合計額、キャンセル規定を確認し同意します。",
                ru: "Подтверждаю продавца (\(state.quote.merchantOfRecord)), итоговую цену с налогами и условия отмены выше.",
                es: "Confirmo el vendedor (\(state.quote.merchantOfRecord)), el precio total con impuestos y la política de cancelación.",
                ko: "위 결제 주체(\(state.quote.merchantOfRecord)), 세금 포함 총액 및 취소 규정을 확인했습니다.",
                de: "Ich bestätige den Anbieter (\(state.quote.merchantOfRecord)), den Gesamtpreis inkl. Steuern und die obigen Stornierungsbedingungen."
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
                    Label(
                        language.pick(
                            en: "Quote expired · Get new quote",
                            zh: "报价已过期，重新报价",
                            fr: "Devis expiré · Actualiser le tarif",
                            ja: "見積期限切れ・再見積もりを取得",
                            ru: "Цена истекла · Запросить новую",
                            es: "Tarifa caducada · Pedir nueva tarifa",
                            ko: "견적 만료 · 새 견적 받기",
                            de: "Angebot abgelaufen · Neues Angebot laden"
                        ),
                        systemImage: "arrow.clockwise"
                    )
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
            return language.pick(
                en: "Locked while verifying booking",
                zh: "确认中，已锁定防重复下单",
                fr: "Verrouillé pendant la vérification",
                ja: "予約確認中（重複注文防止のためロック）",
                ru: "Заблокировано на время проверки брони",
                es: "Bloqueado mientras se verifica la reserva",
                ko: "예약 확인 중 (중복 결제 방지 잠금)",
                de: "Während der Buchungsprüfung gesperrt"
            )
        }
        if state.orderStatus == .confirmed {
            return language.pick(
                en: "Booking confirmed",
                zh: "预订已确认",
                fr: "Réservation confirmée",
                ja: "予約確定済み",
                ru: "Бронирование подтверждено",
                es: "Reserva confirmada",
                ko: "예약 확정됨",
                de: "Buchung bestätigt"
            )
        }
        if state.orderStatus.blocksRepurchase {
            return language.pick(
                en: "Processing — do not resubmit",
                zh: "处理中，请勿重复提交",
                fr: "Traitement en cours — ne pas renvoyer",
                ja: "処理中・再送信しないでください",
                ru: "Обработка — не отправляйте повторно",
                es: "Procesando — no vuelvas a enviar",
                ko: "처리 중 · 중복 제출 금지",
                de: "Wird verarbeitet – nicht erneut senden"
            )
        }
        if state.orderStatus == .failed {
            return language.pick(
                en: "Request a new quote first",
                zh: "预占未成功，请先重新报价",
                fr: "Demandez d'abord un nouveau devis",
                ja: "先に再見積もりを取得してください",
                ru: "Сначала запросите новую цену",
                es: "Solicita primero una nueva tarifa",
                ko: "먼저 새 견적을 요청하세요",
                de: "Zuerst ein neues Angebot anfordern"
            )
        }
        if expired {
            return language.pick(
                en: "Quote expired",
                zh: "报价已过期，禁止提交",
                fr: "Devis expiré",
                ja: "見積期限切れ",
                ru: "Цена истекла",
                es: "Tarifa caducada",
                ko: "견적 만료됨",
                de: "Angebot abgelaufen"
            )
        }
        if !state.confirmedTerms {
            return language.pick(
                en: "Confirm terms above to continue",
                zh: "请先勾选确认卖家与退改规则",
                fr: "Confirmez les conditions ci-dessus",
                ja: "先に上記の条件を確認してください",
                ru: "Подтвердите условия выше для продолжения",
                es: "Confirma las condiciones arriba para continuar",
                ko: "계속하려면 위 조건에 동의하세요",
                de: "Bedingungen oben bestätigen, um fortzufahren"
            )
        }
        if !state.hasSafeLateArrivalNote {
            let trimmed = state.lateArrivalNote.trimmingCharacters(in: .whitespacesAndNewlines)
            if state.quote.lateArrivalNoteRequired && trimmed.isEmpty {
                return language.pick(
                    en: "Add late-arrival note to continue",
                    zh: "请先填写晚到留房说明",
                    fr: "Ajoutez une note d'arrivée tardive",
                    ja: "深夜到着メモを入力してください",
                    ru: "Добавьте примечание о позднем заезде",
                    es: "Añade una nota de llegada tardía",
                    ko: "심야 도착 메모를 입력하세요",
                    de: "Hinweis zur späten Anreise hinzufügen"
                )
            }
            return language.pick(
                en: "Remove sensitive info from note",
                zh: "晚到说明含敏感信息，请修改",
                fr: "Retirez les données sensibles de la note",
                ja: "メモから個人情報を削除してください",
                ru: "Удалите конфиденциальные данные из заметки",
                es: "Elimina datos sensibles de la nota",
                ko: "메모에서 민감한 정보를 제거하세요",
                de: "Sensible Daten aus dem Hinweis entfernen"
            )
        }
        if isPreviewMode && onSubmitPrebook == nil {
            return language.pick(
                en: "Simulate booking (Preview · No charge)",
                zh: "模拟确认预订（演示 · 不扣款）",
                fr: "Simuler la réservation (Aperçu · Gratuit)",
                ja: "予約をシミュレート（プレビュー・課金なし）",
                ru: "Смоделировать бронь (Предпросмотр · Бесплатно)",
                es: "Simular reserva (Vista previa · Sin cargo)",
                ko: "예약 시뮬레이션 (미리보기 · 청구 없음)",
                de: "Buchung simulieren (Vorschau · Kostenlos)"
            )
        }
        if onSubmitPrebook == nil {
            return language.pick(
                en: "Supplier checkout not connected yet",
                zh: "供应商托管支付暂未接线",
                fr: "Paiement fournisseur non encore connecté",
                ja: "提携先決済は未接続です",
                ru: "Оплата поставщика пока не подключена",
                es: "Pago del proveedor aún no conectado",
                ko: "공급사 결제가 아직 연결되지 않았습니다",
                de: "Anbieter-Checkout noch nicht verbunden"
            )
        }
        return language.pick(
            en: "Continue to supplier payment",
            zh: "前往供应商托管支付",
            fr: "Continuer vers le paiement fournisseur",
            ja: "提携先の決済へ進む",
            ru: "Перейти к оплате у поставщика",
            es: "Continuar al pago del proveedor",
            ko: "공급사 결제로 이동",
            de: "Weiter zur Anbieterzahlung"
        )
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
            state.markFailed(language.pick(
                en: "Prebook did not succeed. Please request a fresh quote.",
                zh: "预占未成功，请重新报价。",
                fr: "La pré-réservation a échoué. Veuillez demander un nouveau devis.",
                ja: "仮予約に失敗しました。再見積もりを取得してください。",
                ru: "Предбронирование не удалось. Запросите новую цену.",
                es: "La prerreserva falló. Solicita una nueva tarifa.",
                ko: "가예약에 실패했습니다. 새 견적을 요청하세요.",
                de: "Vorreservierung fehlgeschlagen. Bitte ein neues Angebot anfordern."
            ))
        default:
            state.markUnknown()
        }
        isWorking = false
    }
}
#endif
