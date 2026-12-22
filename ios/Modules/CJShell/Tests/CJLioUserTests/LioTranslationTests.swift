import Foundation
import Testing
@testable import CJLioUser

@MainActor
struct LioTranslationTests {
    @Test func mediaCaptureCannotReturnAfterSwitchingAwayAndBack() {
        var presentation = LioTranslationPresentation()
        presentation.select(.voice)
        let original = presentation.captureID
        #expect(presentation.acceptsCapture(.voice, id: original))

        presentation.select(.photo)
        #expect(!presentation.acceptsCapture(.voice, id: original))
        presentation.select(.voice)
        #expect(!presentation.acceptsCapture(.voice, id: original))
        #expect(presentation.acceptsCapture(.voice, id: presentation.captureID))
    }

    @Test func mediaCaptureCannotReturnAfterOpeningAndClosingHistory() {
        var presentation = LioTranslationPresentation()
        presentation.select(.photo)
        let original = presentation.captureID
        presentation.select(.photo)
        #expect(presentation.acceptsCapture(.photo, id: original))

        presentation.setHistoryOpen(true)
        #expect(!presentation.acceptsCapture(.photo, id: original))
        presentation.setHistoryOpen(false)
        #expect(!presentation.acceptsCapture(.photo, id: original))
        #expect(presentation.acceptsCapture(.photo, id: presentation.captureID))
    }

    @Test func recentTranslationsSurviveReopeningAndCanBeCleared() throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let history = LioTranslationHistory(directory: directory)
        let item = LioRecentTranslation(source: .english, target: .chinese,
                                        input: "Hello", output: "你好", offline: true)
        try history.save([item])
        #expect(try LioTranslationHistory(directory: directory).load() == [item])
        try history.clear()
        #expect(try LioTranslationHistory(directory: directory).load().isEmpty)
    }

    @Test func recordingDoesNotOverwriteUnreadableHistory() throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: directory) }
        let file = directory.appendingPathComponent(LioTranslationHistory.fileName)
        let original = Data("invalid saved data".utf8)
        try original.write(to: file)
        let history = LioTranslationHistory(directory: directory)
        let item = LioRecentTranslation(source: .english, target: .chinese,
                                        input: "Hello", output: "你好", offline: true)
        #expect(throws: DecodingError.self) { try history.record(item) }
        #expect(try Data(contentsOf: file) == original)
    }

    @Test func retiredAccountCannotRecreateTranslationHistory() throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        var current = true
        let history = LioTranslationHistory(directory: directory, isCurrent: { current })
        let item = LioRecentTranslation(source: .english, target: .chinese,
                                        input: "Hello", output: "你好", offline: true)
        try history.save([item])
        try history.clear()
        current = false
        #expect(throws: CancellationError.self) { try history.record(item) }
        #expect(throws: CancellationError.self) { try history.load() }
        #expect(throws: CancellationError.self) { try history.clear() }
        #expect(try FileManager.default.contentsOfDirectory(atPath: directory.path).isEmpty)
    }

    @Test func recentTranslationsDecodeLegacyEnglishChineseArchivesAndAllSevenLanguages() throws {
        let legacyJSON = Data("""
        [
          {
            "id": "00000000-0000-0000-0000-000000000001",
            "source": "en-US",
            "target": "zh-CN",
            "input": "Hello",
            "output": "你好",
            "offline": true
          },
          {
            "id": "00000000-0000-0000-0000-000000000002",
            "source": "zh-CN",
            "target": "en-US",
            "input": "茶",
            "output": "Tea",
            "offline": false
          }
        ]
        """.utf8)
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: directory) }
        try legacyJSON.write(to: directory.appendingPathComponent(LioTranslationHistory.fileName))

        let loaded = try LioTranslationHistory(directory: directory).load()
        #expect(loaded.count == 2)
        #expect(loaded[0].source == .english && loaded[0].target == .chinese && loaded[0].offline)
        #expect(loaded[1].source == .chinese && loaded[1].target == .english && !loaded[1].offline)

        let sevenEntries = LioTranslationLanguage.allCases.filter { $0 != .chinese }.map { traveller in
            LioRecentTranslation(source: traveller, target: .chinese, input: "hi-\(traveller.wireCode)",
                                 output: "你好", offline: false)
        }
        try LioTranslationHistory(directory: directory).save(sevenEntries)
        #expect(try LioTranslationHistory(directory: directory).load() == sevenEntries)
    }
}
