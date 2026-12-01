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

        let titles = ["Your China trip", "The trip in numbers", "Places you marked as visited", "Stamps collected",
                      "Things you checked off", "A word from Lio", "Keep a page of your trip"]
        for (index, title) in titles.enumerated() {
            if index > 0 {
                let start = app.coordinate(withNormalizedOffset: CGVector(dx: 0.55, dy: 0.83))
                let end = app.coordinate(withNormalizedOffset: CGVector(dx: 0.55, dy: 0.23))
                start.press(forDuration: 0.05, thenDragTo: end)
            }
            let visible = app.staticTexts[title]
            XCTAssertTrue(visible.waitForExistence(timeout: 6))
            XCTAssertTrue(visible.isHittable)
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
