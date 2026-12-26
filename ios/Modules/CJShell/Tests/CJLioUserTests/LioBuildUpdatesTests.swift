import Foundation
import Testing
@testable import CJLioUser

struct LioBuildUpdatesTests {
    @Test func bundledBookKeepsOnlyCurrentAndPreviousAndBothLanguages() throws {
        let book = try LioBuildUpdates.bundled.get()
        #expect(book.currentBuild == 107)
        #expect(book.releases.map(\.build) == [107, 106])
        let current = try book.release(for: 107)
        let previous = try book.release(for: 106)
        #expect(current.previousBuild == 106)
        #expect(current.sections.map(\.id) == [.changes, .comparison, .testing, .known, .service])
        #expect(current.whatToTest(.chinese).contains("107（内部测试组）"))
        #expect(current.whatToTest(.english).contains("107 (internal testing group)"))
        #expect(current.whatToTest(.chinese).contains("实时活动"))
        #expect(current.whatToTest(.english).contains("Live Activities"))
        #expect(current.whatToTest(.chinese).contains("15 项"))
        #expect(current.whatToTest(.english).contains("15 published"))
        #expect(current.whatToTest(.chinese).contains("87 项"))
        #expect(current.whatToTest(.english).contains("80 to 87"))
        #expect(current.whatToTest(.chinese).contains("预览演示模式"))
        #expect(current.whatToTest(.english).contains("Preview Mode"))
        #expect(current.whatToTest(.chinese).contains("不产生真实扣款"))
        #expect(current.whatToTest(.english).contains("zero real charges"))
        #expect(current.whatToTest(.chinese).contains("不发外部测试员"))
        #expect(current.whatToTest(.english).contains("not to external testers"))
        #expect(previous.previousBuild == 105)
        #expect(previous.whatToTest(.chinese).contains("106（内部测试组）"))
        #expect(previous.whatToTest(.english).contains("106 (internal testing group)"))
        #expect(previous.whatToTest(.chinese).contains("中文出示卡"))
        #expect(previous.whatToTest(.english).contains("Chinese Cards"))
        #expect(previous.whatToTest(.chinese).contains("不发外部测试员"))
        #expect(previous.whatToTest(.english).contains("not to external testers"))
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
