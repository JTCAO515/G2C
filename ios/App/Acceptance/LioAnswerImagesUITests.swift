import XCTest

@MainActor final class LioAnswerImagesUITests: XCTestCase {
    func testPlaceImagesEnglish() { exercisePlaces(chinese: false) }
    func testPlaceImagesChinese() { exercisePlaces(chinese: true) }

    private func exercisePlaces(chinese: Bool) {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.answerimages.acceptance")
        let language = chinese ? "zh-Hans" : "en"
        let base = ["--lio-preview", "-cj.ui.language.v1", language]
        let answer = app.staticTexts["fixture.answer.text"]
        let picture = app.buttons["lio.answer.place.pl_bj_gugong"]
        let placeholder = app.buttons["lio.answer.place.pl_bj_jingshan"]

        app.launchArguments = base + ["-lio.ui.appearance.v1", "light"]
        app.launch()
        XCTAssertTrue(answer.waitForExistence(timeout: 10))
        XCTAssertFalse(picture.exists)
        XCTAssertFalse(placeholder.exists)
        capture(app, name: "rc-5-\(language)-flag-off")
        app.terminate()

        for appearance in ["light", "dark"] {
            app.launchArguments = base + ["--lio-place-images-on", "-lio.ui.appearance.v1", appearance]
            app.launch()
            XCTAssertTrue(answer.waitForExistence(timeout: 10))
            XCTAssertTrue(picture.waitForExistence(timeout: 5))
            XCTAssertTrue(placeholder.exists)
            XCTAssertGreaterThanOrEqual(picture.frame.height, 44)
            XCTAssertTrue(picture.label.contains("故宫博物院"))
            XCTAssertEqual(picture.label.contains("The Palace Museum"), !chinese)
            XCTAssertTrue(placeholder.label.contains("景山公园"))
            XCTAssertGreaterThan(placeholder.frame.minX, picture.frame.minX)
            capture(app, name: "rc-5-\(language)-\(appearance)")
            picture.tap()
            XCTAssertTrue(app.staticTexts["lio.place.bubble.name"].waitForExistence(timeout: 5))
            app.buttons["lio.place.bubble.more"].tap()
            XCTAssertTrue(app.staticTexts["lio.place.name"].waitForExistence(timeout: 6))
            app.buttons["lio.place.bubble.page.close"].tap()
            XCTAssertTrue(picture.waitForExistence(timeout: 6))
            app.terminate()
        }
    }

    func testHowToPagesCanBeSwiped() {
        let app = XCUIApplication(bundleIdentifier: "space.go2china.answerimages.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-place-images-on", "--lio-howto-fixture", "-cj.ui.language.v1", "en"]
        app.launch()
        defer { app.terminate() }
        let first = app.staticTexts["First step"]
        XCTAssertTrue(first.waitForExistence(timeout: 10))
        for _ in 0..<3 where !first.isHittable { app.swipeUp() }
        XCTAssertTrue(first.isHittable)
        app.scrollViews["lio.howto.pages.sample"].swipeLeft()
        let next = app.staticTexts["Second step"]
        let visible = XCTNSPredicateExpectation(predicate: NSPredicate(format: "hittable == true"), object: next)
        XCTAssertEqual(XCTWaiter.wait(for: [visible], timeout: 5), .completed)
        capture(app, name: "rc-5-howto")
    }

    private func capture(_ app: XCUIApplication, name: String) {
        let image = XCTAttachment(screenshot: app.screenshot())
        image.name = name
        image.lifetime = .keepAlways
        add(image)
    }
}
