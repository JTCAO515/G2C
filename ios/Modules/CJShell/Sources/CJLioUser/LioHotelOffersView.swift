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
            return language.text(
                "External bookings happen on Trip.com. In-app reservations are processed by the supplier payment container (App Store 3.1.3(e)), separate from Apple IAP.",
                "站外预订在 Trip.com 完成；标注“站内预占”的房源由供应商托管支付容器结算（App Store 3.1.3(e)），与 Apple IAP 订阅严格隔离。"
            )
        }
        if hasL2Offers {
            return language.text(
                "In-app reservations are processed by the supplier payment container (App Store 3.1.3(e)), separate from Apple IAP.",
                "站内预占房源由供应商托管支付容器结算（App Store 3.1.3(e)），与 Apple IAP 订阅严格隔离。"
            )
        }
        return language.text("Booking and payment happen on Trip.com, not in Go2China.",
                             "预订和付款在 Trip.com 完成，不在 Go2China 内进行。")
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
        .navigationTitle(language.text("Hotels", "酒店"))
        .navigationBarTitleDisplayMode(.inline)
        .environment(\.calendar, LioHotelSearch.calendar)
        .environment(\.timeZone, LioHotelSearch.calendar.timeZone)
        .environment(\.locale, Locale(identifier: language == .chinese ? "zh_CN" : "en_US"))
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
            Text(language.text("Supplier-hosted booking preview", "站内 L2 预订流程预览"))
                .font(.subheadline.weight(.semibold))
            Text(language.text(
                "Inspect the full price breakdown, cancellation terms, App Store 3.1.3(e) MoR notice, and simulated booking confirmation without charging.",
                "无需实时供应商报价，可完整预览含税明细、退改摘要、App Store 3.1.3(e) 收款披露与模拟确认预订交互。"
            ))
            .font(.caption)
            .foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)
            Button {
                previewL2Target = LioCommercePreviewData.demoHotelOffer
            } label: {
                Label(
                    language.text("Preview L2 booking flow", "预览 L2 预订流程"),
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
            field(language.text("City", "城市"), text: $city,
                  prompt: language.text("For example, Beijing", "例如：北京"), id: "lio.hotel-search.city")
            field(language.text("Area or landmark (optional)", "区域或地标（选填）"), text: $landmark,
                  prompt: language.text("For example, Wangfujing", "例如：王府井"), id: "lio.hotel-search.landmark")
            date(language.text("Check-in", "入住"), selection: $checkIn,
                 in: LioHotelSearch.calendar.startOfDay(for: Date())..., id: "lio.hotel-search.check-in")
            date(language.text("Checkout", "退房"), selection: $checkOut, in: checkIn..., id: "lio.hotel-search.check-out")
            Stepper(value: $guests, in: 1...LioHotelQuery.maximumGuests) {
                Text(language.text("Guests: \(guests)", "人数：\(guests)"))
            }
            .accessibilityLabel(language.text("Guests", "人数"))
            .accessibilityValue(String(guests))
            .accessibilityIdentifier("lio.hotel-search.guests")
            row {
                Text(language.text("Price a night", "每晚价格"))
                if !stacked { Spacer(minLength: LioTheme.Spacing.xs) }
                Picker(language.text("Price a night", "每晚价格"), selection: $price) {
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
            Button(language.text("Search hotels", "搜索酒店")) { search() }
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
            ProgressView(language.text("Finding hotels…", "正在查找酒店…"))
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
                let message = language.text("No hotels found. Try another area or price.", "没有找到酒店，换个区域或价格试试。")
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
        Button(language.text("Try again", "重试")) { search() }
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
                            .accessibilityLabel(language.text("Rating \(rating)", "评分 \(rating)"))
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
                Button(language.text("Show the driver", "给司机看")) { driverPlace = offer.taxiPlace }
                    .buttonStyle(LioSecondaryButtonStyle())
                    .accessibilityIdentifier("lio.hotel-search.driver")
                if canOpenL2 {
                    Button {
                        l2CheckoutTarget = offer
                    } label: {
                        Label(language.text("Reserve in-app", "站内预占"), systemImage: "lock.shield")
                            .labelStyle(.titleAndIcon)
                    }
                    .buttonStyle(LioPrimaryButtonStyle())
                    .accessibilityLabel(language.text("Reserve with supplier payment container", "通过供应商托管支付站内预占"))
                    .accessibilityIdentifier("lio.hotel-search.book-l2")
                } else {
                    Button {
                        Task { await book(offer) }
                    } label: {
                        Label(language.text("Book", "去预订"), systemImage: "arrow.up.right")
                            .labelStyle(.titleAndIcon)
                    }
                    .buttonStyle(LioPrimaryButtonStyle())
                    .accessibilityLabel(language.text("Book on Trip.com", "去 Trip.com 预订"))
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
                        language.text("Preview L2 booking", "预览 L2 预订"),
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
                    Label(saved ? language.text("Saved as my hotel", "已设为我的酒店")
                                : language.text("Set as my hotel", "设为我的酒店"),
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
        language.text("Not saved. Try again.", "没能保存，请再试一次。")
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
            AccessibilityNotification.Announcement(language.text("Saved as my hotel", "已设为我的酒店")).post()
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
        bookingNotice = language.text("Couldn’t open Trip.com. Try again.", "暂时无法打开 Trip.com，请重试。")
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
