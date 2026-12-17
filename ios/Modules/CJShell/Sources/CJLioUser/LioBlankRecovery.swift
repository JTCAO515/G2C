import CJMessageHTTP
import Foundation

/// One presentation, bound to the old blank and the client that read this account's receipts.
@MainActor final class LioBlankRecovery: Identifiable {
    struct Choice: Identifiable, Equatable {
        fileprivate let presentation: UUID
        fileprivate let server: String?
        fileprivate let local: String
        let title: String?
        var original: Bool { server == nil }
        var id: Data { Data(local.utf8) }
    }

    struct Review {
        fileprivate let request: UUID
        fileprivate let choice: Choice
        fileprivate let server: String
        let question: String?
    }

    let id = UUID()
    let revision: UUID
    private let position: LioChatContinuity
    private let client: LioTimelineHTTP
    private let blank: Data
    private let original: Data
    private let isCurrent: @MainActor () -> Bool
    private let existing: @MainActor (String, String, String) -> LioChatSession
    private var request: UUID?
    private var closed = false

    init(position: LioChatContinuity, client: LioTimelineHTTP, blank: Data, original: Data,
         revision: UUID, isCurrent: @escaping @MainActor () -> Bool,
         existing: @escaping @MainActor (String, String, String) -> LioChatSession) {
        self.position = position
        self.client = client
        self.blank = blank
        self.original = original
        self.revision = revision
        self.isCurrent = isCurrent
        self.existing = existing
    }

    func revokeReview() {
        request = nil
    }

    func cancel() {
        closed = true
        revokeReview()
    }

    func choices() throws -> [Choice] {
        try Task.checkCancellation()
        guard !closed, isCurrent(), position.isUnsentBlank(blank), position.positionIssue == nil else {
            throw MessageHTTPFailure.credentialsUnavailable
        }
        let saved = try client.savedChats(requiringSettledFirstSends: true)
        var seen: Set<Data> = [original]
        var entries = [Choice]()
        for chat in saved {
            let key = Data(chat.id.utf8)
            let local = position.localIDs[key] ?? chat.id
            let alias = Data(local.utf8)
            guard key != blank, !position.blankIDs.contains(alias), seen.insert(alias).inserted else {
                throw MessageHTTPFailure.invalidResponse
            }
            entries.append(Choice(presentation: id, server: chat.id, local: local,
                                  title: LioPublicDisplay.permitsText(chat.title) ? chat.title : nil))
        }
        // A default chat has no first-send receipt. Only a nonempty signed read can confirm it.
        entries.append(Choice(presentation: id, server: nil, local: String(decoding: original, as: UTF8.self), title: nil))
        return entries
    }

    func review(_ choice: Choice) async throws -> Review? {
        guard try choices().contains(choice) else { throw MessageHTTPFailure.credentialsUnavailable }
        let token = UUID()
        request = token
        let page = try await client.timeline(conversationID: choice.server, version: choice.original ? .v1 : .v2)
        guard request == token else { throw CancellationError() }
        guard try choices().contains(choice) else { throw MessageHTTPFailure.credentialsUnavailable }
        guard let server = page.conversationID, let last = page.messages.last else { return nil }
        return Review(request: token, choice: choice, server: server,
                      question: LioPublicDisplay.permitsText(last.question) ? last.question : nil)
    }

    /// Synchronous confirmation. Preserve the blank's draft under its old ID and restore only the target's draft.
    func confirm(_ review: Review, session: LioSessionAvailability?, currentDraft: String) throws -> LioChatSession {
        guard session?.available == true, session?.revision == revision, request == review.request,
              currentDraft.utf8.elementsEqual(position.draft.utf8), try choices().contains(review.choice) else {
            throw MessageHTTPFailure.credentialsUnavailable
        }
        cancel()
        let choice = review.choice
        let chat = existing(review.server, choice.local, choice.title ?? "")
        try position.leaveBlank(blank, for: chat.id)
        return chat
    }
}

#if os(iOS)
import SwiftUI

struct LioBlankRecoverySheet: View {
    let recovery: LioBlankRecovery
    let language: LioLanguage
    let confirm: (LioBlankRecovery.Review) throws -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var choices: [LioBlankRecovery.Choice] = []
    @State private var checking: LioBlankRecovery.Choice?
    @State private var review: LioBlankRecovery.Review?
    @State private var failed = false
    @State private var saveFailed = false
    @State private var empty = false
    @State private var attempt = 0

    var body: some View {
        NavigationStack {
            List {
                Section {
                    Text(language.text("Your draft will stay separate in Settings → Past chats. Nothing will be sent.",
                                       "草稿会单独保留在「设置 → 旧对话」里，不会发送。"))
                }
                if let checking, let review {
                    Section(language.text("Continue this chat?", "要继续这段对话吗？")) {
                        Text(verbatim: title(checking)).font(.headline)
                        if let question = review.question {
                            Text(verbatim: question).lineLimit(5)
                        }
                        Button(language.text("Continue this chat", "确认继续这段对话")) {
                            do {
                                try confirm(review)
                                dismiss()
                            } catch {
                                self.review = nil
                                choices = []
                                saveFailed = true
                            }
                        }
                        .accessibilityIdentifier("lio.chat.resume.confirm")
                    }
                } else if saveFailed {
                    Text(language.text("Couldn’t continue. Close this window, check your draft and retry saving it if needed.",
                                       "暂时无法续接。请关闭窗口，核对草稿，如有提示请重试保存。"))
                } else if empty {
                    Text(language.text("There are no messages here to continue. Keep your draft and check Past chats in Settings for this account.",
                                       "这段对话里没有可续接的消息。草稿已保留，请到「设置 → 旧对话」核对当前账号的记录。"))
                } else if failed {
                    Text(language.text("Couldn’t confirm a chat. Your draft is still here. Check your account and connection, then try again or choose another chat.",
                                       "暂时无法确认对话。草稿仍在。请检查账号和网络后重试，或选择其他对话。"))
                } else if checking != nil || choices.isEmpty {
                    ProgressView()
                }
                if !choices.isEmpty {
                    Section(language.text("Choose a chat to check", "选择要核对的对话")) {
                        ForEach(choices) { choice in
                            Button {
                                recovery.revokeReview()
                                review = nil
                                failed = false
                                empty = false
                                checking = choice
                                attempt += 1
                            } label: {
                                Text(verbatim: title(choice))
                            }
                            .disabled(checking == choice && !failed && !empty)
                        }
                    }
                }
            }
            .navigationTitle(language.text("Continue a chat", "继续已有对话"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(language.text("Cancel", "取消")) {
                        recovery.cancel()
                        dismiss()
                    }
                }
            }
            .task(id: attempt) {
                do {
                    if let checking {
                        let result = try await recovery.review(checking)
                        try Task.checkCancellation()
                        review = result
                        empty = result == nil
                    } else {
                        choices = try recovery.choices()
                    }
                } catch {
                    if !Task.isCancelled { failed = true }
                }
            }
        }
        .onDisappear { recovery.cancel() }
    }

    private func title(_ choice: LioBlankRecovery.Choice) -> String {
        if choice.original { return language.text("Check the original chat", "核对最早的对话") }
        return choice.title ?? language.text("Untitled chat", "未命名对话")
    }
}
#endif
