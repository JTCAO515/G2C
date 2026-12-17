import Foundation
import Testing
@testable import CJLioUser

/// "How Lio sees you" (#2672): answering what Lio noticed, and the data file's lifetime.
@MainActor struct LioMeLioViewTests {
    @MainActor final class Service {
        var owner = UUID()
        var items = [Service.item("a"), Service.item("b")]
        var loadFailure: LioLioViewFailure?
        var answerFailure: LioLioViewFailure?
        var answers: [(id: String, revision: String, right: Bool, action: UUID)] = []

        static func item(_ id: String, revision: String = "1") -> LioNoticedItem {
            LioNoticedItem(id: id, text: "text \(id)", times: 2, lastSeen: Date(timeIntervalSince1970: 0), revision: revision)
        }

        var source: LioNoticedSource {
            LioNoticedSource(owner: owner, load: { [self] in
                if let loadFailure { throw loadFailure }
                return items
            }, answer: { [self] item, right, action in
                answers.append((item.id, item.revision, right, action))
                if let answerFailure { throw answerFailure }
                items.removeAll { $0.id == item.id }
            })
        }
    }

    @Test func theSwitchIsOffUnlessTheBuildSaysYes() {
        #expect(!LioMeLioViewFeature.enabled(infoValue: nil))
        #expect(!LioMeLioViewFeature.enabled(infoValue: ""))
        #expect(!LioMeLioViewFeature.enabled(infoValue: "NO"))
        #expect(LioMeLioViewFeature.enabled(infoValue: "YES"))
    }

    @Test func nothingIsShownWithoutASourceOrWithTheServiceOff() async {
        let model = LioNoticedModel()
        await model.load(nil)
        #expect(model.items == nil)
        let service = Service()
        service.loadFailure = .off
        await model.load(service.source)
        #expect(model.items == nil)
    }

    @Test(arguments: [true, false])
    func anAnswerThatTookEffectTakesTheItemAway(right: Bool) async throws {
        let service = Service()
        let model = LioNoticedModel()
        await model.load(service.source)
        let first = try #require(model.items?.first)
        await model.answer(first, right: right)
        #expect(service.answers.map(\.right) == [right])
        #expect(model.items?.map(\.id) == ["b"])
        #expect(model.problem == nil)
    }

    @Test func tryingAgainAfterNoAnswerIsTheSameRequest() async throws {
        let service = Service()
        let model = LioNoticedModel()
        await model.load(service.source)
        let first = try #require(model.items?.first)
        service.answerFailure = .unavailable
        await model.answer(first, right: true)
        #expect(model.problem == .unavailable)
        #expect(model.items?.map(\.id) == ["a", "b"])
        service.answerFailure = nil
        await model.answer(first, right: true)
        #expect(service.answers.count == 2)
        #expect(service.answers[0].action == service.answers[1].action)
    }

    @Test func theOtherAnswerIsAnotherRequest() async throws {
        let service = Service()
        let model = LioNoticedModel()
        await model.load(service.source)
        let first = try #require(model.items?.first)
        service.answerFailure = .unavailable
        await model.answer(first, right: true)
        await model.answer(first, right: false)
        #expect(service.answers[0].action != service.answers[1].action)
    }

    @Test func anItemThatChangedIsReadAgainAndNotAnswered() async throws {
        let service = Service()
        let model = LioNoticedModel()
        await model.load(service.source)
        let first = try #require(model.items?.first)
        service.answerFailure = .stale
        service.items = [Service.item("a", revision: "2")]
        await model.answer(first, right: true)
        #expect(model.problem == .changed)
        #expect(model.items == [Service.item("a", revision: "2")])
        // The old row can no longer be answered.
        await model.answer(first, right: true)
        #expect(service.answers.count == 1)
    }

    @Test func aServiceSwitchedOffWhileAnsweringHidesThePart() async throws {
        let service = Service()
        let model = LioNoticedModel()
        await model.load(service.source)
        service.answerFailure = .off
        await model.answer(try #require(model.items?.first), right: false)
        #expect(model.items == nil)
    }

    @Test func anotherAccountDoesNotSeeTheLastOnesItems() async {
        let first = Service(), second = Service()
        let model = LioNoticedModel()
        await model.load(first.source)
        #expect(model.items?.count == 2)
        second.loadFailure = .unavailable
        await model.load(second.source)
        #expect(model.items == nil)
    }

    @Test func aFailedReadKeepsWhatThisAccountWasShown() async {
        let service = Service()
        let model = LioNoticedModel()
        await model.load(service.source)
        service.loadFailure = .unavailable
        await model.load(service.source)
        #expect(model.items?.count == 2)
    }

    private func folder() -> URL {
        FileManager.default.temporaryDirectory.appendingPathComponent("lio-view-test-\(UUID().uuidString)", isDirectory: true)
    }

    @Test func theFileHoldsWhatTheServiceSentAndGoesWhenDiscarded() async throws {
        let model = LioDataExportModel(folder: folder())
        let sent = Data(#"{"memories":[]}"#.utf8)
        await model.prepare(LioDataExportSource(owner: UUID(), fetch: { sent }))
        guard case .ready(let file) = model.state else { Issue.record("not ready"); return }
        #expect(try Data(contentsOf: file) == sent)
        model.discard()
        #expect(model.state == .idle)
        #expect(!FileManager.default.fileExists(atPath: file.path))
    }

    @Test func aFailedExportLeavesNoFile() async {
        let place = folder()
        let model = LioDataExportModel(folder: place)
        await model.prepare(LioDataExportSource(owner: UUID(), fetch: { throw LioLioViewFailure.unavailable }))
        #expect(model.state == .failed)
        #expect(!FileManager.default.fileExists(atPath: place.path))
    }

    @Test func anExportSwitchedOffIsNoLongerOffered() async {
        let model = LioDataExportModel(folder: folder())
        await model.prepare(LioDataExportSource(owner: UUID(), fetch: { throw LioLioViewFailure.off }))
        #expect(!model.offered)
        #expect(model.state == .idle)
    }

    @Test func aFileThatArrivesAfterThePageWentAwayIsNotWritten() async {
        let place = folder()
        let model = LioDataExportModel(folder: place)
        await model.prepare(LioDataExportSource(owner: UUID(), fetch: {
            model.discard()
            return Data("{}".utf8)
        }))
        #expect(model.state == .idle)
        #expect(!FileManager.default.fileExists(atPath: place.path))
    }
}
