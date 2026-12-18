import Foundation
import Testing
@testable import CJLioUser

/// Me on `/v4/me/profile` (#2672): what each action on the page sends.
@MainActor struct LioMeProfileWiringTests {
    @MainActor final class Server {
        var status = 200
        /// When set, what a PUT answers; reads still answer `status`.
        var putStatus: Int?
        var help = ["food", "translate"]
        var needs = ["halal", "allergy", "other"]
        var words: String? = "ground floor"
        var puts: [[String: Any]] = []

        var client: LioProfileSetupClient {
            LioProfileSetupClient(baseURL: URL(string: "https://example.test")!, owner: .init(environment: UUID(), account: UUID()),
                                  isCurrent: { true }, bearer: { "token" }) { [self] request in
                if let body = request.httpBody, let sent = try JSONSerialization.jsonObject(with: body) as? [String: Any] {
                    puts.append(sent)
                }
                let reply: [String: Any] = [
                    "version": "ME-PROFILE.1", "preferred_name": "Emma", "birth_year_month": "1994-03", "help_with": help,
                    "needs": needs.map { ["code": $0, "consented_at": "2026-12-16T03:04:05.678+00:00", "consent_text_version": "t.1"] },
                    "needs_other": words.map { $0 as Any } ?? NSNull(), "updated_at": "2026-12-16T03:04:05.678+00:00",
                ]
                let code = request.httpMethod == "PUT" ? putStatus ?? status : status
                let data = try JSONSerialization.data(withJSONObject: code == 422 ? ["failure": "under_min_age", "min_age": 18] : reply)
                return (data, HTTPURLResponse(url: request.url!, statusCode: code, httpVersion: nil, headerFields: nil)!)
            }
        }
    }

    /// A server that keeps state the way `backend/cj_api/me_profile.py` does: a PUT changes only the keys it names, a
    /// need that stays keeps its consent record, and words go with `other`.
    @MainActor final class StoredProfile {
        var row: [String: Any] = [
            "version": "ME-PROFILE.1", "preferred_name": "Emma", "birth_year_month": "1994-03", "help_with": ["food", "translate"],
            "needs": [["code": "halal", "consented_at": "2026-12-10T01:00:00.000+00:00", "consent_text_version": "t.1"],
                      ["code": "allergy", "consented_at": "2026-12-11T02:00:00.000+00:00", "consent_text_version": "t.2"],
                      ["code": "other", "consented_at": "2026-12-12T03:00:00.000+00:00", "consent_text_version": "t.2"]],
            "needs_other": "ground floor", "updated_at": "2026-12-12T03:00:00.000+00:00",
        ]
        var ticks: [[String: String]] { row["needs"] as? [[String: String]] ?? [] }

        var client: LioProfileSetupClient {
            LioProfileSetupClient(baseURL: URL(string: "https://example.test")!, owner: .init(environment: UUID(), account: UUID()),
                                  isCurrent: { true }, bearer: { "token" }) { [self] request in
                if let body = request.httpBody, let sent = try JSONSerialization.jsonObject(with: body) as? [String: Any] {
                    #expect(sent["consent_text_version"] == nil)
                    for key in ["preferred_name", "birth_year_month", "help_with", "needs_other"] where sent[key] != nil {
                        row[key] = sent[key]
                    }
                    if let codes = sent["needs"] as? [String] {
                        let held = ticks
                        #expect(Set(codes).isSubset(of: held.compactMap { $0["code"] }), "Me never adds a need")
                        row["needs"] = held.filter { codes.contains($0["code"] ?? "") }
                        if !codes.contains("other") { row["needs_other"] = NSNull() }
                    }
                }
                return (try JSONSerialization.data(withJSONObject: row),
                        HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!)
            }
        }
    }

    @Test func renamingLeavesEveryOtherFieldAndEveryConsentTimeAsItWas() async throws {
        let server = StoredProfile()
        let before = server.row, ticks = server.ticks
        let source = server.client.meProfileSource
        let shown = try await source.load()
        var wanted = shown
        wanted.preferredName = "Em"
        _ = try await source.save(shown, wanted)
        #expect(server.row["preferred_name"] as? String == "Em")
        #expect(server.row["birth_year_month"] as? String == before["birth_year_month"] as? String)
        #expect(server.row["help_with"] as? [String] == before["help_with"] as? [String])
        #expect(server.row["needs_other"] as? String == before["needs_other"] as? String)
        #expect(server.ticks == ticks)
    }

    @Test func changingTheBirthMonthLeavesEveryConsentTimeAsItWas() async throws {
        let server = StoredProfile()
        let ticks = server.ticks
        let source = server.client.meProfileSource
        let shown = try await source.load()
        var wanted = shown
        wanted.birthYearMonth = "1995-04"
        let kept = try await source.save(shown, wanted)
        #expect(kept.birthYearMonth == "1995-04")
        #expect(kept.preferredName == "Emma")
        #expect(server.ticks == ticks)
    }

    @Test func deletingTheNameSendsNullAndLeavesEverythingElseAsItWas() async throws {
        let server = StoredProfile()
        let before = server.row, ticks = server.ticks
        let source = server.client.meProfileSource
        let shown = try await source.load()
        let kept = try await source.save(shown, LioMeUnderstanding.removing(.name, from: shown))
        #expect(kept.preferredName == nil)
        #expect(server.row["preferred_name"] is NSNull)
        #expect(server.row["birth_year_month"] as? String == before["birth_year_month"] as? String)
        #expect(server.row["help_with"] as? [String] == before["help_with"] as? [String])
        #expect(server.row["needs_other"] as? String == before["needs_other"] as? String)
        #expect(server.ticks == ticks)
    }

    @Test func theNameRequestNamesOnlyTheName() async throws {
        let sent = try #require(try await perform(Server()) { LioMeUnderstanding.removing(.name, from: $0) })
        #expect(Set(sent.keys) == ["version", "preferred_name"])
        #expect(sent["preferred_name"] is NSNull)
    }

    @Test func afterTheNameIsDeletedTheNextOpenAsksAgain() async throws {
        let server = StoredProfile()
        let complete = LioProfileSetupModel()
        await complete.check(with: server.client)
        #expect(complete.step == nil)
        let source = server.client.meProfileSource
        let shown = try await source.load()
        _ = try await source.save(shown, LioMeUnderstanding.removing(.name, from: shown))
        // A new model is what the next launch of the app has.
        let nextLaunch = LioProfileSetupModel()
        await nextLaunch.check(with: server.client)
        #expect(nextLaunch.step == .name)
    }

    @Test func theMemoryCardSaysNothingFromTheProfile() async throws {
        let profile = try await StoredProfile().client.meProfileSource.load()
        #expect(LioMeUnderstanding.memoryNarrative([], language: .chinese) == ["Lio 还不了解你。聊天时告诉 Lio 你喜欢什么。"])
        let memory = LioUnderstandingMemoryItem(id: "a", text: "I avoid spicy food", category: "Food", recordedAt: .now, deactivated: false)
        let card = LioMeUnderstanding.memoryNarrative([memory], language: .english).joined()
        for word in ["Emma", "1994", "Halal", "ground floor", "profile"] { #expect(!card.contains(word), "\(word)") }
        let own = LioMeUnderstanding.profileNarrative(profile, language: .english).joined()
        #expect(own.contains("Emma") && own.contains("Halal"))
        #expect(LioMeUnderstanding.profileNarrative(LioMeProfile(needs: ["other"]), language: .english).isEmpty)
    }

    @Test func deletingANeedRemovesItFromTheServerAndKeepsTheOthersConsent() async throws {
        let server = StoredProfile()
        let ticks = server.ticks
        let source = server.client.meProfileSource
        let shown = try await source.load()
        let kept = try await source.save(shown, LioMeUnderstanding.removing(.need("allergy"), from: shown))
        #expect(server.ticks == ticks.filter { $0["code"] != "allergy" })
        #expect(kept.needs == ["halal", "other"])
        let reread = try await source.load()
        #expect(!reread.needs.contains("allergy"))
    }

    @Test func deletingTheLastNeedAndItsWordsLeavesNoneStored() async throws {
        let server = StoredProfile()
        let source = server.client.meProfileSource
        var shown = try await source.load()
        for field in [LioUnderstandingRow.Field.need("halal"), .need("allergy"), .needsOther] {
            shown = try await source.save(shown, LioMeUnderstanding.removing(field, from: shown))
        }
        #expect(server.ticks.isEmpty)
        #expect(server.row["needs_other"] is NSNull)
        #expect(shown.helpWith == ["food", "translate"])
    }

    private func perform(_ server: Server, _ edit: (LioMeProfile) -> LioMeProfile) async throws -> [String: Any]? {
        let source = server.client.meProfileSource
        let shown = try await source.load()
        _ = try await source.save(shown, edit(shown))
        #expect(server.puts.count <= 1)
        return server.puts.last
    }

    @Test func readsNeedsAsObjectsAndTheMillisecondTime() async throws {
        let profile = try await Server().client.meProfileSource.load()
        #expect(profile.needs == ["halal", "allergy", "other"])
        #expect(profile.needsOther == "ground floor")
        let time = try #require(profile.updatedAt)
        #expect(abs(time.timeIntervalSince1970 - 1_797_390_245.678) < 0.01)
    }

    @Test func renamingSendsOnlyTheName() async throws {
        let sent = try #require(try await perform(Server()) { var next = $0; next.preferredName = "Em"; return next })
        #expect(Set(sent.keys) == ["version", "preferred_name"])
        #expect(sent["preferred_name"] as? String == "Em")
    }

    @Test func changingTheBirthMonthSendsOnlyIt() async throws {
        let sent = try #require(try await perform(Server()) { var next = $0; next.birthYearMonth = "1995-04"; return next })
        #expect(Set(sent.keys) == ["version", "birth_year_month"])
        #expect(sent["birth_year_month"] as? String == "1995-04")
    }

    @Test func deletingTheBirthMonthSendsAnExplicitNull() async throws {
        let sent = try #require(try await perform(Server()) { LioMeUnderstanding.removing(.birth, from: $0) })
        #expect(Set(sent.keys) == ["version", "birth_year_month"])
        #expect(sent["birth_year_month"] is NSNull)
    }

    @Test func deletingOneHelpItemLeavesNeedsAlone() async throws {
        let sent = try #require(try await perform(Server()) { LioMeUnderstanding.removing(.helpWith("food"), from: $0) })
        #expect(Set(sent.keys) == ["version", "help_with"])
        #expect(sent["help_with"] as? [String] == ["translate"])
    }

    @Test func deletingOneNeedSendsWhatRemainsWithoutAConsentVersion() async throws {
        let sent = try #require(try await perform(Server()) { LioMeUnderstanding.removing(.need("allergy"), from: $0) })
        #expect(Set(sent.keys) == ["version", "needs"])
        #expect(sent["needs"] as? [String] == ["halal", "other"])
    }

    @Test func deletingTheWordsDropsOther() async throws {
        let sent = try #require(try await perform(Server()) { LioMeUnderstanding.removing(.needsOther, from: $0) })
        #expect(Set(sent.keys) == ["version", "needs"])
        #expect(sent["needs"] as? [String] == ["halal", "allergy"])
    }

    @Test func otherTickedWithoutWordsIsShownAndCanBeDeleted() async throws {
        let server = Server()
        server.words = nil
        let shown = try await server.client.meProfileSource.load()
        let row = LioMeUnderstanding.groups(profile: shown, memories: [], language: .english)
            .flatMap(\.rows).first { $0.field == .needsOther }
        #expect(row?.text == "Something else")
        let sent = try #require(try await perform(server) { LioMeUnderstanding.removing(.needsOther, from: $0) })
        #expect(sent["needs"] as? [String] == ["halal", "allergy"])
    }

    @Test func aDeletionIsAppliedToWhatIsStoredNow() async throws {
        let server = Server()
        let source = server.client.meProfileSource
        let shown = try await source.load()
        server.needs = ["halal", "vegetarian"]
        server.words = nil
        _ = try await source.save(shown, LioMeUnderstanding.removing(.need("halal"), from: shown))
        #expect(server.puts.count == 1)
        #expect(server.puts.last?["needs"] as? [String] == ["vegetarian"])
    }

    @Test func whatIsAlreadyGoneIsNotSentAgain() async throws {
        let server = Server()
        let source = server.client.meProfileSource
        let shown = try await source.load()
        server.help = ["translate"]
        let kept = try await source.save(shown, LioMeUnderstanding.removing(.helpWith("food"), from: shown))
        #expect(server.puts.isEmpty)
        #expect(kept.helpWith == ["translate"])
    }

    @Test func aServerWithTheProfileOffShowsNothing() async {
        let server = Server()
        let model = LioMeProfileModel()
        server.status = 404
        await model.load(server.client.meProfileSource)
        #expect(model.profile == nil, "another client, another owner")
        server.status = 200
        let source = server.client.meProfileSource
        await model.load(source)
        #expect(model.editable)
        server.status = 404
        await model.load(source)
        #expect(model.profile == nil)
        #expect(!model.editable)
    }

    @Test func anotherAccountDoesNotSeeTheLastOnesProfile() async {
        let first = Server(), second = Server()
        let model = LioMeProfileModel()
        await model.load(first.client.meProfileSource)
        #expect(model.profile != nil)
        second.status = 503
        await model.load(second.client.meProfileSource)
        #expect(model.profile == nil)
    }

    @Test func aSaveThatFindsTheProfileOffFailsAndShowsNothing() async {
        let server = Server()
        let model = LioMeProfileModel()
        await model.load(server.client.meProfileSource)
        #expect(model.editable)
        server.status = 404
        let saved = await model.change { var next = $0; next.preferredName = "Em"; return next }
        #expect(!saved)
        #expect(model.failed)
        #expect(!model.saving)
        #expect(model.profile == nil)
        #expect(!model.editable)
    }

    @Test(arguments: [LioUnderstandingRow.Field.name, .birth, .helpWith("food"), .need("halal"), .needsOther])
    func aDeletionThatFindsTheProfileOffFailsAndShowsNothing(field: LioUnderstandingRow.Field) async {
        let server = Server()
        let model = LioMeProfileModel()
        await model.load(server.client.meProfileSource)
        server.status = 404
        let deleted = await model.change { LioMeUnderstanding.removing(field, from: $0) }
        #expect(!deleted)
        #expect(model.failed)
        #expect(model.profile == nil)
    }

    /// JT on a phone (12-17): deleting was swipe only and was not found.
    @Test func everyProfileRowHasAVisibleDelete() async throws {
        let profile = try await StoredProfile().client.meProfileSource.load()
        let rows = LioMeUnderstanding.groups(profile: profile, memories: [], language: .chinese).flatMap(\.rows)
        #expect(rows.compactMap(\.field) == [.name, .birth, .helpWith("food"), .helpWith("translate"), .need("halal"),
                                             .need("allergy"), .needsOther])
        #expect(rows.allSatisfy { LioMeUnderstanding.showsDeleteButton($0, editable: true) })
        #expect(!rows.contains { LioMeUnderstanding.showsDeleteButton($0, editable: false) })
    }

    @Test func aSavedMemoryRowDrawsNoProfileDelete() {
        let memory = LioUnderstandingMemoryItem(id: "a", text: "不吃辣", category: "饮食", recordedAt: .now, deactivated: false)
        let rows = LioMeUnderstanding.groups(profile: nil, memories: [memory], language: .chinese).flatMap(\.rows)
        #expect(rows.count == 1)
        #expect(!rows.contains { LioMeUnderstanding.showsDeleteButton($0, editable: true) })
    }

    /// A list deletion reads first; here the read answers and only the write finds the profile off.
    @Test(arguments: [LioUnderstandingRow.Field.helpWith("food"), .need("halal"), .needsOther])
    func aListDeletionWhoseWriteFindsTheProfileOffFails(field: LioUnderstandingRow.Field) async {
        let server = Server()
        let model = LioMeProfileModel()
        await model.load(server.client.meProfileSource)
        server.putStatus = 404
        let deleted = await model.change { LioMeUnderstanding.removing(field, from: $0) }
        #expect(server.puts.count == 1)
        #expect(!deleted)
        #expect(model.failed)
        #expect(model.profile == nil)
        #expect(!model.editable)
    }

    @Test func anUnderAgeRefusalIsToldApart() async {
        let server = Server()
        let source = server.client.meProfileSource
        let model = LioMeProfileModel()
        await model.load(source)
        server.status = 422
        let saved = await model.change { var next = $0; next.birthYearMonth = "2020-01"; return next }
        #expect(!saved)
        #expect(model.refusedUnderAge == 18)
        #expect(model.profile?.birthYearMonth == "1994-03")
    }
}
