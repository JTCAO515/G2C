import Foundation
import HTTPTypes

/// The server's "too many people" answer to a send (58.2 overload protection): HTTP 503 with `X-G2C-Busy: server|user`,
/// `Retry-After: <seconds>` and, on Lio routes, `{"failure":"busy","retry_after":3,"busy":"server"}`.
/// A rejected write did nothing on the server, so the same message ID may be sent again as it was.
public struct LioBusyAdvice: Sendable, Equatable {
    public enum Scope: String, Sendable, Equatable { case server, user }

    /// What the server asked for, kept within 1…30 s (the server's default is 3 s when it says nothing usable).
    public let retryAfter: Duration
    public let scope: Scope

    public static let defaultRetryAfter: Duration = .seconds(3)
    public static let header = HTTPField.Name("X-G2C-Busy")!

    public init(retryAfter: Duration, scope: Scope) {
        self.retryAfter = retryAfter
        self.scope = scope
    }

    init(response: HTTPResponse, scope: Scope) {
        self.init(retryAfter: Self.retryAfter(in: response), scope: scope)
    }

    /// `server` or `user` when the response carries the busy header; anything else is not a busy answer.
    static func scope(of response: HTTPResponse) -> Scope? {
        response.headerFields[header].flatMap { Scope(rawValue: $0.lowercased()) }
    }

    /// Only an exact `{"failure":"busy", ...}` object counts when there is no header.
    static func bodyIsBusy(_ bytes: Data) -> Bool {
        guard let object = try? JSONSerialization.jsonObject(with: bytes) as? [String: Any],
              object["failure"] as? String == "busy" else { return false }
        return true
    }

    static func retryAfter(in response: HTTPResponse) -> Duration {
        guard let text = response.headerFields[.retryAfter], text.count <= 9,
              text.allSatisfy({ $0.isASCII && $0.isNumber }), let seconds = Int(text) else { return defaultRetryAfter }
        return .seconds(min(30, max(1, seconds)))
    }
}
