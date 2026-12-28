import Foundation
import SwiftUI
#if os(iOS)
import CJMessageHTTP
import UIKit
#endif

/// #1510: hotel search for the Tools tab (HOTEL.2 draft, #1508). The Hong Kong relay returns a list of
/// hotels; booking always happens on the partner site through a relay hand-off link. Nothing is booked
/// or paid in the app, and the partner's affiliate ID never reaches the app.

/// Layout choices for the hotel screen that depend on the text size.
enum LioHotelLayout {
    /// At accessibility sizes, labels go above their controls and the card buttons stack full width,
    /// so "Check-in" never breaks mid-word and "Show the driver" stays on one or two lines.
    static func stacksControls(at size: DynamicTypeSize) -> Bool { size.isAccessibilitySize }
}

/// Nightly price bands in yuan, matching the search form.
enum LioHotelPriceBand: String, CaseIterable, Identifiable, Sendable {
    case any, under300, from300to600, from600to1000, over1000

    struct Bounds: Equatable, Sendable {
        let min: Int?
        let max: Int?
    }

    var id: String { rawValue }

    var bounds: Bounds? {
        switch self {
        case .any: nil
        case .under300: Bounds(min: nil, max: 300)
        case .from300to600: Bounds(min: 300, max: 600)
        case .from600to1000: Bounds(min: 600, max: 1000)
        case .over1000: Bounds(min: 1000, max: nil)
        }
    }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .any:
            LioTripLocaleCopy.pick(
                language,
                en: "Any price",
                zh: "不限价格",
                fr: "Tous les prix",
                ja: "指定なし",
                ru: "Любая цена",
                es: "Cualquier precio",
                ko: "전체 가격",
                de: "Jeder Preis"
            )
        case .under300:
            LioTripLocaleCopy.pick(
                language,
                en: "Under ¥300",
                zh: "¥300 以下",
                fr: "Moins de ¥300",
                ja: "¥300 未満",
                ru: "До ¥300",
                es: "Menos de ¥300",
                ko: "¥300 미만",
                de: "Unter ¥300"
            )
        case .from300to600: "¥300–600"
        case .from600to1000: "¥600–1,000"
        case .over1000:
            LioTripLocaleCopy.pick(
                language,
                en: "Over ¥1,000",
                zh: "¥1,000 以上",
                fr: "Plus de ¥1,000",
                ja: "¥1,000 以上",
                ru: "От ¥1,000",
                es: "Más de ¥1,000",
                ko: "¥1,000 이상",
                de: "Über ¥1.000"
            )
        }
    }
}

/// A validated hotel search: city, an optional landmark or district, dates, guests and price band.
struct LioHotelQuery: Equatable, Sendable {
    enum Problem: Error, Equatable {
        case search(LioHotelSearch.Validation), invalidLandmark, stayTooLong, tooManyGuests, checkInPast

        func message(_ language: LioLanguage) -> String {
            switch self {
            case .search(.cityRequired):
                LioTripLocaleCopy.pick(
                    language,
                    en: "Enter a city to search for hotels.",
                    zh: "请输入城市再查找酒店。",
                    fr: "Saisissez une ville pour chercher des hôtels.",
                    ja: "ホテルを探す都市を入力してください。",
                    ru: "Введите город для поиска отелей.",
                    es: "Introduce una ciudad para buscar hoteles.",
                    ko: "호텔을 검색할 도시를 입력하세요.",
                    de: "Gib eine Stadt ein, um nach Hotels zu suchen."
                )
            case .search(.invalidCity):
                LioTripLocaleCopy.pick(
                    language,
                    en: "Enter a city name of up to 100 characters.",
                    zh: "请输入不超过 100 字的城市名称。",
                    fr: "Saisissez un nom de ville de 100 caractères maximum.",
                    ja: "都市名は100文字以内で入力してください。",
                    ru: "Введите название города длиной до 100 символов.",
                    es: "Introduce un nombre de ciudad de hasta 100 caracteres.",
                    ko: "도시 이름은 100자 이내로 입력하세요.",
                    de: "Gib einen Stadtnamen mit maximal 100 Zeichen ein."
                )
            case .search(.checkoutMustFollowCheckin):
                LioTripLocaleCopy.pick(
                    language,
                    en: "Checkout must be after check-in.",
                    zh: "退房日期须晚于入住日期。",
                    fr: "La date de départ doit être postérieure à l’arrivée.",
                    ja: "チェックアウト日はチェックイン日より後にしてください。",
                    ru: "Дата выезда должна быть позже даты заезда.",
                    es: "La salida debe ser posterior a la entrada.",
                    ko: "체크아웃 날짜는 체크인 날짜 이후여야 합니다.",
                    de: "Die Abreise muss nach der Anreise liegen."
                )
            case .search(.invalidGuestCount):
                LioTripLocaleCopy.pick(
                    language,
                    en: "Enter at least one guest.",
                    zh: "请至少选择一位入住客人。",
                    fr: "Indiquez au moins un voyageur.",
                    ja: "宿泊人数は1名以上を選んでください。",
                    ru: "Укажите хотя бы одного гостя.",
                    es: "Indica al menos un huésped.",
                    ko: "투숙객을 1명 이상 선택하세요.",
                    de: "Wähle mindestens einen Gast aus."
                )
            case .invalidLandmark:
                LioTripLocaleCopy.pick(
                    language,
                    en: "Enter an area or landmark of up to 100 characters.",
                    zh: "请输入不超过 100 字的区域或地标。",
                    fr: "Saisissez un quartier ou un repère de 100 caractères maximum.",
                    ja: "エリアや目印は100文字以内で入力してください。",
                    ru: "Введите район или ориентир длиной до 100 символов.",
                    es: "Introduce una zona o punto de referencia de hasta 100 caracteres.",
                    ko: "지역이나 랜드마크는 100자 이내로 입력하세요.",
                    de: "Gib ein Viertel oder Wahrzeichen mit maximal 100 Zeichen ein."
                )
            case .stayTooLong:
                LioTripLocaleCopy.pick(
                    language,
                    en: "Search for stays of up to 30 nights.",
                    zh: "一次最多搜索 30 晚。",
                    fr: "Recherche limitée à 30 nuits maximum.",
                    ja: "1回の検索は最大30泊までです。",
                    ru: "Можно искать проживание не более чем на 30 ночей.",
                    es: "Busca estancias de hasta 30 noches.",
                    ko: "한 번에 최대 30박까지 검색할 수 있습니다.",
                    de: "Du kannst Aufenthalte bis zu 30 Nächte suchen."
                )
            case .tooManyGuests:
                LioTripLocaleCopy.pick(
                    language,
                    en: "Search for up to 10 guests.",
                    zh: "一次最多搜索 10 位客人。",
                    fr: "Recherche limitée à 10 voyageurs maximum.",
                    ja: "1回の検索は最大10名までです。",
                    ru: "Можно искать не более чем для 10 гостей.",
                    es: "Busca para un máximo de 10 huéspedes.",
                    ko: "한 번에 최대 10명까지 검색할 수 있습니다.",
                    de: "Du kannst für bis zu 10 Gäste suchen."
                )
            case .checkInPast:
                LioTripLocaleCopy.pick(
                    language,
                    en: "Check-in can’t be before today.",
                    zh: "入住日期不能早于今天。",
                    fr: "La date d’arrivée ne peut pas être antérieure à aujourd’hui.",
                    ja: "チェックイン日は本日以降にしてください。",
                    ru: "Дата заезда не может быть раньше сегодняшнего дня.",
                    es: "La entrada no puede ser anterior a hoy.",
                    ko: "체크인 날짜는 오늘 이전일 수 없습니다.",
                    de: "Die Anreise kann nicht vor heute liegen."
                )
            }
        }
    }

    static let maximumNights = 30
    static let maximumGuests = 10

    let city: String
    let landmark: String?
    let checkIn: String
    let checkOut: String
    let nights: Int
    let guests: Int
    let price: LioHotelPriceBand
    let language: LioLanguage

    init(city: String, landmark: String?, checkIn: Date, checkOut: Date, guests: Int,
         price: LioHotelPriceBand, language: LioLanguage, today: Date = Date()) throws(Problem) {
        let stay: LioHotelSearch
        do {
            stay = try LioHotelSearch(scope: .city(city), checkIn: checkIn, checkOut: checkOut, guests: guests,
                                      language: language)
        } catch {
            throw .search(error)
        }
        guard guests <= Self.maximumGuests else { throw .tooManyGuests }
        let calendar = LioHotelSearch.calendar
        guard calendar.compare(checkIn, to: today, toGranularity: .day) != .orderedAscending else { throw .checkInPast }
        let nights = calendar.dateComponents([.day], from: calendar.startOfDay(for: checkIn),
                                             to: calendar.startOfDay(for: checkOut)).day ?? 0
        guard nights <= Self.maximumNights else { throw .stayTooLong }
        let trimmed = landmark?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        if !trimmed.isEmpty {
            guard trimmed.unicodeScalars.count <= 100,
                  !trimmed.unicodeScalars.contains(where: { $0.value < 32 }) else { throw .invalidLandmark }
        }
        guard case .city(let cleanCity) = stay.scope else { throw .search(.cityRequired) }
        self.city = cleanCity
        self.landmark = trimmed.isEmpty ? nil : trimmed
        self.checkIn = stay.checkIn
        self.checkOut = stay.checkOut
        self.nights = nights
        self.guests = guests
        self.price = price
        self.language = language
    }
}

/// One hotel card. Coordinates are GCJ-02, the driver card always uses the Chinese name and address.
struct LioHotelOffer: Identifiable, Hashable, Sendable {
    enum ForeignGuests: String, Hashable, Sendable {
        case accepted, notAccepted = "not_accepted", unknown

        /// Only an explicit "accepted" earns the green badge.
        var isConfirmed: Bool { self == .accepted }

        func label(_ language: LioLanguage) -> String {
            switch self {
            case .accepted:
                LioTripLocaleCopy.pick(
                    language,
                    en: "Accepts international guests",
                    zh: "可接待外国人",
                    fr: "Accepte les voyageurs étrangers",
                    ja: "外国人宿泊可",
                    ru: "Принимает иностранных гостей",
                    es: "Acepta huéspedes internacionales",
                    ko: "외국인 투숙 가능",
                    de: "Nimmt internationale Gäste auf"
                )
            case .notAccepted:
                LioTripLocaleCopy.pick(
                    language,
                    en: "Doesn’t accept international guests",
                    zh: "不接待外国人",
                    fr: "N’accepte pas les voyageurs étrangers",
                    ja: "外国人宿泊不可",
                    ru: "Не принимает иностранных гостей",
                    es: "No acepta huéspedes internacionales",
                    ko: "외국인 투숙 불가",
                    de: "Keine internationalen Gäste"
                )
            case .unknown:
                LioTripLocaleCopy.pick(
                    language,
                    en: "International guests: check on Trip.com",
                    zh: "是否接待外国人：请在 Trip.com 确认",
                    fr: "Voyageurs étrangers : vérifier sur Trip.com",
                    ja: "外国人受入可否：Trip.com で確認",
                    ru: "Иностранные гости: уточните на Trip.com",
                    es: "Huéspedes internacionales: confirma en Trip.com",
                    ko: "외국인 투숙 여부: Trip.com에서 확인",
                    de: "Internationale Gäste: auf Trip.com prüfen"
                )
            }
        }
    }

    struct Price: Hashable, Sendable {
        enum Kind: String, Hashable, Sendable { case live, reference }
        let min: Int
        let max: Int
        let kind: Kind

        func text(_ language: LioLanguage) -> String {
            let minText = Self.yuan(min, language: language)
            let maxText = Self.yuan(max, language: language)
            let range = min == max ? "¥" + minText : "¥" + minText + "–" + maxText
            switch kind {
            case .live:
                return LioTripLocaleCopy.pick(
                    language,
                    en: "\(range) a night",
                    zh: "每晚 \(range)",
                    fr: "\(range) par nuit",
                    ja: "1泊 \(range)",
                    ru: "\(range) за ночь",
                    es: "\(range) por noche",
                    ko: "1박 \(range)",
                    de: "\(range) pro Nacht"
                )
            case .reference:
                return LioTripLocaleCopy.pick(
                    language,
                    en: "\(range) a night · reference",
                    zh: "参考价 每晚 \(range)",
                    fr: "\(range) par nuit · indicatif",
                    ja: "参考価格 1泊 \(range)",
                    ru: "\(range) за ночь · ориентир",
                    es: "\(range) por noche · referencia",
                    ko: "참고가 1박 \(range)",
                    de: "\(range) pro Nacht · Richtwert"
                )
            }
        }

        private static func yuan(_ value: Int, language: LioLanguage) -> String {
            let locale = (language == .english || language == .chinese)
                ? Locale(identifier: "en_US")
                : language.locale
            return value.formatted(.number.grouping(.automatic).locale(locale))
        }
    }

    struct Metro: Hashable, Sendable {
        let nameZH: String
        let nameEN: String?
        let meters: Int

        func text(_ language: LioLanguage) -> String {
            let name = language != .chinese ? (nameEN ?? nameZH) : nameZH
            if meters < 1000 {
                return LioTripLocaleCopy.pick(
                    language,
                    en: "\(meters) m to \(name)",
                    zh: "距\(name) \(meters) 米",
                    fr: "\(meters) m de \(name)",
                    ja: "\(name)まで \(meters) m",
                    ru: "\(meters) м до \(name)",
                    es: "A \(meters) m de \(name)",
                    ko: "\(name)까지 \(meters) m",
                    de: "\(meters) m bis \(name)"
                )
            }
            let kmValue = (Double(meters) / 100).rounded() / 10
            let km = (language == .english || language == .chinese)
                ? String(format: "%.1f", kmValue)
                : kmValue.formatted(.number.precision(.fractionLength(1)).locale(language.locale))
            return LioTripLocaleCopy.pick(
                language,
                en: "\(km) km to \(name)",
                zh: "距\(name) \(km) 公里",
                fr: "\(km) km de \(name)",
                ja: "\(name)まで \(km) km",
                ru: "\(km) км до \(name)",
                es: "A \(km) km de \(name)",
                ko: "\(name)까지 \(km) km",
                de: "\(km) km bis \(name)"
            )
        }
    }

    let id: String
    let nameZH: String
    let nameEN: String?
    let addressZH: String
    let addressEN: String?
    let coordinate: LioTaxiPlace.Coordinate
    let rating: String?
    let price: Price?
    let metro: Metro?
    let foreignGuests: ForeignGuests
    let booking: URL
    let verifiedSource: String?
    let verifiedDate: String?
    let l2Quote: LioHotelL2Quote?

    init(
        id: String,
        nameZH: String,
        nameEN: String?,
        addressZH: String,
        addressEN: String?,
        coordinate: LioTaxiPlace.Coordinate,
        rating: String?,
        price: Price?,
        metro: Metro?,
        foreignGuests: ForeignGuests,
        booking: URL,
        verifiedSource: String? = nil,
        verifiedDate: String? = nil,
        l2Quote: LioHotelL2Quote? = nil
    ) {
        self.id = id
        self.nameZH = nameZH
        self.nameEN = nameEN
        self.addressZH = addressZH
        self.addressEN = addressEN
        self.coordinate = coordinate
        self.rating = rating
        self.price = price
        self.metro = metro
        self.foreignGuests = foreignGuests
        self.booking = booking
        self.verifiedSource = verifiedSource
        self.verifiedDate = verifiedDate
        self.l2Quote = l2Quote
    }

    /// Fail-closed foreign-guest verification badge (ADR-0018 §4.5):
    /// missing `verifiedSource` or `verifiedDate` strictly downgrades to `.unknown`.
    var foreignGuestVerification: LioHotelForeignGuestVerification {
        LioHotelForeignGuestVerification.resolve(
            status: foreignGuests,
            verifiedSource: verifiedSource,
            verifiedDate: verifiedDate
        )
    }

    func title(_ language: LioLanguage) -> String {
        language != .chinese ? (nameEN ?? nameZH) : nameZH
    }

    /// The Chinese name under the non-Chinese one, so travellers can match the sign at the door.
    func subtitle(_ language: LioLanguage) -> String? {
        language != .chinese && nameEN != nil ? nameZH : nil
    }

    func address(_ language: LioLanguage) -> String {
        language != .chinese ? (addressEN ?? addressZH) : addressZH
    }

    func priceText(_ language: LioLanguage) -> String? { price?.text(language) }
    func metroText(_ language: LioLanguage) -> String? { metro?.text(language) }

    var taxiPlace: LioTaxiPlace {
        LioTaxiPlace(nameZH: nameZH, nameEN: nameEN ?? nameZH, addressZH: addressZH, addressEN: addressEN,
                     coordinate: coordinate)
    }
}

struct LioHotelResults: Sendable {
    enum Source: String, Sendable {
        case gaode = "Gaode", tripCom = "Trip.com"

        func credit(_ language: LioLanguage) -> String {
            switch self {
            case .gaode:
                LioTripLocaleCopy.pick(
                    language,
                    en: "Hotel list from Gaode (AMap)",
                    zh: "酒店信息来自高德",
                    fr: "Liste d’hôtels fournie par Gaode (AMap)",
                    ja: "ホテル一覧提供：Gaode（高徳地図）",
                    ru: "Список отелей: Gaode (AMap)",
                    es: "Lista de hoteles de Gaode (AMap)",
                    ko: "호텔 목록 제공: Gaode(고덕지도)",
                    de: "Hotelliste von Gaode (AMap)"
                )
            case .tripCom:
                LioTripLocaleCopy.pick(
                    language,
                    en: "Hotel list from Trip.com",
                    zh: "酒店信息来自 Trip.com",
                    fr: "Liste d’hôtels fournie par Trip.com",
                    ja: "ホテル一覧提供：Trip.com",
                    ru: "Список отелей: Trip.com",
                    es: "Lista de hoteles de Trip.com",
                    ko: "호텔 목록 제공: Trip.com",
                    de: "Hotelliste von Trip.com"
                )
            }
        }
    }

    /// Search conditions the source could not apply; the screen tells the traveller to check them.
    enum Filter: String, CaseIterable, Decodable, Hashable, Sendable {
        case near, checkIn = "check_in", checkOut = "check_out", guests, price

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .near:
                LioTripLocaleCopy.pick(
                    language,
                    en: "the area",
                    zh: "区域",
                    fr: "le quartier",
                    ja: "エリア",
                    ru: "район",
                    es: "la zona",
                    ko: "지역",
                    de: "die Gegend"
                )
            case .checkIn:
                LioTripLocaleCopy.pick(
                    language,
                    en: "the check-in date",
                    zh: "入住日期",
                    fr: "la date d’arrivée",
                    ja: "チェックイン日",
                    ru: "дату заезда",
                    es: "la fecha de entrada",
                    ko: "체크인 날짜",
                    de: "das Anreisedatum"
                )
            case .checkOut:
                LioTripLocaleCopy.pick(
                    language,
                    en: "the checkout date",
                    zh: "退房日期",
                    fr: "la date de départ",
                    ja: "チェックアウト日",
                    ru: "дату выезда",
                    es: "la fecha de salida",
                    ko: "체크아웃 날짜",
                    de: "das Abreisedatum"
                )
            case .guests:
                LioTripLocaleCopy.pick(
                    language,
                    en: "the guest count",
                    zh: "人数",
                    fr: "le nombre de voyageurs",
                    ja: "宿泊人数",
                    ru: "число гостей",
                    es: "el número de huéspedes",
                    ko: "투숙 인원",
                    de: "die Gästezahl"
                )
            case .price:
                LioTripLocaleCopy.pick(
                    language,
                    en: "the price range",
                    zh: "价格区间",
                    fr: "la fourchette de prix",
                    ja: "価格帯",
                    ru: "диапазон цен",
                    es: "el rango de precios",
                    ko: "가격대",
                    de: "die Preisspanne"
                )
            }
        }
    }

    /// Conditions the list could not use, for the traveller to check on the booking site; nil when all applied.
    func notice(_ language: LioLanguage) -> String? {
        guard !unappliedFilters.isEmpty else { return nil }
        let titles = unappliedFilters.map { $0.title(language) }
        let list: String
        if language == .chinese {
            list = titles.formatted(.list(type: .and).locale(Locale(identifier: "zh_CN")))
        } else if language == .english {
            list = titles.formatted(.list(type: .and).locale(Locale(identifier: "en_US")))
        } else {
            list = LioLocalizedFormat.list(titles, kind: .and, language: language)
        }
        return LioTripLocaleCopy.pick(
            language,
            en: "This list doesn’t take \(list) into account yet. Confirm them on Trip.com before you book.",
            zh: "这份列表还没按\(list)筛选，预订前请在 Trip.com 确认。",
            fr: "Cette liste ne prend pas encore en compte \(list). Vérifiez ces critères sur Trip.com avant de réserver.",
            ja: "この一覧は\(list)で絞り込まれていません。予約前に Trip.com でご確認ください。",
            ru: "Этот список пока не учитывает \(list). Проверьте их на Trip.com перед бронированием.",
            es: "Esta lista aún no tiene en cuenta \(list). Confírmalo en Trip.com antes de reservar.",
            ko: "이 목록에는 아직 \(list) 조건이 반영되지 않았습니다. 예약 전 Trip.com에서 확인하세요.",
            de: "Diese Liste berücksichtigt \(list) noch nicht. Prüfe diese Angaben vor der Buchung auf Trip.com."
        )
    }

    let source: Source
    let offers: [LioHotelOffer]
    let unappliedFilters: [Filter]
    /// Whether "Book" hands off through an affiliate link; the #225 disclosure is shown only then.
    let affiliateLinks: Bool

    /// #225 disclosure draft; shown once under the list, only for affiliate hand-offs (wording for JT to confirm).
    static func disclosure(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Some links are affiliate links. If you book through them, Go2China may earn a commission at no extra cost to you.",
            zh: "部分链接为推广链接，你通过它预订时，Go2China 可能获得佣金，价格不受影响。",
            fr: "Certains liens sont des liens affiliés. Si vous réservez par leur intermédiaire, Go2China peut percevoir une commission sans frais supplémentaires pour vous.",
            ja: "一部のリンクは提携リンクです。経由して予約された場合、追加料金なしで Go2China が手数料を受け取ることがあります。",
            ru: "Некоторые ссылки — партнёрские. Если вы бронируете через них, Go2China может получить комиссию без доплаты для вас.",
            es: "Algunos enlaces son de afiliados. Si reservas a través de ellos, Go2China puede recibir una comisión sin coste adicional para ti.",
            ko: "일부 링크는 제휴 링크입니다. 해당 링크로 예약하시면 추가 비용 없이 Go2China가 수수료를 받을 수 있습니다.",
            de: "Einige Links sind Partnerlinks. Wenn du darüber buchst, erhält Go2China möglicherweise eine Provision – ohne Mehrkosten für dich."
        )
    }
}

enum LioHotelFailure: Error, Equatable {
    case signInRequired, notEnabled, quotaExceeded, rateLimited, timedOut, unavailable

    func message(_ language: LioLanguage) -> String {
        switch self {
        case .signInRequired:
            LioTripLocaleCopy.pick(
                language,
                en: "Sign in again, then try again.",
                zh: "请重新登录后重试。",
                fr: "Reconnectez-vous puis réessayez.",
                ja: "再度サインインしてからお試しください。",
                ru: "Войдите снова и повторите попытку.",
                es: "Vuelve a iniciar sesión e inténtalo de nuevo.",
                ko: "다시 로그인한 뒤 시도해 주세요.",
                de: "Melde dich erneut an und versuche es noch einmal."
            )
        case .notEnabled:
            LioTripLocaleCopy.pick(
                language,
                en: "Hotel search isn’t available for this account yet.",
                zh: "此账号暂未开通酒店搜索。",
                fr: "La recherche d’hôtels n’est pas encore disponible pour ce compte.",
                ja: "このアカウントではホテル検索をまだ利用できません。",
                ru: "Поиск отелей пока недоступен для этого аккаунта.",
                es: "La búsqueda de hoteles aún no está disponible para esta cuenta.",
                ko: "이 계정에서는 아직 호텔 검색을 이용할 수 없습니다.",
                de: "Die Hotelsuche ist für dieses Konto noch nicht verfügbar."
            )
        case .quotaExceeded:
            LioTripLocaleCopy.pick(
                language,
                en: "Hotel search has reached its limit for today. Try again tomorrow.",
                zh: "今天的酒店搜索次数已用完，请明天再试。",
                fr: "La limite quotidienne de recherche d’hôtels est atteinte. Réessayez demain.",
                ja: "本日のホテル検索回数の上限に達しました。明日お試しください。",
                ru: "Лимит поиска отелей на сегодня исчерпан. Повторите завтра.",
                es: "Has alcanzado el límite diario de búsquedas de hoteles. Inténtalo mañana.",
                ko: "오늘 호텔 검색 한도에 도달했습니다. 내일 다시 시도해 주세요.",
                de: "Das heutige Limit für die Hotelsuche ist erreicht. Versuche es morgen erneut."
            )
        case .rateLimited:
            LioTripLocaleCopy.pick(
                language,
                en: "Too many searches right now. Try again later.",
                zh: "搜索太频繁，请稍后再试。",
                fr: "Trop de recherches en peu de temps. Réessayez plus tard.",
                ja: "検索が集中しています。しばらくしてからお試しください。",
                ru: "Слишком много запросов. Повторите позже.",
                es: "Demasiadas búsquedas seguidas. Inténtalo más tarde.",
                ko: "검색 요청이 너무 많습니다. 잠시 후 다시 시도해 주세요.",
                de: "Gerade zu viele Suchanfragen. Versuche es später erneut."
            )
        case .timedOut:
            LioTripLocaleCopy.pick(
                language,
                en: "This took too long. Try again.",
                zh: "搜索超时，请重试。",
                fr: "Délai dépassé. Veuillez réessayer.",
                ja: "応答に時間がかかりました。もう一度お試しください。",
                ru: "Время ожидания истекло. Повторите попытку.",
                es: "La búsqueda tardó demasiado. Inténtalo de nuevo.",
                ko: "검색 시간이 초과되었습니다. 다시 시도해 주세요.",
                de: "Das hat zu lange gedauert. Bitte erneut versuchen."
            )
        case .unavailable:
            LioTripLocaleCopy.pick(
                language,
                en: "Hotel search isn’t available right now. Try again.",
                zh: "酒店搜索暂时不可用，请重试。",
                fr: "La recherche d’hôtels est temporairement indisponible. Réessayez.",
                ja: "現在ホテル検索を利用できません。もう一度お試しください。",
                ru: "Поиск отелей сейчас недоступен. Повторите попытку.",
                es: "La búsqueda de hoteles no está disponible ahora. Inténtalo de nuevo.",
                ko: "현재 호텔 검색을 이용할 수 없습니다. 다시 시도해 주세요.",
                de: "Die Hotelsuche ist derzeit nicht verfügbar. Bitte erneut versuchen."
            )
        }
    }
}

enum LioHotelSearchWire {
    static let version = "HOTEL.2"
    static let handoffPath = "/v1/tools/hotel/out/"

    private struct Near: Encodable { let query: String }

    private struct PriceRange: Encodable { let min: Int?; let max: Int? }

    private struct Request: Encodable {
        let version: String
        let requestID: String
        let city: String
        let near: Near?
        let checkIn: String
        let checkOut: String
        let guests: Int
        let priceCNY: PriceRange?
        let language: String

        enum CodingKeys: String, CodingKey {
            case version, requestID = "request_id", city, near, checkIn = "check_in", checkOut = "check_out",
                 guests, priceCNY = "price_cny", language
        }
    }

    private struct WirePrice: Decodable { let min: Int; let max: Int }

    private struct WireMetro: Decodable {
        let nameZh: String
        let nameEn: String?
        let distanceM: Int
    }

    private struct WireForeignGuestAcceptance: Decodable {
        let status: String?
        let source: String?
        let verifiedDate: String?
        let verifiedAt: String?
    }

    private struct Item: Decodable {
        let id: String
        let nameZh: String
        let nameEn: String?
        let addressZh: String
        let addressEn: String?
        let lat: Double
        let lng: Double
        let coordinateSystem: String
        let rating: String?
        let priceCny: WirePrice?
        let priceKind: String?
        let metro: WireMetro?
        let foreignGuests: String?
        let foreignGuestsVerifiedSource: String?
        let foreignGuestsVerifiedDate: String?
        let foreignGuestsVerifiedAt: String?
        let foreignGuestAcceptance: WireForeignGuestAcceptance?
        let hasForeignGuestAcceptance: Bool
        let bookingUrl: String

        enum CodingKeys: String, CodingKey {
            case id, nameZh, nameEn, addressZh, addressEn, lat, lng, coordinateSystem, rating, priceCny, priceKind,
                 metro, foreignGuests, foreignGuestsVerifiedSource, foreignGuestsVerifiedDate, foreignGuestsVerifiedAt,
                 foreignGuestAcceptance, bookingUrl
        }

        init(from decoder: Decoder) throws {
            let row = try decoder.container(keyedBy: CodingKeys.self)
            id = try row.decode(String.self, forKey: .id)
            nameZh = try row.decode(String.self, forKey: .nameZh)
            addressZh = try row.decode(String.self, forKey: .addressZh)
            lat = try row.decode(Double.self, forKey: .lat)
            lng = try row.decode(Double.self, forKey: .lng)
            coordinateSystem = try row.decode(String.self, forKey: .coordinateSystem)
            bookingUrl = try row.decode(String.self, forKey: .bookingUrl)
            // Display extras never invalidate a hotel; an unexpected shape is simply left out.
            nameEn = try? row.decodeIfPresent(String.self, forKey: .nameEn)
            addressEn = try? row.decodeIfPresent(String.self, forKey: .addressEn)
            rating = try? row.decodeIfPresent(String.self, forKey: .rating)
            priceCny = try? row.decodeIfPresent(WirePrice.self, forKey: .priceCny)
            priceKind = try? row.decodeIfPresent(String.self, forKey: .priceKind)
            metro = try? row.decodeIfPresent(WireMetro.self, forKey: .metro)
            foreignGuests = try? row.decodeIfPresent(String.self, forKey: .foreignGuests)
            foreignGuestsVerifiedSource = try? row.decodeIfPresent(String.self, forKey: .foreignGuestsVerifiedSource)
            foreignGuestsVerifiedDate = try? row.decodeIfPresent(String.self, forKey: .foreignGuestsVerifiedDate)
            foreignGuestsVerifiedAt = try? row.decodeIfPresent(String.self, forKey: .foreignGuestsVerifiedAt)
            hasForeignGuestAcceptance = row.contains(.foreignGuestAcceptance)
                && (try? row.decodeNil(forKey: .foreignGuestAcceptance)) == false
            foreignGuestAcceptance = try? row.decodeIfPresent(WireForeignGuestAcceptance.self, forKey: .foreignGuestAcceptance)
        }
    }

    private struct Reply: Decodable {
        let version: String
        let source: String
        let affiliateLinks: Bool?
        let appliedFilters: [LioHotelResults.Filter]
        let unappliedFilters: [LioHotelResults.Filter]
        let items: [Item]
    }

    private struct ErrorBody: Decodable { let error: String }

    private static var decoder: JSONDecoder {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return decoder
    }

    static func encode(_ query: LioHotelQuery, requestID: UUID) throws -> Data {
        let request = Request(
            version: version, requestID: requestID.uuidString.lowercased(), city: query.city,
            near: query.landmark.map(Near.init), checkIn: query.checkIn, checkOut: query.checkOut,
            guests: query.guests, priceCNY: query.price.bounds.map { PriceRange(min: $0.min, max: $0.max) },
            language: query.language == .chinese ? "zh" : "en")
        let encoder = JSONEncoder()
        encoder.outputFormatting = .sortedKeys
        return try encoder.encode(request)
    }

    /// Booking links must be one opaque handle on the relay's own hand-off path (no `..`, extra segments,
    /// query or fragment), so the affiliate redirect stays server-side.
    static func isRelayHandoff(_ url: URL, relay: URL) -> Bool {
        guard url.scheme == "https", url.host != nil, url.host == relay.host, url.port == relay.port,
              url.user == nil, url.password == nil, url.query == nil, url.fragment == nil,
              let raw = URLComponents(url: url, resolvingAgainstBaseURL: false)?.percentEncodedPath,
              raw.hasPrefix(handoffPath) else { return false }
        let handle = raw.dropFirst(handoffPath.count)
        return (16...128).contains(handle.count)
            && handle.unicodeScalars.allSatisfy { ($0.isASCII && CharacterSet.alphanumerics.contains($0)) || $0 == "_" || $0 == "-" }
    }

    static func read(_ data: Data, allowing approvedTarget: (URL) -> Bool) throws -> LioHotelResults {
        guard let reply = try? decoder.decode(Reply.self, from: data), reply.version == version,
              let source = LioHotelResults.Source(rawValue: reply.source) else { throw LioHotelFailure.unavailable }
        let applied = Set(reply.appliedFilters)
        let unapplied = Set(reply.unappliedFilters)
        guard applied.count == reply.appliedFilters.count, unapplied.count == reply.unappliedFilters.count,
              applied.isDisjoint(with: unapplied),
              applied.union(unapplied) == Set(LioHotelResults.Filter.allCases) else { throw LioHotelFailure.unavailable }

        var seen = Set<String>()
        let offers = try reply.items.map { item -> LioHotelOffer in
            let name = item.nameZh.trimmingCharacters(in: .whitespacesAndNewlines)
            let address = item.addressZh.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !item.id.isEmpty, seen.insert(item.id).inserted, !name.isEmpty, !address.isEmpty,
                  item.coordinateSystem == "GCJ-02", (-90...90).contains(item.lat), (-180...180).contains(item.lng),
                  let booking = URL(string: item.bookingUrl), approvedTarget(booking) else {
                throw LioHotelFailure.unavailable
            }
            let price = item.priceCny.flatMap { range -> LioHotelOffer.Price? in
                guard range.min > 0, range.min <= range.max else { return nil }
                let kind = item.priceKind.flatMap(LioHotelOffer.Price.Kind.init(rawValue:)) ?? .reference
                return LioHotelOffer.Price(min: range.min, max: range.max, kind: kind)
            }
            let metro = item.metro.flatMap { station -> LioHotelOffer.Metro? in
                guard let stationName = nonEmpty(station.nameZh), station.distanceM >= 0 else { return nil }
                return LioHotelOffer.Metro(nameZH: stationName, nameEN: nonEmpty(station.nameEn),
                                           meters: station.distanceM)
            }
            let rawForeignGuests: LioHotelOffer.ForeignGuests
            let verifiedSource: String?
            let verifiedDate: String?
            if source == .gaode {
                // Gaode has no foreign-guest data (#1508 step one): never show a policy it cannot know.
                rawForeignGuests = .unknown
                verifiedSource = nil
                verifiedDate = nil
            } else if item.hasForeignGuestAcceptance {
                // Wave C3a authoritative nested field: never fall back to or mix with legacy top-level fields.
                let status = item.foreignGuestAcceptance?.status?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
                let candidateSource = nonEmpty(item.foreignGuestAcceptance?.source)
                let candidateDate = normalizeDate(item.foreignGuestAcceptance?.verifiedDate ?? item.foreignGuestAcceptance?.verifiedAt)
                if status == "verified", let candidateSource, let candidateDate {
                    rawForeignGuests = .accepted
                    verifiedSource = candidateSource
                    verifiedDate = candidateDate
                } else {
                    rawForeignGuests = .unknown
                    verifiedSource = nil
                    verifiedDate = nil
                }
            } else {
                rawForeignGuests = item.foreignGuests.flatMap(LioHotelOffer.ForeignGuests.init(rawValue:)) ?? .unknown
                verifiedSource = nonEmpty(item.foreignGuestsVerifiedSource)
                verifiedDate = normalizeDate(item.foreignGuestsVerifiedDate ?? item.foreignGuestsVerifiedAt)
            }
            return LioHotelOffer(
                id: item.id, nameZH: name, nameEN: nonEmpty(item.nameEn), addressZH: address,
                addressEN: nonEmpty(item.addressEn),
                coordinate: .init(latitude: item.lat, longitude: item.lng, referenceSystem: .gcj02),
                rating: nonEmpty(item.rating), price: price, metro: metro,
                foreignGuests: rawForeignGuests,
                booking: booking,
                verifiedSource: verifiedSource,
                verifiedDate: verifiedDate)
        }
        return LioHotelResults(source: source, offers: offers,
                               unappliedFilters: LioHotelResults.Filter.allCases.filter(unapplied.contains),
                               affiliateLinks: reply.affiliateLinks ?? true)
    }

    static func failure(status: Int, body: Data) -> LioHotelFailure {
        let code = (try? decoder.decode(ErrorBody.self, from: body))?.error
        return switch (status, code) {
        case (401, _): .signInRequired
        case (403, "not_enabled"): .notEnabled
        case (429, "quota_exceeded"): .quotaExceeded
        case (429, _): .rateLimited
        case (504, _): .timedOut
        default: .unavailable
        }
    }

    private static func nonEmpty(_ value: String?) -> String? {
        guard let value = value?.trimmingCharacters(in: .whitespacesAndNewlines), !value.isEmpty else { return nil }
        return value
    }

    static func normalizeDate(_ value: String?) -> String? {
        guard let cleaned = nonEmpty(value) else { return nil }
        if matchesASCIIPattern(#"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"#, in: cleaned) {
            return isValidGregorianDate(cleaned) ? cleaned : nil
        }
        guard matchesASCIIPattern(
            #"^[0-9]{4}-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9](?:\.[0-9]{1,9})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])$"#,
            in: cleaned
        ) else {
            return nil
        }
        let datePrefix = String(cleaned.prefix(10))
        guard isValidGregorianDate(datePrefix) else { return nil }
        guard LioCachedFormatters.parseISO8601InternetDateTime(cleaned, allowFractionalSeconds: cleaned.contains(".")) != nil else {
            return nil
        }
        return datePrefix
    }

    private static func isValidGregorianDate(_ yyyyMMdd: String) -> Bool {
        let parts = yyyyMMdd.split(separator: "-", omittingEmptySubsequences: false)
        guard parts.count == 3,
              let year = Int(parts[0]),
              let month = Int(parts[1]),
              let day = Int(parts[2]),
              (1...9999).contains(year),
              (1...12).contains(month),
              (1...31).contains(day) else {
            return false
        }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(secondsFromGMT: 0)!
        let components = DateComponents(calendar: calendar, timeZone: calendar.timeZone, year: year, month: month, day: day)
        guard let date = calendar.date(from: components) else { return false }
        let roundTrip = calendar.dateComponents([.year, .month, .day], from: date)
        return roundTrip.year == year && roundTrip.month == month && roundTrip.day == day
    }

    private static func matchesASCIIPattern(_ pattern: String, in text: String) -> Bool {
        text.unicodeScalars.allSatisfy(\.isASCII)
            && text.range(of: pattern, options: .regularExpression) != nil
    }
}

/// What the hotel screen needs: a search and a way to open a booking hand-off outside the app.
struct LioHotelFinder: Sendable {
    let search: @MainActor @Sendable (LioHotelQuery) async throws -> LioHotelResults
    let open: @MainActor @Sendable (URL) async -> Bool
}

@MainActor public struct LioHotelRelayClient {
    typealias Exchange = @MainActor (URLRequest) async throws -> (Data, URLResponse)

    /// The Hong Kong relay gives Gaode and the English translation 45 s (#1544), so the App waits a little
    /// longer and shows the relay's own timeout answer instead of a bare network error (#1512).
    static let timeout: TimeInterval = 50

    private let baseURL: URL
    private let isCurrent: @MainActor () -> Bool
    private let bearer: @MainActor () -> String?
    private let newRequestID: @MainActor () -> UUID
    private let exchange: Exchange

    init(baseURL: URL, isCurrent: @escaping @MainActor () -> Bool, bearer: @escaping @MainActor () -> String?,
         newRequestID: @escaping @MainActor () -> UUID = { UUID() }, exchange: @escaping Exchange) {
        self.baseURL = baseURL
        self.isCurrent = isCurrent
        self.bearer = bearer
        self.newRequestID = newRequestID
        self.exchange = exchange
    }

    func search(_ query: LioHotelQuery) async throws -> LioHotelResults {
        try Task.checkCancellation()
        guard isCurrent(), let token = bearer(), !token.isEmpty else { throw LioHotelFailure.signInRequired }
        let url = baseURL.appending(path: "v1/tools/hotel/search")
        var request = URLRequest(url: url, timeoutInterval: Self.timeout)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        request.httpBody = try LioHotelSearchWire.encode(query, requestID: newRequestID())

        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await exchange(request)
        } catch {
            try requireCurrentSession()
            if (error as? URLError)?.code == .timedOut { throw LioHotelFailure.timedOut }
            throw error
        }
        try requireCurrentSession()
        guard let http = response as? HTTPURLResponse, http.url == url else { throw LioHotelFailure.unavailable }
        guard http.statusCode == 200 else { throw LioHotelSearchWire.failure(status: http.statusCode, body: data) }
        let relay = baseURL
        return try LioHotelSearchWire.read(data) { LioHotelSearchWire.isRelayHandoff($0, relay: relay) }
    }

    private func requireCurrentSession() throws {
        guard isCurrent() else { throw CancellationError() }
        try Task.checkCancellation()
    }
}

#if os(iOS)
extension LioHotelRelayClient {
    /// Internal testers only, when the build enables hotel search (`G2CHotelEnabled`, off by default);
    /// the relay decides per account.
    public static func internalBeta(endpoint: MessageEndpoint, isCurrent: @escaping @MainActor () -> Bool,
                                    bearer: @escaping @MainActor () -> String?) -> LioHotelRelayClient? {
        guard endpoint.allowsDemoBetaActivation,
              Bundle.main.object(forInfoDictionaryKey: "G2CHotelEnabled") as? String == "YES" else { return nil }
        return LioHotelRelayClient(baseURL: endpoint.url, isCurrent: isCurrent, bearer: bearer) { request in
            let policy = URLSessionConfiguration.ephemeral
            policy.timeoutIntervalForResource = timeout
            policy.urlCache = nil
            policy.httpCookieStorage = nil
            policy.urlCredentialStorage = nil
            let delegate = LioRelayNoRedirect(bodyLength: 0, uploadFinished: nil)
            let session = URLSession(configuration: policy, delegate: delegate, delegateQueue: nil)
            defer { session.invalidateAndCancel() }
            let (stream, response) = try await session.bytes(for: request)
            let limit = endpoint.maximumResponseBytes
            guard response.expectedContentLength <= limit else { throw LioHotelFailure.unavailable }
            var body = Data()
            for try await byte in stream {
                guard body.count < limit else { throw LioHotelFailure.unavailable }
                body.append(byte)
            }
            return (body, response)
        }
    }
}

extension LioHotelFinder {
    @MainActor static func internalBeta(relay: LioHotelRelayClient) -> Self {
        LioHotelFinder(search: { query in try await relay.search(query) },
                       open: { url in await UIApplication.shared.open(url) })
    }
}
#endif

#if DEBUG
extension LioHotelFinder {
    static let previewHost = "hotel.example.invalid"

    /// Four Beijing hotels around Wangfujing for screenshots and UI tests, shaped like the Trip.com list of
    /// #1508 step two (with foreign-guest answers); links never leave the fixture host.
    static let preview = LioHotelFinder(search: { query in
        try LioHotelSearchWire.read(previewReply(language: query.language)) {
            LioHotelSearchWire.isRelayHandoff($0, relay: URL(string: "https://\(previewHost)")!)
        }
    }, open: { _ in true })

    static func previewReply(language: LioLanguage) -> Data {
        func link(_ suffix: String) -> String { "https://\(previewHost)\(LioHotelSearchWire.handoffPath)fixture_\(suffix)" }
        let items: [[String: Any]] = [
            ["id": "fixture-h1", "name_zh": "北京王府井希尔顿酒店", "name_en": "Hilton Beijing Wangfujing",
             "address_zh": "东城区王府井东街8号", "address_en": "8 Wangfujing East Street, Dongcheng",
             "lat": 39.9139, "lng": 116.4127, "coordinate_system": "GCJ-02", "rating": "4.7",
             "price_cny": ["min": 980, "max": 1460], "price_kind": "reference",
             "metro": ["name_zh": "王府井站", "name_en": "Wangfujing Station", "distance_m": 350],
             "foreign_guests": "accepted", "booking_url": link("hilton_aaaaaaaaaaaa")],
            ["id": "fixture-h2", "name_zh": "全季酒店（北京东单店）", "name_en": "JI Hotel Beijing Dongdan",
             "address_zh": "东城区东单北大街甲98号", "address_en": "98A Dongdan North Street, Dongcheng",
             "lat": 39.9157, "lng": 116.4180, "coordinate_system": "GCJ-02", "rating": "4.6",
             "price_cny": ["min": 420, "max": 560], "price_kind": "reference",
             "metro": ["name_zh": "东单站", "name_en": "Dongdan Station", "distance_m": 620],
             "booking_url": link("jihotel_aaaaaaaaaaa")],
            ["id": "fixture-h3", "name_zh": "菊儿人家胡同客栈",
             "address_zh": "东城区菊儿胡同3号", "lat": 39.9399, "lng": 116.4012, "coordinate_system": "GCJ-02",
             "rating": "4.3", "price_cny": ["min": 260, "max": 260], "price_kind": "reference",
             "metro": ["name_zh": "南锣鼓巷站", "distance_m": 1250],
             "foreign_guests": "not_accepted", "booking_url": link("hutong_aaaaaaaaaaa")],
            ["id": "fixture-h4", "name_zh": "北京饭店", "name_en": "Beijing Hotel",
             "address_zh": "东城区东长安街33号", "address_en": "33 East Chang’an Avenue, Dongcheng",
             "lat": 39.9087, "lng": 116.4108, "coordinate_system": "GCJ-02",
             "foreign_guests": "accepted", "booking_url": link("bjhotel_aaaaaaaaaaa")],
        ]
        let reply: [String: Any] = [
            "version": LioHotelSearchWire.version, "source": "Trip.com", "affiliate_links": false,
            "applied_filters": ["near", "guests"], "unapplied_filters": ["check_in", "check_out", "price"],
            "items": items,
        ]
        return (try? JSONSerialization.data(withJSONObject: reply)) ?? Data()
    }
}
#endif
