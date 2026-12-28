#if os(iOS)
import SwiftUI
import UIKit

/// The buttons under a trip place (#1740), from `LioPlaceActions`. Taxi and booking open their tools through the
/// router; the driver card is the shared show card; directions open a maps app. Identifiers are
/// `<prefix>.taxi.<stop id>`, `<prefix>.driver.<stop id>`, `<prefix>.navigate.<stop id>` and `<prefix>.book.<stop id>`;
/// the driver card's are `<prefix>.driver.card.*`.
struct LioPlaceActionRow: View {
    let stop: LioRichItinerary.Stop
    let language: LioLanguage
    var identifierPrefix: String
    /// Called after a tool opened, for example to close the sheet this row is in.
    var openedTool: (@MainActor () -> Void)?
    /// #2697: at most two buttons in the row, the rest under "More". Off (the default), every action is a button.
    var compact = false
    var roadbook: LioRoadbook?
    var savedPlans: LioSavedPlansModel?
    var selectedScope: LioTaxiTripPlaces.SelectedScope?
    var canvasStore: LioTripCanvasStore? = nil
    @Environment(LioRouter.self) private var router: LioRouter?
    @Environment(\.lioTaxiEntry) private var taxiEntry
    @Environment(\.lioTaxiSelectedScope) private var liveScope

    private var canUseStop: Bool {
        guard let roadbook else { return true }
        return roadbook.selectionAccess(opened: selectedScope, current: liveScope, saved: savedPlans,
                                        canvasStore: canvasStore) == .current
    }

    @State private var showingDriver = false
    @State private var mapsUnavailable = false
    @Environment(\.dynamicTypeSize) private var typeSize

    private var actions: LioPlaceActions {
        var context = LioToolContext(language: language)
        context.taxiEntry = taxiEntry
        let visible = Set(LioToolCatalog.visible(context.availability()))
        let routable = router?.toolsShown == true
        var actions = LioPlaceActions(stop: stop) { routable && visible.contains($0) }
        if let roadbook {
            actions.bindTaxi(in: roadbook, stopID: stop.id, saved: savedPlans, candidates: taxiEntry?.tripPlaces ?? [],
                             selectedScope: selectedScope, canvasStore: canvasStore)
        }
        return actions
    }

    var body: some View {
        let actions = actions
        if !actions.actions.isEmpty {
            Group {
                // Above Large the buttons always stack, like the plan page's own buttons (675c5916): measured with
                // ViewThatFits, the row kept its default-size layout when larger text was asked for, so the
                // accessibility audit found labels that neither grew nor fit (#1843).
                if compact {
                    compactRow(actions)
                } else if typeSize > .large {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) { buttons(actions) }
                } else {
                    ViewThatFits(in: .horizontal) {
                        HStack(spacing: LioTheme.Spacing.xs) { buttons(actions) }
                        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) { buttons(actions) }
                    }
                }
            }
            .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
            .fullScreenCover(isPresented: $showingDriver) {
                if canUseStop, let card = actions.driver {
                    LioShowCardSheet(language: language, content: card, title: language.text("Show the driver", "给司机看"),
                                     identifierPrefix: "\(identifierPrefix).driver.card")
                }
            }
            .alert(language.text("Maps couldn’t open this place.", "地图无法打开这个地点。"), isPresented: $mapsUnavailable) {
                Button(language.text("OK", "好"), role: .cancel) {}
            }
        }
    }

    /// The first two actions as buttons and the others in a menu; the buttons stack above Large like the full row.
    @ViewBuilder private func compactRow(_ actions: LioPlaceActions) -> some View {
        let kinds = actions.actions
        let shown = Array(kinds.prefix(2))
        let more = Array(kinds.dropFirst(2))
        let row = Group {
            ForEach(shown, id: \.self) { kind in button(kind, actions) }
            if !more.isEmpty {
                Menu {
                    ForEach(more, id: \.self) { kind in button(kind, actions) }
                } label: {
                    Label(language.text("More", "更多"), systemImage: "ellipsis")
                }
                .accessibilityIdentifier("\(identifierPrefix).more.\(stop.id)")
            }
        }
        if typeSize > .large {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) { row }
        } else {
            ViewThatFits(in: .horizontal) {
                HStack(spacing: LioTheme.Spacing.xs) { row }
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) { row }
            }
        }
    }

    @ViewBuilder private func button(_ kind: LioPlaceActions.Action, _ actions: LioPlaceActions) -> some View {
        switch kind {
        case .taxi: taxiButton(actions)
        case .driver: driverButton(actions)
        case .navigate: navigationButton(actions)
        case .book: bookingButton(actions)
        }
    }

    @ViewBuilder private func buttons(_ actions: LioPlaceActions) -> some View {
        taxiButton(actions)
        driverButton(actions)
        navigationButton(actions)
        bookingButton(actions)
    }

    @ViewBuilder private func taxiButton(_ actions: LioPlaceActions) -> some View {
        if let route = actions.taxi {
            Button { open(route) } label: { Label(language.ride("Ride", "打车"), systemImage: "car.fill") }
                .accessibilityIdentifier("\(identifierPrefix).taxi.\(stop.id)")
        }
    }

    @ViewBuilder private func driverButton(_ actions: LioPlaceActions) -> some View {
        if actions.driver != nil {
            Button { if canUseStop { showingDriver = true } } label: {
                Label(language.text("Show driver", "给司机看"), systemImage: "person.text.rectangle")
            }
            .accessibilityIdentifier("\(identifierPrefix).driver.\(stop.id)")
        }
    }

    @ViewBuilder private func navigationButton(_ actions: LioPlaceActions) -> some View {
        if let navigation = actions.navigation {
            Button { navigate(navigation) } label: {
                Label(language.text("Directions", "导航"), systemImage: "arrow.triangle.turn.up.right.diamond")
            }
            .accessibilityIdentifier("\(identifierPrefix).navigate.\(stop.id)")
        }
    }

    @ViewBuilder private func bookingButton(_ actions: LioPlaceActions) -> some View {
        if let route = actions.booking {
            Button { open(route) } label: { Label(language.text("Book", "预约"), systemImage: "ticket") }
                .accessibilityIdentifier("\(identifierPrefix).book.\(stop.id)")
        }
    }

    private func open(_ route: LioRoute) {
        guard canUseStop else { return }
        if route.taxiReference != nil {
            guard let place = LioTaxiPlace(route: route), place.usable(in: taxiEntry?.tripPlaces ?? []) else { return }
        }
        if router?.open(route) == true { openedTool?() }
    }

    private func navigate(_ navigation: LioPlaceActions.Navigation) {
        guard canUseStop else { return }
        let urls = navigation.urls
        Task { @MainActor in
            for url in urls { if await UIApplication.shared.open(url) { return } }
            mapsUnavailable = true
        }
    }
}
#endif
