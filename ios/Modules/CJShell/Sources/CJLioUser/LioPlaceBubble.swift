import Foundation

/// Words of the place bubble card (#1991). The first group is `codex-inbox/G4/ui-copy.json` (`place.more.button`); the
/// rest is not in that file yet, so its wording is a placeholder for the copy review (`isPlaceholder`). Swapping a
/// string changes only this file.
enum LioPlaceBubbleCopy: String, CaseIterable, Sendable {
    // In ui-copy.json.
    case more = "place.more.button"
    case saveFailed = "common.save_failed.message"

    // Placeholders: not in ui-copy.json.
    case placeKind = "place.mention.kind"
    case mentionHint = "place.mention.hint"
    case added = "place.bubble.added"
    case alreadyAdded = "place.bubble.already_added"
    case close = "place.bubble.close"

    var isPlaceholder: Bool {
        switch self {
        case .more, .saveFailed: false
        default: true
        }
    }

    func text(_ language: LioLanguage) -> String {
        switch self {
        case .more:
            LioTripLocaleCopy.pick(language, en: "See more", zh: "更多", fr: "Voir plus", ja: "もっと見る", ru: "Подробнее", es: "Ver más", ko: "더 보기", de: "Mehr anzeigen")
        case .saveFailed:
            LioTripLocaleCopy.pick(language, en: "Couldn’t save your changes.", zh: "未能保存。", fr: "Impossible d’enregistrer vos modifications.", ja: "変更を保存できませんでした。", ru: "Не удалось сохранить изменения.", es: "No se pudieron guardar los cambios.", ko: "변경 사항을 저장하지 못했습니다.", de: "Änderungen konnten nicht gespeichert werden.")
        case .placeKind:
            LioTripLocaleCopy.pick(language, en: "place", zh: "地点", fr: "lieu", ja: "場所", ru: "место", es: "lugar", ko: "장소", de: "Ort")
        case .mentionHint:
            LioTripLocaleCopy.pick(language, en: "Opens a card for this place", zh: "打开这个地点的卡片", fr: "Ouvre une fiche pour ce lieu", ja: "この場所のカードを開きます", ru: "Открывает карточку этого места", es: "Abre una tarjeta de este lugar", ko: "이 장소의 카드를 엽니다", de: "Öffnet eine Karte für diesen Ort")
        case .added:
            LioTripLocaleCopy.pick(language, en: "Saved to wishlist on this device", zh: "已加到本机的「想去」", fr: "Enregistré dans vos envies sur cet appareil", ja: "この端末の「行きたい」に保存しました", ru: "Сохранено в «Хочу посетить» на этом устройстве", es: "Guardado en «Quiero ir» en este dispositivo", ko: "이 기기의 ‘가고 싶은 곳’에 저장했습니다", de: "Auf diesem Gerät in der Wunschliste gespeichert")
        case .alreadyAdded:
            LioTripLocaleCopy.pick(language, en: "Already saved on this device", zh: "本机已保存过这个地点", fr: "Déjà enregistré sur cet appareil", ja: "この端末に保存済みです", ru: "Уже сохранено на этом устройстве", es: "Ya está guardado en este dispositivo", ko: "이 기기에 이미 저장되어 있습니다", de: "Bereits auf diesem Gerät gespeichert")
        case .close:
            LioTripLocaleCopy.pick(language, en: "Close", zh: "关闭", fr: "Fermer", ja: "閉じる", ru: "Закрыть", es: "Cerrar", ko: "닫기", de: "Schließen")
        }
    }

    /// What VoiceOver says for a place word: its name, then "place" (「故宫博物院，地点」).
    static func spoken(_ name: String, _ language: LioLanguage) -> String {
        let separator = LioTripLocaleCopy.pick(language, en: ", ", zh: "，", fr: ", ", ja: "、", ru: ", ", es: ", ", ko: ", ", de: ", ")
        return name + separator + LioPlaceBubbleCopy.placeKind.text(language)
    }
}

extension LioPlacePresentation {
    /// The one line about opening and booking on a bubble card: the booking and closing days when the library has
    /// them, else the first line of the opening hours; nil when it has neither.
    var bubbleHint: String? { statusLine ?? hours.first }
}

#if os(iOS)
import SwiftUI
import UIKit

/// The small card a tapped place word opens in place (#1991, 58.1 D-3): a small picture slot, the Chinese and English
/// names, one line about the place, an opening or booking hint, up to five buttons (add to trip, taxi, show the
/// driver, directions, booking: the place page's own, from `LioPlaceActions`) and "See more" for the place page. A
/// button appears only when it can work for that place; there are no greyed-out buttons. Identifiers are
/// `lio.place.bubble.name|name.other|intro|hint` and `lio.place.bubble.add|taxi|driver|navigate|book|more` (none on
/// the card itself: an identifier on a container would replace its children's).
struct LioPlaceBubbleCard: View {
    let place: LioPlace
    let language: LioLanguage
    let actions: LioPlaceActions
    /// The place comes from the unreviewed development pack (Debug builds only): the card says so, as the place page does.
    var developmentData = false
    /// Whether "Save to wishlist" can work here; `addResult` is what the last tap did.
    let canAdd: Bool
    let addResult: LioPlaceTripAdd?
    var add: () -> Void = {}
    var openWishlist: (() -> Void)? = nil
    var open: (LioRoute) -> Void = { _ in }
    var showDriver: () -> Void = {}
    var navigate: (LioPlaceActions.Navigation) -> Void = { _ in }
    var more: () -> Void = {}
    @ScaledMetric(relativeTo: .body) private var pictureSize = 56.0

    var body: some View {
        let page = LioPlacePresentation(place, language: language, developmentData: developmentData)
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                picture(page)
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    Text(page.title)
                        .font(.headline)
                        .accessibilityAddTraits(.isHeader)
                        .accessibilityIdentifier("lio.place.bubble.name")
                    if let subtitle = page.subtitle {
                        Text(subtitle).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                            .accessibilityIdentifier("lio.place.bubble.name.other")
                    }
                }
                .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
            }
            if let label = page.developmentLabel, let note = page.developmentNote {
                Label(label, systemImage: "hammer.fill").font(.caption.weight(.semibold)).foregroundStyle(LioTheme.vermilion)
                    .accessibilityLabel(note)
                    .accessibilityIdentifier("lio.place.bubble.dev")
            }
            if let line = page.oneLiner {
                Text(line).font(.subheadline).fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.place.bubble.intro")
            }
            if let hint = page.bubbleHint {
                Label(hint, systemImage: "ticket").font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.place.bubble.hint")
            }
            buttons
            Button(action: more) {
                HStack {
                    Text(LioPlaceBubbleCopy.more.text(language))
                    Spacer(minLength: LioTheme.Spacing.xs)
                    Image(systemName: "chevron.right").accessibilityHidden(true)
                }
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.vermilion)
                .frame(maxWidth: .infinity, minHeight: 44)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.place.bubble.more")
        }
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .padding(LioTheme.Spacing.md)
        .frame(width: 320, alignment: .leading)
    }

    /// No picture is shown without a licence record (as on the place page): a plain slot with the place's symbol.
    private func picture(_ page: LioPlacePresentation) -> some View {
        ZStack {
            RoundedRectangle(cornerRadius: LioTheme.Radius.small).fill(LioTheme.surfaceSunken)
            Image(systemName: page.symbol).font(.title3).foregroundStyle(LioTheme.inkSecondary)
        }
        .frame(width: pictureSize, height: pictureSize)
        .accessibilityHidden(true)
    }

    @ViewBuilder private var buttons: some View {
        if canAdd || !actions.actions.isEmpty {
            VStack(spacing: LioTheme.Spacing.xs) {
                if canAdd { addButton }
                if !actions.actions.isEmpty {
                    LazyVGrid(columns: [GridItem(.adaptive(minimum: 128), spacing: LioTheme.Spacing.xs)],
                              spacing: LioTheme.Spacing.xs) {
                        if let route = actions.taxi {
                            Button { open(route) } label: {
                                Label(LioPlaceCopy.taxi.text(language), systemImage: "car.fill")
                            }
                            .accessibilityIdentifier("lio.place.bubble.taxi")
                        }
                        if actions.driver != nil {
                            Button(action: showDriver) {
                                Label(LioPlaceCopy.showDriver.text(language), systemImage: "person.text.rectangle")
                            }
                            .accessibilityIdentifier("lio.place.bubble.driver")
                        }
                        if let navigation = actions.navigation {
                            Button { navigate(navigation) } label: {
                                Label(LioPlaceCopy.navigate.text(language), systemImage: "arrow.triangle.turn.up.right.diamond")
                            }
                            .accessibilityIdentifier("lio.place.bubble.navigate")
                        }
                        if let route = actions.booking {
                            Button { open(route) } label: {
                                Label(LioPlaceCopy.book.text(language), systemImage: "ticket")
                            }
                            .accessibilityIdentifier("lio.place.bubble.book")
                        }
                    }
                    .buttonStyle(LioPlaceBubbleButtonStyle())
                }
            }
        }
    }

    @ViewBuilder private var addButton: some View {
        let done = addResult == .added || addResult == .alreadyThere
        Button(action: add) {
            Label(addTitle, systemImage: done ? "checkmark.circle.fill" : "plus.circle.fill")
        }
        .buttonStyle(LioPrimaryButtonStyle())
        .disabled(done)
        .accessibilityIdentifier("lio.place.bubble.add")
        if done, let openWishlist {
            Button(action: openWishlist) {
                Label(LioWishlistCopy.viewInWantToGo(language), systemImage: "heart")
            }
            .buttonStyle(LioPlaceBubbleButtonStyle())
            .accessibilityIdentifier("lio.place.bubble.view-wishlist")
        }
        if addResult == .failed {
            Text(LioPlaceBubbleCopy.saveFailed.text(language)).font(.footnote).foregroundStyle(LioTheme.danger)
                .accessibilityIdentifier("lio.place.bubble.add.failed")
        }
    }

    private var addTitle: String {
        switch addResult {
        case .added: LioPlaceBubbleCopy.added.text(language)
        case .alreadyThere: LioPlaceBubbleCopy.alreadyAdded.text(language)
        case .failed, nil: LioPlaceCopy.addToTrip.text(language)
        }
    }
}

/// The card's small buttons: the secondary look with less padding and a smaller type, so a label such as "Get directions"
/// wraps between words (never inside one) in the card's width, and at least 44 pt high.
struct LioPlaceBubbleButtonStyle: ButtonStyle {
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.subheadline.weight(.semibold))
            .multilineTextAlignment(.center)
            .foregroundStyle(isEnabled ? LioTheme.ink : LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)
            .padding(.horizontal, LioTheme.Spacing.xs)
            .padding(.vertical, LioTheme.Spacing.xs)
            .frame(maxWidth: .infinity, minHeight: 44)
            .background(configuration.isPressed ? LioTheme.surfaceSunken : LioTheme.surface,
                        in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
            .overlay {
                RoundedRectangle(cornerRadius: LioTheme.Radius.small)
                    .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                    .allowsHitTesting(false)
            }
            .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.small))
    }
}

/// Wraps one answer bubble whose text has place words (#1991). A tap on a word opens `LioPlaceBubbleCard` in a popover
/// in place (`.presentationCompactAdaptation(.popover)` keeps the bubble form on iPhone), pointing at the tapped spot;
/// "See more" opens the place page. A place the App's library does not have was never made a word, so no empty card
/// can open. VoiceOver reads the text as it is and lists each place as an action named "<name>, place".
///
/// With no spans it adds nothing: no gesture, no link handling.
struct LioPlaceMentionHost<Content: View>: View {
    let spans: [LioPlaceSpan]
    let language: LioLanguage
    var repository: LioPlaceRepository = .bundled
    /// Saves a place locally; nil hides "Save to wishlist".
    var addToTrip: (@MainActor @Sendable (LioPlace) -> LioPlaceTripAdd)?
    /// Server-verified URLs for this turn (`turn.sources`), enforced by `LioExternalLinkGate`.
    var allowedSourceURLs: Set<URL>?
    private let content: (@escaping (String) -> Void) -> Content

    init(spans: [LioPlaceSpan], language: LioLanguage, repository: LioPlaceRepository = .bundled,
         addToTrip: (@MainActor @Sendable (LioPlace) -> LioPlaceTripAdd)? = nil,
         allowedSourceURLs: Set<URL>? = nil,
         @ViewBuilder content: () -> Content) {
        self.spans = spans
        self.language = language
        self.repository = repository
        self.addToTrip = addToTrip
        self.allowedSourceURLs = allowedSourceURLs
        let original = content()
        self.content = { _ in original }
    }

    /// Image-card buttons use the same place actions as inline mentions.
    init(language: LioLanguage, repository: LioPlaceRepository,
         addToTrip: (@MainActor @Sendable (LioPlace) -> LioPlaceTripAdd)?,
         allowedSourceURLs: Set<URL>? = nil,
         @ViewBuilder cardButtons: @escaping (@escaping (String) -> Void) -> Content) {
        self.spans = []
        self.language = language
        self.repository = repository
        self.addToTrip = addToTrip
        self.allowedSourceURLs = allowedSourceURLs
        self.content = cardButtons
    }

    private struct Selection: Identifiable {
        let id = UUID()
        let placeID: String
        let point: CGPoint?
    }

    private struct PageItem: Identifiable { let id: String }
    private struct PendingExternalLink: Identifiable {
        let id = UUID()
        let url: URL
        let host: String
    }

    @Environment(LioRouter.self) private var router: LioRouter?
    @Environment(\.lioTaxiEntry) private var taxiEntry
    @State private var selection: Selection?
    @State private var lastTap: CGPoint?
    @State private var addResult: LioPlaceTripAdd?
    @State private var driverCard: LioShowCardContent?
    @State private var showingDriver = false
    @State private var page: PageItem?
    @State private var mapsUnavailable = false
    @State private var pendingExternalLink: PendingExternalLink?
    @State private var safariDestination: LioSafariDestination?

    var body: some View {
        content(choose)
            .environment(\.openURL, OpenURLAction { url in
                if !spans.isEmpty, let id = LioPlaceLinkMarker.placeID(in: url) {
                    choose(id)
                    return .handled
                }
                if LioPlaceLinkMarker.isPlaceLink(url) {
                    return .handled
                }
                // P1-07: NEVER jump directly to external Safari via `.systemAction` from chat Markdown.
                // Enforce `LioExternalLinkGate` + explicit domain confirmation -> in-app Safari sheet.
                switch LioExternalLinkGate.openDecision(for: url, allowedSourceURLs: allowedSourceURLs) {
                case .blocked:
                    return .handled
                case .confirmInApp(let safeURL, let host):
                    pendingExternalLink = PendingExternalLink(url: safeURL, host: host)
                    return .handled
                }
            })
            .simultaneousGesture(SpatialTapGesture().onEnded { lastTap = $0.location },
                                 including: spans.isEmpty ? .none : .all)
            .accessibilityActions {
                ForEach(spans, id: \.placeID) { span in
                    if let place = repository.place(id: span.placeID) {
                        Button(LioPlaceBubbleCopy.spoken(place.name(language), language)) { choose(span.placeID) }
                    }
                }
            }
            .popover(item: $selection, attachmentAnchor: anchor, arrowEdge: .top) { selection in
                if let place = repository.place(id: selection.placeID) { bubble(place) }
            }
            .fullScreenCover(isPresented: $showingDriver) {
                if let card = driverCard {
                    LioShowCardSheet(language: language, content: card, title: LioPlaceCopy.showDriver.text(language),
                                     identifierPrefix: "lio.place.bubble.driver.card")
                }
            }
            .sheet(item: $page) { item in placePage(item.id) }
            .alert(LioPlaceCopy.mapsUnavailable.text(language), isPresented: $mapsUnavailable) {
                Button(LioPlaceCopy.ok.text(language), role: .cancel) {}
            }
            .alert(
                LioTripLocaleCopy.pick(
                    language,
                    en: "Open external site?",
                    zh: "打开外部网站？",
                    fr: "Ouvrir un site externe ?",
                    ja: "外部サイトを開きますか？",
                    ru: "Открыть внешний сайт?",
                    es: "¿Abrir sitio externo?",
                    ko: "외부 사이트를 여시겠습니까?",
                    de: "Externe Website öffnen?"
                ),
                isPresented: Binding(
                    get: { pendingExternalLink != nil },
                    set: { if !$0 { pendingExternalLink = nil } }
                ),
                presenting: pendingExternalLink
            ) { pending in
                Button(LioTripLocaleCopy.pick(
                    language,
                    en: "Open in app",
                    zh: "在应用内打开",
                    fr: "Ouvrir dans l'app",
                    ja: "アプリ内で開く",
                    ru: "Открыть в приложении",
                    es: "Abrir en la app",
                    ko: "앱 내에서 열기",
                    de: "In der App öffnen"
                )) {
                    let target = pending
                    pendingExternalLink = nil
                    safariDestination = LioSafariDestination.official(
                        url: target.url,
                        name: target.host,
                        language: language
                    )
                }
                Button(LioTripPlanEPassCopy.closeButton(language), role: .cancel) {
                    pendingExternalLink = nil
                }
            } message: { pending in
                Text(LioTripLocaleCopy.pick(
                    language,
                    en: "This link opens \(pending.host) outside Go2China.",
                    zh: "此链接将在应用内打开外部站点 \(pending.host)。",
                    fr: "Ce lien ouvrira \(pending.host) en dehors de Go2China.",
                    ja: "このリンクは Go2China 外部の \(pending.host) を開きます。",
                    ru: "Эта ссылка откроет внешний сайт \(pending.host).",
                    es: "Este enlace abrirá \(pending.host) fuera de Go2China.",
                    ko: "이 링크는 Go2China 외부 사이트(\(pending.host))를 엽니다.",
                    de: "Dieser Link öffnet \(pending.host) außerhalb von Go2China."
                ))
            }
            .lioInAppSafari(item: $safariDestination, language: language)
    }

    private var anchor: PopoverAttachmentAnchor {
        guard let point = selection?.point else { return .rect(.bounds) }
        return .rect(.rect(CGRect(x: point.x - 1, y: point.y - 1, width: 2, height: 2)))
    }

    /// Opens the card of a place the library has; anything else does nothing. The tap's position is recorded by a
    /// gesture that runs beside the link, so the card waits one turn for it.
    private func choose(_ id: String) {
        guard repository.place(id: id) != nil else { return }
        Task { @MainActor in
            await Task.yield()
            addResult = nil
            selection = Selection(placeID: id, point: lastTap)
        }
    }

    private func bubble(_ place: LioPlace) -> some View {
        let actions = placeActions(place)
        let card = LioPlaceBubbleCard(
            place: place, language: language, actions: actions, developmentData: repository.isDevelopmentData(place),
            canAdd: addToTrip != nil, addResult: addResult,
            add: {
                guard let addToTrip else { return }
                let result = addToTrip(place)
                addResult = result
                AccessibilityNotification.Announcement(LioWishlistReceipt(result).text(language)).post()
            },
            openWishlist: router == nil ? nil : {
                dismissThen { router?.openTripsWishlist() }
            },
            open: { route in if router?.open(route) == true { selection = nil } },
            showDriver: {
                driverCard = actions.driver
                dismissThen { showingDriver = true }
            },
            navigate: { navigation in
                dismissThen { openMaps(navigation) }
            },
            more: { dismissThen { page = PageItem(id: place.id) } })
        return ViewThatFits(in: .vertical) {
            card
            ScrollView { card }
        }
        .presentationCompactAdaptation(.popover)
    }

    private func placeActions(_ place: LioPlace) -> LioPlaceActions {
        var context = LioToolContext(language: language)
        context.taxiEntry = taxiEntry
        let visible = Set(LioToolCatalog.visible(context.availability()))
        let routable = router?.toolsShown == true
        return LioPlacePresentation(place, language: language, developmentData: repository.isDevelopmentData(place))
            .actions { routable && visible.contains($0) }
    }

    /// Closes the card, then does `work` once it is gone (a cover or sheet cannot open while the popover is closing).
    private func dismissThen(_ work: @escaping @MainActor () -> Void) {
        selection = nil
        Task { @MainActor in
            try? await Task.sleep(for: .milliseconds(400))
            work()
        }
    }

    private func openMaps(_ navigation: LioPlaceActions.Navigation) {
        let urls = navigation.urls
        Task { @MainActor in
            for url in urls { if await UIApplication.shared.open(url) { return } }
            mapsUnavailable = true
        }
    }

    private func placePage(_ id: String) -> some View {
        NavigationStack {
            LioPlacePage(placeID: id, language: language, repository: repository,
                         onAddToTrip: addToTrip.map { add -> @MainActor (LioPlace) -> LioWishlistReceipt in
                             { place in LioWishlistReceipt(add(place)) }
                         },
                         onOpenPlace: { other in page = PageItem(id: other) })
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .topBarTrailing) {
                        Button(LioPlaceBubbleCopy.close.text(language)) { page = nil }
                            .accessibilityIdentifier("lio.place.bubble.page.close")
                    }
                }
        }
    }
}
#endif
