import Foundation
import Testing
@testable import CJLioUser

/// U-5 (#2840): the status words are locked here, every line in both languages; changing one is a deliberate edit of
/// this table.
struct LioStatusCopyTests {
    /// The chat's trip card keeps its 已存 / SAVED seal; VoiceOver reads the table's "Trip saved" for it (§4). The card is
    /// iOS-only and generic, so the source is checked.
    /// The trip plan page and the saved-trip card say the table's "Trip saved" (§4), the plan page with its detail
    /// line; the old "Saved to Trips" is gone from both. iOS-only views, so the sources are checked.
    @Test func theTripPagesSayTheSavedTitle() throws {
        let sources = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Sources/CJLioUser")
        let plan = try String(contentsOf: sources.appendingPathComponent("LioItineraryTimelineView.swift"), encoding: .utf8)
        let trips = try String(contentsOf: sources.appendingPathComponent("LioTripsView.swift"), encoding: .utf8)
        #expect(plan.contains("Label(LioStatusCopy.title(.saved, language), systemImage: \"bookmark.fill\")"))
        #expect(plan.contains("Text(LioStatusCopy.detail(.saved, language))"))
        #expect(trips.contains("RunReadableText(text: LioStatusCopy.title(.saved, language) + language.text(\" · View\", \" · 查看\"))"))
        for source in [plan, trips] {
            #expect(!source.contains("Saved to Trips") && !source.contains("已保存到行程"))
        }
    }

    @Test func theChatTripCardSealReadsTheSavedTitle() throws {
        let sources = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Sources/CJLioUser")
        let card = try String(contentsOf: sources.appendingPathComponent("Redesign/LioChatTripCard.swift"), encoding: .utf8)
        #expect(card.contains("accessibilityLabel: saved ? LioStatusCopy.title(.saved, language)"))
        #expect(!card.contains("language.text(\"Saved\", \"已保存\")"))
    }

    @Test func theTripStatesReadAsTheTableSays() {
        let table: [(LioTripStatus, String, String, String, String)] = [
            (.saved, "Trip saved", "行程已保存",
             "Your plan is kept. Saving it does not book any ticket.", "这份计划已经存好。保存行程不等于订了票。"),
            (.ticketPending, "Ticket to confirm", "票待确认",
             "You told Lio you have this ticket. Lio cannot see the order, so check it with the official channel before you go.",
             "你告诉过 Lio 有这张票。Lio 看不到订单，出发前请到官方渠道核对。"),
            (.bookAhead, "Book ahead", "需要提前预订",
             "This place takes bookings ahead. Lio does not book it for you.", "这里需要提前预订，Lio 不会替你订。"),
        ]
        #expect(table.map(\.0) == LioTripStatus.allCases)
        for (status, en, zh, enDetail, zhDetail) in table {
            #expect(LioStatusCopy.title(status, .english) == en)
            #expect(LioStatusCopy.title(status, .chinese) == zh)
            #expect(LioStatusCopy.detail(status, .english) == enDetail)
            #expect(LioStatusCopy.detail(status, .chinese) == zhDetail)
        }
        #expect(LioStatusCopy.tone(.saved) == .done)
        #expect(LioStatusCopy.tone(.ticketPending) == .waiting)
        #expect(LioStatusCopy.tone(.bookAhead) == .waiting)
    }

    /// Reads `WRITE_KINDS` and `WRITE_STATES` from the server's source, so a renamed or reordered case fails here.
    @Test func casesFollowTheServersWriteStatusInOrder() throws {
        let repo = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent() // CJShell
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent() // repo
        let source = try String(contentsOf: repo.appendingPathComponent("backend/cj_api/lio_harness/data.py"), encoding: .utf8)
        func tuple(_ name: String) throws -> [String] {
            let line = try #require(source.split(separator: "\n").first { $0.hasPrefix(name + " = (") })
            return line.split(separator: "'").enumerated().filter { $0.offset % 2 == 1 }.map { String($0.element) }
        }
        let kinds: [LioWriteKind: String] = [.tripSave: "trip_save", .memoryWrite: "memory_write", .memoryDelete: "memory_delete"]
        let states: [LioWriteState: String] = [.submittedUnknown: "submitted_unknown", .done: "done", .failed: "failed",
                                               .stopping: "stopping", .proposed: "proposed"]
        #expect(try tuple("WRITE_KINDS") == LioWriteKind.allCases.map { kinds[$0]! })
        #expect(try tuple("WRITE_STATES") == LioWriteState.allCases.map { states[$0]! })
    }

    @Test func theWriteLinesReadAsTheTableSays() {
        // Every kind × state, label 「上海第一天」 / “Day 1”.
        let zh: [LioWriteKind: [LioWriteState: String]] = [
            .tripSave: [.submittedUnknown: "正在确认「上海第一天」是否已保存", .done: "已保存「上海第一天」",
                        .failed: "没能保存「上海第一天」", .stopping: "保存「上海第一天」已停下，存储的副本还在清理",
                        .proposed: "「上海第一天」的修改已准备好，你确认后才会改"],
            .memoryWrite: [.submittedUnknown: "正在确认是否已记下「上海第一天」", .done: "已记下「上海第一天」",
                           .failed: "没能记下「上海第一天」", .stopping: "「上海第一天」已停止使用，存储的副本还在清理",
                           .proposed: "要记下「上海第一天」吗？你确认后才会记"],
            .memoryDelete: [.submittedUnknown: "正在确认「上海第一天」是否已删除", .done: "已删除「上海第一天」",
                            .failed: "没能删除「上海第一天」", .stopping: "「上海第一天」已停止使用，存储的副本还在清理",
                            .proposed: "要删除「上海第一天」吗？你确认后才会删"],
        ]
        let en: [LioWriteKind: [LioWriteState: String]] = [
            .tripSave: [.submittedUnknown: "Checking whether “Day 1” was saved", .done: "Saved “Day 1”",
                        .failed: "Could not save “Day 1”", .stopping: "Saving “Day 1” was stopped; the stored copy is still being cleared",
                        .proposed: "A change to “Day 1” is ready. Nothing changes until you confirm"],
            .memoryWrite: [.submittedUnknown: "Checking whether Lio remembered “Day 1”", .done: "Lio will remember “Day 1”",
                           .failed: "Lio could not remember “Day 1”",
                           .stopping: "“Day 1” is no longer used; the stored copy is still being cleared",
                           .proposed: "Remember “Day 1”? Nothing is kept until you confirm"],
            .memoryDelete: [.submittedUnknown: "Checking whether “Day 1” was deleted", .done: "Deleted “Day 1”",
                            .failed: "Could not delete “Day 1”",
                            .stopping: "“Day 1” is no longer used; the stored copy is still being cleared",
                            .proposed: "Delete “Day 1”? Nothing is deleted until you confirm"],
        ]
        for kind in LioWriteKind.allCases {
            for state in LioWriteState.allCases {
                #expect(LioStatusCopy.line(kind, state, label: "上海第一天", .chinese) == zh[kind]?[state])
                #expect(LioStatusCopy.line(kind, state, label: "Day 1", .english) == en[kind]?[state])
            }
        }
    }

    @Test func theNextStepsReadAsTheTableSays() {
        let table: [LioWriteState: (String, String)?] = [
            .submittedUnknown: ("No need to send it again. This updates by itself.", "不用重发，结果出来会自动更新。"),
            .done: nil,
            .failed: ("You can try again.", "可以再试一次。"),
            .stopping: nil,
            .proposed: ("Confirm or turn it down below.", "请在下方确认或放弃。"),
        ]
        for kind in LioWriteKind.allCases {
            for state in LioWriteState.allCases {
                let expected = table[state] ?? nil
                #expect(LioStatusCopy.next(kind, state, .english) == expected?.0)
                #expect(LioStatusCopy.next(kind, state, .chinese) == expected?.1)
            }
        }
    }

    @Test func aFailureCarriesItsReasonAndOnlyAFailure() {
        #expect(LioStatusCopy.line(.tripSave, .failed, label: "第二天", reason: " 这一天已经过去了 ", .chinese)
                == "没能保存「第二天」：这一天已经过去了")
        #expect(LioStatusCopy.line(.tripSave, .failed, label: "Day 2", reason: "that day has passed", .english)
                == "Could not save “Day 2”: that day has passed")
        for state in LioWriteState.allCases where state != .failed {
            for language in [LioLanguage.english, .chinese] {
                #expect(LioStatusCopy.line(.tripSave, state, label: "X", reason: "REASON", language)
                        == LioStatusCopy.line(.tripSave, state, label: "X", language))
            }
        }
    }

    @Test func aBlankLabelReadsAsTheKindsNoun() {
        #expect(LioStatusCopy.line(.tripSave, .done, label: "  ", .chinese) == "已保存行程")
        #expect(LioStatusCopy.line(.tripSave, .done, label: "", .english) == "Saved your trip")
        #expect(LioStatusCopy.line(.memoryDelete, .done, label: "", .chinese) == "已删除这条")
        #expect(LioStatusCopy.line(.memoryWrite, .done, label: "", .english) == "Lio will remember this")
    }

    @Test func everyStateHasAToneAndASymbol() {
        #expect(LioStatusCopy.tone(.done) == .done)
        #expect(LioStatusCopy.tone(.failed) == .failed)
        for state in [LioWriteState.submittedUnknown, .stopping, .proposed] { #expect(LioStatusCopy.tone(state) == .waiting) }
        for state in LioWriteState.allCases { #expect(!LioStatusCopy.symbol(state).isEmpty) }
        for status in LioTripStatus.allCases { #expect(!LioStatusCopy.symbol(status).isEmpty) }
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
    }

    /// Only `done` may say it is saved, remembered or deleted, in either language.
    @Test func onlyDoneSaysItIsDone() {
        let claims = ["已保存", "已记下", "已删除", "saved ", "lio will remember", "deleted "]
        for kind in LioWriteKind.allCases {
            for state in LioWriteState.allCases where state != .done {
                for language in [LioLanguage.english, .chinese] {
                    let text = LioStatusCopy.line(kind, state, label: "X", language).lowercased()
                    #expect(!claims.contains { text.hasPrefix($0) }, "\(text)")
                }
            }
        }
    }
}
