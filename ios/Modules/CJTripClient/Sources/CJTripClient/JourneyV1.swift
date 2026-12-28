import Foundation
import CJStrictJSON

/// JOURNEY@1 (contracts/journey/V1.md, #2644): the account's trip ("this journey") as one server object, and the
/// operations that change it. Decoding follows the contract's tolerance rules: unknown fields are ignored and an
/// unknown enum value never fails the whole read (section 2). The Trip content itself is still the frozen
/// structured.1-.4 record, decoded strictly and checked against its `content_sha256`.
public enum JourneyV1 {
    public static let readVersion = "journey.1"
    /// The request body limit of every JOURNEY@1 route (section 5.1).
    public static let maximumRequestBytes = 262_144
    /// Responses carry a whole Trip (1 MB content limit) plus the journey around it.
    public static let maximumResponseBytes = 4_500_000

    // MARK: - Read (section 2)

    public enum Origin: Sendable, Equatable {
        case lio, user, auto, adopted
        case other(String)
        init(_ text: String) {
            switch text {
            case "lio": self = .lio
            case "user": self = .user
            case "auto": self = .auto
            case "adopted": self = .adopted
            default: self = .other(text)
            }
        }
    }

    public struct Journey: Sendable, Equatable {
        public let journeyID: String
        /// `active` for the live read; `ended` for the read-only historical journey route (section 2.1).
        public let state: String
        public let origin: Origin
        public let createdAt: String
        public let lastActiveAt: String
        /// `adopted_from` (section 2): the old Trip, and its version, this journey's Trip was copied from (origin
        /// `adopted`); nil otherwise, or when the server does not send it or sends it in a shape this build cannot
        /// read. The App uses it only to not list a copy of that old Trip beside the journey's own.
        public var adoptedFrom: AdoptedFrom? = nil
        /// Section 2.1 (P11/R09): UTC timestamp when an ended journey finished; nil for active journeys.
        public var endedAt: String? = nil
        /// Section 2.1 (P11/R09): `user_ended`, `new_journey`, or `expired`; nil for active journeys.
        public var endedReason: String? = nil
        /// Section 2.1 (P11/R09): true on read-only historical journey responses.
        public var readOnly: Bool = false
    }

    public struct AdoptedFrom: Sendable, Equatable {
        public let tripID: String
        public let version: Int
    }

    public struct Trip: Sendable {
        public let tripID: String
        public let version: Int
        public let contentSHA256: String
        public let content: RichStructuredTripContent
        /// `item_id` → who placed it. An item without a record, or with an origin this build does not know, is the
        /// traveler's (section 2).
        public let origins: [String: Origin]
        public func origin(of itemID: String) -> Origin {
            if case .lio = origins[itemID] { return .lio }
            return .user
        }
    }

    public struct Facts: Sendable, Equatable {
        /// 0: the journey has no NEEDS record yet.
        public let needsVersion: Int
        /// NEEDS fields as canonical JSON bytes (an object), shaped exactly as NEEDS (section 2).
        public let fieldsJSON: Data
    }

    public struct Wish: Sendable, Equatable {
        public let wishID: String
        public let text: String
        /// The structured.4 place as canonical JSON bytes; nil when the wish has none.
        public let placeJSON: Data?
        public let note: String?
        public let origin: Origin
        public let addedAt: String
    }

    public struct DiffEntry: Sendable, Equatable {
        public let op: Int
        public let kind: String
        public let item: String?
        public let beforeJSON: Data?
        public let afterJSON: Data?
        public let timeCleared: Bool
        /// `user` (touches a point the traveler placed), `tombstone` (adds back a deleted place), or a mark this
        /// build does not know (kept, shown as nothing).
        public let marks: [String]
        /// `replace_item`: the item the new one replaces (the server sends it beside `item`).
        public var replaced: String? = nil
        /// `add_day` / `remove_day`: the day added or removed.
        public var day: Int? = nil
    }

    public struct ProposalOp: Sendable, Equatable {
        public let op: Int
        public let diff: [DiffEntry]
        public let dependsOn: [Int]
    }

    public struct Proposal: Sendable, Equatable {
        public let proposalRef: String
        public let baseVersion: Int
        public let expiresAt: String
        public let summary: String
        public let ops: [ProposalOp]
    }

    public struct Snapshot: Sendable {
        /// nil: no journey in progress (the read never creates one).
        public let journey: Journey?
        public let trip: Trip?
        public let facts: Facts?
        public let wishes: [Wish]
        public let proposals: [Proposal]
    }

    public static func snapshot(_ bytes: Data) throws -> Snapshot {
        let root = try envelope(bytes)
        guard try root.required("version").text() == readVersion else { throw TripFailure.invalidResponse }
        let journey = try root.required("journey").nullable(readJourney)
        guard let journey else {
            return Snapshot(journey: nil, trip: nil, facts: nil, wishes: [], proposals: [])
        }
        let trip = try root.required("trip").nullable(readTrip)
        let facts = try root.required("facts").nullable(readFacts)
        // One entry this build cannot read is left out; the rest of the page still shows (section 2).
        let wishes = try root.required("wishes").elements().compactMap { try? readWish($0) }
        let proposals = try root.required("proposals").elements().compactMap { try? readProposal($0) }
        return Snapshot(journey: journey, trip: trip, facts: facts, wishes: wishes, proposals: proposals)
    }

    // MARK: - Write results (section 5)

    public enum State: Sendable, Equatable {
        case proposed, saved, notSaved
        /// Committed without a result, or a state this build does not know: reconcile by the same id, never
        /// resend as a new action (section 5).
        case unknown
    }

    public enum Reason: Sendable, Equatable {
        case stale, version, idReused, journey, protected, overlap, order, tooLarge, invalid, place
        case unknownProposal, expired, alreadyDecided, confirmation, undoUnavailable, busy
        /// A reason this build does not know: a plain `not_saved`.
        case other(String)
        init(_ text: String) {
            switch text {
            case "stale": self = .stale
            case "version": self = .version
            case "id_reused": self = .idReused
            case "journey": self = .journey
            case "protected": self = .protected
            case "overlap": self = .overlap
            case "order": self = .order
            case "too_large": self = .tooLarge
            case "invalid": self = .invalid
            case "place": self = .place
            case "unknown_proposal": self = .unknownProposal
            case "expired": self = .expired
            case "already_decided": self = .alreadyDecided
            case "confirmation": self = .confirmation
            case "undo_unavailable": self = .undoUnavailable
            case "busy": self = .busy
            default: self = .other(text)
            }
        }
    }

    public struct TripRef: Sendable, Equatable {
        public let tripID: String
        public let version: Int
        public let contentSHA256: String
        public init(tripID: String, version: Int, contentSHA256: String) {
            self.tripID = tripID
            self.version = version
            self.contentSHA256 = contentSHA256
        }
    }

    public struct WriteResult: Sendable, Equatable {
        /// nil only for a confirmation request refused before any action (section 4.2).
        public let actionID: String?
        public let state: State
        public let reason: Reason?
        public let trip: TripRef?
        public let needsVersion: Int?
        public let diff: [DiffEntry]
        public let summary: String
        public let proposalRef: String?

        public init(
            actionID: String?,
            state: State,
            reason: Reason? = nil,
            trip: TripRef? = nil,
            needsVersion: Int? = nil,
            diff: [DiffEntry] = [],
            summary: String = "",
            proposalRef: String? = nil
        ) {
            self.actionID = actionID
            self.state = state
            self.reason = reason
            self.trip = trip
            self.needsVersion = needsVersion
            self.diff = diff
            self.summary = summary
            self.proposalRef = proposalRef
        }
    }

    public static func writeResult(_ bytes: Data) throws -> WriteResult {
        try readWriteResult(.object(envelope(bytes)))
    }

    public struct Confirmation: Sendable, Equatable {
        /// The server's `jc1.` reference, opaque to the App.
        public let reference: String
        public let expiresAt: String
        /// The diff to show the traveler: the chosen ops re-applied on the current Trip (section 4.2).
        public let diff: [DiffEntry]
    }

    public enum ConfirmationReply: Sendable, Equatable {
        case issued(Confirmation)
        case refused(WriteResult)
    }

    public static func confirmation(_ bytes: Data) throws -> ConfirmationReply {
        let root = try envelope(bytes)
        if root["confirmation"] == nil { return .refused(try readWriteResult(.object(root))) }
        let reference = try root.required("confirmation").safeText(4096)
        return .issued(Confirmation(reference: reference, expiresAt: try time(root.required("expires_at")),
                                    diff: try root.required("diff").elements().map(readDiff)))
    }

    /// `{"failure": code}` of a non-200 response (section 5.1); nil when the body is not that shape.
    public static func failure(_ bytes: Data) -> String? {
        guard let root = try? envelope(bytes), let code = try? root.required("failure").identifier() else { return nil }
        return code
    }

    /// The failure codes a client acts on differently from the status alone (section 5.1).
    public enum FailureCode: Sendable, Equatable { case dependencyMissing, unknownAction, unknownJourney, busy, other }

    public static func failureCode(_ bytes: Data) -> FailureCode {
        switch failure(bytes) {
        case "dependency_missing": .dependencyMissing
        case "unknown_action": .unknownAction
        case "unknown_journey": .unknownJourney
        case "busy": .busy
        default: .other
        }
    }

    /// Validates a `journey_id` for `GET /v1/journey/history/{journey_id}` (section 2.1).
    public static func validHistoryJourneyID(_ id: String) -> Bool {
        id.hasPrefix("j-") && id.utf8.count <= 128 && id.matches("j-[A-Za-z0-9_-]+")
    }

    // MARK: - Requests (sections 3 and 4)

    /// A JSON value for request bodies. NEEDS-shaped values (`set_fact`, `fixed_item_upsert`) and structured.4
    /// places are passed through as the App holds them.
    public indirect enum Value: Sendable, Equatable {
        case null
        case bool(Bool)
        case int(Int)
        /// A JSON number that is not an integer (a coordinate), kept as the exact token it was read as.
        case number(String)
        case string(String)
        case array([Value])
        case object([String: Value])

        /// A value read from canonical JSON bytes (for example a wish's place, or a NEEDS field read back).
        public static func json(_ bytes: Data) throws -> Value {
            var reader = StrictJSONReader<JourneyJSONPolicy>(bytes: Array(bytes))
            return try Value(reader.document())
        }

        init(_ value: StrictJSONValue) throws {
            switch value {
            case .null: self = .null
            case .boolean(let flag): self = .bool(flag)
            case .string(let text): self = .string(text)
            case .number(let token):
                if let number = Int(token), String(number) == token { self = .int(number) } else { self = .number(token) }
            case .array(let values): self = .array(try values.map(Value.init))
            case .object(let values): self = .object(try values.mapValues(Value.init))
            }
        }

        /// Sorted keys, slashes unescaped, no whitespace.
        public var encoded: Data { Data(text.utf8) }

        var text: String {
            switch self {
            case .null: return "null"
            case .bool(let flag): return flag ? "true" : "false"
            case .int(let number): return String(number)
            case .number(let token): return token
            case .string(let value): return quote(value)
            case .array(let values): return "[" + values.map(\.text).joined(separator: ",") + "]"
            case .object(let values):
                return "{" + values.keys.sorted { $0.utf8.lexicographicallyPrecedes($1.utf8) }
                    .map { quote($0) + ":" + values[$0]!.text }.joined(separator: ",") + "}"
            }
        }

        private func quote(_ text: String) -> String {
            var result = "\""
            for scalar in text.unicodeScalars {
                switch scalar.value {
                case 34: result += "\\\""
                case 92: result += "\\\\"
                case 10: result += "\\n"
                case 13: result += "\\r"
                case 9: result += "\\t"
                case 0..<32: result += String(format: "\\u%04x", scalar.value)
                default: result.unicodeScalars.append(scalar)
                }
            }
            return result + "\""
        }
    }

    /// One step of a change (section 3). Built only through the constructors below, so a step always carries
    /// exactly the fields the contract lists for its `op`.
    public struct Op: Sendable, Equatable {
        public let name: String
        public let value: Value
        public var touchesFacts: Bool { ["set_fact", "fixed_item_upsert", "fixed_item_remove"].contains(name) }

        private init(_ name: String, _ fields: [String: Value?]) {
            self.name = name
            var object = fields.compactMapValues { $0 }
            object["op"] = .string(name)
            value = .object(object)
        }

        private static func text(_ value: String?) -> Value? { value.map(Value.string) }

        public static func moveItem(_ item: String, toDay day: Int, after: String? = nil) -> Op {
            Op("move_item", ["item": .string(item), "to_day": .int(day), "after_item": text(after)])
        }
        public static func removeItem(_ item: String) -> Op { Op("remove_item", ["item": .string(item)]) }
        public static func addItem(day: Int, text name: String, after: String? = nil, kind: String? = nil,
                                   place: Value? = nil, start: String? = nil, end: String? = nil,
                                   note: String? = nil) -> Op {
            Op("add_item", ["day": .int(day), "text": .string(name), "after_item": text(after), "kind": text(kind),
                            "place": place, "start": text(start), "end": text(end), "note": text(note)])
        }
        public static func replaceItem(_ item: String, text name: String, kind: String? = nil, place: Value? = nil,
                                       note: String? = nil) -> Op {
            Op("replace_item", ["item": .string(item), "text": .string(name), "kind": text(kind), "place": place,
                                "note": text(note)])
        }
        /// `start: nil` clears the time.
        public static func setTime(_ item: String, start: String?, end: String? = nil) -> Op {
            Op("set_time", ["item": .string(item), "start": start.map(Value.string) ?? .null, "end": text(end)])
        }
        public static func reorderDay(_ day: Int, items: [String]) -> Op {
            Op("reorder_day", ["day": .int(day), "items": .array(items.map(Value.string))])
        }
        public static func addDay(after day: Int, theme: String? = nil, area: String? = nil) -> Op {
            Op("add_day", ["after_day": .int(day), "theme": text(theme), "area": text(area)])
        }
        public static func removeDay(_ day: Int) -> Op { Op("remove_day", ["day": .int(day)]) }
        public static func setDates(start: String) -> Op { Op("set_dates", ["start_date": .string(start)]) }
        public static func renameTrip(_ title: String) -> Op { Op("rename_trip", ["title": .string(title)]) }
        public static func wishAdd(_ name: String, place: Value? = nil, note: String? = nil) -> Op {
            Op("wish_add", ["text": .string(name), "place": place, "note": text(note)])
        }
        public static func wishRemove(_ wish: String) -> Op { Op("wish_remove", ["wish": .string(wish)]) }
        public static func wishToDay(_ wish: String, day: Int, after: String? = nil, start: String? = nil,
                                     end: String? = nil) -> Op {
            Op("wish_to_day", ["wish": .string(wish), "day": .int(day), "after_item": text(after),
                               "start": text(start), "end": text(end)])
        }
        /// `field`: arrival, departure, party_size or pace; `value` in its NEEDS shape.
        public static func setFact(_ field: String, _ value: Value) -> Op {
            Op("set_fact", ["field": .string(field), "value": value])
        }
        public static func fixedItemUpsert(_ item: Value) -> Op { Op("fixed_item_upsert", ["item": item]) }
        public static func fixedItemRemove(_ itemID: String) -> Op {
            Op("fixed_item_remove", ["item_id": .string(itemID)])
        }
    }

    /// The body of `POST /v1/journey/ops` (4.1). `expected_needs_version` is sent only when a step touches the
    /// journey's facts, as the contract requires.
    public static func opsBody(actionID: String, journeyID: String, tripID: String?, expectedVersion: Int,
                               expectedNeedsVersion: Int?, ops: [Op]) throws -> Data {
        guard (1...50).contains(ops.count) else { throw TripFailure.invalidResponse }
        var body: [String: Value] = [
            "client_action_id": .string(try appActionID(actionID)), "journey_id": .string(journeyID),
            "trip_id": tripID.map(Value.string) ?? .null, "expected_version": .int(expectedVersion),
            "ops": .array(ops.map(\.value))]
        if ops.contains(where: \.touchesFacts) {
            guard let expectedNeedsVersion else { throw TripFailure.invalidResponse }
            body["expected_needs_version"] = .int(expectedNeedsVersion)
        }
        return try bounded(.object(body))
    }

    public static func confirmationBody(journeyID: String, proposalRef: String, opIDs: [Int]?) throws -> Data {
        var body: [String: Value] = ["journey_id": .string(journeyID), "proposal_ref": .string(proposalRef)]
        if let opIDs { body["op_ids"] = .array(opIDs.map(Value.int)) }
        return try bounded(.object(body))
    }

    public static func acceptBody(actionID: String, journeyID: String, proposalRef: String, opIDs: [Int],
                                  confirmation: String) throws -> Data {
        try bounded(.object(["client_action_id": .string(try appActionID(actionID)), "journey_id": .string(journeyID),
                             "proposal_ref": .string(proposalRef), "op_ids": .array(opIDs.map(Value.int)),
                             "confirmation": .string(confirmation)]))
    }

    public static func declineBody(actionID: String, journeyID: String, proposalRef: String) throws -> Data {
        try bounded(.object(["client_action_id": .string(try appActionID(actionID)), "journey_id": .string(journeyID),
                             "proposal_ref": .string(proposalRef)]))
    }

    public static func undoBody(actionID: String, journeyID: String, trip: TripRef) throws -> Data {
        try bounded(.object(["client_action_id": .string(try appActionID(actionID)), "journey_id": .string(journeyID),
                             "trip_id": .string(trip.tripID), "expected_version": .int(trip.version),
                             "content_sha256": .string(trip.contentSHA256)]))
    }

    public static func endBody(actionID: String, journeyID: String) throws -> Data {
        try bounded(.object(["client_action_id": .string(try appActionID(actionID)), "journey_id": .string(journeyID)]))
    }

    /// A fresh App action id (`app-` prefix, unique across every write route of the account, section 6).
    public static func newActionID() -> String { "app-" + UUID().uuidString.lowercased() }

    // MARK: - Internals

    private static func appActionID(_ id: String) throws -> String {
        guard id.hasPrefix("app-"), id.utf8.count <= 128, id.matches("app-[A-Za-z0-9_.:-]+") else {
            throw TripFailure.invalidResponse
        }
        return id
    }

    private static func bounded(_ value: Value) throws -> Data {
        let data = value.encoded
        guard data.count <= maximumRequestBytes else { throw TripFailure.invalidResponse }
        return data
    }

    private static func envelope(_ bytes: Data) throws -> [String: StrictJSONValue] {
        guard !bytes.isEmpty, bytes.count <= maximumResponseBytes else { throw TripFailure.invalidResponse }
        var reader = StrictJSONReader<JourneyJSONPolicy>(bytes: Array(bytes))
        let value = try reader.document()
        try factBounds(value, maxDepth: 64, maxNodes: 131_072)
        return try value.object()
    }

    private static func time(_ value: StrictJSONValue) throws -> String {
        let text = try value.text()
        guard text.matches("[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z") else {
            throw TripFailure.invalidResponse
        }
        return text
    }

    private static func count(_ value: StrictJSONValue, from lower: Int64 = 0) throws -> Int {
        Int(try value.integer(lower...Int64.max))
    }

    private static func optionalText(_ row: [String: StrictJSONValue], _ key: String) throws -> String? {
        guard let value = row[key] else { return nil }
        return try value.nullable { try $0.text() }
    }

    private static func json(_ value: StrictJSONValue?) -> Data? {
        guard let value else { return nil }
        if case .null = value { return nil }
        return tripCanonicalJSON(value)
    }

    private static func readJourney(_ raw: StrictJSONValue) throws -> Journey {
        let row = try raw.object()
        let readOnly: Bool
        if case .boolean(let flag)? = row["read_only"] {
            readOnly = flag
        } else {
            readOnly = false
        }
        return Journey(journeyID: try row.required("journey_id").safeText(200),
                       state: try row.required("state").safeText(40),
                       origin: Origin(try row.required("origin").text()),
                       createdAt: try time(row.required("created_at")),
                       lastActiveAt: try time(row.required("last_active_at")),
                       adoptedFrom: row["adopted_from"].flatMap(readAdoptedFrom),
                       endedAt: row["ended_at"].flatMap { try? time($0) },
                       endedReason: (try? optionalText(row, "ended_reason")) ?? nil,
                       readOnly: readOnly)
    }

    /// Never fails the page: a missing, null or unreadable `adopted_from` is nil.
    private static func readAdoptedFrom(_ raw: StrictJSONValue) -> AdoptedFrom? {
        guard let row = try? raw.object(), let id = try? row.required("trip_id"), let version = try? row.required("version"),
              let tripID = try? tripWireID(id), let number = try? tripWireVersion(version) else { return nil }
        return AdoptedFrom(tripID: tripID, version: number)
    }

    private static func readTrip(_ raw: StrictJSONValue) throws -> Trip {
        let row = try raw.object()
        let node = try row.required("content")
        let input = tripCanonicalJSON(node)
        let content: RichStructuredTripContent
        switch try node.object().required("content_version").text() {
        case "structured.1", "structured.2": content = .legacy(try StructuredTripDocument.decode(input))
        case "structured.3": content = .calendar(try CalendarStructuredTripDocument.decode(input))
        case "structured.4": content = .rich(try RichStructuredTripDocument.decode(input))
        default: throw TripFailure.invalidResponse
        }
        let hash = try row.required("content_sha256").text()
        guard tripHash(hash), hash == content.contentSHA256 else { throw TripFailure.invalidResponse }
        var origins: [String: Origin] = [:]
        for (item, origin) in try row.required("origins").object() {
            origins[item] = Origin((try? origin.text()) ?? "")
        }
        return Trip(tripID: try tripWireID(row.required("trip_id")), version: try tripWireVersion(row.required("version")),
                    contentSHA256: hash, content: content, origins: origins)
    }

    private static func readFacts(_ raw: StrictJSONValue) throws -> Facts {
        let row = try raw.object()
        let fields = try row.required("fields")
        _ = try fields.object()
        return Facts(needsVersion: try count(row.required("needs_version")), fieldsJSON: tripCanonicalJSON(fields))
    }

    private static func readWish(_ raw: StrictJSONValue) throws -> Wish {
        let row = try raw.object()
        return Wish(wishID: try row.required("wish_id").safeText(200), text: try row.required("text").text(),
                    placeJSON: json(row["place"]), note: try optionalText(row, "note"),
                    origin: Origin(try row.required("origin").text()), addedAt: try time(row.required("added_at")))
    }

    private static func readDiff(_ raw: StrictJSONValue) throws -> DiffEntry {
        let row = try raw.object()
        let marks = try row["marks"].map { try $0.elements().compactMap { try? $0.text() } } ?? []
        var cleared = false
        if let value = row["time_cleared"], case .boolean(let flag) = value { cleared = flag }
        // `replaced` and `day` are read leniently: an odd value is left out, never fails the page.
        let day: Int? = row["day"].flatMap { try? count($0) }
        return DiffEntry(op: try count(row.required("op")), kind: try row.required("kind").text(),
                         item: try optionalText(row, "item"), beforeJSON: json(row["before"]),
                         afterJSON: json(row["after"]), timeCleared: cleared, marks: marks,
                         replaced: (try? optionalText(row, "replaced")) ?? nil, day: day)
    }

    private static func readProposal(_ raw: StrictJSONValue) throws -> Proposal {
        let row = try raw.object()
        let ops = try row.required("ops").elements().map { raw -> ProposalOp in
            let op = try raw.object()
            return ProposalOp(op: try count(op.required("op")), diff: try op.required("diff").elements().map(readDiff),
                              dependsOn: try op.required("depends_on").elements().map { try count($0) })
        }
        return Proposal(proposalRef: try row.required("proposal_ref").safeText(200),
                        baseVersion: try count(row.required("base_version")),
                        expiresAt: try time(row.required("expires_at")), summary: try row.required("summary").text(),
                        ops: ops)
    }

    private static func readWriteResult(_ raw: StrictJSONValue) throws -> WriteResult {
        let row = try raw.object()
        let state: State
        switch try row.required("state").text() {
        case "proposed": state = .proposed
        case "saved": state = .saved
        case "not_saved": state = .notSaved
        default: state = .unknown
        }
        let trip = try row["trip"]?.nullable { raw -> TripRef in
            let ref = try raw.object()
            let hash = try ref.required("content_sha256").text()
            guard tripHash(hash) else { throw TripFailure.invalidResponse }
            return TripRef(tripID: try tripWireID(ref.required("trip_id")),
                           version: try tripWireVersion(ref.required("version")), contentSHA256: hash)
        } ?? nil
        let actionID = try row.required("action_id").nullable { try $0.safeText(200) }
        // A result the App can act on names the action, except a refused confirmation (section 4.2).
        if actionID == nil, state != .notSaved { throw TripFailure.invalidResponse }
        return WriteResult(actionID: actionID, state: state,
                           reason: try optionalText(row, "reason").map(Reason.init), trip: trip,
                           needsVersion: try row["needs_version"]?.nullable { try count($0) } ?? nil,
                           diff: try row["diff"].map { try $0.elements().map(readDiff) } ?? [],
                           summary: try optionalText(row, "summary") ?? "",
                           proposalRef: try optionalText(row, "proposal_ref"))
    }
}

/// Object root; number tokens kept as written (Trip content hashes are over the server's own bytes).
enum JourneyJSONPolicy: StrictJSONPolicy {
    static var failure: TripFailure { .invalidResponse }
    static var requiresObjectRoot: Bool { true }
    static var preservesUnboundedNumberTokens: Bool { true }
}
