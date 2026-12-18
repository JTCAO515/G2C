import CJLioUser
import CJMemoryClient
import Foundation
import Observation

/// "Delete all" on Me (#2672): the existing single deletion, repeated. It has no deletion path of its own.
@MainActor enum LioUnderstandingClearLoop {
    /// `remaining` reads the saved memory ids that are left (nil when they could not be read). `delete` runs one
    /// existing deletion and is true only when the service confirmed Lio stopped using that memory.
    static func run(limit: Int = 500,
                    remaining: () async -> [String]?,
                    delete: (String) async -> Bool) async -> LioUnderstandingClearResult {
        var deleted: Set<Data> = []
        for _ in 0..<limit {
            guard !Task.isCancelled, let ids = await remaining() else { return .stopped(remaining: nil) }
            guard let next = ids.first else { return .cleared }
            // A confirmed deletion that is listed again is not retried: stop and say so.
            guard !deleted.contains(Data(next.utf8)) else { return .stopped(remaining: ids.count) }
            guard await delete(next) else { return .stopped(remaining: ids.count) }
            deleted.insert(Data(next.utf8))
        }
        return .stopped(remaining: nil)
    }
}

/// The Me card's view of the account's saved memories (#2672), on the same `TypedMemoryContainerHost` as the memory
/// page. It keeps no copy of any memory: what it shows is what the host is presenting right now, so an account change,
/// backgrounding or another page taking the host hides the card's memories exactly as it hides the page's.
@MainActor @Observable public final class LioUnderstandingMemoryController: LioUnderstandingMemoryControlling {
    @ObservationIgnored private let host: TypedMemoryContainerHost
    @ObservationIgnored private let language: @MainActor () -> ShellLanguage
    @ObservationIgnored private var surface: TypedMemorySurface?
    /// Pages read in one appearance. More than this and the card says so by leaving the rest to the memory page.
    private static let maximumPages = 20
    private var stoppedAtPageLimit = false

    public init(host: TypedMemoryContainerHost, language: @escaping @MainActor () -> ShellLanguage) {
        self.host = host
        self.language = language
    }

    public var state: LioUnderstandingMemoryState {
        switch host.items {
        case .unconfigured, .loading: return .loading
        case .failed: return .failed
        case .loaded(let reads):
            let language = language()
            let items = reads.filter { Self.saved($0) }.map { read in
                let value = read.item.value
                return LioUnderstandingMemoryItem(
                    id: value.command.item_id, text: value.command.text,
                    category: LioMemoryCategory(slot: value.command.slot).title(language),
                    recordedAt: value.recorded_at, deactivated: value.status == .disabled,
                    source: LioMemoryCopy.summary(recordedAt: value.recorded_at, longTerm: read.item.scope == .longTerm,
                                                  language: language))
            }
            // The card has stopped reading. No saved item in this prefix does not mean an empty list.
            if items.isEmpty, stoppedAtPageLimit, host.hasMore { return .failed }
            return .loaded(items, complete: !host.hasMore)
        }
    }

    public func appear() async {
        guard let entered = host.enterSurface() else { return }
        surface = entered
        stoppedAtPageLimit = false
        await host.loadItems(surface: entered)
        for _ in 1..<Self.maximumPages {
            guard !Task.isCancelled, host.hasMore else { return }
            await host.loadItems(surface: entered, more: true)
        }
        guard surface == entered, !Task.isCancelled else { return }
        stoppedAtPageLimit = host.hasMore
    }

    public func disappear() {
        host.leaveSurface(surface)
        surface = nil
    }

    public func prepareDeletion(of id: String) async -> Bool {
        guard let entered = host.enterSurface() else { return false }
        surface = entered
        return await prepare(id, surface: entered)
    }

    public func clearAll() async -> LioUnderstandingClearResult {
        let result = await LioUnderstandingClearLoop.run(remaining: { [self] in
            await savedIDs()
        }, delete: { [self] id in
            await deleteOne(id)
        })
        disappear()
        return result
    }

    private func prepare(_ id: String, surface: TypedMemorySurface) async -> Bool {
        await host.loadDetail(itemID: id, surface: surface)
        do {
            try host.prepareErasure(surface: surface)
            return true
        } catch {
            return false
        }
    }

    /// Every id that is still saved, deactivated ones included, read to the last page. Nil when a page could not be
    /// read or the list did not end, so "none left" is never said about a list that was only partly read.
    private func savedIDs() async -> [String]? {
        guard !Task.isCancelled, let entered = host.enterSurface() else { return nil }
        surface = entered
        await host.loadItems(surface: entered)
        for _ in 0..<500 {
            guard !Task.isCancelled else { return nil }
            guard case .loaded(let reads) = host.items else { return nil }
            if !host.hasMore {
                return reads.filter { Self.saved($0) }.map { $0.item.value.command.item_id }
            }
            await host.loadItems(surface: entered, more: true)
        }
        return nil
    }

    /// One existing deletion, to the end: the next memory is not started until the service says this one's online
    /// cleanup is complete. A record that already exists for it, a refusal or an unknown answer stops here.
    private func deleteOne(_ id: String) async -> Bool {
        guard !Task.isCancelled, let surface, await prepare(id, surface: surface), !Task.isCancelled,
              let model = host.erasurePresentation,
              let inventory = model.prepareOriginals() else { return false }
        await model.perform(inventory)
        guard host.erasurePresentation === model,
              !model.originals.contains(where: { Data($0.itemID.utf8) == Data(id.utf8) }),
              let work = model.prepareSubmission(acknowledged: true) else { return false }
        await model.perform(work)
        guard host.erasurePresentation === model, model.knownStopped else { return false }
        let complete = await Self.waitForOnlineCleanup(model, host: host)
        // Cancelled: the card is gone and another page may hold the host now. This device's records for the
        // stopped deletion stay until the traveller opens it under the memory page's deletion records.
        guard !Task.isCancelled, host.erasurePresentation === model else { return false }
        host.clearErasedLocalContent()
        return complete
    }

    private static func waitForOnlineCleanup(_ model: MemoryErasurePresentation,
                                             host: TypedMemoryContainerHost) async -> Bool {
        for _ in 0..<15 {
            guard host.erasurePresentation === model else { return false }
            if model.progressIsCurrent, let progress = model.progress {
                if progress.onlineComplete { return true }
                if progress.phase == .blocked || progress.phase == .failed { return false }
            }
            do { try await Task.sleep(for: .seconds(3)) } catch { return false }
            guard let query = model.prepareQuery() else { return false }
            await model.perform(query)
            guard case .known = model.state else { return false }
        }
        return model.progressIsCurrent && model.progress?.onlineComplete == true
    }

    private static func saved(_ read: TypedMemoryRead) -> Bool {
        let status = read.item.value.status
        return status == .active || status == .disabled
    }
}
