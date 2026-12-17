import Foundation
import Testing
@testable import CJLioUser

/// #3378: the preset avatars on `/v4/me/avatar`: the flag, the client, Me's model and the first setup step.
@MainActor struct LioMeAvatarTests {
    final class Service {
        var avatar: String?
        var avatarStatus = 200
        var profileStatus = 200
        var born: String?
        var name: String?
        var puts: [String] = []
        var current = true
        /// Runs once, after the answer to the next avatar read was made and before it is delivered.
        var beforeReadReturns: (@MainActor () async -> Void)?

        func respond(_ request: URLRequest) throws -> (Data, URLResponse) {
            let url = request.url!
            func reply(_ status: Int, _ object: [String: Any]) throws -> (Data, URLResponse) {
                (try JSONSerialization.data(withJSONObject: object),
                 HTTPURLResponse(url: url, statusCode: status, httpVersion: nil, headerFields: nil)!)
            }
            let sent = request.httpBody.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
            if url.path == "/v4/me/avatar" {
                if let sent {
                    #expect(Set(sent.keys) == ["version", "avatar_id"])
                    puts.append(sent["avatar_id"] as? String ?? "null")
                    if avatarStatus == 200 { avatar = sent["avatar_id"] as? String }
                }
                return try reply(avatarStatus, ["version": "ME-AVATAR.1", "avatar_id": avatar as Any? ?? NSNull()])
            }
            if let sent {
                if profileStatus == 422 { return try reply(422, ["failure": "under_min_age", "min_age": 18]) }
                if let value = sent["preferred_name"] as? String { name = value }
                if let value = sent["birth_year_month"] as? String { born = value }
            }
            return try reply(200, ["version": "ME-PROFILE.1", "preferred_name": name as Any? ?? NSNull(),
                                   "birth_year_month": born as Any? ?? NSNull(), "help_with": [String](),
                                   "needs": [Any](), "needs_other": NSNull(), "updated_at": NSNull(), "min_age": 18])
        }

        let owner = LioProfileSetupClient.Owner(environment: UUID(), account: UUID())

        @MainActor var avatars: LioAvatarClient {
            LioAvatarClient(baseURL: URL(string: "https://example.invalid")!, owner: owner,
                            isCurrent: { [self] in current }, bearer: { "t" }) { [self] request in
                let answer = try respond(request)
                if request.httpMethod == "GET", let hook = beforeReadReturns {
                    beforeReadReturns = nil
                    await hook()
                }
                return answer
            }
        }

        @MainActor var profiles: LioProfileSetupClient {
            LioProfileSetupClient(baseURL: URL(string: "https://example.invalid")!, owner: owner,
                                  isCurrent: { [self] in current }, bearer: { "t" }) { [self] in try respond($0) }
        }
    }

    @Test func offUnlessTheBuildSaysYes() {
        #expect(LioAvatarFeature.infoKey == "G2CMeAvatarEnabled")
        for value: Any? in [nil, "", "NO", "yes", "$(G2C_ME_AVATAR_ENABLED)", true] {
            #expect(!LioAvatarFeature.enabled(infoValue: value))
        }
        #expect(LioAvatarFeature.enabled(infoValue: "YES"))
    }

    @Test func theCodesAreTheContractsCodes() {
        #expect(LioAvatarPreset.allCases.map(\.rawValue)
                == ["panda", "monkey", "koi", "crane", "lantern", "xiaolongbao", "train", "teapot",
                    "dragon", "rabbit", "cat", "yak", "tiger", "deer", "camel", "swallow"])
    }

    @Test func clientReadsSavesAndRemoves() async throws {
        let service = Service()
        #expect(try await service.avatars.read() == nil)
        #expect(try await service.avatars.save(.koi) == .koi)
        #expect(try await service.avatars.read() == .koi)
        #expect(try await service.avatars.save(nil) == nil)
        #expect(service.puts == ["koi", "null"])
    }

    @Test func aCodeThisBuildDoesNotKnowReadsAsNone() async throws {
        let service = Service()
        service.avatar = "phoenix"
        #expect(try await service.avatars.read() == nil)
    }

    @Test func refusalsAreFailures() async {
        let service = Service()
        service.avatarStatus = 404
        await #expect(throws: LioAvatarFailure.off) { _ = try await service.avatars.read() }
        for status in [400, 401, 403, 503] {
            service.avatarStatus = status
            await #expect(throws: LioAvatarFailure.unavailable) { _ = try await service.avatars.read() }
        }
    }

    @Test func nothingIsSentForAnEndedSession() async {
        let service = Service()
        service.current = false
        await #expect(throws: LioAvatarFailure.unavailable) { _ = try await service.avatars.save(.panda) }
        #expect(service.puts.isEmpty)
    }

    @Test func meHasNoEntryWithoutAServiceOrWhileItIsOff() async {
        let model = LioMeAvatarModel()
        await model.load(nil)
        #expect(!model.available)
        let service = Service()
        service.avatarStatus = 404
        await model.load(service.avatars)
        #expect(!model.available)
        #expect(!(await model.choose(.panda)))
        #expect(service.puts.isEmpty)
    }

    @Test func mePicksChangesAndRemoves() async {
        let service = Service()
        service.avatar = "crane"
        let model = LioMeAvatarModel()
        await model.load(service.avatars)
        #expect(model.available && model.selected == .crane)
        #expect(await model.choose(.teapot))
        #expect(model.selected == .teapot)
        #expect(await model.choose(nil))
        #expect(model.selected == nil && service.avatar == nil)
    }

    @Test func aSaveThatFailsLeavesThePreviousPick() async {
        let service = Service()
        service.avatar = "crane"
        let model = LioMeAvatarModel()
        await model.load(service.avatars)
        service.avatarStatus = 503
        #expect(!(await model.choose(.monkey)))
        #expect(model.selected == .crane && model.failed && !model.busy)
    }

    @Test func anotherAccountDoesNotSeeThePreviousPick() async {
        let first = Service()
        first.avatar = "koi"
        let model = LioMeAvatarModel()
        await model.load(first.avatars)
        let second = Service()
        second.avatarStatus = 503
        await model.load(second.avatars)
        #expect(!model.available && model.selected == nil)
    }

    @Test func aReadThatStartedBeforeASaveDoesNotOverwriteIt() async {
        let service = Service()
        service.avatar = "crane"
        let model = LioMeAvatarModel()
        await model.load(service.avatars)
        service.beforeReadReturns = { _ = await model.choose(.yak) }
        await model.load(service.avatars)
        #expect(model.selected == .yak)
    }

    @Test func unpickingTheStoredAvatarOnTheFirstStepRemovesIt() async {
        let service = Service()
        service.avatar = "cat"
        let model = LioProfileSetupModel()
        await model.check(with: service.profiles, avatars: service.avatars)
        #expect(model.avatarOffered && model.avatar == .cat)
        model.avatar = nil
        await throughBirth(model)
        #expect(service.puts == ["null"] && service.avatar == nil)
    }

    @Test func anAnswerThatComesAfterTheFirstStepAddsNoRow() async {
        let service = Service()
        let model = LioProfileSetupModel()
        service.beforeReadReturns = {
            model.name = "Anna"
            await model.advance()
        }
        await model.check(with: service.profiles, avatars: service.avatars)
        #expect(model.step == .birth && !model.avatarOffered)
    }

    private func throughBirth(_ model: LioProfileSetupModel) async {
        model.name = "Anna"
        await model.advance()
        model.year = 1994
        model.month = 7
        await model.advance()
        await model.avatarSave?.value
    }

    @Test func theFirstStepSavesThePickAfterTheRequiredFields() async {
        let service = Service()
        let model = LioProfileSetupModel()
        await model.check(with: service.profiles, avatars: service.avatars)
        #expect(model.step == .name && model.avatarOffered)
        model.avatar = .panda
        model.name = "Anna"
        await model.advance()
        #expect(service.puts.isEmpty)
        model.year = 1994
        model.month = 7
        await model.advance()
        await model.avatarSave?.value
        #expect(model.step == .help && service.puts == ["panda"])
    }

    @Test func notPickingIsSkipping() async {
        let service = Service()
        let model = LioProfileSetupModel()
        await model.check(with: service.profiles, avatars: service.avatars)
        await throughBirth(model)
        #expect(model.step == .help && service.puts.isEmpty)
    }

    @Test func underTheMinimumAgeNoAvatarIsSent() async {
        let service = Service()
        let model = LioProfileSetupModel()
        await model.check(with: service.profiles, avatars: service.avatars)
        service.profileStatus = 422
        model.avatar = .panda
        await throughBirth(model)
        #expect(model.problem == .underMinAge(18))
        #expect(model.avatarSave == nil && service.puts.isEmpty)
    }

    @Test func aFailedAvatarSaveDoesNotHoldUpTheSteps() async {
        let service = Service()
        let model = LioProfileSetupModel()
        await model.check(with: service.profiles, avatars: service.avatars)
        service.avatarStatus = 503
        model.avatar = .train
        await throughBirth(model)
        #expect(model.step == .help && model.problem == nil)
    }

    @Test func theRowIsNotOfferedWhileTheServiceIsOff() async {
        let service = Service()
        service.avatarStatus = 404
        let model = LioProfileSetupModel()
        await model.check(with: service.profiles, avatars: service.avatars)
        #expect(model.step == .name && !model.avatarOffered)
    }

    @Test func anotherAccountsServiceIsNotUsed() async {
        let service = Service()
        let other = Service()
        let model = LioProfileSetupModel()
        await model.check(with: service.profiles, avatars: other.avatars)
        #expect(model.step == .name && !model.avatarOffered)
    }
}
