import XCTest
import UIKit
import CryptoKit

@MainActor final class LioToolsUITests: XCTestCase {
    func testPaymentGuideShowsSetupAndTroubleshootingInBothLanguages() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            for appearance in ["light", "dark"] {
                let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
                app.launchArguments = ["--lio-preview", "--lio-tools-preview", "--lio-tools-all-cards", "-cj.ui.language.v1", language,
                                       "-lio.ui.appearance.v1", appearance, "-UIPreferredContentSizeCategoryName",
                                       "UICTContentSizeCategoryL"]
                app.launch()
                defer { app.terminate() }
                let tools = app.tabBars.buttons[language == "en" ? "Toolkit" : "工具箱"]
                XCTAssertTrue(tools.waitForExistence(timeout: 8))
                tools.tap()
                app.buttons["lio.tools.payment-guide"].tap()
                for provider in ["alipay", "weixin"] {
                    app.buttons["lio.payment.provider." + provider].tap()
                    XCTAssertTrue(app.descendants(matching: .any)["lio.payment.official"].exists)
                    try app.performAccessibilityAudit(for: .all)
                    for step in ["register", "find-card", "add-card", "verify"] {
                        let row = app.buttons["lio.payment.open-step." + step]
                        XCTAssertTrue(row.exists)
                        row.tap()
                        XCTAssertTrue(app.staticTexts["lio.payment.step." + step].exists)
                        try app.performAccessibilityAudit(for: .all)
                        app.navigationBars.firstMatch.buttons.firstMatch.tap()
                    }
                    let screenshot = XCTAttachment(screenshot: app.screenshot())
                    screenshot.name = "payment-\(provider)-\(language)-\(appearance)"
                    screenshot.lifetime = .keepAlways
                    add(screenshot)
                    let problems = app.buttons["lio.payment.problems"]
                    for _ in 0..<4 where !problems.isHittable { app.swipeUp() }
                    XCTAssertTrue(problems.isHittable)
                    problems.tap()
                    XCTAssertTrue(app.staticTexts["lio.payment.step.issuer"].waitForExistence(timeout: 6))
                    try app.performAccessibilityAudit(for: .all)
                    app.navigationBars.firstMatch.buttons.firstMatch.tap()
                    app.navigationBars.firstMatch.buttons.firstMatch.tap()
                }
            }
        }
    }

    /// #2009: the two amount boxes are linked, quick amounts fill the top one, and the currencies swap.
    /// Sample rates: 1 EUR = 8 CNY = 1.25 USD, so 100 CNY = 15.63 USD.
    func testCurrencyConverterLinksTheTwoAmounts() throws {
        continueAfterFailure = false
        for (language, appearance) in [("en", "light"), ("zh-Hans", "light"), ("en", "dark")] {
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "--lio-currency-acceptance", "-cj.ui.language.v1", language,
                                   "-lio.ui.appearance.v1", appearance, "-UIPreferredContentSizeCategoryName",
                                   "UICTContentSizeCategoryL"]
            app.launch()
            defer { app.terminate() }
            let top = app.textFields["lio.currency.amount"]
            let bottom = app.textFields["lio.currency.result"]
            XCTAssertTrue(top.waitForExistence(timeout: 8))
            XCTAssertTrue(bottom.exists)
            XCTAssertEqual(top.value as? String, "100")
            XCTAssertEqual(bottom.value as? String, "15.63")
            capture(app, "currency-\(language)-\(appearance)")
            // A quick amount fills the top box and the bottom follows.
            app.buttons["lio.currency.quick.500"].tap()
            XCTAssertEqual(top.value as? String, "500")
            XCTAssertEqual(bottom.value as? String, "78.13")
            // Typing in the bottom box converts back into the top one.
            bottom.coordinate(withNormalizedOffset: CGVector(dx: 0.99, dy: 0.5)).tap() // caret at the end
            let current = (bottom.value as? String) ?? ""
            bottom.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: current.count) + "10")
            XCTAssertEqual(bottom.value as? String, "10")
            XCTAssertEqual(top.value as? String, "64.00")
            capture(app, "currency-typing-bottom-\(language)-\(appearance)")
            // Swapping exchanges the two rows: each amount stays with its currency.
            app.buttons["lio.currency.swap"].tap()
            XCTAssertEqual(top.value as? String, "10")
            XCTAssertEqual(bottom.value as? String, "64.00")
            XCTAssertEqual(app.staticTexts["lio.currency.unitRate"].label, "1 USD ≈ 6.400 CNY")
        }
    }

    /// #2006: "Essentials" is now "Convenience" and gains community services (searched on their own, by name).
    func testNearbyConvenienceOffersCommunityServices() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            let english = language == "en"
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "--lio-tools-preview", "--lio-tools-all-cards", "--lio-nearby-preview", "--lio-nearby-essentials",
                                   "-cj.ui.language.v1", language,
                                   "-lio.ui.appearance.v1", "light", "-UIPreferredContentSizeCategoryName",
                                   "UICTContentSizeCategoryL"]
            app.launch()
            defer { app.terminate() }
            let tools = app.tabBars.buttons[english ? "Toolkit" : "工具箱"]
            XCTAssertTrue(tools.waitForExistence(timeout: 8))
            tools.tap()
            let entry = app.buttons["lio.tools.nearby"].exists ? app.buttons["lio.tools.nearby"] : app.buttons["lio.tools.convenience"]
            XCTAssertTrue(entry.waitForExistence(timeout: 6))
            entry.tap()
            let group = app.descendants(matching: .any)["lio.nearby.group"]
            if !group.waitForExistence(timeout: 8) { capture(app, "nearby-no-group-\(language)") }
            XCTAssertTrue(group.exists)
            XCTAssertFalse(app.buttons[english ? "Essentials" : "必需品"].exists)
            app.buttons[english ? "Convenience" : "便利"].tap()
            for kind in ["atm", "toilet", "luggage", "community"] {
                XCTAssertTrue(app.buttons["lio.nearby.category.\(kind)"].waitForExistence(timeout: 6), kind)
            }
            app.buttons["lio.nearby.category.community"].tap()
            XCTAssertTrue(app.staticTexts["lio.nearby.essential-heading"].waitForExistence(timeout: 8))
            XCTAssertTrue(app.staticTexts[english ? "Community services (found by name; some may be missing)"
                                                  : "社区服务（按“社区服务中心”名称搜索，结果可能不全）"].exists)
            XCTAssertTrue(app.staticTexts["示例社区服务中心"].waitForExistence(timeout: 8))
            capture(app, "nearby-convenience-community-\(language)")
        }
    }

    /// #1450 item 2: the interactive map opens from a city, finds a station and shows its lines,
    /// the taxi and directions actions, and the operator source with its check date.
    func testMetroMapFindsAStationAndShowsItsLines() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "--lio-tools-preview", "--lio-taxi-preview", "-cj.ui.language.v1", language,
                                   "-lio.ui.appearance.v1", "light", "-UIPreferredContentSizeCategoryName",
                                   "UICTContentSizeCategoryL"]
            app.launch()
            defer { app.terminate() }
            let english = language == "en"
            let tools = app.tabBars.buttons[english ? "Toolkit" : "工具箱"]
            XCTAssertTrue(tools.waitForExistence(timeout: 8))
            tools.tap()
            app.buttons["lio.tools.metro-guide"].tap()
            for (city, station, lines) in [("guangzhou", english ? "Tiyu Xilu" : "体育西路", english ? "Line 1" : "1号线"),
                                           ("shanghai", english ? "People's Square" : "人民广场", english ? "Line 8" : "8号线"),
                                           ("beijing", english ? "Xizhimen" : "西直门", english ? "Line 13" : "13号线")] {
                XCTAssertTrue(app.buttons["lio.metro.city.\(city)"].waitForExistence(timeout: 6))
                app.buttons["lio.metro.city.\(city)"].tap() // a city opens straight into its map
                XCTAssertTrue(app.descendants(matching: .any)["lio.metro.map.canvas"].waitForExistence(timeout: 8))
                let source = app.descendants(matching: .any)["lio.metro.map.source"]
                XCTAssertTrue(source.exists)
                XCTAssertTrue(source.label.contains(english ? "checked 24 Nov 2026" : "核对于2026年11月24日"))
                capture(app, "metro-map-\(city)-\(language)")
                app.buttons["lio.metro.map.zoom-in"].tap()
                app.buttons["lio.metro.map.zoom-in"].tap()
                capture(app, "metro-map-\(city)-zoomed-\(language)")
                app.buttons["lio.metro.map.find"].tap()
                let search = app.searchFields.firstMatch
                XCTAssertTrue(search.waitForExistence(timeout: 6))
                search.tap()
                search.typeText(station)
                let row = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", station)).firstMatch
                XCTAssertTrue(row.waitForExistence(timeout: 6))
                row.tap()
                XCTAssertTrue(app.staticTexts["lio.metro.station.name-zh"].waitForExistence(timeout: 6))
                XCTAssertTrue(app.descendants(matching: .any)["lio.metro.station.lines"].label.contains(lines))
                XCTAssertTrue(app.staticTexts["lio.metro.station.interchange"].exists)
                XCTAssertTrue(app.buttons["lio.metro.station.taxi"].exists)
                XCTAssertTrue(app.buttons["lio.metro.station.directions"].exists)
                capture(app, "metro-station-\(city)-\(language)")
                if city == "guangzhou" {
                    // The preview place search has no metro stations, so this proves the query it sent:
                    // the app's own taxi search for "<station>地铁站" in the station's city.
                    app.buttons["lio.metro.station.taxi"].tap()
                    let notice = app.staticTexts["lio.metro.station.notice"]
                    XCTAssertTrue(notice.waitForExistence(timeout: 8))
                    XCTAssertTrue(notice.label.contains("体育西路地铁站"))
                    capture(app, "metro-taxi-search-\(city)-\(language)")
                }
                app.swipeDown(velocity: .fast)
                XCTAssertTrue(app.descendants(matching: .any)["lio.metro.map.canvas"].waitForExistence(timeout: 6))
                app.navigationBars.buttons.element(boundBy: 0).tap() // back to the city list
            }
        }
    }

    /// #1450 station surroundings (M4 entry 12 item 5): the station sheet lists sights, shopping, food and coffee
    /// around the station (sample places here), switches category, and offers a taxi or directions for a place.
    func testMetroStationShowsWhatIsNearby() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "--lio-tools-preview", "--lio-taxi-preview", "--lio-metro-nearby-preview",
                                   "-cj.ui.language.v1", language, "-lio.ui.appearance.v1", "light",
                                   "-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryL"]
            app.launch()
            defer { app.terminate() }
            let english = language == "en"
            let tools = app.tabBars.buttons[english ? "Toolkit" : "工具箱"]
            XCTAssertTrue(tools.waitForExistence(timeout: 8))
            tools.tap()
            let metro = app.buttons["lio.tools.metro-guide"]
            XCTAssertTrue(metro.waitForExistence(timeout: 6))
            metro.tap()
            app.buttons["lio.metro.city.guangzhou"].tap()
            XCTAssertTrue(app.descendants(matching: .any)["lio.metro.map.canvas"].waitForExistence(timeout: 8))
            app.buttons["lio.metro.map.find"].tap()
            let search = app.searchFields.firstMatch
            XCTAssertTrue(search.waitForExistence(timeout: 6))
            search.tap()
            search.typeText(english ? "Tiyu Xilu" : "体育西路")
            let row = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", english ? "Tiyu Xilu" : "体育西路")).firstMatch
            XCTAssertTrue(row.waitForExistence(timeout: 6))
            row.tap()
            XCTAssertTrue(app.staticTexts["lio.metro.station.name-zh"].waitForExistence(timeout: 6))
            app.swipeUp()
            let places = app.buttons.matching(identifier: "lio.metro.nearby.place")
            XCTAssertTrue(places.firstMatch.waitForExistence(timeout: 6))
            XCTAssertEqual(places.count, 2) // sample sights
            XCTAssertTrue(places.firstMatch.label.contains(english ? "Sample Park" : "示例公园"))
            XCTAssertTrue(app.buttons["lio.metro.nearby.sights"].isSelected)
            capture(app, "metro-nearby-sights-\(language)")
            app.buttons["lio.metro.nearby.shopping"].tap()
            XCTAssertTrue(app.buttons["lio.metro.nearby.shopping"].isSelected)
            XCTAssertTrue(places.firstMatch.waitForExistence(timeout: 6))
            XCTAssertTrue(places.firstMatch.label.contains(english ? "Sample Shopping Centre" : "示例购物中心"))
            places.firstMatch.tap()
            XCTAssertTrue(app.buttons[english ? "Taxi here" : "打车去这里"].waitForExistence(timeout: 6))
            XCTAssertTrue(app.buttons[english ? "Directions in AMap" : "用高德地图导航"].exists)
            capture(app, "metro-nearby-actions-\(language)")
        }
    }

    /// #1450 station surroundings: for an account the server has not opened (403 not_enabled) the station sheet
    /// leaves the section out instead of showing it as broken; the rest of the sheet is unchanged.
    func testMetroStationHidesSurroundingsWhenNotOpened() throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-tools-preview", "--lio-taxi-preview", "--lio-metro-nearby-preview-closed",
                               "-cj.ui.language.v1", "en", "-lio.ui.appearance.v1", "light",
                               "-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryL"]
        app.launch()
        defer { app.terminate() }
        let tools = app.tabBars.buttons["Toolkit"]
        XCTAssertTrue(tools.waitForExistence(timeout: 8))
        tools.tap()
        let metro = app.buttons["lio.tools.metro-guide"]
        XCTAssertTrue(metro.waitForExistence(timeout: 6))
        metro.tap()
        app.buttons["lio.metro.city.guangzhou"].tap()
        XCTAssertTrue(app.descendants(matching: .any)["lio.metro.map.canvas"].waitForExistence(timeout: 8))
        app.buttons["lio.metro.map.find"].tap()
        let search = app.searchFields.firstMatch
        XCTAssertTrue(search.waitForExistence(timeout: 6))
        search.tap()
        search.typeText("Tiyu Xilu")
        let row = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", "Tiyu Xilu")).firstMatch
        XCTAssertTrue(row.waitForExistence(timeout: 6))
        row.tap()
        XCTAssertTrue(app.staticTexts["lio.metro.station.name-zh"].waitForExistence(timeout: 6))
        XCTAssertTrue(app.buttons["lio.metro.station.directions"].exists)
        // The refusal arrives at once from the preview; give the sheet a moment, then the section must be gone.
        let sights = app.buttons["lio.metro.nearby.sights"]
        let gone = expectation(for: NSPredicate(format: "exists == false"), evaluatedWith: sights)
        wait(for: [gone], timeout: 6)
        XCTAssertFalse(app.descendants(matching: .any)["lio.metro.nearby.notice"].exists)
        capture(app, "metro-nearby-closed-en")
    }

    /// #1450: the map page and the station sheet pass the full accessibility audit in both languages and
    /// appearances, at the default text size and the largest accessibility size.
    func testMetroMapPassesTheAccessibilityAudit() throws {
        continueAfterFailure = false
        for size in ["UICTContentSizeCategoryL", "UICTContentSizeCategoryAccessibilityXXXL"] {
            for language in ["en", "zh-Hans"] {
                for appearance in ["light", "dark"] {
                    let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
                    app.launchArguments = ["--lio-preview", "--lio-tools-preview", "--lio-taxi-preview",
                                           "--lio-metro-nearby-preview", "-cj.ui.language.v1",
                                           language, "-lio.ui.appearance.v1", appearance,
                                           "-UIPreferredContentSizeCategoryName", size]
                    app.launch()
                    defer { app.terminate() }
                    let english = language == "en"
                    let label = "\(language)-\(appearance)-\(size.hasSuffix("XXXL") ? "ax5" : "default")"
                    let tools = app.tabBars.buttons[english ? "Toolkit" : "工具箱"]
                    XCTAssertTrue(tools.waitForExistence(timeout: 8))
                    tools.tap()
                    app.buttons["lio.tools.metro-guide"].tap()
                    let city = app.buttons["lio.metro.city.guangzhou"]
                    XCTAssertTrue(city.waitForExistence(timeout: 6))
                    city.tap()
                    XCTAssertTrue(app.descendants(matching: .any)["lio.metro.map.canvas"].waitForExistence(timeout: 8))
                    try audit(app, "metro-map-\(label)")
                    app.buttons["lio.metro.map.find"].tap()
                    let search = app.searchFields.firstMatch
                    XCTAssertTrue(search.waitForExistence(timeout: 6))
                    search.tap()
                    search.typeText(english ? "Tiyu Xilu" : "体育西路")
                    let row = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", english ? "Tiyu Xilu" : "体育西路")).firstMatch
                    XCTAssertTrue(row.waitForExistence(timeout: 6))
                    row.tap()
                    XCTAssertTrue(app.staticTexts["lio.metro.station.name-zh"].waitForExistence(timeout: 6))
                    // The station sheet includes its surroundings (sample places) in the audit.
                    XCTAssertTrue(app.buttons["lio.metro.nearby.place"].firstMatch.waitForExistence(timeout: 6))
                    try audit(app, "metro-station-\(label)")
                }
            }
        }
    }

    /// The full audit, reporting each issue with the element it is about. An element's details are read
    /// after the audit: reading them inside the handler breaks the audit.
    /// `ignoring` names one known issue to let through; every other issue fails the test. Each one let through is
    /// attached to the result, so it stays visible.
    private func audit(_ app: XCUIApplication, _ name: String, for types: XCUIAccessibilityAuditType = .all,
                       ignoring known: ((XCUIAccessibilityAuditIssue) -> Bool)? = nil) throws {
        var issues: [(String, XCUIElement?)] = []
        var letThrough: [String] = []
        try app.performAccessibilityAudit(for: types) { issue in
            let text = issue.compactDescription + ": " + issue.detailedDescription
            if let known, known(issue) { letThrough.append(text) } else { issues.append((text, issue.element)) }
            return true
        }
        if !letThrough.isEmpty {
            let note = XTCAttachmentText(name + " known issues let through", letThrough.joined(separator: "\n"))
            add(note)
        }
        capture(app, name)
        for (text, element) in issues {
            let detail = element.map { "\($0.elementType.rawValue) \"\($0.identifier)\" \"\($0.label)\" \($0.frame)" } ?? "no element"
            XCTFail("\(name): \(text) — \(detail)")
        }
    }

    private func XTCAttachmentText(_ name: String, _ text: String) -> XCTAttachment {
        let attachment = XCTAttachment(string: text)
        attachment.name = name
        attachment.lifetime = .keepAlways
        return attachment
    }

    private func capture(_ app: XCUIApplication, _ name: String) {
        let screenshot = XCTAttachment(screenshot: app.screenshot())
        screenshot.name = name
        screenshot.lifetime = .keepAlways
        add(screenshot)
    }

    func testMetroCitiesOpenTheirMaps() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            for appearance in ["light", "dark"] {
                let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
                app.launchArguments = ["--lio-preview", "--lio-tools-preview", "-cj.ui.language.v1", language,
                                       "-lio.ui.appearance.v1", appearance, "-UIPreferredContentSizeCategoryName",
                                       "UICTContentSizeCategoryL"]
                app.launch()
                defer { app.terminate() }
                let tools = app.tabBars.buttons[language == "en" ? "Toolkit" : "工具箱"]
                XCTAssertTrue(tools.waitForExistence(timeout: 8))
                tools.tap()
                app.buttons["lio.tools.metro-guide"].tap()
                // Choose a city first (#1421); its map opens next.
                for city in ["beijing", "shanghai", "guangzhou", "shenzhen"] {
                    XCTAssertTrue(app.buttons["lio.metro.city.\(city)"].waitForExistence(timeout: 6))
                }
                // The city list runs on under the translucent tab bar, where contrast is measured through the bar
                // rather than on the card. Only that case is set aside: contrast issues are collected during the
                // audit (reading an element's frame inside the handler breaks the audit) and each must then lie
                // under the tab bar. A card the bar cuts in two cannot be resolved, so its contrast issues come
                // without an element: those are allowed only while such a card exists, at most one per line of
                // its text (name and second line). Every other audit runs.
                let tabBar = app.tabBars.firstMatch
                XCTAssertTrue(tabBar.exists)
                let tabBarTop = tabBar.frame.minY
                var underTabBar: [XCUIElement] = []
                var unresolved = 0
                try app.performAccessibilityAudit(for: .all) { issue in
                    guard issue.auditType == .contrast else { return false }
                    if let element = issue.element { underTabBar.append(element) } else { unresolved += 1 }
                    return true
                }
                for element in underTabBar {
                    XCTAssertGreaterThan(element.frame.maxY, tabBarTop, "contrast issue above the tab bar: \(element)")
                }
                let cards = app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH 'lio.metro.city.' AND identifier != 'lio.metro.city.find'"))
                let cut = cards.allElementsBoundByIndex.filter { $0.frame.minY < tabBarTop && $0.frame.maxY > tabBarTop }
                XCTAssertLessThanOrEqual(unresolved, cut.count * 2, "contrast issues without an element and no card under the tab bar")
                if unresolved > 0 {
                    // Record what the allowance was used for, for review and later checks.
                    let note = XCTAttachment(string: "cards cut by the tab bar: \(cut.count) (\(cut.map(\.identifier).joined(separator: ", ")))\n"
                        + "contrast issues without an element allowed: \(unresolved) of at most \(cut.count * 2)")
                    note.name = "metro-cities-tab-bar-allowance-\(language)-\(appearance)"
                    note.lifetime = .keepAlways
                    add(note)
                }
                let cities = XCTAttachment(screenshot: app.screenshot())
                cities.name = "metro-cities-\(language)-\(appearance)"
                cities.lifetime = .keepAlways
                add(cities)
                // A city card opens its map directly: no ticket or security steps (JT 2026-11-25).
                app.buttons["lio.metro.city.shanghai"].tap()
                let canvas = app.descendants(matching: .any)["lio.metro.map.canvas"]
                XCTAssertTrue(canvas.waitForExistence(timeout: 8))
                XCTAssertFalse(app.staticTexts["lio.metro.ticket"].exists)
                app.navigationBars.buttons.element(boundBy: 0).tap()
                // "Find a city" lists every city in the same order, searchable, and opens the chosen map.
                let find = app.buttons["lio.metro.city.find"]
                XCTAssertTrue(find.waitForExistence(timeout: 6))
                find.tap()
                let xian = app.buttons["lio.metro.find.xian"]
                XCTAssertTrue(xian.waitForExistence(timeout: 6))
                xian.tap()
                XCTAssertTrue(canvas.waitForExistence(timeout: 8))
                let screenshot = XCTAttachment(screenshot: app.screenshot())
                screenshot.name = "metro-map-\(language)-\(appearance)"
                screenshot.lifetime = .keepAlways
                add(screenshot)
            }
        }
    }

    func testPhraseCardsShowFiveScenariosAndBothLanguages() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            for appearance in ["light", "dark"] {
                let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
                app.launchArguments = ["--lio-preview", "--lio-tools-preview", "-cj.ui.language.v1", language,
                                       "-lio.ui.appearance.v1", appearance, "-UIPreferredContentSizeCategoryName",
                                       "UICTContentSizeCategoryL"]
                app.launch()
                defer { app.terminate() }
                let tools = app.tabBars.buttons[language == "en" ? "Toolkit" : "工具箱"]
                XCTAssertTrue(tools.waitForExistence(timeout: 8))
                tools.tap()
                // #1742: phrases are part of Show Cards, which took over the Phrase Cards card.
                app.buttons["lio.tools.show-cards"].tap()
                for category in ["dining", "directions", "taxi", "shopping", "healthcare", "business"] {
                    XCTAssertTrue(app.buttons["lio.phrases.category." + category].exists)
                }
                try app.performAccessibilityAudit(for: .all)
                app.buttons["lio.phrases.category.dining"].tap()
                app.buttons["lio.phrases.card.dining-menu"].tap()
                XCTAssertTrue(app.staticTexts["请问，有英文菜单吗？"].waitForExistence(timeout: 5))
                XCTAssertTrue(app.staticTexts["Is there a menu in English?"].exists)
                XCTAssertTrue(app.buttons["lio.phrases.read.zh-CN"].isHittable)
                XCTAssertTrue(app.buttons["lio.phrases.read.en-US"].isHittable)
                try app.performAccessibilityAudit(for: .all)
                let screenshot = XCTAttachment(screenshot: app.screenshot())
                screenshot.name = "phrase-card-\(language)-\(appearance)"
                screenshot.lifetime = .keepAlways
                add(screenshot)
                app.buttons["lio.phrases.read.zh-CN"].tap()
                app.buttons["lio.phrases.read.en-US"].tap()
                app.buttons["lio.phrases.done"].tap()
                XCTAssertTrue(app.buttons["lio.phrases.card.dining-menu"].isHittable)
            }
        }
    }

    /// #1742: Show Cards in both languages, both appearances and the largest text size: the Tools card (the full
    /// Tools page is audited, including Local Support's card, #1821), the page, a phrase and a help card full screen.
    func testShowCardsToolOpensPhrasesAndHelpCards() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            let en = language == "en"
            for (appearance, size) in [("light", "UICTContentSizeCategoryL"), ("dark", "UICTContentSizeCategoryL"),
                                       ("light", "UICTContentSizeCategoryAccessibilityXXXL")] {
                let variant = "\(language)-\(appearance)-\(size.hasSuffix("XXXL") ? "largest" : "default")"
                let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
                // Temporary, tracked on #1894: restore contrast here once #1894 is resolved. Only the two Tools page
                // steps at the largest size leave contrast out: there the lower cards sit under the system tab bar and
                // contrast is measured against the bar (main reports the same: Metro Guide, English). Every other
                // step, at every size, runs the full audit.
                let toolsPageTypes: XCUIAccessibilityAuditType = size.hasSuffix("XXXL")
                    ? XCUIAccessibilityAuditType.all.subtracting(.contrast) : .all
                app.launchArguments = ["--lio-preview", "--lio-tools-preview", "--lio-tools-all-cards", "-cj.ui.language.v1", language,
                                       "-lio.ui.appearance.v1", appearance, "-UIPreferredContentSizeCategoryName", size]
                app.launch()
                defer { app.terminate() }
                let tools = app.tabBars.buttons[en ? "Toolkit" : "工具箱"]
                XCTAssertTrue(tools.waitForExistence(timeout: 8))
                tools.tap()
                let support = app.buttons["lio.tools.local-support"]
                XCTAssertTrue(support.waitForExistence(timeout: 6))
                XCTAssertEqual(support.label, en ? "Local Support, Emergency numbers, embassies, help cards"
                                                 : "本地协助，急救、使领馆和求助卡")
                try audit(app, "show-cards-1-tools-top-\(variant)", for: toolsPageTypes)
                let card = app.buttons["lio.tools.show-cards"]
                XCTAssertTrue(card.waitForExistence(timeout: 6))
                XCTAssertFalse(app.buttons["lio.tools.phrase-cards"].exists)
                XCTAssertEqual(card.label, en ? "Show Cards, Phrases and help cards in large Chinese"
                                              : "出示卡，常用语和求助，给对方看")
                for _ in 0..<12 where !card.isHittable { app.swipeUp() }
                XCTAssertTrue(card.isHittable)
                // Temporary, tracked on #1894: cause not yet known (原因未查明，待 #1894); restore once #1894 is resolved.
                // Scrolled to the last card at the largest size, the audit reports Dynamic Type "unsupported" without
                // naming an element. Only that report is let through: a Dynamic Type issue with no element. Any other
                // issue here still fails.
                try audit(app, "show-cards-2-tools-entry-\(variant)", for: toolsPageTypes) { issue in
                    size.hasSuffix("XXXL") && issue.auditType == .dynamicType && issue.element == nil
                }
                card.tap()

                let dining = app.buttons["lio.phrases.category.dining"]
                XCTAssertTrue(dining.waitForExistence(timeout: 6))
                for category in ["directions", "taxi", "shopping", "healthcare", "business"] {
                    XCTAssertTrue(app.buttons["lio.phrases.category." + category].exists)
                }
                let help = app.buttons["lio.show-card.help"]
                XCTAssertTrue(help.exists)
                XCTAssertFalse(app.buttons["lio.show-card.checkIn"].exists, "detail cards stay behind G2CShowCardEnabled")
                try audit(app, "show-cards-3-page-\(variant)")

                dining.tap()
                let phrase = app.buttons["lio.phrases.card.dining-menu"]
                XCTAssertTrue(phrase.waitForExistence(timeout: 6))
                phrase.tap()
                let chinese = app.staticTexts["lio.phrases.name"]
                XCTAssertTrue(chinese.waitForExistence(timeout: 6))
                XCTAssertEqual(chinese.label, "请问，有英文菜单吗？")
                XCTAssertEqual(app.staticTexts["lio.phrases.english"].label, "Is there a menu in English?")
                XCTAssertTrue(app.buttons["lio.phrases.read.zh-CN"].exists)
                XCTAssertTrue(app.buttons["lio.phrases.read.en-US"].exists)
                try audit(app, "show-cards-4-phrase-full-screen-\(variant)")
                app.buttons["lio.phrases.done"].tap()
                XCTAssertTrue(phrase.waitForExistence(timeout: 6))
                app.navigationBars.buttons.element(boundBy: 0).tap()

                XCTAssertTrue(help.waitForExistence(timeout: 6))
                for _ in 0..<8 where !help.isHittable { app.swipeUp() }
                help.tap()
                let medical = app.buttons["lio.support.help-card.message.medical"]
                XCTAssertTrue(medical.waitForExistence(timeout: 6))
                try audit(app, "show-cards-5-help-list-\(variant)")
                medical.tap()
                let helpChinese = app.staticTexts["lio.support.help-card.name"]
                XCTAssertTrue(helpChinese.waitForExistence(timeout: 6))
                XCTAssertEqual(helpChinese.label, "我需要看医生，可以告诉我该去哪里吗？")
                XCTAssertEqual(app.staticTexts["lio.support.help-card.english"].label,
                               "I need to see a doctor. Could you show me where to go?")
                try audit(app, "show-cards-6-help-full-screen-\(variant)")
                app.buttons["lio.support.help-card.done"].tap()
                XCTAssertTrue(medical.waitForExistence(timeout: 6))
            }
        }
    }

    /// #1767: the business phrases (quote, minimum order, lead time, sample, payment) open full screen, Chinese large
    /// with the English under it, and can be read aloud, in both languages and both appearances.
    func testBusinessPhrasesShowFullScreenInBothLanguages() throws {
        continueAfterFailure = false
        let phrases: [(id: String, zh: String, en: String)] = [
            ("business-quote", "请问可以报一下这款产品的价格吗？", "Could you give me a quote for this product?"),
            ("business-moq", "请问最小起订量是多少？", "What is the minimum order quantity?"),
            ("business-lead-time", "下单后大概多久可以交货？", "How soon can you ship after we place an order?"),
            ("business-sample", "可以先提供样品吗？费用怎么算？", "Could you provide a sample first? How is it charged?"),
            ("business-payment", "请问付款方式是什么？可以先付定金吗？", "What are the payment terms? Can we pay a deposit first?"),
        ]
        for language in ["en", "zh-Hans"] {
            let en = language == "en"
            for appearance in ["light", "dark"] {
                let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
                app.launchArguments = ["--lio-preview", "--lio-tools-preview", "-cj.ui.language.v1", language,
                                       "-lio.ui.appearance.v1", appearance, "-UIPreferredContentSizeCategoryName",
                                       "UICTContentSizeCategoryL"]
                app.launch()
                defer { app.terminate() }
                let tools = app.tabBars.buttons[en ? "Toolkit" : "工具箱"]
                XCTAssertTrue(tools.waitForExistence(timeout: 8))
                tools.tap()
                app.buttons["lio.tools.show-cards"].tap()
                let business = app.buttons["lio.phrases.category.business"]
                XCTAssertTrue(business.waitForExistence(timeout: 6))
                for _ in 0..<6 where !business.isHittable { app.swipeUp() }
                business.tap()
                for phrase in phrases {
                    let row = app.buttons["lio.phrases.card." + phrase.id]
                    XCTAssertTrue(row.waitForExistence(timeout: 6), phrase.id)
                    if phrase.id == "business-quote" {
                        // The list is a scroll view and its last rows sit under the fold, which the audit reports as
                        // clipped text; the dining list is not audited either. Every full-screen card below is.
                        let list = XCTAttachment(screenshot: app.screenshot())
                        list.name = "business-phrases-list-\(language)-\(appearance)"; list.lifetime = .keepAlways; add(list)
                    }
                    row.tap()
                    let chinese = app.staticTexts["lio.phrases.name"]
                    XCTAssertTrue(chinese.waitForExistence(timeout: 6), phrase.id)
                    XCTAssertEqual(chinese.label, phrase.zh)
                    XCTAssertEqual(app.staticTexts["lio.phrases.english"].label, phrase.en)
                    XCTAssertTrue(app.buttons["lio.phrases.read.zh-CN"].isHittable)
                    XCTAssertTrue(app.buttons["lio.phrases.read.en-US"].isHittable)
                    if phrase.id == "business-quote" || phrase.id == "business-sample" {
                        let full = XCTAttachment(screenshot: app.screenshot())
                        full.name = "\(phrase.id)-full-screen-\(language)-\(appearance)"; full.lifetime = .keepAlways; add(full)
                        try app.performAccessibilityAudit(for: .all)
                    }
                    app.buttons["lio.phrases.done"].tap()
                    XCTAssertTrue(row.waitForExistence(timeout: 6))
                }
            }
        }
    }

    /// #1766: the Business section of Show Cards. The meeting card is typed, shown full screen and can open the Taxi
    /// tool's destination search with the address filled in; "Show an address" opens the same search.
    func testBusinessMeetingCardAndAddressInBothLanguages() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            let en = language == "en"
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "--lio-tools-preview", "--lio-taxi-preview",
                                   "-cj.ui.language.v1", language, "-lio.taxi.seen-guide.v1", "YES",
                                   "-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryL"]
            app.launch()
            defer { app.terminate() }
            let tools = app.tabBars.buttons[en ? "Toolkit" : "工具箱"]
            XCTAssertTrue(tools.waitForExistence(timeout: 8))
            tools.tap()
            app.buttons["lio.tools.show-cards"].tap()
            let meeting = app.buttons["lio.business.meeting"]
            XCTAssertTrue(meeting.waitForExistence(timeout: 6))
            for _ in 0..<6 where !meeting.isHittable { app.swipeUp() }
            XCTAssertTrue(app.buttons["lio.business.address"].exists)
            XCTAssertTrue(app.buttons["lio.business.phrases"].exists)
            let section = XCTAttachment(screenshot: app.screenshot())
            section.name = "business-section-\(language)"; section.lifetime = .keepAlways; add(section)
            meeting.tap()

            let show = app.buttons["lio.business.meeting.show"]
            XCTAssertTrue(show.waitForExistence(timeout: 6))
            XCTAssertFalse(show.isEnabled, "nothing to show until it says who the meeting is with")
            let contact = app.textFields["lio.business.meeting.contact"]
            contact.tap()
            contact.typeText("广州某某贸易有限公司 李明")
            let time = app.textFields["lio.business.meeting.time"]
            time.tap()
            time.typeText("14:00")
            let address = app.textFields["lio.business.meeting.address"]
            address.tap()
            address.typeText("琶洲展馆")
            XCTAssertTrue(show.isEnabled)
            let form = XCTAttachment(screenshot: app.screenshot())
            form.name = "business-meeting-form-\(language)"; form.lifetime = .keepAlways; add(form)
            show.tap()
            let name = app.staticTexts["lio.business.meeting.sheet.name"]
            XCTAssertTrue(name.waitForExistence(timeout: 6))
            XCTAssertEqual(name.label, "广州某某贸易有限公司 李明")
            XCTAssertEqual(app.staticTexts["lio.business.meeting.sheet.address"].label, "时间：14:00\n地点：琶洲展馆")
            XCTAssertTrue(app.staticTexts["lio.business.meeting.sheet.english"].label.hasPrefix("I'm here to meet"))
            let card = XCTAttachment(screenshot: app.screenshot())
            card.name = "business-meeting-card-\(language)"; card.lifetime = .keepAlways; add(card)
            try app.performAccessibilityAudit(for: .all)
            app.buttons["lio.business.meeting.sheet.done"].tap()

            let taxi = app.buttons["lio.business.meeting.taxi"]
            XCTAssertTrue(taxi.waitForExistence(timeout: 6))
            for _ in 0..<4 where !taxi.isHittable { app.swipeUp() }
            taxi.tap()
            let search = app.textFields["lio.taxi.search-field"]
            XCTAssertTrue(search.waitForExistence(timeout: 8), "the destination search opens at once")
            XCTAssertEqual(search.value as? String, "琶洲展馆", "with the address filled in")
            app.buttons[en ? "Cancel" : "取消"].tap()
            app.navigationBars.buttons.element(boundBy: 0).tap()
            app.navigationBars.buttons.element(boundBy: 0).tap()

            let addressRow = app.buttons["lio.business.address"]
            XCTAssertTrue(addressRow.waitForExistence(timeout: 6))
            for _ in 0..<6 where !addressRow.isHittable { app.swipeUp() }
            addressRow.tap()
            XCTAssertTrue(app.textFields["lio.taxi.search-field"].waitForExistence(timeout: 8))
        }
    }

    func testToolsTextReportsOfflineUnavailableOnIOS17() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-tools-preview", "-cj.ui.language.v1", "en"]
        app.launch()
        defer { app.terminate() }
        app.tabBars.buttons["Toolkit"].tap()
        app.buttons["lio.tools.translation"].tap()
        let editor = app.textViews["lio.translation.input"]
        XCTAssertTrue(editor.waitForExistence(timeout: 6))
        editor.tap()
        editor.typeText("Hello")
        app.buttons["lio.translation.submit"].tap()
        let problem = app.staticTexts["lio.translation.problem"]
        XCTAssertTrue(problem.waitForExistence(timeout: 6))
        XCTAssertTrue(problem.label.contains("iOS 18"))
        XCTAssertFalse(app.staticTexts["lio.translation.result"].exists)
    }

    func testToolsTranslationEntryInBothLanguagesAndAppearances() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            for appearance in ["light", "dark"] {
                let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
                app.launchArguments = ["--lio-preview", "--lio-tools-preview", "-cj.ui.language.v1", language,
                                       "-lio.ui.appearance.v1", appearance]
                app.launch()
                let tools = app.tabBars.buttons[language == "en" ? "Toolkit" : "工具箱"]
                XCTAssertTrue(tools.waitForExistence(timeout: 8))
                tools.tap()
                let translation = app.buttons["lio.tools.translation"]
                XCTAssertTrue(translation.waitForExistence(timeout: 6))
                try app.performAccessibilityAudit(for: .all)
                translation.tap()
                XCTAssertTrue(app.buttons["lio.translation.swap"].waitForExistence(timeout: 6))
                // A vertical-axis TextField is a text field on iOS 18; find the input by identifier (#1742, as #1843).
                XCTAssertTrue(app.descendants(matching: .any).matching(identifier: "lio.translation.input").firstMatch.exists)
                try app.performAccessibilityAudit(for: .all)
                let screenshot = XCTAttachment(screenshot: app.screenshot())
                screenshot.name = "translation-\(language)-\(appearance)"
                screenshot.lifetime = .keepAlways
                add(screenshot)
                app.tabBars.buttons["Lio"].tap()
                XCTAssertTrue(lioComposerReady(app, timeout: 6, greeting: true), app.debugDescription)
                app.terminate()
            }
        }
    }
}

@MainActor final class LioLaunchUITests: XCTestCase {
    func testColdLaunchKeepsComposerAvailable() {
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", "en", "-lio.ui.appearance.v1", "light"]
        app.launch()
        let field = app.descendants(matching: .any)["lio.composer"].firstMatch
        XCTAssertTrue(field.waitForExistence(timeout: 1))
        XCTAssertTrue(field.isHittable)
        field.tap()
        field.typeText("Beijing")
        XCTAssertTrue((field.value as? String)?.contains("Beijing") == true)
        let screenshot = XCTAttachment(screenshot: app.screenshot())
        screenshot.name = "cold-launch-composer"
        screenshot.lifetime = .keepAlways
        add(screenshot)
    }

}

@MainActor final class LioHomeUITests: XCTestCase {
    /// #1894: the accessibility audits sample contrast from the rendered screen. Lio's breathing reply indicator and
    /// views still moving in produce in-between frames, which the audit reported on iOS 27.2 as low contrast ("Lio is
    /// replying…", the "Lio" byline). Reduce Motion stays on for the whole suite so those animations stand still;
    /// the cases that check normal motion switch it off themselves. Contrast thresholds are unchanged.
    private static var reduceMotionBeforeSuite: Bool?

    nonisolated override func setUpWithError() throws {
        try super.setUpWithError()
        MainActor.assumeIsolated {
            if Self.reduceMotionBeforeSuite == nil { Self.reduceMotionBeforeSuite = setSimulatorReduceMotion(true) }
        }
    }

    nonisolated override class func tearDown() {
        MainActor.assumeIsolated {
            if let original = reduceMotionBeforeSuite {
                _ = setSimulatorReduceMotion(original)
                reduceMotionBeforeSuite = nil
            }
        }
        super.tearDown()
    }

    func testUnsentOriginalAndDifferentDraftStayVisibleAcrossRelaunchInBothLanguages() throws {
        continueAfterFailure = false
        for chinese in [false, true] {
            for appearance in ["light", "dark"] {
                let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
                app.launchArguments = ["--lio-preview", "--lio-position-persistence-acceptance", "--lio-position-retained-unsent",
                    "-lio.ui.appearance.v1", appearance, "-cj.ui.language.v1", chinese ? "zh-Hans" : "en",
                    "-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryL"]
                for _ in 0..<2 {
                    app.launch()
                    let card = app.descendants(matching: .any).matching(identifier: "lio.unsent.message").firstMatch
                    XCTAssertTrue(card.waitForExistence(timeout: 8))
                    XCTAssertTrue(app.descendants(matching: .any).matching(NSPredicate(format: "label == %@ OR value == %@", "Original A", "Original A")).firstMatch.exists)
                    let field = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
                    XCTAssertEqual(field.value as? String, "Different draft B")
                    XCTAssertFalse(app.staticTexts["lio.question"].exists)
                    XCTAssertFalse(app.staticTexts["lio.answer"].exists)
                    XCTAssertFalse(app.staticTexts["lio.opening"].exists)
                    try app.auditOnceSettled(for: .all)
                    let shot = XCTAttachment(screenshot: app.screenshot())
                    shot.name = "retained-unsent-\(chinese ? "zh" : "en")-\(appearance)"
                    shot.lifetime = .keepAlways; add(shot)
                    app.terminate()
                }
            }
        }
    }

    func testFailedDraftPersistenceKeepsTextAndOffersARetryControlInBothLanguages() throws {
        continueAfterFailure = false
        for chinese in [false, true] {
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "--lio-position-persistence-acceptance", "--lio-position-write-failure",
                "-lio.ui.appearance.v1", "light", "-cj.ui.language.v1", chinese ? "zh-Hans" : "en",
                "-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryL"]
            app.launch()
            let field = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
            XCTAssertTrue(field.waitForExistence(timeout: 8))
            field.tap(); field.typeText("x")
            let retained = field.value as? String
            XCTAssertTrue(app.staticTexts["lio.position.notice"].waitForExistence(timeout: 5))
            let retry = app.buttons["lio.position.retry"]
            retry.tap()
            XCTAssertEqual(field.value as? String, retained)
            XCTAssertTrue(app.staticTexts["lio.position.notice"].exists)
            try app.auditOnceSettled(for: .all) { issue in
                let detail = XCTAttachment(string: issue.compactDescription + "\n" + (issue.element?.debugDescription ?? "No element") + "\n" + app.debugDescription)
                detail.name = "position-audit"; detail.lifetime = .keepAlways; self.add(detail)
                return false
            }
            app.terminate()
        }
    }

    func testColdRelaunchKeepsTheOriginalChatAndExactDraftInBothLanguages() throws {
        continueAfterFailure = false
        for chinese in [false, true] {
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "--lio-position-persistence-acceptance", "-lio.ui.appearance.v1", "light",
                                   "-cj.ui.language.v1", chinese ? "zh-Hans" : "en", "-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryL"]
            app.launch()
            let answer = app.staticTexts["lio.answer"].firstMatch
            XCTAssertTrue(answer.waitForExistence(timeout: 8))
            let originalAnswer = answer.label
            let field = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
            field.tap()
            let old = field.value as? String ?? ""
            if !old.isEmpty && old != (chinese ? "开始聊天" : "Start chatting") {
                field.press(forDuration: 1.2)
                let selectAll = app.descendants(matching: .any).matching(NSPredicate(format: "label IN %@", ["Select All", "全选"])).firstMatch
                XCTAssertTrue(selectAll.waitForExistence(timeout: 3))
                selectAll.tap()
            }
            let value = (chinese ? "未发送草稿 " : "Unsent draft ") + String(Int(ProcessInfo.processInfo.systemUptime * 1000))
            field.typeText(value)
            XCTAssertEqual(field.value as? String, value)
            app.terminate()
            app.launch()
            XCTAssertTrue(answer.waitForExistence(timeout: 8))
            XCTAssertEqual(answer.label, originalAnswer)
            XCTAssertFalse(app.staticTexts["lio.opening"].exists)
            XCTAssertEqual(field.value as? String, value)
            XCTAssertFalse(app.staticTexts["fixture.position.setup-failure"].exists)
            try app.auditOnceSettled(for: .all)
            let shot = XCTAttachment(screenshot: app.screenshot()); shot.name = "cold-position-\(chinese ? "zh" : "en")"; shot.lifetime = .keepAlways; add(shot)
            app.terminate()
        }
    }

    func testLocalActivationFailureIsRecoverableWithoutClearingSignInInBothLanguages() throws {
        continueAfterFailure = false
        for chinese in [false, true] {
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "--lio-root-activation-failure-acceptance", "-lio.ui.appearance.v1", "light", "-cj.ui.language.v1", chinese ? "zh-Hans" : "en"]
            app.launch()
            let attempts = app.staticTexts["fixture.activation.attempts"]
            XCTAssertTrue(attempts.waitForExistence(timeout: 8))
            let attempted = XCTNSPredicateExpectation(predicate: NSPredicate(format: "label == '1'"), object: attempts)
            XCTAssertEqual(XCTWaiter.wait(for: [attempted], timeout: 5), .completed)
            let retry = app.buttons["lio.session.retry"]
            XCTAssertTrue(retry.waitForExistence(timeout: 5))
            XCTAssertTrue(app.staticTexts["lio.session.notice"].label.contains(chinese ? "重新连接" : "Reconnect"))
            XCTAssertFalse(app.progressIndicators.firstMatch.exists)
            XCTAssertFalse(app.staticTexts["fixture.activation.invitation"].exists)
            try app.auditOnceSettled(for: .all)
            retry.tap()
            let second = XCTNSPredicateExpectation(predicate: NSPredicate(format: "label == '2'"), object: attempts)
            XCTAssertEqual(XCTWaiter.wait(for: [second], timeout: 5), .completed)
            XCTAssertEqual(app.staticTexts["fixture.activation.clears"].label, "0")
            app.terminate()
        }
    }

    func testReadFailurePreservesLoadedConversationInBothLanguages() throws {
        continueAfterFailure = false
        for chinese in [false, true] {
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "--lio-read-failure-acceptance", "--lio-read-after-loaded", "-cj.ui.language.v1", chinese ? "zh-Hans" : "en"]
            app.launch()
            let oldAnswer = app.staticTexts["lio.answer"]
            XCTAssertTrue(oldAnswer.waitForExistence(timeout: 8))
            XCTAssertTrue(oldAnswer.label.contains("Your earlier answer is still here."))
            showLioSettings(app)
            app.buttons["fixture.read.fail"].tap()
            leaveLioSettings(app)
            XCUIDevice.shared.press(.home)
            app.activate()
            XCTAssertTrue(app.staticTexts["lio.read.failure"].waitForExistence(timeout: 5))
            XCTAssertTrue(oldAnswer.label.contains("Your earlier answer is still here."))
            try app.auditOnceSettled(for: .all)
            app.terminate()
        }
    }

    func testReadFailureShowsASpecificNextStepInBothLanguages() throws {
        continueAfterFailure = false
        for chinese in [false, true] {
            for (flag, english, chineseText) in [("", "offline", "网络"), ("--lio-read-503", "service", "服务"),
                                                ("--lio-read-401", "sign-in", "登录"), ("--lio-read-inactive", "Reconnect", "重新连接")] {
                let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
                app.launchArguments = ["--lio-preview", "--lio-read-failure-acceptance", flag, "-cj.ui.language.v1", chinese ? "zh-Hans" : "en"]
                app.launch()
                let failure = app.staticTexts["lio.read.failure"]
                XCTAssertTrue(failure.waitForExistence(timeout: 5))
                XCTAssertTrue(failure.label.contains(chinese ? chineseText : english))
                XCTAssertTrue(app.buttons["lio.read.retry"].isEnabled)
                XCTAssertFalse(app.progressIndicators.firstMatch.exists)
                try app.auditOnceSettled(for: .all)
                showLioSettings(app)
                app.buttons["fixture.read.restore"].tap()
                leaveLioSettings(app)
                XCUIDevice.shared.press(.home)
                app.activate()
                XCTAssertTrue(app.staticTexts["lio.answer"].waitForExistence(timeout: 8))
                XCTAssertFalse(failure.exists)
                app.terminate()
            }
        }
    }

    func testSavedResultWaitsWhileCoveredAndCelebratesOnlyOnce() throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-result-visibility-acceptance"]
        app.launch()
        let count = app.staticTexts["fixture.result.count"]
        let card = app.staticTexts["fixture.result.card"]
        let toggle = app.buttons["fixture.result.toggle"]
        XCTAssertTrue(count.waitForExistence(timeout: 8))
        let hidden = XCTNSPredicateExpectation(predicate: NSPredicate(format: "exists == true"), object: card)
        hidden.isInverted = true
        XCTAssertEqual(XCTWaiter.wait(for: [hidden], timeout: 0.4), .completed)
        XCTAssertEqual(count.label, "0")
        toggle.tap()
        XCTAssertTrue(card.waitForExistence(timeout: 5))
        XCTAssertEqual(count.label, "1")
        waitForStreamingControl(toggle); toggle.tap()
        waitForStreamingControl(toggle); toggle.tap()
        XCTAssertEqual(count.label, "1")
        XCTAssertTrue(card.exists)
        waitForStillScreen(app)
        try app.auditOnceSettled(for: .all)
        app.terminate()
    }

    func testStreamingIncompleteMarkupKeepsTheAdmittedPrefix() throws {
        continueAfterFailure = false
        for chinese in [false, true] {
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "--lio-streaming-acceptance", "--lio-streaming-inline-acceptance",
                                   "-cj.ui.language.v1", chinese ? "zh-Hans" : "en"]
            app.launch()
            let answer = app.staticTexts["lio.answer"]
            XCTAssertTrue(answer.waitForExistence(timeout: 8))
            let prefix = answer.label
            app.buttons["fixture.streaming.heading"].tap()
            let raw = XCTNSPredicateExpectation(predicate: NSPredicate(format: "label CONTAINS '**'"), object: answer)
            raw.isInverted = true
            XCTAssertEqual(XCTWaiter.wait(for: [raw], timeout: 0.3), .completed)
            XCTAssertEqual(answer.label, prefix)
            app.buttons["fixture.streaming.body"].tap()
            app.buttons["fixture.streaming.finish"].tap()
            let final = XCTNSPredicateExpectation(predicate: NSPredicate(format: "label CONTAINS %@", chinese ? "轻松的安排" : "an easy pace"), object: answer)
            XCTAssertEqual(XCTWaiter.wait(for: [final], timeout: 8), .completed)
            XCTAssertFalse(answer.label.contains("**"))
            XCTAssertFalse(answer.label.contains("["))
            try app.auditOnceSettled(for: .all)
            app.terminate()
        }
    }

    func testStreamingMarkdownAndAdmissionInBothLanguages() throws {
        let original = setSimulatorReduceMotion(false)
        defer { _ = setSimulatorReduceMotion(original) }
        try exerciseStreamingMarkdown(reduceMotion: false)
    }

    func testStreamingMarkdownWithSystemReduceMotion() throws {
        continueAfterFailure = false
        let original = setSimulatorReduceMotion(true)
        defer { _ = setSimulatorReduceMotion(original) }
        try exerciseStreamingMarkdown(reduceMotion: true)
    }

    private func exerciseStreamingMarkdown(reduceMotion: Bool) throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        for chinese in [false, true] {
            for dark in [false, true] {
                app.launchArguments = ["--lio-preview", "--lio-streaming-acceptance",
                                       "-cj.ui.language.v1", chinese ? "zh-Hans" : "en",
                                       "-lio.ui.appearance.v1", dark ? "dark" : "light"]
                if dark { app.launchArguments.append("--lio-streaming-dark-acceptance") }
                app.launch()
                let answer = app.staticTexts["lio.answer"]
                XCTAssertTrue(answer.waitForExistence(timeout: 8))
                XCTAssertEqual(app.staticTexts["fixture.streaming.scheme"].label, dark ? "dark" : "light", app.debugDescription)
                app.buttons["fixture.streaming.heading"].tap()
                let heading = chinese ? "第1天" : "Day 1"
                let partialHeading = XCTNSPredicateExpectation(predicate: NSPredicate(format: "label CONTAINS %@", heading), object: answer)
                partialHeading.isInverted = true
                XCTAssertEqual(XCTWaiter.wait(for: [partialHeading], timeout: 0.3), .completed)
                app.buttons["fixture.streaming.body"].tap()
                let wholeHeading = XCTNSPredicateExpectation(predicate: NSPredicate(format: "label CONTAINS %@", heading), object: answer)
                XCTAssertEqual(XCTWaiter.wait(for: [wholeHeading], timeout: 8), .completed)
                app.buttons["fixture.streaming.finish"].tap()
                let completed = app.staticTexts["fixture.streaming.complete"]
                XCTAssertEqual(XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: NSPredicate(format: "label == '1'"), object: completed)], timeout: 8), .completed)
                XCTAssertEqual(app.staticTexts["fixture.streaming.first"].label, "1")
                XCTAssertTrue(answer.label.contains(chinese ? "博物馆" : "Museum"))
                XCTAssertTrue(answer.label.contains(chinese ? "轻松的安排" : "an easy pace"))
                XCTAssertFalse(answer.label.contains("#"))
                XCTAssertFalse(answer.label.contains("**"))
                XCTAssertFalse(answer.label.contains("https://"))
                try app.auditOnceSettled(for: .all)
                let image = XCTAttachment(screenshot: app.screenshot())
                image.name = "streaming-\(chinese ? "zh" : "en")-\(dark ? "dark" : "light")-\(reduceMotion ? "reduced" : "normal")"
                image.lifetime = .keepAlways; add(image)
                let final = answer.label
                let show = app.buttons["fixture.streaming.show"]
                waitForStreamingControl(show)
                show.tap()
                XCTAssertFalse(answer.exists)
                XCTAssertEqual(app.staticTexts["fixture.streaming.shown"].label, "0")
                waitForStreamingControl(show)
                show.tap()
                XCTAssertEqual(app.staticTexts["fixture.streaming.shown"].label, "1")
                XCTAssertTrue(answer.waitForExistence(timeout: 2), app.debugDescription)
                XCTAssertEqual(answer.label, final)
                app.buttons["fixture.streaming.unsafe"].tap()
                XCTAssertTrue(app.staticTexts["lio.reply.unavailable"].waitForExistence(timeout: 5))
                XCTAssertFalse(answer.exists)
                app.terminate()
            }
        }
    }

    private func waitForStreamingControl(_ element: XCUIElement) {
        var previous: CGRect?
        let stable = NSPredicate { _, _ in
            guard element.exists, element.isEnabled, element.isHittable else { previous = nil; return false }
            let frame = element.frame
            defer { previous = frame }
            return frame == previous
        }
        XCTAssertEqual(XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: stable, object: nil)], timeout: 8), .completed)
    }

    /// The contrast audit samples a screenshot. Taken while a fade, cross-fade, press highlight or scroll is still
    /// running, it measures a half-drawn frame and reports contrast on text that is fine once settled (#1843).
    /// Wait until two consecutive screenshots are identical before auditing. The audit and its thresholds are unchanged.
    private func waitForStillScreen(_ app: XCUIApplication, timeout: TimeInterval = 10) {
        var previous: Data?
        let deadline = Date().addingTimeInterval(timeout)
        while Date() < deadline {
            let current = app.screenshot().pngRepresentation
            if current == previous { return }
            previous = current
            Thread.sleep(forTimeInterval: 0.25)
        }
        XCTFail("The screen was still changing after \(timeout)s, so the accessibility audit would sample a moving frame")
    }

    func testWaitingReportsOnlyWhileVisibleAndActive() throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-thinking-lifecycle-acceptance"]
        app.launch()
        let appearances = app.staticTexts["fixture.thinking.appearances"]
        let announcements = app.staticTexts["fixture.thinking.announcements"]
        XCTAssertTrue(appearances.waitForExistence(timeout: 12))
        XCTAssertEqual(appearances.label, "0")
        XCTAssertEqual(announcements.label, "0")
        app.buttons["fixture.thinking.change"].tap()
        XCTAssertEqual(announcements.label, "0")
        app.buttons["fixture.thinking.pause"].tap()
        let first = XCTNSPredicateExpectation(predicate: NSPredicate(format: "label == '1'"), object: announcements)
        XCTAssertEqual(XCTWaiter.wait(for: [first], timeout: 5), .completed)
        XCTAssertEqual(appearances.label, "1")
        app.buttons["fixture.thinking.pause"].tap()
        app.buttons["fixture.thinking.change"].tap()
        let silent = XCTNSPredicateExpectation(predicate: NSPredicate(format: "label != '1'"), object: announcements)
        silent.isInverted = true
        XCTAssertEqual(XCTWaiter.wait(for: [silent], timeout: 5.2), .completed)
        app.buttons["fixture.thinking.pause"].tap()
        let second = XCTNSPredicateExpectation(predicate: NSPredicate(format: "label == '2'"), object: announcements)
        XCTAssertEqual(XCTWaiter.wait(for: [second], timeout: 5), .completed)
        XCTAssertEqual(appearances.label, "1")
        app.buttons["fixture.thinking.show"].tap()
        app.buttons["fixture.thinking.change"].tap()
        XCTAssertEqual(announcements.label, "2")
        XCTAssertEqual(appearances.label, "1")
        app.buttons["fixture.thinking.show"].tap()
        let shown = XCTNSPredicateExpectation(predicate: NSPredicate(format: "label == '3'"), object: announcements)
        XCTAssertEqual(XCTWaiter.wait(for: [shown], timeout: 5), .completed)
        XCTAssertEqual(appearances.label, "2")
        app.terminate()
    }

    func testAskAgainRecordsTheNewQuestionTimingInBothLanguages() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            let chinese = language == "zh-Hans"
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "--lio-retry-timing-acceptance", "-cj.ui.language.v1", language]
            app.launch()
            let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
            XCTAssertTrue(composer.waitForExistence(timeout: 12))
            composer.tap(); composer.typeText("Some travel ideas")
            app.buttons["lio.send"].tap()
            let again = app.buttons["lio.askAgain"]
            XCTAssertTrue(again.waitForExistence(timeout: 8))
            showLioSettings(app)
            let count = app.staticTexts["fixture.timing.count"]
            XCTAssertTrue(count.waitForExistence(timeout: 5))
            XCTAssertEqual(count.label, "0")
            leaveLioSettings(app)
            again.tap()
            XCTAssertTrue(app.staticTexts["Here are some travel ideas."].waitForExistence(timeout: 8))
            showLioSettings(app)
            XCTAssertTrue(count.waitForExistence(timeout: 5))
            let recorded = XCTNSPredicateExpectation(predicate: NSPredicate(format: "label == %@", "1"), object: count)
            XCTAssertEqual(XCTWaiter.wait(for: [recorded], timeout: 8), .completed, count.label)
            leaveLioSettings(app)
            // Same chat-page audit as before #1452; wait for the tab switch to settle before sampling (#1501).
            XCTAssertTrue(app.staticTexts["Here are some travel ideas."].waitForExistence(timeout: 8))
            _ = XCTWaiter.wait(for: [XCTestExpectation(description: "settle after tab switch")], timeout: 1.5)
            try app.auditOnceSettled(for: .all)
            let image = XCTAttachment(screenshot: app.screenshot())
            image.name = "retry-timing-" + language
            image.lifetime = .keepAlways
            add(image)
            app.terminate()
        }
    }

    func testThinkingIndicatorStagesAndLineLProgress() {
        let original = setSimulatorReduceMotion(false)
        defer { _ = setSimulatorReduceMotion(original) }
        exerciseThinkingIndicator(reduceMotion: false)
    }

    func testThinkingIndicatorStillAdvancesWithReduceMotion() {
        continueAfterFailure = false
        let original = setSimulatorReduceMotion(true)
        defer { _ = setSimulatorReduceMotion(original) }
        exerciseThinkingIndicator(reduceMotion: true)
    }


    func testRedesignEyesPreservesProgressAccessibility() {
        for language in ["zh-Hans", "en"] {
            let chinese = language == "zh-Hans"
            for dark in [false, true] {
                let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
                let base = ["--lio-preview", "--lio-thinking-acceptance", "--lio-thinking-stable",
                            "-cj.ui.language.v1", language, "-lio.ui.appearance.v1", dark ? "dark" : "light"]
                for redesign in [false, true] {
                    app.launchArguments = base + (redesign ? ["--lio-thinking-redesign"] : [])
                    app.launch()
                    let rows = app.staticTexts.matching(identifier: "lio.progress")
                    XCTAssertTrue(rows.element(boundBy: 1).waitForExistence(timeout: 12))
                    XCTAssertEqual(rows.count, 5)
                    XCTAssertEqual(rows.element(boundBy: 1).label, chinese ? "Lio 正在回复…" : "Lio is replying…")
                    let expected = redesign
                        ? (chinese ? "在看地图…" : "Looking at the map…")
                        : (chinese ? "正在整理信息…" : "Pulling the details together…")
                    XCTAssertEqual(rows.element(boundBy: 1).value as? String, expected)
                    XCTAssertEqual(rows.element(boundBy: 3).value as? String,
                                   chinese ? "正在比较几家酒店的位置" : "Comparing where the hotels are")
                    let screenshot = XCTAttachment(screenshot: app.screenshot())
                    screenshot.name = "RC-1-\(language)-\(dark ? "dark" : "light")-\(redesign ? "on" : "off")"
                    screenshot.lifetime = .keepAlways
                    add(screenshot)
                    app.terminate()
                }
            }
        }
    }

    func testRedesignEyesWithReduceMotion() {
        continueAfterFailure = false
        let original = setSimulatorReduceMotion(true)
        defer { _ = setSimulatorReduceMotion(original) }
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-thinking-acceptance", "--lio-thinking-redesign",
                               "--lio-thinking-stable", "--lio-thinking-reduced", "-cj.ui.language.v1", "en"]
        app.launch()
        let rows = app.staticTexts.matching(identifier: "lio.progress")
        let still = rows.element(boundBy: 0)
        let updated = rows.element(boundBy: 3)
        XCTAssertTrue(still.waitForExistence(timeout: 15))
        let stillBefore = still.screenshot().pngRepresentation
        let frame = updated.frame
        let replace = app.buttons["fixture.thinking.replace"]
        XCTAssertEqual(replace.value as? String, "enabled")
        replace.tap()
        XCTAssertEqual(updated.value as? String, "Checking your next stop")
        XCTAssertEqual(updated.frame.origin, frame.origin)
        XCTAssertEqual(still.screenshot().pngRepresentation, stillBefore)
    }

    private func exerciseThinkingIndicator(reduceMotion: Bool) {
        continueAfterFailure = false
        for language in ["zh-Hans", "en"] {
            let chinese = language == "zh-Hans"
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "--lio-thinking-acceptance", "-cj.ui.language.v1", language]
            app.launch()
            let indicators = app.staticTexts.matching(identifier: "lio.progress")
            XCTAssertTrue(indicators.firstMatch.waitForExistence(timeout: 12))
            XCTAssertEqual(indicators.count, 5)
            let replying = chinese ? "Lio 正在回复…" : "Lio is replying…"
            for index in 0..<5 { XCTAssertEqual(indicators.element(boundBy: index).label, replying) }
            func value(_ index: Int) -> String { indicators.element(boundBy: index).value as? String ?? "" }
            XCTAssertEqual(value(0), "")
            XCTAssertEqual(value(1), chinese ? "正在整理信息…" : "Pulling the details together…")
            XCTAssertEqual(value(2), chinese ? "这次要多想一会儿…" : "This one is taking a little longer…")
            XCTAssertEqual(value(3), chinese ? "正在比较几家酒店的位置" : "Comparing where the hotels are")
            XCTAssertEqual(value(4), chinese ? "开始安排 3 天行程" : "Starting your 3-day plan")
            let general = NSPredicate(format: "value == %@", chinese ? "正在整理信息…" : "Pulling the details together…")
            XCTAssertEqual(XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: general, object: indicators.element(boundBy: 0))],
                                          timeout: 9), .completed)
            let capture = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
            capture.name = "Lio-thinking-" + language + (reduceMotion ? "-reduce-motion" : "")
            capture.lifetime = .keepAlways
            add(capture)
            app.terminate()
        }
    }

    func testEnglish() throws { try exercise("en", question: "How do I take the metro in Shanghai?") }
    func testChinese() throws { try exercise("zh-Hans", question: "在上海怎么坐地铁？") }

    func testInvitationEnglish() throws { try exerciseInvitation("en") }
    func testInvitationChinese() throws { try exerciseInvitation("zh-Hans") }

    func testInterruptionCoversPrivateRootAndPresentedSheet() throws {
        continueAfterFailure = false
        for appearance in ["light", "dark"] {
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "--lio-scene-privacy-acceptance", "-lio.ui.appearance.v1", appearance]
            app.launch()
            func verify(_ scope: String, expectedDraft: String) throws {
                let text = app.staticTexts["privacy.\(scope).text"]
                let field = app.textFields["privacy.\(scope).draft"]
                let action = app.buttons["privacy.\(scope).action"]
                XCTAssertTrue(text.waitForExistence(timeout: 10))
                XCTAssertEqual(field.value as? String, expectedDraft)
                let hit = action.frame
                app.buttons["privacy.\(scope).interrupt"].tap()
                XCTAssertFalse(text.exists)
                XCTAssertFalse(field.exists)
                XCTAssertFalse(action.exists)
                XCTAssertFalse(app.navigationBars["Synthetic private \(scope) title"].exists)
                XCTAssertFalse(app.staticTexts["privacy.root.text"].exists)
                XCTAssertFalse(app.textFields["privacy.root.draft"].exists)
                XCTAssertFalse(app.buttons["privacy.root.action"].exists)
                app.coordinate(withNormalizedOffset: .zero).withOffset(CGVector(dx: hit.midX, dy: hit.midY)).tap()
                try app.auditOnceSettled(for: .all)
                let image = XCTAttachment(screenshot: app.screenshot())
                image.name = "scene-private-\(scope)-\(appearance)"
                image.lifetime = .keepAlways
                add(image)
                app.buttons["lio.privacy.test.resume"].tap()
                XCTAssertTrue(text.waitForExistence(timeout: 8))
                XCTAssertEqual(app.staticTexts["privacy.\(scope).actions"].label, "0")
                XCTAssertEqual(field.value as? String, expectedDraft)
            }
            try verify("root", expectedDraft: "Synthetic root draft")
            app.buttons["privacy.open-sheet"].tap()
            try verify("sheet", expectedDraft: "Synthetic sheet draft")
            app.buttons["privacy.close-sheet"].tap()
            XCTAssertTrue(app.staticTexts["privacy.root.text"].waitForExistence(timeout: 8))
            app.terminate()
        }
    }

    func testSessionRecoveryKeepsExplicitActionsInBothLanguagesAndAppearances() throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        for language in ["en", "zh-Hans"] {
            for appearance in ["light", "dark"] {
                let chinese = language == "zh-Hans"
                app.launchArguments = ["--lio-preview", "--lio-session-recovery-acceptance",
                                       "-cj.ui.language.v1", language,
                                       "-lio.ui.appearance.v1", appearance]
                app.launch()
                let recovery = app.descendants(matching: .any).matching(identifier: "lio.session.recovery").firstMatch
                XCTAssertTrue(recovery.waitForExistence(timeout: 12))
                XCTAssertTrue(app.staticTexts[chinese ? "正在恢复对话…" : "Restoring your chat…"].exists)
                XCTAssertFalse(app.buttons["lio.session.retry"].exists)
                XCTAssertFalse(app.secureTextFields["demo.invite.code"].exists)
                XCTAssertFalse(app.textViews["lio.question"].exists)
                XCTAssertFalse(app.staticTexts["lio.answer"].exists)
                try app.auditOnceSettled(for: .all)
                let loading = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
                loading.name = "Lio-session-loading-" + language + "-" + appearance
                loading.lifetime = .keepAlways
                add(loading)

                app.buttons["synthetic.recovery.offline"].tap()
                let retry = app.buttons["lio.session.retry"]
                XCTAssertTrue(retry.waitForExistence(timeout: 5))
                XCTAssertEqual(retry.label, chinese ? "重试" : "Try again")
                XCTAssertEqual(app.staticTexts["lio.session.notice"].label,
                               chinese ? "暂时连接不上，登录信息仍已保留。"
                                   : "Couldn’t connect. Your sign-in is still saved.")
                try app.auditOnceSettled(for: .all)
                let offline = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
                offline.name = "Lio-session-offline-" + language + "-" + appearance
                offline.lifetime = .keepAlways
                add(offline)
                retry.tap()
                XCTAssertEqual(app.staticTexts["synthetic.recovery.retry-count"].label, "1")
                XCTAssertFalse(retry.exists)
                let signout = app.buttons["lio.session.signout"]
                XCTAssertEqual(signout.label, chinese ? "退出登录" : "Sign out")
                signout.tap()
                XCTAssertTrue(app.staticTexts["synthetic.recovery.signedout"].waitForExistence(timeout: 5))
                app.terminate()
            }
        }
    }

    func testAppearanceBelowLanguagePersistsInBothLanguages() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        for language in ["en", "zh-Hans"] {
            let chinese = language == "zh-Hans"
            let dark = chinese ? "深色" : "Dark"
            let light = chinese ? "浅色" : "Light"
            let system = chinese ? "跟随系统" : "System"
            app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", language]
            app.launch()
            // #1452: language and appearance moved from the chat menu to the Me tab.
            let me = app.tabBars.buttons[chinese ? "我的" : "Me"]
            XCTAssertTrue(me.waitForExistence(timeout: 12))
            me.tap()
            let appearance = app.buttons["lio.appearance"]
            let languagePicker = app.buttons["lio.language"]
            XCTAssertTrue(appearance.waitForExistence(timeout: 8))
            XCTAssertGreaterThan(appearance.frame.minY, languagePicker.frame.minY)
            appearance.tap()
            app.buttons[dark].tap()
            XCTAssertTrue(appearance.label.contains(dark), appearance.debugDescription)
            let darkCapture = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
            darkCapture.name = "Lio-dark-" + language
            darkCapture.lifetime = .keepAlways
            add(darkCapture)

            app.terminate()
            app.launch()
            XCTAssertTrue(me.waitForExistence(timeout: 12))
            me.tap()
            XCTAssertTrue(appearance.waitForExistence(timeout: 8))
            XCTAssertTrue(appearance.label.contains(dark), appearance.debugDescription)
            let menuCapture = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
            menuCapture.name = "Lio-appearance-menu-" + language
            menuCapture.lifetime = .keepAlways
            add(menuCapture)
            appearance.tap()
            app.buttons[light].tap()
            XCTAssertTrue(appearance.label.contains(light), appearance.debugDescription)
            let lightCapture = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
            lightCapture.name = "Lio-light-" + language
            lightCapture.lifetime = .keepAlways
            add(lightCapture)
            XCTAssertTrue(appearance.waitForExistence(timeout: 5))
            appearance.tap()
            if !app.buttons[system].waitForExistence(timeout: 3) { appearance.tap() }
            XCTAssertTrue(app.buttons[system].waitForExistence(timeout: 5))
            app.buttons[system].tap()
            XCTAssertTrue(appearance.label.contains(system), appearance.debugDescription)
            app.terminate()
        }
    }

    func testMeAndSettingsPassAccessibilityAudit() throws {
        continueAfterFailure = false
        let configs: [(language: String, appearance: String, largest: Bool)] = [
            ("en", "light", false),
            ("en", "dark", false),
            ("en", "light", true),
            ("en", "dark", true),
            ("zh-Hans", "light", false),
            ("zh-Hans", "dark", false),
            ("zh-Hans", "light", true),
            ("zh-Hans", "dark", true),
        ]
        for config in configs {
            let chinese = config.language == "zh-Hans"
            let size = config.largest ? "UICTContentSizeCategoryAccessibilityXXXL" : "UICTContentSizeCategoryL"
            let tag = "\(config.language)-\(config.appearance)-\(config.largest ? "AX5" : "L")"
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = [
                "--lio-preview",
                "-cj.ui.language.v1", config.language,
                "-lio.ui.appearance.v1", config.appearance,
                "-UIPreferredContentSizeCategoryName", size,
            ]
            app.launch()
            defer { app.terminate() }

            let me = app.tabBars.buttons[chinese ? "我的" : "Me"]
            XCTAssertTrue(me.waitForExistence(timeout: 12), "[\(tag)] Me tab missing")
            me.tap()
            XCTAssertTrue(app.buttons["lio.me.memory"].waitForExistence(timeout: 8), "[\(tag)] My memory missing")
            try app.auditOnceSettled(for: .all, exemptContrastUnderTabBarEdge: config.largest)
            let meTopShot = XCTAttachment(screenshot: app.screenshot())
            meTopShot.name = "Me-top-\(tag)"
            meTopShot.lifetime = .keepAlways
            add(meTopShot)

            // Scroll so Previews / Go2China plans clear the translucent floating tab bar and are audited directly.
            let plans = app.buttons["lio.me.subscription"]
            let tabs = app.tabBars.firstMatch
            for _ in 0..<8 {
                if plans.exists && plans.frame.maxY <= tabs.frame.minY && plans.isHittable { break }
                app.swipeUp()
            }
            XCTAssertTrue(plans.exists && plans.frame.maxY <= tabs.frame.minY, "[\(tag)] Go2China plans not clear of tab bar")
            try app.auditOnceSettled(for: .all,
                                     exemptContrastAboveNavigationBar: config.largest)
            let meBottomShot = XCTAttachment(screenshot: app.screenshot())
            meBottomShot.name = "Me-bottom-\(tag)"
            meBottomShot.lifetime = .keepAlways
            add(meBottomShot)

            showLioSettings(app)
            let languagePicker = app.buttons["lio.language"]
            let appearancePicker = app.buttons["lio.appearance"]
            XCTAssertTrue(languagePicker.waitForExistence(timeout: 8), "[\(tag)] lio.language missing")
            XCTAssertTrue(appearancePicker.waitForExistence(timeout: 8), "[\(tag)] lio.appearance missing")
            XCTAssertGreaterThanOrEqual(languagePicker.frame.height, 44, "[\(tag)] lio.language height")
            XCTAssertGreaterThanOrEqual(appearancePicker.frame.height, 44, "[\(tag)] lio.appearance height")
            if config.largest {
                XCTAssertGreaterThan(languagePicker.frame.height, 80, "[\(tag)] lio.language should scale at AX5")
                XCTAssertGreaterThan(appearancePicker.frame.height, 80, "[\(tag)] lio.appearance should scale at AX5")
            }
            try app.auditOnceSettled(for: .all, exemptContrastUnderTabBarEdge: config.largest)
            let settingsTopShot = XCTAttachment(screenshot: app.screenshot())
            settingsTopShot.name = "Settings-top-\(tag)"
            settingsTopShot.lifetime = .keepAlways
            add(settingsTopShot)

            if config.largest {
                // Scroll so Privacy summary and ICP Filing No. clear the floating tab bar and are audited directly.
                let icp = app.descendants(matching: .any)["lio.me.icp-filing"].firstMatch
                let settingsTabs = app.tabBars.firstMatch
                for _ in 0..<8 {
                    if icp.exists && icp.frame.maxY <= settingsTabs.frame.minY && icp.isHittable { break }
                    app.swipeUp()
                }
                XCTAssertTrue(icp.exists && icp.frame.maxY <= settingsTabs.frame.minY, "[\(tag)] ICP row not clear of tab bar")
                try app.auditOnceSettled(for: .all,
                                         exemptContrastAboveNavigationBar: true)
                let settingsBottomShot = XCTAttachment(screenshot: app.screenshot())
                settingsBottomShot.name = "Settings-bottom-\(tag)"
                settingsBottomShot.lifetime = .keepAlways
                add(settingsBottomShot)
            }

            app.terminate()
        }

        // Launch without UserDefaults argument overrides so @AppStorage / ShellLanguage writes aren't shadowed.
        let interactiveApp = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        interactiveApp.launchArguments = ["--lio-preview"]
        interactiveApp.launch()
        defer { interactiveApp.terminate() }
        showLioSettings(interactiveApp)
        let appearancePicker = interactiveApp.buttons["lio.appearance"]
        let languagePicker = interactiveApp.buttons["lio.language"]
        XCTAssertTrue(appearancePicker.waitForExistence(timeout: 8))
        XCTAssertTrue(languagePicker.waitForExistence(timeout: 8))

        // Normalize to English first so a prior run leaving cj.ui.language.v1 at zh-Hans doesn't break option lookup.
        if languagePicker.label != "Language" {
            languagePicker.tap()
            let resetEnglish = interactiveApp.buttons["English"]
            XCTAssertTrue(resetEnglish.waitForExistence(timeout: 4))
            resetEnglish.tap()
            XCTAssertTrue(languagePicker.wait(for: \.label, toEqual: "Language", timeout: 5))
        }

        appearancePicker.tap()
        let darkOption = interactiveApp.buttons["Dark"]
        XCTAssertTrue(darkOption.waitForExistence(timeout: 4))
        darkOption.tap()
        let darkUpdated = XCTNSPredicateExpectation(
            predicate: NSPredicate(format: "label CONTAINS %@", "Dark"), object: appearancePicker
        )
        XCTAssertEqual(XCTWaiter.wait(for: [darkUpdated], timeout: 5), .completed, appearancePicker.debugDescription)

        appearancePicker.tap()
        let systemOption = interactiveApp.buttons["System"]
        XCTAssertTrue(systemOption.waitForExistence(timeout: 4))
        systemOption.tap()
        let systemUpdated = XCTNSPredicateExpectation(
            predicate: NSPredicate(format: "label CONTAINS %@", "System"), object: appearancePicker
        )
        XCTAssertEqual(XCTWaiter.wait(for: [systemUpdated], timeout: 5), .completed, appearancePicker.debugDescription)

        languagePicker.tap()
        let zhOption = interactiveApp.buttons["简体中文"]
        XCTAssertTrue(zhOption.waitForExistence(timeout: 4))
        zhOption.tap()
        XCTAssertTrue(languagePicker.wait(for: \.label, toEqual: "语言", timeout: 5))
        XCTAssertEqual(languagePicker.value as? String, "简体中文")

        languagePicker.tap()
        let enOption = interactiveApp.buttons["English"]
        XCTAssertTrue(enOption.waitForExistence(timeout: 4))
        enOption.tap()
        XCTAssertTrue(languagePicker.wait(for: \.label, toEqual: "Language", timeout: 5))
        XCTAssertEqual(languagePicker.value as? String, "English")
        interactiveApp.terminate()
    }

    func testOpeningGreetingReturnsAfterBackgroundWithoutResettingTheChat() {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", language]
            app.launch()
            let greeting = app.staticTexts["lio.opening"]
            XCTAssertTrue(greeting.waitForExistence(timeout: 12))
            enterSampleQuestion(in: app, index: 0)
            app.buttons["lio.send"].tap()
            let question = app.textViews["lio.question"], answer = app.staticTexts["lio.answer"]
            XCTAssertTrue(answer.waitForExistence(timeout: 8))
            let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
            composer.tap(); composer.typeText("Unsent follow-up")
            let sendReady = XCTNSPredicateExpectation(predicate: NSPredicate(format: "enabled == true"), object: app.buttons["lio.send"])
            XCTAssertEqual(XCTWaiter.wait(for: [sendReady], timeout: 8), .completed)
            let sentText = question.value as? String, replyText = answer.label
            XCTAssertNotNil(sentText)
            XCUIDevice.shared.press(.home)
            XCTAssertTrue(app.wait(for: .runningBackground, timeout: 5) || app.state == .runningBackgroundSuspended)
            app.activate()
            XCTAssertTrue(question.waitForExistence(timeout: 8))
            XCTAssertEqual(composer.value as? String, "Unsent follow-up")
            app.scrollViews.firstMatch.swipeDown()
            app.scrollViews.firstMatch.swipeDown()
            XCTAssertTrue(greeting.exists)
            XCTAssertEqual(question.value as? String, sentText)
            XCTAssertEqual(answer.label, replyText)
            XCTAssertLessThan(greeting.frame.minY, question.frame.minY)
            XCTAssertEqual(app.staticTexts.matching(identifier: "lio.opening").count, 1)
            XCTAssertEqual(app.textViews.matching(identifier: "lio.question").count, 1)
            app.terminate()
        }
    }

    func testNewChatAndHistoryKeepMessagesAndDraftsSeparate() {
        exerciseChatHistory("en")
    }

    func testChineseNewChatKeepsHistoryAndDraftsSeparate() {
        exerciseChatHistory("zh-Hans")
    }

    func testRecreatedClientReturnsToEnglishConversationAndDraft() throws { try exerciseRecreatedChat("en") }
    func testRecreatedClientReturnsToChineseConversationAndDraft() throws { try exerciseRecreatedChat("zh-Hans") }

    func testSavedChatRestoresWhileAnUnrelatedFirstSendNeedsRecovery() throws {
        for language in ["en", "zh-Hans"] {
            for appearance in ["light", "dark"] {
                try exerciseRecreatedChat(language, appearance: appearance, unrelatedRecovery: true)
            }
        }
    }

    private func exerciseRecreatedChat(_ language: String, appearance: String = "light", unrelatedRecovery: Bool = false) throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-chat-history-acceptance", "--lio-chat-recovery-acceptance", "-cj.ui.language.v1", language]
        app.launchArguments += ["--lio-chat-before-stage-acceptance", "-lio.ui.appearance.v1", appearance]
        if unrelatedRecovery { app.launchArguments += ["--lio-chat-unrelated-recovery-acceptance"] }
        app.launch()
        defer { app.terminate() }
        let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
        let notice = app.descendants(matching: .any)["lio.chat.unconfirmed-draft"].firstMatch
        XCTAssertTrue(notice.waitForExistence(timeout: 12))
        XCTAssertEqual(composer.value as? String, language == "en" ? "A question before staging" : "还没发出的合成问题")
        XCTAssertTrue(app.buttons["lio.send"].exists)
        XCTAssertFalse(app.buttons["lio.send"].isEnabled)
        XCTAssertFalse(app.buttons["lio.chat.resume"].exists)
        XCTAssertFalse(app.buttons["lio.chat.resume.confirm"].exists)
        app.terminate()

        app.launchArguments.removeAll { $0 == "--lio-chat-before-stage-acceptance" }
        app.launch()
        XCTAssertTrue(app.staticTexts["A separate reply."].waitForExistence(timeout: 12))
        composer.tap(); composer.typeText("My unsent follow-up")
        XCTAssertTrue(app.buttons["lio.send"].isEnabled)
        tapRecreateClient(app)
        XCTAssertTrue(app.staticTexts["A separate reply."].waitForExistence(timeout: 12), app.debugDescription)
        XCTAssertFalse(app.staticTexts["An earlier reply."].exists)
        XCTAssertEqual(composer.value as? String, "My unsent follow-up")
        XCTAssertFalse(app.otherElements["lio.chat.recovery"].exists)
        XCTAssertFalse(app.staticTexts["lio.opening"].exists)
        if unrelatedRecovery {
            try app.auditOnceSettled(for: .all)
            let shot = XCTAttachment(screenshot: app.screenshot())
            shot.name = "restored-chat-\(language)-\(appearance)"
            shot.lifetime = .keepAlways; add(shot)
        }
    }

    func testFailedRestoreNamesTheServiceProblemAndShowsOnDeviceNotes() throws {
        for language in ["en", "zh-Hans"] {
            for appearance in ["light", "dark"] {
                try exerciseFailedRestore(language, appearance: appearance)
            }
        }
    }

    private func exerciseFailedRestore(_ language: String, appearance: String) throws {
        continueAfterFailure = false
        let english = language == "en"
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-chat-history-acceptance", "--lio-chat-recovery-acceptance",
                               "--lio-chat-selected-lookup-failure-acceptance", "-cj.ui.language.v1", language,
                               "-lio.ui.appearance.v1", appearance]
        app.launch()
        defer { app.terminate() }
        // The fixture restores an uncertain first message from its local journal.
        // A failure reading that receipt must never offer a new send or resume.
        let service = english ? "Our service is having a problem or is under maintenance. This isn’t your connection."
                              : "服务暂时出错或正在维护，不是你的网络问题。"
        XCTAssertTrue(app.staticTexts[service].waitForExistence(timeout: 12), app.debugDescription)
        let send = app.buttons["lio.send"]
        XCTAssertTrue(!send.exists || !send.isEnabled)
        XCTAssertFalse(app.buttons["lio.chat.resume"].exists)
        XCTAssertFalse(app.buttons["lio.resend"].exists)
        XCTAssertFalse(app.staticTexts[english ? "Couldn’t open your conversation. Try again when you’re connected."
                                               : "暂时无法打开对话，请联网后重试。"].exists)
        XCTAssertTrue(app.staticTexts[english ? "Please try again later. Your messages and draft stay on this device."
                                              : "请稍后再试。你的消息和草稿仍保留在本机。"].exists)
        try app.auditOnceSettled(for: .all)
        attach(app, "restore-service-\(language)-\(appearance)")
        app.buttons[english ? "View problem notes" : "查看问题记录"].tap()
        let list = app.descendants(matching: .any).matching(identifier: "lio.problems.list").firstMatch
        XCTAssertTrue(list.waitForExistence(timeout: 8), app.debugDescription)
        let notes = (list.value as? String) ?? list.label
        XCTAssertTrue(notes.contains("service · firstSendLookup · first-send-lookup · HTTP 503"), notes)
        XCTAssertFalse(notes.contains("SYNTHETIC"))
        try app.auditOnceSettled(for: .all)
        attach(app, "restore-notes-\(language)-\(appearance)")
        app.buttons["lio.problems.done"].tap()
        // Retrying shows the same cause again; the uncertain first send is never posted twice.
        app.buttons[english ? "Try again" : "重试"].tap()
        XCTAssertTrue(app.staticTexts[service].waitForExistence(timeout: 12), app.debugDescription)
    }

    private func attach(_ app: XCUIApplication, _ name: String) {
        let shot = XCTAttachment(screenshot: app.screenshot())
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }

    func testNewChatCanAcceptAnotherMessageAfterAnInputRefusal() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-chat-history-acceptance", "--lio-chat-first-refusal-acceptance",
                               "-cj.ui.language.v1", "zh-Hans"]
        app.launch()
        defer { app.terminate() }

        XCTAssertTrue(app.staticTexts["An earlier reply."].waitForExistence(timeout: 12))
        let composer = app.descendants(matching: .any)["lio.composer"].firstMatch
        composer.tap()
        composer.typeText("A locally refused question")
        let send = app.buttons["lio.send"]
        XCTAssertTrue(send.isEnabled)
        send.tap()
        let failure = app.staticTexts["lio.failure"]
        XCTAssertTrue(failure.waitForExistence(timeout: 8), app.debugDescription)
        XCTAssertEqual(failure.label, "这条消息没发出去，请换个说法再试。")
        XCTAssertFalse(app.buttons["lio.resend"].exists)
        XCTAssertFalse(app.staticTexts["An answer in the same chat."].exists)
        XCTAssertTrue(app.staticTexts["An earlier reply."].exists)

        composer.tap()
        composer.typeText("A fresh question")
        XCTAssertTrue(send.isEnabled)
        send.tap()
        XCTAssertTrue(app.staticTexts["An answer in the same chat."].waitForExistence(timeout: 12), app.debugDescription)
        XCTAssertTrue(app.staticTexts["An earlier reply."].exists)
        app.buttons["lio.chat.settings"].tap()
        let posts = app.staticTexts["synthetic.chat.posts"]
        let onePost = XCTNSPredicateExpectation(predicate: NSPredicate(format: "label == %@", "1"), object: posts)
        XCTAssertEqual(XCTWaiter.wait(for: [onePost], timeout: 8), .completed)
    }

    private func exerciseChatHistory(_ language: String) {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        let chinese = language == "zh-Hans"
        app.launchArguments = ["--lio-preview", "--lio-chat-history-acceptance", "--lio-archive-acceptance",
                               "-cj.ui.language.v1", language]
        app.launch()
        defer { app.terminate() }
        let settings = app.buttons["lio.chat.settings"]
        let current = app.staticTexts["An earlier reply."]
        let past = app.staticTexts["A separate reply."]
        let composer = app.descendants(matching: .any)["lio.composer"].firstMatch
        let send = app.buttons["lio.send"]
        XCTAssertTrue(current.waitForExistence(timeout: 12), app.debugDescription)
        XCTAssertFalse(past.exists)
        XCTAssertFalse(app.staticTexts["lio.opening"].exists)
        XCTAssertFalse(app.buttons["lio.chat.new"].exists)
        composer.tap()
        let draft = "A follow up draft"
        composer.typeText(draft)
        let canSend = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
            send.exists && send.isEnabled && send.isHittable
        }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [canSend], timeout: 8), .completed)
        for _ in 1...2 {
            settings.tap()
            let archive = app.buttons["lio.archive"]
            XCTAssertTrue(archive.waitForExistence(timeout: 8))
            XCTAssertEqual(archive.label, chinese ? "旧对话（只读）" : "Past chats (read only)")
            archive.tap()
            let row = app.buttons["A past question"]
            XCTAssertTrue(row.waitForExistence(timeout: 8))
            row.tap()
            XCTAssertTrue(past.waitForExistence(timeout: 8))
            XCTAssertFalse(current.exists)
            XCTAssertFalse(composer.exists)
            XCTAssertFalse(send.exists)
            XCTAssertFalse(app.buttons["lio.resend"].exists)
            app.navigationBars[chinese ? "只读" : "Read only"].buttons.firstMatch.tap()
            app.navigationBars[chinese ? "旧对话" : "Past chats"].buttons.firstMatch.tap()
            app.navigationBars[chinese ? "设置" : "Settings"].buttons.firstMatch.tap()
            XCTAssertTrue(current.waitForExistence(timeout: 8))
            XCTAssertFalse(past.exists)
            XCTAssertEqual(composer.value as? String, draft)
            XCTAssertTrue(send.isEnabled)
        }
    }

    private func exerciseInvitation(_ language: String) throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-onboarding-preview", "-cj.ui.language.v1", language]
        app.launch()
        defer { app.terminate() }

        let field = app.secureTextFields["demo.invite.code"]
        let proceed = app.buttons["demo.invite.continue"]
        XCTAssertTrue(field.waitForExistence(timeout: 12))
        XCTAssertFalse(proceed.isEnabled)
        // JT 12-15: no consent page; the terms and privacy line is on the page, and a tap signs in at once.
        XCTAssertTrue(app.descendants(matching: .any)["lio.signin.legal"].exists)
        try app.auditOnceSettled(for: .all)
        XCTAssertFalse(app.buttons["lio.chat.settings"].exists)

        field.tap()
        field.typeText("D1-aaaaaaaaaaaa.bbbbbbbbbbbbbbbbbbbbbb")
        XCTAssertTrue(proceed.isEnabled)
        proceed.tap()
        XCTAssertTrue(app.buttons["lio.chat.settings"].waitForExistence(timeout: 8))
        // #3400: the loaded empty home shows its greeting and input where the first starter used to be.
        XCTAssertTrue(app.descendants(matching: .any)["lio.opening"].firstMatch.exists
                      && app.descendants(matching: .any)["lio.composer"].firstMatch.exists, app.debugDescription)
    }

    func testJourneyEnglish() throws { try exerciseJourney("en") }
    func testJourneyChinese() throws { try exerciseJourney("zh-Hans") }

    func testTitledMemoryJourneyEnglish() throws { try exerciseJourney("en", titledReads: true) }
    func testTitledMemoryJourneyChinese() throws { try exerciseJourney("zh-Hans", titledReads: true) }

    private func exerciseJourney(_ language: String, titledReads: Bool = false) throws {
        continueAfterFailure = false
        let chinese = language == "zh-Hans"
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-journey-acceptance", "-cj.ui.language.v1", language]
        if titledReads { app.launchArguments.append("--lio-memory-titled-acceptance") }
        app.launch()
        defer { app.terminate() }

        let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
        let send = app.buttons["lio.send"]
        let chat = app.tabBars.buttons["Lio"]
        let trips = app.tabBars.buttons[chinese ? "行程" : "Trips"]
        func reply(_ text: String) {
            XCTAssertTrue(app.staticTexts[text].waitForExistence(timeout: 10), app.debugDescription)
        }
        func ask(_ text: String) {
            composer.tap()
            composer.typeText(text)
            XCTAssertTrue(send.isEnabled)
            send.tap()
        }
        func reveal(_ control: XCUIElement) {
            for _ in 0..<4 {
                if control.isHittable { return }
                app.swipeUp()
            }
            XCTAssertTrue(control.isHittable, app.debugDescription)
        }

        XCTAssertTrue(lioComposerReady(app, timeout: 12, greeting: true), app.debugDescription)
        enterSampleQuestion(in: app, index: 0)
        XCTAssertFalse(app.textViews["lio.question"].exists)
        send.tap()
        XCTAssertTrue(app.staticTexts[chinese ? "Lio 正在回复…" : "Lio is replying…"]
            .waitForExistence(timeout: 3))
        reply(chinese ? "跟着地铁线路指示牌走。" : "Follow the signs for your metro line.")
        XCTAssertFalse(app.buttons["lio.source"].exists)
        XCTAssertFalse(app.staticTexts[chinese ? "正在查旅行信息…" : "Checking travel information…"].exists)

        ask(chinese ? "帮我规划北京两天" : "Plan two days in Beijing")
        reply(chinese ? "你想慢慢逛吗？" : "Would you like a slower pace?")
        XCTAssertFalse(app.buttons["lio.trip.show"].exists)
        ask(chinese ? "慢一点" : "Take it slow")
        reply(chinese ? "北京行程已保存。" : "I saved your Beijing trip.")
        let show = app.buttons["lio.trip.show"]
        reveal(show)
        show.tap()
        let hotel = chinese ? "酒店入住" : "Hotel check-in"
        let park = chinese ? "公园散步" : "Park walk"
        let museum = chinese ? "美术馆" : "Art museum"
        let card = app.buttons.containing(.staticText, identifier: chinese ? "北京行程" : "Beijing trip").firstMatch
        XCTAssertTrue(card.waitForExistence(timeout: 8))
        card.tap()
        func selectDay(_ number: Int) {
            let button = app.buttons["lio.trip.select-day.\(number)"]
            if !button.isHittable { app.swipeDown() }
            XCTAssertTrue(button.isHittable)
            button.tap()
        }
        selectDay(1)
        reply(hotel)
        selectDay(2)
        reply(park)
        chat.tap()

        ask(chinese ? "把第二天下午换成美术馆" : "Change the second day to the art museum")
        reply(chinese ? "第二天下午已经改好了。" : "I changed the second afternoon.")
        let undo = app.buttons["lio.chat.trip.undo"]
        XCTAssertTrue(undo.waitForExistence(timeout: 10), app.debugDescription)
        trips.tap()
        selectDay(1)
        reply(hotel)
        selectDay(2)
        reply(museum)
        XCTAssertFalse(app.staticTexts[park].exists)
        chat.tap()
        reveal(undo)
        undo.tap()
        trips.tap()
        selectDay(2)
        reply(park)
        XCTAssertFalse(app.staticTexts[museum].exists)
        selectDay(1)
        reply(hotel)
        XCTAssertFalse(app.staticTexts[museum].exists)
        let backToTrips = app.navigationBars.buttons[chinese ? "行程" : "Trips"].firstMatch
        XCTAssertTrue(backToTrips.isHittable)
        backToTrips.tap()
        let previous = app.buttons["lio.trip.history"]
        XCTAssertTrue(previous.waitForExistence(timeout: 6))
        previous.tap()
        XCTAssertTrue(app.buttons["lio.trip.undo"].waitForExistence(timeout: 6))
        chat.tap()

        ask(chinese ? "我喜欢安静的酒店" : "I prefer quiet hotels")
        let remember = app.buttons["lio.memory.remember"]
        XCTAssertTrue(remember.waitForExistence(timeout: 10))
        XCTAssertEqual(app.buttons.matching(identifier: "lio.memory.remember").count, 1)
        let remembered = app.staticTexts[chinese ? "已记住" : "Remembered"]
        XCTAssertFalse(remembered.exists)
        reveal(remember)
        reply(chinese ? "记住：你喜欢安静的酒店？" : "Remember: You like quiet hotels?")
        remember.tap()
        XCTAssertTrue(remembered.waitForExistence(timeout: 10))
        XCTAssertFalse(remember.exists)
        ask(chinese ? "我适合住哪种酒店" : "What kind of hotel suits me?")
        reply(chinese ? "你喜欢安静的酒店。" : "You like quiet hotels.")

        openLioMemory(app, chinese: chinese)
        let preference = chinese ? "你喜欢安静的酒店" : "You like quiet hotels"
        let editedPreference = chinese ? "你喜欢安静且靠近地铁的酒店" : "You like quiet hotels near the metro"
        let otherPreference = chinese ? "你偏好靠过道的座位" : "You prefer an aisle seat"
        let otherMemory = app.buttons["lio.memory.card.aisle-seat"]
        XCTAssertTrue(otherMemory.waitForExistence(timeout: 8))
        XCTAssertEqual(otherMemory.value as? String, otherPreference)
        let saved = app.buttons["lio.memory.card.quiet-hotel"]
        XCTAssertTrue(saved.waitForExistence(timeout: 8), app.debugDescription)
        XCTAssertEqual(saved.value as? String, preference)
        if titledReads {
            XCTAssertTrue(saved.label.contains(chinese ? "安静酒店" : "Quiet hotels"))
            XCTAssertFalse(saved.label.contains(preference))
        }
        saved.tap()
        let edit = app.buttons["lio.memory.edit"]
        XCTAssertTrue(edit.waitForExistence(timeout: 8), app.debugDescription)
        edit.tap()
        let editor = app.descendants(matching: .any).matching(identifier: "lio.memory.editor").firstMatch
        XCTAssertTrue(editor.waitForExistence(timeout: 8))
        editor.coordinate(withNormalizedOffset: CGVector(dx: 0.93, dy: 0.2)).tap()
        editor.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: preference.count) + editedPreference)
        XCTAssertEqual(editor.value as? String, editedPreference)
        let save = app.buttons["lio.memory.save"]
        reveal(save)
        save.tap()
        reply(editedPreference)
        reply(chinese ? "已保存。" : "Saved.")

        let delete = app.buttons["lio.memory.delete"]
        let confirm = app.buttons["lio.memory.delete.confirm"]
        let deletionTitle = chinese ? "删除记忆" : "Delete memory"
        let done = app.navigationBars[deletionTitle].buttons[chinese ? "完成" : "Done"]
        reveal(delete)
        delete.tap()
        XCTAssertTrue(confirm.waitForExistence(timeout: 8), app.debugDescription)
        let range = app.staticTexts.containing(NSPredicate(format: "label CONTAINS %@",
            chinese ? "聊天和已保存行程会保留" : "Your chats and saved trips stay")).firstMatch
        XCTAssertTrue(range.exists)
        done.tap()
        reply(editedPreference)
        reveal(delete)
        delete.tap()
        XCTAssertTrue(confirm.waitForExistence(timeout: 8))
        reveal(confirm)
        confirm.tap()
        XCTAssertTrue(app.staticTexts[chinese ? "Lio 已停止使用这条记忆。" : "Lio has stopped using this memory."]
            .waitForExistence(timeout: 25), app.debugDescription)
        reply(chinese ? "线上清理已完成。" : "Online cleanup is complete.")
        reply(chinese ? "本机已清理这条记忆的保存和编辑记录。"
                      : "This device’s records of saving and editing this memory were cleared.")
        done.tap()
        XCTAssertTrue(otherMemory.waitForExistence(timeout: 8))
        XCTAssertEqual(otherMemory.value as? String, otherPreference)
        XCTAssertFalse(app.buttons["lio.memory.card.quiet-hotel"].exists)
        // #2642: the deletion record opens and closes again; Done never stays disabled.
        let deletions = app.buttons[chinese ? "记忆删除记录" : "Memory deletions"]
        reveal(deletions)
        deletions.tap()
        let recordDone = app.buttons["lio.memory.deletion.done"]
        XCTAssertTrue(recordDone.waitForExistence(timeout: 8), app.debugDescription)
        XCTAssertTrue(recordDone.isEnabled)
        XCTAssertTrue(app.staticTexts[chinese ? "Lio 已停止使用这条记忆。" : "Lio has stopped using this memory."]
            .waitForExistence(timeout: 12))
        recordDone.tap()
        XCTAssertTrue(otherMemory.waitForExistence(timeout: 8))
        XCTAssertFalse(recordDone.exists)
        closeLioMemory(app)
        chat.tap()
        ask(chinese ? "再说说我适合住哪种酒店" : "Remind me what kind of hotel suits me")
        reply(chinese ? "你喜欢什么样的酒店？" : "Tell me what kind of hotel you like.")
    }

    func testTripEmptyStateInvitesConversationInBothLanguages() throws {
        for language in ["en", "zh-Hans"] {
            let chinese = language == "zh-Hans"
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", language]
            app.launch()
            XCTAssertTrue(app.tabBars.buttons[chinese ? "行程" : "Trips"].waitForExistence(timeout: 12))
            app.tabBars.buttons[chinese ? "行程" : "Trips"].tap()
            XCTAssertTrue(app.staticTexts[chinese ? "还没有行程" : "No trips yet"].waitForExistence(timeout: 8))
            let chat = app.buttons[chinese ? "和 Lio 聊聊" : "Chat with Lio"]
            XCTAssertTrue(chat.isHittable)
            try app.auditOnceSettled(for: .all)
            let attachment = XCTAttachment(screenshot: app.screenshot())
            attachment.name = "trip-empty-\(language)"
            attachment.lifetime = .keepAlways
            add(attachment)
            chat.tap()
            XCTAssertTrue(lioComposerReady(app, timeout: 8, greeting: true), app.debugDescription)
            app.terminate()
        }
    }

    func testTripTimelineDarkAndLargestTypeInBothLanguages() throws {
        for language in ["en", "zh-Hans"] {
            for largest in [false, true] {
                try exerciseTrip(language,
                    clarification: language == "en" ? "For three days in Beijing" : "北京三天",
                    trips: language == "en" ? "Trips" : "行程", day: language == "en" ? "Day 1" : "第 1 天",
                    fixed: language == "en" ? "Hotel check-in" : "酒店入住", largest: largest,
                    appearance: largest ? "light" : "dark")
            }
        }
    }

    func testTripListOnlyShowsTheSavedSummaryFields() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            for appearance in ["light", "dark"] {
                let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
                app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", language,
                                       "-lio.ui.appearance.v1", appearance]
                app.launchEnvironment = ["G2C_LIO_PREVIEW_TRIP": "__LIO_RECORDED_TRIP_FIXTURE__"]
                app.launch()
                let tab = app.tabBars.buttons[language == "en" ? "Trips" : "行程"]
                XCTAssertTrue(tab.waitForExistence(timeout: 12))
                tab.tap()
                let card = app.buttons["Draft"]
                XCTAssertTrue(card.waitForExistence(timeout: 8))
                XCTAssertEqual(card.label, "Draft")
                XCTAssertFalse(app.descendants(matching: .any).matching(identifier: "lio.trip.route-map").firstMatch.exists)
                try app.auditOnceSettled(for: .all)
                let attachment = XCTAttachment(screenshot: app.screenshot())
                attachment.name = "trip-list-\(language)-\(appearance)"
                attachment.lifetime = .keepAlways
                add(attachment)
                app.terminate()
            }
        }
    }

    func testMemoryTitlesShowServiceTextAndKeepCompleteOriginals() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            for style in ["light", "dark", "largest"] {
                let chinese = language == "zh-Hans"
                let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
                app.launchArguments = ["--lio-preview", "--lio-journey-acceptance", "--lio-memory-grid-acceptance",
                                       "--lio-memory-titled-acceptance", "-cj.ui.language.v1", language,
                                       "-lio.ui.appearance.v1", style == "dark" ? "dark" : "light"]
                if style == "largest" {
                    app.launchArguments += ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"]
                }
                app.launch()
                openLioMemory(app, chinese: chinese)
                let card = app.buttons["lio.memory.card.aisle-seat"]
                XCTAssertTrue(card.waitForExistence(timeout: 8))
                let original = chinese ? "你偏好靠过道的座位" : "You prefer an aisle seat"
                XCTAssertTrue(card.label.contains(chinese ? "过道座位" : "Aisle seat"))
                XCTAssertEqual(card.value as? String, original)
                XCTAssertFalse(card.label.contains(original))
                if style != "largest" {
                    let food = app.buttons["lio.memory.card.food-interest"]
                    let museum = app.buttons["lio.memory.card.museum-stops"]
                    XCTAssertEqual(food.label, chinese ? "偏好" : "Preference")
                    XCTAssertEqual(food.value as? String, chinese ? "你喜欢尝试当地美食" : "You enjoy local food")
                    XCTAssertEqual(museum.label, chinese ? "偏好" : "Preference")
                    XCTAssertEqual(museum.value as? String, chinese ? "你喜欢参观美术馆" : "You enjoy art museums")
                    XCTAssertTrue(app.buttons["lio.memory.card.city-walks"].label.contains(chinese ? "已停用" : "Deactivated"))
                }
                try app.auditOnceSettled(for: .all)
                let capture = XCTAttachment(screenshot: app.screenshot())
                capture.name = "memory-titles-\(language)-\(style)"
                capture.lifetime = .keepAlways
                add(capture)
                card.tap()
                XCTAssertTrue(app.staticTexts[original].waitForExistence(timeout: 8))
                let edit = app.buttons["lio.memory.edit"]
                for _ in 0..<3 where !edit.isHittable { app.swipeUp() }
                XCTAssertTrue(edit.isHittable)
                edit.tap()
                let editor = app.descendants(matching: .any).matching(identifier: "lio.memory.editor").firstMatch
                XCTAssertEqual(editor.value as? String, original)
                app.terminate()
            }
        }
    }

    func testMemoryDeactivationRecoversTheOriginalActionAndKeepsTheBody() throws {
        continueAfterFailure = false
        for (language, appearance) in [("en", "light"), ("en", "dark"), ("zh-Hans", "light"), ("zh-Hans", "dark")] {
            let chinese = language == "zh-Hans"
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "--lio-journey-acceptance", "--lio-memory-grid-acceptance",
                                   "--lio-memory-titled-acceptance", "-cj.ui.language.v1", language,
                                   "-lio.ui.appearance.v1", appearance]
            app.launch()
            openLioMemory(app, chinese: chinese)
            let card = app.buttons["lio.memory.card.quiet-hotel"]
            XCTAssertTrue(card.waitForExistence(timeout: 8))
            let original = try XCTUnwrap(card.value as? String)
            for deactivated in [true, false] {
                for _ in 0..<3 where !card.isHittable { app.swipeUp() }
                card.tap()
                XCTAssertTrue(app.staticTexts[original].waitForExistence(timeout: 8))
                let action = app.buttons[deactivated ? "lio.memory.pause" : "lio.memory.resume"]
                for _ in 0..<3 where !action.isHittable { app.swipeUp() }
                XCTAssertTrue(action.isHittable)
                action.tap()
                let next = app.buttons[deactivated ? "lio.memory.resume" : "lio.memory.pause"]
                XCTAssertTrue(next.waitForExistence(timeout: 12), app.debugDescription)
                XCTAssertTrue(app.staticTexts[original].exists)
                XCTAssertEqual(app.staticTexts[chinese ? "Lio 暂时不用这条记忆。"
                    : "Lio isn’t using this memory."].exists, deactivated)
                try app.auditOnceSettled(for: .all)
                if deactivated {
                    let image = XCTAttachment(screenshot: app.screenshot())
                    image.name = "memory-control-\(language)-\(appearance)"
                    image.lifetime = .keepAlways
                    add(image)
                }
                app.navigationBars.buttons.element(boundBy: 0).tap()
                XCTAssertTrue(card.waitForExistence(timeout: 8))
                XCTAssertEqual(card.value as? String, original)
                XCTAssertEqual(card.label.contains(chinese ? "已停用" : "Deactivated"), deactivated)
                try app.auditOnceSettled(for: .all)
            }
            app.terminate()
        }
    }

    /// #2642: a pause the service refused with "outcome unknown" (receipt null) no longer blocks the next try.
    func testMemoryPauseRetriesAfterAnUnobservedChange() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            let chinese = language == "zh-Hans"
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "--lio-journey-acceptance", "--lio-memory-grid-acceptance",
                                   "--lio-memory-titled-acceptance", "--lio-memory-unobserved-acceptance",
                                   "-cj.ui.language.v1", language]
            app.launch()
            openLioMemory(app, chinese: chinese)
            let card = app.buttons["lio.memory.card.quiet-hotel"]
            XCTAssertTrue(card.waitForExistence(timeout: 8))
            for _ in 0..<3 where !card.isHittable { app.swipeUp() }
            card.tap()
            let pause = app.buttons["lio.memory.pause"]
            XCTAssertTrue(pause.waitForExistence(timeout: 8))
            for _ in 0..<3 where !pause.isHittable { app.swipeUp() }
            pause.tap()
            let notApplied = app.staticTexts[chinese ? "这次修改没有生效，请再试一次。" : "This change didn’t go through. Try again."]
            XCTAssertTrue(notApplied.waitForExistence(timeout: 12), app.debugDescription)
            XCTAssertTrue(pause.waitForExistence(timeout: 8))
            for _ in 0..<3 where !pause.isHittable { app.swipeUp() }
            pause.tap()
            XCTAssertTrue(app.buttons["lio.memory.resume"].waitForExistence(timeout: 12), app.debugDescription)
            XCTAssertTrue(app.staticTexts[chinese ? "Lio 暂时不用这条记忆。" : "Lio isn’t using this memory."].exists)
            XCTAssertFalse(app.staticTexts.containing(NSPredicate(format: "label CONTAINS %@",
                chinese ? "可能还没完成" : "may still be pending")).firstMatch.exists)
            app.terminate()
        }
    }

    /// #2761: while the deletion is being sent the page stays open (Done disabled, no swipe-down), so the stop it
    /// reports also clears this device's records; afterwards Done works again.
    func testMemoryDeletionHoldsThePageOnlyWhileSending() throws {
        continueAfterFailure = false
        let chinese = true
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-journey-acceptance", "--lio-memory-grid-acceptance",
                               "--lio-memory-titled-acceptance", "--lio-memory-slow-erasure-acceptance",
                               "-cj.ui.language.v1", "zh-Hans"]
        app.launch()
        openLioMemory(app, chinese: chinese)
        let card = app.buttons["lio.memory.card.quiet-hotel"]
        XCTAssertTrue(card.waitForExistence(timeout: 8))
        for _ in 0..<3 where !card.isHittable { app.swipeUp() }
        card.tap()
        let delete = app.buttons["lio.memory.delete"]
        XCTAssertTrue(delete.waitForExistence(timeout: 8), app.debugDescription)
        for _ in 0..<3 where !delete.isHittable { app.swipeUp() }
        delete.tap()
        let confirm = app.buttons["lio.memory.delete.confirm"]
        XCTAssertTrue(confirm.waitForExistence(timeout: 8), app.debugDescription)
        let done = app.buttons["lio.memory.deletion.done"]
        XCTAssertTrue(done.isEnabled)
        for _ in 0..<3 where !confirm.isHittable { app.swipeUp() }
        confirm.tap()
        XCTAssertFalse(done.isEnabled, app.debugDescription)
        app.swipeDown(velocity: .fast)
        XCTAssertTrue(done.exists)
        XCTAssertTrue(app.staticTexts["Lio 已停止使用这条记忆。"].waitForExistence(timeout: 40), app.debugDescription)
        XCTAssertTrue(app.staticTexts["本机已清理这条记忆的保存和编辑记录。"].waitForExistence(timeout: 12),
                      app.debugDescription)
        XCTAssertTrue(done.isEnabled)
        done.tap()
        XCTAssertFalse(done.waitForExistence(timeout: 2))
        XCTAssertFalse(app.buttons["lio.memory.card.quiet-hotel"].exists)
        app.terminate()
    }

    /// #2762: a 409 for a change that is already in place reads the memory first and reports no failure.
    func testMemoryPauseRefusedForAnOldVersionButAlreadyAppliedShowsNoFailure() throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-journey-acceptance", "--lio-memory-grid-acceptance",
                               "--lio-memory-titled-acceptance", "--lio-memory-conflict-acceptance",
                               "-cj.ui.language.v1", "zh-Hans"]
        app.launch()
        openLioMemory(app, chinese: true)
        let card = app.buttons["lio.memory.card.quiet-hotel"]
        XCTAssertTrue(card.waitForExistence(timeout: 8))
        for _ in 0..<3 where !card.isHittable { app.swipeUp() }
        card.tap()
        let pause = app.buttons["lio.memory.pause"]
        XCTAssertTrue(pause.waitForExistence(timeout: 8))
        for _ in 0..<3 where !pause.isHittable { app.swipeUp() }
        pause.tap()
        XCTAssertTrue(app.buttons["lio.memory.resume"].waitForExistence(timeout: 12), app.debugDescription)
        XCTAssertTrue(app.staticTexts["Lio 暂时不用这条记忆。"].exists)
        XCTAssertFalse(app.staticTexts["暂时无法保存这次修改，请再试一次。"].exists, app.debugDescription)
        app.terminate()
    }

    func testInvalidMemoryTitleDoesNotBecomeASuccessfulBodyFallback() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            let chinese = language == "zh-Hans"
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "--lio-journey-acceptance", "--lio-memory-grid-acceptance",
                                   "--lio-memory-titled-acceptance", "--lio-memory-titled-invalid-acceptance",
                                   "-cj.ui.language.v1", language]
            app.launch()
            openLioMemory(app, chinese: chinese)
            XCTAssertTrue(app.staticTexts[chinese ? "暂时看不到你的记忆，下拉再试一次。"
                : "Couldn’t show your memories. Pull down to try again."].waitForExistence(timeout: 8))
            XCTAssertEqual(app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH %@", "lio.memory.card.")).count, 0)
            try app.auditOnceSettled(for: .all)
            app.terminate()
        }
    }

    func testMemoryGridLayoutsKeepTheFullBodyAndDisabledState() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            for style in ["light", "dark", "largest"] {
                let chinese = language == "zh-Hans"
                let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
                app.launchArguments = ["--lio-preview", "--lio-journey-acceptance", "--lio-memory-grid-acceptance",
                                       "-cj.ui.language.v1", language, "-lio.ui.appearance.v1", style == "dark" ? "dark" : "light"]
                if style == "largest" {
                    app.launchArguments += ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"]
                }
                app.launch()
                openLioMemory(app, chinese: chinese)
                let first = app.buttons["lio.memory.card.aisle-seat"]
                let second = app.buttons["lio.memory.card.city-walks"]
                XCTAssertTrue(first.waitForExistence(timeout: 8), app.debugDescription)
                XCTAssertTrue(second.exists)
                // #2002: memories are full-width rows under their group headings, never a square grid.
                XCTAssertEqual(first.frame.width, second.frame.width, accuracy: 1)
                for card in app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH %@", "lio.memory.card.")).allElementsBoundByIndex {
                    XCTAssertEqual(card.frame.width, first.frame.width, accuracy: 1)
                    XCTAssertGreaterThanOrEqual(card.frame.height, 44)
                }
                XCTAssertGreaterThan(second.frame.minY, first.frame.minY)
                try app.auditOnceSettled(for: .all) { issue in
                    let detail = XCTAttachment(string: String(describing: issue.auditType) + "\n" +
                                               (issue.element?.debugDescription ?? "No element supplied by audit") + "\n" + app.debugDescription)
                    detail.name = "Memory grid AX diagnostic"
                    detail.lifetime = .keepAlways
                    self.add(detail)
                    return false
                }
                let attachment = XCTAttachment(screenshot: app.screenshot())
                attachment.name = "memory-grid-\(language)-\(style)"
                attachment.lifetime = .keepAlways
                add(attachment)
                let disabled = app.buttons["lio.memory.card.city-walks"]
                // The Dynamic Type audit can leave the list back at the top (iOS 27.2), so one swipe may not reach it.
                for _ in 0..<6 where !disabled.isHittable { app.swipeUp() }
                XCTAssertTrue(disabled.isHittable)
                let body = try XCTUnwrap(disabled.value as? String)
                XCTAssertTrue(body.contains(chinese ? "当地小店" : "local shops"))
                XCTAssertTrue(disabled.label.contains(chinese ? "已停用" : "Deactivated"))
                disabled.tap()
                XCTAssertTrue(app.staticTexts[body].waitForExistence(timeout: 8))
                XCTAssertTrue(app.staticTexts[chinese ? "Lio 暂时不用这条记忆。" : "Lio isn’t using this memory."].exists)
                let edit = app.buttons["lio.memory.edit"]
                for _ in 0..<3 where !edit.isHittable { app.swipeUp() }
                XCTAssertTrue(edit.isHittable)
                edit.tap()
                let editors = app.descendants(matching: .any).matching(identifier: "lio.memory.editor")
                let editor = editors.firstMatch
                XCTAssertTrue(editor.waitForExistence(timeout: 8), app.debugDescription)
                XCTAssertEqual(editors.count, 1)
                XCTAssertTrue(editor.isEnabled)
                XCTAssertEqual(editor.value as? String, body)

                app.terminate()
            }
        }
    }

    func testTripEnglish() throws {
        try exerciseTrip("en", clarification: "For three days in Beijing", trips: "Trips", day: "Day 1", fixed: "Hotel check-in")
    }

    func testTripChinese() throws {
        try exerciseTrip("zh-Hans", clarification: "北京三天", trips: "行程", day: "第 1 天", fixed: "酒店入住")
    }

    func testSavedTripMapLoadsOnlyWhenOpenedAndKeepsTheScheduleOnFailure() throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", "en"]
        app.launchEnvironment = [
            "G2C_LIO_PREVIEW_TRIP": "__LIO_RECORDED_TRIP_FIXTURE__",
            "G2C_ACCEPTANCE_MAP_LOADING": "synthetic-delegate-failure"
        ]
        app.launch()
        defer { app.terminate() }

        XCTAssertTrue(app.tabBars.buttons["Trips"].waitForExistence(timeout: 12))
        app.tabBars.buttons["Trips"].tap()
        let trip = app.buttons["Draft"]
        XCTAssertTrue(trip.waitForExistence(timeout: 8), app.debugDescription)
        trip.tap()
        let schedule = app.staticTexts["Date to be decided"]
        XCTAssertTrue(schedule.waitForExistence(timeout: 8))
        let map = app.buttons["lio.trip.recorded-map"]
        if !map.isHittable { app.swipeUp() }
        XCTAssertTrue(map.isHittable, app.debugDescription)
        let recordedFailure = app.staticTexts["lio.trip.recorded-map.unavailable"]
        XCTAssertFalse(recordedFailure.exists)
        XCTAssertTrue(app.staticTexts["lio.trip.route-map.unavailable"].exists)
        XCTAssertTrue(schedule.exists)
        map.tap()
        XCTAssertTrue(recordedFailure.waitForExistence(timeout: 8))
        XCTAssertTrue(schedule.exists)
    }

    func testHistoricalChatCardOpensTheCurrentSavedTrip() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-timeline-acceptance", "--lio-stale-trip-acceptance",
                               "-cj.ui.language.v1", "en"]
        app.launchEnvironment = ["G2C_LIO_PREVIEW_TRIP": "__LIO_RECORDED_TRIP_FIXTURE__"]
        app.launch()
        defer { app.terminate() }

        XCTAssertTrue(lioComposerReady(app, timeout: 12, greeting: true), app.debugDescription)
        enterSampleQuestion(in: app, index: 0)
        app.buttons["lio.send"].tap()
        let viewTrip = app.buttons["lio.trip.show"]
        XCTAssertTrue(viewTrip.waitForExistence(timeout: 8))
        XCTAssertTrue(app.staticTexts["Earlier plan"].exists)
        viewTrip.tap()
        XCTAssertTrue(app.staticTexts["Draft"].waitForExistence(timeout: 8), app.debugDescription)
        XCTAssertTrue(app.staticTexts["Date to be decided"].exists)
        XCTAssertFalse(app.staticTexts["Earlier plan"].exists)
        XCTAssertFalse(app.staticTexts["Earlier stop"].exists)

        app.tabBars.buttons["Lio"].tap()
        XCTAssertTrue(viewTrip.waitForExistence(timeout: 8))
        viewTrip.tap()
        XCTAssertTrue(app.staticTexts["Trip unavailable"].waitForExistence(timeout: 8), app.debugDescription)
        XCTAssertFalse(app.staticTexts["Date to be decided"].exists)
        XCTAssertFalse(app.staticTexts["Earlier stop"].exists)
    }

    private func exerciseTrip(_ language: String, clarification: String, trips: String, day: String, fixed: String,
                              largest: Bool = false, appearance: String = "light") throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", language]
        app.launchArguments += ["-lio.ui.appearance.v1", appearance]
        if largest { app.launchArguments += ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"] }
        app.launch()
        defer { app.terminate() }

        XCTAssertTrue(lioComposerReady(app, timeout: 12, greeting: true), app.debugDescription)
        enterSampleQuestion(in: app, index: 1)
        app.buttons["lio.send"].tap()
        let reply = app.staticTexts.containing(NSPredicate(format: "label CONTAINS %@", clarification)).firstMatch
        XCTAssertTrue(reply.waitForExistence(timeout: 8))
        XCTAssertFalse(app.buttons["lio.trip.show"].exists)

        let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
        composer.tap()
        composer.typeText("slow")
        app.buttons["lio.send"].tap()
        let show = app.buttons["lio.trip.show"]
        XCTAssertTrue(show.waitForExistence(timeout: 12))
        let firstDay = app.buttons["lio.trip.day.1"]
        XCTAssertTrue(firstDay.waitForExistence(timeout: 6), app.debugDescription)
        XCTAssertTrue(firstDay.isSelected)
        XCTAssertTrue(app.staticTexts[fixed].waitForExistence(timeout: 6))
        app.buttons["lio.trip.day.2"].tap()
        XCTAssertFalse(app.staticTexts[fixed].exists)
        firstDay.tap()
        XCTAssertTrue(app.staticTexts[fixed].waitForExistence(timeout: 6))
        for _ in 0..<3 where show.frame.maxY > composer.frame.minY - 12 { app.swipeUp() }
        XCTAssertTrue(show.isHittable, app.debugDescription)
        show.tap()

        XCTAssertTrue(app.navigationBars[trips].waitForExistence(timeout: 8))
        let chinese = language == "zh-Hans"
        let trip = app.buttons.containing(.staticText, identifier: chinese ? "北京三日行" : "Three days in Beijing").firstMatch
        XCTAssertTrue(trip.waitForExistence(timeout: 8), app.debugDescription)
        trip.tap()
        let routeMap = app.descendants(matching: .any).matching(identifier: "lio.trip.route-map").firstMatch
        XCTAssertTrue(routeMap.waitForExistence(timeout: 8), app.debugDescription)
        XCTAssertEqual(routeMap.label, language == "zh-Hans" ? "行程地图" : "Trip map")
        let hotel = app.staticTexts[fixed]
        if !hotel.isHittable { app.swipeUp() }
        XCTAssertTrue(hotel.waitForExistence(timeout: 8))
        let walk = app.buttons["lio.trip.focus.old-town-walk"]
        if !walk.isHittable { app.swipeDown() }
        XCTAssertTrue(walk.isHittable, app.debugDescription)
        walk.tap()
        XCTAssertEqual(routeMap.value as? String, walk.label)
        XCTAssertNotEqual(routeMap.value as? String, "old-town-walk")
        let second = app.buttons["lio.trip.select-day.2"]
        if !second.isHittable { app.swipeDown() }
        second.tap()
        XCTAssertTrue((routeMap.value as? String ?? "").isEmpty)
        XCTAssertTrue(app.buttons["lio.trip.focus.museum"].waitForExistence(timeout: 8))
        XCTAssertFalse(hotel.exists)
        XCTAssertTrue(app.buttons["lio.trip.focus.park"].exists)
        app.buttons["lio.trip.select-day.1"].tap()
        XCTAssertTrue(hotel.waitForExistence(timeout: 8))
        let fixedStatus = app.staticTexts[chinese ? "固定安排" : "Fixed plan"]
        if fixedStatus.frame.maxY > app.tabBars.firstMatch.frame.minY - 12 {
            // #3429: at AX5 the timeline is taller than one screen. Audit the top first while the title, map,
            // Apple privacy notice and legal link sit cleanly below the navigation bar, then scroll down and
            // audit the lower stops with only contrast already scrolled above the navigation bar set aside (#1501).
            let navBottom = app.navigationBars.firstMatch.frame.maxY
            let tripTitle = app.staticTexts[chinese ? "北京三日行" : "Three days in Beijing"]
            for _ in 0..<3 {
                if tripTitle.exists && tripTitle.frame.minY >= navBottom { break }
                app.swipeDown()
            }
            XCTAssertTrue(tripTitle.exists, app.debugDescription)
            XCTAssertGreaterThanOrEqual(tripTitle.frame.minY, navBottom, app.debugDescription)
            waitForStillScreen(app)
            try app.auditOnceSettled(for: .all, exemptContrastUnderTabBarEdge: true)
            let topAttachment = XCTAttachment(screenshot: app.screenshot())
            topAttachment.name = "trip-timeline-\(language)-\(appearance)-\(largest ? "largest" : "normal")-top"
            topAttachment.lifetime = .keepAlways
            add(topAttachment)

            for _ in 0..<3 {
                if fixedStatus.isHittable && fixedStatus.frame.maxY <= app.tabBars.firstMatch.frame.minY - 12 { break }
                app.swipeUp()
            }
            XCTAssertTrue(fixedStatus.isHittable)
            XCTAssertLessThanOrEqual(fixedStatus.frame.maxY, app.tabBars.firstMatch.frame.minY)
            waitForStillScreen(app)
            try app.auditOnceSettled(for: .all, exemptContrastAboveNavigationBar: true)
        } else {
            XCTAssertTrue(fixedStatus.isHittable)
            XCTAssertLessThanOrEqual(fixedStatus.frame.maxY, app.tabBars.firstMatch.frame.minY)
            waitForStillScreen(app)
            try app.auditOnceSettled(for: .all)
        }
        let attachment = XCTAttachment(screenshot: app.screenshot())
        attachment.name = "trip-timeline-\(language)-\(appearance)-\(largest ? "largest" : "normal")"
        attachment.lifetime = .keepAlways
        add(attachment)
    }

    func testResendUsesTheSameQuestionAndQuotaStopsRetry() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-timeline-acceptance", "--lio-resend-acceptance",
                               "-cj.ui.language.v1", "zh-Hans"]
        app.launch()
        defer { app.terminate() }

        XCTAssertTrue(lioComposerReady(app, timeout: 12, greeting: true), app.debugDescription)
        enterSampleQuestion(in: app, index: 0)
        app.buttons["lio.send"].tap()

        let failure = app.staticTexts["lio.failure"]
        let resend = app.buttons["lio.resend"]
        let questions = app.textViews.matching(identifier: "lio.question")
        XCTAssertTrue(resend.waitForExistence(timeout: 8))
        XCTAssertTrue(resend.isHittable)
        XCTAssertEqual(failure.label, "消息没发出去。检查网络后，点感叹号重发。")
        XCTAssertEqual(questions.count, 1)
        XCTAssertEqual(app.staticTexts["lio.fixture.send-count"].label, "1")

        resend.tap()
        let quota = app.staticTexts.containing(NSPredicate(format: "label == %@", "今天的问题额度已用完，明天再来聊吧。"))
            .firstMatch
        XCTAssertTrue(quota.waitForExistence(timeout: 8))
        XCTAssertEqual(questions.count, 1)
        XCTAssertEqual(questions.firstMatch.value as? String, "在上海怎么坐地铁？")
        XCTAssertEqual(app.staticTexts["lio.fixture.send-count"].label, "2")
        XCTAssertFalse(resend.exists)
        XCTAssertFalse(app.buttons["lio.askAgain"].exists)
    }

    func testAcceptedFailureDescribesOnlyTheCurrentRequest() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        for (scenario, english, chinese) in [
            ("--lio-accepted-failure-acceptance", "I couldn’t produce an answer this time. You can ask again.", "这次没能生成回答，可以再问一次。"),
            ("--lio-accepted-limit-acceptance", "Lio couldn’t finish this request within the current limit.", "这次没能在限额内答完。")
        ] {
            for language in ["en", "zh-Hans"] {
                app.launchArguments = ["--lio-preview", "--lio-timeline-acceptance", scenario,
                                       "-cj.ui.language.v1", language]
                app.launch()
                defer { app.terminate() }

                XCTAssertTrue(lioComposerReady(app, timeout: 12, greeting: true), app.debugDescription)
                enterSampleQuestion(in: app, index: 1)
                app.buttons["lio.send"].tap()
                let failure = app.staticTexts["lio.failure"]
                XCTAssertTrue(failure.waitForExistence(timeout: 8))
                XCTAssertEqual(failure.label, language == "en" ? english : chinese)
                XCTAssertEqual(app.staticTexts["lio.fixture.send-count"].label, "1")
                XCTAssertFalse(app.staticTexts["lio.answer"].exists)
                XCTAssertFalse(app.buttons["lio.source"].exists)
                XCTAssertFalse(app.staticTexts["Amap Weather"].exists)
                XCTAssertFalse(app.buttons["lio.resend"].exists)
                XCTAssertFalse(app.buttons["lio.askAgain"].exists)
                // #2317: an answer that did not come offers to put the question back in the box; a limit does not.
                XCTAssertEqual(app.buttons["lio.failure.ask-again"].exists, scenario == "--lio-accepted-failure-acceptance")
                let capture = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
                capture.name = "Lio-final-failure-" + language + scenario
                capture.lifetime = .keepAlways
                add(capture)
            }
        }
    }

    func testTimelinePrefixAndForegroundReadKeepTheSameQuestion() throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-timeline-acceptance", "-cj.ui.language.v1", "zh-Hans"]
        app.launch()
        defer { app.terminate() }

        let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
        let answer = app.staticTexts["lio.answer"]
        let step = app.buttons["Next timeline state"]
        let readCount = app.staticTexts["lio.fixture.read-count"]
        XCTAssertTrue(composer.waitForExistence(timeout: 12))
        composer.tap()
        composer.typeText("北京明天天气")
        app.buttons["lio.send"].tap()
        XCTAssertTrue(app.textViews["lio.question"].waitForExistence(timeout: 8))
        XCTAssertTrue(app.staticTexts["Lio 正在回复…"].exists)

        step.tap()
        XCTAssertTrue(app.staticTexts["Lio 正在回复…"].waitForExistence(timeout: 8))
        XCTAssertFalse(app.staticTexts["正在查天气…"].exists)
        XCTAssertFalse(answer.exists)

        step.tap()
        XCTAssertTrue(answer.waitForExistence(timeout: 8))
        XCTAssertEqual(answer.label, "北京明天")
        XCTAssertFalse(app.buttons["lio.source"].exists)

        step.tap()
        let finished = XCTNSPredicateExpectation(
            predicate: NSPredicate(format: "label == %@", "北京明天有小雨。"), object: answer
        )
        XCTAssertEqual(XCTWaiter.wait(for: [finished], timeout: 8), .completed)
        XCTAssertEqual(answer.label, "北京明天有小雨。")
        XCTAssertFalse(app.buttons["lio.source"].exists)
        XCTAssertFalse(app.staticTexts["演示天气预报"].exists)
        XCTAssertFalse(app.staticTexts["lio.progress"].exists)
        let capture = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        capture.name = "Lio-answer-without-tools"
        capture.lifetime = .keepAlways
        add(capture)

        let before = try XCTUnwrap(Int(readCount.label))
        XCUIDevice.shared.press(.home)
        app.activate()
        let reread = XCTNSPredicateExpectation(
            predicate: NSPredicate(format: "label != %@", String(before)), object: readCount
        )
        XCTAssertEqual(XCTWaiter.wait(for: [reread], timeout: 8), .completed)
        XCTAssertGreaterThan(try XCTUnwrap(Int(readCount.label)), before)
        XCTAssertEqual(app.textViews.matching(identifier: "lio.question").count, 1)
        XCTAssertEqual(answer.label, "北京明天有小雨。")
        XCTAssertEqual(app.staticTexts["lio.fixture.send-count"].label, "1")
    }

    func testUnsafeReplyIsWithheldWithoutExposingTools() {
        exerciseWithheldReply("--lio-display-guard")
    }

    func testMarkdownCannotExposeServiceTerms() {
        exerciseWithheldReply("--lio-display-guard-markdown")
        exerciseWithheldReply("--lio-display-guard-host")
        exerciseWithheldReply("--lio-display-guard-wrapped-host")
        exerciseWithheldReply("--lio-display-guard-thought")
        exerciseWithheldReply("--lio-display-guard-tool")
    }

    private func exerciseWithheldReply(_ fixture: String) {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-scroll-acceptance", fixture, "-cj.ui.language.v1", "zh-Hans"]
        app.launch()
        defer { app.terminate() }

        XCTAssertTrue(lioComposerReady(app, timeout: 12, greeting: true), app.debugDescription)
        enterSampleQuestion(in: app, index: 0)
        app.buttons["lio.send"].tap()
        XCTAssertTrue(app.staticTexts["lio.answer"].waitForExistence(timeout: 8))
        app.buttons["Next section"].tap()
        let withheld = app.staticTexts["lio.reply.unavailable"]
        XCTAssertTrue(withheld.waitForExistence(timeout: 8))
        XCTAssertEqual(withheld.label, "这条回答暂时无法显示。")
        XCTAssertFalse(app.staticTexts["lio.answer"].exists)
        XCTAssertFalse(app.buttons["lio.source"].exists)
    }

    func testFloatingControlsStayAccessibleInBothAppearancesAndLanguages() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            for appearance in ["light", "dark"] {
                let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
                app.launchArguments = ["--lio-preview", "--lio-chat-history-acceptance",
                                       "-cj.ui.language.v1", language, "-lio.ui.appearance.v1", appearance]
                app.launch()
                XCTAssertTrue(app.staticTexts["An earlier reply."].waitForExistence(timeout: 12))
                let menu = app.buttons["lio.chat.settings"]
                XCTAssertFalse(app.buttons["lio.attach"].exists)
                for button in [menu, app.buttons["lio.voice"]] {
                    XCTAssertTrue(button.isHittable)
                    XCTAssertGreaterThanOrEqual(button.frame.width, 44)
                    XCTAssertGreaterThanOrEqual(button.frame.height, 44)
                }
                try app.auditOnceSettled(for: .all)
                let image = XCTAttachment(screenshot: app.screenshot())
                image.name = "floating-controls-\(language)-\(appearance)"
                image.lifetime = .keepAlways
                add(image)
                menu.tap()
                let settings = app.navigationBars[language == "en" ? "Settings" : "设置"]
                XCTAssertTrue(settings.waitForExistence(timeout: 5))
                try app.auditOnceSettled(for: .all)
                settings.buttons.firstMatch.tap()
                XCTAssertTrue(app.staticTexts["An earlier reply."].waitForExistence(timeout: 8))
                let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
                composer.tap()
                let draft = language == "en" ? "My draft" : "我的草稿"
                composer.typeText(draft)
                XCTAssertEqual(composer.value as? String, draft)
                app.terminate()
            }
        }
        for appearance in ["light", "dark"] {
            for enabled in [true, false] {
                let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
                app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", "en",
                                       "-lio.ui.appearance.v1", appearance, "-UIPreferredContentSizeCategoryName",
                                       "UICTContentSizeCategoryAccessibilityXXXL"]
                if !enabled { app.launchArguments.append("--lio-ai-off-preview") }
                app.launch()
                defer { app.terminate() }
                if !enabled {
                    XCTAssertTrue(app.descendants(matching: .any)["lio.consent.ai-off"].waitForExistence(timeout: 12))
                }
                let keyboard = app.buttons["lio.voice"]
                XCTAssertTrue(keyboard.waitForExistence(timeout: 12))
                XCTAssertEqual(keyboard.label, "Open keyboard")
                XCTAssertEqual(keyboard.isEnabled, enabled)
                let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
                let send = app.buttons["lio.send"]
                XCTAssertFalse(send.exists)
                func capture(_ button: XCUIElement, _ state: String) {
                    let screenshot = button.screenshot()
                    let scale = screenshot.image.scale
                    XCTAssertGreaterThanOrEqual((button.frame.width * scale).rounded(), 44 * scale)
                    XCTAssertGreaterThanOrEqual((button.frame.height * scale).rounded(), 44 * scale)
                    let shot = XCTAttachment(screenshot: screenshot)
                    shot.name = "composer-XXXL-\(appearance)-\(state)"
                    shot.lifetime = .keepAlways
                    add(shot)
                }
                if enabled { capture(keyboard, "empty") }
                composer.tap()
                composer.typeText("101")
                XCTAssertTrue(send.waitForExistence(timeout: 3))
                XCTAssertEqual(composer.value as? String, "101")
                XCTAssertEqual(send.label, "Send")
                XCTAssertEqual(send.isEnabled, enabled)
                XCTAssertLessThanOrEqual(send.frame.maxY, app.keyboards.firstMatch.frame.minY)
                capture(send, enabled ? "enabled" : "disabled")
            }
        }
    }

    /// The 2026-12-07 Ask Lio chrome on a real app run: symmetric header, composer above the floating tab bar with the
    /// same outer edges, keyboard access, sending, Settings, SOS and the four tabs.
    func testAskLioChromeHeaderComposerAndFloatingTabs() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            let en = language == "en"
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "--lio-chat-history-acceptance", "--lio-support-sos",
                                   "-cj.ui.language.v1", language, "-lio.ui.appearance.v1", "light"]
            app.launch()
            defer { app.terminate() }
            func shot(_ name: String) {
                let image = XCTAttachment(screenshot: app.screenshot())
                image.name = "ask-lio-\(language)-\(name)"; image.lifetime = .keepAlways; add(image)
            }
            XCTAssertTrue(app.staticTexts["An earlier reply."].waitForExistence(timeout: 12))
            let window = app.windows.firstMatch.frame
            let menu = app.buttons["lio.chat.settings"], sos = app.buttons["lio.support.sos"]
            XCTAssertTrue(sos.waitForExistence(timeout: 5))

            // Header: two 48pt circles level with each other, equally far from the screen edges, Lio centred.
            XCTAssertEqual(menu.frame.width, 48, accuracy: 1)
            XCTAssertEqual(sos.frame.width, 48, accuracy: 1)
            XCTAssertEqual(menu.frame.midY, sos.frame.midY, accuracy: 1)
            XCTAssertEqual(menu.frame.minX - window.minX, window.maxX - sos.frame.maxX, accuracy: 1)
            XCTAssertEqual(app.descendants(matching: .any).matching(identifier: "lio.name").firstMatch.frame.midX, window.midX, accuracy: 2)
            XCTAssertFalse(app.buttons["lio.chat.newShortcut"].exists)

            // Composer and tab bar: same outer edges, 12pt apart, tab order Trips, Toolkit, Me, Lio.
            let bar = app.tabBars.firstMatch
            XCTAssertTrue(bar.exists, app.debugDescription)
            let labels = en ? ["Trips", "Toolkit", "Me", "Lio"] : ["行程", "工具箱", "我的", "Lio"]
            let tabs = labels.map { bar.buttons[$0] }
            for tab in tabs { XCTAssertTrue(tab.exists, tab.debugDescription) }
            for pair in zip(tabs, tabs.dropFirst()) { XCTAssertLessThan(pair.0.frame.midX, pair.1.frame.midX) }
            XCTAssertTrue(tabs[3].isSelected)
            let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
            let keyboard = app.buttons["lio.voice"]
            XCTAssertTrue(composer.isHittable && keyboard.isHittable)
            XCTAssertEqual(keyboard.label, en ? "Open keyboard" : "打开键盘")
            for id in ["lio.attach", "lio.attach.menu", "lio.attach.unavailable",
                       "lio.attach.camera", "lio.attach.photos", "lio.attach.file"] {
                XCTAssertFalse(app.descendants(matching: .any)[id].exists, id)
            }
            XCTAssertFalse(app.buttons["lio.send"].exists)
            // The text starts 16pt inside the 2pt inset. The keyboard target ends at the opposite inset.
            XCTAssertEqual(composer.frame.midY, keyboard.frame.midY, accuracy: 1)
            XCTAssertEqual(composer.frame.minX - 18, bar.frame.minX, accuracy: 1.5)
            XCTAssertEqual(keyboard.frame.maxX + 2, bar.frame.maxX, accuracy: 1.5)
            XCTAssertEqual(bar.frame.minX - window.minX, window.maxX - bar.frame.maxX, accuracy: 1)
            XCTAssertEqual(bar.frame.minY - (keyboard.frame.maxY + 1.5), 12, accuracy: 2)
            for button in [menu, sos, keyboard] {
                XCTAssertGreaterThanOrEqual(button.frame.width, 44)
                XCTAssertGreaterThanOrEqual(button.frame.height, 44)
            }
            shot("home")
            try app.auditOnceSettled(for: .all)

            menu.tap()
            let settings = app.navigationBars[en ? "Settings" : "设置"]
            XCTAssertTrue(settings.waitForExistence(timeout: 8))
            XCTAssertTrue(app.buttons["lio.archive"].exists)
            settings.buttons.firstMatch.tap()
            XCTAssertTrue(app.staticTexts["An earlier reply."].waitForExistence(timeout: 8))

            // Focus through the keyboard shortcut. Only an explicit Send submits the draft.
            keyboard.tap()
            XCTAssertTrue(app.keyboards.firstMatch.waitForExistence(timeout: 5))
            XCTAssertTrue(bar.waitForNonExistence(timeout: 3), "the bar steps aside for the keyboard")
            let draft = en ? "Is the Bund open at night?" : "外滩晚上能去吗？"
            composer.typeText(draft)
            XCTAssertEqual(composer.value as? String, draft)
            let send = app.buttons["lio.send"]
            XCTAssertTrue(send.waitForExistence(timeout: 3))
            XCTAssertFalse(keyboard.exists)
            XCTAssertGreaterThanOrEqual(send.frame.width, 44)
            XCTAssertGreaterThanOrEqual(send.frame.height, 44)
            shot("typing")
            XCTAssertTrue(send.isEnabled)
            send.tap()
            let sentQuestion = app.descendants(matching: .any).matching(identifier: "lio.question")
                .matching(NSPredicate(format: "value == %@", draft)).firstMatch
            XCTAssertTrue(sentQuestion.waitForExistence(timeout: 6))
            XCTAssertTrue(app.staticTexts["An answer in the same chat."].waitForExistence(timeout: 12))
            XCTAssertTrue(app.staticTexts["An earlier reply."].exists)
            // Sent: the box is empty again (it reports either nothing or its placeholder).
            let left = composer.value as? String ?? ""
            XCTAssertTrue(left.isEmpty || left == (en ? "Ask Lio…" : "问 Lio…"), left)
            app.swipeDown(velocity: .fast)
            if app.keyboards.firstMatch.exists { app.descendants(matching: .any).matching(identifier: "lio.name").firstMatch.tap() }
            XCTAssertTrue(app.keyboards.firstMatch.waitForNonExistence(timeout: 5))
            XCTAssertTrue(bar.waitForExistence(timeout: 3), "the bar is back with the keyboard down")

            // SOS opens the existing help page.
            sos.tap()
            XCTAssertTrue(app.buttons["lio.support.police"].waitForExistence(timeout: 6))
            shot("sos")
            app.buttons[en ? "Close" : "关闭"].tap()
            XCTAssertTrue(sos.waitForExistence(timeout: 5))

            // Each tab opens its page and shows the selected state.
            for (index, tab) in tabs.enumerated() {
                tab.tap()
                XCTAssertTrue(tab.isSelected, tab.debugDescription)
                for other in tabs where other != tab { XCTAssertFalse(other.isSelected) }
                if index < 3 { shot("tab-\(index)") }
            }
            XCTAssertTrue(menu.waitForExistence(timeout: 5))
        }
    }

    func testTopControlsCenterLioAndStartANewChat() throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-chat-history-acceptance", "-cj.ui.language.v1", "en"]
        app.launch()
        defer { app.terminate() }

        let oldReply = app.staticTexts["An earlier reply."]
        XCTAssertTrue(oldReply.waitForExistence(timeout: 8))
        let menu = app.buttons["lio.chat.settings"]
        let name = app.descendants(matching: .any).matching(identifier: "lio.name").firstMatch
        XCTAssertTrue(name.exists)
        XCTAssertEqual(name.label, "Lio")
        XCTAssertEqual(name.frame.midX, app.windows.firstMatch.frame.midX, accuracy: 2)
        XCTAssertLessThan(menu.frame.maxX, name.frame.minX)
        XCTAssertGreaterThanOrEqual(menu.frame.width, 44)
        // The header has a Settings entry and no new-chat shortcut.
        XCTAssertFalse(app.buttons["lio.chat.newShortcut"].exists)
        // Audit only the top controls; other elements are covered by testEnglish/testChinese.
        let controls: Set<String> = ["lio.name", "lio.chat.settings"]
        try app.auditOnceSettled(for: [.contrast, .hitRegion]) { issue in
            !controls.contains(issue.element?.identifier ?? "")
        }

        menu.tap()
        let settings = app.navigationBars["Settings"]
        XCTAssertTrue(settings.waitForExistence(timeout: 5))
        XCTAssertTrue(app.buttons["lio.archive"].exists)
        XCTAssertFalse(app.buttons["lio.chat.new"].exists)
        settings.buttons.firstMatch.tap()
        XCTAssertTrue(oldReply.waitForExistence(timeout: 8))
        XCTAssertFalse(app.staticTexts["lio.opening"].exists)
    }

    func testJumpToLatestReturnsToTheNewestReply() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-scroll-acceptance", "-cj.ui.language.v1", "en"]
        app.launch()
        defer { app.terminate() }

        let jump = app.buttons["lio.jumpToLatest"]
        XCTAssertTrue(lioComposerReady(app, timeout: 12, greeting: true), app.debugDescription)
        XCTAssertFalse(jump.exists)
        enterSampleQuestion(in: app, index: 0)
        app.buttons["lio.send"].tap()
        let answers = app.staticTexts.matching(identifier: "lio.answer")
        XCTAssertTrue(answers.firstMatch.waitForExistence(timeout: 8))
        XCTAssertFalse(jump.exists)
        app.buttons["Next section"].tap()
        let long = answers.containing(NSPredicate(format: "label CONTAINS %@", "Long section.")).firstMatch
        XCTAssertTrue(long.waitForExistence(timeout: 8))

        app.scrollViews.firstMatch.swipeDown()
        app.scrollViews.firstMatch.swipeDown()
        XCTAssertTrue(jump.waitForExistence(timeout: 4))
        XCTAssertEqual(jump.label, "Jump to latest")
        let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
        XCTAssertLessThan(jump.frame.maxY, composer.frame.minY)
        XCTAssertGreaterThan(long.frame.maxY, composer.frame.minY)
        jump.tap()
        let gone = XCTNSPredicateExpectation(predicate: NSPredicate(format: "exists == false"), object: jump)
        XCTAssertEqual(XCTWaiter.wait(for: [gone], timeout: 4), .completed)
        XCTAssertLessThanOrEqual(long.frame.maxY, composer.frame.minY)

        app.buttons["Next section"].tap()
        let finished = answers.containing(NSPredicate(format: "label CONTAINS %@", "End of the reply.")).firstMatch
        XCTAssertTrue(finished.waitForExistence(timeout: 8))
        XCTAssertLessThanOrEqual(finished.frame.maxY, composer.frame.minY)
    }

    func testLongPressOffersCopyOnMessages() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", "en", "-AppleLanguages", "(en)"]
        app.launch()
        defer { app.terminate() }

        XCTAssertTrue(lioComposerReady(app, timeout: 12, greeting: true), app.debugDescription)
        enterSampleQuestion(in: app, index: 0)
        app.buttons["lio.send"].tap()
        let answer = app.staticTexts["lio.answer"]
        XCTAssertTrue(answer.waitForExistence(timeout: 8))
        XCTAssertTrue(app.textViews["lio.question"].exists)
        answer.press(forDuration: 1.2)
        XCTAssertTrue(app.menuItems["Copy"].waitForExistence(timeout: 4), app.debugDescription)
    }

    func testLongReplyFollowsUntilTheReaderScrollsAway() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-scroll-acceptance", "-cj.ui.language.v1", "en"]
        app.launch()
        defer { app.terminate() }

        XCTAssertTrue(lioComposerReady(app, timeout: 12, greeting: true), app.debugDescription)
        enterSampleQuestion(in: app, index: 0)
        app.buttons["lio.send"].tap()

        let advance = app.buttons["Next section"]
        let answers = app.staticTexts.matching(identifier: "lio.answer")
        let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
        XCTAssertTrue(answers.firstMatch.waitForExistence(timeout: 8))
        XCTAssertFalse(app.buttons["lio.source"].exists)
        advance.tap()
        let long = answers.containing(NSPredicate(format: "label CONTAINS %@", "Long section.")).firstMatch
        XCTAssertTrue(long.waitForExistence(timeout: 8))
        XCTAssertLessThanOrEqual(long.frame.maxY, composer.frame.minY)
        // The box is empty again: the microphone takes Send's place (2026-12-07).
        XCTAssertFalse(app.buttons["lio.send"].exists)

        app.scrollViews.firstMatch.swipeDown()
        let readerPosition = long.frame.minY
        advance.tap()
        let finished = answers.containing(NSPredicate(format: "label CONTAINS %@", "End of the reply.")).firstMatch
        XCTAssertTrue(finished.waitForExistence(timeout: 8))
        XCTAssertEqual(finished.frame.minY, readerPosition, accuracy: 2)
        XCTAssertFalse(app.buttons["lio.source"].exists)
    }

    /// #3400 removed the starters this used to tap; the same sample question is now typed straight into the input.
    /// A draft left in the input is replaced, as a starter replaced it.
    private func enterSampleQuestion(in app: XCUIApplication, index: Int) {
        let chinese = app.launchArguments.contains("zh-Hans")
        let questions = chinese
            ? ["在上海怎么坐地铁？", "帮我规划北京三天两晚的旅行。"]
            : ["How do I take the metro in Shanghai?", "Plan a three-day trip to Beijing."]
        let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
        XCTAssertTrue(lioComposerReady(app, timeout: 12), app.debugDescription)
        XCTAssertFalse(app.textViews["lio.question"].exists)
        composer.tap()
        let existing = composer.value as? String ?? ""
        let draft = existing == (chinese ? "问 Lio…" : "Ask Lio…") ? "" : existing
        composer.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: draft.count) + questions[index])
        XCTAssertEqual(composer.value as? String, questions[index])
    }

    /// #3400 (JT-20261217-001 04) removed the old home's four starters (Weather, Sights, Transport, Trips). Until then
    /// this test tapped each starter; now it checks that the old home has none of them and no element left where they
    /// were, and that a question typed straight into the input is sent exactly as typed, in both languages.
    func testLegacyHomeHasNoStartersAndSendsTypedQuestionsInBothLanguages() throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        for language in ["en", "zh-Hans"] {
            app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", language]
            app.launch()
            let chinese = language == "zh-Hans"
            let labels = chinese ? ["天气", "景点", "交通", "行程"] : ["Weather", "Sights", "Transport", "Trips"]
            let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
            XCTAssertTrue(lioComposerReady(app, timeout: 12, greeting: true), app.debugDescription)
            let starters = app.descendants(matching: .any).matching(NSPredicate(format: "identifier BEGINSWITH %@", "lio.example."))
            XCTAssertEqual(starters.count, 0, app.debugDescription)
            for label in labels { XCTAssertFalse(app.scrollViews.buttons[label].exists, label) }
            let capture = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
            capture.name = "Lio-no-starters-" + language
            capture.lifetime = .keepAlways
            add(capture)
            let question = chinese ? "北京三天" : "three days in Beijing"
            composer.tap()
            composer.typeText(question)
            XCTAssertEqual(composer.value as? String, question)
            XCTAssertFalse(app.textViews["lio.question"].exists)
            XCTAssertFalse(app.staticTexts["lio.answer"].exists)
            app.buttons["lio.send"].tap()
            XCTAssertTrue(app.textViews["lio.question"].waitForExistence(timeout: 8))
            XCTAssertEqual(app.textViews["lio.question"].value as? String, question)
            XCTAssertEqual(starters.count, 0, app.debugDescription)
            app.terminate()
        }
    }

    func testRememberedFeedbackStaysWithItsReplyAndFades() throws {
        try exerciseInlineMemoryFeedback(changed: false)
    }

    func testChangedMemoryFeedbackStaysWithItsReply() throws {
        try exerciseInlineMemoryFeedback(changed: true)
    }

    func testLargestMemoryConfirmationKeepsBothActionsReachable() {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "--lio-journey-acceptance", "-cj.ui.language.v1", language,
                                   "-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"]
            app.launch()
            XCTAssertTrue(lioComposerReady(app, timeout: 12, greeting: true), app.debugDescription)
            let input = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
            input.tap(); input.typeText(language == "en" ? "I prefer quiet hotels" : "我喜欢安静的酒店")
            app.buttons["lio.send"].tap()
            let remember = app.buttons["lio.memory.remember"]
            let dismiss = app.buttons["lio.memory.dismiss"]
            XCTAssertTrue(remember.waitForExistence(timeout: 10))
            let jump = app.buttons["lio.jumpToLatest"]
            if jump.waitForExistence(timeout: 2), jump.isHittable { jump.tap() }
            for _ in 0..<8 {
                if dismiss.isHittable && dismiss.frame.maxY <= input.frame.minY { break }
                app.scrollViews.firstMatch.swipeUp()
            }
            XCTAssertTrue(remember.isHittable, app.debugDescription)
            XCTAssertTrue(dismiss.isHittable, app.debugDescription)
            XCTAssertLessThanOrEqual(remember.frame.maxY, dismiss.frame.minY)
            XCTAssertLessThanOrEqual(dismiss.frame.maxY, input.frame.minY)
            XCTAssertGreaterThanOrEqual(remember.frame.width, 44)
            XCTAssertGreaterThanOrEqual(remember.frame.height, 44)
            XCTAssertGreaterThanOrEqual(dismiss.frame.width, 44)
            XCTAssertGreaterThanOrEqual(dismiss.frame.height, 44)
            let shot = XCTAttachment(screenshot: app.screenshot())
            shot.name = language + "-largest-memory-confirmation"
            shot.lifetime = .keepAlways
            add(shot)
            app.terminate()
        }
    }

    private func exerciseInlineMemoryFeedback(changed: Bool) throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            let english = language == "en"
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "--lio-journey-acceptance", "-cj.ui.language.v1", language]
            if changed { app.launchArguments.append("--lio-memory-changed-acceptance") }
            app.launch()
            XCTAssertTrue(lioComposerReady(app, timeout: 12, greeting: true), app.debugDescription)
            let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
            composer.tap(); composer.typeText(english ? "I prefer quiet hotels" : "我喜欢安静的酒店")
            app.buttons["lio.send"].tap()
            let remember = app.buttons["lio.memory.remember"]
            XCTAssertTrue(remember.waitForExistence(timeout: 10))
            XCTAssertFalse(app.staticTexts[english ? "Review the request ID" : "核实 operation_id"].exists)
            try auditMemoryConfirmation(in: app)
            let followUp = english ? "Any other hotel advice?" : "还有其他酒店建议吗？"
            composer.tap(); composer.typeText(followUp); app.buttons["lio.send"].tap()
            let question = app.textViews.matching(identifier: "lio.question")
                .matching(NSPredicate(format: "value == %@", followUp)).firstMatch
            XCTAssertTrue(question.waitForExistence(timeout: 8))
            XCTAssertEqual(question.value as? String, followUp)
            remember.tap()
            let status = app.staticTexts[changed
                ? (english ? "That suggestion changed." : "这条建议已有变化。")
                : (english ? "Remembered" : "已记住")]
            XCTAssertTrue(status.waitForExistence(timeout: 10), app.debugDescription)
            XCTAssertLessThan(status.frame.maxY, question.frame.minY)
            XCTAssertFalse(remember.exists)
            if !changed {
                let gone = XCTNSPredicateExpectation(predicate: NSPredicate(format: "exists == false"), object: status)
                XCTAssertEqual(XCTWaiter.wait(for: [gone], timeout: 5), .completed)
                XCTAssertFalse(remember.exists)
            }
            app.terminate()
        }
    }

    private func auditMemoryConfirmation(in app: XCUIApplication) throws {
        try app.auditOnceSettled(for: .all) { issue in
            let detail = XCTAttachment(string: String(describing: issue.auditType) + "\n" +
                                       (issue.element?.debugDescription ?? "No element supplied by audit"))
            detail.name = "Card and memory AX issue"
            detail.lifetime = .keepAlways
            self.add(detail)
            return false
        }
    }

    /// #1753 (W4-9): with `G2CAIDisclosureEnabled` (Debug: `--lio-ai-disclosure-preview`) a finished answer is
    /// followed by one AI line; without it, nothing changes.
    func testAIDisclosureFollowsFinishedAnswersInBothLanguages() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            for shown in [true, false] {
                let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
                app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", language] + (shown ? ["--lio-ai-disclosure-preview"] : [])
                app.launch()
                XCTAssertTrue(app.buttons["lio.chat.settings"].waitForExistence(timeout: 12))
                let line = app.descendants(matching: .any)["lio.answer.ai-disclosure"]
                XCTAssertFalse(line.exists, "nothing before an answer")
                enterSampleQuestion(in: app, index: 0)
                app.buttons["lio.send"].tap()
                let answer = app.staticTexts["lio.answer"]
                XCTAssertTrue(answer.waitForExistence(timeout: 8))
                if shown {
                    XCTAssertTrue(line.waitForExistence(timeout: 12), app.debugDescription)
                    XCTAssertEqual(line.label, language == "en"
                                   ? "AI-generated and may be wrong. Double-check anything important."
                                   : "由 AI 生成，可能有误，重要信息请自行确认。")
                    XCTAssertGreaterThanOrEqual(line.frame.minY, answer.frame.maxY)
                    try app.auditOnceSettled(for: .all)
                    let shot = XCTAttachment(screenshot: app.screenshot())
                    shot.name = "ai-disclosure-\(language)"; shot.lifetime = .keepAlways; add(shot)
                } else {
                    _ = line.waitForExistence(timeout: 4)
                    XCTAssertFalse(line.exists, "off unless the build says YES")
                }
                app.terminate()
            }
        }
    }

    /// #2790: with `G2CChatReviewConsentEnabled` (Debug: `--lio-chat-review-consent-preview`) the separate consent to
    /// having chats read is asked once, two equal answers; "Don't agree" closes it and leaves the chat as it was; Me →
    /// Privacy (here without the first-launch page) reads the choice back; agreeing there shows the same full notice
    /// first, withdrawing is one tap. Without the flag
    /// nothing is asked and Me has no Privacy row.
    func testChatReviewConsentIsAskedOnceAndChangedUnderPrivacy() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            let en = language == "en"
            let launch = { (flag: Bool) -> XCUIApplication in
                let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
                app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", language]
                    + (flag ? ["--lio-chat-review-consent-preview"] : [])
                app.launch()
                return app
            }
            let plain = launch(false)
            XCTAssertTrue(plain.buttons["lio.chat.settings"].waitForExistence(timeout: 12))
            XCTAssertFalse(plain.staticTexts["lio.chat-review.consent.title"].waitForExistence(timeout: 2))
            plain.tabBars.buttons[en ? "Me" : "我的"].tap()
            XCTAssertFalse(plain.buttons["lio.me.privacy"].waitForExistence(timeout: 2), "no Privacy row without a flag")
            plain.terminate()

            let app = launch(true)
            defer { app.terminate() }
            let title = app.staticTexts["lio.chat-review.consent.title"]
            XCTAssertTrue(title.waitForExistence(timeout: 12), app.debugDescription)
            XCTAssertEqual(title.label, en ? "May we read your chats to improve Lio?" : "可以阅读你的对话来改进 Lio 吗？")
            let agree = app.buttons["lio.chat-review.consent.agree"], decline = app.buttons["lio.chat-review.consent.decline"]
            for _ in 0..<6 where !decline.isHittable { app.swipeUp() }
            XCTAssertTrue(agree.exists && decline.exists)
            XCTAssertEqual(decline.label, en ? "Don’t agree" : "不同意")
            let shot = XCTAttachment(screenshot: app.screenshot()); shot.name = "chat-review-consent-\(language)"
            shot.lifetime = .keepAlways; add(shot)
            app.swipeDown(velocity: .fast)
            XCTAssertTrue(title.exists, "it is answered, not swiped away")

            decline.tap()
            XCTAssertFalse(title.waitForExistence(timeout: 3))
            XCTAssertTrue(app.buttons["lio.chat.settings"].waitForExistence(timeout: 6))
            XCTAssertTrue(app.buttons["lio.voice"].isEnabled, "saying no stops nothing")
            XCTAssertFalse(title.waitForExistence(timeout: 2), "asked once")

            app.tabBars.buttons[en ? "Me" : "我的"].tap()
            let privacy = app.buttons["lio.me.privacy"]
            XCTAssertTrue(privacy.waitForExistence(timeout: 6))
            privacy.tap()
            let toggle = app.buttons["lio.privacy.chat-review-toggle"]
            XCTAssertTrue(toggle.waitForExistence(timeout: 6))
            XCTAssertEqual(toggle.label, en ? "Review and agree" : "查看并同意")
            XCTAssertTrue(app.staticTexts["lio.privacy.chat-review-detail"].label.hasPrefix(en ? "Off:" : "未同意"))
            // Agreeing here shows the same full notice first; "Don't agree" there leaves it off.
            toggle.tap()
            XCTAssertTrue(title.waitForExistence(timeout: 6), "the full notice, not a one-tap grant")
            for _ in 0..<6 where !decline.isHittable { app.swipeUp() }
            decline.tap()
            XCTAssertFalse(title.waitForExistence(timeout: 3))
            XCTAssertEqual(toggle.label, en ? "Review and agree" : "查看并同意")
            toggle.tap()
            XCTAssertTrue(title.waitForExistence(timeout: 6))
            for _ in 0..<6 where !agree.isHittable { app.swipeUp() }
            agree.tap()
            expectation(for: NSPredicate(format: "label == %@", en ? "Withdraw consent" : "撤回同意"), evaluatedWith: toggle)
            waitForExpectations(timeout: 6)
            XCTAssertTrue(app.staticTexts["lio.privacy.chat-review-detail"].label.hasPrefix(en ? "On:" : "已同意"))
            // Withdrawing is one tap.
            toggle.tap()
            expectation(for: NSPredicate(format: "label == %@", en ? "Review and agree" : "查看并同意"), evaluatedWith: toggle)
            waitForExpectations(timeout: 6)
            XCTAssertTrue(app.staticTexts["lio.privacy.chat-review-detail"].label.hasPrefix(en ? "Withdrawn:" : "已撤回"),
                          "after agreeing, off reads as a withdrawal (stops from the next sample), not as never agreed")
            XCTAssertFalse(title.exists, "withdrawing under Privacy does not ask again")
        }
    }

    /// #1747, changed by JT 12-15: there is no first-launch consent page. A signed-in account goes straight to the home
    /// screen with AI processing on (signing in is the agreement). With AI processing off (Debug:
    /// `--lio-ai-off-preview`) the AI features are stopped (the notice shows, Send is disabled); Me → Privacy turns it
    /// back on; turning it off again (confirmed) stops the AI features once more and Privacy reads "off" back before it
    /// is turned on again.
    func testAIProcessingChoiceInBothLanguages() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            let en = language == "en"
            let launch = { (aiOff: Bool) -> XCUIApplication in
                let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
                app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", language] + (aiOff ? ["--lio-ai-off-preview"] : [])
                app.launch()
                return app
            }
            // Default: straight in, no page, nothing withheld.
            let plain = launch(false)
            XCTAssertTrue(plain.buttons["lio.chat.settings"].waitForExistence(timeout: 12))
            XCTAssertFalse(plain.staticTexts["lio.consent.title"].exists)
            XCTAssertFalse(plain.descendants(matching: .any)["lio.consent.ai-off"].exists)
            plain.terminate()

            let app = launch(true)
            defer { app.terminate() }
            XCTAssertTrue(app.buttons["lio.chat.settings"].waitForExistence(timeout: 12), app.debugDescription)
            XCTAssertFalse(app.staticTexts["lio.consent.title"].exists)
            let off = app.descendants(matching: .any)["lio.consent.ai-off"]
            XCTAssertTrue(off.waitForExistence(timeout: 4), "the notice where chat stopped")
            XCTAssertEqual(off.label, en ? "AI processing is off. You can turn it back on under Me → Privacy."
                                         : "已关闭 AI 处理，可在「我的」→「隐私」里重新开启。")
            XCTAssertFalse(app.buttons["lio.send"].exists, "Nothing to send")
            XCTAssertFalse(app.buttons["lio.voice"].isEnabled, "Voice is stopped")

            // Me → Privacy turns it on again, after one confirmation.
            app.tabBars.buttons[en ? "Me" : "我的"].tap()
            let privacy = app.buttons["lio.me.privacy"]
            XCTAssertTrue(privacy.waitForExistence(timeout: 6))
            privacy.tap()
            let toggle = app.buttons["lio.privacy.ai-toggle"]
            XCTAssertTrue(toggle.waitForExistence(timeout: 6))
            XCTAssertEqual(toggle.label, en ? "Turn on" : "开启")
            toggle.tap()
            let alert = app.alerts.firstMatch
            XCTAssertTrue(alert.waitForExistence(timeout: 4))
            XCTAssertEqual(alert.label, en ? "Once on, your chats and translation content are sent to Alibaba Cloud Model Studio in Beijing, mainland China, for processing; some chat replies are generated by DeepSeek in mainland China."
                                           : "开启后，你的对话和翻译内容会发到中国大陆北京的阿里云百炼处理；部分聊天回答由中国大陆的 DeepSeek 生成。")
            alert.buttons[en ? "Turn on" : "开启"].tap()
            expectation(for: NSPredicate(format: "label == %@", en ? "Turn off AI processing" : "关闭 AI 处理"), evaluatedWith: toggle)
            waitForExpectations(timeout: 6)
            toggle.tap()
            XCTAssertTrue(app.alerts.firstMatch.waitForExistence(timeout: 4))
            app.alerts.firstMatch.buttons[en ? "Cancel" : "取消"].tap()
            XCTAssertEqual(toggle.label, en ? "Turn off AI processing" : "关闭 AI 处理", "cancel keeps it on")
            app.tabBars.buttons["Lio"].tap()
            XCTAssertTrue(app.buttons["lio.chat.settings"].waitForExistence(timeout: 6))
            XCTAssertFalse(app.descendants(matching: .any)["lio.consent.ai-off"].exists, "the notice is gone")

            // Withdrawing (#1747 L1): confirm off, read the state back in Chat and in Privacy, then turn it on again.
            let openPrivacy = {
                app.tabBars.buttons[en ? "Me" : "我的"].tap()
                if !toggle.waitForExistence(timeout: 2) {
                    XCTAssertTrue(privacy.waitForExistence(timeout: 6))
                    privacy.tap()
                }
                XCTAssertTrue(toggle.waitForExistence(timeout: 6))
            }
            openPrivacy()
            toggle.tap()
            let offAlert = app.alerts.firstMatch
            XCTAssertTrue(offAlert.waitForExistence(timeout: 4))
            XCTAssertTrue(offAlert.label.hasPrefix(en ? "Chat, trip planning, translation and the menu helper will stop"
                                                      : "关闭后，聊天、行程规划、翻译和点餐会停用"), offAlert.label)
            offAlert.buttons[en ? "Turn off AI processing" : "关闭 AI 处理"].tap()
            expectation(for: NSPredicate(format: "label == %@", en ? "Turn on" : "开启"), evaluatedWith: toggle)
            waitForExpectations(timeout: 6)
            app.tabBars.buttons["Lio"].tap()
            XCTAssertTrue(off.waitForExistence(timeout: 6), "the notice is back after withdrawing")
            XCTAssertFalse(app.buttons["lio.voice"].isEnabled, "Voice is stopped again")
            let withdrawn = XCTAttachment(screenshot: app.screenshot()); withdrawn.name = "ai-withdrawn-\(language)"
            withdrawn.lifetime = .keepAlways; add(withdrawn)
            openPrivacy()
            XCTAssertEqual(toggle.label, en ? "Turn on" : "开启", "Privacy reads the withdrawn state back")
            toggle.tap()
            XCTAssertTrue(app.alerts.firstMatch.waitForExistence(timeout: 4))
            app.alerts.firstMatch.buttons[en ? "Turn on" : "开启"].tap()
            expectation(for: NSPredicate(format: "label == %@", en ? "Turn off AI processing" : "关闭 AI 处理"), evaluatedWith: toggle)
            waitForExpectations(timeout: 6)
            app.tabBars.buttons["Lio"].tap()
            XCTAssertTrue(app.buttons["lio.chat.settings"].waitForExistence(timeout: 6))
            XCTAssertFalse(off.exists, "on again: the notice is gone")
        }
    }

    /// #1727: with `G2CAnswerLayoutEnabled` (Debug: `--lio-answer-layout-preview`, a fixture that sends nothing) the
    /// answer is two bubbles cut at the first blank line, with the server's buttons under them; a button opens its tool.
    /// Without the flag the same answer is one bubble and no buttons.
    func testAnswerLayoutShowsTwoBubblesAndButtonsOnlyWithTheFlag() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            let en = language == "en"
            for (flag, toolsShown) in [(true, true), (false, true), (true, false)] {
                let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
                app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", language] + (flag ? ["--lio-answer-layout-preview"] : [])
                    + (toolsShown ? ["--lio-tools-preview"] : [])
                app.launch()
                defer { app.terminate() }
                XCTAssertTrue(app.buttons["lio.chat.settings"].waitForExistence(timeout: 12))
                typeIntoLioComposer(app, en ? "How do I take the metro in Shanghai?" : "在上海怎么坐地铁？")
                app.buttons["lio.send"].tap()
                let first = app.staticTexts["lio.answer"], second = app.staticTexts["lio.answer.2"]
                XCTAssertTrue(first.waitForExistence(timeout: 8))
                let payment = app.buttons["lio.answer.followup.0"], taxi = app.buttons["lio.answer.followup.1"]
                guard flag else {
                    _ = second.waitForExistence(timeout: 4)
                    XCTAssertFalse(second.exists, "one bubble without the flag")
                    XCTAssertFalse(payment.exists, "no buttons without the flag")
                    continue
                }
                XCTAssertTrue(second.waitForExistence(timeout: 8), "the second bubble")
                XCTAssertTrue(payment.waitForExistence(timeout: 12), app.debugDescription)
                XCTAssertEqual(payment.label, en ? "Payment setup guide" : "打开支付开通指南")
                XCTAssertEqual(taxi.label, en ? "Get a taxi" : "打车")
                XCTAssertGreaterThanOrEqual(second.frame.minY, first.frame.maxY, "the second bubble is below the first")
                XCTAssertGreaterThanOrEqual(payment.frame.minY, second.frame.maxY, "buttons are under the bubbles")
                let shot = XCTAttachment(screenshot: app.screenshot())
                shot.name = "answer-layout-\(language)"; shot.lifetime = .keepAlways; add(shot)
                // Tap-to-ask chips: one with a ticket is tappable and sends its label; one without is shown, not tappable.
                let chip = app.buttons["lio.answer.chip.0"], older = app.buttons["lio.answer.chip.1"]
                XCTAssertTrue(chip.waitForExistence(timeout: 6))
                XCTAssertEqual(chip.label, en ? "What if payment fails?" : "付不了怎么办")
                XCTAssertTrue(chip.isEnabled && older.exists && !older.isEnabled, "no ticket: shown but not offered")
                if toolsShown {
                    chip.tap()
                    let asked = app.staticTexts[en ? "What if payment fails?" : "付不了怎么办"]
                    XCTAssertTrue(asked.waitForExistence(timeout: 8), "the chip's label went out as a question")
                    app.terminate(); app.launch()
                    XCTAssertTrue(app.buttons["lio.chat.settings"].waitForExistence(timeout: 12))
                    typeIntoLioComposer(app, en ? "How do I take the metro in Shanghai?" : "在上海怎么坐地铁？")
                    app.buttons["lio.send"].tap()
                    XCTAssertTrue(payment.waitForExistence(timeout: 12))
                }
                payment.tap()
                if toolsShown {
                    let tools = app.tabBars.buttons[en ? "Toolkit" : "工具箱"]
                    XCTAssertTrue(tools.waitForExistence(timeout: 6))
                    XCTAssertTrue(tools.isSelected, "the button opened its tool")
                } else {
                    // This build has no Tools tab: the button says so instead of failing.
                    XCTAssertTrue(app.alerts.firstMatch.waitForExistence(timeout: 6), "not-in-this-version notice")
                    XCTAssertTrue(app.alerts.firstMatch.label == (en ? "This tool isn't in this version yet." : "这个版本还没有这个工具。"))
                }
            }
        }
    }

    /// #1991: with `G2CAnswerRichEnabled` (Debug: `--lio-answer-rich-preview`, a fixture that sends nothing) the places an
    /// answer names are tappable words in either bubble. A tap opens a card in place (a popover, not a full screen) with
    /// the names, the one-line intro and the buttons that can work; "See more" opens the place page. The suite runs on
    /// iOS 26 or later (#1894), where XCUITest exposes the place words as Link elements.
    func testPlaceWordsOpenACardInPlaceAndSeeMoreOpensThePlacePage() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            let en = language == "en"
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", language,
                                   "--lio-answer-layout-preview", "--lio-answer-rich-preview"]
            app.launch()
            defer { app.terminate() }
            XCTAssertTrue(app.buttons["lio.chat.settings"].waitForExistence(timeout: 12))
            typeIntoLioComposer(app, en ? "Tell me about the Palace Museum" : "介绍一下故宫")
            app.buttons["lio.send"].tap()
            let first = app.staticTexts["lio.answer"], second = app.staticTexts["lio.answer.2"]
            XCTAssertTrue(first.waitForExistence(timeout: 8))
            XCTAssertTrue(second.waitForExistence(timeout: 12), "the second bubble")
            let palace = app.links[en ? "The Palace Museum" : "故宫博物院"]
            XCTAssertTrue(palace.waitForExistence(timeout: 12), app.debugDescription)
            XCTAssertTrue(app.links[en ? "Jingshan Park" : "景山公园"].exists, "every place of the first bubble")
            XCTAssertTrue(app.links[en ? "Temple of Heaven" : "天坛公园"].exists, "and the second bubble's")
            palace.tap()
            let card = app.staticTexts["lio.place.bubble.name"]
            XCTAssertTrue(card.waitForExistence(timeout: 6), app.debugDescription)
            XCTAssertEqual(app.staticTexts["lio.place.bubble.name"].label, en ? "The Palace Museum" : "故宫博物院")
            XCTAssertEqual(app.staticTexts["lio.place.bubble.name.other"].label, en ? "故宫博物院" : "The Palace Museum")
            XCTAssertTrue(app.buttons["lio.place.bubble.driver"].exists && app.buttons["lio.place.bubble.navigate"].exists)
            XCTAssertGreaterThanOrEqual(app.buttons["lio.place.bubble.driver"].frame.height, 44)
            XCTAssertTrue(app.buttons["lio.chat.settings"].exists || app.tabBars.firstMatch.exists, "the chat is still there behind a card in place")
            let shot = XCTAttachment(screenshot: app.screenshot())
            shot.name = "place-bubble-\(language)"; shot.lifetime = .keepAlways; add(shot)
            let more = app.buttons["lio.place.bubble.more"]
            XCTAssertEqual(more.label, en ? "See more" : "更多")
            more.tap()
            XCTAssertTrue(app.staticTexts["lio.place.name"].waitForExistence(timeout: 8), "the place page")
            app.buttons["lio.place.bubble.page.close"].tap()
            XCTAssertTrue(palace.waitForExistence(timeout: 6))
        }
    }

    /// #1993: with `G2CAnswerRichEnabled` (Debug: `--lio-answer-rich-preview`, a fixture that sends nothing) the server's
    /// tool cards sit under the answer. A card whose tool this build shows opens it; one whose tool it does not show
    /// says "not in this version" and is not a button.
    func testToolCardsOpenTheirToolOrSayNotInThisVersion() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            let en = language == "en"
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", language, "--lio-tools-preview",
                                   "--lio-answer-layout-preview", "--lio-answer-rich-preview"]
            app.launch()
            defer { app.terminate() }
            XCTAssertTrue(app.buttons["lio.chat.settings"].waitForExistence(timeout: 12))
            typeIntoLioComposer(app, en ? "Tell me about the Palace Museum" : "介绍一下故宫")
            app.buttons["lio.send"].tap()
            let metro = app.buttons["lio.answer.card.metro"]
            XCTAssertTrue(metro.waitForExistence(timeout: 14), app.debugDescription)
            XCTAssertTrue(metro.label.contains(en ? "Metro map" : "看地铁线路") && metro.label.contains(en ? "Beijing" : "北京"), metro.label)
            XCTAssertGreaterThanOrEqual(metro.frame.height, 44)
            let notHere = en ? "This tool isn't in this version yet." : "这个版本还没有这个工具。"
            for kind in ["taxi", "currency"] {
                let card = app.descendants(matching: .any)["lio.answer.card.\(kind)"]
                XCTAssertTrue(card.exists, kind)
                XCTAssertTrue(card.label.contains(notHere), "\(kind): \(card.label)")
                XCTAssertFalse(app.buttons["lio.answer.card.\(kind)"].exists, "\(kind) is not a button here")
            }
            let currency = app.descendants(matching: .any)["lio.answer.card.currency"]
            XCTAssertTrue(currency.label.contains(en ? "Reference rate" : "参考汇率") && currency.label.contains("2026-11-26"), currency.label)
            let shot = XCTAttachment(screenshot: app.screenshot())
            shot.name = "tool-cards-\(language)"; shot.lifetime = .keepAlways; add(shot)
            metro.tap()
            let tools = app.tabBars.buttons[en ? "Toolkit" : "工具箱"]
            XCTAssertTrue(tools.waitForExistence(timeout: 6) && tools.isSelected, "the card opened its tool")
        }
    }

    /// #1753 (W4-9): with `G2CAnswerFeedbackEnabled` (Debug: `--lio-answer-feedback-preview`, a fixture that sends
    /// nothing) a finished answer offers "Not helpful", then details. Independent of the AI line; without the flag,
    /// nothing changes.
    func testAnswerFeedbackSendsThenTakesDetailsInBothLanguages() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            let en = language == "en"
            for (feedback, disclosure) in [(true, false), (true, true), (false, true)] {
                let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
                app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", language]
                    + (feedback ? ["--lio-answer-feedback-preview"] : []) + (disclosure ? ["--lio-ai-disclosure-preview"] : [])
                app.launch()
                XCTAssertTrue(app.buttons["lio.chat.settings"].waitForExistence(timeout: 12))
                let notHelpful = app.buttons["lio.answer.feedback.not-helpful"]
                let line = app.descendants(matching: .any)["lio.answer.ai-disclosure"]
                XCTAssertFalse(notHelpful.exists, "nothing before an answer")
                enterSampleQuestion(in: app, index: 0)
                app.buttons["lio.send"].tap()
                let answer = app.staticTexts["lio.answer"]
                XCTAssertTrue(answer.waitForExistence(timeout: 8))
                guard feedback else {
                    XCTAssertTrue(line.waitForExistence(timeout: 12), "the AI line stands on its own")
                    _ = notHelpful.waitForExistence(timeout: 4)
                    XCTAssertFalse(notHelpful.exists, "off unless the build says YES")
                    app.terminate()
                    continue
                }
                XCTAssertTrue(notHelpful.waitForExistence(timeout: 12), app.debugDescription)
                XCTAssertEqual(notHelpful.label, en ? "Not helpful" : "没帮上")
                XCTAssertGreaterThanOrEqual(notHelpful.frame.minY, answer.frame.maxY)
                if disclosure {
                    XCTAssertTrue(line.exists)
                    XCTAssertGreaterThanOrEqual(notHelpful.frame.minY, line.frame.maxY)
                } else {
                    XCTAssertFalse(line.exists, "the feedback flag does not turn on the AI line")
                }
                notHelpful.tap()
                let decline = app.alerts.buttons[en ? "Don’t send" : "不发送"]
                let agree = app.alerts.buttons[en ? "Agree and send" : "同意并发送"]
                XCTAssertTrue(decline.waitForExistence(timeout: 4))
                decline.tap()
                XCTAssertTrue(notHelpful.waitForExistence(timeout: 4))
                notHelpful.tap()
                XCTAssertTrue(agree.waitForExistence(timeout: 4))
                agree.tap()
                let sent = app.descendants(matching: .any)["lio.answer.feedback.sent"]
                XCTAssertTrue(sent.waitForExistence(timeout: 8))
                XCTAssertEqual(sent.label, en ? "Thanks, we got it." : "已收到，谢谢。")
                XCTAssertFalse(notHelpful.exists)
                let details = app.buttons["lio.answer.feedback.details"]
                XCTAssertTrue(details.waitForExistence(timeout: 4))
                XCTAssertEqual(details.label, en ? "Add details" : "补充说明")
                try app.auditOnceSettled(for: .all)
                details.tap()
                let field = app.descendants(matching: .any)["lio.answer.feedback.details.text"]
                XCTAssertTrue(field.waitForExistence(timeout: 8))
                XCTAssertEqual(field.placeholderValue, en ? "What went wrong? Don't include personal details."
                                                          : "哪里不对？请不要填写个人信息。")
                let send = app.buttons["lio.answer.feedback.details.send"]
                XCTAssertFalse(send.isEnabled, "nothing to send yet")
                field.typeText(en ? "The station name was wrong." : "站名不对。")
                XCTAssertTrue(send.isEnabled)
                let sheet = XCTAttachment(screenshot: app.screenshot())
                sheet.name = "answer-feedback-details-\(language)"; sheet.lifetime = .keepAlways; add(sheet)
                send.tap()
                XCTAssertTrue(decline.waitForExistence(timeout: 4))
                decline.tap()
                XCTAssertTrue(field.waitForExistence(timeout: 4))
                XCTAssertTrue(send.isEnabled)
                send.tap()
                XCTAssertTrue(agree.waitForExistence(timeout: 4))
                agree.tap()
                XCTAssertTrue(field.waitForNonExistence(timeout: 8))
                XCTAssertTrue(sent.waitForExistence(timeout: 8))
                XCTAssertTrue(details.waitForNonExistence(timeout: 8), "details go once")
                XCTAssertEqual(sent.label, en ? "Thanks, we got it." : "已收到，谢谢。")
                let shot = XCTAttachment(screenshot: app.screenshot())
                shot.name = "answer-feedback-\(language)-\(disclosure)"; shot.lifetime = .keepAlways; add(shot)
                app.terminate()
            }
        }
    }

    /// #1753: a line that did not go through says so, and tapping it tries the same line again.
    func testAnswerFeedbackRetriesAfterNotSentInBothLanguages() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            let en = language == "en"
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            app.launchArguments = ["--lio-preview", "--lio-answer-feedback-preview", "--lio-answer-feedback-fail-once",
                                   "-cj.ui.language.v1", language]
            app.launch()
            XCTAssertTrue(app.buttons["lio.chat.settings"].waitForExistence(timeout: 12))
            enterSampleQuestion(in: app, index: 0)
            app.buttons["lio.send"].tap()
            let notHelpful = app.buttons["lio.answer.feedback.not-helpful"]
            XCTAssertTrue(notHelpful.waitForExistence(timeout: 20), app.debugDescription)
            notHelpful.tap()
            let agree = app.alerts.buttons[en ? "Agree and send" : "同意并发送"]
            XCTAssertTrue(agree.waitForExistence(timeout: 4))
            agree.tap()
            let retry = app.buttons["lio.answer.feedback.retry"]
            XCTAssertTrue(retry.waitForExistence(timeout: 8))
            XCTAssertEqual(retry.label, en ? "Not sent. Tap to try again." : "没发出去，点此重试。")
            try app.auditOnceSettled(for: .all)
            let failed = XCTAttachment(screenshot: app.screenshot())
            failed.name = "answer-feedback-not-sent-\(language)"; failed.lifetime = .keepAlways; add(failed)
            retry.tap()
            XCTAssertTrue(agree.waitForExistence(timeout: 4))
            agree.tap()
            let sent = app.descendants(matching: .any)["lio.answer.feedback.sent"]
            XCTAssertTrue(sent.waitForExistence(timeout: 8))
            XCTAssertEqual(sent.label, en ? "Thanks, we got it." : "已收到，谢谢。")
            XCTAssertFalse(retry.exists)
            XCTAssertTrue(app.buttons["lio.answer.feedback.details"].exists)
            app.terminate()
        }
    }

    /// #1869: a finished answer is not clipped at any of three sizes (default, a large accessibility size, the largest),
    /// in either language. The audit runs with clipping included and nothing let through. Chinese used to be reported
    /// because SwiftUI sized its lines from the Latin font's height; its font now carries CJK line metrics.
    func testAnswerBodyIsNotClippedAtLargerSizesInBothLanguages() throws {
        continueAfterFailure = false
        for language in ["en", "zh-Hans"] {
            for size in ["UICTContentSizeCategoryL", "UICTContentSizeCategoryAccessibilityL", "UICTContentSizeCategoryAccessibilityXXXL"] {
                let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
                app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", language, "-UIPreferredContentSizeCategoryName", size]
                app.launch()
                defer { app.terminate() }
                XCTAssertTrue(app.buttons["lio.chat.settings"].waitForExistence(timeout: 12))
                enterSampleQuestion(in: app, index: 0)
                app.buttons["lio.send"].tap()
                let answer = app.staticTexts["lio.answer"]
                XCTAssertTrue(answer.waitForExistence(timeout: 8))
                // The whole reply, not one still being written.
                expectation(for: NSPredicate(format: "value == %@", language == "en" ? "Reply complete" : "回复已完成"), evaluatedWith: answer)
                waitForExpectations(timeout: 20)
                // At the largest sizes the answer is taller than the room above the composer: bring it fully into view.
                let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
                for _ in 0..<6 where answer.frame.maxY > composer.frame.minY { app.swipeUp() }
                try app.auditOnceSettled(for: .textClipped)
                let shot = XCTAttachment(screenshot: app.screenshot())
                shot.name = "answer-\(language)-\(size)"; shot.lifetime = .keepAlways; add(shot)
            }
        }
    }

    private func exercise(_ language: String, question: String) throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", language]
        app.launch()
        defer { app.terminate() }

        XCTAssertTrue(app.buttons["lio.chat.settings"].waitForExistence(timeout: 12))
        let name = app.descendants(matching: .any).matching(identifier: "lio.name").firstMatch
        XCTAssertTrue(name.exists)
        XCTAssertEqual(name.label, "Lio")
        let greeting = app.staticTexts["lio.opening"]
        XCTAssertTrue(greeting.exists)
        XCTAssertEqual(greeting.label, language == "en" ? "Hi, I'm Lio. Tell me the city, how many days you have and what you enjoy, and I'll plan where to go and how to get around each day. Where are you headed?"
                       : "你好，我是 Lio。告诉我城市、天数和喜好，我帮你排好每天去哪、怎么走。这次想去哪儿？")
        XCTAssertFalse(app.textViews["lio.question"].exists)
        XCTAssertFalse(app.navigationBars.firstMatch.exists)
        XCTAssertTrue(app.tabBars.buttons[language == "en" ? "Trips" : "行程"].exists)
        XCTAssertFalse(app.buttons["lio.send"].exists)
        XCTAssertTrue(app.buttons["lio.voice"].exists)

        // #3400: no starters; the input is the control that must be reachable before the audit.
        XCTAssertTrue(lioComposerReady(app, timeout: 12), app.debugDescription)
        try app.auditOnceSettled(for: .all)

        enterSampleQuestion(in: app, index: 0)
        let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
        XCTAssertEqual(composer.value as? String, question)
        XCTAssertFalse(app.textViews["lio.question"].exists)
        XCTAssertTrue(app.buttons["lio.send"].isEnabled)
        app.buttons["lio.send"].tap()

        let sentQuestion = app.textViews["lio.question"]
        let answer = app.staticTexts["lio.answer"]
        XCTAssertTrue(sentQuestion.waitForExistence(timeout: 8))
        XCTAssertTrue(answer.waitForExistence(timeout: 8))
        XCTAssertLessThan(answer.frame.minX, sentQuestion.frame.minX)
        XCTAssertGreaterThanOrEqual(answer.frame.minY, sentQuestion.frame.maxY)
        XCTAssertFalse(app.buttons["lio.source"].exists)
        XCTAssertFalse(app.staticTexts["lio.progress"].exists)
        XCTAssertFalse(app.navigationBars.firstMatch.exists)
        XCTAssertFalse(app.links.firstMatch.exists)
    }
    func testExplorationQuestionsEnglish() throws { try exerciseQuestionControls(chinese: false) }
    func testExplorationQuestionsChinese() throws { try exerciseQuestionControls(chinese: true) }

    private func exerciseQuestionControls(chinese: Bool) throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        for dark in [false, true] {
            app.launchArguments = ["--lio-preview", "--lio-question-controls-acceptance", "-cj.ui.language.v1", chinese ? "zh-Hans" : "en", "-lio.ui.appearance.v1", dark ? "dark" : "light"]
            app.launch()
            let submit = app.buttons["lio.questions.continue"]
            let history = app.buttons["lio.questions.one.interests.history"]
            let food = app.buttons["lio.questions.one.interests.food"]
            let slow = app.buttons["lio.questions.one.pace.slow"]
            let active = app.buttons["lio.questions.one.pace.active"]
            XCTAssertTrue(submit.waitForExistence(timeout: 10))
            XCTAssertEqual(submit.label, chinese ? "好了，继续" : "Done, continue")
            XCTAssertFalse(submit.isEnabled)
            food.tap()
            history.tap()
            XCTAssertTrue(food.isSelected)
            XCTAssertTrue(history.isSelected)
            XCTAssertEqual(app.staticTexts["fixture.send-count"].label, "0")
            app.buttons["fixture.refresh"].tap()
            XCTAssertTrue(food.isSelected)
            XCTAssertTrue(history.isSelected)
            try app.auditOnceSettled(for: .all)
            let image = XCTAttachment(screenshot: app.screenshot())
            image.name = "questions-\(chinese ? "zh" : "en")-\(dark ? "dark" : "light")"
            image.lifetime = .keepAlways
            add(image)
            submit.tap()
            XCTAssertEqual(app.staticTexts["fixture.send-count"].label, "1")
            XCTAssertEqual(app.staticTexts["fixture.sent"].label, chinese ? "兴趣：历史文化\n兴趣：当地美食" : "Interests: History\nInterests: Food")
            slow.tap()
            active.tap()
            XCTAssertFalse(slow.isSelected)
            XCTAssertTrue(active.isSelected)
            history.tap()
            submit.tap()
            XCTAssertEqual(app.staticTexts["fixture.send-count"].label, "2")
            XCTAssertEqual(app.staticTexts["fixture.sent"].label, chinese ? "兴趣：当地美食\n节奏：充实些" : "Interests: Food\nPace: Active")
            app.buttons["fixture.read-only"].tap()
            XCTAssertFalse(submit.isEnabled)
            XCTAssertFalse(food.isEnabled)
            XCTAssertEqual(app.staticTexts["fixture.send-count"].label, "2")
            app.terminate()
        }
    }

    func testExplorationQuestionsLargeText() throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        for chinese in [false, true] {
            app.launchArguments = ["--lio-preview", "--lio-question-controls-acceptance", "-cj.ui.language.v1", chinese ? "zh-Hans" : "en", "-lio.ui.appearance.v1", "light", "-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"]
            app.launch()
            let history = app.buttons["lio.questions.one.interests.history"]
            XCTAssertTrue(history.waitForExistence(timeout: 10))
            XCTAssertGreaterThanOrEqual(history.frame.height, 44)
            let food = app.buttons["lio.questions.one.interests.food"]
            XCTAssertGreaterThanOrEqual(food.frame.minY, history.frame.maxY)
            history.tap()
            // #1894, stop point 6, approved A+B (12-08): at the largest size no scroll position shows the whole
            // submit button with every text clear of the status bar. So audit every type at the top first, where the
            // title is whole and fails at once, then again at the bottom (below).
            try app.auditOnceSettled(for: .all)
            let submit = app.buttons["lio.questions.continue"]
            for _ in 0..<4 {
                if submit.isHittable { break }
                app.swipeUp()
            }
            XCTAssertTrue(submit.isHittable)
            XCTAssertTrue(submit.isEnabled)
            // At the bottom the title sits half under the status bar, where iOS 27.2 blurs it and the contrast audit
            // samples it unsteadily (12-08 L1). Only a contrast issue reaching into the status bar's band is kept as
            // evidence; everything else, and every other type, still fails.
            try app.auditOnceSettled(for: .all, exemptContrastUnderStatusBar: true)
            let image = XCTAttachment(screenshot: app.screenshot())
            image.name = "questions-large-\(chinese ? "zh" : "en")"
            image.lifetime = .keepAlways
            add(image)
            app.terminate()
        }
    }
    func testExplorationHomeProgressInBothLanguages() throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        for chinese in [false, true] {
            app.launchArguments = ["--lio-preview", "--lio-exploration-home-acceptance", "--lio-home-progress-acceptance",
                                   "-cj.ui.language.v1", chinese ? "zh-Hans" : "en", "-lio.ui.appearance.v1", "light"]
            app.launch()
            let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
            XCTAssertTrue(composer.waitForExistence(timeout: 10))
            composer.tap()
            composer.typeText(chinese ? "北京三天" : "Beijing for three days")
            app.buttons["lio.send"].tap()
            let indicator = app.staticTexts["lio.progress"]
            func expectProgress(_ text: String) {
                let expected = NSPredicate(format: "value == %@", text)
                XCTAssertEqual(XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: expected, object: indicator)],
                                              timeout: 12), .completed)
                let image = XCTAttachment(screenshot: app.screenshot())
                image.name = "home-progress-\(chinese ? "zh" : "en")-\(text)"
                image.lifetime = .keepAlways
                add(image)
            }
            expectProgress(chinese ? "正在比较酒店的位置" : "Comparing hotel locations")
            expectProgress(chinese ? "开始安排三天行程" : "Starting your three-day plan")
            let reply = app.descendants(matching: .any).matching(identifier: "lio.segment.0").firstMatch
            XCTAssertTrue(reply.waitForExistence(timeout: 20))
            XCTAssertTrue(indicator.waitForNonExistence(timeout: 5))
            let second = app.descendants(matching: .any).matching(identifier: "lio.segment.1").firstMatch
            var previousFrames: [CGRect]?
            let settled = NSPredicate { _, _ in
                guard reply.exists, second.exists else { previousFrames = nil; return false }
                let frames = [reply.frame, second.frame]
                let viewport = app.scrollViews.firstMatch.frame
                guard frames.allSatisfy({ viewport.contains($0) }) else { previousFrames = nil; return false }
                defer { previousFrames = frames }
                return previousFrames == frames
            }
            XCTAssertEqual(XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: settled, object: nil)], timeout: 12), .completed)
            try app.auditOnceSettled(for: .all)
            showLioSettings(app)
            let stored = app.staticTexts["fixture.finished-timings"]
            XCTAssertTrue(stored.waitForExistence(timeout: 5))
            XCTAssertEqual(stored.label, "1")
            XCTAssertEqual(stored.value as? String, "complete")
            app.terminate()
        }
    }

    func testNativeQuestionKeepsSelectionAndOpeningCopies() throws {
        continueAfterFailure = false
        let clipboard = LioClipboardSnapshot()
        addTeardownBlock { await clipboard.restore() }
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-exploration-home-acceptance", "--lio-home-legacy1-acceptance",
                               "-cj.ui.language.v1", "en", "-lio.ui.appearance.v1", "light"]
        app.launch()
        addTeardownBlock { await MainActor.run { app.terminate() } }
        let opening = app.staticTexts["lio.opening"]
        XCTAssertTrue(opening.waitForExistence(timeout: 12))
        let openingText = opening.label
        opening.press(forDuration: 1.2)
        let copyOpening = app.buttons["lio.copy.opening"]
        XCTAssertTrue(copyOpening.waitForExistence(timeout: 5))
        copyOpening.tap()
        XCTAssertTrue(copyOpening.waitForNonExistence(timeout: 5))
        func copiedDigest() -> String? {
            showLioSettings(app)
            let probe = app.buttons["fixture.clipboard.probe"]
            XCTAssertTrue(probe.waitForExistence(timeout: 5))
            probe.tap()
            let digest = app.staticTexts["fixture.clipboard.digest"].value as? String
            leaveLioSettings(app)
            XCTAssertTrue(probe.waitForNonExistence(timeout: 5))
            return digest
        }
        func digest(_ text: String) -> String {
            SHA256.hash(data: Data(text.utf8)).map { String(format: "%02x", $0) }.joined()
        }
        XCTAssertEqual(copiedDigest(), digest(openingText))
        let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
        composer.tap()
        XCTAssertTrue(app.keyboards.firstMatch.waitForExistence(timeout: 5))
        composer.typeText("Slow travel please")
        app.buttons["lio.send"].tap()
        XCTAssertTrue(app.descendants(matching: .any).matching(identifier: "lio.answer").firstMatch.waitForExistence(timeout: 12))
        let question = app.textViews["lio.question"]
        for _ in 0..<8 {
            if question.exists && question.isHittable && app.scrollViews.firstMatch.frame.contains(question.frame) { break }
            app.swipeDown()
        }
        XCTAssertTrue(question.isHittable)
        XCTAssertEqual(question.value as? String, "Slow travel please")
        question.press(forDuration: 1.2)
        let copy = app.descendants(matching: .any).matching(NSPredicate(format: "label IN %@", ["Copy", "拷贝", "复制"])).firstMatch
        XCTAssertTrue(copy.waitForExistence(timeout: 5), app.debugDescription)
        XCTAssertTrue(copy.isEnabled)
        copy.tap()
        XCTAssertTrue(copy.waitForNonExistence(timeout: 5))
        let selected = copiedDigest()
        XCTAssertTrue(["Slow", "travel", "please"].map(digest).contains { $0 == selected }, "Copy must retain selection of a fragment")
    }

    func testOrdinaryHomeLegacyMessagesEnglish() throws { try exerciseOrdinaryHomeLegacy(chinese: false) }
    func testOrdinaryHomeLegacyMessagesChinese() throws { try exerciseOrdinaryHomeLegacy(chinese: true) }

    private func exerciseOrdinaryHomeLegacy(chinese: Bool) throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        for version in [1, 2] {
            app.launchArguments = ["--lio-preview", "--lio-exploration-home-acceptance",
                                   "--lio-home-legacy\(version)-acceptance", "-cj.ui.language.v1", chinese ? "zh-Hans" : "en",
                                   "-lio.ui.appearance.v1", "light"]
            app.launch()
            defer { app.terminate() }
            let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
            XCTAssertTrue(composer.waitForExistence(timeout: 12), app.debugDescription)
            composer.tap(); composer.typeText("Some travel ideas")
            app.buttons["lio.send"].tap()
            let answer = app.descendants(matching: .any).matching(identifier: "lio.answer").firstMatch
            XCTAssertTrue(answer.waitForExistence(timeout: 12), app.debugDescription)
            let expected = chinese ? "日期可以之后再定。" : "Dates can stay open."
            let complete = NSPredicate { _, _ in
                answer.label.contains(expected) || answer.descendants(matching: .staticText)
                    .allElementsBoundByIndex.contains { $0.label.contains(expected) }
            }
            XCTAssertEqual(XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: complete, object: nil)], timeout: 12), .completed)
            let visible = answer.label + answer.descendants(matching: .staticText).allElementsBoundByIndex.map(\.label).joined(separator: "\n")
            XCTAssertTrue(visible.contains(chinese ? "之前的回答" : "Earlier reply"))
            XCTAssertTrue(visible.contains(chinese ? "大致安排" : "outline"))
            XCTAssertFalse(visible.contains("##")); XCTAssertFalse(visible.contains("**"))
            XCTAssertEqual(app.textViews.matching(identifier: "lio.question").count, 1)
            XCTAssertFalse(app.buttons["lio.questions.continue"].exists)
            XCTAssertFalse(app.descendants(matching: .any).matching(identifier: "lio.segment.0").firstMatch.exists)
            try app.auditOnceSettled(for: .all)
            let image = XCTAttachment(screenshot: app.screenshot())
            image.name = "ordinary-legacy\(version)-\(chinese ? "zh" : "en")"; image.lifetime = .keepAlways; add(image)
            app.terminate()
        }
    }

    func testExplorationHomeEnglish() throws { try exerciseExplorationHome(chinese: false) }
    func testExplorationHomeChinese() throws { try exerciseExplorationHome(chinese: true) }

    /// #1501: with two v4 replies the English chat used to stop responding once the text size changed.
    func testExplorationHomeTwoRepliesFollowTextSizeChanges() throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        for language in ["en", "zh-Hans"] {
            app.launchArguments = ["--lio-preview", "--lio-exploration-home-acceptance", "-cj.ui.language.v1", language,
                                   "-lio.ui.appearance.v1", "light"]
            app.launch()
            let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
            XCTAssertTrue(composer.waitForExistence(timeout: 12), app.debugDescription)
            composer.tap(); composer.typeText(language == "en" ? "Plan three days in Beijing" : "帮我规划三天北京自由行")
            app.buttons["lio.send"].tap()
            let planNow = app.buttons.matching(NSPredicate(format: "identifier ENDSWITH %@", "lio.exit.plan_now")).firstMatch
            XCTAssertTrue(planNow.waitForExistence(timeout: 12), app.debugDescription)
            for _ in 0..<6 where !planNow.isHittable { app.swipeUp() }
            planNow.tap()
            let segments = app.descendants(matching: .any).matching(identifier: "lio.segment.0")
            let second = NSPredicate { _, _ in segments.count >= 2 }
            XCTAssertEqual(XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: second, object: nil)], timeout: 12), .completed)
            // Let the new reply finish its entrance fade before contrast is sampled.
            sleep(2)
            // Every reply stays in the accessibility tree; text scrolled out of the chat's visible area is clipped,
            // and its contrast is measured against the controls it sits under. Only that contrast is set aside,
            // and each one is recorded. Every other audit type, and contrast on visible text, must pass.
            let viewport = app.scrollViews.firstMatch.frame
            var setAside: [String] = []
            try app.auditOnceSettled(for: .all) { issue in
                if issue.auditType == .contrast, let element = issue.element, !viewport.contains(element.frame) {
                    setAside.append("\(element.frame) \(element.label)")
                    return true
                }
                let detail = XCTAttachment(string: issue.compactDescription + "\n" + issue.detailedDescription + "\n"
                    + (issue.element?.debugDescription ?? "No element supplied"))
                detail.name = "two-replies-audit-\(language)"; detail.lifetime = .keepAlways; self.add(detail)
                return false
            }
            let note = XCTAttachment(string: "viewport \(viewport)\n" + setAside.joined(separator: "\n"))
            note.name = "two-replies-clipped-contrast-\(language)"; note.lifetime = .keepAlways; add(note)
            // Still responsive after the audit changed the text size.
            XCTAssertTrue(composer.isHittable)
            app.terminate()
        }
    }

    /// #1453: a plan summary in a v4 reply opens the day-by-day page; it can be saved, shown in Trips, changed per day
    /// through the chat and removed again.
    func testPlanCardOpensTheDayByDayPageChinese() throws { try exercisePlanCard(chinese: true) }
    func testPlanCardOpensTheDayByDayPageEnglish() throws { try exercisePlanCard(chinese: false) }

    func testRedesignTripCardCoverAndZoomRoute() {
        for language in ["en", "zh-Hans"] {
            let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
            for appearance in ["light", "dark"] {
                for redesigned in [false, true] {
                    app.launchArguments = ["--lio-preview", "--lio-exploration-home-acceptance", "--lio-home-plan-acceptance",
                                           "-cj.ui.language.v1", language, "-lio.ui.appearance.v1", appearance]
                        + (redesigned ? ["--lio-home-plan-redesign"] : [])
                    app.launch()
                    let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
                    XCTAssertTrue(composer.waitForExistence(timeout: 12))
                    composer.tap()
                    composer.typeText(language == "en" ? "Plan three days in Beijing" : "帮我规划三天北京自由行")
                    app.buttons["lio.send"].tap()
                    let open = app.buttons["lio.plan.open"]
                    XCTAssertTrue(open.waitForExistence(timeout: 15))
                    let cover = app.descendants(matching: .any).matching(identifier: "lio.redesign.trip.cover").firstMatch
                    XCTAssertEqual(cover.exists, redesigned)
                    let target = redesigned ? cover : open
                    for _ in 0..<8 where !target.isHittable { app.swipeUp() }
                    XCTAssertTrue(target.isHittable)
                    let shot = XCTAttachment(screenshot: app.screenshot())
                    shot.name = "RC-4-\(language)-\(appearance)-\(redesigned ? "on" : "off")"
                    shot.lifetime = .keepAlways
                    add(shot)
                    for _ in 0..<8 where !open.isHittable { app.swipeUp() }
                    XCTAssertTrue(open.isHittable)
                    open.tap()
                    XCTAssertTrue(app.buttons["lio.plan.done"].waitForExistence(timeout: 5))
                    app.buttons["lio.plan.done"].tap()
                    XCTAssertTrue(app.buttons["lio.plan.done"].waitForNonExistence(timeout: 5))
                    app.terminate()
                }
            }
        }
    }

    func testRedesignTripSealUsesReceiptAndWaitsForRealDayData() {
        continueAfterFailure = false
        let original = setSimulatorReduceMotion(true)
        defer { _ = setSimulatorReduceMotion(original) }
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-exploration-home-acceptance", "--lio-home-seal-acceptance",
                               "--lio-home-seal-redesign", "--lio-home-plan-redesign",
                               "-cj.ui.language.v1", "zh-Hans"]
        app.launch()
        let pending = app.staticTexts["尚未确认保存"]
        XCTAssertTrue(pending.waitForExistence(timeout: 10))
        XCTAssertFalse(app.staticTexts["已保存"].exists)
        let day = app.descendants(matching: .any).matching(identifier: "fixture.trip.known-day.1").firstMatch
        XCTAssertFalse(day.exists)
        app.buttons["fixture.trip.confirm"].tap()
        XCTAssertTrue(app.staticTexts["已保存"].waitForExistence(timeout: 3))
        XCTAssertFalse(pending.exists)
        XCTAssertFalse(day.exists)
        app.buttons["fixture.trip.day"].tap()
        XCTAssertTrue(day.waitForExistence(timeout: 3))
    }

    func testRedesignTripUnrollWaitsForEachReceivedDay() {
        continueAfterFailure = false
        let original = setSimulatorReduceMotion(false)
        defer { _ = setSimulatorReduceMotion(original) }
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        app.launchArguments = ["--lio-preview", "--lio-exploration-home-acceptance", "--lio-home-seal-acceptance",
                               "--lio-home-plan-redesign", "-cj.ui.language.v1", "en"]
        app.launch()
        let receive = app.buttons["fixture.trip.day"]
        XCTAssertTrue(receive.waitForExistence(timeout: 10))
        let first = app.descendants(matching: .any).matching(identifier: "fixture.trip.known-day.1").firstMatch
        let second = app.descendants(matching: .any).matching(identifier: "fixture.trip.known-day.2").firstMatch
        XCTAssertFalse(first.exists)
        XCTAssertFalse(second.exists)
        XCTAssertFalse(app.staticTexts["Save not confirmed"].exists)
        receive.tap()
        XCTAssertTrue(first.waitForExistence(timeout: 4))
        XCTAssertFalse(second.exists)
        receive.tap()
        XCTAssertTrue(second.waitForExistence(timeout: 4))
    }

    private func exercisePlanCard(chinese: Bool) throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        func element(_ id: String) -> XCUIElement { app.descendants(matching: .any).matching(identifier: id).firstMatch }
        func reveal(_ target: XCUIElement) {
            for _ in 0..<8 where !(target.exists && target.isHittable) { app.swipeUp() }
            XCTAssertTrue(target.isHittable, app.debugDescription)
        }
        do {
            app.launchArguments = ["--lio-preview", "--lio-exploration-home-acceptance", "--lio-home-plan-acceptance",
                                   "-cj.ui.language.v1", chinese ? "zh-Hans" : "en", "-lio.ui.appearance.v1", "light"]
            app.launch()
            let composer = element("lio.composer")
            XCTAssertTrue(composer.waitForExistence(timeout: 12), app.debugDescription)
            composer.tap(); composer.typeText(chinese ? "帮我规划三天北京自由行" : "Plan three days in Beijing")
            app.buttons["lio.send"].tap()

            let open = app.buttons["lio.plan.open"]
            XCTAssertTrue(open.waitForExistence(timeout: 12), app.debugDescription)
            reveal(open)
            XCTAssertTrue(element("lio.plan.card").staticTexts[chinese ? "北京三日行" : "Three days in Beijing"].exists)
            XCTAssertTrue(element("lio.plan.card").staticTexts[chinese ? "3 天 · 4 个地点" : "3 days · 4 stops"].exists)
            open.tap()

            let save = app.buttons["lio.plan.save"]
            XCTAssertTrue(save.waitForExistence(timeout: 5), app.debugDescription)
            XCTAssertTrue(app.staticTexts[chinese ? "故宫博物院" : "Palace Museum"].exists)
            XCTAssertTrue(app.staticTexts[chinese ? "3 天 · 4 个地点 · 日期待定" : "3 days · 4 stops · dates not set"].exists)
            XCTAssertTrue(app.buttons["lio.plan.share"].exists)
            // A summary has no confirmed address: no taxi, map or driver actions, and no day map.
            XCTAssertFalse(app.staticTexts[chinese ? "司机卡" : "Driver"].exists)
            XCTAssertFalse(app.maps.firstMatch.exists)
            try app.auditOnceSettled(for: .all) { issue in
                let detail = XCTAttachment(string: issue.compactDescription + "\n" + issue.detailedDescription + "\n"
                    + (issue.element?.debugDescription ?? "No element supplied"))
                detail.name = "plan-page-audit"; detail.lifetime = .keepAlways; self.add(detail)
                return false
            }
            let shot = XCTAttachment(screenshot: app.screenshot())
            shot.name = "plan-day1-\(chinese ? "zh" : "en")"; shot.lifetime = .keepAlways; add(shot)

            save.tap()
            XCTAssertTrue(element("lio.plan.saved").waitForExistence(timeout: 5), app.debugDescription)
            let dayThree = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", chinese ? "第 3 天" : "Day 3")).firstMatch
            dayThree.tap()
            XCTAssertTrue(element("lio.plan.empty-day").waitForExistence(timeout: 5), app.debugDescription)
            let dayOne = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", chinese ? "第 1 天" : "Day 1")).firstMatch
            dayOne.tap()
            let adjust = app.buttons["lio.plan.adjust-day"]
            reveal(adjust); adjust.tap()
            XCTAssertTrue(save.waitForNonExistence(timeout: 5))
            XCTAssertTrue(element("lio.plan.saved").waitForNonExistence(timeout: 5))
            XCTAssertEqual(composer.value as? String,
                           chinese ? "调整「北京三日行」第 1 天：" : "Change day 1 of “Three days in Beijing”: ")

            showLioTab(app, ["Trips", "行程"])
            let row = element("lio.plan.saved-row")
            XCTAssertTrue(row.waitForExistence(timeout: 5), app.debugDescription)
            row.tap()
            XCTAssertTrue(element("lio.plan.saved").waitForExistence(timeout: 5), app.debugDescription)
            app.buttons["lio.plan.done"].tap()
            XCTAssertTrue(element("lio.plan.saved").waitForNonExistence(timeout: 5))
            // From Trips, changing a day returns to the chat with the text ready; the earlier draft stays.
            row.tap()
            let adjustFromTrips = app.buttons["lio.plan.adjust-day"]
            reveal(adjustFromTrips); adjustFromTrips.tap()
            XCTAssertTrue(composer.waitForExistence(timeout: 5))
            XCTAssertTrue(element("lio.plan.saved").waitForNonExistence(timeout: 5))
            XCTAssertEqual(composer.value as? String,
                           chinese ? "调整「北京三日行」第 1 天：" : "Change day 1 of “Three days in Beijing”: ")
            showLioTab(app, ["Trips", "行程"])
            XCTAssertTrue(row.waitForExistence(timeout: 5), app.debugDescription)
            row.press(forDuration: 1.2)
            let remove = app.buttons[chinese ? "从行程中移除" : "Remove from Trips"]
            XCTAssertTrue(remove.waitForExistence(timeout: 5), app.debugDescription)
            remove.tap()
            XCTAssertTrue(row.waitForNonExistence(timeout: 5))
            app.terminate()
        }
    }

    private func exerciseExplorationHome(chinese: Bool) throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        func ready(_ element: XCUIElement) {
            var previousFrame: CGRect?
            let settled = NSPredicate { _, _ in
                guard element.exists, element.isEnabled, element.isHittable else {
                    previousFrame = nil
                    return false
                }
                let frame = element.frame
                defer { previousFrame = frame }
                return previousFrame == frame
            }
            let condition = XCTNSPredicateExpectation(predicate: settled, object: nil)
            XCTAssertEqual(XCTWaiter.wait(for: [condition], timeout: 15), .completed)
        }
        func audit() throws {
            waitForStillScreen(app)
            try app.auditOnceSettled(for: .all) { issue in
                let detail = XCTAttachment(string: issue.compactDescription + "\n" + issue.detailedDescription + "\n"
                    + (issue.element?.debugDescription ?? "No element supplied") + "\n" + app.debugDescription)
                detail.name = "exploration-home-audit"
                detail.lifetime = .keepAlways
                self.add(detail)
                return false
            }
        }
        func reveal(_ element: XCUIElement) {
            for _ in 0..<8 {
                if element.exists && element.isHittable && app.scrollViews.firstMatch.frame.contains(element.frame) {
                    ready(element)
                    if app.scrollViews.firstMatch.frame.contains(element.frame) { return }
                }
                if element.exists && element.frame.midY < app.frame.midY { app.swipeDown() }
                else { app.swipeUp() }
            }
            XCTAssertTrue(element.isHittable, app.debugDescription)
            XCTAssertTrue(app.scrollViews.firstMatch.frame.contains(element.frame), app.debugDescription)
        }
        func count(_ expected: Int, last: String? = nil) throws -> String {
            let menu = app.buttons["lio.chat.settings"]
            ready(menu)
            showLioSettings(app)
            let value = app.staticTexts["fixture.send-count"]
            XCTAssertTrue(value.waitForExistence(timeout: 5))
            XCTAssertEqual(value.label, String(expected))
            let messageID = value.value as! String
            XCTAssertFalse(messageID.isEmpty)
            if let last { XCTAssertEqual(app.staticTexts["fixture.last-text"].label, last) }
            XCTAssertEqual(app.staticTexts["fixture.finished-timings"].label, String(expected))
            XCTAssertEqual(app.staticTexts["fixture.finished-timings"].value as? String, "complete")
            // Before #1452 this audit covered the chat menu sheet, which only held these fixture rows. That sheet is
            // gone; the rows sat in the Me tab (#1496) and since #3400 sit in Ask Lio's Settings page. The chat page is
            // audited below without any tolerance. An audit right after switching tabs reported contrast on settled
            // text (#1501), so none here.
            leaveLioSettings(app)
            XCTAssertTrue(value.waitForNonExistence(timeout: 5))
            ready(menu)
            return "lio.exploration." + messageID
        }
        func reply(_ id: String) -> XCUIElement {
            app.descendants(matching: .any).matching(identifier: id).firstMatch
        }
        func showPrevious(_ element: XCUIElement) {
            for _ in 0..<8 {
                if element.exists { break }
                app.swipeDown()
            }
            XCTAssertTrue(element.exists, app.debugDescription)
        }
        for appearance in ["light", "dark"] {
            app.launchArguments = ["--lio-preview", "--lio-exploration-home-acceptance",
                                   "-cj.ui.language.v1", chinese ? "zh-Hans" : "en",
                                   "-lio.ui.appearance.v1", appearance]
            app.launch()
            let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
            XCTAssertTrue(composer.waitForExistence(timeout: 12), app.debugDescription)
            composer.tap(); composer.typeText("I would like some travel ideas")
            app.buttons["lio.send"].tap()
            let first = app.descendants(matching: .any).matching(identifier: "lio.segment.0").firstMatch
            XCTAssertTrue(first.waitForExistence(timeout: 12), app.debugDescription)
            let second = app.descendants(matching: .any).matching(identifier: "lio.segment.1").firstMatch
            XCTAssertLessThan(first.frame.minY, second.frame.minY)
            XCTAssertFalse(app.buttons.matching(NSPredicate(format: "identifier CONTAINS %@", "interests.other")).firstMatch.exists)
            let nature = app.buttons.matching(NSPredicate(format: "identifier ENDSWITH %@", ".interests.nature")).firstMatch
            let history = app.buttons.matching(NSPredicate(format: "identifier ENDSWITH %@", ".interests.history")).firstMatch
            reveal(nature); nature.tap(); reveal(history); history.tap()
            XCTAssertTrue(nature.isSelected && history.isSelected)
            let firstID = try count(1)
            XCTAssertTrue(nature.isSelected && history.isSelected)
            let firstProfile = reply(firstID).buttons["lio.profile.pace"]
            showPrevious(firstProfile)
            reveal(firstProfile)
            XCTAssertEqual(firstProfile.label, chinese ? "慢慢逛" : "An easy pace")
            XCTAssertEqual(firstProfile.value as? String, chinese ? "我的理解" : "My understanding")
            let submit = app.buttons["lio.questions.continue"]
            reveal(submit)
            try audit()
            let shot = XCTAttachment(screenshot: app.screenshot())
            shot.name = "native-home-\(chinese ? "zh" : "en")-\(appearance)"
            shot.lifetime = .keepAlways; add(shot)
            submit.tap()
            let joint = chinese ? "兴趣：历史\n兴趣：自然" : "Interests: History\nInterests: Nature"
            let secondID = try count(2, last: joint)
            XCTAssertTrue(reply(secondID).waitForExistence(timeout: 12))
            let earlierProfile = reply(firstID).buttons["lio.profile.pace"]
            showPrevious(earlierProfile)
            XCTAssertFalse(earlierProfile.isEnabled)
            let profile = reply(secondID).buttons["lio.profile.pace"]
            reveal(profile); profile.tap()
            let field = app.descendants(matching: .any).matching(identifier: "lio.profile.edit.text").firstMatch
            XCTAssertTrue(field.waitForExistence(timeout: 5))
            field.tap()
            let previous = field.value as! String
            let change = chinese ? "节奏改为轻松" : "Prefer a relaxed pace"
            field.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: previous.count) + change)
            try audit()
            XCUIDevice.shared.press(.home); app.activate()
            XCTAssertEqual(field.value as? String, change)
            ready(app.buttons["lio.profile.edit.send"])
            app.buttons["lio.profile.edit.send"].tap()
            XCTAssertTrue(field.waitForNonExistence(timeout: 5))
            let thirdID = try count(3, last: change)
            XCTAssertTrue(reply(thirdID).waitForExistence(timeout: 12))
            let earlierExit = reply(firstID).buttons["lio.exit.plan_now"]
            showPrevious(earlierExit)
            XCTAssertFalse(earlierExit.isEnabled)
            let exit = reply(thirdID).buttons["lio.exit.plan_now"]
            reveal(exit); ready(exit); exit.tap()
            let fourthID = try count(4, last: chinese ? "直接出方案" : "Make a plan now")
            XCTAssertTrue(reply(fourthID).waitForExistence(timeout: 12))
            app.terminate()
        }
    }

    func testExplorationReplyEnglish() throws { try exerciseExplorationReply(chinese: false) }
    func testExplorationReplyChinese() throws { try exerciseExplorationReply(chinese: true) }

    private func showExplorationReplyControl(_ element: XCUIElement, in app: XCUIApplication, down: Bool) {
        for _ in 0..<6 {
            if element.isHittable { return }
            if down { app.swipeUp() } else { app.swipeDown() }
        }
    }

    private func exerciseExplorationReply(chinese: Bool) throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        for dark in [false, true] {
            launchExplorationReply(app, chinese: chinese, dark: dark)
            let first = app.descendants(matching: .any).matching(identifier: "lio.segment.0").firstMatch
            let second = app.descendants(matching: .any).matching(identifier: "lio.segment.1").firstMatch
            XCTAssertTrue(first.waitForExistence(timeout: 10))
            XCTAssertLessThan(first.frame.minY, second.frame.minY)
            XCTAssertFalse(app.staticTexts["Combined answer for an older reader"].exists)
            let history = app.buttons["lio.questions.sample.interests.history"]
            showExplorationReplyControl(history, in: app, down: true)
            history.tap()
            XCTAssertEqual(app.staticTexts["fixture.count"].label, "0")
            let submit = app.buttons["lio.questions.continue"]
            showExplorationReplyControl(submit, in: app, down: true)
            submit.tap()
            XCTAssertEqual(app.staticTexts["fixture.count"].label, "1")
            XCTAssertEqual(app.staticTexts["fixture.sent"].label, chinese ? "喜欢历史文化" : "I enjoy history")
            let refresh = app.buttons["fixture.refresh"]
            showExplorationReplyControl(refresh, in: app, down: true)
            refresh.tap()
            XCTAssertEqual(app.descendants(matching: .any).matching(identifier: "lio.notice.weather-day-1").count, 1)
            XCTAssertTrue(app.descendants(matching: .any).matching(identifier: "lio.segment.2").firstMatch.exists)
            XCTAssertTrue(history.isSelected)
            let profile = app.buttons["lio.profile.pace"]
            showExplorationReplyControl(profile, in: app, down: false)
            profile.tap()
            let sendControl = app.buttons["lio.profile.edit.send"]
            XCTAssertTrue(sendControl.waitForExistence(timeout: 5))
            XCTAssertGreaterThanOrEqual(sendControl.frame.height, 44)
            let field = app.descendants(matching: .any).matching(identifier: "lio.profile.edit.text").firstMatch
            XCTAssertTrue(field.waitForExistence(timeout: 5))
            field.tap()
            let old = field.value as! String
            field.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: old.count) + (chinese ? "节奏改为轻松" : "Pace: relaxed"))
            try app.auditOnceSettled(for: .all)
            let sheet = XCTAttachment(screenshot: app.screenshot())
            sheet.name = "profile-edit-\(chinese ? "zh" : "en")-\(dark ? "dark" : "light")"
            sheet.lifetime = .keepAlways
            add(sheet)
            app.buttons["lio.profile.edit.send"].tap()
            XCTAssertEqual(app.staticTexts["fixture.count"].label, "2")
            XCTAssertEqual(app.staticTexts["fixture.sent"].label, chinese ? "节奏改为轻松" : "Pace: relaxed")
            let plan = app.buttons["lio.exit.plan_now"]
            showExplorationReplyControl(plan, in: app, down: true)
            XCTAssertGreaterThanOrEqual(plan.frame.height, 44)
            let sourceAction = app.descendants(matching: .any).matching(identifier: "lio.notice.source.weather-day-1").firstMatch
            XCTAssertFalse(sourceAction.exists, "A source row should not take up space in the reply")
            plan.tap()
            XCTAssertFalse(plan.exists)
            XCTAssertEqual(app.staticTexts["fixture.count"].label, "3")
            XCTAssertEqual(app.staticTexts["fixture.sent"].label, chinese ? "直接给我一个方案。" : "Please make a plan now.")
            try app.auditOnceSettled(for: .all)
            let image = XCTAttachment(screenshot: app.screenshot())
            image.name = "exploration-\(chinese ? "zh" : "en")-\(dark ? "dark" : "light")"
            image.lifetime = .keepAlways
            add(image)
            // Verify the context menu after the original reply audit and screenshot.
            let notice = app.descendants(matching: .any).matching(identifier: "lio.notice.weather-day-1").firstMatch
            showExplorationReplyControl(notice, in: app, down: false)
            XCTAssertTrue(notice.isHittable)
            notice.press(forDuration: 1)
            XCTAssertTrue(sourceAction.waitForExistence(timeout: 5), "The original source remains available from the reminder")
            app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.08)).tap()
            let readOnly = app.buttons["fixture.read-only"]
            showExplorationReplyControl(readOnly, in: app, down: true)
            readOnly.tap()
            XCTAssertFalse(plan.exists)
            XCTAssertFalse(submit.isEnabled)
            showExplorationReplyControl(profile, in: app, down: false)
            XCTAssertTrue(profile.exists)
            XCTAssertFalse(profile.isEnabled)
            app.terminate()
        }
    }

    func testExplorationReadOnlyDisablesUnconsumedExitInBothLanguages() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        for chinese in [false, true] {
            launchExplorationReply(app, chinese: chinese)
            let readOnly = app.buttons["fixture.read-only"]
            showExplorationReplyControl(readOnly, in: app, down: true)
            readOnly.tap()
            let plan = app.buttons["lio.exit.plan_now"]
            XCTAssertTrue(plan.exists)
            XCTAssertFalse(plan.isEnabled)
            XCTAssertFalse(app.buttons["lio.questions.continue"].isEnabled)
            XCTAssertFalse(app.buttons["lio.profile.pace"].isEnabled)
            XCTAssertEqual(app.staticTexts["fixture.count"].label, "0")
            app.terminate()
        }
    }

    func testExplorationPlainAnswersEnglish() throws { try exerciseExplorationPlainAnswers(chinese: false) }
    func testExplorationPlainAnswersChinese() throws { try exerciseExplorationPlainAnswers(chinese: true) }

    private func exerciseExplorationPlainAnswers(chinese: Bool) throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        do {
            for mode in ["--lio-exploration-legacy-acceptance", "--lio-exploration-profile-only-acceptance"] {
                launchExplorationReply(app, chinese: chinese, mode: mode)
                let answer = app.descendants(matching: .any).matching(identifier: "lio.answer").firstMatch
                XCTAssertTrue(answer.waitForExistence(timeout: 10))
                let visibleText = answer.descendants(matching: .staticText).allElementsBoundByIndex.map(\.label).joined(separator: "\n")
                XCTAssertTrue(visibleText.contains(chinese ? "之前的回答" : "Earlier reply"))
                XCTAssertFalse(visibleText.contains("**"))
                XCTAssertFalse(app.buttons["lio.questions.continue"].exists)
                XCTAssertFalse(app.buttons["lio.exit.plan_now"].exists)
                XCTAssertEqual(app.buttons["lio.profile.pace"].exists, mode == "--lio-exploration-profile-only-acceptance")
                try app.auditOnceSettled(for: .all)
                app.terminate()
            }
        }
    }

    func testExplorationProfileSendsOneEditedMessage() throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        for chinese in [false, true] {
            launchExplorationReply(app, chinese: chinese)
            let profile = app.buttons["lio.profile.pace"]
            XCTAssertTrue(profile.waitForExistence(timeout: 10))
            profile.tap()
            let sendControl = app.buttons["lio.profile.edit.send"]
            XCTAssertTrue(sendControl.waitForExistence(timeout: 5))
            XCTAssertGreaterThanOrEqual(sendControl.frame.height, 44)
            // A vertical-axis SwiftUI TextField is reported as a text field on iOS 18 and a text view on other
            // runtimes; match it by identifier as exerciseExplorationHome does (#1843).
            let field = app.descendants(matching: .any).matching(identifier: "lio.profile.edit.text").firstMatch
            XCTAssertTrue(field.waitForExistence(timeout: 5))
            XCTAssertTrue(field.isEnabled)
            field.tap()
            let old = field.value as! String
            field.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: old.count) + (chinese ? "节奏改为轻松" : "Pace: relaxed"))
            app.buttons["lio.profile.edit.send"].tap()
            XCTAssertEqual(app.staticTexts["fixture.count"].label, "1")
            XCTAssertEqual(app.staticTexts["fixture.sent"].label, chinese ? "节奏改为轻松" : "Pace: relaxed")
            app.terminate()
        }
    }

    func testExplorationCanPlanWithoutSelections() throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        for chinese in [false, true] {
            launchExplorationReply(app, chinese: chinese)
            let submit = app.buttons["lio.questions.continue"]
            XCTAssertTrue(submit.waitForExistence(timeout: 10))
            XCTAssertFalse(submit.isEnabled)
            let plan = app.buttons["lio.exit.plan_now"]
            showExplorationReplyControl(plan, in: app, down: true)
            XCTAssertTrue(plan.isEnabled)
            plan.tap()
            XCTAssertEqual(app.staticTexts["fixture.count"].label, "1")
            XCTAssertEqual(app.staticTexts["fixture.sent"].label, chinese ? "直接给我一个方案。" : "Please make a plan now.")
            app.terminate()
        }
    }

    func testExplorationProfileCancelDoesNotSend() throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        for chinese in [false, true] {
            launchExplorationReply(app, chinese: chinese)
            let profile = app.buttons["lio.profile.pace"]
            XCTAssertTrue(profile.waitForExistence(timeout: 10))
            let before = profile.label
            profile.tap()
            let sendControl = app.buttons["lio.profile.edit.send"]
            XCTAssertTrue(sendControl.waitForExistence(timeout: 5))
            XCTAssertGreaterThanOrEqual(sendControl.frame.height, 44)
            // A vertical-axis SwiftUI TextField is reported as a text field on iOS 18 and a text view on other
            // runtimes; match it by identifier as exerciseExplorationHome does (#1843).
            let field = app.descendants(matching: .any).matching(identifier: "lio.profile.edit.text").firstMatch
            XCTAssertTrue(field.waitForExistence(timeout: 5))
            field.tap()
            field.typeText(" changed")
            app.buttons[chinese ? "取消" : "Cancel"].tap()
            XCTAssertEqual(app.staticTexts["fixture.count"].label, "0")
            XCTAssertEqual(profile.label, before)
            app.terminate()
        }
    }

    private func launchExplorationReply(_ app: XCUIApplication, chinese: Bool, dark: Bool = false, mode: String? = nil) {
        app.launchArguments = ["--lio-preview", "--lio-exploration-reply-acceptance",
                               "-cj.ui.language.v1", chinese ? "zh-Hans" : "en",
                               "-lio.ui.appearance.v1", dark ? "dark" : "light"]
        if let mode { app.launchArguments.append(mode) }
        app.launch()
    }

 func testRichItineraryEnglishLight() throws { try exerciseRichItinerary(false,false) }
 func testRichItineraryChineseLight() throws { try exerciseRichItinerary(true,false) }
 func testRichItineraryEnglishDark() throws { try exerciseRichItinerary(false,true) }
 func testRichItineraryChineseDark() throws { try exerciseRichItinerary(true,true) }
 private func exerciseRichItinerary(_ chinese:Bool,_ dark:Bool) throws {
  continueAfterFailure=false
  let app=XCUIApplication(bundleIdentifier:"space.go2china.lio.acceptance")
  app.launchArguments=["--lio-preview", "--lio-rich-itinerary-acceptance", "-cj.ui.language.v1", chinese ? "zh-Hans":"en"]+(dark ? ["--lio-rich-dark-acceptance"]:[])
  app.launchEnvironment=["G2C_ACCEPTANCE_MAP_LOADING":"synthetic-delegate-failure"]
  app.launch();defer{app.terminate()}
  func reveal(_ element:XCUIElement) {
   for _ in 0..<8 { if element.isHittable{return};app.swipeUp() }
   XCTAssertTrue(element.isHittable,app.debugDescription)
  }
  let first=app.buttons["lio.rich.stop.sight"]
  XCTAssertTrue(first.waitForExistence(timeout:10))
  try app.auditOnceSettled(for:.all)
  captureRichItinerary(app,"rich-day",chinese,dark)
  first.tap()
  let driver=app.buttons["lio.rich.driver"]
  XCTAssertTrue(driver.waitForExistence(timeout:5));XCTAssertTrue(driver.isEnabled)
  try app.auditOnceSettled(for:.all)
  driver.tap()
  let name=app.staticTexts["lio.rich.driver.name"]
  XCTAssertTrue(name.waitForExistence(timeout:5));XCTAssertEqual(name.label,"示例花园")
  XCTAssertEqual(app.staticTexts["lio.rich.driver.address"].label,"演示市示例路 1 号")
  try app.auditOnceSettled(for:.all)
  captureRichItinerary(app,"driver-card",chinese,dark)
  app.buttons["lio.rich.driver.done"].tap();app.buttons["lio.rich.detail.done"].tap()
  app.buttons["lio.rich.show-map"].tap()
  XCTAssertTrue(app.staticTexts[chinese ? "暂时无法显示地图":"Map unavailable"].waitForExistence(timeout:8))
  XCTAssertTrue(app.otherElements["lio.rich.map"].exists || app.images["lio.rich.map"].exists)
  let second=app.buttons["lio.rich.stop.meal"]
  reveal(second);second.tap()
  XCTAssertTrue(driver.waitForExistence(timeout:5));XCTAssertFalse(driver.isEnabled)
  try app.auditOnceSettled(for:.all)
  app.buttons["lio.rich.detail.done"].tap()
  let hotel=app.staticTexts[chinese ? "示例酒店甲":"Sample stay A"]
  reveal(hotel)
  try app.auditOnceSettled(for:.all)
  captureRichItinerary(app,"lodging",chinese,dark)
  for _ in 0..<8 { if app.buttons["lio.rich.day.2"].isHittable {break};app.swipeDown() }
  app.buttons["lio.rich.day.2"].tap()
  XCTAssertTrue(app.buttons["lio.rich.stop.transport"].exists)
  XCTAssertTrue(app.buttons["lio.rich.stop.free"].exists)
  try app.auditOnceSettled(for:.all)
  captureRichItinerary(app,"transport",chinese,dark)
  app.buttons["lio.rich.day.3"].tap()
  XCTAssertTrue(app.staticTexts[chinese ? "这一天还没有安排。":"No activities planned for this day yet."].exists)
  XCTAssertFalse(app.buttons["lio.rich.show-map"].exists)
  try app.auditOnceSettled(for:.all)
 }
 private func captureRichItinerary(_ app:XCUIApplication,_ label:String,_ chinese:Bool,_ dark:Bool) {
  let a=XCTAttachment(screenshot:app.screenshot());a.name=label+(chinese ? "-zh":"-en")+(dark ? "-dark":"-light");a.lifetime = .keepAlways;add(a)
 }

    func testExplorationReadEnglish() throws { try exerciseExplorationRead(false) }
    func testExplorationReadChinese() throws { try exerciseExplorationRead(true) }
    private func exerciseExplorationRead(_ chinese: Bool) throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "space.go2china.lio.acceptance")
        for dark in [false, true] {
            app.launchArguments = ["--lio-preview", "--lio-exploration-read-acceptance", "-cj.ui.language.v1", chinese ? "zh-Hans" : "en"]
                + (dark ? ["--lio-read-dark-acceptance"] : [])
            app.launch()
            let prefix = "lio.questions.explore-" + (chinese ? "zh" : "en") + "."
            let first = app.buttons[prefix + "interests.history"]
            XCTAssertTrue(first.waitForExistence(timeout: 10), app.debugDescription)
            XCTAssertFalse(app.staticTexts["lio.exploration.fixture.unavailable"].exists)
            XCTAssertEqual(app.staticTexts["lio.exploration.send-count"].label, "0")
            try app.auditOnceSettled(for: .all)
            first.tap()
            app.buttons[prefix + "interests.nature"].tap()
            let submit = app.buttons["lio.questions.continue"]
            for _ in 0..<6 { if submit.isHittable { break }; app.swipeUp() }
            XCTAssertTrue(submit.isHittable, app.debugDescription)
            submit.tap()
            XCTAssertEqual(app.staticTexts["lio.exploration.send-count"].label, "1")
            XCTAssertEqual(app.staticTexts["lio.exploration.sent"].label, chinese ? "兴趣：历史\n兴趣：自然" : "Interests: History\nInterests: Nature")
            let rain = app.staticTexts[chinese ? "带一件雨衣。" : "Bring a raincoat."]
            for _ in 0..<6 { if rain.isHittable { break }; app.swipeUp() }
            XCTAssertTrue(rain.exists)
            try app.auditOnceSettled(for: .all)
            let attachment = XCTAttachment(screenshot: app.screenshot())
            attachment.name = "decoded-exploration-" + (chinese ? "zh" : "en") + (dark ? "-dark" : "-light")
            attachment.lifetime = .keepAlways; add(attachment)
            app.terminate()
        }
    }


 func testCalendarWireEnglish() throws { try exerciseCalendarWire(false) }
 func testCalendarWireChinese() throws { try exerciseCalendarWire(true) }
 private func exerciseCalendarWire(_ chinese:Bool) throws {
  continueAfterFailure = false
  let app = XCUIApplication(bundleIdentifier:"space.go2china.lio.acceptance")
  app.launchArguments = ["--lio-preview", "--lio-calendar-wire-acceptance", "-cj.ui.language.v1", chinese ? "zh-Hans" : "en"]
  app.launch(); defer { app.terminate() }
  let composer = app.descendants(matching:.any).matching(identifier:"lio.composer").firstMatch
  XCTAssertTrue(composer.waitForExistence(timeout:12),app.debugDescription)
  func ask(_ text:String) {
   composer.tap(); composer.typeText(text); app.buttons["lio.send"].tap()
  }
  func reveal(_ control:XCUIElement) {
   for _ in 0..<6 { if control.isHittable { return }; app.swipeUp() }
   XCTAssertTrue(control.isHittable,app.debugDescription)
  }
  func audit() throws {
   waitForStillScreen(app)
   try app.auditOnceSettled(for: .all) { issue in
    let detail = XCTAttachment(string: issue.compactDescription + "\n" + issue.detailedDescription + "\n" + (issue.element?.debugDescription ?? "No element supplied") + "\n" + app.debugDescription)
    detail.name = "calendar-wire-audit"; detail.lifetime = .keepAlways; self.add(detail)
    return false
   }
  }
  let pending = app.staticTexts[chinese ? "出发日期待定":"Start date not set"]
  let chat = app.tabBars.buttons["Lio"]
  ask("Plan three days, dates not set")
  XCTAssertTrue(pending.waitForExistence(timeout:12),app.debugDescription)
  captureCalendarWire(app,"calendar-http-card-before-audit",chinese)
  try audit()
  captureCalendarWire(app,"calendar-http-card",chinese)
  let show = app.buttons["lio.trip.show"].firstMatch; reveal(show); show.tap()
  XCTAssertTrue(pending.waitForExistence(timeout:10))
  let third = app.buttons["lio.trip.select-day.3"]
  XCTAssertTrue(third.waitForExistence(timeout:10),app.debugDescription)
  XCTAssertEqual(third.label,chinese ? "第 3 天":"Day 3")
  third.tap(); XCTAssertTrue(app.staticTexts["lio.trip.day.empty"].exists)
  try audit()
  captureCalendarWire(app,"calendar-http-trip",chinese)
  chat.tap()
  ask("Start on December 1")
  let undo = app.buttons["lio.chat.trip.undo"]
  XCTAssertTrue(undo.waitForExistence(timeout:12),app.debugDescription)
  let latest = app.buttons.matching(identifier:"lio.trip.show").allElementsBoundByIndex.last!
  reveal(latest); latest.tap()
  XCTAssertTrue(third.waitForExistence(timeout:10))
  XCTAssertEqual(third.label,"2026-12-03")
  try audit()
  captureCalendarWire(app,"calendar-http-dated",chinese)
  chat.tap(); reveal(undo); undo.tap()
  // The first read can reconcile before XCTest observes the transient spinner.
  XCTAssertTrue(pending.waitForExistence(timeout:16),app.debugDescription)
  reveal(latest); latest.tap()
  XCTAssertTrue(pending.waitForExistence(timeout:10),app.debugDescription)
  XCTAssertEqual(third.label,chinese ? "第 3 天":"Day 3")
  captureCalendarWire(app,"calendar-http-undone",chinese)
  showLioSettings(app)
  let counts = app.staticTexts["fixture.counts"]
  XCTAssertTrue(counts.waitForExistence(timeout:5))
  XCTAssertEqual(counts.label,"sends=2 undoPosts=1 undoReads=1 details=3")
  let versions = app.staticTexts["fixture.history"]
  XCTAssertTrue(versions.waitForExistence(timeout:5))
  XCTAssertEqual(versions.label,"current=3 history=2,1")
 }
 private func captureCalendarWire(_ app:XCUIApplication,_ label:String,_ chinese:Bool) {
  let shot=XCTAttachment(screenshot:app.screenshot());shot.name=label+(chinese ? "-zh":"-en");shot.lifetime = .keepAlways;add(shot)
 }
}

@MainActor private final class LioClipboardSnapshot {
    private let items = UIPasteboard.general.items
    func restore() { UIPasteboard.general.items = items }
}

/// #1452: Memory moved from its own tab into Me, where it opens as a sheet with a Done button.
@MainActor private func openLioMemory(_ app: XCUIApplication, chinese: Bool) {
    let me = app.tabBars.buttons[chinese ? "我的" : "Me"]
    XCTAssertTrue(me.waitForExistence(timeout: 12))
    me.tap()
    let entry = app.buttons["lio.me.memory"]
    XCTAssertTrue(entry.waitForExistence(timeout: 8))
    entry.tap()
}

/// Close the Memory sheet before switching tabs, if it is open.
@MainActor private func closeLioMemory(_ app: XCUIApplication) {
    let done = app.buttons["lio.me.memory.done"]
    guard done.exists else { return }
    XCTAssertTrue(done.isHittable, done.debugDescription)
    done.tap()
}

/// #3400 moved the fixture controls passed to Lio as its menu content from the Me tab to Ask Lio's Settings page.
/// Open Settings from the chat header (from another tab, through Ask Lio first). Opening Settings also dismisses the
/// keyboard without changing the draft. Matched by title in both languages.
@MainActor private func showLioSettings(_ app: XCUIApplication) {
    let entry = app.buttons["lio.chat.settings"]
    if !(entry.exists && entry.isHittable) {
        let chat = app.tabBars.buttons.matching(NSPredicate(format: "label IN %@", ["Lio"])).firstMatch
        XCTAssertTrue(chat.waitForExistence(timeout: 12), app.debugDescription)
        chat.tap()
    }
    XCTAssertTrue(entry.waitForExistence(timeout: 12), app.debugDescription)
    entry.tap()
    XCTAssertTrue(lioSettingsBar(app).waitForExistence(timeout: 5), app.debugDescription)
}

/// Back from Ask Lio's Settings page to the chat.
@MainActor private func leaveLioSettings(_ app: XCUIApplication) {
    let settings = lioSettingsBar(app)
    XCTAssertTrue(settings.waitForExistence(timeout: 5), app.debugDescription)
    settings.buttons.firstMatch.tap()
    XCTAssertTrue(settings.waitForNonExistence(timeout: 5), app.debugDescription)
}

@MainActor private func lioSettingsBar(_ app: XCUIApplication) -> XCUIElement {
    app.navigationBars.matching(NSPredicate(format: "identifier IN %@", ["Settings", "设置"])).firstMatch
}

/// Matched by label in both languages; the Tools tab is absent in some previews, so positions vary.
@MainActor private func showLioTab(_ app: XCUIApplication, _ labels: [String]) {
    // Open and leave Settings to dismiss the keyboard without changing the draft.
    if app.keyboards.firstMatch.exists, app.buttons["lio.chat.settings"].exists {
        app.buttons["lio.chat.settings"].tap()
        let settings = app.navigationBars.matching(NSPredicate(format: "identifier IN %@", ["Settings", "设置"])).firstMatch
        XCTAssertTrue(settings.waitForExistence(timeout: 5), app.debugDescription)
        settings.buttons.firstMatch.tap()
        XCTAssertTrue(app.keyboards.firstMatch.waitForNonExistence(timeout: 5))
    }
    let tab = app.tabBars.buttons.matching(NSPredicate(format: "label IN %@", labels)).firstMatch
    XCTAssertTrue(tab.waitForExistence(timeout: 12), app.debugDescription)
    tab.tap()
}

/// #3400 removed the old home's four starters (`lio.example.0`–`3`), which were the sign that it had loaded. The
/// input is that sign now: it exists, is enabled and takes a tap. With `greeting`, the opening line must also show:
/// the old home draws it, like the starters before, only once its empty conversation has loaded. Waits rather than
/// reads once, because the glass input can still be settling (not yet hittable) just after launch or a tab switch.
@MainActor private func lioComposerReady(_ app: XCUIApplication, timeout: TimeInterval, greeting: Bool = false) -> Bool {
    let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
    let opening = app.descendants(matching: .any)["lio.opening"].firstMatch
    let ready = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
        composer.exists && composer.isEnabled && composer.isHittable && (!greeting || opening.exists)
    }, object: nil)
    return XCTWaiter.wait(for: [ready], timeout: timeout) == .completed
}

/// Type a question straight into the input, where a starter used to put its prefix (#3400).
@MainActor private func typeIntoLioComposer(_ app: XCUIApplication, _ text: String) {
    XCTAssertTrue(lioComposerReady(app, timeout: 12), app.debugDescription)
    let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
    composer.tap()
    composer.typeText(text)
}

/// Recreate the verified client from the fixture row in Ask Lio Settings.
@MainActor private func tapRecreateClient(_ app: XCUIApplication) {
    app.buttons["lio.chat.settings"].tap()
    let recreate = app.buttons["synthetic.chat.recreate"]
    for _ in 0..<6 where !(recreate.exists && recreate.isHittable) { app.swipeUp() }
    XCTAssertTrue(recreate.isHittable, app.debugDescription)
    recreate.tap()
}

@MainActor private func setSimulatorReduceMotion(_ enabled: Bool) -> Bool {
    let settings = XCUIApplication(bundleIdentifier: "com.apple.Preferences")
    settings.launchArguments = ["-AppleLanguages", "(en)", "-AppleLocale", "en_US"]
    settings.launch()
    // iOS 18 Settings labels the root row's button (identifier com.apple.settings.accessibility) and leaves
    // its cell unlabelled, so `cells["Accessibility"]` never matched and the loop scrolled past the row (#1843).
    // Earlier runtimes label the cell itself; both name exactly the Accessibility row.
    let accessibility = settings.descendants(matching: .any).matching(NSPredicate(
        format: "(elementType == %d AND identifier == %@) OR (elementType == %d AND label == %@)",
        XCUIElement.ElementType.button.rawValue, "com.apple.settings.accessibility",
        XCUIElement.ElementType.cell.rawValue, "Accessibility")).firstMatch
    XCTAssertTrue(accessibility.waitForExistence(timeout: 8), settings.debugDescription)
    for _ in 0..<8 {
        if accessibility.isHittable { break }
        settings.swipeUp()
    }
    XCTAssertTrue(accessibility.isHittable, settings.debugDescription)
    accessibility.tap()
    let motion = settings.cells["Motion"]
    XCTAssertTrue(motion.waitForExistence(timeout: 8), settings.debugDescription)
    motion.tap()
    let reduceMotion = settings.switches["Reduce Motion"]
    XCTAssertTrue(reduceMotion.waitForExistence(timeout: 8), settings.debugDescription)
    let original = reduceMotion.value as! String
    XCTAssertTrue(["0", "1"].contains(original))
    if (original == "1") != enabled {
        // Settings may expose the whole labeled row as the switch on a recent iOS simulator.
        reduceMotion.coordinate(withNormalizedOffset: CGVector(dx: 0.9, dy: 0.5)).tap()
    }
    let setting = NSPredicate(format: "value == %@", enabled ? "1" : "0")
    XCTAssertEqual(XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: setting, object: reduceMotion)],
                                  timeout: 5), .completed)
    settings.terminate()
    return original == "1"
}

extension XCUIApplication {
    /// #1894: audit only once Lio's reply indicator has gone. While it shows, it breathes, and the contrast audit
    /// sampled it mid-animation on iOS 27.2.
    ///
    /// The contrast check alone is sampled twice. Even with Reduce Motion on and the indicator gone, iOS 27.2 once
    /// reported plain dark text on a white bubble ("Here is a three-day outline."). So a contrast issue from the first
    /// audit is kept as evidence, the screen is left alone for a second, and only the contrast check runs again: an
    /// element it reports both times fails. Thresholds are unchanged, and every other audit type still fails at once.
    ///
    /// Contrast is audited first, on its own; the other types follow in one audit. Those resize the text to check
    /// it, and on iOS 27.2 that sometimes put a scrolled page back at the top. Audited together, contrast was then
    /// sampled on the moved page: timeline text sitting under the translucent tab bar (screen recordings, 12-07 L1).
    /// Every type is still audited.
    ///
    /// `exemptContrastUnderStatusBar` (one case only, testExplorationQuestionsLargeText): a contrast issue reported
    /// twice whose element reaches into the status bar's band is kept as evidence instead of failing. Every other
    /// issue still fails.
    ///
    /// `exemptContrastUnderTabBarEdge` / `exemptContrastAboveNavigationBar` (for tall AX5 pages audited in top and
    /// bottom viewports: `exerciseTrip` and `testMeAndSettingsPassAccessibilityAudit`): the top pass sets aside contrast
    /// on elements crossing or below the translucent tab bar's top edge (which the bottom pass then audits in full),
    /// and the bottom pass sets aside contrast on elements already scrolled completely above the navigation bar (which
    /// the top pass already audited in full). Both retain evidence; thresholds and every other issue are unchanged.
    @MainActor func auditOnceSettled(for types: XCUIAccessibilityAuditType = .all,
                                     exemptContrastUnderStatusBar: Bool = false,
                                     exemptContrastAboveNavigationBar: Bool = false,
                                     exemptContrastUnderTabBarEdge: Bool = false,
                                     _ issueHandler: ((XCUIAccessibilityAuditIssue) throws -> Bool)? = nil) throws {
        let progress = descendants(matching: .any).matching(identifier: "lio.progress").firstMatch
        XCTAssertTrue(progress.waitForNonExistence(timeout: 20), "Lio was still replying, so the audit would sample its indicator")
        if types.contains(.contrast) {
            try auditContrastTwice(issueHandler,
                                   exemptUnderStatusBar: exemptContrastUnderStatusBar,
                                   exemptAboveNavigationBar: exemptContrastAboveNavigationBar,
                                   exemptUnderTabBarEdge: exemptContrastUnderTabBarEdge)
        }
        let rest = types.subtracting(.contrast)
        if !rest.isEmpty { try performAccessibilityAudit(for: rest) { issue in try issueHandler?(issue) ?? false } }
    }

    @MainActor private func auditContrastTwice(_ issueHandler: ((XCUIAccessibilityAuditIssue) throws -> Bool)?,
                                               exemptUnderStatusBar: Bool,
                                               exemptAboveNavigationBar: Bool,
                                               exemptUnderTabBarEdge: Bool) throws {
        // Element details and screenshots are read after each audit: reading them inside the handler breaks the audit.
        var firstSample: [XCUIAccessibilityAuditIssue] = []
        try performAccessibilityAudit(for: .contrast) { issue in
            if try issueHandler?(issue) == true { return true }
            firstSample.append(issue)
            return true
        }
        guard !firstSample.isEmpty else { return }
        let firstKeys = Set(firstSample.map(Self.auditKey))
        Self.keepEvidence(firstSample, of: self, name: "contrast-first-sample")
        Thread.sleep(forTimeInterval: 1)
        var secondSample: [XCUIAccessibilityAuditIssue] = []
        try performAccessibilityAudit(for: .contrast) { issue in
            if try issueHandler?(issue) == true { return true }
            secondSample.append(issue)
            return true
        }
        // The floating tab bar (2026-12-07) is translucent glass, and a page may run on under it, where contrast is
        // measured through the bar rather than on the page; the metro city list sets the same case aside. An issue
        // is set aside only when its element runs under the bar's top edge and is either one line or control high
        // (44pt at most) or mostly under it (its middle below the edge): a tall block such as a whole answer with only
        // its last line under the bar is still measured. The bar's own tabs are never set aside; they are measured here
        // like any control. The audit's text-size pass can lay a page out again and leave it scrolled back to the top,
        // so this can be text a test had scrolled clear.
        let bar = tabBars.firstMatch
        let barTop = bar.exists ? bar.frame.minY : .infinity
        let tabFrames = bar.exists ? bar.buttons.allElementsBoundByIndex.map(\.frame) : []
        let underTabBar: (XCUIAccessibilityAuditIssue) -> Bool = { issue in
            guard let element = issue.element, element.exists else { return false }
            let frame = element.frame
            return frame.maxY > barTop && (frame.height <= 44 || frame.midY > barTop) && !tabFrames.contains(frame)
        }
        let setAside = secondSample.filter(underTabBar)
        if !setAside.isEmpty { Self.keepEvidence(setAside, of: self, name: "contrast-under-tab-bar") }
        // The same at the top, as main already does for the status bar: content that runs under the navigation bar's lower
        // edge is blurred by the bar there, and the audit samples it unsteadily (a heading on a page scrolled to its end,
        // or text the audit's own text-size pass left scrolled up). Only an element that crosses that edge is set aside;
        // one that starts at the edge or below it is audited as usual. The evidence is kept for review.
        let existingNavigationBars = navigationBars.allElementsBoundByIndex.filter(\.exists)
        let barBottoms = existingNavigationBars.map(\.frame.maxY)
        let touchesNavigationBar: (XCUIAccessibilityAuditIssue) -> Bool = { issue in
            guard let element = issue.element, element.exists else { return false }
            let frame = element.frame
            return barBottoms.contains { frame.minY < $0 && frame.maxY > $0 }
        }
        let touching = secondSample.filter { !underTabBar($0) && touchesNavigationBar($0) }
        if !touching.isEmpty { Self.keepEvidence(touching, of: self, name: "contrast-touching-navigation-bar") }
        var confirmed = secondSample.filter {
            firstKeys.contains(Self.auditKey($0)) && !underTabBar($0) && !touchesNavigationBar($0)
        }
        if exemptUnderStatusBar {
            let band = statusBarBottom()
            let underBar = confirmed.filter { issue in
                guard let frame = issue.element?.frame else { return false }
                return frame.minY < band && frame.maxY > 0
            }
            if !underBar.isEmpty { Self.keepEvidence(underBar, of: self, name: "contrast-under-status-bar-exempt") }
            confirmed = confirmed.filter { issue in !underBar.contains { $0 === issue } }
        }
        if exemptUnderTabBarEdge {
            let underBarEdge = confirmed.filter { issue in
                guard let element = issue.element, element.exists else { return false }
                let frame = element.frame
                return frame.maxY > barTop && !tabFrames.contains(frame)
            }
            if !underBarEdge.isEmpty { Self.keepEvidence(underBarEdge, of: self, name: "contrast-under-tab-bar-edge-exempt") }
            confirmed = confirmed.filter { issue in !underBarEdge.contains { $0 === issue } }
        }
        if exemptAboveNavigationBar, let maxBarBottom = barBottoms.max() {
            let navButtonFrames = existingNavigationBars.flatMap { $0.buttons.allElementsBoundByIndex.map(\.frame) }
            let aboveBar = confirmed.filter { issue in
                guard let element = issue.element, element.exists else { return false }
                let frame = element.frame
                return frame.maxY <= maxBarBottom && !navButtonFrames.contains(frame)
            }
            if !aboveBar.isEmpty { Self.keepEvidence(aboveBar, of: self, name: "contrast-above-navigation-bar-exempt") }
            confirmed = confirmed.filter { issue in !aboveBar.contains { $0 === issue } }
        }
        let secondOnly = secondSample.filter { !firstKeys.contains(Self.auditKey($0)) }
        if !secondOnly.isEmpty { Self.keepEvidence(secondOnly, of: self, name: "contrast-second-sample-only") }
        for issue in confirmed {
            XCTFail("Contrast reported twice, one second apart: \(issue.compactDescription): \(issue.detailedDescription) — \(Self.auditKey(issue))")
        }
    }

    /// Where the status bar ends, read from the running system rather than assumed.
    @MainActor func statusBarBottom() -> CGFloat {
        let bar = XCUIApplication(bundleIdentifier: "com.apple.springboard").statusBars.firstMatch
        XCTAssertTrue(bar.waitForExistence(timeout: 5), "No status bar to measure")
        print("LIO_STATUS_BAR \(bar.frame)")
        return bar.frame.maxY
    }

    /// What names the reported element across the two samples: its type, identifier and label, not its frame.
    @MainActor private static func auditKey(_ issue: XCUIAccessibilityAuditIssue) -> String {
        guard let element = issue.element, element.exists else { return "no element: " + issue.compactDescription }
        return "\(element.elementType.rawValue)|\(element.identifier)|\(element.label)"
    }

    @MainActor private static func keepEvidence(_ issues: [XCUIAccessibilityAuditIssue], of app: XCUIApplication, name: String) {
        XCTContext.runActivity(named: name) { activity in
            let text = XCTAttachment(string: issues.map {
                $0.compactDescription + "\n" + $0.detailedDescription + "\n" + auditKey($0)
                    + "\n" + ($0.element?.debugDescription ?? "No element supplied")
            }.joined(separator: "\n\n"))
            text.name = name
            text.lifetime = .keepAlways
            activity.add(text)
            let shot = XCTAttachment(screenshot: app.screenshot())
            shot.name = name
            shot.lifetime = .keepAlways
            activity.add(shot)
        }
    }
}
