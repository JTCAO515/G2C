import Foundation
import Testing
@testable import CJLioUser

/// Me on `/v4/me/profile` (#2672): what each action on the page sends.
@MainActor struct LioMeProfileWiringTests {
    @MainActor final class Server {
        var status = 200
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
                let data = try JSONSerialization.data(withJSONObject: status == 422 ? ["failure": "under_min_age", "min_age": 18] : reply)
                return (data, HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!)
            }
        }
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
