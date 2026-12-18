import XCTest

@MainActor final class LioReadStateUITests: XCTestCase {
    func testUnavailableAndLoadedEmptyStatesHaveDistinctActualAXInBothLanguages() throws {
        continueAfterFailure = false
        for chinese in [false, true] {
            for unavailable in [true, false] {
                let app = XCUIApplication(bundleIdentifier: "space.go2china.read-state.acceptance")
                app.launchArguments = ["--lio-preview", "-cj.ui.language.v1", chinese ? "zh-Hans" : "en"]
                    + (unavailable ? ["--read-stream-ended"] : [])
                app.launch()
                // #3400 removed the starters that marked a loaded empty chat. The opening greeting marks it now: the old
                // home draws it only after an empty conversation has loaded, never beside Retry. The input is usable
                // and no question or answer shows.
                let opening = app.descendants(matching: .any)["lio.opening"].firstMatch
                let composer = app.descendants(matching: .any)["lio.composer"].firstMatch
                if unavailable {
                    XCTAssertTrue(app.buttons["lio.read.retry"].waitForExistence(timeout: 8))
                    XCTAssertFalse(opening.exists)
                } else {
                    let loadedEmpty = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
                        opening.exists && composer.exists && composer.isEnabled && composer.isHittable
                    }, object: nil)
                    XCTAssertEqual(XCTWaiter.wait(for: [loadedEmpty], timeout: 8), .completed, app.debugDescription)
                    XCTAssertFalse(app.descendants(matching: .any)["lio.question"].firstMatch.exists)
                    XCTAssertFalse(app.descendants(matching: .any)["lio.answer"].firstMatch.exists)
                    XCTAssertFalse(app.buttons["lio.read.retry"].exists)
                }
                let root = try app.snapshot()
                var nodes = [[String: Any]]()
                func visit(_ node: any XCUIElementSnapshot, depth: Int) {
                    nodes.append(["identifier": node.identifier, "label": node.label,
                        "value": node.value as? String ?? "", "enabled": node.isEnabled,
                        "depth": depth, "type": node.elementType.rawValue,
                        "progress_indicator": node.elementType == .progressIndicator || node.elementType == .activityIndicator])
                    node.children.forEach { visit($0, depth: depth + 1) }
                }
                visit(root, depth: 0)
                let data = try JSONSerialization.data(withJSONObject: ["scope": "L0_native_fixture_no_network", "nodes": nodes])
                let attachment = XCTAttachment(data: data, uniformTypeIdentifier: "public.json")
                attachment.name = "read-state-\(unavailable ? "unavailable" : "empty")-\(chinese ? "zh" : "en")"
                attachment.lifetime = .keepAlways; add(attachment)
                app.terminate()
            }
        }
    }
}
