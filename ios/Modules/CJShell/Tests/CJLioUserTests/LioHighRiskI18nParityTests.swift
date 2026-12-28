import Foundation
import Testing
@testable import CJLioUser

/// Issue #3645 (I18N-03): High-risk 7-language parity tests across all three domains
/// (Domain 1: Allergy / Diet / Emergency; Domain 2: Visa / 240h Transit / Safety / AI Disclaimers;
/// Domain 3: Privacy Paths & I18N-03 Fail-Closed Gates).
struct LioHighRiskI18nParityTests {
    private let allLanguages = LioLanguage.allCases
    private let fiveNewLanguages: [LioLanguage] = [.french, .japanese, .russian, .spanish, .korean]

    // MARK: - Domain 1: Emergency, Anti-Scam, Local Support & Medical Card

    @Test func antiScamGuideAndCardsCoverSevenLanguagesWithPureChineseBrightFace() {
        #expect(LioAntiScamData.validateIntegrity())
        #expect(LioAntiScamData.scenarios.count == 4)

        for language in allLanguages {
            let nav = LioAntiScamCopy.navigationTitle(language)
            let header = LioAntiScamCopy.policeCardHeader(language)
            let subtitle = LioAntiScamCopy.policeCardSubtitle(language)
            let sheetTitle = LioAntiScamCopy.policeCardSheetTitle(language)
            let show110 = LioAntiScamCopy.show110Card(language)
            let watch = LioAntiScamCopy.watchOutFor(language)
            let todo = LioAntiScamCopy.whatToDo(language)
            let refusal = LioAntiScamCopy.showRefusalCard(language)
            let footnote = LioAntiScamCopy.offlineFootnote(language)

            for text in [nav, header, subtitle, sheetTitle, show110, watch, todo, refusal, footnote] {
                #expect(!text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, "\(language.bcp47)")
            }
            // Authoritative hotlines 110 and 12315 must appear in every language's footnote.
            #expect(footnote.contains("110"), "\(language.bcp47) footnote missing 110")
            #expect(footnote.contains("12315"), "\(language.bcp47) footnote missing 12315")
            #expect(header.contains("110"), "\(language.bcp47) police header missing 110")
            #expect(subtitle.contains("110"), "\(language.bcp47) police subtitle missing 110")

            if fiveNewLanguages.contains(language) {
                #expect(nav != LioAntiScamCopy.navigationTitle(.english), "\(language.bcp47) nav fell back to EN")
                #expect(footnote != LioAntiScamCopy.offlineFootnote(.english), "\(language.bcp47) footnote fell back to EN")
                #expect(footnote != LioAntiScamCopy.offlineFootnote(.chinese), "\(language.bcp47) footnote fell back to ZH")
            }

            // Dual-track 110 police card keeps bright Chinese face immutable and localizes traveler gloss.
            let policeCard = LioAntiScamData.police110Card(for: language)
            #expect(policeCard.leadZH == LioAntiScamData.police110Card.leadZH)
            #expect(policeCard.mainZH == LioAntiScamData.police110Card.mainZH)
            #expect(policeCard.detailsZH == LioAntiScamData.police110Card.detailsZH)
            #expect(policeCard.noteZH == LioAntiScamData.police110Card.noteZH)
            #expect(policeCard.mainZH.contains("110"))
            #expect(policeCard.noteZH?.contains("12315") == true)
            #expect(policeCard.noteZH?.contains("120") == true)
            #expect(policeCard.travelerGloss.joined(separator: " ").contains("110"), "\(language.bcp47) police gloss missing 110")
            #expect(policeCard.travelerNote?.contains("12315") == true, "\(language.bcp47) police note missing 12315")
            #expect(policeCard.travelerNote?.contains("120") == true, "\(language.bcp47) police note missing 120")
            if fiveNewLanguages.contains(language) {
                #expect(policeCard.glossLanguage == language)
                #expect(policeCard.travelerGloss != policeCard.english, "\(language.bcp47) police gloss untranslated")
                #expect(policeCard.travelerNote != policeCard.noteEN, "\(language.bcp47) police note untranslated")
            }

            for scenario in LioAntiScamData.scenarios {
                #expect(!scenario.title(language).isEmpty)
                #expect(!scenario.cityTags(language).isEmpty)
                #expect(scenario.redFlags(language).count == scenario.redFlagsEN.count)
                #expect(scenario.tips(language).count == scenario.tipsEN.count)
                let card = scenario.showCardContent(for: language)
                #expect(card.mainZH == scenario.refusalZH)
                #expect(card.leadZH == "您好：")
                #expect(card.noteZH == "请勿拉扯或强行带离，谢谢。")
                if fiveNewLanguages.contains(language) {
                    #expect(scenario.title(language) != scenario.titleEN, "\(scenario.id) title EN leak in \(language.bcp47)")
                    #expect(scenario.redFlags(language) != scenario.redFlagsEN, "\(scenario.id) redFlags EN leak in \(language.bcp47)")
                    #expect(scenario.tips(language) != scenario.tipsEN, "\(scenario.id) tips EN leak in \(language.bcp47)")
                    #expect(card.travelerGloss != card.english, "\(scenario.id) gloss EN leak in \(language.bcp47)")
                    #expect(card.travelerNote != card.noteEN, "\(scenario.id) note EN leak in \(language.bcp47)")
                }
            }
        }
    }

    @Test func localSupportContactsAndCopyCoverSevenLanguages() {
        let allContacts = LocalSupportDirectory.emergencyContacts
            + LocalSupportDirectory.helpContacts
            + LocalSupportDirectory.consumerContacts

        for language in allLanguages {
            for contact in allContacts {
                let title = contact.title.localized(language)
                #expect(!title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, "\(contact.id) \(language.bcp47)")
                if let detail = contact.detail {
                    let detailText = detail.localized(language)
                    #expect(!detailText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, "\(contact.id) detail \(language.bcp47)")
                    if fiveNewLanguages.contains(language) {
                        #expect(detailText != detail.en, "\(contact.id) detail fell back to EN in \(language.bcp47)")
                        #expect(detailText != detail.zh, "\(contact.id) detail fell back to ZH in \(language.bcp47)")
                    }
                }
                if fiveNewLanguages.contains(language) {
                    // French "Police" and "Ambulance" are genuine cognates with English; all other entries differ.
                    let isFrenchCognate = (language == .french && (contact.id == "police" || contact.id == "ambulance"))
                    if !isFrenchCognate {
                        #expect(title != contact.title.en, "\(contact.id) title fell back to EN in \(language.bcp47)")
                    }
                    #expect(title != contact.title.zh || (language == .japanese && contact.id == "traffic"),
                            "\(contact.id) title fell back to ZH in \(language.bcp47)")
                }
            }

            let labels = [
                LioLocalSupportCopy.title(language),
                LioLocalSupportCopy.emergencyNumbers(language),
                LioLocalSupportCopy.helpLines(language),
                LioLocalSupportCopy.showAndFindHelp(language),
                LioLocalSupportCopy.antiScamDetail(language),
                LioLocalSupportCopy.showALocal(language),
                LioLocalSupportCopy.showALocalDetail(language),
                LioLocalSupportCopy.whereAmI(language),
                LioLocalSupportCopy.whereAmIDetail(language),
                LioLocalSupportCopy.consulatesGeneral(language),
                LioLocalSupportCopy.consulatesDetail(language),
                LioLocalSupportCopy.embassyLoadFailed(language),
                LioLocalSupportCopy.consumerServices(language),
                LioLocalSupportCopy.verifiedAsOf("2026-11-23", language),
                LioLocalSupportCopy.availabilityMayChange(language),
                LioLocalSupportCopy.callPrefix(language),
                LioLocalSupportCopy.myEmbassy(language),
                LioLocalSupportCopy.chooseNationality(language),
                LioLocalSupportCopy.changeNationality(language),
                LioLocalSupportCopy.cannotOpenDialer(language),
                LioLocalSupportCopy.callEmbassy(language),
                LioLocalSupportCopy.callConsular(language),
                LioLocalSupportCopy.copyAddress(language),
                LioLocalSupportCopy.openInMaps(language),
                LioLocalSupportCopy.mapsOfflineNote(language),
                LioLocalSupportCopy.mapsOpenFailed(language),
                LioLocalSupportCopy.noMatchingCountries(language),
                LioLocalSupportCopy.searchCountries(language),
            ]
            #expect(labels.allSatisfy { !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty })
            if fiveNewLanguages.contains(language) {
                #expect(LioLocalSupportCopy.title(language) != LioLocalSupportCopy.title(.english))
                #expect(LioLocalSupportCopy.emergencyNumbers(language) != LioLocalSupportCopy.emergencyNumbers(.english))
                #expect(LioLocalSupportCopy.availabilityMayChange(language) != LioLocalSupportCopy.availabilityMayChange(.english))
            }
        }
    }

    @Test func medicalCardFieldsAndDisclosureCoverSevenLanguages() {
        for language in allLanguages {
            for field in LocalMedicalCard.Field.allCases {
                let label = field.title(language)
                #expect(!label.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, "\(field.rawValue) \(language.bcp47)")
                if fiveNewLanguages.contains(language) {
                    #expect(label != field.title(.english), "\(field.rawValue) fell back to EN in \(language.bcp47)")
                    let isJapaneseKanjiMatch = (language == .japanese && (field == .bloodType || field == .insurer))
                    if !isJapaneseKanjiMatch {
                        #expect(label != field.title(.chinese), "\(field.rawValue) fell back to ZH in \(language.bcp47)")
                    }
                }
            }
            let disclosure = LioMedicalCardCopy.onDeviceDisclosure(language)
            #expect(!disclosure.isEmpty)
            if fiveNewLanguages.contains(language) {
                #expect(disclosure != LioMedicalCardCopy.onDeviceDisclosure(.english))
                #expect(disclosure != LioMedicalCardCopy.onDeviceDisclosure(.chinese))
                #expect(LioMedicalCardCopy.title(language) != LioMedicalCardCopy.title(.english))
                #expect(LioMedicalCardCopy.showMedicalCard(language) != LioMedicalCardCopy.showMedicalCard(.english))
            }
        }
    }

    // MARK: - Domain 2: Visa / 240h Transit Stay Timer & Arrival Mode

    @Test func visaStayCountdownAndArrivalModeCoverSevenLanguagesAndPlurals() throws {
        let entry = try #require(LioArrivalDay("2026-12-01"))
        let states: [LioVisaStayCountdownState] = [
            .compute(arrivalDay: entry, policy: .visaFree30, today: LioArrivalDay("2026-11-28")!),
            .compute(arrivalDay: entry, policy: .visaFree30, today: LioArrivalDay("2026-12-20")!),
            .compute(arrivalDay: entry, policy: .transit240h, today: LioArrivalDay("2026-12-08")!),
            .compute(arrivalDay: entry, policy: .transit240h, today: LioArrivalDay("2026-12-09")!),
            .compute(arrivalDay: entry, policy: .transit240h, today: LioArrivalDay("2026-12-10")!),
            .compute(arrivalDay: entry, policy: .visaFree15, today: LioArrivalDay("2026-12-20")!),
        ]

        // CLDR plural checks for Russian (nominative & genitive after `до`), French, Spanish.
        #expect(LioVisaStayCopy.russianDays(1) == "1 день")
        #expect(LioVisaStayCopy.russianDays(2) == "2 дня")
        #expect(LioVisaStayCopy.russianDays(5) == "5 дней")
        #expect(LioVisaStayCopy.russianDays(21) == "21 день")
        #expect(LioVisaStayCopy.russianDaysGenitive(1) == "1 дня")
        #expect(LioVisaStayCopy.russianDaysGenitive(2) == "2 дней")
        #expect(LioVisaStayCopy.russianDaysGenitive(10) == "10 дней")
        #expect(LioVisaStayCopy.russianDaysGenitive(21) == "21 дня")
        #expect(LioVisaStayCopy.russianDaysGenitive(30) == "30 дней")
        #expect(LioArrivalCopy.headlineVisaFree(maxDays: 30, .russian) == "Безвизовый въезд, до 30 дней")
        #expect(LioArrivalCopy.headlineTransit(maxDays: 10, .russian) == "Безвизовый транзит, до 10 дней")
        #expect(LioArrivalCopy.headlineVisaFree(maxDays: 21, .russian) == "Безвизовый въезд, до 21 дня")
        #expect(LioVisaStayCopy.frenchDays(1) == "1 jour")
        #expect(LioVisaStayCopy.frenchDays(3) == "3 jours")
        #expect(LioVisaStayCopy.spanishDays(1) == "1 día")
        #expect(LioVisaStayCopy.spanishDays(3) == "3 días")

        for language in allLanguages {
            for policy in LioVisaStayPolicy.allCases {
                let title = policy.title(language)
                let detail = policy.detail(language)
                #expect(!title.isEmpty && !detail.isEmpty)
                if policy == .transit240h {
                    #expect(title.contains("240"), "\(language.bcp47) transit title missing 240")
                    #expect(detail.contains("10"), "\(language.bcp47) transit detail missing 10")
                }
                if fiveNewLanguages.contains(language) {
                    #expect(title != policy.title(.english), "\(policy.rawValue) title EN leak in \(language.bcp47)")
                    #expect(detail != policy.detail(.english), "\(policy.rawValue) detail EN leak in \(language.bcp47)")
                }
            }

            for state in states {
                let headline = state.headline(language)
                #expect(!headline.isEmpty)
                if fiveNewLanguages.contains(language) {
                    #expect(headline != state.headline(.english), "headline EN leak in \(language.bcp47): \(headline)")
                    #expect(headline != state.headline(.chinese), "headline ZH leak in \(language.bcp47): \(headline)")
                }
            }

            let disclaimer = LioVisaStayCopy.onDeviceDisclaimer(language)
            #expect(!disclaimer.isEmpty)
            if fiveNewLanguages.contains(language) {
                #expect(disclaimer != LioVisaStayCopy.onDeviceDisclaimer(.english))
                #expect(LioVisaStayCopy.cardTitle(language) != LioVisaStayCopy.cardTitle(.english))
                #expect(LioVisaStayCopy.latestAllowedExit(language) != LioVisaStayCopy.latestAllowedExit(.english))
            }

            // Arrival checklist steps (emergency step keeps 110 & 120 in all 7 languages) + entry rules copy.
            for step in LioArrivalStep.allCases {
                #expect(!step.title(language).isEmpty)
                #expect(!step.summary(language).isEmpty)
                if step == .emergency {
                    #expect(step.summary(language).contains("110"), "\(language.bcp47) arrival emergency missing 110")
                    #expect(step.summary(language).contains("120"), "\(language.bcp47) arrival emergency missing 120")
                }
                if fiveNewLanguages.contains(language) {
                    #expect(step.title(language) != step.title(.english), "arrival step \(step) title EN leak in \(language.bcp47)")
                    #expect(step.summary(language) != step.summary(.english), "arrival step \(step) summary EN leak in \(language.bcp47)")
                }
            }

            let wins = LioArrivalCopy.officialNoticeAlwaysWins(language)
            #expect(!wins.isEmpty)
            let reasons: [LioArrivalDecision.Reason] = [
                .notCovered, .notVerified, .policyEnded, .policyMayEndDuringTrip, .stayAtLimit, .overdueForReview,
            ]
            for reason in reasons {
                let text = LioArrivalCopy.reasonText(reason, language)
                #expect(!text.isEmpty)
                if fiveNewLanguages.contains(language) {
                    #expect(text != LioArrivalCopy.reasonText(reason, .english), "reason \(reason) EN leak in \(language.bcp47)")
                }
            }
            if fiveNewLanguages.contains(language) {
                #expect(wins != LioArrivalCopy.officialNoticeAlwaysWins(.english))
                #expect(LioArrivalCopy.headlineVisaFree(maxDays: 30, language) != LioArrivalCopy.headlineVisaFree(maxDays: 30, .english))
                #expect(LioArrivalCopy.headlineTransit(maxDays: 10, language) != LioArrivalCopy.headlineTransit(maxDays: 10, .english))
            }

            // Arrival internet, airport transfer (no links, anti-tout warning) & taxi step strings in all 7 languages.
            for option in LioArrivalInternetOption.allCases {
                let title = option.title(language)
                let detail = option.detail(language)
                #expect(!title.isEmpty && !detail.isEmpty)
                #expect(!title.localizedCaseInsensitiveContains("http") && !detail.localizedCaseInsensitiveContains("http"))
                #expect(!title.contains("www.") && !detail.contains("www."))
                if fiveNewLanguages.contains(language) {
                    #expect(title != option.title(.english), "internet \(option) title EN leak in \(language.bcp47)")
                    #expect(detail != option.detail(.english), "internet \(option) detail EN leak in \(language.bcp47)")
                }
            }
            let internetFoot = LioArrivalInternetOption.footnote(language)
            #expect(!internetFoot.isEmpty && !internetFoot.localizedCaseInsensitiveContains("http"))
            if fiveNewLanguages.contains(language) {
                #expect(internetFoot != LioArrivalInternetOption.footnote(.english))
            }

            for option in LioArrivalTransferOption.allCases {
                let title = option.title(language)
                let detail = option.detail(language)
                #expect(!title.isEmpty && !detail.isEmpty)
                #expect(!title.localizedCaseInsensitiveContains("http") && !detail.localizedCaseInsensitiveContains("http"))
                #expect(!title.contains("www.") && !detail.contains("www."))
                if fiveNewLanguages.contains(language) {
                    #expect(title != option.title(.english), "transfer \(option) title EN leak in \(language.bcp47)")
                    #expect(detail != option.detail(.english), "transfer \(option) detail EN leak in \(language.bcp47)")
                }
            }
            let transferFoot = LioArrivalTransferOption.footnote(language)
            #expect(!transferFoot.isEmpty && !transferFoot.localizedCaseInsensitiveContains("http"))
            if fiveNewLanguages.contains(language) {
                #expect(transferFoot != LioArrivalTransferOption.footnote(.english))
            }

            let taxiLabels: [(String, String)] = [
                (LioArrivalCopy.myHotel(language), LioArrivalCopy.myHotel(.english)),
                (LioArrivalCopy.fromYourTrip(language), LioArrivalCopy.fromYourTrip(.english)),
                (LioArrivalCopy.noHotelAddressYet(language), LioArrivalCopy.noHotelAddressYet(.english)),
                (LioArrivalCopy.hotelNameInChinese(language), LioArrivalCopy.hotelNameInChinese(.english)),
                (LioArrivalCopy.addressInChineseOptional(language), LioArrivalCopy.addressInChineseOptional(.english)),
                (LioArrivalCopy.showTheDriver(language), LioArrivalCopy.showTheDriver(.english)),
                (LioArrivalCopy.findItAndOpenDiDi(language), LioArrivalCopy.findItAndOpenDiDi(.english)),
            ]
            for (value, enValue) in taxiLabels {
                #expect(!value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                if fiveNewLanguages.contains(language) {
                    #expect(value != enValue, "arrival taxi EN leak in \(language.bcp47): \(value)")
                }
            }
        }
    }

    // MARK: - Domain 3: Privacy Paths Interpolation Parity & I18N-03 Fail-Closed Gates

    @Test func privacyPathsLocalizeAcrossAllSevenLanguagesWithoutEnglishLeak() throws {
        let paths = LioPrivacyPaths(
            rebuilt: true,
            hasAIConsent: true,
            memoryConsentEnabled: true,
            canDeleteMemory: true,
            canDeleteAccount: true
        )
        let aiOnlyPaths = LioPrivacyPaths(
            rebuilt: true,
            hasAIConsent: true,
            memoryConsentEnabled: false,
            canDeleteMemory: true,
            canDeleteAccount: true
        )

        for language in fiveNewLanguages {
            let aiAndMem = try #require(paths.aiChoices(language))
            let aiOnly = try #require(aiOnlyPaths.aiChoices(language))
            let loc = paths.location(language)
            let memDel = try #require(paths.memoryDeletion(language))
            let acctDel = try #require(paths.accountDeletion(language))

            for value in [aiAndMem, aiOnly, loc, memDel, acctDel] {
                #expect(!value.contains("Ask Lio → Settings"), "\(language.bcp47) leaked EN settings path: \(value)")
                #expect(!value.contains("Privacy and data"), "\(language.bcp47) leaked EN privacy path: \(value)")
                #expect(!value.contains("What Lio knows about you"), "\(language.bcp47) leaked EN memory path: \(value)")
                #expect(!value.contains("Account"), "\(language.bcp47) leaked EN account path: \(value)")
            }
            // Verify 1:1 alignment with LioMePagesCopy labels.
            #expect(aiAndMem.contains(LioMePagesCopy.settings(language)))
            #expect(aiAndMem.contains(LioMePagesCopy.privacyAndData.value(language)))
            #expect(aiAndMem.contains(LioMePagesCopy.aiAndMemory.value(language)))
            #expect(aiOnly.contains(LioMePagesCopy.aiProcessing.value(language)))
            #expect(loc.contains(LioMePagesCopy.location.value(language)))
            #expect(memDel.contains(LioMePagesCopy.understandingTitle.value(language)))
            #expect(acctDel.contains(LioMePagesCopy.account.value(language)))
        }
    }

    @Test func i18n03FailClosedSafetyAndConsentGatesStayEnforcedUntilNativeSignoff() {
        for language in fiveNewLanguages {
            #expect(!LioAllergyOfferCopy.outsideTheListDraft(language).nativeReviewed)
            #expect(LioAllergyOfferCopy.outsideTheList(language) == LioAllergyOfferCopy.outsideTheList(.english))
            #expect(!LioAllergyStaffCard.travelerTemplateDraft(language).nativeReviewed)
            #expect(!LioShowCardContent.pharmacyNoteDraft(language).nativeReviewed)
            #expect(LioShowCardContent.pharmacyNote(for: language) == LioShowCardContent.pharmacyNote(for: .english))
            #expect(!LioChatReviewConsentCopy.isNativeReviewed(language))
            #expect(LioChatReviewConsentCopy.reviewStatus(for: language) == .fallbackToEnglish)
        }
    }
}
