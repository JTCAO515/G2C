import Foundation

// MARK: - Encrypted Offline Outbound Queue (Solves `wifi_or_signal_dead_zone` Paradox; Spec §0 C3 & §8.2)

/// Strictly minimal queued item: ONLY canonical place_id, closed enums, and epoch seconds.
/// Zero GPS coordinates, zero free text, zero session tokens, zero user identifiers.
public struct LioLivePulseQueuedItem: Codable, Equatable, Sendable {
    public let placeID: String
    public let signalType: LioLivePulseSignalType
    public let signalValue: LioLivePulseSignalValue
    public let triggerSurface: LioLivePulseTriggerSurface
    public let queuedAtEpoch: TimeInterval

    enum CodingKeys: String, CodingKey {
        case placeID = "place_id"
        case signalType = "signal_type"
        case signalValue = "signal_value"
        case triggerSurface = "trigger_surface"
        case queuedAtEpoch = "queued_at_epoch"
    }

    public init(
        placeID: String,
        signalType: LioLivePulseSignalType,
        signalValue: LioLivePulseSignalValue,
        triggerSurface: LioLivePulseTriggerSurface,
        queuedAtEpoch: TimeInterval
    ) throws {
        guard LioLivePulsePlaceValidator.isValidCanonicalPlaceID(placeID) else {
            throw LioLivePulseValidationError.invalidPlaceID
        }
        guard signalType.allowedValues.contains(signalValue) else {
            throw LioLivePulseValidationError.signalValueMismatch
        }
        self.placeID = placeID
        self.signalType = signalType
        self.signalValue = signalValue
        self.triggerSurface = triggerSurface
        self.queuedAtEpoch = queuedAtEpoch
    }

    public func isExpired(at now: Date) -> Bool {
        let age = now.timeIntervalSince1970 - queuedAtEpoch
        if age < 0 { return false }
        return age > signalType.maxOfflineQueueAge
    }

    /// Materialize a flush submission carrying `offline_outbox_flush` and clamped queued age.
    public func toFlushSubmission(at now: Date) throws -> LioLivePulseSubmission? {
        guard !isExpired(at: now) else { return nil }
        let rawAge = max(0, Int(floor(now.timeIntervalSince1970 - queuedAtEpoch)))
        return try LioLivePulseSubmission(
            placeID: placeID,
            signalType: signalType,
            signalValue: signalValue,
            triggerSurface: .offlineOutboxFlush,
            proximityHint: .unknown,
            clientQueuedAgeSeconds: rawAge
        )
    }
}

public protocol LioLivePulseQueueStorage: Sendable {
    func loadItems() throws -> [LioLivePulseQueuedItem]
    func saveItems(_ items: [LioLivePulseQueuedItem]) throws
    func clearItems() throws
}

/// File-backed local persistence using `.completeUntilFirstUserAuthentication` & `isExcludedFromBackup = true`.
public final class LioLivePulseFileQueueStorage: LioLivePulseQueueStorage, @unchecked Sendable {
    public let fileURL: URL
    private let lock = NSLock()

    public init(fileURL: URL) {
        self.fileURL = fileURL
    }

    public func loadItems() throws -> [LioLivePulseQueuedItem] {
        try lock.withLock {
            guard FileManager.default.fileExists(atPath: fileURL.path) else {
                return []
            }
            let data = try Data(contentsOf: fileURL)
            return try JSONDecoder().decode([LioLivePulseQueuedItem].self, from: data)
        }
    }

    public func saveItems(_ items: [LioLivePulseQueuedItem]) throws {
        try lock.withLock {
            let parent = fileURL.deletingLastPathComponent()
            try FileManager.default.createDirectory(at: parent, withIntermediateDirectories: true)
            let data = try JSONEncoder().encode(items)
            #if os(iOS)
            try data.write(to: fileURL, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
            #else
            try data.write(to: fileURL, options: [.atomic])
            #endif
            var resourceValues = URLResourceValues()
            resourceValues.isExcludedFromBackup = true
            var mutableURL = fileURL
            try mutableURL.setResourceValues(resourceValues)
        }
    }

    public func clearItems() throws {
        try lock.withLock {
            if FileManager.default.fileExists(atPath: fileURL.path) {
                try FileManager.default.removeItem(at: fileURL)
            }
        }
    }
}

public final class LioLivePulseInMemoryQueueStorage: LioLivePulseQueueStorage, @unchecked Sendable {
    private let lock = NSLock()
    private var items: [LioLivePulseQueuedItem] = []

    public init(initial: [LioLivePulseQueuedItem] = []) {
        self.items = initial
    }

    public func loadItems() throws -> [LioLivePulseQueuedItem] {
        lock.withLock { items }
    }

    public func saveItems(_ items: [LioLivePulseQueuedItem]) throws {
        lock.withLock { self.items = items }
    }

    public func clearItems() throws {
        lock.withLock { items = [] }
    }
}

/// Bounded FIFO offline outbox (max 8 pure-enum items) with silent staleness drop on flush.
public actor LioLivePulseOfflineQueue {
    public static let maxItems: Int = 8

    private let storage: LioLivePulseQueueStorage
    private var items: [LioLivePulseQueuedItem]
    private var isFlushing: Bool = false
    private var generation: UInt64 = 0

    public init(storage: LioLivePulseQueueStorage = LioLivePulseInMemoryQueueStorage()) {
        self.storage = storage
        self.items = (try? storage.loadItems()) ?? []
    }

    public func pendingItems(at now: Date = Date()) -> [LioLivePulseQueuedItem] {
        items.filter { !$0.isExpired(at: now) }
    }

    public func count() -> Int {
        items.count
    }

    /// Enqueue one closed-enum item; deduplicates same `(place_id, signal_type)` and enforces FIFO cap 8.
    @discardableResult
    public func enqueue(
        placeID: String,
        signalType: LioLivePulseSignalType,
        signalValue: LioLivePulseSignalValue,
        triggerSurface: LioLivePulseTriggerSurface,
        at now: Date = Date()
    ) throws -> LioLivePulseQueuedItem {
        let item = try LioLivePulseQueuedItem(
            placeID: placeID,
            signalType: signalType,
            signalValue: signalValue,
            triggerSurface: triggerSurface,
            queuedAtEpoch: now.timeIntervalSince1970
        )
        items.removeAll { $0.isExpired(at: now) || ($0.placeID == placeID && $0.signalType == signalType) }
        items.append(item)
        if items.count > Self.maxItems {
            items.removeFirst(items.count - Self.maxItems)
        }
        try storage.saveItems(items)
        return item
    }

    /// Purge expired items (`queue_band > 20m`, structural `> 24h`) and attempt to send remaining items.
    /// Guarded against actor re-entrancy (`isFlushing`) and concurrent `clearAll()` (`generation`),
    /// preserving any new items enqueued while suspended at `await sender(...)`.
    /// Returns `(flushedCount, droppedExpiredCount, remainingCount)`.
    public func flush(
        at now: Date = Date(),
        sender: @Sendable (LioLivePulseSubmission) async -> Bool
    ) async -> (flushed: Int, droppedExpired: Int, remaining: Int) {
        guard !isFlushing else {
            return (0, 0, items.count)
        }
        isFlushing = true
        defer { isFlushing = false }

        let startGeneration = generation
        let snapshot = items
        var flushed = 0
        var droppedExpired = 0
        var removed: [LioLivePulseQueuedItem] = []

        for item in snapshot {
            if generation != startGeneration {
                return (flushed, droppedExpired, items.count)
            }
            if item.isExpired(at: now) {
                droppedExpired += 1
                removed.append(item)
                continue
            }
            guard let submission = try? item.toFlushSubmission(at: now) else {
                droppedExpired += 1
                removed.append(item)
                continue
            }
            let succeeded = await sender(submission)
            if generation != startGeneration {
                // clearAll() ran while suspended; never resurrect cleared items or overwrite disk.
                return (flushed, droppedExpired, items.count)
            }
            if succeeded {
                flushed += 1
                removed.append(item)
            }
        }

        if generation != startGeneration {
            return (flushed, droppedExpired, items.count)
        }

        if !removed.isEmpty {
            items.removeAll { candidate in
                removed.contains { $0 == candidate }
            }
            try? storage.saveItems(items)
        }
        return (flushed, droppedExpired, items.count)
    }

    public func clearAll() {
        generation &+= 1
        items = []
        try? storage.clearItems()
    }
}
