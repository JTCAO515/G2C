import Testing
@testable import CJLioUser

struct LioTripCanvasNewerCopyTests {
    @Test func switchingExplainsWhichChangesCarryOver() {
        let zh = LioTripCanvasNewerCopy.detail(.chinese)
        let en = LioTripCanvasNewerCopy.detail(.english)
        for phrase in ["仍是本机版本", "保留「想去」", "手动添加的地点会留在同一天", "新版少了这一天就移到「想去」",
                       "以新版为准", "其他调整可能丢失"] {
            #expect(zh.contains(phrase))
        }
        for phrase in ["still viewing the version on this phone", "keeps your “Want to go” list",
                       "Stops you added stay on the same day", "go to “Want to go” if that day is missing",
                       "Stops in both plans follow the new schedule", "Other edits may be lost"] {
            #expect(en.contains(phrase))
        }
    }

    @Test func undoRestoresTheWholeVersionWhileAvailable() {
        let zh = LioTripCanvasNewerCopy.detail(.chinese)
        let en = LioTripCanvasNewerCopy.detail(.english)
        #expect(zh.contains("再次编辑或关闭底部提示条前，可以撤销整次换版"))
        #expect(en.contains("Use Undo at the bottom to restore the whole previous version"))
        #expect(en.contains("before making another edit or closing the bar"))
        for claim in ["替换你的改动", "全部保留", "保留所有", "随时撤销", "replaces your changes",
                      "keeps all", "replaces all", "undo anytime"] {
            #expect(!(zh + en).lowercased().contains(claim))
        }
    }
}
