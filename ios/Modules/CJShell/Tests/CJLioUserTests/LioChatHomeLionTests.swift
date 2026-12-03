import Testing
@testable import CJLioUser

/// #2328 (build 60 feedback): the empty chat leads with the lion; each shortcut has its own pose.
struct LioChatHomeLionTests {
    @Test func everyPoseIsABundledStickerOfItsOwn() {
        let ids = LioChatHomePose.allCases.map(\.assetID)
        #expect(Set(ids).count == ids.count)
        for id in ids {
            #expect(LioRedesignAssets.asset(id: id) != nil, "\(id)")
        }
    }

    @Test func everyPoseSaysSomethingInBothLanguages() {
        for pose in LioChatHomePose.allCases {
            #expect(!pose.line.en.isEmpty && !pose.line.zh.isEmpty)
        }
        #expect(Set(LioChatHomePose.allCases.map(\.line.en)).count == LioChatHomePose.allCases.count)
    }
}
