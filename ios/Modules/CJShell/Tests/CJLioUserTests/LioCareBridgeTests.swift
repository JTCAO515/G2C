import Foundation
import Testing
@testable import CJLioUser

/// Build 113-A (`#B02 China Care & Wellness Bridge`) comprehensive native iOS test suite:
/// 1. Full 8-language parity (`en/zh/fr/ja/ru/es/ko/de`, zero English fallback, zero binary `.text()`).
/// 2. 6-city public Grade-A Tertiary directory with ADR-0018 strict neutrality (`officialOnly == true`,
///    `partnerLinks == false`, `commissionRate == 0`).
/// 3. `GB/T 47801-2026` 12 positive permitted duties vs. 7 negative prohibited clinical/legal redlines.
/// 4. 4 BrightFace pure Simplified Chinese hospital front-desk ShowCards: strictly pure Simplified Chinese,
///    exact single greeting (`您好 == 1`), exact single gratitude (`谢谢|多谢|感谢 == 1`).
/// 5. Zero clinical/drug/dosage/efficacy terms, Apple 3.1.1 anti-steering, zero `UserDefaults`,
///    zero inline `DateFormatter()`/`NumberFormatter()`, and LioTheme design-token hygiene.
@Suite struct LioCareBridgeTests {
    private static let repoRoot: URL = {
        var url = URL(fileURLWithPath: #filePath)
        for _ in 0..<6 { url.deleteLastPathComponent() }
        return url
    }()

    private static let careBridgeDir = repoRoot
        .appendingPathComponent("ios/Modules/CJShell/Sources/CJLioUser/CareBridge")

    private static let forbiddenClinicalRegex = try! NSRegularExpression(
        pattern: #"\b(?:ibuprofen|amoxicillin|paracetamol|acetaminophen|aspirin|penicillin|metformin|ozempic|take\s+\d+\s*mg|500\s*mg|200\s*mg|guaranteed\s+cure|miracle\s+cure|private\s+clinic\s+partner)\b|(?:阿莫西林|布洛芬|对乙酰氨基酚|头孢|每日三次每次|包治百病|根治癌症|私立诊所返佣|付费陪诊推荐)"#,
        options: [.caseInsensitive]
    )

    // MARK: - 1. Full 8-Language Parity & Zero English Fallback

    @Test func fullEightLanguageParityAcrossCitiesHospitalsPeizhenPrepHotlinesAndShowCards() {
        let nonEN: [LioLanguage] = [.chinese, .french, .japanese, .russian, .spanish, .korean, .german]
        #expect(LioLanguage.allCases.count == 8)
        #expect(LioCareCity.allCases == [.beijing, .shanghai, .guangzhou, .chengdu, .shenzhen, .hainan])
        #expect(LioCareBridgeData.hospitals.count == 8)
        #expect(LioCareBridgeData.peizhenPositiveRules.count == 12)
        #expect(LioCareBridgeData.peizhenNegativeRules.count == 7)
        #expect(LioCareBridgeData.prepItems.count == 8)
        #expect(LioCareBridgeData.hotlines.map(\.number) == ["120", "12320", "12345", "12315"])
        #expect(LioCareBridgeData.showCards.count == 4)

        func assertLocalized(_ copy: LioCareCopy, label: String) {
            let enText = copy.text(.english)
            #expect(!enText.isEmpty, "\(label) EN empty")
            for lang in nonEN {
                let localized = copy.text(lang)
                #expect(!localized.isEmpty, "\(label) \(lang) empty")
                #expect(localized != enText, "\(label) fell back to EN for \(lang)")
                #expect(!LioCareComplianceGuard.containsForbiddenIOSSteering(localized), "\(label) steering in \(lang)")
                let range = NSRange(localized.startIndex..., in: localized)
                #expect(Self.forbiddenClinicalRegex.firstMatch(in: localized, range: range) == nil, "\(label) clinical term in \(lang)")
            }
            let enRange = NSRange(enText.startIndex..., in: enText)
            #expect(Self.forbiddenClinicalRegex.firstMatch(in: enText, range: enRange) == nil, "\(label) clinical term in EN")
        }

        assertLocalized(LioCareBridgeData.entryTitle, label: "entryTitle")
        assertLocalized(LioCareBridgeData.entrySubtitle, label: "entrySubtitle")
        assertLocalized(LioCareBridgeData.nonClinicalDisclaimer, label: "nonClinicalDisclaimer")
        assertLocalized(LioCareBridgeData.adr0018Badge, label: "adr0018Badge")
        assertLocalized(LioCareBridgeData.adr0018Notice, label: "adr0018Notice")
        assertLocalized(LioCareBridgeData.zeroPiiNotice, label: "zeroPiiNotice")
        assertLocalized(LioCareBridgeData.peizhenHeader, label: "peizhenHeader")

        for city in LioCareCity.allCases {
            #expect(!LioCareBridgeData.hospitals(for: city).isEmpty, "City \(city.rawValue) has no public hospitals")
            let enTag = city.tagline(.english)
            for lang in nonEN {
                #expect(!city.title(lang).isEmpty)
                #expect(city.tagline(lang) != enTag, "\(city.rawValue) tagline fell back to EN for \(lang)")
            }
        }

        for hospital in LioCareBridgeData.hospitals {
            assertLocalized(hospital.name, label: "\(hospital.id).name")
            assertLocalized(hospital.bookingNote, label: "\(hospital.id).bookingNote")
            assertLocalized(hospital.gopNote, label: "\(hospital.id).gopNote")
            assertLocalized(hospital.warning, label: "\(hospital.id).warning")
        }

        for rule in LioCareBridgeData.peizhenPositiveRules + LioCareBridgeData.peizhenNegativeRules {
            assertLocalized(rule.title, label: "\(rule.id).title")
            assertLocalized(rule.detail, label: "\(rule.id).detail")
        }

        for category in LioCarePrepCategory.allCases {
            let enTitle = category.title(.english)
            for lang in nonEN {
                #expect(category.title(lang) != enTitle, "Prep category \(category.rawValue) fell back to EN for \(lang)")
            }
        }
        for item in LioCareBridgeData.prepItems {
            assertLocalized(item.title, label: "\(item.id).title")
            assertLocalized(item.detail, label: "\(item.id).detail")
        }

        for hotline in LioCareBridgeData.hotlines {
            assertLocalized(hotline.title, label: "hotline.\(hotline.number).title")
            assertLocalized(hotline.purpose, label: "hotline.\(hotline.number).purpose")
            assertLocalized(hotline.dialTip, label: "hotline.\(hotline.number).dialTip")
        }

        for card in LioCareBridgeData.showCards {
            assertLocalized(card.title, label: "card.\(card.id).title")
            assertLocalized(card.subtitle, label: "card.\(card.id).subtitle")
            assertLocalized(card.travelerGloss, label: "card.\(card.id).gloss")
            assertLocalized(card.travelerNote, label: "card.\(card.id).note")
        }
    }

    // MARK: - 2. ADR-0018 Public Neutrality & GB/T 47801-2026 Structural Invariants

    @Test func adr0018PublicHospitalNeutralityAndPeizhenStandardCounts() {
        for hospital in LioCareBridgeData.hospitals {
            #expect(hospital.officialOnly == true, "\(hospital.id) must be officialOnly")
            #expect(hospital.partnerLinks == false, "\(hospital.id) must have partnerLinks=false")
            #expect(hospital.commissionRate == 0, "\(hospital.id) must have 0% commission")
            #expect(hospital.officialURL.hasPrefix("https://"), "\(hospital.id) must use official https URL")
            #expect(!LioCareComplianceGuard.containsForbiddenIOSSteering(hospital.officialURL, surface: "ios"))
        }

        let gyfyy = LioCareBridgeData.hospitals.first { $0.id == "guangzhou-gyfyy-public" }
        #expect(gyfyy != nil)
        #expect(gyfyy?.addressZH.contains("海印院区") == true)
        #expect(gyfyy?.addressEN.contains("Haiyin: No. 1 Kangda Rd") == true)

        #expect(LioCareBridgeData.peizhenPositiveRules.map(\.number) == Array(1...12))
        #expect(LioCareBridgeData.peizhenPositiveRules.allSatisfy { $0.isAllowed })
        #expect(LioCareBridgeData.peizhenNegativeRules.map(\.number) == Array(1...7))
        #expect(LioCareBridgeData.peizhenNegativeRules.allSatisfy { !$0.isAllowed })
    }

    // MARK: - 3. Four BrightFace Cards: Pure Simplified Chinese, Single Greeting & Single Thanks (== 1)

    @Test func fourBrightFaceHospitalCardsEnforcePureChineseSingleGreetingAndSingleGratitude() {
        #expect(
            LioCareBridgeData.showCards.map(\.id) == [
                "passport-registration",
                "insurance-gop",
                "records-einvoice",
                "emergency-120-help",
            ]
        )

        for card in LioCareBridgeData.showCards {
            for lang in LioLanguage.allCases {
                let face = card.renderedBrightFaceText(language: lang)
                #expect(
                    LioCareComplianceGuard.isStrictlyPureSimplifiedChinese(face),
                    "BrightFace \(card.id) leaked non-Chinese script: \(face)"
                )
                #expect(
                    LioCareComplianceGuard.countGreetingPhrases(in: face) == 1,
                    "BrightFace \(card.id) must contain exactly 1 您好 greeting: \(face)"
                )
                #expect(
                    LioCareComplianceGuard.countGratitudePhrases(in: face) == 1,
                    "BrightFace \(card.id) must contain strictly 1 gratitude phrase (谢谢/多谢/感谢): \(face)"
                )
                let range = NSRange(face.startIndex..., in: face)
                #expect(
                    Self.forbiddenClinicalRegex.firstMatch(in: face, range: range) == nil,
                    "BrightFace \(card.id) leaked clinical/drug term"
                )
            }
        }
    }

    // MARK: - 4. Apple 3.1.1, Zero UserDefaults, Zero Binary .text(), Zero Inline Formatters

    @Test func sourceAuditEnforcesApple311ZeroUserDefaultsZeroBinaryTextAndThemeCompliance() throws {
        let files = try FileManager.default.contentsOfDirectory(at: Self.careBridgeDir, includingPropertiesForKeys: nil)
            .filter { $0.pathExtension == "swift" }
        #expect(files.count == 3)

        let binaryRegex = try NSRegularExpression(pattern: #"\b(?:language|lang|l)\.text\s*\("#)
        for file in files {
            let src = try String(contentsOf: file, encoding: .utf8)
            let range = NSRange(src.startIndex..., in: src)
            #expect(binaryRegex.firstMatch(in: src, range: range) == nil, "Binary .text() in \(file.lastPathComponent)")
            #expect(!src.contains("UserDefaults"), "Global UserDefaults prohibited in \(file.lastPathComponent)")
            #expect(!src.contains("DateFormatter()"), "Inline DateFormatter() prohibited in \(file.lastPathComponent)")
            #expect(!src.contains("NumberFormatter()"), "Inline NumberFormatter() prohibited in \(file.lastPathComponent)")
            #expect(!src.contains("systemBackground"), "Use LioTheme instead of systemBackground in \(file.lastPathComponent)")

            // Exclude the guard array definition itself when checking Apple 3.1.1 steering terms
            let filtered = src.replacingOccurrences(
                of: #"public static let forbiddenIOSSteeringTerms: \[String\] = \[[\s\S]*?\]"#,
                with: "",
                options: .regularExpression
            )
            #expect(
                !LioCareComplianceGuard.containsForbiddenIOSSteering(filtered),
                "Apple 3.1.1 / ADR-0018 steering term leaked in \(file.lastPathComponent)"
            )
        }

        // Verify guard catches prohibited iOS steering phrases across hyphenated/spaced surfaces,
        // localized /care & /checkout routes, NFKC fullwidth & zero-width obfuscation.
        for surface in ["ios", "IOS", "ios_native", "ios-native", "iOS App", "app-store", "StoreKit"] {
            #expect(LioCareComplianceGuard.containsForbiddenIOSSteering("Visit go2china.space/care to buy on web", surface: surface))
            #expect(LioCareComplianceGuard.containsForbiddenIOSSteering("https://go2china.space/de/care", surface: surface))
            #expect(LioCareComplianceGuard.containsForbiddenIOSSteering("https://go2china.space/ar/care", surface: surface))
            #expect(LioCareComplianceGuard.containsForbiddenIOSSteering("https://go2china\u{200B}.space/zh/checkout", surface: surface))
            #expect(LioCareComplianceGuard.containsForbiddenIOSSteering("ｇｏ２ｃｈｉｎａ．ｓｐａｃｅ／ｃａｒｅ", surface: surface))
            #expect(LioCareComplianceGuard.containsForbiddenIOSSteering("付费陪诊下单享折扣", surface: surface))
            #expect(!LioCareComplianceGuard.containsForbiddenIOSSteering("https://ims.pumch.cn/index.html", surface: surface))
        }
        #expect(!LioCareComplianceGuard.containsForbiddenIOSSteering("https://go2china.space/de/care", surface: "web"))

        // Verify hospital.officialURL is rendered in LioCareBridgeView for Boao Lecheng & all official portals
        let viewSrc = try String(
            contentsOf: Self.careBridgeDir.appendingPathComponent("LioCareBridgeView.swift"),
            encoding: .utf8
        )
        #expect(viewSrc.contains("hospital.officialURL"))
        #expect(viewSrc.contains("AnyLayout(VStackLayout("))
    }
}
