import Foundation

/// Arrival mode: the first hours in China as one checklist. Each step opens the tool that does it and can be ticked.
enum LioArrivalStep: String, CaseIterable, Sendable, Identifiable {
    case entry, payment, internet, transfer, taxi, emergency

    var id: Self { self }
    var identifier: String { "lio.arrival.step." + rawValue }

    var symbol: String {
        switch self {
        case .entry: "person.text.rectangle"
        case .payment: "wallet.pass"
        case .internet: "simcard"
        case .transfer: "airplane.departure"
        case .taxi: "car.fill"
        case .emergency: "cross.case"
        }
    }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .entry:
            LioShowCardI18n.text(
                language,
                en: "Before you land",
                zh: "入境前准备",
                fr: "Avant l'atterrissage",
                ja: "到着前の準備",
                ru: "Перед прилётом",
                es: "Antes de aterrizar",
                ko: "입국 전 준비"
            )
        case .payment:
            LioShowCardI18n.text(
                language,
                en: "Set up mobile payment",
                zh: "开通手机支付",
                fr: "Configurer le paiement mobile",
                ja: "モバイル決済を設定",
                ru: "Настроить мобильную оплату",
                es: "Configurar pago móvil",
                ko: "모바일 결제 설정"
            )
        case .internet:
            LioShowCardI18n.text(
                language,
                en: "Get online",
                zh: "解决上网",
                fr: "Accéder à Internet",
                ja: "通信手段を確保",
                ru: "Подключиться к интернету",
                es: "Conectarse a internet",
                ko: "인터넷 연결"
            )
        case .transfer:
            LioShowCardI18n.text(
                language,
                en: "Leaving the airport",
                zh: "出机场：接机或交通",
                fr: "Quitter l'aéroport",
                ja: "空港からの移動",
                ru: "Выезд из аэропорта",
                es: "Salir del aeropuerto",
                ko: "공항 이동"
            )
        case .taxi:
            switch language {
            case .english, .chinese: language.ride("Ride to your hotel", "打车去酒店")
            case .french: "Trajet vers votre hôtel"
            case .japanese: "ホテルへ移動"
            case .russian: "Поездка в отель"
            case .spanish: "Traslado al hotel"
            case .korean: "호텔로 이동"
            }
        case .emergency:
            LioShowCardI18n.text(
                language,
                en: "Emergency help",
                zh: "应急求助",
                fr: "Aide d'urgence",
                ja: "緊急サポート",
                ru: "Экстренная помощь",
                es: "Ayuda de emergencia",
                ko: "긴급 도움"
            )
        }
    }

    func summary(_ language: LioLanguage) -> String {
        switch self {
        case .entry:
            LioShowCardI18n.text(
                language,
                en: "Visa-free or visa, and the official arrival card",
                zh: "免签还是签证，官方入境卡",
                fr: "Exemption ou visa et carte d'arrivée officielle",
                ja: "ビザ要否と公式入国カード",
                ru: "Безвизовый въезд или виза и официальная карта прибытия",
                es: "Exención o visado y tarjeta oficial de llegada",
                ko: "무비자·비자 여부 및 공식 입국신고서"
            )
        case .payment:
            LioShowCardI18n.text(
                language,
                en: "Link your card to Alipay or Weixin Pay",
                zh: "支付宝、微信绑定境外卡",
                fr: "Associez votre carte à Alipay ou Weixin Pay",
                ja: "Alipay・Weixin Pay に海外カードを登録",
                ru: "Привяжите карту к Alipay или Weixin Pay",
                es: "Vincule su tarjeta a Alipay o Weixin Pay",
                ko: "Alipay 또는 Weixin Pay에 해외 카드 연결"
            )
        case .internet:
            LioShowCardI18n.text(
                language,
                en: "Roaming, eSIM or a local SIM",
                zh: "漫游、eSIM 或当地 SIM 卡",
                fr: "Itinérance, eSIM ou carte SIM locale",
                ja: "ローミング、eSIM、または現地 SIM",
                ru: "Роуминг, eSIM или местная SIM-карта",
                es: "Itinerancia, eSIM o SIM local",
                ko: "로밍, eSIM 또는 현지 SIM"
            )
        case .transfer:
            LioShowCardI18n.text(
                language,
                en: "Pre-booked pickup, taxi, bus or metro",
                zh: "提前订接机，或打车、大巴、地铁",
                fr: "Transfert réservé, taxi, bus ou métro",
                ja: "予約送迎、タクシー、バス、地下鉄",
                ru: "Заранее заказанный трансфер, такси, автобус или метро",
                es: "Traslado reservado, taxi, autobús o metro",
                ko: "사전 예약 픽업, 택시, 버스 또는 지하철"
            )
        case .taxi:
            LioShowCardI18n.text(
                language,
                en: "Show the driver your hotel or open DiDi",
                zh: "给司机看酒店地址，或用滴滴",
                fr: "Montrez l'hôtel au chauffeur ou ouvrez DiDi",
                ja: "運転手にホテルを見せるか DiDi を開く",
                ru: "Покажите водителю адрес отеля или откройте DiDi",
                es: "Muestre el hotel al conductor o abra DiDi",
                ko: "기사님께 호텔 주소를 보여주거나 DiDi 열기"
            )
        case .emergency:
            LioShowCardI18n.text(
                language,
                en: "110, 120, your embassy, medical card",
                zh: "110、120、使领馆、医疗卡",
                fr: "110, 120, votre ambassade, fiche médicale",
                ja: "110、120、大使館、医療カード",
                ru: "110, 120, ваше посольство, медкарта",
                es: "110, 120, su embajada, ficha médica",
                ko: "110, 120, 대사관, 의료 카드"
            )
        }
    }
}

/// Ticked steps, stored on the device as a comma-separated list of step names.
struct LioArrivalProgress: Equatable, Sendable {
    /// Shared with the trip home page, which ticks the same steps. Only step names are ever stored here.
    static let storageKey = "lio.arrival.progress.v1"

    private(set) var done: Set<LioArrivalStep>

    init(stored: String) {
        done = Set(stored.split(separator: ",").compactMap { LioArrivalStep(rawValue: String($0)) })
    }

    var stored: String { LioArrivalStep.allCases.filter(done.contains).map(\.rawValue).joined(separator: ",") }
    var doneCount: Int { done.count }
    func isDone(_ step: LioArrivalStep) -> Bool { done.contains(step) }

    mutating func toggle(_ step: LioArrivalStep) {
        if done.contains(step) { done.remove(step) } else { done.insert(step) }
    }
}

/// Where the taxi step goes: the hotel saved as "my hotel" in Back to Hotel (#1741), else the trip's first stay with
/// a matched address, else what the traveller typed.
struct LioArrivalHotel: Equatable, Sendable {
    enum Source: Equatable, Sendable { case myHotel, trip, typed }
    let nameZH: String
    let nameEN: String?
    let addressZH: String?
    let source: Source

    var driverRequestZH: String { "请送我到这家酒店" }

    init(nameZH: String, nameEN: String?, addressZH: String?, source: Source) {
        self.nameZH = nameZH; self.nameEN = nameEN; self.addressZH = addressZH; self.source = source
    }

    /// Only a matched place is trusted for the driver card, as on the trip timeline.
    init?(hotels: [LioRichItinerary.Hotel]) {
        guard let hotel = hotels.first(where: { $0.place.driverAddress?.isEmpty == false }) else { return nil }
        self.init(nameZH: hotel.place.nameZH, nameEN: hotel.place.nameEN, addressZH: hotel.place.driverAddress,
                  source: .trip)
    }

    /// "My hotel" from Back to Hotel. Its place was chosen from a search or the trip, so it is used as saved.
    init(myHotel: LioStayHotel) {
        self.init(nameZH: myHotel.place.nameZH, nameEN: myHotel.place.nameEN, addressZH: myHotel.place.addressZH,
                  source: .myHotel)
    }

    /// The taxi step's destination: "my hotel" first; without one, the trip's stays as before.
    static func destination(myHotel: LioStayHotel?, tripHotels: [LioRichItinerary.Hotel]) -> LioArrivalHotel? {
        if let myHotel { return LioArrivalHotel(myHotel: myHotel) }
        return LioArrivalHotel(hotels: tripHotels)
    }

    init?(typedName: String, address: String) {
        let name = typedName.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !name.isEmpty else { return nil }
        let address = address.trimmingCharacters(in: .whitespacesAndNewlines)
        self.init(nameZH: name, nameEN: nil, addressZH: address.isEmpty ? nil : address, source: .typed)
    }
}

/// `G2CArrivalModeEnabled` in the build's Info.plist; off unless it says YES. JT decides when to turn it on.
enum LioArrivalFeature {
    static let infoKey = "G2CArrivalModeEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }
}

/// Getting online: guidance only. Nothing is sold here and there are no partner or promotion links.
enum LioArrivalInternetOption: String, CaseIterable, Sendable, Identifiable {
    case roaming, esim, localSIM

    var id: Self { self }

    var symbol: String {
        switch self {
        case .roaming: "antenna.radiowaves.left.and.right"
        case .esim: "esim"
        case .localSIM: "simcard"
        }
    }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .roaming: language.text("Roaming on your own number", "用自己号码漫游")
        case .esim: language.text("Travel eSIM", "旅行 eSIM")
        case .localSIM: language.text("Chinese SIM card", "中国本地 SIM 卡")
        }
    }

    func detail(_ language: LioLanguage) -> String {
        switch self {
        case .roaming:
            language.text("Simplest: nothing to install and you keep your number for bank and app codes. Ask your carrier about China roaming prices before you fly.",
                          "最省事：不用另装，自己的号码照常收银行和 App 验证码。出发前向你的运营商问清中国漫游资费。")
        case .esim:
            language.text("Check that your phone supports eSIM and is not locked to one carrier. Buy from a seller you trust and install it before you fly, while you still have Wi-Fi.",
                          "先确认手机支持 eSIM、没有锁网。从你信任的渠道购买，出发前在有 Wi-Fi 时装好。")
        case .localSIM:
            language.text("Sold at carrier shops in China. Bring your passport: SIM cards are registered to your real name. A local number can help with some Chinese apps.",
                          "在中国运营商营业厅办理。带上护照：手机卡需要实名登记。本地号码对部分国内 App 更方便。")
        }
    }

    static func footnote(_ language: LioLanguage) -> String {
        language.text("Keep your home number able to receive texts: payment apps and banks may send codes to it.",
                      "让自己的号码保持能收短信：支付 App 和银行可能会把验证码发到这个号码。")
    }
}

/// Leaving the airport: guidance only. Lio does not book transfers here and shows no booking or partner links
/// (transfers are outside the approved partner categories; adding links needs JT's approval first).
enum LioArrivalTransferOption: String, CaseIterable, Sendable, Identifiable {
    case preBooked, taxi, busOrMetro

    var id: Self { self }

    var symbol: String {
        switch self {
        case .preBooked: "person.crop.rectangle"
        case .taxi: "car.fill"
        case .busOrMetro: "bus"
        }
    }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .preBooked: language.text("Book a pickup before you fly", "出发前预订接机")
        case .taxi: language.text("Taxi or DiDi at the airport", "在机场打车或用滴滴")
        case .busOrMetro: language.text("Airport bus or metro", "机场大巴或地铁")
        }
    }

    func detail(_ language: LioLanguage) -> String {
        switch self {
        case .preBooked:
            language.text("Easiest after a long flight or with luggage and children. Book with a travel platform you trust, give your flight number so the driver can follow delays, and check where you will meet, how long they wait and what the price includes.",
                          "长途飞行后、行李多或带孩子时最省心。在你信任的旅行平台预订，留好航班号方便司机跟进延误，并问清在哪里碰面、等多久、价格包含什么。")
        case .taxi:
            language.text("Follow the signs to the official taxi queue, or to the ride-hailing pickup area if you use DiDi. Say no to people who offer rides inside the arrivals hall. Show the driver your hotel's Chinese name and address.",
                          "按指示牌去官方出租车排队处；用滴滴的话，去网约车上车点。到达大厅里主动拉客的不要跟。给司机看酒店的中文名和地址。")
        case .busOrMetro:
            language.text("Cheapest, and many large airports have a metro or express line. Check the airport's own website for routes and last departures before you fly: late arrivals may miss the last one.",
                          "最省钱，很多大机场有地铁或机场快线。出发前在机场官网查好路线和末班时间；航班到得晚可能赶不上末班。")
        }
    }

    static func footnote(_ language: LioLanguage) -> String {
        language.text("Lio does not book transfers and shows no booking links here.",
                      "Lio 不代订接送机，这里也不放预订链接。")
    }
}
