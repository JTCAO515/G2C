import Foundation
import Testing
@testable import CJLioUser

/// #3432 (JT 2026-12-18): `G2C_RD_NO_HOME_PILLS_ENABLED` takes the Eat/Go/See/Stay row off the new chat home.
struct LioChatHomeShortcutsTests {
    @Test func theRowStaysUnlessTheFlagIsOn() {
        #expect(!LioRedesignFlags(info: [:])[.noHomePills])
        #expect(LioRedesignFlags(info: [:]).showsChatHomeShortcuts)
        for off: Any in ["", "NO", "yes", true, 1] {
            #expect(LioRedesignFlags(info: ["G2CRDNoHomePillsEnabled": off]).showsChatHomeShortcuts)
        }
        #expect(!LioRedesignFlags(info: ["G2CRDNoHomePillsEnabled": "YES"]).showsChatHomeShortcuts)
    }

    @Test func onlyThisFlagHidesTheRow() {
        for flag in LioRedesignFlags.Flag.allCases where flag != .noHomePills {
            #expect(LioRedesignFlags(info: [flag.rawValue: "YES"]).showsChatHomeShortcuts)
        }
        let everything = Dictionary(uniqueKeysWithValues: LioRedesignFlags.Flag.allCases.map { ($0.rawValue, "YES") })
        #expect(!LioRedesignFlags(info: everything).showsChatHomeShortcuts)
    }

    @Test func theInfoPlistReadsTheBuildSetting() throws {
        let root = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let plist = try String(contentsOf: root.appendingPathComponent("ios/App/Info.plist"), encoding: .utf8)
        #expect(plist.contains("<key>G2CRDNoHomePillsEnabled</key><string>$(G2C_RD_NO_HOME_PILLS_ENABLED)</string>"))
    }
}
