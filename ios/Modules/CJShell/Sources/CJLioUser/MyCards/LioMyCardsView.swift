#if os(iOS)
import SwiftUI

/// Lightweight entry row on Me Home (`What Lio knows about you` → `Chinese Cards` → `Invitation`).
/// Displays only the title, short purpose subtitle, and card count; never exposes card contents on the home screen.
struct LioMyCardsEntryTile: View {
    let language: LioLanguage
    let badgeText: String?
    var enabled: Bool = LioMyCardsFeature.enabledInBuild
    @Environment(\.lioMyCardsEnabled) private var enabledOverride

    private var isEnabled: Bool {
        enabledOverride ?? enabled
    }

    var body: some View {
        if isEnabled {
            let title = LioMyCardsCopy.title(language)
            let subtitle = LioMyCardsCopy.subtitle(language)
            HStack(spacing: LioTheme.Spacing.sm) {
                LioMeRowIcon("person.text.rectangle")
                VStack(alignment: .leading, spacing: 2) {
                    Text(verbatim: title)
                        .font(.headline)
                        .foregroundStyle(LioTheme.ink)
                    Text(verbatim: subtitle)
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                .multilineTextAlignment(.leading)
                .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: LioTheme.Spacing.xs)
                if let badgeText {
                    Text(verbatim: badgeText)
                        .font(.subheadline.weight(.medium))
                        .monospacedDigit()
                        .foregroundStyle(LioGlassPalette.muted)
                        .accessibilityIdentifier("lio.me.my-cards.count")
                }
                Image(systemName: "chevron.forward")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(LioGlassPalette.muted)
                    .accessibilityHidden(true)
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.vertical, LioTheme.Spacing.sm)
            .frame(maxWidth: .infinity, minHeight: 60, alignment: .leading)
            .meGlassCard()
            .contentShape(Rectangle())
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("\(title), \(subtitle)")
            .accessibilityValue(badgeText ?? "")
            .accessibilityAddTraits(.isButton)
            .accessibilityIdentifier("lio.me.my-cards")
        }
    }
}

/// On-device personal card wallet: saved hotel driver card (read-only, no room number), confirmed allergy cards,
/// and custom bilingual phrases. Reuses `LioShowCardSheet` for full-screen display and screen-awake handling.
struct LioMyCardsView: View {
    let language: LioLanguage
    @Bindable var model: LioMyCardsModel
    let sources: LioMyCardsSources?
    @Environment(\.lioMeSession) private var session
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.lioTravelWalletSnapshot) private var travelWalletSnapshot
    @Environment(\.lioTravelWalletSubscriptionActive) private var travelWalletSubscriptionActive

    @State private var shownCard: PresentedCard?
    @State private var editor: EditorSheet?
    @State private var pendingDelete: PendingDelete?
    @State private var clearAllScope: CardScope?

    private struct CardScope: Equatable {
        let ownerKey: String?
        let directory: URL?
    }

    private struct ReloadKey: Equatable {
        let scope: CardScope
        let city: String?
        let sessionRevision: UUID?
        let active: Bool
    }

    private struct PresentedCard: Identifiable {
        let id = UUID()
        let title: String
        let content: LioShowCardContent
        let identifierPrefix: String
        let speech: (zh: String, en: String)?
    }

    private enum EditorAction {
        case newPhrase
        case editPhrase(LioMyPhraseCard)
        case newAllergy
        case editAllergy(LioMyAllergyCard)

        var id: String {
            switch self {
            case .newPhrase: "phrase.new"
            case .editPhrase(let card): "phrase.\(card.id.uuidString)"
            case .newAllergy: "allergy.new"
            case .editAllergy(let card): "allergy.\(card.id.uuidString)"
            }
        }
    }

    private struct EditorSheet: Identifiable {
        let id = UUID()
        let action: EditorAction
        let openedScope: CardScope
    }

    private enum DeleteTarget {
        case phrase(LioMyPhraseCard)
        case allergy(LioMyAllergyCard)
    }

    private struct PendingDelete: Identifiable {
        let id = UUID()
        let target: DeleteTarget
        let openedScope: CardScope
    }

    private var activeSessionAvailable: Bool {
        session?.available != false && scenePhase == .active
    }

    private var currentScope: CardScope {
        CardScope(
            ownerKey: sources?.ownerKey,
            directory: sources?.store?.directory.standardizedFileURL
        )
    }

    private var reloadKey: ReloadKey {
        ReloadKey(
            scope: currentScope,
            city: sources?.currentCity,
            sessionRevision: session?.revision,
            active: activeSessionAvailable
        )
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                header
                localOnlyNotice
                if model.readFailed {
                    statusBanner(
                        symbol: "exclamationmark.triangle",
                        text: LioShowCardI18n.text(
                            language,
                            en: "Your saved cards couldn't be opened right now. Changes won't overwrite them.",
                            zh: "暂时无法打开已保存的卡片。本次改动不会覆盖之前的内容。",
                            fr: "Impossible d'ouvrir vos cartes enregistrées pour le moment. Les modifications ne les écraseront pas.",
                            ja: "保存済みのカードを現在開けません。今回の変更で上書きされることはありません。",
                            ru: "Не удалось открыть сохранённые карточки. Изменения их не перезапишут.",
                            es: "No se pudieron abrir tus tarjetas guardadas ahora mismo. Los cambios no las sobrescribirán.",
                            ko: "저장된 카드를 지금 열 수 없어요. 이번 변경으로 기존 내용이 덮어쓰이지 않아요.",
                            de: "Deine gespeicherten Karten konnten gerade nicht geöffnet werden. Änderungen überschreiben sie nicht."
                        ),
                        tint: LioTheme.vermilion,
                        identifier: "lio.my-cards.read-failed"
                    )
                } else if !model.hasStore {
                    statusBanner(
                        symbol: "lock.slash",
                        text: LioShowCardI18n.text(
                            language,
                            en: "Account card storage isn't connected right now. Cards can't be saved here yet.",
                            zh: "当前账号的卡片存储尚未连接，暂时无法在此保存。",
                            fr: "Le stockage de cartes du compte n'est pas connecté pour le moment. Les cartes ne peuvent pas encore être enregistrées ici.",
                            ja: "このアカウントのカード保存先が未接続のため、現在は保存できません。",
                            ru: "Хранилище карточек аккаунта сейчас недоступно. Сохранить карточки пока нельзя.",
                            es: "El almacenamiento de tarjetas de tu cuenta no está conectado ahora mismo. Todavía no se pueden guardar aquí.",
                            ko: "현재 계정의 카드 저장소가 연결되지 않아 아직 저장할 수 없어요.",
                            de: "Der Kartenspeicher deines Kontos ist gerade nicht verbunden. Karten können hier noch nicht gespeichert werden."
                        ),
                        tint: LioTheme.inkSecondary,
                        identifier: "lio.my-cards.unavailable"
                    )
                }
                if model.saveFailed {
                    statusBanner(
                        symbol: "exclamationmark.circle",
                        text: LioShowCardI18n.text(
                            language,
                            en: "Couldn't save that change on this device. Please try again.",
                            zh: "没能保存到这台手机，请再试一次。",
                            fr: "Impossible d'enregistrer cette modification sur cet appareil. Veuillez réessayer.",
                            ja: "この端末に変更を保存できませんでした。もう一度お試しください。",
                            ru: "Не удалось сохранить изменение на этом устройстве. Попробуйте ещё раз.",
                            es: "No se pudo guardar ese cambio en este dispositivo. Inténtalo de nuevo.",
                            ko: "이 기기에 변경 사항을 저장하지 못했어요. 다시 시도해 주세요.",
                            de: "Diese Änderung konnte auf diesem Gerät nicht gespeichert werden. Bitte versuche es erneut."
                        ),
                        tint: LioTheme.vermilion,
                        identifier: "lio.my-cards.save-failed"
                    )
                }
                travelWalletSection
                hotelSection
                allergySection
                phrasesSection
                if model.hasStore && !model.readFailed && !model.archive.isEmpty {
                    clearAllButton
                }
            }
            .frame(maxWidth: LioGlassMetrics.maxBarWidth)
            .padding(.horizontal, LioTheme.Spacing.sm)
            .padding(.bottom, LioTheme.Spacing.xl)
            .frame(maxWidth: .infinity)
        }
        .lioPageCanvas()
        .foregroundStyle(LioTheme.ink)
        .toolbar(.hidden, for: .navigationBar)
        .lioHidesTabBar()
        .onChange(of: reloadKey) { old, next in
            if old.scope != next.scope || old.sessionRevision != next.sessionRevision || !next.active {
                dismissTransientUI()
            }
            if old.scope != next.scope || !next.active {
                model.clearMemoryState()
            }
        }
        .task(id: reloadKey) {
            guard activeSessionAvailable else {
                dismissTransientUI()
                model.clearMemoryState()
                return
            }
            model.bind(sources: sources)
            model.reload()
        }
        .onChange(of: session) { _, next in
            if next?.available == false {
                dismissTransientUI()
                model.clearMemoryState()
            }
        }
        .onChange(of: scenePhase) { _, next in
            if next != .active {
                dismissTransientUI()
                model.clearMemoryState()
            }
        }
        .fullScreenCover(item: $shownCard) { card in
            LioShowCardSheet(language: language, content: card.content, title: card.title,
                             identifierPrefix: card.identifierPrefix) {
                if let speech = card.speech {
                    LioShowCardSpeech(language: language, chinese: speech.zh, english: speech.en,
                                      identifierPrefix: card.identifierPrefix)
                }
            }
        }
        .sheet(item: $editor) { target in
            switch target.action {
            case .newPhrase:
                LioMyPhraseCardEditor(language: language, existing: nil) { card in
                    commitIfCurrent(openedScope: target.openedScope) { model.savePhrase(card) }
                } onDelete: { _ in false }
            case .editPhrase(let existing):
                LioMyPhraseCardEditor(language: language, existing: existing) { card in
                    commitIfCurrent(openedScope: target.openedScope) { model.savePhrase(card) }
                } onDelete: { id in
                    commitIfCurrent(openedScope: target.openedScope) { model.deletePhrase(id: id) }
                }
            case .newAllergy:
                LioMyAllergyCardEditor(language: language, existing: nil) { card in
                    commitIfCurrent(openedScope: target.openedScope) { model.saveAllergy(card) }
                } onDelete: { _ in false }
            case .editAllergy(let existing):
                LioMyAllergyCardEditor(language: language, existing: existing) { card in
                    commitIfCurrent(openedScope: target.openedScope) { model.saveAllergy(card) }
                } onDelete: { id in
                    commitIfCurrent(openedScope: target.openedScope) { model.deleteAllergy(id: id) }
                }
            }
        }
        .alert(LioShowCardI18n.text(language, en: "Delete this card?", zh: "删除这张卡片？", fr: "Supprimer cette carte ?", ja: "このカードを削除しますか？", ru: "Удалить эту карточку?", es: "¿Eliminar esta tarjeta?", ko: "이 카드를 삭제할까요?", de: "Diese Karte löschen?"),
               isPresented: Binding(get: { pendingDelete != nil }, set: { if !$0 { pendingDelete = nil } }),
               presenting: pendingDelete) { pending in
            Button(LioShowCardI18n.text(language, en: "Delete", zh: "删除", fr: "Supprimer", ja: "削除", ru: "Удалить", es: "Eliminar", ko: "삭제", de: "Löschen"), role: .destructive) {
                _ = commitIfCurrent(openedScope: pending.openedScope) {
                    switch pending.target {
                    case .phrase(let card): model.deletePhrase(id: card.id)
                    case .allergy(let card): model.deleteAllergy(id: card.id)
                    }
                }
            }
            Button(LioShowCardI18n.text(language, en: "Cancel", zh: "取消", fr: "Annuler", ja: "キャンセル", ru: "Отмена", es: "Cancelar", ko: "취소", de: "Abbrechen"), role: .cancel) {}
        } message: { _ in
            Text(LioShowCardI18n.text(language, en: "This removes the card from this device.", zh: "这会把该卡片从这台手机上移除。", fr: "Cette action supprime la carte de cet appareil.", ja: "この端末からカードを削除します。", ru: "Карточка будет удалена с этого устройства.", es: "Esto elimina la tarjeta de este dispositivo.", ko: "이 휴대폰에서 카드가 삭제돼요.", de: "Dadurch wird die Karte von diesem Gerät entfernt."))
        }
        .alert(LioShowCardI18n.text(language, en: "Clear all saved cards?", zh: "清空全部已保存的卡片？", fr: "Effacer toutes les cartes enregistrées ?", ja: "保存済みのカードをすべて削除しますか？", ru: "Очистить все сохранённые карточки?", es: "¿Borrar todas las tarjetas guardadas?", ko: "저장된 카드를 모두 지울까요?", de: "Alle gespeicherten Karten löschen?"),
               isPresented: Binding(get: { clearAllScope != nil }, set: { if !$0 { clearAllScope = nil } }),
               presenting: clearAllScope) { scope in
            Button(LioShowCardI18n.text(language, en: "Clear all", zh: "全部清空", fr: "Tout effacer", ja: "すべて削除", ru: "Очистить всё", es: "Borrar todo", ko: "모두 지우기", de: "Alle löschen"), role: .destructive) {
                _ = commitIfCurrent(openedScope: scope) { model.clearAll() }
            }
            Button(LioShowCardI18n.text(language, en: "Cancel", zh: "取消", fr: "Annuler", ja: "キャンセル", ru: "Отмена", es: "Cancelar", ko: "취소", de: "Abbrechen"), role: .cancel) {}
        } message: { _ in
            Text(LioShowCardI18n.text(
                language,
                en: "Your saved phrase and allergy cards are removed from this device. Your saved hotel stays.",
                zh: "已保存的短句卡和过敏卡会从这台手机上删除，已保存酒店不受影响。",
                fr: "Vos cartes de phrases et d'allergies enregistrées seront supprimées de cet appareil. Votre hôtel reste enregistré.",
                ja: "保存済みのフレーズカードとアレルギーカードはこの端末から削除されます。保存済みのホテルは残ります。",
                ru: "Сохранённые карточки фраз и аллергий будут удалены с этого устройства. Сохранённый отель останется.",
                es: "Tus tarjetas de frases y alergias guardadas se eliminarán de este dispositivo. Tu hotel guardado se conservará.",
                ko: "저장된 표현 카드와 알레르기 카드가 이 기기에서 삭제돼요. 저장된 호텔은 유지돼요.",
                de: "Deine gespeicherten Satz- und Allergiekarten werden von diesem Gerät entfernt. Dein gespeichertes Hotel bleibt erhalten."
            ))
        }
    }

    private func canCommit(openedScope: CardScope) -> Bool {
        guard activeSessionAvailable,
              let openedDirectory = openedScope.directory,
              currentScope == openedScope,
              model.ownerKey == openedScope.ownerKey,
              model.store?.directory.standardizedFileURL == openedDirectory,
              !model.readFailed else {
            return false
        }
        return true
    }

    private func commitIfCurrent(openedScope: CardScope, action: () -> Bool) -> Bool {
        guard canCommit(openedScope: openedScope) else {
            dismissTransientUI()
            return false
        }
        return action()
    }

    private func openEditor(_ action: EditorAction) {
        let scope = currentScope
        guard canCommit(openedScope: scope) else { return }
        editor = EditorSheet(action: action, openedScope: scope)
    }

    private func requestDelete(_ target: DeleteTarget) {
        let scope = currentScope
        guard canCommit(openedScope: scope) else { return }
        pendingDelete = PendingDelete(target: target, openedScope: scope)
    }

    private func dismissTransientUI() {
        shownCard = nil
        editor = nil
        pendingDelete = nil
        clearAllScope = nil
    }

    private var header: some View {
        HStack(spacing: LioTheme.Spacing.xs) {
            LioMeBackButton(language: language)
            VStack(alignment: .leading, spacing: 1) {
                Text(verbatim: LioMyCardsCopy.title(language))
                    .font(.title2.weight(.heavy))
                    .foregroundStyle(LioGlassPalette.selected)
                    .accessibilityAddTraits(.isHeader)
            }
            Spacer(minLength: LioTheme.Spacing.xs)
            if model.hasStore && !model.readFailed {
                Menu {
                    Button {
                        openEditor(.newPhrase)
                    } label: {
                        Label(LioShowCardI18n.text(language, en: "New phrase card", zh: "新建短句卡", fr: "Nouvelle carte de phrase", ja: "新しいフレーズカード", ru: "Новая карточка фразы", es: "Nueva tarjeta de frase", ko: "새 표현 카드", de: "Neue Satzkarte"), systemImage: "text.bubble")
                    }
                    .accessibilityIdentifier("lio.my-cards.add.phrase")
                    Button {
                        openEditor(.newAllergy)
                    } label: {
                        Label(LioShowCardI18n.text(language, en: "New allergy or food card", zh: "新建过敏/忌口卡", fr: "Nouvelle carte allergies / repas", ja: "新しいアレルギー・食事カード", ru: "Новая карточка аллергии / питания", es: "Nueva tarjeta de alergias o comida", ko: "새 알레르기/식단 카드", de: "Neue Allergie- oder Essenskarte"), systemImage: "allergens")
                    }
                    .accessibilityIdentifier("lio.my-cards.add.allergy")
                } label: {
                    Image(systemName: "plus")
                        .font(.title3.bold())
                        .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
                        .frame(width: 44, height: 44)
                        .lioFloatingSurface(Circle(), interactive: true, style: .clear)
                }
                .foregroundStyle(LioGlassPalette.selected)
                .accessibilityLabel(LioShowCardI18n.text(language, en: "Add card", zh: "添加卡片", fr: "Ajouter une carte", ja: "カードを追加", ru: "Добавить карточку", es: "Añadir tarjeta", ko: "카드 추가", de: "Karte hinzufügen"))
                .accessibilityIdentifier("lio.my-cards.add")
            }
        }
        .padding(.top, LioTheme.Spacing.xs)
    }

    private var localOnlyNotice: some View {
        HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
            Image(systemName: "lock.iphone")
                .font(.footnote.weight(.semibold))
                .foregroundStyle(LioTheme.jade)
                .accessibilityHidden(true)
            Text(LioShowCardI18n.text(
                language,
                en: "Stored on this device only. Never uploaded to the cloud.",
                zh: "仅存本机，不上传云端。",
                fr: "Stocké uniquement sur cet appareil. Jamais envoyé dans le cloud.",
                ja: "この端末のみに保存され、クラウドには送信されません。",
                ru: "Хранится только на этом устройстве. Не отправляется в облако.",
                es: "Guardado solo en este dispositivo. Nunca se sube a la nube.",
                ko: "이 기기에만 저장되며 클라우드에 업로드되지 않아요.",
                de: "Nur auf diesem Gerät gespeichert. Wird nie in die Cloud hochgeladen."
            ))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.horizontal, LioTheme.Spacing.sm)
        .padding(.vertical, LioTheme.Spacing.xs)
        .frame(maxWidth: .infinity, alignment: .leading)
        .meGlassCard()
        .accessibilityIdentifier("lio.my-cards.local-only")
    }

    private func statusBanner(symbol: String, text: String, tint: Color, identifier: String) -> some View {
        HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
            Image(systemName: symbol)
                .font(.footnote.weight(.semibold))
                .foregroundStyle(tint)
                .accessibilityHidden(true)
            Text(text)
                .font(.footnote)
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .meGlassCard()
        .accessibilityIdentifier(identifier)
    }

    // MARK: - Travel Wallet & Orders (subscription-independent)

    private var travelWalletSection: some View {
        NavigationLink {
            LioTravelWalletView(
                language: language,
                snapshot: travelWalletSnapshot,
                subscriptionActive: travelWalletSubscriptionActive
            )
        } label: {
            LioTravelWalletEntryTile(
                language: language,
                itemCount: travelWalletSnapshot.totalItemCount
            )
        }
        .buttonStyle(.plain)
    }

    // MARK: - Hotel card (read-only)

    private var hotelSection: some View {
        sectionContainer(title: LioShowCardI18n.text(language, en: "Hotel", zh: "酒店", fr: "Hôtel", ja: "ホテル", ru: "Отель", es: "Hotel", ko: "호텔", de: "Hotel"), symbol: "bed.double") {
            if let hotel = model.visibleHotel {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(verbatim: hotel.nameZH)
                        .font(.headline)
                        .foregroundStyle(LioTheme.ink)
                    if let nameEN = hotel.nameEN {
                        Text(verbatim: nameEN)
                            .font(.subheadline)
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                    if let addressZH = hotel.addressZH {
                        Text(verbatim: addressZH)
                            .font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                    Text(LioShowCardI18n.text(
                        language,
                        en: "Driver card shows hotel name and address only. Room numbers stay private.",
                        zh: "司机卡仅显示酒店名称和地址，绝不包含房间号等私密信息。",
                        fr: "La carte chauffeur affiche uniquement le nom et l'adresse de l'hôtel. Le numéro de chambre reste privé.",
                        ja: "運転手カードにはホテル名と住所のみ表示されます。部屋番号などの個人情報は表示されません。",
                        ru: "Карточка для водителя показывает только название и адрес отеля. Номер комнаты остаётся скрытым.",
                        es: "La tarjeta para el conductor solo muestra el nombre y la dirección del hotel. El número de habitación permanece privado.",
                        ko: "기사님 카드에는 호텔 이름과 주소만 표시돼요. 객실 번호 등 개인 정보는 포함되지 않아요.",
                        de: "Die Fahrerkarte zeigt nur Hotelname und Adresse. Zimmernummern bleiben privat."
                    ))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                    Button {
                        shownCard = PresentedCard(
                            title: LioShowCardI18n.text(language, en: "Show driver", zh: "给司机看", fr: "Montrer au chauffeur", ja: "運転手に見せる", ru: "Показать водителю", es: "Mostrar al conductor", ko: "기사님께 보여주기", de: "Dem Fahrer zeigen"),
                            content: hotel.driverShowCardContent,
                            identifierPrefix: "lio.my-cards.hotel.sheet",
                            speech: nil
                        )
                    } label: {
                        Label(LioShowCardI18n.text(language, en: "Show driver", zh: "给司机看", fr: "Montrer au chauffeur", ja: "運転手に見せる", ru: "Показать водителю", es: "Mostrar al conductor", ko: "기사님께 보여주기", de: "Dem Fahrer zeigen"), systemImage: "car.fill")
                            .frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(LioPrimaryButtonStyle())
                    .accessibilityIdentifier("lio.my-cards.hotel.show")
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .meGlassCard()
            } else if model.hotel != nil && model.cityMismatch {
                Text(LioShowCardI18n.text(
                    language,
                    en: "Your saved hotel appears to be in another city, so it isn't shown by default here.",
                    zh: "已保存的酒店似乎不在当前城市，未在此默认展示。",
                    fr: "Votre hôtel enregistré semble se trouver dans une autre ville ; il n'est pas affiché par défaut ici.",
                    ja: "保存済みのホテルは別の都市にあるため、ここには標準表示されていません。",
                    ru: "Сохранённый отель, похоже, находится в другом городе, поэтому он не показан здесь по умолчанию.",
                    es: "Tu hotel guardado parece estar en otra ciudad, por lo que no se muestra por defecto aquí.",
                    ko: "저장된 호텔이 다른 도시에 있어 여기에는 기본 표시되지 않아요.",
                    de: "Dein gespeichertes Hotel liegt offenbar in einer anderen Stadt und wird hier nicht standardmäßig angezeigt."
                ))
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(LioTheme.Spacing.md)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .meGlassCard()
                    .accessibilityIdentifier("lio.my-cards.hotel.city-mismatch")
            } else {
                Text(LioShowCardI18n.text(
                    language,
                    en: "No saved hotel yet. Set your stay in Back to Hotel to show drivers from here.",
                    zh: "还没有已保存的酒店。在「回酒店」设置后，可在此一键给司机看。",
                    fr: "Aucun hôtel enregistré. Définissez votre séjour dans Retour à l'hôtel pour le montrer aux chauffeurs ici.",
                    ja: "ホテルが未保存です。「ホテルへ戻る」で設定すると、ここからすぐ運転手に見せられます。",
                    ru: "Отель ещё не сохранён. Укажите его в разделе «Обратно в отель», чтобы показывать водителю отсюда.",
                    es: "Aún no hay ningún hotel guardado. Configúralo en Volver al hotel para mostrarlo a los conductores desde aquí.",
                    ko: "아직 저장된 호텔이 없어요. 「호텔로 돌아가기」에서 설정하면 여기서 바로 기사님께 보여줄 수 있어요.",
                    de: "Noch kein Hotel gespeichert. Lege es unter „Zurück zum Hotel“ fest, um es Fahrern direkt hier zu zeigen."
                ))
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(LioTheme.Spacing.md)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .meGlassCard()
                    .accessibilityIdentifier("lio.my-cards.hotel.empty")
            }
        }
    }

    // MARK: - Allergy & food limits (confirmed only)

    private var allergySection: some View {
        sectionContainer(title: LioShowCardI18n.text(language, en: "Allergies & food limits", zh: "过敏与忌口", fr: "Allergies et restrictions", ja: "アレルギー・食事制限", ru: "Аллергии и ограничения", es: "Alergias y restricciones", ko: "알레르기 및 식단 제한", de: "Allergien & Einschränkungen"), symbol: "fork.knife") {
            if model.archive.allergies.isEmpty {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(LioShowCardI18n.text(
                        language,
                        en: "Only items you confirm yourself are saved here.",
                        zh: "只有你本人确认过的过敏或忌口会保存在这里。",
                        fr: "Seuls les éléments que vous confirmez vous-même sont enregistrés ici.",
                        ja: "ご自身で確認したアレルギーや食事制限のみここに保存されます。",
                        ru: "Здесь сохраняются только пункты, которые вы подтвердили сами.",
                        es: "Solo se guardan aquí los elementos que confirmas tú mismo.",
                        ko: "직접 확인한 알레르기나 식단 제한만 여기에 저장돼요.",
                        de: "Hier werden nur Angaben gespeichert, die du selbst bestätigst."
                    ))
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                    if model.hasStore && !model.readFailed {
                        Button {
                            openEditor(.newAllergy)
                        } label: {
                            Label(LioShowCardI18n.text(language, en: "Add allergy or food card", zh: "添加过敏/忌口卡", fr: "Ajouter une carte allergies / repas", ja: "アレルギー・食事カードを追加", ru: "Добавить карточку аллергии / питания", es: "Añadir tarjeta de alergias o comida", ko: "알레르기/식단 카드 추가", de: "Allergie- oder Essenskarte hinzufügen"), systemImage: "plus.circle")
                                .font(.subheadline.weight(.semibold))
                                .foregroundStyle(LioTheme.vermilion)
                                .frame(minHeight: 44)
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.my-cards.allergy.empty-add")
                    }
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .meGlassCard()
            } else {
                VStack(spacing: LioTheme.Spacing.xs) {
                    ForEach(model.archive.allergies) { card in
                        allergyRow(card)
                    }
                }
            }
        }
    }

    private func allergyRow(_ card: LioMyAllergyCard) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                VStack(alignment: .leading, spacing: 3) {
                    Text(verbatim: card.displayTitle(language))
                        .font(.headline)
                        .foregroundStyle(LioTheme.ink)
                    Text(verbatim: card.summary(language))
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: LioTheme.Spacing.xs)
                cardActions(
                    editID: "lio.my-cards.allergy.edit.\(card.id.uuidString)",
                    deleteID: "lio.my-cards.allergy.delete.\(card.id.uuidString)",
                    onEdit: { openEditor(.editAllergy(card)) },
                    onDelete: { requestDelete(.allergy(card)) }
                )
            }
            if let content = card.showCardContent, let speech = card.speechText {
                Button {
                    shownCard = PresentedCard(
                        title: card.displayTitle(language),
                        content: content,
                        identifierPrefix: "lio.my-cards.allergy.sheet",
                        speech: speech
                    )
                } label: {
                    Label(LioShowCardI18n.text(language, en: "Show full screen", zh: "全屏出示", fr: "Afficher en plein écran", ja: "全画面で表示", ru: "Показать на весь экран", es: "Mostrar en pantalla completa", ko: "전체 화면으로 보기", de: "Im Vollbild zeigen"), systemImage: "arrow.up.left.and.arrow.down.right")
                        .font(.subheadline.weight(.semibold))
                        .frame(maxWidth: .infinity, minHeight: 44)
                }
                .buttonStyle(.bordered)
                .tint(LioTheme.vermilion)
                .accessibilityIdentifier("lio.my-cards.allergy.show.\(card.id.uuidString)")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .meGlassCard()
    }

    // MARK: - Custom bilingual phrase cards

    private var phrasesSection: some View {
        sectionContainer(title: LioShowCardI18n.text(language, en: "Saved phrases", zh: "常用短句", fr: "Phrases enregistrées", ja: "保存したフレーズ", ru: "Сохранённые фразы", es: "Frases guardadas", ko: "저장한 표현", de: "Gespeicherte Sätze"), symbol: "text.bubble") {
            if model.archive.phrases.isEmpty {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(LioShowCardI18n.text(
                        language,
                        en: "Save phrases you show often so you can open them offline in large Chinese.",
                        zh: "保存你常出示的双语短句，离线也能大字展示。",
                        fr: "Enregistrez les phrases que vous montrez souvent pour les ouvrir hors ligne en grands caractères chinois.",
                        ja: "よく見せるフレーズを保存しておくと、オフラインでも大きな中国語で表示できます。",
                        ru: "Сохраняйте фразы, которые часто показываете, чтобы открывать их офлайн крупным шрифтом на китайском.",
                        es: "Guarda las frases que muestras a menudo para abrirlas sin conexión en chino grande.",
                        ko: "자주 보여주는 표현을 저장해 두면 오프라인에서도 큰 중국어 글자로 열 수 있어요.",
                        de: "Speichere Sätze, die du oft zeigst, um sie offline groß auf Chinesisch zu öffnen."
                    ))
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                    if model.hasStore && !model.readFailed {
                        Button {
                            openEditor(.newPhrase)
                        } label: {
                            Text(LioShowCardI18n.text(language, en: "Add your first phrase", zh: "添加第一条短句卡", fr: "Ajouter votre première phrase", ja: "最初のフレーズを追加", ru: "Добавить первую фразу", es: "Añadir tu primera frase", ko: "첫 표현 카드 추가", de: "Ersten Satz hinzufügen"))
                                .frame(maxWidth: .infinity, minHeight: 44)
                        }
                        .buttonStyle(LioPrimaryButtonStyle())
                        .accessibilityIdentifier("lio.my-cards.phrase.empty-add")
                    }
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .meGlassCard()
                .accessibilityIdentifier("lio.my-cards.phrases.empty")
            } else {
                VStack(spacing: LioTheme.Spacing.xs) {
                    ForEach(model.archive.phrases) { card in
                        phraseRow(card)
                    }
                }
            }
        }
    }

    private func phraseRow(_ card: LioMyPhraseCard) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                VStack(alignment: .leading, spacing: 3) {
                    Text(verbatim: card.displayTitle(language))
                        .font(.headline)
                        .foregroundStyle(LioTheme.ink)
                    Text(verbatim: card.chinese)
                        .font(.body)
                        .foregroundStyle(LioTheme.ink)
                        .lineLimit(2)
                    if !card.english.isEmpty {
                        Text(verbatim: card.english)
                            .font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .lineLimit(2)
                    }
                }
                Spacer(minLength: LioTheme.Spacing.xs)
                cardActions(
                    editID: "lio.my-cards.phrase.edit.\(card.id.uuidString)",
                    deleteID: "lio.my-cards.phrase.delete.\(card.id.uuidString)",
                    onEdit: { openEditor(.editPhrase(card)) },
                    onDelete: { requestDelete(.phrase(card)) }
                )
            }
            Button {
                shownCard = PresentedCard(
                    title: card.displayTitle(language),
                    content: card.showCardContent,
                    identifierPrefix: "lio.my-cards.phrase.sheet",
                    speech: card.english.isEmpty ? nil : (zh: card.chinese, en: card.english)
                )
            } label: {
                Label(LioShowCardI18n.text(language, en: "Show full screen", zh: "全屏出示", fr: "Afficher en plein écran", ja: "全画面で表示", ru: "Показать на весь экран", es: "Mostrar en pantalla completa", ko: "전체 화면으로 보기", de: "Im Vollbild zeigen"), systemImage: "arrow.up.left.and.arrow.down.right")
                    .font(.subheadline.weight(.semibold))
                    .frame(maxWidth: .infinity, minHeight: 44)
            }
            .buttonStyle(.bordered)
            .tint(LioTheme.vermilion)
            .accessibilityIdentifier("lio.my-cards.phrase.show.\(card.id.uuidString)")
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .meGlassCard()
    }

    private func cardActions(editID: String, deleteID: String, onEdit: @escaping () -> Void,
                             onDelete: @escaping () -> Void) -> some View {
        HStack(spacing: 0) {
            Button(action: onEdit) {
                Image(systemName: "pencil")
                    .font(.body)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .frame(width: 44, height: 44)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(LioShowCardI18n.text(language, en: "Edit", zh: "编辑", fr: "Modifier", ja: "編集", ru: "Изменить", es: "Editar", ko: "편집", de: "Bearbeiten"))
            .accessibilityIdentifier(editID)
            Button(action: onDelete) {
                Image(systemName: "trash")
                    .font(.body)
                    .foregroundStyle(LioTheme.vermilion)
                    .frame(width: 44, height: 44)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(LioShowCardI18n.text(language, en: "Delete", zh: "删除", fr: "Supprimer", ja: "削除", ru: "Удалить", es: "Eliminar", ko: "삭제", de: "Löschen"))
            .accessibilityIdentifier(deleteID)
        }
    }

    private var clearAllButton: some View {
        Button(role: .destructive) {
            let scope = currentScope
            guard canCommit(openedScope: scope) else { return }
            clearAllScope = scope
        } label: {
            Text(LioShowCardI18n.text(language, en: "Clear all saved cards", zh: "清空全部已保存的卡片", fr: "Effacer toutes les cartes enregistrées", ja: "保存済みのカードをすべて削除", ru: "Очистить все сохранённые карточки", es: "Borrar todas las tarjetas guardadas", ko: "저장된 카드 모두 지우기", de: "Alle gespeicherten Karten löschen"))
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.vermilion)
                .frame(maxWidth: .infinity, minHeight: 44)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("lio.my-cards.clear-all")
    }

    private func sectionContainer<Content: View>(title: String, symbol: String,
                                                 @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Label(title, systemImage: symbol)
                .font(.headline)
                .foregroundStyle(LioGlassPalette.selected)
                .padding(.horizontal, 4)
                .accessibilityAddTraits(.isHeader)
            content()
        }
    }
}

// MARK: - Phrase editor

private struct LioMyPhraseCardEditor: View {
    let language: LioLanguage
    let existing: LioMyPhraseCard?
    let onSave: (LioMyPhraseCard) -> Bool
    let onDelete: (UUID) -> Bool

    @State private var titleEN: String
    @State private var titleZH: String
    @State private var chinese: String
    @State private var english: String
    @State private var saveError = false
    @State private var confirmingDelete = false
    @Environment(\.dismiss) private var dismiss

    init(language: LioLanguage, existing: LioMyPhraseCard?,
         onSave: @escaping (LioMyPhraseCard) -> Bool, onDelete: @escaping (UUID) -> Bool) {
        self.language = language
        self.existing = existing
        self.onSave = onSave
        self.onDelete = onDelete
        _titleEN = State(initialValue: existing?.titleEN ?? "")
        _titleZH = State(initialValue: existing?.titleZH ?? "")
        _chinese = State(initialValue: existing?.chinese ?? "")
        _english = State(initialValue: existing?.english ?? "")
    }

    private var candidate: LioMyPhraseCard? {
        LioMyPhraseCard(id: existing?.id ?? UUID(), titleEN: titleEN, titleZH: titleZH,
                        chinese: chinese, english: english, updatedAt: .now)
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField(LioShowCardI18n.text(language, en: "Chinese text (required)", zh: "中文大字（必填）", fr: "Texte chinois (obligatoire)", ja: "中国語テキスト（必須）", ru: "Текст на китайском (обязательно)", es: "Texto en chino (obligatorio)", ko: "중국어 문구(필수)", de: "Chinesischer Text (erforderlich)"), text: $chinese, axis: .vertical)
                        .lineLimit(2...5)
                        .accessibilityIdentifier("lio.my-cards.phrase.editor.zh")
                    TextField(LioShowCardI18n.text(language, en: "English meaning (optional)", zh: "英文释义（选填）", fr: "Sens en anglais (facultatif)", ja: "英語の意味（任意）", ru: "Значение на английском (необязательно)", es: "Significado en inglés (opcional)", ko: "영어 뜻(선택)", de: "Englische Bedeutung (optional)"), text: $english, axis: .vertical)
                        .lineLimit(2...4)
                        .accessibilityIdentifier("lio.my-cards.phrase.editor.en")
                } header: {
                    Text(LioShowCardI18n.text(language, en: "Card text", zh: "卡片正文", fr: "Texte de la carte", ja: "カード本文", ru: "Текст карточки", es: "Texto de la tarjeta", ko: "카드 내용", de: "Kartentext"))
                }
                .lioRow()

                Section {
                    TextField(LioShowCardI18n.text(language, en: "Title in English (optional)", zh: "英文标题（选填）", fr: "Titre en anglais (facultatif)", ja: "英語タイトル（任意）", ru: "Название на английском (необязательно)", es: "Título en inglés (opcional)", ko: "영어 제목(선택)", de: "Titel auf Englisch (optional)"), text: $titleEN)
                        .accessibilityIdentifier("lio.my-cards.phrase.editor.title-en")
                    TextField(LioShowCardI18n.text(language, en: "Title in Chinese (optional)", zh: "中文标题（选填）", fr: "Titre en chinois (facultatif)", ja: "中国語タイトル（任意）", ru: "Название на китайском (необязательно)", es: "Título en chino (opcional)", ko: "중국어 제목(선택)", de: "Titel auf Chinesisch (optional)"), text: $titleZH)
                        .accessibilityIdentifier("lio.my-cards.phrase.editor.title-zh")
                } header: {
                    Text(LioShowCardI18n.text(language, en: "Title", zh: "标题", fr: "Titre", ja: "タイトル", ru: "Название", es: "Título", ko: "제목", de: "Titel"))
                } footer: {
                    Text(LioShowCardI18n.text(
                        language,
                        en: "Stored on this device only. Only the phrase text is shown full screen.",
                        zh: "仅存本机，全屏出示时只显示短句正文。",
                        fr: "Stocké uniquement sur cet appareil. Seul le texte de la phrase s'affiche en plein écran.",
                        ja: "この端末のみに保存され、全画面表示ではフレーズ本文のみが表示されます。",
                        ru: "Хранится только на этом устройстве. На весь экран выводится только текст фразы.",
                        es: "Guardado solo en este dispositivo. A pantalla completa solo se muestra el texto de la frase.",
                        ko: "이 기기에만 저장되며 전체 화면에서는 문구 내용만 표시돼요.",
                        de: "Nur auf diesem Gerät gespeichert. Im Vollbild wird nur der Satz angezeigt."
                    ))
                }
                .lioRow()

                if let preview = candidate {
                    Section {
                        LioShowCardFace(content: preview.showCardContent, compact: true,
                                        identifierPrefix: "lio.my-cards.phrase.preview")
                    } header: {
                        Text(LioShowCardI18n.text(language, en: "Preview", zh: "预览", fr: "Aperçu", ja: "プレビュー", ru: "Предпросмотр", es: "Vista previa", ko: "미리보기", de: "Vorschau"))
                    }
                    .lioRow()
                }

                if saveError {
                    Section {
                        Text(LioShowCardI18n.text(
                            language,
                            en: "Couldn't save this card right now. Please try again.",
                            zh: "暂时无法保存这张卡片，请再试一次。",
                            fr: "Impossible d'enregistrer cette carte pour le moment. Veuillez réessayer.",
                            ja: "現在このカードを保存できませんでした。もう一度お試しください。",
                            ru: "Не удалось сохранить эту карточку сейчас. Попробуйте ещё раз.",
                            es: "No se pudo guardar esta tarjeta ahora mismo. Inténtalo de nuevo.",
                            ko: "지금 이 카드를 저장할 수 없어요. 다시 시도해 주세요.",
                            de: "Diese Karte konnte gerade nicht gespeichert werden. Bitte versuche es erneut."
                        ))
                            .foregroundStyle(LioTheme.vermilion)
                    }
                    .lioRow()
                }

                if existing != nil {
                    Section {
                        Button(role: .destructive) {
                            confirmingDelete = true
                        } label: {
                            Text(LioShowCardI18n.text(language, en: "Delete card", zh: "删除卡片", fr: "Supprimer la carte", ja: "カードを削除", ru: "Удалить карточку", es: "Eliminar tarjeta", ko: "카드 삭제", de: "Karte löschen"))
                                .frame(maxWidth: .infinity, minHeight: 44)
                        }
                        .accessibilityIdentifier("lio.my-cards.phrase.editor.delete")
                    }
                    .lioRow()
                }
            }
            .lioPage()
            .navigationTitle(existing == nil
                             ? LioShowCardI18n.text(language, en: "New phrase card", zh: "新建短句卡", fr: "Nouvelle carte de phrase", ja: "新しいフレーズカード", ru: "Новая карточка фразы", es: "Nueva tarjeta de frase", ko: "새 표현 카드", de: "Neue Satzkarte")
                             : LioShowCardI18n.text(language, en: "Edit phrase card", zh: "编辑短句卡", fr: "Modifier la carte de phrase", ja: "フレーズカードを編集", ru: "Изменить карточку фразы", es: "Editar tarjeta de frase", ko: "표현 카드 편집", de: "Satzkarte bearbeiten"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(LioShowCardI18n.text(language, en: "Cancel", zh: "取消", fr: "Annuler", ja: "キャンセル", ru: "Отмена", es: "Cancelar", ko: "취소", de: "Abbrechen")) { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(LioShowCardI18n.text(language, en: "Save", zh: "保存", fr: "Enregistrer", ja: "保存", ru: "Сохранить", es: "Guardar", ko: "저장", de: "Speichern")) {
                        guard let card = candidate else { return }
                        if onSave(card) { dismiss() } else { saveError = true }
                    }
                    .disabled(candidate == nil)
                    .accessibilityIdentifier("lio.my-cards.phrase.editor.save")
                }
            }
            .alert(LioShowCardI18n.text(language, en: "Delete this card?", zh: "删除这张卡片？", fr: "Supprimer cette carte ?", ja: "このカードを削除しますか？", ru: "Удалить эту карточку?", es: "¿Eliminar esta tarjeta?", ko: "이 카드를 삭제할까요?", de: "Diese Karte löschen?"), isPresented: $confirmingDelete) {
                Button(LioShowCardI18n.text(language, en: "Delete", zh: "删除", fr: "Supprimer", ja: "削除", ru: "Удалить", es: "Eliminar", ko: "삭제", de: "Löschen"), role: .destructive) {
                    if let existing, onDelete(existing.id) { dismiss() } else { saveError = true }
                }
                Button(LioShowCardI18n.text(language, en: "Cancel", zh: "取消", fr: "Annuler", ja: "キャンセル", ru: "Отмена", es: "Cancelar", ko: "취소", de: "Abbrechen"), role: .cancel) {}
            }
        }
        .tint(LioTheme.vermilion)
    }
}

// MARK: - Allergy & food limits editor

private struct LioMyAllergyCardEditor: View {
    let language: LioLanguage
    let existing: LioMyAllergyCard?
    let onSave: (LioMyAllergyCard) -> Bool
    let onDelete: (UUID) -> Bool

    @State private var label: String
    @State private var allergens: Set<LioFoodAllergen>
    @State private var avoidances: Set<LioMyCardFoodAvoidance>
    @State private var confirmed = false
    @State private var saveError = false
    @State private var confirmingDelete = false
    @Environment(\.dismiss) private var dismiss

    init(language: LioLanguage, existing: LioMyAllergyCard?,
         onSave: @escaping (LioMyAllergyCard) -> Bool, onDelete: @escaping (UUID) -> Bool) {
        self.language = language
        self.existing = existing
        self.onSave = onSave
        self.onDelete = onDelete
        _label = State(initialValue: existing?.label ?? "")
        _allergens = State(initialValue: Set(existing?.allergens ?? []))
        _avoidances = State(initialValue: Set(existing?.avoidances ?? []))
    }

    private var hasSelection: Bool { !allergens.isEmpty || !avoidances.isEmpty }

    private var candidate: LioMyAllergyCard? {
        LioMyAllergyCard(id: existing?.id ?? UUID(), label: label, allergens: allergens, avoidances: avoidances,
                         confirmedByTraveller: confirmed, updatedAt: .now)
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField(LioShowCardI18n.text(language, en: "Label (optional)", zh: "卡片名称（选填）", fr: "Nom (facultatif)", ja: "カード名（任意）", ru: "Название (необязательно)", es: "Etiqueta (opcional)", ko: "카드 이름(선택)", de: "Bezeichnung (optional)"), text: $label)
                        .accessibilityIdentifier("lio.my-cards.allergy.editor.label")
                } header: {
                    Text(LioShowCardI18n.text(language, en: "Card label", zh: "名称", fr: "Nom de la carte", ja: "カード名", ru: "Название карточки", es: "Nombre de la tarjeta", ko: "카드 이름", de: "Kartenname"))
                }
                .lioRow()

                Section {
                    ForEach(LioFoodAllergen.allCases) { allergen in
                        toggleRow(
                            title: allergen.title(language),
                            selected: allergens.contains(allergen),
                            identifier: "lio.my-cards.allergy.option.\(allergen.rawValue)"
                        ) {
                            if allergens.contains(allergen) { allergens.remove(allergen) }
                            else { allergens.insert(allergen) }
                            confirmed = false
                        }
                    }
                } header: {
                    Text(LioShowCardI18n.text(language, en: "Food allergens", zh: "食物过敏", fr: "Allergènes alimentaires", ja: "食物アレルゲン", ru: "Пищевые аллергены", es: "Alérgenos alimentarios", ko: "식품 알레르기", de: "Lebensmittelallergene"))
                } footer: {
                    Text(LioAllergyOfferCopy.outsideTheList(language))
                }
                .lioRow()

                Section {
                    ForEach(LioMyCardFoodAvoidance.allCases) { item in
                        toggleRow(
                            title: item.title(language),
                            selected: avoidances.contains(item),
                            identifier: "lio.my-cards.avoidance.option.\(item.rawValue)"
                        ) {
                            if avoidances.contains(item) { avoidances.remove(item) }
                            else { avoidances.insert(item) }
                            confirmed = false
                        }
                    }
                } header: {
                    Text(LioShowCardI18n.text(language, en: "Food limits", zh: "饮食忌口", fr: "Restrictions alimentaires", ja: "食事制限", ru: "Пищевые ограничения", es: "Restricciones alimentarias", ko: "식단 제한", de: "Essenseinschränkungen"))
                }
                .lioRow()

                Section {
                    Toggle(LioShowCardI18n.text(language, en: "I have checked these items myself", zh: "我已本人核对上述条目", fr: "J'ai vérifié ces éléments moi-même", ja: "上記の項目を自分で確認しました", ru: "Я проверил эти пункты самостоятельно", es: "He revisado estos elementos personalmente", ko: "위 항목을 직접 확인했어요", de: "Ich habe diese Angaben selbst geprüft"), isOn: $confirmed)
                        .tint(LioTheme.vermilion)
                        .disabled(!hasSelection)
                        .accessibilityIdentifier("lio.my-cards.allergy.editor.confirm-toggle")
                } footer: {
                    Text(LioMyAllergyCard.safetyNote(language))
                }
                .lioRow()

                if saveError {
                    Section {
                        Text(LioShowCardI18n.text(
                            language,
                            en: "Couldn't save this card right now. Please try again.",
                            zh: "暂时无法保存这张卡片，请再试一次。",
                            fr: "Impossible d'enregistrer cette carte pour le moment. Veuillez réessayer.",
                            ja: "現在このカードを保存できませんでした。もう一度お試しください。",
                            ru: "Не удалось сохранить эту карточку сейчас. Попробуйте ещё раз.",
                            es: "No se pudo guardar esta tarjeta ahora mismo. Inténtalo de nuevo.",
                            ko: "지금 이 카드를 저장할 수 없어요. 다시 시도해 주세요.",
                            de: "Diese Karte konnte gerade nicht gespeichert werden. Bitte versuche es erneut."
                        ))
                            .foregroundStyle(LioTheme.vermilion)
                    }
                    .lioRow()
                }

                if existing != nil {
                    Section {
                        Button(role: .destructive) {
                            confirmingDelete = true
                        } label: {
                            Text(LioShowCardI18n.text(language, en: "Delete card", zh: "删除卡片", fr: "Supprimer la carte", ja: "カードを削除", ru: "Удалить карточку", es: "Eliminar tarjeta", ko: "카드 삭제", de: "Karte löschen"))
                                .frame(maxWidth: .infinity, minHeight: 44)
                        }
                        .accessibilityIdentifier("lio.my-cards.allergy.editor.delete")
                    }
                    .lioRow()
                }
            }
            .lioPage()
            .navigationTitle(existing == nil
                             ? LioShowCardI18n.text(language, en: "New allergy card", zh: "新建过敏/忌口卡", fr: "Nouvelle carte d'allergies", ja: "新しいアレルギーカード", ru: "Новая карточка аллергии", es: "Nueva tarjeta de alergias", ko: "새 알레르기/식단 카드", de: "Neue Allergiekarte")
                             : LioShowCardI18n.text(language, en: "Edit allergy card", zh: "编辑过敏/忌口卡", fr: "Modifier la carte d'allergies", ja: "アレルギーカードを編集", ru: "Изменить карточку аллергии", es: "Editar tarjeta de alergias", ko: "알레르기/식단 카드 편집", de: "Allergiekarte bearbeiten"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(LioShowCardI18n.text(language, en: "Cancel", zh: "取消", fr: "Annuler", ja: "キャンセル", ru: "Отмена", es: "Cancelar", ko: "취소", de: "Abbrechen")) { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(LioShowCardI18n.text(language, en: "Save", zh: "保存", fr: "Enregistrer", ja: "保存", ru: "Сохранить", es: "Guardar", ko: "저장", de: "Speichern")) {
                        guard let card = candidate else { return }
                        if onSave(card) { dismiss() } else { saveError = true }
                    }
                    .disabled(candidate == nil)
                    .accessibilityIdentifier("lio.my-cards.allergy.editor.save")
                }
            }
            .alert(LioShowCardI18n.text(language, en: "Delete this card?", zh: "删除这张卡片？", fr: "Supprimer cette carte ?", ja: "このカードを削除しますか？", ru: "Удалить эту карточку?", es: "¿Eliminar esta tarjeta?", ko: "이 카드를 삭제할까요?", de: "Diese Karte löschen?"), isPresented: $confirmingDelete) {
                Button(LioShowCardI18n.text(language, en: "Delete", zh: "删除", fr: "Supprimer", ja: "削除", ru: "Удалить", es: "Eliminar", ko: "삭제", de: "Löschen"), role: .destructive) {
                    if let existing, onDelete(existing.id) { dismiss() } else { saveError = true }
                }
                Button(LioShowCardI18n.text(language, en: "Cancel", zh: "取消", fr: "Annuler", ja: "キャンセル", ru: "Отмена", es: "Cancelar", ko: "취소", de: "Abbrechen"), role: .cancel) {}
            }
        }
        .tint(LioTheme.vermilion)
    }

    private func toggleRow(title: String, selected: Bool, identifier: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: LioTheme.Spacing.xs) {
                Text(title)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: LioTheme.Spacing.xs)
                Image(systemName: selected ? "checkmark.circle.fill" : "circle")
                    .foregroundStyle(selected ? LioTheme.porcelain : LioTheme.inkSecondary)
                    .accessibilityHidden(true)
            }
            .frame(minHeight: 44)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(selected ? [.isButton, .isSelected] : .isButton)
        .accessibilityIdentifier(identifier)
    }
}
#endif
