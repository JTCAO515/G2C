import Foundation

/// #2854 (A-10): one account's folder on this device, for the offline view. Opened only when the account could not
/// be reached (never when the server refused it); nothing here signs in or contacts a server.
public struct LioOfflineAccount {
    public let messageDirectory: URL
    /// The account, for its passport nationality (the embassy on the help page).
    public let accountID: String
    /// Still the account the App could not reach; false once the person signs out or another account starts.
    public let isCurrent: @MainActor () -> Bool
    /// When the saved sign-in expires: the offline view closes then, even with nothing else changing.
    public let availableUntil: Date?

    public init(messageDirectory: URL, accountID: String, availableUntil: Date? = nil,
                isCurrent: @escaping @MainActor () -> Bool) {
        self.messageDirectory = messageDirectory
        self.accountID = accountID
        self.availableUntil = availableUntil
        self.isCurrent = isCurrent
    }

    /// Only the hotel's phone is ever written, and only into this folder.
    @MainActor var hotelStore: LioReturnHotelStore {
        LioReturnHotelStore(directory: LioReturnHotelStore.storageDirectory(inMessageDirectory: messageDirectory),
                            isCurrent: isCurrent)
    }

    @MainActor var detailsStore: LioShowCardDetailsStore {
        LioShowCardDetailsStore(directory: LioShowCardDetailsStore.storageDirectory(inMessageDirectory: messageDirectory),
                                isCurrent: isCurrent)
    }

    /// Saved trips and kept roadbook copies, read once. Only a matching route inherits a kept timestamp.
    @MainActor func roadbooks(language: LioLanguage) -> [LioRoadbook] {
        offlineTrips(language: language).books
    }

    @MainActor func offlineTrips(language: LioLanguage) -> LioOfflineTrips {
        guard isCurrent() else { return LioOfflineTrips() }
        let store = LioSavedPlans(directory: LioSavedPlans.storageDirectory(inMessageDirectory: messageDirectory),
                                  isCurrent: isCurrent)
        var trips = LioOfflineTrips()
        var candidates: [LioRoadbook] = []
        do {
            candidates = try store.load().map { LioRoadbook(savedPlan: $0) }
        } catch {
            trips.plansUnreadable = true
        }
        let kept = LioRoadbookStore(directory: LioAccountFolders.roadbooks(inMessageDirectory: messageDirectory),
                                    isCurrent: isCurrent).load()
        guard isCurrent() else { return LioOfflineTrips() }
        trips.savedTimes = Dictionary(kept.map { ($0.route, $0.createdAt) }, uniquingKeysWith: max)
        trips.books = LioRoadbook.library(kept: kept, candidates: candidates, language: language)
            .filter { $0.source != .template }
        return trips
    }

    /// Translation on the phone follows the AI processing choice, as the privacy policy says (E1, #2854).
    @MainActor var allowsTranslation: Bool {
        // Read only: an account with no file yet is on the default, AI processing on (see `LioConsent.forSignedIn`); a file
        // that can't be read leaves the account unagreed, as on the home screen.
        let store = LioConsentStore(directory: LioConsentStore.storageDirectory(inMessageDirectory: messageDirectory))
        return !store.hasFile || LioConsent(store: store).aiProcessing
    }
}

struct LioOfflineTrips {
    var books: [LioRoadbook] = []
    fileprivate var savedTimes: [LioRoadbook.Route: Date] = [:]
    var keptIDs: Set<String> { Set(books.filter { savedTimes[$0.route] != nil }.map(\.id)) }
    var plansUnreadable = false

    func source(_ book: LioRoadbook, _ language: LioLanguage) -> String {
        // For a converted plan, createdAt is the time of reading, not the time of saving.
        guard let savedAt = savedTimes[book.route] else { return language.text("Saved trip on this phone", "本机已保存行程") }
        let stamp = savedAt.formatted(.dateTime.year().month().day().hour().minute()
            .locale(Locale(identifier: language == .chinese ? "zh_CN" : "en_US")))
        return language.text("Roadbook saved on this phone · \(stamp)", "本机路书 · 保存于 \(stamp)")
    }

    func notice(_ language: LioLanguage) -> String? {
        if plansUnreadable {
            if books.isEmpty {
                return language.text("Couldn’t read saved trips on this phone. No trips are available to view right now.",
                                     "本机保存的行程打不开。当前没有可查看的行程。")
            }
            return language.text("Couldn’t read saved trips on this phone. You can still view roadbooks in “Trips on this phone”.",
                                 "本机保存的行程打不开。仍可在「本机行程」查看路书。")
        }
        // The roadbook store skips unreadable files, so an empty result only tells us what's available.
        if books.isEmpty {
            return language.text("No trips are available to view on this phone.", "这台手机上暂无可查看的行程。")
        }
        return nil
    }
}

#if DEBUG
/// The offline view's acceptance fixture (#2854): a trip with a stop today, a hotel with its phone, and a name on the
/// show cards, written into one account's folder the way the App itself saves them.
public enum LioOfflineFixture {
    public static let stopName = "故宫博物院"
    public static let bookingName = "SYNTHETIC OFFLINE"

    @MainActor public static func seed(messageDirectory: URL, today: Date = .now) throws {
        let parts = LioOfflineToday.beijing.dateComponents([.year, .month, .day], from: today)
        let date = String(format: "%04d-%02d-%02d", parts.year ?? 2026, parts.month ?? 1, parts.day ?? 1)
        let place = LioRichItinerary.Place(nameZH: stopName, nameEN: "The Palace Museum", address: "北京市东城区景山前街4号",
                                           matched: true, point: nil)
        let itinerary = LioRichItinerary(title: "北京", undated: false, days: [
            .init(number: 1, date: date, theme: "", area: "", stops: [
                .init(id: "offline-stop-1", kind: .unspecified, text: "", time: "09:00", place: place, note: nil, tip: nil),
            ], legs: []),
        ], lodgingArea: "", hotels: [])
        try LioSavedPlans(directory: LioSavedPlans.storageDirectory(inMessageDirectory: messageDirectory), isCurrent: { true })
            .save(LioPlanSummary(tripID: "offline-fixture", tripVersion: 1, source: .chat, startDate: date, itinerary: itinerary))
        let hotel = LioTaxiPlace(nameZH: "北京王府井希尔顿酒店", nameEN: "Hilton Beijing Wangfujing",
                                 addressZH: "北京市东城区王府井东街8号", addressEN: "8 Wangfujing East St",
                                 coordinate: .init(latitude: 39.9139, longitude: 116.4143, referenceSystem: .gcj02))
        try LioReturnHotelStore(directory: LioReturnHotelStore.storageDirectory(inMessageDirectory: messageDirectory),
                                isCurrent: { true })
            .save(LioStayHotel(place: hotel, roomNumber: "1208", phone: "010 6512 8899", source: .manual))
        var details = LioShowCardDetails(); details.bookingName = bookingName
        try LioShowCardDetailsStore(directory: LioShowCardDetailsStore.storageDirectory(inMessageDirectory: messageDirectory),
                                    isCurrent: { true }).save(details)
    }
}
#endif

/// Today's day in the saved trips: the first roadbook with a day dated today, in the phone's calendar.
struct LioOfflineToday: Equatable {
    let roadbookID: String
    let title: String
    let day: LioRichItinerary.Day

    /// Trips are dated in China, so "today" is the day in Beijing, as on the trip home, whatever the phone's zone.
    static var beijing: Calendar {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "Asia/Shanghai")!
        return calendar
    }

    static func find(in books: [LioRoadbook], today: Date = .now, calendar: Calendar = beijing,
                     language: LioLanguage) -> LioOfflineToday? {
        let parts = calendar.dateComponents([.year, .month, .day], from: today)
        guard let year = parts.year, let month = parts.month, let day = parts.day else { return nil }
        let key = String(format: "%04d-%02d-%02d", year, month, day)
        for book in books where !book.itinerary.undated {
            if let match = book.itinerary.days.first(where: { $0.date == key }) {
                return LioOfflineToday(roadbookID: book.id, title: book.coverTitle(language), day: match)
            }
        }
        return nil
    }
}

#if os(iOS)
import SwiftUI

/// #2854 (A-10): what is on this phone for the account, without a connection: today's trip, the hotel (with its phone),
/// the show cards, local help numbers, and translation on the phone. Read only, except the hotel's phone.
public struct LioOfflineView: View {
    let language: LioLanguage
    let account: LioOfflineAccount
    let close: () -> Void
    @State private var trips = LioOfflineTrips()
    @State private var hotelUnreadable = false
    @State private var hotel: LioStayHotel?
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize
    @State private var phone = ""
    @State private var notice: String?
    @State private var driverSign: DriverSign?
    @State private var loaded = false
    @State private var nationality: LioNationalityStore

    private struct DriverSign: Identifiable {
        let id = UUID()
        let nameZH: String
        let nameEN: String?
        let addressZH: String?
        let requestZH: String?
    }

    public init(language: LioLanguage, account: LioOfflineAccount, close: @escaping () -> Void) {
        self.language = language
        self.account = account
        self.close = close
        _nationality = State(initialValue: .readOnly(account: account.accountID))
    }

    public var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.lg) {
                    Text(language.text("You’re viewing copies on this phone. Sync with the server hasn’t been verified.",
                                       "这里显示的是这台手机上的副本，尚未确认是否已与服务器同步。"))
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.offline.intro")
                    if loaded { todayCard }
                    hotelCard
                    links
                    if let notice {
                        Text(notice).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                    }
                }
                .padding(LioTheme.Spacing.md)
            }
            .lioPageCanvas()
            .foregroundStyle(LioTheme.ink)
            .navigationTitle(language.text("Offline", "离线查看"))
            .navigationBarTitleDisplayMode(.inline)
            .accessibilityIdentifier("lio.offline")
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(language.text("Close", "关闭"), action: close)
                        .tint(LioTheme.ink)
                        .accessibilityIdentifier("lio.offline.close")
                }
            }
        }
        .tint(LioTheme.vermilion)
        .environment(\.lioNationality, nationality)
        .task(id: account.availableUntil) {
            // The saved sign-in expiring is not an event the App hears of: close the view at that moment.
            guard let until = account.availableUntil else { return }
            let wait = until.timeIntervalSinceNow
            if wait > 0 { try? await Task.sleep(for: .seconds(wait)) }
            guard !Task.isCancelled else { return }
            close()
        }
        .task {
            guard !loaded else { return }
            loaded = true
            guard account.isCurrent() else { close(); return }
            trips = account.offlineTrips(language: language)
            do {
                hotel = try account.hotelStore.load()
                phone = hotel?.phone ?? ""
            } catch {
                hotelUnreadable = true
            }
        }
        .sheet(item: $driverSign) { sign in
            LioDriverSign(language: language, nameZH: sign.nameZH, nameEN: sign.nameEN, addressZH: sign.addressZH,
                          requestZH: sign.requestZH, identifierPrefix: "lio.offline.driver-sign")
        }
    }

    @ViewBuilder private var todayCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Label(language.text("Today", "今天"), systemImage: "calendar").font(.headline)
                .accessibilityIdentifier("lio.offline.today")
                .accessibilityAddTraits(.isHeader)
            if trips.plansUnreadable, let message = trips.notice(language) {
                Text(message).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.offline.trips.notice")
            }
            if let today = LioOfflineToday.find(in: trips.books, language: language) {
                Text(today.title).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                if let book = trips.books.first(where: { $0.id == today.roadbookID }) {
                    Text(trips.source(book, language)).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.offline.today.source")
                }
                ForEach(today.day.stops) { stop in
                    stopRow(stop)
                }
            } else if !trips.plansUnreadable {
                Text(language.text("No saved trip has a day dated today among the trips available on this phone.",
                                   "本机可查看的行程里没有今天的安排。"))
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.offline.today.none")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private func stopRow(_ stop: LioRichItinerary.Stop) -> some View {
        HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
            VStack(alignment: .leading, spacing: 2) {
                if let time = stop.time { Text(time).font(.caption).foregroundStyle(LioTheme.inkSecondary) }
                Text(stop.place.nameZH).font(.body.weight(.semibold))
                if language == .english, stop.place.nameEN != stop.place.nameZH { Text(stop.place.nameEN).font(.subheadline) }
                if let address = stop.place.address {
                    Text(address).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                }
            }
            Spacer(minLength: 0)
            Button {
                driverSign = DriverSign(nameZH: stop.place.nameZH, nameEN: stop.place.nameEN,
                                        addressZH: stop.place.driverAddress, requestZH: nil)
            } label: {
                Image(systemName: "text.viewfinder").frame(minWidth: 44, minHeight: 44)
            }
            .accessibilityLabel(language.text("Show the driver", "给司机看"))
        }
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("lio.offline.stop.\(stop.id)")
    }

    @ViewBuilder private var hotelCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Label(language.text("Your hotel", "我住的酒店"), systemImage: "bed.double").font(.headline)
                .accessibilityAddTraits(.isHeader)
            if let hotel {
                Text(hotel.place.nameZH).lioTypeface(.hanziTitle, text: hotel.place.nameZH)
                    .accessibilityIdentifier("lio.offline.hotel.name")
                if let address = hotel.place.address(in: language) {
                    Text(address).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                }
                if let room = hotel.roomNumber {
                    Text(language.text("Room \(room)", "房间号 \(room)")).font(.subheadline)
                }
                Text(language.text("Phone", "酒店电话"))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityHidden(true)
                TextField(language.text("Optional", "选填"), text: $phone,
                          axis: dynamicTypeSize > .large ? .vertical : .horizontal)
                    .keyboardType(.phonePad)
                    .textContentType(.telephoneNumber)
                    .textFieldStyle(.roundedBorder)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, minHeight: 44)
                    .onChange(of: phone) { _, value in savePhone(value) }
                    .accessibilityLabel(language.text("Hotel phone, optional", "酒店电话，选填"))
                    .accessibilityIdentifier("lio.offline.hotel.phone")
                if let url = hotel.dialURL {
                    Link(destination: url) {
                        Label(language.text("Call the hotel", "给酒店打电话"), systemImage: "phone.fill")
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .buttonStyle(LioSecondaryButtonStyle())
                    .accessibilityIdentifier("lio.offline.hotel.call")
                }
                Button {
                    driverSign = DriverSign(nameZH: hotel.place.nameZH, nameEN: hotel.place.nameEN,
                                            addressZH: hotel.place.addressZH, requestZH: LioStayHotel.driverRequestZH)
                } label: {
                    Label(language.text("Show the driver", "给司机看"), systemImage: "text.viewfinder")
                }
                .buttonStyle(LioSecondaryButtonStyle())
                .accessibilityIdentifier("lio.offline.hotel.driver")
            } else if loaded {
                Text(hotelUnreadable
                     ? language.text("Couldn’t read hotel details on this phone.", "本机保存的酒店信息打不开。")
                     : language.text("No hotel details available on this phone.", "本机暂无可查看的酒店信息。"))
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private var links: some View {
        VStack(spacing: 0) {
            link(language.text("Show cards", "出示卡"), symbol: "person.text.rectangle", id: "lio.offline.show-cards") {
                LioShowCardsView(language: language, hotel: hotel, detailsStore: account.detailsStore, readOnly: true)
            }
            Divider().padding(.leading, LioTheme.Spacing.md)
            link(language.text("Emergency and embassy numbers", "紧急电话和使馆电话"), symbol: "phone.badge.waveform",
                 id: "lio.offline.help") {
                LioLocalSupportView(language: language)
            }
            Divider().padding(.leading, LioTheme.Spacing.md)
            link(language.text("Trips on this phone", "本机行程"), symbol: "book.closed", id: "lio.offline.trips") {
                LioOfflineTripList(language: language, trips: trips)
            }
            if account.allowsTranslation {
                Divider().padding(.leading, LioTheme.Spacing.md)
                link(language.text("Translate on this phone", "本机翻译"), symbol: "character.bubble",
                     id: "lio.offline.translate") {
                    LioTextTranslationView(language: language, history: nil, enabled: true, isCurrent: account.isCurrent,
                                           relay: nil, onPhoneOnly: true)
                }
            }
        }
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private func link<Destination: View>(_ title: String, symbol: String, id: String,
                                         @ViewBuilder destination: @escaping () -> Destination) -> some View {
        NavigationLink(destination: destination) {
            HStack(spacing: LioTheme.Spacing.sm) {
                Image(systemName: symbol).foregroundStyle(LioTheme.porcelain).accessibilityHidden(true)
                Text(title).fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
                Image(systemName: "chevron.right").font(.footnote.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary).accessibilityHidden(true)
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, minHeight: 56, alignment: .leading)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier(id)
    }

    /// The one write here (#2854): the hotel's phone, into this account's folder only.
    private func savePhone(_ value: String) {
        guard let hotel else { return }
        let updated = hotel.with(roomNumber: hotel.roomNumber, phone: value)
        guard updated != hotel else { return }
        do {
            try account.hotelStore.save(updated)
            self.hotel = updated
            notice = nil
        } catch {
            notice = language.text("The phone could not be kept on this phone.", "电话没能保存在这台手机上。")
        }
    }
}

/// The way into the offline view, shown only while the saved sign-in can't be reached (#2854).
public struct LioOfflineEntry: View {
    let language: LioLanguage
    let open: () -> Void

    public init(language: LioLanguage, open: @escaping () -> Void) {
        self.language = language
        self.open = open
    }

    public var body: some View {
        Button(action: open) {
            HStack(spacing: LioTheme.Spacing.sm) {
                Image(systemName: "wifi.slash").accessibilityHidden(true)
                Text(language.text("View trips, show cards and phone numbers available offline.",
                                   "查看本机可用的行程、出示卡和电话。"))
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
                Text(language.text("Open", "打开")).font(.subheadline.weight(.semibold))
            }
            .font(.subheadline)
            .foregroundStyle(LioTheme.ink)
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.vertical, LioTheme.Spacing.sm)
            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
            .background(.regularMaterial)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("lio.offline.entry")
    }
}

/// The saved trips, day by day, read only (no saving, no place lookups).
struct LioOfflineTripList: View {
    let language: LioLanguage
    let trips: LioOfflineTrips

    var body: some View {
        List {
            if let message = trips.notice(language) {
                Text(message)
                    .foregroundStyle(LioTheme.inkSecondary)
            }
            ForEach(trips.books) { book in
                Section {
                    Text(trips.source(book, language)).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                    ForEach(book.itinerary.days) { day in
                        VStack(alignment: .leading, spacing: 4) {
                            Text(book.dayTitle(day, language)).font(.subheadline.weight(.semibold))
                            ForEach(day.stops) { stop in
                                VStack(alignment: .leading, spacing: 1) {
                                    Text(stop.place.displayName(language))
                                    if let address = stop.place.address {
                                        Text(address).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                                    }
                                }
                            }
                        }
                    }
                } header: {
                    Text(book.coverTitle(language))
                }
            }
        }
        .navigationTitle(language.text("Trips on this phone", "本机行程"))
        .navigationBarTitleDisplayMode(.inline)
        .accessibilityIdentifier("lio.offline.trip-list")
    }
}
#endif
