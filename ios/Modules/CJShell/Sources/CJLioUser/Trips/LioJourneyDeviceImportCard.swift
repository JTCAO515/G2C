import CJTripClient
import Foundation
import Observation

/// Version pair bound to a confirmation dialog or import preview (`T05`).
struct LioJourneyShownVersion: Equatable, Hashable, Sendable {
    let tripVersion: Int
    let needsVersion: Int

    static func from(_ snapshot: JourneyV1.Snapshot?) -> LioJourneyShownVersion? {
        guard snapshot?.journey != nil else { return nil }
        return LioJourneyShownVersion(
            tripVersion: snapshot?.trip?.version ?? 0,
            needsVersion: snapshot?.facts?.needsVersion ?? 0
        )
    }
}

/// Strongly binds `(journeyID, target, shownVersion, clientActionID)` to a destructive delete/clear dialog (`T05`).
struct LioJourneyDeleteConfirmation: Equatable, Sendable {
    let journeyID: String
    let entry: LioJourneyDeletableEntry
    let shownVersion: LioJourneyShownVersion
    let clientActionID: String

    var target: LioJourneyDeletableEntry.Target { entry.target }
}

/// What local trip details exist on the phone and would be uploaded after explicit consent (ADR-0014 §8).
struct LioJourneyDeviceImportSummary: Equatable, Sendable {
    var hasArrivalDate: Bool
    var hasFlight: Bool
    var hasHotel: Bool
    var hasPartySize: Bool

    init(hasArrivalDate: Bool = false, hasFlight: Bool = false, hasHotel: Bool = false, hasPartySize: Bool = false) {
        self.hasArrivalDate = hasArrivalDate
        self.hasFlight = hasFlight
        self.hasHotel = hasHotel
        self.hasPartySize = hasPartySize
    }

    var isEmpty: Bool { !hasArrivalDate && !hasFlight && !hasHotel && !hasPartySize }

    /// The categories listed on the consent card, matching privacy policy 1.2 `#trip-sync`.
    func disclosedCategories(_ language: LioLanguage) -> [String] {
        [
            LioTripLocaleCopy.pick(language, en: "Arrival date", zh: "抵达日", fr: "Date d’arrivée", ja: "到着日", ru: "Дата прибытия", es: "Fecha de llegada", ko: "도착일", de: "Ankunftsdatum"),
            LioTripLocaleCopy.pick(language, en: "Flight", zh: "航班", fr: "Vol", ja: "フライト", ru: "Рейс", es: "Vuelo", ko: "항공편", de: "Flug"),
            LioTripLocaleCopy.pick(language, en: "Hotel", zh: "酒店", fr: "Hôtel", ja: "ホテル", ru: "Отель", es: "Hotel", ko: "호텔", de: "Hotel"),
            LioTripLocaleCopy.pick(language, en: "Number of travelers", zh: "人数", fr: "Nombre de voyageurs", ja: "人数", ru: "Число путешественников", es: "Número de viajeros", ko: "여행 인원", de: "Anzahl der Reisenden"),
        ]
    }
}

/// 8-language copy for the phone-data sync consent card (ADR-0014 §8, privacy policy `#trip-sync`).
enum LioJourneyDeviceImportCopy {
    enum Status: Equatable, Sendable {
        case idle
        case saved
        case alreadyImported
        case declined
        case waiting
        case failed
    }

    static func title(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Sync trip details from this phone?",
            zh: "把手机上的行程信息同步到账号？",
            fr: "Synchroniser les infos de voyage de ce téléphone ?",
            ja: "この端末の旅程情報をアカウントに同期しますか？",
            ru: "Синхронизировать данные поездки с этого телефона?",
            es: "¿Sincronizar los datos del viaje desde este teléfono?",
            ko: "이 기기의 여행 정보를 계정에 동기화할까요?",
            de: "Reisedaten von diesem iPhone synchronisieren?"
        )
    }

    static func body(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "If you agree, Lio uploads your arrival date, flight, hotel and number of travelers to your account so your trip stays in sync across Lio.",
            zh: "同意后，我们会把你的抵达日、航班、酒店和人数同步到账号，方便 Lio 结合这些信息安排行程。",
            fr: "Si vous acceptez, Lio enregistre votre date d’arrivée, vol, hôtel et nombre de voyageurs sur votre compte pour garder votre voyage synchronisé.",
            ja: "同意すると、到着日・フライト・ホテル・人数がアカウントに保存され、Lio 全体で旅程が同期されます。",
            ru: "Если вы согласитесь, Lio сохранит дату прибытия, рейс, отель и число путешественников в вашем аккаунте для синхронизации поездки.",
            es: "Si aceptas, Lio subirá tu fecha de llegada, vuelo, hotel y número de viajeros a tu cuenta para mantener tu viaje sincronizado.",
            ko: "동의하시면 도착일, 항공편, 호텔, 인원 정보가 계정에 동기화되어 Lio에서 일정을 맞춰 안내할 수 있습니다.",
            de: "Wenn du zustimmst, überträgt Lio Ankunftsdatum, Flug, Hotel und Personenzahl in dein Konto, damit deine Reise überall synchron bleibt."
        )
    }

    static func editAndRetention(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "You can edit or delete these details anytime on the trip page. Earlier revisions and change history stay with your account until you close your account.",
            zh: "你可以随时在行程页修改或删除这些信息。之前的修订和修改记录会随你的账号保存，直到注销账号时删除。",
            fr: "Vous pouvez modifier ou supprimer ces informations à tout moment sur la page du voyage. L’historique des modifications reste associé à votre compte jusqu’à sa suppression.",
            ja: "これらの情報は旅程ページからいつでも編集・削除できます。過去の変更履歴はアカウントを削除するまで保持されます。",
            ru: "Вы можете изменить или удалить эти данные в любой момент на странице поездки. История изменений хранится в аккаунте до его удаления.",
            es: "Puedes editar o borrar estos datos en cualquier momento en la página del viaje. El historial de cambios se conserva en tu cuenta hasta que la cierres.",
            ko: "이 정보는 여행 페이지에서 언제든 수정하거나 삭제할 수 있습니다. 이전 수정 기록은 계정을 탈퇴할 때까지 계정에 보관됩니다.",
            de: "Du kannst diese Angaben jederzeit auf der Reiseseite ändern oder löschen. Frühere Änderungen bleiben in deinem Konto, bis du es schließt."
        )
    }

    static func declineGuarantee(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "If you do not agree, the details already on this phone will not be uploaded.",
            zh: "如果不同意，手机上已有的这些信息绝不会上传。",
            fr: "Si vous refusez, les informations déjà présentes sur ce téléphone ne seront pas envoyées.",
            ja: "同意しない場合、この端末にある情報は一切アップロードされません。",
            ru: "Если вы откажетесь, данные с этого телефона не будут загружены.",
            es: "Si no aceptas, los datos guardados en este teléfono no se subirán.",
            ko: "동의하지 않으면 이 기기에 저장된 정보는 업로드되지 않습니다.",
            de: "Wenn du ablehnst, werden die Angaben auf diesem iPhone nicht hochgeladen."
        )
    }

    static func agreeButton(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Agree and sync",
            zh: "同意并同步",
            fr: "Accepter et synchroniser",
            ja: "同意して同期",
            ru: "Согласиться и синхронизировать",
            es: "Aceptar y sincronizar",
            ko: "동의하고 동기화",
            de: "Zustimmen & synchronisieren"
        )
    }

    static func declineButton(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Not now",
            zh: "不同意，先不上传",
            fr: "Pas maintenant",
            ja: "今はしない",
            ru: "Не сейчас",
            es: "Ahora no",
            ko: "나중에 하기",
            de: "Nicht jetzt"
        )
    }

    static func statusText(_ status: Status, _ language: LioLanguage) -> String? {
        switch status {
        case .idle:
            nil
        case .saved:
            LioTripLocaleCopy.pick(
                language,
                en: "Synced to your account.",
                zh: "已同步到账号。",
                fr: "Synchronisé sur votre compte.",
                ja: "アカウントに同期しました。",
                ru: "Синхронизировано с аккаунтом.",
                es: "Sincronizado con tu cuenta.",
                ko: "계정에 동기화되었습니다.",
                de: "Mit deinem Konto synchronisiert."
            )
        case .alreadyImported:
            LioTripLocaleCopy.pick(
                language,
                en: "Phone details were already synced for this trip.",
                zh: "这趟行程已经同步过手机信息。",
                fr: "Les informations du téléphone sont déjà synchronisées pour ce voyage.",
                ja: "この旅行の端末情報はすでに同期済みです。",
                ru: "Данные с телефона для этой поездки уже синхронизированы.",
                es: "Los datos del teléfono ya estaban sincronizados para este viaje.",
                ko: "이 여행은 이미 기기 정보가 동기화되었습니다.",
                de: "Die Daten von diesem iPhone wurden für diese Reise bereits synchronisiert."
            )
        case .declined:
            LioTripLocaleCopy.pick(
                language,
                en: "Kept on this phone only. Nothing was uploaded.",
                zh: "仅留在这台手机，没有上传。",
                fr: "Conservé uniquement sur ce téléphone. Rien n’a été envoyé.",
                ja: "この端末にのみ保持されます。アップロードは行われませんでした。",
                ru: "Оставлено только на этом телефоне. Ничего не загружено.",
                es: "Guardado solo en este teléfono. No se subió nada.",
                ko: "이 기기에만 보관되며 업로드되지 않았습니다.",
                de: "Bleibt nur auf diesem iPhone. Es wurde nichts hochgeladen."
            )
        case .waiting:
            LioTripLocaleCopy.pick(
                language,
                en: "Still updating. It will refresh shortly.",
                zh: "还在保存中，稍后会自动更新。",
                fr: "Mise à jour en cours. Actualisation imminente.",
                ja: "保存中です。まもなく自動で更新されます。",
                ru: "Ещё сохраняется. Данные скоро обновятся.",
                es: "Aún actualizando. Se refrescará en breve.",
                ko: "저장 중입니다. 잠시 후 자동으로 업데이트됩니다.",
                de: "Wird noch aktualisiert und gleich neu geladen."
            )
        case .failed:
            LioTripLocaleCopy.pick(
                language,
                en: "Could not sync right now. Nothing was uploaded.",
                zh: "暂时没能同步，没有上传。",
                fr: "Synchronisation impossible pour le moment. Rien n’a été envoyé.",
                ja: "今は同期できませんでした。アップロードは行われませんでした。",
                ru: "Сейчас не удалось синхронизировать. Ничего не загружено.",
                es: "No se pudo sincronizar ahora. No se subió nada.",
                ko: "지금은 동기화할 수 없습니다. 업로드되지 않았습니다.",
                de: "Synchronisierung derzeit nicht möglich. Es wurde nichts hochgeladen."
            )
        }
    }
}

/// 8-language copy for clearing saved trip details or removing a wish on the Itinerary page (ADR-0014 §8).
enum LioJourneyFieldDeleteCopy {
    static func sectionTitle(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Saved trip details",
            zh: "已保存的行程信息",
            fr: "Informations enregistrées",
            ja: "保存済みの旅程情報",
            ru: "Сохранённые данные поездки",
            es: "Datos guardados del viaje",
            ko: "저장된 여행 정보",
            de: "Gespeicherte Reisedaten"
        )
    }

    static func retentionNote(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Removing this hides it from your current trip and Lio right away. Earlier revisions and change history stay with your account until you close your account.",
            zh: "清除后，当前行程和 Lio 都不会再显示这项内容。之前的修订和修改记录仍随你的账号保存，直到注销账号时删除。",
            fr: "La suppression masque aussitôt cet élément de votre voyage et de Lio. L’historique des modifications reste dans votre compte jusqu’à sa fermeture.",
            ja: "削除すると、現在の旅行と Lio からすぐに非表示になります。過去の変更履歴はアカウント削除まで保持されます。",
            ru: "Удаление сразу скроет это из текущей поездки и Lio. История изменений останется в аккаунте до его закрытия.",
            es: "Al quitarlo se oculta de inmediato de tu viaje actual y de Lio. El historial de cambios permanece en tu cuenta hasta que la cierres.",
            ko: "삭제하면 현재 여행과 Lio에서 즉시 숨겨집니다. 이전 수정 기록은 계정 탈퇴 시까지 보관됩니다.",
            de: "Beim Entfernen wird der Eintrag sofort aus deiner Reise und bei Lio ausgeblendet. Frühere Änderungen bleiben im Konto, bis du es schließt."
        )
    }

    static func clearButton(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Clear",
            zh: "清除",
            fr: "Effacer",
            ja: "クリア",
            ru: "Очистить",
            es: "Borrar",
            ko: "지우기",
            de: "Leeren"
        )
    }

    static func removeButton(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Remove",
            zh: "移除",
            fr: "Retirer",
            ja: "削除",
            ru: "Удалить",
            es: "Quitar",
            ko: "제거",
            de: "Entfernen"
        )
    }

    static func confirmClear(_ label: String, _ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Clear \(label)?",
            zh: "清除\(label)？",
            fr: "Effacer \(label) ?",
            ja: "\(label)をクリアしますか？",
            ru: "Очистить «\(label)»?",
            es: "¿Borrar \(label)?",
            ko: "\(label)을(를) 지울까요?",
            de: "\(label) leeren?"
        )
    }

    static func confirmRemove(_ label: String, _ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Remove \(label)?",
            zh: "移除\(label)？",
            fr: "Retirer \(label) ?",
            ja: "\(label)を削除しますか？",
            ru: "Удалить «\(label)»?",
            es: "¿Quitar \(label)?",
            ko: "\(label)을(를) 제거할까요?",
            de: "\(label) entfernen?"
        )
    }

    static func cancel(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Cancel",
            zh: "取消",
            fr: "Annuler",
            ja: "キャンセル",
            ru: "Отмена",
            es: "Cancelar",
            ko: "취소",
            de: "Abbrechen"
        )
    }

    static func versionChangedNotice(label: String, newDetail: String?, _ language: LioLanguage) -> String {
        if let newDetail, !newDetail.isEmpty {
            return LioTripLocaleCopy.pick(
                language,
                en: "\(label) updated while you were confirming (\(newDetail)). Please review the latest details and tap again to confirm.",
                zh: "「\(label)」在确认前已更新为新版本（\(newDetail)）。请核对最新内容后再点一次确认。",
                fr: "\(label) a été mis à jour pendant votre confirmation (\(newDetail)). Vérifiez les dernières infos puis confirmez de nouveau.",
                ja: "確認中に「\(label)」が更新されました（\(newDetail)）。最新の内容を確認してもう一度タップしてください。",
                ru: "Данные «\(label)» обновились во время подтверждения (\(newDetail)). Проверьте актуальные сведения и нажмите ещё раз.",
                es: "\(label) se actualizó mientras confirmabas (\(newDetail)). Revisa los datos más recientes y toca de nuevo para confirmar.",
                ko: "확인하는 동안 ‘\(label)’ 정보가 업데이트되었습니다(\(newDetail)). 최신 내용을 확인한 뒤 다시 눌러 주세요.",
                de: "\(label) wurde während deiner Bestätigung aktualisiert (\(newDetail)). Prüfe die neuesten Angaben und tippe erneut."
            )
        }
        return LioTripLocaleCopy.pick(
            language,
            en: "Your trip updated while you were confirming. Please review the latest details before making changes.",
            zh: "你的行程在确认前已更新为新版本，旧确认弹窗已作废，请核对最新内容后再操作。",
            fr: "Votre voyage a été mis à jour pendant votre confirmation. Vérifiez les dernières infos avant de modifier.",
            ja: "確認中に旅程が更新されました。変更する前に最新の内容をご確認ください。",
            ru: "Поездка обновилась во время подтверждения. Проверьте актуальные данные перед изменением.",
            es: "Tu viaje se actualizó mientras confirmabas. Revisa los datos más recientes antes de hacer cambios.",
            ko: "확인하는 동안 여행 정보가 업데이트되었습니다. 변경하기 전에 최신 내용을 확인해 주세요.",
            de: "Deine Reise wurde während deiner Bestätigung aktualisiert. Prüfe vor Änderungen die neuesten Angaben."
        )
    }
}

/// One clearable saved trip detail, fixed item (flight/hotel), or wish row for the Itinerary deletion section.
struct LioJourneyDeletableEntry: Identifiable, Equatable, Sendable {
    enum Target: Equatable, Hashable, Sendable {
        case field(LioJourneyStore.ClearableField)
        case wish(id: String)

        var isRemoval: Bool {
            switch self {
            case .field(.fixedItem), .wish: true
            case .field: false
            }
        }
    }

    let id: String
    let target: Target
    let titleEN: String
    let titleZH: String
    let detail: String

    func title(_ language: LioLanguage) -> String {
        switch titleEN {
        case "Arrival date":
            return LioTripLocaleCopy.pick(language, en: titleEN, zh: titleZH, fr: "Date d’arrivée", ja: "到着日", ru: "Дата прибытия", es: "Fecha de llegada", ko: "도착일", de: "Ankunftsdatum")
        case "Departure":
            return LioTripLocaleCopy.pick(language, en: titleEN, zh: titleZH, fr: "Départ", ja: "出発日", ru: "Отъезд", es: "Salida", ko: "출발일", de: "Abreise")
        case "Number of travelers":
            return LioTripLocaleCopy.pick(language, en: titleEN, zh: titleZH, fr: "Nombre de voyageurs", ja: "人数", ru: "Число путешественников", es: "Número de viajeros", ko: "여행 인원", de: "Anzahl der Reisenden")
        case "Pace":
            return LioTripLocaleCopy.pick(language, en: titleEN, zh: titleZH, fr: "Rythme", ja: "ペース", ru: "Темп", es: "Ritmo", ko: "일정 속도", de: "Reisetempo")
        case "Hotel":
            return LioTripLocaleCopy.pick(language, en: titleEN, zh: titleZH, fr: "Hôtel", ja: "ホテル", ru: "Отель", es: "Hotel", ko: "호텔", de: "Hotel")
        case "Flight":
            return LioTripLocaleCopy.pick(language, en: titleEN, zh: titleZH, fr: "Vol", ja: "フライト", ru: "Рейс", es: "Vuelo", ko: "항공편", de: "Flug")
        case "Booking":
            return LioTripLocaleCopy.pick(language, en: titleEN, zh: titleZH, fr: "Réservation", ja: "予約", ru: "Бронирование", es: "Reserva", ko: "예약", de: "Buchung")
        case "Saved plan":
            return LioTripLocaleCopy.pick(language, en: titleEN, zh: titleZH, fr: "Plan enregistré", ja: "保存済みの予定", ru: "Сохранённый план", es: "Plan guardado", ko: "저장된 일정", de: "Gespeicherter Plan")
        case "Want to go":
            return LioTripLocaleCopy.pick(language, en: titleEN, zh: titleZH, fr: "Envies", ja: "行きたい場所", ru: "Хочу посетить", es: "Quiero ir", ko: "가고 싶은 곳", de: "Möchte ich hin")
        default:
            return language == .chinese ? titleZH : titleEN
        }
    }

    /// Extracts currently filled fields, fixed items, and wishes from a journey snapshot; cleared (`missing`) values
    /// are omitted.
    static func entries(from snapshot: JourneyV1.Snapshot?) -> [LioJourneyDeletableEntry] {
        guard let snapshot else { return [] }
        var result: [LioJourneyDeletableEntry] = []
        if let fieldsData = snapshot.facts?.fieldsJSON,
           let object = (try? JSONSerialization.jsonObject(with: fieldsData)) as? [String: Any] {
            if let summary = eventSummary(object["arrival"]) {
                result.append(.init(id: "field.arrival", target: .field(.arrival),
                                    titleEN: "Arrival date", titleZH: "抵达日", detail: summary))
            }
            if let summary = eventSummary(object["departure"]) {
                result.append(.init(id: "field.departure", target: .field(.departure),
                                    titleEN: "Departure", titleZH: "离开日期", detail: summary))
            }
            if let summary = observationSummary(object["party_size"]) {
                result.append(.init(id: "field.party_size", target: .field(.partySize),
                                    titleEN: "Number of travelers", titleZH: "人数", detail: summary))
            }
            if let summary = observationSummary(object["pace"]) {
                result.append(.init(id: "field.pace", target: .field(.pace),
                                    titleEN: "Pace", titleZH: "节奏", detail: summary))
            }
            if let items = object["fixed_items"] as? [[String: Any]] {
                for item in items {
                    guard let itemID = item["item_id"] as? String,
                          let kind = item["kind"] as? String,
                          let description = item["description"] as? String
                    else { continue }
                    let (en, zh) = fixedItemLabel(kind)
                    result.append(.init(id: "fixed.\(itemID)", target: .field(.fixedItem(id: itemID)),
                                        titleEN: en, titleZH: zh, detail: description))
                }
            }
        }
        for wish in snapshot.wishes {
            result.append(.init(id: "wish.\(wish.wishID)", target: .wish(id: wish.wishID),
                                titleEN: "Want to go", titleZH: "想去", detail: wish.text))
        }
        return result
    }

    @MainActor
    static func performDelete(
        _ target: Target,
        on store: LioJourneyStore,
        expectedJourneyID: String? = nil,
        expectedVersion: LioJourneyShownVersion? = nil,
        actionID: String = JourneyV1.newActionID()
    ) async -> LioJourneyStore.Outcome {
        switch target {
        case .field(let field):
            return await store.clearField(
                field,
                expectedJourneyID: expectedJourneyID,
                expectedVersion: expectedVersion,
                actionID: actionID
            )
        case .wish(let id):
            return await store.removeWish(
                id,
                expectedJourneyID: expectedJourneyID,
                expectedVersion: expectedVersion,
                actionID: actionID
            )
        }
    }

    private static func fixedItemLabel(_ kind: String) -> (String, String) {
        switch kind {
        case "hotel": ("Hotel", "酒店")
        case "transport": ("Flight", "航班")
        case "appointment": ("Booking", "预约")
        default: ("Saved plan", "已定安排")
        }
    }

    private static func observationSummary(_ raw: Any?) -> String? {
        guard let obs = raw as? [String: Any], let state = obs["state"] as? String else { return nil }
        switch state {
        case "known":
            if let text = obs["value"] as? String, !text.isEmpty { return text }
            if let number = obs["value"] as? Int { return String(number) }
            if let number = obs["value"] as? NSNumber { return number.stringValue }
            return nil
        case "uncertain":
            return obs["note"] as? String
        default:
            return nil
        }
    }

    private static func eventSummary(_ raw: Any?) -> String? {
        guard let event = raw as? [String: Any] else { return nil }
        let parts = ["date", "time", "place"].compactMap { observationSummary(event[$0]) }
        return parts.isEmpty ? nil : parts.joined(separator: " · ")
    }
}

/// Owns confirmation dialog version-binding and per-(journeyID, target) `clientActionID` reuse (`T05`).
///
/// Guarantees:
/// 1. Every confirmation dialog binds `(journeyID, target, shownVersion, clientActionID)`.
/// 2. If the snapshot advances (e.g. v2 -> v3) or switches journey while a dialog is open, the old dialog is
///    invalidated immediately and its refreshed diff is surfaced for fresh review (never applied to v3).
/// 3. If a network drop leaves an action `.unknown`, retrying the same `(journeyID, target)` strictly reuses
///    the original `clientActionID` and never mints a second action ID.
@MainActor @Observable
final class LioJourneyDeleteCoordinator {
    struct ActionKey: Equatable, Hashable, Sendable {
        let journeyID: String
        let target: LioJourneyDeletableEntry.Target
    }

    private(set) var pending: LioJourneyDeleteConfirmation?
    private(set) var refreshedDiffEntry: LioJourneyDeletableEntry?
    private(set) var refreshedDiffNotice: String?
    private(set) var staleInvalidationCount = 0
    private(set) var unresolvedActionIDs: [ActionKey: String] = [:]

    @ObservationIgnored private let newActionID: () -> String

    init(newActionID: @escaping () -> String = JourneyV1.newActionID) {
        self.newActionID = newActionID
    }

    /// Opens a confirmation dialog strictly bound to `snapshot`'s `(journeyID, shownVersion)` and reuses any
    /// unresolved `clientActionID` for `(journeyID, entry.target)`.
    @discardableResult
    func begin(entry: LioJourneyDeletableEntry, snapshot: JourneyV1.Snapshot?) -> LioJourneyDeleteConfirmation? {
        guard let journeyID = snapshot?.journey?.journeyID,
              let shownVersion = LioJourneyShownVersion.from(snapshot) else {
            return nil
        }
        let key = ActionKey(journeyID: journeyID, target: entry.target)
        let actionID = unresolvedActionIDs[key] ?? newActionID()
        let confirmation = LioJourneyDeleteConfirmation(
            journeyID: journeyID,
            entry: entry,
            shownVersion: shownVersion,
            clientActionID: actionID
        )
        pending = confirmation
        refreshedDiffEntry = nil
        refreshedDiffNotice = nil
        return confirmation
    }

    func cancel() {
        pending = nil
    }

    func resetForAccountChange() {
        pending = nil
        refreshedDiffEntry = nil
        refreshedDiffNotice = nil
        unresolvedActionIDs = [:]
    }

    /// Drops keys whose action IDs have settled on `store`.
    func syncSettled(on store: LioJourneyStore) {
        let active = Set(store.unresolved)
        unresolvedActionIDs = unresolvedActionIDs.filter { active.contains($0.value) }
    }

    /// Checks whether the currently open dialog has gone stale against `snapshot` (e.g. v2 -> v3).
    /// When stale, invalidates the old dialog immediately and records the refreshed v3 diff for re-confirmation.
    @discardableResult
    func reconcileSnapshot(_ snapshot: JourneyV1.Snapshot?, language: LioLanguage = .english) -> Bool {
        guard let current = pending else { return false }
        let liveJourneyID = snapshot?.journey?.journeyID
        let liveVersion = LioJourneyShownVersion.from(snapshot)
        guard liveJourneyID != current.journeyID || liveVersion != current.shownVersion else {
            return false
        }
        pending = nil
        staleInvalidationCount += 1
        let updatedEntries = LioJourneyDeletableEntry.entries(from: snapshot)
        let updated = liveJourneyID == current.journeyID
            ? updatedEntries.first(where: { $0.target == current.target })
            : nil
        refreshedDiffEntry = updated
        refreshedDiffNotice = LioJourneyFieldDeleteCopy.versionChangedNotice(
            label: current.entry.title(language),
            newDetail: updated?.detail,
            language
        )
        return true
    }

    /// Confirms the bound dialog against `store`, refusing if the snapshot already moved past `shownVersion`
    /// and strictly reusing the original `clientActionID` on unknown/offline retries.
    func confirm(
        _ bound: LioJourneyDeleteConfirmation? = nil,
        on store: LioJourneyStore,
        language: LioLanguage = .english
    ) async -> LioJourneyStore.Outcome? {
        guard let confirmation = bound ?? pending else { return nil }
        let liveSnapshot = store.visibleSnapshot
        let liveJourneyID = liveSnapshot?.journey?.journeyID
        let liveVersion = LioJourneyShownVersion.from(liveSnapshot)
        if liveJourneyID != confirmation.journeyID || liveVersion != confirmation.shownVersion {
            pending = confirmation
            reconcileSnapshot(liveSnapshot, language: language)
            let reason: JourneyV1.Reason = liveJourneyID == confirmation.journeyID ? .version : .journey
            return .notSaved(JourneyV1.WriteResult(
                actionID: confirmation.clientActionID,
                state: .notSaved,
                reason: reason,
                needsVersion: liveSnapshot?.facts?.needsVersion
            ))
        }
        pending = nil
        let key = ActionKey(journeyID: confirmation.journeyID, target: confirmation.target)
        let actionID = unresolvedActionIDs[key] ?? confirmation.clientActionID
        let outcome = await LioJourneyDeletableEntry.performDelete(
            confirmation.target,
            on: store,
            expectedJourneyID: confirmation.journeyID,
            expectedVersion: confirmation.shownVersion,
            actionID: actionID
        )
        switch outcome {
        case .unknown(let id):
            unresolvedActionIDs[key] = id
        case .notSaved(let result):
            if !store.unresolved.contains(actionID) {
                unresolvedActionIDs.removeValue(forKey: key)
            }
            if result.reason == .version || result.reason == .journey {
                let updatedEntries = LioJourneyDeletableEntry.entries(from: store.visibleSnapshot)
                let updated = store.visibleSnapshot?.journey?.journeyID == confirmation.journeyID
                    ? updatedEntries.first(where: { $0.target == confirmation.target })
                    : nil
                refreshedDiffEntry = updated
                refreshedDiffNotice = LioJourneyFieldDeleteCopy.versionChangedNotice(
                    label: confirmation.entry.title(language),
                    newDetail: updated?.detail,
                    language
                )
            }
        case .saved, .failed:
            if !store.unresolved.contains(actionID) {
                unresolvedActionIDs.removeValue(forKey: key)
            }
        }
        return outcome
    }
}

#if os(iOS)
import SwiftUI

/// Explicit consent card shown before uploading any phone-saved trip details (ADR-0014 §8, privacy policy `#trip-sync`).
/// Never triggers an upload automatically; the traveler must tap Agree.
struct LioJourneyDeviceImportCard: View {
    let language: LioLanguage
    let summary: LioJourneyDeviceImportSummary
    var status: LioJourneyDeviceImportCopy.Status = .idle
    var isBusy = false
    let onAgree: @MainActor () async -> Void
    let onDecline: @MainActor () -> Void
    var onRecheck: (@MainActor () async -> Void)? = nil

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(LioJourneyDeviceImportCopy.title(language))
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
            Text(LioJourneyDeviceImportCopy.body(language))
                .font(.subheadline)
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
            HStack(spacing: LioTheme.Spacing.xs) {
                ForEach(summary.disclosedCategories(language), id: \.self) { label in
                    Text(label)
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .padding(.horizontal, LioTheme.Spacing.xs)
                        .padding(.vertical, 4)
                        .background(LioTheme.surfaceSunken, in: Capsule())
                }
            }
            Text(LioJourneyDeviceImportCopy.editAndRetention(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            Text(LioJourneyDeviceImportCopy.declineGuarantee(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            if let text = LioJourneyDeviceImportCopy.statusText(status, language) {
                Text(text)
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(status == .saved ? LioTheme.jade : LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.journey.deviceImport.status")
            }
            if status == .waiting {
                if let onRecheck {
                    Button {
                        Task { await onRecheck() }
                    } label: {
                        if isBusy {
                            ProgressView()
                        } else {
                            Text(LioTripsPhase2Copy.checkImportStatus(language))
                        }
                    }
                    .buttonStyle(LioSecondaryButtonStyle())
                    .disabled(isBusy)
                    .accessibilityIdentifier("lio.journey.deviceImport.recheck")
                }
            } else if status != .saved && status != .alreadyImported && status != .declined {
                Button {
                    Task { await onAgree() }
                } label: {
                    if isBusy {
                        ProgressView()
                    } else {
                        Text(LioJourneyDeviceImportCopy.agreeButton(language))
                    }
                }
                .buttonStyle(LioPrimaryButtonStyle())
                .disabled(isBusy)
                .accessibilityIdentifier("lio.journey.deviceImport.agree")

                Button(LioJourneyDeviceImportCopy.declineButton(language)) {
                    onDecline()
                }
                .buttonStyle(LioSecondaryButtonStyle())
                .disabled(isBusy)
                .accessibilityIdentifier("lio.journey.deviceImport.decline")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.journey.deviceImport.card")
    }
}

/// Standalone field-level clear/remove section designed to be mounted inside the Itinerary view (ADR-0014 §8, T05).
struct LioJourneyFieldDeleteSection: View {
    let language: LioLanguage
    let entries: [LioJourneyDeletableEntry]
    var snapshot: JourneyV1.Snapshot? = nil
    var coordinator: LioJourneyDeleteCoordinator? = nil
    var isBusy = false
    var statusMessage: String? = nil
    let onDelete: @MainActor (LioJourneyDeletableEntry.Target) async -> Void
    var onConfirmBound: (@MainActor (LioJourneyDeleteConfirmation) async -> Void)? = nil

    @State private var fallbackCoordinator = LioJourneyDeleteCoordinator()

    private var activeCoordinator: LioJourneyDeleteCoordinator {
        coordinator ?? fallbackCoordinator
    }

    private var snapshotVersionKey: String {
        let jid = snapshot?.journey?.journeyID ?? "none"
        let tv = snapshot?.trip?.version ?? -1
        let nv = snapshot?.facts?.needsVersion ?? -1
        return "\(jid):\(tv):\(nv):\(entries.map { "\($0.id)=\($0.detail)" }.joined(separator: "|"))"
    }

    var body: some View {
        if !entries.isEmpty {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                Text(LioJourneyFieldDeleteCopy.sectionTitle(language))
                    .font(.headline)
                    .foregroundStyle(LioTheme.ink)
                ForEach(entries) { entry in
                    HStack(alignment: .center, spacing: LioTheme.Spacing.sm) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(entry.title(language))
                                .font(.subheadline.weight(.semibold))
                                .foregroundStyle(LioTheme.ink)
                            Text(entry.detail)
                                .font(.footnote)
                                .foregroundStyle(LioTheme.inkSecondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        Spacer(minLength: LioTheme.Spacing.xs)
                        Button(entry.target.isRemoval
                               ? LioJourneyFieldDeleteCopy.removeButton(language)
                               : LioJourneyFieldDeleteCopy.clearButton(language),
                               role: .destructive) {
                            _ = activeCoordinator.begin(entry: entry, snapshot: snapshot)
                        }
                        .font(.subheadline.weight(.semibold))
                        .frame(minHeight: 44)
                        .disabled(isBusy)
                        .accessibilityIdentifier("lio.journey.delete.\(entry.id)")
                    }
                    .padding(.vertical, LioTheme.Spacing.xxs)
                }
                Text(LioJourneyFieldDeleteCopy.retentionNote(language))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                if let notice = activeCoordinator.refreshedDiffNotice {
                    Text(notice)
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.journey.deleteSection.refreshedDiff")
                }
                if let statusMessage {
                    Text(statusMessage)
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityIdentifier("lio.journey.deleteSection.status")
                }
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
            .accessibilityElement(children: .contain)
            .accessibilityIdentifier("lio.journey.deleteSection")
            .onChange(of: snapshotVersionKey) {
                activeCoordinator.reconcileSnapshot(snapshot, language: language)
            }
            .confirmationDialog(
                dialogTitle,
                isPresented: Binding(
                    get: { activeCoordinator.pending != nil },
                    set: { if !$0 { activeCoordinator.cancel() } }
                ),
                titleVisibility: .visible
            ) {
                if let confirmation = activeCoordinator.pending {
                    Button(confirmation.entry.target.isRemoval
                           ? LioJourneyFieldDeleteCopy.removeButton(language)
                           : LioJourneyFieldDeleteCopy.clearButton(language),
                           role: .destructive) {
                        if let onConfirmBound {
                            Task { await onConfirmBound(confirmation) }
                        } else {
                            activeCoordinator.cancel()
                            Task { await onDelete(confirmation.entry.target) }
                        }
                    }
                }
                Button(LioJourneyFieldDeleteCopy.cancel(language), role: .cancel) {
                    activeCoordinator.cancel()
                }
            } message: {
                Text(dialogMessage)
            }
        }
    }

    private var dialogTitle: String {
        guard let confirmation = activeCoordinator.pending else { return "" }
        let label = confirmation.entry.title(language)
        return confirmation.entry.target.isRemoval
            ? LioJourneyFieldDeleteCopy.confirmRemove(label, language)
            : LioJourneyFieldDeleteCopy.confirmClear(label, language)
    }

    private var dialogMessage: String {
        guard let confirmation = activeCoordinator.pending else {
            return LioJourneyFieldDeleteCopy.retentionNote(language)
        }
        return "\(confirmation.entry.detail)\n\n\(LioJourneyFieldDeleteCopy.retentionNote(language))"
    }
}
#endif
