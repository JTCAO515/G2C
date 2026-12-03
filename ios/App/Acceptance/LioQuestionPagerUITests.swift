import XCTest

@MainActor final class LioQuestionPagerUITests: XCTestCase {
    func testRedesignQuestionPagerEnglish() { exerciseRedesignQuestionPager(chinese: false) }
    func testRedesignQuestionPagerChinese() { exerciseRedesignQuestionPager(chinese: true) }

    private func exerciseRedesignQuestionPager(chinese: Bool) {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.questionpager.acceptance")
        let baseArguments = ["--lio-preview",
                             "-cj.ui.language.v1", chinese ? "zh-Hans" : "en"]
        let expectedReply = chinese
            ? "兴趣：历史文化\n兴趣：当地美食\n节奏：适中\n城市：上海"
            : "Interests: History\nInterests: Food\nPace: Moderate\nCity: Shanghai"
        let history = app.buttons["lio.questions.pager-sample.interests.history"]
        let food = app.buttons["lio.questions.pager-sample.interests.food"]
        let pace = app.buttons["lio.questions.pager-sample.pace.moderate"]
        let city = app.buttons["lio.questions.pager-sample.city.shanghai"]
        let next = app.buttons["lio.questions.next.interests"]
        let submit = app.buttons["lio.questions.continue"]
        let planNow = app.buttons["lio.exit.plan_now"]
        let count = app.staticTexts["fixture.pager.send-count"]
        let sent = app.staticTexts["fixture.pager.sent"]

        app.launchArguments = baseArguments + ["-lio.ui.appearance.v1", "light"]
        app.launch()
        XCTAssertTrue(history.waitForExistence(timeout: 10))
        XCTAssertFalse(next.exists)
        let legacyImage = XCTAttachment(screenshot: app.screenshot())
        legacyImage.name = "rc-3-questions-\(chinese ? "zh" : "en")-flag-off"
        legacyImage.lifetime = .keepAlways
        add(legacyImage)
        food.tap()
        history.tap()
        for element in [pace, city, submit] {
            for _ in 0..<4 {
                if element.isHittable { break }
                app.swipeUp()
            }
            XCTAssertTrue(element.isHittable)
            element.tap()
        }
        for _ in 0..<4 {
            if sent.isHittable { break }
            app.swipeUp()
        }
        XCTAssertEqual(count.label, "1")
        XCTAssertEqual(sent.label, expectedReply)
        app.terminate()

        for dark in [false, true] {
            app.launchArguments = baseArguments + ["--lio-question-cards-on", "-lio.ui.appearance.v1", dark ? "dark" : "light"]
            app.launch()
            XCTAssertTrue(history.waitForExistence(timeout: 10))
            XCTAssertGreaterThanOrEqual(history.frame.height, 44)
            XCTAssertFalse(pace.isHittable)
            XCTAssertFalse(submit.isHittable)
            food.tap()
            history.tap()
            XCTAssertTrue(food.isSelected)
            XCTAssertTrue(history.isSelected)
            XCTAssertTrue(next.isHittable)
            XCTAssertEqual(count.label, "0")
            let image = XCTAttachment(screenshot: app.screenshot())
            image.name = "rc-3-questions-\(chinese ? "zh" : "en")-\(dark ? "dark" : "light")"
            image.lifetime = .keepAlways
            add(image)
            next.tap()
            assertQuestionPageControlIsHittable(pace)
            pace.tap()
            assertQuestionPageControlIsHittable(city)
            city.tap()
            assertQuestionPageControlIsHittable(submit)
            XCTAssertTrue(planNow.isHittable)
            XCTAssertEqual(count.label, "0")
            submit.tap()
            XCTAssertEqual(count.label, "1")
            XCTAssertEqual(sent.label, expectedReply)
            XCTAssertFalse(submit.isEnabled)
            XCTAssertFalse(planNow.isEnabled)
            submit.swipeRight()
            assertQuestionPageControlIsHittable(city)
            XCTAssertFalse(city.isEnabled)
            XCTAssertEqual(count.label, "1")
            app.terminate()
        }
    }

    func testRedesignQuestionPagerUsesVerticalLayoutAtAccessibilitySize() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.questionpager.acceptance")
        app.launchArguments = ["--lio-preview",
                               "--lio-question-cards-on", "-cj.ui.language.v1", "en",
                               "-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"]
        app.launch()
        let history = app.buttons["lio.questions.pager-sample.interests.history"]
        let food = app.buttons["lio.questions.pager-sample.interests.food"]
        XCTAssertTrue(history.waitForExistence(timeout: 10))
        XCTAssertFalse(app.buttons["lio.questions.next.interests"].exists)
        XCTAssertFalse(app.staticTexts["lio.questions.page.interests"].exists)
        XCTAssertGreaterThanOrEqual(food.frame.minY, history.frame.maxY)
        app.terminate()
    }

    private func assertQuestionPageControlIsHittable(_ element: XCUIElement, file: StaticString = #filePath, line: UInt = #line) {
        let expectation = XCTNSPredicateExpectation(predicate: NSPredicate(format: "hittable == true"), object: element)
        XCTAssertEqual(XCTWaiter.wait(for: [expectation], timeout: 5), .completed, file: file, line: line)
    }
}
