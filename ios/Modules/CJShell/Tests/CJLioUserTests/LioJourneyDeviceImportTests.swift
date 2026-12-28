import CJTripClient
import Foundation
import Testing
@testable import CJLioUser

/// PR-TRIPS-B: device import consent flow, 409 conflict, idempotency, account isolation, and field-level clearing.
@MainActor struct LioJourneyDeviceImportTests {
    private static let origin = URL(string: "https://api-beta.go2china.space")!

    @MainActor final class Server {
        enum Reply { case status(Int, String), json(String), offline }
        var script: [Reply] = []
        var sent: [URLRequest] = []
        var bodies: [String] { sent.map { String(decoding: $0.httpBody ?? Data(), as: UTF8.self) } }
        var routes: [String] { sent.map { "\($0.httpMethod ?? "") \($0.url!.path)" + ($0.url!.query.map { "?" + $0 } ?? "") } }
        var meanwhile: (@MainActor () async -> Void)?

        func exchange(_ request: URLRequest) async throws -> (Data, URLResponse) {
            sent.append(request)
            if let hook = meanwhile {
                meanwhile = nil
                await hook()
            }
            guard !script.isEmpty else { throw URLError(.notConnectedToInternet) }
            let (status, body): (Int, String)
            switch script.removeFirst() {
            case .offline: throw URLError(.timedOut)
            case .json(let text): (status, body) = (200, text)
            case .status(let code, let text): (status, body) = (code, text)
            }
            return (Data(body.utf8), HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!)
        }
    }

    @MainActor final class Clock { var instant = ContinuousClock.now }

    private static let empty = #"{"version":"journey.1","journey":null,"trip":null,"facts":null,"wishes":[],"proposals":[]}"#
    private static func journey(needs: Int = 0, fields: String = "{}", wishes: String = "[]") -> String {
        #"{"version":"journey.1","journey":{"journey_id":"j-1","state":"active","origin":"user","created_at":"2026-12-22T08:00:00Z","last_active_at":"2026-12-22T08:00:00Z"},"trip":null,"facts":{"needs_version":\#(needs),"fields":\#(fields)},"wishes":\#(wishes),"proposals":[]}"#
    }
    private static func saved(_ id: String, needs: Int? = nil, extra: String = "") -> String {
        let nv = needs.map(String.init) ?? "null"
        return #"{"action_id":"\#(id)","state":"saved","reason":null,"trip":null,"needs_version":\#(nv),"diff":[],"summary":""\#(extra)}"#
    }
    private static func partyOp(_ count: Int) -> JourneyV1.Op {
        .setFact("party_size", .object(["state": .string("known"), "value": .int(count)]))
    }

    private func makeStore(_ server: Server, isCurrent: @escaping @MainActor () -> Bool = { true },
                           token: String? = "tok", clock: Clock? = nil) -> LioJourneyStore {
        let client = LioJourneyClient(baseURL: Self.origin, isCurrent: isCurrent, bearer: { token }) {
            try await server.exchange($0)
        }
        let now = clock ?? Clock()
        return LioJourneyStore(client: client, pause: { _ in }, now: { now.instant })
    }

    @Test func deviceImportDoesNothingWithoutConsent() async {
        let server = Server()
        let store = makeStore(server)
        let outcome = await store.deviceImport(consent: false, ops: [Self.partyOp(2)], actionID: "app-no-consent")
        #expect(outcome == .failed(.invalidRequest))
        #expect(server.sent.isEmpty)
        #expect(store.unresolved.isEmpty)
    }

    @Test func deviceImportBodyMatchesContractAndRejectsDisallowedOps() throws {
        let withOps = try LioJourneyStore.deviceImportBody(
            actionID: "app-imp-1", journeyID: "j-1", expectedNeedsVersion: 3, ops: [Self.partyOp(2)])
        #expect(String(decoding: withOps, as: UTF8.self) ==
                #"{"client_action_id":"app-imp-1","consent":true,"expected_needs_version":3,"journey_id":"j-1","ops":[{"field":"party_size","op":"set_fact","value":{"state":"known","value":2}}]}"#)
        let consentOnly = try LioJourneyStore.deviceImportBody(
            actionID: "app-imp-2", journeyID: "j-1", expectedNeedsVersion: nil, ops: [])
        #expect(String(decoding: consentOnly, as: UTF8.self) ==
                #"{"client_action_id":"app-imp-2","consent":true,"journey_id":"j-1","ops":[]}"#)
        #expect(throws: Error.self) {
            try LioJourneyStore.deviceImportBody(actionID: "app-imp-3", journeyID: "j-1", expectedNeedsVersion: 0,
                                                 ops: [.wishAdd("x")])
        }
        #expect(throws: Error.self) {
            try LioJourneyStore.deviceImportBody(actionID: "app-imp-4", journeyID: "j-1", expectedNeedsVersion: 0,
                                                 ops: [.fixedItemRemove("hotel-1")])
        }
        #expect(throws: Error.self) {
            try LioJourneyStore.deviceImportBody(actionID: "bad-1", journeyID: "j-1", expectedNeedsVersion: nil, ops: [])
        }
    }

    @Test func deviceImportUploadsWithConsentHandles409AndReconcilesUnknown() async throws {
        let server = Server()
        let clock = Clock()
        server.script = [
            .json(Self.empty),
            .json(Self.journey(needs: 0)),
            .json(Self.saved("app-imp-1", needs: 1, extra: #","device_import_at":"2026-12-22T08:30:00Z""#)),
            .json(Self.journey(needs: 1))
        ]
        let store = makeStore(server, clock: clock)
        await store.refresh(owner: UUID())
        let outcome = await store.deviceImport(consent: true, ops: [Self.partyOp(2)], actionID: "app-imp-1")
        guard case .saved(let result) = outcome else { Issue.record("saved expected, got \(outcome)"); return }
        #expect(result.needsVersion == 1)
        #expect(server.routes == ["GET /v1/journey", "POST /v1/journey/ensure", "POST /v1/journey/device-import", "GET /v1/journey"])
        #expect(server.sent[2].value(forHTTPHeaderField: "Content-Type") == "application/octet-stream")
        #expect(server.sent[2].value(forHTTPHeaderField: "Authorization") == "Bearer tok")

        // 409 already_imported -> .failed(.alreadyImported), nothing left unresolved.
        server.script = [.status(409, #"{"failure":"already_imported"}"#)]
        #expect(await store.deviceImport(consent: true, ops: [], actionID: "app-imp-2") == .failed(.alreadyImported))
        #expect(store.unresolved.isEmpty)

        // Offline -> reconciled by GET /v1/journey/actions without resending POST.
        server.script = [.offline, .json(Self.saved("app-imp-3", needs: 1)), .json(Self.journey(needs: 1))]
        guard case .saved = await store.deviceImport(consent: true, ops: [], actionID: "app-imp-3") else {
            Issue.record("reconciled saved expected"); return
        }
        #expect(server.routes.suffix(3) == ["POST /v1/journey/device-import", "GET /v1/journey/actions?id=app-imp-3", "GET /v1/journey"])
    }

    @Test func deviceImportRespectsAccountSwitchAndIsCurrent() async {
        let server = Server()
        server.script = [.json(Self.empty), .json(Self.journey()), .json(Self.journey())]
        let store = makeStore(server)
        await store.refresh(owner: UUID())
        server.meanwhile = { await store.refresh(owner: UUID()) }
        #expect(await store.deviceImport(consent: true, ops: [Self.partyOp(2)], actionID: "app-a") == .failed(.accountChanged))
        #expect(!server.routes.contains("POST /v1/journey/device-import"))

        let inactiveServer = Server()
        let inactive = makeStore(inactiveServer, isCurrent: { false })
        #expect(await inactive.refresh(owner: UUID()) == false)
        #expect(await inactive.deviceImport(consent: true, ops: [], actionID: "app-b") == .failed(.signInRequired))
        #expect(inactiveServer.sent.isEmpty)
    }

    @Test func clearFieldAndRemoveWishSendExactOpsWithoutImplicitEnsure() async {
        let emptyServer = Server()
        emptyServer.script = [.json(Self.empty)]
        let emptyStore = makeStore(emptyServer)
        await emptyStore.refresh(owner: UUID())
        #expect(await emptyStore.clearField(.partySize, actionID: "app-c0") == .failed(.invalidRequest))
        #expect(await emptyStore.removeWish("w-1", actionID: "app-w0") == .failed(.invalidRequest))
        #expect(!emptyServer.routes.contains("POST /v1/journey/ensure"))

        let server = Server()
        server.script = [
            .json(Self.journey(needs: 4)),
            .json(Self.saved("app-c1", needs: 5)), .json(Self.journey(needs: 5)),
            .json(Self.saved("app-c2", needs: 6)), .json(Self.journey(needs: 6)),
            .json(Self.saved("app-c3", needs: 7)), .json(Self.journey(needs: 7)),
            .json(Self.saved("app-w1")), .json(Self.journey(needs: 7))
        ]
        let store = makeStore(server)
        await store.refresh(owner: UUID())
        guard case .saved = await store.clearField(.arrival, actionID: "app-c1") else { Issue.record("saved"); return }
        #expect(server.bodies[1] ==
                #"{"client_action_id":"app-c1","expected_needs_version":4,"expected_version":0,"journey_id":"j-1","ops":[{"field":"arrival","op":"set_fact","value":{"date":{"state":"missing"},"place":{"state":"missing"},"time":{"state":"missing"},"timezone":{"state":"missing"}}}],"trip_id":null}"#)
        guard case .saved = await store.clearField(.partySize, actionID: "app-c2") else { Issue.record("saved"); return }
        #expect(server.bodies[3] ==
                #"{"client_action_id":"app-c2","expected_needs_version":5,"expected_version":0,"journey_id":"j-1","ops":[{"field":"party_size","op":"set_fact","value":{"state":"missing"}}],"trip_id":null}"#)
        guard case .saved = await store.clearField(.fixedItem(id: "hotel-1"), actionID: "app-c3") else { Issue.record("saved"); return }
        #expect(server.bodies[5] ==
                #"{"client_action_id":"app-c3","expected_needs_version":6,"expected_version":0,"journey_id":"j-1","ops":[{"item_id":"hotel-1","op":"fixed_item_remove"}],"trip_id":null}"#)
        guard case .saved = await store.removeWish("w-1", actionID: "app-w1") else { Issue.record("saved"); return }
        #expect(server.bodies[7] ==
                #"{"client_action_id":"app-w1","expected_version":0,"journey_id":"j-1","ops":[{"op":"wish_remove","wish":"w-1"}],"trip_id":null}"#)
    }

    @Test func deletableEntriesSkipClearedFieldsAndCopyIncludesAllDisclosures() throws {
        let fields = #"{"arrival":{"date":{"state":"known","value":"2027-03-01"},"time":{"state":"missing"},"timezone":{"state":"missing"},"place":{"state":"missing"}},"departure":{"date":{"state":"missing"},"time":{"state":"missing"},"timezone":{"state":"missing"},"place":{"state":"missing"}},"party_size":{"state":"known","value":2},"pace":{"state":"missing"},"fixed_items":[{"item_id":"flight-1","kind":"transport","description":"CA1234"},{"item_id":"hotel-1","kind":"hotel","description":"Park Hotel"}]}"#
        let wishes = #"[{"wish_id":"w-1","text":"颐和园","place":null,"note":null,"origin":"user","added_at":"2026-12-22T08:00:00Z"}]"#
        let snapshot = try JourneyV1.snapshot(Data(Self.journey(needs: 2, fields: fields, wishes: wishes).utf8))
        let entries = LioJourneyDeletableEntry.entries(from: snapshot)
        #expect(entries.map(\.id) == ["field.arrival", "field.party_size", "fixed.flight-1", "fixed.hotel-1", "wish.w-1"])
        #expect(entries.first?.detail == "2027-03-01")

        let enBody = LioJourneyDeviceImportCopy.body(.english)
        let zhBody = LioJourneyDeviceImportCopy.body(.chinese)
        for token in ["arrival date", "flight", "hotel", "number of travelers"] {
            #expect(enBody.localizedCaseInsensitiveContains(token), "\(token)")
        }
        for token in ["抵达日", "航班", "酒店", "人数"] {
            #expect(zhBody.contains(token), "\(token)")
        }
        #expect(LioJourneyDeviceImportCopy.editAndRetention(.english).contains("until you close your account"))
        #expect(LioJourneyDeviceImportCopy.editAndRetention(.chinese).contains("注销账号"))
        #expect(LioJourneyDeviceImportCopy.declineGuarantee(.english).contains("will not be uploaded"))
        #expect(LioJourneyDeviceImportCopy.declineGuarantee(.chinese).contains("绝不会上传"))
        #expect(LioJourneyFieldDeleteCopy.retentionNote(.english).contains("until you close your account"))
        #expect(LioJourneyFieldDeleteCopy.retentionNote(.chinese).contains("注销账号"))
    }

    // MARK: - T04: Subfield delta merge & single shared change model

    private static func validTripJSON(tripID: String = "trip-1", version: Int) throws -> String {
        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<6 { root.deleteLastPathComponent() }
        let data = try Data(contentsOf: root.appendingPathComponent("contracts/trip/structured-examples.4.json"))
        let file = try #require(JSONSerialization.jsonObject(with: data) as? [String: Any])
        let cases = try #require(file["cases"] as? [String: [String: Any]])
        let content = try #require(cases["matched"]?["content"] as? [String: Any])
        let contentData = try JSONSerialization.data(withJSONObject: content, options: [.sortedKeys, .withoutEscapingSlashes])
        let hash = try RichStructuredTripDocument.decode(contentData).contentSHA256
        let contentText = String(decoding: contentData, as: UTF8.self)
        return #"{"trip_id":"\#(tripID)","version":\#(version),"content_sha256":"\#(hash)","content":\#(contentText),"origins":{}}"#
    }

    @Test func deviceImportPlanUsesSubfieldDeltaPreservingTimeTimezonePlaceAndSharesPreviewWithBody() throws {
        let profile = LioTripProfile(
            arrival: LioTripDay("2027-03-01"),
            stayDays: 5,
            cityID: "shanghai",
            arrivalNumber: "CA1234",
            startedAt: .now
        )
        let existingFields = """
        {"arrival":{"date":{"state":"missing"},"time":{"state":"known","value":"14:30"},"timezone":{"state":"known","value":"Asia/Shanghai"},"place":{"state":"known","value":"PVG"}}}
        """
        let tripJSON = try Self.validTripJSON(tripID: "trip-1", version: 2)
        let snapJSON = #"{"version":"journey.1","journey":{"journey_id":"j-1","state":"active","origin":"user","created_at":"2026-12-22T08:00:00Z","last_active_at":"2026-12-22T08:00:00Z"},"trip":\#(tripJSON),"facts":{"needs_version":3,"fields":\#(existingFields)},"wishes":[],"proposals":[]}"#
        let snapshot = try JourneyV1.snapshot(Data(snapJSON.utf8))

        let plan = LioJourneyDeviceImportBuilder.plan(profile: profile, hotel: nil, snapshot: snapshot)
        #expect(plan.journeyID == "j-1")
        #expect(plan.shownVersion == LioJourneyShownVersion(tripVersion: 2, needsVersion: 3))
        #expect(plan.summary == LioJourneyDeviceImportBuilder.summary(profile: profile, hotel: nil, snapshot: snapshot))
        #expect(plan.ops == LioJourneyDeviceImportBuilder.ops(profile: profile, hotel: nil, snapshot: snapshot))
        #expect(plan.summary.hasArrivalDate)
        #expect(plan.summary.hasFlight)
        #expect(plan.preservedArrivalSubfields == ["time", "timezone", "place"])

        // Wire body must emit ONLY arrival.date and NEVER wipe time/timezone/place to missing.
        let bodyData = try LioJourneyStore.deviceImportBody(
            actionID: "app-t04-1", journeyID: "j-1",
            expectedNeedsVersion: plan.shownVersion?.needsVersion,
            ops: plan.ops
        )
        let body = try #require(try JSONSerialization.jsonObject(with: bodyData) as? [String: Any])
        let ops = try #require(body["ops"] as? [[String: Any]])
        let arrivalOp = try #require(ops.first(where: { ($0["op"] as? String) == "set_fact" && ($0["field"] as? String) == "arrival" }))
        let arrivalValue = try #require(arrivalOp["value"] as? [String: Any])
        #expect(Set(arrivalValue.keys) == ["date"])
        #expect((arrivalValue["date"] as? [String: Any])?["state"] as? String == "known")
        #expect((arrivalValue["date"] as? [String: Any])?["value"] as? String == "2027-03-01")
        #expect(arrivalValue["time"] == nil)
        #expect(arrivalValue["timezone"] == nil)
        #expect(arrivalValue["place"] == nil)

        // Explicitly unknown or uncertain arrival.date must NOT be treated as missing or overwritten.
        for stateJSON in [#"{"state":"unknown"}"#, #"{"state":"uncertain","note":"maybe March"}"#] {
            let fields = #"{"arrival":{"date":\#(stateJSON),"time":{"state":"known","value":"14:30"},"timezone":{"state":"known","value":"Asia/Shanghai"},"place":{"state":"known","value":"PVG"}}}"#
            let snap = try JourneyV1.snapshot(Data(Self.journey(needs: 3, fields: fields).utf8))
            let unchanged = LioJourneyDeviceImportBuilder.plan(profile: profile, hotel: nil, snapshot: snap)
            #expect(!unchanged.summary.hasArrivalDate, "state=\(stateJSON)")
            #expect(!unchanged.ops.contains(where: { $0.name == "set_fact" }))
        }
    }

    // MARK: - T05: Dialog version binding + stale invalidation + strict clientActionID reuse

    private static func versionedJourney(
        journeyID: String = "j-1",
        tripVersion: Int,
        needsVersion: Int,
        fields: String,
        wishes: String = "[]"
    ) throws -> String {
        let tripJSON = try Self.validTripJSON(tripID: "trip-1", version: tripVersion)
        return #"{"version":"journey.1","journey":{"journey_id":"\#(journeyID)","state":"active","origin":"user","created_at":"2026-12-22T08:00:00Z","last_active_at":"2026-12-22T08:00:00Z"},"trip":\#(tripJSON),"facts":{"needs_version":\#(needsVersion),"fields":\#(fields)},"wishes":\#(wishes),"proposals":[]}"#
    }

    @Test func deleteConfirmationBindsVersionInvalidatesStaleV2DialogOnV3AndBlocksStaleSubmit() async throws {
        let v2Fields = #"{"arrival":{"date":{"state":"known","value":"2027-03-01"},"time":{"state":"missing"},"timezone":{"state":"missing"},"place":{"state":"missing"}}}"#
        let v3Fields = #"{"arrival":{"date":{"state":"known","value":"2027-03-05"},"time":{"state":"known","value":"16:45"},"timezone":{"state":"known","value":"Asia/Shanghai"},"place":{"state":"known","value":"PEK"}}}"#
        let v2JSON = try Self.versionedJourney(tripVersion: 2, needsVersion: 2, fields: v2Fields)
        let v3JSON = try Self.versionedJourney(tripVersion: 3, needsVersion: 3, fields: v3Fields)
        let v2Snap = try JourneyV1.snapshot(Data(v2JSON.utf8))
        let v3Snap = try JourneyV1.snapshot(Data(v3JSON.utf8))
        let v2Entry = try #require(LioJourneyDeletableEntry.entries(from: v2Snap).first)

        var minted = ["app-v2-act-1", "app-v2-act-2"]
        let coordinator = LioJourneyDeleteCoordinator(newActionID: { minted.removeFirst() })
        let bound = try #require(coordinator.begin(entry: v2Entry, snapshot: v2Snap))
        #expect(bound.journeyID == "j-1")
        #expect(bound.target == .field(.arrival))
        #expect(bound.shownVersion == LioJourneyShownVersion(tripVersion: 2, needsVersion: 2))
        #expect(bound.clientActionID == "app-v2-act-1")

        // When v3 arrives while the v2 confirmation dialog is open, the old dialog is invalidated immediately
        // and the refreshed v3 diff is surfaced for fresh review.
        #expect(coordinator.reconcileSnapshot(v3Snap, language: .chinese) == true)
        #expect(coordinator.pending == nil)
        #expect(coordinator.staleInvalidationCount == 1)
        #expect(coordinator.refreshedDiffEntry?.detail == "2027-03-05 · 16:45 · PEK")
        #expect(coordinator.refreshedDiffNotice?.contains("2027-03-05 · 16:45 · PEK") == true)

        // Even if the user taps Confirm on a captured v2 dialog right after the store moved to v3,
        // zero POSTs are sent and the store returns .notSaved(.version) while surfacing the v3 diff.
        let server = Server()
        server.script = [.json(v3JSON)]
        let store = makeStore(server)
        await store.refresh(owner: UUID())
        let staleOutcome = await coordinator.confirm(bound, on: store, language: .english)
        guard case .notSaved(let staleResult) = staleOutcome else {
            Issue.record("expected .notSaved(.version), got \(String(describing: staleOutcome))"); return
        }
        #expect(staleResult.reason == .version)
        #expect(server.routes == ["GET /v1/journey"])
        #expect(!server.routes.contains(where: { $0.hasPrefix("POST ") }))
        #expect(coordinator.staleInvalidationCount == 2)
        #expect(coordinator.refreshedDiffEntry?.detail == "2027-03-05 · 16:45 · PEK")

        // Stale deviceImport preview bound to needs_version=2 against live v3 also sends 0 POSTs.
        let staleImport = await store.deviceImport(
            consent: true,
            ops: [Self.partyOp(2)],
            expectedJourneyID: "j-1",
            expectedNeedsVersion: 2,
            actionID: "app-stale-imp-1"
        )
        guard case .notSaved(let impResult) = staleImport else {
            Issue.record("expected .notSaved(.version) on stale import, got \(staleImport)"); return
        }
        #expect(impResult.reason == .version)
        #expect(server.routes == ["GET /v1/journey"])
    }

    @Test func unknownRetryStrictlyReusesOriginalClientActionIDWithoutDuplicatePost() async throws {
        let fields = #"{"arrival":{"date":{"state":"known","value":"2027-03-01"},"time":{"state":"missing"},"timezone":{"state":"missing"},"place":{"state":"missing"}}}"#
        let wishes = #"[{"wish_id":"w-1","text":"颐和园","place":null,"note":null,"origin":"user","added_at":"2026-12-22T08:00:00Z"}]"#
        let v2JSON = try Self.versionedJourney(tripVersion: 2, needsVersion: 2, fields: fields, wishes: wishes)
        let v3JSON = try Self.versionedJourney(tripVersion: 2, needsVersion: 3, fields: "{}", wishes: wishes)
        let v2Snap = try JourneyV1.snapshot(Data(v2JSON.utf8))
        let arrivalEntry = try #require(LioJourneyDeletableEntry.entries(from: v2Snap).first(where: { $0.target == .field(.arrival) }))

        let server = Server()
        let clock = Clock()
        // Initial refresh -> v2; first delete POST drops offline -> lookup offline -> .unknown("app-del-1").
        // Retry must NOT POST again: it looks up GET /v1/journey/actions?id=app-del-1 -> saved -> GET /v1/journey.
        server.script = [
            .json(v2JSON),
            .offline,
            .offline,
            .json(Self.saved("app-del-1", needs: 3)),
            .json(v3JSON)
        ]
        let store = makeStore(server, clock: clock)
        await store.refresh(owner: UUID())

        var minted = ["app-del-1", "app-SHOULD-NEVER-MINT"]
        let coordinator = LioJourneyDeleteCoordinator(newActionID: { minted.removeFirst() })
        let firstBound = try #require(coordinator.begin(entry: arrivalEntry, snapshot: store.visibleSnapshot))
        #expect(firstBound.clientActionID == "app-del-1")
        let firstOutcome = await coordinator.confirm(firstBound, on: store, language: .english)
        #expect(firstOutcome == .unknown(actionID: "app-del-1"))
        #expect(store.unresolved == ["app-del-1"])

        // Retry same target via coordinator: MUST reuse "app-del-1", never mint "app-SHOULD-NEVER-MINT".
        let retryBound = try #require(coordinator.begin(entry: arrivalEntry, snapshot: store.visibleSnapshot))
        #expect(retryBound.clientActionID == "app-del-1")
        #expect(minted == ["app-SHOULD-NEVER-MINT"])
        let retryOutcome = await coordinator.confirm(retryBound, on: store, language: .english)
        guard case .saved(let savedResult) = retryOutcome else {
            Issue.record("expected reconciled .saved, got \(String(describing: retryOutcome))"); return
        }
        #expect(savedResult.actionID == "app-del-1")
        #expect(server.routes.filter { $0.hasPrefix("POST ") }.count == 1)
        #expect(server.routes == [
            "GET /v1/journey",
            "POST /v1/journey/ops",
            "GET /v1/journey/actions?id=app-del-1",
            "GET /v1/journey/actions?id=app-del-1",
            "GET /v1/journey"
        ])
        #expect(!server.routes.joined(separator: " ").contains("app-SHOULD-NEVER-MINT"))
        coordinator.syncSettled(on: store)
        #expect(coordinator.unresolvedActionIDs.isEmpty)

        // Direct store retry on removeWish with a different caller-provided actionID STILL reuses the original ID.
        server.script = [
            .offline,
            .offline,
            .json(Self.saved("app-wish-orig")),
            .json(try Self.versionedJourney(tripVersion: 2, needsVersion: 3, fields: "{}", wishes: "[]"))
        ]
        #expect(await store.removeWish("w-1", actionID: "app-wish-orig") == .unknown(actionID: "app-wish-orig"))
        let wishRetry = await store.removeWish("w-1", actionID: "app-wish-DIFFERENT-FORBIDDEN")
        guard case .saved(let wishSaved) = wishRetry else {
            Issue.record("expected wish retry reconciled .saved, got \(wishRetry)"); return
        }
        #expect(wishSaved.actionID == "app-wish-orig")
        #expect(server.routes.suffix(4) == [
            "POST /v1/journey/ops",
            "GET /v1/journey/actions?id=app-wish-orig",
            "GET /v1/journey/actions?id=app-wish-orig",
            "GET /v1/journey"
        ])
        #expect(!server.bodies.joined(separator: " ").contains("app-wish-DIFFERENT-FORBIDDEN"))

        // Direct store retry on deviceImport with a different caller-provided actionID STILL reuses original ID.
        server.script = [
            .offline,
            .offline,
            .json(Self.saved("app-imp-orig", needs: 4)),
            .json(try Self.versionedJourney(tripVersion: 2, needsVersion: 4, fields: "{}", wishes: "[]"))
        ]
        #expect(await store.deviceImport(consent: true, ops: [Self.partyOp(2)], actionID: "app-imp-orig") == .unknown(actionID: "app-imp-orig"))
        let impRetry = await store.deviceImport(consent: true, ops: [Self.partyOp(2)], actionID: "app-imp-DIFFERENT-FORBIDDEN")
        guard case .saved(let impSaved) = impRetry else {
            Issue.record("expected import retry reconciled .saved, got \(impRetry)"); return
        }
        #expect(impSaved.actionID == "app-imp-orig")
        #expect(server.routes.suffix(4) == [
            "POST /v1/journey/device-import",
            "GET /v1/journey/actions?id=app-imp-orig",
            "GET /v1/journey/actions?id=app-imp-orig",
            "GET /v1/journey"
        ])
        #expect(!server.bodies.joined(separator: " ").contains("app-imp-DIFFERENT-FORBIDDEN"))
    }
}
