import Foundation
import SwiftUI

/// Master gate for Build 107 interactive commerce preview mode (Plan A).
/// Strictly fail-closed: returns `false` unless `Info.plist[G2CCommercePreviewModeEnabled] == "YES"`
/// (or a `DEBUG` UserDefaults override is explicitly set).
/// Removing `G2C_COMMERCE_PREVIEW_MODE_ENABLED` from `tooling/release/app_flags.json` cleanly disables
/// every preview banner, sample fixture, and placeholder service entry with zero residue.
enum LioCommercePreviewModeFeature {
    static let defaultsKey = "G2CCommercePreviewModeEnabled"
    static let infoKey = "G2CCommercePreviewModeEnabled"

    static func isEnabled(
        defaults: UserDefaults = .standard,
        info: [String: Any]? = Bundle.main.infoDictionary
    ) -> Bool {
        if LioAppStoreReleaseFeature.isAppStoreRelease(info: info) {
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

/// Shared copy for Preview Mode banners and controls.
enum LioCommercePreviewCopy {
    static func bannerTitle(_ language: LioLanguage) -> String {
        language.text(
            "Preview Mode · Simulated UI only, no real charge",
            "预览演示模式 · 仅展示界面与交互，不产生真实扣款"
        )
    }

    static func servicePreviewSubtitle(_ language: LioLanguage) -> String {
        language.text(
            "API integration in progress · Interactive UI preview only",
            "API 接入中 · 界面预览，不发起真实订单或扣款"
        )
    }

    static func demoPlanBadge(_ language: LioLanguage) -> String {
        language.text("Preview plan", "演示套餐")
    }

    static func servicesSectionTitle(_ language: LioLanguage) -> String {
        language.text("China travel services (Preview)", "旅华增值服务（预览）")
    }

    static func servicesSectionNote(_ language: LioLanguage) -> String {
        language.text(
            "Planned services with interactive previews. API integration is in progress and no real orders are placed.",
            "已规划的商业化服务交互占位预览。API 接入中，不产生真实下单或扣款。"
        )
    }

    static func simulatedNotice(_ language: LioLanguage) -> String {
        language.text(
            "Simulated confirmation only — no real booking or payment was made.",
            "仅为本地模拟确认，未发起真实预订或扣款。"
        )
    }
}

#if os(iOS)
/// Clear bilingual banner displayed at the top of every preview surface.
struct LioCommercePreviewBanner: View {
    let language: LioLanguage
    var subtitle: String? = nil

    var body: some View {
        HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
            Image(systemName: "eye.circle.fill")
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.gold)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(verbatim: LioCommercePreviewCopy.bannerTitle(language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                if let subtitle, !subtitle.isEmpty {
                    Text(verbatim: subtitle)
                        .font(.caption2)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
        .padding(.horizontal, LioTheme.Spacing.sm)
        .padding(.vertical, LioTheme.Spacing.xs)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                .stroke(LioTheme.gold.opacity(0.45), lineWidth: LioTheme.outlineWidth)
                .allowsHitTesting(false)
                .accessibilityHidden(true)
        }
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("lio.commerce.preview-banner")
    }
}
#endif

// MARK: - Planned Toolkit Service Kinds (5 Interactive Previews)

enum LioPreviewServiceKind: String, CaseIterable, Identifiable, Sendable {
    case airportTransfer
    case luggageExpress
    case travelInsurance
    case pharmacyCard
    case diningDeposit

    var id: String { rawValue }

    var symbol: String {
        switch self {
        case .airportTransfer: "car.side.fill"
        case .luggageExpress: "suitcase.rolling.fill"
        case .travelInsurance: "shield.checkerboard"
        case .pharmacyCard: "cross.case.fill"
        case .diningDeposit: "fork.knife.circle.fill"
        }
    }

    var accessibilityID: String {
        switch self {
        case .airportTransfer: "lio.tools.preview.transfer"
        case .luggageExpress: "lio.tools.preview.luggage"
        case .travelInsurance: "lio.tools.preview.insurance"
        case .pharmacyCard: "lio.tools.preview.pharmacy"
        case .diningDeposit: "lio.tools.preview.dining"
        }
    }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .airportTransfer: language.text("Airport transfer", "机场接送机")
        case .luggageExpress: language.text("Luggage express", "顺丰行李寄送")
        case .travelInsurance: language.text("Travel insurance", "旅行保障险")
        case .pharmacyCard: language.text("Bilingual pharmacy card", "双语用药安全卡")
        case .diningDeposit: language.text("Dining & experience deposit", "门店预约定金")
        }
    }

    func subtitle(_ language: LioLanguage) -> String {
        switch self {
        case .airportTransfer: language.text("Pickup sign & cars (Preview)", "车型对比与举牌卡预览")
        case .luggageExpress: language.text("Bag estimate & handoff", "寄送估算与交接卡预览")
        case .travelInsurance: language.text("Plan tiers & coverage", "保障档位与英文说明")
        case .pharmacyCard: language.text("Symptom & allergy card", "症状过敏双语出示卡")
        case .diningDeposit: language.text("Slots & demo code", "时段选择与核销券预览")
        }
    }
}

// MARK: - Transfer Preview Models

enum LioPreviewAirport: String, CaseIterable, Identifiable, Sendable {
    case pvg = "PVG"
    case pek = "PEK"
    case pkx = "PKX"
    case can = "CAN"
    case szx = "SZX"

    var id: String { rawValue }

    var cityZH: String {
        switch self {
        case .pvg: "上海浦东国际机场"
        case .pek: "北京首都国际机场"
        case .pkx: "北京大兴国际机场"
        case .can: "广州白云国际机场"
        case .szx: "深圳宝安国际机场"
        }
    }

    func label(_ language: LioLanguage) -> String {
        switch self {
        case .pvg: language.text("PVG · Shanghai Pudong", "PVG · 上海浦东")
        case .pek: language.text("PEK · Beijing Capital", "PEK · 北京首都")
        case .pkx: language.text("PKX · Beijing Daxing", "PKX · 北京大兴")
        case .can: language.text("CAN · Guangzhou Baiyun", "CAN · 广州白云")
        case .szx: language.text("SZX · Shenzhen Bao'an", "SZX · 深圳宝安")
        }
    }
}

struct LioPreviewTransferVehicle: Identifiable, Equatable, Sendable {
    let id: String
    let nameEN: String
    let nameZH: String
    let seats: Int
    let bags: Int
    let sampleFareUSD: Int
    let noteEN: String
    let noteZH: String

    func name(_ language: LioLanguage) -> String { language.text(nameEN, nameZH) }
    func note(_ language: LioLanguage) -> String { language.text(noteEN, noteZH) }
}

// MARK: - Luggage Express Preview Models

enum LioPreviewLuggageRoute: String, CaseIterable, Identifiable, Sendable {
    case airportToHotel
    case hotelToAirport
    case hotelToStation

    var id: String { rawValue }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .airportToHotel: language.text("Airport → Hotel", "机场 → 酒店")
        case .hotelToAirport: language.text("Hotel → Airport", "酒店 → 机场")
        case .hotelToStation: language.text("Hotel → High-speed station", "酒店 → 高铁站")
        }
    }

    var chineseSummary: String {
        switch self {
        case .airportToHotel: "机场柜台寄送至酒店前台"
        case .hotelToAirport: "酒店前台寄送至机场柜台"
        case .hotelToStation: "酒店前台寄送至高铁站柜台"
        }
    }

    var baseRateUSD: Int {
        switch self {
        case .airportToHotel, .hotelToAirport: 18
        case .hotelToStation: 15
        }
    }
}

enum LioPreviewLuggageSize: String, CaseIterable, Identifiable, Sendable {
    case cabin
    case checked
    case oversized

    var id: String { rawValue }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .cabin: language.text("Cabin (<=20\")", "登机箱（20寸及以内）")
        case .checked: language.text("Checked (24\"–28\")", "托运箱（24–28寸）")
        case .oversized: language.text("Oversized (>28\")", "大件行李（28寸以上）")
        }
    }

    var surchargeUSD: Int {
        switch self {
        case .cabin: 0
        case .checked: 6
        case .oversized: 12
        }
    }
}

// MARK: - Insurance Preview Models

struct LioPreviewInsuranceTier: Identifiable, Equatable, Sendable {
    let id: String
    let nameEN: String
    let nameZH: String
    let dailyRateMinorUSD: Int
    let medicalLimitEN: String
    let medicalLimitZH: String
    let evacuationEN: String
    let evacuationZH: String
    let highlightsEN: [String]
    let highlightsZH: [String]

    func name(_ language: LioLanguage) -> String { language.text(nameEN, nameZH) }
    func medicalLimit(_ language: LioLanguage) -> String { language.text(medicalLimitEN, medicalLimitZH) }
    func evacuation(_ language: LioLanguage) -> String { language.text(evacuationEN, evacuationZH) }
    func highlights(_ language: LioLanguage) -> [String] { language == .chinese ? highlightsZH : highlightsEN }

    func estimatedTotalMinorUSD(days: Int, travelers: Int) -> Int {
        dailyRateMinorUSD * max(1, days) * max(1, travelers)
    }

    func formattedTotalUSD(days: Int, travelers: Int) -> String {
        LioWalletReceiptRecord.formatMoney(minor: estimatedTotalMinorUSD(days: days, travelers: travelers), currency: "USD")
    }
}

// MARK: - Pharmacy Card Preview Models

enum LioPreviewPharmacySymptom: String, CaseIterable, Identifiable, Sendable {
    case cold
    case stomach
    case allergy
    case fever
    case motionSickness
    case pain

    var id: String { rawValue }

    var labelZH: String {
        switch self {
        case .cold: "感冒 / 鼻塞 / 咳嗽"
        case .stomach: "肠胃不适 / 腹泻"
        case .allergy: "皮肤或呼吸道过敏"
        case .fever: "发烧"
        case .motionSickness: "晕车 / 晕机"
        case .pain: "头痛 / 肌肉酸痛"
        }
    }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .cold: language.text("Cold / congestion", "感冒 / 鼻塞 / 咳嗽")
        case .stomach: language.text("Stomach / diarrhea", "肠胃不适 / 腹泻")
        case .allergy: language.text("Allergy", "皮肤或呼吸道过敏")
        case .fever: language.text("Fever", "发烧")
        case .motionSickness: language.text("Motion sickness", "晕车 / 晕机")
        case .pain: language.text("Headache / pain", "头痛 / 肌肉酸痛")
        }
    }
}

enum LioPreviewPharmacyAllergy: String, CaseIterable, Identifiable, Sendable {
    case penicillin
    case sulfa
    case aspirin
    case nsaids

    var id: String { rawValue }

    var labelZH: String {
        switch self {
        case .penicillin: "青霉素类"
        case .sulfa: "磺胺类"
        case .aspirin: "阿司匹林"
        case .nsaids: "布洛芬等非甾体抗炎药"
        }
    }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .penicillin: language.text("Penicillin", "青霉素类")
        case .sulfa: language.text("Sulfa antibiotics", "磺胺类")
        case .aspirin: language.text("Aspirin", "阿司匹林")
        case .nsaids: language.text("Ibuprofen / NSAIDs", "布洛芬等非甾体抗炎药")
        }
    }
}

// MARK: - Dining & Experience Deposit Preview Models

struct LioPreviewDiningVenue: Identifiable, Equatable, Sendable {
    let id: String
    let nameEN: String
    let nameZH: String
    let cityEN: String
    let cityZH: String
    let categoryEN: String
    let categoryZH: String
    let depositPerGuestMinorUSD: Int
    let timeSlots: [String]
    let sampleVoucherCode: String

    func name(_ language: LioLanguage) -> String { language.text(nameEN, nameZH) }
    func city(_ language: LioLanguage) -> String { language.text(cityEN, cityZH) }
    func category(_ language: LioLanguage) -> String { language.text(categoryEN, categoryZH) }

    func formattedDeposit(guests: Int) -> String {
        LioWalletReceiptRecord.formatMoney(minor: depositPerGuestMinorUSD * max(1, guests), currency: "USD")
    }
}

// MARK: - Synthetic Zero-PII Preview Data Factory

enum LioCommercePreviewData {
    static let demoLPA = "LPA:1$demo.example.invalid$PREVIEW-CODE-0001"
    static let demoSampleOrderPrefix = "SAMPLE-"

    /// Synthetic eSIM plans spanning all 4 coverage zones. Never used when Preview Mode is off.
    static func demoESIMPlans(now: Date = .now) -> [LioESIMPlan] {
        let expires = now.addingTimeInterval(86_400 * 30)
        return [
            LioESIMPlan(
                id: "SAMPLE-ESIM-CN-3D",
                supplierName: "Demo Carrier (Preview)",
                coverage: .mainland,
                days: 3,
                gigabytes: 1,
                priceMinorUSD: 490,
                egressRegion: "HK",
                quotedAt: now,
                validUntil: expires,
                hotspotSupported: true,
                realNameRequired: false
            ),
            LioESIMPlan(
                id: "SAMPLE-ESIM-CN-7D",
                supplierName: "Demo Carrier (Preview)",
                coverage: .mainland,
                days: 7,
                gigabytes: 5,
                priceMinorUSD: 1190,
                egressRegion: "HK",
                quotedAt: now,
                validUntil: expires,
                hotspotSupported: true,
                realNameRequired: false
            ),
            LioESIMPlan(
                id: "SAMPLE-ESIM-CN-15D",
                supplierName: "Demo Carrier (Preview)",
                coverage: .mainland,
                days: 15,
                gigabytes: 10,
                priceMinorUSD: 1990,
                egressRegion: "HK",
                quotedAt: now,
                validUntil: expires,
                hotspotSupported: true,
                realNameRequired: false
            ),
            LioESIMPlan(
                id: "SAMPLE-ESIM-CN-30D",
                supplierName: "Demo Carrier (Preview)",
                coverage: .mainland,
                days: 30,
                gigabytes: 20,
                priceMinorUSD: 3290,
                egressRegion: "HK",
                quotedAt: now,
                validUntil: expires,
                hotspotSupported: true,
                realNameRequired: false
            ),
            LioESIMPlan(
                id: "SAMPLE-ESIM-HK-3D",
                supplierName: "Demo Carrier (Preview)",
                coverage: .hongKong,
                days: 3,
                gigabytes: 3,
                priceMinorUSD: 590,
                egressRegion: "HK",
                quotedAt: now,
                validUntil: expires,
                hotspotSupported: true,
                realNameRequired: false
            ),
            LioESIMPlan(
                id: "SAMPLE-ESIM-HK-7D",
                supplierName: "Demo Carrier (Preview)",
                coverage: .hongKong,
                days: 7,
                gigabytes: 10,
                priceMinorUSD: 1090,
                egressRegion: "HK",
                quotedAt: now,
                validUntil: expires,
                hotspotSupported: true,
                realNameRequired: false
            ),
            LioESIMPlan(
                id: "SAMPLE-ESIM-MO-3D",
                supplierName: "Demo Carrier (Preview)",
                coverage: .macao,
                days: 3,
                gigabytes: 3,
                priceMinorUSD: 650,
                egressRegion: "MO",
                quotedAt: now,
                validUntil: expires,
                hotspotSupported: true,
                realNameRequired: false
            ),
            LioESIMPlan(
                id: "SAMPLE-ESIM-MO-7D",
                supplierName: "Demo Carrier (Preview)",
                coverage: .macao,
                days: 7,
                gigabytes: 5,
                priceMinorUSD: 990,
                egressRegion: "MO",
                quotedAt: now,
                validUntil: expires,
                hotspotSupported: true,
                realNameRequired: false
            ),
            LioESIMPlan(
                id: "SAMPLE-ESIM-REG-7D",
                supplierName: "Demo Carrier (Preview)",
                coverage: .regional,
                days: 7,
                gigabytes: 5,
                priceMinorUSD: 1490,
                egressRegion: "HK",
                quotedAt: now,
                validUntil: expires,
                hotspotSupported: true,
                realNameRequired: false
            ),
            LioESIMPlan(
                id: "SAMPLE-ESIM-REG-15D",
                supplierName: "Demo Carrier (Preview)",
                coverage: .regional,
                days: 15,
                gigabytes: 15,
                priceMinorUSD: 2590,
                egressRegion: "HK",
                quotedAt: now,
                validUntil: expires,
                hotspotSupported: true,
                realNameRequired: false
            ),
        ]
    }

    static var demoHotelOffer: LioHotelOffer {
        LioHotelOffer(
            id: "SAMPLE-HOTEL-0001",
            nameZH: "示例和平饭店（演示）",
            nameEN: "Sample Heritage Hotel (Preview)",
            addressZH: "上海市黄浦区示例路10号",
            addressEN: "10 Sample Road, Huangpu, Shanghai",
            coordinate: .init(latitude: 31.2400, longitude: 121.4900, referenceSystem: .gcj02),
            rating: "4.8",
            price: .init(min: 680, max: 980, kind: .reference),
            metro: .init(nameZH: "示例地铁站", nameEN: "Sample Metro Station", meters: 320),
            foreignGuests: .accepted,
            booking: URL(string: "https://hotel.example.invalid/v1/tools/hotel/out/sample_preview_0001")!,
            verifiedSource: "Sample Desk Policy",
            verifiedDate: "2026-12-20"
        )
    }

    static func demoHotelL2Quote(for offer: LioHotelOffer, now: Date = .now) -> LioHotelL2Quote {
        LioHotelL2Quote(
            quoteID: "SAMPLE-QUOTE-0001",
            offerID: offer.id,
            hotelNameZH: offer.nameZH,
            hotelNameEN: offer.nameEN,
            roomSummary: "Deluxe King · Preview rate (non-billable)",
            checkIn: "2026-12-28",
            checkOut: "2026-12-30",
            nights: 2,
            guests: 2,
            currency: "USD",
            baseAmountMinor: 19600,
            taxesAndFeesMinor: 2940,
            extraAtPropertyMinor: 1500,
            extraAtPropertyNote: "Sample optional breakfast paid at front desk (demo only).",
            merchantOfRecord: "Sample Hotel Supplier (Preview)",
            sellerName: "Demo Travel Partner (Preview)",
            cancellationSummary: "Sample terms: free cancellation up to 48h before check-in. Preview only — no real booking.",
            quotedAt: now,
            expiresAt: now.addingTimeInterval(900),
            lateArrivalRisk: true,
            lateArrivalNoteRequired: false
        )
    }

    /// Complete 6-category synthetic wallet snapshot. Strictly zero PII and never persisted to disk.
    static func demoWalletSnapshot(now: Date = .now) -> LioTravelWalletSnapshot {
        let esim = LioWalletESIMVoucher(
            orderID: "SAMPLE-ESIM-0001",
            status: .confirmed,
            supplierName: "Demo Carrier (Preview)",
            coverageLabel: "Mainland China · 7 days · 5 GB (Preview)",
            lpaPayload: demoLPA,
            remainingDataMB: 3584,
            totalDataMB: 5120,
            expiresAt: now.addingTimeInterval(86_400 * 6),
            renewalAvailable: true
        )

        let hotel = LioWalletHotelConfirmation(
            orderID: "SAMPLE-HOTEL-0001",
            confirmationCode: "SAMPLE-HTL-01",
            status: .confirmed,
            hotelNameZH: "示例和平饭店（演示）",
            hotelNameEN: "Sample Heritage Hotel (Preview)",
            addressZH: "上海市黄浦区示例路10号",
            addressEN: "10 Sample Road, Huangpu, Shanghai",
            checkInDate: "2026-12-28",
            checkOutDate: "2026-12-30",
            merchantOfRecord: "Sample Hotel Supplier (Preview)",
            sellerName: "Demo Travel Partner (Preview)",
            foreignGuests: .verified(source: "Sample Desk Policy", date: "2026-12-20")
        )

        let pickup = LioWalletPickupCard(
            orderID: "SAMPLE-PICKUP-0001",
            status: .confirmed,
            signNameZH: "示例旅客（SAMPLE）",
            signNameEN: "SAMPLE TRAVELER",
            flightNumber: "SM0001",
            arrivalDate: "2026-12-28",
            arrivalLocalTime: "23:40",
            crossesMidnight: true,
            freeWaitMinutes: 90,
            nonCNContactMethod: "In-app demo chat",
            nonCNContactDetail: "Preview only · no driver assigned",
            support24x7EN: "SAMPLE-HELP-0001"
        )

        let waybill = LioWalletLuggageWaybill(
            orderID: "SAMPLE-BAG-0001",
            status: .confirmed,
            waybillNumber: "SAMPLE-SF-0001",
            carrierName: "SF Luggage Preview",
            originLabel: "Shanghai Pudong T2 Counter (Sample)",
            destinationLabel: "Sample Hotel Concierge Desk",
            pickupWindowLabel: "10:00-12:00",
            promisedDeliveryLabel: "2026-12-28 18:00",
            promisedDeliveryAt: now.addingTimeInterval(3600 * 6),
            hotelCheckoutAt: now.addingTimeInterval(3600 * 30),
            handoverNote: "Hand over at hotel concierge desk (preview only)."
        )

        let voucher = LioWalletMerchantVoucher(
            orderID: "SAMPLE-VOUCHER-0001",
            status: .confirmed,
            merchantNameZH: "示例老字号茶室（演示）",
            merchantNameEN: "Sample Heritage Teahouse (Preview)",
            sixDigitCode: "000107",
            paymentMode: .depositPaid,
            hasRedemptionRefundConflict: false,
            redemptionNote: "Demo voucher code only — not redeemable at any venue."
        )!

        let billingDoc = LioWalletReceiptRecord(
            orderID: "SAMPLE-DOC-0001",
            supplierOrderID: "SAMPLE-SUP-0001",
            clientRequestID: "SAMPLE-REQ-0001",
            categoryLabel: "Hotel (Preview)",
            title: "Sample Heritage Hotel (Preview)",
            status: .confirmed,
            grossAmountMinor: 22540,
            currency: "USD",
            merchantOfRecord: "Sample Hotel Supplier (Preview)",
            sellerName: "Demo Travel Partner (Preview)",
            legalEntity: "Sample Entity (HK)",
            issuedAt: now,
            refundedAmountMinor: 0,
            refundStatusNote: "Sample English billing record for preview only."
        )

        return LioTravelWalletSnapshot(
            esims: [esim],
            hotels: [hotel],
            pickups: [pickup],
            waybills: [waybill],
            merchantVouchers: [voucher],
            receipts: [billingDoc]
        )
    }

    static let transferVehicles: [LioPreviewTransferVehicle] = [
        LioPreviewTransferVehicle(
            id: "sedan",
            nameEN: "Comfort Sedan",
            nameZH: "舒适轿车",
            seats: 3,
            bags: 2,
            sampleFareUSD: 42,
            noteEN: "Best for 1–2 travelers with carry-ons.",
            noteZH: "适合 1–2 位旅客及少量随身行李。"
        ),
        LioPreviewTransferVehicle(
            id: "mpv",
            nameEN: "Business MPV",
            nameZH: "商务七座 MPV",
            seats: 6,
            bags: 4,
            sampleFareUSD: 68,
            noteEN: "Spacious cabin for families or checked luggage.",
            noteZH: "适合家庭出行或携带多件大件行李。"
        ),
        LioPreviewTransferVehicle(
            id: "van",
            nameEN: "Large Van",
            nameZH: "宽敞面包车",
            seats: 8,
            bags: 6,
            sampleFareUSD: 92,
            noteEN: "Extra headroom for groups and bulky gear.",
            noteZH: "适合小团队与大件随行物品。"
        ),
    ]

    static let insuranceTiers: [LioPreviewInsuranceTier] = [
        LioPreviewInsuranceTier(
            id: "essential",
            nameEN: "Essential",
            nameZH: "基础版",
            dailyRateMinorUSD: 390,
            medicalLimitEN: "USD 50,000 emergency medical",
            medicalLimitZH: "USD 50,000 紧急医疗",
            evacuationEN: "USD 100,000 evacuation",
            evacuationZH: "USD 100,000 紧急转运",
            highlightsEN: [
                "Emergency clinic & hospital coverage",
                "Trip delay & lost baggage allowance",
                "English policy summary included",
            ],
            highlightsZH: [
                "涵盖急诊与住院医疗费用",
                "包含行程延误与行李遗失保障",
                "附带英文保单摘要说明",
            ]
        ),
        LioPreviewInsuranceTier(
            id: "plus",
            nameEN: "Plus",
            nameZH: "尊享版",
            dailyRateMinorUSD: 690,
            medicalLimitEN: "USD 150,000 emergency medical",
            medicalLimitZH: "USD 150,000 紧急医疗",
            evacuationEN: "USD 300,000 evacuation",
            evacuationZH: "USD 300,000 紧急转运",
            highlightsEN: [
                "24/7 multilingual medical assistance line",
                "Trip cancellation & interruption protection",
                "Direct-bill hospital network guide",
            ],
            highlightsZH: [
                "24/7 多语种紧急救援协助",
                "涵盖行程取消与中断损失",
                "附带直付医院指引与英文保单说明",
            ]
        ),
        LioPreviewInsuranceTier(
            id: "family",
            nameEN: "Family",
            nameZH: "家庭版",
            dailyRateMinorUSD: 520,
            medicalLimitEN: "USD 100,000 per traveler",
            medicalLimitZH: "每人 USD 100,000 紧急医疗",
            evacuationEN: "USD 250,000 evacuation",
            evacuationZH: "USD 250,000 紧急转运",
            highlightsEN: [
                "Pediatric clinic assistance & English notes",
                "Delayed luggage essentials allowance",
                "Flexible per-day sample pricing",
            ],
            highlightsZH: [
                "包含儿童就医协助与英文说明",
                "含行李延误必需品津贴",
                "按天数与人数弹性试算演示价",
            ]
        ),
    ]

    static let diningVenues: [LioPreviewDiningVenue] = [
        LioPreviewDiningVenue(
            id: "SAMPLE-VENUE-TEA",
            nameEN: "Sample Heritage Teahouse",
            nameZH: "示例老字号茶室",
            cityEN: "Shanghai",
            cityZH: "上海",
            categoryEN: "Tea ceremony",
            categoryZH: "茶艺体验",
            depositPerGuestMinorUSD: 1500,
            timeSlots: ["14:00", "15:30", "17:00"],
            sampleVoucherCode: "000107"
        ),
        LioPreviewDiningVenue(
            id: "SAMPLE-VENUE-DUCK",
            nameEN: "Sample Courtyard Roast Duck",
            nameZH: "示例四合院烤鸭店",
            cityEN: "Beijing",
            cityZH: "北京",
            categoryEN: "Signature dining",
            categoryZH: "特色餐饮",
            depositPerGuestMinorUSD: 2000,
            timeSlots: ["12:00", "17:30", "19:30"],
            sampleVoucherCode: "000208"
        ),
        LioPreviewDiningVenue(
            id: "SAMPLE-VENUE-CRAFT",
            nameEN: "Sample Silk & Craft Workshop",
            nameZH: "示例手作体验工坊",
            cityEN: "Hangzhou",
            cityZH: "杭州",
            categoryEN: "Local workshop",
            categoryZH: "文化手作",
            depositPerGuestMinorUSD: 1200,
            timeSlots: ["10:00", "13:30", "16:00"],
            sampleVoucherCode: "000309"
        ),
    ]

    static func luggageEstimateUSD(
        route: LioPreviewLuggageRoute,
        size: LioPreviewLuggageSize,
        bags: Int
    ) -> Int {
        (route.baseRateUSD + size.surchargeUSD) * max(1, bags)
    }

    static func transferPickupCard(
        airport: LioPreviewAirport,
        flightNumber: String,
        travelerName: String,
        vehicle: LioPreviewTransferVehicle
    ) -> LioShowCardContent {
        let cleanFlight = flightNumber.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            ? "SM0001"
            : flightNumber.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        let cleanName = travelerName.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            ? "SAMPLE TRAVELER"
            : travelerName.trimmingCharacters(in: .whitespacesAndNewlines)
        return LioShowCardContent(
            leadZH: "接机举牌 · 航班 \(cleanFlight)",
            mainZH: "示例旅客：\(cleanName)",
            detailsZH: [airport.cityZH, "示例车型：\(vehicle.nameZH)"],
            english: [cleanName, "Flight \(cleanFlight) · \(airport.rawValue) · \(vehicle.nameEN)"],
            noteZH: "预览演示举牌卡，非真实接机订单。",
            noteEN: "Preview pickup sign only — no real driver booking.",
            presentation: .driver
        )
    }

    static func luggageHandoverCard(
        route: LioPreviewLuggageRoute,
        size: LioPreviewLuggageSize,
        bags: Int
    ) -> LioShowCardContent {
        LioShowCardContent(
            leadZH: "行李寄送交接（演示）",
            mainZH: "您好，麻烦协助办理行李寄送",
            detailsZH: ["路线：\(route.chineseSummary)", "数量：\(max(1, bags)) 件 · 请放置于前台礼宾处"],
            english: [
                route.title(.english),
                "\(max(1, bags)) bag(s) · \(size.title(.english)) · concierge desk only",
            ],
            noteZH: "预览演示卡片：不含证件或房间信息。",
            noteEN: "Preview only — no ID details or private info shared.",
            presentation: .frontDesk
        )
    }

    /// Dual-track pharmacy card: strictly pure Chinese on the bright face + mandatory disclaimer.
    static func pharmacyShowCard(
        symptoms: Set<LioPreviewPharmacySymptom>,
        allergies: Set<LioPreviewPharmacyAllergy>,
        language: LioLanguage
    ) -> LioShowCardContent {
        let orderedSymptoms = LioPreviewPharmacySymptom.allCases.filter(symptoms.contains)
        let orderedAllergies = LioPreviewPharmacyAllergy.allCases.filter(allergies.contains)
        let symptomZH = orderedSymptoms.isEmpty
            ? "请帮我看看常见的旅行常备药"
            : "症状：\(orderedSymptoms.map(\.labelZH).joined(separator: "、"))"
        let allergyZH = orderedAllergies.isEmpty
            ? "目前无已知药物过敏"
            : "药物过敏：\(orderedAllergies.map(\.labelZH).joined(separator: "、"))"
        let symptomEN = orderedSymptoms.isEmpty
            ? "Looking for common travel pharmacy options"
            : "Symptoms: \(orderedSymptoms.map { $0.title(.english) }.joined(separator: ", "))"
        let allergyEN = orderedAllergies.isEmpty
            ? "No known drug allergies"
            : "Allergies: \(orderedAllergies.map { $0.title(.english) }.joined(separator: ", "))"
        return LioShowCardContent(
            leadZH: "药房沟通卡",
            mainZH: "您好，我想买非处方药",
            detailsZH: [symptomZH, allergyZH, "请告知用法、用量及注意事项"],
            english: [symptomEN, allergyEN, "Please explain dosage and precautions."],
            noteZH: LioShowCardContent.pharmacyNote(for: .chinese),
            noteEN: LioShowCardContent.pharmacyNote(for: .english),
            presentation: .general,
            gloss: [symptomEN, allergyEN],
            glossLanguage: language,
            noteLocalized: LioShowCardContent.pharmacyNote(for: language)
        )
    }
}
