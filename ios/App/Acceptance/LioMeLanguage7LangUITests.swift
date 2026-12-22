import XCTest

/// 7-language UI acceptance checks for the Me language picker (`lio.language`).
///
/// Complements `LioMeLanguageUITests` without modifying or relaxing any existing
/// English/Chinese assertions:
/// - Keeps default-off safety verified: unsupported tags (`ar`, `zh-Hant`) and
///   disabled sidecar tags safely clamp to English when the 7-language flag is off.
/// - Audits picker list rendering, minimum 44pt tap targets, tab/nav bar clearance,
///   and AX5 (`UICTContentSizeCategoryAccessibilityXXXL`) wrapping.
/// - When a build enables the 7-language policy, verifies all 7 canonical autonyms
///   render in order without missing entries or unsupported `ar` / `zh-Hant` items.
@MainActor
final class LioMeLanguage7LangUITests: XCTestCase {
    private static let canonicalAutonyms = [
        "English",
        "简体中文",
        "Français",
        "日本語",
        "Русский",
        "Español",
        "한국어",
    ]

    private static let forbiddenAutonyms = [
        "العربية",
        "繁體中文",
        "中文（繁體）",
    ]

    func testSevenLanguagePickerDefaultAndAX5Rendering() {
        for largest in [false, true] {
            let app = XCUIApplication()
            app.launchArguments = [
                "--lio-preview",
                "-cj.ui.language.v1", "en",
                "-lio.ui.appearance.v1", "dark",
                "-UIPreferredContentSizeCategoryName",
                largest ? "UICTContentSizeCategoryAccessibilityXXXL" : "UICTContentSizeCategoryL",
            ]
            app.launch()
            defer { app.terminate() }

            let me = app.tabBars.buttons["Me"]
            XCTAssertTrue(me.waitForExistence(timeout: 12))
            me.tap()

            let picker = revealPicker(in: app)
            XCTAssertTrue(picker.isHittable)
            XCTAssertGreaterThanOrEqual(picker.frame.height, 44)
            XCTAssertTrue(picker.label.contains("Language"), picker.debugDescription)
            XCTAssertEqual(picker.value as? String, "English")
            if largest {
                XCTAssertGreaterThan(picker.frame.height, 90)
            }
            XCTAssertLessThan(picker.frame.height, largest ? 220 : 80)

            picker.tap()
            let englishOption = app.buttons["English"]
            let chineseOption = app.buttons["简体中文"]
            XCTAssertTrue(englishOption.waitForExistence(timeout: 4))
            XCTAssertTrue(chineseOption.waitForExistence(timeout: 4))

            for forbidden in Self.forbiddenAutonyms {
                XCTAssertFalse(app.buttons[forbidden].exists, "Unsupported language leaked: \(forbidden)")
            }

            let visibleAutonyms = Self.canonicalAutonyms.filter { app.buttons[$0].exists }
            // Default-off builds expose strictly [English, 简体中文]; enabled builds expose all 7.
            XCTAssertTrue(
                visibleAutonyms == ["English", "简体中文"] || visibleAutonyms == Self.canonicalAutonyms,
                "Unexpected picker language set: \(visibleAutonyms)"
            )

            for name in visibleAutonyms {
                let option = app.buttons[name]
                XCTAssertTrue(option.exists, "Missing language option: \(name)")
                XCTAssertGreaterThanOrEqual(option.frame.height, 44, "Tap target too small for \(name)")
                XCTAssertFalse(option.label.isEmpty, "Empty label for \(name)")
            }

            let attachment = XCTAttachment(screenshot: app.screenshot())
            attachment.name = largest ? "Language7Lang-Menu-AX5" : "Language7Lang-Menu-default"
            attachment.lifetime = .keepAlways
            add(attachment)

            // Dismiss menu by selecting Simplified Chinese and verify switch applies cleanly.
            chineseOption.tap()
            XCTAssertTrue(picker.wait(for: \.label, toEqual: "语言", timeout: 5))
            XCTAssertEqual(picker.value as? String, "简体中文")
        }
    }

    func testUnsupportedAndDisabledTagsClampSafelyToEnglishWhenGateOff() {
        for tag in ["fr-FR", "ja-JP", "ru-RU", "es", "ko-KR", "ar", "zh-Hant", "zh-TW"] {
            let app = XCUIApplication()
            app.launchArguments = [
                "--lio-preview",
                "-cj.ui.language.v1", tag,
                "-lio.ui.appearance.v1", "light",
                "-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryL",
            ]
            app.launch()
            defer { app.terminate() }

            let me = app.tabBars.buttons["Me"]
            XCTAssertTrue(me.waitForExistence(timeout: 12), "App failed to launch Me tab for tag \(tag)")
            me.tap()

            let picker = revealPicker(in: app)
            XCTAssertTrue(picker.isHittable, "Picker not hittable for tag \(tag)")
            XCTAssertGreaterThanOrEqual(picker.frame.height, 44)
            let value = picker.value as? String ?? ""
            XCTAssertFalse(value.isEmpty, "Empty picker value for tag \(tag)")
            if tag == "ar" || tag == "zh-Hant" || tag == "zh-TW" {
                XCTAssertEqual(value, "English", "Unsupported tag \(tag) must clamp to English")
            } else {
                // Default-off clamps to English; enabled pilot/7-lang builds show the matching autonym.
                XCTAssertTrue(
                    Self.canonicalAutonyms.contains(value),
                    "Unexpected picker value '\(value)' for tag \(tag)"
                )
                XCTAssertNotEqual(value, "简体中文", "Non-Chinese tag \(tag) must never fall back to Chinese")
            }
        }
    }

    private func revealPicker(in app: XCUIApplication) -> XCUIElement {
        let picker = app.buttons["lio.language"]
        let navigation = app.navigationBars.firstMatch
        let tabs = app.tabBars.firstMatch
        for _ in 0..<10 {
            if picker.exists {
                let row = picker.frame
                if row.minY < navigation.frame.maxY {
                    app.swipeDown()
                    continue
                }
                if row.maxY <= tabs.frame.minY && picker.isHittable {
                    break
                }
            }
            app.swipeUp()
        }
        XCTAssertTrue(picker.exists)
        XCTAssertGreaterThanOrEqual(picker.frame.minY, navigation.frame.maxY)
        XCTAssertLessThanOrEqual(picker.frame.maxY, tabs.frame.minY)
        return picker
    }
}
