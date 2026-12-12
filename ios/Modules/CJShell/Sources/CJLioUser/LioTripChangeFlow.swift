import CJTripClient
import Foundation
import Observation

/// U-4 (#2839): what the change card needs from the journey (contracts/journey/V1.md 4.2 and 4.3). `LioJourneyStore`
/// is the one in the App; tests give their own.
@MainActor
protocol LioTripChangeJourney: AnyObject {
    /// The Trip version the snapshot shows now (nil: no Trip yet).
    var currentTripVersion: Int? { get }
    /// Writes whose outcome is not known yet.
    var unresolved: [String] { get }
    func confirmation(proposalRef: String, opIDs: [Int]?) async -> Result<JourneyV1.ConfirmationReply, LioJourneyFailure>
    func accept(proposalRef: String, opIDs: [Int], confirmation: String, actionID: String) async -> LioJourneyStore.Outcome
    func decline(proposalRef: String, actionID: String) async -> LioJourneyStore.Outcome
    func undo(actionID: String) async -> LioJourneyStore.Outcome
    func reconcile() async
    /// The outcome `reconcile()` learned for this id, once.
    func takeSettled(_ id: String) -> LioJourneyStore.Settled?
}

extension LioJourneyStore: LioTripChangeJourney {
    var currentTripVersion: Int? { snapshot?.trip?.version }
}

/// U-4 (#2839): one proposal on the change card.
///
/// The server decides a proposal once: the first accept takes the chosen changes and ends the rest with it, a decline
/// ends all of them (4.2; there is no per-change accept or decline on the server). So the traveler first marks each
/// change "Accept" or "Not this one" on the phone, then sends their choice once. The accept asks for a confirmation on
/// the current trip first and shows the changes again when the trip moved meanwhile. The accepted version can be
/// undone while it is still the latest (4.3); the proposal stays decided after that.
///
/// A write keeps its action id until its outcome is known: tapping again while it is unknown sends nothing new, and
/// `refresh()` settles it after the store's reconciliation (no second change on a weak network). Words come from
/// `LioStatusCopy` (U-5).
@MainActor @Observable
final class LioTripChangeFlow {
    /// The traveler's mark on one change, before or after sending.
    enum Decision: Equatable {
        case open, chosen, skipped
        /// Sent and saved.
        case accepted
        /// Ended with the proposal without being accepted.
        case notTaken
    }

    /// Why a write was not saved, kept as the server or the store said it and put in words only when shown, so the
    /// words follow the page's language.
    enum Refusal: Equatable {
        case reason(JourneyV1.Reason?)
        case failure(LioJourneyFailure)

        /// In the traveler's words; empty when there is nothing to tell them (U-5 §3: codes are never shown).
        func text(_ language: LioLanguage) -> String {
            switch self {
            case .reason(let reason): LioTripChangeFlow.reason(reason, language)
            case .failure(let failure): LioTripChangeFlow.reason(failure, language)
            }
        }
    }

    enum Status: Equatable {
        case working
        /// The trip moved: these are the chosen changes as they would be now. Look again, then accept them or go back.
        case review([LioTripChange])
        case saved
        case unknown
        /// Not saved, and why (said in the card's current language: `Refusal.text`).
        case failed(Refusal)
        /// The traveler turned the whole proposal down.
        case declined
        case declineFailed(Refusal)
        case undone
        /// The undo was not saved: the accepted version stays.
        case undoFailed(Refusal)
    }

    let proposalRef: String
    /// The proposal's summary as the server wrote it, when the display rules permit it (else empty: the card shows
    /// none).
    let summary: String
    private(set) var changes: [LioTripChange]
    private(set) var decisions: [Int: Decision]
    private(set) var status: Status?
    /// The version the accept made: undo goes back exactly that one while it is the latest.
    private(set) var acceptedVersion: Int?

    @ObservationIgnored private let journey: any LioTripChangeJourney
    @ObservationIgnored private let makeID: @MainActor () -> String
    /// The language of the status line; the page sets it again when its own changes.
    var language: LioLanguage
    /// The write on its way, kept with its id until its outcome is known.
    @ObservationIgnored private var pending: Pending?
    /// One `refresh()` at a time: the card calls it when it appears and every 5 s while the outcome is unknown.
    @ObservationIgnored private var refreshing = false

    private struct Pending {
        enum Kind: Equatable { case accept, decline, undo }
        let id: String
        let kind: Kind
        var ops: Set<Int> = []
        var confirmation: String?
        /// The confirmation's diff, shown once saved.
        var shown: [LioTripChange] = []
        /// `undo`: the version it undoes.
        var undoing: Int?
    }

    init(proposal: JourneyV1.Proposal, journey: any LioTripChangeJourney, language: LioLanguage,
         makeID: @escaping @MainActor () -> String = { JourneyV1.newActionID() }) {
        let changes = LioTripChange.changes(of: proposal)
        self.proposalRef = proposal.proposalRef
        self.summary = LioTripDisplayText.permits(proposal.summary) ? proposal.summary : ""
        self.changes = changes
        self.decisions = Dictionary(changes.map { ($0.op, Decision.open) }, uniquingKeysWith: { first, _ in first })
        self.journey = journey
        self.language = language
        self.makeID = makeID
    }

    var isBusy: Bool { status == .working }

    /// The proposal is no longer pending (expired, or decided elsewhere): nothing more can be sent from the card.
    private(set) var ended = false

    func end() { ended = true }

    /// Invalidate even a card leaving the screen: its confirmation may still be on the way.
    /// A refused proposal returning later gets a fresh card. Keep actual writes (including unknown outcomes)
    /// and their receipts tied to the original action, even if the proposal appears again.
    func retainForSnapshot(isPending: Bool) -> Bool {
        if isPending {
            if ended {
                switch status {
                case .failed?, .declineFailed?: return false
                default: break
                }
            }
            ended = false
            return true
        }
        end()
        switch status {
        case nil, .review?: return decisions.values.contains { $0 == .accepted || $0 == .notTaken }
        case .working?: return pending != nil
        default: return true
        }
    }

    /// Showing the changes again before they are accepted (`.review`), while the proposal is still pending.
    var isReviewing: Bool {
        guard !ended, case .review = status else { return false }
        return true
    }

    /// Still being chosen: nothing was sent, or what was sent was not saved and may be sent again (while the proposal
    /// is still pending).
    var isChoosing: Bool {
        guard !ended else { return false }
        switch status {
        case nil, .failed?, .declineFailed?: return !decisions.values.contains { $0 == .accepted || $0 == .notTaken }
        default: return false
        }
    }

    var chosen: Set<Int> { Set(decisions.filter { $0.value == .chosen }.keys) }
    var open: [LioTripChange] { changes.filter { decisions[$0.op] == .open } }

    /// The stops to mark on the day list, the map and Today: those of changes not turned down.
    var touchedStops: Set<String> {
        changes.filter { [.open, .chosen, .accepted].contains(decisions[$0.op]) }
            .reduce(into: Set<String>()) { $0.formUnion($1.touchedStops) }
    }

    var canUndo: Bool {
        guard status == .saved || { if case .undoFailed = status { true } else { false } }(),
              let version = acceptedVersion else { return false }
        return journey.currentTripVersion == version
    }

    // MARK: - Choosing (nothing is sent)

    /// "Accept" on one change: it and every change it needs are chosen.
    func choose(_ op: Int) {
        guard isChoosing, !isBusy else { return }
        for needed in LioTripChange.closure([op], in: changes) where decisions[needed] != nil { decisions[needed] = .chosen }
    }

    /// "Not this one": it and every change that needs it, directly or through another, are skipped.
    func skip(_ op: Int) {
        guard isChoosing, !isBusy, decisions[op] != nil else { return }
        var gone: Set<Int> = [op]
        var grew = true
        while grew {
            grew = false
            for change in changes where !gone.contains(change.op) && !gone.isDisjoint(with: change.dependsOn) {
                gone.insert(change.op)
                grew = true
            }
        }
        for skipped in gone { decisions[skipped] = .skipped }
    }

    /// Back to undecided.
    func reset(_ op: Int) {
        guard isChoosing, !isBusy, decisions[op] != nil else { return }
        decisions[op] = .open
    }

    // MARK: - Sending

    /// Sends the choice: the chosen changes are accepted (the rest end with the proposal); with none chosen and every
    /// one skipped, the proposal is declined.
    func send() async {
        if status == .unknown { await refresh(); return }
        guard isChoosing, !isBusy else { return }
        if chosen.isEmpty {
            guard open.isEmpty else { return }
            await decline()
        } else {
            await accept(chosen)
        }
    }

    /// "Accept all": every change not skipped.
    func acceptAll() async {
        if status == .unknown { await refresh(); return }
        guard isChoosing, !isBusy else { return }
        for change in changes where decisions[change.op] == .open { decisions[change.op] = .chosen }
        await accept(chosen)
    }

    /// "Not these": the whole proposal.
    func declineAll() async {
        if status == .unknown { await refresh(); return }
        guard isChoosing, !isBusy else { return }
        await decline()
    }

    /// The traveler looked at the changes again (`.review`) and still wants them.
    func acceptReviewed() async {
        guard isReviewing, let pending, let confirmation = pending.confirmation else { return }
        status = .working
        settle(await journey.accept(proposalRef: proposalRef, opIDs: pending.ops.sorted(), confirmation: confirmation,
                                    actionID: pending.id))
    }

    /// The traveler looked again and does not want them as they are now: back to choosing; nothing was sent.
    func leaveReview() {
        guard case .review = status else { return }
        pending = nil
        status = nil
    }

    func undo() async {
        if status == .unknown { await refresh(); return }
        guard canUndo, let version = acceptedVersion else { return }
        let id = makeID()
        pending = Pending(id: id, kind: .undo, undoing: version)
        status = .working
        settle(await journey.undo(actionID: id))
    }

    /// A write whose outcome was unknown, once the store's reconciliation settled its id: the outcome it learned is
    /// shown as it is (saved, or not saved; not found after the in-flight window is not saved, and the traveler may
    /// send again, with a new id). While the id is still unsettled nothing is sent.
    ///
    /// Without a learned outcome (taken elsewhere), an accept or decline is sent again with the same id and the same
    /// body, and the server answers with what it recorded (section 6); an undo is not (its body names the version it
    /// undoes, which the store no longer shows) and counts as not saved.
    func refresh() async {
        guard status == .unknown, !refreshing, let pending else { return }
        refreshing = true
        defer { refreshing = false }
        await journey.reconcile()
        // Settled meanwhile (another tap, the card coming back): nothing more to do here.
        guard status == .unknown, self.pending?.id == pending.id, !journey.unresolved.contains(pending.id) else { return }
        switch journey.takeSettled(pending.id) {
        case .result(let result)?:
            settle(result.state == .saved || result.state == .proposed ? .saved(result) : .notSaved(result))
        case .missing?:
            settle(.failed(.unknownAction))
        case nil:
            switch pending.kind {
            case .accept:
                guard let confirmation = pending.confirmation else { return }
                status = .working
                settle(await journey.accept(proposalRef: proposalRef, opIDs: pending.ops.sorted(),
                                            confirmation: confirmation, actionID: pending.id))
            case .decline:
                status = .working
                settle(await journey.decline(proposalRef: proposalRef, actionID: pending.id))
            case .undo:
                settle(.failed(.unknownAction))
            }
        }
    }

    // MARK: - Internals

    private func decline() async {
        let id = makeID()
        pending = Pending(id: id, kind: .decline)
        status = .working
        settle(await journey.decline(proposalRef: proposalRef, actionID: id))
    }

    private func accept(_ ops: Set<Int>) async {
        guard !ops.isEmpty else { return }
        status = .working
        let reply = await journey.confirmation(proposalRef: proposalRef, opIDs: ops.sorted())
        guard !ended else { return }
        switch reply {
        case .failure(let failure):
            status = .failed(.failure(failure))
        case .success(.refused(let result)):
            status = .failed(.reason(result.reason))
        case .success(.issued(let confirmation)):
            let now = LioTripChange.changes(proposalRef: proposalRef, diff: confirmation.diff)
            let id = makeID()
            pending = Pending(id: id, kind: .accept, ops: ops, confirmation: confirmation.reference, shown: now)
            let nowByOp = Dictionary(now.map { ($0.op, $0.entries) }, uniquingKeysWith: { first, _ in first })
            let shown = changes.filter { ops.contains($0.op) }
            if shown.contains(where: { nowByOp[$0.op] ?? [] != $0.entries }) {
                status = .review(now.filter { ops.contains($0.op) })
                return
            }
            settle(await journey.accept(proposalRef: proposalRef, opIDs: ops.sorted(), confirmation: confirmation.reference,
                                        actionID: id))
        }
    }

    private func settle(_ outcome: LioJourneyStore.Outcome) {
        guard let pending else { return }
        switch outcome {
        case .saved(let result):
            switch pending.kind {
            case .accept:
                // The changes as the confirmation applied them are what was saved.
                let saved = Dictionary(pending.shown.map { ($0.op, $0) }, uniquingKeysWith: { first, _ in first })
                changes = changes.map { saved[$0.op] ?? $0 }
                for change in changes {
                    decisions[change.op] = pending.ops.contains(change.op) ? .accepted : .notTaken
                }
                acceptedVersion = result.trip?.version
                status = .saved
            case .decline:
                for change in changes { decisions[change.op] = .notTaken }
                status = .declined
            case .undo:
                acceptedVersion = nil
                status = .undone
            }
            self.pending = nil
        case .notSaved(let result):
            settleFailure(.reason(result.reason), for: pending.kind)
        case .unknown:
            status = .unknown
        case .failed(let failure):
            settleFailure(.failure(failure), for: pending.kind)
        }
    }

    private func settleFailure(_ refusal: Refusal, for kind: Pending.Kind) {
        pending = nil
        status = switch kind {
        case .accept: .failed(refusal)
        case .decline: .declineFailed(refusal)
        case .undo: .undoFailed(refusal)
        }
    }

    // MARK: - Words

    /// The status line (U-5 `LioStatusCopy`), with the trip's title as the object; nil while there is none.
    func line(title: String) -> String? {
        switch status {
        case nil, .working?: nil
        case .failed? where ended, .declineFailed? where ended, .review? where ended:
            language.text("This suggestion has ended. Ask Lio again if you still want these changes.",
                          "这条建议已经结束。还想这样改的话，请再问一次 Lio。")
        case .review?:
            language.text("Your trip changed since Lio suggested this. Look again before you accept.",
                          "Lio 提出修改之后，行程又变过了。请再看一遍再接受。")
        case .saved?: LioStatusCopy.line(.tripSave, .done, label: title, language)
        case .unknown? where pending?.kind == .undo:
            language.text("Checking whether your changes were undone.", "正在确认是否已撤销修改")
        case .unknown? where pending?.kind == .decline:
            language.text("Checking whether these changes were declined.", "正在确认是否已拒绝这些修改")
        case .unknown?: LioStatusCopy.line(.tripSave, .submittedUnknown, label: title, language)
        case .failed(let refusal)?:
            LioStatusCopy.line(.tripSave, .failed, label: title, reason: refusal.text(language), language)
        case .declineFailed(let refusal)?: declineLine(refusal.text(language))
        case .declined?: language.text("You turned these changes down. Your trip is as it was.", "这些修改你没有采用，行程没有变。")
        case .undone?: language.text("Undone. Your trip is back to how it was before.", "已撤销，行程回到修改之前的样子。")
        case .undoFailed(let refusal)?: undoLine(refusal.text(language))
        }
    }

    private func declineLine(_ reason: String) -> String {
        reason.isEmpty ? language.text("Could not decline these changes.", "没能拒绝这些修改。")
                       : language.text("Could not decline these changes: \(reason)", "没能拒绝这些修改：\(reason)")
    }

    private func undoLine(_ reason: String) -> String {
        reason.isEmpty ? language.text("Could not undo the changes.", "没能撤销这次修改。")
                       : language.text("Could not undo the changes: \(reason)", "没能撤销这次修改：\(reason)")
    }

    var tone: LioStatusTone? {
        switch status {
        case .saved?: .done
        case .failed? where ended, .declineFailed? where ended: .waiting
        case .failed?, .declineFailed?, .undoFailed?: .failed
        case .unknown?, .review?, .declined?, .undone?: .waiting
        case nil, .working?: nil
        }
    }

    /// A refusal in the traveler's words (U-5 §3: reason codes are never shown as they are).
    nonisolated static func reason(_ reason: JourneyV1.Reason?, _ language: LioLanguage) -> String {
        switch reason {
        case .stale?, .version?, .journey?, .confirmation?:
            language.text("the trip changed meanwhile; look at it again", "行程刚刚变过，请再看一遍")
        case .expired?, .unknownProposal?:
            language.text("this suggestion has expired; ask Lio again", "这条建议已经过期，请再问一次 Lio")
        case .alreadyDecided?: language.text("this was already decided", "这条已经处理过了")
        case .protected?: language.text("it would change a stop you placed yourself", "这会改动你自己排的安排")
        case .overlap?: language.text("two stops would overlap in time", "会有两个安排时间重叠")
        case .tooLarge?: language.text("the trip would be too long", "行程会超出长度上限")
        case .place?: language.text("the place could not be found", "找不到这个地点")
        case .undoUnavailable?: language.text("the trip has changed since, so this cannot be undone", "之后行程又改过，没法撤销了")
        case .busy?: language.text("the service is busy; try again shortly", "服务正忙，请稍后再试")
        case .order?, .invalid?, .idReused?, .other?, nil: ""
        }
    }

    nonisolated static func reason(_ failure: LioJourneyFailure, _ language: LioLanguage) -> String {
        switch failure {
        case .signInRequired, .denied: language.text("sign in again", "请重新登录")
        case .busy: reason(JourneyV1.Reason.busy, language)
        case .dependencyMissing: language.text("accept it together with the change it goes with", "要和另一项修改一起接受")
        default: ""
        }
    }
}
