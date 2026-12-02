import Testing
@testable import CJLioUser

struct LioArrivalInviteTests {
    @Test func codeLivesOnlyInItsDraft() {
        let newDraft = LioArrivalInviteDraft()
        var openDraft = LioArrivalInviteDraft()
        let sample = "example-invite"
        openDraft.code = sample

        #expect(openDraft.renderableCode == sample)
        #expect(newDraft.renderableCode == nil)
        #expect(LioArrivalInviteDraft().renderableCode == nil)
    }

    @Test func onlyEmptyInputDisablesSharingAndOtherTextIsKeptVerbatim() {
        var draft = LioArrivalInviteDraft()
        #expect(draft.renderableCode == nil)
        draft.code = " \n\t "
        #expect(draft.renderableCode == nil)
        draft.code = " a b🙂 "
        #expect(draft.renderableCode == " a b🙂 ")
    }
}
