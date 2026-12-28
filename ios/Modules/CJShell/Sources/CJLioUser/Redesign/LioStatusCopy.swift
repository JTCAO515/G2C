import Foundation

/// U-5 (#2840): one set of words for where a trip and a write stand, in the trip pages, the home and the chat.
///
/// Three trip states keep "saved", "ticket to confirm" and "book ahead" apart: saving a plan never books anything, so
/// no line here says booked, reserved or confirmed. Lio cannot see an order, so no line says a place is or is not
/// booked: only what the traveler told Lio and what the place asks for. Write results follow the new chain's `WriteStatus`
/// (`lio_harness/data.py`: `WRITE_KINDS` × `WRITE_STATES`), case for case in the same order. The server names are
/// mapped where the status line is decoded (a client module), not here: user-copy sources carry no wire words
/// (`LioCopyTests.userCopyHasZeroBackendTerms`). Words only: the views pick them up in their own PRs
/// (docs/design/lio-status-copy.md says where).
public enum LioTripStatus: String, CaseIterable, Sendable {
    /// The plan is stored. Says nothing about tickets.
    case saved
    /// The traveler told Lio they have this ticket (the journey NEEDS' `fixed_items[].booking_status`, ADR-0014);
    /// Lio cannot see the order, so it stays to be checked.
    case ticketPending
    /// The place needs booking ahead (`LioPlace.ticket.booking == .required`) and the traveler has not told Lio of a
    /// ticket for it (no fixed item, or one that is only intended).
    case bookAhead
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
        case .saved:
            language.pick(en: "Trip saved", zh: "行程已保存", fr: "Voyage enregistré", ja: "旅程を保存済み", ru: "Поездка сохранена", es: "Viaje guardado", ko: "여행 저장됨", de: "Reise gespeichert")
        case .ticketPending:
            language.pick(en: "Ticket to confirm", zh: "票待确认", fr: "Billet à vérifier", ja: "チケット要確認", ru: "Билет требует проверки", es: "Entrada por comprobar", ko: "티켓 확인 필요", de: "Ticket prüfen")
        case .bookAhead:
            language.pick(en: "Book ahead", zh: "需要提前预订", fr: "À prévoir à l’avance", ja: "事前予約が必要", ru: "Нужна предварительная запись", es: "Reserva con antelación", ko: "사전 예매 필요", de: "Vorab buchen")
        }
    }

    /// One line under the title: what it means and, where something is left to do, what.
    public static func detail(_ status: LioTripStatus, _ language: LioLanguage) -> String {
        switch status {
        case .saved:
            language.pick(
                en: "Your plan is kept. Saving it does not book any ticket.",
                zh: "这份计划已经存好。保存行程不等于订了票。",
                fr: "Votre programme est conservé. L’enregistrer n’achète aucun billet.",
                ja: "このプランは保存されています。保存してもチケットは予約されません。",
                ru: "План сохранён. Само сохранение не оформляет билеты.",
                es: "Tu plan está guardado. Guardarlo no compra ninguna entrada.",
                ko: "일정이 저장되었습니다. 저장만으로는 티켓이 예매되지 않아요.",
                de: "Dein Plan ist gespeichert. Das Speichern bucht noch kein Ticket."
            )
        case .ticketPending:
            language.pick(
                en: "You told Lio you have this ticket. Lio cannot see the order, so check it with the official channel before you go.",
                zh: "你告诉过 Lio 有这张票。Lio 看不到订单，出发前请到官方渠道核对。",
                fr: "Vous avez indiqué avoir ce billet. Lio ne voit pas la commande : vérifiez-la sur le canal officiel avant de partir.",
                ja: "このチケットをお持ちと登録されています。Lio では注文を確認できないため、出発前に公式窓口でご確認ください。",
                ru: "Вы отметили наличие билета. Lio не видит заказ — проверьте его на официальном сайте перед выходом.",
                es: "Indicaste que tienes esta entrada. Lio no puede ver el pedido; compruébalo en el canal oficial antes de salir.",
                ko: "티켓을 가지고 있다고 알려주셨어요. Lio는 주문 내역을 볼 수 없으니 출발 전에 공식 채널에서 확인해 주세요.",
                de: "Du hast angegeben, dass du dieses Ticket hast. Lio sieht die Bestellung nicht — prüfe sie vorab über den offiziellen Kanal."
            )
        case .bookAhead:
            language.pick(
                en: "This place takes bookings ahead. Lio does not book it for you.",
                zh: "这里需要提前预订，Lio 不会替你订。",
                fr: "Ce lieu demande une réservation préalable. Lio ne la fait pas à votre place.",
                ja: "ここは事前予約が必要です。Lio が代わりに予約することはありません。",
                ru: "Для этого места нужна предварительная запись. Lio не оформляет её за вас.",
                es: "Este lugar pide reserva previa. Lio no la hace por ti.",
                ko: "이곳은 사전 예매가 필요해요. Lio가 대신 예매해 주지는 않습니다.",
                de: "Für diesen Ort ist eine Vorabbuchung nötig. Lio bucht nicht für dich."
            )
        }
    }

    public static func tone(_ status: LioTripStatus) -> LioStatusTone {
        switch status {
        case .saved: .done
        case .ticketPending, .bookAhead: .waiting
        }
    }

    public static func symbol(_ status: LioTripStatus) -> String {
        switch status {
        case .saved: "checkmark.circle.fill"
        case .ticketPending: "ticket"
        case .bookAhead: "exclamationmark.circle"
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
            return language.pick(
                en: "Checking whether \(object) was saved",
                zh: "正在确认\(object)是否已保存",
                fr: "Vérification de l’enregistrement de \(object)",
                ja: "\(object) が保存されたか確認中",
                ru: "Проверяем, сохранено ли \(object)",
                es: "Comprobando si se guardó \(object)",
                ko: "\(object) 저장 여부를 확인하는 중",
                de: "Es wird geprüft, ob \(object) gespeichert wurde"
            )
        case (.submittedUnknown, .memoryWrite):
            return language.pick(
                en: "Checking whether Lio remembered \(object)",
                zh: "正在确认是否已记下\(object)",
                fr: "Vérification de la mémorisation de \(object)",
                ja: "\(object) を記憶できたか確認中",
                ru: "Проверяем, запомнил ли Lio \(object)",
                es: "Comprobando si Lio recordó \(object)",
                ko: "Lio가 \(object)을(를) 기억했는지 확인하는 중",
                de: "Es wird geprüft, ob Lio sich \(object) gemerkt hat"
            )
        case (.submittedUnknown, .memoryDelete):
            return language.pick(
                en: "Checking whether \(object) was deleted",
                zh: "正在确认\(object)是否已删除",
                fr: "Vérification de la suppression de \(object)",
                ja: "\(object) が削除されたか確認中",
                ru: "Проверяем, удалено ли \(object)",
                es: "Comprobando si se eliminó \(object)",
                ko: "\(object) 삭제 여부를 확인하는 중",
                de: "Es wird geprüft, ob \(object) gelöscht wurde"
            )
        case (.done, .tripSave):
            return language.pick(
                en: "Saved \(object)",
                zh: "已保存\(object)",
                fr: "\(object) enregistré",
                ja: "\(object) を保存しました",
                ru: "Сохранено: \(object)",
                es: "Se guardó \(object)",
                ko: "\(object) 저장 완료",
                de: "\(object) gespeichert"
            )
        case (.done, .memoryWrite):
            return language.pick(
                en: "Lio will remember \(object)",
                zh: "已记下\(object)",
                fr: "Lio retiendra \(object)",
                ja: "\(object) を覚えました",
                ru: "Lio запомнит \(object)",
                es: "Lio recordará \(object)",
                ko: "Lio가 \(object)을(를) 기억할게요",
                de: "Lio merkt sich \(object)"
            )
        case (.done, .memoryDelete):
            return language.pick(
                en: "Deleted \(object)",
                zh: "已删除\(object)",
                fr: "\(object) supprimé",
                ja: "\(object) を削除しました",
                ru: "Удалено: \(object)",
                es: "Se eliminó \(object)",
                ko: "\(object) 삭제 완료",
                de: "\(object) gelöscht"
            )
        case (.failed, .tripSave):
            return failure(language.pick(
                en: "Could not save \(object)",
                zh: "没能保存\(object)",
                fr: "Impossible d’enregistrer \(object)",
                ja: "\(object) を保存できませんでした",
                ru: "Не удалось сохранить \(object)",
                es: "No se pudo guardar \(object)",
                ko: "\(object)을(를) 저장하지 못했습니다",
                de: "\(object) konnte nicht gespeichert werden"
            ), cause, language)
        case (.failed, .memoryWrite):
            return failure(language.pick(
                en: "Lio could not remember \(object)",
                zh: "没能记下\(object)",
                fr: "Lio n’a pas pu retenir \(object)",
                ja: "\(object) を記憶できませんでした",
                ru: "Lio не смог запомнить \(object)",
                es: "Lio no pudo recordar \(object)",
                ko: "Lio가 \(object)을(를) 기억하지 못했습니다",
                de: "Lio konnte sich \(object) nicht merken"
            ), cause, language)
        case (.failed, .memoryDelete):
            return failure(language.pick(
                en: "Could not delete \(object)",
                zh: "没能删除\(object)",
                fr: "Impossible de supprimer \(object)",
                ja: "\(object) を削除できませんでした",
                ru: "Не удалось удалить \(object)",
                es: "No se pudo eliminar \(object)",
                ko: "\(object)을(를) 삭제하지 못했습니다",
                de: "\(object) konnte nicht gelöscht werden"
            ), cause, language)
        case (.stopping, .tripSave):
            return language.pick(
                en: "Saving \(object) was stopped; the stored copy is still being cleared",
                zh: "保存\(object)已停下，存储的副本还在清理",
                fr: "L’enregistrement de \(object) est arrêté ; la copie enregistrée est en cours d’effacement",
                ja: "\(object) の保存は停止しました。保存済みコピーの消去を続けています",
                ru: "Сохранение \(object) остановлено; сохранённая копия ещё очищается",
                es: "Se detuvo el guardado de \(object); la copia guardada sigue borrándose",
                ko: "\(object) 저장이 중단되었으며 저장된 사본을 정리하고 있어요",
                de: "Das Speichern von \(object) wurde gestoppt; die gespeicherte Kopie wird noch entfernt"
            )
        case (.stopping, _):
            return language.pick(
                en: "\(object) is no longer used; the stored copy is still being cleared",
                zh: "\(object)已停止使用，存储的副本还在清理",
                fr: "\(object) n’est plus utilisé ; la copie enregistrée est en cours d’effacement",
                ja: "\(object) は使用を停止しました。保存済みコピーの消去を続けています",
                ru: "\(object) больше не используется; сохранённая копия ещё очищается",
                es: "\(object) ya no se usa; la copia guardada sigue borrándose",
                ko: "\(object)은(는) 더 이상 사용하지 않으며 저장된 사본을 정리하고 있어요",
                de: "\(object) wird nicht mehr verwendet; die gespeicherte Kopie wird noch entfernt"
            )
        case (.proposed, .tripSave):
            return language.pick(
                en: "A change to \(object) is ready. Nothing changes until you confirm",
                zh: "\(object)的修改已准备好，你确认后才会改",
                fr: "Une modification de \(object) est prête. Rien ne change sans votre confirmation",
                ja: "\(object) の変更案が準備できました。確認するまで変更されません",
                ru: "Изменение для \(object) готово. Ничего не изменится без вашего подтверждения",
                es: "Hay un cambio listo para \(object). Nada cambia hasta que lo confirmes",
                ko: "\(object) 변경안이 준비되었어요. 확인하기 전까지는 바뀌지 않습니다",
                de: "Eine Änderung an \(object) ist bereit. Nichts ändert sich, bis du bestätigst"
            )
        case (.proposed, .memoryWrite):
            return language.pick(
                en: "Remember \(object)? Nothing is kept until you confirm",
                zh: "要记下\(object)吗？你确认后才会记",
                fr: "Retenir \(object) ? Rien n’est gardé sans votre confirmation",
                ja: "\(object) を覚えますか？確認するまで保存されません",
                ru: "Запомнить \(object)? Ничего не сохранится без вашего подтверждения",
                es: "¿Recordar \(object)? No se guarda nada hasta que lo confirmes",
                ko: "\(object)을(를) 기억할까요? 확인하기 전까지는 저장되지 않습니다",
                de: "\(object) merken? Nichts wird gespeichert, bis du bestätigst"
            )
        case (.proposed, .memoryDelete):
            return language.pick(
                en: "Delete \(object)? Nothing is deleted until you confirm",
                zh: "要删除\(object)吗？你确认后才会删",
                fr: "Supprimer \(object) ? Rien n’est effacé sans votre confirmation",
                ja: "\(object) を削除しますか？確認するまで削除されません",
                ru: "Удалить \(object)? Ничего не удалится без вашего подтверждения",
                es: "¿Eliminar \(object)? No se borra nada hasta que lo confirmes",
                ko: "\(object)을(를) 삭제할까요? 확인하기 전까지는 삭제되지 않습니다",
                de: "\(object) löschen? Nichts wird gelöscht, bis du bestätigst"
            )
        }
    }

    /// What the traveler can do next, for the states that leave something to do; nil otherwise.
    public static func next(_ kind: LioWriteKind, _ state: LioWriteState, _ language: LioLanguage) -> String? {
        switch state {
        case .submittedUnknown:
            language.pick(
                en: "No need to send it again. This updates by itself.",
                zh: "不用重发，结果出来会自动更新。",
                fr: "Inutile de renvoyer : cela se mettra à jour tout seul.",
                ja: "再送信は不要です。自動で更新されます。",
                ru: "Отправлять повторно не нужно — статус обновится сам.",
                es: "No hace falta volver a enviarlo. Se actualizará solo.",
                ko: "다시 보낼 필요 없어요. 자동으로 업데이트됩니다.",
                de: "Kein erneutes Senden nötig — dies aktualisiert sich automatisch."
            )
        case .failed:
            language.pick(
                en: "You can try again.",
                zh: "可以再试一次。",
                fr: "Vous pouvez réessayer.",
                ja: "もう一度お試しいただけます。",
                ru: "Вы можете попробовать снова.",
                es: "Puedes volver a intentarlo.",
                ko: "다시 시도해 보실 수 있어요.",
                de: "Du kannst es erneut versuchen."
            )
        case .proposed:
            language.pick(
                en: "Confirm or turn it down below.",
                zh: "请在下方确认或放弃。",
                fr: "Confirmez ou refusez ci-dessous.",
                ja: "下で確認またはキャンセルしてください。",
                ru: "Подтвердите или отклоните ниже.",
                es: "Confirma o descarta abajo.",
                ko: "아래에서 확인하거나 취소해 주세요.",
                de: "Unten bestätigen oder ablehnen."
            )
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
    static let bookingClaims = ["已订好", "订好了", "已经订好", "订到了", "已预订", "已预约", "预约成功", "已订票", "预订成功",
                                "已购票", "已买票", "已出票", "booked", "reserved", "reservation confirmed",
                                "ticket confirmed", "ticketed", "purchased"]

    private static func quoted(_ label: String, _ kind: LioWriteKind, _ language: LioLanguage) -> String {
        let trimmed = label.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.isEmpty {
            switch kind {
            case .tripSave:
                return language.pick(en: "your trip", zh: "行程", fr: "votre voyage", ja: "旅程", ru: "вашу поездку", es: "tu viaje", ko: "여행 일정", de: "deine Reise")
            case .memoryWrite, .memoryDelete:
                return language.pick(en: "this", zh: "这条", fr: "ceci", ja: "この内容", ru: "это", es: "esto", ko: "이 항목", de: "dies")
            }
        }
        return language.pick(
            en: "“\(trimmed)”",
            zh: "「\(trimmed)」",
            fr: "« \(trimmed) »",
            ja: "「\(trimmed)」",
            ru: "«\(trimmed)»",
            es: "«\(trimmed)»",
            ko: "'\(trimmed)'",
            de: "„\(trimmed)“"
        )
    }

    private static func failure(_ head: String, _ reason: String, _ language: LioLanguage) -> String {
        reason.isEmpty ? head : language.pick(
            en: "\(head): \(reason)",
            zh: "\(head)：\(reason)",
            fr: "\(head) : \(reason)",
            ja: "\(head)：\(reason)",
            ru: "\(head): \(reason)",
            es: "\(head): \(reason)",
            ko: "\(head): \(reason)",
            de: "\(head): \(reason)"
        )
    }
}
