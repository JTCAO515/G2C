import Foundation

/// What "Add to trip" did with a place (#1991): put it in the trip canvas's "Want to go" list.
enum LioPlaceTripAdd: Equatable, Sendable {
    case added, alreadyThere, failed
}

extension LioTripCanvasStore {
    /// Adds `place` to the "Want to go" list of the canvas of `plan` (or the traveller's own canvas when there is no
    /// plan), on this phone only: nothing is sent. The point's id comes from the place's, so adding it twice changes
    /// nothing. A canvas file this build cannot read is never written over (the add fails and says so).
    func addWish(_ place: LioPlace, plan: LioPlanSummary?) -> LioPlaceTripAdd {
        let id = "place-" + place.id
        do {
            let tripID = plan?.tripID ?? LioTripCanvas.standaloneID
            let stored = try canvas(for: tripID)
            var canvas = plan.map { LioTripCanvas.resolved(stored: stored, plan: $0) } ?? stored ?? LioTripCanvas(emptyTripID: tripID)
            let there = canvas.wishlist + canvas.segments.flatMap { $0.days.flatMap(\.points) }
            if canvas.point(id) != nil || LioUnifiedWishlist.contains(place: place, in: there) {
                return .alreadyThere
            }
            if tripID != LioTripCanvas.standaloneID,
               let standalone = try? self.canvas(for: LioTripCanvas.standaloneID),
               LioUnifiedWishlist.contains(place: place, in: standalone.wishlist) {
                return .alreadyThere
            }
            let coordinate = place.point.map { LioTripCanvas.Coordinate(latitude: $0.latitude, longitude: $0.longitude) }
            guard canvas.addWish(id: id, name: place.nameZH, nameEN: place.nameEN, placeID: place.id, coordinate: coordinate) else {
                return .failed
            }
            try save(canvas)
            return .added
        } catch {
            return .failed
        }
    }
}

/// Unifies local on-device wishes (`LioTripCanvasStore`, both plan-scoped and standalone `"local"`)
/// with Journey Full Plan wishes so places saved via "Save to wishlist" are always visible,
/// merged, and deduplicated in Trips → Full Plan → "Want to go" (P01).
enum LioUnifiedWishlist {
    /// Normalized deduplication keys for a canvas point (`placeID`, normalized Chinese name, normalized English name).
    static func dedupeKeys(for point: LioTripCanvas.Point) -> Set<String> {
        var keys = Set<String>()
        if let pid = normalizedPlaceID(point.placeID) {
            keys.insert("pid:" + pid)
        }
        let zh = normalizeName(point.nameZH)
        if !zh.isEmpty { keys.insert("name:" + zh) }
        let en = normalizeName(point.nameEN)
        if !en.isEmpty { keys.insert("name:" + en) }
        return keys
    }

    static func dedupeKeys(for place: LioPlace) -> Set<String> {
        var keys = Set<String>()
        if let pid = normalizedPlaceID(place.id) {
            keys.insert("pid:" + pid)
        }
        let zh = normalizeName(place.nameZH)
        if !zh.isEmpty { keys.insert("name:" + zh) }
        let en = normalizeName(place.nameEN)
        if !en.isEmpty { keys.insert("name:" + en) }
        return keys
    }

    /// True if `place` already exists in `points`.
    /// When both sides carry non-empty `placeID`s that differ (e.g. `pl_sh_luxun` vs `pl_qd_luxun`),
    /// they represent distinct catalog places and are NEVER deduplicated by shared Chinese name (P2-2).
    static func contains(place: LioPlace, in points: [LioTripCanvas.Point]) -> Bool {
        let placePID = normalizedPlaceID(place.id)
        let placeNames = nameKeys(zh: place.nameZH, en: place.nameEN)
        return points.contains { point in
            if point.id == "place-" + place.id { return true }
            let pointPID = normalizedPlaceID(point.placeID)
            if let placePID, let pointPID {
                return placePID == pointPID
            }
            let pointNames = nameKeys(zh: point.nameZH, en: point.nameEN)
            return !placeNames.isEmpty && !placeNames.isDisjoint(with: pointNames)
        }
    }

    /// True when two wishlist points denote the same place.
    /// Distinct non-empty `placeID`s (e.g. Shanghai Lu Xun Park vs Qingdao Lu Xun Park) never collide (P2-2).
    static func matches(_ lhs: LioTripCanvas.Point, _ rhs: LioTripCanvas.Point) -> Bool {
        if lhs.id == rhs.id { return true }
        let leftPID = normalizedPlaceID(lhs.placeID)
        let rightPID = normalizedPlaceID(rhs.placeID)
        if let leftPID, let rightPID {
            return leftPID == rightPID
        }
        let leftNames = nameKeys(zh: lhs.nameZH, en: lhs.nameEN)
        let rightNames = nameKeys(zh: rhs.nameZH, en: rhs.nameEN)
        return !leftNames.isEmpty && !leftNames.isDisjoint(with: rightNames)
    }

    /// Reads local wishes saved in `store` for `tripID` and standalone `"local"`, deduplicated preserving order.
    @MainActor
    static func localWishes(in store: LioTripCanvasStore?, tripID: String?) -> [LioTripCanvas.Point] {
        guard let store, store.current else { return [] }
        var combined: [LioTripCanvas.Point] = []
        if let tripID, !tripID.isEmpty, tripID != LioTripCanvas.standaloneID,
           let tripCanvas = try? store.canvas(for: tripID) {
            combined.append(contentsOf: tripCanvas.wishlist)
        }
        if let standalone = try? store.canvas(for: LioTripCanvas.standaloneID) {
            combined.append(contentsOf: standalone.wishlist)
        }
        return deduplicated(combined)
    }

    /// Merges `primary` (e.g. Journey or active plan canvas wishes) with `local` wishes,
    /// dropping duplicates already present in `primary` or already scheduled on a trip day.
    static func merged(
        primary: [LioTripCanvas.Point],
        local: [LioTripCanvas.Point],
        excludingScheduled scheduled: [LioTripCanvas.Point] = []
    ) -> [LioTripCanvas.Point] {
        var result = deduplicated(primary)
        for item in local {
            guard result.count < LioTripCanvas.maximumWishlist else { break }
            if result.contains(where: { matches($0, item) }) { continue }
            if scheduled.contains(where: { matches($0, item) }) { continue }
            result.append(item)
        }
        return result
    }

    /// Removes a local wish (matched by id, placeID, or normalized name) from both `tripID` and standalone canvases.
    @MainActor
    @discardableResult
    static func removeLocalWish(_ point: LioTripCanvas.Point, from store: LioTripCanvasStore?, tripID: String?) -> Bool {
        guard let store, store.current else { return false }
        var targets: [String] = [LioTripCanvas.standaloneID]
        if let tripID, !tripID.isEmpty, tripID != LioTripCanvas.standaloneID {
            targets.insert(tripID, at: 0)
        }
        var removedAny = false
        for targetID in targets {
            guard var canvas = try? store.canvas(for: targetID) else { continue }
            let matchingIDs = canvas.wishlist.filter { matches($0, point) }.map(\.id)
            guard !matchingIDs.isEmpty else { continue }
            for id in matchingIDs { _ = canvas.remove(id) }
            if (try? store.save(canvas)) != nil {
                removedAny = true
            }
        }
        return removedAny
    }

    static func deduplicated(_ points: [LioTripCanvas.Point]) -> [LioTripCanvas.Point] {
        var result: [LioTripCanvas.Point] = []
        for point in points {
            if result.contains(where: { matches($0, point) }) { continue }
            result.append(point)
        }
        return result
    }

    private static func normalizedPlaceID(_ raw: String?) -> String? {
        guard let trimmed = raw?.trimmingCharacters(in: .whitespacesAndNewlines), !trimmed.isEmpty else {
            return nil
        }
        return trimmed.lowercased()
    }

    private static func nameKeys(zh: String, en: String) -> Set<String> {
        var keys = Set<String>()
        let cleanZH = normalizeName(zh)
        if !cleanZH.isEmpty { keys.insert(cleanZH) }
        let cleanEN = normalizeName(en)
        if !cleanEN.isEmpty { keys.insert(cleanEN) }
        return keys
    }

    private static func normalizeName(_ text: String) -> String {
        LioExploreGuide.core(text).trimmingCharacters(in: .whitespacesAndNewlines)
    }
}

enum LioWishlistCopy {
    /// Direct jump CTA shown beside a successful "Save to wishlist" confirmation (P01).
    static func viewInWantToGo(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "View in Want to go",
            zh: "去「想去」查看",
            fr: "Voir dans « Envie d’y aller »",
            ja: "「行きたい」で見る",
            ru: "Открыть «Хочу посетить»",
            es: "Ver en «Quiero ir»",
            ko: "‘가고 싶은 곳’에서 보기",
            de: "In der Wunschliste ansehen"
        )
    }
}

extension LioPlaceTripAdd {
    /// What the Stay and Explore tools show as "added": the place is on the "Want to go" list, now or already.
    var isOnWantToGoList: Bool { self == .added || self == .alreadyThere }

    /// Today, by the clock in China, where the trip happens.
    @Sendable static func todayInChina() -> LioTripDay { LioTripDay(date: Date(), timeZone: LioTripChecklist.beijing) }

    /// The host's "Add to trip" (#2057, #2004, #2005), one rule for the place card and the tool pages: nil unless the
    /// canvas is on in this build (`canvasOn`) and the phone has a trip folder (`store`), so the button is not shown;
    /// otherwise adds to the canvas of the current plan, read when the button is tapped.
    @MainActor
    static func adder(canvasOn: Bool, store: LioTripCanvasStore?, plans: [LioPlanSummary],
                      today: @escaping @Sendable () -> LioTripDay = LioPlaceTripAdd.todayInChina) -> (@MainActor @Sendable (LioPlace) -> LioPlaceTripAdd)? {
        guard canvasOn, let store else { return nil }
        return { place in
            store.addWish(place, plan: LioTripChecklist.currentPlan(profile: nil, plans: plans, today: today()))
        }
    }

    /// The tool pages' `lioAddPlaceToTrip`: the same add, answered as "did the place end up on the list" (a failed
    /// write says no, so no "Added" notice).
    @MainActor
    static func toolAdder(canvasOn: Bool, store: LioTripCanvasStore?, plans: [LioPlanSummary],
                          today: @escaping @Sendable () -> LioTripDay = LioPlaceTripAdd.todayInChina) -> (@MainActor (LioPlace) -> Bool)? {
        guard let add = adder(canvasOn: canvasOn, store: store, plans: plans, today: today) else { return nil }
        return { (place: LioPlace) -> Bool in add(place).isOnWantToGoList }
    }
}
