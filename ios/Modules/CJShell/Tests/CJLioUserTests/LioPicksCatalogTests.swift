import Foundation
import Testing
@testable import CJLioUser

struct LioPicksCatalogTests {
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
            {"id":"h1","city":"beijing","category":"hotel","kind":"hotel","tier":"main","rank":2,"name_zh":"甲酒店","name_en":"Alpha Hotel","star":null,"accepts_foreigners":true,"price_band":"500-1000"},
            {"id":"h2","city":"beijing","category":"hotel","kind":"hotel","tier":"backup","rank":1,"name_zh":"乙酒店","name_en":"Beta Hotel","star":null,"accepts_foreigners":true,"price_band":"<500"},
            {"id":"h3","city":"beijing","category":"hotel","kind":"hotel","tier":"main","rank":1,"name_zh":"丙酒店","name_en":"Gamma Hotel","star":null,"accepts_foreigners":false,"price_band":"<500"},
            {"id":"f1","city":"shanghai","category":"food","kind":"restaurant","tier":"main","rank":1,"name_zh":"丁餐厅","name_en":"Delta Kitchen"},
            {"id":"s1","city":"beijing","category":"attraction","kind":"museum","tier":"main","rank":1,"name_zh":"戊博物馆","name_en":"Epsilon Museum"},
            {"id":"shop1","city":"beijing","category":"shopping","kind":"mall","tier":"main","rank":1,"name_zh":"己商场","name_en":"Zeta Mall"},
            {"id":"hub1","city":"beijing","category":"hub","kind":"airport","tier":"main","rank":1,"name_zh":"庚机场","name_en":"Eta Airport"}
          ]
        }
        """#.utf8)
        let devPack = Data(#"""
        {
          "version": "g2c-places-app.1",
          "places": [
            {"id":"h_dev","city":"beijing","category":"hotel","kind":"hotel","tier":"main","rank":1,"name_zh":"开发酒店","name_en":"Dev Hotel","star":null,"accepts_foreigners":true,"price_band":"<500"}
          ]
        }
        """#.utf8)
        return LioPlaceCatalog(library: library, developmentPack: devPack)
    }

    @Test func categoryQueryMappingAndBilingualLabels() {
        #expect(LioPicksCategory.allCases.map(\.rawValue) == ["for-you", "hotels", "food", "sights"])
        #expect(LioPicksCategory(queryValue: "for-you") == .forYou)
        #expect(LioPicksCategory(queryValue: " HOTELS ") == .hotels)
        #expect(LioPicksCategory(queryValue: "Food") == .food)
        #expect(LioPicksCategory(queryValue: "sights") == .sights)
        #expect(LioPicksCategory(queryValue: "gifts") == nil)
        #expect(LioPicksCategory(queryValue: "") == nil)
        #expect(LioPicksCategory(queryValue: nil) == nil)

        #expect(LioPicksCategory.forYou.title(.english) == "For you")
        #expect(LioPicksCategory.forYou.title(.chinese) == "为你推荐")
        #expect(LioPicksCategory.hotels.title(.english) == "Hotels")
        #expect(LioPicksCategory.food.title(.chinese) == "美食")
        #expect(LioPicksCategory.sights.title(.english) == "Sights")

        #expect(LioPicksCategory.forYou.matches(.hotel))
        #expect(LioPicksCategory.forYou.matches(.food))
        #expect(LioPicksCategory.forYou.matches(.attraction))
        #expect(!LioPicksCategory.forYou.matches(.shopping))
        #expect(!LioPicksCategory.forYou.matches(.hub))
    }

    @Test func calendarDayValidatesRealGregorianDates() {
        #expect(LioCalendarDay(isoDate: "2026-12-22") != nil)
        #expect(LioCalendarDay(isoDate: "2028-02-29") != nil)
        #expect(LioCalendarDay(isoDate: "2026-02-29") == nil)
        #expect(LioCalendarDay(isoDate: "2026-04-31") == nil)
        #expect(LioCalendarDay(isoDate: "2026/12/22") == nil)
        #expect(LioCalendarDay(isoDate: "2026-12-2") == nil)
        let d1 = LioCalendarDay(isoDate: "2026-12-22")!
        let d2 = LioCalendarDay(isoDate: "2026-12-23")!
        #expect(d1 < d2)
        #expect(d1.description == "2026-12-22")
    }

    @Test func strictOverlayDecodeAcceptsDocumentedSpecAndRejectsMalformedPayloads() throws {
        let specJSON = Data(#"""
        {
          "schema": "g2c-picks-overlay.1",
          "generated_on": "2026-12-22",
          "entries": {
            "pl_bj_haidianyalexuan": {
              "editorial_recommended": false,
              "editorial_reason": null,
              "facts": {
                "english_front_desk": {
                  "status": "unknown",
                  "hours": null,
                  "verified_on": null,
                  "review_due_on": null,
                  "source_url": null
                },
                "english_menu": null,
                "human_ordering": null,
                "local_phone_required": null,
                "booking_rule": null,
                "noise_level": null
              }
            }
          }
        }
        """#.utf8)
        let decoded = try LioPicksOverlay.decode(from: specJSON)
        #expect(decoded.generatedOn == LioCalendarDay(isoDate: "2026-12-22"))
        #expect(decoded.entry(for: "pl_bj_haidianyalexuan")?.editorialRecommended == false)

        // Wrong schema rejected by strict decode, gracefully degraded by load(from:)
        let wrongSchema = Data(#"{"schema":"g2c-picks-overlay.99","generated_on":"2026-12-22","entries":{}}"#.utf8)
        #expect(throws: LioPicksOverlay.DecodeError.unsupportedSchema) {
            try LioPicksOverlay.decode(from: wrongSchema)
        }
        #expect(LioPicksOverlay.load(from: wrongSchema) == .empty)
        #expect(LioPicksOverlay.load(from: nil) == .empty)
        #expect(LioPicksOverlay.load(from: Data("not-json".utf8)) == .empty)

        // Duplicate key rejected
        let duplicate = Data(#"{"schema":"g2c-picks-overlay.1","schema":"g2c-picks-overlay.1","generated_on":"2026-12-22","entries":{}}"#.utf8)
        #expect(throws: LioPicksOverlay.DecodeError.invalidJSON) {
            try LioPicksOverlay.decode(from: duplicate)
        }

        // Trailing garbage rejected
        let trailing = specJSON + Data("{}".utf8)
        #expect(throws: LioPicksOverlay.DecodeError.invalidJSON) {
            try LioPicksOverlay.decode(from: trailing)
        }

        // Unknown top-level / fact keys rejected
        let extraTop = Data(#"{"schema":"g2c-picks-overlay.1","generated_on":"2026-12-22","entries":{},"extra":1}"#.utf8)
        #expect(throws: LioPicksOverlay.DecodeError.unexpectedKey) {
            try LioPicksOverlay.decode(from: extraTop)
        }
        let extraFact = Data(#"""
        {
          "schema": "g2c-picks-overlay.1",
          "generated_on": "2026-12-22",
          "entries": {
            "h1": {"editorial_recommended": false, "editorial_reason": null, "facts": {"invented": null}}
          }
        }
        """#.utf8)
        #expect(throws: LioPicksOverlay.DecodeError.unexpectedKey) {
            try LioPicksOverlay.decode(from: extraFact)
        }

        // Inverted review_due_on < verified_on rejected
        let inverted = Data(#"""
        {
          "schema": "g2c-picks-overlay.1",
          "generated_on": "2026-12-22",
          "entries": {
            "h1": {
              "editorial_recommended": false,
              "editorial_reason": null,
              "facts": {
                "english_front_desk": {
                  "status": "satisfied",
                  "hours": "24h",
                  "verified_on": "2026-12-22",
                  "review_due_on": "2026-12-21",
                  "source_url": null
                }
              }
            }
          }
        }
        """#.utf8)
        #expect(throws: LioPicksOverlay.DecodeError.invalidDateRange) {
            try LioPicksOverlay.decode(from: inverted)
        }

        // Non-HTTPS URL and URL with userinfo rejected
        let httpURL = Data(#"""
        {
          "schema": "g2c-picks-overlay.1",
          "generated_on": "2026-12-22",
          "entries": {
            "h1": {
              "editorial_recommended": false,
              "editorial_reason": null,
              "facts": {
                "english_front_desk": {
                  "status": "satisfied",
                  "verified_on": "2026-12-01",
                  "review_due_on": "2027-01-01",
                  "source_url": "http://example.com"
                }
              }
            }
          }
        }
        """#.utf8)
        #expect(throws: LioPicksOverlay.DecodeError.invalidSourceURL) {
            try LioPicksOverlay.decode(from: httpURL)
        }
        let userInfoURL = Data(#"""
        {
          "schema": "g2c-picks-overlay.1",
          "generated_on": "2026-12-22",
          "entries": {
            "h1": {
              "editorial_recommended": false,
              "editorial_reason": null,
              "facts": {
                "english_front_desk": {
                  "status": "satisfied",
                  "verified_on": "2026-12-01",
                  "review_due_on": "2027-01-01",
                  "source_url": "https://user:pass@example.com"
                }
              }
            }
          }
        }
        """#.utf8)
        #expect(throws: LioPicksOverlay.DecodeError.invalidSourceURL) {
            try LioPicksOverlay.decode(from: userInfoURL)
        }
    }

    @Test func expiredOrMissingVerificationNeverProducesSatisfiedAndAutoHidesBadge() throws {
        let json = Data(#"""
        {
          "schema": "g2c-picks-overlay.1",
          "generated_on": "2026-12-22",
          "entries": {
            "h1": {
              "editorial_recommended": true,
              "editorial_reason": "Quiet courtyard near Line 10",
              "facts": {
                "english_front_desk": {
                  "status": "satisfied",
                  "hours": "07:00-22:00",
                  "verified_on": "2026-12-01",
                  "review_due_on": "2026-12-22",
                  "source_url": "https://example.com/front-desk"
                },
                "noise_level": {
                  "status": "satisfied",
                  "hours": "Quiet courtyard rooms",
                  "verified_on": null,
                  "review_due_on": "2027-01-01",
                  "source_url": null
                }
              }
            },
            "h2": {
              "editorial_recommended": false,
              "editorial_reason": null,
              "facts": {
                "english_front_desk": {
                  "status": "unsatisfied",
                  "reason": "Mandarin only after 22:00",
                  "verified_on": "2026-12-10",
                  "review_due_on": "2027-01-10",
                  "source_url": null
                }
              }
            },
            "h_dev": {
              "editorial_recommended": true,
              "editorial_reason": "Should be ignored for dev pack",
              "facts": {
                "english_front_desk": {
                  "status": "satisfied",
                  "hours": "24h",
                  "verified_on": "2026-12-01",
                  "review_due_on": "2027-12-01",
                  "source_url": null
                }
              }
            }
          }
        }
        """#.utf8)
        let overlay = try LioPicksOverlay.decode(from: json)
        let catalog = sampleCatalog()
        let picks = LioPicksCatalog(base: catalog, overlay: overlay)
        let h1 = try #require(picks.item(id: "h1"))

        // On review_due_on (inclusive): satisfied & verified badge shown; missing verified_on MUST stay .unknown.
        let dueDay = dayDate(2026, 12, 22)
        if case let .satisfied(detail) = h1.factState(.englishFrontDesk, asOf: dueDay) {
            #expect(detail.detail == "07:00-22:00")
            #expect(detail.verifiedOn == LioCalendarDay(isoDate: "2026-12-01"))
        } else {
            Issue.record("Expected .satisfied on review_due_on")
        }
        #expect(h1.factState(.noiseLevel, asOf: dueDay) == .unknown)
        #expect(!h1.factState(.noiseLevel, asOf: dueDay).isSatisfied)
        #expect(h1.hasVerifiedBadge(asOf: dueDay))
        #expect(h1.verifiedFacts(asOf: dueDay).map(\.key) == [.englishFrontDesk])
        #expect(h1.editorialRecommended)

        // One day later: Verified by Lio lapses automatically to .unknown; editorialRecommended stays intact!
        let expiredDay = dayDate(2026, 12, 23)
        #expect(h1.factState(.englishFrontDesk, asOf: expiredDay) == .unknown)
        #expect(!h1.factState(.englishFrontDesk, asOf: expiredDay).isSatisfied)
        #expect(!h1.hasVerifiedBadge(asOf: expiredDay))
        #expect(h1.verifiedFacts(asOf: expiredDay).isEmpty)
        #expect(h1.hasExpiredFacts(asOf: expiredDay))
        #expect(h1.editorialRecommended)

        // Future verified_on is not yet valid.
        let beforeVerified = dayDate(2026, 11, 30)
        #expect(h1.factState(.englishFrontDesk, asOf: beforeVerified) == .unknown)
        #expect(!h1.hasVerifiedBadge(asOf: beforeVerified))

        // Verified negative fact reports .unsatisfied (never .satisfied) and lapses when expired.
        let h2 = try #require(picks.item(id: "h2"))
        #expect(!h2.editorialRecommended)
        #expect(h2.factState(.englishFrontDesk, asOf: dueDay) == .unsatisfied(reason: "Mandarin only after 22:00"))
        #expect(!h2.factState(.englishFrontDesk, asOf: dueDay).isSatisfied)
        #expect(h2.hasVerifiedBadge(asOf: dueDay))
        #expect(h2.factState(.englishFrontDesk, asOf: dayDate(2027, 1, 11)) == .unknown)
        #expect(!h2.hasVerifiedBadge(asOf: dayDate(2027, 1, 11)))

        // Development pack entries never receive editorial or verified badges.
        let dev = try #require(picks.item(id: "h_dev"))
        #expect(!dev.editorialRecommended)
        #expect(dev.verifiedFacts(asOf: dueDay).isEmpty)
    }

    @Test func personalMatchNeverOverwritesEditorialOrVerifiedState() throws {
        let base = sampleCatalog()
        let picks = LioPicksCatalog(base: base, overlay: nil)
        let raw = try #require(picks.item(id: "h2"))
        let match = LioPersonalMatch(
            summaryEN: "Fits your budget under ¥500",
            summaryZH: "符合你每晚 ¥500 以下预算",
            score: 1.4,
            reasons: ["Under ¥500"]
        )
        let matched = raw.withPersonalMatch(match)
        #expect(matched.personalMatch?.score == 1.0)
        #expect(matched.personalMatch?.summary(.english) == "Fits your budget under ¥500")
        #expect(!matched.editorialRecommended)
        #expect(matched.verifiedFacts(asOf: dayDate(2026, 12, 22)).isEmpty)
        #expect(matched.factState(.englishFrontDesk, asOf: dayDate(2026, 12, 22)) == .unknown)
    }

    @Test func filteringSortingAndBundledPlacesCatalogIntegrity() throws {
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
        let picks = LioPicksCatalog(base: sampleCatalog(), overlay: overlay)
        let today = dayDate(2026, 12, 22)

        // Excludes accepts_foreigners == false (h3), shopping (shop1), and hub (hub1).
        let forYouIDs = picks.items(category: .forYou, asOf: today).map(\.id)
        #expect(!forYouIDs.contains("h3"))
        #expect(!forYouIDs.contains("shop1"))
        #expect(!forYouIDs.contains("hub1"))
        #expect(forYouIDs.first == "h2")
        #expect(forYouIDs.last == "h_dev")

        // City filter + name sort
        let beijingHotelsByName = picks.items(category: .hotels, city: " Beijing ", sort: .name, language: .english, asOf: today)
        #expect(beijingHotelsByName.map(\.id) == ["h1", "h2", "h_dev"])

        // Real bundled LioPlaces.v1.json (694 places, 120 hotels, all stars nil): no fabricated stars or badges.
        let real = LioPicksCatalog(base: .current, overlay: nil)
        #expect(real.base.entries.count == 694)
        #expect(real.base.hotels.count == 120)
        #expect(real.isOverlayEmpty)
        #expect(!real.offersStars)
        #expect(real.items(category: .hotels, asOf: today).allSatisfy {
            !$0.hasStarRating
                && !$0.editorialRecommended
                && $0.verifiedFacts(asOf: today).isEmpty
                && $0.factState(.englishFrontDesk, asOf: today) == .unknown
        })
        #expect(real.items(category: .food, asOf: today).count == 65)
        #expect(real.items(category: .sights, asOf: today).count == 325)
    }
}
