import Foundation

extension LioTripHistoryWire {
    /// Snapshot data only. The object target cannot be passed to the legacy undo API.
    public struct SnapshotPage: Sendable {
        public let current: LioExplorationWire.Trip?
        public let history: [LioExplorationWire.Trip]
        public let undoTarget: LioTimelineWire.TripReceipt.UndoTarget?
        public let nextBefore: String?
        public let conversationID: String
    }

    static func decodeV4(_ bytes: Data, before: String? = nil, conversationID: String) throws -> SnapshotPage {
        guard bytes.count <= 4_500_000, LioTimelineWire.validConversationID(conversationID),
              before.map(validCursor) ?? true else { throw MessageHTTPFailure.invalidResponse }
        var reader = StrictJSON(bytes: Array(bytes))
        let page = try CardJSON.fields(reader.document(), "version conversation_id current history undo_target next_before")
        guard try CardJSON.text(page["version"]) == "LIO-trip-history.4",
              try CardJSON.text(page["conversation_id"]) == conversationID else { throw MessageHTTPFailure.invalidResponse }

        typealias Key = (id: String, version: Int64, hash: String, content: String)
        func key(_ value: LioExplorationWire.Trip) -> Key {
            switch value {
            case .calendar(let c): (c.id, c.tripVersion, c.contentSHA256, c.contentVersion.rawValue)
            case .rich(let c): (c.id, c.tripVersion, c.contentSHA256, "structured.4")
            }
        }
        let current: LioExplorationWire.Trip?
        if case .null? = page["current"] { current = nil }
        else { current = try LioExplorationWire.readTrip(page["current"]!, input: bytes) }
        let raw = try CardJSON.array(page["history"])
        guard raw.count <= 20, before == nil || current == nil,
              before != nil || current != nil || raw.isEmpty else { throw MessageHTTPFailure.invalidResponse }
        let history = try raw.map { try LioExplorationWire.readTrip($0, input: bytes) }
        let head = current.map(key)
        let revisions = history.map(key)
        let next = try CardJSON.nullableText(page["next_before"])
        if let next {
            guard let last = revisions.last, next == String(last.version) else { throw MessageHTTPFailure.invalidResponse }
        }
        let tripID = head?.id ?? revisions.first?.id
        var upper = head?.version ?? before.flatMap(Int64.init)
        for revision in revisions {
            guard revision.id == tripID, let bound = upper, revision.version < bound else {
                throw MessageHTTPFailure.invalidResponse
            }
            upper = revision.version
        }

        let target: LioTimelineWire.TripReceipt.UndoTarget?
        if case .null? = page["undo_target"] { target = nil }
        else {
            let t = try CardJSON.fields(page["undo_target"],
                "trip_id expected_version original_hash content_version restore_version restore_hash restore_content_version")
            guard let head, let prior = revisions.first,
                  head.version < Int64.max, prior.version == head.version - 1,
                  try CardJSON.identifier(t["trip_id"]) == head.id,
                  try CardJSON.integer(t["expected_version"]) == head.version,
                  try CardJSON.hash(t["original_hash"]) == head.hash,
                  try CardJSON.text(t["content_version"]) == head.content,
                  try CardJSON.integer(t["restore_version"]) == prior.version,
                  try CardJSON.hash(t["restore_hash"]) == prior.hash,
                  try CardJSON.text(t["restore_content_version"]) == prior.content
            else { throw MessageHTTPFailure.invalidResponse }
            target = .init(tripID: head.id, expectedVersion: Int(head.version), originalHash: head.hash,
                           contentVersion: head.content,
                           restore: .init(version: Int(prior.version), hash: prior.hash, contentVersion: prior.content))
        }
        return SnapshotPage(current: current, history: history, undoTarget: target, nextBefore: next,
                            conversationID: conversationID)
    }
}
