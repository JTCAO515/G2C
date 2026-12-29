import Foundation
import Testing
@testable import CJLioUser
#if os(iOS)
import CoreLocation
import MapKit
import UIKit
#endif

/// PR-C performance & correctness regression suite:
/// 1. `LioTravelProfileStore` in-memory `@Observable` aggregation (zero repeated disk reads / JSON decodes).
/// 2. `LioPicksView` lazy loading + `PlaceThumbs` single pre-scan (474/474 hits) + `NSCache`.
/// 3. Metro ~1.5 KB lightweight city index (41/41 parity) + on-demand per-city cache + single-parse `LioPlaces.v1.json` + `bundled()` static caches.
/// 4. `Trips → Today` static `MKMapSnapshotter` cache & Dark Mode renderer + `LioCachedFormatters` reuse + `LioMeStory` weight reduction.
@Suite(.serialized)
struct LioPerfPRCTests {
    private static var shellRoot: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
    }

    private static var sourcesRoot: URL {
        shellRoot.appendingPathComponent("Sources/CJLioUser")
    }

    private func makeTempDir(_ prefix: String) throws -> URL {
        let dir = FileManager.default.temporaryDirectory
            .appendingPathComponent("\(prefix)-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir
    }

    // MARK: - 1. LioTravelProfileStore in-memory @Observable aggregation

    @MainActor @Test func cachedProfileReadsNeverTouchDiskAndWarmHydratesOnceOffMainThread() async throws {
        let root = try makeTempDir("perf-prc-profile")
        defer {
            LioTravelProfileStore.shared.evictForTesting(under: root)
            try? FileManager.default.removeItem(at: root)
        }

        let plansDir = LioSavedPlans.storageDirectory(inMessageDirectory: root)
        let homeDir = LioTripHomeStore.storageDirectory(inMessageDirectory: root)
        let hotelDir = LioReturnHotelStore.storageDirectory(inMessageDirectory: root)
        let showCardDir = LioShowCardDetailsStore.storageDirectory(inMessageDirectory: root)

        let plans = LioSavedPlans(directory: plansDir, isCurrent: { true })
        let home = LioTripHomeStore(directory: homeDir, isCurrent: { true })
        let hotelStore = LioReturnHotelStore(directory: hotelDir, isCurrent: { true })
        let showCardStore = LioShowCardDetailsStore(directory: showCardDir, isCurrent: { true })
        let defaults = try #require(UserDefaults(suiteName: "perf-prc-profile-\(UUID().uuidString)"))
        let today = LioTripDay("2026-12-01")!

        // Seed all 4 files on disk, then clear memory cache to simulate a cold launch.
        let seededPlan = LioPlanSummary(
            tripID: "p-warm",
            tripVersion: 1,
            title: "Beijing",
            startDate: "2026-12-10",
            undated: false,
            days: (1...4).map { LioPlanSummary.Day(number: $0, date: nil, items: []) }
        )
        try plans.save(seededPlan)
        try home.save(LioTripHomeStore.Snapshot(
            profile: LioTripProfile(arrival: LioTripDay("2026-12-10"), stayDays: 5, cityID: "beijing", startedAt: .distantPast)
        ))
        let place = LioTaxiPlace(
            nameZH: "北京王府井希尔顿酒店",
            nameEN: "Hilton Beijing Wangfujing",
            addressZH: "北京市东城区王府井东街8号",
            addressEN: "8 Wangfujing East St",
            coordinate: .init(latitude: 39.9139, longitude: 116.4143, referenceSystem: .gcj02)
        )
        let hotel = LioStayHotel(place: place, roomNumber: "808", source: .manual)
        try hotelStore.save(hotel)
        var details = LioShowCardDetails()
        details.foodAllergies = [.peanut, .milk]
        try showCardStore.save(details)
        defaults.set("DE", forKey: LioArrivalTrip.nationalityStorageKey)

        // Simulate fresh launch with cold memory cache for this account folder only.
        LioTravelProfileStore.shared.evictForTesting(under: root)
        let source = LioTravelProfileSource.device(
            messageDirectory: root,
            savedPlans: plans,
            tripHome: home,
            defaults: defaults,
            isCurrent: { true }
        )

        // Repeated SwiftUI `body`-path calls (`cached`) must perform ZERO disk reads.
        for _ in 0..<50 {
            let cold = source.cached(today)
            #expect(cold.city == nil)
            #expect(cold.hotel == nil)
            #expect(cold.nationality == "DE")
        }
        #expect(LioTravelProfileStore.shared.diskReadCount(under: root) == 0)

        // One off-main-thread warm hydrates all 4 stores and bumps `@Observable` revision.
        let revisionBeforeWarm = LioTravelProfileStore.shared.revision
        await source.warm()
        #expect(LioTravelProfileStore.shared.diskReadCount(under: root) == 4)
        #expect(LioTravelProfileStore.shared.revision > revisionBeforeWarm)

        // Calling warm() again is a complete no-op (0 additional disk reads).
        await source.warm()
        #expect(LioTravelProfileStore.shared.diskReadCount(under: root) == 4)

        // Subsequent cached() AND read() calls serve straight from memory with 0 disk reads.
        for _ in 0..<30 {
            let cachedProfile = source.cached(today)
            #expect(cachedProfile.city?.id == "beijing")
            #expect(cachedProfile.arrival == LioTripDay("2026-12-10"))
            #expect(cachedProfile.stayDays == 5)
            #expect(cachedProfile.hotel == hotel)
            #expect(cachedProfile.dietary == [.peanut, .dairy])
            #expect(cachedProfile.nationality == "DE")

            let readProfile = source.read(today)
            #expect(readProfile == cachedProfile)
        }
        #expect(LioTravelProfileStore.shared.diskReadCount(under: root) == 4)

        // Write-through updates immediately refresh memory + revision with 0 extra disk reads.
        let revisionBeforeWrite = LioTravelProfileStore.shared.revision
        try home.save(LioTripHomeStore.Snapshot(
            profile: LioTripProfile(arrival: LioTripDay("2026-12-12"), stayDays: 3, cityID: "shanghai", startedAt: .distantPast)
        ))
        #expect(LioTravelProfileStore.shared.revision > revisionBeforeWrite)
        #expect(source.cached(today).city?.id == "shanghai")
        #expect(source.cached(today).stayDays == 3)
        #expect(LioTravelProfileStore.shared.diskReadCount(under: root) == 4)

        // Signed-out / non-current account never sees cached values.
        let signedOut = LioTravelProfileSource.device(
            messageDirectory: root,
            savedPlans: plans,
            tripHome: home,
            defaults: defaults,
            isCurrent: { false }
        )
        #expect(signedOut.cached(today) == LioTravelProfile())
        #expect(signedOut.read(today) == LioTravelProfile())
        await signedOut.warm()
        #expect(LioTravelProfileStore.shared.diskReadCount(under: root) == 4)

        // Account cleanup invalidation wipes cached state immediately.
        LioTripHomeStore.invalidateMemoryCache()
        LioSavedPlans.invalidateMemoryCache()
        LioReturnHotelStore.invalidateMemoryCache()
        LioShowCardDetailsStore.invalidateMemoryCache()
        #expect(source.cached(today).city == nil)
        #expect(source.cached(today).hotel == nil)
        #expect(source.cached(today).dietary.isEmpty)

        // Sign-out invalidation (`LioTravelProfileSource.invalidateMemoryCache()`) wipes all 4 slots in RAM,
        // and same-account re-sign-in rehydrates cleanly on the next `warm()`.
        await source.warm()
        #expect(LioTravelProfileStore.shared.diskReadCount(under: root) == 8)
        #expect(source.cached(today).city?.id == "shanghai")
        #expect(source.cached(today).hotel == hotel)
        #expect(source.cached(today).dietary == [.peanut, .dairy])

        let revisionBeforeSignOut = LioTravelProfileStore.shared.revision
        LioTravelProfileSource.invalidateMemoryCache()
        #expect(LioTravelProfileStore.shared.revision > revisionBeforeSignOut)
        let afterSignOut = source.cached(today)
        #expect(afterSignOut.city == nil)
        #expect(afterSignOut.arrival == nil)
        #expect(afterSignOut.stayDays == nil)
        #expect(afterSignOut.hotel == nil)
        #expect(afterSignOut.dietary.isEmpty)

        // Same-account re-sign-in rehydrates cleanly from disk and returns to 0-disk-read memory hits.
        await source.warm()
        #expect(LioTravelProfileStore.shared.diskReadCount(under: root) == 12)
        let rehydrated = source.cached(today)
        #expect(rehydrated.city?.id == "shanghai")
        #expect(rehydrated.hotel == hotel)
        #expect(rehydrated.dietary == [.peanut, .dairy])
        #expect(source.read(today) == rehydrated)
        #expect(LioTravelProfileStore.shared.diskReadCount(under: root) == 12)
    }

    @MainActor @Test func warmNeverResurrectsStaleSnapshotAcrossConcurrentInvalidation() async throws {
        let root = try makeTempDir("perf-prc-toctou")
        defer {
            LioTravelProfileStore.shared.evictForTesting(under: root)
            try? FileManager.default.removeItem(at: root)
        }

        let directories = LioTravelProfileStore.Directories(
            tripHome: LioTripHomeStore.storageDirectory(inMessageDirectory: root),
            savedPlans: LioSavedPlans.storageDirectory(inMessageDirectory: root),
            hotel: LioReturnHotelStore.storageDirectory(inMessageDirectory: root),
            showCard: LioShowCardDetailsStore.storageDirectory(inMessageDirectory: root)
        )
        let keys = LioTravelProfileStore.DirectoryKeys(
            tripHomeDirectory: directories.tripHome,
            savedPlansDirectory: directories.savedPlans,
            hotelDirectory: directories.hotel,
            showCardDirectory: directories.showCard
        )
        let today = LioTripDay("2026-12-01")!

        let plans = LioSavedPlans(directory: directories.savedPlans, isCurrent: { true })
        let home = LioTripHomeStore(directory: directories.tripHome, isCurrent: { true })
        let hotelStore = LioReturnHotelStore(directory: directories.hotel, isCurrent: { true })
        let showCardStore = LioShowCardDetailsStore(directory: directories.showCard, isCurrent: { true })

        try plans.save(LioPlanSummary(
            tripID: "p-race",
            tripVersion: 1,
            title: "Beijing",
            startDate: "2026-12-10",
            undated: false,
            days: [LioPlanSummary.Day(number: 1, date: nil, items: [])]
        ))
        try home.save(LioTripHomeStore.Snapshot(
            profile: LioTripProfile(arrival: LioTripDay("2026-12-10"), stayDays: 3, cityID: "beijing", startedAt: .distantPast)
        ))
        let hotel = LioStayHotel(
            place: LioTaxiPlace(
                nameZH: "上海静安香格里拉",
                nameEN: "Jing An Shangri-La",
                addressZH: "上海市静安区延安中路1218号",
                addressEN: "1218 Middle Yan'an Rd",
                coordinate: .init(latitude: 31.2244, longitude: 121.4517, referenceSystem: .gcj02)
            ),
            roomNumber: "2105",
            source: .manual
        )
        try hotelStore.save(hotel)
        var card = LioShowCardDetails()
        card.foodAllergies = [.peanut]
        try showCardStore.save(card)

        // Start from a cold cache, then simulate a full sign-out invalidation racing while `warm()` is in flight.
        LioTravelProfileStore.shared.evictForTesting(under: root)
        await LioTravelProfileStore.shared.warm(
            directories: directories,
            keys: keys,
            isCurrent: { true },
            beforeCommitForTesting: {
                LioTravelProfileSource.invalidateMemoryCache()
            }
        )
        let afterFullRace = LioTravelProfileStore.shared.cachedProfile(
            keys: keys,
            nationality: nil,
            today: today,
            adjust: nil
        )
        #expect(afterFullRace.city == nil)
        #expect(afterFullRace.arrival == nil)
        #expect(afterFullRace.hotel == nil)
        #expect(afterFullRace.dietary.isEmpty)

        // Simulate a single-slot invalidation (`invalidateHotels()`) racing with `warm()`:
        // hotel must not resurrect, while unaffected slots still hydrate.
        await LioTravelProfileStore.shared.warm(
            directories: directories,
            keys: keys,
            isCurrent: { true },
            beforeCommitForTesting: {
                LioReturnHotelStore.invalidateMemoryCache()
            }
        )
        let afterPartialRace = LioTravelProfileStore.shared.cachedProfile(
            keys: keys,
            nationality: nil,
            today: today,
            adjust: nil
        )
        #expect(afterPartialRace.hotel == nil)
        #expect(afterPartialRace.city?.id == "beijing")
        #expect(afterPartialRace.dietary == [.peanut])

        // A subsequent clean `warm()` after invalidation hydrates the remaining hotel slot normally.
        await LioTravelProfileStore.shared.warm(directories: directories, keys: keys, isCurrent: { true })
        let settled = LioTravelProfileStore.shared.cachedProfile(
            keys: keys,
            nationality: nil,
            today: today,
            adjust: nil
        )
        #expect(settled.hotel == hotel)
    }

    // MARK: - 2. PlaceThumbs single pre-scan (474/474) + LazyVStack + NSCache

    @Test func placeThumbsPreScanMatchesAll474BundledPlacesWithZeroMisses() throws {
        LioPlaceThumbnailResolver.prewarm()
        let entries = LioPlaceCatalog.current.entries
        #expect(entries.count == 694)
        #expect(LioPlaceThumbnailResolver.bundledIndex.count >= 474)

        let thumbEntries = entries.filter { $0.place.thumb != nil }
        #expect(thumbEntries.count == 474)
        var hits = 0
        for entry in thumbEntries {
            let expectedFile = try #require(LioPlaceThumbnailResolver.bundledFilename(for: entry.place.thumb))
            let indexedURL = try #require(LioPlaceThumbnailResolver.bundledIndex[expectedFile], "missing in pre-scan: \(expectedFile)")
            let resolvedURL = try #require(LioPlaceThumbnailResolver.bundled.url(for: entry.place))
            #expect(resolvedURL == indexedURL)
            hits += 1
        }
        #expect(hits == 474)

        // Invalid / traversal names still fail closed.
        #expect(LioPlaceThumbnailResolver.bundled.url(forFilename: "../pl_bj_badaling_thumb.png") == nil)
        #expect(LioPlaceThumbnailResolver.bundled.url(forFilename: "pl_zz_missing_thumb.png") == nil)
    }

    #if os(iOS)
    @Test func placeThumbnailCacheUsesNSCacheWithLimitsAndSizeBuckets() async throws {
        LioPlaceThumbnailCache.removeAll()
        #expect(LioPlaceThumbnailCache.countLimit == LioPlaceThumbnailCache.defaultCountLimit)
        #expect(LioPlaceThumbnailCache.totalCostLimit == LioPlaceThumbnailCache.defaultTotalCostLimit)

        let entry = try #require(LioPlaceCatalog.current.entries.first)
        let url = try #require(LioPlaceThumbnailResolver.bundled.url(for: entry.place))
        #expect(LioPlaceThumbnailCache.image(for: url, maxPixelSize: 480) == nil)

        let decoded480 = try #require(await LioPlaceThumbnailCache.decode(url: url, maxPixelSize: 480))
        let cached480 = try #require(LioPlaceThumbnailCache.image(for: url, maxPixelSize: 480))
        #expect(decoded480 === cached480)
        // Separate pixel bucket does not silently return a lower-resolution entry.
        #expect(LioPlaceThumbnailCache.image(for: url, maxPixelSize: 640) == nil)

        let decoded640 = try #require(await LioPlaceThumbnailCache.decode(url: url, maxPixelSize: 640))
        #expect(LioPlaceThumbnailCache.image(for: url, maxPixelSize: 640) === decoded640)

        LioPlaceThumbnailCache.removeAll()
        #expect(LioPlaceThumbnailCache.image(for: url, maxPixelSize: 480) == nil)
        #expect(LioPlaceThumbnailCache.image(for: url, maxPixelSize: 640) == nil)
    }
    #endif

    // MARK: - 3. Metro lightweight index + on-demand map cache + single-parse LioPlaces + static bundled()

    @Test func metroLightweightIndexIsSmallAndMatchesAll41BundledMapFilesExactly() throws {
        let indexURL = try #require(LioMetroCity.indexURL)
        let indexData = try Data(contentsOf: indexURL)
        // Must stay lightweight (~1.5 KB vs 1.09 MB full map JSONs).
        #expect(indexData.count < 8_192, "LioMetroCities.v1.tsv unexpectedly large: \(indexData.count) bytes")

        let fromIndex = try LioMetroCity.readIndex(indexData)
        let fromAllFiles = LioMetroCity.catalogueFromMapFiles()
        #expect(fromIndex.count == 41)
        #expect(fromIndex == fromAllFiles)
        #expect(LioMetroCity.allCases == fromAllFiles)

        for city in fromAllFiles {
            #expect(LioMetroCity.named(city.id) == city)
        }
        #expect(LioMetroCity.named("nonexistent-city") == nil)

        // Validation guards reject malformed indices.
        #expect(throws: LioMetroMapFailure.unreadable) {
            try LioMetroCity.readIndex(Data([0xFF, 0xFE, 0xFD]))
        }
        #expect(throws: LioMetroMapFailure.invalid("city index")) {
            try LioMetroCity.readIndex(Data("schema=wrong\nbeijing\t北京\tBeijing\t北京市\t1\n".utf8))
        }
        #expect(throws: LioMetroMapFailure.invalid("city entry")) {
            try LioMetroCity.readIndex(Data("schema=lio.metro.cities.v1\na\t\tA\tP\t\n".utf8))
        }
        #expect(throws: LioMetroMapFailure.invalid("city entry")) {
            try LioMetroCity.readIndex(Data("schema=lio.metro.cities.v1\na\t甲\tA\tP\t0\n".utf8))
        }
    }

    @Test func metroMapLoadsAndCachesOnlyRequestedCitiesOnDemand() throws {
        LioMetroMap.clearBundledCache()
        let beijing = try #require(LioMetroCity.named("beijing"))
        let shanghai = try #require(LioMetroCity.named("shanghai"))

        // Accessing city list / named lookup must not load any full map JSON.
        #expect(LioMetroMap.cachedBundled(beijing) == nil)
        #expect(LioMetroMap.cachedBundled(shanghai) == nil)

        // Loading Beijing caches Beijing only, leaving Shanghai unloaded.
        let loadedBeijing = try LioMetroMap.bundled(beijing)
        #expect(LioMetroMap.cachedBundled(beijing) == loadedBeijing)
        #expect(LioMetroMap.cachedBundled(shanghai) == nil)

        // Repeated call returns identical cached map.
        let againBeijing = try LioMetroMap.bundled(beijing)
        #expect(againBeijing == loadedBeijing)

        LioMetroMap.clearBundledCache()
    }

    @Test func bundledPlacesParsesLioPlacesJSONExactlyOnceAndMatchesLegacyExtras() throws {
        LioContentPrewarmer.prewarmSynchronously()
        let catalog = LioPlaceCatalog.current
        let repo = LioPlaceRepository.bundled
        let lookup = LioPlaceLookups.standard
        #expect(LioBundledPlaces.parseCount == 1)
        #expect(catalog.entries.count == 694)
        #expect(repo.places.count >= 694)
        #expect(lookup.match(name: "八达岭长城", city: "beijing")?.placeID == "pl_bj_badaling")

        // Verify single-pass decodeEntries matches legacy extras(in:) + places(in:) on every bundled entry.
        let raw = try #require(LioPlaceRepository.resource(LioPlaceRepository.libraryResource))
        let legacyPlaces = LioPlaceRepository.places(in: raw)
        let legacyExtras = LioPlaceCatalog.extras(in: raw)
        let singlePass = LioPlaceCatalog.decodeEntries(in: raw)
        #expect(singlePass.count == legacyPlaces.count)
        for (entry, place) in zip(singlePass, legacyPlaces) {
            #expect(entry.place == place)
            #expect(entry.extras == (legacyExtras[place.id] ?? .none), "extras mismatch for \(place.id)")
        }
    }

    @Test func staticBundledCachesReturnConsistentResultsAcrossRepeatedCalls() throws {
        let rules1 = try LioArrivalRules.bundled()
        let rules2 = try LioArrivalRules.bundled()
        #expect(rules1 == rules2)

        let biz1 = try LioBusinessCatalogue.bundled()
        let biz2 = try LioBusinessCatalogue.bundled()
        #expect(biz1 == biz2)

        let flows1 = try LioBusinessFlows.bundled()
        let flows2 = try LioBusinessFlows.bundled()
        #expect(flows1 == flows2)

        let guide1 = try #require(LioTripBusinessGuide.bundled())
        let guide2 = try #require(LioTripBusinessGuide.bundled())
        #expect(guide1 == guide2)

        let hubs1 = LioHubPack.bundled()
        let hubs2 = LioHubPack.bundled()
        #expect(hubs1 == hubs2)
        #expect(!hubs1.places.isEmpty)

        let consulates1 = try LioConsulateDirectory.bundled()
        let consulates2 = try LioConsulateDirectory.bundled()
        #expect(consulates1.map(\.id) == consulates2.map(\.id))
        #expect(!consulates1.isEmpty)

        let support1 = try LocalSupportDirectory.bundled()
        let support2 = try LocalSupportDirectory.bundled()
        #expect(support1.verifiedAt == support2.verifiedAt)
        #expect(support1.embassies.map(\.countryCode) == support2.embassies.map(\.countryCode))
    }

    // MARK: - 4. Formatters reuse, Trips -> Today snapshot, and LioMeStory weight reduction

    @Test func cachedFormattersMatchExpectedFormatsAndAreThreadSafe() async throws {
        #expect(LioRoadbook.shortDate("2026-12-08", .english) == "Dec 8")
        #expect(LioRoadbook.shortDate("2026-12-08", .chinese) == "12月8日")
        #expect(LioRoadbook.shortDate("invalid", .english) == "invalid")

        #expect(LioMenuSubtotal.formatCNY(Decimal(string: "38")!) == "¥38")
        #expect(LioMenuSubtotal.formatCNY(Decimal(string: "38.5")!) == "¥38.50")
        #expect(LioMenuSubtotal.formatCNY(Decimal(string: "12.00")!) == "¥12")

        #expect(LioCachedFormatters.isValidISO8601FullDate("2026-12-26"))
        #expect(!LioCachedFormatters.isValidISO8601FullDate("2026-02-30"))
        #expect(LioCachedFormatters.parseISO8601InternetDateTime("2026-12-26T09:30:00Z") != nil)
        #expect(LioCachedFormatters.parseISO8601InternetDateTime("2026-12-26T09:30:00.123Z", allowFractionalSeconds: true) != nil)
        #expect(LioTravelNumberReminders.supplierTime("2026-12-26 09:30:00") != nil)
        #expect(LioTravelNumberReminders.supplierTime("2026-12-26 09:30") != nil)
        #expect(LioTravelNumberReminders.supplierTime("09:30") == nil)

        let utc = try #require(TimeZone(identifier: "UTC"))
        let shanghai = try #require(TimeZone(identifier: "Asia/Shanghai"))
        let instant = try #require(LioCachedFormatters.parseISO8601InternetDateTime("2026-12-26T01:15:00Z"))
        #expect(LioMeUnderstanding.timestamp(instant, timeZone: utc) == "2026-12-26 01:15")
        #expect(LioMeUnderstanding.timestamp(instant, timeZone: shanghai) == "2026-12-26 09:15")

        // Parallel stress check across tasks verifies lock-backed reuse has no data races.
        let results = await withTaskGroup(of: Bool.self) { group in
            for idx in 0..<24 {
                group.addTask {
                    let day = LioRoadbook.shortDate("2026-12-08", idx.isMultiple(of: 2) ? .english : .chinese)
                    let price = LioMenuSubtotal.formatCNY(Decimal(idx) + Decimal(string: "0.5")!)
                    let ts = LioMeUnderstanding.timestamp(instant, timeZone: idx.isMultiple(of: 2) ? utc : shanghai)
                    let parsed = LioCachedFormatters.parseISO8601InternetDateTime("2026-12-26T09:30:00.250Z", allowFractionalSeconds: true)
                    let expectedDay = idx.isMultiple(of: 2) ? "Dec 8" : "12月8日"
                    let expectedTS = idx.isMultiple(of: 2) ? "2026-12-26 01:15" : "2026-12-26 09:15"
                    return day == expectedDay && price == "¥\(idx).50" && ts == expectedTS && parsed != nil
                }
            }
            var allOK = true
            for await ok in group { allOK = allOK && ok }
            return allOK
        }
        #expect(results)
    }

    @Test func tripMapSnapshotKeyQuantizesSizeAndSeparatesLightAndDarkMode() {
        let input = LioTripMapInput(days: [
            LioTripMapInput.Day(
                number: 1,
                colorSlot: 0,
                points: [
                    .init(id: "s1", name: "Forbidden City", latitude: 39.9163, longitude: 116.3972, number: 1),
                    .init(id: "s2", name: "Jingshan Park", latitude: 39.9254, longitude: 116.3967, number: 2),
                ],
                segments: [.init(fromID: "s1", toID: "s2", label: "Walk 12 min")]
            ),
        ])
        let scene = LioTripMapScene(input, language: .english)

        // Sub-point size jitter quantizes into the same 4pt bucket and cache key.
        let keyA = LioTripMapSnapshotKey(scene: scene, size: CGSize(width: 358.2, height: 180.1), scale: 3, isDark: false)
        let keyB = LioTripMapSnapshotKey(scene: scene, size: CGSize(width: 359.1, height: 179.6), scale: 3, isDark: false)
        let keyDark = LioTripMapSnapshotKey(scene: scene, size: CGSize(width: 358.2, height: 180.1), scale: 3, isDark: true)
        #expect(keyA == keyB)
        #expect(keyA.cacheString == keyB.cacheString)
        #expect(keyA != keyDark)
        #expect(keyA.cacheString != keyDark.cacheString)
        #expect(keyA.cacheString.contains("|light|"))
        #expect(keyDark.cacheString.contains("|dark|"))

        // Non-finite or zero sizes clamp cleanly without crashing.
        let clamped = LioTripMapSnapshotKey.quantizedSize(CGSize(width: CGFloat.nan, height: 0))
        #expect(clamped.width >= 120 && clamped.height >= 80)
    }

    @Test func tripMapSnapshotLifecycleStateMachinePreventsCancelBeforeStartRace() async {
        // 1. Cancel before start: `cancel()` must not trigger `snapshotter.cancel()`, and `beginStart()` must decline.
        let preCancelled = LioTripMapSnapshotLifecycle()
        #expect(preCancelled.state == .idle)
        #expect(!preCancelled.cancel())
        #expect(preCancelled.state == .cancelled)
        #expect(!preCancelled.beginStart())
        #expect(!preCancelled.canRenderOverlay())
        #expect(!preCancelled.finishIfActive())

        // 2. Cancel while in flight: `cancel()` returns true once so `snapshotter.cancel()` fires, and overlay skips.
        let midCancelled = LioTripMapSnapshotLifecycle()
        #expect(midCancelled.beginStart())
        #expect(midCancelled.state == .started)
        #expect(midCancelled.canRenderOverlay())
        #expect(midCancelled.cancel())
        #expect(midCancelled.state == .cancelled)
        #expect(!midCancelled.cancel())
        #expect(!midCancelled.canRenderOverlay())
        #expect(!midCancelled.finishIfActive())

        // 3. Normal completion: `finishIfActive()` transitions `.started -> .completed` and later `cancel()` is a no-op.
        let completed = LioTripMapSnapshotLifecycle()
        #expect(completed.beginStart())
        #expect(completed.canRenderOverlay())
        #expect(completed.finishIfActive())
        #expect(completed.state == .completed)
        #expect(!completed.cancel())
        #expect(!completed.finishIfActive())

        // 4. Concurrent race stress: exactly one side wins the `.idle` transition with zero invalid states.
        for _ in 0..<32 {
            let gate = LioTripMapSnapshotLifecycle()
            let (started, cancelledActive) = await withTaskGroup(of: (Bool, Bool).self) { group in
                group.addTask { (gate.beginStart(), false) }
                group.addTask { (false, gate.cancel()) }
                var didStart = false
                var didCancelActive = false
                for await (s, c) in group {
                    didStart = didStart || s
                    didCancelActive = didCancelActive || c
                }
                return (didStart, didCancelActive)
            }
            // If `beginStart()` won, `cancel()` must have returned true; if `cancel()` won, `beginStart()` must be false.
            #expect(started == cancelledActive)
            #expect(gate.state == .cancelled)
        }
    }

    #if os(iOS)
    @MainActor @Test func tripMapSnapshotCacheAndOverlayRendererSupportLightAndDarkMode() throws {
        LioTripMapSnapshotCache.removeAll()
        #expect(LioTripMapSnapshotCache.countLimit == LioTripMapSnapshotCache.defaultCountLimit)
        #expect(LioTripMapSnapshotCache.totalCostLimit == LioTripMapSnapshotCache.defaultTotalCostLimit)

        let input = LioTripMapInput(days: [
            LioTripMapInput.Day(
                number: 1,
                colorSlot: 0,
                points: [
                    .init(id: "s1", name: "Forbidden City", latitude: 39.9163, longitude: 116.3972, number: 1),
                    .init(id: "s2", name: "Jingshan Park", latitude: 39.9254, longitude: 116.3967, number: 2),
                ],
                segments: [.init(fromID: "s1", toID: "s2", label: "Walk 12 min")]
            ),
        ])
        let scene = LioTripMapScene(input, language: .english)

        // Sub-point size jitter quantizes into the same cache key.
        let keyA = LioTripMapSnapshotKey(scene: scene, size: CGSize(width: 358.2, height: 180.1), scale: 3, isDark: false)
        let keyB = LioTripMapSnapshotKey(scene: scene, size: CGSize(width: 359.1, height: 179.6), scale: 3, isDark: false)
        let keyDark = LioTripMapSnapshotKey(scene: scene, size: CGSize(width: 358.2, height: 180.1), scale: 3, isDark: true)
        #expect(keyA == keyB)
        #expect(keyA != keyDark)

        // Snapshot options mirror MapKit POI exclusion and explicit dark/light trait collection.
        let darkOptions = LioTripMapSnapshotRenderer.snapshotOptions(
            for: scene,
            size: CGSize(width: 358, height: 180),
            scale: 2,
            isDark: true
        )
        #expect(darkOptions.pointOfInterestFilter == .excludingAll)
        #expect(darkOptions.traitCollection.userInterfaceStyle == .dark)

        let lightOptions = LioTripMapSnapshotRenderer.snapshotOptions(
            for: scene,
            size: CGSize(width: 358, height: 180),
            scale: 2,
            isDark: false
        )
        #expect(lightOptions.traitCollection.userInterfaceStyle == .light)

        // Overlay renderer produces valid composite images and round-trips through NSCache.
        let size = CGSize(width: 320, height: 180)
        let baseFormat = UIGraphicsImageRendererFormat()
        baseFormat.scale = 2
        let base = UIGraphicsImageRenderer(size: size, format: baseFormat).image { ctx in
            UIColor.systemBackground.setFill()
            ctx.fill(CGRect(origin: .zero, size: size))
        }
        let lightRendered = LioTripMapSnapshotRenderer.drawOverlay(
            on: base,
            size: size,
            scale: 2,
            scene: scene,
            isDark: false,
            palette: .resolve(isDark: false)
        ) { coord in
            CGPoint(x: coord.latitude > 39.92 ? 220 : 100, y: coord.latitude > 39.92 ? 60 : 120)
        }
        let darkRendered = LioTripMapSnapshotRenderer.drawOverlay(
            on: base,
            size: size,
            scale: 2,
            scene: scene,
            isDark: true,
            palette: .resolve(isDark: true)
        ) { coord in
            CGPoint(x: coord.latitude > 39.92 ? 220 : 100, y: coord.latitude > 39.92 ? 60 : 120)
        }
        #expect(lightRendered.size == size)
        #expect(darkRendered.size == size)

        LioTripMapSnapshotCache.store(lightRendered, for: keyA)
        LioTripMapSnapshotCache.store(darkRendered, for: keyDark)
        #expect(LioTripMapSnapshotCache.image(for: keyB) === lightRendered)
        #expect(LioTripMapSnapshotCache.image(for: keyDark) === darkRendered)
        LioTripMapSnapshotCache.removeAll()
    }
    #endif

    // MARK: - Source-level structural regression guards

    @Test func sourceGuardsPreventRegressionsAcrossToolsPicksTodayMapMeStoryAndFormatters() throws {
        func read(_ relativePath: String) throws -> String {
            try String(contentsOf: Self.sourcesRoot.appendingPathComponent(relativePath), encoding: .utf8)
        }

        // 1. LioToolsView must read travel profile from memory cache in body and warm asynchronously.
        let tools = try read("LioToolsView.swift")
        #expect(tools.contains("context.cachedTravelProfile("))
        #expect(tools.contains("context.warmTravelProfile()"))
        #expect(!tools.contains("context.travelProfile("))

        // 2. LioPicksView must use LazyVStack and cached travel profile; LioPlaceThumbnailCache must use NSCache.
        let picks = try read("Picks/LioPicksView.swift")
        #expect(picks.contains("LazyVStack(alignment: .leading, spacing: LioTheme.Spacing.md)"))
        #expect(picks.contains("LazyVStack(alignment: .leading, spacing: LioTheme.Spacing.xs)"))
        #expect(!picks.contains("LioTravelProfileSource.self)?.read("))

        let picksCards = try read("Picks/LioPicksCardViews.swift")
        #expect(picksCards.contains("NSCache<NSString, UIImage>"))
        #expect(picksCards.contains(".task(id: cacheKey)"))

        // 2b. Sign-out / expiry / recovery paths must clear `LioTravelProfileSource` memory cache, and
        // `cachedProfile` must use pre-normalized keys (0 syscalls in body).
        let travelProfile = try read("LioTravelProfile.swift")
        let cachedProfileStart = try #require(travelProfile.range(of: "func cachedProfile("))
        let readProfileStart = try #require(travelProfile.range(of: "func readProfile("))
        let cachedProfileSlice = String(travelProfile[cachedProfileStart.lowerBound..<readProfileStart.lowerBound])
        #expect(!cachedProfileSlice.contains("normalizedKey("))
        #expect(!cachedProfileSlice.contains("resolvingSymlinksInPath"))

        let appRoot = Self.shellRoot.deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("App")
        let demoBetaApp = try String(contentsOf: appRoot.appendingPathComponent("DemoBetaApp.swift"), encoding: .utf8)
        #expect(demoBetaApp.components(separatedBy: "LioTravelProfileSource.invalidateMemoryCache()").count - 1 >= 2)
        let probeApp = try String(contentsOf: appRoot.appendingPathComponent("CJProbeApp.swift"), encoding: .utf8)
        #expect(probeApp.components(separatedBy: "LioTravelProfileSource.invalidateMemoryCache()").count - 1 >= 2)

        // 3. Plan E (Build 109 WS-4): Trips -> Now scrolling list removes the always-on mini-map entirely
        //    (neither live MapKit nor snapshot runs on the first screen), deferring MapKit to the expandable overlay.
        let tripHome = try read("LioTripHomeView.swift")
        let todayContentStart = try #require(tripHome.range(of: "private func todayContent("))
        let todayUpNextStart = try #require(tripHome.range(of: "private func todayUpNextCard("))
        let todayContentSlice = String(tripHome[todayContentStart.lowerBound..<todayUpNextStart.lowerBound])
        #expect(!todayContentSlice.contains("LioMapKitTripLayer()"))
        #expect(!todayContentSlice.contains("LioTripMapSnapshotView("))
        #expect(!tripHome.contains("private func todayMapCard("))
        #expect(tripHome.contains("fullscreenMapOverlay(list: list)"))

        let todayMapFile = try read("Redesign/LioTodayMap.swift")
        let cardStructRange = try #require(todayMapFile.range(of: "struct LioTodayMapCard: View"))
        let screenStructRange = try #require(todayMapFile.range(of: "struct LioTodayMapScreen: View"))
        let cardSlice = String(todayMapFile[cardStructRange.lowerBound..<screenStructRange.lowerBound])
        #expect(cardSlice.contains("LioTripMapSnapshotView("))
        #expect(!cardSlice.contains(".content(scene:"))

        let snapshotView = try read("LioTripMapSnapshotView.swift")
        #expect(snapshotView.contains("MKMapSnapshotter"))
        #expect(snapshotView.contains("NSCache<NSString, UIImage>"))
        #expect(snapshotView.contains("pointOfInterestFilter = .excludingAll"))
        #expect(snapshotView.contains("UITraitCollection(userInterfaceStyle:"))
        #expect(snapshotView.contains("LioTripMapSnapshotLifecycle"))
        #expect(snapshotView.contains("guard measuredSize.width > 1, measuredSize.height > 1 else { return nil }"))
        #expect(snapshotView.contains("guard let key else { return }"))

        // 4. LioMeStory must not nest GeometryReader + ViewThatFits + .mask.
        let meStory = try read("LioMeStory.swift")
        #expect(!meStory.contains("GeometryReader"))
        #expect(!meStory.contains("ViewThatFits"))
        #expect(!meStory.contains(".mask("))

        // 5. Bundled static caches exist for arrival rules, business guides, and transport hubs.
        #expect(try read("LioArrivalRules.swift").contains("private static let cachedBundled"))
        #expect(try read("LioTripBusiness.swift").components(separatedBy: "private static let cachedBundled").count - 1 == 3)
        #expect(try read("LioTransportHubs.swift").contains("private static let cachedBundled"))

        // 6. No inline DateFormatter()/ISO8601DateFormatter()/NumberFormatter() outside LioCachedFormatters.swift.
        let enumerator = try #require(FileManager.default.enumerator(at: Self.sourcesRoot, includingPropertiesForKeys: nil))
        var inlineFormatterHits: [String] = []
        let patterns = ["DateFormatter()", "ISO8601DateFormatter()", "NumberFormatter()"]
        for case let file as URL in enumerator where file.pathExtension == "swift" {
            guard file.lastPathComponent != "LioCachedFormatters.swift" else { continue }
            let text = try String(contentsOf: file, encoding: .utf8)
            for pattern in patterns where text.contains(pattern) {
                inlineFormatterHits.append("\(file.lastPathComponent): \(pattern)")
            }
        }
        #expect(inlineFormatterHits.isEmpty, "Inline formatter allocations found: \(inlineFormatterHits)")
    }
}
