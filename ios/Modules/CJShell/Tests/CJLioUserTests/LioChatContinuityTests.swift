import CJMessageClient
@testable import CJMessageHTTP
import CryptoKit
import Foundation
import HTTPTypes
import OpenAPIRuntime
import Testing
@testable import CJLioUser

@MainActor struct LioChatContinuityTests {
    @Test func coldUnstagedFirstAndDifferentFollowupDraftBothRemainDurable() async throws {
        let fixture = try ChatContinuityFixture()
        let library = try fixture.library()
        let selected = library.newChat()
        let position = try #require(library.continuity)
        let first = LioQuestion(messageID: "original-unstaged-A", text: "Original A\n", language: .chinese)
        position.selectedID = selected.id
        position.firstQuestions[selected.id] = first
        position.updateDraft("New followup B", for: selected.id)
        let cold = LioChatContinuity(); try cold.restorePosition(position.encodedPosition())
        var saved: [Data] = []
        cold.bindPositionWriter { saved.append($0) }
        _ = try await fixture.library(continuity: cold).restore?()
        #expect(cold.draft == "New followup B")
        #expect(cold.retainedUnsent[selected.id]?.first == first)
        #expect(!saved.isEmpty)
        for bytes in saved {
            let checkpoint = LioChatContinuity(); try checkpoint.restorePosition(bytes)
            #expect(checkpoint.retainedUnsent[selected.id]?.first == first)
        }
        #expect(await fixture.transport.posts == 0)
        #expect(await fixture.transport.lookups == 0)
        let restored = try #require(try await fixture.library(continuity: cold).restore?())
        let model = LioConversation(service: restored.service)
        model.send(cold.draft, language: .english)
        await model.receive(try #require(model.pending))
        let afterBinding = LioChatContinuity()
        try afterBinding.restorePosition(cold.encodedPosition())
        #expect(afterBinding.retainedUnsent[selected.id]?.first == first)
        #expect(await fixture.transport.posts == 1)
    }

    @Test func everyDurableAcceptedBindingHasItsFirstReferenceSettledAtomically() async throws {
        let fixture = try ChatContinuityFixture()
        let library = try fixture.library()
        let position = try #require(library.continuity)
        var saved: [Data] = []
        position.bindPositionWriter { saved.append($0) }
        let selected = library.newChat()
        position.selectedID = selected.id
        let model = LioConversation(service: selected.service)
        model.send("A synthetic question", language: .english)
        let first = try #require(model.pending)
        position.firstQuestions[selected.id] = first
        await model.receive(first)
        var acceptedCheckpoints = 0
        for bytes in saved {
            let checkpoint = LioChatContinuity(); try checkpoint.restorePosition(bytes)
            if checkpoint.localIDs.values.contains(String(decoding: selected.id, as: UTF8.self)) {
                acceptedCheckpoints += 1
                #expect(!checkpoint.blankIDs.contains(selected.id))
                #expect(checkpoint.firstQuestions[selected.id] == nil)
            }
        }
        #expect(acceptedCheckpoints > 0)
        #expect(await fixture.transport.posts == 1)
    }

    @Test func noDurableCheckpointDropsAnUnstagedFirstQuestionBeforeRestoringItsDraft() async throws {
        let fixture = try ChatContinuityFixture()
        let library = try fixture.library()
        let selected = library.newChat()
        let position = try #require(library.continuity)
        let first = LioQuestion(messageID: "synthetic-unstaged-first", text: "  Keep this unstaged text\n ", language: .english)
        position.selectedID = selected.id
        position.firstQuestions[selected.id] = first
        var saved: [Data] = []
        position.bindPositionWriter { saved.append($0) }
        _ = try await library.restore?()
        #expect(!saved.isEmpty)
        for bytes in saved {
            let checkpoint = LioChatContinuity(); try checkpoint.restorePosition(bytes)
            #expect(checkpoint.draft.utf8.elementsEqual(first.text.utf8))
        }
        #expect(await fixture.transport.posts == 0)
    }


    @Test func warmRestoreKeepsTheIdentityOfAnUnstagedFirstQuestionWithoutLeavingAPhantomWait() async throws {
        let fixture = try ChatContinuityFixture()
        let library = try fixture.library()
        let chat = library.newChat()
        let position = try #require(library.continuity)
        position.selectedID = chat.id
        let model = LioConversation(service: chat.service)
        model.send("A synthetic never-staged question", language: .english)
        let original = try #require(model.pending)
        position.firstQuestions[chat.id] = original
        model.suspendForSessionRefresh()
        let renewedPosition = LioChatContinuity(); renewedPosition.inherit(position)
        let renewed = try fixture.library(continuity: renewedPosition)
        let restored = try #require(try await renewed.restore?())
        model.resumeAfterSessionRefresh(service: restored.service, restoredUnsentFirst: restored.restoredUnsentFirst)
        #expect(renewedPosition.draft == original.text)
        #expect(renewedPosition.retainedUnsent[chat.id] == [original])
        #expect(model.turns.isEmpty)
        #expect(model.pending == nil)
        #expect(await fixture.transport.posts == 0)
        #expect(await fixture.transport.lookups == 0)
    }


    @Test func warmUnknownFirstKeepsItsExactJournalAndCannotTurnIntoAnUnsentRetry() async throws {
        let fixture = try ChatContinuityFixture()
        let library = try fixture.library()
        let chat = library.newChat()
        let position = try #require(library.continuity)
        position.selectedID = chat.id
        let model = LioConversation(service: chat.service)
        model.send("An original uncertain first question", language: .english)
        let original = try #require(model.pending)
        position.firstQuestions[chat.id] = original
        position.draft = "Keep this separate draft"
        let request = try LioTimelineWire.Send(messageID: original.messageID, text: original.text, locale: .english, destination: .newChat)
        await fixture.transport.loseNextReceipt()
        do { _ = try await fixture.client().submit(request); Issue.record("Expected a lost receipt") }
        catch let error as URLError { #expect(error.code == .networkConnectionLost) }
        let before = try #require(try fixture.recovery.action(messageID: original.messageID, lease: fixture.lease))
        model.suspendForSessionRefresh()
        let renewedPosition = LioChatContinuity(); renewedPosition.inherit(position)
        let renewed = try fixture.library(continuity: renewedPosition)
        await fixture.transport.holdLookup(true)
        await #expect(throws: MessageHTTPFailure.exchangeUnknown) { _ = try await renewed.restore?() }
        let after = try #require(try fixture.recovery.action(messageID: original.messageID, lease: fixture.lease))
        #expect(after.messageID == before.messageID)
        #expect(after.originalUTF8 == before.originalUTF8)
        #expect(model.turns.first?.question == original)
        #expect(model.turns.first?.status == .failed(.waiting))
        #expect(renewedPosition.firstQuestions[chat.id] == original)
        #expect(renewedPosition.retainedUnsent[chat.id] == nil)
        #expect(renewedPosition.draft == "Keep this separate draft")
        #expect(await fixture.transport.posts == 1)
    }

    @Test func reauthenticatedClientReturnsToTheSameChatAndDraftWithoutSendingAgain() async throws {
        let fixture = try ChatContinuityFixture()
        let old = try fixture.library()
        let selected = old.newChat()
        let position = try #require(old.continuity)
        position.selectedID = selected.id
        let model = LioConversation(service: selected.service)
        model.send("A synthetic question", language: .english)
        await model.receive(try #require(model.pending))
        position.draft = "My unsent follow-up"
        let renewedPosition = LioChatContinuity()
        renewedPosition.inherit(position)
        let renewed = try fixture.library(continuity: renewedPosition)
        let restored = try #require(try await renewed.restore?())
        #expect(restored.id == selected.id && renewedPosition.draft == "My unsent follow-up")
        let restoredModel = LioConversation(service: restored.service)
        await restoredModel.refreshTimeline()
        #expect(restoredModel.turns.last?.answer == "A synthetic answer")
        #expect(await fixture.transport.posts == 1)
        // A new presentation starts empty unless the verified root transfers it.
        let other = try fixture.library()
        #expect(other.continuity?.selectedID == nil && other.continuity?.draft == "")
    }

    @Test func acceptedChatRestoresWithoutLookingUpAnUnrelatedUncertainFirstSend() async throws {
        let fixture = try ChatContinuityFixture()
        let library = try fixture.library()
        let accepted = library.newChat()
        let position = try #require(library.continuity)
        let first = LioConversation(service: accepted.service)
        first.send("A synthetic saved question", language: .english)
        await first.receive(try #require(first.pending))
        let unrelated = library.newChat()
        let uncertain = try LioTimelineWire.Send(messageID: UUID().uuidString, text: "Another synthetic question",
                                                 locale: .english, destination: .newChat)
        position.firstQuestions[unrelated.id] = LioQuestion(messageID: uncertain.messageID,
                                                         text: "Another synthetic question", language: .english)
        await fixture.transport.loseNextReceipt()
        do {
            _ = try await fixture.client().submit(uncertain)
            Issue.record("The second synthetic receipt must be lost")
        } catch let error as URLError { #expect(error.code == .networkConnectionLost) }
        position.selectedID = accepted.id
        position.draft = "An unsent synthetic follow-up"
        await fixture.transport.failLookups(true)
        let transferred = LioChatContinuity()
        transferred.inherit(position)
        let renewed = try fixture.library(continuity: transferred)
        let restored = try #require(try await renewed.restore?())
        #expect(restored.id == accepted.id)
        #expect(transferred.draft == position.draft)
        #expect(transferred.firstQuestions[unrelated.id]?.messageID == uncertain.messageID)
        #expect(await fixture.transport.lookups == 0)
        #expect(await fixture.transport.posts == 2)
        let retained = try #require(try fixture.recovery.action(messageID: uncertain.messageID, lease: fixture.lease))
        #expect(retained.phase == .queryRequired)
        #expect(retained.originalUTF8 == uncertain.originalUTF8)
        let anotherFirst = try LioTimelineWire.Send(messageID: UUID().uuidString, text: "A third synthetic question",
                                                   locale: .english, destination: .newChat)
        await #expect(throws: RecoveryError.queryOnly) { _ = try await fixture.client().submit(anotherFirst) }
        #expect(await fixture.transport.posts == 2)
    }

    @Test func selectedUncertainFirstSendStillRequiresItsOwnReceiptLookup() async throws {
        let fixture = try ChatContinuityFixture()
        let library = try fixture.library()
        let selected = library.newChat()
        let position = try #require(library.continuity)
        let first = try LioTimelineWire.Send(messageID: UUID().uuidString, text: "An uncertain synthetic question",
                                            locale: .english, destination: .newChat)
        position.selectedID = selected.id
        position.firstQuestions[selected.id] = LioQuestion(messageID: first.messageID,
                                                         text: "An uncertain synthetic question", language: .english)
        await fixture.transport.loseNextReceipt()
        do {
            _ = try await fixture.client().submit(first)
            Issue.record("The selected synthetic receipt must be lost")
        } catch let error as URLError { #expect(error.code == .networkConnectionLost) }
        await fixture.transport.failLookups(true)
        await #expect(throws: MessageHTTPFailure.exchangeUnknown) { _ = try await library.restore?() }
        #expect(position.selectedID == selected.id)
        #expect(position.firstQuestions[selected.id]?.messageID == first.messageID)
        let retained = try #require(try fixture.recovery.action(messageID: first.messageID, lease: fixture.lease))
        #expect(retained.originalUTF8 == first.originalUTF8 && retained.phase == .queryRequired)
        #expect(await fixture.transport.posts == 1)
        #expect(await fixture.transport.lookups == 1)
    }

    @Test func lostFirstReceiptIsReadByItsOriginalIDBeforeReturningToTheChat() async throws {
        let fixture = try ChatContinuityFixture()
        let old = try fixture.library()
        let selected = old.newChat()
        let position = try #require(old.continuity)
        position.selectedID = selected.id
        let original = try LioTimelineWire.Send(messageID: UUID().uuidString, text: "A synthetic question",
                                               locale: .english, destination: .newChat)
        position.firstQuestions[selected.id] = LioQuestion(messageID: original.messageID, text: "A synthetic question", language: .english)
        await fixture.transport.loseNextReceipt()
        do {
            _ = try await fixture.client().submit(original)
            Issue.record("The synthetic first receipt must be lost")
        } catch let error as URLError { #expect(error.code == .networkConnectionLost) }
        let renewedPosition = LioChatContinuity()
        renewedPosition.inherit(position)
        let renewed = try fixture.library(continuity: renewedPosition)
        await fixture.transport.holdLookup(true)
        await #expect(throws: MessageHTTPFailure.exchangeUnknown) { _ = try await renewed.restore?() }
        #expect(renewedPosition.firstQuestions[selected.id]?.messageID == original.messageID)
        await fixture.transport.holdLookup(false)
        let restored = try #require(try await renewed.restore?())
        #expect(restored.id == selected.id && renewedPosition.firstQuestions.isEmpty)
        let model = LioConversation(service: restored.service)
        await model.refreshTimeline()
        #expect(model.turns.last?.question.messageID == original.messageID)
        #expect(await fixture.transport.posts == 1)
        #expect(await fixture.transport.lookups == 2)
    }

    @Test func backgroundBeforeTheFirstActionIsStagedRestoresTheQuestionAsAnUnsentDraft() async throws {
        let fixture = try ChatContinuityFixture()
        let old = try fixture.library()
        let selected = old.newChat()
        let position = try #require(old.continuity)
        position.selectedID = selected.id
        let question = LioQuestion(messageID: UUID().uuidString, text: "An unsent synthetic question", language: .english)
        position.firstQuestions[selected.id] = question // Background before the send task stages an action.
        let restoredPosition = LioChatContinuity()
        restoredPosition.inherit(position)
        let restored = try fixture.library(continuity: restoredPosition)
        #expect(try await restored.restore?()?.id == selected.id)
        #expect(restoredPosition.draft == question.text && restoredPosition.firstQuestions.isEmpty)
        #expect(await fixture.transport.posts == 0)
        #expect(await fixture.transport.lookups == 0)
    }

    // MARK: - Failure stages (#1036 follow-up). Each keeps the original error, record and draft.

    private func selectedUncertainFirstSend(_ fixture: ChatContinuityFixture) async throws
        -> (library: LioChatLibrary, position: LioChatContinuity, selected: LioChatSession, original: LioTimelineWire.Send) {
        let library = try fixture.library()
        let selected = library.newChat()
        let position = try #require(library.continuity)
        let original = try LioTimelineWire.Send(messageID: UUID().uuidString, text: "A synthetic stage question",
                                               locale: .english, destination: .newChat)
        position.selectedID = selected.id
        position.draft = "A synthetic unsent draft"
        position.firstQuestions[selected.id] = LioQuestion(messageID: original.messageID,
                                                         text: "A synthetic stage question", language: .english)
        await fixture.transport.loseNextReceipt()
        do {
            _ = try await fixture.client().submit(original)
            Issue.record("The synthetic first receipt must be lost")
        } catch let error as URLError { #expect(error.code == .networkConnectionLost) }
        return (library, position, selected, original)
    }

    private func expectRetained(_ fixture: ChatContinuityFixture, _ position: LioChatContinuity,
                                _ selected: LioChatSession, _ original: LioTimelineWire.Send,
                                phase: ActionPhase = .queryRequired) async throws {
        #expect(position.selectedID == selected.id && position.draft == "A synthetic unsent draft")
        #expect(position.firstQuestions[selected.id]?.messageID == original.messageID)
        let retained = try #require(try fixture.recovery.action(messageID: original.messageID, lease: fixture.lease))
        #expect(retained.originalUTF8 == original.originalUTF8 && retained.phase == phase)
        #expect(await fixture.transport.posts == 1)
    }

    @Test(arguments: [(HTTPResponse.Status.serviceUnavailable, LioFailureDiagnosis.Category.service, 503),
                      (.internalServerError, .service, 500),
                      (.unauthorized, .signIn, 401),
                      (.forbidden, .signIn, 403)])
    func firstSendLookupFailureIsNamedByItsStatus(status: HTTPResponse.Status, category: LioFailureDiagnosis.Category,
                                                  code: Int) async throws {
        let fixture = try ChatContinuityFixture()
        let (library, position, selected, original) = try await selectedUncertainFirstSend(fixture)
        await fixture.transport.failLookups(status: status)
        await #expect(throws: MessageHTTPFailure.exchangeUnknown) { _ = try await library.restore?() }
        let diagnosis = try #require(library.diagnose?(MessageHTTPFailure.exchangeUnknown))
        #expect(diagnosis == LioFailureDiagnosis(category: category, stage: .firstSendLookup,
                                                 request: .firstLookup, httpStatus: code,
                                                 serverReference: ChatContinuityTransport.trace))
        #expect(fixture.notes.entries.map(\.category) == [category])
        #expect(fixture.notes.entries.first?.reference == ChatContinuityTransport.trace)
        #expect(fixture.notes.entries.first?.stage == .firstSendLookup && fixture.notes.entries.first?.httpStatus == code)
        #expect(await fixture.transport.lookups == 1)
        try await expectRetained(fixture, position, selected, original)
    }

    @Test func firstSendLookupWithoutAConnectionIsANetworkProblem() async throws {
        let fixture = try ChatContinuityFixture()
        let (library, position, selected, original) = try await selectedUncertainFirstSend(fixture)
        await fixture.transport.dropLookups()
        var thrown: (any Error)?
        do { _ = try await library.restore?() } catch { thrown = error }
        let error = try #require(thrown as? URLError)
        #expect(error.code == .notConnectedToInternet)
        let diagnosis = try #require(library.diagnose?(error))
        #expect(diagnosis == LioFailureDiagnosis(category: .network, stage: .firstSendLookup,
                                                 request: .firstLookup, httpStatus: nil))
        try await expectRetained(fixture, position, selected, original)
    }

    @Test func unansweredFirstSendLookupStaysUnclear() async throws {
        let fixture = try ChatContinuityFixture()
        let (library, position, selected, original) = try await selectedUncertainFirstSend(fixture)
        await fixture.transport.holdLookup(true)
        await #expect(throws: MessageHTTPFailure.exchangeUnknown) { _ = try await library.restore?() }
        let diagnosis = try #require(library.diagnose?(MessageHTTPFailure.exchangeUnknown))
        #expect(diagnosis == LioFailureDiagnosis(category: .unclear, stage: .firstSendLookup,
                                                 request: .firstLookup, httpStatus: 200,
                                                 serverReference: ChatContinuityTransport.trace))
        // The lookup proved nothing either way; the original action stays for its own later lookup.
        try await expectRetained(fixture, position, selected, original, phase: .notObserved)
    }

    @Test func restorationNotesKeepTheOriginalStageAndSafeFailureCause() async throws {
        let fixture = try ChatContinuityFixture()
        let (_, position, _, _) = try await selectedUncertainFirstSend(fixture)
        let transferred = LioChatContinuity()
        transferred.inherit(position)
        let signedOut = try fixture.library(continuity: transferred, signedIn: false)
        await #expect(throws: MessageHTTPFailure.credentialsUnavailable) { _ = try await signedOut.restore?() }
        let text = fixture.notes.text(.english)
        #expect(text.contains("origin=firstSendLookup"))
        #expect(text.contains("cause=unavailableCredentials"))
        #expect(await fixture.transport.posts == 1)
        #expect(await fixture.transport.lookups == 0)
    }

    @Test func historyFailureHasItsOwnSafeProblemNote() async throws {
        let fixture = try ChatContinuityFixture()
        let (_, position, _, _) = try await selectedUncertainFirstSend(fixture)
        let signedOut = try fixture.library(continuity: position, signedIn: false)
        await #expect(throws: MessageHTTPFailure.credentialsUnavailable) { _ = try await signedOut.history() }
        let text = fixture.notes.text(.english)
        #expect(text.contains("origin=history") && text.contains("cause=unavailableCredentials"))
        #expect(await fixture.transport.posts == 1)
        #expect(await fixture.transport.lookups == 0)
    }

    @Test func unavailableSignInIsASessionCheckWithoutAnyRequest() async throws {
        let fixture = try ChatContinuityFixture()
        let (_, position, selected, original) = try await selectedUncertainFirstSend(fixture)
        let transferred = LioChatContinuity()
        transferred.inherit(position)
        let signedOut = try fixture.library(continuity: transferred, signedIn: false)
        await #expect(throws: MessageHTTPFailure.credentialsUnavailable) { _ = try await signedOut.restore?() }
        let diagnosis = try #require(signedOut.diagnose?(MessageHTTPFailure.credentialsUnavailable))
        #expect(diagnosis.stage == .sessionCheck && diagnosis.category == .unclear && diagnosis.httpStatus == nil)
        #expect(await fixture.transport.lookups == 0)
        try await expectRetained(fixture, transferred, selected, original)
    }

    @Test func damagedLocalRecordIsNotReportedAsANetworkProblem() async throws {
        let fixture = try ChatContinuityFixture()
        let library = try fixture.library()
        let selected = library.newChat()
        let position = try #require(library.continuity)
        let messageID = UUID().uuidString
        let unreadable = Data(#"{"version":"synthetic-unrecognized"}"#.utf8)
        try fixture.recovery.stage(messageID: messageID, originalUTF8: unreadable, lease: fixture.lease)
        position.selectedID = selected.id
        position.draft = "A synthetic unsent draft"
        position.firstQuestions[selected.id] = LioQuestion(messageID: messageID, text: "A synthetic question", language: .english)
        await #expect(throws: RecoveryError.invalidSnapshot) { _ = try await library.restore?() }
        let diagnosis = try #require(library.diagnose?(RecoveryError.invalidSnapshot))
        #expect(diagnosis == LioFailureDiagnosis(category: .localRecord, stage: .localRecord, request: nil, httpStatus: nil))
        #expect(fixture.notes.entries.first?.category == .localRecord)
        // Nothing is cleared to make the error go away.
        #expect(try fixture.recovery.action(messageID: messageID, lease: fixture.lease)?.originalUTF8 == unreadable)
        #expect(position.selectedID == selected.id && position.draft == "A synthetic unsent draft")
        #expect(position.firstQuestions[selected.id]?.messageID == messageID)
        #expect(await fixture.transport.lookups == 0)
        #expect(await fixture.transport.posts == 0)
    }

    @Test func missingSelectedChatIsUnclearAndNeverStartsABlankChat() async throws {
        let fixture = try ChatContinuityFixture()
        let library = try fixture.library()
        let position = try #require(library.continuity)
        position.selectedID = Data("synthetic-missing-chat".utf8)
        position.draft = "A synthetic unsent draft"
        await #expect(throws: MessageHTTPFailure.exchangeUnknown) { _ = try await library.restore?() }
        let diagnosis = try #require(library.diagnose?(MessageHTTPFailure.exchangeUnknown))
        #expect(diagnosis == LioFailureDiagnosis(category: .unclear, stage: .selectedChat, request: nil, httpStatus: nil))
        #expect(position.selectedID == Data("synthetic-missing-chat".utf8) && position.draft == "A synthetic unsent draft")
        #expect(position.blankIDs.isEmpty)
        #expect(await fixture.transport.posts == 0)
        #expect(await fixture.transport.lookups == 0)
    }

    @Test func timelineReadFailureIsNotedAsItsOwnStage() async throws {
        let fixture = try ChatContinuityFixture()
        let library = try fixture.library()
        let accepted = library.newChat()
        let first = LioConversation(service: accepted.service)
        first.send("A synthetic saved question", language: .english)
        await first.receive(try #require(first.pending))
        let position = try #require(library.continuity)
        position.selectedID = accepted.id
        let restored = try #require(try await library.restore?())
        #expect(fixture.notes.entries.isEmpty)
        await fixture.transport.failTimeline(status: .internalServerError)
        let model = LioConversation(service: restored.service)
        // The read keeps its existing retry window; stop once the first failure is noted.
        let refresh = Task { await model.refreshTimeline() }
        for _ in 0..<300 where fixture.notes.entries.isEmpty { try await Task.sleep(for: .milliseconds(10)) }
        refresh.cancel()
        await refresh.value
        #expect(model.turns.isEmpty)
        #expect(await fixture.transport.timelineReads >= 1)
        let note = try #require(fixture.notes.entries.first)
        #expect(note.stage == .timeline && note.category == .service && note.httpStatus == 500 && note.request == "timeline")
        #expect(await fixture.transport.posts == 1)
    }
}

@MainActor private struct ChatContinuityFixture {
    let transport = ChatContinuityTransport()
    let storage = ChatContinuityStorage()
    let recovery: MessageRecovery
    let notes = LioDiagnosticLog(defaults: UserDefaults(suiteName: "synthetic-notes-" + UUID().uuidString)!, build: "45")
    let scope: StorageScope
    let lease: Lease

    init(account: String = "continuity") throws {
        recovery = MessageRecovery(storage: storage)
        scope = try StorageScope(environment: "synthetic", account: account)
        lease = try recovery.activate(scope)
    }

    func client(signedIn: Bool = true) throws -> LioTimelineHTTP {
        let endpoint = try MessageEndpoint(url: URL(string: "https://synthetic.invalid")!,
            maximumRequestBytes: 16_384, maximumResponseBytes: 65_536)
        let transport = try NoRedirectTransport(interceptedTransport: transport, messageEndpoint: endpoint,
                                               validateMessage: {}, lio: true)
        return LioTimelineHTTP(scope: scope, lease: lease, credentials: ChatContinuityCredentials(signedIn: signedIn),
                               transport: transport, firstChatRecovery: recovery)
    }

    func library(continuity: LioChatContinuity? = nil, signedIn: Bool = true) throws -> LioChatLibrary {
        let client = try client(signedIn: signedIn)
        return .signed(client: client, defaultService: .signedTimeline(client), language: { .english },
            continuity: continuity, notes: notes) { id in
            LioTripHistoryClient(timeline: client, recovery: recovery, scope: scope, lease: lease, conversationID: id)
        }
    }
}

@MainActor private final class ChatContinuityStorage: SecureMessageStorage {
    private var snapshot: Snapshot?
    func load(scope: StorageScope) throws -> Snapshot? { snapshot }
    func save(_ snapshot: Snapshot, scope: StorageScope) throws { self.snapshot = snapshot }
}

@MainActor private final class ChatContinuityCredentials: MessageCredentialsProvider {
    let signedIn: Bool
    init(signedIn: Bool = true) { self.signedIn = signedIn }
    func bearer(for scope: StorageScope, lease: Lease) async throws -> String? { signedIn ? "SYNTHETIC" : nil }
}

private actor ChatContinuityTransport: ClientTransport {
    static let trace = "6F9619FF-8B86-D011-B42D-00C04FC964FF"
    private let id = "lio-dialogue-0123456789abcdef0123456789abcdef"
    private var original: LioTimelineWire.Send?
    private var originalDigest: String?
    private var loseReceipt = false
    private var lookupHeld = false
    private var lookupFailure: HTTPResponse.Status?
    private var lookupOffline = false
    private var timelineFailure: HTTPResponse.Status?
    private(set) var posts = 0
    private(set) var lookups = 0
    private(set) var timelineReads = 0
    private(set) var lastPost: Data?
    private var hasOriginal = false
    func includeOriginal() { hasOriginal = true }
    private var arrival: AsyncStream<Void>.Continuation?
    private var held: CheckedContinuation<Void, Never>?

    func pauseNextRead() -> AsyncStream<Void> {
        let pair = AsyncStream<Void>.makeStream()
        arrival = pair.continuation
        return pair.stream
    }

    func releaseRead() {
        held?.resume()
        held = nil
    }
    func loseNextReceipt() { loseReceipt = true }
    func holdLookup(_ held: Bool) { lookupHeld = held }
    func failLookups(_ value: Bool) { lookupFailure = value ? .serviceUnavailable : nil }
    func failLookups(status: HTTPResponse.Status) { lookupFailure = status }
    func dropLookups() { lookupOffline = true }
    func failTimeline(status: HTTPResponse.Status?) { timelineFailure = status }

    func send(_ request: HTTPRequest, body: HTTPBody?, baseURL: URL, operationID: String) async throws -> (HTTPResponse, HTTPBody?) {
        let route = try #require(URLComponents(string: request.path ?? ""))
        switch (request.method, route.path) {
        case (.post, "/v2/lio/messages"):
            posts += 1
            let body = try #require(body)
            let bytes = try await Data(collecting: body, upTo: 16_384)
            lastPost = bytes
            originalDigest = SHA256.hash(data: bytes).map { String(format: "%02x", $0) }.joined()
            let fields = try #require(JSONSerialization.jsonObject(with: bytes) as? [String: Any])
            original = try LioTimelineWire.Send(messageID: #require(fields["message_id"] as? String),
                text: #require(fields["text"] as? String), locale: .english, destination: .newChat)
            if loseReceipt { throw URLError(.networkConnectionLost) }
            return try reply(["version": "LIO-message-receipt.2", "message_id": #require(original?.messageID), "conversation_id": id])
        case (.get, "/v2/lio/messages"):
            lookups += 1
            if lookupOffline { throw URLError(.notConnectedToInternet) }
            if let lookupFailure { return try reply(["failure": "unavailable"], status: lookupFailure) }
            let original = try #require(original)
            #expect(route.queryItems?.contains(.init(name: "message_id", value: original.messageID)) == true)
            let digest = try #require(originalDigest)
            #expect(route.queryItems?.contains(.init(name: "input_sha256", value: digest)) == true)
            if lookupHeld { return try reply(["version": "LIO-message-lookup.2", "receipt": NSNull()]) }
            return try reply(["version": "LIO-message-lookup.2", "receipt": ["version": "LIO-message-receipt.2", "message_id": original.messageID, "conversation_id": id]])
        case (.get, "/v1/lio/timeline"):
            if hasOriginal {
                return try reply(["version": "LIO-timeline.1", "conversation_id": id, "next_before": NSNull(),
                                  "messages": [["message_id": "old", "text": "Original question", "answer": "Answer",
                                                "status": "completed", "sources": []]]])
            }
            return try reply(["version": "LIO-timeline.1", "conversation_id": NSNull(),
                              "messages": [], "next_before": NSNull()])
        case (.get, "/v2/lio/timeline"):
            timelineReads += 1
            if let arrival {
                self.arrival = nil
                await withCheckedContinuation { continuation in
                    held = continuation
                    arrival.yield()
                    arrival.finish()
                }
            }
            if let timelineFailure { return try reply(["failure": "unavailable"], status: timelineFailure) }
            let original = try #require(original)
            return try reply(["version": "LIO-timeline.2", "conversation_id": id, "next_before": NSNull(),
                "messages": [["message_id": original.messageID, "text": "A synthetic question", "answer": "A synthetic answer", "status": "completed", "sources": []]]])
        default: throw MessageHTTPFailure.invalidConfiguration
        }
    }

    private func reply(_ fields: [String: Any], status: HTTPResponse.Status = .ok) throws -> (HTTPResponse, HTTPBody?) {
        var response = HTTPResponse(status: status)
        response.headerFields[.contentType] = "application/json"
        response.headerFields[HTTPField.Name("X-Request-ID")!] = Self.trace
        return (response, HTTPBody(try JSONSerialization.data(withJSONObject: fields)))
    }

}

@MainActor struct LioChatArchiveTests {
    private let savedID = "lio-dialogue-0123456789abcdef0123456789abcdef"
    private let session = LioSessionAvailability(revision: UUID(), available: true)

    private func seed(_ fixture: ChatContinuityFixture) async throws {
        _ = try await fixture.client().submit(.init(messageID: UUID().uuidString, text: "Synthetic chat",
                                                    locale: .english, destination: .newChat))
    }

    private func archive(_ library: LioChatLibrary) throws -> LioChatArchive {
        let reader = library.archive(session: session, bound: session.revision,
                                     active: library.continuity?.selectedID ?? library.currentID, isCurrent: { true })
        return try #require(reader)
    }

    @Test func onlyConfirmedChatsNoLookupNoDraftWriteAcrossTabsAndRestart() async throws {
        let fixture = try ChatContinuityFixture()
        try await seed(fixture)
        let pending = try LioTimelineWire.Send(messageID: "pending", text: "Should stay uncertain",
                                               locale: .english, destination: .newChat)
        await fixture.transport.loseNextReceipt()
        await #expect(throws: URLError.self) { _ = try await fixture.client().submit(pending) }
        let position = LioChatContinuity()
        position.updateDraft("  keep \n", for: Data("lio-original".utf8))
        position.drafts[Data(savedID.utf8)] = "other"
        let old = Data("local-blank".utf8)
        position.blankIDs.insert(old)
        position.firstQuestions[old] = .init(messageID: "pending", text: "Should stay uncertain", language: .english)
        let cold = LioChatContinuity()
        try cold.restorePosition(position.encodedPosition())
        let router = LioRouter(tab: .chat, toolsShown: true)
        for current in [position, cold] {
            let library = try fixture.library(continuity: current)
            let restored = try await library.restoreForHome()
            #expect(restored == nil)
            current.bindPositionWriter { _ in Issue.record("Archive wrote the position") }
            let access = library.archive(session: session, bound: session.revision, active: library.currentID) {
                router.tab == .chat
            }
            let reader = try #require(access)
            let entries = try reader.entries()
            #expect(entries.count == 1)
            let entry = try #require(entries.first)
            #expect(entry.title == "Synthetic chat")
            let page = try await reader.read(entry)
            #expect(page.rows.map(\.answer) == ["A synthetic answer"])
            for tab in [LioTab.trips, .tools, .me] {
                router.tab = tab
                #expect(!reader.isCurrent())
                await #expect(throws: MessageHTTPFailure.credentialsUnavailable) { _ = try await reader.read(entry) }
            }
            router.tab = .chat
            #expect(try reader.entries().first?.id == entry.id)
            #expect(current.selectedID == nil && current.draft == "  keep \n")
            #expect(current.drafts[Data(savedID.utf8)] == "other")
            #expect(current.firstQuestions[old]?.messageID == "pending")
            #expect(current.blankIDs == [old])
        }
        #expect(await fixture.transport.posts == 2)
        #expect(await fixture.transport.lookups == 0)
        #expect(await fixture.transport.timelineReads == 2)
        #expect(try fixture.recovery.action(messageID: "pending", lease: fixture.lease)?.phase == .queryRequired)
    }

    @Test func emptyDeniedAndRetiredAreDifferent() async throws {
        let fixture = try ChatContinuityFixture()
        let library = try fixture.library()
        let reader = try archive(library)
        #expect(try reader.entries().isEmpty)
        #expect(library.archive(session: session, bound: UUID(), active: library.currentID, isCurrent: { true }) == nil)
        #expect(library.archive(session: session, bound: session.revision, active: library.currentID, isCurrent: { false }) == nil)
        #expect(library.archive(session: nil, bound: nil, active: library.currentID, isCurrent: { true }) == nil)
        fixture.recovery.invalidate()
        #expect(throws: (any Error).self) { try reader.entries() }
        #expect(await fixture.transport.timelineReads == 0)
    }

    @Test func confirmedLocalAliasNotListedAndOriginalPagesStayPinned() async throws {
        let fixture = try ChatContinuityFixture()
        try await seed(fixture)
        let position = LioChatContinuity()
        position.localIDs[Data(savedID.utf8)] = "local"
        position.selectedID = Data("local".utf8)
        position.updateDraft("keep this", for: position.selectedID)
        let library = try fixture.library(continuity: position)
        let chat = try await library.restoreForHome()
        #expect(chat?.id == position.selectedID)
        let entries = try archive(library).entries()
        #expect(entries.count == 1 && entries.first?.original == true)
        let transport = ArchiveTransport()
        let reader = try makeReader(fixture, transport: transport, position: position)
        let original = try #require(reader.entries().first)
        let page = try await reader.read(original)
        #expect(page.hasEarlier && page.rows.first?.answer == nil)
        let older = try await reader.read(original, earlierThan: page)
        #expect(!older.hasEarlier)
        #expect(older.rows.map(\.question) == ["earlier", "later"])
        #expect(position.draft == "keep this" && position.selectedID == chat?.id)
        #expect(await transport.reads == 2)
    }

    private func blank(_ fixture: ChatContinuityFixture) throws -> LioChatLibrary {
        let position = LioChatContinuity()
        let blank = Data("legacy-blank".utf8)
        position.blankIDs.insert(blank)
        position.selectedID = blank
        position.updateDraft("  Never send this draft\n", for: blank)
        let cold = LioChatContinuity()
        try cold.restorePosition(position.encodedPosition())
        return try fixture.library(continuity: cold)
    }

    private func recovery(_ library: LioChatLibrary) throws -> LioBlankRecovery {
        let prompt = library.blankRecovery(session: session, bound: session.revision,
                                           active: library.continuity?.selectedID, isCurrent: { true })
        return try #require(prompt)
    }

    @Test func coldBlankRequiresConfirmationAndANewExplicitSend() async throws {
        let fixture = try ChatContinuityFixture()
        try await seed(fixture)
        let initial = try blank(fixture)
        let original = try #require(initial.continuity)
        let blankID = try #require(original.selectedID)
        let local = Data("local-existing".utf8)
        original.localIDs[Data(savedID.utf8)] = "local-existing"
        original.drafts[local] = "Own draft"
        let cold = LioChatContinuity()
        try cold.restorePosition(original.encodedPosition())
        var writes = [Data]()
        cold.bindPositionWriter { writes.append($0) }
        let library = try fixture.library(continuity: cold)
        let restored = try await library.restoreForHome()
        #expect(restored?.id == blankID)
        let before = writes.count
        let prompt = try recovery(library)
        let choice = try #require(try prompt.choices().first { !$0.original })
        let review = try #require(try await prompt.review(choice))
        #expect(cold.selectedID == blankID && cold.draft == original.draft && writes.count == before)
        #expect(await fixture.transport.posts == 1)
        let resumed = try prompt.confirm(review, session: session, currentDraft: cold.draft)
        #expect(resumed.id == local && cold.selectedID == local && cold.draft == "Own draft")
        #expect(cold.blankIDs == [blankID] && cold.drafts[blankID] == original.draft)
        #expect(writes.count == before + 1)
        #expect(throws: (any Error).self) { try prompt.confirm(review, session: session, currentDraft: cold.draft) }
        #expect(library.blankRecovery(session: session, bound: session.revision, active: local, isCurrent: { true }) == nil)
        let reopened = LioChatContinuity()
        try reopened.restorePosition(try #require(writes.last))
        let next = try fixture.library(continuity: reopened)
        let nextChat = try await next.restoreForHome()
        #expect(nextChat?.id == local && reopened.draft == "Own draft")
        let drafts = try archive(next).unsentDrafts()
        #expect(drafts.count == 1 && drafts.first?.id == blankID && drafts.first?.text == original.draft)
        #expect(await fixture.transport.posts == 1)
        #expect(await fixture.transport.lookups == 0)

        let model = LioConversation(service: resumed.service)
        await model.refreshTimeline()
        #expect(model.turns.last?.answer == "A synthetic answer")
        #expect(model.send("My new question", language: .english))
        await model.receive(try #require(model.pending))
        #expect(await fixture.transport.posts == 2)
        let sent = try #require(await fixture.transport.lastPost)
        let fields = try #require(JSONSerialization.jsonObject(with: sent) as? [String: Any])
        #expect(fields["conversation_id"] as? String == savedID)
        #expect(fields["new_conversation"] == nil)
        #expect(fields["text"] as? String == "My new question")
        #expect(cold.drafts[blankID] == original.draft)
    }

    @Test func cancellationAndLateReadCannotChangeTheBlankOrReuseAReview() async throws {
        let fixture = try ChatContinuityFixture()
        try await seed(fixture)
        let library = try blank(fixture)
        let position = try #require(library.continuity)
        let prompt = try recovery(library)
        let choice = try #require(try prompt.choices().first { !$0.original })
        let started = await fixture.transport.pauseNextRead()
        let late = Task { try await prompt.review(choice) }
        for await _ in started { break }
        prompt.cancel()
        await fixture.transport.releaseRead()
        await #expect(throws: CancellationError.self) { _ = try await late.value }
        let again = try recovery(library)
        let entry = try #require(try again.choices().first { !$0.original })
        let review = try #require(try await again.review(entry))
        again.cancel()
        #expect(throws: (any Error).self) { try again.confirm(review, session: session, currentDraft: position.draft) }
        #expect(library.selectedBlank && position.draft == "  Never send this draft\n")
        #expect(await fixture.transport.posts == 1)
    }

    @Test func anotherAccountOrLostSessionCannotUseAConfirmedTarget() async throws {
        let a = try ChatContinuityFixture(), b = try ChatContinuityFixture(account: "another")
        try await seed(a)
        try await seed(b)
        let old = try blank(a), other = try blank(b)
        let prompt = try recovery(old), foreign = try recovery(other)
        let entry = try #require(try prompt.choices().first { !$0.original })
        let review = try #require(try await prompt.review(entry))
        let draft = try #require(old.continuity?.draft)
        await #expect(throws: (any Error).self) { _ = try await foreign.review(entry) }
        #expect(throws: (any Error).self) { try foreign.confirm(review, session: session, currentDraft: draft) }
        #expect(throws: (any Error).self) {
            try prompt.confirm(review, session: .init(revision: UUID(), available: true), currentDraft: draft)
        }
        a.recovery.invalidate()
        #expect(throws: (any Error).self) { try prompt.confirm(review, session: session, currentDraft: draft) }
        #expect(old.selectedBlank && other.selectedBlank)
        #expect(await b.transport.timelineReads == 0)
    }

    @Test func failedPositionSaveNeverAttachesTheSenderOrMovesTheDraft() async throws {
        let fixture = try ChatContinuityFixture()
        try await seed(fixture)
        let library = try blank(fixture)
        let position = try #require(library.continuity)
        let source = position.selectedID
        let draft = position.draft
        let prompt = try recovery(library)
        let entry = try #require(try prompt.choices().first { !$0.original })
        let review = try #require(try await prompt.review(entry))
        position.bindPositionWriter { _ in throw RecoveryError.inactive }
        #expect(throws: RecoveryError.inactive) {
            try prompt.confirm(review, session: session, currentDraft: draft)
        }
        #expect(position.positionIssue != nil && library.selectedBlank)
        #expect(position.selectedID == source && position.draft == draft)
        #expect(position.drafts[entry.id] == nil)
        #expect(await fixture.transport.posts == 1)
    }

    @Test func emptyOriginalCannotBeUsedToCreateAChat() async throws {
        let fixture = try ChatContinuityFixture()
        let library = try blank(fixture)
        let prompt = try recovery(library)
        let entries = try prompt.choices()
        #expect(entries.count == 1)
        let original = try #require(entries.first)
        #expect(original.original)
        let review = try await prompt.review(original)
        #expect(review == nil)
        #expect(library.selectedBlank && library.continuity?.draft == "  Never send this draft\n")
        #expect(await fixture.transport.posts == 0)
    }

    @Test func originalRequiresANonemptyReadAndKeepsItsOwnDraft() async throws {
        let fixture = try ChatContinuityFixture()
        let library = try blank(fixture)
        let position = try #require(library.continuity)
        let old = try #require(position.selectedID)
        position.drafts[library.currentID] = "Original draft"
        let prompt = try recovery(library)
        let choice = try #require(try prompt.choices().first)
        await fixture.transport.includeOriginal()
        let review = try #require(try await prompt.review(choice))
        #expect(review.question == "Original question")
        let chat = try prompt.confirm(review, session: session, currentDraft: position.draft)
        #expect(chat.id == library.currentID && position.draft == "Original draft")
        #expect(position.drafts[old] == "  Never send this draft\n")
        #expect(await fixture.transport.posts == 0)
        let model = LioConversation(service: chat.service)
        #expect(model.send("Continue", language: .english))
        await model.receive(try #require(model.pending))
        let sent = try #require(await fixture.transport.lastPost)
        let fields = try #require(JSONSerialization.jsonObject(with: sent) as? [String: Any])
        #expect(fields["conversation_id"] as? String == savedID && fields["new_conversation"] == nil)
    }

    @Test func changingSelectionInvalidatesBothTheReviewAndTheEarlierRead() async throws {
        let fixture = try ChatContinuityFixture()
        try await seed(fixture)
        let library = try blank(fixture)
        let prompt = try recovery(library)
        let choices = try prompt.choices()
        let saved = try #require(choices.first { !$0.original })
        let original = try #require(choices.first { $0.original })
        let arrival = await fixture.transport.pauseNextRead()
        let first = Task { try await prompt.review(saved) }
        for await _ in arrival { break }
        let empty = try await prompt.review(original)
        #expect(empty == nil)
        await fixture.transport.releaseRead()
        await #expect(throws: CancellationError.self) { _ = try await first.value }
        let confirmed = try #require(try await prompt.review(saved))
        prompt.revokeReview()
        let draft = try #require(library.continuity?.draft)
        #expect(throws: (any Error).self) { try prompt.confirm(confirmed, session: session, currentDraft: draft) }
        #expect(library.selectedBlank && library.continuity?.draft == draft)
        #expect(await fixture.transport.posts == 1)
    }

    @Test func cleanFirstLaunchDoesNotEnterBlankRecovery() throws {
        let fixture = try ChatContinuityFixture()
        let library = try fixture.library()
        #expect(!library.selectedBlank)
        #expect(library.blankRecovery(session: session, bound: session.revision, active: library.currentID,
                                      isCurrent: { true }) == nil)
        #expect(library.continuity?.selectedID == nil)
    }

    @Test func unresolvedFirstSendBlocksDepartureEvenWhenLocalPositionIsOlder() async throws {
        let fixture = try ChatContinuityFixture()
        try await seed(fixture)
        let library = try blank(fixture)
        let position = try #require(library.continuity)
        let selected = try #require(position.selectedID)
        let prompt = try recovery(library)
        let entry = try #require(try prompt.choices().first { !$0.original })
        let review = try #require(try await prompt.review(entry))
        let send = try LioTimelineWire.Send(messageID: UUID().uuidString, text: "Unknown first",
                                             locale: .english, destination: .newChat)
        try fixture.recovery.stage(messageID: send.messageID, originalUTF8: send.originalUTF8, lease: fixture.lease)
        #expect(throws: RecoveryError.queryOnly) { try prompt.choices() }
        let op = try fixture.recovery.beginSubmission(messageID: send.messageID, lease: fixture.lease)
        #expect(throws: RecoveryError.queryOnly) { try prompt.choices() }
        try fixture.recovery.observeUnknown(op.operation)
        #expect(throws: RecoveryError.queryOnly) {
            try prompt.confirm(review, session: session, currentDraft: position.draft)
        }
        position.firstQuestions[selected] = LioQuestion(messageID: send.messageID, text: "Unknown first", language: .english)
        #expect(library.blankRecovery(session: session, bound: session.revision, active: selected, isCurrent: { true }) == nil)
        #expect(try fixture.recovery.action(messageID: send.messageID, lease: fixture.lease)?.phase == .queryRequired)
        #expect(await fixture.transport.lookups == 0)
        #expect(await fixture.transport.posts == 1)
        #expect(position.selectedID == selected)
    }

    @Test func blankDraftNeverCreatesAConversation() async throws {
        let fixture = try ChatContinuityFixture()
        let library = try fixture.library()
        let position = try #require(library.continuity)
        let old = Data("legacy-blank".utf8)
        position.blankIDs.insert(old)
        position.selectedID = old
        position.updateDraft("unsent", for: old)
        let home = try #require(try await library.restoreForHome())
        #expect(library.selectedBlank && home.id == old)
        for await event in home.service.events(.init(messageID: "blocked", text: "test", language: .english)) {
            guard case .failed(.unavailable) = event else { Issue.record("Active sender on an old blank"); break }
        }
        #expect(position.selectedID == old && position.draft == "unsent")
        #expect(await fixture.transport.posts == 0)
    }

    @Test func foreignEntryAndWrongResponseNeverDisplay() async throws {
        let a = try ChatContinuityFixture(), b = try ChatContinuityFixture(account: "another")
        try await seed(a)
        try await seed(b)
        let reader = try archive(a.library())
        let entry = try #require(reader.entries().first)
        let other = try b.library()
        let revision = UUID()
        let otherReader = other.archive(session: .init(revision: revision, available: true),
                                        bound: revision, active: other.currentID, isCurrent: { true })
        let foreign = try #require(otherReader)
        await #expect(throws: MessageHTTPFailure.credentialsUnavailable) { _ = try await foreign.read(entry) }
        #expect(await b.transport.timelineReads == 0)
        let transport = ArchiveTransport()
        let mismatch = try makeReader(a, transport: transport, position: .init())
        let local = try #require(mismatch.entries().first)
        await #expect(throws: MessageHTTPFailure.invalidResponse) { _ = try await mismatch.read(local) }
        await a.transport.failTimeline(status: .serviceUnavailable)
        await #expect(throws: MessageHTTPFailure.invalidResponse) { _ = try await reader.read(entry) }
        #expect(await a.transport.posts == 1)
        #expect(await b.transport.posts == 1)
    }

    @Test func originalMayBeEmptyAndCannotBeReadAfterScopeChange() async throws {
        let fixture = try ChatContinuityFixture()
        try await seed(fixture)
        let position = LioChatContinuity()
        position.selectedID = Data(savedID.utf8)
        let transport = ArchiveTransport(empty: true)
        let reader = try makeReader(fixture, transport: transport, position: position)
        let entry = try #require(reader.entries().first)
        let page = try await reader.read(entry)
        #expect(page.rows.isEmpty && !page.hasEarlier)
        position.selectedID = nil
        #expect(!reader.isCurrent())
        await #expect(throws: MessageHTTPFailure.credentialsUnavailable) { _ = try await reader.read(entry) }
        #expect(await transport.reads == 1)
    }

    @Test func sessionEndsDuringRead() async throws {
        let fixture = try ChatContinuityFixture()
        try await seed(fixture)
        let transport = ArchiveTransport(retire: { fixture.recovery.invalidate() })
        let position = LioChatContinuity()
        position.selectedID = Data(savedID.utf8)
        let reader = try makeReader(fixture, transport: transport, position: position)
        let entry = try #require(reader.entries().first)
        await #expect(throws: (any Error).self) { _ = try await reader.read(entry) }
        #expect(await transport.reads == 1)
    }

    private func makeReader(_ fixture: ChatContinuityFixture, transport: ArchiveTransport,
                            position: LioChatContinuity) throws -> LioChatArchive {
        let endpoint = try MessageEndpoint(url: URL(string: "https://synthetic.invalid")!,
                                           maximumRequestBytes: 16_384, maximumResponseBytes: 65_536)
        let route = try NoRedirectTransport(interceptedTransport: transport, messageEndpoint: endpoint,
                                            validateMessage: {}, lio: true)
        let client = LioTimelineHTTP(scope: fixture.scope, lease: fixture.lease, credentials: ChatContinuityCredentials(),
                                     transport: route, firstChatRecovery: fixture.recovery)
        let original = Data("lio-original".utf8)
        return LioChatArchive(client: client, position: position, original: original,
                              active: position.selectedID ?? original, revision: session.revision, isCurrent: { true })
    }
}

private actor ArchiveTransport: ClientTransport {
    let retire: @MainActor @Sendable () -> Void
    private(set) var reads = 0

    let empty: Bool
    init(empty: Bool = false, retire: @escaping @MainActor @Sendable () -> Void = {}) {
        self.empty = empty
        self.retire = retire
    }

    func send(_ request: HTTPRequest, body: HTTPBody?, baseURL: URL, operationID: String) async throws -> (HTTPResponse, HTTPBody?) {
        let route = try #require(URLComponents(string: request.path ?? ""))
        guard request.method == .get, ["/v1/lio/timeline", "/v2/lio/timeline"].contains(route.path) else {
            Issue.record("Unexpected archive operation")
            throw MessageHTTPFailure.invalidConfiguration
        }
        reads += 1
        let id = "lio-dialogue-cccccccccccccccccccccccccccccccc"
        let first = reads == 1
        let version = route.path.contains("v1") ? 1 : 2
        if version == 1 {
            if first { #expect(route.queryItems?.isEmpty != false) }
            else {
                #expect(route.queryItems?.contains(.init(name: "conversation_id", value: id)) == true)
                #expect(route.queryItems?.contains(.init(name: "before", value: "second")) == true)
            }
        }
        await retire()
        let fields: [String: Any] = empty ? [
            "version": "LIO-timeline.1", "conversation_id": NSNull(), "next_before": NSNull(), "messages": []
        ] : [
            "version": "LIO-timeline.\(version)", "conversation_id": id,
            "next_before": first ? "second" as Any : NSNull(),
            "messages": [["message_id": first ? "second" : "first", "text": first ? "later" : "earlier",
                          "answer": first ? "message_id" : "OK", "status": "completed", "sources": []] as [String: Any]]
        ]
        var response = HTTPResponse(status: .ok)
        response.headerFields[.contentType] = "application/json"
        return (response, HTTPBody(try JSONSerialization.data(withJSONObject: fields)))
    }
}
