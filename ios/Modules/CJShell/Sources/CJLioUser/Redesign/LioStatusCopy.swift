import Foundation

/// U-5 (#2840): one set of words for where a trip and a write stand, in the trip pages, the home and the chat.
///
/// Three trip states keep "saved", "ticket to confirm" and "not booked" apart: saving a plan never books anything, so
/// no line here says booked, reserved or confirmed. Write results follow the new chain's `WriteStatus`
/// (`lio_harness/data.py`: `WRITE_KINDS` × `WRITE_STATES`), case for case in the same order. The server names are
/// mapped where the status line is decoded (a client module), not here: user-copy sources carry no wire words
/// (`LioCopyTests.userCopyHasZeroBackendTerms`). Words only: the views pick them up in their own PRs
/// (docs/design/lio-status-copy.md says where).
public enum LioTripStatus: String, CaseIterable, Sendable {
    /// The plan is stored. Says nothing about tickets.
    case saved
    /// The traveler noted a ticket that is not confirmed. No trip field carries this yet (P4/F add it); the words wait.
    case ticketPending
    /// The place needs booking ahead (`LioPlace.ticket.booking == .required`) and nothing says it is booked.
    case notBooked
}

/// `WriteStatus.kind` on the server, in its order: trip_save, memory_write, memory_delete.
public enum LioWriteKind: CaseIterable, Sendable {
    case tripSave, memoryWrite, memoryDelete
}

/// `WriteStatus.state` on the server: the four results of #2654, plus `proposed` (drawn up, waiting for the traveler).
/// In the server's order.
public enum LioWriteState: CaseIterable, Sendable {
    case submittedUnknown, done, failed, stopping, proposed
}

/// How a status looks (R1): done is jade, waiting or unknown is neutral with a hint, failed is vermilion with a next
/// step.
public enum LioStatusTone: Sendable, Equatable {
    case done, waiting, failed
}

public enum LioStatusCopy {
    // MARK: Trip

    public static func title(_ status: LioTripStatus, _ language: LioLanguage) -> String {
        switch status {
        case .saved: language.text("Trip saved", "行程已保存")
        case .ticketPending: language.text("Ticket to confirm", "票待确认")
        case .notBooked: language.text("Not booked yet", "尚未预订")
        }
    }

    /// One line under the title: what it means and, where something is left to do, what.
    public static func detail(_ status: LioTripStatus, _ language: LioLanguage) -> String {
        switch status {
        case .saved:
            language.text("Your plan is kept. Saving it does not book any ticket.",
                          "这份计划已经存好。保存行程不等于订了票。")
        case .ticketPending:
            language.text("You noted this ticket, but it is not confirmed. Check it with the official channel before you go.",
                          "你记下了这张票，但还没有确认订好。出发前请到官方渠道核对。")
        case .notBooked:
            language.text("Book this ahead. Lio does not book it for you.",
                          "这里需要提前预订，Lio 不会替你订。")
        }
    }

    public static func tone(_ status: LioTripStatus) -> LioStatusTone {
        switch status {
        case .saved: .done
        case .ticketPending, .notBooked: .waiting
        }
    }

    public static func symbol(_ status: LioTripStatus) -> String {
        switch status {
        case .saved: "checkmark.circle.fill"
        case .ticketPending: "ticket"
        case .notBooked: "exclamationmark.circle"
        }
    }

    // MARK: Writes

    /// The line for one write. `label` is `WriteStatus.label`, the object in the traveler's words ("上海第一天");
    /// `reason` is `WriteStatus.reason`, shown only for a failure. A blank label reads as the kind's own noun.
    public static func line(_ kind: LioWriteKind, _ state: LioWriteState, label: String, reason: String = "",
                            _ language: LioLanguage) -> String {
        let object = quoted(label, kind, language)
        let cause = reason.trimmingCharacters(in: .whitespacesAndNewlines)
        switch (state, kind) {
        case (.submittedUnknown, .tripSave):
            return language.text("Checking whether \(object) was saved", "正在确认\(object)是否已保存")
        case (.submittedUnknown, .memoryWrite):
            return language.text("Checking whether Lio remembered \(object)", "正在确认是否已记下\(object)")
        case (.submittedUnknown, .memoryDelete):
            return language.text("Checking whether \(object) was deleted", "正在确认\(object)是否已删除")
        case (.done, .tripSave):
            return language.text("Saved \(object)", "已保存\(object)")
        case (.done, .memoryWrite):
            return language.text("Lio will remember \(object)", "已记下\(object)")
        case (.done, .memoryDelete):
            return language.text("Deleted \(object)", "已删除\(object)")
        case (.failed, .tripSave):
            return failure(language.text("Could not save \(object)", "没能保存\(object)"), cause, language)
        case (.failed, .memoryWrite):
            return failure(language.text("Lio could not remember \(object)", "没能记下\(object)"), cause, language)
        case (.failed, .memoryDelete):
            return failure(language.text("Could not delete \(object)", "没能删除\(object)"), cause, language)
        case (.stopping, _):
            return language.text("\(object) is no longer used; Lio is still clearing it up",
                                 "\(object)已停止使用，还在清理")
        case (.proposed, .tripSave):
            return language.text("Change to \(object) ready. Nothing is changed until you confirm",
                                 "\(object)的修改已准备好，你确认后才会改")
        case (.proposed, .memoryWrite):
            return language.text("Remember \(object)? Nothing is kept until you confirm", "要记下\(object)吗？你确认后才会记")
        case (.proposed, .memoryDelete):
            return language.text("Delete \(object)? Nothing is deleted until you confirm", "要删除\(object)吗？你确认后才会删")
        }
    }

    /// What the traveler can do next, for the states that leave something to do; nil otherwise.
    public static func next(_ kind: LioWriteKind, _ state: LioWriteState, _ language: LioLanguage) -> String? {
        switch state {
        case .submittedUnknown:
            language.text("No need to send it again. This updates by itself.", "不用重发，结果出来会自动更新。")
        case .failed:
            language.text("Ask Lio to try again.", "可以让 Lio 再试一次。")
        case .proposed:
            language.text("Confirm or turn it down below.", "请在下面确认或不要。")
        case .done, .stopping:
            nil
        }
    }

    public static func tone(_ state: LioWriteState) -> LioStatusTone {
        switch state {
        case .done: .done
        case .submittedUnknown, .stopping, .proposed: .waiting
        case .failed: .failed
        }
    }

    public static func symbol(_ state: LioWriteState) -> String {
        switch state {
        case .done: "checkmark.circle.fill"
        case .submittedUnknown: "clock"
        case .failed: "exclamationmark.triangle.fill"
        case .stopping: "hourglass"
        case .proposed: "questionmark.circle"
        }
    }

    // MARK: Helpers

    /// Words that claim a booking. None of the lines above may contain them: saving a plan books nothing (a test).
    static let bookingClaims = ["已订好", "订好了", "已预订", "已订票", "预订成功", "已出票", "is booked", "are booked",
                                "booked for you", "reservation confirmed", "ticket confirmed", "ticketed"]

    private static func quoted(_ label: String, _ kind: LioWriteKind, _ language: LioLanguage) -> String {
        let trimmed = label.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.isEmpty {
            switch kind {
            case .tripSave: return language.text("your trip", "行程")
            case .memoryWrite, .memoryDelete: return language.text("this", "这条")
            }
        }
        return language.text("“\(trimmed)”", "「\(trimmed)」")
    }

    private static func failure(_ head: String, _ reason: String, _ language: LioLanguage) -> String {
        reason.isEmpty ? head : language.text("\(head): \(reason)", "\(head)：\(reason)")
    }
}
