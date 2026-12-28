import Foundation
import Observation

/// "How Lio sees you" (#2672): what the traveller told Lio, what Lio noticed and waits to have confirmed, and a copy
/// of the data to keep. Behind `G2CMeLioViewEnabled` (off unless the build says YES). The page takes its data through
/// the sources below; a part without a source, or whose service is off, is not shown.
enum LioMeLioViewFeature {
    static let infoKey = "G2CMeLioViewEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }
    static var enabledInBuild: Bool { enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) }
}

/// Something Lio noticed and has not been told is right.
struct LioNoticedItem: Identifiable, Equatable, Sendable {
    let id: String
    let text: String
    let times: Int
    let lastSeen: Date
    /// Changes when the service changes the item; an answer names the one it was given for.
    let revision: String
}

enum LioLioViewFailure: Error, Equatable {
    /// The service has this part switched off.
    case off
    /// The item changed or is gone since it was shown.
    case stale
    /// No answer, or one that does not say whether the request took effect.
    case unavailable
}

struct LioNoticedSource: Sendable {
    /// The signed-in account these closures act for.
    let owner: UUID
    let load: @MainActor @Sendable () async throws -> [LioNoticedItem]
    /// `action` identifies the traveller's answer: a retry of the same answer carries the same one.
    let answer: @MainActor @Sendable (_ item: LioNoticedItem, _ right: Bool, _ action: UUID) async throws -> Void
}

struct LioDataExportSource: Sendable {
    let owner: UUID
    let fetch: @MainActor @Sendable () async throws -> Data
}

struct LioMeLioViewSources: Sendable {
    var noticed: LioNoticedSource?
    var export: LioDataExportSource?
}

@MainActor @Observable final class LioNoticedModel {
    enum Problem: Equatable { case changed, unavailable }

    /// nil until a read has answered, and again when the service says the part is off.
    private(set) var items: [LioNoticedItem]?
    private(set) var answering: String?
    private(set) var problem: Problem?
    @ObservationIgnored private var source: LioNoticedSource?
    @ObservationIgnored private var revision = 0
    private struct Given: Hashable {
        let id: String
        let revision: String
        let right: Bool
    }
    /// Answers whose outcome is not known yet, so trying again is the same request.
    @ObservationIgnored private var actions: [Given: UUID] = [:]

    func load(_ source: LioNoticedSource?) async {
        if source?.owner != self.source?.owner {
            items = nil
            problem = nil
            actions = [:]
        }
        self.source = source
        revision += 1
        guard let source else { items = nil; return }
        let started = revision
        do {
            let read = try await source.load()
            guard started == revision, !Task.isCancelled else { return }
            items = read
        } catch LioLioViewFailure.off {
            if started == revision { items = nil }
        } catch {
            // What was last shown for this account stays.
        }
    }

    func answer(_ item: LioNoticedItem, right: Bool) async {
        guard let source, answering == nil, items?.contains(item) == true else { return }
        let given = Given(id: item.id, revision: item.revision, right: right)
        let action = actions[given] ?? UUID()
        actions[given] = action
        answering = item.id
        problem = nil
        defer { answering = nil }
        do {
            try await source.answer(item, right, action)
            guard source.owner == self.source?.owner else { return }
            actions[given] = nil
            // A read that began before the answer may still list the item.
            revision += 1
            items?.removeAll { $0.id == item.id }
        } catch LioLioViewFailure.stale {
            guard source.owner == self.source?.owner else { return }
            actions[given] = nil
            problem = .changed
            await load(self.source)
        } catch LioLioViewFailure.off {
            guard source.owner == self.source?.owner else { return }
            actions = [:]
            revision += 1
            items = nil
        } catch {
            guard source.owner == self.source?.owner else { return }
            problem = .unavailable
        }
    }
}

/// A copy of the account's data, held in a temporary file only for as long as the share sheet needs it.
@MainActor @Observable final class LioDataExportModel {
    enum State: Equatable {
        case idle, working
        case ready(URL)
        case failed
    }

    private(set) var state = State.idle
    /// False once the service has said exporting is off.
    private(set) var offered = true
    @ObservationIgnored private var attempt = 0
    @ObservationIgnored private let folder: URL

    init(folder: URL = FileManager.default.temporaryDirectory.appendingPathComponent("go2china-export", isDirectory: true)) {
        self.folder = folder
    }

    func prepare(_ source: LioDataExportSource) async {
        guard state != .working else { return }
        discard()
        attempt += 1
        let started = attempt
        state = .working
        do {
            let data = try await source.fetch()
            guard started == attempt, !Task.isCancelled else { return }
            try FileManager.default.createDirectory(
                at: folder,
                withIntermediateDirectories: true,
                attributes: [.posixPermissions: 0o700]
            )
            var excludedFolder = folder
            var folderValues = URLResourceValues()
            folderValues.isExcludedFromBackup = true
            try? excludedFolder.setResourceValues(folderValues)
            let file = folder.appendingPathComponent("Go2China-my-data.json")
            #if os(iOS)
            try data.write(to: file, options: [.atomic, .completeFileProtection])
            #else
            try data.write(to: file, options: .atomic)
            #endif
            var excludedFile = file
            var fileValues = URLResourceValues()
            fileValues.isExcludedFromBackup = true
            try? excludedFile.setResourceValues(fileValues)
            state = .ready(file)
        } catch LioLioViewFailure.off {
            guard started == attempt else { return }
            offered = false
            state = .idle
        } catch {
            guard started == attempt else { return }
            state = .failed
        }
    }

    /// Removes the file and gives up a preparation that is still running. Called when the page goes away.
    func discard() {
        attempt += 1
        try? FileManager.default.removeItem(at: folder)
        state = .idle
    }
}

#if os(iOS)
import SwiftUI

struct LioMeLioViewPage: View {
    let language: LioLanguage
    let sources: LioMeLioViewSources
    let memories: [LioUnderstandingMemoryItem]
    /// Opens the memory page, where saved memories are changed, paused and deleted; nil where the host has none.
    let manage: (@MainActor () -> Void)?
    @State private var noticed = LioNoticedModel()
    @State private var export = LioDataExportModel()

    var body: some View {
        List {
            Section {
                if memories.isEmpty {
                    note(language.text("Nothing saved yet.", "还没有记住的内容。"))
                }
                ForEach(memories) { item in
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                        Text(verbatim: item.text).font(.body).foregroundStyle(LioTheme.ink)
                        if !item.source.isEmpty { caption(item.source) }
                        if item.deactivated { caption(language.text("Deactivated", "已停用")) }
                    }
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityElement(children: .combine)
                }
                if let manage {
                    Button(language.text("Change, pause or delete", "修改、停用或删除")) { manage() }
                        .frame(minHeight: 44)
                        .accessibilityIdentifier("lio.me.lio-view.manage")
                }
            } header: {
                header(language.text("What you told me", "你告诉我的"))
            }
            .lioRow()
            if let items = noticed.items {
                Section {
                    if items.isEmpty {
                        note(language.text("Nothing waiting for you to confirm.", "没有等你确认的内容。"))
                    }
                    ForEach(items) { item in row(item) }
                    switch noticed.problem {
                    case .changed: note(language.text("This had changed. Here is the latest.", "这一条有变化，已显示最新的。"))
                    case .unavailable: note(language.text("Couldn’t save your answer. Try again.", "没能保存你的选择，请再试一次。"))
                    case nil: EmptyView()
                    }
                } header: {
                    header(language.text("What I noticed", "我注意到的"))
                }
                .lioRow()
            }
            if let source = sources.export, export.offered {
                Section {
                    switch export.state {
                    case .idle, .failed:
                        Button(language.text("Export my data", "导出我的数据")) {
                            Task { await export.prepare(source) }
                        }
                        .frame(minHeight: 44)
                        .accessibilityIdentifier("lio.me.lio-view.export")
                        if export.state == .failed {
                            note(language.text("Couldn’t prepare the file. Try again.", "没能准备好文件，请再试一次。"))
                        }
                    case .working:
                        HStack(spacing: 12) {
                            ProgressView()
                            Text(language.text("Preparing your file…", "正在准备文件…"))
                        }
                        .frame(minHeight: 44)
                    case .ready(let file):
                        ShareLink(item: file) {
                            Label(language.text("Save or share the file", "保存或分享文件"), systemImage: "square.and.arrow.up")
                        }
                        .frame(minHeight: 44)
                        .accessibilityIdentifier("lio.me.lio-view.export.share")
                        note(language.text("The file holds personal information. Choose carefully where it goes.",
                                           "文件里有你的个人信息，请留意保存或发给谁。"))
                    }
                } header: {
                    header(language.text("Your data", "你的数据"))
                }
                .lioRow()
            }
        }
        .lioPage()
        .navigationTitle(language.text("How Lio sees you", "Lio 眼中的你"))
        .navigationBarTitleDisplayMode(.inline)
        .task(id: sources.noticed?.owner) { await noticed.load(sources.noticed) }
        .onChange(of: sources.export?.owner) { _, _ in export.discard() }
        .onDisappear { export.discard() }
    }

    private func row(_ item: LioNoticedItem) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(verbatim: item.text).font(.body).foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
            caption(item.times == 1
                ? language.text("Seen once, last on \(day(item.lastSeen))", "见到 1 次，最后一次 \(day(item.lastSeen))")
                : language.text("Seen \(item.times) times, last on \(day(item.lastSeen))", "见到 \(item.times) 次，最后一次 \(day(item.lastSeen))"))
            HStack(spacing: LioTheme.Spacing.sm) {
                choice(language.text("That’s right", "对"), item, right: true)
                choice(language.text("That’s not right", "不对"), item, right: false)
                if noticed.answering == item.id { ProgressView() }
            }
            .disabled(noticed.answering != nil)
        }
        .padding(.vertical, 4)
    }

    private func choice(_ title: String, _ item: LioNoticedItem, right: Bool) -> some View {
        Button { Task { await noticed.answer(item, right: right) } } label: {
            Text(title).frame(minHeight: 44)
        }
        .buttonStyle(.bordered)
        .tint(LioTheme.vermilion)
    }

    private func day(_ date: Date) -> String {
        date.formatted(Date.FormatStyle(date: .abbreviated, time: .omitted,
                                        locale: Locale(identifier: language == .chinese ? "zh-Hans" : "en")))
    }

    private func header(_ text: String) -> some View {
        Text(text).font(.subheadline.weight(.semibold)).foregroundStyle(LioTheme.ink)
            .textCase(nil)
            .accessibilityAddTraits(.isHeader)
    }

    private func caption(_ text: String) -> some View {
        Text(verbatim: text).font(.caption).foregroundStyle(LioTheme.inkSecondary)
    }

    private func note(_ text: String) -> some View {
        Text(verbatim: text).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)
    }
}
#endif
