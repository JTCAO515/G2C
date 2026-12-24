import Foundation
import Testing
@testable import CJLioUser

struct LioCommerceC3Tests {
    // MARK: - Helpers

    private func isolatedDefaults(_ suffix: String = UUID().uuidString) -> UserDefaults {
        let suite = "space.go2china.tests.commerce-c3.\(suffix)"
        let defaults = UserDefaults(suiteName: suite)!
        defaults.removePersistentDomain(forName: suite)
        return defaults
    }

    private func sampleL2Quote(
        now: Date = Date(timeIntervalSince1970: 1_800_000_000),
        ttl: TimeInterval = 600,
        lateArrivalNoteRequired: Bool = false
    ) -> LioHotelL2Quote {
        LioHotelL2Quote(
            quoteID: "q-nuitee-001",
            offerID: "hotel-sh-001",
            hotelNameZH: "上海和平饭店",
            hotelNameEN: "Fairmont Peace Hotel Shanghai",
            roomSummary: "Deluxe Room · 1 King Bed",
            checkIn: "2026-12-26",
            checkOut: "2026-12-28",
            nights: 2,
            guests: 2,
            currency: "USD",
            baseAmountMinor: 42000,
            taxesAndFeesMinor: 6300,
            extraAtPropertyMinor: 2500,
            extraAtPropertyNote: "Optional breakfast payable at hotel front desk.",
            merchantOfRecord: "Nuitee / Supplier",
            sellerName: "Nuitee Connect (HK)",
            cancellationSummary: "Free cancellation until 2026-12-24 18:00 CST.",
            quotedAt: now,
            expiresAt: now.addingTimeInterval(ttl),
            lateArrivalRisk: lateArrivalNoteRequired,
            lateArrivalNoteRequired: lateArrivalNoteRequired
        )
    }

    private func sampleHotelOffer(
        foreignGuests: LioHotelOffer.ForeignGuests = .accepted,
        verifiedSource: String? = "Nuitee Property Policy API",
        verifiedDate: String? = "2026-12-20",
        l2Quote: LioHotelL2Quote? = nil
    ) -> LioHotelOffer {
        LioHotelOffer(
            id: "hotel-sh-001",
            nameZH: "上海和平饭店",
            nameEN: "Fairmont Peace Hotel Shanghai",
            addressZH: "上海市黄浦区南京东路20号",
            addressEN: "20 Nanjing East Road, Huangpu, Shanghai",
            coordinate: .init(latitude: 31.2400, longitude: 121.4900, referenceSystem: .gcj02),
            rating: "4.8",
            price: .init(min: 1800, max: 2400, kind: .live),
            metro: .init(nameZH: "南京东路站", nameEN: "East Nanjing Road Station", meters: 280),
            foreignGuests: foreignGuests,
            booking: URL(string: "https://hotel.example.invalid/v1/tools/hotel/out/fixture_peace_hotel_01")!,
            verifiedSource: verifiedSource,
            verifiedDate: verifiedDate,
            l2Quote: l2Quote
        )
    }

    // MARK: - Foreign Guests Fail-Closed

    @Test func foreignGuestVerificationRequiresBothSourceAndDate() {
        let verified = LioHotelForeignGuestVerification.resolve(
            status: .accepted,
            verifiedSource: "Nuitee Property Policy",
            verifiedDate: "2026-12-20"
        )
        #expect(verified == .verified(source: "Nuitee Property Policy", date: "2026-12-20"))
        #expect(verified.isVerified)
        #expect(verified.badgeText(.english) == "Foreign Guests: Verified (Nuitee Property Policy, 2026-12-20)")
        #expect(verified.badgeText(.chinese) == "外宾接待：已确认（Nuitee Property Policy，2026-12-20）")

        // Missing source or date unconditionally degrades to Unknown.
        let missingSource = LioHotelForeignGuestVerification.resolve(
            status: .accepted,
            verifiedSource: nil,
            verifiedDate: "2026-12-20"
        )
        let blankSource = LioHotelForeignGuestVerification.resolve(
            status: .accepted,
            verifiedSource: "   \n ",
            verifiedDate: "2026-12-20"
        )
        let missingDate = LioHotelForeignGuestVerification.resolve(
            status: .accepted,
            verifiedSource: "Nuitee Property Policy",
            verifiedDate: nil
        )
        let blankDate = LioHotelForeignGuestVerification.resolve(
            status: .accepted,
            verifiedSource: "Nuitee Property Policy",
            verifiedDate: "   "
        )
        let unknownStatus = LioHotelForeignGuestVerification.resolve(
            status: .unknown,
            verifiedSource: "Nuitee Property Policy",
            verifiedDate: "2026-12-20"
        )
        let notAcceptedWithoutProof = LioHotelForeignGuestVerification.resolve(
            status: .notAccepted,
            verifiedSource: nil,
            verifiedDate: nil
        )
        let notAcceptedWithProof = LioHotelForeignGuestVerification.resolve(
            status: .notAccepted,
            verifiedSource: "Nuitee Property Policy",
            verifiedDate: "2026-12-20"
        )
        let piiSource = LioHotelForeignGuestVerification.resolve(
            status: .accepted,
            verifiedSource: "Passport E12345678 confirmed",
            verifiedDate: "2026-12-20"
        )

        for candidate in [missingSource, blankSource, missingDate, blankDate, unknownStatus, notAcceptedWithoutProof, notAcceptedWithProof, piiSource] {
            #expect(candidate == .unknown)
            #expect(!candidate.isVerified)
            #expect(candidate.badgeText(.english) == "Foreign Guests: Unconfirmed")
            #expect(candidate.badgeText(.chinese) == "外宾接待：待确认")
        }
        // Verify backward-compatible LioHotelOffer property and L2 quote attachment.
        let offer = sampleHotelOffer(
            foreignGuests: .accepted,
            verifiedSource: "Nuitee Policy",
            verifiedDate: "2026-12-20",
            l2Quote: sampleL2Quote(now: Date(timeIntervalSince1970: 1_800_000_000))
        )
        #expect(offer.foreignGuestVerification == .verified(source: "Nuitee Policy", date: "2026-12-20"))
        #expect(offer.l2Quote?.merchantOfRecord == "Nuitee / Supplier")
    }

    @Test func hotelWireDecodingHandlesVerifiedMetadataAndForcesGaodeUnknown() throws {
        let relay = URL(string: "https://relay.example.invalid")!
        let payload: [String: Any] = [
            "version": LioHotelSearchWire.version,
            "source": "Trip.com",
            "affiliate_links": false,
            "applied_filters": ["near", "guests"],
            "unapplied_filters": ["check_in", "check_out", "price"],
            "items": [
                [
                    "id": "h-verified",
                    "name_zh": "测试酒店一",
                    "address_zh": "上海市黄浦区1号",
                    "lat": 31.23,
                    "lng": 121.47,
                    "coordinate_system": "GCJ-02",
                    "foreign_guests": "accepted",
                    "foreign_guest_acceptance": [
                        "status": "verified",
                        "source": "Direct Hotel Confirmation",
                        "verified_at": "2026-12-19T08:30:00Z",
                    ],
                    "booking_url": "https://relay.example.invalid/v1/tools/hotel/out/fixture_verified_0001",
                ],
                [
                    "id": "h-no-date",
                    "name_zh": "测试酒店二",
                    "address_zh": "上海市黄浦区2号",
                    "lat": 31.24,
                    "lng": 121.48,
                    "coordinate_system": "GCJ-02",
                    "foreign_guests": "accepted",
                    "foreign_guests_verified_source": "Trip.com",
                    "booking_url": "https://relay.example.invalid/v1/tools/hotel/out/fixture_nodate_000002",
                ],
            ],
        ]
        let data = try JSONSerialization.data(withJSONObject: payload)
        let parsed = try LioHotelSearchWire.read(data) { LioHotelSearchWire.isRelayHandoff($0, relay: relay) }
        #expect(parsed.offers.count == 2)
        #expect(parsed.offers[0].foreignGuestVerification == .verified(source: "Direct Hotel Confirmation", date: "2026-12-19"))
        #expect(parsed.offers[1].foreignGuestVerification == .unknown)

        var gaodePayload = payload
        gaodePayload["source"] = "Gaode"
        let gaodeData = try JSONSerialization.data(withJSONObject: gaodePayload)
        let gaodeParsed = try LioHotelSearchWire.read(gaodeData) { LioHotelSearchWire.isRelayHandoff($0, relay: relay) }
        #expect(gaodeParsed.offers[0].foreignGuestVerification == .unknown)
    }

    @Test func hotelWireForeignGuestAcceptanceIsAuthoritativeAndRejectsInvalidDates() throws {
        let relay = URL(string: "https://relay.example.invalid")!
        let payload: [String: Any] = [
            "version": LioHotelSearchWire.version,
            "source": "Trip.com",
            "affiliate_links": false,
            "applied_filters": ["near", "guests"],
            "unapplied_filters": ["check_in", "check_out", "price"],
            "items": [
                // Conflict: legacy says accepted with source/date, authoritative nested says unknown -> MUST fail closed.
                [
                    "id": "h-conflict-unknown",
                    "name_zh": "冲突酒店一",
                    "address_zh": "上海市黄浦区10号",
                    "lat": 31.23,
                    "lng": 121.47,
                    "coordinate_system": "GCJ-02",
                    "foreign_guests": "accepted",
                    "foreign_guests_verified_source": "Legacy Source",
                    "foreign_guests_verified_date": "2026-12-20",
                    "foreign_guest_acceptance": [
                        "status": "unknown",
                    ],
                    "booking_url": "https://relay.example.invalid/v1/tools/hotel/out/fixture_conflict_0001",
                ],
                // Nested verified missing source must NOT borrow legacy top-level source.
                [
                    "id": "h-nested-no-source",
                    "name_zh": "冲突酒店二",
                    "address_zh": "上海市黄浦区11号",
                    "lat": 31.23,
                    "lng": 121.47,
                    "coordinate_system": "GCJ-02",
                    "foreign_guests": "accepted",
                    "foreign_guests_verified_source": "Legacy Source",
                    "foreign_guests_verified_date": "2026-12-20",
                    "foreign_guest_acceptance": [
                        "status": "verified",
                        "verified_date": "2026-12-21",
                    ],
                    "booking_url": "https://relay.example.invalid/v1/tools/hotel/out/fixture_nosrc_0000002",
                ],
                // Nested verified missing date must NOT borrow legacy top-level date.
                [
                    "id": "h-nested-no-date",
                    "name_zh": "冲突酒店三",
                    "address_zh": "上海市黄浦区12号",
                    "lat": 31.23,
                    "lng": 121.47,
                    "coordinate_system": "GCJ-02",
                    "foreign_guests": "accepted",
                    "foreign_guests_verified_source": "Legacy Source",
                    "foreign_guests_verified_date": "2026-12-20",
                    "foreign_guest_acceptance": [
                        "status": "verified",
                        "source": "Authoritative Source",
                    ],
                    "booking_url": "https://relay.example.invalid/v1/tools/hotel/out/fixture_nodate_000003",
                ],
                // Malformed non-null nested field must NOT fall back to legacy accepted.
                [
                    "id": "h-nested-malformed",
                    "name_zh": "冲突酒店四",
                    "address_zh": "上海市黄浦区13号",
                    "lat": 31.23,
                    "lng": 121.47,
                    "coordinate_system": "GCJ-02",
                    "foreign_guests": "accepted",
                    "foreign_guests_verified_source": "Legacy Source",
                    "foreign_guests_verified_date": "2026-12-20",
                    "foreign_guest_acceptance": "unexpected-shape",
                    "booking_url": "https://relay.example.invalid/v1/tools/hotel/out/fixture_badobj_000004",
                ],
                // Invalid date tokens must degrade to unknown.
                [
                    "id": "h-date-tbd",
                    "name_zh": "非法日期一",
                    "address_zh": "上海市黄浦区14号",
                    "lat": 31.23,
                    "lng": 121.47,
                    "coordinate_system": "GCJ-02",
                    "foreign_guest_acceptance": [
                        "status": "verified",
                        "source": "Direct Hotel",
                        "verified_date": "TBD",
                    ],
                    "booking_url": "https://relay.example.invalid/v1/tools/hotel/out/fixture_datetbd_00005",
                ],
                [
                    "id": "h-date-pending",
                    "name_zh": "非法日期二",
                    "address_zh": "上海市黄浦区15号",
                    "lat": 31.23,
                    "lng": 121.47,
                    "coordinate_system": "GCJ-02",
                    "foreign_guest_acceptance": [
                        "status": "verified",
                        "source": "Direct Hotel",
                        "verified_date": "pending",
                    ],
                    "booking_url": "https://relay.example.invalid/v1/tools/hotel/out/fixture_datepnd_00006",
                ],
                [
                    "id": "h-date-99",
                    "name_zh": "非法日期三",
                    "address_zh": "上海市黄浦区16号",
                    "lat": 31.23,
                    "lng": 121.47,
                    "coordinate_system": "GCJ-02",
                    "foreign_guest_acceptance": [
                        "status": "verified",
                        "source": "Direct Hotel",
                        "verified_date": "2026-99-99",
                    ],
                    "booking_url": "https://relay.example.invalid/v1/tools/hotel/out/fixture_date99_000007",
                ],
                [
                    "id": "h-date-feb30",
                    "name_zh": "非法日期四",
                    "address_zh": "上海市黄浦区17号",
                    "lat": 31.23,
                    "lng": 121.47,
                    "coordinate_system": "GCJ-02",
                    "foreign_guest_acceptance": [
                        "status": "verified",
                        "source": "Direct Hotel",
                        "verified_date": "2026-02-30",
                    ],
                    "booking_url": "https://relay.example.invalid/v1/tools/hotel/out/fixture_feb30_000008",
                ],
                // Valid leap-year date and timezone timestamp succeed.
                [
                    "id": "h-date-leap",
                    "name_zh": "合法闰年",
                    "address_zh": "上海市黄浦区18号",
                    "lat": 31.23,
                    "lng": 121.47,
                    "coordinate_system": "GCJ-02",
                    "foreign_guests": "not_accepted",
                    "foreign_guest_acceptance": [
                        "status": "verified",
                        "source": "Direct Hotel",
                        "verified_date": "2024-02-29",
                    ],
                    "booking_url": "https://relay.example.invalid/v1/tools/hotel/out/fixture_leapok_000009",
                ],
                // Timestamp missing timezone must be rejected.
                [
                    "id": "h-ts-no-tz",
                    "name_zh": "缺失时区",
                    "address_zh": "上海市黄浦区19号",
                    "lat": 31.23,
                    "lng": 121.47,
                    "coordinate_system": "GCJ-02",
                    "foreign_guest_acceptance": [
                        "status": "verified",
                        "source": "Direct Hotel",
                        "verified_at": "2026-12-19T08:30:00",
                    ],
                    "booking_url": "https://relay.example.invalid/v1/tools/hotel/out/fixture_notz_0000010",
                ],
                // Timestamp with fractional seconds and offset succeeds.
                [
                    "id": "h-ts-offset",
                    "name_zh": "带偏移时间戳",
                    "address_zh": "上海市黄浦区20号",
                    "lat": 31.23,
                    "lng": 121.47,
                    "coordinate_system": "GCJ-02",
                    "foreign_guest_acceptance": [
                        "status": "verified",
                        "source": "Direct Hotel",
                        "verified_at": "2026-12-19T08:30:00.250+08:00",
                    ],
                    "booking_url": "https://relay.example.invalid/v1/tools/hotel/out/fixture_tzok_0000011",
                ],
            ],
        ]
        let data = try JSONSerialization.data(withJSONObject: payload)
        let parsed = try LioHotelSearchWire.read(data) { LioHotelSearchWire.isRelayHandoff($0, relay: relay) }
        let byID = Dictionary(uniqueKeysWithValues: parsed.offers.map { ($0.id, $0) })

        for failClosedID in [
            "h-conflict-unknown",
            "h-nested-no-source",
            "h-nested-no-date",
            "h-nested-malformed",
            "h-date-tbd",
            "h-date-pending",
            "h-date-99",
            "h-date-feb30",
            "h-ts-no-tz",
        ] {
            let offer = try #require(byID[failClosedID])
            #expect(offer.foreignGuests == .unknown, "\(failClosedID) must fail closed to .unknown")
            #expect(offer.foreignGuestVerification == .unknown, "\(failClosedID) badge must be .unknown")
        }

        let leapOffer = try #require(byID["h-date-leap"])
        #expect(leapOffer.foreignGuests == .accepted)
        #expect(leapOffer.foreignGuestVerification == .verified(source: "Direct Hotel", date: "2024-02-29"))

        let offsetOffer = try #require(byID["h-ts-offset"])
        #expect(offsetOffer.foreignGuests == .accepted)
        #expect(offsetOffer.foreignGuestVerification == .verified(source: "Direct Hotel", date: "2026-12-19"))

        // Direct model resolver also rejects invalid calendar dates.
        #expect(LioHotelForeignGuestVerification.resolve(status: .accepted, verifiedSource: "Direct", verifiedDate: "TBD") == .unknown)
        #expect(LioHotelForeignGuestVerification.resolve(status: .accepted, verifiedSource: "Direct", verifiedDate: "2026-02-30") == .unknown)
        #expect(LioHotelForeignGuestVerification.resolve(status: .accepted, verifiedSource: "Direct", verifiedDate: "2026-99-99") == .unknown)
    }

    // MARK: - Travel Wallet: 6 Voucher Models, Empty State & Subscription Independence

    @Test func travelWalletDefaultsEmptyAndStaysAccessibleAfterUnsubscribing() {
        let empty = LioTravelWalletSnapshot.empty
        #expect(empty.isEmpty)
        #expect(empty.totalItemCount == 0)
        #expect(empty.hasSubscriptionIndependentAfterSales)
        #expect(empty.auditContainsNoPII())

        #expect(LioTravelWalletAccessPolicy.canViewOrders(subscriptionActive: false))
        #expect(LioTravelWalletAccessPolicy.canViewVouchers(subscriptionActive: false))
        #expect(LioTravelWalletAccessPolicy.canTrackRefunds(subscriptionActive: false))
        #expect(LioTravelWalletAccessPolicy.canViewReceipts(subscriptionActive: false))
        #expect(LioTravelWalletAccessPolicy.independenceNotice(.chinese).contains("退订后"))
    }

    @Test func travelWalletAllSixCategoriesAndUnknownRepurchaseGuard() throws {
        let now = Date(timeIntervalSince1970: 1_800_000_000)

        let esim = LioWalletESIMVoucher(
            orderID: "ord-esim-1",
            status: .confirmed,
            supplierName: "eSIM Access",
            coverageLabel: "Mainland China · 7 days · 5 GB",
            lpaPayload: "LPA:1$smdp.example.com$ACTCODE123456",
            remainingDataMB: 3584,
            totalDataMB: 5120,
            expiresAt: now.addingTimeInterval(86_400 * 5),
            renewalAvailable: true
        )
        #expect(esim.oneTapInstallURL?.host == "esimsetup.apple.com")
        #expect(esim.oneTapInstallURL?.path == "/esim_qrcode_provisioning")
        #expect(esim.parsedLPA?.smdpAddress == "smdp.example.com")
        #expect(esim.parsedLPA?.activationCode == "ACTCODE123456")
        #expect(esim.remainingDataText == "3.5 GB / 5.0 GB")

        let hotel = LioWalletHotelConfirmation(
            orderID: "ord-hotel-1",
            confirmationCode: "HTL-99812",
            status: .confirmed,
            hotelNameZH: "上海和平饭店",
            hotelNameEN: "Fairmont Peace Hotel Shanghai",
            addressZH: "上海市黄浦区南京东路20号",
            addressEN: "20 Nanjing East Road, Shanghai",
            checkInDate: "2026-12-26",
            checkOutDate: "2026-12-28",
            merchantOfRecord: "Nuitee / Supplier",
            sellerName: "Nuitee Connect (HK)",
            foreignGuests: .verified(source: "Nuitee", date: "2026-12-20")
        )
        let driverCard = hotel.driverShowCardContent
        #expect(driverCard.mainZH == "上海和平饭店")
        #expect(!driverCard.detailsZH.joined(separator: " ").contains("HTL-99812"))
        #expect(hotel.sellerDisclosure(.english).contains("Nuitee / Supplier"))

        let pickup = LioWalletPickupCard(
            orderID: "ord-pickup-1",
            status: .confirmed,
            signNameZH: "张三（ALEX）",
            signNameEN: "ALEX SMITH",
            flightNumber: "CX360",
            arrivalDate: "2026-12-26",
            arrivalLocalTime: "23:45",
            crossesMidnight: true,
            freeWaitMinutes: 90,
            nonCNContactMethod: "WhatsApp / In-app message",
            nonCNContactDetail: "Driver chat opens 2h before landing",
            support24x7EN: "+852-0000-0000"
        )
        #expect(pickup.crossesMidnight)
        #expect(pickup.noLocalPhoneSummary(.english).contains("without +86"))
        #expect(pickup.driverSignShowCardContent.noteZH?.contains("+86") == true)

        let validWaybill = LioWalletLuggageWaybill(
            orderID: "ord-sf-1",
            status: .confirmed,
            waybillNumber: "SF100000000001",
            carrierName: "SF Express",
            originLabel: "Shanghai Pudong T2 Counter",
            destinationLabel: "Fairmont Peace Hotel Front Desk",
            pickupWindowLabel: "10:00–12:00",
            promisedDeliveryLabel: "2026-12-27 18:00",
            promisedDeliveryAt: now.addingTimeInterval(3600 * 4),
            hotelCheckoutAt: now.addingTimeInterval(3600 * 24),
            handoverNote: "Hand over to hotel concierge desk."
        )
        let lateWaybill = LioWalletLuggageWaybill(
            orderID: "ord-sf-2",
            status: .quoted,
            waybillNumber: "SF100000000002",
            carrierName: "SF Express",
            originLabel: "Airport",
            destinationLabel: "Hotel Front Desk",
            pickupWindowLabel: "12:00–14:00",
            promisedDeliveryLabel: "2026-12-28 14:00",
            promisedDeliveryAt: now.addingTimeInterval(3600 * 24),
            hotelCheckoutAt: now.addingTimeInterval(3600 * 24),
            handoverNote: "Concierge pickup"
        )
        #expect(validWaybill.isDeliveryBeforeCheckoutVerified)
        #expect(!lateWaybill.isDeliveryBeforeCheckoutVerified)

        let invalidVoucher = LioWalletMerchantVoucher(
            orderID: "ord-v-bad",
            status: .confirmed,
            merchantNameZH: "茶馆",
            sixDigitCode: "12A45",
            paymentMode: .payAtVenue
        )
        #expect(invalidVoucher == nil)

        let merchantVoucher = try #require(
            LioWalletMerchantVoucher(
                orderID: "ord-v-1",
                status: .confirmed,
                merchantNameZH: "老字号裁缝铺",
                merchantNameEN: "Heritage Tailor",
                sixDigitCode: "042819",
                paymentMode: .depositPaid,
                hasRedemptionRefundConflict: true,
                redemptionNote: "Show 6-digit code at front desk."
            )
        )
        #expect(merchantVoucher.formattedCode == "042 819")
        #expect(merchantVoucher.hasRedemptionRefundConflict)

        let unknownReceipt = LioWalletReceiptRecord(
            orderID: "ord-rcpt-unknown",
            supplierOrderID: nil,
            clientRequestID: "req-idem-001",
            categoryLabel: "Hotel",
            title: "Fairmont Peace Hotel",
            status: .unknown,
            grossAmountMinor: 48300,
            currency: "USD",
            merchantOfRecord: "Nuitee / Supplier",
            sellerName: "Nuitee Connect (HK)",
            legalEntity: "HK",
            issuedAt: now,
            refundedAmountMinor: 0,
            refundStatusNote: nil
        )
        #expect(unknownReceipt.requiresUnknownHoldBanner)
        #expect(unknownReceipt.blocksRepurchase)
        #expect(!unknownReceipt.status.isConfirmed)
        #expect(unknownReceipt.allowsRefundLookupWithoutSubscription)
        #expect(LioCommerceOrderStatus.unknownHoldMessage(.chinese) == "已收到支付结果，正在等待供应商确认，请勿重复购买。")

        let paidReceipt = LioWalletReceiptRecord(
            orderID: "ord-rcpt-paid",
            supplierOrderID: nil,
            clientRequestID: "req-idem-002",
            categoryLabel: "Hotel",
            title: "Paid Not Confirmed Test",
            status: .paid,
            grossAmountMinor: 12000,
            currency: "USD",
            merchantOfRecord: "Nuitee / Supplier",
            sellerName: "Nuitee Connect (HK)",
            legalEntity: "HK",
            issuedAt: now,
            refundedAmountMinor: 0,
            refundStatusNote: nil
        )
        #expect(!paidReceipt.status.isConfirmed)
        #expect(paidReceipt.blocksRepurchase)

        // All 10 states stay present and support after-sales lookup.
        #expect(LioCommerceOrderStatus.allCases.count == 10)
        for status in LioCommerceOrderStatus.allCases {
            #expect(status.allowsAfterSalesLookup)
            #expect(status.isConfirmed == (status == .confirmed))
        }

        let snapshot = LioTravelWalletSnapshot(
            esims: [esim],
            hotels: [hotel],
            pickups: [pickup],
            waybills: [validWaybill],
            merchantVouchers: [merchantVoucher],
            receipts: [unknownReceipt, paidReceipt]
        )
        #expect(snapshot.totalItemCount == 7)
        #expect(snapshot.unknownReceipts.count == 1)
        #expect(snapshot.hasSubscriptionIndependentAfterSales)
        #expect(snapshot.auditContainsNoPII())
    }

    @Test func piiGuardBlocksPassportCardCvvAndWaybillRoomNumbers() {
        #expect(LioWalletPIIGuard.containsForbiddenPII(in: "Passport E12345678"))
        #expect(LioWalletPIIGuard.containsForbiddenPII(in: "AB1234567"))
        #expect(LioWalletPIIGuard.containsForbiddenPII(in: "CVV: 942"))
        #expect(LioWalletPIIGuard.containsForbiddenPII(in: "安全码 1234"))
        // Synthetic Luhn-valid test number built without hardcoding a real card literal.
        let testPAN = "4111" + " 1111" + " 1111" + " 1111"
        #expect(LioWalletPIIGuard.isValidLuhnPAN(testPAN))
        #expect(LioWalletPIIGuard.containsForbiddenPII(in: "card \(testPAN)"))
        // Telecom ICCID exemption only when explicitly allowed.
        let iccid = "89860012345678901234"
        #expect(LioWalletPIIGuard.isValidTelecomICCID(iccid))
        #expect(!LioWalletPIIGuard.containsForbiddenPII(in: iccid, allowTelecomICCID: true))

        // Waybills additionally forbid room numbers.
        #expect(LioWalletPIIGuard.containsForbiddenPII(in: "Deliver to Room 1208", forbidRoomNumber: true))
        #expect(LioWalletPIIGuard.containsForbiddenPII(in: "房号 806", forbidRoomNumber: true))
        #expect(LioWalletPIIGuard.containsForbiddenPII(in: "送至 1502室", forbidRoomNumber: true))
        #expect(!LioWalletPIIGuard.containsForbiddenPII(in: "Hand over to hotel concierge desk.", forbidRoomNumber: true))

        let leakyWaybill = LioWalletLuggageWaybill(
            orderID: "ord-sf-leak",
            status: .confirmed,
            waybillNumber: "SF100000000009",
            carrierName: "SF Express",
            originLabel: "PVG T2",
            destinationLabel: "Hotel Room 1208",
            pickupWindowLabel: "10:00-12:00",
            promisedDeliveryLabel: "2026-12-27 16:00",
            promisedDeliveryAt: nil,
            hotelCheckoutAt: nil,
            handoverNote: "Leave at desk"
        )
        #expect(!leakyWaybill.isPrivacySafe)
    }

    // MARK: - Hotel L2 Checkout Gate, Expiration, Confirmation & Idempotency

    @Test func hotelCommerceFeatureFlagFailsClosedByDefault() {
        let defaults = isolatedDefaults()
        #expect(!LioHotelL2Feature.isEnabled(defaults: defaults, info: nil))
        #expect(!LioHotelL2Feature.isEnabled(defaults: defaults, info: [:]))
        #expect(!LioHotelL2Feature.isEnabled(defaults: defaults, info: [LioHotelL2Feature.infoKey: "NO"]))
        #expect(!LioHotelL2Feature.isEnabled(defaults: defaults, info: [LioHotelL2Feature.infoKey: "true"]))
        #expect(!LioHotelL2Feature.isEnabled(defaults: defaults, info: [LioHotelL2Feature.infoKey: "yes"]))
        #expect(LioHotelL2Feature.isEnabled(defaults: defaults, info: [LioHotelL2Feature.infoKey: "YES"]))
        #expect(LioHotelL2Feature.infoKey == "G2CCommerceHotelEnabled")
    }

    @Test func hotelL2CheckoutEnforcesTermsExpiryIdempotencyAndUnknownLock() throws {
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        let quote = sampleL2Quote(now: now, ttl: 120, lateArrivalNoteRequired: true)
        #expect(quote.totalInclTaxesMinor == 48300)
        #expect(quote.extraAtPropertyMinor == 2500)
        #expect(quote.remainingSeconds(at: now.addingTimeInterval(55)) == 65)
        #expect(LioHotelL2Quote.formattedCountdown(seconds: 65) == "01:05")
        #expect(quote.morDisclosure(.english).contains("Nuitee / Supplier"))
        #expect(quote.morDisclosure(.english).contains("3.1.3(e)"))
        #expect(quote.morDisclosure(.chinese).contains("Apple IAP"))

        var state = LioHotelL2CheckoutState(quote: quote, clientRequestID: "req-fixed-idemp-001")
        // Unchecked terms gate blocks submission.
        #expect(!state.canSubmit(at: now))
        #expect(state.beginSubmit(at: now) == nil)

        // Late-arrival note required when cross-midnight risk is true.
        state.confirmedTerms = true
        #expect(!state.canSubmit(at: now))

        // PII in late-arrival note blocks submission.
        state.lateArrivalNote = "Arriving 01:00, passport E12345678"
        #expect(!state.canSubmit(at: now))

        // Valid late-arrival note unlocks submission while quote is active.
        state.lateArrivalNote = "Flight lands 23:45, arriving hotel ~01:00"
        #expect(state.canSubmit(at: now))

        // Expired quote blocks submission even when terms are confirmed.
        let expiredTime = now.addingTimeInterval(120)
        #expect(quote.isExpired(at: expiredTime))
        #expect(!state.canSubmit(at: expiredTime))
        #expect(state.beginSubmit(at: expiredTime) == nil)

        // Refreshing quote invalidates previous explicit confirmation.
        let freshQuote = sampleL2Quote(now: expiredTime, ttl: 300, lateArrivalNoteRequired: false)
        state.refreshQuote(freshQuote, nextClientRequestID: "req-fixed-idemp-002")
        #expect(!state.confirmedTerms)
        #expect(state.clientRequestID == "req-fixed-idemp-002")
        #expect(!state.canSubmit(at: expiredTime))

        // Explicit confirmation allows submit carrying client_request_id.
        state.confirmedTerms = true
        let submittedRequest = state.beginSubmit(at: expiredTime)
        let request = try #require(submittedRequest)
        #expect(request.clientRequestID == "req-fixed-idemp-002")
        #expect(request.acceptedTotalInclTaxesMinor == 48300)
        #expect(request.merchantOfRecord == "Nuitee / Supplier")
        #expect(request.confirmedTerms)
        #expect(state.orderStatus == .paymentPending)

        // PAID never jumps directly to CONFIRMED.
        state.markPaidAwaitingBooking()
        state.markConfirmed()
        #expect(state.orderStatus == .paid)
        #expect(!state.orderStatus.isConfirmed)

        // UNKNOWN locks repurchase completely until reconciliation resolves it.
        state.markUnknown()
        #expect(state.orderStatus.isUnknown)
        #expect(state.orderStatus.blocksRepurchase)
        #expect(!state.canSubmit(at: expiredTime))
        #expect(state.beginSubmit(at: expiredTime) == nil)

        // Reconciliation from UNKNOWN to CONFIRMED succeeds.
        state.markConfirmed()
        #expect(state.orderStatus == .confirmed)
        #expect(state.orderStatus.isConfirmed)
    }

    @Test func hotelL2CheckoutGuardsPreventIllegalTransitionsAndReset() throws {
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        let initial = sampleL2Quote(now: now, ttl: 120)
        let fresh = sampleL2Quote(now: now.addingTimeInterval(300), ttl: 600)

        // Direct transitions from .quoted cannot skip to .paid, .booking, .confirmed, .unknown, or .failed.
        var fromQuoted = LioHotelL2CheckoutState(quote: initial, clientRequestID: "req-guard-quoted")
        fromQuoted.markPaidAwaitingBooking()
        #expect(fromQuoted.orderStatus == .quoted)
        fromQuoted.markBooking()
        #expect(fromQuoted.orderStatus == .quoted)
        fromQuoted.markConfirmed()
        #expect(fromQuoted.orderStatus == .quoted)
        fromQuoted.markUnknown()
        #expect(fromQuoted.orderStatus == .quoted)
        fromQuoted.markFailed("Should be ignored from quoted")
        #expect(fromQuoted.orderStatus == .quoted)
        #expect(fromQuoted.submissionError == nil)

        // .paymentPending -> .paid works; .paymentPending -> .booking directly is rejected.
        fromQuoted.confirmedTerms = true
        let quotedSubmission = fromQuoted.beginSubmit(at: now)
        #expect(quotedSubmission != nil)
        #expect(fromQuoted.orderStatus == .paymentPending)
        fromQuoted.markBooking()
        #expect(fromQuoted.orderStatus == .paymentPending)
        fromQuoted.refreshQuote(fresh, nextClientRequestID: "req-should-not-reset")
        #expect(fromQuoted.orderStatus == .paymentPending)
        #expect(fromQuoted.clientRequestID == "req-guard-quoted")

        // .paid cannot be reset via refreshQuote or jump straight to .confirmed.
        fromQuoted.markPaidAwaitingBooking()
        #expect(fromQuoted.orderStatus == .paid)
        fromQuoted.refreshQuote(fresh, nextClientRequestID: "req-paid-reset")
        #expect(fromQuoted.orderStatus == .paid)
        #expect(fromQuoted.clientRequestID == "req-guard-quoted")
        fromQuoted.markConfirmed()
        #expect(fromQuoted.orderStatus == .paid)

        // .booking cannot be reset via refreshQuote; .confirmed is protected from refreshQuote, markFailed, markUnknown.
        fromQuoted.markBooking()
        #expect(fromQuoted.orderStatus == .booking)
        fromQuoted.refreshQuote(fresh, nextClientRequestID: "req-booking-reset")
        #expect(fromQuoted.orderStatus == .booking)
        fromQuoted.markConfirmed()
        #expect(fromQuoted.orderStatus == .confirmed)

        fromQuoted.refreshQuote(fresh, nextClientRequestID: "req-confirmed-reset")
        #expect(fromQuoted.orderStatus == .confirmed)
        #expect(fromQuoted.clientRequestID == "req-guard-quoted")
        #expect(fromQuoted.quote == initial)
        fromQuoted.markFailed("Cannot fail confirmed")
        #expect(fromQuoted.orderStatus == .confirmed)
        #expect(fromQuoted.submissionError == nil)
        fromQuoted.markUnknown()
        #expect(fromQuoted.orderStatus == .confirmed)
        fromQuoted.markPaidAwaitingBooking()
        #expect(fromQuoted.orderStatus == .confirmed)
        fromQuoted.markBooking()
        #expect(fromQuoted.orderStatus == .confirmed)

        // .unknown blocks refreshQuote, markPaidAwaitingBooking, and markBooking, but allows reconciliation to .failed -> refreshQuote.
        var fromUnknown = LioHotelL2CheckoutState(quote: initial, clientRequestID: "req-guard-unknown")
        fromUnknown.confirmedTerms = true
        let unknownSubmission = fromUnknown.beginSubmit(at: now)
        #expect(unknownSubmission != nil)
        fromUnknown.markUnknown()
        #expect(fromUnknown.orderStatus == .unknown)
        fromUnknown.refreshQuote(fresh, nextClientRequestID: "req-unknown-reset")
        #expect(fromUnknown.orderStatus == .unknown)
        #expect(fromUnknown.clientRequestID == "req-guard-unknown")
        fromUnknown.markPaidAwaitingBooking()
        #expect(fromUnknown.orderStatus == .unknown)
        fromUnknown.markBooking()
        #expect(fromUnknown.orderStatus == .unknown)

        fromUnknown.markFailed("Supplier confirmed not booked")
        #expect(fromUnknown.orderStatus == .failed)
        fromUnknown.refreshQuote(fresh, nextClientRequestID: "req-after-failed")
        #expect(fromUnknown.orderStatus == .quoted)
        #expect(fromUnknown.clientRequestID == "req-after-failed")
        #expect(!fromUnknown.confirmedTerms)
        #expect(fromUnknown.submissionError == nil)
    }

    @Test func zeroDecimalCurrenciesAndCrossCategoryUnknownBanner() {
        #expect(LioWalletReceiptRecord.formatMoney(minor: 15000, currency: "JPY") == "JPY 15000")
        #expect(LioWalletReceiptRecord.formatMoney(minor: 45000, currency: "krw") == "KRW 45000")
        #expect(LioWalletReceiptRecord.formatMoney(minor: -500, currency: "VND") == "-VND 500")
        #expect(LioWalletReceiptRecord.formatMoney(minor: 48300, currency: "USD") == "USD 483.00")

        let esimUnknown = LioWalletESIMVoucher(
            orderID: "ord-esim-unk",
            status: .unknown,
            supplierName: "eSIM Access",
            coverageLabel: "China 5 GB",
            lpaPayload: "LPA:1$smdp.example.com$CODE123",
            remainingDataMB: nil,
            totalDataMB: nil,
            expiresAt: nil,
            renewalAvailable: false
        )
        let snapshotWithESIMUnknown = LioTravelWalletSnapshot(esims: [esimUnknown])
        #expect(snapshotWithESIMUnknown.unknownReceipts.isEmpty)
        #expect(snapshotWithESIMUnknown.hasAnyUnknownStatus)

        let hotelConfirmed = LioWalletHotelConfirmation(
            orderID: "ord-h-ok",
            confirmationCode: "HTL-1",
            status: .confirmed,
            hotelNameZH: "测试酒店",
            hotelNameEN: "Test Hotel",
            addressZH: "上海市1号",
            addressEN: "1 Shanghai Rd",
            checkInDate: "2026-12-26",
            checkOutDate: "2026-12-27",
            merchantOfRecord: "Nuitee",
            sellerName: "Nuitee HK",
            foreignGuests: .unknown
        )
        #expect(!LioTravelWalletSnapshot(hotels: [hotelConfirmed]).hasAnyUnknownStatus)

        let waybillUnknown = LioWalletLuggageWaybill(
            orderID: "ord-sf-unk",
            status: .unknown,
            waybillNumber: "SF100000000003",
            carrierName: "SF Express",
            originLabel: "PVG",
            destinationLabel: "Hotel Desk",
            pickupWindowLabel: "10:00-12:00",
            promisedDeliveryLabel: "2026-12-27 12:00",
            promisedDeliveryAt: nil,
            hotelCheckoutAt: nil,
            handoverNote: "Front desk"
        )
        #expect(LioTravelWalletSnapshot(waybills: [waybillUnknown]).hasAnyUnknownStatus)
    }

    @Test func newCommerceFilesRespectOfflineLoggingAndComplianceHygiene() throws {
        let moduleRoot = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let paths = [
            "Sources/CJLioUser/Commerce/LioTravelWalletModels.swift",
            "Sources/CJLioUser/Commerce/LioTravelWalletView.swift",
            "Sources/CJLioUser/Commerce/LioHotelL2CheckoutSheet.swift",
            "Sources/CJLioUser/MyCards/LioMyCardsView.swift",
        ]
        let forbiddenTokens = [
            "URLSession", "URLRequest", "LioRelay", "LioConversation", "LioChatSession", "LioSignedChatSessions",
            "print(", "Logger(", "os_log", "NSLog", "import OSLog", "LioDiagnosticLog", "LioTimingLog",
            "isIdleTimerDisabled", "LioMeCanvas",
            "翻墙", "科学上网", "梯子", "bypass gfw", "firewall bypass",
        ]
        for path in paths {
            let source = try String(contentsOf: moduleRoot.appendingPathComponent(path), encoding: .utf8)
            let lowered = source.lowercased()
            for token in forbiddenTokens {
                #expect(!lowered.contains(token.lowercased()), "\(path) must not contain \(token)")
            }
        }

        // Verify key accessibility identifiers remain intact in LioMyCardsView & LioHotelOffersView.
        let myCards = try String(contentsOf: moduleRoot.appendingPathComponent("Sources/CJLioUser/MyCards/LioMyCardsView.swift"), encoding: .utf8)
        for id in [
            "lio.me.my-cards",
            "lio.my-cards.hotel.show",
            "lio.my-cards.clear-all",
            "lio.my-cards.local-only",
        ] {
            #expect(myCards.contains(id), "LioMyCardsView must preserve \(id)")
        }
        let walletView = try String(contentsOf: moduleRoot.appendingPathComponent("Sources/CJLioUser/Commerce/LioTravelWalletView.swift"), encoding: .utf8)
        #expect(walletView.contains("lio.my-cards.travel-wallet"))
        let hotelView = try String(contentsOf: moduleRoot.appendingPathComponent("Sources/CJLioUser/LioHotelOffersView.swift"), encoding: .utf8)
        for id in [
            "lio.hotel-search.foreign-guests",
            "lio.hotel-search.book",
            "lio.hotel-search.book-l2",
            "lio.hotel-search.driver",
        ] {
            #expect(hotelView.contains(id), "LioHotelOffersView must include \(id)")
        }
    }
}
