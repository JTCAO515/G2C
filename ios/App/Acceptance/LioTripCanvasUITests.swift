
/// #1995 / #1996 / #1997 L1: the trip canvas in the actual app with `G2CTripCanvasEnabled` on (built by
/// `check_lio_home.py --trip-canvas`). A plan saved from the sample chat opens as a canvas; a point moves to another day
/// and the move is undone; a "Want to go" place is added; the Map page shows the trip map, not the placeholder; and
/// everything is still there after leaving and reopening the canvas. #1997: a popular route from Offline & export
/// is used as my trip and opens as a canvas, and opens again from its page later. No business API or account.
@MainActor final class LioTripCanvasUITests: XCTestCase {
    func testEnglishCanvasMoveUndoWishAndMap() throws { try exerciseCanvas(chinese: false) }
    func testChineseCanvasMoveUndoWishAndMap() throws { try exerciseCanvas(chinese: true) }
    func testEnglishTemplateUsedAsMyTripOpensCanvas() throws { try exerciseTemplate(chinese: false) }
    func testChineseTemplateUsedAsMyTripOpensCanvas() throws { try exerciseTemplate(chinese: true) }

    private func exerciseCanvas(chinese: Bool) throws {
        let app = launchToTripHome(chinese: chinese)
        defer { app.terminate() }
        func element(_ id: String) -> XCUIElement { self.element(app, id) }
        func identifiers(_ prefix: String) -> [String] { self.identifiers(app, prefix) }
        func menuOrder() -> [String] { identifiers("lio.trip-canvas.menu.") }
        func reveal(_ target: XCUIElement) { self.reveal(app, target) }
        func shot(_ name: String) { self.shot(app, name, chinese: chinese) }

        // Trips → Edit trip opens the canvas: three days and the plan's four places.
        let edit = element("lio.trip-home.tool.canvas")
        reveal(edit); edit.tap()
        XCTAssertTrue(element("lio.trip-canvas").waitForExistence(timeout: 8), app.debugDescription)
        XCTAssertEqual(identifiers("lio.trip-canvas.day.").count, 3, app.debugDescription)
        let before = menuOrder()
        XCTAssertEqual(before.count, 4, app.debugDescription)
        shot("canvas-timeline")

        // Move the first place to the end of day 2, then undo: the order comes back.
        let first = app.buttons.matching(identifier: before[0]).firstMatch
        reveal(first); first.tap()
        let moveToDay = app.buttons[chinese ? "移到某一天" : "Move to day"]
        XCTAssertTrue(moveToDay.waitForExistence(timeout: 5), app.debugDescription)
        moveToDay.tap()
        let dayTwo = app.buttons[chinese ? "第 2 天" : "Day 2"]
        XCTAssertTrue(dayTwo.waitForExistence(timeout: 5), app.debugDescription)
        dayTwo.tap()
        let undo = element("lio.trip-canvas.undo")
        XCTAssertTrue(undo.waitForExistence(timeout: 5), app.debugDescription)
        let moved = menuOrder()
        XCTAssertEqual(Set(moved), Set(before))
        XCTAssertNotEqual(moved, before, "the place moved")
        XCTAssertNotEqual(moved.first, before[0], "the first place left day 1")
        shot("canvas-moved")
        undo.tap()
        XCTAssertTrue(undo.waitForNonExistence(timeout: 5), app.debugDescription)
        XCTAssertEqual(menuOrder(), before, "undo puts the place back")

        // A "Want to go" place.
        let wish = chinese ? "豫园" : "Yuyuan Garden"
        // The wishlist card's identifier covers its field and button, so find them by kind inside it.
        let field = app.textFields.matching(identifier: "lio.trip-canvas.wishlist").firstMatch
        reveal(field); field.tap(); field.typeText(wish)
        let addWish = app.buttons.matching(identifier: "lio.trip-canvas.wishlist")
            .matching(NSPredicate(format: "label == %@", chinese ? "加入" : "Add")).firstMatch
        reveal(addWish); addWish.tap()
        XCTAssertTrue(app.staticTexts[wish].waitForExistence(timeout: 5), app.debugDescription)
        XCTAssertEqual(menuOrder().count, 5, app.debugDescription)
        let afterWish = menuOrder()
        XCTAssertFalse(element("lio.trip-canvas.save-failed").exists, "the change reached the phone")
        XCTAssertFalse(element("lio.trip-canvas.stamp-failed").exists)

        // Map page: the trip map (#1996), not the "coming soon" placeholder.
        app.swipeDown(); app.swipeDown(); app.swipeDown()
        let mode = app.segmentedControls["lio.trip-canvas.mode"]
        XCTAssertTrue(mode.waitForExistence(timeout: 5), app.debugDescription)
        mode.buttons[chinese ? "地图" : "Map"].tap()
        let mapShown = NSPredicate { _, _ in
            ["lio.tripmap.map", "lio.tripmap.empty", "lio.tripmap.unplaced"].contains { element($0).exists }
        }
        XCTAssertEqual(XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: mapShown, object: nil)], timeout: 10),
                       .completed, app.debugDescription)
        XCTAssertFalse(element("lio.trip-canvas.map-placeholder").exists)
        shot("canvas-map")
        mode.buttons[chinese ? "时间线" : "Timeline"].tap()

        // Leave and reopen: the wish and the undone order are kept.
        app.navigationBars.buttons.element(boundBy: 0).tap()
        XCTAssertTrue(element("lio.trip-home").waitForExistence(timeout: 8), app.debugDescription)
        reveal(edit); edit.tap()
        XCTAssertTrue(element("lio.trip-canvas").waitForExistence(timeout: 8), app.debugDescription)
        XCTAssertTrue(app.staticTexts[wish].waitForExistence(timeout: 5), app.debugDescription)
        XCTAssertEqual(menuOrder(), afterWish)
    }

    /// #1997: Offline & export → the Beijing popular route → "Use as my trip" makes its canvas and opens it; the
    /// route's page then says it is my trip and opens the same canvas again.
    private func exerciseTemplate(chinese: Bool) throws {
        let app = launchToTripHome(chinese: chinese)
        defer { app.terminate() }
        func element(_ id: String) -> XCUIElement { self.element(app, id) }
        func reveal(_ target: XCUIElement) { self.reveal(app, target) }
        func openRoute() {
            let offline = element("lio.trip-home.tool.roadbook")
            reveal(offline); offline.tap()
            let route = element("lio.roadbook.row.template.beijing-3d")
            XCTAssertTrue(route.waitForExistence(timeout: 8), app.debugDescription)
            reveal(route); route.tap()
        }
        let firstPlace = app.staticTexts[chinese ? "天安门广场" : "Tian'anmen Square"]

        openRoute()
        let use = element("lio.roadbook.use-template")
        XCTAssertTrue(use.waitForExistence(timeout: 8), app.debugDescription)
        reveal(use); use.tap()
        XCTAssertTrue(element("lio.trip-canvas").waitForExistence(timeout: 8), app.debugDescription)
        XCTAssertEqual(identifiers(app, "lio.trip-canvas.day.").count, 3, app.debugDescription)
        let places = identifiers(app, "lio.trip-canvas.menu.")
        XCTAssertGreaterThanOrEqual(places.count, 3, app.debugDescription)
        XCTAssertTrue(firstPlace.waitForExistence(timeout: 5), app.debugDescription)
        XCTAssertFalse(element("lio.trip-canvas.save-failed").exists, "the canvas reached the phone")
        shot(app, "template-canvas", chinese: chinese)

        // Back on the trip home, the route's page says it is my trip and opens the same canvas.
        app.navigationBars.buttons.element(boundBy: 0).tap()
        XCTAssertTrue(element("lio.trip-home").waitForExistence(timeout: 8), app.debugDescription)
        openRoute()
        XCTAssertTrue(element("lio.roadbook.template-saved").waitForExistence(timeout: 8), app.debugDescription)
        let again = element("lio.roadbook.template-open-canvas")
        reveal(again); again.tap()
        XCTAssertTrue(element("lio.trip-canvas").waitForExistence(timeout: 8), app.debugDescription)
        XCTAssertEqual(identifiers(app, "lio.trip-canvas.menu."), places)
    }

    /// The sample chat's Beijing plan saved to Trips, then the Trips tab with the trip home shown.
    private func launchToTripHome(chinese: Bool) -> XCUIApplication {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-exploration-home-acceptance", "--lio-home-plan-acceptance",
                               "--lio-trip-canvas-store", "-cj.ui.language.v1", chinese ? "zh-Hans" : "en", "-lio.ui.appearance.v1", "light"]
        app.launch()
        let composer = element(app, "lio.composer")
        XCTAssertTrue(composer.waitForExistence(timeout: 12), app.debugDescription)
        composer.tap(); composer.typeText(chinese ? "帮我规划三天北京自由行" : "Plan three days in Beijing")
        app.buttons["lio.send"].tap()
        let open = app.buttons["lio.plan.open"]
        XCTAssertTrue(open.waitForExistence(timeout: 12), app.debugDescription)
        reveal(app, open); open.tap()
        let save = app.buttons["lio.plan.save"]
        XCTAssertTrue(save.waitForExistence(timeout: 5), app.debugDescription)
        save.tap()
        XCTAssertTrue(element(app, "lio.plan.saved").waitForExistence(timeout: 5), app.debugDescription)
        app.buttons["lio.plan.done"].tap()
        let trips = app.tabBars.buttons[chinese ? "行程" : "Trips"]
        XCTAssertTrue(trips.waitForExistence(timeout: 5)); trips.tap()
        XCTAssertTrue(element(app, "lio.trip-home").waitForExistence(timeout: 8), app.debugDescription)
        return app
    }

    private func element(_ app: XCUIApplication, _ id: String) -> XCUIElement {
        app.descendants(matching: .any).matching(identifier: id).firstMatch
    }

    /// An identifier on a container is repeated on its children; keep each once, in screen order.
    private func identifiers(_ app: XCUIApplication, _ prefix: String) -> [String] {
        var seen = Set<String>()
        return app.descendants(matching: .any).matching(NSPredicate(format: "identifier BEGINSWITH %@", prefix))
            .allElementsBoundByIndex.map(\.identifier).filter { seen.insert($0).inserted }
    }

    private func reveal(_ app: XCUIApplication, _ target: XCUIElement) {
        for _ in 0..<10 where !(target.exists && target.isHittable) { app.swipeUp() }
        XCTAssertTrue(target.isHittable, app.debugDescription)
    }

    private func shot(_ app: XCUIApplication, _ name: String, chinese: Bool) {
        let attachment = XCTAttachment(screenshot: app.screenshot())
        attachment.name = "\(name)-\(chinese ? "zh" : "en")"; attachment.lifetime = .keepAlways; add(attachment)
    }
}
