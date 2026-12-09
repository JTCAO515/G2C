import Testing
@testable import CJLioUser

/// U-5 (#2840): the status words are locked here; changing one is a deliberate edit of this table.
struct LioStatusCopyTests {
    @Test func theTripStatesReadAsTheTableSays() {
        let table: [(LioTripStatus, String, String)] = [
            (.saved, "Trip saved", "行程已保存"),
            (.ticketPending, "Ticket to confirm", "票待确认"),
            (.notBooked, "Not booked yet", "尚未预订"),
        ]
        #expect(table.map(\.0) == LioTripStatus.allCases)
        for (status, en, zh) in table {
            #expect(LioStatusCopy.title(status, .english) == en)
            #expect(LioStatusCopy.title(status, .chinese) == zh)
        }
        #expect(LioStatusCopy.detail(.saved, .chinese) == "这份计划已经存好。保存行程不等于订了票。")
        #expect(LioStatusCopy.detail(.saved, .english) == "Your plan is kept. Saving it does not book any ticket.")
        #expect(LioStatusCopy.detail(.notBooked, .chinese) == "这里需要提前预订，Lio 不会替你订。")
        #expect(LioStatusCopy.detail(.ticketPending, .chinese) == "你记下了这张票，但还没有确认订好。出发前请到官方渠道核对。")
        #expect(LioStatusCopy.tone(.saved) == .done)
        #expect(LioStatusCopy.tone(.ticketPending) == .waiting)
        #expect(LioStatusCopy.tone(.notBooked) == .waiting)
    }

    @Test func casesFollowTheServersWriteStatusInOrder() {
        // lio_harness/data.py: WRITE_KINDS and WRITE_STATES. The decoder that reads a status line maps these names.
        let kinds = ["trip_save", "memory_write", "memory_delete"]
        let states = ["submitted_unknown", "done", "failed", "stopping", "proposed"]
        #expect(LioWriteKind.allCases == [.tripSave, .memoryWrite, .memoryDelete] && kinds.count == LioWriteKind.allCases.count)
        #expect(LioWriteState.allCases == [.submittedUnknown, .done, .failed, .stopping, .proposed]
                && states.count == LioWriteState.allCases.count)
    }

    @Test func theWriteLinesReadAsTheTableSays() {
        let line = { (kind: LioWriteKind, state: LioWriteState, language: LioLanguage) in
            LioStatusCopy.line(kind, state, label: "上海第一天", language)
        }
        #expect(line(.tripSave, .done, .chinese) == "已保存「上海第一天」")
        #expect(line(.tripSave, .submittedUnknown, .chinese) == "正在确认「上海第一天」是否已保存")
        #expect(line(.tripSave, .failed, .chinese) == "没能保存「上海第一天」")
        #expect(line(.tripSave, .stopping, .chinese) == "「上海第一天」已停止使用，还在清理")
        #expect(line(.tripSave, .proposed, .chinese) == "「上海第一天」的修改已准备好，你确认后才会改")
        #expect(line(.memoryWrite, .done, .chinese) == "已记下「上海第一天」")
        #expect(line(.memoryDelete, .done, .chinese) == "已删除「上海第一天」")
        #expect(LioStatusCopy.line(.tripSave, .done, label: "Day 1 in Shanghai", .english) == "Saved “Day 1 in Shanghai”")
        #expect(LioStatusCopy.line(.tripSave, .submittedUnknown, label: "Day 1 in Shanghai", .english)
                == "Checking whether “Day 1 in Shanghai” was saved")
        #expect(LioStatusCopy.line(.memoryWrite, .done, label: "no spicy food", .english) == "Lio will remember “no spicy food”")
    }

    @Test func aFailureCarriesItsReasonAndOnlyAFailure() {
        #expect(LioStatusCopy.line(.tripSave, .failed, label: "第二天", reason: " 这一天已经过去了 ", .chinese)
                == "没能保存「第二天」：这一天已经过去了")
        #expect(LioStatusCopy.line(.tripSave, .failed, label: "Day 2", reason: "that day has passed", .english)
                == "Could not save “Day 2”: that day has passed")
        #expect(LioStatusCopy.line(.tripSave, .done, label: "第二天", reason: "这一天已经过去了", .chinese) == "已保存「第二天」")
    }

    @Test func aBlankLabelReadsAsTheKindsNoun() {
        #expect(LioStatusCopy.line(.tripSave, .done, label: "  ", .chinese) == "已保存行程")
        #expect(LioStatusCopy.line(.tripSave, .done, label: "", .english) == "Saved your trip")
        #expect(LioStatusCopy.line(.memoryDelete, .done, label: "", .chinese) == "已删除这条")
    }

    @Test func everyStateHasAToneASymbolAndTheRightNextStep() {
        #expect(LioStatusCopy.tone(.done) == .done)
        #expect(LioStatusCopy.tone(.failed) == .failed)
        for state in [LioWriteState.submittedUnknown, .stopping, .proposed] { #expect(LioStatusCopy.tone(state) == .waiting) }
        for state in LioWriteState.allCases { #expect(!LioStatusCopy.symbol(state).isEmpty) }
        for status in LioTripStatus.allCases { #expect(!LioStatusCopy.symbol(status).isEmpty) }
        #expect(LioStatusCopy.next(.tripSave, .done, .chinese) == nil)
        #expect(LioStatusCopy.next(.tripSave, .stopping, .chinese) == nil)
        #expect(LioStatusCopy.next(.tripSave, .submittedUnknown, .chinese) == "不用重发，结果出来会自动更新。")
        #expect(LioStatusCopy.next(.tripSave, .failed, .english) == "Ask Lio to try again.")
    }

    @Test func noLineClaimsABooking() {
        var all: [String] = []
        for language in [LioLanguage.english, .chinese] {
            for status in LioTripStatus.allCases {
                all += [LioStatusCopy.title(status, language), LioStatusCopy.detail(status, language)]
            }
            for kind in LioWriteKind.allCases {
                for state in LioWriteState.allCases {
                    all.append(LioStatusCopy.line(kind, state, label: "", language))
                    all.append(LioStatusCopy.line(kind, state, label: "故宫", reason: "x", language))
                    if let next = LioStatusCopy.next(kind, state, language) { all.append(next) }
                }
            }
        }
        for text in all {
            for claim in LioStatusCopy.bookingClaims {
                #expect(!text.lowercased().contains(claim), "\(text) says \(claim)")
            }
        }
        // Only `done` may say it is saved, remembered or deleted.
        for kind in LioWriteKind.allCases {
            for state in LioWriteState.allCases where state != .done {
                let zh = LioStatusCopy.line(kind, state, label: "X", .chinese)
                #expect(!zh.hasPrefix("已保存") && !zh.hasPrefix("已记下") && !zh.hasPrefix("已删除"), "\(zh)")
            }
        }
    }
}
