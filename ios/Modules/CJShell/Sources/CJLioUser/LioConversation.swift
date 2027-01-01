import CJMessageHTTP
import Foundation
import Observation

struct LioQuestion: Identifiable, Equatable, Sendable {
    let messageID: String
    let text: String
    let language: LioLanguage
    var isResend = false
    /// #1727: the ticket of a tap-to-ask chip; `text` is then the chip's label exactly.
    var chipTicket: String?

    var id: Data { Data(messageID.utf8) }
}

struct LioSource: Identifiable, Equatable, Sendable {
    let id: String
    let title: String
    let url: URL?
    /// RT-15: exact citation target reference / source identifier for `AnswerBlock.v2` `verified_link_card` matching.
    let targetRef: String?
    let sourceID: String?

    init(
        id: String,
        title: String,
        url: URL?,
        targetRef: String? = nil,
        sourceID: String? = nil
    ) {
        self.id = id
        self.title = title
        self.url = url
        self.targetRef = targetRef
        self.sourceID = sourceID
    }
}

enum LioActivity: Equatable, Sendable {
    case places, weather, directions, travelInformation
    /// 58.2: the server said it is busy and the same message is waiting its turn to be sent again.
    case queued
}

enum LioFailure: Equatable, Sendable {
    /// The service can prove the question wasn't sent; keep its identity.
    case notSent
    /// The service rejected this question before accepting it.
    case invalidInput
    case dailyLimit
    /// 58.2: the server stayed busy through every automatic try; the message was not sent and can be sent again as it is.
    case busy
    case serviceLimit
    /// The service confirmed that this question finished without an answer.
    case unfinished
    /// Delivery or the result is uncertain. A read can resolve it; no new write.
    case waiting
    case unavailable
}

enum LioEvent: Sendable {
    case snapshot(LioTimelinePage)
    case readFailed(LioRequestProblem)
    case sendFailed(LioRequestProblem)
    /// #2632: automatic reads of these unchanged answers stopped; the message offers a manual refresh.
    case paused(Set<Data>)
    case activity(LioActivity)
    /// 58.2: the send is waiting for the server (true), or is on its way again (false).
    case queued(Bool)
    case text(String)
    case source(LioSource)
    case savedItinerary(LioItinerary)
    /// Debug preview only (#1727): the answer's layout and buttons.
    case layout(LioTimelineWire.AnswerLayout, [LioTimelineWire.Followup], [LioTimelineWire.Chip])
    /// Debug preview only (#1991): the places named in the answer.
    case places([LioPlaceSpan])
    /// Debug preview only (#1993): the tool cards under the answer.
    case cards([LioTimelineWire.Card])
    /// Build 109 WS-3: closed `AnswerBlock.v2` rich block batch.
    case answerBlockV2(LioV4AnswerBlockV2Batch)
    case finished
    case failed(LioFailure)
}

public struct LioService: Sendable {
    let updates: (@Sendable ([Data]) -> AsyncStream<LioTimelineUpdate>)?
    let earlier: (@Sendable (String) async throws -> LioTimelinePage)?
    let events: @Sendable (LioQuestion) -> AsyncStream<LioEvent>

    init(updates: (@Sendable ([Data]) -> AsyncStream<LioTimelineUpdate>)? = nil,
         earlier: (@Sendable (String) async throws -> LioTimelinePage)? = nil,
         events: @escaping @Sendable (LioQuestion) -> AsyncStream<LioEvent>) {
        self.updates = updates
        self.earlier = earlier
        self.events = events
    }

    public static let unavailable = LioService { _ in
        AsyncStream { $0.yield(.failed(.unavailable)); $0.finish() }
    }
}

struct LioTurn: Identifiable, Equatable, Sendable {
    enum Status: Equatable, Sendable {
        case thinking, working(LioActivity), answering, finished, failed(LioFailure)
    }

    let question: LioQuestion
    var status: Status = .thinking
    var answer = ""
    var sources: [LioSource] = []
    var itinerary: LioItinerary?
    var memoryTags: [LioMemoryWire.Tag] = []
    var exploration: LioExplorationDisplay?
    /// #1727: how the server says this answer is shown, and its fixed buttons (empty unless the build asked for them).
    var layout: LioTimelineWire.AnswerLayout?
    var followups: [LioTimelineWire.Followup] = []
    var chips: [LioTimelineWire.Chip] = []
    /// #1991: words of `answer` the server named as places (empty unless the build asked for them).
    var places: [LioPlaceSpan] = []
    /// #1999: the server says the account has never chosen about memory and this answer holds a preference.
    var memoryPrompt = false
    /// #1993: tool cards under the answer (empty unless the build asked for them).
    var cards: [LioTimelineWire.Card] = []
    /// The catalogue cards under the answer (#2836).
    var showCards: [LioCatalogCard] = []
    /// Build 109 WS-3: validated closed `AnswerBlock.v2` rich block batch.
    var answerBlockV2: LioV4AnswerBlockV2Batch? = nil
    /// #2001: the line "based on what you asked me to remember" under the answer.
    var memoryNote: LioMemoryUsedNote?
    /// #2010: the saved memories this plan was based on (empty unless the build asked for rich answers).
    var memoryUsed: LioTimelineWire.MemoryUsed?
    var fromTimeline = false
    var readFailure: LioRequestProblem?
    var id: Data { question.id }

    var hasTimelineResult: Bool {
        guard fromTimeline else { return false }
        return switch status {
        case .finished, .failed(.dailyLimit), .failed(.serviceLimit), .failed(.unavailable): true
        default: false
        }
    }
}

/// Isolated `@Observable` store holding ONLY the single currently-streaming turn (`.thinking` / `.working` /
/// `.answering`) so high-frequency batched streaming chunks invalidate only the live tail bubble while
/// historical `LioConversation.stableTurns`, `LioHome.body`, and navigation chrome experience zero recomputation.
@MainActor @Observable
final class LioLiveStreamingTurnStore {
    private(set) var turn: LioTurn?
    private(set) var revision: UInt64 = 0

    var turnID: Data? { turn?.id }

    func update(_ next: LioTurn?) {
        guard turn != next else { return }
        turn = next
        revision &+= 1
    }

    func mutate(_ body: (inout LioTurn) -> Void) {
        guard var current = turn else { return }
        let before = current
        body(&current)
        guard current != before else { return }
        turn = current
        revision &+= 1
    }

    func clear() {
        guard turn != nil else { return }
        turn = nil
        revision &+= 1
    }
}

@MainActor @Observable
final class LioConversation {
    private var service: LioService
    @ObservationIgnored private let streamingBatchInterval: Duration
    private(set) var sessionSuspended = false

    /// Historical settled turns isolated from the active streaming bubble (`liveTurnStore`).
    /// Never mutates during batched streaming `.text` chunks on the trailing active turn.
    private(set) var stableTurns: [LioTurn] = []

    /// Isolated store for the single active turn currently receiving streaming events.
    let liveTurnStore = LioLiveStreamingTurnStore()

    /// Exact slot inside `stableTurns` where `liveTurnStore.turn` belongs (`nil` = appended at tail).
    @ObservationIgnored private var liveInsertionIndex: Int?

    /// Full ordered list of conversation turns (combines `stableTurns` and `liveTurnStore.turn`).
    /// Kept for existing callers and tests; UI list views observe `stableTurns` and `liveTurnStore` separately.
    var turns: [LioTurn] {
        guard let live = liveTurnStore.turn else { return stableTurns }
        guard let index = liveInsertionIndex, index >= 0, index <= stableTurns.count else {
            return stableTurns + [live]
        }
        var combined = stableTurns
        combined.insert(live, at: index)
        return combined
    }

    /// Edge-only observable flags & projections updated only when their values actually change,
    /// keeping `LioHome.body` and sibling tabs free from observing per-token streaming text updates.
    private(set) var hasTurns = false
    private(set) var latestTurnID: Data?
    private(set) var latestTurnStatus: LioTurn.Status?
    private(set) var itineraries: [LioItinerary] = []
    private(set) var latestTripCard: LioTripCard?
    private(set) var memoryCandidateTurns: [LioTurn] = []
    private(set) var motionPortraitServerState: LioMotionPortraitState = .idle
    private(set) var hasMidListLiveTurn = false

    /// #2632: answers whose automatic reads stopped because they did not change for a long time; each offers a manual
    /// refresh. Cleared for an answer once a read shows it is no longer in progress.
    private(set) var pausedIDs: Set<Data> = []
    private(set) var conversationID: String?
    private(set) var tripSelection = UUID()

    /// Visible turns survive reauthentication. Their old CID is not evidence for the new reader.
    func retireTripSelection() {
        conversationID = nil
        tripSelection = UUID()
    }

    /// #2010: the plan, with the memories its answer was based on when this chat's row for that trip said so. A plan
    /// the chat has no row for (opened from Trips), or a row without memories, keeps what the plan already had; with the
    /// label switch off the plan is returned as it is, so nothing new is ever stored.
    func carryingMemoryUsed(_ plan: LioPlanSummary, enabled: Bool = LioTripMemoryLabelFeature.enabledInBuild) -> LioPlanSummary {
        guard enabled else { return plan }
        let used = turns.last { turn in
            guard turn.memoryUsed != nil else { return false }
            return turn.itinerary?.id == plan.tripID || turn.exploration?.trip.map { LioPlanSummary($0).tripID } == plan.tripID
        }?.memoryUsed
        guard let used else { return plan }
        var carried = plan
        carried.memoryUsed = used
        return carried
    }
    private(set) var pending: LioQuestion?
    private(set) var nextBefore: String?
    private(set) var loadingEarlier = false
    private(set) var earlierUnavailable = false
    private(set) var hasLoadedTimeline: Bool
    private(set) var timelineUnavailable = false
    private(set) var timelineFailure: LioRequestProblem?
    @ObservationIgnored private var sendGeneration = 0
    @ObservationIgnored private var serviceGeneration = 0
    @ObservationIgnored private var receiving = false

    init(service: LioService, streamingBatchInterval: Duration = LioStreamingChunkBatcher.defaultBatchInterval) {
        self.service = service
        self.streamingBatchInterval = streamingBatchInterval
        hasLoadedTimeline = service.updates == nil
    }

    /// True when the active streaming turn occupies the tail slot and can render in `LioLiveStreamingBubbleView`.
    var hasTailLiveTurn: Bool {
        liveTurnStore.turn != nil && liveInsertionIndex == nil
    }

    /// Recomputes edge-only metadata (`hasTurns`, `itineraries`, `latestTripCard`, `memoryCandidateTurns`,
    /// `motionPortraitServerState`) without firing Observation invalidations when values stay unchanged.
    private func syncDerivedMetadata() {
        let all = turns
        let nextHasTurns = !all.isEmpty
        if hasTurns != nextHasTurns { hasTurns = nextHasTurns }

        let nextLatestID = all.last?.id
        if latestTurnID != nextLatestID { latestTurnID = nextLatestID }

        let nextLatestStatus = all.last?.status
        if latestTurnStatus != nextLatestStatus { latestTurnStatus = nextLatestStatus }

        var seenItineraries: Set<String> = []
        let nextItineraries = Array(all.reversed().compactMap { turn -> LioItinerary? in
            guard let trip = turn.itinerary, seenItineraries.insert(trip.id).inserted else { return nil }
            return trip
        }.reversed())
        if itineraries != nextItineraries { itineraries = nextItineraries }

        let nextTripCard: LioTripCard? = all.last(where: { $0.itinerary != nil }).flatMap { turn in
            turn.itinerary.map { LioTripCard(turnID: turn.id, itinerary: $0) }
        }
        if latestTripCard != nextTripCard { latestTripCard = nextTripCard }

        let nextMemoryCandidates = all.filter { $0.memoryPrompt || !$0.memoryTags.isEmpty }
        if memoryCandidateTurns != nextMemoryCandidates { memoryCandidateTurns = nextMemoryCandidates }

        let nextPortrait = LioMotionPortraitState.resolveState(
            pendingID: pending?.id,
            turns: all,
            pausedIDs: pausedIDs,
            timelineFailure: timelineFailure,
            timelineUnavailable: timelineUnavailable,
            sessionSuspended: sessionSuspended,
            isComposerFocused: false
        )
        if motionPortraitServerState != nextPortrait {
            motionPortraitServerState = nextPortrait
        }

        let nextMidList = liveTurnStore.turn != nil && liveInsertionIndex != nil
        if hasMidListLiveTurn != nextMidList {
            hasMidListLiveTurn = nextMidList
        }
    }

    /// Promotes any active turn in `liveTurnStore` back into `stableTurns` at its exact slot.
    private func commitLiveTurnToStable() {
        guard let live = liveTurnStore.turn else {
            liveInsertionIndex = nil
            return
        }
        let targetIndex = liveInsertionIndex
        liveInsertionIndex = nil
        liveTurnStore.clear()
        if let idx = stableTurns.firstIndex(where: { $0.id == live.id }) {
            if stableTurns[idx] != live { stableTurns[idx] = live }
        } else if let targetIndex, targetIndex >= 0, targetIndex <= stableTurns.count {
            stableTurns.insert(live, at: targetIndex)
        } else {
            stableTurns.append(live)
        }
    }

    private func mutateTurn(id: Data, _ body: (inout LioTurn) -> Void) -> Bool {
        if liveTurnStore.turn?.id == id {
            liveTurnStore.mutate(body)
            return true
        }
        guard let index = stableTurns.firstIndex(where: { $0.id == id }) else { return false }
        var updated = stableTurns[index]
        body(&updated)
        if stableTurns[index] != updated {
            stableTurns[index] = updated
        }
        return true
    }

    /// Keep the visible conversation while the App retires its authenticated
    /// clients. An unsettled question remains read-only under its original ID.
    func suspendForSessionRefresh() {
        guard !sessionSuspended else { return }
        sessionSuspended = true
        retireTripSelection()
        sendGeneration += 1
        serviceGeneration += 1
        if let pending {
            _ = mutateTurn(id: pending.id) { turn in
                switch turn.status {
                case .thinking, .working, .answering, .failed(.waiting):
                    turn.status = .failed(.waiting)
                case .finished, .failed: break
                }
            }
        }
        commitLiveTurnToStable()
        pending = nil
        receiving = false
        loadingEarlier = false
        syncDerivedMetadata()
    }

    /// The authenticated App composition supplies the newly verified reader.
    /// Rebinding never resubmits a question or recreates the displayed turns.
    func resumeAfterSessionRefresh(service: LioService, restoredUnsentFirst: LioQuestion? = nil) {
        sendGeneration += 1
        serviceGeneration += 1
        if let first = restoredUnsentFirst {
            // The exact question remains in continuity's Unsent card and draft.
            // Never remove a server-read turn or reinterpret an unknown send.
            if let live = liveTurnStore.turn, live.id == first.id && !live.fromTimeline {
                liveInsertionIndex = nil
                liveTurnStore.clear()
            }
            stableTurns.removeAll { $0.id == first.id && !$0.fromTimeline }
        }
        self.service = service
        sessionSuspended = false
        syncDerivedMetadata()
    }

    @discardableResult
    func send(_ text: String, language: LioLanguage, chipTicket: String? = nil) -> Bool {
        let text = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !sessionSuspended, !text.isEmpty, pending == nil else { return false }
        commitLiveTurnToStable()
        var question = LioQuestion(messageID: UUID().uuidString, text: text, language: language)
        question.chipTicket = chipTicket
        liveInsertionIndex = nil
        liveTurnStore.update(LioTurn(question: question))
        sendGeneration += 1
        pending = question
        syncDerivedMetadata()
        return true
    }

    func resend(_ id: Data) {
        guard !sessionSuspended, pending == nil else { return }
        commitLiveTurnToStable()
        guard let index = stableTurns.firstIndex(where: { $0.id == id }),
              stableTurns[index].status == .failed(.notSent) || stableTurns[index].status == .failed(.busy) else { return }
        var turn = stableTurns.remove(at: index)
        turn.status = .thinking
        liveInsertionIndex = index == stableTurns.count ? nil : index
        liveTurnStore.update(turn)
        sendGeneration += 1
        var question = turn.question
        question.isResend = true
        pending = question
        syncDerivedMetadata()
    }

    func askAgain(_ id: Data) {
        guard let turn = turns.first(where: { $0.id == id }),
              turn.status == .failed(.unfinished) else { return }
        send(turn.question.text, language: turn.question.language)
    }

    func receive(_ question: LioQuestion) async {
        guard !sessionSuspended, pending == question, !receiving else { return }
        let generation = sendGeneration
        receiving = true
        let batcher = LioStreamingChunkBatcher(batchInterval: streamingBatchInterval) { [weak self] chunk in
            guard let self, !self.sessionSuspended, self.sendGeneration == generation else { return }
            var needsMetadataSync = false
            let mutated = self.mutateTurn(id: question.id) { turn in
                // Steady-state `.answering` text appends on an already non-empty turn never change
                // edge metadata (`hasTurns`, `latestTurnStatus`, `itineraries`, `motionPortraitServerState`),
                // so skip O(N) full-history metadata scans on every 40ms streaming chunk.
                if turn.status != .answering || turn.answer.isEmpty {
                    needsMetadataSync = true
                }
                turn.status = .answering
                turn.answer += chunk
            }
            if mutated, needsMetadataSync {
                self.syncDerivedMetadata()
            }
        }
        defer {
            if generation == sendGeneration {
                batcher.flushImmediately()
                commitLiveTurnToStable()
                receiving = false
                pending = nil
                syncDerivedMetadata()
            } else {
                batcher.cancel()
            }
        }
        for await event in service.events(question) {
            guard !Task.isCancelled, !sessionSuspended, generation == sendGeneration else {
                batcher.cancel()
                return
            }
            if case .text(let text) = event {
                batcher.append(text)
                continue
            }
            // Any non-text or terminal event flushes buffered chunks synchronously first so order is lossless.
            batcher.flushImmediately()
            if case .snapshot(let timeline) = event {
                display(timeline)
                continue
            }
            guard turns.contains(where: { $0.id == question.id }) else { break }
            switch event {
            case .snapshot, .text: break
            case .sendFailed(let failure):
                _ = mutateTurn(id: question.id) { turn in
                    turn.readFailure = failure
                    turn.status = .failed(.unavailable)
                }
                return
            case .readFailed(let failure):
                _ = mutateTurn(id: question.id) { turn in
                    turn.readFailure = failure
                    turn.status = .failed(.waiting)
                }
                syncDerivedMetadata()
                continue
            case .paused(let ids):
                // Defensive: a pause that does not name this question is not this question's pause; the stream ends
                // after it, so the wait ends as a stream that ran out does (`.failed(.waiting)` without a result).
                guard ids.contains(question.id) else { continue }
                pausedIDs.formUnion(ids)
                return
            case .activity(let activity):
                _ = mutateTurn(id: question.id) { turn in
                    if turn.answer.isEmpty { turn.status = .working(activity) }
                }
                syncDerivedMetadata()
            case .queued(let waiting):
                _ = mutateTurn(id: question.id) { turn in
                    if waiting { turn.status = .working(.queued) }
                    else if turn.status == .working(.queued) { turn.status = .thinking }
                }
                syncDerivedMetadata()
            case .source(let source):
                _ = mutateTurn(id: question.id) { turn in
                    if !turn.sources.contains(where: { $0.id == source.id }) {
                        turn.sources.append(source)
                    }
                }
            case .savedItinerary(let itinerary):
                _ = mutateTurn(id: question.id) { $0.itinerary = itinerary }
                syncDerivedMetadata()
            case .layout(let layout, let followups, let chips):
                _ = mutateTurn(id: question.id) { turn in
                    turn.layout = layout
                    turn.followups = followups
                    turn.chips = chips
                }
            case .places(let places):
                _ = mutateTurn(id: question.id) { $0.places = places }
            case .cards(let cards):
                _ = mutateTurn(id: question.id) { $0.cards = cards }
            case .answerBlockV2(let batch):
                _ = mutateTurn(id: question.id) { turn in
                    let previousBatchSummary = turn.answerBlockV2?.proseSummary ?? ""
                    turn.answerBlockV2 = batch
                    if turn.status != .finished {
                        turn.status = .answering
                    }
                    let summary = batch.proseSummary
                    if !summary.isEmpty,
                       turn.answer.isEmpty || turn.answer == previousBatchSummary || batch.release == .verifiedBatch {
                        turn.answer = summary
                    }
                }
                syncDerivedMetadata()
            case .finished:
                _ = mutateTurn(id: question.id) { $0.status = .finished }
                return
            case .failed(let failure):
                _ = mutateTurn(id: question.id) { turn in
                    if failure != .waiting || !turn.hasTimelineResult {
                        turn.status = .failed(failure)
                    }
                }
                return
            }
        }
        batcher.flushImmediately()
        guard !Task.isCancelled, !sessionSuspended, generation == sendGeneration else { return }
        _ = mutateTurn(id: question.id) { turn in
            if !turn.hasTimelineResult {
                turn.status = .failed(.waiting)
            }
        }
    }

    func refreshTimeline() async {
        guard !sessionSuspended, pending == nil, let updates = service.updates else { return }
        let generation = sendGeneration
        if timelineUnavailable { timelineUnavailable = false }
        if timelineFailure != nil { timelineFailure = nil }
        syncDerivedMetadata()
        let waiting = turns.compactMap { turn -> Data? in
            switch turn.status {
            case .thinking, .working, .answering, .failed(.waiting): turn.id
            default: nil
            }
        }
        // #2632: answers whose automatic reads stopped are read again only when the person asks.
        if !waiting.isEmpty, hasLoadedTimeline, Set(waiting).isSubset(of: pausedIDs) { return }
        for await update in updates(waiting) {
            guard !Task.isCancelled, generation == sendGeneration, pending == nil else { return }
            switch update {
            case .failed(let problem):
                retireTripSelection()
                timelineFailure = problem
                timelineUnavailable = true
                syncDerivedMetadata()
            case .paused(let ids):
                pausedIDs.formUnion(ids)
                syncDerivedMetadata()
                return
            case .snapshot(let timeline):
                display(timeline)
                if !waiting.isEmpty && !timeline.turns.contains(where: \.isActive)
                    && waiting.allSatisfy({ id in turns.contains { $0.id == id && $0.hasTimelineResult } }) {
                    return
                }
            }
        }
        if !Task.isCancelled, generation == sendGeneration, pending == nil, !hasLoadedTimeline {
            timelineUnavailable = true
            syncDerivedMetadata()
        }
    }

    func loadEarlier() async -> Data? {
        guard !sessionSuspended, let cursor = nextBefore, let earlier = service.earlier, !loadingEarlier else { return nil }
        let generation = serviceGeneration
        loadingEarlier = true
        earlierUnavailable = false
        defer {
            if generation == serviceGeneration { loadingEarlier = false }
        }
        do {
            let page = try await earlier(cursor)
            guard !Task.isCancelled, !sessionSuspended, generation == serviceGeneration, nextBefore == cursor else { return nil }
            let cursorID = Data(cursor.utf8)
            var nextTurns = turns
            guard let boundary = nextTurns.firstIndex(where: { $0.id == cursorID }) else { return nil }
            var insertion = boundary
            var firstInserted: Data?
            for row in page.turns.reversed() {
                if let existing = nextTurns.firstIndex(where: { $0.id == row.id }) {
                    let turn = nextTurns[existing]
                    if turn.fromTimeline {
                        if !turn.hasTimelineResult || row.exploration != nil {
                            let updated = makeTurn(row, question: turn.question)
                            if nextTurns[existing] != updated { nextTurns[existing] = updated }
                        }
                        insertion = existing
                    } else {
                        nextTurns.remove(at: existing)
                        if existing < insertion { insertion -= 1 }
                        nextTurns.insert(makeTurn(row, question: turn.question), at: insertion)
                        firstInserted = row.id
                    }
                } else {
                    nextTurns.insert(makeTurn(row), at: insertion)
                    firstInserted = row.id
                }
            }
            applyCombinedTurns(nextTurns, activeLiveID: liveTurnStore.turn?.id ?? pending?.id)
            if nextBefore != page.nextBefore { nextBefore = page.nextBefore }
            syncDerivedMetadata()
            return firstInserted
        } catch is CancellationError {
            return nil
        } catch {
            guard !sessionSuspended, generation == serviceGeneration else { return nil }
            earlierUnavailable = true
            return nil
        }
    }

    private func display(_ page: LioTimelinePage) {
        let currentTurns = turns
        let previousTrip = currentTurns.last { $0.itinerary != nil || $0.exploration?.trip != nil }
        let changedConversation = conversationID != page.conversationID
        if changedConversation { conversationID = page.conversationID }
        if !hasLoadedTimeline { hasLoadedTimeline = true }
        if timelineUnavailable { timelineUnavailable = false }
        if timelineFailure != nil { timelineFailure = nil }
        let visibleIDs = Set(page.turns.map(\.id))
        let existing = Dictionary(uniqueKeysWithValues: currentTurns.map { ($0.id, $0.question) })
        let previous = currentTurns.filter { $0.fromTimeline && !visibleIDs.contains($0.id) }
        let local = currentTurns.filter { !$0.fromTimeline && !visibleIDs.contains($0.id) }
        let overlaps = currentTurns.contains { $0.fromTimeline && visibleIDs.contains($0.id) }
        if previous.isEmpty || (!visibleIDs.isEmpty && !overlaps) {
            if nextBefore != page.nextBefore { nextBefore = page.nextBefore }
        }
        let nextTurns = previous + page.turns.map { makeTurn($0, question: existing[$0.id]) } + local
        if currentTurns != nextTurns {
            applyCombinedTurns(nextTurns, activeLiveID: pending?.id)
        }
        let latestTrip = nextTurns.last { $0.itinerary != nil || $0.exploration?.trip != nil }
        if changedConversation || previousTrip?.id != latestTrip?.id || previousTrip?.itinerary != latestTrip?.itinerary
            || previousTrip?.exploration?.trip != latestTrip?.exploration?.trip {
            tripSelection = UUID()
        }
        if !pausedIDs.isEmpty {
            let settled = Set(page.turns.filter { !$0.isActive }.map(\.id))
            if !pausedIDs.isDisjoint(with: settled) {
                pausedIDs.subtract(settled)
            }
        }
        syncDerivedMetadata()
    }

    /// Splits a combined ordered turn list back into `stableTurns` + `liveTurnStore` + `liveInsertionIndex`
    /// while guaranteeing zero duplicate IDs and zero spurious mutations when unchanged.
    private func applyCombinedTurns(_ nextTurns: [LioTurn], activeLiveID: Data?) {
        if let activeLiveID,
           let idx = nextTurns.firstIndex(where: { $0.id == activeLiveID }),
           Self.isStreamingStatus(nextTurns[idx].status) {
            var nextStable = nextTurns
            let activeTurn = nextStable.remove(at: idx)
            if stableTurns != nextStable {
                stableTurns = nextStable
            }
            liveInsertionIndex = idx == nextStable.count ? nil : idx
            liveTurnStore.update(activeTurn)
        } else {
            liveInsertionIndex = nil
            liveTurnStore.clear()
            if stableTurns != nextTurns {
                stableTurns = nextTurns
            }
        }
    }

    private static func isStreamingStatus(_ status: LioTurn.Status) -> Bool {
        switch status {
        case .thinking, .working, .answering: true
        case .finished, .failed: false
        }
    }

    /// #2632: the person asked to refresh answers whose automatic reads had stopped: the count starts again (the caller
    /// then starts a new read).
    func resumePausedReads(clock: LioStallClock = .shared) {
        guard !pausedIDs.isEmpty else { return }
        clock.restart(pausedIDs)
        pausedIDs.removeAll()
        syncDerivedMetadata()
    }

    private func makeTurn(_ row: LioTimelineTurn, question: LioQuestion? = nil) -> LioTurn {
        let question = question ?? LioQuestion(messageID: row.messageID, text: row.text, language: .english)
        var turn = LioTurn(question: question, status: row.status, answer: row.answer,
                       sources: row.sources, itinerary: row.itinerary, memoryTags: row.memoryTags,
                       exploration: row.exploration, layout: row.layout, followups: row.followups, chips: row.chips,
                       places: row.places, memoryPrompt: row.memoryPrompt, cards: row.cards,
                       memoryNote: row.memoryNote, memoryUsed: row.memoryUsed, fromTimeline: true)
        turn.showCards = row.showCards
        turn.answerBlockV2 = row.answerBlockV2
        return turn
    }
}
