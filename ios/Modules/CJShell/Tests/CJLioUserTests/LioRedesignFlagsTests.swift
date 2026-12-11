import Foundation
import Testing
@testable import CJLioUser

struct LioRedesignFlagsTests {
    @Test func everyFlagDefaultsOffAndAcceptsOnlyUppercaseYES() {
        let flags = LioRedesignFlags.Flag.allCases
        #expect(flags.count == 22)
        for flag in flags {
            #expect(!LioRedesignFlags(info: [:])[flag])
            for off: Any in ["", "NO", "yes", " YES", "YES ", true, 1] {
                #expect(!LioRedesignFlags(info: [flag.rawValue: off])[flag])
            }
            let enabled = LioRedesignFlags(info: [flag.rawValue: "YES"])
            #expect(flags.filter { enabled[$0] } == [flag])
        }
    }

    @Test func releaseManifestNamesOnlyKnownRedesignFlags() throws {
        let root = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let data = try Data(contentsOf: root.appendingPathComponent("tooling/release/app_flags.json"))

        struct Manifest: Decodable {
            struct Flag: Decodable {
                let setting: String
                let plist: String
            }

            struct Release: Decodable {
                let on: Set<String>
            }

            let flags: [Flag]
            let release: Release
        }

        let manifest = try JSONDecoder().decode(Manifest.self, from: data)
        let redesign = manifest.flags.filter { $0.setting.hasPrefix("G2C_RD_") }
        #expect(redesign.count == 22)
        #expect(Set(redesign.map(\.plist)) == Set(LioRedesignFlags.Flag.allCases.map(\.rawValue)))
        // Which flags a TestFlight build turns on is JT's call per build: JT 2026-12-02 turned every R1 flag on
        // for internal build 60 (#2136). The flags still default off everywhere else
        // (everyFlagDefaultsOffAndAcceptsOnlyUppercaseYES); release.on may only name flags that exist.
        let releasedRedesign = manifest.release.on.filter { $0.hasPrefix("G2C_RD_") }
        #expect(releasedRedesign.isSubset(of: Set(redesign.map(\.setting))))
    }
}
