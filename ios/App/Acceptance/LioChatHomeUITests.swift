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
        XCTAssertTrue(strip.label.contains("Top priority:"))
        XCTAssertGreaterThanOrEqual(strip.frame.height, 44)
        XCTAssertTrue(app.buttons["lio.chat-home.idea.shanghai.bund"].exists)
        XCTAssertFalse(app.buttons["lio.chat-home.idea.beijing.hutong"].exists)
        attach(app, "rc-2-en-light-with-trip")
        strip.tap()
        XCTAssertTrue(app.tabBars.buttons["Trips"].isSelected)
        let header = app.descendants(matching: .any)["lio.trip-home.header"].firstMatch
        XCTAssertTrue(header.waitForExistence(timeout: 10))
    }

    /// #2328: at the largest text size the ideas are full-width lines and the shortcuts sit two to a row.
    func testLargestTextKeepsTheIdeasAndShortcutsReachable() {
        continueAfterFailure = false
        let app = launch(chinese: true, dark: false, largest: true, hideWelcome: true)
        let first = app.buttons["lio.chat-home.idea.beijing.hutong"]
        XCTAssertTrue(first.waitForExistence(timeout: 10))
        XCTAssertEqual(first.label, "胡同, 走着逛胡同，半天")
        for index in 0..<4 {
            let shortcut = app.buttons["lio.example.\(index)"]
            for _ in 0..<4 where !shortcut.isHittable { app.swipeUp() }
            XCTAssertTrue(shortcut.isHittable, "\(index)")
            XCTAssertGreaterThanOrEqual(shortcut.frame.height, 44)
        }
        let later = app.buttons["lio.chat-home.idea.beijing.duck"]
        for _ in 0..<4 where !later.isHittable { app.swipeUp() }
        XCTAssertTrue(later.isHittable, app.debugDescription)
        XCTAssertEqual(later.label, "烤鸭, 本地人去哪吃烤鸭")
        attach(app, "rc-2-zh-light-accessibility-largest")
    }

    /// #3432 (`G2C_RD_NO_HOME_PILLS_ENABLED`): with the Eat/Go/See/Stay row removed, the home keeps the greeting,
    /// the ideas and a working input, and the ideas move up into the row's place. Only a build with the flag on can
    /// show this: `check_lio_chat_home.py --no-home-pills` builds one and sets TEST_RUNNER_G2C_EXPECT_NO_HOME_PILLS.
    func testNoHomePillsKeepsGreetingIdeasAndInput() throws {
        guard ProcessInfo.processInfo.environment["G2C_EXPECT_NO_HOME_PILLS"] == "1" else {
            throw XCTSkip("Needs a G2C_RD_NO_HOME_PILLS_ENABLED=YES build (check_lio_chat_home.py --no-home-pills)")
        }
        for chinese in [false, true] { try exerciseWithoutPills(chinese: chinese) }
    }

    /// Greeting bubble bottom (`lio.opening` maxY) to the first idea's top, in points. The lion figure between them
    /// is hidden from accessibility, so the bubble is the stable anchor. Measured 2026-12-18 with this suite's
    /// fixture on iPhone 16 Pro, iOS 27.2, text size L, light, en and zh alike: flag off, bubble bottom (206.8) to
    /// the shortcut row top (434.3) = 227.5, and to the first idea = 331.2 (row 87.7 + spacing 16); flag on, bubble
    /// bottom to the first idea = 227.5. The bound is the off-build gap to the row plus half a spacing, so a leftover
    /// empty row (331.2) or a leftover 16 pt spacing (243.5) fails.
    private static let maxGreetingToFirstIdea: CGFloat = 236

    private func exerciseWithoutPills(chinese: Bool) throws {
        continueAfterFailure = false
        let language = chinese ? "zh" : "en"
        let app = launch(chinese: chinese, dark: false, hideWelcome: true)
        let home = app.descendants(matching: .any)["lio.chat-home"].firstMatch
        XCTAssertTrue(home.waitForExistence(timeout: 10), app.debugDescription)
        let idea = app.buttons["lio.chat-home.idea.beijing.hutong"]
        XCTAssertTrue(idea.waitForExistence(timeout: 10), app.debugDescription)
        XCTAssertEqual(app.descendants(matching: .any)
            .matching(NSPredicate(format: "identifier BEGINSWITH %@", "lio.example.")).count, 0, app.debugDescription)
        let opening = app.descendants(matching: .any)["lio.opening"].firstMatch
        XCTAssertTrue(opening.exists, app.debugDescription)
        let composer = app.descendants(matching: .any)["lio.composer"].firstMatch
        let usable = XCTNSPredicateExpectation(
            predicate: NSPredicate(format: "exists == true AND enabled == true AND hittable == true"), object: composer)
        XCTAssertEqual(XCTWaiter.wait(for: [usable], timeout: 5), .completed, app.debugDescription)
        let gap = idea.frame.minY - opening.frame.maxY
        XCTContext.runActivity(named: "rc-nopills-\(language)-light gap \(gap): \(opening.frame) to \(idea.frame)") { _ in }
        XCTAssertGreaterThan(gap, 0, "\(opening.frame) \(idea.frame)")
        XCTAssertLessThanOrEqual(gap, Self.maxGreetingToFirstIdea, "\(opening.frame) \(idea.frame)")
        attach(app, "rc-nopills-\(language)-light")

        let question = chinese ? "上海哪里吃小笼包？" : "Where to eat xiaolongbao in Shanghai?"
        composer.tap()
        composer.typeText(question)
        XCTAssertEqual(composer.value as? String, question)
        app.buttons["lio.send"].tap()
        // The fixture's synthetic service answers with this same line in both languages.
        XCTAssertTrue(app.staticTexts["A synthetic reply."].waitForExistence(timeout: 10), app.debugDescription)
        app.terminate()
    }

    private func exercise(chinese: Bool, dark: Bool) throws {
        continueAfterFailure = false
        let size = "\(chinese ? "zh" : "en")-\(dark ? "dark" : "light")"
        let legacy = launch(chinese: chinese, dark: dark, redesign: false)
        // JT-20261217-001 04 removed the old home's four shortcuts (change approved 12-18). The old home is loaded
        // once its greeting shows; it then has a usable input, no shortcuts and nothing from the redesigned home.
        XCTAssertTrue(legacy.descendants(matching: .any)["lio.opening"].firstMatch.waitForExistence(timeout: 10),
                      legacy.debugDescription)
        let legacyComposer = legacy.descendants(matching: .any)["lio.composer"].firstMatch
        // Wait, not one read: the greeting can appear a moment before the glass input above the tab bar finishes its
        // entrance, so a single read just after the greeting can still find the input not yet hittable.
        let legacyInput = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
            legacyComposer.exists && legacyComposer.isEnabled && legacyComposer.isHittable
        }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [legacyInput], timeout: 5), .completed, legacy.debugDescription)
        for index in 0..<4 { XCTAssertFalse(legacy.buttons["lio.example.\(index)"].exists, "\(index)") }
        XCTAssertEqual(legacy.descendants(matching: .any)
            .matching(NSPredicate(format: "identifier BEGINSWITH %@", "lio.chat-home.")).count, 0)
        XCTAssertFalse(legacy.buttons["lio.chat-home.idea.beijing.hutong"].exists)
        XCTAssertFalse(legacy.buttons["lio.chat-home.now"].exists)
        attach(legacy, "rc-2-\(size)-off")
        legacy.terminate()

        let welcome = launch(chinese: chinese, dark: dark)
        let welcomeCard = welcome.descendants(matching: .any)["lio.welcome.card"].firstMatch
        XCTAssertTrue(welcomeCard.waitForExistence(timeout: 10))
        for id in ["lio.welcome.plan", "lio.welcome.in-china", "lio.welcome.help", "lio.welcome.skip"] {
            XCTAssertTrue(welcome.buttons[id].exists, id)
        }
        XCTAssertFalse(welcome.buttons["lio.example.0"].exists)
        attach(welcome, "rc-2-\(size)-welcome")
        welcome.terminate()

        let app = launch(chinese: chinese, dark: dark, hideWelcome: true)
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
            app.buttons["lio.chat.settings"].tap()
            let settings = app.navigationBars[chinese ? "设置" : "Settings"]
            XCTAssertTrue(settings.waitForExistence(timeout: 5), app.debugDescription)
            settings.buttons.firstMatch.tap()
            XCTAssertTrue(app.keyboards.firstMatch.waitForNonExistence(timeout: 5))
        }
        let me = app.tabBars.buttons[chinese ? "我的" : "Me"]
        me.tap()
        // Wait, not one read: the tab bar reports the new selection only after the tab switch is committed, which
        // can lag the tap by a frame or two, so reading `isSelected` straight after the tap can still see Lio.
        let meSelected = XCTNSPredicateExpectation(predicate: NSPredicate(format: "selected == true"), object: me)
        XCTAssertEqual(XCTWaiter.wait(for: [meSelected], timeout: 5), .completed, app.debugDescription)
        // JT-20261217-001 02 moved the host's menu, with this sample's send count, from Me to Lio's Settings.
        app.tabBars.buttons["Lio"].tap()
        app.buttons["lio.chat.settings"].tap()
        let settingsPage = app.navigationBars[chinese ? "设置" : "Settings"]
        XCTAssertTrue(settingsPage.waitForExistence(timeout: 5), app.debugDescription)
        let sends = app.staticTexts["fixture.chat-home.sent"]
        for _ in 0..<4 where !sends.isHittable { app.swipeUp() }
        XCTAssertTrue(sends.waitForExistence(timeout: 10), app.debugDescription)
        let noSends = XCTNSPredicateExpectation(predicate: NSPredicate(format: "label == %@", "0"), object: sends)
        XCTAssertEqual(XCTWaiter.wait(for: [noSends], timeout: 5), .completed)
        settingsPage.buttons.firstMatch.tap()
        XCTAssertTrue(firstShortcut.waitForExistence(timeout: 5), app.debugDescription)
        firstShortcut.tap()
        XCTAssertEqual(composer.value as? String, chinese ? "美食：" : "Food: ")
        // #2328: the lion takes the shortcut's pose and says its line.
        XCTAssertEqual(app.staticTexts["lio.opening"].label,
                       chinese ? "饿了吗？告诉我城市和口味。" : "Hungry? Tell me the city and what you like.")
        XCTAssertTrue(firstShortcut.isSelected)
        if !chinese && !dark {
            app.buttons["lio.send"].tap()
            XCTAssertTrue(app.staticTexts["A synthetic reply."].waitForExistence(timeout: 10))
            XCTAssertFalse(idea.exists)
        }
    }

    private func launch(chinese: Bool, dark: Bool, redesign: Bool = true,
                        currentTrip: Bool = false, largest: Bool = false, hideWelcome: Bool = false) -> XCUIApplication {
        let app = XCUIApplication(bundleIdentifier: "space.go2china.chathome.acceptance")
        app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", chinese ? "zh-Hans" : "en",
                               "-lio.ui.appearance.v1", dark ? "dark" : "light",
                               "-UIPreferredContentSizeCategoryName",
                               largest ? "UICTContentSizeCategoryAccessibilityXXXL" : "UICTContentSizeCategoryL"]
        if redesign { app.launchArguments.append("--lio-chat-home-redesign") }
        if currentTrip { app.launchArguments.append("--lio-chat-home-current-trip") }
        if hideWelcome { app.launchArguments.append("--lio-hide-welcome") }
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
