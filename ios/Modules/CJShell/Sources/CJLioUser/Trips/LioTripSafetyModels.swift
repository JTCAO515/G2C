import CJTripClient
import Foundation
#if canImport(SwiftUI)
import SwiftUI
#endif

// MARK: - P02: Stay Hotel Context & Strict (journeyID, cityKey, checkIn..checkOut) Resolution

/// Context of the traveler's active trip/day used to verify whether a saved `LioStayHotel`
/// genuinely belongs to THIS trip, THIS city, and THIS stay window before auto-filling a
/// driver card or taxi destination (P02).
struct LioStayHotelContext: Equatable, Sendable {
    let journeyID: String?
    let activeCityKey: String?
    let today: LioTripDay
    let tripArrival: LioTripDay?
    let tripLastDay: LioTripDay?
    let phase: LioTripPhase
    let isMultiCityTrip: Bool

    init(
        journeyID: String?,
        activeCityKey: String?,
        today: LioTripDay,
        tripArrival: LioTripDay? = nil,
        tripLastDay: LioTripDay? = nil,
        phase: LioTripPhase = .inChina(day: 1),
        isMultiCityTrip: Bool = false
    ) {
        self.journeyID = Self.cleaned(journeyID)
        self.activeCityKey = LioTripsCityResolver.cityID(from: activeCityKey) ?? Self.cleaned(activeCityKey)?.lowercased()
        self.today = today
        self.tripArrival = tripArrival
        self.tripLastDay = tripLastDay
        self.phase = phase
        self.isMultiCityTrip = isMultiCityTrip
    }

    /// The stay binding to persist when the traveler explicitly confirms or saves a hotel in this context.
    func binding(for place: LioTaxiPlace) -> LioStayHotel.StayBinding {
        let placeCity = LioTripsCityResolver.cityID(fromAddress: place.addressZH)
            ?? LioTripsCityResolver.cityID(fromAddress: place.addressEN)
            ?? LioTripsCityResolver.cityID(from: place.nameZH)
            ?? LioTripsCityResolver.cityID(from: place.nameEN)
        let effectiveCity = placeCity ?? activeCityKey
        let checkIn: LioTripDay?
        let checkOut: LioTripDay?
        if isMultiCityTrip {
            checkIn = today
            checkOut = max(today, tripLastDay ?? today)
        } else {
            checkIn = tripArrival ?? today
            checkOut = tripLastDay ?? tripArrival ?? today
        }
        return LioStayHotel.StayBinding(
            journeyID: journeyID,
            cityKey: effectiveCity,
            checkIn: checkIn,
            checkOut: checkOut
        )
    }

    /// Builds the active `LioStayHotelContext` for any trip-aware surface (Trips, Tools, Show Cards, Arrival,
    /// Hotel Search) so all return-to-hotel / driver-card entry points share the exact same city/trip/date guard.
    @MainActor static func active(
        profile: LioTripProfile?,
        plans: [LioPlanSummary],
        endedPlanIDs: Set<String> = [],
        journey: LioJourneyStore?,
        canvas: LioTripCanvas? = nil,
        explicitCityID: String? = nil,
        now: Date = .now,
        timeZone: TimeZone = .current,
        language: LioLanguage = .english
    ) -> LioStayHotelContext {
        let checklist = LioTripChecklist(.init(
            now: now,
            timeZone: timeZone,
            profile: profile,
            plans: plans,
            endedPlanIDs: endedPlanIDs,
            ticks: LioTripTicks(),
            entry: nil,
            arrivalChecklist: nil,
            hotelSaved: nil,
            showCards: false,
            attractionBooking: false,
            scheduledReminders: [],
            reminderScope: LioAttractionReminderScope(account: nil),
            business: nil,
            routableTools: []
        ))
        let journeyAllowed = LioTripChangeBoardGate.allowsJourney(journey)
        let journeyTripID = journeyAllowed ? journey?.visibleSnapshot?.trip?.tripID : nil
        let isJourneyTrip = journeyAllowed && (checklist.plan?.tripID == nil || checklist.plan?.tripID == journeyTripID)
        let snapshot = isJourneyTrip ? journey?.visibleSnapshot : nil
        let todayDayNumber: Int? = switch checklist.phase {
        case .arrivalDay: 1
        case .inChina(let day), .departureDay(let day): day
        case .beforeTrip, .ended: nil
        }
        let resolvedCity = LioTripsTodayProjection.resolveCity(
            journeySnapshot: snapshot,
            plan: checklist.plan,
            profileCityID: profile?.cityID,
            todayDayNumber: todayDayNumber,
            language: language
        ).id
        let isMultiCity = canvas?.isMultiCity ?? checklist.plan.map { LioTripCanvas(plan: $0).isMultiCity } ?? false
        let activeJourneyID = (isJourneyTrip ? snapshot?.journey?.journeyID : nil) ?? checklist.plan?.tripID
        return LioStayHotelContext(
            journeyID: activeJourneyID,
            activeCityKey: explicitCityID ?? resolvedCity,
            today: checklist.today,
            tripArrival: checklist.arrival,
            tripLastDay: checklist.lastDay,
            phase: checklist.phase,
            isMultiCityTrip: isMultiCity
        )
    }

    /// Reads the signed-in account's on-disk `trip-home.json` and `savedPlans` alongside the active `LioJourneyStore`
    /// to produce a live `LioStayHotelContext` for tool pages opened outside `LioTripHome`.
    @MainActor static func activeFromDisk(
        roadbookDirectory: URL?,
        isCurrent: @escaping @MainActor () -> Bool,
        savedPlans: LioSavedPlansModel?,
        journey: LioJourneyStore?,
        fallbackCityID: String? = nil,
        now: Date = .now,
        timeZone: TimeZone = .current,
        language: LioLanguage = .english
    ) -> LioStayHotelContext {
        var profile: LioTripProfile?
        var endedPlanIDs = Set<String>()
        var canvas: LioTripCanvas?
        let plans = savedPlans?.plans ?? []
        if let roadbookDirectory, isCurrent() {
            let messageDirectory = roadbookDirectory.deletingLastPathComponent()
            let homeDir = LioTripHomeStore.storageDirectory(inMessageDirectory: messageDirectory)
            let homeStore = LioTripHomeStore(directory: homeDir, isCurrent: isCurrent)
            if let snapshot = try? homeStore.load() {
                profile = snapshot.profile
                endedPlanIDs = Set(snapshot.endedPlanIDs ?? [])
            }
            let journeyTripID = LioTripChangeBoardGate.allowsJourney(journey) ? journey?.visibleSnapshot?.trip?.tripID : nil
            let fallbackActivePlanID = plans.first(where: { !endedPlanIDs.contains($0.tripID) })?.tripID
            if let activePlanID = journeyTripID ?? profile?.planID ?? fallbackActivePlanID {
                let canvasStore = LioTripCanvasStore(directory: homeDir, isCurrent: isCurrent)
                canvas = try? canvasStore.canvas(for: activePlanID)
            }
        }
        let base = active(
            profile: profile,
            plans: plans,
            endedPlanIDs: endedPlanIDs,
            journey: journey,
            canvas: canvas,
            explicitCityID: nil,
            now: now,
            timeZone: timeZone,
            language: language
        )
        if base.activeCityKey == nil, let fallbackCityID {
            return LioStayHotelContext(
                journeyID: base.journeyID,
                activeCityKey: fallbackCityID,
                today: base.today,
                tripArrival: base.tripArrival,
                tripLastDay: base.tripLastDay,
                phase: base.phase,
                isMultiCityTrip: base.isMultiCityTrip
            )
        }
        return base
    }

    private static func cleaned(_ value: String?) -> String? {
        guard let trimmed = value?.trimmingCharacters(in: .whitespacesAndNewlines), !trimmed.isEmpty else {
            return nil
        }
        return trimmed
    }
}

/// Resolution result for a saved stay hotel against the current trip/city/date context.
/// ONLY `.confirmed` may auto-fill a taxi destination or driver ShowCard.
enum LioStayHotelResolution: Equatable, Sendable {
    enum MismatchReason: Equatable, Sendable {
        case differentCity(savedCityKey: String?, currentCityKey: String?)
        case differentJourney
        case outsideStayDates(checkIn: LioTripDay?, checkOut: LioTripDay?)
        case unconfirmedBinding
    }

    case none
    case confirmed(LioStayHotel)
    case lastSavedNeedsConfirmation(hotel: LioStayHotel, reason: MismatchReason)

    var confirmedHotel: LioStayHotel? {
        if case .confirmed(let hotel) = self { return hotel }
        return nil
    }

    var lastSavedHotel: LioStayHotel? {
        if case .lastSavedNeedsConfirmation(let hotel, _) = self { return hotel }
        return nil
    }

    var mismatchReason: MismatchReason? {
        if case .lastSavedNeedsConfirmation(_, let reason) = self { return reason }
        return nil
    }

    /// True only when the saved hotel is NOT in a different city, so the traveler may confirm it
    /// in place (binding it to the current journey/dates) instead of having to pick another hotel.
    var canConfirmInPlace: Bool {
        guard case .lastSavedNeedsConfirmation(_, let reason) = self else { return false }
        if case .differentCity = reason { return false }
        return true
    }
}

enum LioStayHotelMatcher {
    /// Verifies that `hotel` is strictly bound to `(journeyID, cityKey, checkIn..checkOut)` for `context`.
    /// Cross-city, cross-trip, out-of-range, or unconfirmed legacy saves return `.lastSavedNeedsConfirmation`
    /// and are never treated as confirmed for driver cards or taxi destinations.
    static func resolve(hotel: LioStayHotel?, context: LioStayHotelContext) -> LioStayHotelResolution {
        guard let hotel else { return .none }

        let savedCity = hotel.resolvedCityKey
        let currentCity = context.activeCityKey

        // 1. Cross-city mismatch is ALWAYS blocked first (e.g. Beijing hotel while in Shanghai).
        if let savedCity, let currentCity, savedCity != currentCity {
            return .lastSavedNeedsConfirmation(
                hotel: hotel,
                reason: .differentCity(savedCityKey: savedCity, currentCityKey: currentCity)
            )
        }

        // 2. An ended trip never auto-populates an active return-to-hotel destination.
        if case .ended = context.phase {
            return .lastSavedNeedsConfirmation(hotel: hotel, reason: .differentJourney)
        }

        // 3. Require explicit binding metadata `(journeyID, cityKey, checkIn..checkOut)`.
        guard let binding = hotel.stayBinding else {
            return .lastSavedNeedsConfirmation(hotel: hotel, reason: .unconfirmedBinding)
        }

        // 4. Journey / trip ID binding check.
        if let boundJourneyID = binding.journeyID {
            guard let currentJourneyID = context.journeyID, boundJourneyID == currentJourneyID else {
                return .lastSavedNeedsConfirmation(hotel: hotel, reason: .differentJourney)
            }
        } else if context.journeyID != nil {
            return .lastSavedNeedsConfirmation(hotel: hotel, reason: .unconfirmedBinding)
        }

        // 5. City binding check: when the current city is known, the hotel must also confirm the same city.
        if let currentCity {
            guard let savedCity else {
                return .lastSavedNeedsConfirmation(hotel: hotel, reason: .unconfirmedBinding)
            }
            guard savedCity == currentCity else {
                return .lastSavedNeedsConfirmation(
                    hotel: hotel,
                    reason: .differentCity(savedCityKey: savedCity, currentCityKey: currentCity)
                )
            }
        } else if context.isMultiCityTrip {
            return .lastSavedNeedsConfirmation(hotel: hotel, reason: .unconfirmedBinding)
        }

        // 6. Stay date window (`checkIn...checkOut`) check.
        if binding.checkIn != nil || binding.checkOut != nil {
            switch context.phase {
            case .arrivalDay, .inChina, .departureDay:
                if let checkIn = binding.checkIn, context.today < checkIn {
                    return .lastSavedNeedsConfirmation(
                        hotel: hotel,
                        reason: .outsideStayDates(checkIn: binding.checkIn, checkOut: binding.checkOut)
                    )
                }
                if let checkOut = binding.checkOut, context.today > checkOut {
                    return .lastSavedNeedsConfirmation(
                        hotel: hotel,
                        reason: .outsideStayDates(checkIn: binding.checkIn, checkOut: binding.checkOut)
                    )
                }
            case .beforeTrip:
                if let tripStart = context.tripArrival {
                    let tripEnd = max(tripStart, context.tripLastDay ?? tripStart)
                    let stayStart = binding.checkIn ?? binding.checkOut ?? tripStart
                    let stayEnd = max(stayStart, binding.checkOut ?? binding.checkIn ?? tripEnd)
                    if !(stayStart...stayEnd).overlaps(tripStart...tripEnd) {
                        return .lastSavedNeedsConfirmation(
                            hotel: hotel,
                            reason: .outsideStayDates(checkIn: binding.checkIn, checkOut: binding.checkOut)
                        )
                    }
                }
            case .ended:
                return .lastSavedNeedsConfirmation(hotel: hotel, reason: .differentJourney)
            }
        } else if context.isMultiCityTrip {
            return .lastSavedNeedsConfirmation(hotel: hotel, reason: .unconfirmedBinding)
        }

        return .confirmed(hotel)
    }

    /// Fail-closed helper for tool entry points (Show Cards, Arrival Taxi, Check-in task).
    /// When `context` is available, requires full `resolve(hotel:context:)` confirmation;
    /// when `context` is nil, still refuses legacy unbound hotels (`stayBinding == nil`).
    static func confirmedHotelForTool(_ hotel: LioStayHotel?, context: LioStayHotelContext?) -> LioStayHotel? {
        guard let hotel else { return nil }
        if let context {
            return resolve(hotel: hotel, context: context).confirmedHotel
        }
        return hotel.stayBinding != nil ? hotel : nil
    }

    /// Trip-scoped hotel gate for Full Plan multi-city views (`LioTripCanvasScreen`):
    /// strictly rejects unbound legacy saves (`stayBinding == nil`), ended trips, other journeys,
    /// and hotels whose stay window (`checkIn..checkOut`) does not overlap this trip's dates (P0).
    static func tripScopedHotel(
        _ hotel: LioStayHotel?,
        journeyID: String?,
        tripArrival: LioTripDay?,
        tripLastDay: LioTripDay?,
        today: LioTripDay,
        phase: LioTripPhase
    ) -> LioStayHotel? {
        guard let hotel else { return nil }
        if case .ended = phase { return nil }
        guard let binding = hotel.stayBinding else { return nil }
        let cleanJourneyID = journeyID?.trimmingCharacters(in: .whitespacesAndNewlines)
        let effectiveJourneyID = (cleanJourneyID?.isEmpty == false) ? cleanJourneyID : nil
        if let boundJourneyID = binding.journeyID {
            guard let effectiveJourneyID, boundJourneyID == effectiveJourneyID else { return nil }
        } else if effectiveJourneyID != nil {
            return nil
        }
        if binding.checkIn != nil || binding.checkOut != nil {
            if let tripStart = tripArrival {
                let tripEnd = max(tripStart, tripLastDay ?? tripStart)
                let stayStart = binding.checkIn ?? binding.checkOut ?? tripStart
                let stayEnd = max(stayStart, binding.checkOut ?? binding.checkIn ?? tripEnd)
                guard (stayStart...stayEnd).overlaps(tripStart...tripEnd) else { return nil }
            } else if let checkOut = binding.checkOut, today > checkOut {
                return nil
            }
        }
        return hotel
    }
}

#if canImport(SwiftUI)
extension EnvironmentValues {
    /// Active trip/city/stay-window context propagated to Arrival Mode, Show Cards, Back to Hotel,
    /// and Hotel Search so every surface validates saved hotels through `LioStayHotelMatcher` (P02).
    @Entry var lioStayHotelContext: LioStayHotelContext? = nil
}
#endif

enum LioStayHotelSafetyCopy {
    static func lastSavedBadge(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Last saved",
            zh: "上次保存",
            fr: "Dernier enregistré",
            ja: "前回保存",
            ru: "Ранее сохранённый",
            es: "Último guardado",
            ko: "이전 저장",
            de: "Zuletzt gespeichert"
        )
    }

    static func chooseHotelAction(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Choose hotel",
            zh: "重选酒店",
            fr: "Choisir un hôtel",
            ja: "ホテルを選び直す",
            ru: "Выбрать отель",
            es: "Elegir hotel",
            ko: "호텔 다시 선택",
            de: "Hotel wählen"
        )
    }

    static func confirmForThisStayAction(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Confirm for this stay",
            zh: "确认作为本次入住酒店",
            fr: "Confirmer pour ce séjour",
            ja: "今回の宿泊先に確定",
            ru: "Подтвердить для этой поездки",
            es: "Confirmar para esta estancia",
            ko: "이번 숙소로 확정",
            de: "Für diesen Aufenthalt bestätigen"
        )
    }

    static func mismatchNotice(
        reason: LioStayHotelResolution.MismatchReason,
        hotelName: String,
        language: LioLanguage
    ) -> String {
        switch reason {
        case .differentCity(let savedCityKey, let currentCityKey):
            let savedCity = LioTripsCityResolver.displayName(for: savedCityKey, language: language)
            let currentCity = LioTripsCityResolver.displayName(for: currentCityKey, language: language)
            if let savedCity, let currentCity {
                return LioTripLocaleCopy.pick(
                    language,
                    en: "Last saved hotel “\(hotelName)” is in \(savedCity), while you are in \(currentCity). Choose your \(currentCity) hotel before showing a driver or ordering a ride.",
                    zh: "上次保存的「\(hotelName)」位于\(savedCity)，而当前行程在\(currentCity)。请先重选\(currentCity)酒店，未确认前不会自动填入司机卡或叫车终点。",
                    fr: "Le dernier hôtel enregistré « \(hotelName) » est à \(savedCity), alors que vous êtes à \(currentCity). Choisissez votre hôtel à \(currentCity) avant d’afficher la carte chauffeur ou de commander un trajet.",
                    ja: "前回保存した「\(hotelName)」は\(savedCity)にあり、現在の滞在先は\(currentCity)です。運転手カードや配車に使う前に\(currentCity)のホテルを選び直してください。",
                    ru: "Ранее сохранённый отель «\(hotelName)» находится в городе \(savedCity), а сейчас вы в городе \(currentCity). Выберите отель в городе \(currentCity) перед показом водителю или вызовом такси.",
                    es: "El último hotel guardado «\(hotelName)» está en \(savedCity), pero ahora estás en \(currentCity). Elige tu hotel en \(currentCity) antes de mostrar la tarjeta al conductor o pedir un coche.",
                    ko: "이전에 저장한 ‘\(hotelName)’은(는) \(savedCity)에 있으며 현재 일정은 \(currentCity)입니다. 기사님 카드나 택시 호출에 사용하기 전에 \(currentCity) 호텔을 다시 선택해 주세요.",
                    de: "Dein zuletzt gespeichertes Hotel „\(hotelName)“ liegt in \(savedCity), du bist aber in \(currentCity). Wähle dein Hotel in \(currentCity), bevor du eine Fahrerkarte zeigst oder ein Taxi buchst."
                )
            }
            return LioTripLocaleCopy.pick(
                language,
                en: "Last saved hotel “\(hotelName)” belongs to another city. Choose your current hotel before showing a driver or ordering a ride.",
                zh: "上次保存的「\(hotelName)」属于其他城市。请先重选当前城市的酒店，未确认前不会自动填入司机卡或叫车终点。",
                fr: "Le dernier hôtel enregistré « \(hotelName) » appartient à une autre ville. Choisissez votre hôtel actuel avant d’afficher la carte chauffeur ou de commander un trajet.",
                ja: "前回保存した「\(hotelName)」は別の都市のホテルです。運転手カードや配車に使う前に現在の都市のホテルを選び直してください。",
                ru: "Ранее сохранённый отель «\(hotelName)» относится к другому городу. Выберите текущий отель перед показом водителю или вызовом такси.",
                es: "El último hotel guardado «\(hotelName)» pertenece a otra ciudad. Elige tu hotel actual antes de mostrar la tarjeta al conductor o pedir un coche.",
                ko: "이전에 저장한 ‘\(hotelName)’은(는) 다른 도시의 호텔입니다. 기사님 카드나 택시 호출 전에 현재 도시의 호텔을 다시 선택해 주세요.",
                de: "Dein zuletzt gespeichertes Hotel „\(hotelName)“ liegt in einer anderen Stadt. Wähle dein aktuelles Hotel, bevor du eine Fahrerkarte zeigst oder ein Taxi buchst."
            )
        case .differentJourney:
            return LioTripLocaleCopy.pick(
                language,
                en: "Last saved hotel “\(hotelName)” is from another trip. Confirm or choose your hotel for this trip before using it for rides or driver cards.",
                zh: "上次保存的「\(hotelName)」来自另一趟行程。请确认或重选本趟入住酒店，未确认前不会自动填入司机卡或叫车终点。",
                fr: "Le dernier hôtel enregistré « \(hotelName) » provient d’un autre voyage. Confirmez ou choisissez votre hôtel pour ce voyage avant de l’utiliser.",
                ja: "前回保存した「\(hotelName)」は別の旅行の記録です。運転手カードや配車に使う前に、今回の宿泊先を確認または選び直してください。",
                ru: "Ранее сохранённый отель «\(hotelName)» относится к другой поездке. Подтвердите или выберите отель для этой поездки перед использованием.",
                es: "El último hotel guardado «\(hotelName)» pertenece a otro viaje. Confirma o elige tu hotel para este viaje antes de usarlo.",
                ko: "이전에 저장한 ‘\(hotelName)’은(는) 다른 여행의 기록입니다. 사용하기 전에 이번 여행의 호텔을 확인하거나 다시 선택해 주세요.",
                de: "Dein zuletzt gespeichertes Hotel „\(hotelName)“ stammt aus einer anderen Reise. Bestätige oder wähle dein Hotel für diese Reise, bevor du es für Fahrten oder Fahrerkarten nutzt."
            )
        case .outsideStayDates:
            return LioTripLocaleCopy.pick(
                language,
                en: "Last saved hotel “\(hotelName)” does not match today’s stay dates. Confirm or choose today’s hotel before showing a driver or ordering a ride.",
                zh: "上次保存的「\(hotelName)」不在今天的入住日期范围内。请确认或重选今天入住的酒店，未确认前不会自动填入司机卡或叫车终点。",
                fr: "Le dernier hôtel enregistré « \(hotelName) » ne correspond pas aux dates d’aujourd’hui. Confirmez ou choisissez l’hôtel du jour avant de l’utiliser.",
                ja: "前回保存した「\(hotelName)」は本日の宿泊日程と一致しません。運転手カードや配車に使う前に、本日のホテルを確認または選び直してください。",
                ru: "Ранее сохранённый отель «\(hotelName)» не совпадает с датами проживания на сегодня. Подтвердите или выберите сегодняшний отель перед использованием.",
                es: "El último hotel guardado «\(hotelName)» no coincide con las fechas de hoy. Confirma o elige el hotel de hoy antes de usarlo.",
                ko: "이전에 저장한 ‘\(hotelName)’은(는) 오늘 숙박 일정과 일치하지 않습니다. 사용하기 전에 오늘 머무는 호텔을 확인하거나 다시 선택해 주세요.",
                de: "Dein zuletzt gespeichertes Hotel „\(hotelName)“ passt nicht zu den heutigen Reisedaten. Bestätige oder wähle dein heutiges Hotel, bevor du eine Fahrerkarte zeigst oder ein Taxi buchst."
            )
        case .unconfirmedBinding:
            return LioTripLocaleCopy.pick(
                language,
                en: "Last saved hotel “\(hotelName)” isn’t confirmed for this trip and city yet. Confirm or choose your hotel before showing a driver or ordering a ride.",
                zh: "上次保存的「\(hotelName)」尚未确认归属当前行程与城市。请确认或重选酒店，未确认前不会自动填入司机卡或叫车终点。",
                fr: "Le dernier hôtel enregistré « \(hotelName) » n’est pas encore confirmé pour ce voyage et cette ville. Confirmez ou choisissez votre hôtel avant de l’utiliser.",
                ja: "前回保存した「\(hotelName)」は現在の旅行・都市への紐づけが未確認です。運転手カードや配車に使う前に確認または選び直してください。",
                ru: "Ранее сохранённый отель «\(hotelName)» ещё не подтверждён для этой поездки и города. Подтвердите или выберите отель перед использованием.",
                es: "El último hotel guardado «\(hotelName)» aún no está confirmado para este viaje y ciudad. Confirma o elige tu hotel antes de usarlo.",
                ko: "이전에 저장한 ‘\(hotelName)’은(는) 현재 여행 및 도시와의 연결이 아직 확인되지 않았습니다. 사용하기 전에 확인하거나 다시 선택해 주세요.",
                de: "Dein zuletzt gespeichertes Hotel „\(hotelName)“ ist für diese Reise und Stadt noch nicht bestätigt. Bestätige oder wähle dein Hotel, bevor du eine Fahrerkarte zeigst oder ein Taxi buchst."
            )
        }
    }
}

// MARK: - P03: Direction-, Date-, and Station-Bound Transit Resolution

/// Direction of a flight or rail leg so inbound arrival flights are never reused
/// as departure flights or mid-trip intercity transport (P03).
enum LioTransitDirection: String, Codable, Equatable, Hashable, Sendable {
    case arrival
    case intercity
    case departure
}

/// Transit state rendered on Trips → Now for the active trip phase.
enum LioResolvedTripTransit: Equatable, Sendable {
    case confirmed(model: LioFlightyTransitModel, direction: LioTransitDirection)
    case departurePendingConfirmation
}

/// Pure transit resolver binding flights & trains strictly by direction (`arrival`/`intercity`/`departure`),
/// date, and station/city. Never borrows `profile.arrivalNumber` for departure or intercity legs.
enum LioTripTransitResolver {
    private static let departureKeywordsZH = ["离境", "返程", "回程", "回国", "返航", "回程航班", "离境航班", "送机", "离沪", "离京"]
    private static let departureKeywordsEN = ["departure", "depart", "return flight", "return train", "outbound", "homebound", "fly home", "leaving china", "flight home", "back home"]
    private static let explicitReturnKeywordsZH = ["离境", "返程", "回程", "回国", "返航", "送机"]
    private static let explicitReturnKeywordsEN = ["return flight", "return train", "homebound", "fly home", "leaving china", "flight home", "back home"]
    private static let explicitInboundKeywordsZH = ["入境", "来程", "落地", "接机"]
    private static let explicitInboundKeywordsEN = ["inbound", "landing", "land in", "fly in"]
    private static let crossBorderRailKeywordsZH = ["西九龙", "香港", "跨境", "离境", "返程", "回程", "回国"]
    private static let crossBorderRailKeywordsEN = ["west kowloon", "hong kong", "kowloon", "cross-border", "departure", "depart", "return", "outbound"]
    private static let railKeywordsZH = ["高铁", "动车", "火车", "列车"]
    private static let railKeywordsEN = ["high-speed", "hsr", "bullet train", "train", "rail"]
    private static let arrivalKeywordsZH = ["抵达", "入境", "落地", "来程", "到达", "接机", "抵京", "抵沪"]
    private static let arrivalKeywordsEN = ["arrival", "arrive", "inbound", "landing", "land in", "fly in"]
    private static let intercityKeywordsZH = ["城际", "中转", "换乘", "高铁", "动车", "火车", "列车", "站", "南站", "虹桥", "北站", "东站", "西站"]
    private static let intercityKeywordsEN = ["intercity", "high-speed", "hsr", "bullet train", "train", "rail", "station", "transfer"]

    /// Extracts a valid public flight/train code token from free text.
    static func extractTransitCode(from text: String?) -> String? {
        guard let text else { return nil }
        for raw in text.split(whereSeparator: { $0.isWhitespace || $0 == "·" || $0 == "," || $0 == "/" || $0 == "（" || $0 == "）" || $0 == "(" || $0 == ")" }) {
            let token = String(raw).trimmingCharacters(in: .punctuationCharacters)
            if let clean = LioTripPublicShowCardSanitizer.sanitizePublicTransitCode(token) {
                return clean
            }
        }
        return nil
    }

    /// Infers the direction of a `fixed_items` transport entry from explicit hint, unambiguous keywords,
    /// trip date position (strictly ahead of generic "depart"/"departure" and `hasRail`), and mode (P1-6).
    static func direction(
        of item: LioTripsFixedItemStatus,
        arrivalDay: LioTripDay?,
        departureDay: LioTripDay?
    ) -> LioTransitDirection? {
        if let hint = item.directionHint { return hint }
        let combined = [item.description, item.startPlace, item.endPlace].compactMap { $0 }.joined(separator: " ")
        let code = extractTransitCode(from: item.description)
        return resolveDirection(
            text: combined,
            code: code,
            itemDate: item.startDate ?? item.endDate,
            arrivalDay: arrivalDay,
            departureDay: departureDay,
            dayNumber: nil,
            totalDays: nil
        )
    }

    /// Infers the direction of a stop card from its text, date, and position in the itinerary (P1-6).
    static func stopDirection(
        nameZH: String,
        nameEN: String,
        stopDate: LioTripDay?,
        arrivalDay: LioTripDay?,
        departureDay: LioTripDay?,
        dayNumber: Int?,
        totalDays: Int?
    ) -> LioTransitDirection? {
        let combined = "\(nameZH) \(nameEN)"
        let code = extractTransitCode(from: nameEN) ?? extractTransitCode(from: nameZH)
        return resolveDirection(
            text: combined,
            code: code,
            itemDate: stopDate,
            arrivalDay: arrivalDay,
            departureDay: departureDay,
            dayNumber: dayNumber,
            totalDays: totalDays
        )
    }

    private static func resolveDirection(
        text: String,
        code: String?,
        itemDate: LioTripDay?,
        arrivalDay: LioTripDay?,
        departureDay: LioTripDay?,
        dayNumber: Int?,
        totalDays: Int?
    ) -> LioTransitDirection? {
        let lower = text.lowercased()
        let hasExplicitReturn = explicitReturnKeywordsZH.contains(where: text.contains)
            || explicitReturnKeywordsEN.contains(where: lower.contains)
        let hasExplicitInbound = explicitInboundKeywordsZH.contains(where: text.contains)
            || explicitInboundKeywordsEN.contains(where: lower.contains)

        // 1. Unambiguous international/return or inbound keywords win immediately.
        if hasExplicitReturn && !hasExplicitInbound { return .departure }
        if hasExplicitInbound && !hasExplicitReturn { return .arrival }

        // 2. Date position within a multi-day trip (P1-6):
        //    - Strictly between arrivalDay and departureDay -> `.intercity` (protects mid-trip domestic flights
        //      whose descriptions contain generic "depart"/"departure").
        //    - On departureDay -> `.departure` (protects departure-day cross-border HSR like West Kowloon
        //      instead of downgrading it to `.intercity` via `hasRail`).
        //    - On arrivalDay -> `.arrival`.
        if let itemDate {
            if let arrivalDay, let departureDay, departureDay > arrivalDay {
                if itemDate > arrivalDay && itemDate < departureDay { return .intercity }
                if itemDate == departureDay { return .departure }
                if itemDate == arrivalDay { return .arrival }
            } else if let departureDay, itemDate == departureDay, arrivalDay == nil {
                return .departure
            } else if let arrivalDay, itemDate == arrivalDay {
                return .arrival
            }
        }

        // 3. Explicit multi-day index position when dates are absent.
        if let dayNumber, let totalDays, totalDays > 1 {
            if dayNumber > 1 && dayNumber < totalDays { return .intercity }
            if dayNumber == totalDays {
                let hasCrossBorderOrDeparture = crossBorderRailKeywordsZH.contains(where: text.contains)
                    || crossBorderRailKeywordsEN.contains(where: lower.contains)
                    || departureKeywordsZH.contains(where: text.contains)
                    || departureKeywordsEN.contains(where: lower.contains)
                if hasCrossBorderOrDeparture { return .departure }
                return directionFromText(text, code: code) ?? .departure
            }
            if dayNumber == 1 { return .arrival }
        }

        // 4. Undated text & mode heuristics.
        return directionFromText(text, code: code)
    }

    /// Resolves the transit banner for Trips → Now strictly by phase direction.
    /// On `.departureDay`, NEVER borrows `arrivalNumber`; returns `.departurePendingConfirmation`
    /// when no confirmed departure flight/train is recorded.
    static func resolveTodayTransit(
        phase: LioTripPhase,
        today: LioTripDay,
        arrivalDay: LioTripDay?,
        departureDay: LioTripDay?,
        arrivalNumber: String?,
        fixedItems: [LioTripsFixedItemStatus]
    ) -> LioResolvedTripTransit? {
        let activeTransports = fixedItems.filter { $0.kind == "transport" && $0.bookingStatus != .cancelled }
        let normalizedArrivalCode = extractTransitCode(from: arrivalNumber)

        switch phase {
        case .beforeTrip, .arrivalDay:
            if let item = activeTransports.first(where: { item in
                guard direction(of: item, arrivalDay: arrivalDay, departureDay: departureDay) == .arrival else { return false }
                if let itemDate = item.startDate, let arrivalDay, itemDate != arrivalDay { return false }
                return true
            }), let model = transitModel(from: item) {
                return .confirmed(model: model, direction: .arrival)
            }
            if let arrivalNumber,
               let model = transitModel(id: "arrival", description: arrivalNumber) {
                return .confirmed(model: model, direction: .arrival)
            }
            return nil

        case .inChina:
            // On mid-trip days, only show an intercity leg explicitly scheduled for today.
            if let item = activeTransports.first(where: { item in
                let dir = direction(of: item, arrivalDay: arrivalDay, departureDay: departureDay)
                guard dir == .intercity else { return false }
                if let itemDate = item.startDate {
                    return itemDate == today
                }
                return false
            }), let model = transitModel(from: item) {
                return .confirmed(model: model, direction: .intercity)
            }
            return nil

        case .departureDay:
            // Strictly require a departure-bound transport record; NEVER borrow `arrivalNumber`.
            let departureItem = activeTransports.first { item in
                let dir = direction(of: item, arrivalDay: arrivalDay, departureDay: departureDay)
                guard dir == .departure else { return false }
                if let itemDate = item.startDate, let departureDay, itemDate != departureDay {
                    return false
                }
                if let itemCode = extractTransitCode(from: item.description),
                   let normalizedArrivalCode,
                   itemCode == normalizedArrivalCode,
                   item.directionHint != .departure,
                   item.startDate != departureDay {
                    return false
                }
                return true
            }
            if let departureItem, let model = transitModel(from: departureItem) {
                return .confirmed(model: model, direction: .departure)
            }
            return .departurePendingConfirmation

        case .ended:
            return nil
        }
    }

    private static func transitModel(from item: LioTripsFixedItemStatus) -> LioFlightyTransitModel? {
        if let direct = LioFlightyTransitModel.infer(from: item) { return direct }
        guard let code = extractTransitCode(from: item.description) else { return nil }
        return LioFlightyTransitModel.infer(
            id: item.id,
            description: "\(code) \(item.description)",
            bookingStatus: item.bookingStatus
        )
    }

    private static func transitModel(id: String, description: String) -> LioFlightyTransitModel? {
        if let direct = LioFlightyTransitModel.infer(id: id, description: description) { return direct }
        guard let code = extractTransitCode(from: description) else { return nil }
        return LioFlightyTransitModel.infer(id: id, description: "\(code) \(description)")
    }

    /// Resolves direction-safe transit codes for `LioLiveActivitySnapshotBuilder` so `.departureDay`
    /// never borrows the inbound arrival flight number.
    static func resolveLiveActivityNumbers(
        phase: LioTripPhase,
        today: LioTripDay,
        arrivalDay: LioTripDay?,
        departureDay: LioTripDay?,
        arrivalNumber: String?,
        fixedItems: [LioTripsFixedItemStatus]
    ) -> (arrival: String?, intercity: String?, departure: String?) {
        let arrivalResolved = resolveTodayTransit(
            phase: .arrivalDay,
            today: arrivalDay ?? today,
            arrivalDay: arrivalDay,
            departureDay: departureDay,
            arrivalNumber: arrivalNumber,
            fixedItems: fixedItems
        )
        let arrivalCode: String? = if case .confirmed(let model, .arrival)? = arrivalResolved { model.code } else { nil }

        let intercityResolved = resolveTodayTransit(
            phase: .inChina(day: 2),
            today: today,
            arrivalDay: arrivalDay,
            departureDay: departureDay,
            arrivalNumber: arrivalNumber,
            fixedItems: fixedItems
        )
        let intercityCode: String? = if case .confirmed(let model, .intercity)? = intercityResolved { model.code } else { nil }

        let departureResolved = resolveTodayTransit(
            phase: .departureDay(day: 2),
            today: departureDay ?? today,
            arrivalDay: arrivalDay,
            departureDay: departureDay,
            arrivalNumber: arrivalNumber,
            fixedItems: fixedItems
        )
        let departureCode: String? = if case .confirmed(let model, .departure)? = departureResolved { model.code } else { nil }

        return (arrival: arrivalCode, intercity: intercityCode, departure: departureCode)
    }

    /// Resolves the transit fixed item and public code for a single stop card (`LioTripStopPassResolver`).
    /// Matches strictly by code, direction, date, and station; never borrows `arrivalNumber` for
    /// intercity or departure stops.
    static func resolveStopTransit(
        stopOwnCode: String?,
        nameZH: String,
        nameEN: String,
        kind: LioRichItinerary.Kind,
        stopDate: LioTripDay?,
        arrivalDay: LioTripDay?,
        departureDay: LioTripDay?,
        dayNumber: Int?,
        totalDays: Int?,
        fixedItems: [LioTripsFixedItemStatus],
        arrivalNumber: String?
    ) -> (matched: LioTripsFixedItemStatus?, code: String?, direction: LioTransitDirection?, departurePending: Bool) {
        let stopDir = stopDirection(
            nameZH: nameZH,
            nameEN: nameEN,
            stopDate: stopDate,
            arrivalDay: arrivalDay,
            departureDay: departureDay,
            dayNumber: dayNumber,
            totalDays: totalDays
        )
        let activeTransports = fixedItems.filter { $0.kind == "transport" && $0.bookingStatus != .cancelled }

        func isCompatible(_ item: LioTripsFixedItemStatus) -> Bool {
            // 1. Date guard: when both stop and fixed item carry dates, they must match.
            if let stopDate, let itemDate = item.startDate ?? item.endDate, stopDate != itemDate {
                return false
            }
            // 2. Direction guard: incompatible directions never match.
            let itemDir = direction(of: item, arrivalDay: arrivalDay, departureDay: departureDay)
            if let stopDir, let itemDir, stopDir != itemDir {
                return false
            }
            // 3. Departure stop never binds to an unmarked item whose code equals inbound arrivalNumber.
            if stopDir == .departure,
               let arrCode = extractTransitCode(from: arrivalNumber),
               extractTransitCode(from: item.description) == arrCode,
               itemDir != .departure {
                return false
            }
            return true
        }

        func matchesPlace(_ item: LioTripsFixedItemStatus) -> Bool {
            let fields = [item.description, item.startPlace, item.endPlace].compactMap { $0 }
            let cleanZH = nameZH.trimmingCharacters(in: .whitespacesAndNewlines)
            let cleanEN = nameEN.trimmingCharacters(in: .whitespacesAndNewlines)
            return fields.contains { raw in
                let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
                guard !trimmed.isEmpty else { return false }
                if !cleanZH.isEmpty, trimmed.contains(cleanZH) || cleanZH.contains(trimmed) { return true }
                if !cleanEN.isEmpty, trimmed.localizedCaseInsensitiveContains(cleanEN) || cleanEN.localizedCaseInsensitiveContains(trimmed) {
                    return true
                }
                return false
            }
        }

        func citiesConflict(_ item: LioTripsFixedItemStatus) -> Bool {
            let stopCity = LioTripsCityResolver.cityID(from: nameZH) ?? LioTripsCityResolver.cityID(from: nameEN)
            let itemText = [item.description, item.startPlace, item.endPlace].compactMap { $0 }.joined(separator: " ")
            let itemCity = LioTripsCityResolver.cityID(from: itemText)
            if let stopCity, let itemCity, stopCity != itemCity {
                // Only flag conflict when item mentions a single city that doesn't include stopCity.
                return !itemText.contains(stopCity)
                    && !(LioMetroCity.named(stopCity).map { itemText.contains($0.nameZH) || itemText.localizedCaseInsensitiveContains($0.nameEN) } ?? false)
            }
            return false
        }

        let compatibleTransports = activeTransports.filter(isCompatible)
        let matchedTransit: LioTripsFixedItemStatus? = {
            if let ownCode = stopOwnCode {
                if let codeMatch = compatibleTransports.first(where: { extractTransitCode(from: $0.description) == ownCode }) {
                    return codeMatch
                }
                if let placeMatch = compatibleTransports.first(where: { item in
                    guard matchesPlace(item) else { return false }
                    let itemCode = extractTransitCode(from: item.description)
                    return itemCode == nil || itemCode == ownCode
                }) {
                    return placeMatch
                }
                return nil
            }
            if let placeMatch = compatibleTransports.first(where: matchesPlace) {
                return placeMatch
            }
            // Single-transport fallback ONLY when direction, date, and city are compatible.
            if kind == .transport, activeTransports.count == 1, let only = compatibleTransports.first, !citiesConflict(only) {
                // Do not let an arrival flight fall back onto an ambiguous/intercity/departure transport stop.
                let onlyDir = direction(of: only, arrivalDay: arrivalDay, departureDay: departureDay)
                if onlyDir == .arrival && stopDir != .arrival {
                    return nil
                }
                if stopDir == .departure && onlyDir != .departure {
                    return nil
                }
                return only
            }
            return nil
        }()

        // Inbound `arrivalNumber` may ONLY populate a confirmed `.arrival` transport stop with no fixed-item transports.
        let canUseArrivalNumber = kind == .transport && activeTransports.isEmpty && stopDir == .arrival
        let resolvedCode = LioTripPublicShowCardSanitizer.sanitizePublicTransitCode(
            matchedTransit.flatMap { extractTransitCode(from: $0.description) }
                ?? stopOwnCode
                ?? (canUseArrivalNumber ? extractTransitCode(from: arrivalNumber) : nil)
        )
        let departurePending = kind == .transport && stopDir == .departure && resolvedCode == nil
        return (matched: matchedTransit, code: resolvedCode, direction: stopDir, departurePending: departurePending)
    }

    private static func directionFromText(_ text: String, code: String?) -> LioTransitDirection? {
        let lower = text.lowercased()
        let hasExplicitReturn = explicitReturnKeywordsZH.contains(where: text.contains)
            || explicitReturnKeywordsEN.contains(where: lower.contains)
        let hasRail = railKeywordsZH.contains(where: text.contains)
            || railKeywordsEN.contains(where: lower.contains)
        // A domestic train leg ("高铁出发 / Train departure") is intercity unless it explicitly marks return/leaving China.
        if (hasRail || (code.flatMap(LioTravelNumber.init).map { if case .train = $0 { return true }; return false } ?? false)),
           !hasExplicitReturn {
            return .intercity
        }
        let hasDeparture = departureKeywordsZH.contains(where: text.contains)
            || departureKeywordsEN.contains(where: lower.contains)
        let hasArrival = arrivalKeywordsZH.contains(where: text.contains)
            || arrivalKeywordsEN.contains(where: lower.contains)
        if hasDeparture && !hasArrival { return .departure }
        if hasArrival && !hasDeparture { return .arrival }
        let hasRouteArrow = text.contains("→") || text.contains("->")
        let hasIntercity = intercityKeywordsZH.contains(where: text.contains)
            || intercityKeywordsEN.contains(where: lower.contains)
        if hasRouteArrow && hasIntercity {
            return .intercity
        }
        if hasIntercity && !hasArrival && !hasDeparture {
            return .intercity
        }
        return nil
    }
}

enum LioTripTransitSafetyCopy {
    static func directionBadge(_ direction: LioTransitDirection, _ language: LioLanguage) -> String {
        switch direction {
        case .arrival:
            LioTripLocaleCopy.pick(
                language,
                en: "Arrival",
                zh: "来程抵达",
                fr: "Arrivée",
                ja: "往路・到着",
                ru: "Прибытие",
                es: "Llegada",
                ko: "입국편",
                de: "Anreise"
            )
        case .intercity:
            LioTripLocaleCopy.pick(
                language,
                en: "Intercity",
                zh: "城际交通",
                fr: "Interurbain",
                ja: "都市間移動",
                ru: "Межгород",
                es: "Interurbano",
                ko: "도시간 이동",
                de: "Fernverkehr"
            )
        case .departure:
            LioTripLocaleCopy.pick(
                language,
                en: "Departure",
                zh: "离境返程",
                fr: "Départ",
                ja: "復路・出国",
                ru: "Вылет обратно",
                es: "Salida",
                ko: "출국편",
                de: "Rückreise"
            )
        }
    }

    static func departureTransitPendingTitle(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Return flight/train to be confirmed",
            zh: "返程班次待确认",
            fr: "Vol ou train de retour à confirmer",
            ja: "帰国便・列車は未確認",
            ru: "Обратный рейс требует подтверждения",
            es: "Vuelo o tren de regreso por confirmar",
            ko: "귀국편 확인 필요",
            de: "Rückflug/-zug noch offen"
        )
    }

    static func departureTransitPendingDetail(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "No departure flight or train is saved yet. Check your booking confirmation; your arrival flight number is not reused here.",
            zh: "尚未记录离境返程航班或车次。请以购票凭证为准，此处不会借用来程航班号或车次号。",
            fr: "Aucun vol ou train de départ n’est enregistré. Vérifiez votre réservation ; le numéro du trajet aller n’est pas réutilisé ici.",
            ja: "帰国便・列車がまだ登録されていません。予約控えをご確認ください。往路の便名や列車番号は流用しません。",
            ru: "Обратный рейс или поезд ещё не сохранён. Проверьте бронирование; номер рейса прибытия здесь не подставляется.",
            es: "Aún no hay ningún vuelo o tren de salida guardado. Comprueba tu reserva; aquí no se reutiliza el número del viaje de llegada.",
            ko: "출국편 항공편 또는 열차가 아직 저장되지 않았습니다. 예약 확인서를 확인해 주세요. 입국편 번호는 이곳에 재사용하지 않습니다.",
            de: "Noch kein Rückflug oder Rückzug gespeichert. Prüfe deine Buchungsbestätigung; deine Hinflugnummer wird hier nicht übernommen."
        )
    }
}

// MARK: - P06: End Trip Scope, Failure Reasons & Persistent Ended-Journey History

/// Persisted lightweight record of an ended cloud journey so travelers can rediscover
/// read-only past trip snapshots across app restarts (P06). Stored inside the account's
/// `trip-home.json` so `LioTripHomeCleanup` erases it automatically on account cleanup.
struct LioEndedJourneyRecord: Codable, Equatable, Hashable, Identifiable, Sendable {
    static let maximumCount = 20

    let journeyID: String
    let title: String?
    let endedAt: Date

    var id: String { journeyID }

    init(journeyID: String, title: String?, endedAt: Date = .now) {
        self.journeyID = journeyID.trimmingCharacters(in: .whitespacesAndNewlines)
        let cleanTitle = title?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        self.title = cleanTitle.isEmpty ? nil : String(cleanTitle.prefix(120))
        self.endedAt = endedAt
    }
}

enum LioEndedJourneyHistory {
    /// Merges in-memory session-archived IDs with persisted records (newest first, deduplicated),
    /// strictly gated by `!journeyAccessRefused` and `hasJourneyStore` (P2-2 access isolation).
    static func visible(
        persisted: [LioEndedJourneyRecord],
        sessionArchivedIDs: [String],
        journeyAccessRefused: Bool,
        hasJourneyStore: Bool
    ) -> [LioEndedJourneyRecord] {
        guard hasJourneyStore, !journeyAccessRefused else { return [] }
        var seen = Set<String>()
        var result: [LioEndedJourneyRecord] = []
        let persistedByID = Dictionary(persisted.map { ($0.journeyID, $0) }, uniquingKeysWith: { first, _ in first })
        for id in sessionArchivedIDs where !id.isEmpty && seen.insert(id).inserted {
            if let existing = persistedByID[id] {
                result.append(existing)
            } else {
                result.append(LioEndedJourneyRecord(journeyID: id, title: nil, endedAt: .distantPast))
            }
        }
        for record in persisted where !record.journeyID.isEmpty && seen.insert(record.journeyID).inserted {
            result.append(record)
        }
        return Array(result.prefix(LioEndedJourneyRecord.maximumCount))
    }
}

enum LioTripEndScope: Equatable, Sendable {
    /// Clears local dates, city, and checklist progress on this phone without ending the cloud journey.
    case localProgressOnly
    /// Ends the active cloud account journey (moves it to read-only history) and clears local progress.
    case cloudJourneyAndLocal
}

enum LioTripEndCopy {
    static func dialogTitle(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "End this trip?",
            zh: "结束这趟旅行？",
            fr: "Terminer ce voyage ?",
            ja: "この旅行を終了しますか？",
            ru: "Завершить эту поездку?",
            es: "¿Finalizar este viaje?",
            ko: "이 여행을 종료할까요?",
            de: "Diese Reise beenden?"
        )
    }

    static func dialogMessage(hasCloudJourney: Bool, _ language: LioLanguage) -> String {
        if hasCloudJourney {
            return LioTripLocaleCopy.pick(
                language,
                en: "Choose whether to only clear dates, city and ticks on this phone, or to end your cloud trip in this account (moving it to read-only past trips). Saved plans and tool data stay.",
                zh: "请选择：仅清除本机的日期、城市和勾选（云端行程保持进行中），或结束账号云端出行（归档为只读历史行程，重启后仍可回顾）。已保存的行程与各工具数据会保留。",
                fr: "Choisissez de n’effacer que les dates, la ville et les coches sur ce téléphone, ou de terminer le voyage cloud sur ce compte (archivé en lecture seule). Les plans enregistrés et outils restent conservés.",
                ja: "この端末の日程・都市・チェックのみを消去するか、アカウントのクラウド旅行を終了（閲覧専用の履歴へ移動）するか選んでください。保存済みの旅程とツール内のデータは残ります。",
                ru: "Выберите: очистить только даты, город и отметки на этом телефоне или завершить облачную поездку в аккаунте (она станет доступной только для просмотра в истории). Сохранённые планы и данные инструментов останутся.",
                es: "Elige si solo quieres borrar las fechas, la ciudad y las marcas en este teléfono, o finalizar el viaje en la nube de esta cuenta (pasará a historial de solo lectura). Tus planes guardados y herramientas se conservan.",
                ko: "이 기기의 날짜·도시·체크만 지울지, 계정의 클라우드 여행을 종료(읽기 전용 지난 여행으로 보관)할지 선택하세요. 저장된 일정과 도구 데이터는 유지됩니다.",
                de: "Wähle, ob du nur Daten, Stadt und Häkchen auf diesem iPhone löschst oder die Cloud-Reise in diesem Konto beendest (sie wird als schreibgeschützter Rückblick archiviert). Gespeicherte Pläne und Tooldaten bleiben erhalten."
            )
        }
        return LioTripLocaleCopy.pick(
            language,
            en: "This clears the trip’s dates, city and ticks on this phone only. Saved plans and what you keep in the tools stay.",
            zh: "仅清除这趟旅行在本机上的日期、城市和勾选。已保存的行程和各工具里的内容都会保留。",
            fr: "Cela efface uniquement les dates, la ville et les coches sur ce téléphone. Vos plans enregistrés et vos outils restent conservés.",
            ja: "この端末上の日程・都市・チェックのみを消去します。保存済みの旅程とツール内のデータは残ります。",
            ru: "Это очистит только даты, город и отметки на этом телефоне. Сохранённые планы и данные в инструментах останутся.",
            es: "Esto borra solo las fechas, la ciudad y las marcas en este teléfono. Los planes guardados y tus herramientas se conservan.",
            ko: "이 기기의 여행 날짜, 도시, 체크 표시만 지워집니다. 저장된 일정과 도구 안의 내용은 그대로 유지됩니다.",
            de: "Dadurch werden nur Reisedaten, Stadt und Häkchen auf diesem iPhone gelöscht. Gespeicherte Pläne und Inhalte in den Tools bleiben erhalten."
        )
    }

    static func clearLocalOnlyAction(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Clear progress on this phone only",
            zh: "仅清除本机进度",
            fr: "Effacer uniquement sur ce téléphone",
            ja: "この端末の進捗のみ消去",
            ru: "Очистить только на этом телефоне",
            es: "Borrar solo en este teléfono",
            ko: "이 기기 진행 상태만 지우기",
            de: "Nur Fortschritt auf diesem iPhone löschen"
        )
    }

    static func endCloudTripAction(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "End cloud trip (read-only)",
            zh: "结束账号云端出行（只读）",
            fr: "Terminer le voyage cloud (lecture seule)",
            ja: "クラウド旅行を終了（閲覧専用）",
            ru: "Завершить облачную поездку (только просмотр)",
            es: "Finalizar viaje en la nube (solo lectura)",
            ko: "클라우드 여행 종료 (읽기 전용)",
            de: "Cloud-Reise beenden (nur Ansicht)"
        )
    }

    static func cancelAction(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Cancel",
            zh: "取消",
            fr: "Annuler",
            ja: "キャンセル",
            ru: "Отмена",
            es: "Cancelar",
            ko: "취소",
            de: "Abbrechen"
        )
    }

    static func failureTitle(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Couldn’t end cloud trip",
            zh: "未能结束云端出行",
            fr: "Impossible de terminer le voyage cloud",
            ja: "クラウド旅行を終了できませんでした",
            ru: "Не удалось завершить облачную поездку",
            es: "No se pudo finalizar el viaje en la nube",
            ko: "클라우드 여행을 종료하지 못했습니다",
            de: "Cloud-Reise konnte nicht beendet werden"
        )
    }

    static func failureMessage(for outcome: LioJourneyStore.Outcome, _ language: LioLanguage) -> String? {
        switch outcome {
        case .saved, .unknown:
            return nil
        case .notSaved(let result):
            switch result.reason {
            case .busy:
                return LioTripLocaleCopy.pick(
                    language,
                    en: "The server is busy right now. Your trip stays active and nothing was cleared. Try again shortly.",
                    zh: "服务器正忙，你的行程状态已完整保留，未执行清除。请稍后重试。",
                    fr: "Le serveur est occupé. Votre voyage reste actif et rien n’a été effacé. Réessayez bientôt.",
                    ja: "サーバーが混雑しています。旅行はそのまま残っています。しばらくしてから再試行してください。",
                    ru: "Сервер сейчас занят. Ваша поездка осталась активной, ничего не удалено. Попробуйте позже.",
                    es: "El servidor está ocupado ahora. Tu viaje sigue activo y no se borró nada. Inténtalo de nuevo pronto.",
                    ko: "서버가 혼잡합니다. 여행 상태는 그대로 유지되었으며 아무것도 지워지지 않았습니다. 잠시 후 다시 시도해 주세요.",
                    de: "Der Server ist gerade ausgelastet. Deine Reise bleibt aktiv und nichts wurde gelöscht. Versuche es gleich noch einmal."
                )
            default:
                return LioTripLocaleCopy.pick(
                    language,
                    en: "Your cloud trip changed before it could be ended. Your current state was kept — refresh and try again.",
                    zh: "云端行程状态已更新，未能完成结束操作。当前状态已保留，请刷新后再试。",
                    fr: "Votre voyage cloud a changé avant d’être terminé. Votre état actuel est conservé — actualisez et réessayez.",
                    ja: "終了処理の前にクラウド旅行が更新されました。現在の状態は保持されています。更新後に再試行してください。",
                    ru: "Облачная поездка изменилась до завершения. Текущее состояние сохранено — обновите и повторите попытку.",
                    es: "Tu viaje en la nube cambió antes de finalizarlo. Se conservó el estado actual; actualiza e inténtalo otra vez.",
                    ko: "종료하기 전에 클라우드 여행 상태가 변경되었습니다. 현재 상태는 유지되었으니 새로고침 후 다시 시도해 주세요.",
                    de: "Deine Cloud-Reise wurde geändert, bevor sie beendet werden konnte. Der aktuelle Stand blieb erhalten – lade neu und versuche es erneut."
                )
            }
        case .failed(let failure):
            switch failure {
            case .signInRequired, .denied:
                return LioTripLocaleCopy.pick(
                    language,
                    en: "Sign-in verification is required to end your cloud trip. Your current trip state was kept.",
                    zh: "需要重新验证登录状态才能结束云端出行。当前行程状态已保留。",
                    fr: "Une vérification de connexion est requise pour terminer le voyage cloud. Votre état actuel est conservé.",
                    ja: "クラウド旅行を終了するには再ログイン確認が必要です。現在の旅行状態は保持されています。",
                    ru: "Для завершения облачной поездки требуется повторный вход. Текущее состояние поездки сохранено.",
                    es: "Se necesita verificar el inicio de sesión para finalizar el viaje en la nube. Se conservó tu viaje actual.",
                    ko: "클라우드 여행을 종료하려면 다시 로그인해야 합니다. 현재 여행 상태는 유지되었습니다.",
                    de: "Zum Beenden der Cloud-Reise ist eine erneute Anmeldung erforderlich. Dein aktueller Reisestand blieb erhalten."
                )
            case .busy:
                return LioTripLocaleCopy.pick(
                    language,
                    en: "The service is temporarily busy. Your trip stays active and nothing was cleared. Try again in a moment.",
                    zh: "服务暂时繁忙，你的行程状态已保留，未做任何清除。请稍后再试。",
                    fr: "Le service est temporairement occupé. Votre voyage reste actif et rien n’a été effacé. Réessayez dans un instant.",
                    ja: "サービスが一時的に混雑しています。旅行はそのまま残っています。少し待ってから再試行してください。",
                    ru: "Сервис временно занят. Ваша поездка осталась активной, ничего не удалено. Попробуйте чуть позже.",
                    es: "El servicio está ocupado temporalmente. Tu viaje sigue activo y no se borró nada. Inténtalo en un momento.",
                    ko: "서비스가 일시적으로 혼잡합니다. 여행 상태는 그대로 유지되었습니다. 잠시 후 다시 시도해 주세요.",
                    de: "Der Dienst ist vorübergehend ausgelastet. Deine Reise bleibt aktiv und nichts wurde gelöscht. Bitte versuche es gleich erneut."
                )
            default:
                return LioTripLocaleCopy.pick(
                    language,
                    en: "Could not reach the server to end your cloud trip. Your current trip and local progress were kept.",
                    zh: "暂时无法连接服务器结束云端出行。当前云端与本机进度均已保留，未执行清除。",
                    fr: "Impossible de joindre le serveur pour terminer votre voyage cloud. Votre voyage et vos progrès locaux sont conservés.",
                    ja: "サーバーに接続できずクラウド旅行を終了できませんでした。現在の旅行と端末の進捗は保持されています。",
                    ru: "Не удалось связаться с сервером для завершения поездки. Текущая поездка и локальный прогресс сохранены.",
                    es: "No se pudo conectar con el servidor para finalizar tu viaje en la nube. Se conservaron tu viaje y el progreso local.",
                    ko: "서버에 연결하지 못해 클라우드 여행을 종료할 수 없었습니다. 현재 여행과 기기 진행 상태는 그대로 유지되었습니다.",
                    de: "Der Server war zum Beenden der Cloud-Reise nicht erreichbar. Deine Reise und dein lokaler Fortschritt blieben erhalten."
                )
            }
        }
    }

    static func pastTripsListTitle(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Past trips",
            zh: "已结束历史行程",
            fr: "Voyages terminés",
            ja: "終了した旅行",
            ru: "Завершённые поездки",
            es: "Viajes finalizados",
            ko: "종료된 여행 목록",
            de: "Vergangene Reisen"
        )
    }

    static func pastTripsListEntry(count: Int, _ language: LioLanguage) -> String {
        let base = pastTripsListTitle(language)
        guard count > 0 else { return base }
        return "\(base) (\(count))"
    }

    static func pastTripsListEmpty(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Ended cloud trips from this account will appear here for read-only review.",
            zh: "此账号已结束的云端行程会保留在这里，随时可只读回顾。",
            fr: "Les voyages cloud terminés de ce compte apparaîtront ici en lecture seule.",
            ja: "このアカウントで終了したクラウド旅行は、閲覧専用としてここに表示されます。",
            ru: "Завершённые облачные поездки этого аккаунта появятся здесь для просмотра.",
            es: "Los viajes en la nube finalizados de esta cuenta aparecerán aquí en modo solo lectura.",
            ko: "이 계정에서 종료한 클라우드 여행이 읽기 전용으로 이곳에 표시됩니다.",
            de: "Beendete Cloud-Reisen dieses Kontos erscheinen hier zur schreibgeschützten Ansicht."
        )
    }

    static func endedOnLabel(_ date: Date, _ language: LioLanguage) -> String? {
        guard date > Date(timeIntervalSince1970: 1) else { return nil }
        let formatted = LioLocalizedFormat.date(date, dateStyle: .abbreviated, timeStyle: .omitted, language: language)
        return LioTripLocaleCopy.pick(
            language,
            en: "Ended \(formatted)",
            zh: "结束于 \(formatted)",
            fr: "Terminé le \(formatted)",
            ja: "\(formatted) に終了",
            ru: "Завершено \(formatted)",
            es: "Finalizado el \(formatted)",
            ko: "\(formatted) 종료",
            de: "Beendet am \(formatted)"
        )
    }
}
