#if os(iOS)
import SwiftUI

/// U-4 (#2839): the change card in the chat. Each change shows what it was and what it becomes, with "Accept" and
/// "Not this one"; "Accept all" takes the rest. The status line uses the U-5 words; an accepted change can be undone
/// while it is still the latest version of the trip.
struct LioTripChangeCard: View {
    @Bindable var flow: LioTripChangeFlow
    let summary: String
    /// The trip's title, as the status line names it.
    let tripTitle: String
    let language: LioLanguage

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(language.text("Suggested changes", "建议的修改"))
                .font(.caption.weight(.semibold)).foregroundStyle(LioTheme.inkSecondary)
            if flow.isChoosing && !summary.isEmpty {
                Text(summary).font(.headline).foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if case .review(let now) = flow.status, flow.isReviewing {
                review(now)
            } else {
                ForEach(flow.displayedChanges) { change in row(change) }
                if flow.isChoosing { sendButtons }
            }
            statusLine
            if flow.canUndo {
                Button(language.text("Undo", "撤销")) { Task { await flow.undo() } }
                    .buttonStyle(LioSecondaryButtonStyle())
                    .disabled(flow.isBusy)
                    .accessibilityIdentifier("lio.tripChange.undo")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .accessibilityIdentifier("lio.tripChange.card")
        // A write whose outcome is not known yet is settled by itself, by the same id (U-5: "updates by itself"),
        // and again whenever the card comes back on screen.
        .task { await flow.refresh() }
        .task(id: flow.status == .unknown) {
            while flow.status == .unknown, !Task.isCancelled {
                try? await Task.sleep(for: .seconds(5))
                await flow.refresh()
            }
        }
    }

    @ViewBuilder private var sendButtons: some View {
        let chosen = flow.chosen.count
        Button(chosen == 0 ? language.text("Accept all", "全部接受")
                           : language.text("Accept the \(chosen) chosen", "接受选中的 \(chosen) 项")) {
            Task { if chosen == 0 { await flow.acceptAll() } else { await flow.send() } }
        }
        .buttonStyle(LioPrimaryButtonStyle())
        .disabled(flow.isBusy || (chosen == 0 && flow.open.isEmpty))
        .accessibilityIdentifier("lio.tripChange.send")
        Button(language.text("None of these", "都不要")) { Task { await flow.declineAll() } }
            .buttonStyle(LioSecondaryButtonStyle())
            .disabled(flow.isBusy)
            .accessibilityIdentifier("lio.tripChange.declineAll")
    }

    private func row(_ change: LioTripChange) -> some View {
        let decision = flow.decisions[change.op] ?? .open
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            entries(change)
            if flow.isChoosing {
                ViewThatFits(in: .horizontal) {
                    HStack(spacing: LioTheme.Spacing.xs) { buttons(change, decision) }
                    VStack(spacing: LioTheme.Spacing.xs) { buttons(change, decision) }
                }
            } else if !flow.isBusy && flow.status != .unknown {
                switch decision {
                case .accepted:
                    Label(flow.status == .undone ? language.text("Undone", "已撤销") : language.text("Accepted", "已接受"),
                          systemImage: flow.status == .undone ? "arrow.uturn.backward.circle" : "checkmark.circle.fill")
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(flow.status == .undone ? LioTheme.inkSecondary : LioTheme.jade)
                default:
                    Label(language.text("Not taken", "没有采用"), systemImage: "minus.circle")
                        .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                }
            }
        }
        .padding(.vertical, LioTheme.Spacing.xs)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.tripChange.\(change.op)")
    }

    @ViewBuilder private func entries(_ change: LioTripChange) -> some View {
        if let lines = flow.lines(for: change, language: language) {
            ForEach(Array(lines.enumerated()), id: \.offset) { _, line in
                VStack(alignment: .leading, spacing: 2) {
                    Text(line.title).font(.subheadline.weight(.semibold)).foregroundStyle(LioTheme.ink)
                    if let before = line.before {
                        Text(language.text("Was: \(before)", "改前：\(before)"))
                            .font(.subheadline).foregroundStyle(LioTheme.inkSecondary).strikethrough(line.after == nil)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    if let after = line.after {
                        Text(language.text("Now: \(after)", "改后：\(after)"))
                            .font(.subheadline).foregroundStyle(LioTheme.ink)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
        } else {
            Text(LioTripChangeFlow.Refusal.unreadable.text(language))
        }
        ForEach(LioTripChangeText.notes(change, language), id: \.self) { note in
            Text(note).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    /// "Accept" / "Not this one" mark the change on the phone; tapping the marked one again clears it. Nothing is sent
    /// until the buttons under the list.
    @ViewBuilder private func buttons(_ change: LioTripChange, _ decision: LioTripChangeFlow.Decision) -> some View {
        mark(language.text("Accept", "接受"), on: decision == .chosen, id: "\(change.op).accept") {
            decision == .chosen ? flow.reset(change.op) : flow.choose(change.op)
        }
        mark(language.text("Not this one", "不要"), on: decision == .skipped, id: "\(change.op).skip") {
            decision == .skipped ? flow.reset(change.op) : flow.skip(change.op)
        }
    }

    private func mark(_ title: String, on: Bool, id: String, _ action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Label(title, systemImage: on ? "checkmark" : "circle").labelStyle(.titleAndIcon)
        }
        .buttonStyle(LioSecondaryButtonStyle())
        .overlay {
            if on {
                RoundedRectangle(cornerRadius: LioTheme.Radius.card)
                    .stroke(LioTheme.ink, lineWidth: 2).allowsHitTesting(false)
            }
        }
        .disabled(flow.isBusy)
        .accessibilityAddTraits(on ? .isSelected : [])
        .accessibilityIdentifier("lio.tripChange.\(id)")
    }

    private func review(_ now: [LioTripChange]) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            ForEach(now) { change in entries(change) }
            if !flow.canShowSelection { Text(LioTripChangeFlow.Refusal.unreadable.text(language)) }
            Button(language.text("Accept these", "接受这些修改")) { Task { await flow.acceptReviewed() } }
                .buttonStyle(LioPrimaryButtonStyle())
                .disabled(flow.isBusy || !flow.canShowSelection)
                .accessibilityIdentifier("lio.tripChange.acceptReviewed")
            Button(language.text("Back", "返回")) { flow.leaveReview() }
                .buttonStyle(LioSecondaryButtonStyle())
                .disabled(flow.isBusy)
                .accessibilityIdentifier("lio.tripChange.leaveReview")
        }
    }

    @ViewBuilder private var statusLine: some View {
        if flow.isBusy {
            ProgressView().accessibilityIdentifier("lio.tripChange.working")
        } else if let line = flow.line(title: tripTitle) {
            Text(line)
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(color(flow.tone))
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("lio.tripChange.status")
        }
    }

    private func color(_ tone: LioStatusTone?) -> Color {
        switch tone {
        case .done?: LioTheme.jade
        case .failed?: LioTheme.vermilion
        case .waiting?, nil: LioTheme.inkSecondary
        }
    }
}
#endif

#if os(iOS) && DEBUG
import CJTripClient
import SwiftUI

/// Screenshots and the simulator (`--lio-trip-change-preview`): a made-up proposal and a journey that saves every
/// change, so the card can be tapped through without a server.
public struct LioTripChangePreview: View {
    let language: LioLanguage
    @State private var flow: LioTripChangeFlow?

    public init(language: LioLanguage) { self.language = language }

    public var body: some View {
        ScrollView {
            if let flow {
                LioTripChangeCard(flow: flow, summary: language.text("Add Beihai Park, move Jingshan Park and rename the trip",
                                                                     "加上北海公园、挪动景山公园，并改行程名"),
                                  tripTitle: language.text("Beijing", "北京"), language: language)
                    .padding(LioTheme.Spacing.md)
            }
        }
        .lioPageCanvas()
        .task {
            guard flow == nil, let proposal = Self.proposal else { return }
            flow = LioTripChangeFlow(proposal: proposal, journey: SampleJourney(), language: language)
        }
    }

    /// `--lio-trip-change-canvas-preview`: the trip page (the trip home's sample Beijing plan) with the card under its
    /// header and the stop it moves marked.
    public static func canvas(language: LioLanguage) -> some View {
        LioTripChangeCanvasPreview(language: language)
    }

    static let proposalJSON = #"{"version":"journey.1","journey":{"journey_id":"j-1","state":"active","origin":"auto","created_at":"2026-12-09T03:00:00Z","last_active_at":"2026-12-09T03:00:00Z"},"trip":null,"facts":{"needs_version":0,"fields":{}},"wishes":[],"proposals":[{"proposal_ref":"p-1","base_version":3,"expires_at":"2026-12-09T04:00:00Z","summary":"","ops":[{"op":0,"diff":[{"op":0,"kind":"add_item","item":"n1","before":null,"after":{"day":2,"time":"10:00-11:00","name":"北海公园 / Beihai Park"},"time_cleared":false}],"depends_on":[]},{"op":1,"diff":[{"op":1,"kind":"move_item","item":"2b","before":{"day":2,"time":"14:00","name":"景山公园 / Jingshan Park"},"after":{"day":4,"time":"16:30","name":"景山公园 / Jingshan Park"},"time_cleared":false,"marks":["user"]}],"depends_on":[]},{"op":2,"diff":[{"op":2,"kind":"rename_trip","before":"北京五日","after":"北京五日慢游","time_cleared":false}],"depends_on":[]}]}]}"#

    static var proposal: JourneyV1.Proposal? {
        (try? JourneyV1.snapshot(Data(proposalJSON.utf8)))?.proposals.first
    }

    @MainActor final class SampleJourney: LioTripChangeJourney {
        var confirmationNow: Date { Date(timeIntervalSince1970: 1796785200) } // 2026-12-09 03:00 UTC
        func basis(for proposal: JourneyV1.Proposal) -> LioTripChangeBasis? {
            .init(journeyID: "j-1", tripVersion: currentTripVersion, needsVersion: 0)
        }
        var currentTripVersion: Int? = 4
        var unresolved: [String] = []
        private var version = 3

        func confirmation(proposalRef: String, opIDs: [Int]?) async -> Result<JourneyV1.ConfirmationReply, LioJourneyFailure> {
            try? await Task.sleep(for: .milliseconds(300))
            guard let snapshot = try? JSONSerialization.jsonObject(with: Data(LioTripChangePreview.proposalJSON.utf8)) as? [String: Any],
                  let proposals = snapshot["proposals"] as? [[String: Any]], let ops = proposals.first?["ops"] as? [[String: Any]]
            else { return .failure(.unavailable) }
            let rows = ops.filter { (opIDs ?? []).contains($0["op"] as? Int ?? -1) }.flatMap { $0["diff"] as? [[String: Any]] ?? [] }
            let body: [String: Any] = ["confirmation": "jc1.preview", "expires_at": "2026-12-10T03:00:00Z", "diff": rows]
            guard let data = try? JSONSerialization.data(withJSONObject: body), let reply = try? JourneyV1.confirmation(data)
            else { return .failure(.unavailable) }
            return .success(reply)
        }

        func accept(proposalRef: String, opIDs: [Int], confirmation: String, actionID: String) async -> LioJourneyStore.Outcome {
            version += 1
            currentTripVersion = version
            return result(version)
        }

        func decline(proposalRef: String, actionID: String) async -> LioJourneyStore.Outcome { result(nil) }

        func undo(actionID: String) async -> LioJourneyStore.Outcome {
            version += 1
            currentTripVersion = version
            return result(version)
        }

        func reconcile() async {}

        func takeSettled(_ id: String) -> LioJourneyStore.Settled? { nil }

        private func result(_ version: Int?) -> LioJourneyStore.Outcome {
            let trip = version.map { #"{"trip_id":"t","version":\#($0),"content_sha256":"\#(String(repeating: "a", count: 64))"}"# } ?? "null"
            let body = #"{"action_id":"x","state":"saved","reason":null,"trip":\#(trip),"needs_version":null,"diff":[],"summary":""}"#
            guard let value = try? JourneyV1.writeResult(Data(body.utf8)) else { return .failed(.unavailable) }
            return .saved(value)
        }
    }
}

private struct LioTripChangeCanvasPreview: View {
    let language: LioLanguage
    @State private var model: LioTripCanvasModel?
    @State private var board: LioTripChangeBoard?

    var body: some View {
        NavigationStack {
            if let model, let board {
                LioTripCanvasView(language: language, model: model, changes: board)
            }
        }
        .task {
            guard model == nil else { return }
            model = LioTripCanvasModel(plan: LioTripHomePreview.plan(language), store: nil)
            let board = LioTripChangeBoard(journey: LioTripChangePreview.SampleJourney(), language: language)
            board.receive(LioTripChangePreview.proposal.map { [$0] } ?? [])
            self.board = board
        }
    }
}
#endif
