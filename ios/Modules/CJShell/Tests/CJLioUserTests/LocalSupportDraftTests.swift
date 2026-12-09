import Foundation
import Testing
@testable import CJLioUser

@MainActor struct LocalSupportDraftTests {
    @Test func changesSurviveARecreatedEditorAndClearRemovesTheDraft() {
        var stored: String?
        let storage = LocalSupportDraftStorage(load: { stored }, save: { stored = $0 }, clear: { stored = nil })
        let first = LocalSupportDraft(storage: storage)
        first.load()
        first.edit("第一行\nSecond line")
        let second = LocalSupportDraft(storage: storage)
        second.load()
        #expect(second.text == "第一行\nSecond line")
        second.clear()
        #expect(second.text.isEmpty)
        #expect(stored == nil)
    }

    @Test func excessCharactersKeepTheLastSavedDraft() {
        var stored: String?
        let storage = LocalSupportDraftStorage(load: { stored }, save: { stored = $0 }, clear: { stored = nil })
        let draft = LocalSupportDraft(storage: storage)
        draft.load()
        let maximum = String(repeating: "旅", count: 1000)
        draft.edit(maximum)
        draft.edit(maximum + "人")
        #expect(draft.text == maximum)
        #expect(stored == maximum)
        #expect(draft.problem == .tooLong)
    }

    @Test func failedKeyboardEraseCanBeRetriedWithoutReenteringText() {
        struct Unavailable: Error {}
        var stored: String? = "Saved draft"
        var clearAttempts = 0
        let storage = LocalSupportDraftStorage(load: { stored }, save: { stored = $0 }, clear: {
            clearAttempts += 1
            if clearAttempts == 1 { throw Unavailable() }
            stored = nil
        })
        let draft = LocalSupportDraft(storage: storage)
        draft.load()
        draft.edit("")
        #expect(draft.text.isEmpty)
        #expect(draft.problem == .cannotClear)
        #expect(stored == "Saved draft")
        #expect(draft.canClear)

        draft.clear()
        #expect(clearAttempts == 2)
        #expect(stored == nil)
        #expect(draft.problem == nil)
        #expect(!draft.canClear)
    }

    @Test func loadFailureDoesNotOverwriteStoredData() {
        struct Unavailable: Error {}
        var writes = 0
        let storage = LocalSupportDraftStorage(load: { throw Unavailable() },
                                               save: { _ in writes += 1 }, clear: {})
        let draft = LocalSupportDraft(storage: storage)
        draft.load()
        draft.edit("test")
        #expect(!draft.canEdit)
        #expect(draft.problem == .cannotLoad)
        #expect(writes == 0)
    }

    @Test func aDraftOverTheByteLimitIsTooLargeAndKeepsTheLastSavedText() {
        var saved: String?
        let draft = LocalSupportDraft(storage: .init(load: { saved }, save: { saved = $0 }, clear: { saved = nil }))
        draft.load()
        draft.edit("Short")
        let family = String(repeating: "👨‍👩‍👧‍👦", count: 700)
        #expect(family.count <= LocalSupportDraft.limit && family.utf8.count > LocalSupportDraft.byteLimit)
        draft.edit(family)
        #expect(draft.problem == .tooLarge)
        #expect(saved == "Short")
    }

    @Test func aMigratedDraftOverTheByteLimitCanBeShortenedButNotGrown() {
        let family = String(repeating: "👨‍👩‍👧‍👦", count: 1000)
        var saved: String? = family
        let draft = LocalSupportDraft(storage: .init(load: { saved }, save: { saved = $0 }, clear: { saved = nil }))
        draft.load()
        #expect(draft.text == family)
        let shorter = String(family.dropLast())
        draft.edit(shorter)
        #expect(draft.problem == nil && saved == shorter)
        draft.edit(shorter + "a")
        #expect(draft.problem == .tooLarge && saved == shorter)

        // Deleting one character at a time until inside the limit; every step is saved.
        var text = shorter
        while text.utf8.count >= LocalSupportDraft.byteLimit {   // stop with room for one more byte
            text.removeLast()
            draft.edit(text)
            #expect(draft.problem == nil && saved == text)
        }
        draft.edit(text + "a")
        #expect(draft.problem == nil && saved == text + "a")
    }
}
