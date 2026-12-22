import XCTest

@MainActor extension LioToolsUITests {
    @objc func testRedesignTranslationStatesKeepCopyAndRecovery() throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        let base = ["--lio-preview", "--lio-tools-preview", "--lio-initial-tab", "tools",
                    "--lio-translation-relay-preview"]
        func enter(_ flags: [String], language: String = "en", appearance: String = "light") {
            app.launchArguments = base + ["-cj.ui.language.v1", language, "-lio.ui.appearance.v1", appearance] + flags
            app.launch()
            let tool = app.buttons["lio.tools.translation"]
            XCTAssertTrue(tool.waitForExistence(timeout: 8))
            tool.tap()
        }
        enter([])
        let originalEmpty = app.staticTexts["lio.translation.empty"]
        XCTAssertTrue(originalEmpty.waitForExistence(timeout: 6))
        XCTAssertFalse(app.otherElements["lio.translation.empty.state.empty"].exists)
        recordToolState(app, "ru-5-translation-off")
        app.terminate()

        enter(["--lio-rd-tool-states"])
        let empty = app.otherElements["lio.translation.empty.state.empty"]
        XCTAssertTrue(empty.waitForExistence(timeout: 6))
        XCTAssertEqual(empty.staticTexts.firstMatch.label, "Translations appear here")
        XCTAssertEqual(empty.images.count, 0)
        recordToolState(app, "ru-5-translation-empty")
        let input = app.textViews["lio.translation.input"]
        input.tap()
        input.typeText("Offline input")
        app.buttons["lio.translation.submit"].tap()
        let offline = app.otherElements["lio.translation.problem.state.offline"]
        XCTAssertTrue(offline.waitForExistence(timeout: 8))
        XCTAssertTrue(offline.staticTexts.firstMatch.label.contains("offline"))
        XCTAssertEqual(offline.images.count, 0)
        recordToolState(app, "ru-5-translation-offline")
        input.tap()
        input.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: "Offline input".count) + "Unavailable input")
        app.buttons["lio.translation.submit"].tap()
        let error = app.otherElements["lio.translation.problem.state.error"]
        XCTAssertTrue(error.waitForExistence(timeout: 8))
        let retry = error.buttons["lio.translation.retry"]
        XCTAssertTrue(retry.exists)
        XCTAssertLessThan(error.staticTexts.firstMatch.frame.maxY, retry.frame.minY)
        recordToolState(app, "ru-5-translation-error")
        app.terminate()

        for (language, appearance) in [("en", "dark"), ("zh-Hans", "light"), ("zh-Hans", "dark")] {
            enter(["--lio-rd-tool-states"], language: language, appearance: appearance)
            XCTAssertTrue(empty.waitForExistence(timeout: 6))
            XCTAssertEqual(empty.staticTexts.firstMatch.label, language == "en" ? "Translations appear here" : "译文会显示在这里")
            recordToolState(app, "ru-5-\(language)-\(appearance)")
            app.terminate()
        }
    }

    @objc func testRedesignNearbyStatesKeepSettingsAndRetry() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        for (fixture, identifier) in [("empty", "lio.nearby.empty.state.empty"),
                                      ("location-denied", "lio.nearby.problem.state.error"),
                                      ("offline", "lio.nearby.problem.state.offline")] {
            app.launchArguments = ["--lio-preview", "--lio-tools-preview", "--lio-initial-tab", "tools",
                                   "--lio-nearby-preview", "--lio-nearby-essentials", "--lio-rd-tool-states",
                                   "--lio-nearby-preview-" + fixture, "-cj.ui.language.v1", "en"]
            app.launch()
            let tool = app.buttons["lio.tools.convenience"]
            XCTAssertTrue(tool.waitForExistence(timeout: 8))
            tool.tap()
            let state = app.otherElements[identifier]
            XCTAssertTrue(state.waitForExistence(timeout: 8))
            for _ in 0..<6 where !state.staticTexts.firstMatch.isHittable { app.swipeUp() }
            XCTAssertEqual(state.images.count, 0)
            if fixture != "empty" { XCTAssertTrue(state.buttons["Try again"].exists) }
            if fixture == "location-denied" { XCTAssertTrue(state.buttons["Open Settings"].exists) }
            recordToolState(app, "ru-5-nearby-" + fixture)
            app.terminate()
        }
    }

    @objc func testRedesignTaxiStatesKeepSearchAndRetry() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        for fixture in ["empty", "estimate-fails", "search-offline"] {
            app.launchArguments = ["--lio-preview", "--lio-tools-preview", "--lio-initial-tab", "tools",
                                   "--lio-taxi-preview", "--lio-rd-tool-states", "--lio-taxi-preview-" + fixture,
                                   "-lio.taxi.seen-guide.v1", "YES", "-cj.ui.language.v1", "en"]
            app.launch()
            let tool = app.buttons["lio.tools.taxi"]
            XCTAssertTrue(tool.waitForExistence(timeout: 8))
            tool.tap()
            app.buttons["lio.taxi.destination"].tap()
            let field = app.textFields["lio.taxi.search-field"]
            XCTAssertTrue(field.waitForExistence(timeout: 6))
            if fixture == "estimate-fails" {
                app.buttons.containing(.staticText, identifier: "Summer Palace").firstMatch.tap()
                XCTAssertTrue(app.buttons["lio.taxi.estimate"].waitForExistence(timeout: 6))
                app.buttons["lio.taxi.estimate"].tap()
            } else {
                field.tap()
                field.typeText("Absent")
                app.buttons["Search"].firstMatch.tap()
            }
            let suffix = fixture == "empty" ? "empty" : (fixture == "estimate-fails" ? "error" : "offline")
            let prefix = fixture == "estimate-fails" ? "lio.taxi.problem" : "lio.taxi.search-notice"
            let state = app.otherElements[prefix + ".state." + suffix]
            XCTAssertTrue(state.waitForExistence(timeout: 8))
            for _ in 0..<6 where !state.staticTexts.firstMatch.isHittable { app.swipeUp() }
            if fixture == "estimate-fails" { XCTAssertTrue(state.buttons["Try again"].exists) }
            XCTAssertEqual(state.images.count, 0)
            recordToolState(app, "ru-5-taxi-" + suffix)
            app.terminate()
        }
    }

    private func recordToolState(_ app: XCUIApplication, _ name: String) {
        let capture = XCTAttachment(screenshot: app.screenshot())
        capture.name = name
        capture.lifetime = .keepAlways
        add(capture)
    }

    // Run on the dedicated simulator seeded with the two-line synthetic menu as its newest photo.
    @objc func testToolsPhotoPickerPairsRelayFixtureLinesOnIOS17() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-tools-preview", "--lio-translation-relay-preview",
                               "-cj.ui.language.v1", "en", "-AppleLanguages", "(en)"]
        app.launch()
        defer { app.terminate() }
        let tools = app.tabBars.buttons["Toolkit"]
        XCTAssertTrue(tools.waitForExistence(timeout: 8))
        tools.tap()
        app.buttons["lio.tools.translation"].tap()
        app.buttons["lio.translation.camera-menu"].tap()
        let photo = app.buttons["lio.translation.photo"]
        XCTAssertTrue(photo.waitForExistence(timeout: 6))
        photo.tap()
        let fixture = app.images.matching(NSPredicate(format: "label BEGINSWITH %@", "Photo,")).firstMatch
        XCTAssertTrue(fixture.waitForExistence(timeout: 8), app.debugDescription)
        fixture.tap()
        let first = app.descendants(matching: .any).matching(identifier: "lio.translation.line.0").firstMatch
        let second = app.descendants(matching: .any).matching(identifier: "lio.translation.line.1").firstMatch
        XCTAssertTrue(first.waitForExistence(timeout: 10), app.debugDescription)
        XCTAssertTrue(first.label.contains("Tea") && first.label.contains("茶"), first.debugDescription)
        XCTAssertTrue(second.label.contains("Coffee") && second.label.contains("咖啡"), second.debugDescription)
    }

    @objc func testToolsPhotoShowsPositionedTranslationAndLineComparison() throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-tools-preview", "--lio-translation-relay-preview",
                               "--lio-translation-photo-layout-preview", "-cj.ui.language.v1", "en",
                               "-AppleLanguages", "(en)"]
        app.launch()
        defer { app.terminate() }
        let tools = app.tabBars.buttons["Toolkit"]
        XCTAssertTrue(tools.waitForExistence(timeout: 8))
        tools.tap()
        app.buttons["lio.tools.translation"].tap()
        app.buttons["lio.translation.camera-menu"].tap()
        let photo = app.buttons["lio.translation.photo"]
        XCTAssertTrue(photo.waitForExistence(timeout: 6))
        photo.tap()
        let fixture = app.images.matching(NSPredicate(format: "label BEGINSWITH %@", "Photo,")).firstMatch
        XCTAssertTrue(fixture.waitForExistence(timeout: 8))
        fixture.tap()

        let overlay = app.descendants(matching: .any).matching(identifier: "lio.translation.photo-layout.positioned").firstMatch
        XCTAssertTrue(overlay.waitForExistence(timeout: 10))
        let tea = app.staticTexts["茶"]
        let coffee = app.staticTexts["咖啡"]
        XCTAssertTrue(tea.exists && coffee.exists)
        XCTAssertLessThan(tea.frame.midY, coffee.frame.midY)
        try app.performAccessibilityAudit(for: .all)

        app.buttons["lio.translation.photo-layout.photo"].tap()
        let original = app.descendants(matching: .any).matching(identifier: "lio.translation.photo-layout.original").firstMatch
        XCTAssertTrue(original.waitForExistence(timeout: 6))
        XCTAssertFalse(tea.exists)

        app.buttons["lio.translation.photo-layout.lines"].tap()
        let first = app.descendants(matching: .any).matching(identifier: "lio.translation.line.0").firstMatch
        XCTAssertTrue(first.waitForExistence(timeout: 6))
        XCTAssertTrue(first.label.contains("Tea") && first.label.contains("茶"))
    }

    @objc func testToolsPhotoQuotaOffersRetryWithoutLocalRecognitionOnIOS17() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-tools-preview", "--lio-translation-relay-preview",
                               "--lio-translation-photo-quota-preview", "-cj.ui.language.v1", "en",
                               "-AppleLanguages", "(en)"]
        app.launch()
        defer { app.terminate() }
        let tools = app.tabBars.buttons["Toolkit"]
        XCTAssertTrue(tools.waitForExistence(timeout: 8))
        tools.tap()
        app.buttons["lio.tools.translation"].tap()
        app.buttons["lio.translation.camera-menu"].tap()
        let photo = app.buttons["lio.translation.photo"]
        XCTAssertTrue(photo.waitForExistence(timeout: 6))
        photo.tap()
        let fixture = app.images.matching(NSPredicate(format: "label BEGINSWITH %@", "Photo,")).firstMatch
        XCTAssertTrue(fixture.waitForExistence(timeout: 8), app.debugDescription)
        fixture.tap()
        let notice = app.staticTexts["lio.translation.problem"]
        XCTAssertTrue(notice.waitForExistence(timeout: 12), app.debugDescription)
        XCTAssertEqual(notice.label, "Translation limit reached. Try again later.")
        let retry = app.buttons["lio.translation.retry"]
        XCTAssertTrue(retry.isEnabled)
        retry.tap()
        XCTAssertTrue(notice.waitForExistence(timeout: 12), app.debugDescription)
        XCTAssertEqual(notice.label, "Translation limit reached. Try again later.")
        XCTAssertFalse(app.staticTexts["lio.translation.image-text"].exists)
        XCTAssertFalse(app.descendants(matching: .any).matching(identifier: "lio.translation.line.0").firstMatch.exists)
    }

    @objc func testToolsEmptyPhotoAsksForAnotherAngle() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-tools-preview", "--lio-translation-relay-preview",
                               "--lio-translation-photo-empty-preview", "-cj.ui.language.v1", "en",
                               "-AppleLanguages", "(en)"]
        app.launch()
        defer { app.terminate() }
        let tools = app.tabBars.buttons["Toolkit"]
        XCTAssertTrue(tools.waitForExistence(timeout: 8))
        tools.tap()
        app.buttons["lio.tools.translation"].tap()
        app.buttons["lio.translation.camera-menu"].tap()
        let photo = app.buttons["lio.translation.photo"]
        XCTAssertTrue(photo.waitForExistence(timeout: 6))
        photo.tap()
        let fixture = app.images.matching(NSPredicate(format: "label BEGINSWITH %@", "Photo,")).firstMatch
        XCTAssertTrue(fixture.waitForExistence(timeout: 8), app.debugDescription)
        fixture.tap()
        let notice = app.staticTexts["lio.translation.problem"]
        XCTAssertTrue(notice.waitForExistence(timeout: 10))
        XCTAssertEqual(notice.label, "No text found. Try another angle.")
        XCTAssertTrue(photo.isEnabled)
        XCTAssertFalse(app.buttons["lio.translation.retry"].exists)
    }

    @objc func testToolsPhotoTimeoutRetriesWithTheSameImageRequest() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-tools-preview", "--lio-translation-relay-preview",
                               "--lio-translation-photo-timeout-preview", "-cj.ui.language.v1", "en",
                               "-AppleLanguages", "(en)"]
        app.launch()
        defer { app.terminate() }
        let tools = app.tabBars.buttons["Toolkit"]
        XCTAssertTrue(tools.waitForExistence(timeout: 8))
        tools.tap()
        app.buttons["lio.tools.translation"].tap()
        app.buttons["lio.translation.camera-menu"].tap()
        let photo = app.buttons["lio.translation.photo"]
        XCTAssertTrue(photo.waitForExistence(timeout: 6))
        photo.tap()
        let fixture = app.images.matching(NSPredicate(format: "label BEGINSWITH %@", "Photo,")).firstMatch
        XCTAssertTrue(fixture.waitForExistence(timeout: 8), app.debugDescription)
        fixture.tap()
        let notice = app.staticTexts["lio.translation.problem"]
        XCTAssertTrue(notice.waitForExistence(timeout: 10))
        XCTAssertEqual(notice.label, "Translation timed out. Try again.")
        app.buttons["lio.translation.retry"].tap()
        let first = app.descendants(matching: .any).matching(identifier: "lio.translation.line.0").firstMatch
        XCTAssertTrue(first.waitForExistence(timeout: 10), app.debugDescription)
        XCTAssertTrue(first.label.contains("Tea") && first.label.contains("茶"))
    }

    @objc func testToolsAlreadyAcceptedTextDoesNotOfferAnotherSubmission() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-tools-preview", "--lio-translation-relay-preview",
                               "-cj.ui.language.v1", "en"]
        app.launch()
        defer { app.terminate() }
        let tools = app.tabBars.buttons["Toolkit"]
        XCTAssertTrue(tools.waitForExistence(timeout: 8))
        tools.tap()
        app.buttons["lio.tools.translation"].tap()
        let editor = app.textViews["lio.translation.input"]
        XCTAssertTrue(editor.waitForExistence(timeout: 6))
        editor.tap()
        editor.typeText("Already sent")
        let translate = app.buttons["lio.translation.submit"]
        translate.tap()
        let notice = app.staticTexts["lio.translation.problem"]
        XCTAssertTrue(notice.waitForExistence(timeout: 6))
        XCTAssertEqual(notice.label, "This translation was already sent.")
        XCTAssertFalse(translate.isEnabled)
        editor.tap()
        editor.typeText(" again")
        XCTAssertTrue(translate.isEnabled)
    }

    @objc func testToolsPhotoRemainsAvailableAfterSignInErrorOnIOS17() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-tools-preview", "--lio-translation-relay-preview",
                               "--lio-translation-photo-login-preview", "-cj.ui.language.v1", "en",
                               "-AppleLanguages", "(en)"]
        app.launch()
        defer { app.terminate() }
        let tools = app.tabBars.buttons["Toolkit"]
        XCTAssertTrue(tools.waitForExistence(timeout: 8))
        tools.tap()
        app.buttons["lio.tools.translation"].tap()
        app.buttons["lio.translation.camera-menu"].tap()
        let photo = app.buttons["lio.translation.photo"]
        XCTAssertTrue(photo.waitForExistence(timeout: 6))
        photo.tap()
        let fixture = app.images.matching(NSPredicate(format: "label BEGINSWITH %@", "Photo,")).firstMatch
        XCTAssertTrue(fixture.waitForExistence(timeout: 8), app.debugDescription)
        fixture.tap()
        let notice = app.staticTexts["lio.translation.problem"]
        XCTAssertTrue(notice.waitForExistence(timeout: 10))
        XCTAssertEqual(notice.label, "Sign in again to use online translation.")
        let retry = app.buttons["lio.translation.retry"]
        XCTAssertTrue(retry.isEnabled)
        retry.tap()
        let first = app.descendants(matching: .any).matching(identifier: "lio.translation.line.0").firstMatch
        XCTAssertTrue(first.waitForExistence(timeout: 10), app.debugDescription)
        XCTAssertTrue(first.label.contains("Tea") && first.label.contains("茶"))
    }

    @objc func testToolsRetryAfterTimeoutUsesTheSameRelayRequestOnIOS17() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-tools-preview", "--lio-translation-relay-preview",
                               "-cj.ui.language.v1", "en"]
        app.launch()
        defer { app.terminate() }
        let tools = app.tabBars.buttons["Toolkit"]
        XCTAssertTrue(tools.waitForExistence(timeout: 8))
        tools.tap()
        app.buttons["lio.tools.translation"].tap()
        let editor = app.textViews["lio.translation.input"]
        XCTAssertTrue(editor.waitForExistence(timeout: 6))
        editor.tap()
        editor.typeText("Timed out")
        let translate = app.buttons["lio.translation.submit"]
        translate.tap()
        let notice = app.staticTexts["lio.translation.problem"]
        XCTAssertTrue(notice.waitForExistence(timeout: 6))
        XCTAssertEqual(notice.label, "Translation timed out. Try again.")
        XCTAssertEqual(editor.value as? String, "Timed out")
        app.buttons["lio.translation.retry"].tap()
        let accepted = XCTNSPredicateExpectation(predicate: NSPredicate(format: "label == %@", "This translation was already sent."),
                                                   object: notice)
        XCTAssertEqual(XCTWaiter.wait(for: [accepted], timeout: 6), .completed)
        XCTAssertFalse(translate.isEnabled)
    }

    @objc func testToolsRelayFixtureReturnsTextOnIOS17() throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-tools-preview", "--lio-translation-relay-preview",
                               "-cj.ui.language.v1", "en"]
        app.launch()
        defer { app.terminate() }
        let tools = app.tabBars.buttons["Toolkit"]
        XCTAssertTrue(tools.waitForExistence(timeout: 8))
        tools.tap()
        app.buttons["lio.tools.translation"].tap()
        let editor = app.textViews["lio.translation.input"]
        XCTAssertTrue(editor.waitForExistence(timeout: 6))
        editor.tap()
        editor.typeText("Hello")
        app.buttons["lio.translation.submit"].tap()
        let result = app.staticTexts["lio.translation.result"]
        XCTAssertTrue(result.waitForExistence(timeout: 6))
        XCTAssertEqual(result.label, "你好")
        XCTAssertFalse(app.staticTexts["Offline translation"].exists)
    }

    @objc func testToolsRelayFailuresKeepTextAndShowTheCorrectAction() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-tools-preview", "--lio-translation-relay-preview",
                               "-cj.ui.language.v1", "en"]
        let cases = [
            ("Offline input", "You're offline. Connect to the internet to translate.", true),
            ("Expired input", "Sign in again to use online translation.", true),
            ("Unavailable input", "Translation is temporarily unavailable. Try again.", true),
        ]
        for (input, message, canRetry) in cases {
            app.launch()
            defer { app.terminate() }
            let tools = app.tabBars.buttons["Toolkit"]
            XCTAssertTrue(tools.waitForExistence(timeout: 8))
            tools.tap()
            app.buttons["lio.tools.translation"].tap()
            let editor = app.textViews["lio.translation.input"]
            XCTAssertTrue(editor.waitForExistence(timeout: 6))
            editor.tap()
            editor.typeText(input)
            app.buttons["lio.translation.submit"].tap()
            let notice = app.staticTexts["lio.translation.problem"]
            XCTAssertTrue(notice.waitForExistence(timeout: 6))
            XCTAssertEqual(notice.label, message)
            XCTAssertEqual(editor.value as? String, input)
            XCTAssertEqual(app.buttons["lio.translation.retry"].exists, canRetry)
            XCTAssertFalse(app.staticTexts["lio.translation.result"].exists)
        }
    }
}
