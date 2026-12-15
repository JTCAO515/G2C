import Observation
import SwiftUI

extension EnvironmentValues {
    @Entry var lioMapTemplateID: String? = nil
}

/// Only checked template slots can be replaced with text. Keep other map entries independent.
enum LioTripMapDestination: Equatable {
    case independent
    case unavailable
    case template(LioRichItinerary.Place)

    @MainActor static func resolve(_ place: LioTripMapPlace, saved: LioSavedPlansModel?,
                                  templateID: String?) -> Self {
        guard let templateID, LioRoadbookTemplates.checked[place.id] != nil else { return .independent }
        guard let saved, !saved.unreadable,
              let plan = saved.plans.first(where: { $0.tripID == templateID && $0.source == .template }),
              let stop = plan.itinerary.days.lazy.flatMap(\.stops).first(where: { $0.id == place.id })
        else { return .unavailable }

        let current = stop.place
        // Local aliases and order do not change a checked destination.
        guard current.driverAddress == place.address else { return .unavailable }
        if let point = current.mapPoint {
            guard point.latitude == place.latitude, point.longitude == place.longitude else { return .unavailable }
        } else {
            guard place.coordinate == nil, current.nameZH == place.nameZH, current.nameEN == place.nameEN
            else { return .unavailable }
        }
        return .template(current)
    }

    var allowsDirections: Bool {
        switch self {
        case .independent: return true
        case .unavailable: return false
        case .template(let place):
            return place.mapPoint != nil || place.driverAddress?.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty == false
        }
    }
}

/// A single tap is valid only while its destination remains continuously current.
@MainActor @Observable final class LioTripMapDriver: Identifiable {
    let id = UUID()
    let opened: LioTripMapPlace
    private let templateID: String?
    private weak var source: LioSavedPlansModel?
    private let matches: @MainActor () -> Bool
    private var ended = false

    init(opened: LioTripMapPlace, sessionIsCurrent: @escaping @MainActor () -> Bool,
         saved: LioSavedPlansModel? = nil, templateID: String? = nil) {
        self.opened = opened
        self.templateID = templateID
        self.source = saved
        let read = { @MainActor [weak saved] () -> LioTripMapDestination in
            guard sessionIsCurrent() else { return .unavailable }
            return .resolve(opened, saved: saved, templateID: templateID)
        }
        let original = read()
        matches = { original != .unavailable && read() == original }
        observe()
    }

    // Main-actor observation fires before mutation. Re-arm synchronously: an immediate
    // undo must inspect the outgoing B even when SwiftUI renders only the restored A.
    private func observe() {
        let valid = withObservationTracking { matches() } onChange: { [weak self] in
            MainActor.assumeIsolated { self?.observe() }
        }
        if !valid { ended = true }
    }

    func belongs(to saved: LioSavedPlansModel?, templateID: String?) -> Bool {
        self.templateID == templateID && (templateID == nil || source === saved)
    }

    func visible(in places: [LioTripMapPlace], selected: String?) -> LioTripMapPlace? {
        guard !ended, matches(), opened.id == selected else { return nil }
        return places.first { $0 == opened }
    }
}

#if os(iOS)
import MapKit

/// #2695 (`RDTripMapSheet`): the trip map filling the screen, the day chips on top and a sheet at the bottom. The
/// sheet lists the chosen day's places in order (each row a button VoiceOver reads one by one); a tap on a row or a
/// marker shows that place's card: both names, which day and stop, "Show the driver" and "Navigate".
struct LioTripMapFullScreen<Layer: LioTripMapLayer>: View {
    let input: LioTripMapInput
    let places: [LioTripMapPlace]
    let language: LioLanguage
    let layer: Layer
    var initialDay: Int?
    var initialSelection: String?
    @State private var day: Int?
    @State private var selected: String?
    @State private var expanded = false
    @State private var started = false
    @Environment(\.lioConsentSessionIsCurrent) private var sessionIsCurrent
    @Environment(\.lioSavedPlans) private var savedPlans
    @Environment(\.lioMapTemplateID) private var templateID
    @State private var driver: LioTripMapDriver?
    @State private var cardHeight: CGFloat = 440
    @Environment(\.dismiss) private var dismiss
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.dynamicTypeSize) private var typeSize

    private var legend: [LioTripMapScene.Legend] { LioTripMapScene(input, language: language).legend }

    var body: some View {
        let days = legend.map(\.dayNumber)
        let shown = LioTripMapDays.shown(day, in: days)
        let shownInput = input.shown(day: shown)
        let mapInput = typeSize.isAccessibilitySize ? shownInput.withoutLegLabels : shownInput
        let scene = LioTripMapScene(mapInput, language: language)
        Group {
            if let message = scene.emptyMessage {
                ScrollView {
                    if let place = places.first(where: { $0.id == selected }) {
                        placeCard(place)
                    } else {
                        LioTripMapNotice(message: message, language: language)
                        rows(LioTripMapPlaces.places(places, day: shown), showsDay: shown == nil)
                    }
                }
                .padding(.horizontal, LioTheme.Spacing.md)
            } else {
                layer.content(scene: scene, selectedID: selected) { id in
                    change { selected = id }
                }
                .accessibilityIdentifier("lio.tripmap.full.map")
                .safeAreaInset(edge: .bottom, spacing: 0) { sheet(day: shown) }
            }
        }
        .safeAreaInset(edge: .top, spacing: 0) { topBar(legend: legend, shown: shown) }
        .background(LioTheme.paper)
        .task(id: days) {
            guard !started, !days.isEmpty else { return }
            started = true
            day = LioTripMapDays.shown(initialDay, in: days)
            if let initialSelection, places.contains(where: { $0.id == initialSelection }) {
                selected = initialSelection
                day = places.first { $0.id == initialSelection }.flatMap { LioTripMapDays.shown($0.day, in: days) } ?? day
            }
        }
        .onChange(of: driverIsStale) { _, stale in
            guard stale else { return }
            // A sliding dismissal would still expose the previous destination during the transition.
            var transaction = Transaction()
            transaction.disablesAnimations = true
            withTransaction(transaction) { driver = nil }
        }
        .sheet(item: $driver) { item in
            if item.belongs(to: savedPlans, templateID: templateID),
               let place = item.visible(in: places, selected: selected) {
                LioDriverSign(language: language, nameZH: place.nameZH, nameEN: place.secondName, addressZH: place.address,
                              identifierPrefix: "lio.tripmap.driver")
            }
        }
    }

    private var driverIsStale: Bool {
        guard let driver else { return false }
        return !driver.belongs(to: savedPlans, templateID: templateID)
            || driver.visible(in: places, selected: selected) == nil
    }

    /// Animates `update` unless Reduce Motion is on.
    private func change(_ update: () -> Void) {
        if reduceMotion { update() } else { withAnimation(.snappy(duration: 0.25), update) }
    }

    private func topBar(legend: [LioTripMapScene.Legend], shown: Int?) -> some View {
        HStack(spacing: LioTheme.Spacing.xs) {
            Button { dismiss() } label: {
                // A fixed size: the circle is 44 pt at every text size (Large Content Viewer shows the label).
                Image(systemName: "xmark").font(.system(size: 17, weight: .semibold)).foregroundStyle(LioTheme.ink)
                    .frame(width: 44, height: 44)
                    .background(LioTheme.surface, in: Circle())
                    .overlay(Circle().stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth))
            }
            .buttonStyle(.plain)
            .accessibilityLabel(language.text("Close map", "关闭地图"))
            .accessibilityShowsLargeContentViewer()
            .accessibilityIdentifier("lio.tripmap.full.close")
            if !legend.isEmpty {
                LioTripMapDayPicker(legend: legend, language: language,
                                    selected: Binding(get: { shown }, set: { value in
                                        change { day = value; selected = nil }
                                    }))
            }
        }
        .padding(.horizontal, LioTheme.Spacing.md)
        .padding(.vertical, LioTheme.Spacing.xs)
    }

    private func placeCard(_ place: LioTripMapPlace) -> some View {
        LioTripMapPlaceCard(place: place, language: language, destination: {
            guard sessionIsCurrent(), selected == place.id else { return .unavailable }
            return .resolve(place, saved: savedPlans, templateID: templateID)
        }, showDriver: {
            driver = LioTripMapDriver(opened: place, sessionIsCurrent: sessionIsCurrent,
                                      saved: savedPlans, templateID: templateID)
        }, close: { change { selected = nil } })
    }

    @ViewBuilder private func sheet(day: Int?) -> some View {
        let list = LioTripMapPlaces.places(places, day: day)
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Capsule().fill(LioTheme.hairline).frame(width: 36, height: 5)
                .frame(maxWidth: .infinity).accessibilityHidden(true)
            if let place = places.first(where: { $0.id == selected }) {
                // As tall as the card, up to 440 pt: on a small screen at large text sizes it scrolls rather than
                // pushing the map away.
                ScrollView {
                    placeCard(place).onGeometryChange(for: CGFloat.self) { $0.size.height } action: { cardHeight = $0 }
                }
                .scrollBounceBehavior(.basedOnSize)
                .frame(height: min(cardHeight, 440))
            } else {
                placeList(list, day: day)
            }
        }
        .padding(.horizontal, LioTheme.Spacing.md)
        .padding(.top, LioTheme.Spacing.xs)
        .padding(.bottom, LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background {
            // Down to the screen's bottom edge, under the home indicator.
            let shape = UnevenRoundedRectangle(topLeadingRadius: LioTheme.Radius.hero, topTrailingRadius: LioTheme.Radius.hero)
            shape.fill(LioTheme.surface)
                .overlay(shape.stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth))
                .ignoresSafeArea(edges: .bottom)
        }
        .accessibilityIdentifier("lio.tripmap.sheet")
    }

    private func placeList(_ list: [LioTripMapPlace], day: Int?) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Button { change { expanded.toggle() } } label: {
                HStack {
                    Text(LioTripMapPlaces.heading(day: day, count: list.count, language: language))
                        .lioTypeface(.cardTitle).foregroundStyle(LioTheme.ink)
                    Spacer(minLength: LioTheme.Spacing.xs)
                    Image(systemName: expanded ? "chevron.down" : "chevron.up")
                        .font(.subheadline.weight(.semibold)).foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityHidden(true)
                }
                .frame(minHeight: 44)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityAddTraits(.isHeader)
            .accessibilityValue(expanded ? language.text("Expanded", "已展开") : language.text("Collapsed", "已收起"))
            .accessibilityIdentifier("lio.tripmap.sheet.toggle")
            if expanded {
                // As tall as the rows, up to 320 pt; past that the rows scroll.
                ViewThatFits(in: .vertical) {
                    rows(list, showsDay: day == nil)
                    ScrollView { rows(list, showsDay: day == nil) }
                }
                .frame(maxHeight: 320)
            } else if let first = list.first {
                LioTripMapPlaceRow(place: first, showsDay: day == nil, language: language, select: selectPlace)
            }
        }
    }

    private func rows(_ list: [LioTripMapPlace], showsDay: Bool) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            LioTripMapPlaceRow.rows(list, showsDay: showsDay, language: language, select: selectPlace)
        }
    }

    private func selectPlace(_ id: String) {
        change { selected = id }
    }
}

/// The card of one place in the sheet: the Chinese name large, the English name under it, the day and stop, and the
/// two things a traveller does with a place: show it to a driver, or navigate there in Maps.
struct LioTripMapPlaceCard: View {
    let place: LioTripMapPlace
    let language: LioLanguage
    let destination: @MainActor () -> LioTripMapDestination
    let showDriver: () -> Void
    let close: () -> Void
    @Environment(\.openURL) private var openURL
    @State private var mapsFailed = false

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            let current = destination()
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 4) {
                    Text(place.position(language)).lioTypeface(.kicker).foregroundStyle(LioTheme.vermilion)
                    if current == .unavailable {
                        Text(language.text("This stop is unavailable.", "这个地点暂时不可用。"))
                    } else {
                        Text(place.nameZH).lioTypeface(.hanziTitle, text: place.nameZH).foregroundStyle(LioTheme.ink)
                            .fixedSize(horizontal: false, vertical: true)
                        if let english = place.secondName {
                            Text(english).lioTypeface(.secondary).foregroundStyle(LioTheme.inkSecondary)
                        }
                        if let address = place.address {
                            Text(address).lioTypeface(.meta).foregroundStyle(LioTheme.inkSecondary)
                        }
                    }
                }
                .accessibilityElement(children: .combine)
                Spacer(minLength: LioTheme.Spacing.xs)
                Button(action: close) {
                    Image(systemName: "list.bullet").font(.system(size: 17, weight: .semibold)).foregroundStyle(LioTheme.ink)
                        .frame(width: 44, height: 44)
                        .background(LioTheme.surfaceSunken, in: Circle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(language.text("Back to the list", "回到列表"))
                .accessibilityShowsLargeContentViewer()
                .accessibilityIdentifier("lio.tripmap.place.close")
            }
            if current.allowsDirections {
                ViewThatFits(in: .horizontal) {
                    HStack(spacing: LioTheme.Spacing.xs) { actions(whole: true) }
                    VStack(spacing: LioTheme.Spacing.xs) { actions(whole: false) }
                }
            } else if current != .unavailable {
                Text(language.text("Unverified location. Directions unavailable.", "位置未经确认，无法导航。"))
                driverButton(whole: false)
            }
        }
        .accessibilityIdentifier("lio.tripmap.place")
        .alert(language.text("Maps could not be opened", "无法打开地图"), isPresented: $mapsFailed) {
            Button(language.text("OK", "好"), role: .cancel) {}
        }
    }

    private func driverButton(whole: Bool) -> some View {
        Button(action: showDriver) {
            Label(language.text("Show the driver", "给司机看"), systemImage: "car.fill")
                .lineLimit(1).fixedSize(horizontal: whole, vertical: false)
        }
        .buttonStyle(LioPrimaryButtonStyle())
        .accessibilityIdentifier("lio.tripmap.place.driver")
    }

    @ViewBuilder private func actions(whole: Bool) -> some View {
        driverButton(whole: whole)
        Button(action: navigate) {
            Label(language.text("Navigate", "导航"), systemImage: "arrow.triangle.turn.up.right.diamond")
                .lineLimit(1).fixedSize(horizontal: whole, vertical: false)
        }
        .buttonStyle(LioSecondaryButtonStyle())
        .accessibilityIdentifier("lio.tripmap.place.navigate")
    }

    /// Opens directions in Maps to the place's position (GCJ-02, which Apple Maps uses in China), or to its Chinese
    /// name and address when it has no position.
    private func navigate() {
        // Recheck the live slot even if the user tapped an older rendered button.
        guard destination().allowsDirections else { return }
        if let coordinate = place.coordinate {
            let item = MKMapItem(placemark: MKPlacemark(coordinate: CLLocationCoordinate2D(
                latitude: coordinate.latitude, longitude: coordinate.longitude)))
            item.name = place.nameZH
            // Directions there, in the traveller's default mode.
            mapsFailed = !item.openInMaps(launchOptions: [MKLaunchOptionsDirectionsModeKey: MKLaunchOptionsDirectionsModeDefault])
            return
        }
        guard let url = LioTripMapPlaces.mapsSearchURL(place) else { mapsFailed = true; return }
        openURL(url) { accepted in mapsFailed = !accepted }
    }
}
#endif

/// SwiftUI can measure the drawer's ForEach off the main actor. Build each row from
/// values only. The button invokes the selection on the main actor.
struct LioTripMapPlaceRow: View {
    let place: LioTripMapPlace
    let showsDay: Bool
    let language: LioLanguage
    let select: @MainActor @Sendable (String) -> Void
    @Environment(\.dynamicTypeSize) private var typeSize

    nonisolated static func rows(_ list: [LioTripMapPlace], showsDay: Bool, language: LioLanguage,
                                 select: @escaping @MainActor @Sendable (String) -> Void)
        -> ForEach<[LioTripMapPlace], String, Self> {
        ForEach(list) { @Sendable place in
            Self(place: place, showsDay: showsDay, language: language, select: select)
        }
    }

    var body: some View {
        Button { select(place.id) } label: {
            HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.sm) {
                Text(showsDay ? "\(place.day)·\(place.number)" : "\(place.number)")
                    .lioTypeface(.timeMono).foregroundStyle(LioTheme.vermilion)
                    .frame(minWidth: 28, alignment: .leading)
                VStack(alignment: .leading, spacing: 2) {
                    Text(place.nameZH).lioTypeface(.body, text: place.nameZH).foregroundStyle(LioTheme.ink)
                    if let english = place.secondName {
                        Text(english).lioTypeface(.meta).foregroundStyle(LioTheme.inkSecondary)
                    }
                    if place.coordinate == nil, let address = place.address {
                        Text(address).lioTypeface(.meta).foregroundStyle(LioTheme.inkSecondary)
                    }
                    // At accessibility sizes the time goes under the names, so the names keep the width.
                    if typeSize.isAccessibilitySize, let time = place.time {
                        Text(time).lioTypeface(.timeMono).foregroundStyle(LioTheme.inkSecondary)
                    }
                }
                Spacer(minLength: LioTheme.Spacing.xs)
                if !typeSize.isAccessibilitySize, let time = place.time {
                    Text(time).lioTypeface(.timeMono).foregroundStyle(LioTheme.inkSecondary)
                }
            }
            .padding(.vertical, LioTheme.Spacing.xs)
            .frame(minHeight: 44)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(LioTripMapPlaces.spoken(place, language: language))
        .accessibilityHint(language.text("Shows place details", "查看地点详情"))
        .accessibilityIdentifier("lio.tripmap.sheet.place.\(place.id)")
    }
}
