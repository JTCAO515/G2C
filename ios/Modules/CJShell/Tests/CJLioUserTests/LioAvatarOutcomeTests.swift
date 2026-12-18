import Foundation
import Testing
@testable import CJLioUser

@MainActor struct LioAvatarOutcomeTests {
    private typealias Service = LioMeAvatarTests.Service

    @MainActor private final class Exchange {
        let service = Service()
        var reads = 0
        var writes = 0
        var status = 200
        var applies = false
        var response: String?
        var loseResponse = false
        var beforeReply: (@MainActor () async -> Void)?

        var client: LioAvatarClient {
            LioAvatarClient(baseURL: URL(string: "https://example.invalid")!, owner: service.owner,
                            isCurrent: { [self] in service.current }, bearer: { "fixture" }) { [self] request in
                if request.httpMethod == "GET" {
                    reads += 1
                    return try service.respond(request)
                }
                writes += 1
                if applies { _ = try service.respond(request) }
                if let beforeReply { await beforeReply() }
                if loseResponse { throw URLError(.networkConnectionLost) }
                let data = Data((response ?? #"{"failure":"unavailable"}"#).utf8)
                return (data, HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!)
            }
        }
    }

    @Test(arguments: [403, 503], [true, false])
    func rejectedOrLostReceiptOnlyAllowsReadback(status: Int, applied: Bool) async {
        for target: LioAvatarPreset? in [.yak, nil] {
            let exchange = Exchange(), model = LioMeAvatarModel()
            exchange.service.avatar = "koi"
            exchange.status = status
            exchange.applies = applied
            await model.load(exchange.client)
            #expect(!(await model.choose(target)))
            #expect(model.notice == .unconfirmed && model.selected == .koi)
            #expect(!(await model.choose(.dragon)))
            #expect(exchange.reads == 1 && exchange.writes == 1)
            exchange.service.avatarStatus = status
            await model.checkCurrent()
            #expect(model.notice == .unconfirmed)
            #expect(!(await model.choose(target)))
            exchange.service.avatarStatus = 200
            await model.checkCurrent()
            #expect(!model.failed && model.notice == (applied ? .currentMatches : .currentDiffers))
            #expect(model.selected == (applied ? target : .koi))
            #expect(exchange.reads == 3 && exchange.writes == 1)
        }
    }

    @Test func unknownCodeCannotProveRemoval() async {
        let exchange = Exchange(), model = LioMeAvatarModel()
        exchange.service.avatar = "panda"
        exchange.loseResponse = true
        await model.load(exchange.client)
        #expect(!(await model.choose(nil)))
        exchange.service.avatar = "future"
        await model.checkCurrent()
        #expect(model.selected == nil && model.notice == .unknownCode)
        #expect(!(await model.choose(nil)))
        exchange.service.avatar = nil
        await model.checkCurrent()
        #expect(model.notice == .currentMatches && !model.failed)
        exchange.loseResponse = false
        exchange.response = #"{"version":"ME-AVATAR.1","avatar_id":"cat"}"#
        #expect(await model.choose(.cat))
        #expect(model.selected == .cat && exchange.writes == 2)
    }

    @Test(arguments: [
        #"{"version":"ME-AVATAR.1","avatar_id":null,"avatar_id":"cat"}"#,
        #"{"version":"ME-AVATAR.1","avatar_id":"cat","extra":1}"#,
        #"{"version":"ME-AVATAR.1","avatar_id":"future"}"#,
        #"{"version":"ME-AVATAR.2","avatar_id":null}"#,
        #"{"version":"ME-AVATAR.1"}"#
    ])
    func malformedOrMismatchedRemovalCannotSucceed(_ reply: String) async {
        let exchange = Exchange(), model = LioMeAvatarModel()
        exchange.response = reply
        exchange.service.avatar = "cat"
        await model.load(exchange.client)
        #expect(!(await model.choose(nil)))
        #expect(model.notice == .unconfirmed && model.selected == .cat)
        #expect(!(await model.choose(.cat)))
        #expect(exchange.writes == 1)
    }

    @Test func accessLostAfterWriteCannotUseAnotherSessionToConfirm() async {
        let first = Exchange(), other = Service(), model = LioMeAvatarModel()
        first.applies = true
        first.response = #"{"version":"ME-AVATAR.1","avatar_id":"yak"}"#
        first.beforeReply = { first.service.current = false }
        await model.load(first.client)
        #expect(!(await model.choose(.yak)))
        first.beforeReply = nil
        await model.checkCurrent()
        #expect(first.reads == 1 && first.writes == 1 && model.notice == .unconfirmed)
        other.avatar = "yak"
        await model.load(other.avatars)
        #expect(model.selected == .yak && model.notice == nil && other.puts.isEmpty)
        first.service.current = true
        await model.load(first.client)
        #expect(model.selected == .yak && model.notice == nil && first.writes == 1)
    }

    @Test func oldResultAfterReturningToSameAccountCannotReplaceFreshRead() async {
        let first = Exchange(), other = Service(), model = LioMeAvatarModel()
        first.response = #"{"version":"ME-AVATAR.1","avatar_id":"yak"}"#
        first.beforeReply = {
            await model.load(other.avatars)
            first.service.avatar = "monkey"
            await model.load(first.client)
        }
        await model.load(first.client)
        #expect(!(await model.choose(.yak)))
        first.beforeReply = nil
        #expect(model.selected == .monkey && !model.busy && !model.failed)
        #expect(first.writes == 1 && other.puts.isEmpty)
    }

    @Test func setupNoticeSurvivesSkippingHelpAndStopsASecondWrite() async {
        let exchange = Exchange(), setup = LioProfileSetupModel()
        exchange.status = 503
        exchange.applies = true
        await setup.check(with: exchange.service.profiles, avatars: exchange.client)
        exchange.beforeReply = {
            #expect(!(await setup.avatarModel.choose(.dragon)))
        }
        setup.name = "Test"
        setup.avatar = .yak
        await setup.advance()
        setup.year = 1991
        setup.month = 3
        await setup.advance()
        #expect(setup.step == .help && setup.problem == nil)
        setup.later()
        await setup.avatarSave?.value
        exchange.beforeReply = nil
        #expect(setup.step == nil && setup.avatarNotice == .unconfirmed)
        #expect(setup.avatarNotice(for: exchange.service.owner) == .unconfirmed)
        #expect(setup.avatarNotice(for: Service().owner) == nil)
        #expect(setup.avatarNotice(for: nil) == nil)
        #expect(!(await setup.avatarModel.choose(.cat)))
        await setup.avatarModel.checkCurrent()
        #expect(setup.avatarModel.notice == .currentMatches && exchange.writes == 1)
        let other = Service()
        await setup.check(with: other.profiles, avatars: other.avatars)
        #expect(setup.avatarNotice == nil && setup.avatarModel.selected == nil)
    }

    @Test func failedInitialReadOffersNoWriteAndCanBeCheckedAgain() async {
        let service = Service(), setup = LioProfileSetupModel()
        service.avatarStatus = 503
        await setup.check(with: service.profiles, avatars: service.avatars)
        #expect(!setup.avatarOffered && setup.avatarNotice == .readFailed)
        #expect(!(await setup.avatarModel.choose(.panda)))
        service.avatarStatus = 200
        await setup.avatarModel.checkCurrent()
        #expect(setup.avatarModel.available && !setup.avatarModel.failed && service.puts.isEmpty)
    }

    @Test func setupBindingKeepsAnAlreadyLoadedMeAvatarForThisSession() async {
        let service = Service(), setup = LioProfileSetupModel()
        service.name = "Test"
        service.born = "1993-04"
        service.avatar = "yak"
        let client = service.avatars
        await setup.avatarModel.load(client)
        await setup.check(with: service.profiles, avatars: client)
        #expect(!setup.isPresenting && setup.avatarModel.available)
        #expect(setup.avatarModel.selected == .yak)
        #expect(setup.avatarModel.sessionID == client.sessionID)
    }

    @Test func accountSwitchDuringOptionalSaveDropsTheOldNotice() async {
        let exchange = Exchange(), other = Service(), setup = LioProfileSetupModel()
        exchange.status = 403
        exchange.applies = true
        other.avatar = "panda"
        await setup.check(with: exchange.service.profiles, avatars: exchange.client)
        exchange.beforeReply = {
            // The new host's .task is independent of the retiring avatar save it cancels.
            let rebind = Task { @MainActor in
                await setup.check(with: other.profiles, avatars: other.avatars)
            }
            await rebind.value
            #expect(Task.isCancelled)
        }
        setup.name = "Test"
        setup.avatar = .yak
        await setup.advance()
        setup.year = 1991
        setup.month = 4
        await setup.advance()
        await setup.avatarSave?.value
        exchange.beforeReply = nil
        #expect(setup.avatarNotice == nil && setup.avatarModel.selected == .panda)
        #expect(setup.avatar == .panda && setup.step == .name)
        #expect(exchange.writes == 1 && other.puts.isEmpty)
    }

    @Test(arguments: [
        #"{"version":"ME-AVATAR.1","avatar_id":"dragon"}"#,
        #"{"version":"ME-AVATAR.1","avatar_id":null}"#,
        #"{"version":"ME-AVATAR.1","avatar_id":"future"}"#
    ])
    func wrongReceiptNeverConfirmsAPick(_ reply: String) async {
        let exchange = Exchange(), model = LioMeAvatarModel()
        exchange.service.avatar = "koi"
        exchange.response = reply
        await model.load(exchange.client)
        #expect(!(await model.choose(.yak)))
        #expect(model.notice == .unconfirmed && model.selected == .koi)
        #expect(!(await model.choose(.dragon)))
        await model.checkCurrent()
        #expect(model.notice == .currentDiffers && model.selected == .koi)
        #expect(exchange.writes == 1)
    }

    @Test func sameOwnerReconnectKeepsSetupDraftAndUsesTheFreshSession() async {
        let setup = LioProfileSetupModel(), service = Service()
        service.avatar = "koi"
        await setup.check(with: service.profiles, avatars: service.avatars)
        setup.name = "Draft"
        setup.avatar = .monkey
        await setup.advance()
        setup.year = 1991
        setup.month = 3
        let fresh = service.avatars
        await setup.check(with: service.profiles, avatars: fresh)
        #expect(setup.step == .birth && setup.name == "Draft")
        #expect(setup.avatar == .monkey && setup.year == 1991 && setup.month == 3)
        #expect(service.puts.isEmpty)
        await setup.advance()
        await setup.avatarSave?.value
        #expect(setup.avatarModel.sessionID == fresh.sessionID)
        #expect(service.puts == ["monkey"] && setup.avatarNotice == nil)
    }

    @Test func sameOwnerReadbackAfterLostRemovalDoesNotReplayTheWrite() async {
        let exchange = Exchange(), model = LioMeAvatarModel()
        exchange.service.avatar = "cat"
        exchange.response = #"{"version":"ME-AVATAR.1","avatar_id":"cat"}"#
        await model.load(exchange.client)
        #expect(!(await model.choose(nil)))
        #expect(model.notice == .unconfirmed && model.selected == .cat)
        exchange.service.avatar = "unrecognised"
        await model.load(exchange.client)
        #expect(model.notice == .unknownCode && model.selected == nil)
        #expect(model.accessibilityLabel(.english) == LioMeAvatarModel.Notice.unknownCode.text(.english))
        #expect(model.accessibilityLabel(.chinese) == LioMeAvatarModel.Notice.unknownCode.text(.chinese))
        #expect(!(await model.choose(nil)))
        exchange.service.avatar = nil
        await model.load(exchange.client)
        #expect(model.notice == .currentMatches && model.selected == nil)
        #expect(exchange.writes == 1)
    }

    @Test(arguments: ["dragon", "future", "monkey"])
    func reconnectDoesNotOverwriteAnotherChangeOrReplayAMatchingPick(_ value: String) async {
        let setup = LioProfileSetupModel(), service = Service()
        service.avatar = "koi"
        await setup.check(with: service.profiles, avatars: service.avatars)
        setup.name = "Draft"
        setup.avatar = .monkey
        await setup.advance()
        setup.year = 1991
        setup.month = 3
        service.avatar = value
        await setup.check(with: service.profiles, avatars: service.avatars)
        #expect(setup.avatar == .monkey && service.puts.isEmpty)
        await setup.advance()
        await setup.avatarSave?.value
        #expect(setup.step == .help && service.avatar == value && service.puts.isEmpty)
        switch value {
        case "dragon": #expect(setup.avatarNotice == .currentDiffers)
        case "future": #expect(setup.avatarNotice == .unknownCode)
        default: #expect(setup.avatarNotice == nil)
        }
    }

    @Test(arguments: [true, false])
    func reconnectDuringSaveShowsOnlyTheFreshRead(_ applied: Bool) async {
        let exchange = Exchange(), setup = LioProfileSetupModel()
        exchange.status = 403
        exchange.service.avatar = "panda"
        exchange.applies = applied
        await setup.check(with: exchange.service.profiles, avatars: exchange.client)
        let next = exchange.client
        exchange.beforeReply = {
            await setup.check(with: exchange.service.profiles, avatars: next)
        }
        setup.name = "Test"
        setup.avatar = .monkey
        await setup.advance()
        setup.year = 1991
        setup.month = 3
        await setup.advance()
        await setup.avatarSave?.value
        exchange.beforeReply = nil
        #expect(exchange.writes == 1 && exchange.reads == 2)
        #expect(setup.avatarModel.sessionID == next.sessionID)
        #expect(setup.avatarModel.selected == (applied ? .monkey : .panda))
        #expect(setup.avatarNotice == (applied ? .currentMatches : .currentDiffers))
        #expect(!setup.avatarModel.busy && setup.step == .help)
    }

}
