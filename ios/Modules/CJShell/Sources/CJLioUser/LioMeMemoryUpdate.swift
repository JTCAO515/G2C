import CJStrictJSON
import Foundation

/// Only the account-level timestamp survives deleting the last memory. A row's recorded_at is its creation date.
enum LioMeMemoryUpdate: Equatable {
    typealias Owner = LioProfileSetupClient.Owner
    case unknown
    case changed(Owner, Date)
    case failed(Owner)

    private enum Policy: StrictJSONPolicy {
        static let failure = LioProfileFailure.unavailable
        static let requiresObjectRoot = true
        static let maximumDepth = 3
    }

    static func decode(_ data: Data, requestID: String) throws -> Date? {
        var reader = StrictJSONReader<Policy>(bytes: Array(data))
        guard case .object(let fields) = try reader.document(), fields.count == 3,
              case .string("ME-MEMORY-UPDATES.1") = fields["version"],
              case .string(let trace) = fields["request_id"], UUID(uuidString: trace) != nil,
              trace == requestID, let stamp = fields["memory_updated_at"] else { throw LioProfileFailure.unavailable }
        if case .null = stamp { return nil }
        guard case .string(let value) = stamp,
              value.wholeMatch(of: /[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{6}\+00:00/) != nil
        else { throw LioProfileFailure.unavailable }
        let date = try Date(value, strategy: Date.ISO8601FormatStyle(includingFractionalSeconds: true))
        // Foundation accepts some nonexistent calendar dates by rolling them into the next month.
        guard date.ISO8601Format().prefix(19) == value.prefix(19) else { throw LioProfileFailure.unavailable }
        return date
    }

    @MainActor static func read(owner: Owner, using load: @MainActor () async throws -> Date?) async -> Self {
        do {
            guard let date = try await load(), !Task.isCancelled else { return .unknown }
            return .changed(owner, date)
        } catch is CancellationError {
            return .unknown
        } catch {
            return .failed(owner)
        }
    }

    func label(profile: Date?, owner: Owner?, language l: LioLanguage, timeZone: TimeZone = .current) -> String? {
        func stamp(_ date: Date) -> String { LioMeUnderstanding.timestamp(date, timeZone: timeZone) }
        if case .changed(let account, let date) = self, account == owner {
            if let profile {
                let latest = stamp(max(profile, date))
                return l.text("Updated \(latest)", "更新于 \(latest)")
            }
            return l.text("Memories updated \(stamp(date))", "记忆更新于 \(stamp(date))")
        }
        let profileLine = profile.map { l.text("Profile updated \(stamp($0))", "资料更新于 \(stamp($0))") }
        if case .failed(let account) = self, account == owner {
            let message = l.text("Memory update time unavailable", "暂时无法获取记忆更新时间")
            return [profileLine, message].compactMap { $0 }.joined(separator: "\n")
        }
        return profileLine
    }
}

/// An empty list or a timestamp cannot settle a deletion, even after the same account reconnects.
struct LioMeClearReview: Equatable {
    let owner: LioProfileSetupClient.Owner?
    let action: Data?
    private let awaitingList: Bool

    init?(_ result: LioUnderstandingClearResult, owner: LioProfileSetupClient.Owner?, action: Data?) {
        guard result != .cleared else { return nil }
        awaitingList = result == .awaitingList && action == nil
        self.owner = owner
        self.action = action
    }

    func waiting(owner current: LioProfileSetupClient.Owner?, confirmed: Data?,
                 after list: LioUnderstandingMemoryState? = nil) -> Bool {
        guard current == owner else { return false }
        if awaitingList, case .loaded(_, complete: true) = list { return false }
        return action == nil || action != confirmed
    }
}
