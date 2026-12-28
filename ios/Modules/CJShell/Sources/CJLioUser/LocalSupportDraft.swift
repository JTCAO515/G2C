import Foundation
import Observation

@MainActor public struct LocalSupportDraftStorage {
    let load: () throws -> String?
    let save: (String) throws -> Void
    let clear: () throws -> Void
    let loadAsync: (@Sendable () async throws -> String?)?
    let saveAsync: (@Sendable (String) async throws -> Void)?
    let clearAsync: (@Sendable () async throws -> Void)?

    var usesAsyncPersistence: Bool {
        loadAsync != nil && saveAsync != nil && clearAsync != nil
    }

    public init(load: @escaping () throws -> String?, save: @escaping (String) throws -> Void,
                clear: @escaping () throws -> Void) {
        self.load = load
        self.save = save
        self.clear = clear
        self.loadAsync = nil
        self.saveAsync = nil
        self.clearAsync = nil
    }

    init(
        load: @escaping () throws -> String?,
        save: @escaping (String) throws -> Void,
        clear: @escaping () throws -> Void,
        loadAsync: @escaping @Sendable () async throws -> String?,
        saveAsync: @escaping @Sendable (String) async throws -> Void,
        clearAsync: @escaping @Sendable () async throws -> Void
    ) {
        self.load = load
        self.save = save
        self.clear = clear
        self.loadAsync = loadAsync
        self.saveAsync = saveAsync
        self.clearAsync = clearAsync
    }
}

@MainActor @Observable
final class LocalSupportDraft {
    enum Problem { case tooLong, tooLarge, cannotLoad, cannotSave, cannotClear }

    static let limit = 1000
    /// #2906: characters are grapheme clusters of any length; this keeps a saved draft well inside the file limit.
    static let byteLimit = 16_000
    static let defaultSaveDebounce: Duration = .milliseconds(400)

    private let storage: LocalSupportDraftStorage
    @ObservationIgnored private let saveDebounce: Duration
    private(set) var text = ""
    private(set) var canEdit = false
    private(set) var problem: Problem?
    private var clearFailed = false

    @ObservationIgnored private var pendingSaveText: String?
    @ObservationIgnored private var saveDebounceDeadline: ContinuousClock.Instant?
    @ObservationIgnored private var debounceTask: Task<Void, Never>?
    @ObservationIgnored private var debounceTaskID: UInt64 = 0
    @ObservationIgnored private(set) var scheduledDebounceTaskCount = 0
    @ObservationIgnored private var activeIOTask: Task<Void, Never>?
    @ObservationIgnored private var activeIOTaskID: UInt64 = 0
    @ObservationIgnored private var queuedOperation: PendingAsyncOp?
    @ObservationIgnored private var ioGeneration: UInt64 = 0

    private enum PendingAsyncOp {
        case save(String)
        case clear
    }

    var canClear: Bool { canEdit && (!text.isEmpty || clearFailed) }

    init(storage: LocalSupportDraftStorage, saveDebounce: Duration = LocalSupportDraft.defaultSaveDebounce) {
        self.storage = storage
        self.saveDebounce = saveDebounce
    }

    func load() {
        guard !canEdit else { return }
        do {
            let previous = try storage.load()
            guard previous?.count ?? 0 <= Self.limit else {
                problem = .cannotLoad
                return
            }
            text = previous ?? ""
            canEdit = true
            problem = nil
        } catch {
            problem = .cannotLoad
        }
    }

    /// Loads off `@MainActor` when the backing storage provides async serial I/O, falling back
    /// cleanly to synchronous `load()` for unit-test stubs.
    func loadAsync() async {
        guard !canEdit else { return }
        guard let loadAsync = storage.loadAsync else {
            load()
            return
        }
        let startGeneration = ioGeneration
        do {
            let previous = try await loadAsync()
            guard !Task.isCancelled, !canEdit, ioGeneration == startGeneration else { return }
            guard previous?.count ?? 0 <= Self.limit else {
                problem = .cannotLoad
                return
            }
            text = previous ?? ""
            canEdit = true
            problem = nil
        } catch is CancellationError {
            return
        } catch {
            if ioGeneration == startGeneration {
                problem = .cannotLoad
            }
        }
    }

    func edit(_ value: String) {
        guard canEdit else { return }
        guard value.count <= Self.limit else {
            problem = .tooLong
            return
        }
        // An edit that does not grow the bytes is always allowed, so a longer draft migrated from before #2906 can
        // be shortened step by step instead of only cleared.
        guard value.utf8.count <= max(Self.byteLimit, text.utf8.count) else {
            problem = .tooLarge
            return
        }
        text = value
        if value.isEmpty {
            clear()
            return
        }
        if storage.usesAsyncPersistence {
            scheduleDebouncedAsyncSave(value)
            return
        }
        do {
            try storage.save(value)
            clearFailed = false
            problem = nil
        } catch {
            problem = .cannotSave
        }
    }

    func clear() {
        guard canEdit else { return }
        if storage.usesAsyncPersistence {
            cancelDebouncedSave()
            text = ""
            enqueueAsync(.clear)
            return
        }
        do {
            try storage.clear()
            text = ""
            clearFailed = false
            problem = nil
        } catch {
            clearFailed = true
            problem = .cannotClear
        }
    }

    /// Flushes any debounced draft immediately onto the serial background queue.
    func flush() {
        guard storage.usesAsyncPersistence, let value = pendingSaveText else { return }
        cancelDebouncedSave()
        enqueueAsync(.save(value))
    }

    /// Synchronously persists any pending debounced edit or queued clear operation on backgrounding
    /// (`scenePhase != .active` / `willResignActive`) or view dismissal so emergency drafts typed within
    /// the 400ms debounce window are never silently dropped if `self` deinits before an async Task runs.
    /// Runs through `storage.save`/`storage.clear` which enforce `LocalSupportDraftSerialQueue.sync` + `clearEpoch`.
    func flushSynchronously() {
        let pendingOp: PendingAsyncOp?
        if let value = pendingSaveText {
            cancelDebouncedSave()
            pendingOp = .save(value)
        } else if let queued = queuedOperation {
            queuedOperation = nil
            pendingOp = queued
        } else if activeIOTask != nil {
            pendingOp = text.isEmpty ? .clear : .save(text)
        } else {
            return
        }
        guard let op = pendingOp else { return }
        ioGeneration &+= 1
        activeIOTaskID &+= 1
        activeIOTask?.cancel()
        activeIOTask = nil
        queuedOperation = nil
        switch op {
        case .save(let value):
            do {
                try storage.save(value)
                clearFailed = false
                problem = nil
            } catch {
                problem = .cannotSave
            }
        case .clear:
            do {
                try storage.clear()
                clearFailed = false
                problem = nil
            } catch {
                clearFailed = true
                problem = .cannotClear
            }
        }
    }

    /// Deterministic test hook: awaits any pending debounce timer and queued off-main-actor I/O.
    func awaitPendingOperations() async {
        while let task = debounceTask {
            await task.value
        }
        while let task = activeIOTask {
            await task.value
        }
    }

    private func cancelDebouncedSave() {
        pendingSaveText = nil
        saveDebounceDeadline = nil
        debounceTaskID &+= 1
        debounceTask?.cancel()
        debounceTask = nil
    }

    private func scheduleDebouncedAsyncSave(_ value: String) {
        pendingSaveText = value
        saveDebounceDeadline = ContinuousClock.now.advanced(by: saveDebounce)
        guard debounceTask == nil else { return }
        scheduledDebounceTaskCount += 1
        debounceTaskID &+= 1
        let taskID = debounceTaskID
        debounceTask = Task { @MainActor [weak self] in
            defer {
                if let self, self.debounceTaskID == taskID {
                    self.debounceTask = nil
                }
            }
            while let self, !Task.isCancelled, self.debounceTaskID == taskID,
                  let deadline = self.saveDebounceDeadline {
                let now = ContinuousClock.now
                if now >= deadline {
                    self.saveDebounceDeadline = nil
                    break
                }
                do {
                    try await Task.sleep(for: deadline - now)
                } catch {
                    return
                }
            }
            guard !Task.isCancelled, let self, self.debounceTaskID == taskID, let value = self.pendingSaveText else { return }
            self.pendingSaveText = nil
            self.enqueueAsync(.save(value))
        }
    }

    private func enqueueAsync(_ op: PendingAsyncOp) {
        ioGeneration &+= 1
        let initialGeneration = ioGeneration
        queuedOperation = op
        guard activeIOTask == nil else { return }
        // Capture `storage` and the first queued operation by value so an immediate view teardown / deinit
        // after `flush()` or `clear()` still completes persistence while honoring the storage's `clearEpoch` fence.
        let storage = self.storage
        let firstOp = op
        queuedOperation = nil
        activeIOTaskID &+= 1
        let taskID = activeIOTaskID
        activeIOTask = Task { @MainActor [weak self] in
            defer {
                if let self, self.activeIOTaskID == taskID {
                    self.activeIOTask = nil
                }
            }
            var currentOp: PendingAsyncOp? = firstOp
            var currentGen = initialGeneration
            while !Task.isCancelled, let next = currentOp {
                switch next {
                case .save(let value):
                    guard let saveAsync = storage.saveAsync else { break }
                    do {
                        try await saveAsync(value)
                        if let self, self.ioGeneration == currentGen {
                            self.clearFailed = false
                            self.problem = nil
                        }
                    } catch is CancellationError {
                        return
                    } catch {
                        if let self, self.ioGeneration == currentGen {
                            self.problem = .cannotSave
                        }
                    }
                case .clear:
                    guard let clearAsync = storage.clearAsync else { break }
                    do {
                        try await clearAsync()
                        if let self, self.ioGeneration == currentGen {
                            self.clearFailed = false
                            self.problem = nil
                        }
                    } catch is CancellationError {
                        return
                    } catch {
                        if let self, self.ioGeneration == currentGen {
                            self.clearFailed = true
                            self.problem = .cannotClear
                        }
                    }
                }
                guard let self, let queued = self.queuedOperation else { break }
                self.queuedOperation = nil
                currentOp = queued
                currentGen = self.ioGeneration
            }
        }
    }
}
