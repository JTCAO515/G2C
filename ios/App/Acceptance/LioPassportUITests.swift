import XCTest

@MainActor final class LioPassportUITests: XCTestCase {
    func testFlagOffKeepsCurrentMe() {
        let app = openMe(language: "en", appearance: "light")
        defer { app.terminate() }
        XCTAssertFalse(app.staticTexts["lio.me.passport"].exists)
        XCTAssertTrue(app.staticTexts["Internal tester"].exists)
        assertExistingEntries(in: app, chinese: false)
        capture(app, "me-off-en-light")
    }

    /// #2672: the passport header and its stamps are gone, whatever `G2CRDPassportEnabled` says.
    func testPassportOnInFourAppearanceCombinations() {
        for language in ["en", "zh-Hans"] {
            for appearance in ["light", "dark"] {
                let app = openMe(language: language, appearance: appearance)
                defer { app.terminate() }
                let chinese = language == "zh-Hans"
                XCTAssertTrue(app.staticTexts[chinese ? "内部测试账号" : "Internal tester"].waitForExistence(timeout: 8))
                XCTAssertFalse(app.staticTexts["lio.me.passport"].exists)
                capture(app, "passport-on-\(language)-\(appearance)")
                assertExistingEntries(in: app, chinese: chinese)
            }
        }
    }

    private func openMe(language: String, appearance: String) -> XCUIApplication {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-tools-preview", "-cj.ui.language.v1", language,
                               "-lio.ui.appearance.v1", appearance]
        app.launch()
        let tab = app.tabBars.buttons[language == "zh-Hans" ? "我的" : "Me"]
        XCTAssertTrue(tab.waitForExistence(timeout: 12))
        tab.tap()
        return app
    }

    private func assertExistingEntries(in app: XCUIApplication, chinese: Bool) {
        let memory = app.buttons["lio.me.memory"]
        reach(memory, in: app)
        memory.tap()
        let done = app.buttons["lio.me.memory.done"]
        XCTAssertTrue(done.waitForExistence(timeout: 6))
        done.tap()

        let settings = app.buttons["lio.information"]
        reach(settings, in: app)
        settings.tap()
        let info = app.buttons["lio.information.done"]
        XCTAssertTrue(info.waitForExistence(timeout: 6))
        info.tap()
        let help = app.staticTexts[chinese ? "反馈问题" : "Report a problem"]
        reach(help, in: app)
        XCTAssertTrue(help.exists)

        let profile = app.buttons["lio.me.profile"]
        reach(profile, in: app)
        profile.tap()
        XCTAssertTrue(app.navigationBars[chinese ? "个人信息" : "Profile"].waitForExistence(timeout: 6))
        app.navigationBars.firstMatch.buttons.firstMatch.tap()

        let plans = app.buttons["lio.me.subscription"]
        reach(plans, in: app)
        plans.tap()
        XCTAssertTrue(app.navigationBars[chinese ? "Go2China 会员" : "Go2China plans"].waitForExistence(timeout: 6))
        app.navigationBars.firstMatch.buttons.firstMatch.tap()
    }

    private func reach(_ element: XCUIElement, in app: XCUIApplication) {
        for _ in 0..<5 where !element.isHittable { app.swipeUp() }
        XCTAssertTrue(element.isHittable)
    }

    private func capture(_ app: XCUIApplication, _ name: String) {
        let attachment = XCTAttachment(screenshot: app.screenshot())
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
    }
}
