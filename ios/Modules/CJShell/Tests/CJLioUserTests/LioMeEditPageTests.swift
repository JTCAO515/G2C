import Foundation
import Testing
@testable import CJLioUser

/// #3375: the edit page behind the "What Lio knows about you" card: what it asks to be saved and what one save sends.
@MainActor struct LioMeEditPageTests {
    @MainActor final class Service {
        var name: String? = "Emma"
        var birth: String? = "1994-03"
        var help = ["food", "translate"]
        var ticks = ["halal", "allergy", "other"]
        var words: String? = "ground floor"
        var status = 200
        var puts: [[String: Any]] = []

        var client: LioProfileSetupClient {
            LioProfileSetupClient(baseURL: URL(string: "https://example.test")!, owner: .init(environment: UUID(), account: UUID()),
                                  isCurrent: { true }, bearer: { "token" }) { [self] request in
                var code = 200
                if let body = request.httpBody, let sent = try JSONSerialization.jsonObject(with: body) as? [String: Any] {
                    puts.append(sent)
                    code = status
                }
                let reply: [String: Any] = code == 422 ? ["failure": "under_min_age", "min_age": 18] : [
                    "version": "ME-PROFILE.1", "preferred_name": name.map { $0 as Any } ?? NSNull(),
                    "birth_year_month": birth.map { $0 as Any } ?? NSNull(), "help_with": help,
                    "needs": ticks.map { ["code": $0, "consented_at": "2026-12-16T03:04:05.678+00:00", "consent_text_version": "t.1"] },
                    "needs_other": words.map { $0 as Any } ?? NSNull(), "updated_at": "2026-12-16T03:04:05.678+00:00",
                ]
                return (try JSONSerialization.data(withJSONObject: reply),
                        HTTPURLResponse(url: request.url!, statusCode: code, httpVersion: nil, headerFields: nil)!)
            }
        }
    }

    private func sent(_ service: Service = Service(), _ change: (inout LioMeProfileDraft) -> Void) async throws -> [String: Any]? {
        let source = service.client.meProfileSource
        let shown = try await source.load()
        var draft = LioMeProfileDraft(shown)
        change(&draft)
        _ = try await source.edit!(shown, draft.wanted(from: shown))
        #expect(service.puts.count <= 1)
        return service.puts.last
    }

    @Test func savingWithoutAChangeSendsNothing() async throws {
        #expect(try await sent { _ in } == nil)
    }

    @Test func aNewNameGoesAlone() async throws {
        let body = try #require(try await sent { $0.name = "  Em " })
        #expect(Set(body.keys) == ["version", "preferred_name"])
        #expect(body["preferred_name"] as? String == "Em")
    }

    @Test func anEmptiedNameIsDeleted() async throws {
        let body = try #require(try await sent { $0.name = "   " })
        #expect(Set(body.keys) == ["version", "preferred_name"])
        #expect(body["preferred_name"] is NSNull)
    }

    @Test func theBirthMonthCanBeChangedOrDeleted() async throws {
        let changed = try #require(try await sent { $0.year = 1995 })
        #expect(changed["birth_year_month"] as? String == "1995-03")
        let cleared = try #require(try await sent { $0.year = nil; $0.month = nil })
        #expect(cleared["birth_year_month"] is NSNull)
    }

    @Test func helpCanBeAddedAndTakenOutWithoutAConsentVersion() async throws {
        let body = try #require(try await sent { $0.help.remove("food"); $0.help.insert("emergency") })
        #expect(Set(body.keys) == ["version", "help_with"])
        #expect(body["help_with"] as? [String] == ["translate", "emergency"])
    }

    @Test func aNewTickCarriesTheConsentVersionThePageShowed() async throws {
        let body = try #require(try await sent { $0.ticked.insert("vegetarian") })
        #expect(Set(body.keys) == ["version", "needs", "consent_text_version"])
        #expect(body["needs"] as? [String] == ["halal", "allergy", "other", "vegetarian"])
        #expect(body["consent_text_version"] as? String == "me-profile-text.2")
    }

    @Test func takingATickOutCarriesNoConsentVersion() async throws {
        let body = try #require(try await sent { $0.ticked.remove("allergy") })
        #expect(Set(body.keys) == ["version", "needs"])
        #expect(body["needs"] as? [String] == ["halal", "other"])
    }

    @Test func newWordsAreANewConsent() async throws {
        let body = try #require(try await sent { $0.other = "a quiet room" })
        #expect(Set(body.keys) == ["version", "needs", "needs_other", "consent_text_version"])
        #expect(body["needs_other"] as? String == "a quiet room")
    }

    @Test func emptiedWordsAreDeletedAndTheTickStays() async throws {
        let body = try #require(try await sent { $0.other = "" })
        #expect(Set(body.keys) == ["version", "needs_other"])
        #expect(body["needs_other"] is NSNull)
    }

    @Test func untickingOtherLeavesTheWordsToTheService() async throws {
        let body = try #require(try await sent { $0.ticked.remove("other") })
        #expect(Set(body.keys) == ["version", "needs"])
        #expect(body["needs"] as? [String] == ["halal", "allergy"])
    }

    @Test func whatChangedElsewhereWhileThePageWasOpenStays() async throws {
        let service = Service()
        let source = service.client.meProfileSource
        let shown = try await source.load()
        var draft = LioMeProfileDraft(shown)
        draft.ticked.remove("allergy")
        service.ticks = ["allergy", "other", "with_seniors"]
        _ = try await source.edit!(shown, draft.wanted(from: shown))
        #expect(service.puts.last?["needs"] as? [String] == ["other", "with_seniors"])
        #expect(service.puts.last?["consent_text_version"] == nil)
    }

    @Test func severalChangesAreOneRequest() async throws {
        let body = try #require(try await sent { $0.name = "Em"; $0.help.remove("food"); $0.ticked.remove("halal") })
        #expect(Set(body.keys) == ["version", "preferred_name", "help_with", "needs"])
    }

    @Test func codesThisBuildDoesNotKnowAreKept() async throws {
        let service = Service()
        service.ticks = ["halal", "future_code"]
        service.words = nil
        let body = try #require(try await sent(service) { $0.ticked.insert("vegetarian") })
        #expect(body["needs"] as? [String] == ["halal", "future_code", "vegetarian"])
    }

    @Test func whatSavingWouldDeleteIsListedFirst() {
        let shown = LioMeProfile(preferredName: "Emma", birthYearMonth: "1994-03", helpWith: ["food"],
                                 needs: ["halal", "other"], needsOther: "ground floor")
        var draft = LioMeProfileDraft(shown)
        #expect(LioMeProfileDraft.deletions(from: shown, to: draft.wanted(from: shown), language: .chinese).isEmpty)
        draft.name = ""
        draft.year = nil; draft.month = nil
        draft.help = []
        draft.ticked = []
        #expect(LioMeProfileDraft.deletions(from: shown, to: draft.wanted(from: shown), language: .chinese)
            == ["称呼", "出生年月", "吃喝推荐", "清真", "ground floor"])
    }

    @Test func halfABirthDateOrALongNameCannotBeSaved() {
        var draft = LioMeProfileDraft(LioMeProfile())
        #expect(draft.valid)
        draft.year = 1990
        #expect(!draft.valid)
        draft.month = 5
        #expect(draft.valid)
        draft.name = String(repeating: "a", count: 31)
        #expect(!draft.valid)
        draft.name = "a"
        draft.ticked = ["other"]
        draft.other = String(repeating: "b", count: 61)
        #expect(!draft.valid)
    }

    @Test func aProfileThatArrivesAfterThePageOpenedIsWhatIsEdited() {
        var session = LioMeEditSession()
        session.take(nil)
        #expect(session.opened == nil)
        #expect(!session.changed)
        let stored = LioMeProfile(preferredName: "Emma", needs: ["halal"])
        session.take(stored)
        #expect(session.opened == stored)
        #expect(session.draft.name == "Emma")
        #expect(session.draft.ticked == ["halal"])
    }

    @Test func aLaterReadDoesNotReplaceWhatIsBeingEdited() {
        var session = LioMeEditSession()
        session.take(LioMeProfile(preferredName: "Emma"))
        session.draft.name = "Em"
        #expect(session.changed)
        session.take(LioMeProfile(preferredName: "Someone"))
        session.take(nil)
        #expect(session.opened?.preferredName == "Emma")
        #expect(session.draft.name == "Em")
    }

    @Test func anUnderAgeRefusalChangesNothingShown() async throws {
        let service = Service()
        let model = LioMeProfileModel()
        await model.load(service.client.meProfileSource)
        let shown = try #require(model.profile)
        var draft = LioMeProfileDraft(shown)
        draft.year = 2020
        service.status = 422
        let saved = await model.saveEdits(from: shown, to: draft.wanted(from: shown))
        #expect(!saved)
        #expect(model.refusedUnderAge == 18)
        #expect(model.profile == shown)
    }

    @Test func aServiceSwitchedOffAtSavingShowsNoProfile() async throws {
        let service = Service()
        let model = LioMeProfileModel()
        await model.load(service.client.meProfileSource)
        let shown = try #require(model.profile)
        var draft = LioMeProfileDraft(shown)
        draft.name = "Em"
        service.status = 404
        #expect(!(await model.saveEdits(from: shown, to: draft.wanted(from: shown))))
        #expect(model.profile == nil)
    }

    @Test(arguments: [LioLanguage.english, .chinese], [404, 422, 503])
    func saveFailureMatchesWhatTheTravellerCanDo(_ language: LioLanguage, _ status: Int) async throws {
        let service = Service()
        let model = LioMeProfileModel()
        await model.load(service.client.meProfileSource)
        let shown = try #require(model.profile)
        var draft = LioMeProfileDraft(shown)
        draft.year = 2020
        service.status = status
        #expect(!(await model.saveEdits(from: shown, to: draft.wanted(from: shown))))
        #expect(service.puts.count == 1)
        #expect(model.editable == (status != 404))
        let message = model.editFailureMessage(language)
        #expect(message.contains(language.text("Try again", "再试")) == (status == 503))
        #expect(message.contains("18") == (status == 422))
        if status == 404 {
            #expect(message == language.text("What you filled in isn’t available right now.", "暂时看不到你填的资料。"))
        }
    }

    @Test(arguments: [LioLanguage.english, .chinese])
    func futureBirthMonthUsesTheServiceMonthBoundary(_ language: LioLanguage) throws {
        var session = LioMeEditSession()
        session.take(LioMeProfile())
        let boundary = try Date("2027-01-01T00:00:00Z", strategy: .iso8601)
        let warning = language.text("Your birth month can’t be in the future.", "出生年月不能晚于本月。")
        session.draft.year = 2027
        session.draft.month = 1
        #expect(session.birthProblem(at: boundary.addingTimeInterval(-1), language: language) == warning)
        #expect(session.birthProblem(at: boundary, language: language) == nil)
        session.draft.month = 2
        #expect(session.birthProblem(at: boundary, language: language) == warning)
        session.draft.year = 2026
        #expect(session.birthProblem(at: boundary, language: language) == nil)
        session.draft.year = nil
        session.draft.month = nil
        #expect(session.birthProblem(at: boundary, language: language) == nil)
    }

    @Test(arguments: [true, false], [true, false])
    func changedOtherIsNotDeletedByAnOldConfirmation(wholePage: Bool, hadWords: Bool) async throws {
        let service = Service()
        if !hadWords { service.words = nil }
        let model = LioMeProfileModel()
        let source = service.client.meProfileSource
        await model.load(source)
        let shown = try #require(model.profile)
        let wanted = LioMeUnderstanding.removing(.needsOther, from: shown)
        service.words = "updated elsewhere"
        await model.load(source) // A refresh while the confirmation is open must not retarget it.
        let saved = if wholePage { await model.saveEdits(from: shown, to: wanted) }
                    else { await model.change(from: shown) { LioMeUnderstanding.removing(.needsOther, from: $0) } }
        #expect(!saved && model.conflicted && model.failed)
        #expect(service.puts.isEmpty)
        let current = try #require(model.profile)
        #expect(current.needsOther == service.words)
        #expect(LioMeProfileDraft.deletions(from: current, to: wanted, language: .english) == ["updated elsewhere"])
        #expect(await model.change(from: current) { LioMeUnderstanding.removing(.needsOther, from: $0) })
        #expect(service.puts.count == 1)
        #expect(service.puts.first?["needs"] as? [String] == ["halal", "allergy"])
        #expect(service.puts.first?["consent_text_version"] == nil)
    }

    @Test(arguments: [true, false])
    func otherChangedElsewherePreservesDraftAndBlocksTheWholeWrite(removed: Bool) async throws {
        let service = Service()
        let model = LioMeProfileModel()
        await model.load(service.client.meProfileSource)
        var session = LioMeEditSession()
        session.take(model.profile)
        let shown = try #require(session.opened)
        session.draft.other = "local draft"
        session.draft.name = "Em"
        if removed { service.ticks.removeAll { $0 == "other" } }
        service.words = removed ? nil : "updated elsewhere"
        let wanted = session.draft.wanted(from: shown)
        #expect(!(await model.saveEdits(from: shown, to: wanted)))
        session.take(model.profile)
        #expect(session.opened == shown && session.draft.wanted(from: shown) == wanted)
        #expect(model.conflicted && model.editable && !model.saving)
        #expect(model.editFailureMessage(.english).contains("changed elsewhere"))
        #expect(model.editFailureMessage(.chinese).contains("别处更改"))
        #expect(!(await model.saveEdits(from: shown, to: wanted)))
        #expect(service.puts.isEmpty)
    }

    @Test(arguments: [true, false], [true, false])
    func scalarChangesAndDeletionsRequireTheOriginalValue(wholePage: Bool, deleting: Bool) async throws {
        for field in [LioUnderstandingRow.Field.name, .birth] {
            let service = Service()
            let source = service.client.meProfileSource
            let model = LioMeProfileModel()
            await model.load(source)
            let shown = try #require(model.profile)
            var wanted = shown
            if field == .name {
                service.name = "New"
                wanted.preferredName = deleting ? nil : "Em"
            } else {
                service.birth = "1996-01"
                wanted.birthYearMonth = deleting ? nil : "1995-04"
            }
            let target = wanted
            func save() async -> Bool {
                if wholePage { return await model.saveEdits(from: shown, to: target) }
                return await model.change(from: shown) { _ in target }
            }
            await model.load(source)
            #expect(!(await save()))
            #expect(model.conflicted && service.puts.isEmpty)
            service.name = target.preferredName
            service.birth = target.birthYearMonth
            #expect(await save())
            #expect(!model.conflicted && !model.failed && service.puts.isEmpty)
        }
    }

    @Test func satisfiedEditsDoNotResendConsentOrOverwriteUnrelatedValues() async throws {
        let service = Service()
        let source = service.client.meProfileSource
        let shown = try await source.load()
        var wanted = shown
        wanted.needsOther = "new words"
        wanted.preferredName = "Em"
        service.words = wanted.needsOther
        service.name = wanted.preferredName
        service.birth = "1995-01"
        let kept = try await source.edit!(shown, wanted)
        #expect(service.puts.isEmpty && kept.birthYearMonth == service.birth)
        wanted.helpWith = ["translate"]
        _ = try await source.edit!(shown, wanted)
        let sent = try #require(service.puts.first)
        #expect(Set(sent.keys) == ["version", "help_with"])
        #expect(service.puts.count == 1)
    }

    @Test(arguments: [true, false], [200, 404, 422, 503])
    func oldOwnerCannotPublishOrRetryAgainstTheNewOwner(wholePage: Bool, status: Int) async throws {
        let model = LioMeProfileModel()
        let service = Service()
        let replacement = service.client.meProfileSource
        let old = LioMeProfileSource(owner: .init(environment: UUID(), account: UUID()),
                                     load: { .init(preferredName: "previous") }, save: { _, wanted in
            await model.load(replacement)
            switch status {
            case 200: return wanted
            case 404: throw LioProfileFailure.off
            case 422: throw LioProfileFailure.underMinAge(18)
            default: throw LioProfileFailure.unavailable
            }
        })
        await model.load(old)
        let shown = try #require(model.profile)
        let wanted = LioMeUnderstanding.removing(.name, from: shown)
        func save() async -> Bool {
            if wholePage { return await model.saveEdits(from: shown, to: wanted) }
            return await model.change(from: shown) { _ in wanted }
        }
        #expect(!(await save()))
        #expect(model.profile?.preferredName == "Emma")
        #expect(!model.failed && !model.saving && !model.conflicted && model.refusedUnderAge == nil)
        #expect(!(await save()))
        #expect(service.puts.isEmpty)
    }
}
