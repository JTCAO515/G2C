import Foundation
import CJMessageHTTP
import HTTPTypes
import OpenAPIRuntime

/// Each preparation owns an isolated append-only journal. The encrypted namespace binds environment
/// and account. A reopened journal can only query its original request, never send a replacement.
enum StopPreparationRecord: TripJournalRecord {
    case request(selection: UUID, bytes: Data)
    case review(Data)
    case ended
    case conflict

    var storageID: String {
        switch self {
        case .request: "request"
        case .review: "review"
        case .ended: "ended"
        case .conflict: "conflict"
        }
    }

    func validate() throws {
        switch self {
        case .request(_, let bytes): _ = try StopRequest(bytes)
        case .review(let bytes):
            guard (1...2_000_000).contains(bytes.count) else { throw TripFailure.storageUnavailable }
        case .ended, .conflict: break
        }
    }
}

struct StopRequest {
    let bytes: Data
    let id, conversation, trip, hash, item, text: String
    let version: Int

    /// The current protected producer accepts only an explicitly entered name. Never reinterpret
    /// a failed matched selection or the old place's source as a manual name.
    init(_ data: Data) throws {
        guard data.count <= 1_000_000 else { throw TripFailure.invalidInput }
        var reader = StrictTripJSON(bytes: Array(data))
        let node = try reader.document()
        let q = try node.fields("version request_id conversation_id trip_id expected_version original_hash item_id replacement")
        let choice = try q.required("replacement").fields("state text")
        id = try tripWireID(q.required("request_id"))
        conversation = try q.required("conversation_id").text()
        trip = try tripWireID(q.required("trip_id"))
        hash = try q.required("original_hash").text()
        item = try tripWireID(q.required("item_id"))
        text = try boundedTripText(choice.required("text"), maximum: 500)
        version = try tripWireVersion(q.required("expected_version"))
        guard try q.required("version").text() == "TRIP-stop-replace.1",
              try choice.required("state").text() == "unconfirmed", tripCanonicalJSON(node) == data,
              conversation.matches("lio-dialogue-[a-f0-9]{32}"), tripHash(hash), version < Int.max
        else { throw TripFailure.invalidInput }
        bytes = data
    }
}

enum StopPreviewResult {
    case pending(StopReview)
    case notObserved
    case expired
    case ended
}

/// Local, intercepted transport only. Neither a live Trip grant nor a decoded history page enables
/// this client. There is no decision, signed action or publish operation on a preview.
@MainActor final class StopPreparation {
    private let client: TripClient
    private let binding: TripBinding
    private let generation: UUID
    private let journal: TripEncryptedRecords<StopPreparationRecord>
    private let conversation: String
    private let detail: RichStructuredTripRecord
    private let original: RichStructuredTripDocument
    private let now: () -> Int
    private var busy = false

    init(client: TripClient, binding: TripBinding, conversationID: String, history: LioTripHistoryWire.SnapshotPage,
         detail: RichStructuredTripRecord, journal: TripEncryptedRecords<StopPreparationRecord>,
         now: @escaping () -> Int = { Int(Date().timeIntervalSince1970) }) throws {
        guard client.testWrites else { throw TripFailure.liveWriteUnavailable }
        generation = try client.capture(binding)
        try journal.validate(binding)
        guard history.conversationID == conversationID, case .rich(let card) = history.current,
              case .rich(let document) = detail.content, card.id == detail.tripID, card.tripVersion == detail.version,
              card.contentSHA256 == document.contentSHA256 else { throw TripFailure.staleBinding }
        self.client = client
        self.binding = binding
        self.journal = journal
        self.conversation = conversationID
        self.detail = detail
        self.original = document
        self.now = now
    }

    func prepare(requestID: String, itemID: String, manualName: String) async throws -> StopPreviewResult {
        let bytes = tripCanonicalJSON(.object([
            "version": .string("TRIP-stop-replace.1"), "request_id": .string(requestID),
            "conversation_id": .string(conversation), "trip_id": .string(detail.tripID),
            "expected_version": .number(String(detail.version)), "original_hash": .string(original.contentSHA256),
            "item_id": .string(itemID), "replacement": .object(["state": .string("unconfirmed"), "text": .string(manualName)])
        ]))
        return try await perform(newRequest: bytes)
    }

    func readOriginal() async throws -> StopPreviewResult { try await perform(newRequest: nil) }

    private func perform(newRequest: Data?) async throws -> StopPreviewResult {
        guard !busy else { throw TripFailure.pendingRequiresQuery }
        busy = true
        defer { busy = false }
        func check() throws { try client.check(binding, generation) }
        try check()
        let rows = try journal.pending()
        try check()
        let row: StopPreparationRecord
        if let newRequest {
            guard rows.isEmpty else { throw TripFailure.pendingRequiresQuery }
            guard newRequest.count <= client.endpoint.maximumRequestBytes else { throw TripFailure.invalidInput }
            row = .request(selection: binding.selection, bytes: newRequest)
        } else {
            guard let saved = rows.first(where: { $0.storageID == "request" }) else { throw TripFailure.storageUnavailable }
            row = saved
        }
        guard case .request(let selection, let bytes) = row, selection == binding.selection else { throw TripFailure.staleBinding }
        let request = try StopRequest(bytes)
        guard request.conversation == conversation, request.trip == detail.tripID, request.version == detail.version,
              request.hash == original.contentSHA256 else { throw TripFailure.staleBinding }
        guard let index = original.items.firstIndex(where: { $0.calendarItem.value.id == request.item }),
              StopReview.editable(original.items[index]) else { throw TripFailure.invalidInput }
        if rows.contains(where: { $0.storageID == "conflict" }) { throw TripFailure.rejected(409, "TRIP_CONFLICT") }
        if rows.contains(where: { $0.storageID == "ended" }) { return .ended }
        if newRequest != nil { try journal.append(row, validateBinding: check) }

        var inventory = newRequest == nil ? rows : [row]
        func current() throws {
            let proofs = try inventory.map(journal.requireOriginal)
            try check()
            try journal.validateInventory(inventory.map(\.storageID))
            for proof in proofs { try journal.validateDurability(proof) }
        }
        let bearer = try await client.validatedBearer(binding, generation)
        let query = newRequest == nil
        let path = "/v1/trip-stop-replacements" + (query ? "?request_id=" + request.id : "")
        var http = HTTPRequest(method: query ? .get : .post, scheme: nil, authority: nil, path: path)
        http.headerFields[.authorization] = "Bearer " + bearer
        http.headerFields[.accept] = "application/json"
        if !query { http.headerFields[.contentType] = "application/octet-stream" }
        try current()
        let (response, data) = try await client.exchange(binding, generation) {
            let (response, body) = try await client.transport.send(http, body: newRequest.map(HTTPBody.init),
                baseURL: client.endpoint.url, operationID: query ? "queryTripStopReplacement" : "prepareTripStopReplacement")
            try check()
            guard let body else { throw TripFailure.invalidResponse }
            let data = try await Data(collecting: body, upTo: min(client.endpoint.maximumResponseBytes, 2_000_000))
            return (response, data)
        }
        try current()
        let review: StopReview
        do {
            guard let observed = try StopReview.decode(response, data, query: query, request: request,
                                                      original: original, slot: index) else { return .notObserved }
            review = observed
        } catch TripFailure.rejected(409, "TRIP_CONFLICT") {
            try journal.append(.conflict, validateBinding: current)
            throw TripFailure.rejected(409, "TRIP_CONFLICT")
        }
        if let previous = rows.first(where: { $0.storageID == "review" }), case .review(let held) = previous {
            guard try review.matchesPending(held) else { throw TripFailure.invalidResponse }
        }
        let expired = review.status == "expired" || (review.status == "pending" && review.expiresAt <= now())
        let ended = expired || review.status != "pending"
        if ended || !rows.contains(where: { $0.storageID == "review" }) {
            let observation: StopPreparationRecord = ended ? .ended : .review(review.bytes)
            try journal.append(observation, validateBinding: current)
            inventory.append(observation)
        }
        try current()
        if expired { return .expired }
        return ended ? .ended : .pending(review)
    }
}
