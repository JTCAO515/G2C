import CJMessageHTTP
import Foundation

/// Bound to one verified home and its selected chat. Local drafts stay separate from server history.
@MainActor struct LioChatArchive {
    struct Entry: Identifiable {
        fileprivate let reader: UUID
        fileprivate let serverID: String?
        let title: String?
        var id: Data { Data((serverID ?? "lio-original").utf8) }
        var original: Bool { serverID == nil }
    }

    struct Row: Identifiable {
        let id: Data
        let question: String?
        let answer: String?
        let state: LioTimelineWire.Message.State

        fileprivate init(_ message: LioTimelineWire.Message) {
            id = Data(message.id.utf8)
            question = LioPublicDisplay.permitsText(message.question) ? message.question : nil
            answer = LioPublicDisplay.permitsText(message.answer) ? message.answer : nil
            state = message.state
        }
    }

    struct Page {
        fileprivate let entry: Entry
        fileprivate let conversationID: String?
        fileprivate let cursor: String?
        let rows: [Row]
        var hasEarlier: Bool { cursor != nil }
    }

    let revision: UUID
    private let client: LioTimelineHTTP
    private let position: LioChatContinuity
    private let original: Data
    private let active: Data
    private let currentSession: @MainActor () -> Bool

    func isCurrent() -> Bool {
        currentSession() && (position.selectedID ?? original) == active
    }

    init(client: LioTimelineHTTP, position: LioChatContinuity, original: Data, active: Data,
         revision: UUID, isCurrent: @escaping @MainActor () -> Bool) {
        self.client = client
        self.position = position
        self.original = original
        self.active = active
        self.revision = revision
        self.currentSession = isCurrent
    }

    struct LocalDraft: Identifiable {
        let id: Data
        let text: String
    }

    func unsentDrafts() throws -> [LocalDraft] {
        guard isCurrent() else { throw MessageHTTPFailure.credentialsUnavailable }
        _ = try client.savedChats()
        return position.blankIDs.sorted { $0.lexicographicallyPrecedes($1) }.compactMap { key in
            guard key != active, position.firstQuestions[key] == nil,
                  let text = position.drafts[key], !text.isEmpty else { return nil }
            return LocalDraft(id: key, text: text)
        }
    }

    func entries() throws -> [Entry] {
        guard isCurrent() else {
            throw MessageHTTPFailure.credentialsUnavailable
        }
        // savedChats validates the account lease and accepted receipts. history() would reconcile first sends.
        var result = try client.savedChats().compactMap { chat -> Entry? in
            let id = Data(chat.id.utf8)
            guard id != active, position.localIDs[id].map({ Data($0.utf8) }) != active else { return nil }
            return Entry(reader: revision, serverID: chat.id, title: LioPublicDisplay.permitsText(chat.title) ? chat.title : nil)
        }
        if active != original { result.append(Entry(reader: revision, serverID: nil, title: nil)) }
        return result
    }

    private func requireVisible(_ entry: Entry) throws {
        try Task.checkCancellation()
        guard entry.reader == revision, try entries().contains(where: { $0.id == entry.id }) else {
            throw MessageHTTPFailure.credentialsUnavailable
        }
    }

    func read(_ entry: Entry, earlierThan previous: Page? = nil) async throws -> Page {
        try requireVisible(entry)
        if let previous {
            guard previous.entry.reader == revision, previous.entry.id == entry.id, previous.hasEarlier else {
                throw MessageHTTPFailure.invalidConfiguration
            }
        }
        // v1 resolves the original only. Pin its returned ID before loading older pages.
        let snapshot = try await client.timeline(conversationID: previous?.conversationID ?? entry.serverID,
                                                 before: previous?.cursor, version: entry.original ? .v1 : .v2)
        try requireVisible(entry)
        let existing = previous?.rows ?? []
        let seen = Set(existing.map(\.id))
        guard !snapshot.messages.contains(where: { seen.contains(Data($0.id.utf8)) }) else {
            throw MessageHTTPFailure.invalidResponse
        }
        return Page(entry: entry, conversationID: snapshot.conversationID, cursor: snapshot.nextBefore,
                    rows: snapshot.messages.map(Row.init) + existing)
    }
}
