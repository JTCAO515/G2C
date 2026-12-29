#if os(iOS)
import CJRunClient
import SwiftUI
import UIKit

/// The full-screen card a traveller turns towards someone (#1572): Chinese large, English small, screen kept awake.
/// It is the app's only "show it to someone" screen (#1742): driver signs, show cards, phrases, help cards, the
/// ordering card and Nearby's address all present it. Accessibility identifiers are `<prefix>.request`, `<prefix>.name`,
/// `<prefix>.address`, `<prefix>.english`, `<prefix>.note` and `<prefix>.done`, matching the driver sign's.
/// An optional accessory (for example the ordering card's note checklist) sits under the card.
struct LioShowCardSheet<Accessory: View>: View {
    let language: LioLanguage
    let content: LioShowCardContent
    var title: String?
    var identifierPrefix = "lio.show-card.sheet"
    @ViewBuilder var accessory: () -> Accessory
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var scenePhase
    @State private var priorIdleTimer: Bool?
    @State private var flipped = false

    private var redesignEnabled: Bool {
        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains("--lio-rd-show-card") { return true }
        #endif
        return LioRedesignFlags.current[.showCard]
    }

    init(language: LioLanguage, content: LioShowCardContent, title: String? = nil,
         identifierPrefix: String = "lio.show-card.sheet", @ViewBuilder accessory: @escaping () -> Accessory) {
        self.language = language
        self.content = content
        self.title = title
        self.identifierPrefix = identifierPrefix
        self.accessory = accessory
    }

    var body: some View {
        NavigationStack {
            if redesignEnabled {
                front(showButton: true)
                    .lioFlip(isFlipped: flipped) {
                        LioShowCardBrightFace(content: content, language: language, identifierPrefix: identifierPrefix) {
                            setFlipped(false)
                        }
                    }
                    .toolbar(flipped ? .hidden : .visible, for: .navigationBar)
                    .lioHidesTabBar()
                    .statusBarHidden(flipped)
                    .lioShowCardAutoBrightness(isPresented: flipped)
                    .onChange(of: scenePhase, initial: true) { _, phase in
                        if phase != .active { setFlipped(false) }
                    }
            } else {
                front(showButton: false)
                    .lioShowCardAutoBrightness(isPresented: true)
            }
        }
        .tint(LioTheme.vermilion)
        .onAppear {
            guard priorIdleTimer == nil else { return }
            priorIdleTimer = UIApplication.shared.isIdleTimerDisabled
            UIApplication.shared.isIdleTimerDisabled = true
        }
        .onDisappear {
            if let priorIdleTimer {
                UIApplication.shared.isIdleTimerDisabled = priorIdleTimer
                self.priorIdleTimer = nil
            }
        }
    }

    private func setFlipped(_ value: Bool) {
        flipped = value
    }

    @ViewBuilder private func front(showButton: Bool) -> some View {
        if showButton {
            frontCard.safeAreaInset(edge: .bottom, spacing: 0) {
                Button(LioShowCardI18n.text(language, en: "Show", zh: "亮给对方看", fr: "Montrer", ja: "見せる", ru: "Показать", es: "Mostrar", ko: "보여주기", de: "Zeigen")) { setFlipped(true) }
                    .buttonStyle(LioPrimaryButtonStyle())
                    .accessibilityIdentifier(identifierPrefix + ".flip")
                    .padding(LioTheme.Spacing.md)
                    .frame(maxWidth: .infinity)
                    .background(LioTheme.paper)
            }
        } else {
            frontCard
        }
    }

    private var frontCard: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.lg) {
                LioShowCardFace(content: content, identifierPrefix: identifierPrefix)
                    .textSelection(.enabled)
                accessory()
            }
            .padding(LioTheme.Spacing.lg)
        }
        .background(LioTheme.paper)
        .foregroundStyle(LioTheme.ink)
        .navigationTitle(title ?? LioShowCardI18n.text(language, en: "Show this card", zh: "出示给对方", fr: "Montrer cette carte", ja: "このカードを見せる", ru: "Показать эту карточку", es: "Mostrar esta tarjeta", ko: "이 카드 보여주기", de: "Diese Karte zeigen"))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                // Navigation-bar text does not follow Dynamic Type; this label does.
                let closeTitle = LioShowCardI18n.text(language, en: "Close", zh: "关闭", fr: "Fermer", ja: "閉じる", ru: "Закрыть", es: "Cerrar", ko: "닫기", de: "Schließen")
                Button { dismiss() } label: {
                    // R1 G2 (#2782): ink, not vermilion; closing is not the card's action.
                    RunReadableText(text: closeTitle, color: LioTheme.ink).fixedSize()
                        .frame(minHeight: 44)
                }
                .accessibilityLabel(closeTitle)
                .accessibilityIdentifier(identifierPrefix + ".done")
            }
        }
    }
}

extension LioShowCardSheet where Accessory == EmptyView {
    init(language: LioLanguage, content: LioShowCardContent, title: String? = nil,
         identifierPrefix: String = "lio.show-card.sheet") {
        self.init(language: language, content: content, title: title, identifierPrefix: identifierPrefix) { EmptyView() }
    }
}

/// The card's text, used full screen and as the smaller preview while filling in details.
struct LioShowCardFace: View {
    let content: LioShowCardContent
    var compact = false
    var identifierPrefix = "lio.show-card.sheet"

    var body: some View {
        VStack(alignment: .leading, spacing: compact ? 10 : 18) {
            if let lead = content.leadZH {
                Text(lead).font((compact ? Font.subheadline : .title3).weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier(identifierPrefix + ".request")
            }
            Text(content.mainZH)
                .font(compact ? LioTheme.display(.title2).weight(.bold) : LioTheme.display(.largeTitle).weight(.bold))
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier(identifierPrefix + ".name")
            // One text per block, so UI tests read `<prefix>.address` as a static text (the driver sign's address).
            if !content.detailsZH.isEmpty {
                Text(content.detailsZH.joined(separator: "\n"))
                    .font((compact ? Font.headline : .title2).weight(.semibold))
                    .lineSpacing(compact ? 4 : 8)
                    .accessibilityIdentifier(identifierPrefix + ".address")
            }
            if !content.travelerGloss.isEmpty {
                Text(content.travelerGloss.joined(separator: "\n"))
                    .font(compact ? .footnote : .body)
                    .lineSpacing(4)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .environment(\.locale, content.travelerGlossLanguage.locale)
                    .accessibilityIdentifier(identifierPrefix + ".english")
            }
            if let noteZH = content.noteZH {
                VStack(alignment: .leading, spacing: 4) {
                    Text(noteZH).font(.footnote.weight(.semibold))
                        .environment(\.locale, Locale(identifier: "zh-Hans"))
                    if let travelerNote = content.travelerNote {
                        Text(travelerNote).font(.footnote)
                            .environment(\.locale, content.travelerNoteLanguage.locale)
                    }
                }
                .foregroundStyle(LioTheme.inkSecondary)
                .padding(LioTheme.Spacing.sm)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                .accessibilityElement(children: .combine)
                .accessibilityIdentifier(identifierPrefix + ".note")
            }
        }
        .fixedSize(horizontal: false, vertical: true)
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// The Show Cards page (#1742): the cards with the traveller's details by scene (#1572), then common phrases and
/// help cards. Details typed here stay on this screen; the hotel and room come from the saved stay hotel (#1573).
struct LioShowCardsView: View {
    let language: LioLanguage
    let hotel: LioStayHotel?
    /// Remembers the booking name, allergies and similar on this device (JT, 2026-11-25); nil keeps nothing.
    let detailsStore: LioShowCardDetailsStore?
    /// The cards with the traveller's own details (#1572), shown only with Back to Hotel's switch on.
    let detailScenes: Bool
    /// The section a route asked for (#1765); the page scrolls to it once when it opens.
    let opensAt: LioShowCardSection?
    /// #2854: the offline view reads the saved details but never writes or clears them; changes stay on screen.
    let readOnly: Bool
    /// #2853: which kinds of travel info the traveller agreed to share (R-2a #2669). Read when the page opens, comes
    /// back from a card or returns to the foreground, never while a card is being edited (a row that vanished under
    /// an open editor would pop it). It must read in-memory state, not a file. Until that layer lands the default is
    /// `Consent.current`: off unless `G2CShowCardPinsEnabled` is on.
    let pinConsent: @MainActor () -> LioShowCardPins.Consent
    @State private var pins: [LioShowCardKind] = []
    /// False while an editor covers the list: the lifted rows do not change until the list is back.
    @State private var listVisible = false
    @State private var scrolledToSection = false
    @State private var input: LioShowCardInput
    @State private var loaded = false
    /// Saving starts only after a successful read, so a file that could not be read is never overwritten.
    @State private var canSave = false
    /// #2853: the details as last read or saved here; a save keeps only what changed since, onto the file as it is.
    @State private var baseline = LioShowCardDetails()
    @State private var confirmsClear = false
    @State private var notice: String?
    /// The first read failed, so `notice` says changes are not kept; a later successful read clears it.
    @State private var readFailed = false
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.lioTaxiEntry) private var taxiEntry

    init(language: LioLanguage, hotel: LioStayHotel?, detailsStore: LioShowCardDetailsStore? = nil,
         detailScenes: Bool = true, section: LioShowCardSection? = nil, readOnly: Bool = false,
         pinConsent: @escaping @MainActor () -> LioShowCardPins.Consent = { .current }) {
        self.language = language
        self.pinConsent = pinConsent
        self.readOnly = readOnly
        self.hotel = hotel
        self.detailsStore = detailsStore
        self.detailScenes = detailScenes
        self.opensAt = section
        var input = LioShowCardInput(hotel: hotel?.showCardHotel)
        input.roomNumber = hotel?.roomNumber
        _input = State(initialValue: input)
    }

    var body: some View {
        ScrollViewReader { proxy in
            page
                .task {
                    guard let opensAt, !scrolledToSection else { return }
                    scrolledToSection = true
                    // After the first layout, so the section exists to scroll to.
                    await Task.yield()
                    proxy.scrollTo(opensAt, anchor: .top)
                }
        }
    }

    private var page: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.lg) {
                Text(detailScenes
                     ? LioShowCardI18n.text(
                         language,
                         en: "Pick a card, add your details, then turn the screen towards the other person.",
                         zh: "选一张卡，填上你的信息，再把屏幕转给对方看。",
                         fr: "Choisissez une carte, ajoutez vos informations, puis tournez l'écran vers votre interlocuteur.",
                         ja: "カードを選び、情報を入力してから画面を相手に見せてください。",
                         ru: "Выберите карточку, добавьте данные и поверните экран к собеседнику.",
                         es: "Elige una tarjeta, añade tus datos y gira la pantalla hacia la otra persona.",
                         ko: "카드를 선택하고 정보를 입력한 뒤 화면을 상대방에게 보여주세요.",
                         de: "Wähle eine Karte, ergänze deine Angaben und zeige den Bildschirm deinem Gegenüber."
                     )
                     : LioShowCardI18n.text(
                         language,
                         en: "Pick a card, then turn the screen towards the other person.",
                         zh: "选一张卡，再把屏幕转给对方看。",
                         fr: "Choisissez une carte, puis tournez l'écran vers votre interlocuteur.",
                         ja: "カードを選び、画面を相手に見せてください。",
                         ru: "Выберите карточку и поверните экран к собеседнику.",
                         es: "Elige una tarjeta y gira la pantalla hacia la otra persona.",
                         ko: "카드를 선택한 뒤 화면을 상대방에게 보여주세요.",
                         de: "Wähle eine Karte und zeige den Bildschirm deinem Gegenüber."
                     ))
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
                if detailScenes, !pins.isEmpty {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        Label(LioShowCardI18n.text(language, en: "For this trip", zh: "这趟出行", fr: "Pour ce voyage", ja: "この旅行用", ru: "Для этой поездки", es: "Para este viaje", ko: "이번 여행용", de: "Für diese Reise"), systemImage: "pin")
                            .font(.headline)
                            .foregroundStyle(LioTheme.ink)
                            .accessibilityAddTraits(.isHeader)
                        VStack(spacing: 0) {
                            ForEach(Array(pins.enumerated()), id: \.element) { index, kind in
                                NavigationLink {
                                    LioShowCardEditor(language: language, kind: kind, input: $input, keepsDetails: canSave)
                                } label: {
                                    row(kind)
                                }
                                .buttonStyle(.plain)
                                .accessibilityIdentifier("lio.show-card.pinned." + kind.rawValue)
                                if index < pins.count - 1 {
                                    Divider().padding(.leading, LioTheme.Spacing.md)
                                }
                            }
                        }
                        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                    }
                }
                ForEach(detailScenes ? LioShowCardScene.allCases : []) { scene in
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        Label(scene.title(language), systemImage: scene.symbol)
                            .font(.headline)
                            .foregroundStyle(LioTheme.ink)
                            .accessibilityAddTraits(.isHeader)
                        VStack(spacing: 0) {
                            ForEach(Array(scene.cards.enumerated()), id: \.element) { index, kind in
                                NavigationLink {
                                    LioShowCardEditor(language: language, kind: kind, input: $input, keepsDetails: canSave)
                                } label: {
                                    row(kind)
                                }
                                .buttonStyle(.plain)
                                .accessibilityIdentifier(kind.identifier)
                                if index < scene.cards.count - 1 {
                                    Divider().padding(.leading, LioTheme.Spacing.md)
                                }
                            }
                        }
                        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                    }
                }
                section(LioShowCardI18n.text(language, en: "Common phrases", zh: "常用语", fr: "Phrases courantes", ja: "よく使うフレーズ", ru: "Полезные фразы", es: "Frases útiles", ko: "자주 쓰는 표현", de: "Häufige Sätze"), symbol: "text.bubble") {
                    ForEach(LioPhraseCategory.allCases) { category in
                        NavigationLink {
                            LioShowCardPhraseList(category: category, language: language)
                        } label: {
                            LioShowCardRow(title: category.title(in: language), symbol: category.icon)
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.phrases.category." + category.rawValue)
                        if category != LioPhraseCategory.allCases.last {
                            Divider().padding(.leading, LioTheme.Spacing.md)
                        }
                    }
                }
                section(LioShowCardI18n.text(language, en: "Business", zh: "商务", fr: "Affaires", ja: "ビジネス", ru: "Бизнес", es: "Negocios", ko: "비즈니스", de: "Geschäftlich"), symbol: "briefcase") {
                    NavigationLink {
                        LioMeetingCardView(language: language)
                    } label: {
                        LioShowCardRow(title: LioShowCardI18n.text(language, en: "Meeting card", zh: "会面卡", fr: "Carte de rendez-vous", ja: "面会カード", ru: "Карточка встречи", es: "Tarjeta de reunión", ko: "미팅 카드", de: "Terminkarte"),
                                       detail: LioShowCardI18n.text(language, en: "Who you are meeting, when and where", zh: "约见的人、时间和地点", fr: "Qui vous rencontrez, quand et où", ja: "相手・時間・場所", ru: "С кем встреча, когда и где", es: "Con quién te reúnes, cuándo y dónde", ko: "만날 사람, 시간, 장소", de: "Wen du triffst, wann und wo"))
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.business.meeting")
                    Divider().padding(.leading, LioTheme.Spacing.md)
                    if let taxiEntry {
                        NavigationLink {
                            LioTaxiView(language: language, service: taxiEntry.service, tripPlaces: taxiEntry.tripPlaces,
                                        recentStore: taxiEntry.recentStore, opensDestinationPicker: true)
                        } label: {
                            LioShowCardRow(title: LioShowCardI18n.text(language, en: "Show an address", zh: "出示地址", fr: "Montrer une adresse", ja: "住所を見せる", ru: "Показать адрес", es: "Mostrar una dirección", ko: "주소 보여주기", de: "Adresse zeigen"),
                                           detail: LioShowCardI18n.text(
                                               language,
                                               en: "Find it on the map, show the driver, call a taxi",
                                               zh: "搜地点，给司机看，一键打车",
                                               fr: "Chercher sur la carte, montrer au chauffeur, appeler un taxi",
                                               ja: "地図で探して運転手に見せ、タクシーを呼ぶ",
                                               ru: "Найти на карте, показать водителю, вызвать такси",
                                               es: "Buscar en el mapa, mostrar al conductor, pedir un taxi",
                                               ko: "지도에서 찾고 기사님께 보여주고 택시 호출",
                                               de: "Auf der Karte finden, Fahrer zeigen, Taxi rufen"
                                           ))
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.business.address")
                        Divider().padding(.leading, LioTheme.Spacing.md)
                    }
                    NavigationLink {
                        LioShowCardPhraseList(category: .business, language: language)
                    } label: {
                        LioShowCardRow(title: LioShowCardI18n.text(language, en: "Business phrases", zh: "商务常用语", fr: "Phrases d'affaires", ja: "ビジネス表現", ru: "Деловые фразы", es: "Frases de negocios", ko: "비즈니스 표현", de: "Geschäftssätze"),
                                       detail: LioShowCardI18n.text(
                                           language,
                                           en: "Quote, minimum order, lead time, samples, payment",
                                           zh: "报价、起订量、交期、样品、付款方式",
                                           fr: "Devis, quantité minimale, délai, échantillons, paiement",
                                           ja: "見積もり・最小発注数・納期・サンプル・支払い",
                                           ru: "Цена, мин. заказ, сроки, образцы, оплата",
                                           es: "Presupuesto, pedido mínimo, plazo, muestras, pago",
                                           ko: "견적, 최소 주문량, 납기, 샘플, 결제 조건",
                                           de: "Angebot, Mindestmenge, Lieferzeit, Muster, Zahlung"
                                       ))
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.business.phrases")
                    Divider().padding(.leading, LioTheme.Spacing.md)
                    NavigationLink {
                        LioSourcingProView(language: language)
                    } label: {
                        LioSourcingProEntryRow(language: language)
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.business.sourcing-pro")
                }
                .id(LioShowCardSection.business)
                section(LioShowCardI18n.text(language, en: "Asking for help", zh: "求助", fr: "Demander de l'aide", ja: "助けを求める", ru: "Просьба о помощи", es: "Pedir ayuda", ko: "도움 요청", de: "Um Hilfe bitten"), symbol: "hand.raised") {
                    NavigationLink {
                        LioShowCardHelpView(language: language)
                    } label: {
                        LioShowCardRow(title: LioShowCardI18n.text(language, en: "Show a Local", zh: "给当地人看", fr: "Montrer à un habitant", ja: "現地の人に見せる", ru: "Показать местным", es: "Mostrar a alguien local", ko: "현지인에게 보여주기", de: "Vor Ort zeigen"),
                                       detail: LioShowCardI18n.text(language, en: "Large Chinese cards for asking for help", zh: "大字中文求助卡", fr: "Grandes cartes en chinois pour demander de l'aide", ja: "大きな中国語の助けカード", ru: "Крупные карточки на китайском", es: "Tarjetas grandes en chino para pedir ayuda", ko: "도움 요청용 큰 중국어 카드", de: "Große chinesische Karten für Hilfe"))
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.show-card.help")
                }
                if detailScenes, detailsStore != nil, !readOnly {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        Text(LioShowCardI18n.text(
                            language,
                            en: "Your name, allergies and similar details are kept on this phone only.",
                            zh: "你填的姓名、过敏等信息只保存在这台手机上。",
                            fr: "Votre nom, vos allergies et autres détails restent uniquement sur ce téléphone.",
                            ja: "名前やアレルギーなどの情報はこの端末にのみ保存されます。",
                            ru: "Имя, аллергии и похожие данные хранятся только на этом телефоне.",
                            es: "Tu nombre, alergias y datos similares se guardan solo en este teléfono.",
                            ko: "이름, 알레르기 등의 정보는 이 휴대폰에만 저장돼요.",
                            de: "Dein Name, deine Allergien und ähnliche Angaben bleiben nur auf diesem Handy."
                        ))
                            .font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                        Button(role: .destructive) {
                            confirmsClear = true
                        } label: {
                            Text(LioShowCardI18n.text(language, en: "Clear what I've entered", zh: "清除我填过的信息", fr: "Effacer mes informations", ja: "入力内容を消去", ru: "Очистить введённые данные", es: "Borrar lo que escribí", ko: "입력한 정보 지우기", de: "Meine Eingaben löschen"))
                                .frame(minHeight: 44)
                                .contentShape(Rectangle())
                        }
                        .accessibilityIdentifier("lio.show-card.clear-details")
                    }
                }
                if let notice {
                    Text(notice).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                }
            }
            .padding(LioTheme.Spacing.md)
        }
        // R1 (#2676): the list sits on the same canvas as the Tools tab it opens from.
        .lioPageCanvas()
        .navigationTitle(LioShowCardI18n.text(language, en: "Show Cards", zh: "出示卡", fr: "Cartes à montrer", ja: "見せるカード", ru: "Карточки показа", es: "Tarjetas", ko: "보여주기 카드", de: "Zeigekarten"))
        .navigationBarTitleDisplayMode(.inline)
        .lioHidesTabBar()
        .task {
            guard !loaded else { return }
            loaded = true
            defer { refreshPins() }
            guard let detailsStore else { return }
            do {
                let saved = try detailsStore.load()
                saved.apply(to: &input)
                baseline = saved
                canSave = !readOnly
            } catch is CancellationError {
                return
            } catch {
                readFailed = true
                notice = LioShowCardI18n.text(
                    language,
                    en: "Your saved details could not be read, so changes here are not kept.",
                    zh: "读不到之前保存的信息，这次填写的内容不会保存。",
                    fr: "Impossible de lire vos informations enregistrées ; les modifications ne seront pas conservées.",
                    ja: "保存済みの情報を読み込めないため、今回の変更は保存されません。",
                    ru: "Не удалось прочитать сохранённые данные, поэтому изменения не сохранятся.",
                    es: "No se pudieron leer tus datos guardados, así que los cambios no se conservarán.",
                    ko: "저장된 정보를 열 수 없어 이번 변경 사항은 저장되지 않아요.",
                    de: "Deine gespeicherten Angaben konnten nicht geöffnet werden, daher werden Änderungen hier nicht gespeichert."
                )
            }
        }
        // #2853: the menu page may have ticked diets or allergies meanwhile; read the file again when the page comes
        // back (from a card, or from another tab) and when the app returns to the foreground.
        .onAppear { reread() }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active { reread() }
        }
        // #2853: after the read above, so the lifted cards follow what the page now holds.
        .onAppear {
            listVisible = true
            refreshPins()
        }
        .onDisappear { listVisible = false }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active { refreshPins() }
        }
        .onChange(of: LioShowCardDetails(input)) { _, details in persist(details) }
        .confirmationDialog(
            LioShowCardI18n.text(language, en: "Clear what you've entered?", zh: "清除你填过的信息？", fr: "Effacer vos informations ?", ja: "入力内容を消去しますか？", ru: "Очистить введённые данные?", es: "¿Borrar lo que escribiste?", ko: "입력한 정보를 지울까요?", de: "Deine Eingaben löschen?"),
            isPresented: $confirmsClear,
            titleVisibility: .visible
        ) {
            Button(LioShowCardI18n.text(language, en: "Clear", zh: "清除", fr: "Effacer", ja: "消去", ru: "Очистить", es: "Borrar", ko: "지우기", de: "Löschen"), role: .destructive) { clearDetails() }
        } message: {
            Text(LioShowCardI18n.text(
                language,
                en: "Your name, allergies, usual medicine and similar details are removed from this phone. Your hotel stays.",
                zh: "姓名、过敏、常用药等信息会从这台手机上删除，酒店不受影响。",
                fr: "Votre nom, vos allergies, vos médicaments habituels et autres détails seront supprimés. Votre hôtel reste enregistré.",
                ja: "名前・アレルギー・普段の薬などの情報を削除します。ホテル情報は残ります。",
                ru: "Имя, аллергии, лекарства и похожие данные будут удалены с этого телефона. Отель останется.",
                es: "Tu nombre, alergias, medicamentos habituales y datos similares se eliminarán. Tu hotel se conservará.",
                ko: "이름, 알레르기, 평소 약 등의 정보가 삭제돼요. 호텔 정보는 유지돼요.",
                de: "Dein Name, deine Allergien, übliche Medikamente und ähnliche Angaben werden von diesem Handy entfernt. Dein Hotel bleibt erhalten."
            ))
        }
    }

    private func refreshPins() {
        // From what is kept on this phone, not from ticks that could not be saved.
        pins = LioShowCardPins.shown(pins, listVisible: listVisible,
                                     details: detailScenes ? baseline : LioShowCardDetails(), consent: pinConsent())
    }

    /// Keeps what changed on this page, onto the file as it is now (#2853: the menu page writes here too).
    private func persist(_ details: LioShowCardDetails) {
        guard canSave, let detailsStore else { return }
        do {
            // Only what changed on this page replaces the file's values.
            let saved = try detailsStore.load()
            let merged = details.merged(onto: saved, since: baseline)
            // Nothing left to remember means no file, the same as after "Clear".
            if merged == LioShowCardDetails() {
                if saved != merged { try detailsStore.clear() }
            } else if merged != saved {
                try detailsStore.save(merged)
            }
            baseline = merged
            if merged != details { merged.apply(to: &input) }
        } catch is CancellationError {
            return
        } catch {
            notice = LioShowCardI18n.text(
                language,
                en: "Your details could not be kept on this phone.",
                zh: "你填的信息没能保存在这台手机上。",
                fr: "Impossible d'enregistrer vos informations sur ce téléphone.",
                ja: "入力内容をこの端末に保存できませんでした。",
                ru: "Не удалось сохранить данные на этом телефоне.",
                es: "No se pudieron guardar tus datos en este teléfono.",
                ko: "입력한 정보를 이 휴대폰에 저장하지 못했어요.",
                de: "Deine Angaben konnten nicht auf diesem Handy gespeichert werden."
            )
        }
    }

    /// #2853: shows what the menu page kept meanwhile. Anything changed here and not yet in the file stays; a first
    /// read that failed and now succeeds starts saving, so the "not kept" notice goes. The read-only offline view
    /// (#2854) shows what it read when it opened and does not read again.
    private func reread() {
        guard loaded, !readOnly, let detailsStore else { return }
        guard let saved = try? detailsStore.load() else { return }
        // After this read and any save it makes, whichever of the two `onAppear`s ran first.
        defer { refreshPins() }
        let current = LioShowCardDetails(input)
        let next = current.merged(onto: saved, since: baseline)
        baseline = saved
        if !canSave {
            canSave = true
            if readFailed { readFailed = false; notice = nil }
        }
        if next != current { next.apply(to: &input) }
        if next != saved { persist(next) }
    }

    private func section<Rows: View>(_ title: String, symbol: String, @ViewBuilder rows: () -> Rows) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Label(title, systemImage: symbol)
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
                .accessibilityAddTraits(.isHeader)
            VStack(spacing: 0) { rows() }
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        }
    }

    private func clearDetails() {
        LioShowCardDetails().apply(to: &input)
        baseline = LioShowCardDetails()
        refreshPins()  // what the traveller just cleared is not lifted any more
        guard let detailsStore else { return }
        do {
            try detailsStore.clear()
            notice = LioShowCardI18n.text(language, en: "Cleared.", zh: "已清除。", fr: "Effacé.", ja: "消去しました。", ru: "Очищено.", es: "Borrado.", ko: "지웠어요.", de: "Gelöscht.")
        } catch is CancellationError {
            return
        } catch {
            notice = LioShowCardI18n.text(language, en: "Could not clear right now. Try again.", zh: "暂时没能清除，请再试一次。", fr: "Impossible d'effacer pour le moment. Réessayez.", ja: "今は消去できませんでした。もう一度お試しください。", ru: "Не удалось очистить сейчас. Попробуйте ещё раз.", es: "No se pudo borrar ahora. Inténtalo de nuevo.", ko: "지금 지울 수 없어요. 다시 시도해 주세요.", de: "Konnte gerade nicht gelöscht werden. Versuche es erneut.")
        }
    }

    private func row(_ kind: LioShowCardKind) -> some View {
        HStack(spacing: LioTheme.Spacing.sm) {
            VStack(alignment: .leading, spacing: 2) {
                Text(kind.title(language)).foregroundStyle(LioTheme.ink)
                Text(kind.canShow(input) ? kind.content(input).mainZH : LioAllergyOfferCopy.pickOne(language))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .lineLimit(1)
            }
            Spacer(minLength: 0)
            Image(systemName: "chevron.right")
                .font(.footnote.weight(.semibold))
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityHidden(true)
        }
        .padding(.horizontal, LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, minHeight: 56, alignment: .leading)
        .contentShape(Rectangle())
    }
}

/// One card: its details, a live preview, and the button that shows it full screen.
struct LioShowCardEditor: View {
    let language: LioLanguage
    let kind: LioShowCardKind
    @Binding var input: LioShowCardInput
    /// #2853: whether details are kept on this page; the halal and vegetarian switch only appears when they are
    /// (not in #2854's read-only offline view, nor when the saved details could not be read).
    var keepsDetails = true
    @Environment(\.lioMedicalCard) private var medicalCard
    @State private var showing = false
    @State private var showsMedicalCard = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                if kind.canShow(input) {
                    LioShowCardFace(content: kind.content(input, language: language), compact: true, identifierPrefix: "lio.show-card.preview")
                        .padding(LioTheme.Spacing.md)
                        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                } else {
                    // Only for the traveller, never on a card: an allergy card needs at least one choice.
                    Text(LioAllergyOfferCopy.pickOne(language)).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                        .padding(LioTheme.Spacing.md)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                        .accessibilityIdentifier("lio.show-card.pick-one")
                }
                Button {
                    showing = true
                } label: {
                    Label(LioShowCardI18n.text(language, en: "Show full screen", zh: "全屏出示", fr: "Afficher en plein écran", ja: "全画面で表示", ru: "Показать на весь экран", es: "Mostrar en pantalla completa", ko: "전체 화면으로 보기", de: "Im Vollbild zeigen"), systemImage: "arrow.up.left.and.arrow.down.right")
                }
                .buttonStyle(LioPrimaryButtonStyle())
                .disabled(!kind.canShow(input))
                .accessibilityIdentifier("lio.show-card.show")
                ForEach(kind.fields, id: \.self) { field in
                    fieldView(field)
                }
                if kind.scene == .pharmacy, let medicalCard, medicalCard.isCurrent() {
                    Button {
                        showsMedicalCard = true
                    } label: {
                        Label(LioShowCardI18n.text(language, en: "Show my medical card", zh: "出示我的医疗卡", fr: "Montrer ma carte médicale", ja: "医療カードを見せる", ru: "Показать медицинскую карту", es: "Mostrar mi tarjeta médica", ko: "의료 카드 보여주기", de: "Meine medizinische Karte zeigen"), systemImage: "cross.case")
                            .frame(minHeight: 44)
                    }
                    .accessibilityIdentifier("lio.show-card.medical-card")
                }
            }
            .padding(LioTheme.Spacing.md)
        }
        .lioPageCanvas()
        .foregroundStyle(LioTheme.ink)
        .navigationTitle(kind.title(language))
        .navigationBarTitleDisplayMode(.inline)
        .lioHidesTabBar()
        .fullScreenCover(isPresented: $showing) {
            if kind.canShow(input) {
                LioShowCardSheet(language: language, content: kind.content(input, language: language), title: kind.title(language))
            }
        }
        .fullScreenCover(isPresented: $showsMedicalCard) {
            if let medicalCard {
                NavigationStack {
                    LioMedicalCardView(language: language, storage: medicalCard, opensDisplay: true)
                }
            }
        }
    }

    @ViewBuilder private func fieldView(_ field: LioShowCardField) -> some View {
        switch field {
        case .bookingName:
            text(LioShowCardI18n.text(language, en: "Name on the booking (as in your passport)", zh: "预订姓名（与护照一致）", fr: "Nom sur la réservation (comme sur le passeport)", ja: "予約名（パスポート表記）", ru: "Имя в брони (как в паспорте)", es: "Nombre de la reserva (como en el pasaporte)", ko: "예약자 이름(여권과 동일)", de: "Name der Buchung (wie im Reisepass)"), $input.bookingName)
        case .nights:
            let nText = LioLocalizedFormat.integer(input.nights, language: language)
            Stepper(value: $input.nights, in: 1...30) {
                Text(LioShowCardI18n.text(language, en: "Extra nights: \(input.nights)", zh: "续住：\(input.nights) 晚", fr: "Nuits supplémentaires : \(nText)", ja: "延泊：\(nText) 泊", ru: "Доп. ночи: \(nText)", es: "Noches extra: \(nText)", ko: "연박: \(nText)박", de: "Zusätzliche Nächte: \(nText)"))
            }
            .frame(minHeight: 44)
        case .roomNumber:
            text(LioShowCardI18n.text(language, en: "Room number", zh: "房间号", fr: "Numéro de chambre", ja: "部屋番号", ru: "Номер комнаты", es: "Número de habitación", ko: "객실 번호", de: "Zimmernummer"), $input.roomNumber, keyboard: .numbersAndPunctuation)
        case .pickUpTime:
            text(LioShowCardI18n.text(language, en: "Back to collect at (e.g. 18:00)", zh: "回来取的时间（如 18:00）", fr: "Heure de retrait (ex. 18:00)", ja: "受け取り時刻（例：18:00）", ru: "Время возврата (напр. 18:00)", es: "Hora de recogida (ej. 18:00)", ko: "찾으러 올 시간(예: 18:00)", de: "Abholzeit (z. B. 18:00)"), $input.pickUpTime,
                 keyboard: .numbersAndPunctuation)
        case .destination:
            text(LioShowCardI18n.text(language, en: "Destination (Chinese name works best)", zh: "目的地（最好写中文名）", fr: "Destination (le nom chinois est préférable)", ja: "目的地（中国語名がおすすめ）", ru: "Пункт назначения (лучше на китайском)", es: "Destino (mejor en chino)", ko: "목적지(중국어 이름 권장)", de: "Ziel (am besten auf Chinesisch)"), $input.destinationZH)
        case .symptoms:
            multiSelect(LioShowCardI18n.text(language, en: "Symptoms", zh: "症状", fr: "Symptômes", ja: "症状", ru: "Симптомы", es: "Síntomas", ko: "증상", de: "Symptome"), LioSymptom.allCases, $input.symptoms) {
                $0.title(language)
            }
        case .conditions:
            multiSelect(LioShowCardI18n.text(language, en: "Also tell them", zh: "其他情况（选填）", fr: "À préciser aussi", ja: "あわせて伝えること", ru: "Также сообщить", es: "También indicar", ko: "추가로 알릴 사항", de: "Zusätzlich angeben"), LioPharmacyCondition.allCases, $input.conditions) {
                $0.title(language)
            }
            if input.conditions.contains(.forChild) {
                text(LioShowCardI18n.text(language, en: "Child's age in years", zh: "孩子几岁", fr: "Âge de l'enfant", ja: "子どもの年齢", ru: "Возраст ребёнка", es: "Edad del niño", ko: "어린이 나이", de: "Alter des Kindes (Jahre)"), $input.childAge, keyboard: .numberPad)
            }
        case .symptomDays:
            picker(LioShowCardI18n.text(language, en: "How long", zh: "持续多久", fr: "Depuis combien de temps", ja: "期間", ru: "Как долго", es: "Desde cuándo", ko: "지속 기간", de: "Wie lange"), LioSymptomDays.allCases, optional: $input.symptomDays) {
                $0.title(language)
            }
        case .medicineName:
            text(LioShowCardI18n.text(language, en: "Medicine name or ingredient (copy it from the box)", zh: "药名或成分（照包装抄写）", fr: "Nom du médicament ou ingrédient (voir la boîte)", ja: "薬名または成分（箱の表記）", ru: "Название или состав (с упаковки)", es: "Nombre o ingrediente (según la caja)", ko: "약 이름 또는 성분(포장지 기준)", de: "Medikament oder Wirkstoff (von der Packung abschreiben)"),
                 $input.medicineName)
        case .drugAllergies:
            multiSelect(LioShowCardI18n.text(language, en: "Allergic to", zh: "过敏的药物", fr: "Allergique à", ja: "アレルギーのある薬", ru: "Аллергия на", es: "Alergia a", ko: "알레르기 약물", de: "Allergisch gegen"), LioDrugAllergen.allCases, $input.drugAllergies) {
                $0.title(language)
            }
        case .spice:
            Picker(LioShowCardI18n.text(language, en: "Spice", zh: "辣度", fr: "Piment", ja: "辛さ", ru: "Острота", es: "Picante", ko: "맵기", de: "Schärfe"), selection: $input.spice) {
                ForEach(LioSpiceLevel.allCases) { Text($0.title(language)).tag($0) }
            }
            .pickerStyle(.segmented)
        case .foodAllergies:
            multiSelect(LioShowCardI18n.text(language, en: "Allergic to", zh: "过敏的食物", fr: "Allergique à", ja: "アレルギー食材", ru: "Аллергия на", es: "Alergia a", ko: "알레르기 음식", de: "Allergisch gegen"), LioFoodAllergen.allCases, $input.foodAllergies) {
                $0.title(language)
            }
        case .rememberDiet:
            if let need = kind.dietaryNeed, keepsDetails {
                LioShowCardDietSwitch(language: language, need: need, input: $input)
            }
        case .wallet:
            picker(LioShowCardI18n.text(language, en: "I'm paying with", zh: "我用的是", fr: "Je paie avec", ja: "支払い方法", ru: "Способ оплаты", es: "Pago con", ko: "결제 수단", de: "Ich zahle mit"), LioPaymentWallet.allCases, optional: $input.wallet) {
                $0.title(language)
            }
        case .place:
            text(LioShowCardI18n.text(language, en: "Place (Chinese name works best)", zh: "地点（最好写中文名）", fr: "Lieu (le nom chinois est préférable)", ja: "場所（中国語名がおすすめ）", ru: "Место (лучше на китайском)", es: "Lugar (mejor en chino)", ko: "장소(중국어 이름 권장)", de: "Ort (am besten auf Chinesisch)"), $input.placeZH)
        case .nearest:
            picker(LioShowCardI18n.text(language, en: "Looking for", zh: "要找", fr: "Je cherche", ja: "探している場所", ru: "Ищу", es: "Busco", ko: "찾는 곳", de: "Ich suche"), LioNearestPlace.allCases, selection: $input.nearest) {
                $0.title(language)
            }
        case .hotel:
            if let hotel = input.hotel {
                Label(hotel.nameZH, systemImage: "bed.double").font(.subheadline)
            } else {
                Text(LioShowCardI18n.text(
                    language,
                    en: "Set your hotel in Back to Hotel to add its address here.",
                    zh: "在「回酒店」里设置酒店后，这里会带上酒店地址。",
                    fr: "Définissez votre hôtel dans Retour à l'hôtel pour afficher son adresse ici.",
                    ja: "「ホテルへ戻る」でホテルを設定するとここに住所が入ります。",
                    ru: "Укажите отель в разделе «Обратно в отель», чтобы добавить адрес.",
                    es: "Configura tu hotel en Volver al hotel para añadir su dirección aquí.",
                    ko: "「호텔로 돌아가기」에서 호텔을 설정하면 주소가 여기에 표시돼요.",
                    de: "Lege dein Hotel unter „Zurück zum Hotel“ fest, um die Adresse hier anzuzeigen."
                ))
                    .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
            }
        case .amount:
            text(LioShowCardI18n.text(language, en: "Amount", zh: "金额", fr: "Montant", ja: "金額", ru: "Сумма", es: "Cantidad", ko: "금액", de: "Betrag"), $input.amount, keyboard: .decimalPad)
        case .currency:
            picker(LioShowCardI18n.text(language, en: "Currency", zh: "币种", fr: "Devise", ja: "通貨", ru: "Валюта", es: "Moneda", ko: "통화", de: "Währung"), LioExchangeCurrency.allCases, selection: $input.currency) {
                $0.title(language)
            }
        case .atmLocation:
            text(LioShowCardI18n.text(language, en: "Where is the ATM", zh: "ATM 位置", fr: "Emplacement du distributeur", ja: "ATMの場所", ru: "Где банкомат", es: "Ubicación del cajero", ko: "ATM 위치", de: "Standort des Automaten"), $input.atmLocation)
        }
    }

    private func text(_ title: String, _ value: Binding<String?>, keyboard: UIKeyboardType = .default) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
            // R1 (#2676): a `surface` field with a `hairline` outline, like the cards around it; the label above
            // already names it, so no placeholder repeats it.
            TextField(title, text: Binding(get: { value.wrappedValue ?? "" }, set: { value.wrappedValue = $0 }),
                      prompt: Text(verbatim: ""))
                .keyboardType(keyboard)
                .textFieldStyle(.plain)
                .padding(.horizontal, LioTheme.Spacing.sm)
                .frame(minHeight: 44)
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
        }
    }

    private func multiSelect<Item: Identifiable & Hashable>(_ title: String, _ items: [Item], _ selection: Binding<Set<Item>>,
                                                             label: @escaping (Item) -> String) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(title).font(.subheadline).foregroundStyle(LioTheme.inkSecondary).padding(.bottom, 4)
            ForEach(items) { item in
                Button {
                    if selection.wrappedValue.contains(item) { selection.wrappedValue.remove(item) }
                    else { selection.wrappedValue.insert(item) }
                } label: {
                    HStack {
                        Text(label(item)).foregroundStyle(LioTheme.ink)
                        Spacer()
                        Image(systemName: selection.wrappedValue.contains(item) ? "checkmark.circle.fill" : "circle")
                            .foregroundStyle(selection.wrappedValue.contains(item) ? LioTheme.porcelain : LioTheme.inkSecondary)
                            .accessibilityHidden(true)
                    }
                    .frame(minHeight: 44)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(selection.wrappedValue.contains(item) ? [.isSelected] : [])
            }
        }
    }

    private func picker<Item: Identifiable & Hashable>(_ title: String, _ items: [Item], selection: Binding<Item>,
                                                       label: @escaping (Item) -> String) -> some View {
        HStack {
            Text(title).foregroundStyle(LioTheme.inkSecondary)
            Spacer()
            Picker(title, selection: selection) {
                ForEach(items) { Text(label($0)).tag($0) }
            }
        }
        .frame(minHeight: 44)
    }

    private func picker<Item: Identifiable & Hashable>(_ title: String, _ items: [Item], optional: Binding<Item?>,
                                                       label: @escaping (Item) -> String) -> some View {
        HStack {
            Text(title).foregroundStyle(LioTheme.inkSecondary)
            Spacer()
            Picker(title, selection: optional) {
                Text(LioShowCardI18n.text(language, en: "Not given", zh: "不填", fr: "Non précisé", ja: "指定なし", ru: "Не указано", es: "Sin especificar", ko: "선택 안 함", de: "Keine Angabe")).tag(Item?.none)
                ForEach(items) { Text(label($0)).tag(Optional($0)) }
            }
        }
        .frame(minHeight: 44)
    }
}

/// #2853: on the halal and vegetarian cards, keeps the diet with the show-card details so the menu ticks it too.
/// Wording JT approved 2026-12-10.
struct LioShowCardDietSwitch: View {
    let language: LioLanguage
    let need: LioDietaryNeed
    @Binding var input: LioShowCardInput

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Toggle(LioShowCardI18n.text(language, en: "Remember: tick it when I order from a menu", zh: "记住，点餐时自动勾选", fr: "Mémoriser et cocher lors de la commande", ja: "記憶して注文時に自動選択", ru: "Запомнить и отмечать при заказе", es: "Recordar y marcar al pedir", ko: "기억해 두고 주문 시 자동 체크", de: "Merken und beim Bestellen vorauswählen"),
                   isOn: Binding(get: { input.diet.contains(need) },
                                 set: { if $0 { input.diet.insert(need) } else { input.diet.remove(need) } }))
                .tint(LioTheme.vermilion)
                .frame(minHeight: 44)
                .accessibilityIdentifier("lio.show-card.remember-diet")
            Text(LioShowCardI18n.text(language, en: "Kept on this phone only. Never uploaded.", zh: "只存在这台手机上，不会上传。", fr: "Conservé uniquement sur ce téléphone. Jamais envoyé.", ja: "この端末にのみ保存され、送信されません。", ru: "Хранится только на этом телефоне. Не отправляется.", es: "Se guarda solo en este teléfono. Nunca se sube.", ko: "이 휴대폰에만 저장되며 업로드되지 않아요.", de: "Bleibt nur auf diesem Handy. Wird nie hochgeladen."))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
        }
    }
}
#endif
