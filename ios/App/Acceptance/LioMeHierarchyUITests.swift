import XCTest

@MainActor final class LioMeHierarchyUITests: XCTestCase {
    func testMemoryPrivacyAndSettingsPrecedePreviews() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            for appearance in ["light", "dark"] {
                let chinese = language == "zh-Hans"
                let large = appearance == "dark"
                let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
                app.launchArguments = [
                    "--lio-preview", "--lio-chat-review-consent-preview",
                    "-cj.ui.language.v1", language, "-lio.ui.appearance.v1", appearance,
                    "-UIPreferredContentSizeCategoryName", large ? "UICTContentSizeCategoryAccessibilityXXXL" : "UICTContentSizeCategoryL"
                ]
                app.launch()
                defer { app.terminate() }
                let decline = app.buttons["lio.chat-review.consent.decline"]
                XCTAssertTrue(decline.waitForExistence(timeout: 12))
                reach(decline, in: app, velocity: .fast)
                decline.tap()
                let me = app.tabBars.buttons[chinese ? "我的" : "Me"]
                XCTAssertTrue(me.waitForExistence(timeout: 8))
                me.tap()

                let memory = app.buttons["lio.me.memory"]
                XCTAssertTrue(memory.waitForExistence(timeout: 8))
                XCTAssertTrue(memory.isHittable)
                XCTAssertTrue(memory.label.contains(chinese ? "我的记忆" : "My memory"))
                XCTAssertGreaterThanOrEqual(memory.frame.height, 44)
                let privacy = app.buttons["lio.me.privacy"]
                XCTAssertLessThan(memory.frame.minY, privacy.frame.minY)
                try app.performAccessibilityAudit(for: [.hitRegion, .sufficientElementDescription])
                memory.tap()
                let done = app.buttons["lio.me.memory.done"]
                XCTAssertTrue(done.waitForExistence(timeout: 6))
                done.tap()
                XCTAssertTrue(done.waitForNonExistence(timeout: 6))

                reach(privacy, in: app)
                XCTAssertTrue(privacy.label.contains(chinese ? "隐私" : "Privacy"))
                assertPrecedes(privacy, app.buttons["lio.language"], in: app)
                if !large {
                    privacy.tap()
                    let status = app.staticTexts["lio.privacy.chat-review-detail"]
                    XCTAssertTrue(status.waitForExistence(timeout: 6))
                    XCTAssertTrue(status.label.hasPrefix(chinese ? "未同意" : "Off:"))
                    app.navigationBars.firstMatch.buttons.firstMatch.tap()
                }
                reach(app.buttons["lio.privacy-summary"], in: app)
                let profile = app.buttons["lio.me.profile"]
                reach(profile, in: app)
                XCTAssertTrue(profile.label.contains(chinese ? "仅供预览" : "Read-only preview"))
                let plans = app.buttons["lio.me.subscription"]
                assertPrecedes(profile, plans, in: app)
                reach(plans, in: app)
                XCTAssertTrue(plans.label.contains(chinese ? "即将推出" : "Coming soon"))
            }
        }
    }

    // At accessibility sizes the list creates the next row only after a short scroll.
    private func assertPrecedes(_ first: XCUIElement, _ second: XCUIElement, in app: XCUIApplication) {
        for _ in 0..<4 {
            if second.exists { break }
            let start = app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.7))
            start.press(forDuration: 0.1, thenDragTo: start.withOffset(CGVector(dx: 0, dy: -150)),
                        withVelocity: .slow, thenHoldForDuration: 0.2)
        }
        XCTAssertLessThan(first.frame.minY, second.frame.minY)
    }

    private func reach(_ button: XCUIElement, in app: XCUIApplication, velocity: XCUIGestureVelocity = .slow) {
        for _ in 0..<12 {
            if button.exists && button.isHittable { break }
            app.swipeUp(velocity: velocity)
        }
        XCTAssertTrue(button.isHittable, button.identifier)
        XCTAssertGreaterThanOrEqual(button.frame.height, 44)
    }
}
