import CoreGraphics
import Foundation
import Testing
@testable import CJLioUser

@MainActor
struct LioShopTests {
    private let forbiddenFraudOrAuthWords = [
        "scam", "fraud", "counterfeit", "fake", "rip-off", "ripoff", "overcharge", "authentic", "guaranteed real",
        "appraisal", "estimated value", "欺诈", "诈骗", "骗局", "假货", "高仿", "山寨", "宰客", "黑店", "保真", "鉴定为真", "估价",
    ]

    private func fullMatchedSpec(category: LioShopCategory = .electronics) -> LioShopItemSpec {
        var spec = LioShopItemSpec()
        spec.category = category
        spec.brand = "Sony"
        spec.modelOrSKU = "WH-1000XM5"
        spec.variantOrRegion = "国行"
        spec.capacityOrQty = "1套"
        spec.accessories = "充电线与收纳盒"
        for key in LioShopSpecKey.requiredForSameSpec {
            spec.setMatch(.matched, for: key)
        }
        spec.setMatch(.matched, for: .accessories)
        return spec
    }

    // MARK: - Same-spec prohibition when incomplete or mismatched

    @Test func missingOrUnconfirmedKeySpecNeverMarksSameSpec() {
        let today = LioArrivalDay("2026-12-22")!
        let departure = LioArrivalDay("2026-12-28")!

        // All 4 filled & matched -> .sameSpecCandidate
        let complete = fullMatchedSpec()
        let ok = LioShopCompareOutcome.evaluate(complete, quotedPriceCNY: Decimal(2299), departureDay: departure, today: today)
        #expect(ok.verdict == .sameSpecCandidate)
        #expect(ok.missingOrUnconfirmedSpecs.isEmpty)
        #expect(ok.mismatchedSpecs.isEmpty)

        // Each required key set to .unknown individually must block .sameSpecCandidate
        for key in LioShopSpecKey.requiredForSameSpec {
            var spec = fullMatchedSpec()
            spec.setMatch(.unknown, for: key)
            let outcome = LioShopCompareOutcome.evaluate(spec, quotedPriceCNY: Decimal(2299), departureDay: departure, today: today)
            #expect(outcome.verdict == .insufficientInfo, "Expected insufficientInfo when \(key.rawValue) is unknown")
            #expect(outcome.missingOrUnconfirmedSpecs == [key])
        }

        // Empty text even if match is accidentally marked .matched must block .sameSpecCandidate
        for key in LioShopSpecKey.requiredForSameSpec {
            var spec = fullMatchedSpec()
            spec.setValue("", for: key)
            let outcome = LioShopCompareOutcome.evaluate(spec, quotedPriceCNY: Decimal(2299), departureDay: departure, today: today)
            #expect(outcome.verdict == .insufficientInfo, "Expected insufficientInfo when \(key.rawValue) text is empty")
            #expect(outcome.missingOrUnconfirmedSpecs == [key])
        }

        // Direct property assignment of zero-width / format / control chars bypassing setValue must never pass
        for payload in ["\u{200B}", "\u{202E}", "\u{200B}\u{FEFF}\u{0000} \t\n"] {
            for key in LioShopSpecKey.requiredForSameSpec {
                var spec = fullMatchedSpec()
                switch key {
                case .brand: spec.brand = payload
                case .model: spec.modelOrSKU = payload
                case .variant: spec.variantOrRegion = payload
                case .capacity: spec.capacityOrQty = payload
                case .accessories: spec.accessories = payload
                }
                let outcome = LioShopCompareOutcome.evaluate(spec, quotedPriceCNY: Decimal(2299), departureDay: departure, today: today)
                #expect(outcome.verdict == .insufficientInfo, "Expected insufficientInfo for invisible \(key.rawValue) payload")
                #expect(outcome.missingOrUnconfirmedSpecs == [key])
            }
        }

        // Mismatch on any key spec or accessories -> .similarOnly
        for key in LioShopSpecKey.allCases {
            var spec = fullMatchedSpec()
            spec.setMatch(.mismatched, for: key)
            let outcome = LioShopCompareOutcome.evaluate(spec, quotedPriceCNY: Decimal(2299), departureDay: departure, today: today)
            #expect(outcome.verdict == .similarOnly, "Expected similarOnly when \(key.rawValue) is mismatched")
            #expect(outcome.mismatchedSpecs == [key])
        }
    }

    // MARK: - Higher price stays neutral (never asserts fraud)

    @Test func higherQuoteShowsObjectiveDeltaWithoutFraudLanguage() {
        var spec = fullMatchedSpec()
        spec.referencePriceText = "¥1999"
        let today = LioArrivalDay("2026-12-22")!
        let departure = LioArrivalDay("2026-12-28")!

        let outcome = LioShopCompareOutcome.evaluate(spec, quotedPriceCNY: Decimal(2499), departureDay: departure, today: today)
        let comparison = outcome.priceComparison
        #expect(comparison?.relation == .higher)
        #expect(comparison?.deltaCNY == Decimal(500))

        for language in [LioLanguage.english, .chinese] {
            let text = [
                outcome.verdictTitle(language),
                outcome.verdictSummary(language),
                comparison?.message(language) ?? "",
                outcome.reviewReminders(language).joined(separator: " "),
            ].joined(separator: "\n").lowercased()
            #expect(text.contains("¥500"))
            for banned in forbiddenFraudOrAuthWords {
                #expect(!text.contains(banned), "Forbidden phrase '\(banned)' found in: \(text)")
            }
        }
        #expect(comparison?.message(.chinese).contains("版本") == true)
        #expect(comparison?.message(.chinese).contains("保修") == true)
        #expect(comparison?.message(.chinese).contains("税费") == true)
        #expect(comparison?.message(.chinese).contains("离境") == true)

        // Lower & equal relations work cleanly too
        spec.referencePriceText = "¥2600"
        let lower = LioShopCompareOutcome.evaluate(spec, quotedPriceCNY: Decimal(2499), departureDay: departure, today: today)
        #expect(lower.priceComparison?.relation == .lower)
        #expect(lower.priceComparison?.deltaCNY == Decimal(-101))

        spec.referencePriceText = "¥2499"
        let equal = LioShopCompareOutcome.evaluate(spec, quotedPriceCNY: Decimal(2499), departureDay: departure, today: today)
        #expect(equal.priceComparison?.relation == .equal)
        #expect(equal.priceComparison?.deltaCNY == Decimal(0))
    }

    // MARK: - Crafts / tea / jade / luxury checkpoints only (no authentication or appraisal)

    @Test func restrictedCategoriesGiveObjectiveCheckpointsWithoutAuthOrAppraisal() {
        let today = LioArrivalDay("2026-12-22")!
        for category in [LioShopCategory.craftTeaJade, .luxury] {
            #expect(category.isAuthenticityRestricted)
            var spec = fullMatchedSpec(category: category)
            spec.referencePriceText = "¥880"
            let outcome = LioShopCompareOutcome.evaluate(spec, quotedPriceCNY: Decimal(1200), departureDay: nil, today: today)

            let checkpointsEN = outcome.authenticityCheckpoints(.english)
            let checkpointsZH = outcome.authenticityCheckpoints(.chinese)
            #expect(checkpointsEN.count >= 3)
            #expect(checkpointsZH.count >= 3)
            #expect(checkpointsEN.last?.contains("cannot authenticate") == true)
            #expect(checkpointsZH.last?.contains("无法凭图片判断") == true)
            #expect(checkpointsZH.joined(separator: " ").contains("材质"))

            for text in checkpointsEN.dropLast() + checkpointsZH.dropLast() {
                let lowered = text.lowercased()
                for banned in forbiddenFraudOrAuthWords {
                    #expect(!lowered.contains(banned), "Forbidden phrase '\(banned)' in \(text)")
                }
            }
            // Disclaimer lines may only state the refusal — never positive authenticity or appraisal claims.
            for disclaimer in [checkpointsEN.last ?? "", checkpointsZH.last ?? ""] {
                let lowered = disclaimer.lowercased()
                for forbiddenClaim in ["scam", "fraud", "fake", "counterfeit", "guaranteed real", "保真", "鉴定为真", "欺诈", "假货"] {
                    #expect(!lowered.contains(forbiddenClaim), "Forbidden claim '\(forbiddenClaim)' in \(disclaimer)")
                }
            }
        }
    }

    // MARK: - Departure timing check

    @Test func departureDateChecksCoverAllBoundaries() {
        let today = LioArrivalDay("2026-12-22")!
        let departure = LioArrivalDay("2026-12-28")!

        #expect(LioShopDepartureCheck.evaluate(departureDay: nil, estimatedArrivalDay: departure, today: today) == .missingDepartureDate)
        #expect(LioShopDepartureCheck.evaluate(departureDay: departure, estimatedArrivalDay: nil, today: today) == .missingArrivalDate)
        #expect(LioShopDepartureCheck.evaluate(departureDay: departure, estimatedArrivalDay: LioArrivalDay("2026-12-21")!, today: today) == .arrivalDatePassed)

        let timely = LioShopDepartureCheck.evaluate(departureDay: departure, estimatedArrivalDay: LioArrivalDay("2026-12-25")!, today: today)
        #expect(timely == .fitsBeforeDeparture(daysBuffer: 3))
        #expect(timely.isTimely)

        let sameDay = LioShopDepartureCheck.evaluate(departureDay: departure, estimatedArrivalDay: departure, today: today)
        #expect(sameDay == .arrivesOnDepartureDay)
        #expect(!sameDay.isTimely)

        let late = LioShopDepartureCheck.evaluate(departureDay: departure, estimatedArrivalDay: LioArrivalDay("2026-12-30")!, today: today)
        #expect(late == .afterDeparture(daysLate: 2))
        #expect(!late.isTimely)
    }

    // MARK: - Deterministic Chinese keyword builder & control-char sanitization

    @Test func keywordGeneratorSanitizesControlCharsAndBoundsCount() {
        let dirty = "So\u{0000}ny\u{0007}\u{202E}\u{200B}\n\t  WH-1000XM5\r\n"
        #expect(LioShopKeywords.sanitizeField(dirty) == "Sony WH-1000XM5")

        var spec = LioShopItemSpec()
        spec.setValue("So\u{0000}ny\u{202E}", for: .brand)
        spec.setValue("WH-1000XM5\n\u{200B}", for: .model)
        spec.setValue("国行\u{0008}", for: .variant)
        spec.setValue("黑色\t1套", for: .capacity)

        let keywords = LioShopKeywords.generate(from: spec, barcodes: ["6901234567890"])
        #expect((1...4).contains(keywords.count))
        for keyword in keywords {
            #expect(keyword.count <= LioShopKeywords.maxKeywordLength)
            #expect(!keyword.unicodeScalars.contains { scalar in
                let category = scalar.properties.generalCategory
                return category == .control || category == .format
            })
        }
        #expect(keywords.first == "Sony WH-1000XM5 国行 黑色 1套")
        #expect(keywords.contains("Sony WH-1000XM5"))
        #expect(Set(keywords).count == keywords.count)

        // Empty spec + barcode fallback
        let fallback = LioShopKeywords.generate(from: LioShopItemSpec(), barcodes: ["6901234567890"])
        #expect(fallback == ["6901234567890"])

        // Completely empty
        #expect(LioShopKeywords.generate(from: LioShopItemSpec(), barcodes: []).isEmpty)

        // Live editing preserves a single trailing space for multi-word typing while stripping control/format chars
        var live = LioShopItemSpec()
        live.setValue("Apple ", for: .brand, trimWhitespace: false)
        #expect(live.brand == "Apple ")
        live.setValue("Apple Watch", for: .brand, trimWhitespace: false)
        #expect(live.brand == "Apple Watch")
        live.setValue("La  Mer\u{200B} ", for: .model, trimWhitespace: false)
        #expect(live.modelOrSKU == "La Mer ")
        live.setValue("HK\nedition ", for: .variant, trimWhitespace: false)
        #expect(live.variantOrRegion == "HK edition ")
        live.setValue("   \u{200B}", for: .capacity, trimWhitespace: false)
        #expect(live.capacityOrQty.isEmpty)
        #expect(live.itemDisplayLabel == "Apple Watch La Mer HK edition")
        #expect(LioShopKeywords.generate(from: live).first == "Apple Watch La Mer HK edition")
    }

    // MARK: - On-device OCR classification & ROI conversion

    @Test func ocrClassificationLeavesAllLinesUnconfirmedAndFlipsCropOrigin() {
        let lines = LioShopOCR.classifyLines([
            "SONY",
            "WH-1000XM5\u{200B}",
            "国行",
            "256GB",
            "256GB",
            "",
        ])
        #expect(lines.count == 4)
        #expect(lines.allSatisfy { !$0.isConfirmed })
        #expect(lines[0].suggestedField == .brand)
        #expect(lines[1].text == "WH-1000XM5")
        #expect(lines[1].suggestedField == .model)
        #expect(lines[2].suggestedField == .variant)
        #expect(lines[3].suggestedField == .capacity)

        // Applying an OCR line marks that line applied while keeping specMatches unconfirmed (.unknown)
        var draft = LioShopDraft()
        draft.ocrLines = lines
        draft.spec.setMatch(.matched, for: .model)
        draft.applyOCRLine(lines[1], to: .model)
        #expect(draft.spec.modelOrSKU == "WH-1000XM5")
        #expect(draft.ocrLines[1].isConfirmed)
        #expect(draft.spec.match(for: .model) == .unknown)

        // Vision ROI flips top-left y to bottom-left origin
        let crop = LioScanCrop(normalizedRect: CGRect(x: 0.1, y: 0.2, width: 0.5, height: 0.3))!
        let roi = LioShopOCR.visionRegionOfInterest(for: crop)
        #expect(abs(roi.origin.x - 0.1) < 0.0001)
        #expect(abs(roi.origin.y - 0.5) < 0.0001)
        #expect(abs(roi.width - 0.5) < 0.0001)
        #expect(abs(roi.height - 0.3) < 0.0001)
    }

    // MARK: - Currency conversion reuse

    @Test func currencyConversionReusesLioCurrencyRatesAndNeverInventsOfflineRates() async throws {
        var spec = fullMatchedSpec()
        spec.displayCurrency = .usd

        // No rates snapshot -> nil
        #expect(spec.convertedAmount(for: Decimal(800), using: nil) == nil)
        #expect(spec.formattedConvertedQuote(quotedPriceCNY: Decimal(800), using: nil) == nil)

        let rates = try await LioCurrencyRates.fixture()
        // Fixture: CNY=8, USD=1.25 -> 800 CNY = 125 USD
        #expect(spec.convertedAmount(for: Decimal(800), using: rates) == Decimal(125))
        #expect(spec.formattedConvertedQuote(quotedPriceCNY: Decimal(800), using: rates) == "USD 125.00")
    }

    // MARK: - Staff inquiry card

    @Test func staffInquiryCardContainsFourRequiredQuestions() {
        let spec = fullMatchedSpec()
        let content = LioShopInquiryCard.content(spec: spec, quotedPriceCNY: Decimal(2299), barcodes: ["6901234567890"])
        let zh = content.detailsZH.joined(separator: "\n")
        #expect(zh.contains("小票") || zh.contains("发票"))
        #expect(zh.contains("含税"))
        #expect(zh.contains("国际保修"))
        #expect(zh.contains("退换"))
        #expect(content.leadZH?.contains("¥2299") == true)
        for text in [content.leadZH ?? "", content.mainZH, zh, content.english.joined(separator: " ")] {
            let lowered = text.lowercased()
            for banned in forbiddenFraudOrAuthWords {
                #expect(!lowered.contains(banned), "Forbidden phrase '\(banned)' in card: \(text)")
            }
        }
    }

    // MARK: - Gift picker (1 primary + 1 alternative, pure memory)

    @Test func giftRecommenderReturnsTwoDistinctTradeoffOptionsRespectingLimits() {
        for relation in LioShopGiftRequest.RecipientRelation.allCases {
            for budget in LioShopGiftRequest.BudgetBand.allCases {
                let request = LioShopGiftRequest(
                    relation: relation,
                    budget: budget,
                    constraints: [.carryOnOnly, .fragileSensitive, .noLiquids]
                )
                let plan = LioShopGiftRecommender.suggest(for: request)
                #expect(plan.primary.titleZH != plan.alternative.titleZH)
                #expect(plan.primary.tradeoffZH != plan.alternative.tradeoffZH)
                #expect(!plan.primary.containsLiquid && !plan.alternative.containsLiquid)
                #expect(!plan.primary.isFragile && !plan.alternative.isFragile)
            }
        }
        #expect(LioShopGiftPlan.privacyNotice(.chinese).contains("不会保存到 Lio 记忆"))
        #expect(LioShopGiftPlan.privacyNotice(.english).contains("not saved to Lio memory"))
    }

    // MARK: - Pure in-memory session switch & reset on account switch / revoke

    @Test func modeSwitchingPreservesShopDraftAndResetClearsAllMemoryState() async {
        let session = LioScanSession(initialMode: .shop)
        let asset = LioScanAsset(
            source: .photoLibrary,
            jpegData: Data([0xff, 0xd8, 0xff, 0xe0]),
            pixelSize: CGSize(width: 640, height: 480),
            detectedBarcodes: ["6901234567890"],
            recognizedTextLines: ["SONY", "WH-1000XM5"]
        )
        session.setAsset(asset)
        session.updateDraft(for: .shop) { draft in
            draft.shopQuotedPriceText = "¥2299"
            draft.shopNote = "Duty-free"
            draft.shopDraft.spec = fullMatchedSpec()
            draft.shopDraft.ocrLines = LioShopOCR.classifyLines(asset.recognizedTextLines)
            draft.shopDraft.referenceImageData = Data([0x01, 0x02, 0x03])
            draft.shopDraft.giftRequest = LioShopGiftRequest(relation: .parents, budget: .from300To800, constraints: [.carryOnOnly])
            draft.shopDraft.giftPlan = LioShopGiftRecommender.suggest(for: draft.shopDraft.giftRequest)
            draft.shopDraft.activeSubpanel = .compare
        }

        // Switching modes preserves full in-memory shopDraft with zero network/upload
        session.switchMode(to: .askLio)
        session.switchMode(to: .menu)
        session.switchMode(to: .shop)
        let retained = session.draft(for: .shop)
        #expect(retained.shopDraft.referenceImageData == Data([0x01, 0x02, 0x03]))
        #expect(retained.shopDraft.giftPlan != nil)
        #expect(retained.shopDraft.spec.brand == "Sony")
        #expect(retained.shopDraft.ocrLines.count == 2)
        #expect(retained.shopDraft.activeSubpanel == .compare)

        // Revocation / account switch via LioScanMediaAdoptionState.retireAll clears everything immediately
        var adoption = LioScanMediaAdoptionState()
        let pending = adoption.begin()
        adoption.retireAll(in: session)

        let cleared = session.draft(for: .shop)
        #expect(cleared == LioScanModeDraft())
        #expect(cleared.shopDraft.referenceImageData == nil)
        #expect(cleared.shopDraft.giftPlan == nil)
        #expect(cleared.shopDraft.ocrLines.isEmpty)
        #expect(cleared.shopDraft.spec == LioShopItemSpec())
        #expect(session.asset == nil)

        // Stale adoption completion after revoke cannot repopulate session
        let committed = adoption.commit(pending, asset: asset, to: session, isCurrent: true, allowsAIProcessing: true)
        #expect(!committed)
        #expect(session.asset == nil)
    }

    // MARK: - P1 regression gates (OCR token race, Face to Face gate, external reset sheet dismissal)

    @Test func ocrRequestGateRejectsStaleAndCancelledCompletions() {
        var gate = LioShopOCRRequestGate()

        // Request A cancelled by onDisappear / asset change must never commit
        let requestA = gate.begin()
        #expect(gate.isScanning)
        gate.cancel()
        #expect(!gate.isScanning)
        let commitCancelled = gate.shouldCommit(requestA, isCurrent: true, allowsAIProcessing: true, assetMatches: true, cropMatches: true)
        #expect(!commitCancelled)

        // Request A arriving late after Request B starts must neither commit nor clear B's loading state
        let stale = gate.begin()
        let latest = gate.begin()
        let commitStale = gate.shouldCommit(stale, isCurrent: true, allowsAIProcessing: true, assetMatches: true, cropMatches: true)
        #expect(!commitStale)
        #expect(gate.isScanning)
        #expect(gate.activeRequest == latest)

        // Matching latest token commits and clears loading state
        let commitLatest = gate.shouldCommit(latest, isCurrent: true, allowsAIProcessing: true, assetMatches: true, cropMatches: true)
        #expect(commitLatest)
        #expect(!gate.isScanning)
        #expect(gate.activeRequest == nil)

        // Crop/asset/consent mismatch rejects latest token and stops scanning
        let mismatched = gate.begin()
        let commitMismatched = gate.shouldCommit(mismatched, isCurrent: true, allowsAIProcessing: true, assetMatches: true, cropMatches: false)
        #expect(!commitMismatched)
        #expect(!gate.isScanning)
        #expect(gate.activeRequest == nil)
    }

    @Test func faceToFaceGateBlocksDismissAndRouteOpenWhenUnavailable() {
        var routeOpened = false
        let blocked = LioShopFaceToFaceAction.perform(canOpen: { false }) {
            routeOpened = true
            return true
        }
        #expect(!blocked)
        #expect(!routeOpened)

        let routerDeclined = LioShopFaceToFaceAction.perform(canOpen: { true }) {
            false
        }
        #expect(!routerDeclined)

        let allowed = LioShopFaceToFaceAction.perform(canOpen: { true }) {
            routeOpened = true
            return true
        }
        #expect(allowed)
        #expect(routeOpened)

        #expect(!LioFaceToFaceFeature.enabled(infoValue: nil))
        #expect(!LioFaceToFaceFeature.enabled(infoValue: "NO"))
        #expect(LioFaceToFaceFeature.enabled(infoValue: "YES"))
        #expect(!LioScanDependencies.localOnly(aiProcessingAllowed: { true }).canOpenFaceToFace())
    }

    @Test func externalResetAndAssetReplacementDismissOpenScanSheets() {
        let session = LioScanSession(initialMode: .shop)
        let first = LioScanAsset(source: .photoLibrary, jpegData: Data([0xff, 0xd8]), pixelSize: CGSize(width: 100, height: 100))
        let second = LioScanAsset(source: .photoLibrary, jpegData: Data([0xff, 0xd9]), pixelSize: CGSize(width: 100, height: 100))
        session.setAsset(first)

        var sheets = LioScanSheetState(showsOrderCard: true, showsShopInquiryCard: true)
        var adoption = LioScanMediaAdoptionState()
        adoption.retireAll(in: session)
        sheets.handleAssetChange(newAssetID: session.asset?.id)
        #expect(session.asset == nil)
        #expect(!sheets.showsOrderCard)
        #expect(!sheets.showsShopInquiryCard)

        // Direct session.reset() path also clears both sheets
        session.setAsset(first)
        sheets = LioScanSheetState(showsOrderCard: true, showsShopInquiryCard: true)
        session.reset()
        sheets.handleAssetChange(newAssetID: session.asset?.id)
        #expect(!sheets.showsOrderCard)
        #expect(!sheets.showsShopInquiryCard)

        // Replacing photo A with photo B clears stale sheets from photo A
        session.setAsset(first)
        sheets = LioScanSheetState(showsOrderCard: true, showsShopInquiryCard: true)
        session.setAsset(second)
        sheets.handleAssetChange(newAssetID: session.asset?.id)
        #expect(!sheets.showsOrderCard)
        #expect(!sheets.showsShopInquiryCard)
    }

    // MARK: - Zero memory writes, zero persistence, zero third-party network calls

    @Test func shopAndScanModulesContainZeroPersistenceMemoryOrNetworkCalls() throws {
        let sourcesRoot = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Sources/CJLioUser")
        let shopFiles = try FileManager.default.contentsOfDirectory(
            at: sourcesRoot.appendingPathComponent("Shop"),
            includingPropertiesForKeys: nil
        ).filter { $0.pathExtension == "swift" }
        #expect(shopFiles.count == 5)

        let scanFiles = try FileManager.default.contentsOfDirectory(
            at: sourcesRoot.appendingPathComponent("Scan"),
            includingPropertiesForKeys: nil
        ).filter { $0.pathExtension == "swift" }
        #expect(scanFiles.count == 4)

        let forbiddenTokens = [
            "CJMemoryClient",
            "LioShowCardDetailsStore",
            "LioDietaryNeed",
            "LioFoodAllergen",
            "LioAllergyOffer",
            "LioMyCardsStore",
            "UserDefaults",
            "FileManager",
            "Keychain",
            "SecItem",
            "URLSession",
            "URLRequest",
            "WKWebView",
            "SFSafariViewController",
            "Link(",
            ".write(to:",
        ]
        for file in shopFiles {
            let source = try String(contentsOf: file, encoding: .utf8)
            for token in forbiddenTokens + ["openURL("] {
                #expect(!source.contains(token), "\(file.lastPathComponent) must not reference \(token)")
            }
        }
        for file in scanFiles {
            let source = try String(contentsOf: file, encoding: .utf8)
            for token in forbiddenTokens {
                #expect(!source.contains(token), "\(file.lastPathComponent) must not reference \(token)")
            }
            if source.contains("openURL(") {
                #expect(file.lastPathComponent == "LioScanView.swift")
                #expect(source.contains("UIApplication.openSettingsURLString"))
            }
        }
    }

    // MARK: - 7-language coverage & pure-Chinese show card invariant

    @Test func shopCopyAndModelsCoverAllSevenLanguages() {
        let today = LioArrivalDay("2026-12-22")!
        let departure = LioArrivalDay("2026-12-28")!
        var higherSpec = fullMatchedSpec()
        higherSpec.referencePriceText = "¥1999"
        let higherOutcome = LioShopCompareOutcome.evaluate(higherSpec, quotedPriceCNY: Decimal(2499), departureDay: departure, today: today)
        var diffSpec = fullMatchedSpec()
        diffSpec.setMatch(.mismatched, for: .variant)
        diffSpec.setMatch(.mismatched, for: .capacity)
        let diffOutcome = LioShopCompareOutcome.evaluate(diffSpec, quotedPriceCNY: Decimal(2499), departureDay: departure, today: today)
        let emptyOutcome = LioShopCompareOutcome.evaluate(LioShopItemSpec(), quotedPriceCNY: nil, departureDay: nil, today: today)

        for language in LioLanguage.allCases {
            for category in LioShopCategory.allCases {
                #expect(!category.title(language).isEmpty)
                let checkpoints = category.objectiveCheckpoints(language)
                let body = category.isAuthenticityRestricted ? Array(checkpoints.dropLast()) : checkpoints
                for checkpoint in body {
                    #expect(!checkpoint.isEmpty)
                    for banned in forbiddenFraudOrAuthWords {
                        #expect(!checkpoint.lowercased().contains(banned), "Forbidden '\(banned)' in \(language.bcp47): \(checkpoint)")
                    }
                }
                if category.isAuthenticityRestricted, let disclaimer = checkpoints.last {
                    #expect(!disclaimer.isEmpty)
                    for forbiddenClaim in ["scam", "fraud", "fake", "counterfeit", "guaranteed real", "保真", "鉴定为真", "欺诈", "假货"] {
                        #expect(!disclaimer.lowercased().contains(forbiddenClaim), "Forbidden claim '\(forbiddenClaim)' in \(language.bcp47): \(disclaimer)")
                    }
                }
            }
            for key in LioShopSpecKey.allCases {
                #expect(!key.title(language).isEmpty)
                #expect(!key.placeholder(language).isEmpty)
            }
            for match in LioShopSpecMatch.allCases { #expect(!match.title(language).isEmpty) }
            for tri in LioShopTriState.allCases { #expect(!tri.title(language).isEmpty) }
            for panel in LioShopSubpanel.allCases { #expect(!panel.title(language).isEmpty) }

            for outcome in [higherOutcome, diffOutcome, emptyOutcome] {
                #expect(!outcome.verdictTitle(language).isEmpty)
                #expect(!outcome.verdictSummary(language).isEmpty)
                for reminder in outcome.reviewReminders(language) {
                    #expect(!reminder.isEmpty)
                    for banned in forbiddenFraudOrAuthWords {
                        #expect(!reminder.lowercased().contains(banned), "Forbidden '\(banned)' in \(language.bcp47): \(reminder)")
                    }
                }
            }
            #expect(higherOutcome.priceComparison?.message(language).contains("¥500") == true)
            #expect(!LioShopKeywords.usageHint(language).isEmpty)
            #expect(!LioShopGiftPlan.privacyNotice(language).isEmpty)

            for relation in LioShopGiftRequest.RecipientRelation.allCases {
                #expect(!relation.title(language).isEmpty)
                for budget in LioShopGiftRequest.BudgetBand.allCases {
                    #expect(!budget.title(language).isEmpty)
                    let plan = LioShopGiftRecommender.suggest(
                        for: LioShopGiftRequest(relation: relation, budget: budget, constraints: [.checkedBagAllowed])
                    )
                    for option in [plan.primary, plan.alternative] {
                        #expect(!option.title(language).isEmpty)
                        #expect(!option.why(language).isEmpty)
                        #expect(!option.tradeoff(language).isEmpty)
                        #expect(!option.packingNote(language).isEmpty)
                        #expect(!option.budgetHint(language).isEmpty)
                        if language != .english && language != .chinese {
                            #expect(option.title(language) != option.titleEN)
                            #expect(option.why(language) != option.whyEN)
                        }
                    }
                }
            }
            for limit in LioShopGiftRequest.LuggageConstraint.allCases { #expect(!limit.title(language).isEmpty) }

            let uiStrings = [
                LioShopCopy.detectedBarcodesTitle(language),
                LioShopCopy.noBarcodeFound(language),
                LioShopCopy.detectedTextLinesTitle(language),
                LioShopCopy.rescanText(language),
                LioShopCopy.scanSelection(language),
                LioShopCopy.noTextLinesDetected(language),
                LioShopCopy.tapOCRLineHint(language),
                LioShopCopy.applied(language),
                LioShopCopy.itemCategory(language),
                LioShopCopy.storeQuoteCNY(language),
                LioShopCopy.storeQuotePlaceholder(language),
                LioShopCopy.referenceCurrency(language),
                LioShopCopy.convertedQuote("USD 10.00", date: "2026-12-22", language: language),
                LioShopCopy.noOfflineRates(language),
                LioShopCopy.chineseSearchPhrases(language),
                LioShopCopy.emptyKeywordsHint(language),
                LioShopCopy.copied(language),
                LioShopCopy.copy(language),
                LioShopCopy.notesPlaceholder(language),
                LioShopCopy.referenceSectionTitle(language),
                LioShopCopy.referenceSectionHint(language),
                LioShopCopy.inStoreLabel(language),
                LioShopCopy.referenceLabel(language),
                LioShopCopy.addReferenceScreenshot(language),
                LioShopCopy.changeScreenshot(language),
                LioShopCopy.remove(language),
                LioShopCopy.referencePricePlaceholder(language),
                LioShopCopy.noneSelected(language),
                LioShopCopy.specChecklistTitle(language),
                LioShopCopy.termsAndTimingTitle(language),
                LioShopCopy.taxIncluded(language),
                LioShopCopy.internationalWarranty(language),
                LioShopCopy.officialInvoice(language),
                LioShopCopy.departureDateReadOnly(language),
                LioShopCopy.notSet(language),
                LioShopCopy.checkArrivalToggle(language),
                LioShopCopy.estimatedArrival(language),
                LioShopCopy.objectiveCheckpoints(language),
                LioShopCopy.showInquiryCard(language),
                LioShopCopy.referenceLoadError(language),
                LioShopCopy.inquirySheetTitle(language),
                LioShopCopy.openFaceToFace(language),
                LioShopCopy.faceToFaceUnavailable(language),
                LioShopCopy.giftWhoFor(language),
                LioShopCopy.giftBudget(language),
                LioShopCopy.giftPackingLimits(language),
                LioShopCopy.giftSuggestButton(language),
                LioShopCopy.giftClear(language),
                LioShopCopy.giftPrimaryPick(language),
                LioShopCopy.giftAlternativePick(language),
                LioShopCopy.giftTradeoffLine("x", language: language),
                LioShopCopy.giftPackingLine("y", language: language),
            ]
            for value in uiStrings {
                #expect(!value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, "empty shop copy for \(language.bcp47)")
            }
        }

        // CLDR plural checks for departure timing
        #expect(LioShopDepartureCheck.fitsBeforeDeparture(daysBuffer: 1).message(.russian).contains("1 день"))
        #expect(LioShopDepartureCheck.fitsBeforeDeparture(daysBuffer: 2).message(.russian).contains("2 дня"))
        #expect(LioShopDepartureCheck.fitsBeforeDeparture(daysBuffer: 5).message(.russian).contains("5 дней"))
        #expect(LioShopDepartureCheck.fitsBeforeDeparture(daysBuffer: 21).message(.russian).contains("21 день"))
        #expect(LioShopDepartureCheck.afterDeparture(daysLate: 1).message(.french).contains("1 jour"))
        #expect(LioShopDepartureCheck.afterDeparture(daysLate: 3).message(.french).contains("3 jours"))
        #expect(LioShopDepartureCheck.afterDeparture(daysLate: 1).message(.spanish).contains("1 día"))
        #expect(LioShopDepartureCheck.afterDeparture(daysLate: 3).message(.spanish).contains("3 días"))
    }

    @Test func shopInquiryCardBrightFaceStaysPureChineseAcrossAllSevenLanguages() {
        let emptySpec = LioShopItemSpec()
        let baselineEmpty = LioShopInquiryCard.content(spec: emptySpec, quotedPriceCNY: nil, barcodes: [])
        let specWithQuote = fullMatchedSpec()
        let baselineQuote = LioShopInquiryCard.content(spec: specWithQuote, quotedPriceCNY: Decimal(2299), barcodes: ["6901234567890"])

        for language in LioLanguage.allCases {
            let emptyCard = LioShopInquiryCard.content(spec: emptySpec, quotedPriceCNY: nil, barcodes: [], language: language)
            #expect(emptyCard.leadZH == "您好，我想确认这件商品：")
            #expect(emptyCard.mainZH == "请问以下四项怎么算？")
            #expect(emptyCard.detailsZH == baselineEmpty.detailsZH)
            #expect(emptyCard.noteZH == "仅供现场沟通确认，不含真伪判断或估价信息。")

            let quoteCard = LioShopInquiryCard.content(spec: specWithQuote, quotedPriceCNY: Decimal(2299), barcodes: ["6901234567890"], language: language)
            #expect(quoteCard.leadZH == baselineQuote.leadZH)
            #expect(quoteCard.mainZH == baselineQuote.mainZH)
            #expect(quoteCard.detailsZH == baselineQuote.detailsZH)
            #expect(quoteCard.noteZH == baselineQuote.noteZH)

            if language == .english || language == .chinese {
                #expect(quoteCard.english == baselineQuote.english)
                #expect(quoteCard.noteEN == baselineQuote.noteEN)
            } else {
                #expect(quoteCard.english.count == 4)
                #expect(quoteCard.english != baselineQuote.english)
                #expect(quoteCard.noteEN != baselineQuote.noteEN)
                let chineseFace = ([quoteCard.leadZH, quoteCard.mainZH, quoteCard.noteZH].compactMap { $0 } + quoteCard.detailsZH).joined(separator: "\n")
                for line in quoteCard.english + [quoteCard.noteEN ?? ""] {
                    #expect(!chineseFace.contains(line), "Foreign gloss leaked into Chinese face for \(language.bcp47): \(line)")
                }
            }
        }
    }
}
