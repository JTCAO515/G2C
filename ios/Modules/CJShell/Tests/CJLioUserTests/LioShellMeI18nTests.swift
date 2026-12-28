import Foundation
import Testing
@testable import CJLioUser

struct LioShellMeI18nTests {
    private let newLanguages: [LioLanguage] = [.french, .japanese, .russian, .spanish, .korean, .german]
    private let allLanguages = LioLanguage.allCases
    private let allEnabledPolicy = LioI18nPolicy(sevenLanguageEnabled: true, enabledLanguages: Set(LioLanguage.allCases))

    @Test func icpFilingTranslatesOnlyLabelAcrossEightLanguages() {
        var labels = Set<String>()
        for language in allLanguages {
            let label = LioIcpFiling.label(language)
            let line = LioIcpFiling.line(language)
            #expect(!label.isEmpty, "\(language.bcp47)")
            #expect(line.hasPrefix(label), "\(language.bcp47): \(line)")
            #expect(line.hasSuffix(LioIcpFiling.number), "\(language.bcp47): \(line)")
            labels.insert(label)
        }
        #expect(labels.count == 8)
        #expect(LioIcpFiling.number == "粤ICP备2026210160号-2A")
    }

    @Test func languagePickerModelEnforcesDefaultPolicyAndPilotSubsets() {
        // Default policy unlocks all 8 languages.
        #expect(LioMeLanguagePickerModel.availableLanguages() == allLanguages)
        #expect(LioMeLanguagePickerModel.availableLanguages(policy: .defaultPolicy) == allLanguages)
        for language in allLanguages {
            #expect(LioMeLanguagePickerModel.select(language, policy: .defaultPolicy) == language)
        }

        // Gate off ignores enabled list and clamps to en/zh.
        let gateOff = LioI18nPolicy(sevenLanguageEnabled: false, enabledLanguageList: "ja,ko,fr,de")
        #expect(LioMeLanguagePickerModel.availableLanguages(policy: gateOff) == [.english, .chinese])
        for language in newLanguages {
            #expect(LioMeLanguagePickerModel.select(language, policy: gateOff) == .english)
        }

        // Pilot subset enables only the requested languages plus baseline en/zh.
        let pilot = LioI18nPolicy(sevenLanguageEnabled: true, enabledLanguageList: "ja,ko,de")
        #expect(LioMeLanguagePickerModel.availableLanguages(policy: pilot) == [.english, .chinese, .japanese, .korean, .german])
        #expect(LioMeLanguagePickerModel.select(.japanese, policy: pilot) == .japanese)
        #expect(LioMeLanguagePickerModel.select(.korean, policy: pilot) == .korean)
        #expect(LioMeLanguagePickerModel.select(.german, policy: pilot) == .german)
        #expect(LioMeLanguagePickerModel.select(.french, policy: pilot) == .english)
        #expect(LioMeLanguagePickerModel.select(.russian, policy: pilot) == .english)

        // All-enabled policy exposes all 8 in canonical order with unique autonyms and short tags.
        #expect(LioMeLanguagePickerModel.availableLanguages(policy: allEnabledPolicy) == allLanguages)
        #expect(Set(allLanguages.map(LioMeLanguagePickerModel.accessibilityValue)).count == 8)
        #expect(Set(allLanguages.map(LioMeLanguagePickerModel.shortLabel)).count == 8)
        for language in allLanguages {
            #expect(LioMeLanguagePickerModel.select(language, policy: allEnabledPolicy) == language)
            #expect(!LioMeLanguagePickerModel.title(language).isEmpty)
        }
    }

    @Test func meBilingualDisplayStopsEnZhStackingForFiveNewLanguages() {
        let sample = LioMePagesCopy.account

        let en = LioMeBilingualDisplay.resolve(language: .english, copy: sample)
        #expect(en == .init(primary: "Account", secondary: "账号", accessibilityLabel: "Account"))

        let zh = LioMeBilingualDisplay.resolve(language: .chinese, copy: sample)
        #expect(zh == .init(primary: "Account", secondary: "账号", accessibilityLabel: "账号"))

        for language in newLanguages {
            let resolved = LioMeBilingualDisplay.resolve(language: language, copy: sample)
            #expect(resolved.secondary == nil, "\(language.bcp47) must not stack EN+ZH")
            #expect(resolved.primary == sample.value(language))
            #expect(resolved.accessibilityLabel == resolved.primary)
            #expect(resolved.primary != sample.zh, "\(language.bcp47) must not show Chinese")

            // Legacy 2-arg call sites also drop the Chinese secondary line outside en/zh.
            let legacy = LioMeBilingualDisplay.resolve(language: language, en: "My Cards", zh: "我的卡片")
            #expect(legacy == .init(primary: "My Cards", secondary: nil, accessibilityLabel: "My Cards"))
        }
    }

    @Test func mePagesCopyCoversAllSevenLanguagesAndPlurals() {
        let texts: [LioMeText] = [
            LioIcpFiling.labelCopy,
            LioMePagesCopy.understandingTitle,
            LioMePagesCopy.pauseMemory,
            LioMePagesCopy.turnOnMemory,
            LioMePagesCopy.deleteAllMemories,
            LioMePagesCopy.howLioSeesYou,
            LioMePagesCopy.namePrompt,
            LioMePagesCopy.birthPrompt,
            LioMePagesCopy.exportMyData,
            LioMePagesCopy.account,
            LioMePagesCopy.general,
            LioMePagesCopy.reminders,
            LioMePagesCopy.notifications,
            LioMePagesCopy.aiAndMemory,
            LioMePagesCopy.aiProcessing,
            LioMePagesCopy.privacy,
            LioMePagesCopy.location,
            LioMePagesCopy.privacyAndData,
            LioMePagesCopy.reportProblem,
            LioMePagesCopy.helpAndFeedback,
            LioMePagesCopy.privacyPolicy,
            LioMePagesCopy.plans,
            LioMePagesCopy.version,
            LioMePagesCopy.about,
            LioMePagesCopy.fieldName,
            LioMePagesCopy.fieldBirth,
            LioMePagesCopy.personalInfo,
            LioMePagesCopy.yourData,
            LioMePagesCopy.signOut,
            LioMePagesCopy.deleteAccount,
            LioMePagesCopy.dangerZone,
            LioMeCardItem.Part.filledIn.localizedCopy(),
            LioMeCardItem.Part.remembers.localizedCopy(),
            LioUnderstandingGroup.Kind.basics.localizedCopy(),
            LioUnderstandingGroup.Kind.help.localizedCopy(),
            LioUnderstandingGroup.Kind.health.localizedCopy(),
            LioUnderstandingGroup.Kind.travel.localizedCopy(),
            LioUnderstandingGroup.Kind.preferences.localizedCopy(),
        ]
        for text in texts {
            for language in allLanguages {
                #expect(!text.value(language).isEmpty, "\(language.bcp47)")
            }
            for language in newLanguages {
                if language == .japanese && text == LioMePagesCopy.notifications {
                    // "通知" is the exact natural Japanese word for Notifications as well.
                    #expect(text.value(language) == "通知")
                } else {
                    #expect(text.value(language) != text.zh, "\(language.bcp47): \(text.en)")
                }
            }
        }

        // Russian CLDR plurals for remaining memories.
        #expect(LioMePagesCopy.clearStoppedRemaining(1, .russian).contains("1 запись"))
        #expect(LioMePagesCopy.clearStoppedRemaining(2, .russian).contains("2 записи"))
        #expect(LioMePagesCopy.clearStoppedRemaining(5, .russian).contains("5 записей"))
        #expect(LioMePagesCopy.clearStoppedRemaining(1, .french).contains("1 mémoire"))
        #expect(LioMePagesCopy.clearStoppedRemaining(3, .french).contains("3 mémoires"))
        #expect(LioMePagesCopy.clearStoppedRemaining(1, .spanish).contains("1 recuerdo"))
        #expect(LioMePagesCopy.clearStoppedRemaining(3, .spanish).contains("3 recuerdos"))
        #expect(LioMePagesCopy.clearStoppedRemaining(1, .english).contains("1 memory"))
        #expect(LioMePagesCopy.clearStoppedRemaining(3, .english).contains("3 memories"))
    }

    @Test func meUnderstandingLocalizesGroupsParagraphsNarrativeAndBirthDates() throws {
        let now = try Date("2026-06-15T12:00:00Z", strategy: .iso8601)
        let profile = LioMeProfile(
            preferredName: "Emma",
            birthYearMonth: "1994-03",
            helpWith: ["plan_trip", "food"],
            needs: ["vegetarian", "halal", "allergy", "reduced_mobility", "with_children", "with_seniors", "other"],
            needsOther: "window seat"
        )
        let memories = [
            LioUnderstandingMemoryItem(id: "m1", text: "tea", category: "Drinks", recordedAt: now, deactivated: false, personalLongTerm: true),
            LioUnderstandingMemoryItem(id: "m2", text: "quiet", category: "Stay", recordedAt: now, deactivated: false),
        ]

        for language in newLanguages {
            let birth = try #require(LioMeUnderstanding.birthText("1994-03", language))
            #expect(birth != "March 1994", "\(language.bcp47)")
            #expect(birth != "1994 年 3 月", "\(language.bcp47)")

            let groups = LioMeUnderstanding.groups(profile: profile, memories: memories, language: language)
            #expect(groups.map(\.kind) == [.basics, .help, .health, .travel, .preferences])

            let narrative = LioMeUnderstanding.narrative(profile: profile, memories: memories, language: language)
            #expect((3...6).contains(narrative.count))
            // Non-Chinese languages must not inherit the Chinese ideographic comma.
            #expect(!narrative.joined().contains("、") || language == .japanese, "\(language.bcp47): \(narrative)")

            let paragraphs = LioMeUnderstanding.paragraphs(profile: profile, memories: memories, language: language, now: now)
            #expect(!paragraphs.isEmpty)
            #expect(paragraphs.first?.contains("Emma") == true)
            #expect(LioProfileAnswerUse.notUsed.note(language) != LioProfileAnswerUse.notUsed.note(.english))
            #expect(LioProfileAnswerUse.notUsed.note(language) != LioProfileAnswerUse.notUsed.note(.chinese))
        }

        // Russian age pluralization.
        let age21 = try #require(LioMeUnderstanding.paragraphs(profile: LioMeProfile(birthYearMonth: "2005-03"), memories: [], language: .russian, now: now).first)
        let age22 = try #require(LioMeUnderstanding.paragraphs(profile: LioMeProfile(birthYearMonth: "2004-03"), memories: [], language: .russian, now: now).first)
        let age25 = try #require(LioMeUnderstanding.paragraphs(profile: LioMeProfile(birthYearMonth: "2001-03"), memories: [], language: .russian, now: now).first)
        #expect(age21.contains("21 год"))
        #expect(age22.contains("22 года"))
        #expect(age25.contains("25 лет"))
    }

    @Test func signInACopySupportsAllSevenLanguagesAndWrongCodePlurals() {
        for language in allLanguages {
            let values = [
                LioSignInACopy.tagline(language),
                LioSignInACopy.email(language),
                LioSignInACopy.password(language),
                LioSignInACopy.newPassword(language),
                LioSignInACopy.forgot(language),
                LioSignInACopy.newHere(language),
                LioSignInACopy.register(language),
                LioSignInACopy.invite(language),
                LioSignInACopy.signIn(language),
                LioSignInACopy.divider(language),
                LioSignInACopy.legalLead(language),
                LioSignInACopy.terms(language),
                LioSignInACopy.legalJoin(language),
                LioSignInACopy.privacy(language),
                LioSignInACopy.showPassword(language),
                LioSignInACopy.hidePassword(language),
                LioSignInACopy.photoCredits(language),
                LioSignInACopy.language(language),
                LioSignInACopy.comingSoonPassword(language),
                LioSignInACopy.comingSoonTitle(language),
                LioSignInACopy.useInviteCode(language),
                LioSignInACopy.ok(language),
                LioSignInACopy.close(language),
                LioSignInACopy.done(language),
                LioSignInACopy.creditsIntro(language),
                LioSignInACopy.source(language),
                LioSignInACopy.rulePending(language),
                LioSignInACopy.ruleMet(language),
                LioSignInACopy.ruleFailed(language),
                LioSignInACopy.languageShortTag(language),
                LioSignInACopy.registerTitle(language),
                LioSignInACopy.resetTitle(language),
                LioSignInACopy.registerLead(language),
                LioSignInACopy.resetLead(language),
                LioSignInACopy.createPassword(language),
                LioSignInACopy.sendCode(language),
                LioSignInACopy.codeTitle(language),
                LioSignInACopy.codeSentTo(language),
                LioSignInACopy.codeExpiry(language),
                LioSignInACopy.code(language),
                LioSignInACopy.paste(language),
                LioSignInACopy.resend(language),
                LioSignInACopy.resendIn(language, seconds: 15),
                LioSignInACopy.verify(language),
                LioSignInACopy.signingIn(language),
                LioSignInACopy.otherEmail(language),
                LioSignInACopy.spamHint(language),
                LioSignInACopy.wrongCode(language, left: 0),
                LioSignInACopy.wrongCode(language, left: 1),
                LioSignInACopy.wrongCode(language, left: 3),
            ]
            #expect(values.allSatisfy { !$0.isEmpty }, "\(language.bcp47)")
            for rule in LioPasswordRule.allCases {
                #expect(!LioSignInACopy.rule(rule, language).isEmpty)
            }
        }
        #expect(Set(allLanguages.map(LioSignInACopy.languageShortTag)).count == 8)
        #expect(LioSignInACopy.wrongCode(.german, left: 1).contains("1 Versuch"))
        #expect(LioSignInACopy.wrongCode(.german, left: 3).contains("3 Versuche"))
        #expect(LioSignInACopy.wrongCode(.russian, left: 1).contains("1 попытка"))
        #expect(LioSignInACopy.wrongCode(.russian, left: 2).contains("2 попытки"))
        #expect(LioSignInACopy.wrongCode(.russian, left: 5).contains("5 попыток"))
        #expect(LioSignInACopy.wrongCode(.french, left: 1).contains("1 essai"))
        #expect(LioSignInACopy.wrongCode(.french, left: 4).contains("4 essais"))
        #expect(LioSignInACopy.wrongCode(.spanish, left: 1).contains("1 intento"))
        #expect(LioSignInACopy.wrongCode(.spanish, left: 4).contains("4 intentos"))
    }

    @Test func chatReviewConsentEnforcesReviewGateAndFallsBackToReviewedEnglish() {
        #expect(LioChatReviewConsentCopy.isNativeReviewed(.english))
        #expect(LioChatReviewConsentCopy.isNativeReviewed(.chinese))
        #expect(LioChatReviewConsentCopy.reviewStatus(for: .english) == .reviewed)
        #expect(LioChatReviewConsentCopy.reviewStatus(for: .chinese) == .reviewed)
        #expect(LioChatReviewConsentCopy.unreviewedNotice(.english) == nil)
        #expect(LioChatReviewConsentCopy.unreviewedNotice(.chinese) == nil)

        for language in newLanguages {
            #expect(!LioChatReviewConsentCopy.isNativeReviewed(language), "\(language.bcp47)")
            #expect(LioChatReviewConsentCopy.reviewStatus(for: language) == .fallbackToEnglish, "\(language.bcp47)")
            #expect(LioChatReviewConsentCopy.effectiveCopyLanguage(for: language) == .english, "\(language.bcp47)")
            #expect(LioChatReviewConsentCopy.unreviewedNotice(language)?.isEmpty == false, "\(language.bcp47)")
            #expect(LioChatReviewConsentCopy.title(language) == LioChatReviewConsentCopy.title(.english))
            #expect(LioChatReviewConsentCopy.lines(language) == LioChatReviewConsentCopy.lines(.english))
            #expect(LioChatReviewConsentCopy.agree(language) == LioChatReviewConsentCopy.agree(.english))
            #expect(LioChatReviewConsentCopy.decline(language) == LioChatReviewConsentCopy.decline(.english))
            #expect(LioChatReviewConsentCopy.settingTitle(language) == LioChatReviewConsentCopy.settingTitle(.english))
            #expect(LioChatReviewConsentCopy.settingOnDetail(language) == LioChatReviewConsentCopy.settingOnDetail(.english))
            #expect(LioChatReviewConsentCopy.settingOffDetail(language) == LioChatReviewConsentCopy.settingOffDetail(.english))
            #expect(LioChatReviewConsentCopy.settingWithdrawnDetail(language) == LioChatReviewConsentCopy.settingWithdrawnDetail(.english))
            #expect(LioChatReviewConsentCopy.turnOn(language) == LioChatReviewConsentCopy.turnOn(.english))
            #expect(LioChatReviewConsentCopy.turnOff(language) == LioChatReviewConsentCopy.turnOff(.english))
            #expect(LioChatReviewConsentCopy.syncing(language) == LioChatReviewConsentCopy.syncing(.english))
            #expect(LioChatReviewConsentCopy.failed(language) == LioChatReviewConsentCopy.failed(.english))
            #expect(!LioChatReviewConsentCopy.ok(language).isEmpty)
        }
    }

    @Test func answerFooterAndOfflineCopyCoverAllSevenLanguages() throws {
        typealias F = LioAnswerFeedbackFeature.Copy
        for language in allLanguages {
            let values = [
                LioAIDisclosureFeature.text(language),
                LioAnswerFeedbackFeature.problem(language),
                F.notHelpful(language),
                F.thanks(language),
                F.addDetails(language),
                F.detailsPrompt(language),
                F.notSent(language),
                F.full(language),
                F.confirmTitle(language),
                F.confirmAgree(language),
                F.confirmDecline(language),
                F.confirmMessage(language),
                F.reviewPending(language),
                F.pendingIntro(language),
                F.pendingUnconfirmed(language),
                F.questionID(language),
                F.feedbackID(language),
                F.checkAndResend(language),
                F.cannotReadSaved(language),
                F.pendingTitle(language),
                F.close(language),
                F.cancel(language),
                F.send(language),
                LioOfflineCopy.intro(language),
                LioOfflineCopy.title(language),
                LioOfflineCopy.close(language),
                LioOfflineCopy.today(language),
                LioOfflineCopy.noToday(language),
                LioOfflineCopy.showDriver(language),
                LioOfflineCopy.yourHotel(language),
                LioOfflineCopy.room("1208", language),
                LioOfflineCopy.phone(language),
                LioOfflineCopy.optional(language),
                LioOfflineCopy.hotelPhoneLabel(language),
                LioOfflineCopy.callHotel(language),
                LioOfflineCopy.hotelUnreadable(language),
                LioOfflineCopy.noHotel(language),
                LioOfflineCopy.showCards(language),
                LioOfflineCopy.helpNumbers(language),
                LioOfflineCopy.tripsOnPhone(language),
                LioOfflineCopy.translateOnPhone(language),
                LioOfflineCopy.savePhoneFailed(language),
                LioOfflineCopy.entryBanner(language),
                LioOfflineCopy.open(language),
            ]
            #expect(values.allSatisfy { !$0.isEmpty }, "\(language.bcp47)")
        }

        for language in newLanguages {
            #expect(LioAIDisclosureFeature.text(language) != LioAIDisclosureFeature.text(.english))
            #expect(LioAIDisclosureFeature.text(language) != LioAIDisclosureFeature.text(.chinese))
            if language != .german { // German uses the standard loanword "Offline".
                #expect(LioOfflineCopy.title(language) != LioOfflineCopy.title(.english))
            }
            #expect(LioOfflineCopy.intro(language) != LioOfflineCopy.intro(.english))
            #expect(LioOfflineCopy.title(language) != LioOfflineCopy.title(.chinese))
        }
    }

    @MainActor @Test func offlineTripsSourceAndNoticeUseAllSevenLanguages() throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("lio-offline-i18n-" + UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: dir) }
        try LioOfflineFixture.seed(messageDirectory: dir)
        let account = LioOfflineAccount(messageDirectory: dir, accountID: "acct-i18n", isCurrent: { true })
        let empty = LioOfflineTrips()
        for language in allLanguages {
            let notice = try #require(empty.notice(language))
            #expect(!notice.isEmpty, "\(language.bcp47)")
        }
        let saved = account.offlineTrips(language: .english)
        let plan = try #require(saved.books.first)
        let stamp = Date(timeIntervalSince1970: 1_600_000_000)
        try LioRoadbookStore(directory: LioAccountFolders.roadbooks(inMessageDirectory: dir)).save(plan.kept(at: stamp))
        let trips = account.offlineTrips(language: .french)
        let book = try #require(trips.books.first)
        for language in allLanguages {
            let source = trips.source(book, language)
            #expect(source.contains("2020"), "\(language.bcp47): \(source)")
            #expect(!source.contains(account.accountID))
        }
        for language in newLanguages {
            #expect(trips.source(book, language) != trips.source(book, .english))
            #expect(trips.source(book, language) != trips.source(book, .chinese))
        }
    }
}
