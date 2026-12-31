import Foundation
import Testing
@testable import CJLioUser

struct LioBuildUpdatesTests {
    @Test func bundledBookKeepsOnlyCurrentAndPreviousAndBothLanguages() throws {
        let book = try LioBuildUpdates.bundled.get()
        #expect(book.currentBuild == 110)
        #expect(book.releases.map(\.build) == [110, 109])
        let current = try book.release(for: 110)
        let previous = try book.release(for: 109)
        #expect(current.previousBuild == 109)
        #expect(current.sections.map(\.id) == [.changes, .comparison, .testing, .known, .service])
        #expect(current.whatToTest(.chinese).contains("110（内部测试组）"))
        #expect(current.whatToTest(.english).contains("110 (internal testing group)"))
        #expect(current.whatToTest(.chinese).contains("125 城"))
        #expect(current.whatToTest(.english).contains("125 cities"))
        #expect(current.whatToTest(.chinese).contains("3,438"))
        #expect(current.whatToTest(.english).contains("3,438"))
        #expect(current.whatToTest(.chinese).contains("4,676"))
        #expect(current.whatToTest(.english).contains("4,676"))
        #expect(current.whatToTest(.chinese).contains("15 城"))
        #expect(current.whatToTest(.english).contains("15-city"))
        #expect(current.whatToTest(.chinese).contains("90.6%"))
        #expect(current.whatToTest(.english).contains("90.6%"))
        #expect(current.whatToTest(.chinese).contains("Call Lio"))
        #expect(current.whatToTest(.english).contains("Call Lio"))
        #expect(current.whatToTest(.chinese).contains("StoreKit 2"))
        #expect(current.whatToTest(.english).contains("StoreKit 2"))
        #expect(current.whatToTest(.chinese).contains("DashScope Qwen"))
        #expect(current.whatToTest(.english).contains("DashScope Qwen"))
        #expect(current.whatToTest(.chinese).contains("Proactive 2.0"))
        #expect(current.whatToTest(.english).contains("Proactive 2.0"))
        #expect(current.whatToTest(.chinese).contains("Live Pulse"))
        #expect(current.whatToTest(.english).contains("Live Pulse"))
        #expect(current.whatToTest(.chinese).contains("90/91"))
        #expect(current.whatToTest(.english).contains("90/91"))
        #expect(current.whatToTest(.chinese).contains("CJ_COMMERCE_*"))
        #expect(current.whatToTest(.english).contains("CJ_COMMERCE_*"))
        #expect(current.whatToTest(.chinese).contains("不发外部测试员"))
        #expect(current.whatToTest(.english).contains("not to external testers"))
        #expect(current.whatToTest(.chinese).utf16.count <= 4000)
        #expect(current.whatToTest(.english).utf16.count <= 4000)
        #expect(previous.previousBuild == 108)
        #expect(previous.whatToTest(.chinese).contains("109（内部测试组）"))
        #expect(previous.whatToTest(.english).contains("109 (internal testing group)"))
        #expect(previous.whatToTest(.chinese).contains("德语"))
        #expect(previous.whatToTest(.english).contains("German"))
        #expect(previous.whatToTest(.chinese).contains("88/88"))
        #expect(previous.whatToTest(.english).contains("88/88"))
        #expect(previous.whatToTest(.chinese).contains("不发外部测试员"))
        #expect(previous.whatToTest(.english).contains("not to external testers"))
        #expect(throws: LioBuildUpdates.Failure.unlistedBuild) { try book.release(for: 108) }
        #expect(throws: LioBuildUpdates.Failure.unlistedBuild) { try book.release(for: 107) }
        #expect(throws: LioBuildUpdates.Failure.unlistedBuild) { try book.release(for: 106) }
        #expect(throws: LioBuildUpdates.Failure.unlistedBuild) { try book.release(for: 105) }
        #expect(throws: LioBuildUpdates.Failure.unlistedBuild) { try book.release(for: 104) }
        #expect(throws: LioBuildUpdates.Failure.unlistedBuild) { try book.release(for: 103) }
        #expect(throws: LioBuildUpdates.Failure.unlistedBuild) { try book.release(for: 102) }
        #expect(throws: LioBuildUpdates.Failure.unlistedBuild) { try book.release(for: 101) }
        #expect(throws: LioBuildUpdates.Failure.unlistedBuild) { try book.release(for: 100) }
        #expect(throws: LioBuildUpdates.Failure.unlistedBuild) { try book.release(for: 61) }
        #expect(throws: LioBuildUpdates.Failure.unlistedBuild) { try book.release(for: 60) }
        #expect(throws: LioBuildUpdates.Failure.unlistedBuild) { try book.release(for: 59) }
        #expect(throws: LioBuildUpdates.Failure.unlistedBuild) { try book.release(for: 58) }
    }

    @Test func malformedOrIncompleteReleaseContentIsNotAccepted() throws {
        var root = fixture()
        root["schema"] = 2
        #expect(throws: LioBuildUpdates.Failure.invalidBook) { try LioBuildUpdates.decode(data(root)) }
        root = fixture()
        root["currentBuild"] = 45
        #expect(throws: LioBuildUpdates.Failure.invalidBook) { try LioBuildUpdates.decode(data(root)) }
        root = fixture()
        var releases = root["releases"] as! [[String: Any]]
        releases.append(releases[1]); root["releases"] = releases
        #expect(throws: LioBuildUpdates.Failure.invalidBook) { try LioBuildUpdates.decode(data(root)) }
        #expect(throws: LioBuildUpdates.Failure.invalidBook) { try LioBuildUpdates.decode(Data("{}".utf8)) }
    }

    @Test func duplicateFieldsAreRejectedAtBothLevels() throws {
        let valid = String(decoding: try data(fixture()), as: UTF8.self)
        let duplicateRoot = valid.replacingOccurrences(of: "\"schema\":1", with: "\"schema\":1,\"schema\":1")
        #expect(duplicateRoot != valid)
        #expect(throws: LioBuildUpdates.Failure.invalidBook) { try LioBuildUpdates.decode(Data(duplicateRoot.utf8)) }
        let duplicateNested = valid.replacingOccurrences(of: "\"en\":\"Heading\"", with: "\"en\":\"Heading\",\"en\":\"Heading\"")
        #expect(duplicateNested != valid)
        #expect(throws: LioBuildUpdates.Failure.invalidBook) { try LioBuildUpdates.decode(Data(duplicateNested.utf8)) }
    }

    @Test func missingTranslationOrTooManySuggestedChecksIsRejected() throws {
        var root = fixture()
        var releases = root["releases"] as! [[String: Any]]
        var sections = releases[0]["sections"] as! [[String: Any]]
        sections[0]["items"] = ["en": ["Readable"]]
        releases[0]["sections"] = sections; root["releases"] = releases
        #expect(throws: LioBuildUpdates.Failure.invalidBook) { try LioBuildUpdates.decode(data(root)) }
        root = fixture(); releases = root["releases"] as! [[String: Any]]; sections = releases[0]["sections"] as! [[String: Any]]
        sections[2]["items"] = ["en": Array(repeating: "Check", count: 5), "zh": Array(repeating: "检查", count: 5)]
        releases[0]["sections"] = sections; root["releases"] = releases
        #expect(throws: LioBuildUpdates.Failure.invalidBook) { try LioBuildUpdates.decode(data(root)) }
    }

    private func fixture() -> [String: Any] {
        let sections: [[String: Any]] = LioBuildUpdates.SectionID.allCases.map { id in
            ["id": id.rawValue, "title": ["en": "Heading", "zh": "标题"],
             "items": ["en": id == .testing ? ["One", "Two"] : ["One"], "zh": id == .testing ? ["一", "二"] : ["一"]]]
        }
        return ["schema": 1, "currentBuild": 44, "releases": [
            ["build": 44, "previousBuild": 43, "sections": sections],
            ["build": 43, "previousBuild": 42, "sections": sections]]]
    }
    private func data(_ object: [String: Any]) throws -> Data { try JSONSerialization.data(withJSONObject: object) }
}
