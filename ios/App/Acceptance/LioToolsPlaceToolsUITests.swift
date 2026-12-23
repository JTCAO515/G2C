import XCTest

/// #2004 Stay: only collected hotels, filtered by price band; "Add to trip" gives a notice.
@MainActor extension LioToolsUITests {
    @objc func testRedesignGroupsReorderTheSameCardsAndKeepTheirRoutes() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        let base = ["--lio-preview", "--lio-tools-preview", "--lio-initial-tab", "tools",
                    "--lio-taxi-preview", "--lio-nearby-preview", "--lio-nearby-essentials",
                    "--lio-hotels-preview", "-lio.taxi.seen-guide.v1", "YES"]
        let ids = ["show-cards", "translation", "taxi", "metro-guide", "hotels", "eat-play", "convenience", "money"]
        let off = ["-cj.ui.language.v1", "en", "-lio.ui.appearance.v1", "light"]
        func launch(_ arguments: [String]) {
            app.launchArguments = base + arguments
            app.launch()
            XCTAssertTrue(app.buttons["lio.tools.show-cards"].waitForExistence(timeout: 8))
        }
        func capture(_ name: String) {
            let attachment = XCTAttachment(screenshot: app.screenshot())
            attachment.name = name
            attachment.lifetime = .keepAlways
            add(attachment)
        }
        func cards() -> [String] {
            app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH 'lio.tools.' AND NOT identifier BEGINSWITH 'lio.tools.suggestion.'"))
                .allElementsBoundByIndex.map(\.identifier)
        }
        launch(off)
        let original = cards()
        XCTAssertEqual(original, ids.map { "lio.tools." + $0 })
        XCTAssertFalse(app.staticTexts["lio.tools.group.transit"].exists)
        capture("ru-1-off")
        app.terminate()

        let enabled = ["--lio-rd-tools-groups", "--lio-rd-suggestion-moment", "3", "12"]
        let quickIDs = ["translation", "shop", "taxi", "metro-guide", "roadbook", "nearby"]
        let picksIDs = ["hotels", "food", "sights", "all"]
        let sectionIDs = ["payment-guide", "show-cards", "convenience", "local-support"]
        for language in ["en", "zh-Hans"] {
            for appearance in ["light", "dark"] {
                launch(enabled + ["-cj.ui.language.v1", language, "-lio.ui.appearance.v1", appearance])
                // B105-1 Toolkit: 6 quick slots (Translate w/ Scan, Shop, Ride, Transport, Roadbook, Nearby),
                // Lio's Picks, and flat 4-column compact icon grid without section headings.
                XCTAssertTrue(app.staticTexts["lio.tools.quick.title"].exists)
                XCTAssertTrue(app.staticTexts["lio.tools.picks.title"].exists)
                XCTAssertFalse(app.staticTexts["lio.tools.suggestions.title"].exists)
                for id in quickIDs {
                    XCTAssertTrue(app.buttons["lio.tools." + id].exists, id)
                }
                for id in picksIDs {
                    XCTAssertTrue(app.buttons["lio.tools.picks." + id].exists, id)
                }
                for group in ["money", "transit", "dining", "talk", "help"] {
                    XCTAssertFalse(app.staticTexts["lio.tools.group." + group].exists, group)
                }
                for id in sectionIDs {
                    XCTAssertTrue(app.buttons["lio.tools." + id].exists, id)
                }
                XCTAssertFalse(app.buttons["lio.tools.hotels"].exists)
                XCTAssertFalse(app.buttons["lio.tools.return-hotel"].exists)
                capture("ru-1-\(language)-\(appearance)")
                if language == "en", appearance == "light" {
                    let routes = (quickIDs + sectionIDs).map { "lio.tools." + $0 }
                        + ["lio.tools.picks.all"]
                    for identifier in routes {
                        let card = app.buttons[identifier]
                        for _ in 0..<8 where !card.isHittable { app.swipeUp() }
                        for _ in 0..<8 where !card.isHittable { app.swipeDown() }
                        XCTAssertTrue(card.isHittable, identifier)
                        card.tap()
                        let back = app.navigationBars.firstMatch.buttons.firstMatch
                        XCTAssertTrue(back.waitForExistence(timeout: 6), identifier)
                        back.tap()
                    }
                    // Inline Lio's Picks segments stay on Toolkit and update selection; "See more" pushes LioPicksView.
                    for segmentID in ["hotels", "food", "sights"] {
                        let segment = app.buttons["lio.tools.picks." + segmentID]
                        for _ in 0..<8 where !segment.isHittable { app.swipeUp() }
                        for _ in 0..<8 where !segment.isHittable { app.swipeDown() }
                        XCTAssertTrue(segment.isHittable, segmentID)
                        segment.tap()
                        XCTAssertTrue(segment.isSelected, segmentID)
                        XCTAssertTrue(app.staticTexts["lio.tools.picks.title"].exists, segmentID)
                    }
                    let carousel = app.scrollViews["lio.tools.picks.carousel"]
                    if carousel.waitForExistence(timeout: 3) {
                        let more = app.buttons["lio.tools.picks.more"]
                        for _ in 0..<6 where !more.isHittable { carousel.swipeLeft() }
                        if more.exists && more.isHittable {
                            more.tap()
                            XCTAssertTrue(app.descendants(matching: .any)["lio.picks.categories"].waitForExistence(timeout: 6))
                            let back = app.navigationBars.firstMatch.buttons.firstMatch
                            XCTAssertTrue(back.waitForExistence(timeout: 6))
                            back.tap()
                        }
                    }
                }
                app.terminate()
            }
        }

        launch(enabled + off + ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"])
        let taxi = app.buttons["lio.tools.taxi"].frame
        let metro = app.buttons["lio.tools.metro-guide"].frame
        XCTAssertEqual(taxi.minX, metro.minX, accuracy: 1)
        XCTAssertGreaterThan(metro.minY, taxi.maxY)
        capture("ru-1-accessibility-single-column")
    }

    @objc func testRedesignToolsSuggestionsFollowStageAndHour() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        let base = ["--lio-preview", "--lio-tools-preview", "--lio-initial-tab", "tools"]
        let legacyHeading = app.staticTexts["lio.tools.suggestions.title"]
        let quickHeading = app.staticTexts["lio.tools.quick.title"]
        let picksHeading = app.staticTexts["lio.tools.picks.title"]
        let suggested = app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH 'lio.tools.suggestion.'"))
        let quickIDs = ["translation", "shop", "taxi", "metro-guide", "roadbook", "nearby"]
        let picksIDs = ["hotels", "food", "sights", "all"]
        func launch(_ arguments: [String], language: String = "en", appearance: String = "light") {
            app.launchArguments = base + ["-cj.ui.language.v1", language, "-lio.ui.appearance.v1", appearance] + arguments
            app.launch()
            XCTAssertTrue(app.buttons["lio.tools.show-cards"].waitForExistence(timeout: 8))
        }
        func capture(_ name: String) {
            let attachment = XCTAttachment(screenshot: app.screenshot())
            attachment.name = name
            attachment.lifetime = .keepAlways
            add(attachment)
        }
        func assertToolkitSurface() {
            XCTAssertFalse(legacyHeading.exists)
            XCTAssertEqual(suggested.count, 0)
            XCTAssertTrue(quickHeading.exists)
            XCTAssertTrue(picksHeading.exists)
            for id in quickIDs {
                XCTAssertTrue(app.buttons["lio.tools." + id].exists, id)
            }
            for id in picksIDs {
                XCTAssertTrue(app.buttons["lio.tools.picks." + id].exists, id)
            }
        }
        launch([])
        XCTAssertFalse(legacyHeading.exists)
        XCTAssertFalse(quickHeading.exists)
        XCTAssertFalse(picksHeading.exists)
        XCTAssertFalse(app.buttons["lio.tools.arrival-banner"].exists)
        XCTAssertEqual(suggested.count, 0)
        capture("ru-2-off")
        app.terminate()

        let enabled = ["--lio-rd-tools-groups", "--lio-rd-suggestion-moment"]
        launch(enabled + ["0", "12"])
        assertToolkitSurface()
        XCTAssertFalse(app.buttons["lio.tools.arrival-banner"].exists)
        capture("ru-2-before-trip")
        app.terminate()

        launch(enabled + ["1", "12"])
        assertToolkitSurface()
        // Without G2CArrivalModeEnabled, the arrival banner stays gated off even on arrival day.
        XCTAssertFalse(app.buttons["lio.tools.arrival-banner"].exists)
        app.terminate()

        launch(enabled + ["2", "11"])
        assertToolkitSurface()
        capture("ru-2-lunch")
        let showCards = app.buttons["lio.tools.show-cards"]
        for _ in 0..<8 where !showCards.isHittable { app.swipeUp() }
        showCards.tap()
        let dining = app.buttons["lio.phrases.category.dining"]
        XCTAssertTrue(dining.waitForExistence(timeout: 6))
        dining.tap()
        XCTAssertTrue(app.buttons["lio.phrases.card.dining-menu"].waitForExistence(timeout: 6))
        app.terminate()

        launch(enabled + ["2", "15"])
        assertToolkitSurface()
        app.terminate()

        launch(enabled + ["3", "12"])
        assertToolkitSurface()
        app.terminate()

        for (language, appearance) in [("en", "light"), ("en", "dark"), ("zh-Hans", "light"), ("zh-Hans", "dark")] {
            launch(enabled + ["0", "12"], language: language, appearance: appearance)
            assertToolkitSurface()
            capture("ru-2-\(language)-\(appearance)")
            app.terminate()
        }

        launch(enabled + ["0", "12", "-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"])
        for id in ["lio.tools.translation", "lio.tools.shop", "lio.tools.picks.hotels", "lio.tools.picks.all"] {
            let control = app.buttons[id]
            XCTAssertTrue(control.exists && control.frame.height >= 44, id)
        }
        capture("ru-2-accessibility")
    }

    @objc func testStayListsCollectedHotelsAndFiltersByPrice() throws {
        continueAfterFailure = false
        func capture(_ app: XCUIApplication, _ name: String) {
            let screenshot = XCTAttachment(screenshot: app.screenshot())
            screenshot.name = name
            screenshot.lifetime = .keepAlways
            add(screenshot)
        }
        for (language, appearance) in [("en", "light"), ("zh-Hans", "dark")] {
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "--lio-place-drawers", "--lio-place-tools-acceptance", "-cj.ui.language.v1", language,
                                   "-lio.ui.appearance.v1", appearance, "-UIPreferredContentSizeCategoryName",
                                   "UICTContentSizeCategoryL"]
            app.launch()
            defer { app.terminate() }
            XCTAssertTrue(app.descendants(matching: .any)["lio.places.development-banner"].waitForExistence(timeout: 8))
            func count() -> Int {
                app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH 'lio.stay.open.'")).count
            }
            XCTAssertEqual(count(), 4)
            capture(app, "stay-all-\(language)-\(appearance)")
            app.buttons["lio.stay.filters.budget"].tap()
            app.buttons["lio.stay.band.500-1000"].tap()
            XCTAssertEqual(count(), 1)
            XCTAssertTrue(app.buttons["lio.stay.open.pl_bj_b"].exists)
            app.buttons["lio.stay.filters.city"].tap()
            app.buttons["lio.stay.city.shanghai"].tap()
            XCTAssertTrue(app.descendants(matching: .any)["lio.stay.empty"].waitForExistence(timeout: 4))
            capture(app, "stay-empty-\(language)-\(appearance)")
            app.buttons["lio.stay.reset"].tap()
            XCTAssertEqual(count(), 4)
            app.buttons["lio.stay.add.pl_bj_a"].tap()
            XCTAssertTrue(app.descendants(matching: .any)["lio.place.added"].waitForExistence(timeout: 4))
            capture(app, "stay-added-\(language)-\(appearance)")
        }
    }

    /// #2005 Explore: of what AMap finds nearby, only places in our library are listed, best first.
    @objc func testExploreKeepsOnlyCollectedPlacesNearby() throws {
        continueAfterFailure = false
        func capture(_ app: XCUIApplication, _ name: String) {
            let screenshot = XCTAttachment(screenshot: app.screenshot())
            screenshot.name = name
            screenshot.lifetime = .keepAlways
            add(screenshot)
        }
        for (language, appearance) in [("en", "light"), ("zh-Hans", "dark")] {
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "--lio-place-drawers", "--lio-explore-acceptance", "-cj.ui.language.v1", language,
                                   "-lio.ui.appearance.v1", appearance, "-UIPreferredContentSizeCategoryName",
                                   "UICTContentSizeCategoryL"]
            app.launch()
            func count() -> Int {
                app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH 'lio.explore.open.'")).count
            }
            XCTAssertTrue(app.descendants(matching: .any)["lio.places.development-banner"].waitForExistence(timeout: 8))
            // Within 1 km: the duck restaurant and the department store; the street stall and the corner shop are
            // not in our library, and the Palace Museum is 1.25 km away.
            XCTAssertTrue(app.buttons["lio.explore.open.pl_bj_quanjude"].waitForExistence(timeout: 8))
            XCTAssertEqual(count(), 2)
            XCTAssertTrue(app.buttons["lio.explore.open.pl_bj_wangfujing"].exists)
            capture(app, "explore-1km-\(language)-\(appearance)")
            // Best first: the department store (rank 1) before the restaurant (rank 2).
            XCTAssertLessThan(app.buttons["lio.explore.open.pl_bj_wangfujing"].frame.minY,
                              app.buttons["lio.explore.open.pl_bj_quanjude"].frame.minY)
            app.buttons["lio.explore.filters.distance"].tap()
            app.buttons["lio.explore.radius.3000"].tap()
            XCTAssertTrue(app.buttons["lio.explore.open.pl_bj_gugong"].waitForExistence(timeout: 6))
            XCTAssertEqual(count(), 3)
            // Only sights.
            app.buttons["lio.explore.filters.kind"].tap()
            app.buttons["lio.explore.kind.food"].tap()
            app.buttons["lio.explore.kind.shopping"].tap()
            XCTAssertTrue(app.buttons["lio.explore.open.pl_bj_gugong"].waitForExistence(timeout: 6))
            XCTAssertEqual(count(), 1)
            capture(app, "explore-sights-\(language)-\(appearance)")
            // Nothing chosen.
            app.buttons["lio.explore.kind.sights"].tap()
            XCTAssertTrue(app.descendants(matching: .any)["lio.explore.choose"].waitForExistence(timeout: 4))
            app.terminate()
        }
    }

    @objc func testExploreSaysSoWhenTheLibraryIsEmpty() throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-explore-acceptance", "--lio-explore-empty-library",
                               "-cj.ui.language.v1", "en", "-lio.ui.appearance.v1", "light"]
        app.launch()
        defer { app.terminate() }
        XCTAssertTrue(app.descendants(matching: .any)["lio.explore.library-empty"].waitForExistence(timeout: 8))
        XCTAssertFalse(app.descendants(matching: .any)["lio.places.development-banner"].exists)
        let screenshot = XCTAttachment(screenshot: app.screenshot())
        screenshot.name = "explore-library-empty-en"
        screenshot.lifetime = .keepAlways
        add(screenshot)
    }

    /// #2004, #2005 entries: with the switch on, the Stay card opens the library's Stay page and the Eat & Play hub's
    /// nearby row opens Explore; the old pages stay behind the switch being off.
    @objc func testToolsEntriesOpenStayAndExploreWhenSwitchedOn() throws {
        continueAfterFailure = false
        let base = ["--lio-preview", "--lio-tools-preview", "--lio-tools-all-cards", "--lio-nearby-preview",
                    "-cj.ui.language.v1", "en", "-lio.ui.appearance.v1", "light"]
        func launch(_ extra: [String]) -> XCUIApplication {
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = base + extra
            app.launch()
            XCTAssertTrue(app.tabBars.buttons["Toolkit"].waitForExistence(timeout: 8))
            app.tabBars.buttons["Toolkit"].tap()
            return app
        }
        let on = launch(["--lio-place-tools-preview"])
        let stay = on.buttons["lio.tools.hotels"]
        XCTAssertTrue(stay.waitForExistence(timeout: 6))
        stay.tap()
        let page = on.descendants(matching: .any).matching(NSPredicate(
            format: "identifier == 'lio.stay.library-empty' OR identifier == 'lio.picks.filters.city'")).firstMatch
        XCTAssertTrue(page.waitForExistence(timeout: 8))
        XCTAssertFalse(on.textFields["lio.hotels.city"].exists)
        on.navigationBars.buttons.firstMatch.tap()
        on.buttons["lio.tools.eat-play"].tap()
        let nearby = on.buttons["lio.tools.nearby"]
        XCTAssertTrue(nearby.waitForExistence(timeout: 6))
        nearby.tap()
        XCTAssertTrue(on.descendants(matching: .any).matching(NSPredicate(
            format: "identifier BEGINSWITH 'lio.explore.'")).firstMatch.waitForExistence(timeout: 8))
        XCTAssertFalse(on.descendants(matching: .any)["lio.nearby.group"].exists)
        let shot = XCTAttachment(screenshot: on.screenshot())
        shot.name = "entry-explore-on"
        shot.lifetime = .keepAlways
        add(shot)
        on.terminate()

        let off = launch([])
        defer { off.terminate() }
        off.buttons["lio.tools.eat-play"].tap()
        off.buttons["lio.tools.nearby"].tap()
        XCTAssertTrue(off.descendants(matching: .any).matching(NSPredicate(
            format: "identifier BEGINSWITH 'lio.nearby.'")).firstMatch.waitForExistence(timeout: 8))
        XCTAssertFalse(off.descendants(matching: .any).matching(NSPredicate(
            format: "identifier BEGINSWITH 'lio.explore.'")).firstMatch.exists)
    }
}
