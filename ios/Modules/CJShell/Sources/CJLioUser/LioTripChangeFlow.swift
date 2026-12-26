import CJTripClient
import Foundation
import Observation

struct LioTripChangeBasis: Equatable {
    let journeyID: String
    let tripVersion: Int?
    let needsVersion: Int?
}

/// U-4 (#2839): what the change card needs from the journey (contracts/journey/V1.md 4.2 and 4.3). `LioJourneyStore`
/// is the one in the App; tests give their own.
@MainActor
protocol LioTripChangeJourney: AnyObject {
    /// The Trip version the snapshot shows now (nil: no Trip yet).
    var currentTripVersion: Int? { get }
    var confirmationNow: Date { get }
    func basis(for proposal: JourneyV1.Proposal) -> LioTripChangeBasis?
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
    var confirmationNow: Date { .now }
    func basis(for proposal: JourneyV1.Proposal) -> LioTripChangeBasis? {
        guard let snapshot, let id = snapshot.journey?.journeyID, snapshot.proposals.contains(proposal) else { return nil }
        return .init(journeyID: id, tripVersion: currentTripVersion, needsVersion: snapshot.facts?.needsVersion)
    }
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
        case unreadable

        /// In the traveler's words; empty when there is nothing to tell them (U-5 §3: codes are never shown).
        func text(_ language: LioLanguage) -> String {
            switch self {
            case .reason(let reason): LioTripChangeFlow.reason(reason, language)
            case .failure(let failure): LioTripChangeFlow.reason(failure, language)
            case .unreadable:
                language.text("Some changes cannot be shown. Ask Lio for a new suggestion.",
                              "部分修改无法完整显示，请让 Lio 重新提议。")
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
        var issued: JourneyV1.Confirmation?
        /// The confirmation's diff, shown once saved.
        var shown: [LioTripChange] = []
        var basis: LioTripChangeBasis?
        /// `undo`: the version it undoes.
        var undoing: Int?
    }

    init(proposal: JourneyV1.Proposal, journey: any LioTripChangeJourney, language: LioLanguage,
         makeID: @escaping @MainActor () -> String = { JourneyV1.newActionID() }) {
        let changes = LioTripChange.changes(of: proposal)
        self.proposal = proposal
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
    func retainForSnapshot(_ incoming: JourneyV1.Proposal?) -> Bool {
        if let incoming {
            if incoming != proposal && (isChoosing || isReviewing || (isBusy && pending == nil)) {
                end()
                return false
            }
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

    // Compare the canonical server rows, not their abbreviated stop labels. In particular a fact's
    // observation (including its old value) is not part of LioTripChange.Entry.
    private let proposal: JourneyV1.Proposal
    private var savedDiff: [JourneyV1.DiffEntry] = []

    var displayedChanges: [LioTripChange] {
        guard let pending, pending.kind == .accept else { return changes }
        return changes.map { old in pending.shown.first { $0.op == old.op } ?? old }
    }

    func lines(for change: LioTripChange, language: LioLanguage) -> [LioTripChangeText.Line]? {
        let rows: [JourneyV1.DiffEntry]
        if let pending, pending.ops.contains(change.op), let issued = pending.issued {
            rows = issued.diff.filter { $0.op == change.op }
        } else if decisions[change.op] == .accepted {
            rows = savedDiff.filter { $0.op == change.op }
        } else {
            guard let op = proposal.ops.first(where: { $0.op == change.op }) else { return nil }
            rows = op.diff
        }
        return Self.lines(rows, language)
    }

    private static func lines(_ rows: [JourneyV1.DiffEntry], _ language: LioLanguage) -> [LioTripChangeText.Line]? {
        var lines: [LioTripChangeText.Line] = []
        for row in rows {
            let entry = LioTripChange.Entry(row)
            let line = LioTripChangeText.line(entry, language)
            if let fact = entry.fact {
                guard let after = row.afterJSON, let next = factText(after, fact, language) else { return nil }
                let old: String
                if let before = row.beforeJSON {
                    guard let previous = factText(before, fact, language) else { return nil }
                    old = previous
                } else {
                    old = language.text("Not provided", "未提供")
                }
                lines.append(.init(title: line.title, before: old, after: next))
            } else {
                if case .other = entry.kind { return nil }
                guard line.before != nil || line.after != nil,
                      row.beforeJSON == nil || line.before != nil,
                      row.afterJSON == nil || line.after != nil,
                      entry.before == nil || entry.before?.nameZH != nil,
                      entry.after == nil || entry.after?.nameZH != nil else { return nil }
                lines.append(line)
            }
        }
        return lines
    }

    // JOURNEY@1 §5 uses NEEDS observations. Never render an unknown shape as a made-up value or raw JSON.
    private enum ObservationState: String { case missing, unknown, uncertain, known }

    private static func factText(_ bytes: Data, _ fact: LioTripChange.Fact, _ language: LioLanguage) -> String? {
        let value: JourneyV1.Value
        do { value = try JourneyV1.Value.json(bytes) } catch { return nil }
        func safe(_ text: String) -> Bool {
            !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && LioTripDisplayText.permits(text)
                && text.rangeOfCharacter(from: .controlCharacters) == nil
        }
        func observation(_ value: JourneyV1.Value) -> String? {
            guard case .object(let row) = value, case .string(let name) = row["state"],
                  let state = ObservationState(rawValue: name) else { return nil }
            switch state {
            case .missing where row.count == 1: return language.text("Missing", "尚未填写")
            case .unknown where row.count == 1: return language.text("Not yet known", "尚不确定")
            case .uncertain where row.count == 2:
                guard case .string(let note) = row["note"], safe(note) else { return nil }
                return language.text("Uncertain (\(note))", "不确定（\(note)）")
            case .known where row.count == 2:
                if fact == .partySize {
                    guard case .int(let n) = row["value"], n > 0 else { return nil }
                    return language.text(n == 1 ? "1 traveler" : "\(n) travelers", "\(n) 人")
                }
                guard case .string(let text) = row["value"], safe(text) else { return nil }
                return text
            default: return nil
            }
        }
        switch fact {
        case .partySize, .pace: return observation(value)
        case .arrival, .departure:
            guard case .object(let event) = value, event.count == 4 else { return nil }
            var parts: [String] = []
            for (key, label) in [("date", language.text("Date", "日期")), ("time", language.text("Time", "时间")),
                                 ("timezone", language.text("Time zone", "时区")), ("place", language.text("Place", "地点"))] {
                guard let field = event[key], let shown = observation(field) else { return nil }
                parts.append("\(label) \(shown)")
            }
            return parts.joined(separator: "\n")
        case .fixedItem, .other: return nil
        }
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
        guard isReviewing else { return }
        await submitConfirmed()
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
                await submitConfirmed()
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
        guard let basis = journey.basis(for: proposal) else {
            status = .failed(.reason(.stale))
            return
        }
        status = .working
        let reply = await journey.confirmation(proposalRef: proposalRef, opIDs: ops.sorted())
        guard !ended else { return }
        switch reply {
        case .failure(let failure):
            status = .failed(.failure(failure))
        case .success(.refused(let result)):
            status = .failed(.reason(result.reason))
        case .success(.issued(let confirmation)):
            guard journey.basis(for: proposal) == basis else {
                status = .failed(.reason(.stale))
                return
            }
            let selected = proposal.ops.filter { ops.contains($0.op) }
            let diff = Dictionary(grouping: confirmation.diff, by: \.op)
            guard Set(diff.keys).isSubset(of: ops),
                  Self.lines(confirmation.diff, language) != nil else {
                status = .failed(.unreadable)
                return
            }
            let now = LioTripChange.changes(proposalRef: proposalRef, diff: confirmation.diff, proposal: proposal)
            pending = Pending(id: makeID(), kind: .accept, ops: ops, issued: confirmation, shown: now, basis: basis)
            if selected.contains(where: { $0.diff != (diff[$0.op] ?? []) }) {
                status = .review(now)
                return
            }
            await submitConfirmed()
        }
    }

    /// Both the immediate and reviewed paths use the same check at the write boundary.
    private func submitConfirmed() async {
        guard !ended, let pending, let issued = pending.issued else { return }
        guard let expiry = LioCachedFormatters.parseISO8601InternetDateTime(issued.expiresAt),
              let proposalExpiry = LioCachedFormatters.parseISO8601InternetDateTime(proposal.expiresAt),
              min(expiry, proposalExpiry) > journey.confirmationNow else {
            // A lapsed confirmation is not evidence of the outcome of an earlier write.
            if status != .unknown { settleFailure(.reason(.confirmation), for: .accept) }
            return
        }
        guard journey.basis(for: proposal) == pending.basis else {
            if status != .unknown { settleFailure(.reason(.stale), for: .accept) }
            return
        }
        guard canShowSelection else {
            settleFailure(.unreadable, for: .accept)
            return
        }
        status = .working
        settle(await journey.accept(proposalRef: proposalRef, opIDs: pending.ops.sorted(),
                                    confirmation: issued.reference, actionID: pending.id))
    }

    /// An operation with an empty diff on both reads is a no-op. A disappeared change cannot be accepted unseen.
    var canShowSelection: Bool {
        guard let pending, let issued = pending.issued else { return false }
        let shown = Set(issued.diff.map(\.op))
        return proposal.ops.allSatisfy { !pending.ops.contains($0.op) || $0.diff.isEmpty || shown.contains($0.op) }
    }

    private func settle(_ outcome: LioJourneyStore.Outcome) {
        guard let pending else { return }
        switch outcome {
        case .saved(let result):
            switch pending.kind {
            case .accept:
                // The changes as the confirmation applied them are what was saved.
                savedDiff = pending.issued?.diff ?? []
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
