import CJTripClient
import Foundation

/// Plan E top-level segments inside the Trips tab (`Now / Full Plan`).
/// Map is presented as a fullscreen expandable overlay rather than a third tab or inline mini-map.
enum LioTripsSegment: String, CaseIterable, Hashable, Identifiable, Sendable {
    case now = "now"
    case fullPlan = "full-plan"

    var id: String { rawValue }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .now:
            LioTripLocaleCopy.pick(
                language,
                en: "Now",
                zh: "此刻",
                fr: "Maintenant",
                ja: "いま",
                ru: "Сейчас",
                es: "Ahora",
                ko: "지금",
                de: "Jetzt"
            )
        case .fullPlan:
            LioTripLocaleCopy.pick(
                language,
                en: "Full Plan",
                zh: "全程",
                fr: "Tout le plan",
                ja: "全日程",
                ru: "Весь план",
                es: "Plan completo",
                ko: "전체 일정",
                de: "Gesamtplan"
            )
        }
    }

    var accessibilityIdentifier: String {
        "lio.trips.segment.\(rawValue)"
    }
}

/// Pure default-landing resolver for Trips (Plan E).
/// - Before arrival with a trip: defaults to `.fullPlan` (全程).
/// - Arrival day, in China, departure day, ended, or no trip: defaults to `.now` (此刻).
/// - Once locked for the current session (initial landing latch or manual tap), background refreshes never auto-jump.
enum LioTripsInitialSegment {
    static func resolve(
        phase: LioTripPhase,
        hasTrip: Bool,
        lockedSegment: LioTripsSegment? = nil
    ) -> LioTripsSegment {
        if let lockedSegment { return lockedSegment }
        guard hasTrip else { return .now }
        switch phase {
        case .beforeTrip:
            return .fullPlan
        case .arrivalDay, .inChina, .departureDay, .ended:
            return .now
        }
    }
}

/// Filter selection for the Trips expandable fullscreen route map overlay.
enum LioTripsMapScope: Hashable, Sendable {
    case wholeTrip
    case city(String)
    case day(Int)
}

/// Session-scoped Trips tab state (Plan E).
/// Locks the selected segment on initial landing or manual switch (`hasUserOrSessionSelectedMode`) so
/// background refreshes (`reloadAsync()`, minute ticks, journey reloads) NEVER jump between `Now` and `Full Plan`.
/// Resets only when the trip ID or account changes, or when explicitly reset.
struct LioTripsTabSession: Equatable, Sendable {
    var tripID: String?
    var accountKey: String?
    var lockedSegment: LioTripsSegment?
    var isMapOverlayPresented: Bool
    var mapScope: LioTripsMapScope

    /// True once either the initial landing mode for this trip session has been latched or the traveler tapped a segment.
    var hasUserOrSessionSelectedMode: Bool { lockedSegment != nil }

    init(
        tripID: String? = nil,
        accountKey: String? = nil,
        lockedSegment: LioTripsSegment? = nil,
        isMapOverlayPresented: Bool = false,
        mapScope: LioTripsMapScope = .wholeTrip
    ) {
        self.tripID = tripID
        self.accountKey = accountKey
        self.lockedSegment = lockedSegment
        self.isMapOverlayPresented = isMapOverlayPresented
        self.mapScope = mapScope
    }

    /// Updates identity and clears locked state only when the trip ID or account changes.
    /// Optionally latches the initial landing segment if the session is not yet locked.
    /// Returns true if identity changed and state was reset.
    @discardableResult
    mutating func sync(
        tripID: String?,
        accountKey: String?,
        phase: LioTripPhase? = nil,
        hasTrip: Bool? = nil
    ) -> Bool {
        let changed = self.tripID != tripID || self.accountKey != accountKey
        if changed {
            self.tripID = tripID
            self.accountKey = accountKey
            lockedSegment = nil
            isMapOverlayPresented = false
            mapScope = .wholeTrip
        }
        if lockedSegment == nil, let phase, let hasTrip {
            lockedSegment = LioTripsInitialSegment.resolve(phase: phase, hasTrip: hasTrip, lockedSegment: nil)
        }
        return changed
    }

    /// Latches the initial mode for this session once if not yet locked, without overwriting an existing lock.
    @discardableResult
    mutating func latchInitialSegment(phase: LioTripPhase, hasTrip: Bool) -> LioTripsSegment {
        if let lockedSegment { return lockedSegment }
        let resolved = LioTripsInitialSegment.resolve(phase: phase, hasTrip: hasTrip, lockedSegment: nil)
        lockedSegment = resolved
        return resolved
    }

    mutating func select(_ segment: LioTripsSegment) {
        lockedSegment = segment
    }

    /// Opens the fullscreen route map overlay (optionally scoped to a day) without altering `lockedSegment`.
    mutating func openMapOverlay(scope: LioTripsMapScope? = nil) {
        if let scope { mapScope = scope }
        isMapOverlayPresented = true
    }

    /// Opens the fullscreen route map overlay locked to the given day number without altering `lockedSegment`.
    mutating func openMap(day: Int) {
        mapScope = .day(day)
        isMapOverlayPresented = true
    }

    mutating func closeMapOverlay() {
        isMapOverlayPresented = false
    }

    mutating func selectMapScope(_ newScope: LioTripsMapScope) {
        mapScope = newScope
    }

    mutating func reset() {
        tripID = nil
        accountKey = nil
        lockedSegment = nil
        isMapOverlayPresented = false
        mapScope = .wholeTrip
    }

    func activeSegment(phase: LioTripPhase, hasTrip: Bool) -> LioTripsSegment {
        LioTripsInitialSegment.resolve(phase: phase, hasTrip: hasTrip, lockedSegment: lockedSegment)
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
        case .booked:
            LioTripLocaleCopy.pick(
                language,
                en: "Booked",
                zh: "已预订",
                fr: "Réservé",
                ja: "予約済み",
                ru: "Забронировано",
                es: "Reservado",
                ko: "예약됨",
                de: "Gebucht"
            )
        case .intended:
            LioTripLocaleCopy.pick(
                language,
                en: "Planned",
                zh: "计划中",
                fr: "Prévu",
                ja: "予定中",
                ru: "В планах",
                es: "Previsto",
                ko: "계획 중",
                de: "Geplant"
            )
        case .cancelled:
            LioTripLocaleCopy.pick(
                language,
                en: "Cancelled",
                zh: "已取消",
                fr: "Annulé",
                ja: "キャンセル済み",
                ru: "Отменено",
                es: "Cancelado",
                ko: "취소됨",
                de: "Storniert"
            )
        }
    }
}

struct LioTripsFixedItemStatus: Identifiable, Equatable, Sendable {
    let id: String
    let description: String
    let kind: String
    let bookingStatus: LioTripsBookingClaim
    let startDate: LioTripDay?
    let startPlace: String?
    let endDate: LioTripDay?
    let endPlace: String?
    let directionHint: LioTransitDirection?

    init(
        id: String,
        description: String,
        kind: String,
        bookingStatus: LioTripsBookingClaim,
        startDate: LioTripDay? = nil,
        startPlace: String? = nil,
        endDate: LioTripDay? = nil,
        endPlace: String? = nil,
        directionHint: LioTransitDirection? = nil
    ) {
        self.id = id
        self.description = description
        self.kind = kind
        self.bookingStatus = bookingStatus
        self.startDate = startDate
        self.startPlace = startPlace
        self.endDate = endDate
        self.endPlace = endPlace
        self.directionHint = directionHint
    }
}

enum LioTripsFactsProjection {
    static func fixedItems(from snapshot: JourneyV1.Snapshot?) -> [LioTripsFixedItemStatus] {
        guard let data = snapshot?.facts?.fieldsJSON,
              case .object(let root)? = try? JourneyV1.Value.json(data),
              case .array(let items)? = root["fixed_items"] else {
            return []
        }
        func knownString(_ event: JourneyV1.Value?, field: String) -> String? {
            guard case .object(let obj)? = event,
                  case .object(let wrapped)? = obj[field],
                  case .string("known")? = wrapped["state"],
                  case .string(let raw)? = wrapped["value"] else { return nil }
            let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
            return trimmed.isEmpty ? nil : trimmed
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
            let startDate = knownString(item["start"], field: "date").flatMap(LioTripDay.init)
            let startPlace = knownString(item["start"], field: "place")
            let endDate = knownString(item["end"], field: "date").flatMap(LioTripDay.init)
            let endPlace = knownString(item["end"], field: "place")
            let directionHint: LioTransitDirection? = {
                if case .string(let rawDir)? = item["direction"] {
                    return LioTransitDirection(rawValue: rawDir.lowercased())
                }
                return nil
            }()
            return LioTripsFixedItemStatus(
                id: id,
                description: description,
                kind: kind,
                bookingStatus: claim,
                startDate: startDate,
                startPlace: startPlace,
                endDate: endDate,
                endPlace: endPlace,
                directionHint: directionHint
            )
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
        localWishes: [LioTripCanvas.Point] = [],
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
            let scheduled = canvas.days.flatMap(\.points)
            wishes = LioUnifiedWishlist.merged(
                primary: canvas.wishlist,
                local: localWishes,
                excludingScheduled: scheduled
            ).count
        } else {
            let journeyPoints: [LioTripCanvas.Point] = (journeySnapshot?.wishes ?? []).compactMap { wish in
                guard LioTripDisplayText.permits(wish.text) else { return nil }
                return LioTripCanvas.Point(
                    id: wish.wishID, placeID: nil, nameZH: wish.text, nameEN: wish.text,
                    address: nil, coordinate: nil, time: nil, kind: .unspecified, origin: .user
                )
            }
            wishes = LioUnifiedWishlist.merged(
                primary: journeyPoints,
                local: localWishes,
                excludingScheduled: []
            ).count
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
            let separator = LioTripLocaleCopy.pick(
                language,
                en: ", ",
                zh: " · ",
                fr: ", ",
                ja: "・",
                ru: ", ",
                es: ", ",
                ko: " · ",
                de: ", "
            )
            parts.append(cities.joined(separator: separator))
        }
        if dayCount > 0 || stopCount > 0 {
            let dayText = LioTripLocaleCopy.days(dayCount, language)
            let stopText = LioTripLocaleCopy.plural(
                stopCount,
                language: language,
                en: LioPluralForms(one: "{count} stop", other: "{count} stops"),
                zh: LioPluralForms(other: "{count} 项"),
                fr: LioPluralForms(one: "{count} étape", many: "{count} étapes", other: "{count} étapes"),
                ja: LioPluralForms(other: "{count}件"),
                ru: LioPluralForms(
                    one: "{count} остановка",
                    few: "{count} остановки",
                    many: "{count} остановок",
                    other: "{count} остановки"
                ),
                es: LioPluralForms(one: "{count} parada", many: "{count} paradas", other: "{count} paradas"),
                ko: LioPluralForms(other: "{count}곳"),
                de: LioPluralForms(one: "{count} Stopp", other: "{count} Stopps")
            )
            parts.append(dayText)
            parts.append(stopText)
        }
        if wishCount > 0 {
            parts.append(LioTripsPhase2Copy.wantToGoCount(wishCount, language))
        }
        if bookedCount > 0 {
            parts.append(LioTripsPhase2Copy.bookedCount(bookedCount, language))
        }
        return parts.joined(separator: " · ")
    }
}

/// Pure copy helper for the in-page Trips header (`Trips` + subtitle dropdown menu).
/// Localizes across all 7 languages without fabricating dates, cities, or day counts.
enum LioTripsHeaderCopy {
    static func subtitle(
        city: String?,
        planTitle: String?,
        phase: LioTripPhase,
        stayDays: Int?,
        arrival: LioTripDay?,
        lastDay: LioTripDay?,
        planDayCount: Int?,
        language: LioLanguage
    ) -> String {
        let place = cleaned(city) ?? cleaned(planTitle)
        let totalDays = resolvedTotalDays(stayDays: stayDays, arrival: arrival, lastDay: lastDay, planDayCount: planDayCount)
        let detail: String
        switch phase {
        case .arrivalDay:
            if let totalDays {
                detail = dayOfTotal(day: 1, total: totalDays, language: language)
            } else {
                detail = LioTripHomeCopy.phase(phase, language)
            }
        case .inChina(let day):
            if let totalDays, day <= totalDays {
                detail = dayOfTotal(day: day, total: totalDays, language: language)
            } else {
                detail = LioTripHomeCopy.phase(phase, language)
            }
        case .departureDay(let day):
            if let totalDays, day <= totalDays {
                detail = dayOfTotal(day: day, total: totalDays, language: language)
            } else {
                detail = LioTripHomeCopy.phase(phase, language)
            }
        case .beforeTrip(daysToGo: nil):
            detail = LioTripHomeCopy.dates(arrival: arrival, lastDay: lastDay, language)
        case .beforeTrip, .ended:
            detail = LioTripHomeCopy.phase(phase, language)
        }
        guard let place else { return detail }
        return "\(place) · \(detail)"
    }

    static func menuLabel(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Trip options",
            zh: "旅行选项",
            fr: "Options du voyage",
            ja: "旅行のオプション",
            ru: "Параметры поездки",
            es: "Opciones del viaje",
            ko: "여행 옵션",
            de: "Reiseoptionen"
        )
    }

    static func allTrips(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "All trips",
            zh: "所有行程",
            fr: "Tous les voyages",
            ja: "すべての旅行",
            ru: "Все поездки",
            es: "Todos los viajes",
            ko: "모든 여행",
            de: "Alle Reisen"
        )
    }

    static func editDatesAndCity(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Edit dates and city",
            zh: "修改日期和城市",
            fr: "Modifier les dates et la ville",
            ja: "日程と都市を変更",
            ru: "Изменить даты и город",
            es: "Editar fechas y ciudad",
            ko: "날짜 및 도시 수정",
            de: "Reisedaten & Stadt ändern"
        )
    }

    static func endTrip(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "End this trip",
            zh: "结束这趟旅行",
            fr: "Terminer ce voyage",
            ja: "この旅行を終了",
            ru: "Завершить поездку",
            es: "Finalizar este viaje",
            ko: "이 여행 종료",
            de: "Reise beenden"
        )
    }

    static func pastTripsHistory(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Past trip snapshot",
            zh: "已结束行程回顾",
            fr: "Voyage terminé",
            ja: "終了した旅行の記録",
            ru: "Завершённая поездка",
            es: "Viaje finalizado",
            ko: "종료된 여행 기록",
            de: "Rückblick auf vergangene Reise"
        )
    }

    private static func resolvedTotalDays(
        stayDays: Int?,
        arrival: LioTripDay?,
        lastDay: LioTripDay?,
        planDayCount: Int?
    ) -> Int? {
        if let stayDays, stayDays > 0 { return stayDays }
        if let arrival, let lastDay, lastDay >= arrival { return arrival.days(until: lastDay) + 1 }
        if let planDayCount, planDayCount > 0 { return planDayCount }
        return nil
    }

    private static func dayOfTotal(day: Int, total: Int, language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Day \(day) of \(total)",
            zh: "第 \(day)/\(total) 天",
            fr: "Jour \(day) sur \(total)",
            ja: "\(day)/\(total)日目",
            ru: "День \(day) из \(total)",
            es: "Día \(day) de \(total)",
            ko: "\(total)일 중 \(day)일차",
            de: "Tag \(day) von \(total)"
        )
    }

    private static func cleaned(_ value: String?) -> String? {
        guard let trimmed = value?.trimmingCharacters(in: .whitespacesAndNewlines), !trimmed.isEmpty else {
            return nil
        }
        return trimmed
    }
}

/// Pure copy and selection helpers for the full-viewport Trips → Map screen.
enum LioTripsMapScopeCopy {
    static func title(for scope: LioTripsMapScope, language: LioLanguage) -> String {
        switch scope {
        case .wholeTrip:
            LioTripLocaleCopy.pick(
                language,
                en: "Whole trip",
                zh: "整趟行程",
                fr: "Tout le voyage",
                ja: "全日程",
                ru: "Вся поездка",
                es: "Todo el viaje",
                ko: "전체 일정",
                de: "Gesamte Reise"
            )
        case .city(let name):
            name
        case .day(let day):
            LioTripLocaleCopy.pick(
                language,
                en: "Day \(day) route",
                zh: "第 \(day) 天路线",
                fr: "Itinéraire du jour \(day)",
                ja: "\(day)日目のルート",
                ru: "Маршрут дня \(day)",
                es: "Ruta del día \(day)",
                ko: "\(day)일차 경로",
                de: "Route für Tag \(day)"
            )
        }
    }

    static func dayOption(_ day: Int, language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Day \(day)",
            zh: "第 \(day) 天",
            fr: "Jour \(day)",
            ja: "\(day)日目",
            ru: "День \(day)",
            es: "Día \(day)",
            ko: "\(day)일차",
            de: "Tag \(day)"
        )
    }

    static func citiesSection(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Cities",
            zh: "城市",
            fr: "Villes",
            ja: "都市",
            ru: "Города",
            es: "Ciudades",
            ko: "도시",
            de: "Städte"
        )
    }

    static func daysSection(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Days",
            zh: "天数",
            fr: "Jours",
            ja: "日程",
            ru: "Дни",
            es: "Días",
            ko: "일자",
            de: "Tage"
        )
    }

    static func scopePickerLabel(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Map range",
            zh: "地图范围",
            fr: "Plage de la carte",
            ja: "地図の表示範囲",
            ru: "Область карты",
            es: "Rango del mapa",
            ko: "지도 범위",
            de: "Kartenbereich"
        )
    }

    static func stopCounter(index: Int, total: Int, time: String?, language: LioLanguage) -> String {
        let position = LioTripLocaleCopy.pick(
            language,
            en: "STOP \(index) OF \(total)",
            zh: "第 \(index)/\(total) 站",
            fr: "ÉTAPE \(index) SUR \(total)",
            ja: "スポット \(index)/\(total)",
            ru: "ОСТАНОВКА \(index) ИЗ \(total)",
            es: "PARADA \(index) DE \(total)",
            ko: "\(total)곳 중 \(index)번째",
            de: "STOPP \(index) VON \(total)"
        )
        guard let time = time?.trimmingCharacters(in: .whitespacesAndNewlines), !time.isEmpty else {
            return position
        }
        return "\(position) · \(time)"
    }

    static func directions(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Directions",
            zh: "导航",
            fr: "Itinéraire",
            ja: "経路案内",
            ru: "Маршрут",
            es: "Cómo llegar",
            ko: "길찾기",
            de: "Route"
        )
    }

    static func showCard(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Show card",
            zh: "出示卡",
            fr: "Afficher la carte",
            ja: "見せるカード",
            ru: "Показать карточку",
            es: "Mostrar tarjeta",
            ko: "카드 보여주기",
            de: "Zeigekarte"
        )
    }

    static func locateLabel(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "My location",
            zh: "定位到当前位置",
            fr: "Ma position",
            ja: "現在地へ移動",
            ru: "Моё местоположение",
            es: "Mi ubicación",
            ko: "내 위치",
            de: "Mein Standort"
        )
    }

    static func openRouteMap(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Route map",
            zh: "路线地图",
            fr: "Carte",
            ja: "ルート地図",
            ru: "Карта маршрута",
            es: "Mapa de ruta",
            ko: "경로 지도",
            de: "Routenkarte"
        )
    }

    static func openRouteMapHint(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Opens the route map full screen.",
            zh: "全屏展开路线地图。",
            fr: "Ouvre la carte du trajet en plein écran.",
            ja: "ルート地図を全画面で開きます。",
            ru: "Открывает карту маршрута на весь экран.",
            es: "Abre el mapa de ruta a pantalla completa.",
            ko: "경로 지도를 전체 화면으로 엽니다.",
            de: "Öffnet die Routenkarte im Vollbild."
        )
    }

    static func closeRouteMap(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Close map",
            zh: "关闭地图",
            fr: "Fermer la carte",
            ja: "地図を閉じる",
            ru: "Закрыть карту",
            es: "Cerrar mapa",
            ko: "지도 닫기",
            de: "Karte schließen"
        )
    }

    static func closeRouteMapHint(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Returns to your trip plan.",
            zh: "返回行程页面。",
            fr: "Revient à votre programme de voyage.",
            ja: "旅程画面に戻ります。",
            ru: "Возвращает к плану поездки.",
            es: "Vuelve a tu plan de viaje.",
            ko: "여행 일정 화면으로 돌아갑니다.",
            de: "Kehrt zu deinem Reiseplan zurück."
        )
    }

    static func locationUnavailableTitle(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Location is off",
            zh: "定位未开启",
            fr: "Localisation désactivée",
            ja: "位置情報がオフです",
            ru: "Геолокация выключена",
            es: "Ubicación desactivada",
            ko: "위치 서비스가 꺼져 있습니다",
            de: "Standort deaktiviert"
        )
    }

    static func locationUnavailableMessage(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Allow location access in Settings to show your position on the map. Your trip stops stay visible.",
            zh: "可在系统设置中开启定位以在地图上显示当前位置，行程地点不受影响。",
            fr: "Autorisez la localisation dans Réglages pour afficher votre position sur la carte. Vos étapes restent visibles.",
            ja: "現在地を表示するには設定で位置情報を許可してください。旅程のスポットはそのまま表示されます。",
            ru: "Разрешите доступ к геолокации в настройках, чтобы видеть своё положение на карте. Остановки поездки останутся видны.",
            es: "Permite el acceso a la ubicación en Ajustes para ver tu posición en el mapa. Las paradas de tu viaje siguen visibles.",
            ko: "지도에 현재 위치를 표시하려면 설정에서 위치 접근을 허용해 주세요. 여행 일정 장소는 그대로 표시됩니다.",
            de: "Erlaube den Standortzugriff in den Einstellungen, um deine Position auf der Karte zu sehen. Deine Stopps bleiben sichtbar."
        )
    }

    static func unplacedCount(_ count: Int, language: LioLanguage) -> String {
        LioTripLocaleCopy.plural(
            count,
            language: language,
            en: LioPluralForms(one: "{count} stop without coordinates", other: "{count} stops without coordinates"),
            zh: LioPluralForms(other: "{count} 个地点暂无坐标"),
            fr: LioPluralForms(one: "{count} arrêt sans coordonnées", other: "{count} arrêts sans coordonnées"),
            ja: LioPluralForms(other: "座標のないスポット {count}件"),
            ru: LioPluralForms(one: "{count} точка без координат", few: "{count} точки без координат", many: "{count} точек без координат", other: "{count} точки без координат"),
            es: LioPluralForms(one: "{count} parada sin coordenadas", other: "{count} paradas sin coordenadas"),
            ko: LioPluralForms(other: "좌표 없는 장소 {count}곳"),
            de: LioPluralForms(one: "{count} Stopp ohne Koordinaten", other: "{count} Stopps ohne Koordinaten")
        )
    }

    static func toggleStopsList(expanded: Bool, language: LioLanguage) -> String {
        if expanded {
            return LioTripLocaleCopy.pick(
                language,
                en: "Hide stops list",
                zh: "收起地点列表",
                fr: "Masquer la liste",
                ja: "スポット一覧を閉じる",
                ru: "Скрыть список остановок",
                es: "Ocultar lista de paradas",
                ko: "장소 목록 접기",
                de: "Stoppliste ausblenden"
            )
        }
        return LioTripLocaleCopy.pick(
            language,
            en: "Show stops list",
            zh: "展开地点列表",
            fr: "Afficher la liste",
            ja: "スポット一覧を表示",
            ru: "Показать список остановок",
            es: "Mostrar lista de paradas",
            ko: "장소 목록 보기",
            de: "Stoppliste anzeigen"
        )
    }

    static func preferredSelection(
        current: String?,
        places: [LioTripMapPlace],
        scene: LioTripMapScene
    ) -> String? {
        if let current, places.contains(where: { $0.id == current }) {
            return current
        }
        if let firstPinID = scene.pins.first?.id,
           places.contains(where: { $0.id == firstPinID }) {
            return firstPinID
        }
        return places.first?.id
    }
}

/// Consent gate shared by Trips → Map's on-device locate button and its async authorization callback.
enum LioTripsMapLocationGate {
    enum Action: Equatable {
        case requestConsent
        case proceed(token: Int?)
    }

    @MainActor
    static func decide(consent: LioLocationConsent?) -> Action {
        guard let consent else { return .proceed(token: nil) }
        guard let token = try? consent.requireAllowed() else { return .requestConsent }
        return .proceed(token: token)
    }

    @MainActor
    static func admit(consent: LioLocationConsent?, token: Int?) -> Bool {
        guard let consent else { return true }
        guard let token else { return false }
        return (try? consent.admit((), token: token)) != nil
    }

    @MainActor
    static func showsUserDot(requested: Bool, consent: LioLocationConsent?) -> Bool {
        requested && (consent?.allowed ?? true)
    }

    static func shouldCancelPending(pendingToken: Int?, currentRevision: Int?, allowed: Bool) -> Bool {
        if !allowed { return true }
        guard let pendingToken else { return false }
        guard let currentRevision else { return true }
        return pendingToken != currentRevision
    }
}

/// Phase 1 cleanup rule for Today's "For this trip" shortcut grid:
/// standalone `Back to Hotel` (`hotel`) and duplicate `Edit trip` (`canvas`) are removed
/// in favor of the top-level `Itinerary` view and contextual hotel actions.
/// Underlying hotel data, sheets, and routes remain untouched.
enum LioTripHomeShortcuts {
    static let removedIDs: Set<String> = ["canvas", "hotel"]

    static func visibleIDs(hasArrival: Bool, hasRoadbooks: Bool) -> [String] {
        var ids: [String] = []
        if hasArrival { ids.append("arrival") }
        if hasRoadbooks { ids.append("roadbook") }
        return ids
    }
}

#if os(iOS)
import SwiftUI
import UIKit

/// Light-glass palette scoped to Trips chrome (`Today / Itinerary / Map` switcher and Map overlays).
enum LioTripsGlassPalette {
    /// Subtle translucent lavender tint inside the light-glass capsule track so the white pill pops cleanly.
    static let segmentTrackTint = dynamic(light: 0xECE3EE, dark: 0x2F2536, alpha: 0.42, darkAlpha: 0.56)
    /// Pure white floating capsule for the active segment in light mode; lifted plum in dark mode for 4.5:1+ contrast.
    static let segmentSelectedFill = dynamic(light: 0xFFFFFF, dark: 0x4A3C54, alpha: 1.0, darkAlpha: 0.96)
    /// Crisp rim stroke around the active capsule pill.
    static let segmentSelectedRim = dynamic(light: 0xFFFFFF, dark: 0xFFFFFF, alpha: 0.9, darkAlpha: 0.18)
    /// Primary pill fill on the Map stop detail card (deep plum matching the concept design).
    static let plumFill = dynamic(light: 0x5D3F5A, dark: 0xC9A5CC)
    static let onPlum = dynamic(light: 0xFFFFFF, dark: 0x1E1422)
    /// Soft lavender wash for the secondary pill (`Show card`).
    static let plumSoft = dynamic(light: 0xF5ECF5, dark: 0x35293C)
    static let pillShadowBlur: CGFloat = 5
    static let captionShadowBlur: CGFloat = 4
    static let sheetShadowBlur: CGFloat = 14

    private static func dynamic(light: UInt32, dark: UInt32, alpha: CGFloat = 1, darkAlpha: CGFloat? = nil) -> Color {
        Color(uiColor: UIColor { traits in
            let isDark = traits.userInterfaceStyle == .dark
            let hex = isDark ? dark : light
            let resolvedAlpha = isDark ? (darkAlpha ?? alpha) : alpha
            return UIColor(
                red: CGFloat((hex >> 16) & 0xFF) / 255,
                green: CGFloat((hex >> 8) & 0xFF) / 255,
                blue: CGFloat(hex & 0xFF) / 255,
                alpha: resolvedAlpha
            )
        })
    }
}

/// Fixed Plan E `Now / Full Plan` switcher reusing Wave U1's `LioLiquidSegmentedControl`
/// while preserving `lio.trips.segments` and `lio.trips.segment.{now,full-plan}` identifiers.
struct LioTripsSegmentPicker: View {
    let language: LioLanguage
    @Binding var selection: LioTripsSegment

    var body: some View {
        LioLiquidSegmentedControl(
            items: LioTripsSegment.allCases,
            selection: $selection,
            title: { $0.title(language) },
            identifier: { $0.accessibilityIdentifier },
            namespaceID: "trips.segment.active"
        )
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.trips.segments")
    }
}
#endif
