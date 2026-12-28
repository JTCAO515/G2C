import Foundation
import Observation
import SwiftUI

/// The hotel the traveller is staying at (#1573): one tap to take a taxi back or show the driver.
/// Set by hand, saved from a hotel search result, or picked from the trip's places. Kept on this device only.
struct LioStayHotel: Codable, Equatable, Sendable {
    enum Source: String, Codable, Sendable {
        case manual, hotelSearch, trip
    }

    /// Explicit trip/city/stay-window ownership metadata (P02).
    /// Absent in older v1 files (decoded cleanly via `decodeIfPresent`).
    struct StayBinding: Codable, Equatable, Sendable {
        let journeyID: String?
        let cityKey: String?
        let checkIn: LioTripDay?
        let checkOut: LioTripDay?

        init(journeyID: String? = nil, cityKey: String? = nil, checkIn: LioTripDay? = nil, checkOut: LioTripDay? = nil) {
            let cleanJourney = journeyID?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            self.journeyID = cleanJourney.isEmpty || cleanJourney.utf8.count > 256 ? nil : cleanJourney
            let cleanCity = cityKey?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            if cleanCity.isEmpty || cleanCity.utf8.count > 64 {
                self.cityKey = nil
            } else {
                self.cityKey = LioTripsCityResolver.cityID(from: cleanCity) ?? cleanCity.lowercased()
            }
            if let checkIn, let checkOut, checkOut < checkIn {
                self.checkIn = checkIn
                self.checkOut = checkIn
            } else {
                self.checkIn = checkIn
                self.checkOut = checkOut
            }
        }
    }

    static let maximumRoomNumberLength = 12
    static let maximumPhoneLength = 24

    let place: LioTaxiPlace
    let roomNumber: String?
    /// #2854: the hotel's phone, typed by the traveller and kept on this device only, so it can be called offline.
    let phone: String?
    /// Optional stable place-library identifier (`place_id`) linking Itinerary, Today, Ride, and Me show cards.
    /// Absent in older v1 files, decoded cleanly via `decodeIfPresent`.
    let placeID: String?
    /// Explicit `(journeyID, cityKey, checkIn..checkOut)` binding preventing cross-city / cross-trip bleed (P02).
    let stayBinding: StayBinding?
    let source: Source

    init(place: LioTaxiPlace, roomNumber: String?, phone: String? = nil, placeID: String? = nil,
         stayBinding: StayBinding? = nil, source: Source) {
        self.place = place
        let room = roomNumber?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        self.roomNumber = room.isEmpty ? nil : String(room.prefix(Self.maximumRoomNumberLength))
        self.phone = Self.cleanPhone(phone)
        let cleanedPlaceID = placeID?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        self.placeID = cleanedPlaceID.isEmpty || cleanedPlaceID.utf8.count > 128 ? nil : cleanedPlaceID
        self.stayBinding = stayBinding
        self.source = source
    }

    private enum CodingKeys: String, CodingKey { case place, roomNumber, phone, placeID, stayBinding, source }

    /// A file written by hand or by an older build goes through the same cleaning as a new hotel.
    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.init(place: try container.decode(LioTaxiPlace.self, forKey: .place),
                  roomNumber: try container.decodeIfPresent(String.self, forKey: .roomNumber),
                  phone: try container.decodeIfPresent(String.self, forKey: .phone),
                  placeID: try container.decodeIfPresent(String.self, forKey: .placeID),
                  stayBinding: try container.decodeIfPresent(StayBinding.self, forKey: .stayBinding),
                  source: try container.decode(Source.self, forKey: .source))
    }

    /// Digits with the usual phone punctuation; anything else is dropped. Fewer than three digits is no phone.
    static func cleanPhone(_ value: String?) -> String? {
        let allowed = Set("0123456789+-() ")
        let kept = String((value ?? "").filter { allowed.contains($0) }.prefix(maximumPhoneLength))
            .trimmingCharacters(in: .whitespaces)
        return kept.filter(\.isNumber).count >= 3 ? kept : nil
    }

    /// The number to dial: digits, with a leading + kept.
    var dialURL: URL? {
        guard let phone else { return nil }
        let digits = phone.filter(\.isNumber)
        return URL(string: "tel:" + (phone.hasPrefix("+") ? "+" : "") + digits)
    }

    /// Canonical city key for this stay hotel: explicit binding city first, else administrative address prefix,
    /// then name fallback (preventing road-name hijacking such as "广州市越秀区北京路88号" -> guangzhou).
    var resolvedCityKey: String? {
        if let bound = stayBinding?.cityKey, !bound.isEmpty { return bound }
        return LioTripsCityResolver.cityID(fromAddress: place.addressZH)
            ?? LioTripsCityResolver.cityID(fromAddress: place.addressEN)
            ?? LioTripsCityResolver.cityID(from: place.nameZH)
            ?? LioTripsCityResolver.cityID(from: place.nameEN)
    }

    /// The same hotel with another room or phone; place, placeID, stayBinding and source stay.
    func with(roomNumber: String?, phone: String?) -> LioStayHotel {
        LioStayHotel(place: place, roomNumber: roomNumber, phone: phone, placeID: placeID,
                     stayBinding: stayBinding, source: source)
    }

    /// The same hotel with a stable library `place_id`.
    func with(placeID: String?) -> LioStayHotel {
        LioStayHotel(place: place, roomNumber: roomNumber, phone: phone, placeID: placeID,
                     stayBinding: stayBinding, source: source)
    }

    /// The same hotel bound explicitly to `(journeyID, cityKey, checkIn..checkOut)`.
    func with(stayBinding: StayBinding?) -> LioStayHotel {
        LioStayHotel(place: place, roomNumber: roomNumber, phone: phone, placeID: placeID,
                     stayBinding: stayBinding, source: source)
    }

    /// The request above the hotel's name on the driver sign.
    static let driverRequestZH = "请送我回这家酒店"

    var showCardHotel: LioShowCardInput.Hotel {
        LioShowCardInput.Hotel(nameZH: place.nameZH, addressZH: place.addressZH)
    }
}

extension LioStayHotel {
    /// "Set as my hotel" on a hotel search result (#1573): its GCJ-02 point and Chinese address, no room yet.
    /// Setting the hotel that is already saved keeps the room typed on Back to Hotel (#1685 review).
    init(hotelSearchOffer offer: LioHotelOffer, replacing current: LioStayHotel? = nil,
         stayBinding: StayBinding? = nil) {
        let place = offer.taxiPlace
        let same = current?.place.id == place.id
        self.init(place: place, roomNumber: same ? current?.roomNumber : nil, phone: same ? current?.phone : nil,
                  placeID: same ? current?.placeID : nil,
                  stayBinding: stayBinding ?? (same ? current?.stayBinding : nil),
                  source: .hotelSearch)
    }
}

/// Which hotel search result shows "Saved as my hotel", and which one a failed save belongs to (#1685 review).
struct LioStayHotelMark: Equatable {
    private var saved: LioTaxiPlace.ID?
    private var failure: LioTaxiPlace.ID?

    /// On opening the page and on each new search: start from the hotel saved now, with no old failure.
    mutating func refresh(savedHotel: LioStayHotel?) {
        saved = savedHotel?.place.id
        failure = nil
    }

    mutating func didSave(_ id: LioTaxiPlace.ID) {
        saved = id
        failure = nil
    }

    mutating func didFail(_ id: LioTaxiPlace.ID) { failure = id }

    func isSaved(_ id: LioTaxiPlace.ID) -> Bool { saved == id }
    func failed(_ id: LioTaxiPlace.ID) -> Bool { failure == id && saved != id }
}

enum LioReturnHotel {
    private static let hotelWordsZH = ["酒店", "宾馆", "饭店", "旅馆", "客栈", "民宿", "公寓", "招待所", "青旅", "旅舍"]
    private static let hotelWordsEN = ["hotel", "inn", "hostel", "guesthouse", "guest house", "resort", "apartment", "lodge"]

    /// Trip places that look like somewhere to stay come first; nothing is chosen for the traveller.
    static func candidates(from places: [LioTaxiPlace]) -> [LioTaxiPlace] {
        let stays = places.filter(looksLikeStay)
        return stays + places.filter { !looksLikeStay($0) }
    }

    static func looksLikeStay(_ place: LioTaxiPlace) -> Bool {
        let english = place.nameEN.lowercased()
        return hotelWordsZH.contains(where: place.nameZH.contains)
            || hotelWordsEN.contains { english.range(of: "\\b" + $0 + "\\b", options: .regularExpression) != nil }
    }

    /// Asking Lio to go back to the hotel, such as 回酒店 or "back to my hotel". Searching for hotels is not.
    static func isReturnRequest(_ text: String) -> Bool {
        let lower = text.lowercased()
        let chinese = ["回酒店", "回宾馆", "回饭店", "回旅馆", "回民宿", "回住处", "回住的地方"]
        if chinese.contains(where: text.contains) { return true }
        let place = #"(hotel|hostel|accommodation)\b(?!\s+(search|list|results?|prices?|deals?))"#
        let patterns = [
            #"\b(go|get|going|getting|take|bring|drive|head|heading|walk|ride)(\s+me|\s+us)?\s+back\s+to\s+(my\s+|our\s+|the\s+)?"# + place,
            #"\breturn\s+to\s+(my\s+|our\s+|the\s+)?"# + place,
            #"\bback\s+to\s+(my|our)\s+"# + place,
            #"^\s*back\s+to\s+(the\s+)?"# + place,
        ]
        return patterns.contains { lower.range(of: $0, options: .regularExpression) != nil }
    }
}

/// `G2CShowCardEnabled`: off unless the build says YES (same rule as `G2CRoadbookEnabled`).
enum LioShowCardFeature {
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }
}

/// The stay hotel for the signed-in account, in its message folder; account cleanup removes it.
@MainActor public struct LioReturnHotelStore {
    nonisolated public static let directoryName = "return-hotel"
    nonisolated public static let fileName = "return-hotel.json"

    nonisolated public static func storageDirectory(inMessageDirectory directory: URL) -> URL {
        directory.appendingPathComponent(directoryName, isDirectory: true)
    }

    let directory: URL
    let id = UUID()
    private let isCurrent: @MainActor () -> Bool
    private var file: URL { directory.appendingPathComponent(Self.fileName) }

    var current: Bool { isCurrent() }

    init(directory: URL, isCurrent: @escaping @MainActor () -> Bool) {
        self.directory = directory
        self.isCurrent = isCurrent
    }

    /// A damaged or newer file reads as no hotel by default, so display callers can let the traveller set it again.
    /// Write paths pass `requiresReadableArchive: true` so a corrupt or newer file is never silently overwritten.
    func load(requiresReadableArchive: Bool = false) throws -> LioStayHotel? {
        guard isCurrent() else { throw CancellationError() }
        let hotel = try Self.readFromDisk(in: directory, requiresReadableArchive: requiresReadableArchive)
        LioTravelProfileStore.shared.didReadHotel(hotel, directory: directory)
        return hotel
    }

    nonisolated static func readFromDisk(in directory: URL, requiresReadableArchive: Bool = false) throws -> LioStayHotel? {
        let file = directory.appendingPathComponent(Self.fileName)
        let data: Data
        do {
            data = try Data(contentsOf: file)
        } catch let error as CocoaError where error.code == .fileReadNoSuchFile {
            return nil
        }
        if let archive = try? JSONDecoder().decode(LioReturnHotelDiskArchive.self, from: data), archive.version == 1 {
            return archive.hotel
        }
        if requiresReadableArchive { throw CocoaError(.fileReadCorruptFile) }
        return nil
    }

    func save(_ hotel: LioStayHotel) throws {
        try write(LioReturnHotelDiskArchive(version: 1, hotel: hotel))
        LioTravelProfileStore.shared.didWriteHotel(hotel, directory: directory)
    }

    func clear() throws {
        guard isCurrent() else { throw CancellationError() }
        do {
            try FileManager.default.removeItem(at: file)
        } catch let error as CocoaError where error.code == .fileNoSuchFile {
            LioTravelProfileStore.shared.didWriteHotel(nil, directory: directory)
            return
        }
        LioTravelProfileStore.shared.didWriteHotel(nil, directory: directory)
    }

    public static func invalidateMemoryCache() {
        LioTravelProfileStore.shared.invalidateHotels()
    }

    private func write(_ archive: LioReturnHotelDiskArchive) throws {
        guard isCurrent() else { throw CancellationError() }
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        var storedDirectory = directory
        var attributes = URLResourceValues()
        attributes.isExcludedFromBackup = true
        try storedDirectory.setResourceValues(attributes)
        let data = try JSONEncoder().encode(archive)
        #if os(iOS)
        try data.write(to: file, options: [.atomic, .completeFileProtection])
        #else
        try data.write(to: file, options: .atomic)
        #endif
    }
}

private struct LioReturnHotelDiskArchive: Codable, Sendable {
    let version: Int
    let hotel: LioStayHotel?
}

/// What the Tools tab needs for Back to Hotel (#1574), so its entry stays a few lines.
@MainActor enum LioReturnHotelTools {
    /// Whether Toolkit displays a standalone Back to Hotel card, quick tile, or evening suggestion (`PR-W1-1`).
    /// Orthogonal to `storageAccessEnabled`: hiding the standalone entry keeps hotel/details store access and
    /// the `.routeOnly` `go2china://tool/return-hotel` route working.
    nonisolated static let standaloneEntryShown = false

    /// Whether this build may read and write the on-device stay hotel and show-card details stores.
    /// Driven solely by `G2CShowCardEnabled` (or the iOS Debug preview argument).
    static var storageAccessEnabled: Bool {
        #if DEBUG && os(iOS)
        if LioReturnHotelPreview.requested { return true }
        #endif
        return LioShowCardFeature.enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: "G2CShowCardEnabled"))
    }

    /// Pure gate helper for tests evaluating `storageAccessEnabled` from Info.plist and preview inputs.
    nonisolated static func storageAccessEnabled(infoValue: Any?, previewRequested: Bool = false) -> Bool {
        previewRequested || LioShowCardFeature.enabled(infoValue: infoValue)
    }

    /// The account's message folder is the parent of its roadbook folder (`LioAccountFolders.roadbooks`).
    /// Sign-out keeps this folder (its local-data step clears only the medical card and the help draft); the device cleanup for
    /// account deletion and for an invalid session erases it (`LioReturnHotelCleanup`, `LioShowCardDetailsCleanup`;
    /// see docs/privacy/on-device-cleanup.md).
    nonisolated static func messageDirectory(roadbookDirectory: URL?) -> URL? {
        roadbookDirectory?.deletingLastPathComponent()
    }

    static func hotelStore(roadbookDirectory: URL?, isCurrent: @escaping @MainActor () -> Bool) -> LioReturnHotelStore? {
        messageDirectory(roadbookDirectory: roadbookDirectory).map {
            LioReturnHotelStore(directory: LioReturnHotelStore.storageDirectory(inMessageDirectory: $0), isCurrent: isCurrent)
        }
    }

    static func detailsStore(roadbookDirectory: URL?, isCurrent: @escaping @MainActor () -> Bool) -> LioShowCardDetailsStore? {
        messageDirectory(roadbookDirectory: roadbookDirectory).map {
            LioShowCardDetailsStore(directory: LioShowCardDetailsStore.storageDirectory(inMessageDirectory: $0), isCurrent: isCurrent)
        }
    }
}

/// Single shared account-scoped observable model for the stay hotel (`return-hotel.json` v1).
/// Eliminates P1-11 cache divergence across Today, Itinerary, Chat Home, My Cards, Hotel Offers, and Offline.
@MainActor @Observable
final class LioReturnHotelModel {
    let store: LioReturnHotelStore?
    private var cachedHotel: LioStayHotel?
    private var cachedReadFailed = false
    /// Incremented only when visible hotel state or readability actually changes.
    private(set) var revision = 0
    @ObservationIgnored private var mutationGeneration: UInt64 = 0

    var storeID: UUID? { store?.id }
    var directory: URL? { store?.directory.standardizedFileURL }
    private var visible: Bool { store?.current == true }

    /// Fail-closed: returns `nil` whenever the owning session is no longer current.
    var hotel: LioStayHotel? { visible ? cachedHotel : nil }
    var readFailed: Bool { visible ? cachedReadFailed : false }

    init(store: LioReturnHotelStore?) {
        self.store = store
        reload()
    }

    func reload() {
        mutationGeneration &+= 1
        let previousHotel = cachedHotel
        let previousFailed = cachedReadFailed
        guard let store else {
            cachedHotel = nil
            cachedReadFailed = false
            if previousHotel != nil || previousFailed { revision += 1 }
            return
        }
        guard store.current else {
            cachedHotel = nil
            cachedReadFailed = false
            if previousHotel != nil || previousFailed { revision += 1 }
            return
        }
        do {
            let loaded = try store.load(requiresReadableArchive: true)
            cachedHotel = loaded
            cachedReadFailed = false
            if loaded != previousHotel || previousFailed {
                revision += 1
            }
        } catch is CancellationError {
            cachedHotel = nil
            cachedReadFailed = false
            if previousHotel != nil || previousFailed { revision += 1 }
        } catch {
            cachedReadFailed = true
            if !previousFailed { revision += 1 }
        }
    }

    /// Off-main-actor reload for tab switches and async lifecycle hooks, preventing main-thread
    /// synchronous disk I/O and JSON decoding while preserving `mutationGeneration` write-fencing.
    func reloadAsync() async {
        guard let store, store.current else {
            let changed = cachedHotel != nil || cachedReadFailed
            cachedHotel = nil
            cachedReadFailed = false
            if changed { revision += 1 }
            return
        }
        let directory = store.directory
        let startGeneration = mutationGeneration
        let result: Result<LioStayHotel?, any Error> = await Task.detached(priority: .userInitiated) {
            Result { try LioReturnHotelStore.readFromDisk(in: directory, requiresReadableArchive: true) }
        }.value
        guard !Task.isCancelled, store.current, mutationGeneration == startGeneration else { return }
        let previousHotel = cachedHotel
        let previousFailed = cachedReadFailed
        switch result {
        case .success(let loaded):
            LioTravelProfileStore.shared.didReadHotel(loaded, directory: directory)
            cachedHotel = loaded
            cachedReadFailed = false
            if loaded != previousHotel || previousFailed {
                revision += 1
            }
        case .failure(is CancellationError):
            cachedHotel = nil
            cachedReadFailed = false
            if previousHotel != nil || previousFailed { revision += 1 }
        case .failure:
            cachedReadFailed = true
            if !previousFailed { revision += 1 }
        }
    }

    @discardableResult
    func save(_ next: LioStayHotel) -> Bool {
        guard let store, store.current else { return false }
        do {
            let changed = cachedHotel != next || cachedReadFailed
            try store.save(next)
            mutationGeneration &+= 1
            cachedHotel = next
            cachedReadFailed = false
            if changed { revision += 1 }
            return true
        } catch {
            return false
        }
    }

    @discardableResult
    func clear() -> Bool {
        guard let store, store.current else { return false }
        do {
            let changed = cachedHotel != nil || cachedReadFailed
            try store.clear()
            mutationGeneration &+= 1
            cachedHotel = nil
            cachedReadFailed = false
            if changed { revision += 1 }
            return true
        } catch {
            return false
        }
    }
}

extension EnvironmentValues {
    /// Shared account-level observable wrapper for `LioReturnHotelStore` so updates propagate across tabs immediately.
    @Entry var lioReturnHotelModel: LioReturnHotelModel? = nil
}
