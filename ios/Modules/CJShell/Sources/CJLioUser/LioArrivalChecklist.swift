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
                ko: "입국 전 준비",
                de: "Vor der Landung"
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
                ko: "모바일 결제 설정",
                de: "Mobiles Bezahlen einrichten"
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
                ko: "인터넷 연결",
                de: "Online gehen"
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
                ko: "공항 이동",
                de: "Vom Flughafen weg"
            )
        case .taxi:
            switch language {
            case .english, .chinese: language.ride("Ride to your hotel", "打车去酒店")
            case .french: "Trajet vers votre hôtel"
            case .japanese: "ホテルへ移動"
            case .russian: "Поездка в отель"
            case .spanish: "Traslado al hotel"
            case .korean: "호텔로 이동"
            case .german: "Fahrt zum Hotel"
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
                ko: "긴급 도움",
                de: "Notfallhilfe"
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
                ko: "무비자·비자 여부 및 공식 입국신고서",
                de: "Visumfrei oder Visum sowie offizielle Einreisekarte"
            )
        case .payment:
            LioShowCardI18n.text(
                language,
                en: "Link your card to Alipay or Weixin Pay",
                zh: "支付宝、微信绑定境外卡",
                fr: "Associez votre carte à Alipay ou Weixin Pay",
                ja: "Alipay・Weixin Pay に海外カードを登録",
                ru: "Привяжите карту к Alipay или Weixin Pay",
                es: "Vincula tu tarjeta a Alipay o Weixin Pay",
                ko: "Alipay 또는 Weixin Pay에 해외 카드 연결",
                de: "Karte mit Alipay oder Weixin Pay verknüpfen"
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
                ko: "로밍, eSIM 또는 현지 SIM",
                de: "Roaming, eSIM oder lokale SIM-Karte"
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
                ko: "사전 예약 픽업, 택시, 버스 또는 지하철",
                de: "Vorgebuchter Transfer, Taxi, Bus oder U-Bahn"
            )
        case .taxi:
            LioShowCardI18n.text(
                language,
                en: "Show the driver your hotel or open DiDi",
                zh: "给司机看酒店地址，或用滴滴",
                fr: "Montrez l'hôtel au chauffeur ou ouvrez DiDi",
                ja: "運転手にホテルを見せるか DiDi を開く",
                ru: "Покажите водителю адрес отеля или откройте DiDi",
                es: "Muestra el hotel al conductor o abre DiDi",
                ko: "기사님께 호텔 주소를 보여주거나 DiDi 열기",
                de: "Hotel dem Fahrer zeigen oder DiDi öffnen"
            )
        case .emergency:
            LioShowCardI18n.text(
                language,
                en: "110, 120, your embassy, medical card",
                zh: "110、120、使领馆、医疗卡",
                fr: "110, 120, votre ambassade, fiche médicale",
                ja: "110、120、大使館、医療カード",
                ru: "110, 120, ваше посольство, медкарта",
                es: "110, 120, tu embajada, ficha médica",
                ko: "110, 120, 대사관, 의료 카드",
                de: "110, 120, deine Botschaft, medizinische Karte"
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

    /// Context-checked Arrival Mode taxi destination (P02): validates `myHotel` through `LioStayHotelMatcher`
    /// before auto-filling it so an unbound or cross-city hotel (e.g. Beijing hotel when arriving in Shanghai)
    /// falls back cleanly to the trip's matched hotel or manual entry.
    static func confirmedDestination(
        myHotel: LioStayHotel?,
        context: LioStayHotelContext?,
        tripHotels: [LioRichItinerary.Hotel]
    ) -> LioArrivalHotel? {
        let confirmed = LioStayHotelMatcher.confirmedHotelForTool(myHotel, context: context)
        return destination(myHotel: confirmed, tripHotels: tripHotels)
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
        case .roaming:
            LioShowCardI18n.text(
                language,
                en: "Roaming on your own number",
                zh: "用自己号码漫游",
                fr: "Itinérance avec votre numéro",
                ja: "ご自身の番号でローミング",
                ru: "Роуминг со своим номером",
                es: "Itinerancia con tu propio número",
                ko: "기존 번호 로밍 사용",
                de: "Roaming mit eigener Nummer"
            )
        case .esim:
            LioShowCardI18n.text(
                language,
                en: "Travel eSIM",
                zh: "旅行 eSIM",
                fr: "eSIM de voyage",
                ja: "旅行用 eSIM",
                ru: "Туристическая eSIM",
                es: "eSIM de viaje",
                ko: "여행용 eSIM",
                de: "Reise-eSIM"
            )
        case .localSIM:
            LioShowCardI18n.text(
                language,
                en: "Chinese SIM card",
                zh: "中国本地 SIM 卡",
                fr: "Carte SIM locale chinoise",
                ja: "中国現地の SIM カード",
                ru: "Китайская SIM-карта",
                es: "Tarjeta SIM local china",
                ko: "중국 현지 SIM 카드",
                de: "Chinesische SIM-Karte"
            )
        }
    }

    func detail(_ language: LioLanguage) -> String {
        switch self {
        case .roaming:
            LioShowCardI18n.text(
                language,
                en: "Simplest: nothing to install and you keep your number for bank and app codes. Ask your carrier about China roaming prices before you fly.",
                zh: "最省事：不用另装，自己的号码照常收银行和 App 验证码。出发前向你的运营商问清中国漫游资费。",
                fr: "Le plus simple : rien à installer et vous gardez votre numéro pour les codes bancaires et d'applications. Vérifiez les tarifs d'itinérance en Chine auprès de votre opérateur avant le départ.",
                ja: "最も手軽です。設定不要で、銀行やアプリの認証コードをそのまま受け取れます。出発前に通信会社へ中国ローミング料金を確認してください。",
                ru: "Самый простой вариант: ничего не нужно устанавливать, а ваш номер продолжит принимать коды от банков и приложений. Перед вылетом уточните у оператора тарифы на роуминг в Китае.",
                es: "Lo más sencillo: no hace falta instalar nada y conservas tu número para códigos bancarios y de aplicaciones. Consulta a tu operador las tarifas de itinerancia en China antes de volar.",
                ko: "가장 간편해요. 별도 설치 없이 기존 번호로 은행 및 앱 인증 문자를 받을 수 있어요. 출발 전 통신사에 중국 로밍 요금을 확인하세요.",
                de: "Am einfachsten: nichts zu installieren und du behältst deine Nummer für Bank- und App-Codes. Frage vor dem Abflug deinen Anbieter nach den Roaming-Tarifen für China."
            )
        case .esim:
            LioShowCardI18n.text(
                language,
                en: "Check that your phone supports eSIM and is not locked to one carrier. Buy from a seller you trust and install it before you fly, while you still have Wi-Fi.",
                zh: "先确认手机支持 eSIM、没有锁网。从你信任的渠道购买，出发前在有 Wi-Fi 时装好。",
                fr: "Vérifiez que votre téléphone prend en charge l'eSIM et n'est pas bloqué par un opérateur. Achetez auprès d'un fournisseur fiable et installez-la en Wi-Fi avant le départ.",
                ja: "端末が eSIM に対応し、SIM ロックされていないことを確認してください。信頼できる販売元から購入し、出発前に Wi-Fi 環境で設定を済ませておきましょう。",
                ru: "Убедитесь, что телефон поддерживает eSIM и не заблокирован под одного оператора. Покупайте у проверенного провайдера и установите профиль по Wi-Fi до вылета.",
                es: "Comprueba que tu teléfono admite eSIM y está libre de operador. Cómprala a un proveedor de confianza e instálala con Wi-Fi antes de viajar.",
                ko: "휴대폰이 eSIM을 지원하고 통신사 잠금이 해제되어 있는지 확인하세요. 신뢰할 수 있는 판매처에서 구매한 뒤 출발 전 Wi-Fi 환경에서 설치하세요.",
                de: "Prüfe, ob dein Handy eSIM unterstützt und keinen SIM-Lock hat. Kaufe bei einem vertrauenswürdigen Anbieter und installiere sie vor dem Abflug im WLAN."
            )
        case .localSIM:
            LioShowCardI18n.text(
                language,
                en: "Sold at carrier shops in China. Bring your passport: SIM cards are registered to your real name. A local number can help with some Chinese apps.",
                zh: "在中国运营商营业厅办理。带上护照：手机卡需要实名登记。本地号码对部分国内 App 更方便。",
                fr: "Vendue dans les boutiques des opérateurs en Chine. Apportez votre passeport : l'enregistrement nominatif est obligatoire. Un numéro local peut faciliter l'usage de certaines applications chinoises.",
                ja: "中国国内の通信会社店舗で購入できます。実名登録のためパスポートをご持参ください。現地番号があると一部の中国アプリで便利です。",
                ru: "Продаётся в салонах связи в Китае. Возьмите паспорт: SIM-карты оформляются по реальному имени. Местный номер удобен для ряда китайских приложений.",
                es: "Se vende en tiendas de operadores en China. Lleva tu pasaporte: el registro nominal es obligatorio. Un número local puede facilitar algunas aplicaciones chinas.",
                ko: "중국 내 통신사 매장에서 개통할 수 있어요. 실명 등록을 위해 여권을 지참하세요. 현지 번호가 있으면 일부 중국 앱 이용에 편리해요.",
                de: "In Mobilfunkshops in China erhältlich. Nimm deinen Reisepass mit: SIM-Karten müssen auf den echten Namen registriert werden. Eine lokale Nummer hilft bei manchen chinesischen Apps."
            )
        }
    }

    static func footnote(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(
            language,
            en: "Keep your home number able to receive texts: payment apps and banks may send codes to it.",
            zh: "让自己的号码保持能收短信：支付 App 和银行可能会把验证码发到这个号码。",
            fr: "Gardez votre numéro habituel capable de recevoir des SMS : banques et applications de paiement peuvent y envoyer des codes.",
            ja: "ご自身の番号で SMS を受信できる状態にしておきましょう。決済アプリや銀行から認証コードが届くことがあります。",
            ru: "Сохраните возможность получать SMS на домашний номер: банки и платёжные приложения могут отправлять туда коды.",
            es: "Mantén tu número habitual activo para recibir SMS: bancos y aplicaciones de pago pueden enviar códigos allí.",
            ko: "결제 앱이나 은행에서 인증 문자를 보낼 수 있으므로 기존 번호의 SMS 수신 기능을 유지하세요.",
            de: "Halte deine gewohnte Nummer für SMS erreichbar: Zahlungs-Apps und Banken senden oft Codes dorthin."
        )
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
        case .preBooked:
            LioShowCardI18n.text(
                language,
                en: "Book a pickup before you fly",
                zh: "出发前预订接机",
                fr: "Réserver un transfert avant le vol",
                ja: "出発前に送迎を予約",
                ru: "Заказать трансфер до вылета",
                es: "Reservar traslado antes de volar",
                ko: "출발 전 공항 픽업 예약",
                de: "Abholung vor dem Flug buchen"
            )
        case .taxi:
            LioShowCardI18n.text(
                language,
                en: "Taxi or DiDi at the airport",
                zh: "在机场打车或用滴滴",
                fr: "Taxi ou DiDi à l'aéroport",
                ja: "空港でタクシーまたは DiDi",
                ru: "Такси или DiDi в аэропорту",
                es: "Taxi o DiDi en el aeropuerto",
                ko: "공항에서 택시 또는 DiDi 이용",
                de: "Taxi oder DiDi am Flughafen"
            )
        case .busOrMetro:
            LioShowCardI18n.text(
                language,
                en: "Airport bus or metro",
                zh: "机场大巴或地铁",
                fr: "Bus d'aéroport ou métro",
                ja: "空港バスまたは地下鉄",
                ru: "Аэроэкспресс, автобус или метро",
                es: "Autobús del aeropuerto o metro",
                ko: "공항버스 또는 지하철",
                de: "Flughafenbus oder U-Bahn"
            )
        }
    }

    func detail(_ language: LioLanguage) -> String {
        switch self {
        case .preBooked:
            LioShowCardI18n.text(
                language,
                en: "Easiest after a long flight or with luggage and children. Book with a travel platform you trust, give your flight number so the driver can follow delays, and check where you will meet, how long they wait and what the price includes.",
                zh: "长途飞行后、行李多或带孩子时最省心。在你信任的旅行平台预订，留好航班号方便司机跟进延误，并问清在哪里碰面、等多久、价格包含什么。",
                fr: "Le plus simple après un long vol, avec des bagages ou des enfants. Réservez sur une plateforme fiable, indiquez votre numéro de vol pour le suivi des retards, et vérifiez le point de rendez-vous, le temps d'attente et ce que couvre le tarif.",
                ja: "長距離フライト後や荷物・お子様連れに最も安心です。信頼できる旅行サイトで予約し、遅延対応のため便名を伝え、待ち合わせ場所・待機時間・料金に含まれる内容を確認しておきましょう。",
                ru: "Самый удобный вариант после долгого перелёта, с багажом или детьми. Бронируйте на проверенной платформе, укажите номер рейса на случай задержки и уточните место встречи, время ожидания и состав цены.",
                es: "Lo más cómodo tras un vuelo largo o con equipaje y niños. Reserva en una plataforma de confianza, indica tu número de vuelo por si hay retrasos y confirma punto de encuentro, tiempo de espera y qué incluye el precio.",
                ko: "장거리 비행 후나 짐·아이가 있을 때 가장 편리해요. 신뢰할 수 있는 여행 플랫폼에서 예약하고 지연 확인용 항공편명을 남기며, 미팅 장소·대기 시간·포함 내역을 미리 확인하세요.",
                de: "Am entspanntesten nach einem langen Flug oder mit Gepäck und Kindern. Buche über eine vertrauenswürdige Plattform, gib deine Flugnummer bei Verspätungen an und prüfe Treffpunkt, Wartezeit und Leistungsumfang."
            )
        case .taxi:
            LioShowCardI18n.text(
                language,
                en: "Follow the signs to the official taxi queue, or to the ride-hailing pickup area if you use DiDi. Say no to people who offer rides inside the arrivals hall. Show the driver your hotel's Chinese name and address.",
                zh: "按指示牌去官方出租车排队处；用滴滴的话，去网约车上车点。到达大厅里主动拉客的不要跟。给司机看酒店的中文名和地址。",
                fr: "Suivez les panneaux vers la file officielle des taxis ou la zone VTC si vous utilisez DiDi. Refusez les personnes qui proposent un trajet dans le hall des arrivées. Montrez au chauffeur le nom et l'adresse de votre hôtel en chinois.",
                ja: "案内表示に従って公式タクシー乗り場、または DiDi 用の配車アプリ乗降場へ進んでください。到着ロビー内で声をかけてくる客引きには応じないでください。運転手にはホテルの中国語名と住所を見せましょう。",
                ru: "Следуйте указателям к официальной очереди такси или зоне посадки онлайн-такси для DiDi. Отказывайтесь от тех, кто предлагает поездки в зале прилёта. Покажите водителю название и адрес отеля на китайском.",
                es: "Sigue las señales hacia la parada oficial de taxis o la zona de recogida VTC si usas DiDi. Rechaza a quienes ofrezcan transporte dentro de la sala de llegadas. Muestra al conductor el nombre y la dirección del hotel en chino.",
                ko: "안내 표지판을 따라 공식 택시 승강장이나 DiDi 호출차량 승차구역으로 이동하세요. 도착 로비 안에서 말을 거는 불법 호객은 거절하고, 기사님께 호텔의 중국어 이름과 주소를 보여주세요.",
                de: "Folge den Schildern zum offiziellen Taxistand oder zum Abholbereich für Fahrdienste wie DiDi. Lehne Angebote von Personen in der Ankunftshalle ab. Zeige dem Fahrer Namen und Adresse deines Hotels auf Chinesisch."
            )
        case .busOrMetro:
            LioShowCardI18n.text(
                language,
                en: "Cheapest, and many large airports have a metro or express line. Check the airport's own website for routes and last departures before you fly: late arrivals may miss the last one.",
                zh: "最省钱，很多大机场有地铁或机场快线。出发前在机场官网查好路线和末班时间；航班到得晚可能赶不上末班。",
                fr: "L'option la plus économique : de nombreux grands aéroports disposent d'un métro ou d'une ligne express. Consultez le site officiel de l'aéroport avant le départ pour les itinéraires et derniers départs en cas d'arrivée tardive.",
                ja: "最も経済的で、多くの主要空港に地下鉄や空港快速があります。深夜到着では終電に間に合わない場合があるため、出発前に空港の公式サイトで路線と最終時刻を確認してください。",
                ru: "Самый бюджетный вариант: во многих крупных аэропортах есть метро или экспресс. Перед вылетом проверьте маршруты и время последнего отправления на сайте аэропорта на случай позднего прилёта.",
                es: "La opción más económica; muchos aeropuertos grandes tienen metro o tren exprés. Consulta las rutas y los últimos horarios en la web oficial del aeropuerto antes de volar por si llegas tarde.",
                ko: "가장 저렴하며 많은 대형 공항에 지하철이나 공항철도가 연결되어 있어요. 늦게 도착하면 막차를 놓칠 수 있으므로 출발 전 공항 공식 안내에서 노선과 막차 시간을 확인하세요.",
                de: "Am günstigsten, und viele große Flughäfen haben eine U-Bahn oder Expresslinie. Prüfe vor dem Abflug auf der Website des Flughafens Strecken und letzte Abfahrten, falls du spät landest."
            )
        }
    }

    static func footnote(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(
            language,
            en: "Lio does not book transfers and shows no booking links here.",
            zh: "Lio 不代订接送机，这里也不放预订链接。",
            fr: "Lio ne réserve pas de transferts et n'affiche aucun lien de réservation ici.",
            ja: "Lio では送迎の手配を行わず、予約リンクも掲載していません。",
            ru: "Lio не бронирует трансферы и не размещает здесь ссылки на бронирование.",
            es: "Lio no reserva traslados ni muestra enlaces de reserva aquí.",
            ko: "Lio는 공항 픽업을 대행하지 않으며 이곳에 예약 링크도 표시하지 않아요.",
            de: "Lio bucht keine Transfers und zeigt hier keine Buchungslinks."
        )
    }
}
