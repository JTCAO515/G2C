import Foundation
import Testing
@testable import CJLioUser

struct LioCommercePreviewModeTests {
    private func isolatedDefaults(_ suffix: String = UUID().uuidString) -> UserDefaults {
        let suite = "space.go2china.tests.commerce-preview.\(suffix)"
        let defaults = UserDefaults(suiteName: suite)!
        defaults.removePersistentDomain(forName: suite)
        return defaults
    }

    @Test func previewModeFlagFailsClosedByDefault() {
        let defaults = isolatedDefaults()
        #expect(LioCommercePreviewModeFeature.infoKey == "G2CCommercePreviewModeEnabled")
        #expect(!LioCommercePreviewModeFeature.isEnabled(defaults: defaults, info: nil))
        #expect(!LioCommercePreviewModeFeature.isEnabled(defaults: defaults, info: [:]))
        #expect(!LioCommercePreviewModeFeature.isEnabled(defaults: defaults, info: [LioCommercePreviewModeFeature.infoKey: ""]))
        #expect(!LioCommercePreviewModeFeature.isEnabled(defaults: defaults, info: [LioCommercePreviewModeFeature.infoKey: "NO"]))
        #expect(!LioCommercePreviewModeFeature.isEnabled(defaults: defaults, info: [LioCommercePreviewModeFeature.infoKey: "yes"]))
        #expect(!LioCommercePreviewModeFeature.isEnabled(defaults: defaults, info: [LioCommercePreviewModeFeature.infoKey: "true"]))
        #expect(!LioCommercePreviewModeFeature.isEnabled(defaults: defaults, info: [LioCommercePreviewModeFeature.infoKey: "$(G2C_COMMERCE_PREVIEW_MODE_ENABLED)"]))
        #expect(LioCommercePreviewModeFeature.isEnabled(defaults: defaults, info: [LioCommercePreviewModeFeature.infoKey: "YES"]))

        defaults.set(false, forKey: LioCommercePreviewModeFeature.defaultsKey)
        #expect(!LioCommercePreviewModeFeature.isEnabled(defaults: defaults, info: [LioCommercePreviewModeFeature.infoKey: "YES"]))

        defaults.set(true, forKey: LioCommercePreviewModeFeature.defaultsKey)
        #expect(LioCommercePreviewModeFeature.isEnabled(defaults: defaults, info: nil))
    }

    @Test func demoESIMPlansCoverAllRegionsAndDemoLPAParsesCleanly() throws {
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        let plans = LioCommercePreviewData.demoESIMPlans(now: now)
        #expect(!plans.isEmpty)

        for coverage in LioESIMCoverage.allCases {
            let matching = LioESIMStoreLogic.availablePlans(for: coverage, from: plans, now: now)
            #expect(!matching.isEmpty, "Missing demo plans for \(coverage.rawValue)")
            let recommended = LioESIMStoreLogic.recommendedPlanID(for: 7, coverage: coverage, plans: plans, now: now)
            #expect(recommended != nil)
            for plan in matching {
                #expect(plan.id.hasPrefix(LioCommercePreviewData.demoSampleOrderPrefix))
                #expect(plan.supplierName.contains("Preview"))
                #expect(plan.priceMinorUSD > 0)
                #expect(!plan.isExpired(at: now))
                #expect(!LioWalletPIIGuard.containsForbiddenPII(in: plan.supplierName))
            }
        }

        let parsed = try #require(LioESIMInstallHelper.parseLPA(LioCommercePreviewData.demoLPA))
        #expect(parsed.smdpAddress == "demo.example.invalid")
        #expect(parsed.activationCode == "PREVIEW-CODE-0001")
        let installURL = try #require(LioESIMInstallHelper.appleUniversalInstallURL(lpa: LioCommercePreviewData.demoLPA))
        #expect(installURL.host == "esimsetup.apple.com")
    }

    @Test func demoHotelL2QuoteTransitionsCleanlyWithoutExternalCalls() throws {
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        let offer = LioCommercePreviewData.demoHotelOffer
        let quote = LioCommercePreviewData.demoHotelL2Quote(for: offer, now: now)

        #expect(offer.id.hasPrefix(LioCommercePreviewData.demoSampleOrderPrefix))
        #expect(offer.foreignGuestVerification.isVerified)
        #expect(quote.quoteID.hasPrefix(LioCommercePreviewData.demoSampleOrderPrefix))
        #expect(quote.totalInclTaxesMinor == quote.baseAmountMinor + quote.taxesAndFeesMinor)
        #expect(quote.morDisclosure(.english).contains("3.1.3(e)"))
        #expect(!quote.isExpired(at: now))

        var state = LioHotelL2CheckoutState(quote: quote, clientRequestID: "SAMPLE-REQ-0001")
        #expect(!state.canSubmit(at: now))
        state.confirmedTerms = true
        #expect(state.canSubmit(at: now))
        let submitted = state.beginSubmit(at: now)
        let request = try #require(submitted)
        #expect(request.quoteID == quote.quoteID)
        state.markPaidAwaitingBooking()
        state.markBooking()
        state.markConfirmed()
        #expect(state.orderStatus == .confirmed)
    }

    @Test func demoWalletSnapshotCoversSixCategoriesWithZeroPIIAndPreservesEmpty() {
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        let snapshot = LioCommercePreviewData.demoWalletSnapshot(now: now)

        #expect(snapshot.esims.count == 1)
        #expect(snapshot.hotels.count == 1)
        #expect(snapshot.pickups.count == 1)
        #expect(snapshot.waybills.count == 1)
        #expect(snapshot.merchantVouchers.count == 1)
        #expect(snapshot.receipts.count == 1)
        #expect(snapshot.totalItemCount == 6)
        #expect(snapshot.auditContainsNoPII())
        #expect(snapshot.waybills[0].isDeliveryBeforeCheckoutVerified)
        #expect(snapshot.waybills[0].isPrivacySafe)
        #expect(snapshot.merchantVouchers[0].sixDigitCode.count == 6)
        #expect(snapshot.esims[0].orderID.hasPrefix(LioCommercePreviewData.demoSampleOrderPrefix))
        #expect(snapshot.hotels[0].orderID.hasPrefix(LioCommercePreviewData.demoSampleOrderPrefix))
        #expect(snapshot.pickups[0].orderID.hasPrefix(LioCommercePreviewData.demoSampleOrderPrefix))
        #expect(snapshot.waybills[0].orderID.hasPrefix(LioCommercePreviewData.demoSampleOrderPrefix))
        #expect(snapshot.merchantVouchers[0].orderID.hasPrefix(LioCommercePreviewData.demoSampleOrderPrefix))
        #expect(snapshot.receipts[0].orderID.hasPrefix(LioCommercePreviewData.demoSampleOrderPrefix))

        // Building a demo snapshot must never pollute the real empty snapshot.
        #expect(LioTravelWalletSnapshot.empty.isEmpty)
        #expect(LioTravelWalletSnapshot.empty.totalItemCount == 0)
    }

    @Test func previewServicesAndPharmacyBrightFaceAreCompleteAndSafe() {
        #expect(LioPreviewServiceKind.allCases.count == 5)
        for kind in LioPreviewServiceKind.allCases {
            #expect(!kind.title(.english).isEmpty)
            #expect(!kind.title(.chinese).isEmpty)
            #expect(!kind.subtitle(.english).isEmpty)
            #expect(!kind.subtitle(.chinese).isEmpty)
            #expect(kind.accessibilityID.hasPrefix("lio.tools.preview."))
        }

        // Transfer vehicles & pickup sign card.
        #expect(LioCommercePreviewData.transferVehicles.count == 3)
        let pickupCard = LioCommercePreviewData.transferPickupCard(
            airport: .pvg,
            flightNumber: "SM0001",
            travelerName: "SAMPLE TRAVELER",
            vehicle: LioCommercePreviewData.transferVehicles[0]
        )
        #expect(pickupCard.hasFace)
        #expect(!LioWalletPIIGuard.containsForbiddenPII(in: pickupCard.mainZH))

        // Luggage fare calculation & zero-room-number handover card.
        let fee = LioCommercePreviewData.luggageEstimateUSD(route: .airportToHotel, size: .checked, bags: 2)
        #expect(fee == 48)
        let handoverCard = LioCommercePreviewData.luggageHandoverCard(route: .airportToHotel, size: .checked, bags: 2)
        #expect(handoverCard.hasFace)
        #expect(!LioWalletPIIGuard.containsForbiddenPII(in: handoverCard.detailsZH.joined(separator: " "), forbidRoomNumber: true))

        // Insurance estimate calculation.
        #expect(LioCommercePreviewData.insuranceTiers.count == 3)
        let tier = LioCommercePreviewData.insuranceTiers[0]
        #expect(tier.estimatedTotalMinorUSD(days: 7, travelers: 2) == tier.dailyRateMinorUSD * 14)

        // Pharmacy card: pure Chinese bright face + non-diagnosis disclaimer across all 7 languages.
        for language in LioLanguage.allCases {
            let card = LioCommercePreviewData.pharmacyShowCard(
                symptoms: [.cold, .stomach],
                allergies: [.penicillin],
                language: language
            )
            let faceText = [card.brightFace.greeting, card.leadZH, card.brightFace.main, card.noteZH]
                .compactMap { $0 }
                .joined(separator: "\n") + "\n" + card.detailsZH.joined(separator: "\n")
            let hasLatin = faceText.unicodeScalars.contains { ($0.value >= 0x41 && $0.value <= 0x5A) || ($0.value >= 0x61 && $0.value <= 0x7A) }
            #expect(!hasLatin, "Pharmacy bright face must remain pure Chinese for \(language.bcp47): \(faceText)")
            #expect(card.noteZH?.contains("不是诊断") == true)
            #expect(card.noteEN?.contains("not a diagnosis") == true)
        }

        // Dining venues have valid 6-digit sample codes.
        #expect(LioCommercePreviewData.diningVenues.count == 3)
        for venue in LioCommercePreviewData.diningVenues {
            #expect(LioWalletMerchantVoucher.isValidSixDigitCode(venue.sampleVoucherCode))
            #expect(!venue.timeSlots.isEmpty)
        }
    }

    @Test func bundledReleaseNotesRespectUTF16Budget() throws {
        let book = try LioBuildUpdates.bundled.get()
        for release in book.releases {
            let zh = release.whatToTest(.chinese)
            let en = release.whatToTest(.english)
            #expect(zh.utf16.count <= 4000, "build \(release.build) zh UTF-16 length \(zh.utf16.count) exceeds 4000")
            #expect(en.utf16.count <= 4000, "build \(release.build) en UTF-16 length \(en.utf16.count) exceeds 4000")
        }
    }

    @Test func previewFilesRespectOfflineLoggingAndComplianceHygiene() throws {
        let moduleRoot = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let paths = [
            "Sources/CJLioUser/Commerce/LioCommercePreviewMode.swift",
            "Sources/CJLioUser/Commerce/LioCommercePreviewServicesViews.swift",
        ]
        let forbiddenTokens = [
            "URLSession", "URLRequest", "LioRelay", "LioConversation", "LioChatSession", "LioSignedChatSessions",
            "print(", "Logger(", "os_log", "NSLog", "import OSLog", "LioDiagnosticLog", "LioTimingLog",
            "isIdleTimerDisabled", "LioMeCanvas",
            "翻墙", "科学上网", "梯子", "bypass gfw", "firewall bypass", "vpn", "gfw", "unblock",
        ]
        for path in paths {
            let source = try String(contentsOf: moduleRoot.appendingPathComponent(path), encoding: .utf8)
            let lowered = source.lowercased()
            for token in forbiddenTokens {
                #expect(!lowered.contains(token.lowercased()), "\(path) must not contain \(token)")
            }
        }
    }
}
