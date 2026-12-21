import Foundation
import CJFeedbackClient
import CJLioUser

/// #1753 (W4-9): Lio's "Not helpful" through the canonical feedback model. The host keeps one client and one
/// `FeedbackPresentation` for the signed-in session, and handles one answer at a time.
///
/// Every line is saved on this device before it is sent. A line whose arrival is not known is only looked up by
/// its own ID afterwards; it is never sent again under a new one. Before anything new is sent, every line still
/// saved on this device is looked up one by one until each has arrived. What arrived is remembered only for this
/// session (#1855 changes how the device keeps them).
@MainActor public final class LioAnswerFeedbackHost: LioAnswerFeedbackSending {
    private struct Key: Hashable {
        let message: Data
        let step: LioAnswerFeedbackStep
    }
    private struct Attempt {
        let messageID: String
        let problem: String
        var actionID: String?
    }

    public var onLineConfirmed: (@MainActor (_ messageID: String, _ text: String) -> Void)?
    private let presentation: FeedbackPresentation
    private let currentBinding: @MainActor () -> FeedbackBinding?
    private let maximumRecords: Int
    /// Lines confirmed by the server this session (a confirmed line is removed from the device, so this is the memory).
    private var arrived: Set<Data> = []
    /// Lines this host has seen saved on the device. One that is gone later, with no receipt seen here, was confirmed and
    /// removed by another surface sharing the folder (the engineering feedback surface lists the same records).
    private var seenSaved: Set<Data> = []
    private var attempts: [Key: Attempt] = [:]
    private var busy = false
    private var invalidated = false

    /// `client` must be Lio's own: never the engineering answer surface's (see `FeedbackContainerHost`).
    /// `maximumRecords` is the limit its pending store was made with.
    public init(client: FeedbackClient, currentBinding: @escaping @MainActor () -> FeedbackBinding?, maximumRecords: Int) {
        presentation = FeedbackPresentation(client: client)
        self.currentBinding = currentBinding
        self.maximumRecords = maximumRecords
    }

    public func notHelpful(messageID: String, problem: String) async -> LioAnswerFeedbackOutcome {
        await send(Key(message: Data(messageID.utf8), step: .notHelpful), messageID: messageID, problem: problem, userRetry: false)
    }

    public func addDetails(messageID: String, text: String) async -> LioAnswerFeedbackOutcome {
        await send(Key(message: Data(messageID.utf8), step: .details), messageID: messageID, problem: text, userRetry: false)
    }

    /// A host made after the app came back has no attempts yet: the text from `LioHome` lets it find the line
    /// already saved for this message and step instead of leaving the retry dead or making a second line.
    public func retry(_ step: LioAnswerFeedbackStep, messageID: String, text: String) async -> LioAnswerFeedbackOutcome {
        await send(Key(message: Data(messageID.utf8), step: step), messageID: messageID, problem: text, userRetry: true)
    }

    /// Callback-free: retires queued work when the session ends.
    public func invalidate() {
        invalidated = true
        presentation.replace(binding: nil)
    }

    public func pendingFeedback() async -> [LioPendingFeedback]? {
        guard !invalidated, !busy, let binding = currentBinding() else { return nil }
        busy = true
        defer { busy = false }
        presentation.replace(binding: binding)
        guard let saved = await savedLines(), currentBinding() == binding, !invalidated else { return nil }
        return saved.compactMap { line in
            guard let messageID = line.messageID, !arrived.contains(Data(line.id.utf8)) else { return nil }
            return LioPendingFeedback(actionID: line.id, messageID: messageID, text: line.problem) { [weak self] in
                guard let self else { return .unavailable }
                return await self.retryOriginal(line, binding: binding)
            }
        }
    }

    /// A reviewed original can only be queried and, on an explicit null receipt, resent. Never create a replacement.
    private func retryOriginal(_ line: SavedLine, binding: FeedbackBinding) async -> LioAnswerFeedbackOutcome {
        guard !busy, !invalidated, line.messageID != nil, currentBinding() == binding else { return .unavailable }
        busy = true
        defer { busy = false }
        presentation.replace(binding: binding)
        guard let saved = await savedLines(),
              saved.contains(where: { $0.id == line.id && $0.inputSHA256 == line.inputSHA256 }),
              currentBinding() == binding, !invalidated else { return .notSent }
        switch await lookUp(line.id) {
        case .arrived: break
        case .noSuchLine:
            guard currentBinding() == binding, !invalidated, await resend(line.id) else { return .notSent }
        case .unknown: return .notSent
        }
        guard currentBinding() == binding, !invalidated else { return .unavailable }
        arrived.insert(Data(line.id.utf8))
        report(line)
        return .sent
    }

    /// `userRetry` is true only for the traveller's own tap on "try again": then a saved line the server says it has no
    /// record of is sent again under its own ID and exact bytes (#1855, once per such answer); a first tap never does.
    private func send(_ key: Key, messageID: String, problem: String, userRetry: Bool) async -> LioAnswerFeedbackOutcome {
        guard !busy else { return .notSent }
        busy = true
        defer { busy = false }
        // Consent covers the frozen UTF-8, including when a previous attempt stopped before the save.
        var attempt = attempts[key] ?? Attempt(messageID: messageID, problem: problem)
        guard attempt.problem.utf8.elementsEqual(problem.utf8) else { return .notSent }
        attempts[key] = attempt
        if let id = attempt.actionID, arrived.contains(Data(id.utf8)) { return .sent }
        guard open(messageID: messageID) else { return .unavailable }
        guard let saved = await savedLines() else { return .notSent }
        for line in saved { seenSaved.insert(Data(line.id.utf8)) }
        if attempt.actionID == nil {
            let matches = saved.filter { $0.matches(messageID: messageID, problem: problem) }
            // No order in the journal identifies which of two identical lines the traveller chose.
            guard matches.count <= 1 else { return .notSent }
            attempt.actionID = matches.first?.id
            attempts[key] = attempt
        }
        for line in saved where !arrived.contains(Data(line.id.utf8)) {
            switch await lookUp(line.id) {
            case .arrived: break
            case .noSuchLine:
                // Retrying B cannot authorize a POST of A, even for the same account.
                guard userRetry, line.matches(messageID: messageID, problem: problem),
                      attempt.actionID == line.id,
                      await resend(line.id) else { return .notSent }
            case .unknown: return .notSent
            }
            report(line)
            arrived.insert(Data(line.id.utf8))
        }
        if let id = attempt.actionID {
            if arrived.contains(Data(id.utf8)) { return .sent }
            if seenSaved.contains(Data(id.utf8)), !saved.contains(where: { $0.id == id }) {
                // Seen saved before and gone now, with no receipt seen here: confirmed and removed elsewhere. Never send it
                // again under a new ID.
                arrived.insert(Data(id.utf8))
                onLineConfirmed?(attempt.messageID, attempt.problem)
                return .sent
            }
            // Saving comes before sending, so a line that never reached this device's store never left it.
            attempt.actionID = nil
            attempts[key] = attempt
        }
        // Lines the server confirmed were removed from this device, so the cap is counted again (#1855).
        guard open(messageID: messageID), let remaining = await savedLines() else { return .notSent }
        guard remaining.count < maximumRecords else { return .full }
        let (id, didArrive) = await submit(problem: attempt.problem)
        attempt.actionID = id
        attempts[key] = attempt
        guard didArrive, let id else {
            // Note whether the line was saved, so a later call can tell "never saved" from "confirmed and removed elsewhere".
            if let id, open(messageID: messageID), let after = await savedLines(), after.contains(where: { $0.id == id }) {
                seenSaved.insert(Data(id.utf8))
            }
            return .notSent
        }
        arrived.insert(Data(id.utf8))
        return .sent
    }

    /// Tells `LioHome` a Lio line is confirmed, so it can answer a later retry for it itself (the line is removed from
    /// this device once confirmed, and a host made later cannot find it).
    private func report(_ line: SavedLine) {
        guard let messageID = line.messageID else { return }
        onLineConfirmed?(messageID, line.problem)
    }

    /// Points the shared presentation at this answer's message (message only, no run).
    private func open(messageID: String) -> Bool {
        guard !invalidated, let binding = currentBinding(), let context = try? FeedbackContext(messageID: messageID) else {
            presentation.replace(binding: nil)
            return false
        }
        presentation.replace(binding: binding, context: context)
        return presentation.state == .editing
    }

    private struct SavedLine {
        let id: String
        let inputSHA256: String
        /// The message of a line shaped like Lio's own (this message alone, no expectation); nil for any other line.
        let messageID: String?
        let problem: String

        /// Only a line shaped like Lio's own: this message alone, this exact text, no expectation.
        func matches(messageID: String, problem: String) -> Bool {
            self.messageID.map { Data($0.utf8) == Data(messageID.utf8) } == true
                && Data(self.problem.utf8) == Data(problem.utf8)
        }
    }

    /// Every line saved on this device for the account (in the store's own order), or nil when it can't be read.
    private func savedLines() async -> [SavedLine]? {
        guard let work = presentation.prepareReload() else { return nil }
        await presentation.perform(work)
        guard presentation.state == .editing, presentation.original == nil else { return nil }
        return presentation.pendingActions.map { pending in
            let action = try? pending.action()
            let own = action.flatMap { action -> String? in
                guard action.expectation.isEmpty, action.references.count == 1, let only = action.references.first,
                      only.kind == .message else { return nil }
                return only.id
            }
            return SavedLine(id: pending.actionID, inputSHA256: pending.inputSHA256,
                             messageID: own, problem: action?.problem ?? "")
        }
    }

    private enum LookUp { case arrived, noSuchLine, unknown }

    /// `arrived` only when the server returns this exact line; `noSuchLine` only when it answers that it has none.
    private func lookUp(_ id: String) async -> LookUp {
        presentation.selectPending(actionID: id)
        guard presentation.original.map({ Data($0.actionID.utf8) == Data(id.utf8) }) == true,
              let work = presentation.prepareQuery() else { return .unknown }
        await presentation.perform(work)
        guard presentation.original.map({ Data($0.actionID.utf8) == Data(id.utf8) }) == true else { return .unknown }
        if presentation.state == .submitted { return .arrived }
        return presentation.state == .unknown && presentation.receipt == nil && presentation.canResendSelected ? .noSuchLine : .unknown
    }

    /// Sends the selected line again, same ID and bytes. True only when its receipt came back.
    private func resend(_ id: String) async -> Bool {
        guard presentation.original.map({ Data($0.actionID.utf8) == Data(id.utf8) }) == true,
              let work = presentation.prepareResend() else { return false }
        await presentation.perform(work)
        return presentation.state == .submitted
            && presentation.original.map({ Data($0.actionID.utf8) == Data(id.utf8) }) == true
    }

    /// Saves and sends one new line. Returns its ID when one was made, and whether it is known to have arrived.
    private func submit(problem: String) async -> (String?, Bool) {
        if presentation.state == .submitted { presentation.startAnother() }
        guard presentation.state == .editing, presentation.canEdit else { return (nil, false) }
        presentation.edit(problem: problem, expectation: "")
        presentation.associateContext(true)
        guard presentation.includeContext, let work = presentation.prepareSubmit(),
              let id = presentation.original?.actionID else { return (nil, false) }
        await presentation.perform(work)
        let didArrive = presentation.state == .submitted
            && presentation.original.map({ Data($0.actionID.utf8) == Data(id.utf8) }) == true
        return (id, didArrive)
    }
}
