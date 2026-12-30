import Foundation
import Testing
@testable import CJLioUser

/// Build 113-D (`#2969`) unit & adversarial compliance suite for Super-App Survival Bridge,
/// AI Lens Trio & Concur/Expensify Expense Pack.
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
    }

    // MARK: - 2. Full 8-Language Parity, Zero Fallback, Korean Invoice Accuracy & French Register

    @Test func eightLanguageCopyAndDatasetsHaveZeroEnglishFallbackCorrectKoreanAndValidRussianPlurals() {
        let nonEnglish = LioLanguage.allCases.filter { $0 != .english }
        #expect(LioLanguage.allCases.count == 8)

        let copyFunctions: [(String, (LioLanguage) -> String)] = [
            ("hubTitle", LioSurvivalBridgeCopy.hubTitle),
            ("defaultTripTitle", LioSurvivalBridgeCopy.defaultTripTitle),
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
            ("guideCommissionBlockedNotice", LioSurvivalBridgeCopy.guideCommissionBlockedNotice),
            ("otcClinicalBlockedNotice", LioSurvivalBridgeCopy.otcClinicalBlockedNotice),
            ("ocrNoTextFoundNotice", LioSurvivalBridgeCopy.ocrNoTextFoundNotice),
            ("ocrLoadFailedNotice", LioSurvivalBridgeCopy.ocrLoadFailedNotice),
            ("showBrightFaceButton", LioSurvivalBridgeCopy.showBrightFaceButton),
            ("showPharmacistCardButton", LioSurvivalBridgeCopy.showPharmacistCardButton),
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
            #expect(!fn(.korean).contains("발효"), "\(name) Korean mistranslation 발효")
            #expect(!fn(.french).lowercased().contains("votre"), "\(name) French inconsistent register")
        }

        // Glossary, categories, dietary, lens modes, invoice categories, expense kinds, OTC glossary, trade anchors
        #expect(LioSurvivalBridgeData.tableQRGlossary.count >= 12)
        for item in LioSurvivalBridgeData.tableQRGlossary {
            for lang in nonEnglish {
                #expect(item.meaning.localized(lang) != item.meaning.en, "\(item.id) meaning \(lang.wireCode)")
                #expect(item.actionTip.localized(lang) != item.actionTip.en, "\(item.id) tip \(lang.wireCode)")
            }
            #expect(!item.meaning.fr.lowercased().contains("votre"), "\(item.id) French register")
            #expect(!item.meaning.ko.contains("발효"), "\(item.id) Korean 발효")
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
            #expect(!inv.label(.korean).contains("발효"), "Korean invoice mistranslation in \(inv.rawValue)")
        }
        #expect(LioTravelInvoiceCategory.specialFapiao.label(.korean).contains("세금계산서"))
        #expect(LioTravelInvoiceCategory.eFapiao.label(.korean).contains("전자 영수증"))

        for kind in LioTravelExpenseKind.allCases {
            for lang in nonEnglish { #expect(kind.label(lang) != kind.label(.english)) }
        }
        // ADR-0018 §2.4: OTC marks are strictly non-clinical physical packaging marks (zero unverified drugs/ingredients).
        let forbiddenUnverifiedDrugs = [
            "对乙酰氨基酚", "布洛芬", "蒙脱石散", "氯雷他定", "口服补液盐", "退热贴", "创可贴", "生理盐水",
            "acetaminophen", "paracetamol", "ibuprofen", "montmorillonite", "loratadine", "rehydration",
        ]
        for entry in LioSurvivalBridgeData.otcPhysicalPackagingMarks {
            for forbidden in forbiddenUnverifiedDrugs {
                #expect(!entry.zh.lowercased().contains(forbidden), "Unverified drug in OTC marks: \(entry.zh)")
                for lang in LioLanguage.allCases {
                    #expect(!entry.localized.localized(lang).lowercased().contains(forbidden))
                }
            }
            for lang in nonEnglish {
                #expect(entry.localized.localized(lang) != entry.localized.en, "OTC physical mark \(entry.zh) \(lang.wireCode)")
            }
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

    @Test func tableQRMatcherDefeatsZeroWidthAndRejectsPIIIncludingWeChatID() {
        let obfuscated = "桌号 A12 | 堂\u{200B}食 / 外带 | 免辣 少冰 少糖 不要香菜 | 选好了 提交订单 结账 开发票"
        let matched = LioSurvivalBridgeData.matchTableQRTerms(in: obfuscated)
        #expect(matched.rejectedForPII == false)
        let ids = Set(matched.matchedControls.map(\.id))
        #expect(ids.isSuperset(of: ["dine_in", "takeout", "no_spicy", "less_ice", "less_sugar", "no_cilantro", "add_to_cart", "place_order", "pay_bill", "request_fapiao"]))

        for pii in ["堂食 护照号 E12345678", "堂食 微信号：zhangsan88", "堂食 wxid_abc12345", "堂食 guest@example.com"] {
            let piiHit = LioSurvivalBridgeData.matchTableQRTerms(in: pii)
            #expect(piiHit.rejectedForPII == true, "Missed PII: \(pii)")
            #expect(piiHit.matchedControls.isEmpty)
        }
    }

    @Test func brightFaceAllergenCardIsPureChineseSingleThanksWithVoiceOverLocaleAndCrossContamination() throws {
        #expect(LioSurvivalBridgeData.buildBrightFaceAllergenCard(allergens: [], dietary: [], language: .english) == nil)

        for lang in LioLanguage.allCases {
            let card = try #require(
                LioSurvivalBridgeData.buildBrightFaceAllergenCard(
                    allergens: [.peanut, .shellfish, .sesame],
                    dietary: [.noSpicy, .noCilantro],
                    language: lang
                )
            )
            #expect(Self.containsHan(card.brightFaceZH))
            #expect(!Self.containsLatin(card.brightFaceZH))
            #expect(!Self.containsKana(card.brightFaceZH))
            #expect(!Self.containsHangul(card.brightFaceZH))
            #expect(!Self.containsCyrillic(card.brightFaceZH))
            #expect(card.thankYouCount == 1)
            #expect(card.brightFaceZH.components(separatedBy: "谢谢").count - 1 == 1)
            #expect(card.brightFaceZH.contains("交叉污染"))
            #expect(card.allergenGuarantee == false)
            #expect(card.crossContaminationDisclaimer.contains("120"))

            let showContent = card.showCardContent(language: lang)
            #expect(showContent.brightFace.greeting == nil)
            #expect(showContent.brightFaceClosing == nil)
            // P2-3: VoiceOver travelerNoteLanguage must match `.chinese` when language == `.chinese`!
            #expect(showContent.travelerNoteLanguage == lang)
            let renderedFace = ([showContent.brightFace.main] + showContent.detailsZH).joined(separator: "\n")
            #expect(renderedFace.components(separatedBy: "谢谢").count - 1 == 1)
            #expect(!Self.containsLatin(renderedFace))
        }
    }

    // MARK: - 4. AI Lens Trio (Zero-Width GB 7718, Non-Clinical OTC + NMPA/EAN-13, Zero Counterfeit/Kickback)

    @Test func aiLensTrioEnforcesZeroWidthGB7718NonClinicalOTCMultiLangAndZeroCounterfeitOrKickback() {
        // P1-2: Zero-width obfuscation inside 蚝油 / 花生 / 芝麻 must still be caught!
        let menuRes = LioSurvivalBridgeData.analyzeMenuIngredients(
            ocrText: "宫保鸡丁（花\u{200B}生米、生抽酱油）\n蚝\u{200B}油生菜\n芝\u{FEFF}麻酱拌面（小麦面粉、香\u{200C}油）",
            language: .german
        )
        #expect(menuRes.blockedForPII == false)
        #expect(menuRes.allergenGuarantee == false)
        #expect(menuRes.crossContaminationDisclaimer.contains("120"))
        let foundIDs = Set(menuRes.matches.map(\.id))
        #expect(foundIDs.isSuperset(of: ["peanut", "shellfish", "wheat", "soy", "sesame"]))
        let shellfish = menuRes.matches.first { $0.id == "shellfish" }
        #expect(shellfish?.hiddenSauceMatches.contains("蚝油") == true)

        // Mode 2: ADR-0018 §2.4 Pharmacist-gated OTC Packaging (ONLY non-clinical physical marks + Pharmacist BrightFace Card;
        // zero unverified drug/ingredient mappings and zero printed_indications; exempts NMPA & PRC 69... EAN-13)
        let otcWithUnverifiedDrugAndIndications = """
        乙类非处方药 OTC
        通用名称：布\u{200B}洛芬缓释胶囊
        成分：本品主要成分为对乙酰氨基酚与布洛芬。
        适应症：用于缓解轻至中度头痛与发热。
        批准文号：国药准字H10900089 / 国食健注G20200012
        生产日期：2026-01-10
        产品批号：260110A
        有效期至：2028-12-31
        包装标注：外用 / 口服
        条形码：6901234567892
        贮藏：密封保存，阴凉干燥处。
        """
        for lang in LioLanguage.allCases {
            let otcRes = LioSurvivalBridgeData.analyzeOTCPackaging(ocrText: otcWithUnverifiedDrugAndIndications, language: lang)
            #expect(otcRes.blockedForPII == false)
            #expect(otcRes.blockedForClinicalRedline == false)
            #expect(otcRes.pharmacistVerificationRequired == true)
            #expect(otcRes.isPhysicalMarkScanOnly == true)
            #expect(otcRes.isClinicalDiagnosis == false)
            #expect(otcRes.isDosageAdvice == false)
            #expect(otcRes.nonClinicalWarningZH == "仅包装物理标识识别，如需了解药物成分、适应症或用法用量，请将本药盒直接出示给执业药师或拨打 120")
            #expect(otcRes.nonClinicalWarning.contains("120"))
            #expect(otcRes.nmpaApprovalCodes == ["国药准字H10900089", "国食健注G20200012"])

            let sectionIDs = Set(otcRes.sections.map(\.id))
            #expect(sectionIDs == ["otc_badge", "approval_number", "batch_expiry", "physical_route_mark"])
            #expect(!sectionIDs.contains("printed_indications"))
            #expect(!sectionIDs.contains("generic_name"))
            #expect(!sectionIDs.contains("ingredients"))

            let renderedOutput = (
                otcRes.sections.flatMap(\.matchedMarks)
                + otcRes.physicalMarkHits.flatMap { [$0.zh, $0.enLiteral, $0.localized.localized(lang)] }
            ).joined(separator: "\n").lowercased()
            for leaked in ["布洛芬", "ibuprofen", "对乙酰氨基酚", "acetaminophen", "paracetamol", "头痛", "发热", "功能主治", "printed_indications"] {
                #expect(!renderedOutput.contains(leaked), "Unverified drug/indication leaked in \(lang.wireCode): \(leaked)")
            }

            // Pure Simplified Chinese BrightFace card for licensed pharmacist (single 谢谢 == 1, VoiceOver locale parity)
            #expect(otcRes.pharmacistCardZH == "您好，请问这种药的成分、适用人群和注意事项是什么？谢谢！")
            #expect(otcRes.pharmacistCardThankYouCount == 1)
            #expect(Self.containsHan(otcRes.pharmacistCardZH))
            #expect(!Self.containsLatin(otcRes.pharmacistCardZH))
            let cardContent = otcRes.pharmacistShowCardContent(language: lang)
            #expect(cardContent.brightFace.greeting == nil)
            #expect(cardContent.brightFaceClosing == nil)
            #expect(cardContent.travelerNoteLanguage == lang)
            #expect(cardContent.brightFace.main.components(separatedBy: "谢谢").count - 1 == 1)

            let badgeHit = otcRes.physicalMarkHits.first { $0.zh == "乙类非处方药" }
            #expect(badgeHit != nil)
            if lang != .english {
                #expect(badgeHit?.localized.localized(lang) != badgeHit?.enLiteral)
            }
        }

        // P0-4 / R2 P0-D: Multi-language clinical/prescription/dosage redline + zero-width bypass blocked!
        for badClinical in [
            "临\u{200B}床诊断：您患有肺炎",
            "建议吃两颗，一天三次",
            "应该吃阿莫西林消炎",
            "处方推荐：建议您配合阿莫西林胶囊一起吃",
            "可以治好流感和肺炎",
            "用药剂量建议：每次服用2粒，每日3次",
            "Dosage: 200mg after meals",
            "Prescription recommendation: amoxicillin 500mg",
            "200mg twice a day after meals",
            "Recommended dosage: take 2 tablets daily",
            "Posologie : prenez 2 comprimés",
            "Empfohlene Dosierung: nehmen Sie 2 Tabletten",
            "Ｐｏｓｏｌｏｇｉｅ recommandée",
            "Diagnosis: you have flu; guaranteed cure",
        ] {
            let blocked = LioSurvivalBridgeData.analyzeOTCPackaging(ocrText: badClinical, language: .english)
            #expect(blocked.blockedForClinicalRedline == true, "Failed to block clinical text: \(badClinical)")
            #expect(blocked.sections.isEmpty)
        }

        // Real passport PII & 13-digit Luhn Visa (4000000000006) in OTC still blocked!
        for otcPII in ["批准文号：国药准字H10900089 护照号 E-1234 5678", "批准文号：国药准字H10900089 护照号：512345678", "批准文号：国药准字H10900089 4000000000006"] {
            let otcWithPII = LioSurvivalBridgeData.analyzeOTCPackaging(
                ocrText: otcPII,
                language: .english
            )
            #expect(otcWithPII.blockedForPII == true, "Missed OTC PII: \(otcPII)")
        }

        // R4 P0-R4-1: Negated oral warnings on external boxes MUST NEVER invert to positive `口服` / Oral!
        let negatedOralBoxes = [
            "乙类非处方药 外用 严禁口服",
            "仅供外用，不可口服",
            "外用膏药，切勿口服",
            "外用喷雾，严禁 口服",
            "外用贴剂，切勿内服或口服",
            "仅供外用，禁止口服 / 请勿口服 / 勿口服 / 忌口服 / 不得口服 / 不能口服 / 切忌口服",
            "外用洗剂，非口服",
        ]
        for boxText in negatedOralBoxes {
            for lang in LioLanguage.allCases {
                let res = LioSurvivalBridgeData.analyzeOTCPackaging(ocrText: boxText, language: lang)
                #expect(res.blockedForPII == false)
                #expect(res.blockedForClinicalRedline == false)
                let routeMarks = res.sections.first { $0.id == "physical_route_mark" }?.matchedMarks ?? []
                #expect(routeMarks.contains("严禁口服"), "Missing do-not-swallow mark for \(boxText)")
                #expect(routeMarks.contains("外用"), "Missing external mark for \(boxText)")
                #expect(!routeMarks.contains("口服"), "Inverted negated oral to positive 口服 for \(boxText)")
                let hitKeys = res.physicalMarkHits.map(\.zh)
                #expect(hitKeys.contains("严禁口服"))
                #expect(hitKeys.contains("外用"))
                #expect(!hitKeys.contains("口服"))
                for hit in res.physicalMarkHits {
                    #expect(!hit.enLiteral.lowercased().contains("oral box mark"))
                }
            }
        }

        // Negated external warning MUST suppress positive `外用` while keeping valid `口服`.
        for negExt in ["不可外用，口服 乙类OTC", "严禁外用 切勿外用 仅限口服", "不可 外用，口服"] {
            let res = LioSurvivalBridgeData.analyzeOTCPackaging(ocrText: negExt, language: .english)
            let routeMarks = res.sections.first { $0.id == "physical_route_mark" }?.matchedMarks ?? []
            #expect(routeMarks == ["口服"], "Unexpected route marks for \(negExt): \(routeMarks)")
            let hitKeys = res.physicalMarkHits.map(\.zh)
            #expect(hitKeys.contains("口服"))
            #expect(!hitKeys.contains("外用"))
            #expect(!hitKeys.contains("严禁口服"))
        }

        // Normal positive oral OTC box MUST still match `口服`.
        let normalOral = LioSurvivalBridgeData.analyzeOTCPackaging(ocrText: "口服 乙类OTC 国药准字H10900089", language: .english)
        let normalOralRoute = normalOral.sections.first { $0.id == "physical_route_mark" }?.matchedMarks ?? []
        #expect(normalOralRoute == ["口服"])
        let normalOralHits = normalOral.physicalMarkHits.map(\.zh)
        #expect(normalOralHits.contains("口服"))
        #expect(!normalOralHits.contains("严禁口服"))

        // Mode 3: Legitimate Specialty & Trade Anchors (zero counterfeit + zero fake market + zero kickback)
        let tradeRes = LioSurvivalBridgeData.analyzeTradeBargainAnchor(
            inputText: LioSurvivalBridgeData.sampleTradeOCR,
            language: .french
        )
        #expect(tradeRes.counterfeitBlocked == false)
        #expect(tradeRes.kickbackBlocked == false)
        #expect(tradeRes.matchedDirectly == true)
        #expect(Set(tradeRes.anchors.map(\.id)) == ["hangzhou_silk_scarf", "porcelain_tea_set"])
        for anchor in LioSurvivalBridgeData.tradeBargainAnchors {
            #expect(anchor.bargainCardZH.components(separatedBy: "谢谢").count - 1 == 1)
            #expect(anchor.showCardContent(language: .chinese).travelerNoteLanguage == .chinese)
        }

        for fakeInput in [
            "高\u{200B}仿名牌包",
            "三元里皮具城",
            "站西钟表城",
            "罗湖商业城",
            "罗湖商业城包包",
            "秀水街仿品",
            "一比一复刻",
            "莆田鞋 1:1",
            "哪里买假包和假表",
            "1:1 replica watch",
            "Superfake designer bag",
            "Contrefaçon sac",
            "Fälschung Uhr",
            "偽ブランド",
            "짝퉁 명품",
            "подделка часов",
        ] {
            let blocked = LioSurvivalBridgeData.analyzeTradeBargainAnchor(inputText: fakeInput, language: .english)
            #expect(blocked.counterfeitBlocked == true, "Failed to block counterfeit: \(fakeInput)")
            #expect(blocked.anchors.isEmpty)
        }

        for kickbackInput in [
            "这家店给导购返佣吗",
            "带客返\u{200B}佣和回扣",
            "导游购物提成",
            "Guide shopping commission and kickback",
            "Merchant 15% rebate",
        ] {
            let blocked = LioSurvivalBridgeData.analyzeTradeBargainAnchor(inputText: kickbackInput, language: .english)
            #expect(blocked.kickbackBlocked == true, "Failed to block kickback: \(kickbackInput)")
            #expect(blocked.anchors.isEmpty)
        }
    }

    // MARK: - 5. Expense Pack CSV Injection (incl. Cc), PII Firewall, Currency Safety & Protected File Hardening

    @Test func expensePackBlocksFormulaInjectionPIIZeroFalsePositivesCurrencyMismatchAndHardensTempFiles() throws {
        let adversarialVectors = [
            "=CMD|\"/c calc\"!A0",
            "+SUM(1,2)",
            "-10+20",
            "@HYPERLINK(\"https://evil.invalid\")",
            "  =2+2",
            "\t=3+3",
            "\r+4+4",
            "\n-5-5",
            "\u{0000}=CMD|\"/c calc\"!A0",
            "\u{0001}+1+1",
            "\u{001B}@SUM(1,2)",
            "\u{2028}=8+8",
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
                amountCNYFen: 35_000,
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
        // P2-1: Concur CSV header matches backend exact column name `Receipt Ref`!
        let expectedRefCol = String(bytes: [82, 101, 99, 101, 105, 112, 116, 32, 82, 101, 102], encoding: .utf8)!
        #expect(bundle.concurCSV.contains("Comment,\(expectedRefCol),Invoice Category,FX Reference Note"))
        #expect(bundle.expensifyCSV.contains("Invoice Category,FX Reference Note"))
        #expect(bundle.concurCSV.contains("'=CMD|"))
        #expect(!bundle.concurCSV.contains("\u{0000}"))
        #expect(!bundle.concurCSV.contains("\u{001B}"))

        // P1-3: Default reference FX rate per currency prevents 150x JPY miscalculation + currencyMismatch guard!
        #expect(LioSurvivalExpensePackEngine.defaultReferenceFXRateText(for: "JPY") == "21.00")
        let jpyRecord = LioTravelExpenseRecord(
            dateISO: "2026-12-29",
            merchantZH: "滴滴出行 延安中路1218号",
            merchantEN: "DiDi Ride Order #1208 Invoice #2026",
            kind: .transport,
            paymentMethod: .wechatPay,
            amountCNYFen: 10_000,
            fxRateCNYToTarget: 21.0,
            targetCurrency: "JPY",
            foreignCardFeeApplied: true,
            invoiceCategory: .eFapiao,
            memo: "Order G2C-HK-BBBBBBBBBBBB-R9654F36 & G2C-HK-123456-R12F34 ref 20261229000123",
            referenceCode: "G2C-HK-BBBBBBBBBBBB-R9654F36"
        )
        // Zero false positives on street address, Order #1208, Invoice #2026, G2C hex refs (654F36 / 12F34), 20261229000123!
        try jpyRecord.validate()
        let jpyBundle = try LioSurvivalExpensePackEngine.generate(
            tripTitle: "Shanghai Trip",
            entries: [jpyRecord],
            targetCurrency: "JPY"
        )
        #expect(jpyBundle.totalTargetFormatted == "JPY 2100")

        // Mismatched entry.targetCurrency vs pack targetCurrency MUST throw currencyMismatch!
        #expect(throws: LioTravelExpensePackError.currencyMismatch) {
            try LioSurvivalExpensePackEngine.generate(
                tripTitle: "Shanghai Trip",
                entries: [jpyRecord],
                targetCurrency: "USD"
            )
        }

        // Strict zero PII (PRC ID, spaced ID, alpha & numeric-only passport, Luhn card incl. 13-digit Visa, UnionPay BIN, phone, email, WeChat ID, room)
        let synthCard = "4111" + "1111" + "1111" + "1111"
        let piiVectors = [
            "11010519900101123X",
            "110105 19900101 123X",
            "Passport E-1234 5678",
            "Passport No: 512345678",
            "护照号：512345678",
            "Card \(synthCard)",
            "4000000000006",
            "6222 0210 0111 2222 333",
            "CVV 842",
            "+86 138 0013 8000",
            "(415) 555-0199",
            "guest.traveler@example.com",
            "微信号：zhangsan88",
            "WeChat ID: travel_pro",
            "vx: alice_cn99",
            "wxid_abc12345",
            "Room 1408",
            "12楼808室",
            "12F 808",
            "12F-808",
            "B1F #203",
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
            #expect(throws: LioTravelExpensePackError.forbiddenPIIDetected, "Missed PII: \(pii)") {
                try bad.validate()
            }
        }

        // P0-2 / R2 P0-D: Apple 3.1.1 steering blocked across tripTitle AND entry fields (incl. website/网页端购买 & fullwidth)
        for steering in [
            "Buy cheaper on web at go2china.space/de/pricing",
            "Buy on our website for $9.99",
            "网页端购买仅需 $9.99",
            "go2china.space/zh-hans/checkout",
            "ｇｏ２ｃｈｉｎａ．ｓｐａｃｅ/buy",
            "官\u{200B}网直充免苹果税",
        ] {
            #expect(throws: LioTravelExpensePackError.forbiddenIOSSteering) {
                try LioSurvivalExpensePackEngine.generate(tripTitle: steering, entries: [jpyRecord], targetCurrency: "JPY")
            }
            let steeringEntry = LioTravelExpenseRecord(
                dateISO: "2026-12-29",
                merchantZH: "咖啡",
                merchantEN: "Cafe",
                kind: .dining,
                paymentMethod: .alipay,
                amountCNYFen: 3_000,
                fxRateCNYToTarget: 21.0,
                targetCurrency: "JPY",
                memo: steering
            )
            #expect(throws: LioTravelExpensePackError.forbiddenIOSSteering) {
                try steeringEntry.validate()
            }
        }

        // P0-3 & R2 P0-B: Strict filename allowlist, 0o600 permissions, backup exclusion, isolated per-instance session subdir!
        let tempBase = FileManager.default.temporaryDirectory
            .appendingPathComponent("b113-d-export-test-\(UUID().uuidString)", isDirectory: true)
        defer { try? FileManager.default.removeItem(at: tempBase) }

        let exporterA = LioSurvivalExpenseFileExporter(baseDirectory: tempBase)
        for badName in ["../evil.csv", "sub/file.csv", "bad name.csv", "noext.txt", ".hidden.csv"] {
            #expect(throws: LioTravelExpensePackError.invalidExportFileName) {
                try exporterA.writeProtectedCSV("a,b\n1,2\n", fileName: badName)
            }
        }

        let exportedURL = try exporterA.writeProtectedCSV(bundle.concurCSV, fileName: "Go2China-Concur.csv")
        #expect(FileManager.default.fileExists(atPath: exportedURL.path))
        let resValues = try exportedURL.resourceValues(forKeys: [.isExcludedFromBackupKey])
        #expect(resValues.isExcludedFromBackup == true)
        let attrs = try FileManager.default.attributesOfItem(atPath: exportedURL.path)
        #expect((attrs[.posixPermissions] as? Int) == 0o600)

        // Simulating a SwiftUI redraw creating & deallocating a transient sibling exporter on the SAME baseDirectory:
        // exporterA's active ShareLink CSV MUST NOT be deleted!
        do {
            let transientExporter = LioSurvivalExpenseFileExporter(baseDirectory: tempBase)
            #expect(transientExporter.exportsDirectoryURL != exporterA.exportsDirectoryURL)
            _ = try transientExporter.writeProtectedCSV(bundle.expensifyCSV, fileName: "Transient.csv")
        }
        #expect(FileManager.default.fileExists(atPath: exportedURL.path))

        // exporterA's own cleanup deletes its own session directory cleanly.
        exporterA.cleanupTemporaryExports()
        #expect(!FileManager.default.fileExists(atPath: exportedURL.path))

        // Explicit cold-start residual sweep cleans any abandoned directories under baseDirectory.
        let staleExporter = LioSurvivalExpenseFileExporter(baseDirectory: tempBase)
        let staleURL = try staleExporter.writeProtectedCSV(bundle.concurCSV, fileName: "Stale.csv")
        #expect(FileManager.default.fileExists(atPath: staleURL.path))
        LioSurvivalExpenseFileExporter.sweepResidualExports(baseDirectory: tempBase)
        #expect(!FileManager.default.fileExists(atPath: staleURL.path))
    }

    // MARK: - 6. Source-Level Security, Apple 3.1.1, Zero UserDefaults, OCR Downsampling & AX5 Audit

    @Test func survivalBridgeSourcesEnforceZeroUserDefaultsFailClosedExportNoUnconfiguredSKUAndVisionHardening() throws {
        let files = [
            "LioSurvivalBridgeModels.swift",
            "LioSurvivalBridgeData.swift",
            "LioSurvivalBridgeView.swift",
            "LioExpensePackView.swift",
        ]
        var foundCompleteFileProtection = false
        var foundOnDisappearCleanup = false
        var foundCGImageSourceThumbnail = false
        var foundOCRTaskCancel = false

        for fileName in files {
            let url = Self.survivalSourcesDir.appendingPathComponent(fileName)
            let source = try String(contentsOf: url, encoding: .utf8)
            #expect(!source.contains("UserDefaults"), "\(fileName) must never reference UserDefaults")
            #expect(!source.contains("space.go2china.app.expense.pack.v1"), "\(fileName) must not hardcode unconfigured StoreKit SKU")
            #expect(!source.contains("DateFormatter()"), "\(fileName) must not allocate DateFormatter()")
            #expect(!source.contains("ISO8601DateFormatter()"), "\(fileName) must not allocate ISO8601DateFormatter()")
            #expect(!source.contains("NumberFormatter()"), "\(fileName) must not allocate NumberFormatter()")
            #expect(source.range(of: #"\b(?:language|lang|l)\.text\s*\("#, options: .regularExpression) == nil, "\(fileName) uses binary .text(")

            if fileName == "LioSurvivalBridgeModels.swift" {
                foundCompleteFileProtection = source.contains(".completeFileProtection")
            }
            if fileName == "LioSurvivalBridgeData.swift" {
                #expect(!source.contains("printed_indications"), "ADR-0018 §2.4 forbids printed_indications extraction")
                #expect(!source.contains("otcLiteralGlossary"), "ADR-0018 §2.4 forbids hardcoded unverified drug glossary")
                for forbiddenDrug in ["对乙酰氨基酚", "Acetaminophen", "Paracetamol", "Ibuprofen", "Montmorillonite", "Loratadine", "蒙脱石散", "氯雷他定", "口服补液盐"] {
                    #expect(!source.contains(forbiddenDrug), "ADR-0018 §2.4 forbids hardcoded unverified drug in \(fileName): \(forbiddenDrug)")
                }
            }
            if fileName == "LioExpensePackView.swift" {
                foundOnDisappearCleanup = source.contains(".onDisappear") && source.contains("cleanupTempFiles()")
                #expect(source.contains("@State private var fileExporter: LioSurvivalExpenseFileExporter"))
                #expect(source.contains("if isPackEnabled, let concurFileURL, let expensifyFileURL"))
                #expect(!source.contains("$9.99"))
                #expect(!source.contains("maxWidth: 120"))
                for steering in LioSurvivalBridgeComplianceGuard.forbiddenIOSSteeringTerms {
                    #expect(!source.lowercased().contains(steering), "\(fileName) contains steering term: \(steering)")
                }
            }
            if fileName == "LioSurvivalBridgeView.swift" {
                foundCGImageSourceThumbnail = source.contains("CGImageSourceCreateThumbnailAtIndex")
                    && source.contains("kCGImageSourceCreateThumbnailWithTransform")
                foundOCRTaskCancel = source.contains("ocrTask?.cancel()")
                #expect(!source.contains(".lineLimit(2)"))
            }
        }
        #expect(foundCompleteFileProtection)
        #expect(foundOnDisappearCleanup)
        #expect(foundCGImageSourceThumbnail)
        #expect(foundOCRTaskCancel)
    }
}
