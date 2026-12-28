import CJMessageHTTP
import Foundation
import Observation

public struct LioChatSession: Identifiable, Sendable {
    public let id: Data
    public let title: String
    let service: LioService
    let trips: LioChatTrips?
    /// Only the signed restore path supplies this after the SDK proves the
    /// first question never became an accepted message. Unknown stays read-only.
    let restoredUnsentFirst: LioQuestion?

    public init(id: String, title: String, service: LioService) {
        self.init(id: id, title: title, service: service, trips: nil)
    }

    init(id: String, title: String, service: LioService, trips: LioChatTrips?, restoredUnsentFirst: LioQuestion? = nil) {
        self.id = Data(id.utf8)
        self.title = title
        self.service = service
        self.trips = trips
        self.restoredUnsentFirst = restoredUnsentFirst
    }
}

@MainActor @Observable
final class LioChatTrips {
    var plan: LioTripPlan?

    init(plan: LioTripPlan? = nil) { self.plan = plan }
}

/// Position and draft only; restoring it grants no sending or account authority.
@MainActor @Observable public final class LioChatContinuity {
    var selectedID: Data? { didSet { positionChanged() } }
    var draft = "" { didSet { positionChanged() } }
    var drafts: [Data: String] = [:] { didSet { positionChanged() } }
    var retainedUnsent: [Data: [LioQuestion]] = [:] { didSet { positionChanged() } }
    var firstQuestions: [Data: LioQuestion] = [:] { didSet { positionChanged() } }
    var localIDs: [Data: String] = [:] { didSet { positionChanged() } }
    var blankIDs: Set<Data> = [] { didSet { positionChanged() } }
    private(set) var positionIssue: LioPositionSaveIssue?
    static let draftDebounceDuration: Duration = .milliseconds(1500)
    private enum PositionWriter {
        case sync(@MainActor (Data) throws -> Void)
        case async(
            asynchronous: @Sendable (Data) async throws -> Void,
            synchronousFallback: (@MainActor (Data) throws -> Void)?
        )
    }
    @ObservationIgnored private var positionWriter: PositionWriter?
    @ObservationIgnored private var replacingPosition = false
    @ObservationIgnored private let draftDebounce: Duration
    @ObservationIgnored private var draftFlushTask: Task<Void, Never>?
    @ObservationIgnored private var draftFlushTaskID: UInt64 = 0
    @ObservationIgnored private var pendingDraftFlushDeadline: ContinuousClock.Instant?
    @ObservationIgnored private var hasPendingDraftWrite = false
    @ObservationIgnored private var pendingAsyncSnapshot: LioChatPositionSnapshot?
    @ObservationIgnored private var asyncWriteTask: Task<Void, Never>?
    @ObservationIgnored private var asyncWriteLoopID: UUID?
    @ObservationIgnored private var writeGeneration: UInt64 = 0
    @ObservationIgnored private(set) var scheduledDebounceTaskCount = 0

    public init() {
        self.draftDebounce = Self.draftDebounceDuration
    }

    init(draftDebounce: Duration) {
        self.draftDebounce = draftDebounce
    }

    /// The authenticated App root supplies the existing owner-bound encrypted store.
    public func bindPositionWriter(_ writer: @escaping @MainActor (Data) throws -> Void) {
        cancelInFlightAsyncWrites()
        positionWriter = .sync(writer)
    }

    /// Binds an off-main-actor serial persistence writer so draft/position encryption and disk I/O
    /// never block `@MainActor` during typing or background flushes.
    public func bindAsyncPositionWriter(
        _ writer: @escaping @Sendable (Data) async throws -> Void,
        synchronousFallback: (@MainActor (Data) throws -> Void)? = nil
    ) {
        cancelInFlightAsyncWrites()
        positionWriter = .async(asynchronous: writer, synchronousFallback: synchronousFallback)
    }

    /// Cancels all pending debounced flushes and in-flight background writes and detaches the writer.
    /// Must be called on sign-out, account switch, or session/host invalidation.
    public func invalidate() {
        cancelPendingDraftFlush()
        hasPendingDraftWrite = false
        cancelInFlightAsyncWrites()
        positionWriter = nil
    }

    /// True when a debounced draft write, queued snapshot, or in-flight async write has not yet settled.
    public var hasPendingPositionWork: Bool {
        hasPendingDraftWrite || pendingAsyncSnapshot != nil || asyncWriteTask != nil
    }

    public func flushPosition() {
        guard !replacingPosition, hasPendingDraftWrite else { return }
        retryKeepingPosition()
    }

    /// Last-resort synchronous persistence invoked if iOS expires a background task before the
    /// off-main-actor write settles.
    public func flushPositionSynchronouslyIfNeeded() {
        guard !replacingPosition, hasPendingPositionWork else { return }
        cancelPendingDraftFlush()
        let fallback: (@MainActor (Data) throws -> Void)? = switch positionWriter {
        case .sync(let writer): writer
        case .async(_, let synchronousFallback): synchronousFallback
        case nil: nil
        }
        guard let fallback else {
            if hasPendingDraftWrite { retryKeepingPosition() }
            return
        }
        hasPendingDraftWrite = false
        cancelInFlightAsyncWrites()
        do {
            try fallback(encodedPosition())
            positionIssue = nil
        } catch {
            positionIssue = .init(problem: LioRequestProblem(error, stage: .localRecord), at: Date())
        }
    }

    /// Awaits any currently scheduled draft debounce write (used by deterministic tests).
    func awaitPendingDraftFlush() async {
        await draftFlushTask?.value
        await asyncWriteTask?.value
    }

    /// Awaits both debounced draft flushes and any in-flight serial background writes.
    public func awaitPendingPositionWrites() async {
        while let task = draftFlushTask {
            await task.value
        }
        while let task = asyncWriteTask {
            await task.value
        }
    }

    public func retryKeepingPosition() {
        cancelPendingDraftFlush()
        hasPendingDraftWrite = false
        guard let positionWriter else { return }
        switch positionWriter {
        case .sync(let writer):
            do {
                try writer(encodedPosition())
                positionIssue = nil
            } catch {
                positionIssue = .init(problem: LioRequestProblem(error, stage: .localRecord), at: Date())
            }
        case .async:
            enqueueAsyncWrite(positionSnapshot())
        }
    }

    private func cancelInFlightAsyncWrites() {
        writeGeneration &+= 1
        pendingAsyncSnapshot = nil
        asyncWriteTask?.cancel()
        asyncWriteTask = nil
        asyncWriteLoopID = nil
    }

    private func enqueueAsyncWrite(_ snapshot: LioChatPositionSnapshot) {
        writeGeneration &+= 1
        pendingAsyncSnapshot = snapshot
        guard asyncWriteTask == nil else { return }
        let loopID = UUID()
        asyncWriteLoopID = loopID
        asyncWriteTask = Task { @MainActor [weak self] in
            defer {
                if let self, self.asyncWriteLoopID == loopID {
                    self.asyncWriteTask = nil
                    self.asyncWriteLoopID = nil
                }
            }
            while let self, !Task.isCancelled, self.asyncWriteLoopID == loopID,
                  let nextSnapshot = self.pendingAsyncSnapshot {
                self.pendingAsyncSnapshot = nil
                let generation = self.writeGeneration
                guard case .async(let writer, _) = self.positionWriter else { break }
                do {
                    // Encode full position JSON off `@MainActor` so send/tab-switch/debounce flushes
                    // perform zero main-thread JSON serialization.
                    let payload = try await Task.detached(priority: .userInitiated) {
                        try Task.checkCancellation()
                        return try nextSnapshot.encoded()
                    }.value
                    try Task.checkCancellation()
                    try await writer(payload)
                    if !Task.isCancelled, self.writeGeneration == generation {
                        self.positionIssue = nil
                    }
                } catch is CancellationError {
                    break
                } catch {
                    if !Task.isCancelled, self.writeGeneration == generation {
                        self.positionIssue = .init(problem: LioRequestProblem(error, stage: .localRecord), at: Date())
                    }
                }
            }
        }
    }

    private func cancelPendingDraftFlush() {
        pendingDraftFlushDeadline = nil
        draftFlushTaskID &+= 1
        draftFlushTask?.cancel()
        draftFlushTask = nil
    }

    private func scheduleDraftFlush() {
        hasPendingDraftWrite = true
        guard positionWriter != nil else { return }
        // Advance a single deadline instead of cancelling and spawning a brand-new Task on every keystroke.
        pendingDraftFlushDeadline = ContinuousClock.now.advanced(by: draftDebounce)
        guard draftFlushTask == nil else { return }
        scheduledDebounceTaskCount += 1
        draftFlushTaskID &+= 1
        let taskID = draftFlushTaskID
        draftFlushTask = Task { @MainActor [weak self] in
            defer {
                if let self, self.draftFlushTaskID == taskID {
                    self.draftFlushTask = nil
                }
            }
            while let self, !Task.isCancelled, self.draftFlushTaskID == taskID,
                  let deadline = self.pendingDraftFlushDeadline {
                let now = ContinuousClock.now
                if now >= deadline {
                    self.pendingDraftFlushDeadline = nil
                    break
                }
                do {
                    try await Task.sleep(for: deadline - now)
                } catch {
                    return
                }
            }
            guard !Task.isCancelled, let self, self.draftFlushTaskID == taskID, self.hasPendingDraftWrite else { return }
            self.flushPosition()
        }
    }

    func withPositionChange(_ change: () -> Void) {
        let previous = replacingPosition
        replacingPosition = true
        change()
        replacingPosition = previous
        if !previous { retryKeepingPosition() }
    }

    private func positionChanged() {
        if !replacingPosition { retryKeepingPosition() }
    }

    func updateDraft(_ value: String, for id: Data?) {
        let known = id.flatMap { drafts[$0] } ?? ""
        guard !draft.utf8.elementsEqual(value.utf8) || (id != nil && !known.utf8.elementsEqual(value.utf8)) else { return }
        let previous = replacingPosition
        replacingPosition = true
        draft = value
        if let id {
            if value.isEmpty { drafts.removeValue(forKey: id) }
            else { drafts[id] = value }
        }
        replacingPosition = previous
        if previous {
            // Inside an atomic batch (send, restore, switch), the enclosing write flushes synchronously.
            cancelPendingDraftFlush()
            hasPendingDraftWrite = false
        } else {
            scheduleDraftFlush()
        }
    }

    func isUnsentBlank(_ id: Data) -> Bool {
        selectedID == id && blankIDs.contains(id) && firstQuestions.isEmpty
            && retainedUnsent[id, default: []].isEmpty && !localIDs.values.contains { Data($0.utf8) == id }
    }

    func switchChat(to id: Data, leaving previous: Data?, currentDraft: String) -> String {
        withPositionChange {
            if let previous {
                if currentDraft.isEmpty { drafts.removeValue(forKey: previous) }
                else { drafts[previous] = currentDraft }
            }
            selectedID = id
            draft = drafts[id] ?? ""
        }
        return draft
    }

    /// Publish the change only after the account-bound position store accepts the whole snapshot.
    /// Strictly cancels any debounced or in-flight async writes and bumps `writeGeneration` so
    /// an earlier async save can never overwrite the committed `leaveBlank` snapshot.
    func leaveBlank(_ blank: Data, for target: Data) throws {
        let next = LioChatContinuity()
        next.inherit(self)
        _ = next.switchChat(to: target, leaving: blank, currentDraft: draft)
        let hadPendingDraft = hasPendingDraftWrite
        cancelPendingDraftFlush()
        cancelInFlightAsyncWrites()
        let syncWriter: (@MainActor (Data) throws -> Void)? = switch positionWriter {
        case .sync(let writer): writer
        case .async(_, let fallback): fallback
        case nil: nil
        }
        if let syncWriter {
            do {
                try syncWriter(next.encodedPosition())
            } catch {
                hasPendingDraftWrite = hadPendingDraft
                positionIssue = .init(problem: LioRequestProblem(error, stage: .localRecord), at: Date())
                throw error
            }
        }
        hasPendingDraftWrite = false
        positionIssue = nil
        replacingPosition = true
        defer { replacingPosition = false }
        inherit(next)
    }

    public func inherit(_ previous: LioChatContinuity) {
        withPositionChange {
            selectedID = previous.selectedID
            draft = previous.draft
            drafts = previous.drafts
            retainedUnsent = previous.retainedUnsent
            firstQuestions = previous.firstQuestions
            localIDs = previous.localIDs
            blankIDs = previous.blankIDs
        }
    }
}

struct LioPositionSaveIssue: Equatable {
    let problem: LioRequestProblem
    let at: Date
}

/// Supplies conversation-scoped services for the current account. Starting a
/// blank chat is local. The signed service creates it with the first send.
public struct LioChatLibrary {
    private var signedSessions: LioSignedChatSessions?
    let currentID: Data
    let history: @MainActor () async throws -> [LioChatSession]
    let newChat: @MainActor () -> LioChatSession
    public private(set) var continuity: LioChatContinuity?
    private(set) var restore: (@MainActor () async throws -> LioChatSession?)?
    /// Explains the latest restore failure. It reads what the restore observed and changes nothing.
    private(set) var diagnose: (@MainActor (any Error) -> LioFailureDiagnosis)?

    public init(currentID: String,
                history: @escaping @MainActor () async throws -> [LioChatSession],
                newChat: @escaping @MainActor () -> LioChatSession) {
        self.currentID = Data(currentID.utf8)
        self.history = history
        self.newChat = newChat
    }

    @MainActor func archive(session: LioSessionAvailability?, bound: UUID?, active: Data?,
                            isCurrent: @escaping @MainActor () -> Bool) -> LioChatArchive? {
        guard let session, session.available, session.revision == bound, isCurrent(),
              let signedSessions, let continuity, let active else { return nil }
        return LioChatArchive(client: signedSessions.client, position: continuity, original: currentID,
                              active: active, revision: session.revision, isCurrent: isCurrent)
    }

    @MainActor var selectedBlank: Bool {
        guard let continuity, let selected = continuity.selectedID else { return false }
        return continuity.blankIDs.contains(selected)
    }

    @MainActor func blankRecovery(session: LioSessionAvailability?, bound: UUID?, active: Data?,
                                  isCurrent: @escaping @MainActor () -> Bool) -> LioBlankRecovery? {
        guard let session, session.available, session.revision == bound, isCurrent(),
              let signedSessions, let continuity, let active, active != currentID,
              continuity.isUnsentBlank(active) else { return nil }
        return LioBlankRecovery(position: continuity, client: signedSessions.client, blank: active,
                                original: currentID, revision: session.revision, isCurrent: isCurrent) {
            signedSessions.existing(serverID: $0, localID: $1, title: $2)
        }
    }

    /// The old blank-chat service would create a new conversation on send. The single-chat UI
    /// keeps the draft with its original identity and never attaches that sender.
    @MainActor func restoreForHome() async throws -> LioChatSession? {
        let chat = try await restore?()
        guard let chat, selectedBlank else { return chat }
        return LioChatSession(id: String(decoding: chat.id, as: UTF8.self), title: chat.title,
                              service: .unavailable, trips: nil, restoredUnsentFirst: chat.restoredUnsentFirst)
    }

    @MainActor
    public static func signed(client: LioTimelineHTTP, defaultService: LioService,
                              language: @escaping @MainActor () -> LioLanguage,
                              continuity: LioChatContinuity? = nil,
                              version: LioTimelineWire.Version = .v2,
                              notes: LioDiagnosticLog = .shared,
                              tripHistory: @escaping @MainActor (String) -> LioTripHistoryClient) -> Self {
        let continuity = continuity ?? LioChatContinuity()
        let sessions = LioSignedChatSessions(client: client, continuity: continuity, version: version,
                                             notes: notes, tripHistory: tripHistory)
        let defaultID = "lio-original"
        var library = Self(currentID: defaultID, history: {
            let title = language().text("First conversation", "最早的对话")
            return try await sessions.history() + [LioChatSession(id: defaultID, title: title, service: defaultService)]
        }, newChat: { sessions.newChat() })
        library.continuity = continuity
        if version == .v2 { library.signedSessions = sessions }
        library.restore = {
            guard let selected = continuity.selectedID, selected != Data(defaultID.utf8) else { return nil }
            do {
                return try await sessions.restore(selected)
            } catch {
                // The original error is rethrown unchanged; only a local note is added.
                if !(error is CancellationError) && !Task.isCancelled { notes.record(sessions.problem(error)) }
                throw error
            }
        }
        library.diagnose = { sessions.diagnose($0) }
        return library
    }
}

@MainActor
private final class LioSignedChatSessions {
    let client: LioTimelineHTTP
    private let tripHistory: @MainActor (String) -> LioTripHistoryClient
    private let continuity: LioChatContinuity
    private let version: LioTimelineWire.Version
    private let notes: LioDiagnosticLog
    private var lastRestoreProblem: LioRequestProblem?

    init(client: LioTimelineHTTP, continuity: LioChatContinuity, version: LioTimelineWire.Version,
         notes: LioDiagnosticLog, tripHistory: @escaping @MainActor (String) -> LioTripHistoryClient) {
        self.client = client
        self.continuity = continuity
        self.version = version
        self.notes = notes
        self.tripHistory = tripHistory
    }

    func diagnose(_ error: any Error) -> LioFailureDiagnosis { problem(error).diagnosis }

    func problem(_ error: any Error) -> LioRequestProblem {
        lastRestoreProblem ?? LioRequestProblem(error, stage: .selectedChat)
    }

    private func conversationService(_ destination: LioTimelineWire.V2Destination,
                         didCreate: @escaping @Sendable (String) async -> Void) -> LioService {
        let client = client, notes = notes
        return LioService.signedConversation(client, destination: destination, version: version,
                                             answerLayout: LioAnswerLayoutFeature.enabledInBuild,
                                             answerRich: LioAnswerRichFeature.enabledInBuild,
                                             answerBlockV2: version == .v2,
                                             adaptivePolling: LioAdaptivePollingFeature.enabledInBuild,
                                             timelineProbe: LioTimelineProbeFeature.enabledInBuild, readFailed: { error in
            let observation = client.lastObservation.flatMap { $0.kind == .timeline ? $0 : nil }
            notes.record(error: error, stage: .timeline, observation: observation)
        }, didCreate: didCreate)
    }

    func history() async throws -> [LioChatSession] {
        let attempt = LioRestoreAttempt(stage: .history)
        do {
            return try await LioTimelineHTTP.observing({ attempt.observation = $0 }) { @MainActor [self] in
                _ = try await client.reconcileFirstChat()
                return try recordedSessions()
            }
        } catch {
            if !(error is CancellationError) && !Task.isCancelled {
                notes.record(LioRequestProblem(error, stage: .history, observation: attempt.observation))
            }
            throw error
        }
    }

    private func recordedSessions() throws -> [LioChatSession] {
        try client.savedChats().map { saved in
            existing(serverID: saved.id, localID: continuity.localIDs[Data(saved.id.utf8)] ?? saved.id, title: saved.title)
        }
    }

    func existing(serverID: String, localID: String, title: String) -> LioChatSession {
        let service = conversationService(.existing(serverID)) { _ in }
        let trips = LioChatTrips(plan: LioTripPlan(client: tripHistory(serverID)))
        return LioChatSession(id: localID, title: title, service: service, trips: trips)
    }

    func newChat() -> LioChatSession {
        let localID = UUID().uuidString
        return blank(localID)
    }

    private func blank(_ localID: String, restoredUnsentFirst: LioQuestion? = nil) -> LioChatSession {
        continuity.withPositionChange {
            continuity.blankIDs.insert(Data(localID.utf8))
        }
        let trips = LioChatTrips()
        let service = conversationService(.newChat) { [weak self] id in
            await self?.bind(id, localID: localID, trips: trips)
        }
        return LioChatSession(id: localID, title: "", service: service, trips: trips, restoredUnsentFirst: restoredUnsentFirst)
    }

    private func bind(_ id: String, localID: String, trips: LioChatTrips) {
        continuity.withPositionChange {
            continuity.localIDs[Data(id.utf8)] = localID
            continuity.firstQuestions.removeValue(forKey: Data(localID.utf8))
            continuity.blankIDs.remove(Data(localID.utf8))
        }
        trips.plan = LioTripPlan(client: tripHistory(id))
    }

    func restore(_ selected: Data) async throws -> LioChatSession {
        let attempt = LioRestoreAttempt(stage: .selectedChat)
        lastRestoreProblem = nil
        do {
            return try await LioTimelineHTTP.observing({ attempt.observation = $0 }) { @MainActor [self] in
                try await restore(selected, attempt: attempt)
            }
        } catch {
            if Task.isCancelled { throw CancellationError() }
            if !(error is CancellationError) {
                lastRestoreProblem = LioRequestProblem(error, stage: attempt.stage, observation: attempt.observation)
            }
            throw error
        }
    }

    private func restore(_ selected: Data, attempt: LioRestoreAttempt) async throws -> LioChatSession {
        if let first = continuity.firstQuestions[selected] {
            attempt.stage = .localRecord
            if try client.firstChatCanReturnToDraft(messageID: first.messageID) {
                continuity.withPositionChange {
                    continuity.firstQuestions.removeValue(forKey: selected)
                    if continuity.draft.isEmpty {
                        continuity.updateDraft(first.text, for: selected)
                    }
                    if !continuity.retainedUnsent[selected, default: []].contains(where: { $0.id == first.id }) {
                        continuity.retainedUnsent[selected, default: []].append(first)
                    }
                }
                return blank(String(decoding: selected, as: UTF8.self), restoredUnsentFirst: first)
            }
            attempt.stage = .firstSendLookup
            guard let id = try await client.reconcileFirstChat(messageID: first.messageID) else {
                throw MessageHTTPFailure.exchangeUnknown
            }
            continuity.withPositionChange {
                continuity.localIDs[Data(id.utf8)] = String(decoding: selected, as: UTF8.self)
                continuity.firstQuestions.removeValue(forKey: selected)
                continuity.blankIDs.remove(selected)
            }
        }
        // A verified saved conversation is readable without reconciling a different first send.
        // The selected first send above and HTTP submission fences retain their original checks.
        attempt.stage = .localRecord
        let chats = try recordedSessions()
        if let chat = chats.first(where: { $0.id == selected }) { return chat }
        // A blank conversation has no server identity until its first send.
        attempt.stage = .selectedChat
        guard continuity.blankIDs.contains(selected) else { throw MessageHTTPFailure.exchangeUnknown }
        return blank(String(decoding: selected, as: UTF8.self))
    }
}

@MainActor private final class LioRestoreAttempt {
    var stage: LioFailureDiagnosis.Stage
    var observation: LioTimelineHTTP.Observation?
    init(stage: LioFailureDiagnosis.Stage) { self.stage = stage }
}
