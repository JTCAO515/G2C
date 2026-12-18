import CJStrictJSON
import Darwin
import Foundation
import XCTest

// External XCTest controller only. The target App is installed separately from
// its clean, pinned Beta build; this runner adds no hooks to the App itself.
private enum CommandJSON: StrictJSONPolicy {
    enum Failure: Error { case invalidCommand }
    static let failure = Failure.invalidCommand
    static let requiresObjectRoot = true
}

private enum ReadWindowFailure: Error { case unavailable }

@MainActor final class LioBasicSmokeUI: XCTestCase {
    private struct Command: Decodable {
        let id: String
        let kind: String
        let bundle: String
        let language: String?
        let identifier: String?
        let index: Int?
        let text: String?
        let privateInputPath: String?
        let startsAt: String?
        let endsAt: String?
    }

    func testDriveOrdinaryHome() async throws {
        continueAfterFailure = false
        let directory = URL(fileURLWithPath: "__COMMAND_DIRECTORY__", isDirectory: true)
        try Data("ready".utf8).write(to: directory.appendingPathComponent("ready"), options: .withoutOverwriting)
        var sequence = 0
        while true {
            let stem = String(format: "%05d", sequence)
            let input = directory.appendingPathComponent(stem + ".request.json")
            if !FileManager.default.fileExists(atPath: input.path) {
                try await Task.sleep(for: .milliseconds(100))
                continue
            }
            let bytes = try Data(contentsOf: input)
            guard bytes.count <= 1_048_576 else { throw CommandJSON.failure }
            var json = StrictJSONReader<CommandJSON>(bytes: Array(bytes)); try json.check()
            let command = try JSONDecoder().decode(Command.self, from: bytes)
            let intent = directory.appendingPathComponent(stem + ".started")
            guard !FileManager.default.fileExists(atPath: intent.path) else {
                XCTFail("A previous UI command has an unresolved execution record")
                return
            }
            try Data().write(to: intent, options: .withoutOverwriting)
            let app = XCUIApplication(bundleIdentifier: command.bundle)
            let scopedRead = command.kind == "snapshot_in_window" || command.kind == "audit_all_in_window"
            var failed = false
            var result: [String: Any] = ["id": command.id, "kind": command.kind,
                "started_uptime": ProcessInfo.processInfo.systemUptime]
            func requireActionWindow(_ requiresInterval: Bool = false) throws {
                var calendar = Calendar(identifier: .gregorian)
                calendar.timeZone = TimeZone(identifier: "Asia/Shanghai")!
                let now = Date()
                guard (8..<23).contains(calendar.component(.hour, from: now)) else { throw CommandJSON.failure }
                if command.bundle == "space.go2china.app" || requiresInterval {
                    func boundary(_ raw: String?) -> Date? {
                        guard let raw else { return nil }
                        let formatter = ISO8601DateFormatter()
                        if raw.contains(".") { formatter.formatOptions.insert(.withFractionalSeconds) }
                        return formatter.date(from: raw)
                    }
                    guard let start = boundary(command.startsAt), let end = boundary(command.endsAt),
                          start <= now, now < end,
                          !requiresInterval || end.timeIntervalSince(start) <= 600 else { throw CommandJSON.failure }
                }
            }
            func requireReadWindow() throws {
                do { try requireActionWindow(true) }
                catch { throw ReadWindowFailure.unavailable }
            }
            do {
                if command.kind != "snapshot" && command.kind != "stop" {
                    if scopedRead { try requireReadWindow() }
                    else { try requireActionWindow() }
                }
                switch command.kind {
                case "launch":
                    if let language = command.language {
                        app.launchArguments = ["-cj.ui.language.v1", language == "zh" ? "zh-Hans" : "en"]
                    }
                    try requireActionWindow(); app.launch()
                case "activate": try requireActionWindow(); app.activate()
                case "terminate": try requireActionWindow(); app.terminate()
                case "background": try requireActionWindow(); XCUIDevice.shared.press(.home)
                case "tap":
                    let identifier = try XCTUnwrap(command.identifier)
                    let target = app.buttons.matching(identifier: identifier).element(boundBy: command.index ?? 0)
                    guard target.exists, target.isEnabled, target.isHittable else { throw CommandJSON.failure }
                    try requireActionWindow(); target.tap()
                case "type":
                    let identifier = try XCTUnwrap(command.identifier)
                    let field = app.descendants(matching: .any).matching(identifier: identifier).firstMatch
                    guard field.exists, field.isHittable, field.elementType != .secureTextField else { throw CommandJSON.failure }
                    try requireActionWindow(); field.tap()
                    try requireActionWindow(); field.typeText(try XCTUnwrap(command.text))
                case "select_all":
                    let field = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
                    guard field.exists, field.isHittable else { throw CommandJSON.failure }
                    try requireActionWindow(); field.press(forDuration: 1.2)
                    let select = app.descendants(matching: .any).matching(
                        NSPredicate(format: "label IN %@", ["Select All", "全选"])).firstMatch
                    guard select.waitForExistence(timeout: 3), select.isHittable else { throw CommandJSON.failure }
                    try requireActionWindow(); select.tap()
                case "private_invite":
                    // XCTest records typeText arguments even for SecureField.
                    // Never open or type a credential through this logging API.
                    throw CommandJSON.failure
                case "audit_all", "audit_all_in_window":
                    // The installed ordinary Home must already be usable. This
                    // diagnostic never launches, signs in, or changes its data.
                    let composer = app.descendants(matching: .any).matching(identifier: "lio.composer").firstMatch
                    guard app.state == .runningForeground, composer.exists, composer.isEnabled, composer.isHittable else {
                        throw CommandJSON.failure
                    }
                    let settings = app.buttons["lio.chat.settings"]
                    if settings.exists {
                        let blocked = ["lio.progress", "lio.chat.recovery", "lio.chat.unconfirmed-draft",
                                       "lio.session.progress", "lio.session.notice", "lio.position.notice",
                                       "lio.unsent.message", "lio.read.failure", "lio.read.retry", "lio.failure",
                                       "lio.reply.unavailable", "lio.consent.ai-off", "lio.memory.waiting"]
                        let hasBlocker = blocked.contains { app.descendants(matching: .any)[$0].firstMatch.exists }
                        let send = app.buttons["lio.send"]
                        let keyboard = app.buttons["lio.voice"]
                        let answers = app.descendants(matching: .any).matching(identifier: "lio.answer")
                        let incomplete = answers.allElementsBoundByIndex.contains {
                            !["Reply complete", "回复已完成"].contains($0.value as? String ?? "")
                        }
                        let composerText = (composer.value as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                        let empty = ["", "Ask Lio…", "问 Lio…"].contains(composerText)
                        let inputReady = send.exists ? send.isEnabled && send.isHittable
                            : empty && keyboard.exists && keyboard.isEnabled && keyboard.isHittable
                        // Settings carries the old menu's busy value (memory and trip waits included).
                        guard settings.isEnabled, settings.isHittable, (settings.value as? String ?? "").isEmpty,
                              inputReady, !hasBlocker, !incomplete,
                              !app.progressIndicators.firstMatch.exists, !app.activityIndicators.firstMatch.exists else {
                            throw CommandJSON.failure
                        }
                    } else {
                        // Earlier pinned builds still expose the menu's busy value.
                        let menu = app.buttons["lio.menu"]
                        guard menu.exists, menu.isEnabled, menu.isHittable,
                              (menu.value as? String ?? "").isEmpty else { throw CommandJSON.failure }
                    }
                    if scopedRead { try requireReadWindow() }
                    else { try requireActionWindow() }
                    try app.performAccessibilityAudit(for: .all)
                    result["audit"] = "all"
                case "swipe_up": try requireActionWindow(); app.swipeUp(velocity: .slow)
                case "swipe_down": try requireActionWindow(); app.swipeDown(velocity: .slow)
                case "snapshot", "snapshot_in_window", "stop": break
                default: throw CommandJSON.failure
                }
                if command.kind == "snapshot" || command.kind == "audit_all" || scopedRead {
                    if scopedRead { try requireReadWindow() }
                    let snapshot = try app.snapshot()
                    var nodes: [[String: Any]] = []
                    func visit(_ node: any XCUIElementSnapshot, depth: Int) {
                        let frame = node.frame.isNull || node.frame.isInfinite ? CGRect.zero : node.frame
                        let secure = node.elementType == .secureTextField
                        nodes.append(["depth": depth, "identifier": node.identifier, "label": secure ? "" : node.label,
                            "value": secure ? "" : (node.value as? String ?? ""), "type": node.elementType.rawValue,
                            "scroll_container": node.elementType == .scrollView,
                            "progress_indicator": node.elementType == .progressIndicator || node.elementType == .activityIndicator,
                            "enabled": node.isEnabled, "selected": node.isSelected,
                            "frame": [frame.minX, frame.minY, frame.width, frame.height]])
                        if !secure { node.children.forEach { visit($0, depth: depth + 1) } }
                    }
                    visit(snapshot, depth: 0)
                    if !scopedRead { result["nodes"] = nodes }
                    let image = directory.appendingPathComponent(stem + ".png")
                    if scopedRead { try requireReadWindow() }
                    let picture = app.screenshot().pngRepresentation
                    if scopedRead { try requireReadWindow() }
                    try picture.write(to: image, options: .atomic)
                    try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: image.path)
                    if scopedRead { result["nodes"] = nodes }
                    result["screenshot"] = image.lastPathComponent
                }
                result["ok"] = true
            } catch ReadWindowFailure.unavailable {
                failed = true
                result["ok"] = false
                result["error"] = "native_UI_read_window_unavailable"
            } catch {
                failed = true
                // A missing result for a tap is UNKNOWN, never permission to repeat it.
                result["ok"] = false
                result["error"] = "native_UI_action_unavailable"
            }
            result["finished_uptime"] = ProcessInfo.processInfo.systemUptime
            let output = directory.appendingPathComponent(stem + ".response.json")
            try JSONSerialization.data(withJSONObject: result, options: .sortedKeys).write(to: output, options: .atomic)
            try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: output.path)
            sequence += 1
            if command.kind == "stop" || (scopedRead && failed) { return }
        }
    }
}
