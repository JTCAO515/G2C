#if os(iOS)
import SwiftUI

struct LioChatArchiveLink: View {
    let archive: LioChatArchive?
    let language: LioLanguage

    var body: some View {
        if let archive {
            Section {
                NavigationLink {
                    LioChatArchiveIndex(archive: archive, language: language)
                        .id(archive.revision)
                } label: {
                    Label(language.text("Past chats (read only)", "旧对话（只读）"), systemImage: "clock")
                }
                .accessibilityIdentifier("lio.archive")
            }
            .lioRow()
        }
    }
}

private struct LioChatArchiveIndex: View {
    let archive: LioChatArchive
    let language: LioLanguage
    @Environment(\.scenePhase) private var phase
    @State private var entries: [LioChatArchive.Entry]?
    @State private var drafts: [LioChatArchive.LocalDraft] = []
    @State private var failed = false
    @State private var attempt = 0

    var body: some View {
        List {
            if phase != .active || !archive.isCurrent() {
                Text(language.text("Session unavailable. Reopen Settings.", "会话不可用，请重新打开设置。"))
            } else if failed {
                Text(language.text("Couldn’t read the chat list.", "暂时打不开旧对话列表。"))
                Button(language.text("Try again", "重试")) { attempt += 1 }
            } else if let entries {
                if !drafts.isEmpty {
                    Section(language.text("Unsent drafts on this device", "本机未发送的草稿")) {
                        ForEach(drafts) { draft in
                            Text(verbatim: draft.text).textSelection(.enabled)
                        }
                    }
                }
                if entries.isEmpty && drafts.isEmpty {
                    Text(language.text("No past chats found on this device.", "本机没有找到其他对话。"))
                        .accessibilityIdentifier("lio.archive.empty")
                } else {
                    Section {
                        ForEach(entries) { entry in
                            NavigationLink {
                                LioChatArchiveDetail(archive: archive, entry: entry, language: language)
                                    .id(entry.id)
                                    .id(archive.revision)
                            } label: {
                                Text(verbatim: entry.original ? language.text("Check the original chat", "查看最早的对话")
                                     : entry.title ?? language.text("Untitled chat", "未命名对话"))
                                    .lineLimit(3)
                            }
                        }
                    }
                    Section {
                        Text(language.text("Only chats available to this account on this device are listed. Opening one won’t change your current chat.",
                                           "这里只列出当前账号在本机可查的旧对话。查看时不会切换当前对话。"))
                            .font(.footnote)
                            .foregroundStyle(LioTheme.ink)
                            .fixedSize(horizontal: false, vertical: true)
                            .accessibilityIdentifier("lio.archive.notice")
                            .lioRow()
                    }
                }
            } else { ProgressView() }
        }
        .lioPage()
        .navigationTitle(language.text("Past chats", "旧对话"))
        .navigationBarTitleDisplayMode(.inline)
        .task(id: attempt) {
            failed = false
            do {
                entries = try archive.entries()
                drafts = try archive.unsentDrafts()
            }
            catch { failed = true }
        }
    }
}

private struct LioChatArchiveDetail: View {
    let archive: LioChatArchive
    let entry: LioChatArchive.Entry
    let language: LioLanguage
    @Environment(\.scenePhase) private var phase
    @State private var page: LioChatArchive.Page?
    @State private var request = 0
    @State private var loading = true
    @State private var failed = false

    var body: some View {
        List {
            if phase != .active || !archive.isCurrent() {
                Text(language.text("Session unavailable. Reopen Settings.", "会话不可用，请重新打开设置。"))
            } else {
                Text(language.text("Read only · Text messages only", "只读 · 仅显示文字消息"))
                    .foregroundStyle(LioTheme.ink)
                    .lioRow()
                if loading {
                    ProgressView()
                } else if failed {
                    Text(language.text("Couldn’t load these messages.", "暂时看不到这部分消息。"))
                        .accessibilityIdentifier("lio.archive.failure")
                    Button(language.text("Try again", "重试")) { loading = true; request += 1 }
                } else if page?.hasEarlier == true {
                    Button(language.text("Earlier messages", "更早的消息")) { loading = true; request += 1 }
                }
                if let page {
                    if page.rows.isEmpty {
                        Text(language.text("No messages in this chat.", "这段对话没有消息。"))
                    }
                    ForEach(page.rows) { row in
                        VStack(alignment: .leading, spacing: 8) {
                            Text(language.text("You", "你")).font(.caption.bold())
                            Text(verbatim: row.question ?? withheld)
                            Text("Lio").font(.caption.bold())
                            if let answer = row.answer {
                                if !answer.isEmpty { Text(verbatim: answer) }
                            } else { Text(withheld) }
                            switch row.state {
                            case .completed:
                                if row.answer == "" { Text(language.text("No text reply.", "没有文字回复。")) }
                            case .answering, .waiting:
                                Text(language.text("Reply incomplete.", "回复尚未完成。"))
                            case .serviceLimit, .unavailable:
                                Text(language.text("Reply unavailable.", "未能取得回复。"))
                            }
                        }
                        .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
        }
        .lioPage()
        .navigationTitle(language.text("Read only", "只读"))
        .navigationBarTitleDisplayMode(.inline)
        .task(id: request) {
            guard loading else { return }
            await load()
        }
    }

    private var withheld: String { language.text("Text unavailable.", "这段文字无法显示。") }

    private func load() async {
        failed = false
        do {
            let result = try await archive.read(entry, earlierThan: page)
            try Task.checkCancellation()
            guard archive.isCurrent() else { return }
            page = result
        } catch {
            if Task.isCancelled { return }
            failed = true
        }
        loading = false
    }
}
#endif
