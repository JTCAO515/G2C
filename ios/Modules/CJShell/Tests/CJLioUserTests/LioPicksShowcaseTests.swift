import Foundation
import Testing
@testable import CJLioUser

struct LioPicksShowcaseTests {
    private func dayDate(_ year: Int, _ month: Int, _ day: Int, hour: Int = 12) -> Date {
        let components = DateComponents(
            calendar: LioHotelSearch.calendar,
            timeZone: LioHotelSearch.calendar.timeZone,
            year: year,
            month: month,
            day: day,
            hour: hour
        )
        return LioHotelSearch.calendar.date(from: components)!
    }

    private func sampleCatalog() -> LioPlaceCatalog {
        let library = Data(#"""
        {
          "version": "g2c-places-app.1",
          "places": [
            {"id":"h1","city":"shanghai","category":"hotel","kind":"hotel","tier":"main","rank":1,"name_zh":"上海甲酒店","name_en":"Alpha Hotel","star":null,"accepts_foreigners":true,"price_band":"500-1000","intro_short_zh":"安静院落","intro_short_en":"Quiet courtyard stay"},
            {"id":"h2","city":"shanghai","category":"hotel","kind":"hotel","tier":"main","rank":2,"name_zh":"上海乙酒店","name_en":"Beta Hotel","star":4,"accepts_foreigners":true,"price_band":"1000-2000"},
            {"id":"f1","city":"shanghai","category":"food","kind":"restaurant","tier":"main","rank":1,"name_zh":"老街小笼","name_en":"Old Lane Dumplings","intro_short_zh":"现包小笼包","intro_short_en":"Fresh steamed dumplings"},
            {"id":"s1","city":"beijing","category":"attraction","kind":"history","tier":"main","rank":1,"name_zh":"八达岭长城","name_en":"Badaling Great Wall","thumb":"pl_bj_badaling_thumb.png","visit_minutes":150,"ticket":{"booking":"required"}},
            {"id":"s2","city":"beijing","category":"attraction","kind":"park","tier":"main","rank":2,"name_zh":"地坛公园","name_en":"Ditan Park","visit_minutes":60}
          ]
        }
        """#.utf8)
        return LioPlaceCatalog(library: library, developmentPack: nil)
    }

    // MARK: - City & Category Route Linking

    @Test func showcaseRoutesPreserveCityAndCategoryAndRoundTripThroughRegistry() throws {
        #expect(LioPicksNavigation.showcaseCategories == [.hotels, .food, .sights])

        let seeAllWithCity = try #require(LioPicksNavigation.seeAllRoute(city: "  Shanghai  "))
        let resolvedSeeAll = LioToolRegistry.picksDestination(for: seeAllWithCity)
        #expect(resolvedSeeAll.category == .forYou)
        #expect(resolvedSeeAll.city == "shanghai")

        let seeAllNil = try #require(LioPicksNavigation.seeAllRoute(city: "   "))
        let resolvedSeeAllNil = LioToolRegistry.picksDestination(for: seeAllNil)
        #expect(resolvedSeeAllNil.category == .forYou)
        #expect(resolvedSeeAllNil.city == nil)

        for category in LioPicksNavigation.showcaseCategories {
            let more = try #require(LioPicksNavigation.seeMoreRoute(category: category, city: "Beijing"))
            let destination = LioToolRegistry.picksDestination(for: more)
            #expect(destination.category == category)
            #expect(destination.city == "beijing")

            let moreAll = try #require(LioPicksNavigation.seeMoreRoute(category: category, city: nil))
            let destinationAll = LioToolRegistry.picksDestination(for: moreAll)
            #expect(destinationAll.category == category)
            #expect(destinationAll.city == nil)
        }
    }

    @Test func defaultShowcaseCityFollowsTripCityAndRespectsManualOverride() {
        // Follows known trip city when user has not manually chosen one.
        #expect(LioPicksNavigation.defaultShowcaseCity(
            manualCity: nil,
            hasManualSelection: false,
            tripCityID: "Shanghai"
        ) == "shanghai")

        // Unknown trip city falls back cleanly to All cities (`nil`).
        #expect(LioPicksNavigation.defaultShowcaseCity(
            manualCity: nil,
            hasManualSelection: false,
            tripCityID: "unknown-city"
        ) == nil)

        // Manual choice overrides trip city, including choosing "All cities" (`nil`).
        #expect(LioPicksNavigation.defaultShowcaseCity(
            manualCity: "beijing",
            hasManualSelection: true,
            tripCityID: "shanghai"
        ) == "beijing")
        #expect(LioPicksNavigation.defaultShowcaseCity(
            manualCity: nil,
            hasManualSelection: true,
            tripCityID: "shanghai"
        ) == nil)
    }

    // MARK: - 474 Bundled Place Thumbnails (.png manifest -> .jpg asset) & Safe Fallback

    @Test func all474BundledPlaceThumbsResolveToNonEmptyBundledJpegs() throws {
        let catalog = LioPicksCatalog(base: .current, overlay: nil)
        let entries = catalog.base.entries
        #expect(entries.count == 694)
        let thumbEntries = entries.filter { $0.place.thumb != nil }
        #expect(thumbEntries.count == 474)
        #expect(thumbEntries.allSatisfy { LioPlaceThumbnailResolver.isValidFilename($0.place.thumb) })

        for entry in thumbEntries {
            let resolved = try #require(
                LioPlaceThumbnailResolver.bundled.url(for: entry.place),
                "missing bundled JPEG thumbnail for \(entry.place.id)"
            )
            #expect(resolved.lastPathComponent == "\(entry.place.id)_thumb.jpg")
            #expect(resolved.pathExtension == "jpg")
            let header = try Data(contentsOf: resolved).prefix(2)
            #expect(header == Data([0xFF, 0xD8]), "not a JPEG: \(resolved.lastPathComponent)")
        }

        // Core Picks categories reflect all 25 curated cities (694 bundled App places).
        #expect(catalog.base.hotels.count == 120)
        #expect(catalog.items(category: .food).count == 65)
        #expect(catalog.items(category: .sights).count == 325)

        // Missing or unbundled filename still safely falls back to nil.
        #expect(LioPlaceThumbnailResolver.bundled.url(forFilename: "pl_zz_missing_thumb.png") == nil)
    }

    @Test func thumbnailResolverMapsPngManifestToJpgAndRejectsTraversalOrInvalidAssets() throws {
        let tempRoot = FileManager.default.temporaryDirectory
            .appendingPathComponent("g2c-picks-thumb-tests-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: tempRoot, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: tempRoot) }

        // Minimal JPEG header bytes (non-empty regular file)
        let jpegBytes = Data([0xFF, 0xD8, 0xFF, 0xE0, 0x00, 0x10, 0x4A, 0x46, 0x49, 0x46, 0x00, 0x01])
        let validURL = tempRoot.appendingPathComponent("pl_bj_badaling_thumb.jpg")
        try jpegBytes.write(to: validURL)

        let emptyURL = tempRoot.appendingPathComponent("pl_bj_empty_thumb.jpg")
        try Data().write(to: emptyURL)

        let pngOnlyURL = tempRoot.appendingPathComponent("pl_bj_png_only_thumb.png")
        try Data([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]).write(to: pngOnlyURL)

        let outsideFile = tempRoot.deletingLastPathComponent()
            .appendingPathComponent("g2c-picks-outside-\(UUID().uuidString).jpg")
        try jpegBytes.write(to: outsideFile)
        defer { try? FileManager.default.removeItem(at: outsideFile) }
        let escapingLink = tempRoot.appendingPathComponent("pl_bj_escape_thumb.jpg")
        try FileManager.default.createSymbolicLink(at: escapingLink, withDestinationURL: outsideFile)

        let resolver = LioPlaceThumbnailResolver(bundles: [], directory: tempRoot)
        #expect(LioPlaceThumbnailResolver.bundledFilename(for: "pl_bj_badaling_thumb.png") == "pl_bj_badaling_thumb.jpg")
        let hit = try #require(resolver.url(forFilename: "pl_bj_badaling_thumb.png"))
        #expect(hit.lastPathComponent == "pl_bj_badaling_thumb.jpg")
        #expect(resolver.url(forFilename: "pl_bj_empty_thumb.png") == nil)
        #expect(resolver.url(forFilename: "pl_bj_missing_thumb.png") == nil)
        #expect(resolver.url(forFilename: "pl_bj_png_only_thumb.png") == nil)
        #expect(resolver.url(forFilename: "pl_bj_escape_thumb.png") == nil)

        // Rejects path traversal, absolute paths, uppercase/spaces, hidden files, and non-PNG manifest inputs.
        for bad in [
            "",
            "   ",
            "../pl_bj_badaling_thumb.png",
            "/etc/passwd.png",
            "subdir/pl_bj_badaling_thumb.png",
            "a\\b.png",
            ".hidden.png",
            "pl_bj_badaling_thumb.jpg",
            "PL_BJ_BADALING_THUMB.PNG",
            "pl bj badaling.png",
        ] {
            #expect(!LioPlaceThumbnailResolver.isValidFilename(bad), "expected invalid: \(bad)")
            #expect(LioPlaceThumbnailResolver.bundledFilename(for: bad) == nil, "expected nil mapped name: \(bad)")
            #expect(resolver.url(forFilename: bad) == nil, "expected nil URL: \(bad)")
        }
    }

    // MARK: - Three-Badge Isolation, Expired Verification & Honest Card Model

    @Test func cardModelIsolatesThreeBadgesAndHidesExpiredVerification() throws {
        let overlay = try LioPicksOverlay.decode(from: Data(#"""
        {
          "schema": "g2c-picks-overlay.1",
          "generated_on": "2026-12-22",
          "entries": {
            "h1": {
              "editorial_recommended": true,
              "editorial_reason": "Quiet courtyard near Old Town",
              "facts": {
                "english_front_desk": {
                  "status": "satisfied",
                  "hours": "07:00-22:00",
                  "verified_on": "2026-12-01",
                  "review_due_on": "2026-12-22",
                  "source_url": "https://example.com/h1"
                },
                "noise_level": {
                  "status": "unsatisfied",
                  "reason": "Street-facing rooms hear morning traffic",
                  "verified_on": "2026-12-01",
                  "review_due_on": "2026-12-22",
                  "source_url": null
                }
              }
            }
          }
        }
        """#.utf8))
        let catalog = LioPicksCatalog(base: sampleCatalog(), overlay: overlay)
        let match = LioPersonalMatch(
            summaryEN: "Matches your quiet preference",
            summaryZH: "符合你的安静偏好",
            score: 0.9,
            reasons: ["Quiet"]
        )
        let h1 = try #require(catalog.item(id: "h1", personalMatch: match))
        let h2 = try #require(catalog.item(id: "h2", personalMatch: match))

        // On review_due_on: all three badges coexist independently; trade-off cites verified unsatisfied fact.
        let dueModel = LioPicksCardModel.make(item: h1, category: .hotels, language: .english, asOf: dayDate(2026, 12, 22))
        #expect(dueModel.hasEditorialBadge)
        #expect(dueModel.hasVerifiedBadge)
        #expect(dueModel.verifiedBadgeDay == LioCalendarDay(isoDate: "2026-12-01"))
        #expect(dueModel.personalMatch == match)
        #expect(dueModel.starRating == nil)
        #expect(dueModel.summaryText == "Quiet courtyard near Old Town")
        #expect(dueModel.tradeOffLine == "Trade-off: Street-facing rooms hear morning traffic")
        #expect(dueModel.cta == .viewHotel)

        // One day later: Verified by Lio disappears, trade-off tied to expired fact disappears, editorial & match remain.
        let expiredModel = LioPicksCardModel.make(item: h1, category: .hotels, language: .english, asOf: dayDate(2026, 12, 23))
        #expect(expiredModel.hasEditorialBadge)
        #expect(!expiredModel.hasVerifiedBadge)
        #expect(expiredModel.verifiedBadgeDay == nil)
        #expect(expiredModel.hasExpiredVerification)
        #expect(expiredModel.verifiedFacts.isEmpty)
        #expect(expiredModel.tradeOffLine == nil)
        #expect(expiredModel.personalMatch == match)

        // Personal match alone never creates Lio Recommended or Verified by Lio.
        let matchOnly = LioPicksCardModel.make(item: h2, category: .hotels, language: .english, asOf: dayDate(2026, 12, 22))
        #expect(!matchOnly.hasEditorialBadge)
        #expect(!matchOnly.hasVerifiedBadge)
        #expect(matchOnly.personalMatch == match)
        #expect(matchOnly.starRating == 4)
        #expect(matchOnly.tradeOffLine == nil)
    }

    @Test func bundledHotelsNeverFabricateStarsBadgesOrTradeOffs() {
        let catalog = LioPicksCatalog(base: .current, overlay: nil)
        let today = dayDate(2026, 12, 23)
        let hotels = catalog.items(category: .hotels, asOf: today)
        #expect(hotels.count == 120)
        var bundledThumbCount = 0
        for item in hotels {
            let model = LioPicksCardModel.make(item: item, category: .hotels, language: .english, asOf: today)
            #expect(model.starRating == nil)
            #expect(!model.hasEditorialBadge)
            #expect(!model.hasVerifiedBadge)
            #expect(model.verifiedFacts.isEmpty)
            #expect(model.personalMatch == nil)
            #expect(model.tradeOffLine == nil)
            if item.place.thumb != nil {
                bundledThumbCount += 1
                #expect(model.thumbnailURL?.lastPathComponent == "\(item.place.id)_thumb.jpg")
            } else {
                #expect(model.thumbnailURL == nil)
            }
        }
        #expect(bundledThumbCount == 39)
    }

    @Test func sceneCTAsDurationFilterPreviewCapAndAlternativeTagsAreHonest() throws {
        let catalog = LioPicksCatalog(base: sampleCatalog(), overlay: nil)
        let today = dayDate(2026, 12, 23)

        let food = try #require(catalog.item(id: "f1"))
        #expect(LioPicksCardModel.make(item: food, category: .food, language: .english, asOf: today).cta == .helpMeOrder)

        let sight = try #require(catalog.item(id: "s1"))
        let notInTrip = LioPicksCardModel.make(item: sight, category: .sights, language: .english, asOf: today, tripPresence: .notInTrip)
        #expect(notInTrip.cta == .viewSight)
        #expect(notInTrip.tradeOffLine == "Trade-off: Advance booking required")

        let inToday = LioPicksCardModel.make(item: sight, category: .sights, language: .english, asOf: today, tripPresence: .inToday)
        #expect(inToday.cta == .viewInToday)

        let otherDay = LioPicksCardModel.make(item: sight, category: .sights, language: .english, asOf: today, tripPresence: .inTripOtherDay)
        #expect(otherDay.cta == .viewInTrips)

        // TripPresence distinguishes today vs another day and ignores blank nameEN values.
        let todayDay = LioTripDay(date: today)
        let tomorrowDay = todayDay.adding(days: 1)
        let blankNameStop = LioTravelProfile.Stop(day: todayDay, time: "10:00", nameZH: "其他地点", nameEN: "   ")
        #expect(LioPicksNavigation.tripPresence(for: sight.place, stops: [blankNameStop], today: todayDay) == .notInTrip)

        let tomorrowStop = LioTravelProfile.Stop(day: tomorrowDay, time: "10:00", nameZH: "八达岭长城", nameEN: "Badaling Great Wall")
        #expect(LioPicksNavigation.tripPresence(for: sight.place, stops: [tomorrowStop], today: todayDay) == .inTripOtherDay)

        let todayStop = LioTravelProfile.Stop(day: todayDay, time: "09:00", nameZH: "八达岭长城", nameEN: nil)
        #expect(LioPicksNavigation.tripPresence(for: sight.place, stops: [tomorrowStop, todayStop], today: todayDay) == .inToday)

        let altSight = try #require(catalog.item(id: "s2"))
        #expect(LioPicksCardModel.alternativeTag(for: altSight, comparedTo: sight, language: .english) == "A quicker stop")

        let h1 = try #require(catalog.item(id: "h1"))
        let h2 = try #require(catalog.item(id: "h2"))
        #expect(LioPicksCardModel.alternativeTag(for: h2, comparedTo: h1, language: .english) == "Higher guide tier")
        #expect(LioPicksCardModel.alternativeTag(for: h1, comparedTo: h2, language: .chinese) == "参考价位更低")

        #expect(catalog.offersVisitDuration(for: .sights, city: "beijing"))
        #expect(!catalog.offersVisitDuration(for: .food, city: "shanghai"))
        #expect(LioPicksNavigation.DurationFilter.underHour.matches(visitMinutes: 60))
        #expect(!LioPicksNavigation.DurationFilter.underHour.matches(visitMinutes: 150))
        #expect(LioPicksNavigation.DurationFilter.overTwoHours.matches(visitMinutes: 150))

        // Preview cap clamps to at most 5 items.
        let realSights = LioPicksCatalog(base: .current, overlay: nil).items(category: .sights, asOf: today)
        #expect(LioPicksNavigation.previewItems(from: realSights).count == 5)
        #expect(LioPicksNavigation.previewItems(from: realSights, limit: 10).count == 5)
        #expect(LioPicksNavigation.previewItems(from: realSights, limit: 3).count == 3)
    }

    // MARK: - Real LioPlaces.v1.json Kinds & 7-Language Localization

    @Test func allRealPlaceKindsHaveLocalizedLabelsWithoutUnderscoresInSevenLanguages() {
        let catalog = LioPicksCatalog(base: .current, overlay: nil)
        let foodKinds = Set(catalog.items(category: .food).compactMap(\.place.kind))
        #expect(foodKinds == [
            "local_cuisine", "western", "halal", "vegetarian", "international_brand",
            "local_restaurant", "regional_chinese", "time_honored_snack", "fine_dining", "hotel_dining",
        ])

        let allKinds = Set(catalog.base.entries.compactMap(\.place.kind))
        #expect(!allKinds.isEmpty)
        for language in LioLanguage.allCases {
            for kind in allKinds {
                let label = LioPicksCopy.kindLabel(kind, language)
                #expect(!label.isEmpty, "empty label for \(kind) in \(language.bcp47)")
                #expect(!label.contains("_"), "raw snake_case leaked for \(kind) in \(language.bcp47): \(label)")
            }
            // Verify food kinds are distinct in English and Chinese.
            #expect(Set(foodKinds.map { LioPicksCopy.kindLabel($0, language) }).count == foodKinds.count,
                    "duplicate food kind label in \(language.bcp47)")
        }
    }

    @Test func picksCopySupportsAllSevenLanguages() {
        for language in LioLanguage.allCases {
            #expect(!LioPicksCopy.picksTitle(language).isEmpty)
            #expect(!LioPicksCopy.seeAll(language).isEmpty)
            #expect(!LioPicksCopy.allCities(language).isEmpty)
            #expect(!LioPicksCopy.illustration(language).isEmpty)
            #expect(!LioPicksCopy.lioRecommended(language).isEmpty)
            #expect(!LioPicksCopy.verifiedByLio(language).isEmpty)
            #expect(!LioPicksCopy.bestMatchForYou(language).isEmpty)
            #expect(!LioPicksCopy.detailsPendingVerification(language).isEmpty)
            #expect(!LioPicksCopy.verificationExpired(language).isEmpty)
            #expect(!LioPicksCopy.noStarInformation(language).isEmpty)
            #expect(!LioPicksCopy.guideRangesOnly(language).isEmpty)
            #expect(!LioPicksCopy.emptyHotelsLibrary(language).isEmpty)
            #expect(!LioPicksCopy.emptyHotelsFiltered(language).isEmpty)
            #expect(!LioPicksCopy.emptyPicksFiltered(language).isEmpty)
            #expect(!LioPicksCopy.changeFilters(language).isEmpty)
            for cta in [LioPicksCTA.viewHotel, .helpMeOrder, .viewInToday, .viewInTrips, .viewSight, .previewPick] {
                #expect(!LioPicksCopy.ctaTitle(cta, language).isEmpty)
            }
            for category in LioPicksCategory.allCases {
                #expect(!LioPicksCopy.seeMore(for: category, language).isEmpty)
            }
            for band in LioPlaceCatalog.PriceBand.allCases {
                #expect(!LioPicksCopy.guidePrice(band, language).isEmpty)
            }
            if language != .english {
                #expect(LioPicksCopy.picksTitle(language) != LioPicksCopy.picksTitle(.english))
                #expect(LioPicksCopy.seeMore(for: .hotels, language) != LioPicksCopy.seeMore(for: .hotels, .english))
                #expect(LioPicksCopy.verifiedByLio(language) != LioPicksCopy.verifiedByLio(.english))
                #expect(LioPicksCopy.detailsPendingVerification(language) != LioPicksCopy.detailsPendingVerification(.english))
                #expect(LioPicksCopy.ctaTitle(.viewHotel, language) != LioPicksCopy.ctaTitle(.viewHotel, .english))
            }
        }
    }

    @Test func all25CitiesHaveLocalizedLabelsAcrossEightLanguagesWithoutLatinFallback() {
        let all25 = [
            "beijing", "shanghai", "guangzhou", "shenzhen", "chengdu", "chongqing", "xian",
            "hangzhou", "suzhou", "nanjing", "xiamen", "guilin", "kunming", "qingdao",
            "zhangjiajie", "lijiang", "dali", "jiuzhaigou", "wuhan",
            "harbin", "sanya", "dunhuang", "huangshan", "tianjin", "foshan",
        ]
        let hasASCIIOnly: (String) -> Bool = { s in
            s.unicodeScalars.allSatisfy { $0.isASCII }
        }
        for cityID in all25 {
            let enLabel = LioPicksCopy.cityLabel(id: cityID, .english)
            let zhLabel = LioPicksCopy.cityLabel(id: cityID, .chinese)
            #expect(!enLabel.isEmpty && !zhLabel.isEmpty)
            #expect(!hasASCIIOnly(zhLabel), "zh cityLabel fell back to ASCII for \(cityID): \(zhLabel)")
            for language in LioLanguage.allCases {
                let label = LioPicksCopy.cityLabel(id: cityID, language)
                #expect(!label.isEmpty, "empty cityLabel for \(cityID) in \(language.bcp47)")
                if language == .japanese || language == .korean || language == .russian {
                    #expect(!hasASCIIOnly(label), "\(language.bcp47) cityLabel fell back to Latin English for \(cityID): \(label)")
                    #expect(label != enLabel, "\(language.bcp47) cityLabel copied EN verbatim for \(cityID): \(label)")
                }
            }
        }
    }

    @MainActor @Test func hotelsSmartSortMatchesAcrossCatalogAndSelectionEntryPoints() throws {
        let overlay = try LioPicksOverlay.decode(from: Data(#"""
        {
          "schema": "g2c-picks-overlay.1",
          "generated_on": "2026-12-22",
          "entries": {
            "h2": {
              "editorial_recommended": true,
              "editorial_reason": "Editorial pick",
              "facts": {
                "english_front_desk": {
                  "status": "satisfied",
                  "hours": "24h",
                  "verified_on": "2026-12-01",
                  "review_due_on": "2027-01-01",
                  "source_url": null
                }
              }
            }
          }
        }
        """#.utf8))
        let catalog = LioPicksCatalog(base: sampleCatalog(), overlay: overlay)
        let today = dayDate(2026, 12, 22)

        let fromItems = catalog.items(category: .hotels, city: "shanghai", sort: .smart, language: .english, asOf: today, content: nil)
        let fromHotelItems = catalog.hotelItems(selection: {
            var s = LioStaySelection()
            s.filter.city = "shanghai"
            return s
        }(), language: .english, asOf: today, content: nil)
        #expect(fromItems.map(\.id) == ["h2", "h1"])
        #expect(fromHotelItems.map(\.id) == fromItems.map(\.id))

        // Direct promotion rule lifts editorial/verified ahead of unverified while keeping relative order.
        let h1 = try #require(catalog.item(id: "h1"))
        let h2 = try #require(catalog.item(id: "h2"))
        #expect(LioPicksCatalog.promotingEditorialAndVerified([h1, h2], asOf: today).map(\.id) == ["h2", "h1"])
        // Expired verification still preserves editorialRecommended ahead of h1.
        let expired = dayDate(2027, 1, 2)
        #expect(LioPicksCatalog.promotingEditorialAndVerified([h1, h2], asOf: expired).map(\.id) == ["h2", "h1"])
    }

    // MARK: - Build 105 #3593 Polish Tests

    @Test func carouselLayoutFitsTwoFullEqualWidthCardsAcrossStandardIPhones() {
        let spacing = LioPicksCarouselLayout.interCardSpacing
        let padding = LioPicksCarouselLayout.horizontalPadding
        for screenWidth in [375.0, 390.0, 393.0, 402.0, 430.0, 440.0] {
            let container = screenWidth - padding * 2
            let cardWidth = LioPicksCarouselLayout.cardWidth(screenWidth: screenWidth)
            #expect(cardWidth >= LioPicksCarouselLayout.minStandardCardWidth, "screenWidth=\(screenWidth)")
            // Two full equal-width cards + spacing must fit inside the container with zero clipping.
            #expect(cardWidth * 2 + spacing <= container, "clipped on screenWidth=\(screenWidth)")
            // And occupy the full width within 1pt rounding.
            #expect(container - (cardWidth * 2 + spacing) <= 2, "wasted space on screenWidth=\(screenWidth)")
        }
        // Safe fallback when containerWidth is not yet measured.
        let fallbackWidth = LioPicksCarouselLayout.cardWidth(containerWidth: 0)
        #expect(fallbackWidth == LioPicksCarouselLayout.cardWidth(screenWidth: LioPicksCarouselLayout.defaultScreenWidth))
        // Accessibility text size uses wider single-card cap.
        let axWidth = LioPicksCarouselLayout.cardWidth(containerWidth: 358, isAccessibilitySize: true)
        #expect(axWidth == LioPicksCarouselLayout.accessibilityCardWidth)
    }

    @Test func previewCardThreePartFieldsAndGeneralFilterRecommendedOnlyWorkHonestly() throws {
        let overlay = try LioPicksOverlay.decode(from: Data(#"""
        {
          "schema": "g2c-picks-overlay.1",
          "generated_on": "2026-12-23",
          "entries": {
            "f1": {
              "editorial_recommended": true,
              "editorial_reason": "Hand-pleated dumplings off Old Town lane",
              "facts": {}
            }
          }
        }
        """#.utf8))
        let catalog = LioPicksCatalog(base: sampleCatalog(), overlay: overlay)
        let today = dayDate(2026, 12, 23)

        let h1 = try #require(catalog.item(id: "h1"))
        let h1Model = LioPicksCardModel.make(item: h1, category: .hotels, language: .english, asOf: today)
        #expect(h1Model.previewKeyInfo == "Hotel · Shanghai · ¥500–1,000")
        #expect(h1Model.previewIntro == "Quiet courtyard stay")
        #expect(h1Model.previewCoverTag == "Guide ¥500–1,000")
        #expect(!h1Model.hasEditorialBadge)

        let f1 = try #require(catalog.item(id: "f1"))
        let f1Model = LioPicksCardModel.make(item: f1, category: .food, language: .english, asOf: today)
        #expect(f1Model.previewKeyInfo == "Restaurant · Shanghai")
        #expect(f1Model.previewIntro == "Hand-pleated dumplings off Old Town lane")
        #expect(f1Model.hasEditorialBadge)

        let s1 = try #require(catalog.item(id: "s1"))
        let s1Model = LioPicksCardModel.make(item: s1, category: .sights, language: .english, asOf: today)
        #expect(s1Model.previewKeyInfo == "Historic site · Beijing · 2.5 hrs")
        #expect(s1Model.previewCoverTag == "2.5 hrs")

        // General filter helper strictly filters recommendedOnly / kind / duration.
        let sights = catalog.items(category: .sights, asOf: today)
        #expect(LioPicksNavigation.filterGeneralItems(sights, category: .sights, kind: nil, duration: .any, recommendedOnly: false).map(\.id) == ["s1", "s2"])
        #expect(LioPicksNavigation.filterGeneralItems(sights, category: .sights, kind: nil, duration: .underHour, recommendedOnly: false).map(\.id) == ["s2"])
        #expect(LioPicksNavigation.filterGeneralItems(sights, category: .sights, kind: "history", duration: .any, recommendedOnly: false).map(\.id) == ["s1"])
        #expect(LioPicksNavigation.filterGeneralItems(sights, category: .sights, kind: nil, duration: .any, recommendedOnly: true).isEmpty)

        let food = catalog.items(category: .food, asOf: today)
        #expect(LioPicksNavigation.filterGeneralItems(food, category: .food, kind: nil, duration: .any, recommendedOnly: true).map(\.id) == ["f1"])
    }

    @Test func newFilterCopySupportsAllSevenLanguages() {
        for language in LioLanguage.allCases {
            #expect(!LioPicksCopy.priceLabel(language).isEmpty)
            #expect(!LioPicksCopy.recommendedOnlyFilter(language).isEmpty)
            #expect(!LioPicksCopy.searchLabel(language).isEmpty)
            #expect(!LioPicksCopy.clearSearchLabel(language).isEmpty)
            #expect(!LioPicksCopy.doneLabel(language).isEmpty)
            #expect(!LioPicksCopy.browseCityPicks(city: LioPicksCopy.cityLabel(id: "shanghai", language), language).isEmpty)
            if language != .english {
                #expect(LioPicksCopy.searchLabel(language) != LioPicksCopy.searchLabel(.english))
                #expect(LioPicksCopy.doneLabel(language) != LioPicksCopy.doneLabel(.english))
                #expect(LioPicksCopy.recommendedOnlyFilter(language) != LioPicksCopy.recommendedOnlyFilter(.english))
            }
        }
        #expect(LioPicksCopy.recommendedOnlyFilter(.chinese) == "仅看 Lio 推荐")
    }

    @Test func forYouIgnoresCrossTabRecommendedOnlyAndSortState() throws {
        let overlay = try LioPicksOverlay.decode(from: Data(#"""
        {
          "schema": "g2c-picks-overlay.1",
          "generated_on": "2026-12-23",
          "entries": {
            "f1": {
              "editorial_recommended": true,
              "editorial_reason": "Hand-pleated dumplings off Old Town lane",
              "facts": {}
            }
          }
        }
        """#.utf8))
        let catalog = LioPicksCatalog(base: sampleCatalog(), overlay: overlay)
        let today = dayDate(2026, 12, 23)

        // Pure helpers isolate `.forYou` (no filter bar) while preserving state on filterable tabs.
        #expect(LioPicksNavigation.effectiveSort(.name, for: .forYou) == .smart)
        #expect(LioPicksNavigation.effectiveRecommendedOnly(true, for: .forYou) == false)
        for category in LioPicksNavigation.showcaseCategories {
            #expect(LioPicksNavigation.effectiveSort(.name, for: category) == .name)
            #expect(LioPicksNavigation.effectiveSort(.smart, for: category) == .smart)
            #expect(LioPicksNavigation.effectiveRecommendedOnly(true, for: category) == true)
            #expect(LioPicksNavigation.effectiveRecommendedOnly(false, for: category) == false)
        }

        // Simulate enabling `recommendedOnly = true` and `sort = .name` on Hotels/Food/Sights,
        // then switching back to `For you`: `For you` must keep smart sort and show non-editorial items.
        let crossTabSort: LioPicksSort = .name
        let crossTabRecommendedOnly = true

        let forYouBase = catalog.items(
            category: .forYou,
            sort: LioPicksNavigation.effectiveSort(crossTabSort, for: .forYou),
            language: .english,
            asOf: today
        )
        let forYouShown = LioPicksNavigation.filterGeneralItems(
            forYouBase,
            category: .forYou,
            kind: "restaurant",
            duration: .underHour,
            recommendedOnly: LioPicksNavigation.effectiveRecommendedOnly(crossTabRecommendedOnly, for: .forYou)
        )
        #expect(forYouShown.map(\.id) == ["f1", "h1", "s1", "h2", "s2"])

        // Direct call to `filterGeneralItems` on `.forYou` also ignores `recommendedOnly: true` and `kind`.
        #expect(
            LioPicksNavigation.filterGeneralItems(
                forYouBase,
                category: .forYou,
                kind: "park",
                duration: .underHour,
                recommendedOnly: true
            ).map(\.id) == ["f1", "h1", "s1", "h2", "s2"]
        )

        // Contrast: `.name` sort would put `h1` ("Alpha Hotel") ahead of `f1` ("Old Lane Dumplings").
        let nameSortedForYou = catalog.items(category: .forYou, sort: .name, language: .english, asOf: today)
        #expect(nameSortedForYou.map(\.id) == ["h1", "s1", "h2", "s2", "f1"])

        // Filterable tabs still honor `sort` and `recommendedOnly`.
        let foodBase = catalog.items(
            category: .food,
            sort: LioPicksNavigation.effectiveSort(crossTabSort, for: .food),
            language: .english,
            asOf: today
        )
        #expect(
            LioPicksNavigation.filterGeneralItems(
                foodBase,
                category: .food,
                kind: nil,
                duration: .any,
                recommendedOnly: LioPicksNavigation.effectiveRecommendedOnly(crossTabRecommendedOnly, for: .food)
            ).map(\.id) == ["f1"]
        )
    }
}
