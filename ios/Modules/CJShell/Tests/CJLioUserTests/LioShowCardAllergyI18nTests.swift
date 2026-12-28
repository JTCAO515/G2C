import Foundation
import Testing
@testable import CJLioUser

/// Comprehensive 7-language tests for Show Cards, Allergy Offer / Staff Card (I18N-03),
/// Catalog Cards (including `shopAssist` & multi-script `spokenLocale`), Business Cards,
/// and Speech Plan BCP-47 mapping.
struct LioShowCardAllergyI18nTests {
    private let newLanguages: [LioLanguage] = [.french, .japanese, .russian, .spanish, .korean, .german]

    private func filledInput() -> LioShowCardInput {
        var input = LioShowCardInput(
            hotel: .init(nameZH: "北京王府井希尔顿酒店", addressZH: "北京市东城区王府井东街8号"),
            nights: 3,
            destinationZH: "故宫博物院"
        )
        input.bookingName = "SMITH JOHN"
        input.roomNumber = "1208"
        input.pickUpTime = "18:00"
        input.symptoms = [.fever, .soreThroat]
        input.symptomDays = .twoToThree
        input.conditions = [.pregnant, .forChild]
        input.childAge = "6"
        input.medicineName = "Ibuprofen 200 mg"
        input.drugAllergies = [.penicillin, .aspirin]
        input.spice = .mild
        input.foodAllergies = [.peanut, .treeNuts, .sesame]
        input.wallet = .weixin
        input.placeZH = "天安门"
        input.nearest = .metro
        input.amount = "500"
        input.currency = .eur
        input.atmLocation = "王府井大街 ATM"
        return input
    }

    @Test func allHelpScenesAndTwentyOneCardKindsSupportSevenLanguages() {
        #expect(LioShowCardHelp.allCases.count == 4)
        #expect(LioShowCardScene.allCases.count == 6)
        #expect(LioShowCardKind.allCases.count == 21)

        for language in LioLanguage.allCases {
            for help in LioShowCardHelp.allCases {
                let title = help.title(language)
                #expect(!title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                let localized = help.content(for: language)
                #expect(localized.mainZH == help.content.mainZH)
                #expect(localized.english == help.content.english)
                if newLanguages.contains(language) {
                    #expect(title != help.title(.english) && title != help.title(.chinese), "\(help) \(language)")
                    #expect(localized.glossLanguage == language)
                    #expect(localized.gloss.count == 1)
                    #expect(localized.travelerGloss == localized.gloss)
                    #expect(localized.gloss[0] != localized.english[0])
                } else {
                    #expect(localized.gloss.isEmpty)
                    #expect(localized.travelerGloss == help.content.english)
                }
            }

            for scene in LioShowCardScene.allCases {
                let title = scene.title(language)
                #expect(!title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                if newLanguages.contains(language), !(scene == .restaurant && (language == .french || language == .german)) {
                    #expect(title != scene.title(.english) && title != scene.title(.chinese), "\(scene) \(language)")
                }
            }

            let input = filledInput()
            for kind in LioShowCardKind.allCases {
                let title = kind.title(language)
                #expect(!title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                let base = kind.content(input)
                let localized = kind.content(input, language: language)
                #expect(localized.mainZH == base.mainZH)
                #expect(localized.leadZH == base.leadZH)
                #expect(localized.detailsZH == base.detailsZH)
                #expect(localized.noteZH == base.noteZH)
                #expect(localized.english == base.english)
                #expect(localized.noteEN == base.noteEN)
                #expect(localized.presentation == base.presentation)
                #expect(localized.brightFace.greeting == base.brightFace.greeting)
                #expect(localized.brightFace.main == base.brightFace.main)
                #expect(localized.brightFaceClosing == base.brightFaceClosing)
                if newLanguages.contains(language), kind != .foodAllergy {
                    #expect(localized.glossLanguage == language, "\(kind) \(language)")
                    #expect(!localized.gloss.isEmpty, "\(kind) \(language)")
                    for line in localized.gloss {
                        #expect(!line.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                        #expect(!line.contains("{") && !line.contains("}"))
                    }
                }
                if kind.scene == .pharmacy, newLanguages.contains(language) {
                    // I18N-03: default unreviewed pharmacy disclaimer falls back to reviewed English.
                    #expect(localized.noteLocalized == nil)
                    #expect(localized.travelerNote == base.noteEN)
                    let optedIn = kind.content(input, language: language, allowUnreviewedMedicalCopy: true)
                    #expect(optedIn.noteLocalized == LioShowCardContent.pharmacyNoteDraft(language).text)
                    #expect(optedIn.noteZH == base.noteZH)
                }
            }
        }
    }

    @Test func showCardContentDualTrackFieldsKeepBackwardCompatibility() {
        let base = LioShowCardContent(mainZH: "你好", english: ["Hello"], noteZH: "说明", noteEN: "Note")
        #expect(base.gloss.isEmpty)
        #expect(base.glossLanguage == .english)
        #expect(base.noteLocalized == nil)
        #expect(base.travelerGloss == ["Hello"])
        #expect(base.travelerGlossLanguage == .english)
        #expect(base.travelerNote == "Note")
        #expect(base.travelerNoteLanguage == .english)

        var extended = base
        extended.gloss = ["Bonjour"]
        extended.glossLanguage = .french
        extended.noteLocalized = "Remarque"
        #expect(extended.travelerGloss == ["Bonjour"])
        #expect(extended.travelerGlossLanguage == .french)
        #expect(extended.travelerNote == "Remarque")
        #expect(extended.travelerNoteLanguage == .french)
        #expect(extended.brightFace.main == "你好")
        #expect(extended.mainZH == "你好")
    }

    @Test func allNineFoodAllergensAndLocalizedListFormatStyleSupportSevenLanguages() {
        let expected: [LioFoodAllergen] = [.peanut, .treeNuts, .shellfish, .fish, .egg, .milk, .wheat, .soy, .sesame]
        #expect(LioFoodAllergen.allCases == expected)

        for language in LioLanguage.allCases {
            for allergen in expected {
                let name = allergen.title(language)
                #expect(!name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, "\(allergen) \(language)")
                if language == .chinese {
                    #expect(name == allergen.chinese)
                } else if language == .english {
                    #expect(name == allergen.english)
                } else {
                    #expect(name != allergen.english && name != allergen.chinese, "\(allergen) \(language)")
                }
            }

            let one = LioAllergyStaffCard.localizedAllergenList([.peanut], language: language)
            #expect(one == LioFoodAllergen.peanut.title(language))

            let two = LioAllergyStaffCard.localizedAllergenList([.sesame, .peanut], language: language)
            let three = LioAllergyStaffCard.localizedAllergenList([.sesame, .peanut, .treeNuts], language: language)
            let allNine = LioAllergyStaffCard.localizedAllergenList(expected, language: language)

            if language == .chinese {
                #expect(two == "花生、芝麻")
                #expect(three.contains("、"))
            } else {
                let expectedTwo = [LioFoodAllergen.peanut.title(language), LioFoodAllergen.sesame.title(language)]
                    .formatted(.list(type: .and, width: .standard).locale(Locale(identifier: language.bcp47)))
                let expectedThree = [
                    LioFoodAllergen.peanut.title(language),
                    LioFoodAllergen.treeNuts.title(language),
                    LioFoodAllergen.sesame.title(language),
                ].formatted(.list(type: .and, width: .standard).locale(Locale(identifier: language.bcp47)))
                #expect(two == expectedTwo, "\(language)")
                #expect(three == expectedThree, "\(language)")
            }
            for allergen in expected {
                #expect(allNine.contains(allergen.title(language)), "\(allergen) \(language)")
            }
        }
    }

    @Test func allergySafetyDisclaimersEnforceI18n03ReviewFlagAndSafeFallback() throws {
        // JT's Chinese template must remain verbatim.
        #expect(
            LioAllergyStaffCard.chineseTemplate
                == "我们这桌有人对{}过敏。请不要放，包括调料、酱汁和高汤，也请不要共用锅和油。不确定请告诉我们。"
        )
        #expect(LioAllergyStaffCard.isNativeReviewed(.english))
        #expect(LioAllergyStaffCard.isNativeReviewed(.chinese))
        #expect(LioAllergyOfferCopy.isNativeReviewed(.english))
        #expect(LioAllergyOfferCopy.isNativeReviewed(.chinese))

        for language in newLanguages {
            #expect(!LioAllergyStaffCard.isNativeReviewed(language))
            #expect(!LioAllergyOfferCopy.isNativeReviewed(language))

            let outsideDraft = LioAllergyOfferCopy.outsideTheListDraft(language)
            #expect(!outsideDraft.nativeReviewed)
            #expect(outsideDraft.text != LioAllergyOfferCopy.outsideTheList(.english))
            #expect(outsideDraft.text != LioAllergyOfferCopy.outsideTheList(.chinese))

            // Default (allowUnreviewed: false) safely falls back to reviewed English, never Chinese.
            #expect(LioAllergyOfferCopy.outsideTheList(language) == LioAllergyOfferCopy.outsideTheList(.english))
            #expect(LioAllergyOfferCopy.outsideTheList(language, allowUnreviewed: true) == outsideDraft.text)

            let templateDraft = LioAllergyStaffCard.travelerTemplateDraft(language)
            #expect(!templateDraft.nativeReviewed)
            #expect(templateDraft.text.contains("{}"))

            let defaultText = try #require(LioAllergyStaffCard.travelerText([.peanut, .egg], language: language))
            #expect(defaultText == LioAllergyStaffCard.english([.peanut, .egg]))

            let draftText = try #require(LioAllergyStaffCard.travelerText([.peanut, .egg], language: language, allowUnreviewed: true))
            #expect(draftText.contains(LioFoodAllergen.peanut.title(language)))
            #expect(draftText.contains(LioFoodAllergen.egg.title(language)))
            #expect(!draftText.contains("{}"))

            let defaultCard = try #require(LioAllergyStaffCard.content([.peanut, .egg], language: language))
            #expect(defaultCard.mainZH == LioAllergyStaffCard.chinese([.peanut, .egg]))
            #expect(defaultCard.gloss.isEmpty)
            #expect(defaultCard.travelerGloss == [LioAllergyStaffCard.english([.peanut, .egg])!])

            let draftCard = try #require(LioAllergyStaffCard.content([.peanut, .egg], language: language, allowUnreviewed: true))
            #expect(draftCard.mainZH == LioAllergyStaffCard.chinese([.peanut, .egg]))
            #expect(draftCard.gloss == [draftText])
            #expect(draftCard.glossLanguage == language)
            #expect(!draftCard.mainZH.contains(outsideDraft.text))
            #expect(!draftCard.gloss[0].contains(outsideDraft.text))

            // Pharmacy disclaimer follows the same I18N-03 rule.
            let pharmDraft = LioShowCardContent.pharmacyNoteDraft(language)
            #expect(!pharmDraft.nativeReviewed)
            #expect(LioShowCardContent.pharmacyNote(for: language) == LioShowCardContent.pharmacyNote(for: .english))
            #expect(LioShowCardContent.pharmacyNote(for: language, allowUnreviewed: true) == pharmDraft.text)
        }

        // UI chrome copy on AllergyOffer supports all 7 languages.
        for language in LioLanguage.allCases {
            for copy in [
                LioAllergyOfferCopy.title(language),
                LioAllergyOfferCopy.button(language),
                LioAllergyOfferCopy.pageTitle(language),
                LioAllergyOfferCopy.listTitle(language),
                LioAllergyOfferCopy.confirm(language),
                LioAllergyOfferCopy.close(language),
                LioAllergyOfferCopy.showFull(language),
                LioAllergyOfferCopy.selected(language),
                LioAllergyOfferCopy.notSelected(language),
                LioAllergyOfferCopy.needsConfirm(language),
                LioAllergyOfferCopy.pickOne(language),
                LioAllergyOfferCopy.notKept(language),
                LioAllergyOfferCopy.readFailed(language),
            ] {
                #expect(!copy.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, "\(language)")
            }
        }
    }

    @Test func speechPlanKeepsZhCNAndMapsTravelerBcp47WithoutDuplicatesOrVoiceMismatch() {
        let expectedLocales: [(LioLanguage, String)] = [
            (.english, "en-US"),
            (.chinese, "en-US"),
            (.french, "fr-FR"),
            (.japanese, "ja-JP"),
            (.russian, "ru-RU"),
            (.spanish, "es-ES"),
            (.korean, "ko-KR"),
        ]
        for (language, expected) in expectedLocales {
            #expect(LioShowCardSpeechPlan.travelerSpeechLocale(for: language) == expected)

            let withLocalized = LioShowCardSpeechPlan.buttons(
                language: language,
                chinese: "你好",
                english: "Hello",
                localized: "Localized"
            )
            #expect(withLocalized.count == 2)
            #expect(withLocalized[0].locale == "zh-CN")
            #expect(withLocalized[0].text == "你好")
            #expect(withLocalized[1].locale == expected)
            #expect(Set(withLocalized.map(\.locale)).count == 2)
            if language == .chinese {
                #expect(withLocalized[1].text == "Hello")
            }

            if newLanguages.contains(language) {
                let fallback = LioShowCardSpeechPlan.buttons(
                    language: language,
                    chinese: "你好",
                    english: "Hello",
                    localized: nil
                )
                #expect(fallback[0].locale == "zh-CN")
                #expect(fallback[1].locale == "en-US")
                #expect(fallback[1].text == "Hello")
            }
        }
    }

    @Test func catalogSpokenLocaleDetectsMultipleScriptsAndFallbackLanguages() {
        // Primary script detection (default fallback = .english).
        #expect(LioCatalogCardCopy.spokenLocale(of: "警察は110番に電話してください。").identifier == "ja-JP")
        #expect(LioCatalogCardCopy.spokenLocale(of: "ﾀｸｼｰ").identifier == "ja-JP")
        #expect(LioCatalogCardCopy.spokenLocale(of: "경찰은 110번으로 전화하세요.").identifier == "ko-KR")
        #expect(LioCatalogCardCopy.spokenLocale(of: "안녕하세요").identifier == "ko-KR")
        #expect(LioCatalogCardCopy.spokenLocale(of: "Позвоните 110 для вызова полиции (Visa).").identifier == "ru-RU")
        #expect(LioCatalogCardCopy.spokenLocale(of: "报警请拨打 110。").identifier == "zh-Hans")
        #expect(LioCatalogCardCopy.spokenLocale(of: "Appelez le 110, s'il vous plaît.").identifier == "fr-FR")
        // Decomposed NFD French acute / Spanish tilde.
        #expect(LioCatalogCardCopy.spokenLocale(of: "Cafe\u{0301}").identifier == "fr-FR")
        #expect(LioCatalogCardCopy.spokenLocale(of: "¿Dónde está el baño? Espan\u{0303}ol").identifier == "es-ES")
        #expect(LioCatalogCardCopy.spokenLocale(of: "Call 110 for the police.").identifier == "en")
        #expect(LioCatalogCardCopy.spokenLocale(of: "110").identifier == "en")

        // Explicit fallback language handling.
        #expect(LioCatalogCardCopy.spokenLocale(of: "Appelez le 110.", fallback: .french).identifier == "fr-FR")
        #expect(LioCatalogCardCopy.spokenLocale(of: "Llama al 110.", fallback: .spanish).identifier == "es-ES")
        #expect(LioCatalogCardCopy.spokenLocale(of: "Call 110.", fallback: .japanese).identifier == "en")
        #expect(LioCatalogCardCopy.spokenLocale(of: "Call 110.", fallback: .russian).identifier == "en")
        #expect(LioCatalogCardCopy.spokenLocale(of: "Call 110.", fallback: .korean).identifier == "en")
        #expect(LioCatalogCardCopy.spokenLocale(of: "Call 110.", fallback: .chinese).identifier == "en")
        #expect(LioCatalogCardCopy.spokenLocale(of: "110", fallback: .japanese).identifier == "ja-JP")
        #expect(LioCatalogCardCopy.spokenLocale(of: "110", fallback: .korean).identifier == "ko-KR")
        #expect(LioCatalogCardCopy.spokenLocale(of: "110", fallback: .russian).identifier == "ru-RU")
        #expect(LioCatalogCardCopy.spokenLocale(of: "110", fallback: .french).identifier == "fr-FR")
        #expect(LioCatalogCardCopy.spokenLocale(of: "110", fallback: .spanish).identifier == "es-ES")
        #expect(LioCatalogCardCopy.spokenLocale(of: "110", fallback: .chinese).identifier == "zh-Hans")
    }

    @Test func catalogCardsIncludingShopAssistAndMeetingCardSupportSevenLanguages() {
        let now = LioAttractionBookingRule.day("2026-12-10")!
        for language in LioLanguage.allCases {
            let strings = [
                LioCatalogCardCopy.call("110", language),
                LioCatalogCardCopy.askTitle(language),
                LioCatalogCardCopy.showFull(language),
                LioCatalogCardCopy.yourWords(language),
                LioCatalogCardCopy.driverTitle(language),
                LioCatalogCardCopy.stepsTitle(language),
                LioCatalogCardCopy.sourceKicker(language),
                LioCatalogCardCopy.localHelpTitle(language),
                LioCatalogCardCopy.pickChoiceTitle(language),
                LioCatalogCardCopy.pickTradeoffTitle(language),
                LioCatalogCardCopy.pickAltTitle(language),
                LioCatalogCardCopy.phraseTitle(.customPhrase, language),
                LioCatalogCardCopy.phraseTitle(.inquiry, language),
                LioCatalogCardCopy.showAction(language),
                LioCatalogCardCopy.saveToMyCards(language),
                LioCatalogCardCopy.savedToMyCards(language),
                LioCatalogCardCopy.savePhraseFailedNotice(language),
                LioCatalogCardCopy.savePhraseConfirmTitle(language),
                LioCatalogCardCopy.savePhraseConfirmMessage(language),
                LioCatalogCardCopy.savePhraseConfirmAction(language),
                LioCatalogCardCopy.cancel(language),
                LioCatalogCardCopy.shopAssistTitle(language),
                LioCatalogCardCopy.shopQuotedPriceTitle(language),
                LioCatalogCardCopy.shopBarcodeTitle(language),
                LioCatalogCardCopy.shopSpecChecksTitle(language),
                LioCatalogCardCopy.shopKeywordsTitle(language),
                LioCatalogCardCopy.shopInquiryTitle(language),
                LioCatalogCardCopy.shopShowInquiryAction(language),
                LioCatalogCardCopy.shopNeutralNote(language),
                LioCatalogCardCopy.pastReview(language),
                LioCatalogCardCopy.checked("2026-12-01", language: language, now: now),
                LioCatalogCardCopy.published(by: "NIA", on: "2026-11-25", language: language, now: now),
                LioCatalogCardCopy.reasonLabel("english_front_desk", language),
                LioCatalogCardCopy.reasonLabel("english_menu", language),
                LioCatalogCardCopy.reasonLabel("step_free_entry", language),
                LioCatalogCardCopy.reasonLabel("near_metro", language),
            ]
            for text in strings {
                #expect(!text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, "\(language)")
                #expect(!text.contains("{") && !text.contains("}"), "\(language): \(text)")
            }

            // #3487 shopAssist neutrality invariant across all 7 languages.
            for basis in [LioCatalogCard.PriceVerdictScope.localOnly, .sampleCompared, .unverified] {
                let badge = LioCatalogCardCopy.shopPriceBasisBadge(basis, language)
                #expect(!badge.symbol.contains("seal"))
                #expect(!LioCatalogCard.hasForbiddenShopClaim(badge.label))
            }
            for key in [LioCatalogCard.SpecCheckKey.brand, .model, .variant, .qty, .warranty] {
                #expect(!LioCatalogCardCopy.shopSpecKeyLabel(key, language).isEmpty)
            }
            for status in [LioCatalogCard.SpecCheckStatus.match, .mismatch, .unknown] {
                let badge = LioCatalogCardCopy.shopSpecStatus(status, language)
                #expect(!badge.symbol.contains("seal"))
                #expect(!badge.label.isEmpty)
            }

            // Verification badge three-state separation across all 7 languages.
            let verified = LioPickChoicePresentation.badge(for: .verified, language: language)
            let stale = LioPickChoicePresentation.badge(for: .stale, language: language)
            let unknown = LioPickChoicePresentation.badge(for: .unknown, language: language)
            #expect(verified.isVerified && !verified.needsReview)
            #expect(!stale.isVerified && stale.needsReview)
            #expect(!unknown.isVerified && !unknown.needsReview)

            // Meeting card dual-track invariant.
            let meetingInput = LioMeetingCardInput(contact: "张经理", time: "14:00", address: "国贸大厦")
            let meetingBase = LioShowCardContent.meeting(meetingInput)
            let meetingLoc = LioShowCardContent.meeting(meetingInput, language: language)
            #expect(meetingLoc.leadZH == meetingBase.leadZH)
            #expect(meetingLoc.mainZH == meetingBase.mainZH)
            #expect(meetingLoc.detailsZH == meetingBase.detailsZH)
            #expect(meetingLoc.english == meetingBase.english)
            if newLanguages.contains(language) {
                #expect(meetingLoc.glossLanguage == language)
                #expect(meetingLoc.gloss.count == 3)
            }
        }
    }
}
