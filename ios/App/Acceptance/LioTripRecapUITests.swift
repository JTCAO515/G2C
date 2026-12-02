import XCTest

@MainActor final class LioTripRecapUITests: XCTestCase {
    func testEveningCanMakeTodaysPage() {
        let app = openTrips(scene: "evening")
        defer { app.terminate() }
        let entry = app.buttons["lio.trip-home.today-page"]
        XCTAssertTrue(entry.waitForExistence(timeout: 8))
        capture(app, "evening-entry")
        entry.tap()
        let share = app.buttons["lio.trip-home.today-page.share"]
        XCTAssertTrue(share.waitForExistence(timeout: 8))
        XCTAssertTrue(share.isEnabled)
        capture(app, "evening-today-page")
    }

    func testEndedCanPageThroughRecapAndOfferLongImage() {
        let app = openTrips(scene: "ended")
        defer { app.terminate() }
        let entry = app.buttons["lio.trip-home.recap"]
        XCTAssertTrue(entry.waitForExistence(timeout: 8))
        capture(app, "ended-entry")
        entry.tap()

        let pages = [
            ("cover", "Your China trip"), ("overview", "The trip in numbers"),
            ("visited", "Places you marked as visited"), ("stamps", "Stamps collected"),
            ("checkmarks", "Things you checked off"), ("fromLio", "A word from Lio"),
            ("export", "Keep a page of your trip")
        ]
        let viewport = app.frame.insetBy(dx: 0, dy: app.frame.height * 0.18)
        for (index, page) in pages.enumerated() {
            if index > 0 {
                let start = app.coordinate(withNormalizedOffset: CGVector(dx: 0.55, dy: 0.83))
                let end = app.coordinate(withNormalizedOffset: CGVector(dx: 0.55, dy: 0.23))
                start.press(forDuration: 0.05, thenDragTo: end)
            }
            let heading = app.staticTexts["lio.trip-home.recap.page.\(page.0)"]
            let inViewport = NSPredicate { _, _ in
                guard heading.exists else { return false }
                let frame = heading.frame
                return !frame.isEmpty && viewport.contains(frame)
            }
            let centered = XCTNSPredicateExpectation(predicate: inViewport, object: nil)
            XCTAssertEqual(XCTWaiter.wait(for: [centered], timeout: 6), .completed,
                           "Recap page \(page.0) did not settle inside the visible viewport")
            XCTAssertEqual(heading.label, page.1)
            capture(app, "recap-page-\(index + 1)")
        }
        XCTAssertTrue(app.buttons["lio.trip-home.recap.save"].isEnabled)
    }

    func testFlagsOffKeepExistingTripActions() {
        let evening = openTrips(scene: "evening")
        XCTAssertFalse(evening.buttons["lio.trip-home.today-page"].exists)
        capture(evening, "evening-off")
        evening.terminate()
        let ended = openTrips(scene: "ended")
        defer { ended.terminate() }
        XCTAssertFalse(ended.buttons["lio.trip-home.recap"].exists)
        XCTAssertTrue(ended.buttons["lio.trip-home.now.new-trip"].isEnabled)
        capture(ended, "ended-off")
    }

    private func openTrips(scene: String) -> XCUIApplication {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-trip-home-preview", scene, "-cj.ui.language.v1", "en",
                               "-lio.ui.appearance.v1", "light", "-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryL"]
        app.launch()
        let tab = app.tabBars.buttons["Trips"]
        XCTAssertTrue(tab.waitForExistence(timeout: 12))
        tab.tap()
        XCTAssertTrue(app.scrollViews["lio.trip-home"].waitForExistence(timeout: 8))
        return app
    }

    private func capture(_ app: XCUIApplication, _ name: String) {
        let attachment = XCTAttachment(screenshot: app.screenshot())
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
    }
}
