import Foundation

/// `LIO-chat-review-consent.1` (#2790, `contracts/message/LIO-CHAT-REVIEW-CONSENT-V1.md`): the account's separate
/// consent to having a de-identified sample of its chats read to improve Lio (privacy policy 1.3). The server's record is
/// the one the sample export reads; the App keeps its own copy on the device and writes each choice here.
public enum LioChatReviewConsentWire {
    public static let version = "LIO-chat-review-consent.1"

    public enum State: String, Codable, Sendable { case granted, withdrawn }

    /// One user action, written once with a fixed `request_id`: a retry sends the same bytes.
    public struct Request: Equatable, Sendable {
        public let state: State
        public let textVersion: String
        public let requestID: String

        /// `consent_text_version` and `request_id`: 1–64 and 1–128 of `A-Za-z0-9._:-`.
        public init?(state: State, textVersion: String, requestID: String) {
            guard Self.valid(textVersion, limit: 64), Self.valid(requestID, limit: 128) else { return nil }
            self.state = state
            self.textVersion = textVersion
            self.requestID = requestID
        }

        var originalUTF8: Data {
            get throws {
                // Sorted keys: the same action is the same bytes every time, so a retry cannot look like a different request.
                let encoder = JSONEncoder()
                encoder.outputFormatting = [.sortedKeys]
                return try encoder.encode(Body(version: LioChatReviewConsentWire.version, state: state,
                                              textVersion: textVersion, requestID: requestID))
            }
        }

        private struct Body: Encodable {
            let version: String
            let state: State
            let textVersion: String
            let requestID: String
            enum CodingKeys: String, CodingKey {
                case version, state, textVersion = "consent_text_version", requestID = "request_id"
            }
        }

        static func valid(_ value: String, limit: Int) -> Bool {
            !value.isEmpty && value.utf8.count <= limit && value.utf8.allSatisfy {
                (48...57).contains($0) || (65...90).contains($0) || (97...122).contains($0)
                    || $0 == 45 || $0 == 46 || $0 == 58 || $0 == 95
            }
        }
    }

    /// What the server answers to both routes. `recorded` is false for an account that has never chosen.
    /// `textVersion` is the consent text version of the last record (nil when never chosen): a grant of an older text is
    /// not consent to the current one, so the App asks again.
    public struct Receipt: Equatable, Sendable {
        public let state: State
        public let recorded: Bool
        public let textVersion: String?
        public init(state: State, recorded: Bool, textVersion: String?) {
            self.state = state
            self.recorded = recorded
            self.textVersion = textVersion
        }
    }

    static func decodeReceipt(_ data: Data) throws -> Receipt {
        guard data.count <= 65_536 else { throw MessageHTTPFailure.invalidResponse }
        try validateUnambiguousJSON(data)
        let wire = try JSONDecoder().decode(ReceiptWire.self, from: data)
        guard wire.version == version else { throw MessageHTTPFailure.invalidResponse }
        guard wire.textVersion.map({ Request.valid($0, limit: 64) }) ?? true else { throw MessageHTTPFailure.invalidResponse }
        // A PUT answer may leave `recorded` out; a state that was just written is recorded.
        return Receipt(state: wire.state, recorded: wire.recorded ?? true, textVersion: wire.textVersion)
    }

    private struct ReceiptWire: Decodable {
        let version: String
        let state: State
        let recorded: Bool?
        let textVersion: String?
        enum CodingKeys: String, CodingKey { case version, state, recorded, textVersion = "consent_text_version" }
    }
}

/// Writes and reads the account's chat review consent. A refusal that retrying cannot change (400, 401, 403, 409) is told
/// apart from a server that could not answer (anything else, or no answer): the second is retried by the caller.
@MainActor
public final class LioChatReviewConsentClient {
    public enum Outcome: Equatable, Sendable {
        case accepted(LioChatReviewConsentWire.Receipt)
        case refused(status: Int)
    }

    private let send: @MainActor (LioChatReviewConsentWire.Request) async throws -> Outcome
    private let read: @MainActor () async throws -> Outcome

    public convenience init(timeline: LioTimelineHTTP) {
        self.init(send: { try await timeline.submitChatReviewConsent($0) }, read: { try await timeline.readChatReviewConsent() })
    }

    /// The seam tests (and previews) use to stand in for the network.
    public init(send: @escaping @MainActor (LioChatReviewConsentWire.Request) async throws -> Outcome,
                read: @escaping @MainActor () async throws -> Outcome) {
        self.send = send
        self.read = read
    }

    public func put(_ request: LioChatReviewConsentWire.Request) async throws -> Outcome { try await send(request) }

    public func current() async throws -> Outcome { try await read() }
}
