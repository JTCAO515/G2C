#if os(iOS)
import SwiftUI
import UIKit

private struct LioHotelFinderKey: EnvironmentKey {
    static let defaultValue: LioHotelFinder? = nil
}

extension EnvironmentValues {
    /// Set only when the build enables hotel search (`G2CHotelEnabled`); the Tools card is hidden otherwise.
    var lioHotelFinder: LioHotelFinder? {
        get { self[LioHotelFinderKey.self] }
        set { self[LioHotelFinderKey.self] = newValue }
    }
}

/// #1510: search hotels by city, area or landmark, dates, guests and price band, then show each hotel's
/// names, address, price, rating, nearest metro and whether it accepts international guests.
/// "Show the driver" reuses the taxi driver card; "Book" leaves the app — nothing is booked here.
struct LioHotelOffersView: View {
    private enum Phase {
        case idle, searching, ready(LioHotelResults), failed(String, LioStateKind)
    }

    private struct Pending: Equatable {
        let id = UUID()
        let query: LioHotelQuery
    }

    private static let resultsAnchor = "lio.hotel-search.results"

    let language: LioLanguage
    let finder: LioHotelFinder
    var commerceHotelEnabled: Bool = LioHotelL2Feature.isEnabled()
    var previewModeEnabled: Bool = LioCommercePreviewModeFeature.isEnabled()
    /// P1-5: active trip context supplying the current `journeyID` when binding "Set as my hotel".
    var stayHotelContext: LioStayHotelContext? = nil
    @State private var city = ""
    @State private var landmark = ""
    @State private var checkIn = Date()
    @State private var checkOut = LioHotelSearch.calendar.date(byAdding: .day, value: 1, to: Date()) ?? Date()
    @State private var guests = 2
    @State private var price = LioHotelPriceBand.any
    @State private var phase = Phase.idle
    @State private var pending: Pending?
    @State private var problem: String?
    @State private var driverPlace: LioTaxiPlace?
    @State private var bookingNotice: String?
    @State private var safariTarget: LioSafariDestination?
    @State private var l2CheckoutTarget: LioHotelOffer?
    @State private var previewL2Target: LioHotelOffer?
    /// Back to Hotel (#1573): set only when `G2CShowCardEnabled` is on, so the button is hidden otherwise.
    @Environment(\.lioReturnHotelStore) private var returnHotelStore
    @Environment(\.lioReturnHotelModel) private var returnHotelModel
    @Environment(\.lioStayHotelContext) private var envStayHotelContext
    @State private var stayMark = LioStayHotelMark()
    @FocusState private var typing: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    @Environment(\.dynamicTypeSize) private var typeSize

    /// `city` fills the city field when a route opens the page (#1724); `checkIn` and `nights` come from the
    /// travel profile (#1739). Nothing is searched until the traveller taps search.
    init(language: LioLanguage, finder: LioHotelFinder, city: String = "", checkIn: LioTripDay? = nil,
         nights: Int? = nil, commerceHotelEnabled: Bool = LioHotelL2Feature.isEnabled(),
         previewModeEnabled: Bool = LioCommercePreviewModeFeature.isEnabled(),
         stayHotelContext: LioStayHotelContext? = nil) {
        self.language = language
        self.finder = finder
        self.commerceHotelEnabled = commerceHotelEnabled
        self.previewModeEnabled = previewModeEnabled
        self.stayHotelContext = stayHotelContext
        _city = State(initialValue: city)
        if let checkIn {
            let start = checkIn.start(in: LioHotelSearch.calendar.timeZone)
            _checkIn = State(initialValue: start)
            _checkOut = State(initialValue: LioHotelSearch.calendar.date(byAdding: .day, value: max(nights ?? 1, 1), to: start) ?? start)
        }
    }

    private var stacked: Bool { LioHotelLayout.stacksControls(at: typeSize) }
    /// Label beside its control, or above it at accessibility text sizes.
    private var row: AnyLayout {
        stacked ? AnyLayout(VStackLayout(alignment: .leading, spacing: LioTheme.Spacing.xxs))
            : AnyLayout(HStackLayout(spacing: LioTheme.Spacing.xs))
    }

    /// #225: once under the list, and only when the hand-offs carry an affiliate ID.
    private var showsDisclosure: Bool {
        if case .ready(let found) = phase { return found.affiliateLinks }
        return false
    }

    private var hasL2Offers: Bool {
        guard commerceHotelEnabled, case .ready(let found) = phase else { return false }
        return found.offers.contains { $0.l2Quote != nil }
    }

    private var hasL1Offers: Bool {
        guard case .ready(let found) = phase else { return true }
        return found.offers.contains { !commerceHotelEnabled || $0.l2Quote == nil }
    }

    private var footerBookingDisclosure: String {
        if hasL2Offers && hasL1Offers {
            return LioTripLocaleCopy.pick(
                language,
                en: "External bookings happen on Trip.com. In-app reservations are processed by the supplier payment container (App Store 3.1.3(e)), separate from Apple IAP.",
                zh: "站外预订在 Trip.com 完成；标注“站内预占”的房源由供应商托管支付容器结算（App Store 3.1.3(e)），与 Apple IAP 订阅严格隔离。",
                fr: "Les réservations externes s’effectuent sur Trip.com. Les réservations intégrées passent par le module de paiement du fournisseur (App Store 3.1.3(e)), distinct d’Apple IAP.",
                ja: "外部予約は Trip.com で行われます。アプリ内予約はサプライヤーの決済コンテナ（App Store 3.1.3(e)）で処理され、Apple IAP とは分離されています。",
                ru: "Внешние бронирования проходят на Trip.com. Бронирования в приложении обрабатываются платёжным модулем поставщика (App Store 3.1.3(e)), отдельно от Apple IAP.",
                es: "Las reservas externas se realizan en Trip.com. Las reservas en la app las procesa el contenedor de pago del proveedor (App Store 3.1.3(e)), independiente de Apple IAP.",
                ko: "외부 예약은 Trip.com에서 진행됩니다. 앱 내 예약은 공급업체 결제 컨테이너(App Store 3.1.3(e))로 처리되며 Apple IAP와 분리됩니다.",
                de: "Externe Buchungen erfolgen über Trip.com. In-App-Reservierungen werden über das Zahlungssystem des Anbieters abgewickelt (App Store 3.1.3(e)), getrennt von Apple IAP."
            )
        }
        if hasL2Offers {
            return LioTripLocaleCopy.pick(
                language,
                en: "In-app reservations are processed by the supplier payment container (App Store 3.1.3(e)), separate from Apple IAP.",
                zh: "站内预占房源由供应商托管支付容器结算（App Store 3.1.3(e)），与 Apple IAP 订阅严格隔离。",
                fr: "Les réservations intégrées passent par le module de paiement du fournisseur (App Store 3.1.3(e)), distinct d’Apple IAP.",
                ja: "アプリ内予約はサプライヤーの決済コンテナ（App Store 3.1.3(e)）で処理され、Apple IAP とは分離されています。",
                ru: "Бронирования в приложении обрабатываются платёжным модулем поставщика (App Store 3.1.3(e)), отдельно от Apple IAP.",
                es: "Las reservas en la app las procesa el contenedor de pago del proveedor (App Store 3.1.3(e)), independiente de Apple IAP.",
                ko: "앱 내 예약은 공급업체 결제 컨테이너(App Store 3.1.3(e))로 처리되며 Apple IAP와 분리됩니다.",
                de: "In-App-Reservierungen werden über das Zahlungssystem des Anbieters abgewickelt (App Store 3.1.3(e)), getrennt von Apple IAP."
            )
        }
        return LioTripLocaleCopy.pick(
            language,
            en: "Booking and payment happen on Trip.com, not in Go2China.",
            zh: "预订和付款在 Trip.com 完成，不在 Go2China 内进行。",
            fr: "La réservation et le paiement se font sur Trip.com, pas dans Go2China.",
            ja: "予約と支払いは Trip.com で行います（Go2China 内では行いません）。",
            ru: "Бронирование и оплата проходят на Trip.com, не в Go2China.",
            es: "La reserva y el pago se realizan en Trip.com, no en Go2China.",
            ko: "예약과 결제는 Go2China가 아닌 Trip.com에서 진행됩니다.",
            de: "Buchung und Zahlung erfolgen auf Trip.com, nicht in Go2China."
        )
    }

    var body: some View {
        ScrollViewReader { reader in
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                    if commerceHotelEnabled && previewModeEnabled {
                        LioCommercePreviewBanner(language: language)
                        previewL2EntryCard
                    }
                    form
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.md) { results }
                        .id(Self.resultsAnchor)
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        Text(footerBookingDisclosure)
                        if showsDisclosure {
                            Text(LioHotelResults.disclosure(language))
                                .accessibilityIdentifier("lio.hotel-search.footer.disclosure")
                        }
                    }
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                }
                .padding(.horizontal, LioTheme.Spacing.md)
                .padding(.vertical, 18)
            }
            .onChange(of: pending) { _, now in
                guard now == nil, case .ready = phase else { return }
                let motion = LioTheme.Motion.animation(LioTheme.Motion.change, reduceMotion: reduceMotion)
                withAnimation(motion) { reader.scrollTo(Self.resultsAnchor, anchor: .top) }
            }
        }
        .scrollDismissesKeyboard(.interactively)
        .foregroundStyle(LioTheme.ink)
        .lioPageCanvas()
        .lioNavigationBarBackground()
        .tint(LioTheme.vermilion)
        .navigationTitle(LioTripLocaleCopy.pick(
            language,
            en: "Hotels",
            zh: "酒店",
            fr: "Hôtels",
            ja: "ホテル",
            ru: "Отели",
            es: "Hoteles",
            ko: "호텔",
            de: "Hotels"
        ))
        .navigationBarTitleDisplayMode(.inline)
        .environment(\.calendar, LioHotelSearch.calendar)
        .environment(\.timeZone, LioHotelSearch.calendar.timeZone)
        .environment(\.locale, language.locale)
        .onAppear(perform: refreshStayMark)
        .task(id: pending) {
            guard let pending else { return }
            await run(pending)
        }
        .onDisappear {
            if pending != nil { phase = .idle }
            pending = nil
        }
        .fullScreenCover(item: $driverPlace) { place in
            LioTaxiDriverCard(language: language, place: place)
        }
        .sheet(item: $l2CheckoutTarget) { offer in
            if let quote = offer.l2Quote {
                LioHotelL2CheckoutSheet(language: language, offer: offer, initialQuote: quote)
            }
        }
        .sheet(item: $previewL2Target) { offer in
            LioHotelL2CheckoutSheet(
                language: language,
                offer: offer,
                initialQuote: LioCommercePreviewData.demoHotelL2Quote(for: offer),
                isPreviewMode: true
            )
        }
        .lioInAppSafari(item: $safariTarget, language: language)
    }

    private var previewL2EntryCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(LioTripLocaleCopy.pick(
                language,
                en: "Supplier-hosted booking preview",
                zh: "站内 L2 预订流程预览",
                fr: "Aperçu de réservation hébergée",
                ja: "アプリ内 L2 予約フローのプレビュー",
                ru: "Предпросмотр бронирования у поставщика",
                es: "Vista previa de reserva alojada",
                ko: "공급업체 결제 L2 예약 미리보기",
                de: "Vorschau für Anbieter-Buchung"
            ))
                .font(.subheadline.weight(.semibold))
            Text(LioTripLocaleCopy.pick(
                language,
                en: "Inspect the full price breakdown, cancellation terms, App Store 3.1.3(e) MoR notice, and simulated booking confirmation without charging.",
                zh: "无需实时供应商报价，可完整预览含税明细、退改摘要、App Store 3.1.3(e) 收款披露与模拟确认预订交互。",
                fr: "Consultez le détail du tarif, les conditions d’annulation, la mention App Store 3.1.3(e) et une confirmation simulée sans paiement.",
                ja: "課金なしで料金内訳・キャンセル条件・App Store 3.1.3(e) 表示・予約確認の動作をプレビューできます。",
                ru: "Просмотрите детализацию цены, условия отмены, уведомление App Store 3.1.3(e) и тестовое подтверждение без списания.",
                es: "Revisa el desglose de precio, las condiciones de cancelación, el aviso App Store 3.1.3(e) y una confirmación simulada sin cobro.",
                ko: "결제 없이 요금 내역, 취소 규정, App Store 3.1.3(e) 안내 및 모의 예약 확인 화면을 미리 볼 수 있습니다.",
                de: "Prüfe Preisaufschlüsselung, Stornobedingungen, App-Store-3.1.3(e)-Hinweis und eine simulierte Buchungsbestätigung ohne Belastung."
            ))
            .font(.caption)
            .foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)
            Button {
                previewL2Target = LioCommercePreviewData.demoHotelOffer
            } label: {
                Label(
                    LioTripLocaleCopy.pick(
                        language,
                        en: "Preview L2 booking flow",
                        zh: "预览 L2 预订流程",
                        fr: "Aperçu du parcours L2",
                        ja: "L2 予約フローをプレビュー",
                        ru: "Посмотреть сценарий L2",
                        es: "Ver flujo de reserva L2",
                        ko: "L2 예약 흐름 미리보기",
                        de: "L2-Buchungsablauf testen"
                    ),
                    systemImage: "lock.shield"
                )
                .frame(maxWidth: .infinity, minHeight: 44)
            }
            .buttonStyle(LioSecondaryButtonStyle())
            .accessibilityIdentifier("lio.hotel-search.preview-l2-entry")
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    // MARK: - Form

    private var form: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            field(
                LioTripLocaleCopy.pick(language, en: "City", zh: "城市", fr: "Ville", ja: "都市", ru: "Город", es: "Ciudad", ko: "도시", de: "Stadt"),
                text: $city,
                prompt: LioTripLocaleCopy.pick(language, en: "For example, Beijing", zh: "例如：北京", fr: "Par exemple, Pékin", ja: "例：北京", ru: "Например, Пекин", es: "Por ejemplo, Pekín", ko: "예: 베이징", de: "Zum Beispiel Peking"),
                id: "lio.hotel-search.city"
            )
            field(
                LioTripLocaleCopy.pick(language, en: "Area or landmark (optional)", zh: "区域或地标（选填）", fr: "Quartier ou repère (facultatif)", ja: "エリアやランドマーク（任意）", ru: "Район или ориентир (необязательно)", es: "Zona o lugar de interés (opcional)", ko: "지역 또는 랜드마크(선택)", de: "Viertel oder Wahrzeichen (optional)"),
                text: $landmark,
                prompt: LioTripLocaleCopy.pick(language, en: "For example, Wangfujing", zh: "例如：王府井", fr: "Par exemple, Wangfujing", ja: "例：王府井", ru: "Например, Ванфуцзин", es: "Por ejemplo, Wangfujing", ko: "예: 왕푸징", de: "Zum Beispiel Wangfujing"),
                id: "lio.hotel-search.landmark"
            )
            date(
                LioTripLocaleCopy.pick(language, en: "Check-in", zh: "入住", fr: "Arrivée", ja: "チェックイン", ru: "Заезд", es: "Entrada", ko: "체크인", de: "Anreise"),
                selection: $checkIn,
                in: LioHotelSearch.calendar.startOfDay(for: Date())...,
                id: "lio.hotel-search.check-in"
            )
            date(
                LioTripLocaleCopy.pick(language, en: "Checkout", zh: "退房", fr: "Départ", ja: "チェックアウト", ru: "Выезд", es: "Salida", ko: "체크아웃", de: "Abreise"),
                selection: $checkOut,
                in: checkIn...,
                id: "lio.hotel-search.check-out"
            )
            Stepper(value: $guests, in: 1...LioHotelQuery.maximumGuests) {
                Text(LioTripLocaleCopy.pick(
                    language,
                    en: "Guests: \(guests)",
                    zh: "人数：\(guests)",
                    fr: "Voyageurs : \(guests)",
                    ja: "宿泊人数：\(guests)名",
                    ru: "Гостей: \(guests)",
                    es: "Huéspedes: \(guests)",
                    ko: "투숙 인원: \(guests)명",
                    de: "Gäste: \(guests)"
                ))
            }
            .accessibilityLabel(LioTripLocaleCopy.pick(language, en: "Guests", zh: "人数", fr: "Voyageurs", ja: "宿泊人数", ru: "Гости", es: "Huéspedes", ko: "투숙 인원", de: "Gäste"))
            .accessibilityValue(String(guests))
            .accessibilityIdentifier("lio.hotel-search.guests")
            row {
                Text(LioTripLocaleCopy.pick(language, en: "Price a night", zh: "每晚价格", fr: "Prix par nuit", ja: "1泊の料金", ru: "Цена за ночь", es: "Precio por noche", ko: "1박 요금", de: "Preis pro Nacht"))
                if !stacked { Spacer(minLength: LioTheme.Spacing.xs) }
                Picker(LioTripLocaleCopy.pick(language, en: "Price a night", zh: "每晚价格", fr: "Prix par nuit", ja: "1泊の料金", ru: "Цена за ночь", es: "Precio por noche", ko: "1박 요금", de: "Preis pro Nacht"), selection: $price) {
                    ForEach(LioHotelPriceBand.allCases) { band in
                        Text(band.title(language)).tag(band)
                    }
                }
                .pickerStyle(.menu)
                .accessibilityIdentifier("lio.hotel-search.price")
            }
            .frame(minHeight: 44)
            if let problem {
                Text(problem)
                    .font(.footnote)
                    .foregroundStyle(LioTheme.vermilion)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.hotel-search.problem")
                    .lioStateNotice(.error, title: problem, identifier: "lio.hotel-search.problem")
            }
            Button(LioTripLocaleCopy.pick(language, en: "Search hotels", zh: "搜索酒店", fr: "Rechercher des hôtels", ja: "ホテルを検索", ru: "Найти отели", es: "Buscar hoteles", ko: "호텔 검색", de: "Hotels suchen")) { search() }
                .buttonStyle(LioPrimaryButtonStyle())
                .disabled(pending != nil)
                .accessibilityIdentifier("lio.hotel-search.search")
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private func date(_ title: String, selection: Binding<Date>, in range: PartialRangeFrom<Date>,
                      id: String) -> some View {
        row {
            Text(title)
            if !stacked { Spacer(minLength: LioTheme.Spacing.xs) }
            DatePicker(title, selection: selection, in: range, displayedComponents: .date)
                .labelsHidden()
                .accessibilityIdentifier(id)
        }
        .frame(minHeight: 44)
    }

    private func field(_ title: String, text: Binding<String>, prompt: String, id: String) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            Text(title).font(.subheadline.weight(.semibold))
            TextField(title, text: text, prompt: Text(prompt).foregroundStyle(LioTheme.inkSecondary))
                .focused($typing)
                .submitLabel(.search)
                .onSubmit { search() }
                .padding(.horizontal, LioTheme.Spacing.sm)
                .frame(minHeight: 44)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                .accessibilityIdentifier(id)
        }
    }

    // MARK: - Results

    @ViewBuilder private var results: some View {
        switch phase {
        case .idle:
            EmptyView()
        case .searching:
            ProgressView(LioTripLocaleCopy.pick(language, en: "Finding hotels…", zh: "正在查找酒店…", fr: "Recherche d’hôtels…", ja: "ホテルを探しています…", ru: "Поиск отелей…", es: "Buscando hoteles…", ko: "호텔을 찾는 중…", de: "Hotels werden gesucht…"))
                .frame(maxWidth: .infinity, minHeight: 80)
        case let .failed(message, kind):
            Group {
                if LioStateKind.redesignEnabled {
                    LioStateView(kind: kind, title: message, identifier: "lio.hotel-search.failure", action: retrySearch)
                } else {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        Text(message).accessibilityIdentifier("lio.hotel-search.failure")
                        retrySearch()
                    }
                    .padding(LioTheme.Spacing.md)
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
            }
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        case .ready(let found):
            if let notice = found.notice(language) {
                Label(notice, systemImage: "info.circle")
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.hotel-search.unapplied")
            }
            if found.offers.isEmpty {
                let message = LioTripLocaleCopy.pick(
                    language,
                    en: "No hotels found. Try another area or price.",
                    zh: "没有找到酒店，换个区域或价格试试。",
                    fr: "Aucun hôtel trouvé. Essayez un autre quartier ou budget.",
                    ja: "ホテルが見つかりませんでした。エリアや価格帯を変えてお試しください。",
                    ru: "Отели не найдены. Попробуйте другой район или ценовой диапазон.",
                    es: "No se encontraron hoteles. Prueba con otra zona o precio.",
                    ko: "호텔을 찾지 못했습니다. 다른 지역이나 가격대로 시도해 보세요.",
                    de: "Keine Hotels gefunden. Versuche eine andere Gegend oder Preisspanne."
                )
                Text(message)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .frame(maxWidth: .infinity, minHeight: 80)
                    .accessibilityIdentifier("lio.hotel-search.empty")
                    .lioStateNotice(.empty, title: message, identifier: "lio.hotel-search.empty")
            }
            if let bookingNotice {
                Text(bookingNotice).font(.footnote).accessibilityIdentifier("lio.hotel-search.booking-notice")
            }
            ForEach(found.offers) { offer in
                card(offer)
            }
            Text(found.source.credit(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
        }
    }

    private func retrySearch() -> some View {
        Button(LioTripLocaleCopy.pick(language, en: "Try again", zh: "重试", fr: "Réessayer", ja: "再試行", ru: "Повторить", es: "Reintentar", ko: "다시 시도", de: "Erneut versuchen")) { search() }
            .frame(minHeight: 44)
    }

    private func card(_ offer: LioHotelOffer) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            VStack(alignment: .leading, spacing: 2) {
                Text(offer.title(language)).font(.headline)
                if let subtitle = offer.subtitle(language) {
                    Text(subtitle).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                }
            }
            .accessibilityElement(children: .combine)
            if offer.rating != nil || offer.price != nil {
                HStack(spacing: LioTheme.Spacing.sm) {
                    if let rating = offer.rating {
                        Label(rating, systemImage: "star.fill")
                            .accessibilityLabel(LioTripLocaleCopy.pick(language, en: "Rating \(rating)", zh: "评分 \(rating)", fr: "Note \(rating)", ja: "評価 \(rating)", ru: "Оценка \(rating)", es: "Valoración \(rating)", ko: "평점 \(rating)", de: "Bewertung \(rating)"))
                    }
                    if let price = offer.priceText(language) { Text(price) }
                }
                .font(.subheadline)
            }
            if let metro = offer.metroText(language) {
                Label(metro, systemImage: "tram.fill").font(.subheadline)
            }
            Label(offer.address(language), systemImage: "mappin")
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
            foreignGuests(offer)
            let canOpenL2 = commerceHotelEnabled && offer.l2Quote != nil
            (stacked ? AnyLayout(VStackLayout(spacing: LioTheme.Spacing.xs))
                : AnyLayout(HStackLayout(spacing: LioTheme.Spacing.xs))) {
                Button(LioTripLocaleCopy.pick(language, en: "Show the driver", zh: "给司机看", fr: "Montrer au chauffeur", ja: "運転手に見せる", ru: "Показать водителю", es: "Mostrar al conductor", ko: "기사에게 보여주기", de: "Dem Fahrer zeigen")) { driverPlace = offer.taxiPlace }
                    .buttonStyle(LioSecondaryButtonStyle())
                    .accessibilityIdentifier("lio.hotel-search.driver")
                if canOpenL2 {
                    Button {
                        l2CheckoutTarget = offer
                    } label: {
                        Label(LioTripLocaleCopy.pick(language, en: "Reserve in-app", zh: "站内预占", fr: "Réserver dans l’app", ja: "アプリ内で予約", ru: "Забронировать в приложении", es: "Reservar en la app", ko: "앱 내 예약", de: "In-App reservieren"), systemImage: "lock.shield")
                            .labelStyle(.titleAndIcon)
                    }
                    .buttonStyle(LioPrimaryButtonStyle())
                    .accessibilityLabel(LioTripLocaleCopy.pick(language, en: "Reserve with supplier payment container", zh: "通过供应商托管支付站内预占", fr: "Réserver via le paiement du fournisseur", ja: "サプライヤー決済でアプリ内予約", ru: "Забронировать через платёжный модуль поставщика", es: "Reservar con el pago del proveedor", ko: "공급업체 결제 컨테이너로 앱 내 예약", de: "Über das Zahlungssystem des Anbieters reservieren"))
                    .accessibilityIdentifier("lio.hotel-search.book-l2")
                } else {
                    Button {
                        Task { await book(offer) }
                    } label: {
                        Label(LioTripLocaleCopy.pick(language, en: "Book", zh: "去预订", fr: "Réserver", ja: "予約する", ru: "Забронировать", es: "Reservar", ko: "예약하기", de: "Buchen"), systemImage: "arrow.up.right")
                            .labelStyle(.titleAndIcon)
                    }
                    .buttonStyle(LioPrimaryButtonStyle())
                    .accessibilityLabel(LioTripLocaleCopy.pick(language, en: "Book on Trip.com", zh: "去 Trip.com 预订", fr: "Réserver sur Trip.com", ja: "Trip.com で予約", ru: "Забронировать на Trip.com", es: "Reservar en Trip.com", ko: "Trip.com에서 예약", de: "Auf Trip.com buchen"))
                    .accessibilityIdentifier("lio.hotel-search.book")
                }
            }
            .padding(.top, LioTheme.Spacing.xxs)
            HStack {
                if !stacked { Spacer(minLength: 0) }
                if canOpenL2, let quote = offer.l2Quote {
                    Text(verbatim: "MoR: \(quote.merchantOfRecord) · 3.1.3(e)")
                        .font(.caption2.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .padding(.horizontal, 8)
                        .padding(.vertical, 3)
                        .background(LioTheme.surfaceSunken, in: Capsule())
                        .accessibilityIdentifier("lio.hotel-search.book-l2.badge")
                } else {
                    LioChannelDisclosureBadge(
                        isOfficial: false,
                        language: language,
                        affiliateActive: showsDisclosure
                    )
                    .accessibilityIdentifier("lio.hotel-search.book.badge")
                }
                if stacked { Spacer(minLength: 0) }
            }
            if commerceHotelEnabled && previewModeEnabled && offer.l2Quote == nil {
                Button {
                    previewL2Target = offer
                } label: {
                    Label(
                        LioTripLocaleCopy.pick(language, en: "Preview L2 booking", zh: "预览 L2 预订", fr: "Aperçu réservation L2", ja: "L2 予約をプレビュー", ru: "Предпросмотр брони L2", es: "Ver reserva L2", ko: "L2 예약 미리보기", de: "L2-Buchung testen"),
                        systemImage: "eye"
                    )
                }
                .buttonStyle(LioSecondaryButtonStyle())
                .accessibilityIdentifier("lio.hotel-search.preview-l2")
            }
            if let returnHotelStore {
                // Its own row: "Show the driver" and "Book" already fill the width in English (hotel line).
                let saved = stayMark.isSaved(offer.taxiPlace.id)
                Button {
                    setStayHotel(offer, in: returnHotelStore)
                } label: {
                    Label(saved
                          ? LioTripLocaleCopy.pick(language, en: "Saved as my hotel", zh: "已设为我的酒店", fr: "Enregistré comme mon hôtel", ja: "宿泊ホテルに設定済み", ru: "Сохранено как мой отель", es: "Guardado como mi hotel", ko: "내 호텔로 저장됨", de: "Als mein Hotel gespeichert")
                          : LioTripLocaleCopy.pick(language, en: "Set as my hotel", zh: "设为我的酒店", fr: "Définir comme mon hôtel", ja: "宿泊ホテルに設定", ru: "Выбрать моим отелем", es: "Guardar como mi hotel", ko: "내 호텔로 설정", de: "Als mein Hotel festlegen"),
                          systemImage: saved ? "checkmark" : "house.and.flag")
                }
                .buttonStyle(LioSecondaryButtonStyle())
                .disabled(saved)
                .accessibilityIdentifier("lio.hotel-search.set-stay")
                if stayMark.failed(offer.taxiPlace.id) {
                    Text(Self.staySaveFailed(language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.hotel-search.set-stay.failed")
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .accessibilityIdentifier("lio.hotel-search.hotel")
    }

    private func foreignGuests(_ offer: LioHotelOffer) -> some View {
        let verification = offer.foreignGuestVerification
        let symbol = verification.isVerified ? "checkmark.seal.fill" : "questionmark.circle"
        let tint = verification.isVerified ? LioTheme.jade : LioTheme.inkSecondary
        return Label(verification.badgeText(language), systemImage: symbol)
            .font(.footnote.weight(.semibold))
            .foregroundStyle(tint)
            .padding(.horizontal, LioTheme.Spacing.xs)
            .padding(.vertical, LioTheme.Spacing.xxs)
            .background(reduceTransparency ? LioTheme.surface : LioTheme.surfaceSunken, in: Capsule())
            .accessibilityIdentifier("lio.hotel-search.foreign-guests")
    }

    // MARK: - Actions

    private func search() {
        guard pending == nil else { return }
        typing = false
        do {
            let query = try LioHotelQuery(city: city, landmark: landmark, checkIn: checkIn, checkOut: checkOut,
                                          guests: guests, price: price, language: language)
            problem = nil
            bookingNotice = nil
            refreshStayMark()
            phase = .searching
            pending = Pending(query: query)
        } catch {
            problem = error.message(language)
        }
    }

    private func run(_ request: Pending) async {
        do {
            let found = try await finder.search(request.query)
            guard !Task.isCancelled, pending == request else { return }
            phase = .ready(found)
        } catch is CancellationError {
            if pending == request { phase = .idle }
        } catch {
            guard pending == request else { return }
            let message = LioToolOffline.matches(error) ? LioToolOffline.message(language)
                : (error as? LioHotelFailure ?? .unavailable).message(language)
            phase = .failed(message, .init(failure: error))
        }
        if pending == request { pending = nil }
    }

    private static func staySaveFailed(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Not saved. Try again.",
            zh: "没能保存，请再试一次。",
            fr: "Non enregistré. Veuillez réessayer.",
            ja: "保存できませんでした。もう一度お試しください。",
            ru: "Не сохранено. Попробуйте снова.",
            es: "No se guardó. Inténtalo de nuevo.",
            ko: "저장되지 않았습니다. 다시 시도해 주세요.",
            de: "Nicht gespeichert. Bitte erneut versuchen."
        )
    }

    /// Starts from the hotel saved now, which may have changed on Back to Hotel since this page last looked.
    /// Leaves existing marks untouched on transient read failures instead of treating unreadable storage as empty.
    private func refreshStayMark() {
        guard let returnHotelStore else { return }
        guard let current = try? returnHotelStore.load(requiresReadableArchive: true) else { return }
        stayMark.refresh(savedHotel: current)
    }

    private func setStayHotel(_ offer: LioHotelOffer, in store: LioReturnHotelStore) {
        do {
            // Audit P1-09: never swallow load errors as nil, which would wipe roomNumber/phone on overwrite.
            let current = try store.load(requiresReadableArchive: true)
            let activeContext = stayHotelContext ?? envStayHotelContext
            // P1-1 & P1-5: parse administrative city prefix first and bind to the active trip's journeyID
            // (NEVER copy an old hotel's stale `current?.stayBinding?.journeyID`).
            let cityKey = LioTripsCityResolver.cityID(fromAddress: offer.taxiPlace.addressZH)
                ?? LioTripsCityResolver.cityID(fromAddress: offer.taxiPlace.addressEN)
                ?? LioTripsCityResolver.cityID(from: city)
                ?? activeContext?.activeCityKey
            let checkInDay = LioTripDay(date: checkIn, timeZone: LioHotelSearch.calendar.timeZone)
            let checkOutDay = LioTripDay(date: checkOut, timeZone: LioHotelSearch.calendar.timeZone)
            let binding = LioStayHotel.StayBinding(
                journeyID: activeContext?.journeyID,
                cityKey: cityKey,
                checkIn: checkInDay,
                checkOut: max(checkInDay, checkOutDay)
            )
            let updated = LioStayHotel(hotelSearchOffer: offer, replacing: current, stayBinding: binding)
            try store.save(updated)
            returnHotelModel?.reload()
            stayMark.didSave(offer.taxiPlace.id)
            AccessibilityNotification.Announcement(LioTripLocaleCopy.pick(
                language,
                en: "Saved as my hotel",
                zh: "已设为我的酒店",
                fr: "Enregistré comme mon hôtel",
                ja: "宿泊ホテルに設定済み",
                ru: "Сохранено как мой отель",
                es: "Guardado como mi hotel",
                ko: "내 호텔로 저장됨",
                de: "Als mein Hotel gespeichert"
            )).post()
        } catch is CancellationError {
            return
        } catch {
            stayMark.didFail(offer.taxiPlace.id)
            AccessibilityNotification.Announcement(Self.staySaveFailed(language)).post()
        }
    }

    private func book(_ offer: LioHotelOffer) async {
        guard UIApplication.shared.applicationState == .active else { return }
        bookingNotice = nil
        let serverAffiliate: Bool? = {
            if case .ready(let found) = phase { return found.affiliateLinks }
            return nil
        }()
        if let attributed = LioAffiliateLinkBuilder.buildHotelLink(
            url: offer.booking,
            affiliateAlreadyServerSide: serverAffiliate
        ),
           let destination = LioSafariDestination.make(from: attributed, language: language) {
            safariTarget = destination
            return
        }
        bookingNotice = LioTripLocaleCopy.pick(
            language,
            en: "Couldn’t open Trip.com. Try again.",
            zh: "暂时无法打开 Trip.com，请重试。",
            fr: "Impossible d’ouvrir Trip.com. Veuillez réessayer.",
            ja: "Trip.com を開けませんでした。もう一度お試しください。",
            ru: "Не удалось открыть Trip.com. Повторите попытку.",
            es: "No se pudo abrir Trip.com. Inténtalo de nuevo.",
            ko: "Trip.com을 열 수 없습니다. 다시 시도해 주세요.",
            de: "Trip.com konnte nicht geöffnet werden. Bitte erneut versuchen."
        )
    }
}

#if DEBUG
#Preview("Hotels · English") {
    NavigationStack { LioHotelOffersView(language: .english, finder: .preview) }
}

#Preview("酒店 · 中文") {
    NavigationStack { LioHotelOffersView(language: .chinese, finder: .preview) }
}
#endif
#endif
