import Foundation
import Testing
@testable import CJLioUser

/// Build 113-D (`#2969`) unit & compliance suite for Super-App Survival Bridge, AI Lens Trio & Expense Pack.
struct LioSurvivalBridgeTests {
    private static var survivalSourcesDir: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent() // CJLioUserTests
            .deletingLastPathComponent() // Tests
            .deletingLastPathComponent() // CJShell
            .appendingPathComponent("Sources/CJLioUser/SurvivalBridge")
    }

    private static func containsHan(_ text: String) -> Bool {
        text.unicodeScalars.contains { (0x4E00...0x9FFF).contains($0.value) }
    }

    private static func containsLatin(_ text: String) -> Bool {
        text.unicodeScalars.contains { (0x41...0x5A).contains($0.value) || (0x61...0x7A).contains($0.value) }
    }

    private static func containsKana(_ text: String) -> Bool {
        text.unicodeScalars.contains { (0x3040...0x30FF).contains($0.value) }
    }

    private static func containsHangul(_ text: String) -> Bool {
        text.unicodeScalars.contains { (0xAC00...0xD7AF).contains($0.value) }
    }

    private static func containsCyrillic(_ text: String) -> Bool {
        text.unicodeScalars.contains { (0x0400...0x052F).contains($0.value) }
    }

    // MARK: - 1. Fail-Closed Feature Switches

    @Test func featureSwitchesDefaultOffAndFailClosed() {
        #expect(LioSurvivalBridgeFeature.isSurvivalBridgeEnabled(infoValue: nil, envValue: nil) == false)
        #expect(LioSurvivalBridgeFeature.isSurvivalBridgeEnabled(infoValue: "off", envValue: nil) == false)
        #expect(LioSurvivalBridgeFeature.isSurvivalBridgeEnabled(infoValue: "NO", envValue: nil) == false)
        #expect(LioSurvivalBridgeFeature.isSurvivalBridgeEnabled(infoValue: "on", envValue: nil) == true)

        #expect(LioSurvivalBridgeFeature.isAILensTrioEnabled(infoValue: nil, envValue: nil) == false)
        #expect(LioSurvivalBridgeFeature.isAILensTrioEnabled(infoValue: nil, envValue: "off") == false)
        #expect(LioSurvivalBridgeFeature.isAILensTrioEnabled(infoValue: nil, envValue: "on") == true)

        #expect(LioSurvivalBridgeFeature.isExpensePackEnabled(infoValue: nil, envValue: nil) == false)
        #expect(LioSurvivalBridgeFeature.isExpensePackEnabled(infoValue: false, envValue: nil) == false)
        #expect(LioSurvivalBridgeFeature.isExpensePackEnabled(infoValue: true, envValue: nil) == true)
        #expect(LioSurvivalBridgeFeature.expensePackPriceUSDMinor == 999)
    }

    // MARK: - 2. Full 8-Language Parity & Zero Fallback

    @Test func eightLanguageCopyAndDatasetsHaveZeroEnglishFallbackAndValidRussianPlurals() {
        let nonEnglish = LioLanguage.allCases.filter { $0 != .english }
        #expect(LioLanguage.allCases.count == 8)

        let copyFunctions: [(String, (LioLanguage) -> String)] = [
            ("hubTitle", LioSurvivalBridgeCopy.hubTitle),
            ("tabTableQR", LioSurvivalBridgeCopy.tabTableQR),
            ("tabLensTrio", LioSurvivalBridgeCopy.tabLensTrio),
            ("tabExpensePack", LioSurvivalBridgeCopy.tabExpensePack),
            ("crossContaminationDisclaimer", LioSurvivalBridgeCopy.crossContaminationDisclaimer),
            ("otcNonClinicalWarning", LioSurvivalBridgeCopy.otcNonClinicalWarning),
            ("tradeAnchorDisclaimer", LioSurvivalBridgeCopy.tradeAnchorDisclaimer),
            ("expensePackTitle", LioSurvivalBridgeCopy.expensePackTitle),
            ("expensePackNonTaxBanner", LioSurvivalBridgeCopy.expensePackNonTaxBanner),
            ("expensePackFailClosedBanner", LioSurvivalBridgeCopy.expensePackFailClosedBanner),
            ("piiBlockedNotice", LioSurvivalBridgeCopy.piiBlockedNotice),
            ("counterfeitBlockedNotice", LioSurvivalBridgeCopy.counterfeitBlockedNotice),
            ("otcClinicalBlockedNotice", LioSurvivalBridgeCopy.otcClinicalBlockedNotice),
            ("showBrightFaceButton", LioSurvivalBridgeCopy.showBrightFaceButton),
            ("loadSampleButton", LioSurvivalBridgeCopy.loadSampleButton),
            ("scanScreenshotButton", LioSurvivalBridgeCopy.scanScreenshotButton),
        ]

        for (name, fn) in copyFunctions {
            let enText = fn(.english).trimmingCharacters(in: .whitespacesAndNewlines)
            #expect(!enText.isEmpty, "\(name) en empty")
            for lang in nonEnglish {
                let loc = fn(lang).trimmingCharacters(in: .whitespacesAndNewlines)
                #expect(!loc.isEmpty, "\(name) \(lang.wireCode) empty")
                #expect(loc != enText, "\(name) \(lang.wireCode) fell back to English")
            }
        }

        // Glossary, categories, dietary, lens modes, invoice categories, expense kinds, trade anchors
        #expect(LioSurvivalBridgeData.tableQRGlossary.count >= 12)
        for item in LioSurvivalBridgeData.tableQRGlossary {
            for lang in nonEnglish {
                #expect(item.meaning.localized(lang) != item.meaning.en, "\(item.id) meaning \(lang.wireCode)")
                #expect(item.actionTip.localized(lang) != item.actionTip.en, "\(item.id) tip \(lang.wireCode)")
            }
        }

        for cat in LioTableQRCategory.allCases {
            for lang in nonEnglish { #expect(cat.title(lang) != cat.title(.english)) }
        }
        for pref in LioSurvivalDietaryPreference.allCases {
            for lang in nonEnglish { #expect(pref.title(lang) != pref.title(.english)) }
        }
        for mode in LioLensTrioMode.allCases {
            for lang in nonEnglish { #expect(mode.title(lang) != mode.title(.english)) }
        }
        for inv in LioTravelInvoiceCategory.allCases {
            for lang in nonEnglish { #expect(inv.label(lang) != inv.label(.english)) }
        }
        for kind in LioTravelExpenseKind.allCases {
            for lang in nonEnglish { #expect(kind.label(lang) != kind.label(.english)) }
        }
        for anchor in LioSurvivalBridgeData.tradeBargainAnchors {
            for lang in nonEnglish {
                #expect(anchor.title.localized(lang) != anchor.title.en)
                #expect(anchor.qualityCheckpoints.localized(lang) != anchor.qualityCheckpoints.en)
            }
        }

        // Russian CLDR plurals (1 / 2 / 5 / 11 / 21)
        #expect(LioSurvivalBridgeCopy.matchedControlsCount(1, .russian) == "Найдена 1 кнопка")
        #expect(LioSurvivalBridgeCopy.matchedControlsCount(2, .russian) == "Найдено 2 кнопки")
        #expect(LioSurvivalBridgeCopy.matchedControlsCount(5, .russian) == "Найдено 5 кнопок")
        #expect(LioSurvivalBridgeCopy.matchedControlsCount(11, .russian) == "Найдено 11 кнопок")
        #expect(LioSurvivalBridgeCopy.matchedControlsCount(21, .russian) == "Найдена 21 кнопка")

        #expect(LioSurvivalBridgeCopy.expenseItemsCount(1, .russian) == "1 запись расхода")
        #expect(LioSurvivalBridgeCopy.expenseItemsCount(3, .russian) == "3 записи расхода")
        #expect(LioSurvivalBridgeCopy.expenseItemsCount(10, .russian) == "10 записей расхода")
        #expect(LioSurvivalBridgeCopy.expenseItemsCount(21, .russian) == "21 запись расхода")
    }

    // MARK: - 3. Table-QR Screenshot Navigation & Pure-Chinese BrightFace Allergen Card

    @Test func tableQRMatcherRecognizesControlsAndRejectsPII() {
        let matched = LioSurvivalBridgeData.matchTableQRTerms(in: LioSurvivalBridgeData.sampleTableQROCR)
        #expect(matched.rejectedForPII == false)
        let ids = Set(matched.matchedControls.map(\.id))
        #expect(ids.isSuperset(of: ["dine_in", "takeout", "no_spicy", "less_ice", "less_sugar", "no_cilantro", "add_to_cart", "place_order", "pay_bill", "request_fapiao"]))

        let piiHit = LioSurvivalBridgeData.matchTableQRTerms(in: "堂食 护照号 E12345678")
        #expect(piiHit.rejectedForPII == true)
        #expect(piiHit.matchedControls.isEmpty)
    }

    @Test func brightFaceAllergenCardIsPureChineseSingleThanksWithCrossContaminationAcrossAll8Languages() throws {
        #expect(LioSurvivalBridgeData.buildBrightFaceAllergenCard(allergens: [], dietary: [], language: .english) == nil)

        for lang in LioLanguage.allCases {
            let card = try #require(
                LioSurvivalBridgeData.buildBrightFaceAllergenCard(
                    allergens: [.peanut, .shellfish, .sesame],
                    dietary: [.noSpicy, .noCilantro],
                    language: lang
                )
            )
            // Pure Simplified Chinese face: zero Latin/Kana/Hangul/Cyrillic
            #expect(Self.containsHan(card.brightFaceZH))
            #expect(!Self.containsLatin(card.brightFaceZH), "Latin leaked for \(lang.wireCode): \(card.brightFaceZH)")
            #expect(!Self.containsKana(card.brightFaceZH))
            #expect(!Self.containsHangul(card.brightFaceZH))
            #expect(!Self.containsCyrillic(card.brightFaceZH))

            // Exact single thank-you == 1
            #expect(card.thankYouCount == 1)
            #expect(card.brightFaceZH.components(separatedBy: "谢谢").count - 1 == 1)

            // Explicit cross-contamination clause on both face and localized disclaimer
            #expect(card.brightFaceZH.contains("交叉污染"))
            #expect(card.brightFaceZH.contains("共用炒锅"))
            #expect(card.allergenGuarantee == false)
            #expect(card.crossContaminationDisclaimer.contains("120"))

            // ShowCard content keeps BrightFace pure Chinese & single thank-you (no duplicate brightFaceClosing)
            let showContent = card.showCardContent(language: lang)
            #expect(showContent.brightFace.greeting == nil)
            #expect(showContent.brightFaceClosing == nil)
            let renderedFace = ([showContent.brightFace.main] + showContent.detailsZH).joined(separator: "\n")
            #expect(renderedFace.components(separatedBy: "谢谢").count - 1 == 1)
            #expect(!Self.containsLatin(renderedFace))
        }
    }

    // MARK: - 4. AI Lens Trio (GB 7718 Menu, Non-Clinical OTC, Anti-Counterfeit Trade Anchors)

    @Test func aiLensTrioEnforcesGB7718AllergensNonClinicalOTCBoundaryAndZeroCounterfeit() {
        // Mode 1: Menu & Ingredients
        let menuRes = LioSurvivalBridgeData.analyzeMenuIngredients(
            ocrText: LioSurvivalBridgeData.sampleMenuOCR,
            language: .german
        )
        #expect(menuRes.blockedForPII == false)
        #expect(menuRes.allergenGuarantee == false)
        #expect(menuRes.crossContaminationDisclaimer.contains("120"))
        let foundIDs = Set(menuRes.matches.map(\.id))
        #expect(foundIDs.isSuperset(of: ["peanut", "shellfish", "wheat", "soy", "sesame"]))
        let shellfish = menuRes.matches.first { $0.id == "shellfish" }
        #expect(shellfish?.hiddenSauceMatches.contains("蚝油") == true)

        // Mode 2: OTC Packaging (literal translation only + mandatory non-clinical warning + 120)
        for lang in LioLanguage.allCases {
            let otcRes = LioSurvivalBridgeData.analyzeOTCPackaging(
                ocrText: LioSurvivalBridgeData.sampleOTCOCR,
                language: lang
            )
            #expect(otcRes.blockedForPII == false)
            #expect(otcRes.blockedForClinicalRedline == false)
            #expect(otcRes.isLiteralTranslationOnly == true)
            #expect(otcRes.isClinicalDiagnosis == false)
            #expect(otcRes.isDosageAdvice == false)
            #expect(otcRes.nonClinicalWarningZH == "严禁临床诊断/用药剂量建议，请咨询执业药师或拨打 120")
            #expect(otcRes.nonClinicalWarning.contains("120"))
            #expect(otcRes.sections.count >= 4)
            #expect(otcRes.glossaryHits.contains { $0.zh == "布洛芬" })
        }

        for badClinical in [
            "临床诊断：您患有肺炎",
            "用药剂量建议：每次服用2粒，每日3次",
            "Recommended dosage: take 2 tablets daily",
            "Diagnosis: you have flu; guaranteed cure",
        ] {
            let blocked = LioSurvivalBridgeData.analyzeOTCPackaging(ocrText: badClinical, language: .english)
            #expect(blocked.blockedForClinicalRedline == true, "Failed to block clinical text: \(badClinical)")
            #expect(blocked.sections.isEmpty)
        }

        // OTC OCR still blocks real passport/PRC ID PII even while preserving NMPA 国药准字H10900089
        let otcWithPassport = LioSurvivalBridgeData.analyzeOTCPackaging(
            ocrText: "通用名称：布洛芬 护照号 E12345678",
            language: .english
        )
        #expect(otcWithPassport.blockedForPII == true)
        #expect(otcWithPassport.sections.isEmpty)

        // Mode 3: Legitimate Specialty & Trade Anchors (zero counterfeit + single thank-you == 1)
        let tradeRes = LioSurvivalBridgeData.analyzeTradeBargainAnchor(
            inputText: LioSurvivalBridgeData.sampleTradeOCR,
            language: .french
        )
        #expect(tradeRes.counterfeitBlocked == false)
        #expect(tradeRes.matchedDirectly == true)
        #expect(Set(tradeRes.anchors.map(\.id)) == ["hangzhou_silk_scarf", "porcelain_tea_set"])
        for anchor in LioSurvivalBridgeData.tradeBargainAnchors {
            #expect(anchor.bargainCardZH.components(separatedBy: "谢谢").count - 1 == 1)
            let content = anchor.showCardContent(language: .english)
            #expect(content.brightFaceClosing == nil)
        }

        for fakeInput in [
            "高仿名牌包",
            "超A复刻表",
            "三元里A货",
            "1:1 replica watch",
            "Superfake designer bag",
            "Contrefaçon sac",
            "Fälschung Uhr",
            "偽ブランド",
            "짝퉁 명품",
            "подделка часов",
        ] {
            let blocked = LioSurvivalBridgeData.analyzeTradeBargainAnchor(inputText: fakeInput, language: .english)
            #expect(blocked.counterfeitBlocked == true, "Failed to block counterfeit term: \(fakeInput)")
            #expect(blocked.anchors.isEmpty)
        }
    }

    // MARK: - 5. Expense Pack CSV Formula Injection, Zero PII, Fapiao Categories & Protected Temp Cleanup

    @Test func expensePackBlocksFormulaInjectionPIIAndCleansProtectedTempFiles() throws {
        let adversarialVectors = [
            "=CMD|\"/c calc\"!A0",
            "+SUM(1,2)",
            "-10+20",
            "@HYPERLINK(\"https://evil.invalid\")",
            "  =2+2",
            "\t=3+3",
            "\r+4+4",
            "\n-5-5",
            "\u{200B}=6+6",
            "\u{3000}+7+7",
        ]
        let records = adversarialVectors.enumerated().map { idx, vec in
            LioTravelExpenseRecord(
                dateISO: "2026-12-29",
                merchantZH: "四季民福烤鸭店",
                merchantEN: "Siji Minfu #\(idx)",
                kind: .dining,
                paymentMethod: .alipay,
                amountCNYFen: 35_000, // ¥350 > ¥200 -> 3% fee = 1050 fen
                fxRateCNYToTarget: 0.1389,
                targetCurrency: "USD",
                foreignCardFeeApplied: true,
                city: "Beijing",
                invoiceCategory: idx.isMultiple(of: 2) ? .eFapiao : .regularFapiao,
                fxReferenceNote: vec,
                memo: vec,
                referenceCode: "ALI-20261229-\(idx)"
            )
        }

        // Fail-closed gate rejects when requireFeatureEnabled == true and featureEnabled == false
        #expect(throws: LioTravelExpensePackError.packDisabled) {
            try LioSurvivalExpensePackEngine.generate(
                tripTitle: "Beijing Q4",
                entries: records,
                requireFeatureEnabled: true,
                featureEnabled: false
            )
        }

        let bundle = try LioSurvivalExpensePackEngine.generate(
            tripTitle: "Beijing Q4",
            entries: records,
            targetCurrency: "USD",
            requireFeatureEnabled: true,
            featureEnabled: true
        )
        #expect(bundle.entryCount == adversarialVectors.count)
        #expect(bundle.totalForeignCardFeeCNYFen == 1_050 * adversarialVectors.count)
        #expect(bundle.apple311Isolated == true)
        #expect(bundle.concurCSV.contains("Digital E-Fapiao (数电票)"))
        #expect(bundle.concurCSV.contains("General VAT Fapiao (普通发票)"))
        #expect(bundle.concurCSV.contains("Invoice Category,FX Reference Note"))
        #expect(bundle.expensifyCSV.contains("Invoice Category,FX Reference Note"))
        #expect(bundle.concurCSV.contains("'=CMD|"))
        #expect(!bundle.concurCSV.contains("\n=CMD|"))
        #expect(bundle.jsonSummary.contains("\"invoice_category\" : \"e_fapiao\""))

        // Zero-decimal currency (JPY) keeps integer precision without 100x shrinkage
        let jpyRecord = LioTravelExpenseRecord(
            dateISO: "2026-12-29",
            merchantZH: "滴滴出行",
            merchantEN: "DiDi Ride",
            kind: .transport,
            paymentMethod: .wechatPay,
            amountCNYFen: 10_000, // ¥100 <= ¥200 -> 0 fee
            fxRateCNYToTarget: 21.0,
            targetCurrency: "JPY",
            foreignCardFeeApplied: true,
            invoiceCategory: .eFapiao
        )
        let jpyBundle = try LioSurvivalExpensePackEngine.generate(
            tripTitle: "Shanghai Trip",
            entries: [jpyRecord],
            targetCurrency: "JPY"
        )
        #expect(jpyBundle.totalForeignCardFeeCNYFen == 0)
        #expect(jpyBundle.totalTargetFormatted == "JPY 2100")

        // Strict zero PII across PRC ID, passport, Luhn card, labeled non-Luhn bank card, CVV, room number
        let synthCard = "4111" + "1111" + "1111" + "1111"
        let piiVectors = [
            "11010519900101123X",
            "Passport E12345678",
            "Card \(synthCard)",
            "银行卡号：6222 0210 0111 2222 333",
            "CVV 842",
            "Room 1408",
        ]
        for pii in piiVectors {
            let bad = LioTravelExpenseRecord(
                dateISO: "2026-12-29",
                merchantZH: "酒店",
                merchantEN: "Grand Hotel",
                kind: .lodging,
                paymentMethod: .internationalCard,
                amountCNYFen: 50_000,
                memo: pii
            )
            #expect(throws: LioTravelExpensePackError.forbiddenPIIDetected) {
                try bad.validate()
            }
        }

        // Apple 3.1.1 steering blocked in trip title
        #expect(throws: LioTravelExpensePackError.forbiddenIOSSteering) {
            try LioSurvivalExpensePackEngine.generate(
                tripTitle: "Buy cheaper on web at go2china.space/checkout",
                entries: [jpyRecord]
            )
        }

        // Controlled temporary file exporter writes backup-excluded file & deletes cleanly on exit
        let tempBase = FileManager.default.temporaryDirectory
            .appendingPathComponent("b113-d-export-test-\(UUID().uuidString)", isDirectory: true)
        defer { try? FileManager.default.removeItem(at: tempBase) }

        let exporter = LioSurvivalExpenseFileExporter(baseDirectory: tempBase)
        let exportedURL = try exporter.writeProtectedCSV(bundle.concurCSV, fileName: "Go2China-Concur.csv")
        #expect(FileManager.default.fileExists(atPath: exportedURL.path))
        let resValues = try exportedURL.resourceValues(forKeys: [.isExcludedFromBackupKey])
        #expect(resValues.isExcludedFromBackup == true)

        exporter.cleanupTemporaryExports()
        #expect(!FileManager.default.fileExists(atPath: exportedURL.path))
        #expect(!FileManager.default.fileExists(atPath: exporter.exportsDirectoryURL.path))
    }

    // MARK: - 6. Source-Level Security, Apple 3.1.1, Zero UserDefaults & CompleteFileProtection Audit

    @Test func survivalBridgeSourcesHaveZeroUserDefaultsZeroWebSteeringAndUseCompleteFileProtection() throws {
        let files = [
            "LioSurvivalBridgeModels.swift",
            "LioSurvivalBridgeData.swift",
            "LioSurvivalBridgeView.swift",
            "LioExpensePackView.swift",
        ]
        var foundCompleteFileProtection = false
        var foundOnDisappearCleanup = false

        for fileName in files {
            let url = Self.survivalSourcesDir.appendingPathComponent(fileName)
            let source = try String(contentsOf: url, encoding: .utf8)
            // Zero global UserDefaults usage anywhere in SurvivalBridge/
            #expect(!source.contains("UserDefaults"), "\(fileName) must never read or write UserDefaults")
            // Zero inline formatters
            #expect(!source.contains("DateFormatter()"), "\(fileName) must not allocate DateFormatter()")
            #expect(!source.contains("ISO8601DateFormatter()"), "\(fileName) must not allocate ISO8601DateFormatter()")
            #expect(!source.contains("NumberFormatter()"), "\(fileName) must not allocate NumberFormatter()")
            // Zero binary language.text( calls
            #expect(source.range(of: #"\b(?:language|lang|l)\.text\s*\("#, options: .regularExpression) == nil, "\(fileName) uses binary .text(")

            if fileName == "LioSurvivalBridgeModels.swift" {
                foundCompleteFileProtection = source.contains(".completeFileProtection")
            }
            if fileName == "LioExpensePackView.swift" {
                foundOnDisappearCleanup = source.contains(".onDisappear") && source.contains("cleanupTempFiles()")
                // iOS expense view must never mention web checkout links or prices
                for steering in LioSurvivalBridgeComplianceGuard.forbiddenIOSSteeringTerms {
                    #expect(!source.lowercased().contains(steering), "\(fileName) contains Apple 3.1.1 steering term: \(steering)")
                }
                #expect(!source.contains("$9.99"), "\(fileName) must not hardcode web price on iOS")
            }
        }
        #expect(foundCompleteFileProtection)
        #expect(foundOnDisappearCleanup)
    }
}
