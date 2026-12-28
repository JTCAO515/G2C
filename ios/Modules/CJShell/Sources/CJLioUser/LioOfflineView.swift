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
        let canvasStore = LioTripCanvasStore(
            directory: LioTripHomeStore.storageDirectory(inMessageDirectory: messageDirectory),
            isCurrent: isCurrent
        )
        var trips = LioOfflineTrips()
        var candidates: [LioRoadbook] = []
        do {
            candidates = try store.load().map { plan in
                LioRoadbook(savedPlan: plan, canvas: try? canvasStore.canvas(for: plan.tripID))
            }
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
        guard let savedAt = savedTimes[book.route] else {
            return switch language {
            case .english: "Saved trip on this phone"
            case .chinese: "本机已保存行程"
            case .french: "Voyage enregistré sur ce téléphone"
            case .japanese: "この端末に保存された旅行"
            case .russian: "Поездка, сохранённая на этом телефоне"
            case .spanish: "Viaje guardado en este teléfono"
            case .korean: "이 기기에 저장된 여행"
            case .german: "Auf diesem iPhone gespeicherte Reise"
            }
        }
        let stamp = savedAt.formatted(.dateTime.year().month().day().hour().minute()
            .locale(language.locale))
        return switch language {
        case .english: "Roadbook saved on this phone · \(stamp)"
        case .chinese: "本机路书 · 保存于 \(stamp)"
        case .french: "Carnet de route enregistré sur ce téléphone · \(stamp)"
        case .japanese: "この端末のロードブック · 保存日時 \(stamp)"
        case .russian: "Дорожная книга на этом телефоне · \(stamp)"
        case .spanish: "Cuaderno guardado en este teléfono · \(stamp)"
        case .korean: "이 기기의 로드북 · 저장됨 \(stamp)"
        case .german: "Roadbook auf diesem iPhone · \(stamp)"
        }
    }

    func notice(_ language: LioLanguage) -> String? {
        if plansUnreadable {
            if books.isEmpty {
                return switch language {
                case .english: "Couldn’t read saved trips on this phone. No trips are available to view right now."
                case .chinese: "本机保存的行程打不开。当前没有可查看的行程。"
                case .french: "Impossible d’ouvrir les voyages enregistrés sur ce téléphone. Aucun voyage n’est disponible pour le moment."
                case .japanese: "この端末に保存された旅行を開けません。今表示できる旅行はありません。"
                case .russian: "Не удалось открыть сохранённые поездки на этом телефоне. Сейчас нет доступных поездок."
                case .spanish: "No se pudieron abrir los viajes guardados en este teléfono. No hay viajes disponibles ahora."
                case .korean: "이 기기에 저장된 여행을 열 수 없습니다. 현재 볼 수 있는 여행이 없습니다."
                case .german: "Gespeicherte Reisen auf diesem iPhone konnten nicht geöffnet werden. Derzeit sind keine Reisen verfügbar."
                }
            }
            return switch language {
            case .english: "Couldn’t read saved trips on this phone. You can still view roadbooks in “Trips on this phone”."
            case .chinese: "本机保存的行程打不开。仍可在「本机行程」查看路书。"
            case .french: "Impossible d’ouvrir les voyages enregistrés sur ce téléphone. Vous pouvez toujours consulter les carnets dans « Voyages sur ce téléphone »."
            case .japanese: "この端末に保存された旅行を開けません。「この端末の旅行」でロードブックを表示できます。"
            case .russian: "Не удалось открыть сохранённые поездки на этом телефоне. Дорожные книги по-прежнему доступны в разделе «Поездки на этом телефоне»."
            case .spanish: "No se pudieron abrir los viajes guardados en este teléfono. Aún puedes ver los cuadernos en «Viajes en este teléfono»."
            case .korean: "이 기기에 저장된 여행을 열 수 없습니다. ‘이 기기의 여행’에서 로드북을 계속 볼 수 있습니다."
            case .german: "Gespeicherte Reisen auf diesem iPhone konnten nicht geöffnet werden. Roadbooks findest du weiterhin unter „Reisen auf diesem iPhone“."
            }
        }
        // The roadbook store skips unreadable files, so an empty result only tells us what's available.
        if books.isEmpty {
            return switch language {
            case .english: "No trips are available to view on this phone."
            case .chinese: "这台手机上暂无可查看的行程。"
            case .french: "Aucun voyage n’est disponible sur ce téléphone."
            case .japanese: "この端末で表示できる旅行はありません。"
            case .russian: "На этом телефоне пока нет доступных поездок."
            case .spanish: "No hay viajes disponibles para ver en este teléfono."
            case .korean: "이 기기에서 볼 수 있는 여행이 없습니다."
            case .german: "Auf diesem iPhone sind keine Reisen verfügbar."
            }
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

enum LioOfflineCopy {
    static func intro(_ l: LioLanguage) -> String {
        switch l {
        case .english: "You’re viewing copies on this phone. Sync with the server hasn’t been verified."
        case .chinese: "这里显示的是这台手机上的副本，尚未确认是否已与服务器同步。"
        case .french: "Vous consultez des copies sur ce téléphone. La synchronisation avec le serveur n’a pas été confirmée."
        case .japanese: "この端末にあるコピーを表示しています。サーバーとの同期はまだ確かめられていません。"
        case .russian: "Вы просматриваете копии на этом телефоне. Синхронизация с сервером не подтверждена."
        case .spanish: "Estás viendo copias en este teléfono. No se ha confirmado la sincronización con el servidor."
        case .korean: "이 기기에 저장된 사본을 보고 있습니다. 서버와의 동기화는 아직 확인되지 않았습니다."
        case .german: "Du siehst Kopien auf diesem iPhone. Die Synchronisierung mit dem Server wurde noch nicht bestätigt."
        }
    }
    static func title(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Offline"
        case .chinese: "离线查看"
        case .french: "Hors ligne"
        case .japanese: "オフライン"
        case .russian: "Офлайн"
        case .spanish: "Sin conexión"
        case .korean: "오프라인"
        case .german: "Offline"
        }
    }
    static func close(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Close"
        case .chinese: "关闭"
        case .french: "Fermer"
        case .japanese: "閉じる"
        case .russian: "Закрыть"
        case .spanish: "Cerrar"
        case .korean: "닫기"
        case .german: "Schließen"
        }
    }
    static func today(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Today"
        case .chinese: "今天"
        case .french: "Aujourd’hui"
        case .japanese: "今日"
        case .russian: "Сегодня"
        case .spanish: "Hoy"
        case .korean: "오늘"
        case .german: "Heute"
        }
    }
    static func noToday(_ l: LioLanguage) -> String {
        switch l {
        case .english: "No saved trip has a day dated today among the trips available on this phone."
        case .chinese: "本机可查看的行程里没有今天的安排。"
        case .french: "Aucun voyage disponible sur ce téléphone n’a de journée prévue aujourd’hui."
        case .japanese: "この端末で表示できる旅行に、今日の予定はありません。"
        case .russian: "Среди поездок на этом телефоне нет планов на сегодня."
        case .spanish: "Ningún viaje disponible en este teléfono tiene un día para hoy."
        case .korean: "이 기기에서 볼 수 있는 여행에 오늘 일정이 없습니다."
        case .german: "Keine der auf diesem iPhone verfügbaren Reisen enthält einen Tag für heute."
        }
    }
    static func showDriver(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Show the driver"
        case .chinese: "给司机看"
        case .french: "Montrer au chauffeur"
        case .japanese: "運転手に見せる"
        case .russian: "Показать водителю"
        case .spanish: "Mostrar al conductor"
        case .korean: "기사님께 보여주기"
        case .german: "Dem Fahrer zeigen"
        }
    }
    static func yourHotel(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Your hotel"
        case .chinese: "我住的酒店"
        case .french: "Votre hôtel"
        case .japanese: "宿泊ホテル"
        case .russian: "Ваш отель"
        case .spanish: "Tu hotel"
        case .korean: "숙소 호텔"
        case .german: "Dein Hotel"
        }
    }
    static func room(_ value: String, _ l: LioLanguage) -> String {
        switch l {
        case .english: "Room \(value)"
        case .chinese: "房间号 \(value)"
        case .french: "Chambre \(value)"
        case .japanese: "部屋番号 \(value)"
        case .russian: "Номер \(value)"
        case .spanish: "Habitación \(value)"
        case .korean: "객실 \(value)"
        case .german: "Zimmer \(value)"
        }
    }
    static func phone(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Phone"
        case .chinese: "酒店电话"
        case .french: "Téléphone"
        case .japanese: "電話番号"
        case .russian: "Телефон"
        case .spanish: "Teléfono"
        case .korean: "전화번호"
        case .german: "Telefon"
        }
    }
    static func optional(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Optional"
        case .chinese: "选填"
        case .french: "Facultatif"
        case .japanese: "任意"
        case .russian: "Необязательно"
        case .spanish: "Opcional"
        case .korean: "선택 사항"
        case .german: "Optional"
        }
    }
    static func hotelPhoneLabel(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Hotel phone, optional"
        case .chinese: "酒店电话，选填"
        case .french: "Téléphone de l’hôtel, facultatif"
        case .japanese: "ホテルの電話番号、任意"
        case .russian: "Телефон отеля, необязательно"
        case .spanish: "Teléfono del hotel, opcional"
        case .korean: "호텔 전화번호, 선택 사항"
        case .german: "Hoteltelefon, optional"
        }
    }
    static func callHotel(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Call the hotel"
        case .chinese: "给酒店打电话"
        case .french: "Appeler l’hôtel"
        case .japanese: "ホテルに電話する"
        case .russian: "Позвонить в отель"
        case .spanish: "Llamar al hotel"
        case .korean: "호텔에 전화하기"
        case .german: "Hotel anrufen"
        }
    }
    static func hotelUnreadable(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Couldn’t read hotel details on this phone."
        case .chinese: "本机保存的酒店信息打不开。"
        case .french: "Impossible d’ouvrir les détails de l’hôtel sur ce téléphone."
        case .japanese: "この端末に保存されたホテル情報を開けません。"
        case .russian: "Не удалось открыть данные об отеле на этом телефоне."
        case .spanish: "No se pudieron abrir los datos del hotel en este teléfono."
        case .korean: "이 기기에 저장된 호텔 정보를 열 수 없습니다."
        case .german: "Hoteldaten auf diesem iPhone konnten nicht geöffnet werden."
        }
    }
    static func noHotel(_ l: LioLanguage) -> String {
        switch l {
        case .english: "No hotel details available on this phone."
        case .chinese: "本机暂无可查看的酒店信息。"
        case .french: "Aucun détail d’hôtel disponible sur ce téléphone."
        case .japanese: "この端末に表示できるホテル情報はありません。"
        case .russian: "На этом телефоне нет данных об отеле."
        case .spanish: "No hay datos del hotel disponibles en este teléfono."
        case .korean: "이 기기에서 볼 수 있는 호텔 정보가 없습니다."
        case .german: "Auf diesem iPhone sind keine Hoteldaten verfügbar."
        }
    }
    static func showCards(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Show cards"
        case .chinese: "出示卡"
        case .french: "Cartes à montrer"
        case .japanese: "見せるカード"
        case .russian: "Карточки для показа"
        case .spanish: "Tarjetas para mostrar"
        case .korean: "보여주기 카드"
        case .german: "Zeigekarten"
        }
    }
    static func helpNumbers(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Emergency and embassy numbers"
        case .chinese: "紧急电话和使馆电话"
        case .french: "Numéros d’urgence et ambassades"
        case .japanese: "緊急連絡先と大使館の電話番号"
        case .russian: "Экстренные службы и посольства"
        case .spanish: "Teléfonos de emergencia y embajadas"
        case .korean: "긴급 전화 및 대사관 번호"
        case .german: "Notruf- und Botschaftsnummern"
        }
    }
    static func tripsOnPhone(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Trips on this phone"
        case .chinese: "本机行程"
        case .french: "Voyages sur ce téléphone"
        case .japanese: "この端末の旅行"
        case .russian: "Поездки на этом телефоне"
        case .spanish: "Viajes en este teléfono"
        case .korean: "이 기기의 여행"
        case .german: "Reisen auf diesem iPhone"
        }
    }
    static func translateOnPhone(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Translate on this phone"
        case .chinese: "本机翻译"
        case .french: "Traduire sur ce téléphone"
        case .japanese: "この端末で翻訳"
        case .russian: "Перевод на этом телефоне"
        case .spanish: "Traducir en este teléfono"
        case .korean: "이 기기에서 번역"
        case .german: "Auf diesem iPhone übersetzen"
        }
    }
    static func savePhoneFailed(_ l: LioLanguage) -> String {
        switch l {
        case .english: "The phone could not be kept on this phone."
        case .chinese: "电话没能保存在这台手机上。"
        case .french: "Le numéro n’a pas pu être enregistré sur ce téléphone."
        case .japanese: "電話番号をこの端末に保存できませんでした。"
        case .russian: "Не удалось сохранить номер на этом телефоне."
        case .spanish: "No se pudo guardar el número en este teléfono."
        case .korean: "전화번호를 이 기기에 저장하지 못했습니다."
        case .german: "Die Telefonnummer konnte auf diesem iPhone nicht gespeichert werden."
        }
    }
    static func entryBanner(_ l: LioLanguage) -> String {
        switch l {
        case .english: "View trips, show cards and phone numbers available offline."
        case .chinese: "查看本机可用的行程、出示卡和电话。"
        case .french: "Consultez les voyages, cartes et numéros disponibles hors ligne."
        case .japanese: "オフラインで見られる旅行、カード、電話番号を表示します。"
        case .russian: "Посмотрите поездки, карточки и телефоны, доступные офлайн."
        case .spanish: "Consulta viajes, tarjetas y teléfonos disponibles sin conexión."
        case .korean: "오프라인에서 볼 수 있는 여행, 카드, 전화번호를 확인하세요."
        case .german: "Offline verfügbare Reisen, Zeigekarten und Telefonnummern ansehen."
        }
    }
    static func open(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Open"
        case .chinese: "打开"
        case .french: "Ouvrir"
        case .japanese: "開く"
        case .russian: "Открыть"
        case .spanish: "Abrir"
        case .korean: "열기"
        case .german: "Öffnen"
        }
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
    @Environment(\.lioReturnHotelModel) private var returnHotelModel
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
                    Text(LioOfflineCopy.intro(language))
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.offline.intro")
                    Text(LioRoadbookOfflineCopy.coldLaunchBoundary(language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.offline.cold-launch-boundary")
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
            .navigationTitle(LioOfflineCopy.title(language))
            .navigationBarTitleDisplayMode(.inline)
            .accessibilityIdentifier("lio.offline")
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(LioOfflineCopy.close(language), action: close)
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
            Label(LioOfflineCopy.today(language), systemImage: "calendar").font(.headline)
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
                Text(LioOfflineCopy.noToday(language))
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
                if language != .chinese, stop.place.nameEN != stop.place.nameZH { Text(stop.place.nameEN).font(.subheadline) }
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
            .accessibilityLabel(LioOfflineCopy.showDriver(language))
        }
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("lio.offline.stop.\(stop.id)")
    }

    @ViewBuilder private var hotelCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Label(LioOfflineCopy.yourHotel(language), systemImage: "bed.double").font(.headline)
                .accessibilityAddTraits(.isHeader)
            if let hotel {
                Text(hotel.place.nameZH).lioTypeface(.hanziTitle, text: hotel.place.nameZH)
                    .accessibilityIdentifier("lio.offline.hotel.name")
                if let address = hotel.place.address(in: language) {
                    Text(address).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                }
                if let room = hotel.roomNumber {
                    Text(LioOfflineCopy.room(room, language)).font(.subheadline)
                }
                Text(LioOfflineCopy.phone(language))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityHidden(true)
                TextField(LioOfflineCopy.optional(language), text: $phone,
                          axis: dynamicTypeSize > .large ? .vertical : .horizontal)
                    .keyboardType(.phonePad)
                    .textContentType(.telephoneNumber)
                    .textFieldStyle(.roundedBorder)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, minHeight: 44)
                    .onChange(of: phone) { _, value in savePhone(value) }
                    .accessibilityLabel(LioOfflineCopy.hotelPhoneLabel(language))
                    .accessibilityIdentifier("lio.offline.hotel.phone")
                if let url = hotel.dialURL {
                    Link(destination: url) {
                        Label(LioOfflineCopy.callHotel(language), systemImage: "phone.fill")
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .buttonStyle(LioSecondaryButtonStyle())
                    .accessibilityIdentifier("lio.offline.hotel.call")
                }
                Button {
                    driverSign = DriverSign(nameZH: hotel.place.nameZH, nameEN: hotel.place.nameEN,
                                            addressZH: hotel.place.addressZH, requestZH: LioStayHotel.driverRequestZH)
                } label: {
                    Label(LioOfflineCopy.showDriver(language), systemImage: "text.viewfinder")
                }
                .buttonStyle(LioSecondaryButtonStyle())
                .accessibilityIdentifier("lio.offline.hotel.driver")
            } else if loaded {
                Text(hotelUnreadable
                     ? LioOfflineCopy.hotelUnreadable(language)
                     : LioOfflineCopy.noHotel(language))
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
            link(LioOfflineCopy.showCards(language), symbol: "person.text.rectangle", id: "lio.offline.show-cards") {
                LioShowCardsView(language: language, hotel: hotel, detailsStore: account.detailsStore, readOnly: true)
            }
            Divider().padding(.leading, LioTheme.Spacing.md)
            link(LioOfflineCopy.helpNumbers(language), symbol: "phone.badge.waveform",
                 id: "lio.offline.help") {
                LioLocalSupportView(language: language)
            }
            Divider().padding(.leading, LioTheme.Spacing.md)
            link(LioOfflineCopy.tripsOnPhone(language), symbol: "book.closed", id: "lio.offline.trips") {
                LioOfflineTripList(language: language, trips: trips)
            }
            if account.allowsTranslation {
                Divider().padding(.leading, LioTheme.Spacing.md)
                link(LioOfflineCopy.translateOnPhone(language), symbol: "character.bubble",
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
            .padding(.vertical, 6)
            .frame(maxWidth: .infinity, minHeight: 56, alignment: .leading)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier(id)
    }

    /// The one write here (#2854): the hotel's phone, into this account's folder only.
    /// Audit P1-09: re-read the latest stored hotel before merging `phone` so a stale snapshot never wipes room/address
    /// or resurrects a hotel that was removed elsewhere.
    private func savePhone(_ value: String) {
        guard hotel != nil else { return }
        do {
            guard let latest = try account.hotelStore.load(requiresReadableArchive: true) else {
                self.hotel = nil
                phone = ""
                returnHotelModel?.reload()
                notice = LioOfflineCopy.noHotel(language)
                return
            }
            let updated = latest.with(roomNumber: latest.roomNumber, phone: value)
            guard updated != latest else {
                self.hotel = latest
                notice = nil
                return
            }
            try account.hotelStore.save(updated)
            self.hotel = updated
            returnHotelModel?.reload()
            notice = nil
        } catch {
            notice = LioOfflineCopy.savePhoneFailed(language)
        }
    }
}

/// The way into the offline view, shown only while the saved sign-in can't be reached (#2854).
public struct LioOfflineEntry: View {
    let language: LioLanguage
    let open: () -> Void
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency

    public init(language: LioLanguage, open: @escaping () -> Void) {
        self.language = language
        self.open = open
    }

    public var body: some View {
        Button(action: open) {
            HStack(spacing: LioTheme.Spacing.sm) {
                Image(systemName: "wifi.slash").accessibilityHidden(true)
                Text(LioOfflineCopy.entryBanner(language))
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
                Text(LioOfflineCopy.open(language)).font(.subheadline.weight(.semibold))
            }
            .font(.subheadline)
            .foregroundStyle(LioTheme.ink)
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.vertical, LioTheme.Spacing.sm)
            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
            .background {
                if reduceTransparency {
                    LioTheme.surface
                } else {
                    Rectangle().fill(.regularMaterial)
                }
            }
            .overlay(alignment: .bottom) {
                if reduceTransparency {
                    Rectangle()
                        .fill(LioTheme.hairline)
                        .frame(height: LioTheme.outlineWidth)
                        .allowsHitTesting(false)
                }
            }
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
        .navigationTitle(LioOfflineCopy.tripsOnPhone(language))
        .navigationBarTitleDisplayMode(.inline)
        .accessibilityIdentifier("lio.offline.trip-list")
    }
}
#endif
