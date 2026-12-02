import Foundation
import Testing
@testable import CJLioUser

struct LioBuildUpdatesTests {
    @Test func bundledBookKeepsOnlyCurrentAndPreviousAndBothLanguages() throws {
        let book = try LioBuildUpdates.bundled.get()
        #expect(book.currentBuild == 60)
        #expect(book.releases.map(\.build) == [60, 59])
        let current = try book.release(for: 60)
        let previous = try book.release(for: 59)
        #expect(current.previousBuild == 59)
        #expect(current.sections.map(\.id) == [.changes, .comparison, .testing, .known, .service])
        // The first line of the TestFlight notes (typed in App Store Connect) is "58.2（速度与稳定性）+ 新界面" so the build is not taken for another release (JT 2026-11-28).
        // Build 60 also turns on the R1 redesign flags (#2136; JT 2026-12-02 chose every R1 flag on for this internal build).
        #expect(current.whatToTest(.chinese).contains("58.2（速度与稳定性）+ 新界面"))
        #expect(current.whatToTest(.english).contains("58.2 (speed and stability) + new look"))
        #expect(current.whatToTest(.chinese).contains("亮给对方看"))
        #expect(current.whatToTest(.english).contains("Reduce Motion"))
        #expect(current.whatToTest(.chinese).contains("回答出现得更快"))
        #expect(current.whatToTest(.english).contains("Answers show up sooner"))
        #expect(current.whatToTest(.chinese).contains("人有点多，正在排队"))
        #expect(current.whatToTest(.english).contains("You’re in the queue"))
        #expect(previous.previousBuild == 58)
        #expect(previous.whatToTest(.chinese).contains("58.1"))
        #expect(previous.whatToTest(.english).contains("58.1"))
        #expect(previous.whatToTest(.chinese).contains("「工具」从 15 个减到 9 个"))
        #expect(previous.whatToTest(.english).contains("Tools go from 15 to 9"))
        #expect(previous.whatToTest(.chinese).contains("航班号的服务暂时关着"))
        #expect(previous.whatToTest(.english).contains("flight number service is switched off"))
        #expect(throws: LioBuildUpdates.Failure.unlistedBuild) { try book.release(for: 58) }
        #expect(throws: LioBuildUpdates.Failure.unlistedBuild) { try book.release(for: 57) }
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
