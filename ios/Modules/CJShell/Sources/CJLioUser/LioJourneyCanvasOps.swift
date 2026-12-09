import CJTripClient
import Foundation

/// #2644 P4-g4 / #2428: the trip canvas while the journey is its source (`G2CJourneyEnabled`). A gesture on the canvas
/// is not kept on this phone: it is one JOURNEY-ops.1 write (contracts/journey/V1.md section 3), worked out from the
/// one point the gesture touched, as it was before and after it on the canvas. The canvas's point ids are the Trip's
/// item ids and the journey's wish ids (`LioJourneyCanvas`), so the operations name what the server has.
///
/// nil: the gesture has no operation (reordering "want to go", which the server keeps in the order added; a time that
/// is not a clock time), or its operation would lose what the canvas does not show (a checked place's map match, a
/// note); the canvas does not take it.
enum LioJourneyCanvasOps {
    /// What the canvas does not show but an operation needs.
    struct Context: Equatable {
        /// The canvas's days are the Trip's days. False with no Trip, or when the display rules left nothing to show
        /// (an empty canvas): a day added there would not be where the traveler sees it.
        var hasDays: Bool
        /// Each item's end time ("HH:MM"): the canvas shows the start only, and a new start keeps the end.
        var ends: [String: String]
        /// The Trip is structured.4: its items carry a kind, a place and a note, which `stops` must then have for any
        /// operation that rewrites an item. False: structured.3 items are text and times only.
        var rich = false
        /// What a structured.4 item or a wish carries besides its name: an operation that rewrites it keeps these.
        var stops: [String: Extras] = [:]
        var wishes: [String: Extras] = [:]

        struct Extras: Equatable {
            var kind: String?
            var note: String?
            /// The place exactly as the server has it (canonical JSON), or nil.
            var place: JourneyV1.Value?
            /// The place claims a map match or a source (`matched`, `source`, `name_en_source`): a new name on it would
            /// not be that place any more.
            var placeIsChecked = false
            /// The item has a tip, which no operation can carry: an operation that rewrites the item would drop it.
            var hasTip = false
        }

        static let unknown = Context(hasDays: true, ends: [:])

        static func of(_ snapshot: JourneyV1.Snapshot?) -> Context {
            var context = Context(hasDays: false, ends: [:])
            for wish in snapshot?.wishes ?? [] {
                let place = wish.placeJSON.flatMap { try? JourneyV1.Value.json($0) }
                if wish.placeJSON != nil, place == nil { continue }        // unreadable: no operation rewrites it
                context.wishes[wish.wishID] = Extras(kind: nil, note: wish.note, place: place,
                                                     placeIsChecked: place.map(claims) ?? false)
            }
            guard let snapshot, let trip = snapshot.trip, LioJourneyPlans.plan(of: snapshot) != nil else { return context }
            context.hasDays = true
            let items: [CalendarStructuredTripDocument.Item]
            switch trip.content {
            case .rich(let document): items = document.items.map(\.calendarItem)
            case .calendar(let document): items = document.items
            case .legacy: items = []
            }
            for item in items {
                if let end = item.value.end.time.lioValue { context.ends[item.value.id] = String(end.prefix(5)) }
            }
            if case .rich(let document) = trip.content {
                context.rich = true
                context.stops = extras(of: document)
            }
            return context
        }

        /// Each item's kind, note and place, read from the document's own bytes (so the place goes back unchanged).
        /// An item that cannot be read is left out: no operation then rewrites it.
        private static func extras(of document: RichStructuredTripDocument) -> [String: Extras] {
            guard case .object(let root)? = try? JourneyV1.Value.json(document.originalUTF8),
                  case .array(let rows)? = root["items"] else { return [:] }
            var result: [String: Extras] = [:]
            for case .object(let row) in rows {
                guard case .string(let id)? = row["id"] else { continue }
                var extras = Extras()
                if case .string(let kind)? = row["kind"] { extras.kind = kind }
                if case .string(let note)? = row["note"] { extras.note = note }
                if let place = row["place"], place != .null {
                    extras.place = place
                    extras.placeIsChecked = claims(place)
                }
                if let tip = row["tip"], tip != .null { extras.hasTip = true }
                result[id] = extras
            }
            return result
        }

        private static func claims(_ place: JourneyV1.Value) -> Bool {
            guard case .object(let fields) = place else { return true }
            if case .string("matched")? = fields["state"] { return true }
            return [fields["source"], fields["name_en_source"]].contains { $0 != nil && $0 != .null }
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
            // The wish keeps the stop's place and note; a place the server will not take refuses the whole write, so
            // the stop is never removed without its wish. A wish has no tip: a stop with one stays.
            let text = point.nameZH.isEmpty ? point.nameEN : point.nameZH
            guard context.rich else { return [.removeItem(id), .wishAdd(text)] }
            guard let extras = context.stops[id], !extras.hasTip else { return nil }
            return [.removeItem(id), .wishAdd(text, place: extras.place, note: extras.note)]
        case (.wish?, .stop(let day, let after, _)?):
            return [.wishToDay(id, day: day, after: after)]
        case (.wish(let old)?, .wish(let new)?):
            guard new.nameZH != old.nameZH || new.nameEN != old.nameEN else { return nil }   // reordered only
            // As for a stop: an unchecked place is the name, so the new wish gets a place of the new name (none sent)
            // and keeps the note; a checked place is not renamed.
            guard let extras = context.wishes[id], !extras.placeIsChecked else { return nil }
            return [.wishRemove(id), .wishAdd(new.nameZH.isEmpty ? new.nameEN : new.nameZH, note: extras.note)]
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
            // Last: a new name is a new item (replace_item), which keeps the time and day it was given above, and the
            // kind and note. Its place is the name: a checked place (a map match) is not renamed, it would lose the
            // match; the traveler removes it and adds the new one. Nor is an item with a tip, which the new one would lose.
            if new.nameZH != old.nameZH || new.nameEN != old.nameEN {
                let text = new.nameZH != old.nameZH ? new.nameZH : new.nameEN
                if context.rich {
                    guard let extras = context.stops[id], !extras.placeIsChecked, !extras.hasTip else { return nil }
                    ops.append(.replaceItem(id, text: text, kind: extras.kind, note: extras.note))
                } else {
                    ops.append(.replaceItem(id, text: text))
                }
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
