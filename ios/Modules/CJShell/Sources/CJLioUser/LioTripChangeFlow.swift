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
}

extension LioJourneyStore: LioTripChangeJourney {
    var currentTripVersion: Int? { snapshot?.trip?.version }
}

/// U-4 (#2839): one proposal on the change card. The traveler takes changes one by one ("Accept", "Not this one") or
/// all at once; each accept asks for a confirmation on the current trip first and shows the changes again when the
/// trip moved meanwhile (4.2); an accepted change can be undone while it is still the latest version (4.3).
///
/// A write keeps its action id until its outcome is known: tapping again while it is unknown sends nothing new, and
/// the store's `reconcile()` settles it by the same id (no second change on a weak network). Words come from
/// `LioStatusCopy` (U-5).
@MainActor @Observable
final class LioTripChangeFlow {
    enum Decision: Equatable { case open, accepted, skipped }

    /// Where the last write of this card stands, as the status line shows it.
    enum Status: Equatable {
        case working
        /// The trip moved: these are the changes as they would be now. Look again, then accept them.
        case review([LioTripChange])
        case saved
        case unknown
        /// Not saved; `reason` is in the traveler's words (empty: none to give).
        case failed(reason: String)
        /// The traveler turned the whole proposal down.
        case declined
        case undone
    }

    let proposalRef: String
    private(set) var changes: [LioTripChange]
    private(set) var decisions: [Int: Decision]
    private(set) var status: Status?

    @ObservationIgnored private let journey: any LioTripChangeJourney
    @ObservationIgnored private let makeID: @MainActor () -> String
    @ObservationIgnored private let language: LioLanguage
    /// The write on its way, with its id and what it was for, kept until its outcome is known.
    @ObservationIgnored private var pending: (id: String, ops: Set<Int>, confirmation: String?, kind: PendingKind)?
    /// The version the last accept made: undo goes back exactly that one while it is the latest.
    private(set) var acceptedVersion: Int?

    private enum PendingKind: Equatable { case accept, decline, undo }

    init(proposal: JourneyV1.Proposal, journey: any LioTripChangeJourney, language: LioLanguage,
         makeID: @escaping @MainActor () -> String = { JourneyV1.newActionID() }) {
        self.proposalRef = proposal.proposalRef
        let changes = LioTripChange.changes(of: proposal)
        self.changes = changes
        self.decisions = Dictionary(changes.map { ($0.op, Decision.open) }, uniquingKeysWith: { first, _ in first })
        self.journey = journey
        self.language = language
        self.makeID = makeID
    }

    var isBusy: Bool { status == .working }

    /// Changes still to decide on.
    var open: [LioTripChange] { changes.filter { decisions[$0.op] == .open } }

    /// The stops this proposal touches, for the day list, the map and Today (only while it is still to decide or
    /// was just accepted).
    var touchedStops: Set<String> {
        changes.filter { decisions[$0.op] != .skipped }.reduce(into: Set<String>()) { $0.formUnion($1.touchedStops) }
    }

    var canUndo: Bool {
        guard status == .saved, let version = acceptedVersion else { return false }
        return journey.currentTripVersion == version
    }

    // MARK: - Actions

    func accept(_ op: Int) async { await accept(LioTripChange.closure([op], in: changes).intersection(openOps)) }

    func acceptAll() async { await accept(openOps) }

    /// "Not this one": only on this card; the contract has no per-change decline. When nothing is left to decide and
    /// nothing was accepted, the proposal is declined on the server; a change another one needs goes with it.
    func skip(_ op: Int) async {
        guard !isBusy, decisions[op] == .open else { return }
        decisions[op] = .skipped
        for change in changes where decisions[change.op] == .open && change.dependsOn.contains(op) {
            decisions[change.op] = .skipped
        }
        if openOps.isEmpty, !decisions.values.contains(.accepted) { await declineAll() }
    }

    func declineAll() async {
        guard !isBusy else { return }
        if status == .unknown { await refresh(); return }
        let id = pending?.kind == .decline ? pending!.id : makeID()
        pending = (id, [], nil, .decline)
        status = .working
        settle(await journey.decline(proposalRef: proposalRef, actionID: id))
    }

    /// The traveler looked at the changes again (`.review`) and still wants them.
    func acceptReviewed() async {
        guard case .review = status, let pending, let confirmation = pending.confirmation else { return }
        status = .working
        settle(await journey.accept(proposalRef: proposalRef, opIDs: pending.ops.sorted(), confirmation: confirmation,
                                    actionID: pending.id))
    }

    func undo() async {
        if status == .unknown { await refresh(); return }
        guard canUndo else { return }
        let id = pending?.kind == .undo ? pending!.id : makeID()
        pending = (id, [], nil, .undo)
        status = .working
        settle(await journey.undo(actionID: id))
    }

    /// A write whose outcome was unknown: once the store's reconciliation has settled its id, the same request is
    /// sent again with the same id, and the server answers with the outcome it recorded (contract section 6). While
    /// the id is still unsettled nothing is sent.
    func refresh() async {
        guard status == .unknown, let pending else { return }
        await journey.reconcile()
        guard !journey.unresolved.contains(pending.id) else { return }
        status = .working
        switch pending.kind {
        case .accept:
            guard let confirmation = pending.confirmation else { return }
            settle(await journey.accept(proposalRef: proposalRef, opIDs: pending.ops.sorted(), confirmation: confirmation,
                                        actionID: pending.id))
        case .decline: settle(await journey.decline(proposalRef: proposalRef, actionID: pending.id))
        case .undo: settle(await journey.undo(actionID: pending.id))
        }
    }

    // MARK: - Internals

    private var openOps: Set<Int> { Set(open.map(\.op)) }

    private func accept(_ ops: Set<Int>) async {
        guard !isBusy, !ops.isEmpty else { return }
        // A write still unknown is never sent again as a new one: settle it first.
        if status == .unknown {
            await refresh()
            return
        }
        status = .working
        switch await journey.confirmation(proposalRef: proposalRef, opIDs: ops.sorted()) {
        case .failure(let failure):
            status = failure == .unavailable ? .failed(reason: "") : .failed(reason: Self.reason(failure, language))
        case .success(.refused(let result)):
            status = .failed(reason: Self.reason(result.reason, language))
        case .success(.issued(let confirmation)):
            let id = pending?.kind == .accept && pending?.ops == ops ? pending!.id : makeID()
            pending = (id, ops, confirmation.reference, .accept)
            let now = LioTripChange.changes(proposalRef: proposalRef, diff: confirmation.diff)
            let shown = changes.filter { ops.contains($0.op) }
            if now.map(\.entries) != shown.map(\.entries) {
                status = .review(now)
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
                for op in pending.ops { decisions[op] = .accepted }
                acceptedVersion = result.trip?.version
                status = .saved
            case .decline:
                for change in changes where decisions[change.op] == .open { decisions[change.op] = .skipped }
                status = .declined
            case .undo:
                for op in decisions.keys where decisions[op] == .accepted { decisions[op] = .open }
                acceptedVersion = nil
                status = .undone
            }
            self.pending = nil
        case .notSaved(let result):
            self.pending = nil
            status = .failed(reason: Self.reason(result.reason, language))
        case .unknown:
            status = .unknown
        case .failed(let failure):
            self.pending = nil
            status = .failed(reason: Self.reason(failure, language))
        }
    }

    // MARK: - Words

    /// The status line (U-5 `LioStatusCopy`), with the trip's title as the object; nil while there is none.
    func line(title: String) -> String? {
        switch status {
        case nil, .working?: nil
        case .review?:
            language.text("Your trip changed since Lio suggested this. Look again before you accept.",
                          "Lio 提出修改之后，行程又变过了。请再看一遍再接受。")
        case .saved?: LioStatusCopy.line(.tripSave, .done, label: title, language)
        case .unknown?: LioStatusCopy.line(.tripSave, .submittedUnknown, label: title, language)
        case .failed(let reason)?: LioStatusCopy.line(.tripSave, .failed, label: title, reason: reason, language)
        case .declined?: language.text("You turned these changes down. Your trip is as it was.", "这些修改你没有采用，行程没有变。")
        case .undone?: language.text("Undone. Your trip is back to how it was before.", "已撤销，行程回到修改之前的样子。")
        }
    }

    var tone: LioStatusTone? {
        switch status {
        case .saved?: .done
        case .failed?: .failed
        case .unknown?, .review?, .declined?, .undone?: .waiting
        case nil, .working?: nil
        }
    }

    /// A refusal in the traveler's words (U-5 §3: reason codes are never shown as they are).
    static func reason(_ reason: JourneyV1.Reason?, _ language: LioLanguage) -> String {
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

    static func reason(_ failure: LioJourneyFailure, _ language: LioLanguage) -> String {
        switch failure {
        case .signInRequired, .denied: language.text("sign in again", "请重新登录")
        case .busy: reason(.busy, language)
        case .dependencyMissing: language.text("accept it together with the change it goes with", "要和另一项修改一起接受")
        default: ""
        }
    }
}
