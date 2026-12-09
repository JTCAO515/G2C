import CJTripClient
import Foundation

/// #2644 P4-g4 / #2839 (U-4): one change Lio proposed to the trip, as the change card shows it and the traveler accepts
/// it or not. It is one operation of a proposal (`op`, what `LioJourneyStore.accept` takes), read from the server's
/// per-operation diff (contracts/journey/V1.md sections 2 and 5); nothing here is worked out on the phone.
///
/// The flow, all through `LioJourneyStore`:
/// 1. the traveler picks changes; `closure` adds the ones they depend on;
/// 2. `confirmation(proposalRef:opIDs:)` answers the diff on the *current* trip: show `changes(proposalRef:diff:)` of
///    it again before accepting (section 4.2), it may differ from the proposal's;
/// 3. `accept(proposalRef:opIDs:confirmation:actionID:)`; on `notSaved/stale` take a new confirmation and show again.
///    Keep the same `actionID` for every retry until the outcome is known (no second change on a weak network);
/// 4. "Not this one" for the whole proposal is `decline` (the contract has no per-operation decline; operations not
///    accepted end with the proposal);
/// 5. undoing an accepted change is `undo()`: the whole accepted version back, exactly, while it is the latest version
///    (else `undo_unavailable`). There is no per-change undo: a diff has no place, kind, note or position, so a reverse
///    operation would lose them.
struct LioTripChange: Identifiable, Equatable, Sendable {
    enum Kind: Equatable, Sendable {
        case moveItem, removeItem, addItem, replaceItem, setTime, reorderDay, addDay, removeDay, setDates, renameTrip
        case wishAdd, wishRemove, wishToDay
        /// A travel fact (arrival, departure, party size, pace, a fixed item); `Entry.item` is the field.
        case fact
        /// A kind this build does not know: shown as a change without details ("其他修改"). The text is the server's
        /// wire name, never shown.
        case other(String)

        init(_ wire: String) {
            switch wire {
            case "move_item": self = .moveItem
            case "remove_item": self = .removeItem
            case "add_item": self = .addItem
            case "replace_item": self = .replaceItem
            case "set_time": self = .setTime
            case "reorder_day": self = .reorderDay
            case "add_day": self = .addDay
            case "remove_day": self = .removeDay
            case "set_dates": self = .setDates
            case "rename_trip": self = .renameTrip
            case "wish_add": self = .wishAdd
            case "wish_remove": self = .wishRemove
            case "wish_to_day": self = .wishToDay
            case "set_fact", "fixed_item_upsert", "fixed_item_remove": self = .fact
            default: self = .other(wire)
            }
        }

        var touchesStops: Bool {
            switch self {
            case .moveItem, .removeItem, .addItem, .replaceItem, .setTime, .reorderDay, .wishToDay: true
            default: false
            }
        }
    }

    /// A stop (or a wish) before or after the change. `time` is "HH:MM-HH:MM", "HH:MM" or nil. The name is the place's
    /// Chinese and English names, or the stop's text as `nameZH` alone (`nameEN` nil) when it has no two names. A name
    /// the display rules refuse (`LioTripDisplayText`) is nil in both.
    struct Stop: Equatable, Sendable {
        let day: Int?
        let time: String?
        let nameZH: String?
        let nameEN: String?

        init(day: Int?, time: String?, nameZH: String?, nameEN: String? = nil) {
            self.day = day
            self.time = time
            self.nameZH = nameZH
            self.nameEN = nameEN
        }
    }

    /// The travel fact a `.fact` entry changes (its `item`), as the change card names it.
    enum Fact: Equatable, Sendable {
        case arrival, departure, partySize, pace
        /// The stays and intercity journeys the traveler fixed (NEEDS `fixed_items`); the entry's `item` is that one.
        case fixedItem
        case other(String)

        init(kind wire: String, item: String?) {
            if wire != "set_fact" { self = .fixedItem; return }
            switch item {
            case "arrival": self = .arrival
            case "departure": self = .departure
            case "party_size": self = .partySize
            case "pace": self = .pace
            default: self = .other(item ?? "")
            }
        }

        /// "出行信息：<this>" on the card.
        func label(_ language: LioLanguage) -> String {
            switch self {
            case .arrival: language.text("Arrival", "抵达")
            case .departure: language.text("Departure", "离开")
            case .partySize: language.text("Number of travelers", "人数")
            case .pace: language.text("Pace", "节奏")
            case .fixedItem: language.text("Stays and intercity travel", "住宿和城际交通")
            case .other: language.text("Trip details", "出行信息")
            }
        }
    }

    struct Entry: Equatable, Sendable {
        let kind: Kind
        /// The stop it touches (after the change); a wish's id for the wish kinds; the field for a fact.
        let item: String?
        /// `replaceItem`: the stop the new one replaces.
        let replaced: String?
        /// `addDay` / `removeDay`: that day.
        let day: Int?
        /// nil: there was nothing before (an addition).
        let before: Stop?
        /// nil: nothing after (a removal).
        let after: Stop?
        /// `.fact`: which one.
        let fact: Fact?
        /// `setDates` / `renameTrip`: the start date or title, before and after.
        let beforeText: String?
        let afterText: String?
        let timeCleared: Bool
        /// It changes a stop the traveler placed themselves (mark `user`).
        let touchesTravelersStop: Bool
        /// It puts back a place the traveler removed (mark `tombstone`).
        let restoresRemovedPlace: Bool
    }

    let proposalRef: String
    /// The operation's index in the proposal: what accepting it sends.
    let op: Int
    /// Usually one; some operations (a wish put on a day) change more than one thing.
    let entries: [Entry]
    /// Accepting this one needs these accepted too.
    let dependsOn: [Int]

    var id: String { "\(proposalRef)#\(op)" }

    /// The stops to mark on the day list, the map and Today: every stop it adds, moves, retimes or replaces (the new
    /// one and the one replaced), and what a wish placed on a day becomes.
    var touchedStops: Set<String> {
        var ids = Set<String>()
        for entry in entries where entry.kind.touchesStops {
            if let item = entry.item { ids.insert(item) }
            if let replaced = entry.replaced { ids.insert(replaced) }
        }
        return ids
    }

    // MARK: - Making them

    /// The changes of a pending proposal (`LioJourneyStore.snapshot?.proposals`), in the proposal's order.
    static func changes(of proposal: JourneyV1.Proposal) -> [LioTripChange] {
        proposal.ops.map { op in
            LioTripChange(proposalRef: proposal.proposalRef, op: op.op, entries: op.diff.map(Entry.init), dependsOn: op.dependsOn)
        }
    }

    /// The changes as a confirmation re-applied them on the current trip (section 4.2): this is what to show before
    /// accepting. Operations keep the dependencies `proposal` gave them.
    static func changes(proposalRef: String, diff: [JourneyV1.DiffEntry],
                        proposal: JourneyV1.Proposal? = nil) -> [LioTripChange] {
        let needs = Dictionary(proposal?.ops.map { ($0.op, $0.dependsOn) } ?? [], uniquingKeysWith: { first, _ in first })
        var order: [Int] = []
        var grouped: [Int: [Entry]] = [:]
        for entry in diff {
            if grouped[entry.op] == nil { order.append(entry.op) }
            grouped[entry.op, default: []].append(Entry(entry))
        }
        return order.map { LioTripChange(proposalRef: proposalRef, op: $0, entries: grouped[$0] ?? [], dependsOn: needs[$0] ?? []) }
    }

    /// `chosen` with every operation it depends on, directly or not: what to accept.
    static func closure(_ chosen: Set<Int>, in changes: [LioTripChange]) -> Set<Int> {
        let needs = Dictionary(changes.map { ($0.op, $0.dependsOn) }, uniquingKeysWith: { first, _ in first })
        var result = chosen
        var queue = Array(chosen)
        while let next = queue.popLast() {
            for op in needs[next] ?? [] where result.insert(op).inserted { queue.append(op) }
        }
        return result
    }
}

extension LioTripChange.Entry {
    init(_ wire: JourneyV1.DiffEntry) {
        let parsed = LioTripChange.Kind(wire.kind)
        kind = parsed
        item = wire.item
        replaced = wire.replaced
        day = wire.day
        timeCleared = wire.timeCleared
        touchesTravelersStop = wire.marks.contains("user")
        restoresRemovedPlace = wire.marks.contains("tombstone")
        fact = parsed == .fact ? LioTripChange.Fact(kind: wire.kind, item: wire.item) : nil
        switch parsed {
        case .setDates, .renameTrip:
            before = nil; after = nil
            beforeText = Self.text(wire.beforeJSON)
            afterText = Self.text(wire.afterJSON)
        case .fact, .other:
            before = nil; after = nil; beforeText = nil; afterText = nil
        default:
            before = Self.stop(wire.beforeJSON)
            after = Self.stop(wire.afterJSON)
            beforeText = nil; afterText = nil
        }
    }

    private static func object(_ data: Data?) -> Any? {
        data.flatMap { try? JSONSerialization.jsonObject(with: $0, options: [.fragmentsAllowed]) }
    }

    private static func shown(_ value: Any?) -> String? {
        guard let text = value as? String, LioTripDisplayText.permits(text) else { return nil }
        return text
    }

    /// `{day, time, name}` for a stop; `{wish, text, day}` for a wish. The server's `name` is "中文 / English" for a
    /// place; `name_zh` / `name_en`, when a server sends them, are taken as they are.
    private static func stop(_ data: Data?) -> LioTripChange.Stop? {
        guard let row = object(data) as? [String: Any] else { return nil }
        let day = (row["day"] as? NSNumber).map(\.intValue)
        let time = row["time"] as? String
        let names = names(row)
        // One refused name hides both: the card never shows half of a refused place.
        guard let zh = names.zh, LioTripDisplayText.permits(zh), names.en.map(LioTripDisplayText.permits) ?? true else {
            return LioTripChange.Stop(day: day, time: time, nameZH: nil, nameEN: nil)
        }
        return LioTripChange.Stop(day: day, time: time, nameZH: zh, nameEN: names.en)
    }

    /// Split only where it is certain: exactly one " / " with text on both sides. Anything else (a stop's own text, a
    /// name that has " / " in it) is the Chinese line alone.
    static func names(_ row: [String: Any]) -> (zh: String?, en: String?) {
        if let zh = row["name_zh"] as? String { return (zh, row["name_en"] as? String) }
        guard let name = (row["name"] ?? row["text"]) as? String else { return (nil, nil) }
        let parts = name.components(separatedBy: " / ")
        if parts.count == 2, !parts[0].isEmpty, !parts[1].isEmpty { return (parts[0], parts[1]) }
        return (name, nil)
    }

    private static func text(_ data: Data?) -> String? { shown(object(data)) }
}
