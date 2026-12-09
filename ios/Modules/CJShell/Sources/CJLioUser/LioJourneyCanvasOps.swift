import CJTripClient
import Foundation

/// #2644 P4-g4 / #2428: the trip canvas while the journey is its source (`G2CJourneyEnabled`). A gesture on the canvas
/// is not kept on this phone: it is one JOURNEY-ops.1 write (contracts/journey/V1.md section 3), worked out from the
/// one point the gesture touched, as it was before and after it on the canvas. The canvas's point ids are the Trip's
/// item ids and the journey's wish ids (`LioJourneyCanvas`), so the operations name what the server has.
///
/// nil: the gesture has no operation (reordering "want to go", which the server keeps in the order added; a time that
/// is not a clock time); the canvas does not take it.
enum LioJourneyCanvasOps {
    /// What the canvas does not show but an operation needs.
    struct Context: Equatable {
        /// The canvas's days are the Trip's days. False with no Trip, or when the display rules left nothing to show
        /// (an empty canvas): a day added there would not be where the traveler sees it.
        var hasDays: Bool
        /// Each item's end time ("HH:MM"): the canvas shows the start only, and a new start keeps the end.
        var ends: [String: String]

        static let unknown = Context(hasDays: true, ends: [:])

        static func of(_ snapshot: JourneyV1.Snapshot?) -> Context {
            guard let snapshot, let trip = snapshot.trip, LioJourneyPlans.plan(of: snapshot) != nil else {
                return Context(hasDays: false, ends: [:])
            }
            let items: [CalendarStructuredTripDocument.Item]
            switch trip.content {
            case .rich(let document): items = document.items.map(\.calendarItem)
            case .calendar(let document): items = document.items
            case .legacy: items = []
            }
            var ends: [String: String] = [:]
            for item in items {
                if let end = item.value.end.time.lioValue { ends[item.value.id] = String(end.prefix(5)) }
            }
            return Context(hasDays: true, ends: ends)
        }
    }

    static func ops(point id: String?, before: LioTripCanvas, after: LioTripCanvas,
                    context: Context = .unknown) -> [JourneyV1.Op]? {
        if after.days.count == before.days.count + 1, id == nil {
            guard context.hasDays else { return nil }
            return [.addDay(after: before.days.count)]
        }
        guard let id else { return nil }
        let was = place(id, in: before)
        let now = place(id, in: after)
        switch (was, now) {
        case (nil, .wish(let point)?):
            return [.wishAdd(point.nameZH.isEmpty ? point.nameEN : point.nameZH)]
        case (.wish?, nil):
            return [.wishRemove(id)]
        case (.stop?, nil):
            return [.removeItem(id)]
        case (.stop?, .wish(let point)?):
            return [.removeItem(id), .wishAdd(point.nameZH.isEmpty ? point.nameEN : point.nameZH)]
        case (.wish?, .stop(let day, let after, _)?):
            return [.wishToDay(id, day: day, after: after)]
        case (.wish(let old)?, .wish(let new)?):
            guard new.nameZH != old.nameZH || new.nameEN != old.nameEN else { return nil }   // reordered only
            return [.wishRemove(id), .wishAdd(new.nameZH.isEmpty ? new.nameEN : new.nameZH)]
        case (.stop(let oldDay, let oldAfter, let old)?, .stop(let day, let after, let new)?):
            var ops: [JourneyV1.Op] = []
            if day != oldDay || after != oldAfter { ops.append(.moveItem(id, toDay: day, after: after)) }
            if new.time != old.time {
                guard let time = clock(new.time) else { return nil }
                // A start alone keeps the end it had, while that end still follows it.
                var end = time.end
                if end == nil, let start = time.start, let kept = context.ends[id], kept > start { end = kept }
                ops.append(.setTime(id, start: time.start, end: end))
            }
            // Last: a new name is a new item (replace_item), which keeps the time and day it was given above.
            if new.nameZH != old.nameZH || new.nameEN != old.nameEN {
                ops.append(.replaceItem(id, text: new.nameZH != old.nameZH ? new.nameZH : new.nameEN))
            }
            return ops.isEmpty ? nil : ops
        case (nil, .stop?), (nil, nil):
            return nil
        }
    }

    private enum Place {
        /// On day `day` (from 1), after the point `after` (nil: first of the day).
        case stop(day: Int, after: String?, LioTripCanvas.Point)
        case wish(LioTripCanvas.Point)
    }

    private static func place(_ id: String, in canvas: LioTripCanvas) -> Place? {
        for (number, day) in canvas.days.enumerated() {
            if let index = day.points.firstIndex(where: { $0.id == id }) {
                return .stop(day: number + 1, after: index == 0 ? nil : day.points[index - 1].id, day.points[index])
            }
        }
        return canvas.wishlist.first { $0.id == id }.map(Place.wish)
    }

    /// "HH:MM" or "HH:MM-HH:MM" (an en dash or "~" too); nil time clears it. Anything else is not a clock time.
    static func clock(_ time: String?) -> (start: String?, end: String?)? {
        guard let time else { return (nil, nil) }
        let parts = time.replacingOccurrences(of: "–", with: "-").replacingOccurrences(of: "~", with: "-")
            .split(separator: "-", omittingEmptySubsequences: false).map { $0.trimmingCharacters(in: .whitespaces) }
        guard (1...2).contains(parts.count), parts.allSatisfy(isClock) else { return nil }
        return (parts[0], parts.count == 2 ? parts[1] : nil)
    }

    private static func isClock(_ text: String) -> Bool {
        let pieces = text.split(separator: ":")
        guard pieces.count == 2, pieces.allSatisfy({ $0.count == 2 && $0.allSatisfy(\.isASCII) && $0.allSatisfy(\.isNumber) }),
              let hour = Int(pieces[0]), let minute = Int(pieces[1]) else { return false }
        return hour < 24 && minute < 60
    }
}

extension LioTripCanvas {
    /// #2644 P4-g4: the canvas of the journey: its Trip (as the trip home lists it, `LioJourneyPlans`) and its wishes as
    /// "want to go". Point ids are the Trip's item ids and the wish ids; who placed a point is the server's record
    /// (`origins`: Lio's or the traveler's). Nothing here is written to the phone. A journey with no Trip yet is an
    /// empty canvas with its wishes; a wish whose text the display rules refuse is not shown.
    init(journey snapshot: JourneyV1.Snapshot) {
        if let plan = LioJourneyPlans.plan(of: snapshot), let trip = snapshot.trip {
            self.init(plan: plan)
            for s in segments.indices {
                for d in segments[s].days.indices {
                    for p in segments[s].days[d].points.indices {
                        let id = segments[s].days[d].points[p].id
                        segments[s].days[d].points[p].origin = trip.origin(of: id) == .lio ? .lio : .user
                    }
                }
            }
        } else {
            self.init(emptyTripID: snapshot.trip?.tripID ?? Self.journeyID)
        }
        wishlist = snapshot.wishes.prefix(Self.maximumWishlist).compactMap { wish in
            guard LioTripDisplayText.permits(wish.text) else { return nil }
            let name = String(wish.text.prefix(Self.maximumNameLength))
            return Point(id: wish.wishID, placeID: nil, nameZH: name, nameEN: name, address: nil, coordinate: nil,
                         time: nil, kind: .unspecified, origin: wish.origin == .lio ? .lio : .user)
        }
    }

    /// The canvas of a journey that has no Trip yet.
    static let journeyID = "journey"
}

#if canImport(SwiftUI)
import SwiftUI

extension EnvironmentValues {
    /// #2644 P4-g4: the account's journey while `G2CJourneyEnabled` is on (set by `LioHome`); nil otherwise. The trip
    /// canvas of the journey's Trip writes through it instead of keeping changes on the phone.
    @Entry var lioJourneyStore: LioJourneyStore? = nil
}
#endif
