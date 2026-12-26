import Foundation
import Observation

/// #1739 W3-1: what this device already knows about the trip, gathered for the tools to fill their fields.
/// Read-only: it reads the stores other features own and keeps, writes and sends nothing. A field no store
/// holds stays nil (or empty); nothing is inferred to fill it.
struct LioTravelProfile: Equatable, Sendable {
    struct City: Equatable, Sendable {
        let id: String
        let nameZH: String
        let nameEN: String
    }

    /// Trip home's arrival day, else the current saved plan's start date.
    var arrival: LioTripDay?
    /// Trip home's length of stay, else the current saved plan's number of days.
    var stayDays: Int?
    /// The selected trip's phase as the Trip home presents it on the day this profile is read.
    var tripPhase: LioTripPhase?
    /// Trip home's first city (metro catalogue id). Saved plans carry no city.
    var city: City?
    /// The passport country code chosen in Local Support / Arrival Mode.
    var nationality: String?
    /// Back to Hotel's saved hotel.
    var hotel: LioStayHotel?
    /// Halal or vegetarian (#2853), then the food allergies, as kept with the show cards. Saved memory is on the
    /// server and is not read here. Read only by `menuNeeds`, for the menu page on this phone (659).
    var dietary: [LioDietaryNeed] = []
    /// Whether the traveller flies on to a third country (the transit rules depend on it); trip home's answer.
    var onwardToThirdCountry = false
    /// #1790: the current plan's places that have a day and a start time, for "time to leave" reminders.
    var stops: [Stop] = []
    /// A-8 (#2852): the current plan, for the server's reminder records of its trip.
    var currentTrip: Trip?
    /// A-6 (#2850): the flight or train number the traveller gave in the trip home's arrival step. Kept on the phone;
    /// only the train check reads it (`LioTravelNumberReminders.trainCheck(profile:now:)`).
    var arrivalNumber: String?

    struct Trip: Equatable, Sendable {
        let id: String
        let version: Int64
        /// A trip the server keeps (`source == .chat`, the journey's too); a template's id is the phone's own.
        let fromServer: Bool
    }

    struct Stop: Equatable, Sendable {
        let day: LioTripDay
        /// `HH:mm`, local time in China.
        let time: String
        let nameZH: String
        let nameEN: String?
    }

    var lastDay: LioTripDay? {
        guard let arrival, let stayDays else { return nil }
        return arrival.adding(days: max(stayDays, 1) - 1)
    }

    /// Picks the plan the same way the trip home does (`LioTripChecklist.currentPlan`), so tools and the trip home
    /// talk about the same trip.
    static func aggregate(tripHome: LioTripHomeStore.Snapshot?, plans: [LioPlanSummary], nationality: String?,
                          hotel: LioStayHotel?, showCard: LioShowCardDetails?, today: LioTripDay) -> Self {
        let profile = tripHome?.profile
        let ended = Set(tripHome?.endedPlanIDs ?? [])
        let plan = LioTripChecklist.currentPlan(profile: profile, plans: plans.filter { !ended.contains($0.tripID) },
                                                today: today)
        var result = LioTravelProfile()
        result.arrival = profile?.arrival ?? plan?.startDate.flatMap(LioTripDay.init)
        result.stayDays = profile?.stayDays ?? plan.flatMap { $0.days.isEmpty ? nil : $0.days.count }
        if let arrival = result.arrival {
            let checklistDays = profile?.stayDays ?? plan.map { max($0.days.count, 1) }
            let lastDay = checklistDays.map { arrival.adding(days: $0 - 1) }
            result.tripPhase = LioTripChecklist.phase(arrival: arrival, lastDay: lastDay, today: today)
        }
        result.city = profile?.cityID.flatMap(LioMetroCity.named).map { City(id: $0.id, nameZH: $0.nameZH, nameEN: $0.nameEN) }
        let code = nationality?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        result.nationality = code.isEmpty ? nil : code
        result.hotel = hotel
        result.dietary = showCard.map(LioDietSync.menuNeeds) ?? []
        result.onwardToThirdCountry = profile?.onwardToThirdCountry ?? false
        result.stops = stops(of: plan, arrival: result.arrival)
        result.currentTrip = plan.map { Trip(id: $0.tripID, version: $0.tripVersion, fromServer: $0.source == .chat) }
        result.arrivalNumber = profile?.arrivalNumber
        return result
    }

    /// The plan's places with a date and a start time. A day with no date of its own counts from the plan's start
    /// day, else from the trip's arrival day; a plan with neither has no stops to remind about.
    private static func stops(of plan: LioPlanSummary?, arrival: LioTripDay?) -> [Stop] {
        guard let plan else { return [] }
        let start = plan.startDate.flatMap(LioTripDay.init) ?? arrival
        return plan.days.flatMap { day -> [Stop] in
            guard let date = day.date.flatMap(LioTripDay.init) ?? start?.tripDay(day.number) else { return [] }
            return day.items.compactMap { item in
                guard let time = item.startTime.flatMap(LioReminderPlanner.clock) else { return nil }
                return Stop(day: date, time: time, nameZH: item.label, nameEN: item.labelEN)
            }
        }
    }

    // MARK: - What each tool fills

    /// The first trip day a booking can still use: the arrival day before the trip, today during it, nil once it
    /// ended or without an arrival day.
    func nextTripDay(today: LioTripDay) -> LioTripDay? {
        guard let arrival else { return nil }
        if today <= arrival { return arrival }
        guard let lastDay else { return today }
        return today <= lastDay ? today : nil
    }

    /// Hotels: city, check-in and nights (to the departure day, at least one); the route's city comes first.
    func hotelSearch(routeCity: String?, today: LioTripDay) -> (city: String, checkIn: LioTripDay?, nights: Int?) {
        let city = routeCity.flatMap { $0.isEmpty ? nil : $0 } ?? self.city?.nameZH ?? ""
        let checkIn = nextTripDay(today: today)
        let nights = checkIn.flatMap { start in lastDay.map { max(start.days(until: $0), 1) } }
        return (city, checkIn, nights)
    }

    /// Intercity: leaving the trip's city on the next trip day; the route's cities come first.
    func transport(routeFrom: String?, routeTo: String?, today: LioTripDay) -> (from: String, to: String, date: LioTripDay?) {
        let from = routeFrom.flatMap { $0.isEmpty ? nil : $0 } ?? city?.nameZH ?? ""
        return (from, routeTo ?? "", nextTripDay(today: today))
    }

    /// Taxi: the saved hotel as the destination.
    var taxiDestination: LioTaxiPlace? { hotel?.place }

    /// Sight bookings: the trip's city first, and the next trip day as the visit day.
    func attractionBooking(today: LioTripDay) -> (cityZH: String?, visit: LioTripDay?) {
        (city?.nameZH, nextTripDay(today: today))
    }

    /// Menu: the needs to tick before the menu is read.
    var menuNeeds: [LioDietaryNeed] { dietary }
}

/// #2853: the show cards and the menu page tick the same diets. Halal and vegetarian are kept as `diet`, the nine
/// allergens as `foodAllergies`; the menu's other choices (no pork, no coriander…) stay on the menu page.
enum LioDietSync {
    /// What the menu page ticks when it opens: the kept diets in the menu's order, then the allergies.
    static func menuNeeds(_ details: LioShowCardDetails) -> [LioDietaryNeed] {
        let diets = details.dietNeeds
        return LioShowCardDetails.keptDiets.filter(diets.contains) + details.foodAllergies.map(\.dietaryNeed)
    }

    /// The details after the menu page changed its ticks from `before` to `after`. Only what was ticked or unticked
    /// there changes: a diet or allergy changed meanwhile on the cards page stays, and so does everything else.
    static func details(_ details: LioShowCardDetails, from before: [LioDietaryNeed],
                        to after: [LioDietaryNeed]) -> LioShowCardDetails {
        let added = Set(after).subtracting(before)
        let removed = Set(before).subtracting(after)
        var input = LioShowCardInput()
        details.apply(to: &input)
        input.diet = input.diet.union(added.intersection(LioShowCardDetails.keptDiets)).subtracting(removed)
        for allergen in LioFoodAllergen.allCases {
            if added.contains(allergen.dietaryNeed) { input.foodAllergies.insert(allergen) }
            if removed.contains(allergen.dietaryNeed) { input.foodAllergies.remove(allergen) }
        }
        return LioShowCardDetails(input)
    }

    /// Writes one change of the menu page's ticks back to the show-card details, as the file is now. A file that
    /// cannot be read now (account changed, phone locked) throws and is left alone; nothing is written when the
    /// change touches nothing the cards keep.
    @MainActor static func keep(from before: [LioDietaryNeed], to after: [LioDietaryNeed],
                                in store: LioShowCardDetailsStore) throws {
        let saved = try store.load()
        let details = details(saved, from: before, to: after)
        guard details != saved else { return }
        if details == LioShowCardDetails() { try store.clear() } else { try store.save(details) }
    }
}

extension LioFoodAllergen {
    /// The show-card allergen as the menu's dietary need (the two lists name the same nine allergens).
    var dietaryNeed: LioDietaryNeed {
        switch self {
        case .peanut: .peanut
        case .treeNuts: .treeNut
        case .shellfish: .shellfish
        case .fish: .fish
        case .egg: .egg
        case .milk: .dairy
        case .wheat: .gluten
        case .soy: .soy
        case .sesame: .sesame
        }
    }
}

/// In-memory `@Observable` cache of the four on-device JSON stores that feed `LioTravelProfile`.
///
/// Why this exists:
/// - `LioToolsView.body` and `LioPicksView.body` evaluate frequently (tabs, timeline clock, local UI state).
/// - Previously every `LioTravelProfileSource.read` synchronously ran `Data(contentsOf:)` + `JSONDecoder` on all
///   four account files on `@MainActor` (8 disk reads per `LioToolsView.body` pass).
/// - Writes through `LioTripHomeStore`, `LioSavedPlans`, `LioReturnHotelStore`, and `LioShowCardDetailsStore`
///   update this cache in memory immediately; cold-start hydration runs off `@MainActor` via `warm(...)` and
///   publishes once, updating observing SwiftUI views through `@Observable`.
@MainActor @Observable
final class LioTravelProfileStore {
    static let shared = LioTravelProfileStore()

    private static let maxDirectoriesPerSlot = 24

    private struct Slot<Value> {
        var value: Value
        var generation: UInt64
    }

    /// Observed version counter incremented whenever any cached store changes or finishes hydrating.
    private(set) var revision: UInt64 = 0

    @ObservationIgnored private var tripHomes: [String: Slot<LioTripHomeStore.Snapshot>] = [:]
    @ObservationIgnored private var tripHomeOrder: [String] = []
    @ObservationIgnored private var savedPlans: [String: Slot<[LioPlanSummary]>] = [:]
    @ObservationIgnored private var savedPlansOrder: [String] = []
    @ObservationIgnored private var hotels: [String: Slot<LioStayHotel?>] = [:]
    @ObservationIgnored private var hotelsOrder: [String] = []
    @ObservationIgnored private var showCards: [String: Slot<LioShowCardDetails>] = [:]
    @ObservationIgnored private var showCardsOrder: [String] = []
    /// Monotonic invalidation generations per slot category so an in-flight `warm()` read that started before
    /// an `invalidate*()` / sign-out / eviction can never resurrect stale pre-invalidation data on `@MainActor`.
    @ObservationIgnored private var tripHomeInvalidationGeneration: UInt64 = 0
    @ObservationIgnored private var savedPlansInvalidationGeneration: UInt64 = 0
    @ObservationIgnored private var hotelInvalidationGeneration: UInt64 = 0
    @ObservationIgnored private var showCardInvalidationGeneration: UInt64 = 0
    @ObservationIgnored private var nextGeneration: UInt64 = 0
    @ObservationIgnored private var inFlightWarmEpoch: [String: UInt64] = [:]

    /// Pre-normalized directory keys for a single account so `cachedProfile` executes with 0 filesystem syscalls.
    struct DirectoryKeys: Sendable {
        let tripHome: String
        let savedPlans: String
        let hotel: String
        let showCard: String

        var warmKey: String { "\(tripHome)|\(savedPlans)|\(hotel)|\(showCard)" }

        init(tripHomeDirectory: URL, savedPlansDirectory: URL, hotelDirectory: URL, showCardDirectory: URL) {
            tripHome = LioTravelProfileStore.normalizedKey(tripHomeDirectory)
            savedPlans = LioTravelProfileStore.normalizedKey(savedPlansDirectory)
            hotel = LioTravelProfileStore.normalizedKey(hotelDirectory)
            showCard = LioTravelProfileStore.normalizedKey(showCardDirectory)
        }
    }

    struct Directories: Sendable {
        let tripHome: URL
        let savedPlans: URL
        let hotel: URL
        let showCard: URL
    }

    /// Number of disk read + decode operations performed per normalized directory key (for parallel-safe unit tests).
    @ObservationIgnored private var diskReadsByDirectory: [String: Int] = [:]

    init() {}

    func diskReadCount(under rootDirectory: URL) -> Int {
        let prefix = Self.normalizedKey(rootDirectory)
        return diskReadsByDirectory.reduce(0) { sum, entry in
            (entry.key == prefix || entry.key.hasPrefix(prefix + "/")) ? sum + entry.value : sum
        }
    }

    func evictForTesting(under rootDirectory: URL) {
        let prefix = Self.normalizedKey(rootDirectory)
        let matches: (String) -> Bool = { $0 == prefix || $0.hasPrefix(prefix + "/") }
        tripHomes = tripHomes.filter { !matches($0.key) }
        tripHomeOrder.removeAll(where: matches)
        savedPlans = savedPlans.filter { !matches($0.key) }
        savedPlansOrder.removeAll(where: matches)
        hotels = hotels.filter { !matches($0.key) }
        hotelsOrder.removeAll(where: matches)
        showCards = showCards.filter { !matches($0.key) }
        showCardsOrder.removeAll(where: matches)
        diskReadsByDirectory = diskReadsByDirectory.filter { !matches($0.key) }
        inFlightWarmEpoch = inFlightWarmEpoch.filter { !$0.key.contains(prefix) }
        advanceAllInvalidationGenerations()
    }

    nonisolated static func normalizedKey(_ directory: URL) -> String {
        directory.standardizedFileURL.resolvingSymlinksInPath().path
    }

    // MARK: - Write-through & Read-through hooks from the four stores

    func didWriteTripHome(_ snapshot: LioTripHomeStore.Snapshot, directory: URL) {
        let key = Self.normalizedKey(directory)
        let changed = tripHomes[key]?.value != snapshot || tripHomes[key] == nil
        store(snapshot, key: key, into: &tripHomes, order: &tripHomeOrder)
        if changed { revision &+= 1 }
    }

    func didReadTripHome(_ snapshot: LioTripHomeStore.Snapshot, directory: URL) {
        let key = Self.normalizedKey(directory)
        let changed = tripHomes[key]?.value != snapshot || tripHomes[key] == nil
        store(snapshot, key: key, into: &tripHomes, order: &tripHomeOrder)
        if changed { revision &+= 1 }
    }

    func didWriteSavedPlans(_ plans: [LioPlanSummary], directory: URL) {
        let key = Self.normalizedKey(directory)
        let changed = savedPlans[key]?.value != plans || savedPlans[key] == nil
        store(plans, key: key, into: &savedPlans, order: &savedPlansOrder)
        if changed { revision &+= 1 }
    }

    func didReadSavedPlans(_ plans: [LioPlanSummary], directory: URL) {
        let key = Self.normalizedKey(directory)
        let changed = savedPlans[key]?.value != plans || savedPlans[key] == nil
        store(plans, key: key, into: &savedPlans, order: &savedPlansOrder)
        if changed { revision &+= 1 }
    }

    func didWriteHotel(_ hotel: LioStayHotel?, directory: URL) {
        let key = Self.normalizedKey(directory)
        let changed = hotels[key]?.value != hotel || hotels[key] == nil
        store(hotel, key: key, into: &hotels, order: &hotelsOrder)
        if changed { revision &+= 1 }
    }

    func didReadHotel(_ hotel: LioStayHotel?, directory: URL) {
        let key = Self.normalizedKey(directory)
        let changed = hotels[key]?.value != hotel || hotels[key] == nil
        store(hotel, key: key, into: &hotels, order: &hotelsOrder)
        if changed { revision &+= 1 }
    }

    func didWriteShowCard(_ details: LioShowCardDetails, directory: URL) {
        let key = Self.normalizedKey(directory)
        let changed = showCards[key]?.value != details || showCards[key] == nil
        store(details, key: key, into: &showCards, order: &showCardsOrder)
        if changed { revision &+= 1 }
    }

    func didReadShowCard(_ details: LioShowCardDetails, directory: URL) {
        let key = Self.normalizedKey(directory)
        let changed = showCards[key]?.value != details || showCards[key] == nil
        store(details, key: key, into: &showCards, order: &showCardsOrder)
        if changed { revision &+= 1 }
    }

    // MARK: - Invalidation (sign-out / account cleanup / tests)

    func invalidateAll() {
        tripHomes.removeAll(); tripHomeOrder.removeAll()
        savedPlans.removeAll(); savedPlansOrder.removeAll()
        hotels.removeAll(); hotelsOrder.removeAll()
        showCards.removeAll(); showCardsOrder.removeAll()
        inFlightWarmEpoch.removeAll()
        advanceAllInvalidationGenerations()
    }

    func invalidateTripHome() {
        tripHomes.removeAll(); tripHomeOrder.removeAll()
        nextGeneration &+= 1
        tripHomeInvalidationGeneration = nextGeneration
        revision &+= 1
    }

    func invalidateSavedPlans() {
        savedPlans.removeAll(); savedPlansOrder.removeAll()
        nextGeneration &+= 1
        savedPlansInvalidationGeneration = nextGeneration
        revision &+= 1
    }

    func invalidateHotels() {
        hotels.removeAll(); hotelsOrder.removeAll()
        nextGeneration &+= 1
        hotelInvalidationGeneration = nextGeneration
        revision &+= 1
    }

    func invalidateShowCards() {
        showCards.removeAll(); showCardsOrder.removeAll()
        nextGeneration &+= 1
        showCardInvalidationGeneration = nextGeneration
        revision &+= 1
    }

    func resetForTesting() {
        tripHomes.removeAll(); tripHomeOrder.removeAll()
        savedPlans.removeAll(); savedPlansOrder.removeAll()
        hotels.removeAll(); hotelsOrder.removeAll()
        showCards.removeAll(); showCardsOrder.removeAll()
        inFlightWarmEpoch.removeAll()
        diskReadsByDirectory.removeAll()
        advanceAllInvalidationGenerations()
    }

    private func advanceAllInvalidationGenerations() {
        nextGeneration &+= 1
        tripHomeInvalidationGeneration = nextGeneration
        savedPlansInvalidationGeneration = nextGeneration
        hotelInvalidationGeneration = nextGeneration
        showCardInvalidationGeneration = nextGeneration
        revision &+= 1
    }

    private var currentInvalidationEpoch: UInt64 {
        max(
            max(tripHomeInvalidationGeneration, savedPlansInvalidationGeneration),
            max(hotelInvalidationGeneration, showCardInvalidationGeneration)
        )
    }

    // MARK: - Reading

    /// Memory-only snapshot for SwiftUI `body`: registers `@Observable` tracking via `revision` and performs
    /// 0 filesystem syscalls (pre-normalized keys) and 0 `JSONDecoder` calls. Unhydrated slots read as empty until
    /// `warm(...)` finishes off-main-thread.
    func cachedProfile(
        keys: DirectoryKeys,
        nationality: String?,
        today: LioTripDay,
        adjust: LioTravelProfileSource.PlanAdjustment?
    ) -> LioTravelProfile {
        _ = revision
        let home = tripHomes[keys.tripHome]?.value
        let plans = savedPlans[keys.savedPlans]?.value ?? []
        let hotel = hotels[keys.hotel]?.value ?? nil
        let showCard = showCards[keys.showCard]?.value
        return LioTravelProfile.aggregate(
            tripHome: home,
            plans: (adjust ?? { $0 })(plans),
            nationality: nationality,
            hotel: hotel,
            showCard: showCard,
            today: today
        )
    }

    /// Synchronous read for imperative callers and tests: serves all cached slots straight from memory (0 disk I/O),
    /// and on a cold cache miss reads & caches each unhydrated slot at most once.
    func readProfile(
        directories: Directories,
        keys: DirectoryKeys,
        nationality: String?,
        today: LioTripDay,
        adjust: LioTravelProfileSource.PlanAdjustment?
    ) -> LioTravelProfile {
        _ = revision
        let homeKey = keys.tripHome
        let plansKey = keys.savedPlans
        let hotelKey = keys.hotel
        let showCardKey = keys.showCard

        var didPopulate = false

        let home: LioTripHomeStore.Snapshot?
        if let cached = tripHomes[homeKey] {
            home = cached.value
        } else {
            diskReadsByDirectory[homeKey, default: 0] += 1
            if let loaded = try? LioTripHomeStore.readFromDisk(in: directories.tripHome) {
                store(loaded, key: homeKey, into: &tripHomes, order: &tripHomeOrder)
                home = loaded
                didPopulate = true
            } else {
                home = nil
            }
        }

        let plans: [LioPlanSummary]
        if let cached = savedPlans[plansKey] {
            plans = cached.value
        } else {
            diskReadsByDirectory[plansKey, default: 0] += 1
            if let loaded = try? LioSavedPlans.readFromDisk(in: directories.savedPlans) {
                store(loaded, key: plansKey, into: &savedPlans, order: &savedPlansOrder)
                plans = loaded
                didPopulate = true
            } else {
                plans = []
            }
        }

        let hotel: LioStayHotel?
        if let cached = hotels[hotelKey] {
            hotel = cached.value
        } else {
            diskReadsByDirectory[hotelKey, default: 0] += 1
            if let loaded = try? LioReturnHotelStore.readFromDisk(in: directories.hotel) {
                store(loaded, key: hotelKey, into: &hotels, order: &hotelsOrder)
                hotel = loaded
                didPopulate = true
            } else {
                hotel = nil
            }
        }

        let showCard: LioShowCardDetails?
        if let cached = showCards[showCardKey] {
            showCard = cached.value
        } else {
            diskReadsByDirectory[showCardKey, default: 0] += 1
            if let loaded = try? LioShowCardDetailsStore.readFromDisk(in: directories.showCard) {
                store(loaded, key: showCardKey, into: &showCards, order: &showCardsOrder)
                showCard = loaded
                didPopulate = true
            } else {
                showCard = nil
            }
        }

        if didPopulate { revision &+= 1 }

        return LioTravelProfile.aggregate(
            tripHome: home,
            plans: (adjust ?? { $0 })(plans),
            nationality: nationality,
            hotel: hotel,
            showCard: showCard,
            today: today
        )
    }

    /// Hydrates any unhydrated account files off `@MainActor` and publishes into the `@Observable` cache once done.
    /// Both concurrent writes (`slot != nil`) and concurrent invalidations (`*InvalidationGeneration > startGeneration`)
    /// supersede in-flight reads so fresh saves are never clobbered and cleared/signed-out snapshots never resurrect.
    func warm(
        directories: Directories,
        keys: DirectoryKeys,
        isCurrent: @escaping @MainActor @Sendable () -> Bool,
        beforeCommitForTesting: (@MainActor @Sendable () async -> Void)? = nil
    ) async {
        guard isCurrent() else { return }
        let homeKey = keys.tripHome
        let plansKey = keys.savedPlans
        let hotelKey = keys.hotel
        let showCardKey = keys.showCard

        let needsHome = tripHomes[homeKey] == nil
        let needsPlans = savedPlans[plansKey] == nil
        let needsHotel = hotels[hotelKey] == nil
        let needsShowCard = showCards[showCardKey] == nil
        guard needsHome || needsPlans || needsHotel || needsShowCard else { return }

        let warmKey = keys.warmKey
        let epoch = currentInvalidationEpoch
        if let existingEpoch = inFlightWarmEpoch[warmKey], existingEpoch == epoch {
            return
        }
        inFlightWarmEpoch[warmKey] = epoch
        defer {
            if inFlightWarmEpoch[warmKey] == epoch {
                inFlightWarmEpoch.removeValue(forKey: warmKey)
            }
        }

        let startGeneration = nextGeneration

        struct DecodedBundle: Sendable {
            let home: LioTripHomeStore.Snapshot?
            let plans: [LioPlanSummary]?
            let hotel: LioStayHotel??
            let showCard: LioShowCardDetails?
        }

        let decoded: DecodedBundle = await Task.detached(priority: .userInitiated) {
            let home: LioTripHomeStore.Snapshot? = needsHome ? (try? LioTripHomeStore.readFromDisk(in: directories.tripHome)) : nil
            let plans: [LioPlanSummary]? = needsPlans ? (try? LioSavedPlans.readFromDisk(in: directories.savedPlans)) : nil
            let hotel: LioStayHotel?? = needsHotel ? {
                if let loaded = try? LioReturnHotelStore.readFromDisk(in: directories.hotel) {
                    return .some(loaded)
                }
                return nil
            }() : nil
            let showCard: LioShowCardDetails? = needsShowCard ? (try? LioShowCardDetailsStore.readFromDisk(in: directories.showCard)) : nil
            return DecodedBundle(home: home, plans: plans, hotel: hotel, showCard: showCard)
        }.value

        if let beforeCommitForTesting {
            await beforeCommitForTesting()
        }

        if needsHome { diskReadsByDirectory[homeKey, default: 0] += 1 }
        if needsPlans { diskReadsByDirectory[plansKey, default: 0] += 1 }
        if needsHotel { diskReadsByDirectory[hotelKey, default: 0] += 1 }
        if needsShowCard { diskReadsByDirectory[showCardKey, default: 0] += 1 }
        guard isCurrent(), !Task.isCancelled else { return }

        var changed = false
        if let home = decoded.home,
           tripHomeInvalidationGeneration <= startGeneration,
           tripHomes[homeKey] == nil {
            store(home, key: homeKey, into: &tripHomes, order: &tripHomeOrder)
            changed = true
        }
        if let plans = decoded.plans,
           savedPlansInvalidationGeneration <= startGeneration,
           savedPlans[plansKey] == nil {
            store(plans, key: plansKey, into: &savedPlans, order: &savedPlansOrder)
            changed = true
        }
        if let hotelBox = decoded.hotel,
           hotelInvalidationGeneration <= startGeneration,
           hotels[hotelKey] == nil {
            store(hotelBox, key: hotelKey, into: &hotels, order: &hotelsOrder)
            changed = true
        }
        if let showCard = decoded.showCard,
           showCardInvalidationGeneration <= startGeneration,
           showCards[showCardKey] == nil {
            store(showCard, key: showCardKey, into: &showCards, order: &showCardsOrder)
            changed = true
        }
        if changed { revision &+= 1 }
    }

    private func store<Value>(_ value: Value, key: String, into map: inout [String: Slot<Value>], order: inout [String]) {
        nextGeneration &+= 1
        if map[key] == nil {
            order.append(key)
            if order.count > Self.maxDirectoriesPerSlot {
                let evicted = order.removeFirst()
                map.removeValue(forKey: evicted)
            }
        }
        map[key] = Slot(value: value, generation: nextGeneration)
    }
}

/// The tool service (#1724 `LioToolServices`) that reads the travel profile. The host adds it with
/// `.lioToolServices(LioToolServices().with(LioTravelProfileSource.device(...)))`; entries read it with
/// `context.services.get(LioTravelProfileSource.self)`.
public struct LioTravelProfileSource: Sendable {
    typealias PlanAdjustment = @MainActor @Sendable ([LioPlanSummary]) -> [LioPlanSummary]
    private let load: @MainActor @Sendable (_ today: LioTripDay, _ adjust: PlanAdjustment?) -> LioTravelProfile
    private let loadCached: @MainActor @Sendable (_ today: LioTripDay, _ adjust: PlanAdjustment?) -> LioTravelProfile
    private let warmStore: @MainActor @Sendable () async -> Void
    /// #2305: how the trip home's list differs from the plans saved on this phone (the server's trips beside them);
    /// nil reads the phone's plans alone, as before.
    private var planAdjustment: PlanAdjustment?
    /// #2853: where the menu page writes back what it ticks; nil when the host keeps no show-card details.
    private var detailsStore: (@MainActor @Sendable () -> LioShowCardDetailsStore)?

    init(read: @escaping @MainActor @Sendable (_ today: LioTripDay) -> LioTravelProfile) {
        load = { today, _ in read(today) }
        loadCached = { today, _ in read(today) }
        warmStore = {}
    }

    private init(
        load: @escaping @MainActor @Sendable (_ today: LioTripDay, _ adjust: PlanAdjustment?) -> LioTravelProfile,
        loadCached: @escaping @MainActor @Sendable (_ today: LioTripDay, _ adjust: PlanAdjustment?) -> LioTravelProfile,
        warmStore: @escaping @MainActor @Sendable () async -> Void
    ) {
        self.load = load
        self.loadCached = loadCached
        self.warmStore = warmStore
    }

    /// Reads the profile from the in-memory `@Observable` store, populating cold slots on disk at most once.
    @MainActor func read(_ today: LioTripDay) -> LioTravelProfile { load(today, planAdjustment) }

    /// Reads strictly from the in-memory `@Observable` store with zero disk I/O or JSON decoding (safe for SwiftUI `body`).
    @MainActor func cached(_ today: LioTripDay) -> LioTravelProfile { loadCached(today, planAdjustment) }

    /// Hydrates any unhydrated account files off `@MainActor` and triggers `@Observable` view updates once ready.
    @MainActor public func warm() async { await warmStore() }

    /// Clears all in-memory travel profile caches across all four account stores (call on sign-out, session expiry/
    /// rejection, and sign-out recovery so no prior account's trip, hotel, or card details remain resident in RAM).
    @MainActor public static func invalidateMemoryCache() {
        LioTravelProfileStore.shared.invalidateAll()
    }

    /// #2853: the show-card details the menu page keeps in step with.
    @MainActor func showCardDetails() -> LioShowCardDetailsStore? { detailsStore?() }

    /// #2305: the same source, picking the current trip from `adjust(saved plans)`, so the tools and "Add to trip"
    /// talk about the trip the trip home shows.
    func adjustingPlans(_ adjust: @escaping PlanAdjustment) -> Self {
        var copy = self
        copy.planAdjustment = adjust
        return copy
    }

    /// The signed-in account's files: saved plans, trip home, Back to Hotel and show-card details, plus the
    /// nationality setting. A store that cannot be read (account changed, phone locked) counts as empty.
    public static func device(messageDirectory: URL, savedPlans: LioSavedPlans, tripHome: LioTripHomeStore,
                              defaults: UserDefaults = .standard,
                              isCurrent: @escaping @MainActor @Sendable () -> Bool) -> Self {
        let defaults = UncheckedDefaults(value: defaults)
        let directories = LioTravelProfileStore.Directories(
            tripHome: tripHome.directory,
            savedPlans: savedPlans.directory,
            hotel: LioReturnHotelStore.storageDirectory(inMessageDirectory: messageDirectory),
            showCard: LioShowCardDetailsStore.storageDirectory(inMessageDirectory: messageDirectory)
        )
        // Pre-normalize directory keys once at source construction so `cached(_:)` runs with 0 syscalls in `body`.
        let keys = LioTravelProfileStore.DirectoryKeys(
            tripHomeDirectory: directories.tripHome,
            savedPlansDirectory: directories.savedPlans,
            hotelDirectory: directories.hotel,
            showCardDirectory: directories.showCard
        )

        var source = Self(
            load: { today, adjust in
                guard isCurrent() else { return LioTravelProfile() }
                return LioTravelProfileStore.shared.readProfile(
                    directories: directories,
                    keys: keys,
                    nationality: defaults.value.string(forKey: LioArrivalTrip.nationalityStorageKey),
                    today: today,
                    adjust: adjust
                )
            },
            loadCached: { today, adjust in
                guard isCurrent() else { return LioTravelProfile() }
                return LioTravelProfileStore.shared.cachedProfile(
                    keys: keys,
                    nationality: defaults.value.string(forKey: LioArrivalTrip.nationalityStorageKey),
                    today: today,
                    adjust: adjust
                )
            },
            warmStore: {
                await LioTravelProfileStore.shared.warm(
                    directories: directories,
                    keys: keys,
                    isCurrent: isCurrent
                )
            }
        )
        source.detailsStore = {
            LioShowCardDetailsStore(directory: directories.showCard, isCurrent: isCurrent)
        }
        return source
    }

    private struct UncheckedDefaults: @unchecked Sendable { let value: UserDefaults }
}

extension LioToolContext {
    /// The travel profile for prefilling a tool page, or an empty one when the host did not add the source.
    func travelProfile(now: Date = .now) -> (profile: LioTravelProfile, today: LioTripDay) {
        let today = LioTripDay(date: now)
        return (services.get(LioTravelProfileSource.self)?.read(today) ?? LioTravelProfile(), today)
    }

    /// Memory-only `@Observable` travel profile for SwiftUI `body` evaluation (0 disk reads, 0 JSON decodes).
    func cachedTravelProfile(now: Date = .now) -> (profile: LioTravelProfile, today: LioTripDay) {
        let today = LioTripDay(date: now)
        return (services.get(LioTravelProfileSource.self)?.cached(today) ?? LioTravelProfile(), today)
    }

    /// Triggers off-main-thread hydration of the travel profile stores when needed.
    func warmTravelProfile() async {
        await services.get(LioTravelProfileSource.self)?.warm()
    }
}
