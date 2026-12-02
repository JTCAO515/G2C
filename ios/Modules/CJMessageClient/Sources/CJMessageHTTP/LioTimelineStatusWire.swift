import Foundation

/// Why a status probe has no reading, other than "the reply was damaged" (that is `MessageHTTPFailure.invalidResponse`).
public enum LioTimelineStatusFailure: Error, Sendable, Equatable {
    /// 404: the server's probe switch is off (or the server does not know the route). Not worth asking again.
    case unavailable
    /// 429: the account's probe budget (burst 12, 6 per second) is spent.
    case rateLimited
    /// 401 or 403: the sign-in no longer holds.
    case sessionInvalid
}

/// Client side of LIO-timeline-status.1 (`GET /v4/lio/timeline/status`, contracts/message/LIO-TIMELINE-STATUS-V1.md): a
/// cheap probe that says whether the full timeline is worth reading. The reply carries no text, only identifiers the
/// caller already holds and two counters. Strict: anything that is not the contract's reply is a damaged reply.
public enum LioTimelineStatusWire {
    public static let version = "LIO-timeline-status.1"
    /// The real reply is about 200 bytes.
    static let maximumBytes = 4_096
    /// Bound for `position` and `revision`: far above any real answer, far below overflow.
    static let maximumCounter = 1_000_000_000

    public struct Latest: Sendable, Equatable {
        public let messageID: String
        public let position: Int
        public let revision: Int
        public let settled: Bool

        public init(messageID: String, position: Int, revision: Int, settled: Bool) {
            self.messageID = messageID
            self.position = position
            self.revision = revision
            self.settled = settled
        }
    }

    public struct Status: Sendable, Equatable {
        /// nil before the conversation has a message.
        public let conversationID: String?
        public let latest: Latest?

        public init(conversationID: String?, latest: Latest?) {
            self.conversationID = conversationID
            self.latest = latest
        }
    }

    private struct Wire: Decodable {
        struct Row: Decodable {
            let messageID: String
            let position: Int
            let revision: Int
            let settled: Bool
            enum CodingKeys: String, CodingKey { case messageID = "message_id", position, revision, settled }
        }
        let version: String
        let conversationID: String?
        let latest: Row?
        enum CodingKeys: String, CodingKey { case version, conversationID = "conversation_id", latest }
    }

    /// `expectedConversationID` is the conversation that was asked about (nil: the account's default one).
    public static func decode(_ data: Data, for expectedConversationID: String? = nil) throws -> Status {
        guard data.count <= maximumBytes else { throw MessageHTTPFailure.invalidResponse }
        let wire: Wire
        do {
            try validateUnambiguousJSON(data)
            wire = try JSONDecoder().decode(Wire.self, from: data)
        } catch {
            // Whatever the parser says, a reply that is not the contract's is one damaged reply.
            throw MessageHTTPFailure.invalidResponse
        }
        guard wire.version == version else { throw MessageHTTPFailure.invalidResponse }
        // A conversation and a latest message come together: before the first message both are null.
        switch (wire.conversationID, wire.latest) {
        case (nil, nil):
            break
        case (.some(let id), .some(let row)):
            guard LioTimelineWire.validConversationID(id),
                  expectedConversationID.map({ $0 == id }) ?? true,
                  LioTimelineWire.validMessageID(row.messageID),
                  (0...maximumCounter).contains(row.position),
                  (0...maximumCounter).contains(row.revision) else { throw MessageHTTPFailure.invalidResponse }
        default:
            throw MessageHTTPFailure.invalidResponse
        }
        return Status(conversationID: wire.conversationID, latest: wire.latest.map {
            Latest(messageID: $0.messageID, position: $0.position, revision: $0.revision, settled: $0.settled)
        })
    }
}
