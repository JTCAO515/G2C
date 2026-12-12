import XCTest

@MainActor
final class LioMeLanguageUITests: XCTestCase {
    func testMeLanguage() {
        for largest in [false, true] {
            let app = XCUIApplication()
            app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", "en", "-lio.ui.appearance.v1", "dark",
                                   "-UIPreferredContentSizeCategoryName",
                                   largest ? "UICTContentSizeCategoryAccessibilityXXXL" : "UICTContentSizeCategoryL"]
            app.launch()
            defer { app.terminate() }
            let me = app.tabBars.buttons["Me"]
            XCTAssertTrue(me.waitForExistence(timeout: 12))
            me.tap()
            let picker = app.buttons["lio.language"]
            // At AX5 the menu can report hittable while still below the floating tab bar.
            let navigation = app.navigationBars.firstMatch
            let tabs = app.tabBars.firstMatch
            for _ in 0..<10 {
                if picker.exists {
                    let row = picker.frame
                    if row.minY < navigation.frame.maxY {
                        app.swipeDown()
                        continue
                    }
                    if row.maxY <= tabs.frame.minY && picker.isHittable { break }
                }
                app.swipeUp()
            }
            XCTAssertGreaterThanOrEqual(picker.frame.minY, navigation.frame.maxY)
            XCTAssertLessThanOrEqual(picker.frame.maxY, tabs.frame.minY)
            XCTAssertTrue(picker.isHittable)
            XCTAssertTrue(picker.label.contains("Language"), picker.debugDescription)
            XCTAssertEqual(picker.value as? String, "English")
            // The button frame includes list insets. Allow two AX5 body lines plus padding.
            if largest { XCTAssertGreaterThan(picker.frame.height, 90) }
            XCTAssertLessThan(picker.frame.height, largest ? 180 : 80)
            let capture = XCTAttachment(screenshot: picker.screenshot())
            capture.name = largest ? "Language-AX5" : "Language-default"
            capture.lifetime = .keepAlways
            add(capture)
            picker.tap()
            let chinese = app.buttons["简体中文"]
            XCTAssertTrue(chinese.waitForExistence(timeout: 4))
            chinese.tap()
            XCTAssertTrue(picker.wait(for: \.label, toEqual: "语言", timeout: 5))
            XCTAssertEqual(picker.value as? String, "简体中文")
        }
    }
}
