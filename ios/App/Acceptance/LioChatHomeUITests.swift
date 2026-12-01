import XCTest

@MainActor final class LioChatHomeUITests: XCTestCase {
    func testEnglishLight() throws { try exercise(chinese: false, dark: false) }
    func testEnglishDark() throws { try exercise(chinese: false, dark: true) }
    func testChineseLight() throws { try exercise(chinese: true, dark: false) }
    func testChineseDark() throws { try exercise(chinese: true, dark: true) }

    func testCurrentTripUsesItsCityAndOpensTripsTab() {
        continueAfterFailure = false
        let app = launch(chinese: false, dark: false, currentTrip: true)
        let strip = app.buttons["lio.chat-home.now"]
        XCTAssertTrue(strip.waitForExistence(timeout: 10))
        XCTAssertTrue(strip.label.contains("Shanghai"))
        XCTAssertTrue(strip.label.contains("4 days"))
        XCTAssertTrue(strip.label.contains("Next:"))
        XCTAssertGreaterThanOrEqual(strip.frame.height, 44)
        XCTAssertTrue(app.buttons["lio.chat-home.idea.shanghai.bund"].exists)
        XCTAssertFalse(app.buttons["lio.chat-home.idea.beijing.hutong"].exists)
        attach(app, "rc-2-en-light-with-trip")
        strip.tap()
        XCTAssertTrue(app.tabBars.buttons["Trips"].isSelected)
        let header = app.descendants(matching: .any)["lio.trip-home.header"].firstMatch
        XCTAssertTrue(header.waitForExistence(timeout: 10))
    }

    func testLargestTextCanSwipeTheIdeas() {
        continueAfterFailure = false
        let app = launch(chinese: true, dark: false, largest: true)
        let first = app.buttons["lio.chat-home.idea.beijing.hutong"]
        XCTAssertTrue(first.waitForExistence(timeout: 10))
        XCTAssertTrue(first.isHittable)
        let ideas = app.scrollViews["lio.chat-home.ideas"]
        XCTAssertTrue(ideas.exists)
        XCTAssertGreaterThan(first.frame.height, 176)
        attach(app, "rc-2-zh-light-accessibility-largest-first")
        let later = app.buttons["lio.chat-home.idea.beijing.wall"]
        let start = first.coordinate(withNormalizedOffset: CGVector(dx: 0.86, dy: 0.11))
        let end = first.coordinate(withNormalizedOffset: CGVector(dx: 0.17, dy: 0.11))
        // Use the visible upper image area. At AX5 much of the carousel frame is below the viewport.
        start.press(forDuration: 0.05, thenDragTo: end, withVelocity: .slow, thenHoldForDuration: 0.1)
        XCTAssertTrue(later.isHittable, app.debugDescription)
        // The entire label and hook remain available after the carousel scrolls.
        XCTAssertEqual(later.label, "长城, 人少的那一段长城")
        attach(app, "rc-2-zh-light-accessibility-largest-swiped")
    }

    private func exercise(chinese: Bool, dark: Bool) throws {
        continueAfterFailure = false
        let size = "\(chinese ? "zh" : "en")-\(dark ? "dark" : "light")"
        let legacy = launch(chinese: chinese, dark: dark, redesign: false)
        let legacyFirst = legacy.buttons["lio.example.0"]
        XCTAssertTrue(legacyFirst.waitForExistence(timeout: 10))
        XCTAssertEqual(legacyFirst.label, chinese ? "天气" : "Weather")
        XCTAssertFalse(legacy.buttons["lio.chat-home.idea.beijing.hutong"].exists)
        XCTAssertFalse(legacy.buttons["lio.chat-home.now"].exists)
        attach(legacy, "rc-2-\(size)-off")
        legacy.terminate()

        let app = launch(chinese: chinese, dark: dark)
        let idea = app.buttons["lio.chat-home.idea.beijing.hutong"]
        XCTAssertTrue(idea.waitForExistence(timeout: 10))
        XCTAssertFalse(app.buttons["lio.chat-home.now"].exists)
        let firstShortcut = app.buttons["lio.example.0"]
        XCTAssertEqual(firstShortcut.label, chinese ? "美食" : "Eat")
        XCTAssertGreaterThanOrEqual(firstShortcut.frame.height, 44)
        attach(app, "rc-2-\(size)-on")

        idea.tap()
        let composer = app.descendants(matching: .any)["lio.composer"].firstMatch
        let hook = chinese ? "走着逛胡同，半天" : "Hutongs on foot, half a day"
        XCTAssertTrue((composer.value as? String)?.contains(hook) == true)
        XCTAssertFalse(app.staticTexts["A synthetic reply."].exists)
        // Filling the draft focuses the composer, so dismiss its keyboard before tapping the tab bar.
        if app.keyboards.firstMatch.exists {
            app.buttons["lio.menu"].tap()
            let done = app.navigationBars.buttons[chinese ? "完成" : "Done"]
            XCTAssertTrue(done.waitForExistence(timeout: 5), app.debugDescription)
            done.tap()
            XCTAssertTrue(app.keyboards.firstMatch.waitForNonExistence(timeout: 5))
        }
        let me = app.tabBars.buttons[chinese ? "我的" : "Me"]
        me.tap()
        XCTAssertTrue(me.isSelected)
        let sends = app.staticTexts["fixture.chat-home.sent"]
        for _ in 0..<4 where !sends.isHittable { app.swipeUp() }
        XCTAssertTrue(sends.waitForExistence(timeout: 10), app.debugDescription)
        let noSends = XCTNSPredicateExpectation(predicate: NSPredicate(format: "label == %@", "0"), object: sends)
        XCTAssertEqual(XCTWaiter.wait(for: [noSends], timeout: 5), .completed)
        app.tabBars.buttons[chinese ? "聊天" : "Chat"].tap()
        firstShortcut.tap()
        XCTAssertEqual(composer.value as? String, chinese ? "美食：" : "Food: ")
        if !chinese && !dark {
            app.buttons["lio.send"].tap()
            XCTAssertTrue(app.staticTexts["A synthetic reply."].waitForExistence(timeout: 10))
            XCTAssertFalse(idea.exists)
        }
    }

    private func launch(chinese: Bool, dark: Bool, redesign: Bool = true,
                        currentTrip: Bool = false, largest: Bool = false) -> XCUIApplication {
        let app = XCUIApplication(bundleIdentifier: "space.go2china.chathome.acceptance")
        app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", chinese ? "zh-Hans" : "en",
                               "-lio.ui.appearance.v1", dark ? "dark" : "light",
                               "-UIPreferredContentSizeCategoryName",
                               largest ? "UICTContentSizeCategoryAccessibilityXXXL" : "UICTContentSizeCategoryL"]
        if redesign { app.launchArguments.append("--lio-chat-home-redesign") }
        if currentTrip { app.launchArguments.append("--lio-chat-home-current-trip") }
        app.launch()
        return app
    }

    private func attach(_ app: XCUIApplication, _ name: String) {
        let image = XCTAttachment(screenshot: app.screenshot())
        image.name = name
        image.lifetime = .keepAlways
        add(image)
    }
}
