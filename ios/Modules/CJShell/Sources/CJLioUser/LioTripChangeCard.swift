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
            if !summary.isEmpty {
                Text(summary).font(.headline).foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if case .review(let now) = flow.status {
                review(now)
            } else {
                ForEach(flow.changes) { change in row(change) }
                if flow.open.count > 1 {
                    Button(language.text("Accept all", "全部接受")) { Task { await flow.acceptAll() } }
                        .buttonStyle(LioPrimaryButtonStyle())
                        .disabled(flow.isBusy)
                        .accessibilityIdentifier("lio.tripChange.acceptAll")
                }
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
    }

    private func row(_ change: LioTripChange) -> some View {
        let decision = flow.decisions[change.op] ?? .open
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            entries(change)
            ForEach(LioTripChangeText.notes(change, language), id: \.self) { note in
                Text(note).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            switch decision {
            case .open:
                ViewThatFits(in: .horizontal) {
                    HStack(spacing: LioTheme.Spacing.xs) { buttons(change) }
                    VStack(spacing: LioTheme.Spacing.xs) { buttons(change) }
                }
            case .accepted:
                Label(language.text("Accepted", "已接受"), systemImage: "checkmark.circle.fill")
                    .font(.subheadline.weight(.semibold)).foregroundStyle(LioTheme.jade)
            case .skipped:
                Label(language.text("Not taken", "没有采用"), systemImage: "minus.circle")
                    .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
            }
        }
        .padding(.vertical, LioTheme.Spacing.xs)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.tripChange.\(change.op)")
    }

    private func entries(_ change: LioTripChange) -> some View {
        ForEach(Array(change.entries.enumerated()), id: \.offset) { _, entry in
            let line = LioTripChangeText.line(entry, language)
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
    }

    @ViewBuilder private func buttons(_ change: LioTripChange) -> some View {
        Button(language.text("Accept", "接受")) { Task { await flow.accept(change.op) } }
            .buttonStyle(LioSecondaryButtonStyle())
            .disabled(flow.isBusy)
            .accessibilityIdentifier("lio.tripChange.\(change.op).accept")
        Button(language.text("Not this one", "不要")) { Task { await flow.skip(change.op) } }
            .buttonStyle(LioSecondaryButtonStyle())
            .disabled(flow.isBusy)
            .accessibilityIdentifier("lio.tripChange.\(change.op).skip")
    }

    private func review(_ now: [LioTripChange]) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            ForEach(now) { change in entries(change) }
            Button(language.text("Accept these", "接受这些修改")) { Task { await flow.acceptReviewed() } }
                .buttonStyle(LioPrimaryButtonStyle())
                .disabled(flow.isBusy)
                .accessibilityIdentifier("lio.tripChange.acceptReviewed")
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
                LioTripChangeCard(flow: flow, summary: language.text("Add the Temple of Heaven and rename the trip",
                                                                     "加上天坛，并改行程名"),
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

    static let proposalJSON = #"{"version":"journey.1","journey":{"journey_id":"j-1","state":"active","origin":"auto","created_at":"2026-12-09T03:00:00Z","last_active_at":"2026-12-09T03:00:00Z"},"trip":null,"facts":{"needs_version":0,"fields":{}},"wishes":[],"proposals":[{"proposal_ref":"p-1","base_version":3,"expires_at":"2026-12-09T04:00:00Z","summary":"","ops":[{"op":0,"diff":[{"op":0,"kind":"add_item","item":"n1","before":null,"after":{"day":2,"time":"10:00-11:00","name":"天坛 / Temple of Heaven"},"time_cleared":false}],"depends_on":[]},{"op":1,"diff":[{"op":1,"kind":"move_item","item":"n2","before":{"day":1,"time":"14:00-16:00","name":"景山公园 / Jingshan Park"},"after":{"day":2,"time":"15:00-16:00","name":"景山公园 / Jingshan Park"},"time_cleared":false,"marks":["user"]}],"depends_on":[]},{"op":2,"diff":[{"op":2,"kind":"rename_trip","before":"北京","after":"北京三日","time_cleared":false}],"depends_on":[]}]}]}"#

    static var proposal: JourneyV1.Proposal? {
        (try? JourneyV1.snapshot(Data(proposalJSON.utf8)))?.proposals.first
    }

    @MainActor private final class SampleJourney: LioTripChangeJourney {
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

        private func result(_ version: Int?) -> LioJourneyStore.Outcome {
            let trip = version.map { #"{"trip_id":"t","version":\#($0),"content_sha256":"\#(String(repeating: "a", count: 64))"}"# } ?? "null"
            let body = #"{"action_id":"x","state":"saved","reason":null,"trip":\#(trip),"needs_version":null,"diff":[],"summary":""}"#
            guard let value = try? JourneyV1.writeResult(Data(body.utf8)) else { return .failed(.unavailable) }
            return .saved(value)
        }
    }
}
#endif
