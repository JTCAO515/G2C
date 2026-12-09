import CJTripClient
import Foundation
import Testing
@testable import CJLioUser

/// #2644 P4-g: `LioJourneyClient` and `LioJourneyStore` against a scripted server (contracts/journey/V1.md).
@MainActor struct LioJourneyStoreTests {
    private static let origin = URL(string: "https://api-beta.go2china.space")!
    private static let hash = String(repeating: "a", count: 64)

    /// Answers requests from a script, in order, and records what was sent.
    @MainActor final class Server {
        enum Reply { case status(Int, String), json(String), offline }
        var script: [Reply] = []
        var sent: [URLRequest] = []
        var bodies: [String] { sent.map { String(decoding: $0.httpBody ?? Data(), as: UTF8.self) } }
        var routes: [String] { sent.map { "\($0.httpMethod ?? "") \($0.url!.path)" + ($0.url!.query.map { "?" + $0 } ?? "") } }

        /// Runs once, before the next reply (for example: the account changes while a request is on its way).
        var meanwhile: (@MainActor () async -> Void)?

        func exchange(_ request: URLRequest) async throws -> (Data, URLResponse) {
            sent.append(request)
            if let hook = meanwhile {
                meanwhile = nil
                await hook()
            }
            guard !script.isEmpty else { throw URLError(.notConnectedToInternet) }
            let reply = script.removeFirst()
            let (status, body): (Int, String)
            switch reply {
            case .offline: throw URLError(.timedOut)
            case .json(let text): (status, body) = (200, text)
            case .status(let code, let text): (status, body) = (code, text)
            }
            return (Data(body.utf8), HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!)
        }
    }

    private static let empty = #"{"version":"journey.1","journey":null,"trip":null,"facts":null,"wishes":[],"proposals":[]}"#
    private static func journey(needs: Int = 2) -> String {
        #"{"version":"journey.1","journey":{"journey_id":"j-1","state":"active","origin":"auto","created_at":"2026-12-09T03:00:00Z","last_active_at":"2026-12-09T03:00:00Z"},"trip":null,"facts":{"needs_version":\#(needs),"fields":{}},"wishes":[],"proposals":[]}"#
    }
    private static func result(_ id: String, _ state: String, _ reason: String? = nil) -> String {
        #"{"action_id":"\#(id)","state":"\#(state)","reason":\#(reason.map { "\"\($0)\"" } ?? "null"),"trip":null,"needs_version":null,"diff":[],"summary":""}"#
    }

    private func store(_ server: Server, token: String? = "synthetic-owner", clock: Clock? = nil)
        -> (LioJourneyStore, Box<[Duration]>) {
        let client = LioJourneyClient(baseURL: Self.origin, isCurrent: { true }, bearer: { token }) { try await server.exchange($0) }
        let paused = Box<[Duration]>([])
        let now = clock ?? Clock()
        let store = LioJourneyStore(client: client, pause: { paused.value.append($0) }, now: { now.instant })
        return (store, paused)
    }

    @MainActor final class Box<T> { var value: T; init(_ value: T) { self.value = value } }
    @MainActor final class Clock { var instant = ContinuousClock.now }

    @Test func readsWithTheBearerAndKeepsTheLastGoodReadOnFailure() async throws {
        let server = Server()
        server.script = [.json(Self.journey()), .status(503, #"{"failure":"unavailable"}"#)]
        let (store, _) = store(server)
        #expect(await store.refresh(owner: UUID()))
        let request = try #require(server.sent.first)
        #expect(request.url == Self.origin.appending(path: "v1/journey") && request.httpMethod == "GET")
        #expect(request.value(forHTTPHeaderField: "Authorization") == "Bearer synthetic-owner")
        #expect(store.snapshot?.journey?.journeyID == "j-1")
        #expect(await store.refresh(owner: nil) == false)              // signed out: the account's journey goes
        #expect(store.snapshot == nil)
    }

    @Test func aFailedReadNeverEmptiesThePage() async {
        let server = Server()
        let owner = UUID()
        server.script = [.json(Self.journey()), .status(503, #"{"failure":"unavailable"}"#)]
        let (store, _) = store(server)
        await store.refresh(owner: owner)
        #expect(await store.refresh(owner: owner) == false)
        #expect(store.snapshot?.journey?.journeyID == "j-1" && store.readFailure == .unavailable)
    }

    @Test func noTokenSendsNothing() async {
        let server = Server()
        let (store, _) = store(server, token: nil)
        #expect(await store.refresh(owner: UUID()) == false)
        #expect(server.sent.isEmpty && store.readFailure == .signInRequired)
    }

    @Test func aWriteWithoutAJourneyEnsuresOneFirstAndSendsOctetStream() async throws {
        let server = Server()
        server.script = [.json(Self.empty), .json(Self.journey()), .json(Self.result("app-1", "saved")), .json(Self.journey())]
        let (store, _) = store(server)
        await store.refresh(owner: UUID())
        let outcome = await store.apply([.wishAdd("颐和园")], actionID: "app-1")
        guard case .saved = outcome else { Issue.record("saved expected, got \(outcome)"); return }
        #expect(server.routes == ["GET /v1/journey", "POST /v1/journey/ensure", "POST /v1/journey/ops", "GET /v1/journey"])
        #expect(server.bodies[1] == "{}")
        #expect(server.bodies[2] == #"{"client_action_id":"app-1","expected_version":0,"journey_id":"j-1","ops":[{"op":"wish_add","text":"颐和园"}],"trip_id":null}"#)
        #expect(server.sent[2].value(forHTTPHeaderField: "Content-Type") == "application/octet-stream")
    }

    @Test func factStepsCarryTheSnapshotsNeedsVersion() async {
        let server = Server()
        server.script = [.json(Self.journey(needs: 5)), .json(Self.result("app-2", "saved")), .json(Self.journey(needs: 6))]
        let (store, _) = store(server)
        await store.refresh(owner: UUID())
        _ = await store.apply([.fixedItemRemove("hotel-1")], actionID: "app-2")
        #expect(server.bodies[1].contains(#""expected_needs_version":5"#))
        #expect(store.snapshot?.facts?.needsVersion == 6)
    }

    @Test func noAnswerIsReconciledByTheSameIdNeverResent() async {
        let server = Server()
        server.script = [.json(Self.journey()), .offline, .json(Self.result("app-3", "saved")), .json(Self.journey())]
        let (store, _) = store(server)
        await store.refresh(owner: UUID())
        let outcome = await store.apply([.wishAdd("x")], actionID: "app-3")
        guard case .saved = outcome else { Issue.record("saved expected, got \(outcome)"); return }
        #expect(server.routes == ["GET /v1/journey", "POST /v1/journey/ops", "GET /v1/journey/actions?id=app-3", "GET /v1/journey"])
        #expect(store.unresolved.isEmpty)
    }

    @Test func anUnknownStateStaysUnresolvedUntilTheServerKnowsOrTheWindowPasses() async {
        let server = Server()
        let clock = Clock()
        server.script = [.json(Self.journey()), .json(Self.result("app-4", "unknown")),
                         .status(404, #"{"failure":"unknown_action"}"#)]
        let (store, _) = store(server, clock: clock)
        await store.refresh(owner: UUID())
        #expect(await store.apply([.wishAdd("x")], actionID: "app-4") == .unknown(actionID: "app-4"))
        #expect(store.unresolved == ["app-4"])
        server.script = [.status(404, #"{"failure":"unknown_action"}"#)]   // may still be on its way
        await store.reconcile()
        #expect(store.unresolved == ["app-4"])
        clock.instant += .seconds(121)
        server.script = [.status(404, #"{"failure":"unknown_action"}"#), .json(Self.journey())]
        await store.reconcile()
        #expect(store.unresolved.isEmpty)
        #expect(server.routes.filter { $0.hasPrefix("POST") } == ["POST /v1/journey/ops"])   // never resent
    }

    /// U-4 (#2839): what reconcile() learned is kept by id until taken once, even when the read after it fails, and
    /// is dropped when the account changes.
    @Test func whatReconcileLearnedIsKeptUntilTakenOnce() async throws {
        let server = Server()
        let clock = Clock()
        server.script = [.json(Self.journey()), .json(Self.result("app-5", "unknown")),
                         .status(404, #"{"failure":"unknown_action"}"#),
                         .json(Self.result("app-6", "unknown")), .status(404, #"{"failure":"unknown_action"}"#)]
        let (store, _) = store(server, clock: clock)
        await store.refresh(owner: UUID())
        _ = await store.apply([.wishAdd("x")], actionID: "app-5")
        _ = await store.apply([.wishAdd("y")], actionID: "app-6")
        #expect(store.unresolved == ["app-5", "app-6"])
        // app-5 is found not saved; app-6 is not found after the window; the read after it fails.
        clock.instant += .seconds(121)
        server.script = [.json(Self.result("app-5", "not_saved", "version")), .status(404, #"{"failure":"unknown_action"}"#), .offline]
        await store.reconcile()
        #expect(store.unresolved.isEmpty)
        guard case .result(let result)? = store.takeSettled("app-5") else { Issue.record("app-5 learned"); return }
        #expect(result.state == .notSaved)
        #expect(store.takeSettled("app-5") == nil, "taken once")
        #expect(store.takeSettled("app-6") == .missing)
        // Another account: nothing of the previous one is kept.
        server.script = [.json(Self.journey()), .json(Self.result("app-7", "unknown")),
                         .status(404, #"{"failure":"unknown_action"}"#)]
        _ = await store.apply([.wishAdd("z")], actionID: "app-7")
        server.script = [.json(Self.result("app-7", "saved")), .offline]
        await store.reconcile()
        await store.refresh(owner: UUID())
        #expect(store.takeSettled("app-7") == nil)
    }

    @Test func busyIsSentAgainUnchanged() async {
        let server = Server()
        server.script = [.json(Self.journey()), .status(503, #"{"failure":"busy"}"#),
                         .json(Self.result("app-5", "not_saved", "busy")), .json(Self.result("app-5", "saved")),
                         .json(Self.journey())]
        let (store, paused) = store(server)
        await store.refresh(owner: UUID())
        guard case .saved = await store.apply([.wishAdd("x")], actionID: "app-5") else { Issue.record("saved expected"); return }
        let posts = server.sent.filter { $0.httpMethod == "POST" }
        #expect(posts.count == 3 && Set(posts.map { $0.httpBody }).count == 1)
        #expect(paused.value == [.seconds(5), .seconds(5)])   // Retry-After
    }

    @Test func versionReadsAgainAndLeavesTheRedoToTheCaller() async {
        let server = Server()
        server.script = [.json(Self.journey()), .json(Self.result("app-6", "not_saved", "version")), .json(Self.journey(needs: 3))]
        let (store, _) = store(server)
        await store.refresh(owner: UUID())
        guard case .notSaved(let result) = await store.apply([.wishAdd("x")], actionID: "app-6") else {
            Issue.record("not saved expected"); return
        }
        #expect(result.reason == .version && store.snapshot?.facts?.needsVersion == 3 && store.unresolved.isEmpty)
    }

    @Test func refusedRequestsAreFailuresWithoutReconciling() async {
        for (status, body, failure) in [(400, #"{"failure":"invalid_request"}"#, LioJourneyFailure.invalidRequest),
                                        (413, "", .invalidRequest), (403, #"{"failure":"denied"}"#, .denied),
                                        (401, #"{"failure":"unauthenticated"}"#, .signInRequired)] {
            let server = Server()
            server.script = [.json(Self.journey()), .status(status, body)]
            let (store, _) = store(server)
            await store.refresh(owner: UUID())
            #expect(await store.apply([.wishAdd("x")], actionID: "app-7") == .failed(failure))
            #expect(server.sent.count == 2 && store.unresolved.isEmpty)
        }
    }

    @Test func confirmationMapsDependencyMissing() async {
        let server = Server()
        server.script = [.json(Self.journey()), .status(400, #"{"failure":"dependency_missing"}"#),
                         .json(#"{"confirmation":"jc1.x","expires_at":"2026-12-10T03:00:00Z","diff":[]}"#)]
        let (store, _) = store(server)
        await store.refresh(owner: UUID())
        #expect(await store.confirmation(proposalRef: "p-1", opIDs: [1]) == .failure(.dependencyMissing))
        guard case .success(.issued(let issued)) = await store.confirmation(proposalRef: "p-1", opIDs: nil) else {
            Issue.record("confirmation expected"); return
        }
        #expect(issued.reference == "jc1.x" && issued.expiresAt == "2026-12-10T03:00:00Z")
        #expect(server.bodies[1] == #"{"journey_id":"j-1","op_ids":[1],"proposal_ref":"p-1"}"#)
    }

    @Test func aReplyFromAnotherHostOrAnotherAccountIsDropped() async {
        let server = Server()
        server.script = [.json(Self.journey())]
        var active = true
        let client = LioJourneyClient(baseURL: Self.origin, isCurrent: { active }, bearer: { "t" }) { request in
            active = false
            return try await server.exchange(request)
        }
        await #expect(throws: CancellationError.self) { try await client.read() }
        let foreign = LioJourneyClient(baseURL: Self.origin, isCurrent: { true }, bearer: { "t" }) { request in
            (Data(Self.journey().utf8), HTTPURLResponse(url: URL(string: "https://example.invalid/v1/journey")!,
                                                         statusCode: 200, httpVersion: nil, headerFields: nil)!)
        }
        await #expect(throws: LioJourneyFailure.unavailable) { try await foreign.read() }
    }

    // MARK: - #2829 review r1: the account changes while a request is on its way

    @Test func aChangeStartedForOneAccountIsNeverSentForTheNext() async {
        let server = Server()
        server.script = [.json(Self.empty), .json(Self.journey()), .json(Self.journey())]
        let (store, _) = store(server)
        await store.refresh(owner: UUID())
        server.meanwhile = { await store.refresh(owner: UUID()) }      // B signs in while A's ensure is answered
        #expect(await store.apply([.wishAdd("x")], actionID: "app-A1") == .failed(.accountChanged))
        #expect(!server.routes.contains("POST /v1/journey/ops"))
    }

    @Test func aWriteWithoutAnswerForTheOldAccountIsNotTheNewAccountsToReconcile() async {
        let server = Server()
        server.script = [.json(Self.journey()), .offline]
        let (store, _) = store(server)
        await store.refresh(owner: UUID())
        server.meanwhile = {
            server.script.insert(.json(Self.journey()), at: 0)
            await store.refresh(owner: UUID())
        }
        #expect(await store.apply([.wishAdd("x")], actionID: "app-A2") == .unknown(actionID: "app-A2"))
        #expect(store.unresolved.isEmpty)
        #expect(!server.routes.contains { $0.contains("/v1/journey/actions") })
    }

    @Test func aSavedReplyForTheOldAccountLeavesTheNewSnapshotAlone() async {
        let server = Server()
        server.script = [.json(Self.journey()), .json(Self.result("app-A3", "saved"))]
        let (store, _) = store(server)
        await store.refresh(owner: UUID())
        server.meanwhile = {
            server.script.insert(.json(Self.journey(needs: 9)), at: 0)
            await store.refresh(owner: UUID())
        }
        #expect(await store.apply([.wishAdd("x")], actionID: "app-A3") == .unknown(actionID: "app-A3"))
        #expect(store.snapshot?.facts?.needsVersion == 9 && store.unresolved.isEmpty)
        #expect(server.routes.filter { $0 == "GET /v1/journey" }.count == 2)   // nothing read again for A
    }

    @Test func aLookupThatFailsIsNeverTakenAsNotSaved() async {
        let server = Server()
        let clock = Clock()
        server.script = [.json(Self.journey()), .offline, .offline]
        let (store, _) = store(server, clock: clock)
        await store.refresh(owner: UUID())
        #expect(await store.apply([.wishAdd("x")], actionID: "app-8") == .unknown(actionID: "app-8"))
        clock.instant += .seconds(600)
        server.script = [.status(503, #"{"failure":"unavailable"}"#)]
        await store.reconcile()
        #expect(store.unresolved == ["app-8"])
        // Nor is an unresolved id sent again by a caller.
        #expect(await store.apply([.wishAdd("x")], actionID: "app-8") == .unknown(actionID: "app-8"))
        #expect(server.routes.filter { $0 == "POST /v1/journey/ops" }.count == 1)
    }

    @Test func aBusyRetryIsNotSentOnceTheAccountChanged() async {
        let server = Server()
        server.script = [.json(Self.journey()), .status(503, #"{"failure":"busy"}"#), .json(Self.journey())]
        let client = LioJourneyClient(baseURL: Self.origin, isCurrent: { true }, bearer: { "t" }) { try await server.exchange($0) }
        let switched = Box<LioJourneyStore?>(nil)
        let store = LioJourneyStore(client: client, pause: { _ in await switched.value?.refresh(owner: UUID()) })
        switched.value = store
        await store.refresh(owner: UUID())
        #expect(await store.apply([.wishAdd("x")], actionID: "app-A4") == .failed(.accountChanged))
        #expect(server.routes.filter { $0 == "POST /v1/journey/ops" }.count == 1)
    }
}

