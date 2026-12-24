#if os(iOS)
import CJRunClient
import SwiftUI

/// The chat card for a planned trip: title, day and stop counts, and a button that opens the day-by-day page.
struct LioPlanCard: View {
    let plan: LioPlanSummary
    let language: LioLanguage
    let open: () -> Void
    @Environment(\.lioChatTripFlags) private var flags

    var body: some View {
        LioChatTripCard(title: plan.title, days: plan.days.count, dates: plan.days.compactMap(\.date),
                        language: language) {
            cardControls()
        }
    }

    @ViewBuilder
    private func cardControls() -> some View {
        let base = VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Label(language.text("Trip plan", "行程方案"), systemImage: "map")
                .font(.caption.weight(.semibold)).foregroundStyle(LioTheme.inkSecondary)
            Text(plan.title).font(LioTheme.display(.headline)).foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true).accessibilityAddTraits(.isHeader)
            Text(language.text("\(plan.days.count) days · \(plan.stopCount) stops", "\(plan.days.count) 天 · \(plan.stopCount) 个地点"))
                .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                .lioNumericStyle(value: "\(plan.days.count)-\(plan.stopCount)")
            if flags[.unroll], let day = plan.itinerary.days.first, !day.stops.isEmpty {
                LioChatTripStops(day: day, language: language)
            }
            Button(action: open) {
                Label(language.text("View day by day", "按天查看"), systemImage: "list.bullet.below.rectangle")
            }
            .buttonStyle(LioPrimaryButtonStyle())
            .accessibilityIdentifier("lio.plan.open")
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)

        Group {
            if flags[.unroll] || flags[.seal] {
                base
            } else {
                base.lioElevatedCard(cornerRadius: LioTheme.Radius.card)
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.plan.card")
    }
}

/// The day-by-day page in its own navigation stack, closed with Done.
struct LioPlanSheet: View {
    let plan: LioPlanSummary
    let language: LioLanguage
    let actions: LioItineraryTimelineView.Actions
    @Environment(\.dismiss) private var dismiss

    /// A tool opened from a place (#1740) shows in the Tools tab, so this sheet closes.
    private var closingOnTool: LioItineraryTimelineView.Actions {
        var actions = actions
        actions.openedTool = { dismiss() }
        return actions
    }

    var body: some View {
        NavigationStack {
            LioItineraryTimelineView(itinerary: plan.itinerary, language: language, startDate: plan.startDate,
                                     actions: closingOnTool)
                .toolbar {
                    ToolbarItem(placement: .confirmationAction) {
                        Button { dismiss() } label: {
                            RunReadableText(text: language.text("Done", "完成"), color: LioTheme.vermilion).fixedSize()
                                .frame(minHeight: 44)
                        }
                        .accessibilityLabel(language.text("Done", "完成"))
                        .accessibilityIdentifier("lio.plan.done")
                    }
                }
        }
        .tint(LioTheme.vermilion)
    }
}
#endif
