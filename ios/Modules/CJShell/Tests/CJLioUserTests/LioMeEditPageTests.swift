import Foundation
import Testing
@testable import CJLioUser

/// #3375: the edit page behind the "What Lio knows about you" card: what it asks to be saved and what one save sends.
@MainActor struct LioMeEditPageTests {
    @MainActor final class Service {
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
                    "version": "ME-PROFILE.1", "preferred_name": "Emma", "birth_year_month": "1994-03", "help_with": help,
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
}
