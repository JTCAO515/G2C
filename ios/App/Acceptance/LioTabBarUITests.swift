import XCTest

@MainActor final class LioTabBarUITests: XCTestCase {
    /// The floating bar (2026-12-07): Trip, Tools and Me in the pill, then Ask Lio in its own circle.
    func testFourTabsAppearInOrderAndToolsStaysSelectedOnReturn() throws {
        continueAfterFailure = false
        for (language, labels) in [("en", ["Trip", "Tools", "Me", "Ask Lio"]),
                                  ("zh-Hans", ["行程", "工具", "我的", "问 Lio"])] {
            let app = XCUIApplication(bundleIdentifier: "space.go2china.tab.acceptance")
            app.launchArguments = ["--lio-preview", "--lio-tab-order-acceptance", "-cj.ui.language.v1", language]
            app.launch()
            defer { app.terminate() }
            let tabs = labels.map { app.tabBars.buttons[$0] }
            let (trip, tools, me, chat) = (tabs[0], tabs[1], tabs[2], tabs[3])
            XCTAssertTrue(chat.waitForExistence(timeout: 10))
            XCTAssertEqual(app.tabBars.buttons.count, 4)
            for pair in zip(tabs, tabs.dropFirst()) {
                XCTAssertLessThan(pair.0.frame.midX, pair.1.frame.midX)
            }
            XCTAssertTrue(chat.isSelected)
            try audit(app, name: "four-tabs-\(language)")
            tools.tap()
            let translation = app.buttons["lio.tools.translation"]
            XCTAssertTrue(translation.waitForExistence(timeout: 5))
            // Tapping the selected tab again returns it to its root page, as the system tab bar did.
            translation.tap()
            let editor = app.descendants(matching: .any)["lio.translation.input"]
            XCTAssertTrue(editor.waitForExistence(timeout: 6))
            XCTAssertTrue(tools.isHittable)
            tools.tap()
            let popped = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in !editor.exists }, object: nil)
            XCTAssertEqual(XCTWaiter.wait(for: [popped], timeout: 8), .completed)
            XCTAssertTrue(translation.waitForExistence(timeout: 5))
            XCTAssertTrue(tools.isSelected)
            XCUIDevice.shared.press(.home)
            app.activate()
            XCTAssertTrue(tools.isSelected)
            let tripsAvailable = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in trip.isHittable }, object: nil)
            XCTAssertEqual(XCTWaiter.wait(for: [tripsAvailable], timeout: 8), .completed)
            trip.tap()
            XCTAssertTrue(trip.isSelected)
            me.tap()
            XCTAssertTrue(me.isSelected)
            chat.tap()
            XCTAssertTrue(chat.isSelected)
        }
    }
    func testEnglishLightHomeAndHistoryTabs() throws { try exercise(chinese: false, appearance: "light") }
    func testChineseLightHomeAndHistoryTabs() throws { try exercise(chinese: true, appearance: "light") }
    func testEnglishDarkHomeAndHistoryTabs() throws { try exercise(chinese: false, appearance: "dark") }
    func testChineseDarkHomeAndHistoryTabs() throws { try exercise(chinese: true, appearance: "dark") }

    private func exercise(chinese: Bool, appearance: String) throws {
        continueAfterFailure = false
        for history in [false, true] {
            let app = XCUIApplication(bundleIdentifier: "space.go2china.tab.acceptance")
            app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", chinese ? "zh-Hans" : "en",
                                   "-lio.ui.appearance.v1", appearance,
                                   "-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryL"]
            if history { app.launchArguments += ["--lio-tab-history-acceptance", "--lio-archive-acceptance"] }
            app.launch()
            defer { app.terminate() }
            let chat = app.tabBars.buttons[chinese ? "问 Lio" : "Ask Lio"]
            let trips = app.tabBars.buttons[chinese ? "行程" : "Trip"]
            XCTAssertTrue(chat.waitForExistence(timeout: 12))
            XCTAssertTrue(chat.isSelected)
            XCTAssertTrue(trips.isEnabled)
            XCTAssertFalse(trips.isSelected)
            if history {
                let body = app.staticTexts["An earlier reply."]
                XCTAssertTrue(body.waitForExistence(timeout: 8))
                let ready = XCTNSPredicateExpectation(predicate: NSPredicate(format: "value == %@", chinese ? "回复已完成" : "Reply complete"), object: body)
                XCTAssertEqual(XCTWaiter.wait(for: [ready], timeout: 8), .completed)
            } else {
                XCTAssertTrue(app.staticTexts["lio.opening"].waitForExistence(timeout: 8))
            }
            try audit(app, name: history ? "history-chat-initial" : "ordinary-home")
            trips.tap()
            XCTAssertTrue(trips.isSelected)
            XCTAssertFalse(chat.isSelected)
            XCTAssertTrue(chat.isEnabled)
            try audit(app, name: "trips-selected")
            chat.tap()
            XCTAssertTrue(chat.isSelected)
            XCTAssertFalse(trips.isSelected)
            if history {
                app.buttons["lio.chat.settings"].tap()
                let entry = app.buttons["lio.archive"]
                XCTAssertTrue(entry.waitForExistence(timeout: 8))
                entry.tap()
                let historyPage = app.navigationBars[chinese ? "旧对话" : "Past chats"]
                XCTAssertTrue(historyPage.waitForExistence(timeout: 8))
                let row = app.buttons["A past question"]
                XCTAssertTrue(row.waitForExistence(timeout: 8))
                XCTAssertFalse(app.staticTexts[chinese ? "暂时打不开旧对话列表。" : "Couldn’t read the chat list."].exists)
                try audit(app, name: "existing-chat-history-entry")
                row.tap()
                let detail = app.navigationBars[chinese ? "只读" : "Read only"]
                XCTAssertTrue(detail.waitForExistence(timeout: 8))
                XCTAssertTrue(app.staticTexts["A separate reply."].waitForExistence(timeout: 8))
                XCTAssertFalse(app.descendants(matching: .any)["lio.composer"].firstMatch.exists)
                XCTAssertFalse(app.buttons["lio.send"].exists)
                try audit(app, name: "read-only-chat")
                detail.buttons.firstMatch.tap()
                historyPage.buttons.firstMatch.tap()
                app.navigationBars[chinese ? "设置" : "Settings"].buttons.firstMatch.tap()
                XCTAssertTrue(app.staticTexts["An earlier reply."].waitForExistence(timeout: 8))
                XCTAssertTrue(chat.isSelected)
            } else {
                try audit(app, name: "ordinary-home-return")
            }
            app.terminate()
        }
    }

    private func audit(_ app: XCUIApplication, name: String) throws {
        let screenshot = XCTAttachment(screenshot: app.screenshot())
        screenshot.name = name; screenshot.lifetime = .keepAlways; add(screenshot)
        try app.performAccessibilityAudit(for: .all) { issue in
            let detail = XCTAttachment(string: issue.detailedDescription + "\n" + (issue.element?.debugDescription ?? "No element") + "\n" + app.debugDescription)
            detail.name = name + "-all-issue"; detail.lifetime = .keepAlways; self.add(detail)
            return false
        }
    }
}

@MainActor final class LioTripLandingUITests: XCTestCase {
    func testRedesignColdLanding() { exercise(redesign: true) }
    func testExistingColdLanding() { exercise(redesign: false) }

    private func exercise(redesign: Bool) {
        continueAfterFailure = false
        for chinese in [false, true] {
            let language = chinese ? "zh-Hans" : "en"
            for phase in ["before", "china"] {
                let app = XCUIApplication(bundleIdentifier: "space.go2china.tab.acceptance")
                app.launchArguments = ["--lio-preview", "--lio-trip-home-preview", phase, "-cj.ui.language.v1", language,
                                       "-lio.ui.appearance.v1", "light"]
                app.launch()
                defer { app.terminate() }

                let chat = app.tabBars.buttons[chinese ? "问 Lio" : "Ask Lio"]
                let trips = app.tabBars.buttons[chinese ? "行程" : "Trip"]
                XCTAssertTrue(chat.waitForExistence(timeout: 10))
                let landsOnTrip = redesign && phase == "china"
                XCTAssertEqual(trips.isSelected, landsOnTrip)
                XCTAssertEqual(chat.isSelected, !landsOnTrip)
                capture(app, name: "\(language)-\(phase)-cold-\(redesign)")

                if phase == "china" {
                    if !landsOnTrip { trips.tap() }
                    let schedule = chinese ? (redesign ? "每天安排" : "日程") : "Day by day"
                    XCTAssertTrue(app.staticTexts[schedule].waitForExistence(timeout: 5))
                    capture(app, name: "\(language)-\(phase)-schedule-\(redesign)")
                    chat.tap()
                    XCUIDevice.shared.press(.home)
                    app.activate()
                    XCTAssertTrue(chat.isSelected)
                }
            }
        }
    }

    private func capture(_ app: XCUIApplication, name: String) {
        let screenshot = XCTAttachment(screenshot: app.screenshot())
        screenshot.name = name
        screenshot.lifetime = .keepAlways
        add(screenshot)
    }
}
