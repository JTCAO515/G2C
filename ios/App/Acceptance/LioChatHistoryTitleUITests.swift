import XCTest

@MainActor final class LioChatHistoryTitleUITests: XCTestCase {
    func testEnglishLightHistoryTitleAndReturn() throws { try exercise(chinese: false, appearance: "light") }
    func testChineseLightHistoryTitleAndReturn() throws { try exercise(chinese: true, appearance: "light") }
    func testEnglishDarkHistoryTitleAndReturn() throws { try exercise(chinese: false, appearance: "dark") }
    func testChineseDarkHistoryTitleAndReturn() throws { try exercise(chinese: true, appearance: "dark") }

    func testColdLegacyBlankRequiresExplicitConfirmationAndKeepsItsDraftReadOnly() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.history.title.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-legacy-blank-acceptance", "-cj.ui.language.v1", "en"]
        app.launch()
        defer { app.terminate() }
        let draft = "Legacy unsent draft"
        let composer = app.descendants(matching: .any)["lio.composer"].firstMatch
        let notice = app.descendants(matching: .any)["lio.chat.unconfirmed-draft"].firstMatch
        let resume = app.buttons["lio.chat.resume"]
        let confirm = app.buttons["lio.chat.resume.confirm"]
        let send = app.buttons["lio.send"]
        XCTAssertTrue(notice.waitForExistence(timeout: 12))
        XCTAssertEqual(composer.value as? String, draft)
        XCTAssertTrue(send.exists)
        XCTAssertFalse(send.isEnabled)
        XCTAssertFalse(confirm.exists)
        resume.tap()
        let choice = app.buttons["A past question"]
        XCTAssertTrue(choice.waitForExistence(timeout: 8))
        XCTAssertFalse(confirm.exists)
        choice.tap()
        XCTAssertTrue(confirm.waitForExistence(timeout: 8))
        app.buttons["Cancel"].tap()
        XCTAssertTrue(notice.waitForExistence(timeout: 8))
        XCTAssertEqual(composer.value as? String, draft)
        XCTAssertFalse(send.isEnabled)
        XCTAssertFalse(app.staticTexts["A separate reply."].exists)

        resume.tap()
        XCTAssertTrue(choice.waitForExistence(timeout: 8))
        choice.tap()
        XCTAssertTrue(confirm.waitForExistence(timeout: 8))
        confirm.tap()
        XCTAssertTrue(app.staticTexts["A separate reply."].waitForExistence(timeout: 12))
        XCTAssertFalse(notice.exists)
        XCTAssertNotEqual(composer.value as? String, draft)
        XCTAssertFalse(send.exists)

        func openSettings(observing count: Int) {
            app.buttons["lio.chat.settings"].tap()
            let posts = app.staticTexts["synthetic.chat.posts"]
            let exact = XCTNSPredicateExpectation(predicate: NSPredicate(format: "label == %@", String(count)), object: posts)
            XCTAssertEqual(XCTWaiter.wait(for: [exact], timeout: 8), .completed)
        }
        // One synthetic accept was seeded before Home was shown. Reviewing,
        // cancelling, confirming and opening the archive must add zero posts.
        openSettings(observing: 1)
        let archive = app.buttons["lio.archive"]
        XCTAssertTrue(archive.waitForExistence(timeout: 8))
        archive.tap()
        XCTAssertTrue(app.staticTexts[draft].waitForExistence(timeout: 8))
        XCTAssertFalse(composer.exists)
        XCTAssertFalse(send.exists)
        XCTAssertFalse(app.buttons["lio.resend"].exists)
        XCTAssertFalse(app.buttons["A past question"].exists, "the active conversation is not in the archive")
        app.navigationBars["Past chats"].buttons.firstMatch.tap()
        app.navigationBars["Settings"].buttons.firstMatch.tap()
        XCTAssertTrue(app.staticTexts["A separate reply."].waitForExistence(timeout: 8))

        composer.tap()
        composer.typeText("A new deliberate question")
        XCTAssertTrue(send.isEnabled && send.isHittable)
        send.tap()
        XCTAssertTrue(app.staticTexts["A reply in the continued chat."].waitForExistence(timeout: 12))
        XCTAssertTrue(app.staticTexts["A separate reply."].exists)
        openSettings(observing: 2)
        archive.tap()
        XCTAssertTrue(app.staticTexts[draft].waitForExistence(timeout: 8))
        XCTAssertFalse(composer.exists)
    }

    private func exercise(chinese: Bool, appearance: String) throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.history.title.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-archive-acceptance", "-cj.ui.language.v1", chinese ? "zh-Hans" : "en",
                               "-lio.ui.appearance.v1", appearance,
                               "-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryL"]
        app.launch()
        defer { app.terminate() }
        let body = app.staticTexts["An earlier reply."]
        XCTAssertTrue(body.waitForExistence(timeout: 12))
        let ready = XCTNSPredicateExpectation(predicate: NSPredicate(format: "value == %@", chinese ? "回复已完成" : "Reply complete"), object: body)
        XCTAssertEqual(XCTWaiter.wait(for: [ready], timeout: 8), .completed)
        let chat = app.tabBars.buttons[chinese ? "问 Lio" : "Ask Lio"]
        let trips = app.tabBars.buttons[chinese ? "行程" : "Trip"]
        XCTAssertTrue(chat.isSelected)
        try audit(app, name: "original-home")
        trips.tap()
        XCTAssertTrue(trips.isSelected)
        try audit(app, name: "trips-selected")
        chat.tap()
        XCTAssertTrue(chat.isSelected)
        let composer = app.descendants(matching: .any)["lio.composer"].firstMatch
        let draft = "Synthetic unsent draft"
        composer.tap()
        composer.typeText(draft)
        let send = app.buttons["lio.send"]
        let sendReady = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
            send.exists && send.isEnabled && send.isHittable
        }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [sendReady], timeout: 8), .completed)
        for visit in 1...2 {
            app.buttons["lio.chat.settings"].tap()
            let history = app.buttons["lio.archive"]
            XCTAssertTrue(history.waitForExistence(timeout: 8))
            history.tap()
            let title = chinese ? "旧对话" : "Past chats"
            let navigation = app.navigationBars[title]
            XCTAssertTrue(navigation.waitForExistence(timeout: 8))
            try assertOneSemanticTitle(navigation, title: title)
            let row = app.buttons["A past question"]
            XCTAssertTrue(row.waitForExistence(timeout: 8), app.debugDescription)
            XCTAssertFalse(app.staticTexts[chinese ? "暂时打不开旧对话列表。" : "Couldn’t read the chat list."].exists)
            let scope = app.staticTexts["lio.archive.notice"]
            XCTAssertTrue(scope.exists)
            XCTAssertTrue(scope.label.contains(chinese ? "不会切换当前对话" : "won’t change your current chat"))
            try audit(app, name: "history-title-visit-\(visit)")
            row.tap()
            let detail = app.navigationBars[chinese ? "只读" : "Read only"]
            XCTAssertTrue(detail.waitForExistence(timeout: 8))
            XCTAssertTrue(app.staticTexts["A separate reply."].waitForExistence(timeout: 8))
            XCTAssertFalse(app.staticTexts["An earlier reply."].exists)
            XCTAssertFalse(composer.exists)
            XCTAssertFalse(send.exists)
            XCTAssertFalse(app.buttons["lio.resend"].exists)
            try audit(app, name: "history-read-only-\(visit)")
            detail.buttons.firstMatch.tap()
            XCTAssertTrue(navigation.waitForExistence(timeout: 8))
            navigation.buttons.firstMatch.tap()
            XCTAssertTrue(history.waitForExistence(timeout: 8))
            app.navigationBars[chinese ? "设置" : "Settings"].buttons.firstMatch.tap()
            XCTAssertTrue(chat.isSelected)
            XCTAssertTrue(body.waitForExistence(timeout: 8))
            XCTAssertEqual(body.label, "An earlier reply.")
            XCTAssertEqual(composer.value as? String, draft)
            XCTAssertTrue(send.isEnabled)
        }
    }

    private func assertOneSemanticTitle(_ navigation: XCUIElement, title: String) throws {
        let root = try navigation.snapshot()
        var titles: [any XCUIElementSnapshot] = []
        func visit(_ node: any XCUIElementSnapshot) {
            if node.elementType == .staticText, node.label == title {
                titles.append(node)
                return // A labeled parent and its nested text describe one semantic title.
            }
            node.children.forEach(visit)
        }
        visit(root)
        let rawCount = navigation.staticTexts.matching(NSPredicate(format: "label == %@", title)).count
        let tree = XCTAttachment(string: "raw title nodes: \(rawCount)\nsemantic titles: \(titles.count)\n" + navigation.debugDescription)
        tree.name = "history-title-original-hierarchy"; tree.lifetime = .keepAlways; add(tree)
        XCTAssertEqual(titles.count, 1, navigation.debugDescription)
        XCTAssertEqual(titles.first?.label, title)
    }

    private func audit(_ app: XCUIApplication, name: String) throws {
        // Keep recording audit failures so the rest of the route still gets exercised.
        // The handler continues to report every issue to XCTest.
        let stopOnFailure = continueAfterFailure
        continueAfterFailure = true
        defer { continueAfterFailure = stopOnFailure }
        let image = XCTAttachment(screenshot: app.screenshot())
        image.name = name; image.lifetime = .keepAlways; add(image)
        try app.performAccessibilityAudit(for: .all) { issue in
            let detail = XCTAttachment(string: issue.detailedDescription + "\n" + (issue.element?.debugDescription ?? "No element") + "\n" + app.debugDescription)
            detail.name = name + "-all-issue"; detail.lifetime = .keepAlways; self.add(detail)
            return false
        }
    }
}
