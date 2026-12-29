import Foundation
import Testing
@testable import CJLioUser

/// Build 112-B (`#B04 G2C Living`) test suite:
/// 1. Full 8-language parity across 8 cities, onboarding steps, 12 lease clauses, 12 daily replies & disclaimers (zero binary `.text()`).
/// 2. 183-day cumulative stay & Z/X/Q/S 30-day residence permit boundary calculations (182 vs 183, leap year 2028, overlap merge, projection).
/// 3. Pure Simplified Chinese BrightFace ShowCard invariant: zero double greeting ("您好" == 1), zero double thanks ("谢谢" == 1).
/// 4. Honest compliance disclosures (no digital nomad visa, 30-day visa-free no local work, non-legal/non-tax advice).
/// 5. Sign-out & account-deletion local cleanup verification (zero PII persistence, complete erasure).
@Suite struct LioLivingOSTests {
    private static let repoRoot: URL = {
        var url = URL(fileURLWithPath: #filePath)
        for _ in 0..<6 { url.deleteLastPathComponent() }
        return url
    }()

    private static let livingSourcesDir = repoRoot
        .appendingPathComponent("ios/Modules/CJShell/Sources/CJLioUser/Living")

    // MARK: - 1. Full 8-Language Parity, 8 Cities + 12 Lease Clauses + 12 Daily Replies & Zero Binary .text()

    @Test func eightCitiesTwelveLeaseClausesAndDailyRepliesHaveCompleteEightLanguageParity() throws {
        #expect(LioLivingCity.allCases == [.beijing, .shanghai, .guangzhou, .shenzhen, .chengdu, .hangzhou, .dali, .sanya])
        #expect(LioLivingData.leaseClauses.count == 12)
        #expect(LioLivingData.leaseClauses.map(\.number) == Array(1...12))
        #expect(LioLivingData.messageTemplates.count == 12)

        // Verify 1:1 city slug parity with backend `living.json` scene pack.
        let livingPackURL = Self.repoRoot.appendingPathComponent("backend/cj_api/scene_packs/living.json")
        let livingPackData = try Data(contentsOf: livingPackURL)
        let livingPack = try #require(try JSONSerialization.jsonObject(with: livingPackData) as? [String: Any])
        let backendCities = try #require(livingPack["cities"] as? [String])
        #expect(LioLivingCity.allCases.map(\.rawValue) == backendCities)

        let expectedAdcodes: [LioLivingCity: String] = [
            .beijing: "110000",
            .shanghai: "310000",
            .guangzhou: "440100",
            .shenzhen: "440300",
            .chengdu: "510100",
            .hangzhou: "330100",
            .dali: "532900",
            .sanya: "460200",
        ]
        let nonEN: [LioLanguage] = [.chinese, .french, .japanese, .russian, .spanish, .korean, .german]

        for city in LioLivingCity.allCases {
            #expect(city.adcode == expectedAdcodes[city])
            let enTagline = city.tagline(.english)
            for lang in nonEN {
                #expect(!city.title(lang).isEmpty)
                #expect(city.tagline(lang) != enTagline, "\(city.rawValue) tagline fell back to EN for \(lang)")
            }

            let steps = LioLivingData.onboardingSteps(for: city)
            #expect(steps.count == 4)
            #expect(steps.first?.showsLandlordRegistrationCard == true)
            for step in steps {
                let enTitle = step.title.text(.english)
                let enDetail = step.detail.text(.english)
                let enTip = step.tip.text(.english)
                for lang in nonEN {
                    #expect(step.title.text(lang) != enTitle, "\(step.id) title fell back to EN for \(lang)")
                    #expect(step.detail.text(lang) != enDetail, "\(step.id) detail fell back to EN for \(lang)")
                    #expect(step.tip.text(lang) != enTip, "\(step.id) tip fell back to EN for \(lang)")
                }
            }
        }

        for clause in LioLivingData.leaseClauses {
            let enTitle = clause.title.text(.english)
            let enFlag = clause.redFlag.text(.english)
            let enAction = clause.checkAction.text(.english)
            let enGloss = clause.politeGloss.text(.english)
            for lang in nonEN {
                #expect(clause.title.text(lang) != enTitle, "\(clause.id) title fell back to EN for \(lang)")
                #expect(clause.redFlag.text(lang) != enFlag, "\(clause.id) redFlag fell back to EN for \(lang)")
                #expect(clause.checkAction.text(lang) != enAction, "\(clause.id) checkAction fell back to EN for \(lang)")
                #expect(clause.politeGloss.text(lang) != enGloss, "\(clause.id) politeGloss fell back to EN for \(lang)")
            }
        }

        for category in LioLivingMessageCategory.allCases {
            let templates = LioLivingData.messageTemplates.filter { $0.category == category }
            #expect(templates.count == 3, "Expected 3 templates in \(category.rawValue)")
            let enCat = category.title(.english)
            for lang in nonEN {
                #expect(category.title(lang) != enCat, "\(category.rawValue) fell back to EN for \(lang)")
            }
        }
        for template in LioLivingData.messageTemplates {
            #expect(!template.chineseReply.isEmpty)
            let enTitle = template.title.text(.english)
            let enScenario = template.scenario.text(.english)
            let enGloss = template.gloss.text(.english)
            for lang in nonEN {
                #expect(template.title.text(lang) != enTitle, "\(template.id) title fell back to EN for \(lang)")
                #expect(template.scenario.text(lang) != enScenario, "\(template.id) scenario fell back to EN for \(lang)")
                #expect(template.gloss.text(lang) != enGloss, "\(template.id) gloss fell back to EN for \(lang)")
            }
        }

        for permit in LioLivingPermitType.allCases {
            let enTitle = permit.title(.english)
            for lang in nonEN {
                #expect(permit.title(lang) != enTitle, "\(permit.rawValue) fell back to EN for \(lang)")
            }
        }

        // Static scan of every file in Living/: ZERO binary `.text(` calls, ZERO Apple 3.1.1 web steering.
        let files = try FileManager.default.contentsOfDirectory(at: Self.livingSourcesDir, includingPropertiesForKeys: nil)
            .filter { $0.pathExtension == "swift" }
        #expect(files.count == 3)
        let binaryRegex = try NSRegularExpression(pattern: #"\b(?:language|lang|l)\.text\s*\("#)
        for file in files {
            let src = try String(contentsOf: file, encoding: .utf8)
            let hits = binaryRegex.matches(in: src, range: NSRange(src.startIndex..., in: src))
            #expect(hits.isEmpty, "Binary .text() found in \(file.lastPathComponent)")
            for forbidden in ["go2china.space/checkout", "go2china.space/living", "buy on web", "网页购买"] {
                #expect(!src.localizedCaseInsensitiveContains(forbidden), "Forbidden steering '\(forbidden)' in \(file.lastPathComponent)")
            }
        }
    }

    // MARK: - 2. 183-Day Cumulative Stay & Z/X/Q/S 30-Day Permit Boundary Calculations

    @Test func tax183DayBoundaryLeapYearOverlapAndProjectionCalculations() throws {
        // Non-leap year 2026: Jan 1 .. Jul 1 = 182 days (1 remaining); Jan 1 .. Jul 2 = 183 days (reached).
        let jan1 = try #require(LioLivingDay(year: 2026, month: 1, day: 1))
        let jul1 = try #require(LioLivingDay(year: 2026, month: 7, day: 1))
        let jul2 = try #require(LioLivingDay(year: 2026, month: 7, day: 2))

        let iv182 = try #require(LioLivingStayInterval(entryDay: jan1, exitDay: jul1))
        let summary182 = LioLivingResidenceCalculator.compute183Days(intervals: [iv182], calendarYear: 2026, today: jul1)
        #expect(summary182.cumulativeDays == 182)
        #expect(summary182.daysRemainingBefore183 == 1)
        #expect(summary182.reached183 == false)
        #expect(summary182.status == .critical)
        #expect(summary182.full24hInteriorDays == 180)

        let iv183 = try #require(LioLivingStayInterval(entryDay: jan1, exitDay: jul2))
        let summary183 = LioLivingResidenceCalculator.compute183Days(intervals: [iv183], calendarYear: 2026, today: jul2)
        #expect(summary183.cumulativeDays == 183)
        #expect(summary183.daysRemainingBefore183 == 0)
        #expect(summary183.reached183 == true)
        #expect(summary183.status == .reached183)
        #expect(summary183.projected183Day == nil)

        // Leap year 2028 with cross-year clipping: Dec 20, 2027 .. Jul 1, 2028 -> 183 days in 2028!
        let dec20Prev = try #require(LioLivingDay(year: 2027, month: 12, day: 20))
        let jul1Leap = try #require(LioLivingDay(year: 2028, month: 7, day: 1))
        let leapSpan = try #require(LioLivingStayInterval(entryDay: dec20Prev, exitDay: jul1Leap))
        let leapSummary = LioLivingResidenceCalculator.compute183Days(intervals: [leapSpan], calendarYear: 2028, today: jul1Leap)
        #expect(leapSummary.cumulativeDays == 183)
        #expect(leapSummary.reached183 == true)
        #expect(leapSummary.full24hInteriorDays == 182)

        // Overlapping spans merge cleanly & open stay projects exact Day 183 date.
        let jan10 = try #require(LioLivingDay(iso: "2026-01-10"))
        let feb10 = try #require(LioLivingDay(iso: "2026-02-10"))
        let feb01 = try #require(LioLivingDay(iso: "2026-02-01"))
        let feb20 = try #require(LioLivingDay(iso: "2026-02-20"))
        let may01 = try #require(LioLivingDay(iso: "2026-05-01"))
        let s1 = try #require(LioLivingStayInterval(entryDay: jan10, exitDay: feb10))
        let s2 = try #require(LioLivingStayInterval(entryDay: feb01, exitDay: feb20))
        let openStay = try #require(LioLivingStayInterval(entryDay: may01, exitDay: nil))
        let jun10 = try #require(LioLivingDay(iso: "2026-06-10"))
        let merged = LioLivingResidenceCalculator.compute183Days(
            intervals: [s1, s2, openStay],
            calendarYear: 2026,
            today: jun10
        )
        #expect(merged.mergedIntervalCount == 2)
        #expect(merged.cumulativeDays == 83) // 42 + 41
        #expect(merged.daysRemainingBefore183 == 100)
        #expect(merged.currentlyInChina == true)
        #expect(merged.projected183Day == LioLivingDay(iso: "2026-09-18"))

        // Reversed interval rejected fail-closed.
        #expect(LioLivingStayInterval(entryDay: jul2, exitDay: jul1) == nil)
        // Invalid calendar date rejected fail-closed.
        #expect(LioLivingDay(year: 2026, month: 2, day: 29) == nil)
        #expect(LioLivingDay(year: 2028, month: 2, day: 29) != nil)

        // Adjacent (3/1..3/10 + 3/11..3/20 -> 8 + 8 = 16) and same-day exit/re-entry
        // (3/1..3/10 + 3/10..3/20 -> 3/1, 3/10, 3/20 excluded -> 8 + 9 = 17, NOT bridged 18).
        let mar01 = try #require(LioLivingDay(iso: "2026-03-01"))
        let mar10 = try #require(LioLivingDay(iso: "2026-03-10"))
        let mar11 = try #require(LioLivingDay(iso: "2026-03-11"))
        let mar20 = try #require(LioLivingDay(iso: "2026-03-20"))
        let adjA = try #require(LioLivingStayInterval(entryDay: mar01, exitDay: mar10))
        let adjB = try #require(LioLivingStayInterval(entryDay: mar11, exitDay: mar20))
        let adjSummary = LioLivingResidenceCalculator.compute183Days(intervals: [adjA, adjB], calendarYear: 2026, today: jun10)
        #expect(adjSummary.cumulativeDays == 20)
        #expect(adjSummary.full24hInteriorDays == 16)

        let sameB = try #require(LioLivingStayInterval(entryDay: mar10, exitDay: mar20))
        let sameSummary = LioLivingResidenceCalculator.compute183Days(intervals: [adjA, sameB], calendarYear: 2026, today: jun10)
        #expect(sameSummary.cumulativeDays == 20)
        #expect(sameSummary.full24hInteriorDays == 17)

        // Ongoing stays: `today` itself is not yet a full 24h day (6/1..nil on 6/10 -> 8; 12/20..nil on 1/1 -> 0).
        let jun01 = try #require(LioLivingDay(iso: "2026-06-01"))
        let ongoingJun = try #require(LioLivingStayInterval(entryDay: jun01, exitDay: nil))
        let ongoingSummary = LioLivingResidenceCalculator.compute183Days(intervals: [ongoingJun], calendarYear: 2026, today: jun10)
        #expect(ongoingSummary.cumulativeDays == 10)
        #expect(ongoingSummary.full24hInteriorDays == 8)
        #expect(ongoingSummary.currentlyInChina == true)

        let dec20 = try #require(LioLivingDay(iso: "2025-12-20"))
        let ongoingNY = try #require(LioLivingStayInterval(entryDay: dec20, exitDay: nil))
        let nySummary = LioLivingResidenceCalculator.compute183Days(intervals: [ongoingNY], calendarYear: 2026, today: jan1)
        #expect(nySummary.cumulativeDays == 1)
        #expect(nySummary.full24hInteriorDays == 0)
        #expect(nySummary.currentlyInChina == true)

        // Future planned exit (5/1..6/20 on today=6/10) reports currentlyInChina == true and full24h stops at 6/9 (39d).
        let jun20 = try #require(LioLivingDay(iso: "2026-06-20"))
        let futureExit = try #require(LioLivingStayInterval(entryDay: may01, exitDay: jun20))
        let futureSummary = LioLivingResidenceCalculator.compute183Days(intervals: [futureExit], calendarYear: 2026, today: jun10)
        #expect(futureSummary.currentlyInChina == true)
        #expect(futureSummary.cumulativeDays == 41)
        #expect(futureSummary.full24hInteriorDays == 39)
        #expect(futureSummary.projected183Day == nil)
    }

    @Test func datePickerCrossTimezoneConversionHasZeroOffByOneDrift() throws {
        let target = try #require(LioLivingDay(year: 2026, month: 1, day: 1))
        for tzID in ["Asia/Tokyo", "America/Los_Angeles", "Asia/Shanghai", "Europe/Berlin"] {
            let tz = try #require(TimeZone(identifier: tzID))
            // Round-trip via pickerDate -> init(picked:)
            let pickedDate = target.pickerDate(timeZone: tz)
            #expect(LioLivingDay(picked: pickedDate, timeZone: tz) == target, "Round-trip drift in \(tzID)")

            // Midnight + 5 minutes in Tokyo (UTC+9) is still Dec 31 in Beijing (UTC+8),
            // yet `init(picked:timeZone:)` MUST preserve Jan 1!
            var cal = Calendar(identifier: .gregorian)
            cal.timeZone = tz
            let justAfterMidnight = try #require(cal.date(from: DateComponents(year: 2026, month: 1, day: 1, hour: 0, minute: 5)))
            #expect(LioLivingDay(picked: justAfterMidnight, timeZone: tz) == target, "Midnight drift in \(tzID)")
        }
    }

    @Test func residencePermitRenewal30DayBoundariesForZXQS() throws {
        let expiry = try #require(LioLivingDay(iso: "2026-10-31"))
        let day31 = try #require(LioLivingDay(iso: "2026-09-30"))
        let day30 = try #require(LioLivingDay(iso: "2026-10-01"))
        let day7 = try #require(LioLivingDay(iso: "2026-10-24"))
        let dayOver = try #require(LioLivingDay(iso: "2026-11-01"))

        for permit in [LioLivingPermitType.zWork, .xStudy, .qFamily, .sPrivate] {
            #expect(permit.isResidencePermit == true)

            let s31 = LioLivingResidenceCalculator.computePermitRenewal(permitType: permit, expiryDay: expiry, today: day31)
            #expect(s31.daysRemaining == 31)
            #expect(s31.isRenewalWindowOpen == false)
            #expect(s31.urgency == .upcomingSoon)
            #expect(s31.recommendedApplyBy == day30)

            let s30 = LioLivingResidenceCalculator.computePermitRenewal(permitType: permit, expiryDay: expiry, today: day30)
            #expect(s30.daysRemaining == 30)
            #expect(s30.isRenewalWindowOpen == true)
            #expect(s30.urgency == .renewalWindow)

            let s7 = LioLivingResidenceCalculator.computePermitRenewal(permitType: permit, expiryDay: expiry, today: day7)
            #expect(s7.daysRemaining == 7)
            #expect(s7.isRenewalWindowOpen == true)
            #expect(s7.urgency == .urgent)

            let sExpired = LioLivingResidenceCalculator.computePermitRenewal(permitType: permit, expiryDay: expiry, today: dayOver)
            #expect(sExpired.isExpired == true)
            #expect(sExpired.isRenewalWindowOpen == false)
            #expect(sExpired.urgency == .expired)
        }

        // Custom lead_days < 7 preserves logical consistency between urgency and isRenewalWindowOpen.
        let day6 = try #require(LioLivingDay(iso: "2026-10-25"))
        let day5 = try #require(LioLivingDay(iso: "2026-10-26"))
        let shortOut = LioLivingResidenceCalculator.computePermitRenewal(permitType: .zWork, expiryDay: expiry, today: day6, leadDays: 5)
        #expect(shortOut.isRenewalWindowOpen == false)
        #expect(shortOut.urgency == .upcomingSoon)
        let shortIn = LioLivingResidenceCalculator.computePermitRenewal(permitType: .zWork, expiryDay: expiry, today: day5, leadDays: 5)
        #expect(shortIn.isRenewalWindowOpen == true)
        #expect(shortIn.urgency == .urgent)

        // 30-day visa-free stays NEVER trigger the 30-day residence permit renewal window or an apply-by date!
        #expect(LioLivingPermitType.visaFree30.isResidencePermit == false)
        let vf15 = LioLivingResidenceCalculator.computePermitRenewal(permitType: .visaFree30, expiryDay: expiry, today: try #require(LioLivingDay(iso: "2026-10-16")))
        #expect(vf15.recommendedApplyBy == nil)
        #expect(vf15.isRenewalWindowOpen == false)
        #expect(vf15.urgency == .valid)

        let vf7 = LioLivingResidenceCalculator.computePermitRenewal(permitType: .visaFree30, expiryDay: expiry, today: day7)
        #expect(vf7.recommendedApplyBy == nil)
        #expect(vf7.isRenewalWindowOpen == false)
        #expect(vf7.urgency == .upcomingSoon)

        let vf3 = LioLivingResidenceCalculator.computePermitRenewal(permitType: .visaFree30, expiryDay: expiry, today: try #require(LioLivingDay(iso: "2026-10-28")))
        #expect(vf3.recommendedApplyBy == nil)
        #expect(vf3.isRenewalWindowOpen == false)
        #expect(vf3.urgency == .urgent)

        let vfOver = LioLivingResidenceCalculator.computePermitRenewal(permitType: .visaFree30, expiryDay: expiry, today: dayOver)
        #expect(vfOver.recommendedApplyBy == nil)
        #expect(vfOver.isRenewalWindowOpen == false)
        #expect(vfOver.isExpired == true)
        #expect(vfOver.urgency == .expired)
    }

    // MARK: - 3. Pure-Chinese BrightFace Invariant (Zero Double Greeting, Zero Double Thanks)

    @Test func allLivingShowCardsPreservePureChineseBrightFaceWithSingleGreetingAndSingleThanks() {
        func verifyBrightFace(_ card: LioShowCardContent, label: String) {
            let topParts = [card.brightFace.greeting, card.leadZH, card.brightFace.main].compactMap { $0 }
            let top = topParts.joined(separator: "\n")
            let helloCount = top.components(separatedBy: "您好").count - 1
            #expect(helloCount == 1, "\(label): expected exactly 1 '您好', got \(helloCount) in: \(top)")

            let bottomParts = card.detailsZH + [card.noteZH, card.brightFaceClosing].compactMap { $0 }
            let bottom = bottomParts.joined(separator: "\n")
            let thanksCount = ["谢谢", "多谢", "感谢"].reduce(0) { acc, word in
                acc + (bottom.components(separatedBy: word).count - 1)
            }
            #expect(thanksCount == 1, "\(label): expected exactly 1 thanks phrase (谢谢/多谢/感谢), got \(thanksCount) in: \(bottom)")
        }

        // 1. Landlord 24h police registration ShowCard across all 8 languages.
        let enLandlord = LioLivingData.landlordRegistrationShowCard(language: .english)
        for lang in LioLanguage.allCases {
            let card = LioLivingData.landlordRegistrationShowCard(language: lang)
            verifyBrightFace(card, label: "landlord.\(lang)")
            #expect(card.brightFace.greeting == enLandlord.brightFace.greeting)
            #expect(card.leadZH == enLandlord.leadZH)
            #expect(card.brightFace.main == enLandlord.brightFace.main)
            #expect(card.detailsZH == enLandlord.detailsZH)
            #expect(card.noteZH == enLandlord.noteZH)
            if lang != .english && lang != .chinese {
                #expect(card.glossLanguage == lang)
                #expect(card.gloss.first?.isEmpty == false)
                #expect(card.gloss.first != card.english.first)
            }
        }

        // 2. All 12 lease negotiation ShowCards across all 8 languages.
        for clause in LioLivingData.leaseClauses {
            let enCard = clause.showCard(language: .english)
            for lang in LioLanguage.allCases {
                let card = clause.showCard(language: lang)
                verifyBrightFace(card, label: "lease.\(clause.id).\(lang)")
                #expect(card.leadZH == enCard.leadZH)
                #expect(card.brightFace.main == enCard.brightFace.main)
                #expect(card.detailsZH == enCard.detailsZH)
                #expect(card.noteZH == enCard.noteZH)
            }
        }

        // 3. All 12 daily reply ShowCards across all 8 languages.
        for template in LioLivingData.messageTemplates {
            let enCard = template.showCard(language: .english)
            for lang in LioLanguage.allCases {
                let card = template.showCard(language: lang)
                verifyBrightFace(card, label: "message.\(template.id).\(lang)")
                #expect(card.leadZH == enCard.leadZH)
                #expect(card.brightFace.main == enCard.brightFace.main)
                #expect(card.detailsZH == enCard.detailsZH)
                #expect(card.noteZH == enCard.noteZH)
            }
        }
    }

    // MARK: - 4. Honest Compliance Disclosures (8 Languages)

    @Test func complianceDisclosuresCoverAllEightLanguagesAndStateHonestBoundaries() {
        let nonEN: [LioLanguage] = [.chinese, .french, .japanese, .russian, .spanish, .korean, .german]
        for copy in [
            LioLivingData.entryTitle,
            LioLivingData.entrySubtitle,
            LioLivingData.leaseDisclaimerFull,
            LioLivingData.leaseDisclaimerShort,
            LioLivingData.honestNomadNotice,
            LioLivingData.nonTaxDisclaimer,
        ] {
            let en = copy.text(.english)
            #expect(!en.isEmpty)
            for lang in nonEN {
                #expect(!copy.text(lang).isEmpty)
                #expect(copy.text(lang) != en, "Compliance/entry copy fell back to EN for \(lang)")
            }
        }
        #expect(LioLivingData.honestNomadNotice.text(.english).localizedCaseInsensitiveContains("no dedicated digital nomad visa"))
        #expect(LioLivingData.honestNomadNotice.text(.chinese).contains("数字游民签证"))
        #expect(LioLivingData.leaseDisclaimerFull.text(.english).localizedCaseInsensitiveContains("not PRC legal advice"))
        #expect(LioLivingData.leaseDisclaimerFull.text(.chinese).contains("不构成中国执业律师法律意见"))
        // P1-5 translation accuracy locks: Korean Dali = 달리 (never 다리); Japanese disclaimer = 中英対照.
        #expect(LioLivingCity.dali.title(.korean) == "달리")
        #expect(!LioLivingCity.dali.tagline(.korean).contains("다리"))
        #expect(LioLivingData.leaseDisclaimerShort.text(.japanese) == "中英対照の情報補助のみ・法的助言ではありません。")
    }

    // MARK: - 5. Local Storage Isolation, Sign-Out Memory Purge & Account-Deletion Cleanup

    @Test @MainActor func localStoreIsolatesAccountsAndClearsCompletelyOnSignOutAndDeletion() throws {
        let root = FileManager.default.temporaryDirectory
            .appendingPathComponent("lio-living-test-\(UUID().uuidString)", isDirectory: true)
        let acctA = root.appendingPathComponent("acctA", isDirectory: true)
        let acctB = root.appendingPathComponent("acctB", isDirectory: true)
        try FileManager.default.createDirectory(at: acctA, withIntermediateDirectories: true)
        try FileManager.default.createDirectory(at: acctB, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: root) }

        let suiteName = "lio.living.test.\(UUID().uuidString)"
        let defaults = try #require(UserDefaults(suiteName: suiteName))
        defer { defaults.removePersistentDomain(forName: suiteName) }

        // Account A saves local progress, permit expiry & stay interval inside its isolated directory.
        let storeA = LioLivingStore(directory: LioLivingStore.storageDirectory(inMessageDirectory: acctA), defaults: defaults)
        storeA.selectCity(.dali)
        storeA.toggleOnboardingStep("dali.police")
        storeA.toggleLeaseClause("police_registration_cooperation")
        let expiry = try #require(LioLivingDay(iso: "2027-06-30"))
        storeA.updatePermit(type: .zWork, expiryDay: expiry)
        let entry = try #require(LioLivingDay(iso: "2026-03-01"))
        #expect(storeA.addStayInterval(entryDay: entry, exitDay: nil))

        // Verify on-disk file has strict 0o600 POSIX permissions.
        let filePathA = LioLivingStore.storageDirectory(inMessageDirectory: acctA)
            .appendingPathComponent(LioLivingStore.fileName)
        let attrs = try FileManager.default.attributesOfItem(atPath: filePathA.path)
        #expect((attrs[.posixPermissions] as? NSNumber)?.intValue == 0o600)

        // Account B reads its own isolated folder and sees ZERO data from Account A.
        let storeB = LioLivingStore(directory: LioLivingStore.storageDirectory(inMessageDirectory: acctB), defaults: defaults)
        storeB.reload()
        #expect(storeB.state.completedStepIDs.isEmpty)
        #expect(storeB.state.checkedLeaseClauseIDs.isEmpty)
        #expect(storeB.state.permitExpiryDay == nil)
        #expect(storeB.state.stayIntervals.isEmpty)

        // Transient session drop (true -> false -> true):
        // 1. `unbindAndClearMemory()` wipes RAM and disables ALL disk & UserDefaults writes.
        // 2. Any UI mutation while unbound MUST NOT overwrite acctA's disk file OR leak into `defaults`.
        // 3. Rebinding with `sessionAvailable: true` restores acctA's exact untouched on-disk state!
        storeA.bind(directory: LioLivingStore.storageDirectory(inMessageDirectory: acctA), sessionAvailable: false, defaults: defaults)
        #expect(storeA.state.stayIntervals.isEmpty)
        #expect(storeA.state.permitExpiryDay == nil)
        storeA.selectCity(.beijing)
        storeA.toggleOnboardingStep("beijing.police")
        #expect(defaults.data(forKey: LioLivingStore.defaultsKey) == nil, "Unbound session must NEVER write global UserDefaults")

        storeA.bind(directory: LioLivingStore.storageDirectory(inMessageDirectory: acctA), sessionAvailable: true, defaults: defaults)
        #expect(storeA.state.selectedCity == .dali, "Disk file must survive transient session drop untouched")
        #expect(storeA.state.stayIntervals.count == 1)
        #expect(storeA.state.permitExpiryDay == expiry)

        // Default unbound store (no account directory) stays strictly in-memory and never writes UserDefaults.
        let ephemeralStore = LioLivingStore(directory: nil, defaults: defaults)
        ephemeralStore.selectCity(.sanya)
        #expect(defaults.data(forKey: LioLivingStore.defaultsKey) == nil)

        // Explicit opt-in fallback (used only in isolated tests) is wiped cleanly by `erase`.
        let fallbackStore = LioLivingStore(directory: nil, defaults: defaults, allowDefaultsFallback: true)
        fallbackStore.selectCity(.sanya)
        #expect(defaults.data(forKey: LioLivingStore.defaultsKey) != nil)
        LioLivingStore.erase(inMessageDirectory: nil, defaults: defaults)
        #expect(defaults.data(forKey: LioLivingStore.defaultsKey) == nil)

        // clearAll() erases the bound account file cleanly.
        storeA.clearAll()
        #expect(!FileManager.default.fileExists(atPath: filePathA.path))

        // Verify DevelopmentTripHost wires LioLivingCleanup into account deletion & LioMePages mounts entry.
        let hostSrc = try String(
            contentsOf: Self.repoRoot.appendingPathComponent("ios/App/DevelopmentTripHost.swift"),
            encoding: .utf8
        )
        #expect(hostSrc.contains("try LioLivingCleanup.erase(in: captured[0])"))

        let mePagesSrc = try String(
            contentsOf: Self.repoRoot.appendingPathComponent("ios/Modules/CJShell/Sources/CJLioUser/LioMePages.swift"),
            encoding: .utf8
        )
        #expect(mePagesSrc.contains("LioLivingView(language: language)"))
        #expect(mePagesSrc.contains("LioLivingEntryTile(language: language)"))
    }
}
