import UIKit
import XCTest

@MainActor final class LioQuoteCardUITests: XCTestCase {
    func testLightCardFromTheSystemShareSheet() { shareCard(dark: false) }
    func testDarkCardFromTheSystemShareSheet() { shareCard(dark: true) }

    func testCompletedAnswerKeepsCopyWhenSwitchIsOff() {
        continueAfterFailure = false
        let app = launch(enabled: false)
        defer { app.terminate() }

        sendSample(in: app)
        let answer = completedAnswer(in: app)
        answer.press(forDuration: 1.2)
        XCTAssertTrue(copyAction(in: app).waitForExistence(timeout: 6), app.debugDescription)
        XCTAssertFalse(makeCard(in: app).waitForExistence(timeout: 2))
    }

    func testUserMessageStreamingAnswerAndFailureOfferNoCard() {
        continueAfterFailure = false
        let streamingApp = launch(extra: "--lio-quote-streaming")
        sendSample(in: streamingApp)
        let partial = element("lio.answer", in: streamingApp)
        XCTAssertTrue(partial.waitForExistence(timeout: 10))
        XCTAssertEqual(partial.value as? String, "Replying…")
        pressAnswerEdge(partial)
        XCTAssertFalse(makeCard(in: streamingApp).waitForExistence(timeout: 2))

        let userMessage = element("lio.question", in: streamingApp)
        XCTAssertTrue(userMessage.isHittable)
        userMessage.press(forDuration: 1.2)
        XCTAssertTrue(copyAction(in: streamingApp).waitForExistence(timeout: 6), streamingApp.debugDescription)
        XCTAssertFalse(makeCard(in: streamingApp).waitForExistence(timeout: 2))
        streamingApp.terminate()

        let failedApp = launch(extra: "--lio-quote-failed")
        defer { failedApp.terminate() }
        sendSample(in: failedApp)
        let failure = element("lio.failure", in: failedApp)
        XCTAssertTrue(failure.waitForExistence(timeout: 10))
        XCTAssertEqual(failure.label, "I couldn’t finish this one.")
        XCTAssertFalse(element("lio.answer", in: failedApp).exists)
        failure.press(forDuration: 1.2)
        XCTAssertFalse(makeCard(in: failedApp).waitForExistence(timeout: 2))
    }

    func testCompletedAnswerShowsTheChineseMenuLabel() {
        continueAfterFailure = false
        let app = launch(chinese: true)
        defer { app.terminate() }

        sendSample(in: app)
        let answer = completedAnswer(in: app, chinese: true)
        pressAnswerEdge(answer)
        let make = makeCard(in: app)
        XCTAssertTrue(make.waitForExistence(timeout: 8), app.debugDescription)
        XCTAssertEqual(make.label, "做成卡片")
    }

    private func shareCard(dark: Bool) {
        continueAfterFailure = false
        let clipboard = UIPasteboard.general.items
        defer { UIPasteboard.general.items = clipboard }
        let app = launch(dark: dark)
        defer { app.terminate() }

        sendSample(in: app)
        let answer = completedAnswer(in: app)
        XCTAssertTrue(answer.label.contains("Morning: Take the path"))
        pressAnswerEdge(answer)
        let make = makeCard(in: app)
        XCTAssertTrue(make.waitForExistence(timeout: 8), app.debugDescription)
        XCTAssertEqual(make.label, "Make a card")
        let copy = copyAction(in: app)
        XCTAssertTrue(copy.exists)
        XCTAssertLessThan(copy.frame.minY, make.frame.minY)
        make.tap()
        XCTAssertTrue(make.waitForNonExistence(timeout: 6))

        // Copy is a local system share action. The fixture reads the exact image it put on the pasteboard.
        let shareCopy = copyAction(in: app)
        XCTAssertTrue(shareCopy.waitForExistence(timeout: 10), app.debugDescription)
        let panel = XCTAttachment(screenshot: app.screenshot())
        panel.name = dark ? "rc-6-dark-system-share" : "rc-6-light-system-share"
        panel.lifetime = .keepAlways
        add(panel)
        let changed = UIPasteboard.general.changeCount
        // Tap the action icon rather than the center of the accessibility cell;
        // the cell includes extra height for wrapping labels on the system sheet.
        shareCopy.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.3)).tap()
        let copied = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
            UIPasteboard.general.changeCount > changed
        }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [copied], timeout: 8), .completed, app.debugDescription)
        if shareCopy.exists {
            let close = app.buttons.matching(NSPredicate(format: "label IN %@", ["Close", "Cancel", "关闭", "取消"])).firstMatch
            XCTAssertTrue(close.exists, app.debugDescription)
            close.tap()
        }

        // #3400 moved the fixture's menu content (this capture button) from the Me tab to Ask Lio's Settings page.
        app.buttons["lio.chat.settings"].tap()
        XCTAssertTrue(app.navigationBars["Settings"].waitForExistence(timeout: 5), app.debugDescription)
        let capture = app.buttons["fixture.quote.capture"]
        XCTAssertTrue(capture.waitForExistence(timeout: 8))
        capture.tap()
        XCTAssertEqual(app.staticTexts["fixture.quote.capture-result"].label, "1080×1350")
    }

    private func launch(enabled: Bool = true, dark: Bool = false, chinese: Bool = false, extra: String? = nil) -> XCUIApplication {
        let app = XCUIApplication(bundleIdentifier: "space.go2china.quote.acceptance")
        app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", chinese ? "zh-Hans" : "en",
                               "-AppleLanguages", chinese ? "(zh-Hans)" : "(en)",
                               "-lio.ui.appearance.v1", dark ? "dark" : "light"]
        if enabled { app.launchArguments.append("--lio-quote-redesign") }
        if let extra { app.launchArguments.append(extra) }
        app.launch()
        return app
    }

    /// #3400 removed the starter this used to tap; the sample question is typed into the input and sent.
    private func sendSample(in app: XCUIApplication) {
        let composer = element("lio.composer", in: app)
        let ready = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
            composer.exists && composer.isEnabled && composer.isHittable
        }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [ready], timeout: 12), .completed, app.debugDescription)
        composer.tap()
        composer.typeText(app.launchArguments.contains("zh-Hans") ? "在上海怎么坐地铁？" : "How do I take the metro in Shanghai?")
        app.buttons["lio.send"].tap()
    }

    private func completedAnswer(in app: XCUIApplication, chinese: Bool = false) -> XCUIElement {
        let answer = element("lio.answer", in: app)
        XCTAssertTrue(answer.waitForExistence(timeout: 15))
        let complete = XCTNSPredicateExpectation(
            predicate: NSPredicate(format: "value == %@", chinese ? "回复已完成" : "Reply complete"), object: answer)
        XCTAssertEqual(XCTWaiter.wait(for: [complete], timeout: 20), .completed)
        return answer
    }

    private func pressAnswerEdge(_ answer: XCUIElement) {
        // Use the padded bubble, leaving word selection inside the reply text available as before.
        answer.coordinate(withNormalizedOffset: CGVector(dx: 0.02, dy: 0.5))
            .press(forDuration: 1.2)
    }

    private func element(_ identifier: String, in app: XCUIApplication) -> XCUIElement {
        app.descendants(matching: .any).matching(identifier: identifier).firstMatch
    }

    private func makeCard(in app: XCUIApplication) -> XCUIElement {
        element("lio.answer.make-card", in: app)
    }

    private func copyAction(in app: XCUIApplication) -> XCUIElement {
        let title = NSPredicate(format: "label IN %@", ["Copy", "Copy Photo", "拷贝", "复制"])
        return app.descendants(matching: .any).matching(title).firstMatch
    }
}
