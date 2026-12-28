import Foundation

/// Eight-language labels and on-device privacy disclosure for the emergency medical card (cross-platform testable).
enum LioMedicalCardCopy {
    static func title(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Medical card", zh: "医疗卡", fr: "Fiche médicale", ja: "医療カード", ru: "Медицинская карта", es: "Ficha médica", ko: "의료 카드", de: "Medizinische Karte")
    }
    static func close(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Close", zh: "关闭", fr: "Fermer", ja: "閉じる", ru: "Закрыть", es: "Cerrar", ko: "닫기", de: "Schließen")
    }
    static func done(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Done", zh: "完成", fr: "Terminé", ja: "完了", ru: "Готово", es: "Listo", ko: "완료", de: "Fertig")
    }
    static func save(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Save", zh: "保存", fr: "Enregistrer", ja: "保存", ru: "Сохранить", es: "Guardar", ko: "저장", de: "Speichern")
    }
    static func saveOnPhone(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Save on this phone", zh: "保存到这台手机", fr: "Enregistrer sur ce téléphone", ja: "この端末に保存", ru: "Сохранить на этом телефоне", es: "Guardar en este teléfono", ko: "이 휴대폰에 저장", de: "Auf diesem Handy speichern")
    }
    static func savedAlert(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Medical card saved on this device.",
            zh: "医疗卡已保存在这台设备上。",
            fr: "Fiche médicale enregistrée sur cet appareil.",
            ja: "医療カードをこの端末に保存しました。",
            ru: "Медицинская карта сохранена на этом устройстве.",
            es: "Ficha médica guardada en este dispositivo.",
            ko: "의료 카드가 이 기기에 저장되었어요.",
            de: "Medizinische Karte auf diesem Gerät gespeichert."
        )
    }
    static func ok(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "OK", zh: "好", fr: "OK", ja: "OK", ru: "ОК", es: "OK", ko: "확인", de: "OK")
    }
    static func unavailable(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "The medical card is unavailable on this device.",
            zh: "这台设备暂时无法使用医疗卡。",
            fr: "La fiche médicale n'est pas disponible sur cet appareil.",
            ja: "この端末では現在、医療カードを利用できません。",
            ru: "Медицинская карта недоступна на этом устройстве.",
            es: "La ficha médica no está disponible en este dispositivo.",
            ko: "이 기기에서는 현재 의료 카드를 사용할 수 없어요.",
            de: "Die medizinische Karte ist auf diesem Gerät nicht verfügbar."
        )
    }
    static func tryAgain(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Try again", zh: "重试", fr: "Réessayer", ja: "再試行", ru: "Повторить", es: "Intentar de nuevo", ko: "다시 시도", de: "Erneut versuchen")
    }
    static func clearCard(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Clear card", zh: "清空医疗卡", fr: "Effacer la fiche", ja: "カードを消去", ru: "Очистить карту", es: "Borrar ficha", ko: "카드 지우기", de: "Karte leeren")
    }
    static func onDeviceDisclosure(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Your medical card stays on this phone. We can’t see it. It won’t move to a new phone. Keep a separate copy of important information.",
            zh: "医疗卡只存在这台手机上，我们看不到。换手机后不会迁移，请单独备份重要信息。",
            fr: "Votre fiche médicale reste uniquement sur ce téléphone. Nous ne pouvons pas la consulter et elle ne sera pas transférée sur un nouvel appareil. Gardez une copie séparée de vos informations importantes.",
            ja: "医療カードはこの端末内のみに保存され、運営側からは閲覧できません。機種変更時には引き継がれないため、重要な情報は別途控えておいてください。",
            ru: "Ваша медицинская карта хранится только на этом телефоне. Мы не имеем к ней доступа, и она не переносится на новое устройство. Храните отдельную копию важных сведений.",
            es: "Tu ficha médica permanece solo en este teléfono. No podemos verla ni se transferirá a un teléfono nuevo. Guarda una copia aparte de la información importante.",
            ko: "의료 카드는 이 휴대폰에만 저장되며 저희는 볼 수 없어요. 기기를 바꿔도 이전되지 않으므로 중요한 정보는 따로 보관해 두세요.",
            de: "Deine medizinische Karte bleibt nur auf diesem Handy. Wir können sie nicht einsehen, und sie wird nicht auf ein neues Gerät übertragen. Bewahre wichtige Angaben zusätzlich separat auf."
        )
    }
    static func iUnderstand(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "I understand", zh: "我已了解", fr: "J'ai compris", ja: "理解しました", ru: "Понятно", es: "Entendido", ko: "이해했어요", de: "Verstanden")
    }
    static func showMedicalCard(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Show medical card", zh: "出示医疗卡", fr: "Afficher la fiche médicale", ja: "医療カードを表示", ru: "Показать медицинскую карту", es: "Mostrar ficha médica", ko: "의료 카드 보여주기", de: "Medizinische Karte zeigen")
    }
    static func allFieldsOptional(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "All fields are optional.", zh: "所有内容均可选填。", fr: "Tous les champs sont facultatifs.", ja: "すべての項目は任意入力です。", ru: "Все поля необязательны.", es: "Todos los campos son opcionales.", ko: "모든 항목은 선택 입력이에요.", de: "Alle Felder sind optional.")
    }
}

extension LocalMedicalCard.Field {
    func title(_ language: LioLanguage) -> String {
        switch self {
        case .bloodType:
            LioShowCardI18n.text(language, en: "Blood type", zh: "血型", fr: "Groupe sanguin", ja: "血液型", ru: "Группа крови", es: "Grupo sanguíneo", ko: "혈액형", de: "Blutgruppe")
        case .drugAllergies:
            LioShowCardI18n.text(language, en: "Medication allergies", zh: "药物过敏", fr: "Allergies médicamenteuses", ja: "薬のアレルギー", ru: "Аллергия на лекарства", es: "Alergias a medicamentos", ko: "약물 알레르기", de: "Medikamentenallergien")
        case .foodAllergies:
            LioShowCardI18n.text(language, en: "Food allergies", zh: "食物过敏", fr: "Allergies alimentaires", ja: "食物アレルギー", ru: "Пищевая аллергия", es: "Alergias alimentarias", ko: "식품 알레르기", de: "Lebensmittelallergien")
        case .otherAllergies:
            LioShowCardI18n.text(language, en: "Other allergies", zh: "其他过敏", fr: "Autres allergies", ja: "その他のアレルギー", ru: "Другие аллергии", es: "Otras alergias", ko: "기타 알레르기", de: "Weitere Allergien")
        case .medications:
            LioShowCardI18n.text(language, en: "Current medications", zh: "正在服用的药", fr: "Médicaments en cours", ja: "服用中の薬", ru: "Принимаемые лекарства", es: "Medicamentos actuales", ko: "복용 중인 약", de: "Aktuelle Medikamente")
        case .medicalHistory:
            LioShowCardI18n.text(language, en: "Chronic conditions or medical history", zh: "慢性病或重要病史", fr: "Maladies chroniques ou antécédents", ja: "持病・既往歴", ru: "Хронические заболевания или анамнез", es: "Enfermedades crónicas o historial médico", ko: "만성 질환 또는 병력", de: "Chronische Erkrankungen oder Vorgeschichte")
        case .contactName:
            LioShowCardI18n.text(language, en: "Emergency contact name", zh: "紧急联系人姓名", fr: "Nom du contact d'urgence", ja: "緊急連絡先の氏名", ru: "Имя экстренного контакта", es: "Nombre del contacto de emergencia", ko: "긴급 연락처 이름", de: "Name des Notfallkontakts")
        case .contactRelationship:
            LioShowCardI18n.text(language, en: "Relationship to you", zh: "与你的关系", fr: "Lien avec vous", ja: "ご本人との関係", ru: "Кем вам приходится", es: "Parentesco o relación", ko: "본인과의 관계", de: "Beziehung zu dir")
        case .contactPhone:
            LioShowCardI18n.text(language, en: "Emergency contact phone", zh: "紧急联系人电话", fr: "Téléphone du contact d'urgence", ja: "緊急連絡先の電話番号", ru: "Телефон экстренного контакта", es: "Teléfono del contacto de emergencia", ko: "긴급 연락처 전화번호", de: "Telefonnummer des Notfallkontakts")
        case .insurer:
            LioShowCardI18n.text(language, en: "Insurance company", zh: "保险公司", fr: "Compagnie d'assurance", ja: "保険会社", ru: "Страховая компания", es: "Compañía de seguros", ko: "보험사", de: "Versicherungsgesellschaft")
        case .policyNumber:
            LioShowCardI18n.text(language, en: "Policy number", zh: "保单号", fr: "Numéro de police", ja: "証券番号", ru: "Номер полиса", es: "Número de póliza", ko: "증권 번호", de: "Policennummer")
        }
    }
}

#if os(iOS)
import CJRunClient
import SwiftUI

private enum LioMedicalCardStorageKey: EnvironmentKey {
    static let defaultValue: LocalMedicalCardStorage? = nil
}

extension EnvironmentValues {
    var lioMedicalCard: LocalMedicalCardStorage? {
        get { self[LioMedicalCardStorageKey.self] }
        set { self[LioMedicalCardStorageKey.self] = newValue }
    }
}

public extension View {
    func lioMedicalCardStorage(_ storage: LocalMedicalCardStorage?) -> some View {
        environment(\.lioMedicalCard, storage)
    }
}

struct LioMedicalCardView: View {
    let language: LioLanguage
    let storage: LocalMedicalCardStorage
    let opensDisplay: Bool

    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.dismiss) private var dismiss
    @FocusState private var focusedField: LocalMedicalCard.Field?
    @State private var draft: LocalMedicalCard?
    @State private var loaded = false
    @State private var showCard = false
    @State private var problem = false
    @State private var saved = false

    private var title: String { LioMedicalCardCopy.title(language) }

    var body: some View {
        Group {
            if showCard, let draft, storage.isCurrent(), scenePhase == .active {
                display(draft)
            } else {
                editor
            }
        }
        .navigationTitle(showCard ? "医疗卡 / Medical card" : title)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .principal) {
                RunReadableText(text: showCard ? "医疗卡 / Medical card" : title,
                                style: .headline, color: LioTheme.ink)
                    .accessibilityAddTraits(.isHeader)
            }
            if !showCard {
                ToolbarItem(placement: .cancellationAction) {
                    Button(LioMedicalCardCopy.close(language)) { dismiss() }
                }
            }
            ToolbarItem(placement: .confirmationAction) {
                if showCard {
                    Button {
                        showCard = false
                    } label: {
                        RunReadableText(text: LioMedicalCardCopy.done(language), color: LioTheme.ink)
                            .frame(minWidth: 44, minHeight: 44)
                    }
                } else if draft != nil && !problem {
                    Button(LioMedicalCardCopy.save(language), action: save)
                        .accessibilityLabel(LioMedicalCardCopy.saveOnPhone(language))
                }
            }
        }
        .tint(LioTheme.ink)
        .privacySensitive()
        .lioShowCardAutoBrightness(isPresented: showCard && draft != nil && storage.isCurrent() && scenePhase == .active)
        .task { load() }
        .onChange(of: scenePhase) { _, phase in
            if phase != .active {
                showCard = false
                draft = nil
                loaded = false
                dismiss()
            }
        }
        .alert(LioMedicalCardCopy.savedAlert(language), isPresented: $saved) {
            Button(LioMedicalCardCopy.ok(language), role: .cancel) {}
        }
    }

    private var editor: some View {
        Form {
            if problem {
                Text(LioMedicalCardCopy.unavailable(language))
                    .foregroundStyle(LioTheme.ink)
                Button(LioMedicalCardCopy.tryAgain(language), action: load)
                if storage.isCurrent(), scenePhase == .active {
                    Button(LioMedicalCardCopy.clearCard(language), role: .destructive, action: clear)
                }
            } else if storage.isCurrent(), scenePhase == .active {
                if !loaded {
                    ProgressView()
                } else if draft != nil {
                    fields
                } else {
                    disclosure
                }
            }
        }
        .scrollDismissesKeyboard(.interactively)
    }

    private var disclosure: some View {
        Section {
            Text(LioMedicalCardCopy.onDeviceDisclosure(language))
            Button(LioMedicalCardCopy.iUnderstand(language)) {
                let initial = LocalMedicalCard()
                do {
                    try storage.save(initial)
                    draft = initial
                } catch { problem = true }
            }
        }
    }

    @ViewBuilder private var fields: some View {
        Section {
            Button(LioMedicalCardCopy.showMedicalCard(language)) { showCard = true }
                .disabled(draft?.isEmpty != false)
            Button(LioMedicalCardCopy.clearCard(language), role: .destructive, action: clear)
        }
        Section {
            Text(LioMedicalCardCopy.allFieldsOptional(language))
            ForEach(LocalMedicalCard.Field.allCases) { field in
                TextField(field.title(language), text: Binding(
                    get: { draft?[field] ?? "" },
                    set: { draft?[field] = String($0.prefix(field.limit)) }
                ), axis: .vertical)
                .focused($focusedField, equals: field)
                .accessibilityIdentifier("lio.medical-card.field." + field.rawValue)
            }
        }
    }

    private func display(_ card: LocalMedicalCard) -> some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                ForEach(LocalMedicalCard.Field.allCases.filter { !card[$0].isEmpty }) { field in
                    VStack(alignment: .leading, spacing: 6) {
                        RunReadableText(text: field.title(.chinese) + " / " + field.title(.english),
                                        style: .headline, color: LioTheme.ink)
                        RunReadableText(text: card[field], style: .body, color: LioTheme.ink)
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(24)
        }
        .foregroundStyle(LioTheme.ink)
        .background(LioTheme.paper)
    }

    private func load() {
        guard storage.isCurrent(), scenePhase == .active else { return }
        do {
            draft = try storage.load()
            loaded = true
            problem = false
            if opensDisplay && draft?.isEmpty == false { showCard = true }
        } catch {
            draft = nil
            problem = true
        }
    }

    private func save() {
        guard let draft, scenePhase == .active else { return }
        focusedField = nil
        do {
            try storage.save(draft)
            saved = true
        } catch { problem = true }
    }

    private func clear() {
        do {
            try storage.clear()
            draft = nil
            problem = false
        } catch {
            draft = nil
            problem = true
        }
    }
}
#endif
