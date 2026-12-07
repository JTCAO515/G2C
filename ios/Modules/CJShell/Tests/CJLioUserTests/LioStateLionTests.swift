import Testing
@testable import CJLioUser

/// #2330: with G2C_RD_LION_STATES_ENABLED on, the tool states show a bundled lion sticker instead of the eyes.
struct LioStateLionTests {
    @Test func everyStateHasABundledStickerOfItsOwn() {
        let kinds: [LioStateKind] = [.empty, .error, .offline]
        let ids = kinds.map(\.stickerID)
        #expect(Set(ids).count == ids.count)
        for id in ids {
            #expect(LioRedesignAssets.asset(id: id)?.kind == .sticker, "\(id)")
        }
    }

    @Test func errorAndOfflineUseThePosesTheStickerListIntended() {
        // The sticker list (#2138): "sheepish, paws spread, for error states" and "curled up asleep, for offline".
        #expect(LioStateKind.error.stickerID == "lio.sticker.oops")
        #expect(LioStateKind.offline.stickerID == "lio.sticker.sleep")
    }

    @Test func theLionIsOffUnlessItsOwnFlagIsOn() {
        #expect(!LioRedesignFlags(info: [:])[.lionStates])
        #expect(!LioRedesignFlags(info: ["G2CRDEyesEnabled": "YES"])[.lionStates])
        #expect(LioRedesignFlags(info: ["G2CRDLionStatesEnabled": "YES"])[.lionStates])
    }
}
