import CJMessageHTTP
import CJTripClient
import Foundation

struct LioItinerary: Equatable, Identifiable, Sendable {
    enum CalendarState: Equatable, Sendable {
        case undated, dated(startDate: String)
    }
    struct Point: Equatable, Sendable {
        let latitude: Double
        let longitude: Double
    }

    struct Stop: Equatable, Identifiable, Sendable {
        let id: String
        let name: String
        let time: String?
        let point: Point?
        let taxiDestination: LioTaxiPlace?
        let fixed: Bool?
        let endTime: String?
        let endDate: String?
        let endDayNumber: Int?

        init(id: String, name: String, time: String?, point: Point?, fixed: Bool?,
             endTime: String? = nil, endDate: String? = nil, endDayNumber: Int? = nil,
             taxiDestination: LioTaxiPlace? = nil) {
            self.id = id
            self.name = name
            self.time = time
            self.point = point
            self.taxiDestination = taxiDestination
            self.fixed = fixed
            self.endTime = endTime
            self.endDate = endDate
            self.endDayNumber = endDayNumber
        }

        func endingText(_ language: LioLanguage) -> String {
            let day = endDayNumber.map { language.text("Day \($0)", "第 \($0) 天") }
            return [endDate ?? day, endTime].compactMap { $0 }.joined(separator: " ")
        }
    }

    struct Day: Equatable, Identifiable, Sendable {
        let number: Int
        let stops: [Stop]
        let date: String?
        let datePending: Bool
        var id: Int { number }

        init(number: Int, stops: [Stop], date: String? = nil, datePending: Bool = false) {
            self.number = number
            self.stops = stops
            self.date = date
            self.datePending = datePending
        }

        func title(_ language: LioLanguage, calendar: CalendarState? = nil) -> String {
            if calendar == .undated { return language.text("Day \(number)", "第 \(number) 天") }
            if let date { return date }
            if datePending { return language.text("Date to be decided", "日期待定") }
            return language.text("Day \(number)", "第 \(number) 天")
        }
    }

    let id: String
    let title: String
    let description: String?
    let days: [Day]
    let calendar: CalendarState?

    /// Titles, descriptions and stop names go through `LioTripDisplayText` (#2297, #2831 review): a refused title is
    /// replaced, a refused description is left out, a stop whose name is refused is not listed.
    init(id: String, title: String, description: String?, days: [Day], calendar: CalendarState? = nil) {
        self.id = id
        self.title = LioTripDisplayText.title(title)
        self.description = description.flatMap { LioTripDisplayText.permits($0) ? $0 : nil }
        self.days = days.map { day in
            day.stops.allSatisfy({ LioTripDisplayText.permits($0.name) }) ? day
                : Day(number: day.number, stops: day.stops.filter { LioTripDisplayText.permits($0.name) },
                      date: day.date, datePending: day.datePending)
        }
        self.calendar = calendar
    }

    func planningIntroduction(_ language: LioLanguage) -> String? {
        if let description { return description }
        guard !days.isEmpty else { return nil }
        let count = days.count
        let dated = days.filter { $0.date != nil }.count
        if dated == count {
            return language.text("I planned a \(count)-day trip around the dates below.", "我按下面的日期安排了 \(count) 天行程。")
        }
        if dated == 0 {
            return language.text("I planned a \(count)-day trip with the dates left open.", "我先安排了 \(count) 天行程，日期可以之后再定。")
        }
        return language.text("I planned a \(count)-day trip and left some dates open.", "我安排了 \(count) 天行程，有些日期可以之后再定。")
    }
}

extension LioItinerary.Point {
    init(marker: PlaceCoordinateV1) {
        self.init(latitude: NSDecimalNumber(decimal: marker.latitude.value).doubleValue,
                  longitude: NSDecimalNumber(decimal: marker.longitude.value).doubleValue)
    }
}

extension LioItinerary {
    /// The caller supplies a validated summary; this projection is display data, not a saved-source permit.
    init(_ card: LioCalendarTripCard) {
        let calendar: CalendarState?
        switch card.calendar {
        case .undated: calendar = .undated
        case .dated(let date): calendar = .dated(startDate: date)
        case nil: calendar = nil
        }
        self.init(id: card.id, title: card.title, description: nil,
                  days: card.days.enumerated().map { position, day in
            Day(number: day.index.map(Int.init) ?? position + 1,
                stops: day.items.map { item in
                    Stop(id: item.id, name: item.label, time: item.startTime, point: nil,
                         fixed: item.fixed, endTime: item.endTime)
                }, date: day.date, datePending: calendar == nil && day.date == nil)
        }, calendar: calendar)
    }
}

extension LioItinerary {
    init(_ saved: LioTimelineWire.SavedTrip) {
        if let summary = saved.calendarSummary {
            self.init(summary)
            return
        }
        self.init(id: saved.id, title: saved.title, description: nil,
                  days: saved.days.enumerated().map { index, day in
            Day(number: index + 1, stops: day.items.map { item in
                Stop(id: item.id, name: item.label, time: item.startTime,
                     point: nil, fixed: item.fixed, endTime: item.endTime)
            }, date: day.date, datePending: day.date == nil)
        })
    }
}


public struct LioTripLibrary {
    struct Entry: Sendable {
        let tripID: String
        let title: String
        let calendar: LioItinerary.CalendarState?
        let dayCount: Int?
        /// The trip's version in this listing (#2297), so a reader can tell a changed trip from one it already has.
        var version: Int? = nil
        /// #1723: retained from the protected listing for display-only detail reconciliation.
        var contentSHA256: String? = nil
    }
    enum Record: Sendable {
        case legacy(StructuredTripRecord), calendar(CalendarStructuredTripRecord)
        var title: String {
            switch self { case .legacy(let value): value.document.title; case .calendar(let value): value.content.title }
        }
    }
    let list: @MainActor () async throws -> [Entry]
    let detail: @MainActor (String) async throws -> Record?

    init(entries: @escaping @MainActor () async throws -> [Entry],
         record: @escaping @MainActor (String) async throws -> Record?) {
        list = entries
        detail = Self.readOnce(record)
    }

    public init(list: @escaping @MainActor () async throws -> [StructuredTripSummary],
                detail: @escaping @MainActor (String) async throws -> StructuredTripRecord?) {
        self.list = {
            try await list().map {
                Entry(tripID: $0.tripID, title: $0.title, calendar: nil, dayCount: nil,
                      version: $0.version, contentSHA256: $0.contentSHA256)
            }
        }
        self.detail = Self.readOnce { try await detail($0).map(Record.legacy) }
    }

    public init(calendarList: @escaping @MainActor () async throws -> [CalendarStructuredTripSummary],
                calendarDetail: @escaping @MainActor (String) async throws -> CalendarStructuredTripRecord?) {
        list = {
            try await calendarList().map {
                let calendar: LioItinerary.CalendarState?
                switch $0.calendar {
                case .undated: calendar = .undated
                case .dated(let date): calendar = .dated(startDate: date)
                case nil: calendar = nil
                }
                return Entry(tripID: $0.tripID, title: $0.title, calendar: calendar, dayCount: $0.dayCount,
                             version: $0.version, contentSHA256: $0.contentSHA256)
            }
        }
        detail = Self.readOnce { try await calendarDetail($0).map(Record.calendar) }
    }

    /// #2468: one read per trip at a time. On iOS 27 opening a trip from Chat a second time builds the trip page twice,
    /// and each copy asked the server for the same trip. A read that is already under way is shared; once it ends, the
    /// next read goes to the server again, so nothing is cached.
    private static func readOnce(_ read: @escaping @MainActor (String) async throws -> Record?)
        -> @MainActor (String) async throws -> Record? {
        let reads = SharedReads()
        return { tripID in try await reads.value(for: tripID, read) }
    }

    @MainActor private final class SharedReads {
        private var running: [String: (id: UUID, task: Task<Record?, any Error>, waiting: Int)] = [:]

        func value(for tripID: String, _ read: @escaping @MainActor (String) async throws -> Record?) async throws -> Record? {
            let id: UUID, task: Task<Record?, any Error>
            if let shared = running[tripID] {
                (id, task) = (shared.id, shared.task)
                running[tripID]?.waiting += 1
            } else {
                id = UUID()
                task = Task { [weak self] in
                    defer { if self?.running[tripID]?.id == id { self?.running[tripID] = nil } }
                    return try await read(tripID)
                }
                running[tripID] = (id, task, 1)
            }
            // A page that goes away stops waiting; the read itself stops only when nobody waits for it any more.
            return try await withTaskCancellationHandler {
                try await task.value
            } onCancel: {
                Task { @MainActor [weak self] in self?.leave(tripID, id) }
            }
        }

        private func leave(_ tripID: String, _ id: UUID) {
            guard let shared = running[tripID], shared.id == id else { return }
            if shared.waiting <= 1 {
                shared.task.cancel()
                running[tripID] = nil
            } else {
                running[tripID]?.waiting -= 1
            }
        }
    }
}

extension LioItinerary {
    init(_ saved: StructuredTripRecord, places: [TripPlaceProjection] = []) {
        self.init(id: saved.tripID, document: saved.document, places: places)
    }

    private init(id: String, document: StructuredTripDocument, places: [TripPlaceProjection]) {
        var stopsByDate: [String?: [Stop]] = [:]
        for item in document.items {
            let startDate = item.start.date.lioValue
            let endDate = item.end.date.lioValue
            let place = places.first { item.sourceReferences.contains($0.id) }
            let point = place?.markerCoordinate.map(Point.init(marker:))
            stopsByDate[startDate, default: []].append(
                Stop(id: item.id, name: item.text, time: item.start.time.lioValue,
                     point: point, fixed: item.fixed.lioValue, endTime: item.end.time.lioValue,
                     endDate: endDate == startDate ? nil : endDate,
                     taxiDestination: place.flatMap(LioTaxiPlace.init(tripPlace:)))
            )
        }
        var dates: [String?] = stopsByDate.keys.compactMap { $0 }.sorted().map(Optional.some)
        if stopsByDate.keys.contains(nil) { dates.append(nil) }
        self.init(id: id, title: document.title, description: nil,
                  days: dates.enumerated().map { index, date in
            Day(number: index + 1, stops: stopsByDate[date, default: []], date: date, datePending: date == nil)
        })
    }

    init(_ saved: CalendarStructuredTripRecord, places: [TripPlaceProjection] = []) {
        switch saved.content {
        case .legacy(let document): self.init(id: saved.tripID, document: document, places: places)
        case .calendar(let document):
            let calendar: CalendarState
            switch document.calendar {
            case .undated: calendar = .undated
            case .dated(let date): calendar = .dated(startDate: date)
            }
            self.init(id: saved.tripID, title: document.title, description: nil,
                      days: document.days.map { day in
                Day(number: day.index, stops: document.items.filter { $0.startDayIndex == day.index }.map { entry in
                    let item = entry.value
                    let place = places.first { item.sourceReferences.contains($0.id) }
                    let point = place?.markerCoordinate.map(Point.init(marker:))
                    let endingDate = document.days[entry.endDayIndex - 1].date
                    return Stop(id: item.id, name: item.text, time: item.start.time.lioValue, point: point,
                                fixed: item.fixed.lioValue, endTime: item.end.time.lioValue,
                                endDate: endingDate == day.date ? nil : endingDate,
                                endDayNumber: calendar == .undated && entry.endDayIndex != day.index ? entry.endDayIndex : nil,
                                taxiDestination: place.flatMap(LioTaxiPlace.init(tripPlace:)))
                }, date: day.date)
            }, calendar: calendar)
        }
    }
}

extension TripObservation {
    var lioValue: Value? {
        if case .known(let value) = self { return value }
        return nil
    }
}
