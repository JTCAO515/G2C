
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

        func expandAllDays() {
            for dayID in identifiers("lio.trip-canvas.day.") {
                let row = app.buttons[dayID].firstMatch
                if row.exists, row.value as? String == (chinese ? "已收起" : "Collapsed") {
                    reveal(row)
                    row.tap()
                }
            }
        }

        // Trips → Itinerary embeds the layered city accordion canvas: three collapsed day rows and pinned Adjust with Lio.
        let itinerary = element("lio.trips.segment.itinerary")
        let today = element("lio.trips.segment.today")
        let mapTab = element("lio.trips.segment.map")
        XCTAssertTrue(itinerary.waitForExistence(timeout: 8), app.debugDescription)
        itinerary.tap()
        XCTAssertTrue(element("lio.trip-canvas").waitForExistence(timeout: 8), app.debugDescription)
        XCTAssertTrue(element("lio.trips.itinerary.adjust").waitForExistence(timeout: 5), app.debugDescription)
        XCTAssertEqual(identifiers("lio.trip-canvas.day.").count, 3, app.debugDescription)
        expandAllDays()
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

        // Map page: the top-level full-viewport trip map (#1996), not the "coming soon" placeholder.
        XCTAssertTrue(mapTab.waitForExistence(timeout: 5), app.debugDescription)
        mapTab.tap()
        let mapShown = NSPredicate { _, _ in
            ["lio.tripmap.map", "lio.tripmap.empty", "lio.tripmap.unplaced"].contains { element($0).exists }
        }
        XCTAssertEqual(XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: mapShown, object: nil)], timeout: 10),
                       .completed, app.debugDescription)
        XCTAssertFalse(element("lio.trip-canvas.map-placeholder").exists)
        shot("canvas-map")
        itinerary.tap()

        // Switch away and back: the wish and the undone order are kept.
        today.tap()
        XCTAssertTrue(element("lio.trip-home").waitForExistence(timeout: 8), app.debugDescription)
        itinerary.tap()
        XCTAssertTrue(element("lio.trip-canvas").waitForExistence(timeout: 8), app.debugDescription)
        expandAllDays()
        XCTAssertTrue(app.staticTexts[wish].waitForExistence(timeout: 5), app.debugDescription)
        XCTAssertEqual(menuOrder(), afterWish)
        try exerciseDayTwoAdd(app, chinese: chinese, before: afterWish)
        today.tap()
        XCTAssertTrue(element("lio.trip-home").waitForExistence(timeout: 8), app.debugDescription)
        itinerary.tap()
        XCTAssertTrue(element("lio.trip-canvas").waitForExistence(timeout: 8))
        expandAllDays()
        exerciseTime(app, chinese: chinese)
    }

    private func exerciseTime(_ app: XCUIApplication, chinese: Bool) {
        let field = element(app, "lio.trip-canvas.time.field")
        let save = app.buttons["lio.trip-canvas.time.save"]
        let clear = app.buttons["lio.trip-canvas.time.clear"]
        let undo = element(app, "lio.trip-canvas.undo")
        let empty = app.staticTexts[chinese ? "添加时段" : "Add time"].firstMatch
        let old = app.staticTexts["09:00"]
        let updated = app.staticTexts["10:45"]
        let before = identifiers(app, "lio.trip-canvas.menu.")
        let label = chinese ? "修改慕田峪长城的时段" : "Edit time for Mutianyu Great Wall"
        let edit = app.buttons.matching(NSPredicate(format: "label == %@", label)).firstMatch

        let place = app.staticTexts[chinese ? "慕田峪长城" : "Mutianyu Great Wall"].firstMatch
        reveal(app, place)
        XCTAssertTrue(old.isHittable, app.debugDescription)
        XCTAssertTrue(edit.exists, app.debugDescription)
        shot(app, "time-start", chinese: chinese)
        old.tap()
        XCTAssertTrue(field.waitForExistence(timeout: 5), app.debugDescription)
        XCTAssertEqual(field.value as? String, "09:00")
        field.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: 5) + "10:45")
        XCTAssertEqual(field.value as? String, "10:45")
        if app.keyboards.firstMatch.exists {
            XCTAssertLessThanOrEqual(field.frame.maxY, app.keyboards.firstMatch.frame.minY)
        }
        shot(app, "time-form", chinese: chinese)
        save.tap()
        XCTAssertTrue(field.waitForNonExistence(timeout: 5))
        XCTAssertTrue(updated.waitForExistence(timeout: 5), app.debugDescription)
        XCTAssertTrue(updated.isHittable)
        XCTAssertEqual(identifiers(app, "lio.trip-canvas.menu."), before)
        shot(app, "time-result", chinese: chinese)
        undo.tap()
        XCTAssertTrue(old.waitForExistence(timeout: 5))
        XCTAssertFalse(undo.exists)

        old.tap()
        clear.tap()
        save.tap()
        XCTAssertTrue(field.waitForNonExistence(timeout: 5))
        XCTAssertTrue(empty.waitForExistence(timeout: 5))
        shot(app, "time-cleared", chinese: chinese)
        empty.tap()
        XCTAssertTrue(field.waitForExistence(timeout: 5))
        let tooLong = String(repeating: "1", count: 41)
        field.typeText(tooLong)
        save.tap()
        let problem = app.staticTexts["lio.trip-canvas.time.problem"]
        XCTAssertTrue(problem.waitForExistence(timeout: 5))
        XCTAssertTrue(app.keyboards.firstMatch.waitForNonExistence(timeout: 5))
        shot(app, "time-rejected", chinese: chinese)
        XCTAssertTrue(problem.isHittable, app.debugDescription)
        XCTAssertEqual(field.value as? String, tooLong)
        app.buttons[chinese ? "取消" : "Cancel"].tap()
        XCTAssertTrue(field.waitForNonExistence(timeout: 5))
        XCTAssertTrue(empty.exists)
        undo.tap()
        XCTAssertTrue(old.waitForExistence(timeout: 5))
        XCTAssertFalse(undo.exists)
        XCTAssertEqual(identifiers(app, "lio.trip-canvas.menu."), before)
    }

    private func exerciseDayTwoAdd(_ app: XCUIApplication, chinese: Bool, before: [String]) throws {
        let add = app.buttons.matching(NSPredicate(format: "label == %@",
            chinese ? "为第 2 天添加地点" : "Add a stop to day 2")).firstMatch
        let save = app.buttons["lio.trip-canvas.add.save"]
        let name = app.textFields["lio.trip-canvas.add.name"]
        let time = app.textFields["lio.trip-canvas.add.time"]
        let dinner = chinese ? "晚餐" : "Dinner"
        let undo = element(app, "lio.trip-canvas.undo")
        let menuPrefix = "lio.trip-canvas.menu."

        // Saving scrolls to the new row. At large text sizes the day heading may now be above the viewport.
        func revealAdd() {
            for _ in 0..<10 where add.exists && !add.isHittable {
                if add.frame.midY < app.frame.midY { app.swipeDown() } else { app.swipeUp() }
            }
            XCTAssertTrue(add.isHittable, app.debugDescription)
        }

        for timed in [false, true] {
            revealAdd()
            shot(app, timed ? "day-two-before-time" : "day-two-before", chinese: chinese)
            add.tap()
            XCTAssertTrue(name.waitForExistence(timeout: 5), app.debugDescription)
            XCTAssertFalse(save.isEnabled)
            // No tap on the name field. Typing must work as soon as the sheet opens.
            name.typeText(dinner)
            if timed {
                time.tap()
                time.typeText("18:30")
            }
            shot(app, timed ? "day-two-form-time" : "day-two-form", chinese: chinese)
            save.tap()
            XCTAssertTrue(name.waitForNonExistence(timeout: 5))
            XCTAssertTrue(app.staticTexts[dinner].waitForExistence(timeout: 5), app.debugDescription)
            XCTAssertEqual(app.staticTexts["18:30"].exists, timed)
            let after = identifiers(app, menuPrefix)
            // The sample has 3 places on day 1, one on day 2, an empty day 3 and the existing wish.
            XCTAssertEqual(after.count, before.count + 1)
            XCTAssertEqual(Array(after.prefix(4)), Array(before.prefix(4)))
            XCTAssertEqual(after.last, before.last)
            XCTAssertFalse(element(app, "lio.trip-canvas.save-failed").exists)
            let slot = app.staticTexts[timed ? "18:30" : (chinese ? "添加时段" : "Add time")]
            let topEdge = app.navigationBars.firstMatch.exists
                ? app.navigationBars.firstMatch.frame.maxY
                : element(app, "lio.trips.segments").frame.maxY
            XCTAssertGreaterThanOrEqual(slot.frame.minY, topEdge,
                                        "new time control must be visible below the top chrome")
            XCTAssertGreaterThanOrEqual(app.staticTexts[dinner].frame.minY, topEdge,
                                        "new place must be visible below the top chrome")
            XCTAssertTrue(app.staticTexts[dinner].isHittable)
            XCTAssertLessThan(app.staticTexts[dinner].frame.maxY, undo.frame.minY, "new place must be visible above Undo")
            shot(app, timed ? "day-two-saved-time" : "day-two-saved", chinese: chinese)
            undo.tap()
            XCTAssertTrue(app.staticTexts[dinner].waitForNonExistence(timeout: 5))
            XCTAssertFalse(app.staticTexts["18:30"].exists)
            XCTAssertEqual(identifiers(app, menuPrefix), before)
            XCTAssertFalse(undo.exists)
        }

        // An overlong time must leave both inputs editable without appending a partial stop.
        revealAdd()
        add.tap()
        XCTAssertTrue(name.waitForExistence(timeout: 5))
        name.typeText(dinner)
        let tooLong = String(repeating: "1", count: 41)
        time.tap()
        time.typeText(tooLong)
        save.tap()
        XCTAssertTrue(element(app, "lio.trip-canvas.add.problem").waitForExistence(timeout: 5))
        XCTAssertEqual(name.value as? String, dinner)
        XCTAssertEqual(time.value as? String, tooLong)
        app.buttons[chinese ? "取消" : "Cancel"].tap()
        XCTAssertTrue(name.waitForNonExistence(timeout: 5))
        XCTAssertEqual(identifiers(app, menuPrefix), before)
        XCTAssertFalse(undo.exists)
    }

    /// #1997: Offline & export → the Beijing popular route → "Use as my trip" makes its canvas and opens it; the
    /// route's page then says it is my trip and opens the same canvas again.
    private func exerciseTemplate(chinese: Bool) throws {
        let app = launchToTripHome(chinese: chinese)
        defer { app.terminate() }
        func element(_ id: String) -> XCUIElement { self.element(app, id) }
        func reveal(_ target: XCUIElement) { self.reveal(app, target) }
        func openRoute() {
            let today = element("lio.trips.segment.today")
            if today.waitForExistence(timeout: 5) { today.tap() }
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

/// #2136 B · simulator-only single-account fixture; no trip relay or live map layer.
@MainActor final class LioTripCanvasPlaceUITests: XCTestCase {
    func testTemplatePlaceChange() throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-template-replacement-acceptance", "-lio.taxi.seen-guide.v1", "YES"]
        app.launch()
        defer { app.terminate() }

        func shot(_ label: String) {
            let attachment = XCTAttachment(screenshot: app.screenshot())
            attachment.name = label
            attachment.lifetime = .keepAlways
            add(attachment)
        }
        func tap(_ key: String) {
            let button = app.buttons[key]
            XCTAssertTrue(button.waitForExistence(timeout: 5), app.debugDescription)
            button.tap()
        }
        func expectPlace(_ name: String) {
            XCTAssertTrue(app.staticTexts[name].waitForExistence(timeout: 5), app.debugDescription)
        }
        func start() {
            tap("lio.trip-canvas.menu.bj-002")
            XCTAssertTrue(app.buttons["改显示名或时段"].exists, app.debugDescription)
            tap("更换地点")
            let field = app.textFields["lio.replace.search"]
            XCTAssertTrue(field.waitForExistence(timeout: 5), app.debugDescription)
            field.tap()
            field.typeText("豫园")
        }
        func preview() {
            start()
            tap("lio.replace.choice.sh-001")
            XCTAssertEqual(app.staticTexts["lio.replace.before"].label, "故宫博物院")
            XCTAssertEqual(app.staticTexts["lio.replace.after"].label, "豫园")
        }
        func confirm() {
            preview()
            tap("lio.replace.confirm")
            XCTAssertTrue(app.buttons["lio.replace.undo"].waitForExistence(timeout: 5), app.debugDescription)
            expectPlace("豫园")
        }
        func checkMap(_ name: String) {
            app.segmentedControls["lio.trip-canvas.mode"].buttons["地图"].tap()
            let pin = app.buttons.matching(identifier: "lio.tripmap.map").element(boundBy: 1)
            XCTAssertTrue(pin.waitForExistence(timeout: 5), app.debugDescription)
            XCTAssertEqual(pin.value as? String, "bj-002")
            XCTAssertEqual(pin.label, name)
            shot("map-" + name)
            app.segmentedControls["lio.trip-canvas.mode"].buttons["时间线"].tap()
        }
        expectPlace("故宫博物院")
        start()
        tap("lio.replace.typed")
        XCTAssertTrue(app.staticTexts["lio.replace.unverified"].firstMatch.waitForExistence(timeout: 5))
        shot("unverified")
        tap("lio.replace.cancel")
        preview()
        shot("comparison")
        tap("lio.replace.cancel")
        expectPlace("故宫博物院")
        XCTAssertFalse(app.buttons["lio.replace.undo"].exists)
        confirm()
        shot("confirmed")
        checkMap("豫园")
        tap("路书")
        expectPlace("豫园")
        let stop = app.staticTexts["豫园"].firstMatch
        for _ in 0..<4 where !stop.isHittable || stop.frame.maxY > app.frame.height * 0.70 {
            let start = app.coordinate(withNormalizedOffset: CGVector(dx: 0.65, dy: 0.78))
            let end = app.coordinate(withNormalizedOffset: CGVector(dx: 0.65, dy: 0.5))
            start.press(forDuration: 0.08, thenDragTo: end, withVelocity: .slow, thenHoldForDuration: 0.2)
        }
        XCTAssertTrue(stop.isHittable, app.debugDescription)
        XCTAssertTrue(app.descendants(matching: .any)
            .matching(NSPredicate(format: "label CONTAINS %@", "福佑路168号")).firstMatch.exists, app.debugDescription)
        shot("roadbook")
        tap("打车")
        let row = app.buttons.matching(identifier: "lio.taxi.trip-row")
            .matching(NSPredicate(format: "label CONTAINS %@", "豫园")).firstMatch
        XCTAssertTrue(row.waitForExistence(timeout: 5), app.debugDescription)
        XCTAssertTrue(row.label.contains("福佑路168号"))
        shot("taxi")
        tap("取消")
        tap("画布")
        tap("lio.replace.undo")
        expectPlace("故宫博物院")
        checkMap("故宫博物院")
        confirm()
        tap("重开")
        expectPlace("豫园")
        XCTAssertFalse(app.buttons["lio.replace.undo"].exists)
        shot("reopened")

        // A newly presented menu can delete this exact stop and undo the deletion.
        tap("lio.trip-canvas.menu.bj-002")
        tap("删除")
        XCTAssertTrue(app.buttons["lio.trip-canvas.menu.bj-002"].waitForNonExistence(timeout: 5))
        tap("lio.trip-canvas.undo")
        expectPlace("豫园")
        tap("重开")
        expectPlace("豫园")
        shot("fresh-menu-undo")

        tap("lio.trip-canvas.menu.bj-002")
        tap("移到想去")
        XCTAssertTrue(app.buttons["lio.trip-canvas.undo"].waitForExistence(timeout: 5))
        app.segmentedControls["lio.trip-canvas.mode"].buttons["地图"].tap()
        let pins = app.buttons.matching(identifier: "lio.tripmap.map")
        XCTAssertTrue(pins.matching(NSPredicate(format: "value == %@", "bj-001")).firstMatch.waitForExistence(timeout: 5))
        XCTAssertFalse(pins.matching(NSPredicate(format: "value == %@", "bj-002")).firstMatch.exists)
        app.segmentedControls["lio.trip-canvas.mode"].buttons["时间线"].tap()
        tap("lio.trip-canvas.undo")
        expectPlace("豫园")
        checkMap("豫园")
        tap("重开")
        expectPlace("豫园")

        // A fresh local drag still reorders the replaced stop. Undo restores the exact row and time.
        let first = app.staticTexts["天安门广场"]
        let second = app.staticTexts["豫园"]
        XCTAssertLessThan(first.frame.midY, second.frame.midY)
        second.press(forDuration: 0.8, thenDragTo: first, withVelocity: .slow, thenHoldForDuration: 0.4)
        XCTAssertTrue(app.buttons["lio.trip-canvas.undo"].waitForExistence(timeout: 5), app.debugDescription)
        XCTAssertLessThan(second.frame.midY, first.frame.midY)
        shot("fresh-drag")
        tap("lio.trip-canvas.undo")
        XCTAssertTrue(app.buttons["lio.trip-canvas.undo"].waitForNonExistence(timeout: 5))
        XCTAssertLessThan(first.frame.midY, second.frame.midY)
        XCTAssertTrue(app.staticTexts["09:45"].exists)
        shot("fresh-drag-undo")
    }
}
