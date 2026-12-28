import CJTripClient
import CoreGraphics
import CryptoKit
import Foundation
import Testing
import Vision
@testable import CJLioUser

/// In-memory symmetric key store for deterministic AES-GCM vault tests (zero Keychain host dependency).
private final class InMemoryVaultKeyStore: LioVaultKeyStore, @unchecked Sendable {
    private let lock = NSLock()
    private var keys: [String: SymmetricKey] = [:]

    func readKey(accountScope: String) throws -> SymmetricKey? {
        lock.lock()
        defer { lock.unlock() }
        return keys[accountScope]
    }

    func createKey(accountScope: String) throws -> SymmetricKey {
        lock.lock()
        defer { lock.unlock() }
        let key = SymmetricKey(size: .bits256)
        keys[accountScope] = key
        return key
    }

    func removeKey(accountScope: String) throws {
        lock.lock()
        defer { lock.unlock() }
        keys.removeValue(forKey: accountScope)
    }
}

struct LioB1103SurvivalQuickWinsTests {
    // MARK: - 1. Trip Readiness Kit ("Save-to-Gap Derivation" + 10 Official-Exclusive Venues + CH/A Non-Churn)

    @Test func tripReadinessDerivesPlusOneESIMAllTenOfficialAnchorsAndDomesticFlight3CAlert() {
        let plan = LioPlanSummary(
            tripID: "trip-b110-3",
            tripVersion: 1,
            title: "Beijing & Xi'an 7 Days",
            startDate: "2026-06-10",
            undated: false,
            days: [
                .init(number: 1, date: "2026-06-10", items: [
                    .init(id: "s1", label: "故宫博物院", startTime: "09:00", endTime: nil, fixed: true),
                ]),
                .init(number: 2, date: "2026-06-11", items: [
                    .init(id: "s2", label: "中国国家博物馆", startTime: "10:00", endTime: nil, fixed: true),
                ]),
                .init(number: 3, date: "2026-06-12", items: [
                    .init(id: "s3", label: "国内航班飞往西安", startTime: "14:00", endTime: nil, fixed: true),
                ]),
                .init(number: 4, date: "2026-06-13", items: [
                    .init(id: "s4", label: "陕西历史博物馆", startTime: "09:30", endTime: nil, fixed: true),
                ]),
                .init(number: 5, date: "2026-06-14", items: []),
                .init(number: 6, date: "2026-06-15", items: []),
                .init(number: 7, date: "2026-06-16", items: []),
            ]
        )

        let unlocked = TripDeviceCapabilitySnapshot(
            hardwareIdentifier: "iPhone16,2",
            modelRegionHint: "LL/A",
            carrierLocked: false,
            hardwareSupportsESIM: true,
            osMajorVersion: 26,
            osMinorVersion: 0
        )

        let snapshot = LioTripReadinessDeriver.derive(
            plan: plan,
            profile: nil,
            device: unlocked,
            now: Date(timeIntervalSince1970: 1_780_000_000)
        )

        #expect(snapshot.tripDays == 7)
        #expect(snapshot.esimPlan.bufferedCoverageDays == 8)
        #expect(snapshot.esimPlan.recommendedTierDays == 10)
        #expect(!snapshot.esimPlan.recommendsPhysicalSIMFallback)
        #expect(snapshot.hasDomesticFlight)
        #expect(snapshot.allTenOfficialAnchors.count == 10)
        #expect(snapshot.matchedOfficialAnchors.count == 3)
        #expect(snapshot.satisfiesZeroCommissionTrustInvariant)

        // Silent CH/A mainland device switches automatically to physical SIM + compliant +86 fallback.
        let chDevice = TripDeviceCapabilitySnapshot(
            hardwareIdentifier: "iPhone16,2",
            modelRegionHint: "CH/A",
            carrierLocked: false,
            hardwareSupportsESIM: true
        )
        let chSnapshot = LioTripReadinessDeriver.derive(plan: plan, profile: nil, device: chDevice)
        #expect(chSnapshot.esimPlan.eligibility == .mainlandChinaDualPhysicalSIM)
        #expect(chSnapshot.esimPlan.recommendsPhysicalSIMFallback)
        #expect(chSnapshot.esimPlan.fallbackOptions.contains(.airportPhysicalTouristSIM))
        #expect(chSnapshot.esimPlan.fallbackOptions.contains(.compliantPlus86SecondaryNumber))
    }

    // MARK: - 2. T-72h Customs Pack: 240h Validator + NIA Official Lock + Zero Passport Collection

    @Test func t72NIAAntiPhishingLocksOfficialDomainAndSanitizesHotelCopy() {
        let verified = LioChinaReadyT72Rules.verifiedOfficialNIAURL
        #expect(verified?.host == "s.nia.gov.cn")
        #expect(LioChinaReadyT72Rules.collectsPassportNumberInApp == false)
        #expect(LioNIAFieldGuideItem.all.count == 5)

        let safe = LioChinaReadyT72Rules.safeHotelAddressCopyString(
            nameZH: "北京王府井希尔顿酒店",
            addressZH: "北京市东城区王府井东街8号"
        )
        #expect(safe == "北京王府井希尔顿酒店 · 北京市东城区王府井东街8号")

        // Hotel string containing room number or passport PII must be rejected fail-closed.
        let leakyRoom = LioChinaReadyT72Rules.safeHotelAddressCopyString(
            nameZH: "北京希尔顿酒店",
            addressZH: "东城区王府井东街8号 Room 1208"
        )
        #expect(leakyRoom == nil)
    }

    // MARK: - 3. 1.8s Captive Portal / Fake-Online Circuit Breaker State Machine

    @Test func captivePortalBreakerTripsOn1800msTimeoutRedirectsAndCaptiveHTMLAndRecoversOn200() async {
        var breaker = LioCaptivePortalBreaker(initialState: .online)
        let t0 = Date(timeIntervalSince1970: 1_780_000_000)

        // 302 airport Wi-Fi captive redirect trips immediately into Offline Survival Mode.
        let s1 = breaker.applyProbeOutcome(.redirect(statusCode: 302, location: "http://wifi.pvg.cn/login"), at: t0)
        #expect(s1 == .captiveOrDegraded(.captiveRedirect))
        #expect(breaker.usesOfflineSurvival)
        #expect(breaker.consecutiveFailures == 1)
        #expect(!breaker.canProbe(at: t0.addingTimeInterval(2.0), force: false))
        #expect(breaker.canProbe(at: t0.addingTimeInterval(2.0), force: true))

        // Slow 200 (> 1.8s) counts as fake-online timeout and increases exponential backoff.
        let t1 = t0.addingTimeInterval(6.0)
        let s2 = breaker.applyProbeOutcome(.healthy(statusCode: 200, latencySeconds: 2.1), at: t1)
        #expect(s2 == .captiveOrDegraded(.timeout1800ms))
        #expect(breaker.consecutiveFailures == 2)
        #expect(!breaker.canProbe(at: t1.addingTimeInterval(9.0), force: false))
        #expect(breaker.canProbe(at: t1.addingTimeInterval(10.5), force: false))

        // HTTP 200 HTML splash page is detected as captiveHTMLBody.
        let htmlOutcome = LioCaptivePortalBreaker.classifyHTTPResponse(
            statusCode: 200,
            contentType: "text/html; charset=utf-8",
            body: Data("<!DOCTYPE html><html><body>SMS +86 Login</body></html>".utf8),
            latencySeconds: 0.25
        )
        #expect(htmlOutcome == .captiveHTMLBody)
        let s3 = breaker.applyProbeOutcome(htmlOutcome, at: t1.addingTimeInterval(11.0))
        #expect(s3 == .captiveOrDegraded(.unexpectedCaptiveBody))

        // Real healthy response within 1.8s recovers cleanly to `.online`.
        let s4 = breaker.applyProbeOutcome(.healthy(statusCode: 204, latencySeconds: 0.35), at: t1.addingTimeInterval(35.0))
        #expect(s4 == .online)
        #expect(!breaker.usesOfflineSurvival)
        #expect(breaker.consecutiveFailures == 0)

        // System NWPathMonitor drop transitions to `.offline`.
        let s5 = breaker.applySystemPath(satisfied: false, at: t1.addingTimeInterval(40.0))
        #expect(s5 == .offline)
        #expect(breaker.usesOfflineSurvival)
    }

    @Test @MainActor func networkStatusBounded1800msProbeTripsDeterministicallyWithoutWaitingRealSeconds() async {
        let status = LioNetworkStatus(forcedOffline: false)
        #expect(!status.isOfflineSurvivalActive)

        // Probe hangs indefinitely while injected sleep resolves immediately -> trips 1.8s breaker.
        let tripped = await status.probeCaptivePortal(
            force: true,
            probe: {
                try? await Task.sleep(nanoseconds: 5_000_000_000)
                return .healthy(statusCode: 200, latencySeconds: 5.0)
            },
            sleep: { _ in
                // Deterministic zero-delay timeout trigger in test.
            }
        )
        #expect(tripped == .captiveOrDegraded(.timeout1800ms))
        #expect(status.isOfflineSurvivalActive)

        // Subsequent fast healthy probe restores online state.
        let recovered = await status.probeCaptivePortal(
            force: true,
            probe: { .healthy(statusCode: 200, latencySeconds: 0.2) },
            sleep: { _ in try await Task.sleep(nanoseconds: 5_000_000_000) }
        )
        #expect(recovered == .online)
        #expect(!status.isOfflineSurvivalActive)
    }

    // MARK: - 4. Encrypted Local Offline Credential Mirror (AES-GCM, Zero Plaintext, Zero PII)

    @Test func encryptedOfflineVaultSealsZeroPlaintextDetectsTamperAndRejectsPII() async throws {
        let dir = FileManager.default.temporaryDirectory
            .appendingPathComponent("b110-3-vault-\(UUID().uuidString)", isDirectory: true)
        defer { try? FileManager.default.removeItem(at: dir) }

        let keyStore = InMemoryVaultKeyStore()
        let vault = LioEncryptedOfflineVault(directory: dir, accountScope: "acct-alpha", keyStore: keyStore)

        let mirror = LioOfflineCredentialMirror(
            mirroredAt: Date(timeIntervalSince1970: 1_780_000_000),
            offlineLanguagePackReady: true,
            esims: [.init(orderID: "ORD-901", supplierName: "ChinaRoam", coverageLabel: "Mainland 10d", lpaPayload: "LPA:1$smdp.example.com$CODE-XYZ-99")],
            hotels: [.init(hotelNameZH: "上海静安香格里拉大酒店", hotelNameEN: "Jing An Shangri-La", addressZH: "上海市静安区延安中路1218号", checkInDate: "2026-06-10", checkOutDate: "2026-06-13")],
            pickups: []
        )

        try await vault.save(mirror)

        // Disk file MUST be ciphertext — zero plaintext strings visible on disk!
        let fileURL = await vault.ciphertextFileURL
        let rawBytes = try Data(contentsOf: fileURL)
        let rawASCII = String(decoding: rawBytes, as: UTF8.self)
        #expect(!rawASCII.contains("CODE-XYZ-99"))
        #expect(!rawASCII.contains("Shangri-La"))
        #expect(!rawASCII.contains("ORD-901"))

        // Round-trip load matches exactly.
        let loaded = try await vault.load()
        #expect(loaded == mirror)

        // Cross-account AAD mismatch MUST fail closed.
        let otherAccountVault = LioEncryptedOfflineVault(directory: dir, accountScope: "acct-beta", keyStore: keyStore)
        await #expect(throws: LioEncryptedVaultError.keyUnavailable) {
            _ = try await otherAccountVault.load()
        }

        // Tampered ciphertext MUST fail authentication tag check.
        var tampered = rawBytes
        tampered[tampered.count - 1] ^= 0xFF
        try tampered.write(to: fileURL)
        await #expect(throws: LioEncryptedVaultError.corruptOrTamperedCiphertext) {
            _ = try await vault.load()
        }

        // PII (passport number / room number) MUST be rejected before touching disk.
        let piiMirror = LioOfflineCredentialMirror(
            hotels: [.init(hotelNameZH: "Test Hotel", hotelNameEN: "Test", addressZH: "Room 808 Passport E12345678", checkInDate: "2026-06-10", checkOutDate: "2026-06-11")]
        )
        await #expect(throws: LioEncryptedVaultError.forbiddenPIIDetected) {
            try await vault.save(piiMirror)
        }

        // Clear removes both ciphertext file and Keychain key.
        try await vault.clear()
        #expect(!FileManager.default.fileExists(atPath: fileURL.path))
        #expect(try keyStore.readKey(accountScope: "acct-alpha") == nil)
    }

    // MARK: - 5. CAAC 2025-06-28 3C Power Bank Security Scanner

    @Test func powerBank3CScannerEvaluatesComplianceLimitsAndForeignOnlyMarks() {
        // 1. Clear CCC + 37Wh (<=100Wh) -> PASS
        let pass = LioPowerBank3CEvaluator.evaluate(
            LioPowerBank3CInput(rawOCRLines: ["Anker PowerCore", "10000mAh 3.7V 37Wh", "CCC CE FCC"])
        )
        #expect(pass.verdict == .pass)
        #expect(pass.has3CMark)
        #expect(pass.computedWh == 37.0)
        #expect(!pass.recommendsSFExpressShipping)

        // 2. Clear 3C + mAh/V calculation (30000mAh * 3.7V = 111Wh) -> AIRLINE APPROVAL REQUIRED
        let approval = LioPowerBank3CEvaluator.evaluate(
            LioPowerBank3CInput(rawOCRLines: ["中国强制性产品认证", "30000mAh"])
        )
        #expect(approval.verdict == .airlineApprovalRequired)
        #expect(approval.computedWh == 111.0)
        #expect(approval.usedDefault37Voltage)

        // 3. Overseas CE/FCC/UL WITHOUT 3C -> HIGH RISK CONFISCATION + SF Express + HSR note
        let no3C = LioPowerBank3CEvaluator.evaluate(
            LioPowerBank3CInput(rawOCRLines: ["20000mAh 74Wh", "CE FCC UL PSE"])
        )
        #expect(no3C.verdict == .highRiskConfiscation(.missing3CMark))
        #expect(!no3C.has3CMark)
        #expect(no3C.detectedForeignMarks.contains("CE"))
        #expect(no3C.detectedForeignMarks.contains("FCC"))
        #expect(no3C.recommendsSFExpressShipping)
        #expect(no3C.showsHSRAlternativeNote)

        // 4. > 160Wh even with 3C -> PROHIBITED
        let tooBig = LioPowerBank3CEvaluator.evaluate(
            LioPowerBank3CInput(manualCapacityWh: 180.0, manualHasClear3CMark: true)
        )
        #expect(tooBig.verdict == .highRiskConfiscation(.exceeds160WhLimit))

        // 5. Faded label -> HIGH RISK CONFISCATION
        let faded = LioPowerBank3CEvaluator.evaluate(
            LioPowerBank3CInput(manualCapacityWh: 37.0, manualHasClear3CMark: true, isFadedOrDamaged: true)
        )
        #expect(faded.verdict == .highRiskConfiscation(.fadedOrIllegibleLabel))

        // 6. Recalled batch -> PROHIBITED
        let recalled = LioPowerBank3CEvaluator.evaluate(
            LioPowerBank3CInput(manualCapacityWh: 37.0, manualHasClear3CMark: true, isRecalledModel: true)
        )
        #expect(recalled.verdict == .highRiskConfiscation(.recalledBatch))

        // 7. Store ShowCard carries clear Chinese face and localized gloss.
        let card = LioPowerBank3CEvaluator.buyCompliantPowerBankShowCard(language: .japanese)
        #expect(card.mainZH.contains("3C"))
        #expect(card.mainZH.contains("100Wh"))
        #expect(card.glossLanguage == .japanese)
        #expect(!card.travelerGloss.isEmpty)
    }

    // MARK: - 6. HSR 12306 Foreign Passport Smooth-Pass Kit + Zero-PII Dynamic Island Projection

    @Test func rail12306RedactorScrubsAllPIIAndProjectsSafeLiveActivitySnapshot() throws {
        // Contains passport number, passenger name, Chinese phone, PNR/order ID, train code, gate, coach/seat, and color.
        let rawSMS = """
        【铁路12306】旅客姓名: JOHN DOE 护照号: E87654321 订单号: E123456789 手机号: 13800138000
        您购买的 G1234 次 09:30 开 检票口 A12 05车04F号 站台绿色地标
        """
        let safe = try #require(LioRailTicketRedactor.parseSanitized(from: rawSMS))
        #expect(safe.trainCode == "G1234")
        #expect(safe.departureTimeHHmm == "09:30")
        #expect(safe.checkInGate == "A12")
        #expect(safe.coachSeatLabel == "05车 04F")
        #expect(safe.platformColor == .green)
        #expect(safe.scrubbedPIIWarningCount > 0)

        let snapshot = try safe.toLiveActivitySnapshot(language: .english)
        #expect(snapshot.kind == .transitCountdown)
        #expect(snapshot.transitCode == "G1234")
        #expect(snapshot.deepLinkURL == LioLiveActivityDeepLink.transitCountdown)

        let renderedStrings = [snapshot.primaryTitle, snapshot.secondarySubtitle ?? "", snapshot.countdownLabel].joined(separator: " ")
        #expect(!renderedStrings.contains("JOHN"))
        #expect(!renderedStrings.contains("DOE"))
        #expect(!renderedStrings.contains("E87654321"))
        #expect(!renderedStrings.contains("13800138000"))
        #expect(!LioLiveActivityPrivacyGuard.containsForbiddenPII(renderedStrings))

        // All 5 platform colors exist and have non-empty guidance in all 7 languages.
        #expect(LioRailPlatformMarkerColor.allCases.count == 5)
    }

    // MARK: - 7. ¥200 Foreign-Card 3% Fee Smart Split & Decline Rescue

    @Test func foreignCardFeeCalculatorAndPoliteSplitShowCard() {
        let under = LioForeignCardFeeCalculator.calculate(amountCNY: 200.0)
        #expect(!under.exceedsThreshold)
        #expect(under.singleChargeFeeFen == 0)
        #expect(under.feeSavedBySplitFen == 0)

        let over = LioForeignCardFeeCalculator.calculate(amountCNY: 360.0)
        #expect(over.exceedsThreshold)
        #expect(over.singleChargeFeeFen == 1_080) // ¥10.80
        #expect(over.singleChargeTotalFen == 37_080)
        #expect(over.suggestedSplitChunksFen == [18_000, 18_000])
        #expect(over.suggestedSplitChunksFen.allSatisfy { $0 <= 20_000 })
        #expect(over.feeSavedBySplitFen == 1_080)

        let large = LioForeignCardFeeCalculator.calculate(amountCNY: 550.0)
        #expect(large.splitCount == 3)
        #expect(large.suggestedSplitChunksFen.reduce(0, +) == 55_000)
        #expect(large.suggestedSplitChunksFen.allSatisfy { $0 <= 20_000 })

        let showCard = LioForeignCardFeeCalculator.politeSplitShowCard(for: over, language: .french)
        #expect(showCard.mainZH.contains("200"))
        #expect(showCard.mainZH.contains("3%"))
        #expect(showCard.detailsZH.joined().contains("¥180.00"))
        #expect(showCard.glossLanguage == .french)
        #expect(LioPaymentDeclineScenario.allCases.count == 4)
    }

    // MARK: - 8. $9.99 Business Expense Export Pack (Fail-Closed + OWASP Formula Defense + Zero PII)

    @Test func expenseExportPackFailClosedNeutralizesCSVFormulasAndRejectsPII() throws {
        // Default switch MUST be fail-closed false.
        #expect(LioExpenseExportPackFeature.isEnabled(infoValue: nil, envValue: nil) == false)
        #expect(LioExpenseExportPackFeature.isEnabled(infoValue: "NO", envValue: nil) == false)
        #expect(LioExpenseExportPackFeature.isEnabled(infoValue: nil, envValue: "off") == false)
        #expect(LioExpenseExportPackFeature.isEnabled(infoValue: "YES", envValue: nil) == true)
        #expect(LioExpenseExportPackFeature.isEnabled(infoValue: nil, envValue: "on") == true)
        #expect(LioExpenseExportPackFeature.priceUSDMinor == 999)

        let entries = [
            LioExpenseLineItem(
                id: "e1",
                dateISO: "2026-06-11",
                merchantZH: "全聚德",
                merchantEN: "=CMD|' /C calc'!A0 Quanjude",
                category: .meals,
                paymentRail: .alipayForeignCard,
                amountCNYFen: 36_000, // ¥360 -> 3% fee = ¥10.80
                memo: "+SUM(1,2) Client dinner"
            ),
            LioExpenseLineItem(
                id: "e2",
                dateISO: "2026-06-11",
                merchantZH: "滴滴出行",
                merchantEN: "DiDi Ride",
                category: .groundTransport,
                paymentRail: .wechatForeignCard,
                amountCNYFen: 6_850, // ¥68.50 -> 0% fee
                memo: "Airport transfer"
            ),
        ]

        // Enforcing feature flag fails closed when disabled.
        #expect(throws: LioExpenseExportError.packDisabled) {
            _ = try LioBusinessExpensePackGenerator.generate(
                tripLabel: "Beijing Q2",
                entries: entries,
                requireFeatureEnabled: true,
                featureEnabled: false
            )
        }

        let pack = try LioBusinessExpensePackGenerator.generate(
            tripLabel: "Beijing Q2",
            entries: entries,
            requireFeatureEnabled: true,
            featureEnabled: true
        )
        #expect(pack.itemCount == 2)
        #expect(pack.totalGrossCNYFen == 42_850)
        #expect(pack.totalForeignCardFeeCNYFen == 1_080)
        #expect(pack.disclaimer.contains("Non-Tax-Invoice Summary"))
        #expect(pack.concurCSV.contains("'=CMD"))
        #expect(pack.concurCSV.contains("'+SUM"))
        #expect(pack.expensifyCSV.contains("'=CMD"))
        #expect(pack.summaryTextEN.contains("Non-Tax-Invoice Summary"))
        #expect(pack.sha256Hex.count == 64)

        // PII in memo/merchant MUST be rejected fail-closed.
        let leaky = [
            LioExpenseLineItem(
                dateISO: "2026-06-11",
                merchantZH: "酒店",
                merchantEN: "Hotel",
                category: .lodging,
                paymentRail: .hotelOrAirDirect,
                amountCNYFen: 50_000,
                memo: "Passport E12345678 Room 808"
            ),
        ]
        #expect(throws: LioExpenseExportError.forbiddenPIIDetected) {
            _ = try LioBusinessExpensePackGenerator.generate(tripLabel: "Trip", entries: leaky)
        }

        // C06 semantic guard: ONLY confirmed, non-refunded in-app orders are mapped; unpaid/failed/refunded are excluded.
        let now = Date(timeIntervalSince1970: 1_780_000_000)
        func makeReceipt(id: String, status: LioCommerceOrderStatus, refunded: Int = 0) -> LioWalletReceiptRecord {
            LioWalletReceiptRecord(
                orderID: id,
                supplierOrderID: nil,
                clientRequestID: "req-\(id)",
                categoryLabel: "eSIM",
                title: "China 10d eSIM",
                status: status,
                grossAmountMinor: 15_000,
                currency: "CNY",
                merchantOfRecord: "G2C_US_NM",
                sellerName: "G2C_US_NM",
                legalEntity: "US_NM",
                issuedAt: now,
                refundedAmountMinor: refunded,
                refundStatusNote: nil
            )
        }
        let walletReceipts = [
            makeReceipt(id: "co_confirmed", status: .confirmed, refunded: 0),
            makeReceipt(id: "co_unpaid", status: .paymentPending, refunded: 0),
            makeReceipt(id: "co_failed", status: .failed, refunded: 0),
            makeReceipt(id: "co_partial", status: .partiallyRefunded, refunded: 5_000),
            makeReceipt(id: "co_refunded", status: .refunded, refunded: 15_000),
            makeReceipt(id: "co_confirmed_with_refund", status: .confirmed, refunded: 2_000),
        ]
        let mapped = LioBusinessExpensePackGenerator.lineItems(from: walletReceipts)
        #expect(mapped.map(\.id) == ["co_confirmed"])

        // Honest scope disclosure: explicitly states in-app orders only and no automatic personal Alipay/WeChat import.
        #expect(LioExpensePackCopy.subtitle(.english).contains("Does not auto-import personal Alipay or WeChat Pay"))
        #expect(LioExpensePackCopy.subtitle(.chinese).contains("仅导出 Go2China 站内已支付合规订单凭证"))
        #expect(LioExpensePackCopy.subtitle(.chinese).contains("不自动读取或导入个人支付宝/微信账单流水"))
        #expect(pack.summaryTextEN.contains("Taxes & Fees Breakdown: Unknown"))
    }

    // MARK: - 9. LioShareRenderer Dynamic Non-PII Attribution QR + R12 Sanitization

    @Test @MainActor func shareRendererDynamicAttributionQREncodesSafeParamsAndRejectsPII() throws {
        // Existing bare siteQRCode() remains untouched for backward compatibility.
        #expect(LioShareRenderer.siteURL == "https://go2china.space")
        #expect(LioShareRenderer.attributionURL(for: nil) == "https://go2china.space")

        let ref = LioShareAttribution.anonymousTag(salt: "opaque-session-token", card: .powerBank3C)
        #expect(ref.count == 12)

        let attribution = LioShareAttribution(
            card: .powerBank3C,
            language: .english,
            citySlug: "shanghai",
            anonymousRef: ref
        )
        let urlString = LioShareRenderer.attributionURL(for: attribution)
        #expect(urlString.hasPrefix("https://go2china.space?"))
        #expect(urlString.contains("c=3c"))
        #expect(urlString.contains("l=en"))
        #expect(urlString.contains("city=shanghai"))
        #expect(urlString.contains("r=\(ref)"))
        #expect(!LioTripPublicShowCardSanitizer.containsPrivateLeak(urlString))

        // PII / non-allowlisted city or ref MUST be dropped silently (fail-closed).
        let tainted = LioShareAttribution(
            card: .poster,
            language: .english,
            citySlug: "Room 1208 E12345678",
            anonymousRef: "john@example.com"
        )
        #expect(tainted.citySlug == nil)
        #expect(tainted.anonymousRef == nil)
        let taintedURL = LioShareRenderer.attributionURL(for: tainted)
        #expect(!taintedURL.contains("1208"))
        #expect(!taintedURL.contains("E12345678"))
        #expect(!taintedURL.contains("john"))

        // Decode actual rendered QR bitmap via Vision and verify payload matches exact attribution URL!
        let qr = try #require(LioShareRenderer.attributionQRCode(for: attribution))
        let context = try #require(CGContext(
            data: nil,
            width: 180,
            height: 180,
            bitsPerComponent: 8,
            bytesPerRow: 0,
            space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue
        ))
        context.setFillColor(CGColor(gray: 1, alpha: 1))
        context.fill(CGRect(x: 0, y: 0, width: 180, height: 180))
        context.interpolationQuality = .none
        let scale = max(1, 150 / qr.width)
        let size = qr.width * scale
        let inset = (180 - size) / 2
        context.draw(qr, in: CGRect(x: inset, y: inset, width: size, height: size))
        let request = VNDetectBarcodesRequest()
        request.symbologies = [.qr]
        try VNImageRequestHandler(cgImage: #require(context.makeImage())).perform([request])
        #expect(request.results?.map(\.payloadStringValue) == [urlString])
    }

    // MARK: - 10. 7-Language Parity & Compliance Check Across All New Copy Catalogs

    @Test func allNewCopyCatalogsSupportAllSevenLanguagesWithZeroForbiddenTerms() {
        let forbiddenSubstrings = ["911", "999", "112", "TODO", "FIXME", "TBD", "VPN", "翻墙", "梯子"]
        for language in LioLanguage.allCases {
            var samples: [String] = [
                LioReadinessCopy.kitTitle(language),
                LioReadinessCopy.derivedBadge(language),
                LioReadinessCopy.esimTierSummary(tripDays: 7, bufferDays: 8, tierDays: 10, dataGB: 15, language),
                LioReadinessCopy.fallbackHeading(.mainlandChinaDualPhysicalSIM, language),
                LioReadinessCopy.fallbackHeading(.carrierLocked, language),
                LioReadinessCopy.officialTrustSectionTitle(language),
                LioReadinessCopy.officialTrustSubtitle(language),
                LioReadinessCopy.domesticFlight3CAlert(language),
                LioCaptivePortalCopy.bannerTitle(.captiveOrDegraded(.timeout1800ms), language),
                LioCaptivePortalCopy.captiveTip(language),
                LioCaptivePortalCopy.recheckButton(language),
                LioChinaReadyT72Copy.title(language),
                LioChinaReadyT72Copy.transitSectionTitle(language),
                LioChinaReadyT72Copy.niaAntiPhishingWarning(language),
                LioChinaReadyT72Copy.offlinePrepTitle(language),
                LioPowerBank3CCopy.title(language),
                LioPowerBank3CCopy.subtitle(language),
                LioPowerBank3CCopy.verdictHeadline(.highRiskConfiscation(.missing3CMark), language),
                LioPowerBank3CCopy.sfExpressGuidance(language),
                LioPowerBank3CCopy.hsrAlternativeNote(language),
                LioPowerBank3CCopy.carryOnOnlyNote(language),
                LioRail12306Copy.title(language),
                LioRail12306Copy.fiveColorHeading(language),
                LioRail12306Copy.privacyBadge(language),
                LioPaymentRescueCopy.title(language),
                LioPaymentRescueCopy.feeFreeMessage(language),
                LioPaymentRescueCopy.showSplitCardCTA(language),
                LioExpensePackCopy.title(language),
                LioExpensePackCopy.disabledNotice(language),
                LioExpensePackCopy.nonTaxBanner(language),
                LioExpensePackCopy.piiRejectedMessage(language),
            ]
            for color in LioRailPlatformMarkerColor.allCases {
                samples.append(color.title(language))
                samples.append(color.guidance(language))
            }
            for topic in LioRail12306TroubleshootingTopic.allCases {
                samples.append(topic.title(language))
                samples.append(topic.detail(language))
            }
            for scenario in LioPaymentDeclineScenario.allCases {
                samples.append(scenario.title(language))
                samples.append(scenario.fix(language))
            }

            for text in samples {
                #expect(!text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                for forbidden in forbiddenSubstrings {
                    #expect(!text.localizedCaseInsensitiveContains(forbidden), "Forbidden token '\(forbidden)' found in: \(text)")
                }
            }
        }

        // Verify non-English locales do not silently fall back to English strings on primary titles.
        let enTitle = LioChinaReadyT72Copy.title(.english)
        for nonEN in [LioLanguage.chinese, .french, .japanese, .russian, .spanish, .korean] {
            #expect(LioChinaReadyT72Copy.title(nonEN) != enTitle)
            #expect(LioPowerBank3CCopy.title(nonEN) != LioPowerBank3CCopy.title(.english))
            #expect(LioRail12306Copy.title(nonEN) != LioRail12306Copy.title(.english))
            #expect(LioPaymentRescueCopy.title(nonEN) != LioPaymentRescueCopy.title(.english))
            #expect(LioExpensePackCopy.title(nonEN) != LioExpensePackCopy.title(.english))
        }
    }
}
