import Foundation

/// The allergy card the traveller confirms (JT 2026-12-18, "旅客确认式"). The server only offers: a card of kind
/// `allergy_offer` carries up to nine allergen keys and no words. The traveller ticks the closed list of nine
/// (`LioFoodAllergen`), taps Confirm, and only then does a card for the staff exist, written from the confirmed
/// names and JT's approved sentence (2026-12-16). Nothing the server or the traveller typed ever reaches that card.
///
/// Off unless the build turns it on: a card of this kind is left out of the answer while the switch is off.
enum LioAllergyOfferFeature {
    static let infoKey = "G2CAllergyOfferEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    static var enabledInBuild: Bool {
        if enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) { return true }
        #if DEBUG
        return ProcessInfo.processInfo.arguments.contains("--lio-allergy-offer")
        #else
        return false
        #endif
    }
}

/// What the offer card, the choosing page and the staff card say.
enum LioAllergyOfferCopy {
    /// I18N-03: only English and Simplified Chinese safety copy have completed native review.
    static func isNativeReviewed(_ language: LioLanguage) -> Bool {
        language == .english || language == .chinese
    }

    /// JT-approved titles for the offer card, 2026-12-18.
    static func title(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(
            language,
            en: "Make an allergy card to show restaurant staff?",
            zh: "要做一张给店员看的过敏卡吗？",
            fr: "Créer une carte d'allergies à montrer au restaurant ?",
            ja: "レストランの店員に見せるアレルギーカードを作りますか？",
            ru: "Создать карточку аллергии для показа персоналу ресторана?",
            es: "¿Crear una tarjeta de alergias para mostrar al personal del restaurante?",
            ko: "식당 직원에게 보여줄 알레르기 카드를 만들까요?",
            de: "Allergiekarte für das Restaurantpersonal erstellen?"
        )
    }

    static func button(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(
            language,
            en: "Make the allergy card",
            zh: "做一张给店员看的过敏卡",
            fr: "Créer la carte d'allergies",
            ja: "アレルギーカードを作る",
            ru: "Создать карточку аллергии",
            es: "Crear la tarjeta de alergias",
            ko: "알레르기 카드 만들기",
            de: "Allergiekarte erstellen"
        )
    }

    static func pageTitle(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Allergy card", zh: "过敏卡", fr: "Carte d'allergies", ja: "アレルギーカード", ru: "Карточка аллергии", es: "Tarjeta de alergias", ko: "알레르기 카드", de: "Allergiekarte")
    }
    static func listTitle(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Allergic to", zh: "过敏的食物", fr: "Allergique à", ja: "アレルギー食材", ru: "Аллергия на", es: "Alergia a", ko: "알레르기 항목", de: "Allergisch gegen")
    }
    static func confirm(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Confirm", zh: "确认", fr: "Confirmer", ja: "確認", ru: "Подтвердить", es: "Confirmar", ko: "확인", de: "Bestätigen")
    }
    static func close(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Close", zh: "关闭", fr: "Fermer", ja: "閉じる", ru: "Закрыть", es: "Cerrar", ko: "닫기", de: "Schließen")
    }
    static func showFull(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Show full screen", zh: "全屏出示", fr: "Afficher en plein écran", ja: "全画面で表示", ru: "Показать на весь экран", es: "Mostrar en pantalla completa", ko: "전체 화면으로 보기", de: "Im Vollbild zeigen")
    }
    static func selected(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Selected", zh: "已选", fr: "Sélectionné", ja: "選択済み", ru: "Выбрано", es: "Seleccionado", ko: "선택됨", de: "Ausgewählt")
    }
    static func notSelected(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Not selected", zh: "未选", fr: "Non sélectionné", ja: "未選択", ru: "Не выбрано", es: "No seleccionado", ko: "선택 안 됨", de: "Nicht ausgewählt")
    }

    /// I18N-03 draft disclaimer record: non-baseline languages carry `nativeReviewed = false`.
    static func outsideTheListDraft(_ language: LioLanguage) -> LioLocalizedSafetyCopy {
        let text = LioShowCardI18n.text(
            language,
            en: "For any allergy that is not on this list, please tell the staff directly.",
            zh: "清单以外的过敏请直接告诉店员。",
            fr: "Pour toute allergie ne figurant pas dans cette liste, veuillez le signaler directement au personnel.",
            ja: "この一覧にないアレルギーについては、店員に直接お伝えください。",
            ru: "О любой аллергии, не указанной в этом списке, сообщите персоналу напрямую.",
            es: "Para cualquier alergia que no esté en esta lista, avisa directamente al personal.",
            ko: "이 목록에 없는 알레르기는 직원에게 직접 말씀해 주세요.",
            de: "Bitte teile Allergien, die nicht auf dieser Liste stehen, dem Personal direkt mit."
        )
        return LioLocalizedSafetyCopy(language: language, text: text, nativeReviewed: isNativeReviewed(language))
    }

    /// Shown to the traveller under the list only, never on the card. Chinese wording approved 2026-12-18.
    /// I18N-03: defaults to reviewed English for unreviewed `fr/ja/ru/es/ko/de` unless `allowUnreviewed` is explicitly true.
    static func outsideTheList(_ language: LioLanguage, allowUnreviewed: Bool = false) -> String {
        let draft = outsideTheListDraft(language)
        if draft.nativeReviewed || allowUnreviewed { return draft.text }
        return outsideTheListDraft(.english).text
    }

    static func needsConfirm(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(
            language,
            en: "The card changes only when you tap Confirm.",
            zh: "点「确认」后，卡片才会更新。",
            fr: "La carte ne change qu'après avoir appuyé sur Confirmer.",
            ja: "「確認」をタップするとカードが更新されます。",
            ru: "Карточка обновится только после нажатия «Подтвердить».",
            es: "La tarjeta solo cambia cuando pulsas Confirmar.",
            ko: "「확인」을 눌러야 카드가 업데이트돼요.",
            de: "Die Karte ändert sich erst, wenn du auf „Bestätigen“ tippst."
        )
    }

    static func pickOne(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(
            language,
            en: "Choose at least one to make the card.",
            zh: "至少选一项，才能做卡。",
            fr: "Sélectionnez au moins un élément pour créer la carte.",
            ja: "カードを作るには少なくとも1つ選択してください。",
            ru: "Выберите хотя бы один пункт, чтобы создать карточку.",
            es: "Elige al menos una opción para crear la tarjeta.",
            ko: "카드를 만들려면 최소 한 가지를 선택하세요.",
            de: "Wähle mindestens einen Eintrag aus, um die Karte zu erstellen."
        )
    }

    static func notKept(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(
            language,
            en: "This could not be kept on this phone, but you can still show the card.",
            zh: "没能记在这部手机上，但仍可以出示这张卡。",
            fr: "Impossible d'enregistrer sur ce téléphone, mais vous pouvez toujours montrer la carte.",
            ja: "この端末に保存できませんでしたが、カードはそのまま表示できます。",
            ru: "Не удалось сохранить на этом телефоне, но карточку всё равно можно показать.",
            es: "No se pudo guardar en este teléfono, pero aún puedes mostrar la tarjeta.",
            ko: "이 휴대폰에 저장하지 못했지만 카드는 계속 보여줄 수 있어요.",
            de: "Das konnte nicht auf diesem Handy gespeichert werden, aber du kannst die Karte trotzdem zeigen."
        )
    }

    static func readFailed(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(
            language,
            en: "Your saved details are unavailable. You can show this card, but changes won’t be saved. Reopen the list to try again.",
            zh: "暂时打不开已存资料。你可以出示卡片，这次的改动不会保存。请重新打开清单再试。",
            fr: "Vos informations enregistrées sont indisponibles. Vous pouvez montrer cette carte, mais les modifications ne seront pas enregistrées. Rouvrez la liste pour réessayer.",
            ja: "保存済みの情報を開けません。カードは表示できますが、今回の変更は保存されません。一覧を開き直してお試しください。",
            ru: "Сохранённые данные недоступны. Карточку можно показать, но изменения не сохранятся. Откройте список заново, чтобы повторить.",
            es: "Tus datos guardados no están disponibles. Puedes mostrar esta tarjeta, pero los cambios no se guardarán. Vuelve a abrir la lista para intentarlo de nuevo.",
            ko: "저장된 정보를 열 수 없어요. 카드는 보여줄 수 있지만 이번 변경 사항은 저장되지 않아요. 목록을 다시 열어 시도해 주세요.",
            de: "Deine gespeicherten Angaben sind nicht verfügbar. Du kannst diese Karte zeigen, aber Änderungen werden nicht gespeichert. Öffne die Liste erneut, um es noch einmal zu versuchen."
        )
    }
}

/// The card for the staff. The sentence is JT's, word for word (2026-12-16); `{}` takes the confirmed names in the
/// list's fixed order. Nothing else is ever written on the card: no names the server or the traveller typed, no
/// "complete" or "confirmed all" claim.
enum LioAllergyStaffCard {
    static let chineseTemplate = "我们这桌有人对{}过敏。请不要放，包括调料、酱汁和高汤，也请不要共用锅和油。不确定请告诉我们。"
    static let englishTemplate = "Someone at our table is allergic to {}. Please leave it out, including in seasonings, sauces and stock, and please don't cook our food in a shared wok or shared oil. If you're not sure, please tell us."
    static let chineseSeparator = "、"

    /// I18N-03: only English and Simplified Chinese templates are natively reviewed.
    static func isNativeReviewed(_ language: LioLanguage) -> Bool {
        language == .english || language == .chinese
    }

    /// Formats a list of allergen display names using Foundation `ListFormatStyle` bound to `language.bcp47`.
    static func localizedNames(_ names: [String], language: LioLanguage) -> String {
        guard !names.isEmpty else { return "" }
        if names.count == 1 { return names[0] }
        return names.formatted(
            .list(type: .and, width: .standard)
                .locale(Locale(identifier: language.bcp47))
        )
    }

    /// Formats confirmed allergens in fixed declaration order using `chineseSeparator` for Chinese and
    /// `ListFormatStyle` + `Locale(identifier: language.bcp47)` for all other languages.
    static func localizedAllergenList(
        _ allergens: some Collection<LioFoodAllergen>,
        language: LioLanguage
    ) -> String {
        let list = ordered(allergens)
        guard !list.isEmpty else { return "" }
        if language == .chinese {
            return list.map(\.chinese).joined(separator: chineseSeparator)
        }
        return localizedNames(list.map { $0.title(language) }, language: language)
    }

    /// I18N-03 draft traveler-side template; non-baseline languages carry `nativeReviewed = false`.
    static func travelerTemplateDraft(_ language: LioLanguage) -> LioLocalizedSafetyCopy {
        let text = LioShowCardI18n.text(
            language,
            en: englishTemplate,
            zh: chineseTemplate,
            fr: "Une personne à notre table est allergique à {}. Merci de ne pas en utiliser, y compris dans les assaisonnements, sauces et bouillons, et de ne pas cuisiner nos plats dans un wok ou une huile partagés. En cas de doute, merci de nous le dire.",
            ja: "私たちのテーブルに{}アレルギーの人がいます。調味料・ソース・だしを含めて使わず、同じ鍋や油での調理も避けてください。不明な場合は教えてください。",
            ru: "У кого-то за нашим столиком аллергия на {}. Пожалуйста, исключите это, включая приправы, соусы и бульоны, и не готовьте нашу еду в общей посуде или на общем масле. Если вы не уверены, сообщите нам.",
            es: "Alguien en nuestra mesa es alérgico a {}. Por favor, evítelo, incluidos condimentos, salsas y caldos, y no cocine nuestra comida en el mismo wok ni aceite compartido. Si no está seguro, díganoslo.",
            ko: "저희 테이블에 {} 알레르기가 있는 사람이 있어요. 양념, 소스, 육수를 포함해 빼 주시고, 같은 팬이나 기름으로 조리하지 말아 주세요. 확실하지 않으면 말씀해 주세요.",
            de: "Jemand an unserem Tisch ist allergisch gegen {}. Bitte weglassen – auch in Gewürzen, Soßen und Brühen – und bitte kein gemeinsames Kochgeschirr oder Öl verwenden. Wenn Sie unsicher sind, sagen Sie uns bitte Bescheid."
        )
        return LioLocalizedSafetyCopy(language: language, text: text, nativeReviewed: isNativeReviewed(language))
    }

    /// English names, JT 2026-12-18: one name alone; two joined by " and " with no comma; three or more with commas
    /// and "and" before the last, the comma before it included (Peanuts, Tree nuts (…), and Sesame).
    static func englishNames(_ names: [String]) -> String {
        localizedNames(names, language: .english)
    }

    /// The allergens in the list's own order, once each.
    static func ordered(_ allergens: some Collection<LioFoodAllergen>) -> [LioFoodAllergen] {
        let chosen = Set(allergens)
        return LioFoodAllergen.allCases.filter(chosen.contains)
    }

    static func chinese(_ allergens: some Collection<LioFoodAllergen>) -> String? {
        let list = ordered(allergens)
        guard !list.isEmpty else { return nil }
        return chineseTemplate.replacingOccurrences(of: "{}", with: list.map(\.chinese).joined(separator: chineseSeparator))
    }

    static func english(_ allergens: some Collection<LioFoodAllergen>) -> String? {
        let list = ordered(allergens)
        guard !list.isEmpty else { return nil }
        return englishTemplate.replacingOccurrences(of: "{}", with: englishNames(list.map(\.english)))
    }

    /// Traveler-side confirmation sentence. Defaults to reviewed English for unreviewed `fr/ja/ru/es/ko` (I18N-03).
    static func travelerText(
        _ allergens: some Collection<LioFoodAllergen>,
        language: LioLanguage,
        allowUnreviewed: Bool = false
    ) -> String? {
        let list = ordered(allergens)
        guard !list.isEmpty else { return nil }
        if language == .chinese { return chinese(list) }
        if language == .english { return english(list) }
        guard allowUnreviewed else { return english(list) }
        let draft = travelerTemplateDraft(language)
        return draft.text.replacingOccurrences(of: "{}", with: localizedAllergenList(list, language: language))
    }

    /// The card, or nil when nothing is confirmed: an empty card is never made.
    static func content(_ allergens: some Collection<LioFoodAllergen>) -> LioShowCardContent? {
        guard let zh = chinese(allergens), let en = english(allergens) else { return nil }
        return LioShowCardContent(mainZH: zh, english: [en], presentation: .allergy)
    }

    /// Dual-track card for a specific traveler language. `mainZH` is always JT's exact Chinese template.
    /// I18N-03: unreviewed `fr/ja/ru/es/ko` fall back to reviewed `english` unless `allowUnreviewed` is explicitly true.
    static func content(
        _ allergens: some Collection<LioFoodAllergen>,
        language: LioLanguage,
        allowUnreviewed: Bool = false
    ) -> LioShowCardContent? {
        guard let zh = chinese(allergens), let en = english(allergens) else { return nil }
        if allowUnreviewed, !isNativeReviewed(language),
           let localized = travelerText(allergens, language: language, allowUnreviewed: true) {
            return LioShowCardContent(
                mainZH: zh,
                english: [en],
                presentation: .allergy,
                gloss: [localized],
                glossLanguage: language
            )
        }
        return LioShowCardContent(mainZH: zh, english: [en], presentation: .allergy)
    }

    /// Every sentence the card can show for these allergens, for tests that read the face.
    static func faceLines(_ content: LioShowCardContent) -> [String] {
        [content.leadZH].compactMap { $0 } + [content.mainZH] + content.detailsZH + content.english
            + [content.noteZH, content.noteEN].compactMap { $0 }
    }
}

/// The wire's `items`: known keys only, once each, in the list's order. Anything else is dropped.
extension LioFoodAllergen {
    static func offered(keys: [Any]) -> [LioFoodAllergen] {
        LioAllergyStaffCard.ordered(keys.compactMap { ($0 as? String).flatMap(LioFoodAllergen.init(rawValue:)) })
    }
}

/// The choosing page's state. The traveller starts from what Lio offered plus what is already kept; the card is
/// made from `confirmed` only, so a change that is not confirmed never reaches it.
struct LioAllergyConfirmState: Equatable, Sendable {
    private(set) var selected: Set<LioFoodAllergen>
    private(set) var confirmed: [LioFoodAllergen] = []
    private var openedDirectory: URL?
    private var baseline: [LioFoodAllergen]
    private(set) var readFailed = false

    init(offered: [LioFoodAllergen], kept: [LioFoodAllergen]) {
        selected = Set(offered).union(kept)
        baseline = kept
    }

    func isSelected(_ allergen: LioFoodAllergen) -> Bool { selected.contains(allergen) }

    mutating func toggle(_ allergen: LioFoodAllergen) {
        if selected.contains(allergen) { selected.remove(allergen) } else { selected.insert(allergen) }
    }

    /// Confirm is off while nothing is ticked.
    var canConfirm: Bool { !selected.isEmpty }

    /// Ticks that differ from the card that is showing, once there is one.
    var hasUnconfirmedChanges: Bool { !confirmed.isEmpty && Set(confirmed) != selected }

    /// Makes the card from the ticks, and returns what to keep on the phone; nil when nothing is ticked.
    mutating func confirm() -> [LioFoodAllergen]? {
        guard canConfirm else { return nil }
        confirmed = LioAllergyStaffCard.ordered(selected)
        return confirmed
    }

    var card: LioShowCardContent? { LioAllergyStaffCard.content(confirmed) }
}

extension LioAllergyConfirmState {
    @MainActor init(offered: [LioFoodAllergen], store: LioShowCardDetailsStore?) {
        do {
            let kept = try store?.load(requiresReadableArchive: true).foodAllergies ?? []
            self.init(offered: offered, kept: kept)
            openedDirectory = store?.directory
        } catch {
            self.init(offered: offered, kept: [])
            readFailed = true
        }
    }

    /// A failed first read leaves this presentation display-only, even if the file later becomes readable.
    @MainActor mutating func confirm(in store: LioShowCardDetailsStore?) throws {
        guard let list = confirm() else { return }
        guard let store, store.directory == openedDirectory else { throw CancellationError() }
        try Self.keep(list, in: store, replacing: baseline)
        baseline = list
    }

    /// Keeps the confirmed list in the show-card details on this phone, next to everything else kept there. A file
    /// that cannot be read is not overwritten.
    @MainActor static func keep(_ confirmed: [LioFoodAllergen], in store: LioShowCardDetailsStore,
                                replacing baseline: [LioFoodAllergen]? = nil) throws {
        var details = try store.load(requiresReadableArchive: true)
        if let baseline, details.foodAllergies != baseline { throw CancellationError() }
        details.foodAllergies = LioAllergyStaffCard.ordered(confirmed)
        try store.save(details)
    }
}

#if os(iOS)
import SwiftUI

/// The page the offer card opens: the choosing page, with the phone's show-card details found the way the menu page
/// finds them. A host that keeps none leaves the confirmed list unkept (the card can still be shown).
struct LioAllergyOfferSheet: View {
    let language: LioLanguage
    let offered: [LioFoodAllergen]
    @Environment(\.lioToolServices) private var services

    var body: some View {
        LioAllergyConfirmView(language: language, offered: offered,
                              store: services.get(LioTravelProfileSource.self)?.showCardDetails())
    }
}

/// Opened from the offer card: tick the allergies, confirm, then show the card to the staff.
struct LioAllergyConfirmView: View {
    let language: LioLanguage
    let offered: [LioFoodAllergen]
    /// Where the confirmed list is kept (this phone only); nil keeps nothing.
    let store: LioShowCardDetailsStore?
    @Environment(\.dismiss) private var dismiss

    init(language: LioLanguage, offered: [LioFoodAllergen], store: LioShowCardDetailsStore?) {
        self.language = language
        self.offered = offered
        self.store = store
    }

    var body: some View {
        ScrollView {
            LioAllergyConfirmContent(language: language, offered: offered, store: store)
                .id(store?.directory)
                .padding(LioTheme.Spacing.md)
        }
        .lioPageCanvas()
        .navigationTitle(LioAllergyOfferCopy.pageTitle(language))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button(LioAllergyOfferCopy.close(language)) { dismiss() }
                    .accessibilityIdentifier("lio.allergy.close")
            }
        }
    }
}

/// The list, the Confirm button and the card once there is one; the page above only scrolls it.
struct LioAllergyConfirmContent: View {
    let language: LioLanguage
    /// Where the confirmed list is kept (this phone only); nil keeps nothing.
    let store: LioShowCardDetailsStore?
    @State private var state: LioAllergyConfirmState
    @State private var keptFailed = false
    @State private var showsFull = false

    init(language: LioLanguage, offered: [LioFoodAllergen], store: LioShowCardDetailsStore?) {
        self.language = language
        self.store = store
        _state = State(initialValue: LioAllergyConfirmState(offered: offered, store: store))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            Text(LioAllergyOfferCopy.listTitle(language)).font(.headline).foregroundStyle(LioTheme.ink)
                .accessibilityAddTraits(.isHeader)
            if state.readFailed {
                Text(LioAllergyOfferCopy.readFailed(language)).font(.footnote)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.allergy.read-failed")
            }
            VStack(spacing: 0) {
                ForEach(Array(LioFoodAllergen.allCases.enumerated()), id: \.element) { index, allergen in
                    row(allergen)
                    if index < LioFoodAllergen.allCases.count - 1 { Divider() }
                }
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
            if !state.selected.isEmpty {
                Text(LioAllergyStaffCard.localizedAllergenList(state.selected, language: language))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .environment(\.locale, language.locale)
                    .accessibilityIdentifier("lio.allergy.selected-summary")
            }
            Text(LioAllergyOfferCopy.outsideTheList(language)).font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("lio.allergy.outside")
            if !state.canConfirm {
                Text(LioAllergyOfferCopy.pickOne(language)).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.allergy.pick-one")
            }
            Button { confirm() } label: {
                Text(LioAllergyOfferCopy.confirm(language)).frame(maxWidth: .infinity, minHeight: 44)
            }
            .buttonStyle(LioPrimaryButtonStyle())
            .disabled(!state.canConfirm)
            .accessibilityIdentifier("lio.allergy.confirm")
            if let card = state.card {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                    if state.hasUnconfirmedChanges {
                        Text(LioAllergyOfferCopy.needsConfirm(language)).font(.footnote.weight(.semibold))
                            .foregroundStyle(LioTheme.vermilion)
                            .accessibilityIdentifier("lio.allergy.unconfirmed")
                    }
                    LioShowCardFace(content: card, compact: true, identifierPrefix: "lio.allergy.card")
                        .padding(LioTheme.Spacing.md)
                        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                    if keptFailed && !state.readFailed {
                        Text(LioAllergyOfferCopy.notKept(language)).font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .accessibilityIdentifier("lio.allergy.not-kept")
                    }
                    Button { showsFull = true } label: {
                        Label(LioAllergyOfferCopy.showFull(language), systemImage: "arrow.up.left.and.arrow.down.right")
                            .frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(.bordered)
                    .tint(LioTheme.vermilion)
                    .accessibilityIdentifier("lio.allergy.show")
                }
            }
        }
        .fullScreenCover(isPresented: $showsFull) {
            if let card = state.card {
                LioShowCardSheet(language: language, content: card, title: LioAllergyOfferCopy.pageTitle(language),
                                 identifierPrefix: "lio.allergy.sheet")
            }
        }
    }

    private func row(_ allergen: LioFoodAllergen) -> some View {
        let on = state.isSelected(allergen)
        return Button { state.toggle(allergen) } label: {
            HStack(spacing: LioTheme.Spacing.sm) {
                Text(allergen.title(language))
                    .foregroundStyle(LioTheme.ink)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: LioTheme.Spacing.xs)
                Image(systemName: on ? "checkmark.circle.fill" : "circle")
                    .foregroundStyle(on ? LioTheme.porcelain : LioTheme.inkSecondary)
                    .accessibilityHidden(true)
            }
            .padding(.vertical, LioTheme.Spacing.xs)
            .frame(minHeight: 44)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(allergen.title(language))
        .accessibilityValue(on ? LioAllergyOfferCopy.selected(language) : LioAllergyOfferCopy.notSelected(language))
        .accessibilityAddTraits(on ? [.isButton, .isSelected] : .isButton)
        .accessibilityIdentifier("lio.allergy.option.\(allergen.rawValue)")
    }

    private func confirm() {
        do {
            try state.confirm(in: store)
            keptFailed = false
        } catch {
            keptFailed = true
        }
    }
}
#endif
