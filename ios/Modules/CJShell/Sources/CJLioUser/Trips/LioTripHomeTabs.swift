import CJTripClient
import Foundation

/// Fixed top-level segments inside the Trips tab (`Today / Itinerary / Map`).
enum LioTripsSegment: String, CaseIterable, Hashable, Identifiable, Sendable {
    case today
    case itinerary
    case map

    var id: String { rawValue }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .today: language.text("Today", "今天")
        case .itinerary: language.text("Itinerary", "行程")
        case .map: language.text("Map", "地图")
        }
    }

    var accessibilityIdentifier: String {
        "lio.trips.segment.\(rawValue)"
    }
}

/// Pure default-landing resolver for Trips.
/// - Before arrival with a trip: defaults to `.itinerary`.
/// - Arrival day, in China, departure day, ended, or no trip: defaults to `.today`.
/// - If the traveler manually selected a segment during the current trip session, that choice wins.
enum LioTripsInitialSegment {
    static func resolve(
        phase: LioTripPhase,
        hasTrip: Bool,
        manualChoice: LioTripsSegment? = nil
    ) -> LioTripsSegment {
        if let manualChoice { return manualChoice }
        guard hasTrip else { return .today }
        switch phase {
        case .beforeTrip:
            return .itinerary
        case .arrivalDay, .inChina, .departureDay, .ended:
            return .today
        }
    }
}

/// Filter selection for the Trips → Map view.
enum LioTripsMapScope: Hashable, Sendable {
    case wholeTrip
    case city(String)
    case day(Int)
}

/// Session-scoped Trips tab state. Preserves manual segment selection across refreshes
/// for the same trip and account, and resets when the trip ID or account changes.
struct LioTripsTabSession: Equatable, Sendable {
    var tripID: String?
    var accountKey: String?
    var manualChoice: LioTripsSegment?
    var mapScope: LioTripsMapScope

    init(
        tripID: String? = nil,
        accountKey: String? = nil,
        manualChoice: LioTripsSegment? = nil,
        mapScope: LioTripsMapScope = .wholeTrip
    ) {
        self.tripID = tripID
        self.accountKey = accountKey
        self.manualChoice = manualChoice
        self.mapScope = mapScope
    }

    /// Updates identity and clears manual state only when the trip ID or account changes.
    /// Returns true if state was reset.
    @discardableResult
    mutating func sync(tripID: String?, accountKey: String?) -> Bool {
        if self.tripID != tripID || self.accountKey != accountKey {
            self.tripID = tripID
            self.accountKey = accountKey
            manualChoice = nil
            mapScope = .wholeTrip
            return true
        }
        return false
    }

    mutating func select(_ segment: LioTripsSegment) {
        manualChoice = segment
    }

    /// Switches directly to the Map segment locked to the given day number.
    mutating func openMap(day: Int) {
        manualChoice = .map
        mapScope = .day(day)
    }

    mutating func selectMapScope(_ newScope: LioTripsMapScope) {
        mapScope = newScope
    }

    mutating func reset() {
        tripID = nil
        accountKey = nil
        manualChoice = nil
        mapScope = .wholeTrip
    }

    func activeSegment(phase: LioTripPhase, hasTrip: Bool) -> LioTripsSegment {
        LioTripsInitialSegment.resolve(phase: phase, hasTrip: hasTrip, manualChoice: manualChoice)
    }
}

/// Projects map inputs, places, and city/day filters from the same trip data source
/// (`LioTripChecklist` / `LioJourneyStore` / `LioPlanSummary` / `LioTripCanvas`) used by Today's map card.
/// Never invents coordinates; stops without valid GCJ-02 coordinates stay unplaced.
struct LioTripsMapProjection: Equatable, Sendable {
    let wholeTrip: LioTripMapInput
    let places: [LioTripMapPlace]
    let cities: [String]
    let dayNumbers: [Int]
    let dayCities: [Int: String]

    init(
        plan: LioPlanSummary?,
        journeySnapshot: JourneyV1.Snapshot? = nil,
        defaultCity: String? = nil,
        language: LioLanguage
    ) {
        let effectivePlan = Self.resolvePlan(plan: plan, journeySnapshot: journeySnapshot)
        guard let effectivePlan else {
            wholeTrip = LioTripMapInput(days: [])
            places = []
            cities = []
            dayNumbers = []
            dayCities = [:]
            return
        }
        let input = LioTripMapInput(plan: effectivePlan, language: language)
        wholeTrip = input
        places = LioTripMapPlaces.from(itinerary: effectivePlan.itinerary)
        dayNumbers = input.days.map(\.number)
        let fallbackCity = Self.cleaned(defaultCity)
        var mapping: [Int: String] = [:]
        var orderedCities: [String] = []
        let hasAreas = effectivePlan.itinerary.days.contains { Self.cleaned($0.area) != nil }
        for day in effectivePlan.itinerary.days {
            let label = hasAreas ? (Self.cleaned(day.area) ?? fallbackCity) : fallbackCity
            if let label {
                mapping[day.number] = label
                if !orderedCities.contains(label) { orderedCities.append(label) }
            }
        }
        dayCities = mapping
        cities = orderedCities
    }

    init(
        checklist: LioTripChecklist,
        journeySnapshot: JourneyV1.Snapshot? = nil,
        defaultCity: String? = nil,
        language: LioLanguage
    ) {
        self.init(plan: checklist.plan, journeySnapshot: journeySnapshot, defaultCity: defaultCity, language: language)
    }

    init(
        canvas: LioTripCanvas,
        defaultCity: String? = nil,
        language: LioLanguage
    ) {
        let input = LioTripMapInput(canvas: canvas, language: language)
        wholeTrip = input
        places = LioTripMapPlaces.from(canvas: canvas)
        dayNumbers = input.days.map(\.number)
        let fallbackCity = Self.cleaned(defaultCity)
        var mapping: [Int: String] = [:]
        var orderedCities: [String] = []
        var number = 0
        let hasSegmentNames = canvas.segments.contains { Self.cleaned($0.name) != nil }
        let hasDayAreas = canvas.days.contains { Self.cleaned($0.area) != nil }
        for segment in canvas.segments {
            let segmentCity = Self.cleaned(segment.name)
            for day in segment.days {
                number += 1
                let label: String?
                if hasSegmentNames {
                    label = segmentCity ?? Self.cleaned(day.area) ?? fallbackCity
                } else if hasDayAreas {
                    label = Self.cleaned(day.area) ?? fallbackCity
                } else {
                    label = fallbackCity
                }
                if let label {
                    mapping[number] = label
                    if !orderedCities.contains(label) { orderedCities.append(label) }
                }
            }
        }
        dayCities = mapping
        cities = orderedCities
    }

    /// Returns a valid filter for the current projection, falling back to `.wholeTrip`
    /// if the previously selected city or day is no longer present.
    func resolvedScope(_ selection: LioTripsMapScope) -> LioTripsMapScope {
        switch selection {
        case .wholeTrip:
            return .wholeTrip
        case .city(let name):
            return cities.contains(name) ? .city(name) : .wholeTrip
        case .day(let number):
            return dayNumbers.contains(number) ? .day(number) : .wholeTrip
        }
    }

    func input(for selection: LioTripsMapScope) -> LioTripMapInput {
        switch resolvedScope(selection) {
        case .wholeTrip:
            return wholeTrip
        case .city(let name):
            return LioTripMapInput(days: wholeTrip.days.filter { dayCities[$0.number] == name })
        case .day(let number):
            return wholeTrip.days(only: number)
        }
    }

    /// Applies existing leg-label readability rules for display on the map layer.
    func displayInput(for selection: LioTripsMapScope, isAccessibilitySize: Bool) -> LioTripMapInput {
        let filtered = input(for: selection)
        if isAccessibilitySize { return filtered.withoutLegLabels }
        if case .day = resolvedScope(selection) {
            return filtered.labelsClearOfMarkers
        }
        return filtered.withoutLegLabels
    }

    func places(for selection: LioTripsMapScope) -> [LioTripMapPlace] {
        let allowed = Set(input(for: selection).days.map(\.number))
        return places.filter { allowed.contains($0.day) }
    }

    func hasCoordinates(for selection: LioTripsMapScope, language: LioLanguage) -> Bool {
        !LioTripMapScene(input(for: selection), language: language).isEmpty
    }

    private static func resolvePlan(plan: LioPlanSummary?, journeySnapshot: JourneyV1.Snapshot?) -> LioPlanSummary? {
        if let journeyPlan = journeySnapshot.flatMap(LioJourneyPlans.plan(of:)) {
            if plan == nil || plan?.tripID == journeyPlan.tripID {
                return journeyPlan
            }
        }
        return plan
    }

    private static func cleaned(_ text: String?) -> String? {
        guard let trimmed = text?.trimmingCharacters(in: .whitespacesAndNewlines), !trimmed.isEmpty else {
            return nil
        }
        return trimmed
    }
}

/// User-reported booking status read strictly from journey `fixed_items[].booking_status`.
/// Never written into `structured.4` or conflated with "Want to go" wishes.
enum LioTripsBookingClaim: Equatable, Sendable {
    case booked
    case intended
    case cancelled

    func label(_ language: LioLanguage) -> String {
        switch self {
        case .booked: language.text("Booked", "已预订")
        case .intended: language.text("Planned", "计划中")
        case .cancelled: language.text("Cancelled", "已取消")
        }
    }
}

struct LioTripsFixedItemStatus: Identifiable, Equatable, Sendable {
    let id: String
    let description: String
    let kind: String
    let bookingStatus: LioTripsBookingClaim
}

enum LioTripsFactsProjection {
    static func fixedItems(from snapshot: JourneyV1.Snapshot?) -> [LioTripsFixedItemStatus] {
        guard let data = snapshot?.facts?.fieldsJSON,
              case .object(let root)? = try? JourneyV1.Value.json(data),
              case .array(let items)? = root["fixed_items"] else {
            return []
        }
        return items.compactMap { entry in
            guard case .object(let item) = entry,
                  case .string(let id)? = item["item_id"], !id.isEmpty,
                  case .string(let rawDescription)? = item["description"] else {
                return nil
            }
            let description = rawDescription.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !description.isEmpty, LioTripDisplayText.permits(description),
                  case .string(let kind)? = item["kind"],
                  case .object(let statusObject)? = item["booking_status"],
                  case .string("known")? = statusObject["state"],
                  case .string(let value)? = statusObject["value"] else {
                return nil
            }
            let claim: LioTripsBookingClaim
            switch value {
            case "booked": claim = .booked
            case "intended": claim = .intended
            case "cancelled": claim = .cancelled
            default: return nil
            }
            return LioTripsFixedItemStatus(id: id, description: description, kind: kind, bookingStatus: claim)
        }
    }
}

/// Ownership and visibility scope for `LioTripHome`'s top-level `LioTripChangeBoard`.
/// Any change in journey store instance, local trip-home store ID, journey ID,
/// or access-refusal state invalidates the cached board and all of its flows.
struct LioTripsBoardScope: Equatable, Sendable {
    let journeyObjectID: ObjectIdentifier
    let storeID: UUID?
    let journeyID: String?
    let accessRefused: Bool

    @MainActor
    static func current(journey: LioJourneyStore?, storeID: UUID?) -> LioTripsBoardScope? {
        guard let journey else { return nil }
        return LioTripsBoardScope(
            journeyObjectID: ObjectIdentifier(journey),
            storeID: storeID,
            journeyID: journey.visibleSnapshot?.journey?.journeyID,
            accessRefused: journey.accessRefused
        )
    }
}

/// Gate controlling lifecycle and synchronous visibility of `LioTripHome`'s top-level
/// `LioTripChangeBoard`, keeping it within the same `visibleSnapshot != nil` /
/// `!accessRefused` boundary as `LioTripCanvasScreen`.
@MainActor
enum LioTripChangeBoardGate {
    struct SyncResult {
        let board: LioTripChangeBoard?
        let scope: LioTripsBoardScope?
    }

    static func allowsJourney(_ journey: LioJourneyStore?) -> Bool {
        guard let journey else { return false }
        return !journey.accessRefused && journey.visibleSnapshot != nil
    }

    /// Returns the board allowed to render synchronously on the current frame.
    /// Rejects stale boards (before `.task` / `.onChange` runs), refused access, and empty snapshots.
    static func activeBoard(
        _ board: LioTripChangeBoard?,
        boardScope: LioTripsBoardScope?,
        journey: LioJourneyStore?,
        storeID: UUID?,
        journeyActive: Bool
    ) -> LioTripChangeBoard? {
        guard journeyActive,
              allowsJourney(journey),
              let expectedScope = LioTripsBoardScope.current(journey: journey, storeID: storeID),
              boardScope == expectedScope else {
            return nil
        }
        return LioTripChangeBoard.shown(board, onJourneyCanvas: journeyActive)
    }

    /// Synchronizes the cached board with the current ownership scope and visible proposals.
    /// Discards the previous board (and all acted-on/pending flows) whenever the scope changes,
    /// access is refused, or `visibleSnapshot` becomes `nil`.
    static func sync(
        existing: LioTripChangeBoard?,
        existingScope: LioTripsBoardScope?,
        journey: LioJourneyStore?,
        storeID: UUID?,
        language: LioLanguage
    ) -> SyncResult {
        guard let journey,
              allowsJourney(journey),
              let nextScope = LioTripsBoardScope.current(journey: journey, storeID: storeID) else {
            return SyncResult(board: nil, scope: nil)
        }
        let board: LioTripChangeBoard?
        if existingScope == nextScope, let existing {
            board = existing
        } else {
            board = LioTripChangeBoard.make(journey: journey, language: language)
        }
        board?.use(language)
        board?.receive(journey.visibleSnapshot?.proposals ?? [])
        return SyncResult(board: board, scope: board == nil ? nil : nextScope)
    }
}

/// Gate controlling which canvas state `LioTripCanvasScreen` may report to the host's Map tab
/// and whether the host may reuse a cached embedded canvas.
@MainActor
enum LioTripsEmbeddedCanvasGate {
    /// Cached embedded canvas paired with the source fingerprint that produced it.
    struct CachedCanvas: Equatable {
        let canvas: LioTripCanvas
        let plan: LioPlanSummary?
        let journeyIdentity: LioJourneyStore.DisplayIdentity?
    }

    /// Always publishes `model.mapCanvas` (never raw `model.canvas`) so withdrawn/superseded
    /// coordinates and addresses stay hidden. Returns `nil` when the model is absent, no longer
    /// follows `journey`, or its local session/store is no longer current.
    static func mapCanvas(
        for model: LioTripCanvasModel?,
        journey: LioJourneyStore?,
        storeCurrent: Bool?
    ) -> LioTripCanvas? {
        guard let model else { return nil }
        guard model.follows(journey),
              model.isJourney || (model.sessionIsCurrent && storeCurrent != false) else {
            return nil
        }
        return model.mapCanvas
    }

    /// Returns the cached canvas only when the store is current, its source fingerprint
    /// (`plan` and `journeyIdentity`) matches the current authoritative sources, and an active
    /// plan or journey trip ID matches `canvas.tripID`. Never reuses a dangling cache when both
    /// trip IDs are `nil`.
    static func activeCanvas(
        _ cached: CachedCanvas?,
        canvasEnabled: Bool,
        plan: LioPlanSummary?,
        journeyIdentity: LioJourneyStore.DisplayIdentity?,
        storeCurrent: Bool?
    ) -> LioTripCanvas? {
        guard canvasEnabled, storeCurrent != false, let cached else { return nil }
        guard cached.plan == plan, cached.journeyIdentity == journeyIdentity else { return nil }
        if let planTripID = plan?.tripID {
            return cached.canvas.tripID == planTripID ? cached.canvas : nil
        }
        if let journeyTripID = journeyIdentity?.trip?.tripID {
            return cached.canvas.tripID == journeyTripID ? cached.canvas : nil
        }
        return nil
    }
}

/// Compact overview counters shown at the top of Trips → Itinerary.
struct LioTripsOverviewSummary: Equatable, Sendable {
    let cities: [String]
    let dayCount: Int
    let stopCount: Int
    let wishCount: Int
    let bookedCount: Int

    static func make(
        plan: LioPlanSummary?,
        canvas: LioTripCanvas? = nil,
        journeySnapshot: JourneyV1.Snapshot? = nil,
        defaultCity: String? = nil,
        language: LioLanguage
    ) -> LioTripsOverviewSummary {
        let projection: LioTripsMapProjection
        if let canvas {
            projection = LioTripsMapProjection(canvas: canvas, defaultCity: defaultCity, language: language)
        } else {
            projection = LioTripsMapProjection(plan: plan, journeySnapshot: journeySnapshot,
                                               defaultCity: defaultCity, language: language)
        }
        let days = projection.wholeTrip.days.count
        let stops = projection.wholeTrip.pointCount
        let wishes: Int
        if let canvas {
            wishes = canvas.wishlist.count
        } else {
            wishes = journeySnapshot?.wishes.filter { LioTripDisplayText.permits($0.text) }.count ?? 0
        }
        let booked = LioTripsFactsProjection.fixedItems(from: journeySnapshot)
            .filter { $0.bookingStatus == .booked }
            .count
        return LioTripsOverviewSummary(
            cities: projection.cities,
            dayCount: days,
            stopCount: stops,
            wishCount: wishes,
            bookedCount: booked
        )
    }

    func summaryLine(_ language: LioLanguage) -> String {
        var parts: [String] = []
        if !cities.isEmpty {
            parts.append(cities.joined(separator: language.text(", ", " · ")))
        }
        if dayCount > 0 || stopCount > 0 {
            let dayText = language.text(dayCount == 1 ? "1 day" : "\(dayCount) days", "\(dayCount) 天")
            let stopText = language.text(stopCount == 1 ? "1 stop" : "\(stopCount) stops", "\(stopCount) 项")
            parts.append(dayText)
            parts.append(stopText)
        }
        if wishCount > 0 {
            parts.append(language.text("\(wishCount) want to go", "想去 \(wishCount) 个"))
        }
        if bookedCount > 0 {
            parts.append(language.text("\(bookedCount) booked", "已预订 \(bookedCount) 项"))
        }
        return parts.joined(separator: " · ")
    }
}

#if os(iOS)
import SwiftUI

/// Fixed `Today / Itinerary / Map` switcher at the top of Trips with ≥44pt targets,
/// VoiceOver selection traits, and Dynamic Type adaptation.
struct LioTripsSegmentPicker: View {
    let language: LioLanguage
    @Binding var selection: LioTripsSegment
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        let layout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(spacing: LioTheme.Spacing.xxs))
            : AnyLayout(HStackLayout(spacing: LioTheme.Spacing.xxs))
        layout {
            ForEach(LioTripsSegment.allCases) { segment in
                let isSelected = selection == segment
                Button {
                    selection = segment
                } label: {
                    Text(segment.title(language))
                        .font(.subheadline.weight(isSelected ? .semibold : .medium))
                        .foregroundStyle(isSelected ? LioTheme.ink : LioTheme.inkSecondary)
                        .multilineTextAlignment(.center)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(.horizontal, LioTheme.Spacing.sm)
                        .frame(maxWidth: .infinity, minHeight: 44)
                        .background(
                            RoundedRectangle(cornerRadius: LioTheme.Radius.small)
                                .fill(isSelected ? LioTheme.surface : Color.clear)
                        )
                        .overlay {
                            if isSelected {
                                RoundedRectangle(cornerRadius: LioTheme.Radius.small)
                                    .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                            }
                        }
                        .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                }
                .buttonStyle(.plain)
                .accessibilityLabel(segment.title(language))
                .accessibilityAddTraits(isSelected ? [.isSelected] : [])
                .accessibilityIdentifier(segment.accessibilityIdentifier)
            }
        }
        .padding(4)
        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.trips.segments")
    }
}
#endif
