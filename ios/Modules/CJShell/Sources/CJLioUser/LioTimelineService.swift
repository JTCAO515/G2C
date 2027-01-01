import CJMessageHTTP
import Foundation

struct LioTimelineTurn: Sendable {
    let messageID: String
    var id: Data { Data(messageID.utf8) }
    let text: String
    let answer: String
    let status: LioTurn.Status
    let sources: [LioSource]
    let itinerary: LioItinerary?
    let memoryTags: [LioMemoryWire.Tag]
    let exploration: LioExplorationDisplay?
    let layout: LioTimelineWire.AnswerLayout?
    let followups: [LioTimelineWire.Followup]
    let chips: [LioTimelineWire.Chip]
    /// Places the server named in the answer (LIO-answer-rich.1, #1991), checked against the text and the App's library.
    let places: [LioPlaceSpan]
    /// #1999: the server says this answer holds a preference and the account has never chosen about memory.
    let memoryPrompt: Bool
    /// Tool cards under the answer (LIO-answer-rich.1, #1993).
    let cards: [LioTimelineWire.Card]
    /// The new chain's catalogue cards (LIO-answer-rich.2, #2836).
    var showCards: [LioCatalogCard] = []
    /// Build 109 WS-3: validated closed `AnswerBlock.v2` batch decoded from the timeline.
    var answerBlockV2: LioV4AnswerBlockV2Batch? = nil
    /// #2001: which remembered preferences the answer was based on (nil unless rich and the note are both on).
    let memoryNote: LioMemoryUsedNote?
    /// #2010: the saved memories the server says this plan was based on. Passive data: nothing shows it by itself.
    let memoryUsed: LioTimelineWire.MemoryUsed?

    var isActive: Bool {
        switch status {
        case .thinking, .working, .answering: true
        case .finished, .failed: false
        }
    }

    init(_ message: LioTimelineWire.Message, richEnabled: Bool = LioAnswerRichFeature.enabledInBuild,
         memoryNoteEnabled: Bool = LioMemoryNoteFeature.enabledInBuild,
         places repository: LioPlaceRepository = .bundled) {
        messageID = message.id
        text = message.question
        answer = message.answer
        itinerary = message.trip.map(LioItinerary.init)
        exploration = nil
        layout = message.layout
        followups = message.followups
        chips = message.chips
        places = richEnabled
            ? LioPlaceMentions.resolve(answer: message.answer, entities: message.rich?.entities ?? [], in: repository) : []
        memoryPrompt = richEnabled && message.rich?.memoryPrompt == true
        cards = richEnabled ? message.rich?.cards ?? [] : []
        let showCardsEnabled = richEnabled || message.rich?.answerBlockV2 != nil
        showCards = showCardsEnabled ? LioCatalogCard.cards((message.rich?.show ?? []).compactMap {
            try? JSONSerialization.jsonObject(with: $0)
        }) : []
        answerBlockV2 = message.rich?.answerBlockV2
        memoryNote = richEnabled && memoryNoteEnabled ? LioMemoryUsedNote(message.rich?.memoryUsed) : nil
        memoryUsed = richEnabled ? Self.displayable(message.rich?.memoryUsed) : nil
        memoryTags = message.memoryTags.filter { LioPublicDisplay.permitsText($0.text) }
        sources = Self.projectSources(message.sources.map { ($0.title, $0.link, $0.targetRef, $0.sourceID) }, messageID: message.id)
        status = Self.status(message.state, activity: message.activity, answer: message.answer)
    }

    init(_ message: LioExplorationWire.Message) throws {
        messageID = message.id
        text = message.question
        answer = message.answer
        exploration = try LioExplorationDisplay(message)
        layout = nil
        followups = []
        chips = []
        places = []
        memoryPrompt = false
        cards = []
        answerBlockV2 = nil
        memoryNote = nil
        memoryUsed = nil
        // Native calendar/rich summaries keep their actual type and binding in exploration.trip.
        itinerary = nil
        memoryTags = message.memoryTags.filter { LioPublicDisplay.permitsText($0.text) }
        sources = Self.projectSources(message.sources.map { ($0.title, $0.link, nil, nil) }, messageID: message.id)
        status = Self.status(message.state, activity: message.activity, answer: message.answer)
    }

    /// A title the App may show, as with the memory tags: one that fails the public-display check is dropped alone.
    private static func displayable(_ used: LioTimelineWire.MemoryUsed?) -> LioTimelineWire.MemoryUsed? {
        guard let used else { return nil }
        let shown = used.items.filter { LioPublicDisplay.permitsText($0.title) }
        guard !shown.isEmpty else { return nil }
        return LioTimelineWire.MemoryUsed(items: shown, total: max(used.total, shown.count))
    }

    private static func projectSources(_ values: [(String, URL?, String?, String?)], messageID: String) -> [LioSource] {
        values.enumerated().compactMap { index, source in
            guard LioPublicDisplay.permitsText(source.0) else { return nil }
            let url = source.1.flatMap { LioPublicDisplay.permitsSource($0) ? $0 : nil }
            return LioSource(
                id: "\(messageID).\(index)",
                title: source.0,
                url: url,
                targetRef: source.2,
                sourceID: source.3
            )
        }
    }

    private static func status(_ state: LioTimelineWire.Message.State, activity: LioTimelineWire.Activity?,
                               answer: String) -> LioTurn.Status {
        switch (state, activity) {
        case (.waiting, _): .thinking
        case (.answering, .places): .working(.places)
        case (.answering, .weather): .working(.weather)
        case (.answering, .travelInformation): .working(.travelInformation)
        case (.answering, nil): answer.isEmpty ? .thinking : .answering
        case (.completed, _): .finished
        case (.serviceLimit, _): .failed(.serviceLimit)
        case (.unavailable, _): .failed(.unavailable)
        }
    }
}

enum LioTimelineUpdate: Sendable {
    case snapshot(LioTimelinePage)
    case failed(LioRequestProblem)
    /// #2632: these active answers have not changed for `stallStopAfter`; automatic reads stopped (the stream ends after
    /// this). The message offers a manual refresh.
    case paused(Set<Data>)
}

struct LioTimelinePage: Sendable {
    let turns: [LioTimelineTurn]
    let nextBefore: String?
    let conversationID: String?
    static let empty = Self(turns: [], nextBefore: nil, conversationID: nil)

    init(turns: [LioTimelineTurn], nextBefore: String?, conversationID: String?) {
        self.conversationID = conversationID
        self.turns = turns
        self.nextBefore = nextBefore
    }

    init(_ page: LioTimelineWire.Page) {
        turns = page.messages.map { LioTimelineTurn($0) }
        nextBefore = page.nextBefore
        conversationID = page.conversationID
    }

    init(_ page: LioExplorationWire.Page) throws {
        turns = try page.messages.map(LioTimelineTurn.init)
        nextBefore = page.nextBefore
        conversationID = page.conversationID
    }

    init(latest: Self, earlier: [Self]) {
        conversationID = latest.conversationID
        var seen = Set<Data>()
        let ordered = earlier.reversed().flatMap(\.turns) + latest.turns
        turns = Array(ordered.reversed().filter { seen.insert($0.id).inserted }.reversed())
        nextBefore = earlier.isEmpty ? latest.nextBefore : earlier.last?.nextBefore
    }
}

extension LioService {
    /// `readFailed` adds an on-device note for a failed timeline read; the failure itself is unchanged.
    public static func signedTimeline(_ client: LioTimelineHTTP, adaptivePolling: Bool = false,
                                      timelineProbe: Bool = false,
                                      readFailed: (@MainActor @Sendable (any Error) -> Void)? = nil) -> LioService {
        timeline(send: { original in
            try await signedSend(client, original, readFailed: readFailed)
        }, read: { id, before in
            try await noted(readFailed) {
                try await client.timeline(conversationID: id, before: before)
            }
        }, adaptive: adaptivePolling ? .standard(probe: statusProbe(client), probeSwitch: timelineProbe) : nil)
    }

    /// Build 109 WS-3: default chat flow routed over `/v2/lio/timeline` with closed `AnswerBlock.v2`
    /// negotiation (cutting through the legacy `/v1/lio/timeline` plain-text circuit-breaker while
    /// smoothly degrading to rich.2 / rich.1 / followups / plain text on older servers).
    public static func signedDefaultChat(_ client: LioTimelineHTTP,
                                         answerLayout: Bool = false,
                                         answerRich: Bool = false,
                                         adaptivePolling: Bool = false,
                                         timelineProbe: Bool = false,
                                         readFailed: (@MainActor @Sendable (any Error) -> Void)? = nil) -> LioService {
        signedConversation(client, destination: .defaultChat, version: .v2,
                           answerLayout: answerLayout, answerRich: answerRich, answerBlockV2: true,
                           adaptivePolling: adaptivePolling, timelineProbe: timelineProbe,
                           readFailed: readFailed, didCreate: { _ in })
    }

    /// Converts a validated `/v2/turns` SSE wire event carrying an `AnswerBlock.v2` batch into a
    /// `LioEvent` so v4 streaming turns flow directly into `LioConversation` and native rendering.
    static func v4Event(
        from wireEvent: LioV4TurnWireEvent,
        now: Date = Date(),
        authorizedTools: Set<LioV4AnswerBlockV2Tool>? = nil
    ) -> LioEvent? {
        guard !wireEvent.tombstone else { return nil }
        switch wireEvent.eventType {
        case .verifiedBlock:
            guard let blockObject = wireEvent.payload,
                  blockObject["schema"]?.stringValue == LioV4AnswerBlockV2Identity.schemaVersion,
                  let batch = try? LioV4AnswerBlockV2Validator.decodeAndValidate(
                      wirePayload: blockObject,
                      now: now,
                      authorizedTools: authorizedTools
                  ) else {
                return nil
            }
            return .answerBlockV2(batch)
        case .end:
            return .finished
        case .stop:
            return .failed(.unfinished)
        case .status, .proposal, .receipt:
            return nil
        }
    }

    public static func signedConversation(_ client: LioTimelineHTTP, destination: LioTimelineWire.V2Destination,
                                          version: LioTimelineWire.Version = .v2,
                                          answerLayout: Bool = false,
                                          answerRich: Bool = false,
                                          answerBlockV2: Bool = false,
                                          adaptivePolling: Bool = false,
                                          timelineProbe: Bool = false,
                                          readFailed: (@MainActor @Sendable (any Error) -> Void)? = nil,
                                          didCreate: @escaping @Sendable (String) async -> Void) -> LioService {
        timeline(send: { original in
            try await signedSend(client, original, readFailed: readFailed)
        }, read: { id, before in
            try await noted(readFailed) {
                try await client.timeline(conversationID: id, before: before, version: version,
                                          declaresAnswerLayout: answerLayout, declaresAnswerRich: answerRich,
                                          declaresAnswerShow: answerRich, declaresAnswerBlockV2: answerBlockV2)
            }
        }, destination: destination, scopedVersion: version, recoverFirst: { id in
            try await noted(readFailed, stage: .firstSendLookup) {
                try await client.reconcileFirstChat(messageID: id)
            }
        }, didCreate: didCreate,
           adaptive: adaptivePolling ? .standard(probe: statusProbe(client), probeSwitch: timelineProbe) : nil)
    }

    /// Native4 is selected explicitly; existing public entrypoints retain their original protocol.
    public static func signedExplorationConversation(_ client: LioTimelineHTTP,
        destination: LioTimelineWire.V2Destination, didCreate: @escaping @Sendable (String) async -> Void) -> LioService {
        exploration(send: { original in try await signedSend(client, original) }, read: { id, before in
            try await noted(nil) {
                try await client.exploration(conversationID: id, before: before)
            }
        }, destination: destination, recoverFirst: { id in
            try await noted(nil, stage: .firstSendLookup) {
                try await client.reconcileFirstChat(messageID: id)
            }
        }, didCreate: didCreate)
    }

    static func noted<Value: Sendable>(_ readFailed: (@MainActor @Sendable (any Error) -> Void)?,
        stage: LioFailureDiagnosis.Stage = .timeline,
        _ read: @Sendable () async throws -> Value) async throws -> Value {
        let record = await LioOperationObservation()
        return try await LioTimelineHTTP.observing({ record.value = $0 }) {
            do { return try await read() }
            catch is CancellationError { throw CancellationError() }
            catch {
                if Task.isCancelled { throw CancellationError() }
                let failure = await MainActor.run { LioRequestProblem(error, stage: stage, observation: record.value) }
                if let readFailed { await readFailed(failure) }
                throw failure
            }
        }
    }

    private static func signedSend(_ client: LioTimelineHTTP, _ original: LioTimelineWire.Send,
        readFailed: (@MainActor @Sendable (any Error) -> Void)? = nil) async throws -> SendResult {
        let result = try await noted(readFailed, stage: .send) {
            try await client.submit(original)
        }
        return switch result {
        case .accepted(let id): .accepted(conversationID: id)
        case .notSent: .notSent
        case .dailyLimit: .dailyLimit
        case .rejected: .rejected
        case .busy(let advice): .busy(retryAfter: advice.retryAfter)
        }
    }

    enum SendResult: Sendable {
        case accepted(conversationID: String)
        case notSent, dailyLimit, rejected, uncertain
        /// 58.2: the server turned the send away as busy (nothing was done); send the same message again after this long.
        case busy(retryAfter: Duration)
    }

    /// A scoped transport supplies definitive send outcomes and read-only pages.
    /// Uncertain sends are observed through the timeline and never repeated here.
    static func timeline(
        send: @escaping @Sendable (LioTimelineWire.Send) async throws -> SendResult,
        read: @escaping @Sendable (String?, String?) async throws -> LioTimelineWire.Page,
        destination: LioTimelineWire.V2Destination? = nil,
        scopedVersion: LioTimelineWire.Version = .v2,
        recoverFirst: @escaping @Sendable (String) async throws -> String? = { _ in nil },
        didCreate: @escaping @Sendable (String) async -> Void = { _ in },
        pollInterval: Duration = .seconds(2),
        observationWindow: Duration = .seconds(90),
        recoveryInterval: Duration = .seconds(15),
        adaptive: LioAdaptivePolling? = nil
    ) -> LioService {
        let session = LioTimelineSession(send: send, read: { id, before in
            LioTimelinePage(try await read(id, before))
        }, destination: destination, recoverFirst: recoverFirst, didCreate: didCreate, messageVersion: scopedVersion)
        return service(session: session, pollInterval: pollInterval, observationWindow: observationWindow,
                       recoveryInterval: recoveryInterval, adaptive: adaptive)
    }

    static func exploration(
        send: @escaping @Sendable (LioTimelineWire.Send) async throws -> SendResult,
        read: @escaping @Sendable (String?, String?) async throws -> LioExplorationWire.Page,
        destination: LioTimelineWire.V2Destination = .defaultChat,
        recoverFirst: @escaping @Sendable (String) async throws -> String? = { _ in nil },
        didCreate: @escaping @Sendable (String) async -> Void = { _ in },
        pollInterval: Duration = .seconds(2), observationWindow: Duration = .seconds(90),
        recoveryInterval: Duration = .seconds(15), adaptive: LioAdaptivePolling? = nil
    ) -> LioService {
        let session = LioTimelineSession(send: send, read: { id, before in
            try LioTimelinePage(await read(id, before))
        }, destination: destination, recoverFirst: recoverFirst, didCreate: didCreate, messageVersion: .v4)
        return service(session: session, pollInterval: pollInterval, observationWindow: observationWindow,
                       recoveryInterval: recoveryInterval, adaptive: adaptive)
    }

    private static func service(session: LioTimelineSession, pollInterval: Duration,
                                observationWindow: Duration, recoveryInterval: Duration,
                                adaptive: LioAdaptivePolling? = nil) -> LioService {
        return LioService(updates: { waiting in
            session.observe(waiting: waiting, interval: pollInterval, window: observationWindow,
                            recoveryInterval: waiting.isEmpty ? nil : recoveryInterval, adaptive: adaptive)
        }, earlier: { cursor in
            try await session.page(before: cursor)
        }) { question in
            AsyncStream { continuation in
                let task = Task {
                    defer { continuation.finish() }
                    do {
                        var attempt = 0
                        var current = question
                        sending: while true {
                            switch try await session.submit(current) {
                            case .dailyLimit: continuation.yield(.failed(.dailyLimit)); return
                            case .notSent: continuation.yield(.failed(.notSent)); return
                            case .rejected: continuation.yield(.failed(.invalidInput)); return
                            case .accepted, .uncertain:
                                if attempt > 0 { continuation.yield(.queued(false)) }
                                break sending
                            case .busy(let advised):
                                // Turned away before anything was done: the same message ID goes out again after the wait.
                                attempt += 1
                                guard attempt <= LioBusyRetry.maxAttempts else {
                                    continuation.yield(.queued(false))
                                    continuation.yield(.failed(.busy))
                                    return
                                }
                                continuation.yield(.queued(true))
                                try await ContinuousClock().sleep(for: LioBusyRetry.wait(advised: advised, attempt: attempt))
                                current.isResend = true
                            }
                        }
                        for await update in session.observe(waiting: [question.id], interval: pollInterval,
                                                            window: observationWindow, adaptive: adaptive) {
                            try Task.checkCancellation()
                            let timeline: LioTimelinePage
                            switch update {
                            case .snapshot(let page): timeline = page
                            case .failed(let failure): continuation.yield(.readFailed(failure)); continue
                            case .paused(let ids): continuation.yield(.paused(ids)); return
                            }
                            continuation.yield(.snapshot(timeline))
                            if let status = timeline.turns.first(where: { $0.id == question.id })?.status {
                                switch status {
                                case .finished: continuation.yield(.finished); return
                                case .failed(let failure): continuation.yield(.failed(failure)); return
                                default: break
                                }
                            }
                        }
                        continuation.yield(.failed(.waiting))
                    } catch is CancellationError {
                        return
                    } catch {
                        continuation.yield(.sendFailed(LioRequestProblem(error, stage: .send)))
                    }
                }
                continuation.onTermination = { _ in task.cancel() }
            }
        }
    }
}

private actor LioTimelineSession {
    let send: @Sendable (LioTimelineWire.Send) async throws -> LioService.SendResult
    let read: @Sendable (String?, String?) async throws -> LioTimelinePage
    private let messageVersion: LioTimelineWire.Version
    let destination: LioTimelineWire.V2Destination?
    let recoverFirst: @Sendable (String) async throws -> String?
    let didCreate: @Sendable (String) async -> Void
    private var conversationID: String?
    private var firstOriginal: LioTimelineWire.Send?
    private enum Submission {
        case attempted
        case notSent(LioTimelineWire.Send)
    }

    private var submissions: [Data: Submission] = [:]

    init(send: @escaping @Sendable (LioTimelineWire.Send) async throws -> LioService.SendResult,
         read: @escaping @Sendable (String?, String?) async throws -> LioTimelinePage,
         destination: LioTimelineWire.V2Destination?,
         recoverFirst: @escaping @Sendable (String) async throws -> String?,
         didCreate: @escaping @Sendable (String) async -> Void, messageVersion: LioTimelineWire.Version = .v2) {
        self.messageVersion = messageVersion
        self.send = send
        self.read = read
        self.destination = destination
        self.recoverFirst = recoverFirst
        self.didCreate = didCreate
        if case .some(.existing(let id)) = destination { conversationID = id }
    }

    func submit(_ question: LioQuestion) async throws -> LioService.SendResult {
        if let firstOriginal, !firstOriginal.messageID.utf8.elementsEqual(question.messageID.utf8) {
            // The first send has no confirmed conversation ID. Do not send
            // another first message or attach it to the default conversation.
            throw MessageHTTPFailure.exchangeUnknown
        }
        let original: LioTimelineWire.Send
        switch (question.isResend, submissions[question.id]) {
        case (true, .notSent(let retry)):
            original = retry
        case (false, .notSent):
            return .notSent
        case (false, nil):
            // RT-22: pass all 8 supported wire codes faithfully (`en, zh, fr, ja, ru, es, ko, de`)
            // without collapsing the 6 non-EN/ZH languages into `.chinese`.
            let locale = LioTimelineWire.Locale(rawValue: question.language.wireCode) ?? .english
            if let destination {
                // A chip's ticket rides only on LIO-message.2; any other version sends the words as typed.
                original = try LioTimelineWire.Send(messageID: question.messageID, text: question.text, locale: locale,
                                                    destination: conversationID.map(LioTimelineWire.V2Destination.existing) ?? destination,
                                                    version: messageVersion,
                                                    chipTicket: messageVersion == .v2 ? question.chipTicket : nil)
            } else {
                original = try LioTimelineWire.Send(messageID: question.messageID, text: question.text,
                                                    locale: locale, conversationID: conversationID)
            }
        default:
            return .uncertain
        }
        if case .some(.newChat) = destination, conversationID == nil { firstOriginal = original }
        submissions[question.id] = .attempted
        do {
            let outcome = try await send(original)
            switch outcome {
            case .accepted(let id):
                let created = firstOriginal != nil
                conversationID = id
                firstOriginal = nil
                if created { await didCreate(id) }
            case .notSent, .busy: submissions[question.id] = .notSent(original)
            case .dailyLimit, .rejected: firstOriginal = nil
            case .uncertain: break
            }
            return outcome
        } catch is CancellationError {
            throw CancellationError()
        } catch let failure as LioRequestProblem where failure.needsReconnect || failure.diagnosis.category == .localRecord {
            throw failure
        } catch {
            return .uncertain
        }
    }

    /// Failed timeline reads in a row after which an answer last seen in progress is no longer followed (#2444).
    static let activeReadFailureLimit = 3

    nonisolated func observe(waiting: [Data], interval: Duration, window: Duration,
                             recoveryInterval: Duration? = nil,
                             adaptive: LioAdaptivePolling? = nil) -> AsyncStream<LioTimelineUpdate> {
        AsyncStream { continuation in
            let task = Task {
                defer { continuation.finish() }
                let clock = ContinuousClock()
                let start = clock.now
                let deadline = start.advanced(by: window)
                var schedule = adaptive.map { LioPollSchedule($0.tuning, ceiling: interval) }
                let waitingIDs = Set(waiting)
                // The status probe (only with `adaptive.probe`, and not once the server has said it has none): the
                // probe decides when a full read happens. nil otherwise, and then nothing below changes.
                var probing: LioProbeSchedule?
                if let adaptive, adaptive.probe != nil, !adaptive.probeAvailability.isUnavailable {
                    probing = LioProbeSchedule(adaptive.tuning, watching: waitingIDs,
                                               alreadyUsed: adaptive.probeBudget.used(by: waitingIDs, at: start))
                }
                var lastFullRead: ContinuousClock.Instant?
                var boundary: String?
                var earlier: [(before: String, page: LioTimelinePage)] = []
                var nextRefresh = 0
                var knownActive = false
                /// #2444: failed reads in a row. One failure says nothing about whether the answer is still being
                /// written, so the last known activity carries over until `activeReadFailureLimit` reads fail.
                var failedReads = 0
                /// #2632: the last read showed only answers unchanged for `stallSlowAfter`: the next read waits `stallInterval`.
                var stallSlowed = false
                /// In the background nothing is requested; false when the observation was cancelled meanwhile.
                func foreground() async -> Bool {
                    guard let adaptive else { return true }
                    while !adaptive.isForeground() {
                        do { try await clock.sleep(for: adaptive.tuning.pausedCheckInterval) } catch { return false }
                    }
                    return true
                }
                repeat {
                    var readProgress: LioPollSchedule.Progress?
                    var failureDelay: Duration?
                    // In the background nothing is requested; the first read after returning is immediate.
                    guard await foreground() else { return }
                    var probeGated = false
                    if let adaptive, let probe = adaptive.probe, probing != nil, knownActive || clock.now < deadline {
                        let target = await probeTarget()
                        // A new chat whose conversation is not known yet has nothing to probe: it is read as before.
                        probeGated = target.applicable
                        while probeGated {
                            let elapsed = start.duration(to: clock.now)
                            let action = probing?.next(at: elapsed) ?? .finished
                            if case .fullRead = action { break }
                            if case .finished = action { probing = nil; probeGated = false; break }
                            if case .wait(let pause) = action {
                                do { try await clock.sleep(for: pause) } catch { return }
                                continue
                            }
                            guard await foreground() else { return }
                            let outcome: LioProbeSchedule.Outcome
                            do {
                                outcome = .reading(try await probe(target.conversationID))
                            } catch is CancellationError {
                                return
                            } catch LioStatusProbeError.unavailable {
                                outcome = .unavailable
                            } catch LioStatusProbeError.rateLimited {
                                outcome = .rateLimited
                            } catch LioStatusProbeError.sessionInvalid {
                                outcome = .sessionInvalid
                            } catch {
                                if Task.isCancelled { return }
                                outcome = .failed
                            }
                            probing?.probed(outcome, at: start.duration(to: clock.now), jitter: adaptive.jitter())
                            if probing?.sawUnavailable == true { adaptive.probeAvailability.markUnavailable() }
                        }
                    }
                    if let adaptive, adaptive.probe != nil, let lastFullRead {
                        // However a full read came about, it is never closer than the floor to the one before.
                        let remaining = lastFullRead.advanced(by: adaptive.tuning.probeFullReadFloor) - clock.now
                        if remaining > .zero { do { try await clock.sleep(for: remaining) } catch { return } }
                    }
                    if probing != nil || adaptive?.probe != nil { guard await foreground() else { return } }
                    do {
                        try Task.checkCancellation()
                        let latest = try await page()
                        if !waitingIDs.isEmpty {
                            if boundary != latest.nextBefore {
                                boundary = latest.nextBefore
                                earlier.removeAll()
                            }
                            let seen = Set(latest.turns.map(\.id) + earlier.flatMap { $0.page.turns.map(\.id) })
                            let cursor = earlier.isEmpty ? latest.nextBefore : earlier.last?.page.nextBefore
                            if !waitingIDs.isSubset(of: seen), let cursor {
                                // Follow at most one older page on each read cycle.
                                earlier.append((cursor, try await page(before: cursor)))
                            } else {
                                let active = earlier.indices.filter { index in
                                    earlier[index].page.turns.contains { $0.isActive && waitingIDs.contains($0.id) }
                                }
                                if !active.isEmpty {
                                    let index = active[nextRefresh % active.count]
                                    nextRefresh += 1
                                    let cursor = earlier[index].before
                                    earlier[index].page = try await page(before: cursor)
                                }
                            }
                        }
                        let timeline = earlier.isEmpty ? latest : LioTimelinePage(latest: latest, earlier: earlier.map(\.page))
                        failedReads = 0
                        continuation.yield(.snapshot(timeline))
                        knownActive = latest.turns.contains(where: \.isActive)
                            || earlier.contains { $0.page.turns.contains { $0.isActive && waitingIDs.contains($0.id) } }
                        if !knownActive && waiting.allSatisfy({ id in timeline.turns.contains { $0.id == id } }) {
                            return
                        }
                        if adaptive != nil { readProgress = .init(timeline.turns, waiting: waitingIDs) }
                        lastFullRead = clock.now
                        if let adaptive {
                            // #2632: an answer the server never moves, or a message waited for that never shows on the
                            // timeline (nothing active: read every recovery interval before), is read less often, then
                            // not at all. With nothing waited for and nothing active there is nothing to count.
                            let stalled = LioTimelineSessionStall.entries(timeline.turns, waiting: waitingIDs)
                            let quiet = adaptive.stallClock.quiet(stalled, at: clock.now)
                            if quiet >= adaptive.tuning.stallStopAfter {
                                continuation.yield(.paused(Set(stalled.map(\.id))))
                                return
                            }
                            stallSlowed = quiet >= adaptive.tuning.stallSlowAfter
                        } else {
                            stallSlowed = false
                        }
                        if probeGated {
                            // Probing serves only the wait for the first text: once a read shows the answer streaming
                            // (or a settled one was read), the ordinary adaptive schedule goes on.
                            let streaming = timeline.turns.contains { turn in
                                guard waitingIDs.isEmpty ? turn.isActive : waitingIDs.contains(turn.id) else { return false }
                                if case .answering = turn.status { return true }
                                return !turn.answer.isEmpty
                            }
                            probing?.fullReadDone(at: start.duration(to: clock.now), streaming: streaming)
                            if case .finished = probing?.next(at: start.duration(to: clock.now)) { probing = nil }
                        }
                    } catch is CancellationError {
                        return
                    } catch {
                        // Publish the failure immediately while preserving existing read-only
                        // recovery. It never grants another submission of the original.
                        let problem = LioRequestProblem(error, stage: .timeline)
                        if let adaptive, schedule != nil {
                            // Adaptive: back off, and tell the person once the failure has lasted a few reads
                            // (at once when only they can fix it). Nothing here sends the question again.
                            let needsPerson = problem.needsReconnect || problem.diagnosis.category == .localRecord
                                || problem.diagnosis.category == .signIn
                            let failure = schedule!.afterFailure(needsPerson: needsPerson, jitter: adaptive.jitter())
                            failureDelay = failure.delay
                            if failure.notify { continuation.yield(.failed(problem)) }
                        } else {
                            continuation.yield(.failed(problem))
                        }
                        failedReads += 1
                        if failedReads >= LioTimelineSession.activeReadFailureLimit { knownActive = false }
                        lastFullRead = clock.now
                        if probeGated { probing?.fullReadFailed() }
                    }
                    let now = clock.now
                    let withinWindow = now < deadline
                    guard knownActive || withinWindow || recoveryInterval != nil else { return }
                    let delay: Duration
                    if let failureDelay {
                        delay = withinWindow ? failureDelay : max(failureDelay, recoveryInterval ?? failureDelay)
                    } else if let readProgress, schedule != nil {
                        let adaptiveDelay = schedule!.afterRead(readProgress, knownActive: knownActive,
                                                                withinWindow: withinWindow, at: start.duration(to: now),
                                                                recovery: recoveryInterval)
                        delay = stallSlowed ? max(adaptiveDelay, adaptive?.tuning.stallInterval ?? adaptiveDelay) : adaptiveDelay
                    } else if knownActive || withinWindow {
                        delay = interval
                    } else {
                        // The foreground observer keeps only read access after the send task ends.
                        delay = recoveryInterval ?? interval
                    }
                    if stallSlowed { probing = nil }
                    if failureDelay == nil, probing != nil, knownActive || withinWindow, await probeTarget().applicable {
                        // The probe decides when the next full read is due (and never before the floor).
                        continue
                    }
                    do {
                        try await clock.sleep(for: delay)
                    } catch {
                        return
                    }
                } while !Task.isCancelled
            }
            continuation.onTermination = { _ in task.cancel() }
        }
    }

    /// What the status probe asks about: the conversation id (nil: the default one), and whether there is anything to probe
    /// (a new chat whose first message is not confirmed yet has no conversation).
    func probeTarget() -> (applicable: Bool, conversationID: String?) {
        if case .some(.newChat) = destination, conversationID == nil { return (false, nil) }
        return (true, conversationID)
    }

    func page(before: String? = nil) async throws -> LioTimelinePage {
        if case .some(.newChat) = destination, conversationID == nil {
            guard let firstOriginal, let id = try await recoverFirst(firstOriginal.messageID) else { return .empty }
            try Task.checkCancellation()
            if conversationID == nil {
                conversationID = id
                self.firstOriginal = nil
                await didCreate(id)
            }
        }
        let page = try await read(conversationID, before)
        try Task.checkCancellation()
        if let id = page.conversationID { conversationID = id }
        return page
    }
}

@MainActor private final class LioOperationObservation {
    var value: LioTimelineHTTP.Observation?
}

/// #2632: what the observer compares between reads to tell an answer the server never moves.
enum LioTimelineSessionStall {
    /// #2632: the answers whose progress decides whether reading is slowed, each with its signature.
    /// - The messages waited for that are active, and those not on the timeline yet (a message just sent, counted from
    ///   when it was first missed): an older stalled answer never pauses the wait for a new one.
    /// - Every active answer only when nothing is waited for, or every message waited for is on the timeline and settled.
    static func entries(_ turns: [LioTimelineTurn], waiting: Set<Data>) -> [(id: Data, signature: Int)] {
        let active = turns.filter(\.isActive)
        let present = Set(turns.map(\.id))
        var waited = active.filter { waiting.contains($0.id) }.map { (id: $0.id, signature: signature($0)) }
        waited += waiting.subtracting(present).sorted { $0.lexicographicallyPrecedes($1) }
            .map { (id: $0, signature: missingSignature) }
        return waited.isEmpty ? active.map { (id: $0.id, signature: signature($0)) } : waited
    }

    /// The signature of a message waited for that the timeline does not show yet.
    static let missingSignature = 0

    /// #2632: what counts as a change of an active answer: its state, the length of its text, or its progress line.
    static func signature(_ turn: LioTimelineTurn) -> Int {
        var hasher = Hasher()
        hasher.combine(String(describing: turn.status))
        hasher.combine(turn.answer.unicodeScalars.count)
        hasher.combine(turn.exploration.map { String(describing: $0) })
        return hasher.finalize()
    }

}

extension LioPollSchedule.Progress {
    /// How far the answers being waited for have got: their text length and how far their state has moved.
    init(_ turns: [LioTimelineTurn], waiting: Set<Data>) {
        self.init()
        for turn in turns where waiting.contains(turn.id) || turn.isActive {
            scalars += turn.answer.unicodeScalars.count
            switch turn.status {
            case .thinking: break
            case .working: rank += 1
            case .answering: rank += 2
            case .finished, .failed: rank += 3
            }
        }
    }
}


/// 58.2: how long a send that the server turned away as busy waits before it goes out again (same message ID).
enum LioBusyRetry {
    /// Tries after the first one; with the waits below that is about half a minute in the worst case.
    static let maxAttempts = 5

    /// The server's own advice for the first wait, then 1.5x longer each time up to 15 s, always ±20 % apart so people
    /// who were turned away together do not come back together.
    static func wait(advised: Duration, attempt: Int, jitter: Double = .random(in: 0.8...1.2)) -> Duration {
        let base = advised.timeInterval
        let grown = min(15, base * pow(1.5, Double(max(0, attempt - 1))))
        return .seconds(max(0.001, grown * jitter))
    }
}

private extension Duration {
    var timeInterval: Double {
        let parts = components
        return Double(parts.seconds) + Double(parts.attoseconds) / 1e18
    }
}
