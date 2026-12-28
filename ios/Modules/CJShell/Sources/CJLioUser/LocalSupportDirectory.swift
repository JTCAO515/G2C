import CJStrictJSON
import Foundation

struct LocalSupportPhone: Decodable, Equatable, Sendable {
    let number: String

    init(_ number: String) throws {
        let international = number.hasPrefix("+")
        let digits = international ? number.utf8.dropFirst() : number.utf8[...]
        guard (international ? 8...15 : 3...15).contains(digits.count),
              digits.allSatisfy({ (48...57).contains($0) }),
              !international || digits.first != 48 else {
            throw LocalSupportDirectory.Failure.invalidPhone
        }
        self.number = number
    }

    fileprivate init(mainlandShortNumber: Int) {
        number = String(mainlandShortNumber)
    }

    init(from decoder: any Decoder) throws {
        try self.init(decoder.singleValueContainer().decode(String.self))
    }

    var url: URL { URL(string: "tel:" + number)! }
}

struct LocalSupportDirectory: Sendable {
    enum Failure: Error, Equatable {
        case missingResource, invalidMetadata, invalidPhone, invalidEmbassy, duplicateCountry
    }

    struct Text: Decodable, Sendable {
        let zh: String
        let en: String
        let fr: String?
        let ja: String?
        let ru: String?
        let es: String?
        let ko: String?
        let de: String?

        private enum CodingKeys: String, CodingKey {
            case zh, en
        }

        init(
            zh: String,
            en: String,
            fr: String? = nil,
            ja: String? = nil,
            ru: String? = nil,
            es: String? = nil,
            ko: String? = nil,
            de: String? = nil
        ) {
            self.zh = zh
            self.en = en
            self.fr = fr
            self.ja = ja
            self.ru = ru
            self.es = es
            self.ko = ko
            self.de = de
        }

        init(from decoder: any Decoder) throws {
            let container = try decoder.container(keyedBy: CodingKeys.self)
            self.zh = try container.decode(String.self, forKey: .zh)
            self.en = try container.decode(String.self, forKey: .en)
            self.fr = nil
            self.ja = nil
            self.ru = nil
            self.es = nil
            self.ko = nil
            self.de = nil
        }

        func localized(_ language: LioLanguage) -> String {
            switch language {
            case .english: en
            case .chinese: zh
            case .french: fr ?? en
            case .japanese: ja ?? en
            case .russian: ru ?? en
            case .spanish: es ?? en
            case .korean: ko ?? en
            case .german: de ?? en
            }
        }

        fileprivate var isComplete: Bool {
            !zh.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                && !en.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        }
    }

    struct Contact: Identifiable, Sendable {
        let id: String
        let title: Text
        let phone: LocalSupportPhone
        let detail: Text?

        fileprivate init(_ id: String, _ title: Text, _ number: Int, detail: Text? = nil) {
            self.id = id
            self.title = title
            phone = LocalSupportPhone(mainlandShortNumber: number)
            self.detail = detail
        }
    }

    struct Embassy: Decodable, Identifiable, Sendable {
        let countryCode: String
        let country: Text
        let name: Text
        let address: Text?
        let phone: LocalSupportPhone?
        let consularPhone: LocalSupportPhone?
        let website: URL?
        let latitude: Double?
        let longitude: Double?
        var id: String { countryCode }

        fileprivate var isValid: Bool {
            countryCode.utf8.count == 2 && countryCode.utf8.allSatisfy { (65...90).contains($0) }
                && country.isComplete && name.isComplete && address?.isComplete != false
                && website.map(Self.isWebAddress) != false && hasValidCoordinates
        }

        private static func isWebAddress(_ url: URL) -> Bool {
            (url.scheme == "https" || url.scheme == "http")
                && url.host?.isEmpty == false && url.user == nil && url.password == nil
        }

        private var hasValidCoordinates: Bool {
            switch (latitude, longitude) {
            case let (latitude?, longitude?):
                (-90...90).contains(latitude) && (-180...180).contains(longitude)
            case (nil, nil):
                true
            default:
                false
            }
        }
    }

    private struct EmbassyFile: Decodable {
        let dataVersion: Int
        let verifiedAt: String
        let embassies: [Embassy]
    }

    let dataVersion: Int
    let verifiedAt: String
    let embassies: [Embassy]

    private static let cachedBundled: Result<Self, Error> = Result {
        guard let file = Bundle.module.url(forResource: "LocalSupportDirectory.v1", withExtension: "json") else {
            throw Failure.missingResource
        }
        return try decode(Data(contentsOf: file))
    }

    static func bundled() throws -> Self {
        try cachedBundled.get()
    }

    static func decode(_ data: Data) throws -> Self {
        var reader = StrictJSONReader<DirectoryJSONPolicy>(bytes: Array(data))
        try reader.check()
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        let file = try decoder.decode(EmbassyFile.self, from: data)
        guard file.dataVersion == 1, LioCachedFormatters.isValidISO8601FullDate(file.verifiedAt) else {
            throw Failure.invalidMetadata
        }
        guard file.embassies.allSatisfy(\.isValid) else { throw Failure.invalidEmbassy }
        guard Set(file.embassies.map(\.countryCode)).count == file.embassies.count else {
            throw Failure.duplicateCountry
        }
        return Self(dataVersion: file.dataVersion, verifiedAt: file.verifiedAt, embassies: file.embassies)
    }

    static let emergencyContacts = [
        Contact(
            "police",
            Text(zh: "报警", en: "Police", fr: "Police", ja: "警察", ru: "Полиция", es: "Policía", ko: "경찰", de: "Polizei"),
            110
        ),
        Contact(
            "ambulance",
            Text(zh: "急救", en: "Ambulance", fr: "Ambulance", ja: "救急", ru: "Скорая помощь", es: "Ambulancia", ko: "구급", de: "Rettungsdienst"),
            120
        ),
        Contact(
            "fire",
            Text(zh: "火警", en: "Fire", fr: "Pompiers", ja: "消防・火事", ru: "Пожарная", es: "Bomberos", ko: "화재·소방", de: "Feuerwehr"),
            119
        ),
        Contact(
            "traffic",
            Text(zh: "交通事故", en: "Traffic accidents", fr: "Accidents de la route", ja: "交通事故", ru: "ДТП", es: "Accidentes de tráfico", ko: "교통사고", de: "Verkehrsunfälle"),
            122
        ),
    ]

    static let helpContacts = [
        Contact(
            "city",
            Text(
                zh: "政务服务便民热线",
                en: "City Service Hotline",
                fr: "Ligne de services publics",
                ja: "行政サービスホットライン",
                ru: "Городская служба поддержки",
                es: "Línea de servicios públicos",
                ko: "공공 서비스 핫라인",
                de: "Bürger-Service-Hotline"
            ),
            12345,
            detail: Text(
                zh: "接通后可询问是否提供英语服务。",
                en: "Ask whether English is available when you connect.",
                fr: "Demandez si un service en anglais est disponible lors de l'appel.",
                ja: "つながったら英語対応が可能か確認してください。",
                ru: "При соединении уточните, доступно ли обслуживание на английском.",
                es: "Pregunta si disponen de atención en inglés al conectar.",
                ko: "연결되면 영어 지원이 가능한지 문의하세요.",
                de: "Frage nach der Verbindung, ob englischsprachige Hilfe verfügbar ist."
            )
        ),
        Contact(
            "immigration",
            Text(
                zh: "国家移民管理局服务热线",
                en: "National Immigration Administration Hotline",
                fr: "Ligne de la NIA (immigration)",
                ja: "国家移民管理局サービスホットライン",
                ru: "Горячая линия миграционной службы (NIA)",
                es: "Línea de la Administración de Inmigración (NIA)",
                ko: "국가이민관리국(NIA) 핫라인",
                de: "Einwanderungsbehörde-Hotline (NIA)"
            ),
            12367,
            detail: Text(
                zh: "咨询签证、出入境和居留。",
                en: "For visas, entry, exit and residence.",
                fr: "Pour les visas, l'entrée, la sortie et le séjour.",
                ja: "ビザ、出入国、滞在に関する相談。",
                ru: "Вопросы виз, въезда, выезда и пребывания.",
                es: "Para visados, entrada, salida y estancia.",
                ko: "비자, 출입국 및 체류 관련 문의.",
                de: "Für Fragen zu Visum, Einreise, Ausreise und Aufenthalt."
            )
        ),
    ]

    static let consumerContacts = [
        Contact(
            "consumer",
            Text(
                zh: "全国市场监管投诉举报热线",
                en: "Consumer Complaints Hotline",
                fr: "Ligne des plaintes consommateurs",
                ja: "消費者苦情相談ホットライン",
                ru: "Горячая линия защиты прав потребителей",
                es: "Línea de reclamaciones de consumo",
                ko: "소비자 불만 신고 핫라인",
                de: "Verbraucher-Beschwerdehotline"
            ),
            12315,
            detail: Text(
                zh: "反映购物、餐饮和价格问题。",
                en: "For shopping, dining and pricing complaints.",
                fr: "Pour les litiges d'achats, de restauration et de prix.",
                ja: "買い物・飲食・料金トラブルの相談。",
                ru: "Жалобы на покупки, рестораны и завышение цен.",
                es: "Para quejas de compras, restaurantes y precios.",
                ko: "쇼핑, 식당 및 가격 분쟁 신고.",
                de: "Für Beschwerden zu Einkauf, Gastronomie und Preisen."
            )
        ),
        Contact(
            "tourism",
            Text(
                zh: "旅游投诉",
                en: "Tourism complaints",
                fr: "Plaintes touristiques",
                ja: "観光トラブル相談",
                ru: "Жалобы по туризму",
                es: "Reclamaciones turísticas",
                ko: "관광 불편 신고",
                de: "Tourismus-Beschwerden"
            ),
            12345,
            detail: Text(
                zh: "通过当地政务服务热线反映旅游问题。",
                en: "Contact the local public service hotline about tourism complaints.",
                fr: "Signalez les litiges touristiques via la ligne locale des services publics.",
                ja: "現地の行政サービスホットラインで観光トラブルを相談できます。",
                ru: "Сообщите о туристических проблемах на местную линию госуслуг.",
                es: "Informa sobre incidencias turísticas a través de la línea local de servicios públicos.",
                ko: "현지 공공 서비스 핫라인을 통해 관광 불편 사항을 신고하세요.",
                de: "Melde Probleme im Tourismus über die lokale Bürger-Service-Hotline."
            )
        ),
    ]
}

/// Eight-language labels and disclaimers for `LioLocalSupportView` (cross-platform testable).
enum LioLocalSupportCopy {
    static func title(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Local Support", zh: "本地协助", fr: "Aide locale", ja: "現地サポート", ru: "Местная помощь", es: "Ayuda local", ko: "현지 지원", de: "Hilfe vor Ort")
    }
    static func ok(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "OK", zh: "好", fr: "OK", ja: "OK", ru: "ОК", es: "OK", ko: "확인", de: "OK")
    }
    static func close(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Close", zh: "关闭", fr: "Fermer", ja: "閉じる", ru: "Закрыть", es: "Cerrar", ko: "닫기", de: "Schließen")
    }
    static func emergencyNumbers(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Emergency numbers", zh: "紧急报警", fr: "Numéros d'urgence", ja: "緊急通報番号", ru: "Экстренные номера", es: "Números de emergencia", ko: "긴급 신고 번호", de: "Notrufnummern")
    }
    static func helpLines(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Help lines", zh: "求助热线", fr: "Lignes d'assistance", ja: "相談ホットライン", ru: "Линии помощи", es: "Líneas de ayuda", ko: "도움 핫라인", de: "Hilfs-Hotlines")
    }
    static func showAndFindHelp(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Show and find help", zh: "出示与求助", fr: "Montrer et trouver de l'aide", ja: "提示カードとサポート", ru: "Карточки и помощь рядом", es: "Mostrar y buscar ayuda", ko: "보여주기 및 도움 찾기", de: "Vorzeigen & Hilfe finden")
    }
    static func antiScamDetail(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Offline alerts, refusal & police cards",
            zh: "离线防骗提醒、拒绝卡与 110 沟通卡",
            fr: "Alertes hors ligne, cartes de refus et police 110",
            ja: "オフライン詐欺対策・お断りカード・110番カード",
            ru: "Офлайн-предупреждения, карточки отказа и 110",
            es: "Alertas sin conexión, tarjetas de rechazo y policía 110",
            ko: "오프라인 사기 주의, 거절 카드 및 110 신고 카드",
            de: "Offline-Hinweise, Ablehnungs- & Polizei-110-Karten"
        )
    }
    static func showALocal(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Show a Local", zh: "给当地人看", fr: "Montrer sur place", ja: "現地の人に提示", ru: "Показать местным", es: "Mostrar a un local", ko: "현지인에게 보여주기", de: "Vor Ort zeigen")
    }
    static func showALocalDetail(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Large Chinese cards for asking for help",
            zh: "大字中文求助卡",
            fr: "Cartes en grands caractères chinois pour demander de l'aide",
            ja: "助けを求める大きな中国語カード",
            ru: "Крупные карточки на китайском для просьбы о помощи",
            es: "Tarjetas grandes en chino para pedir ayuda",
            ko: "도움을 요청하는 큰 글씨 중국어 카드",
            de: "Große chinesische Karten für Hilfe"
        )
    }
    static func whereAmI(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Where Am I?", zh: "我在哪", fr: "Où suis-je ?", ja: "現在地を確認", ru: "Где я?", es: "¿Dónde estoy?", ko: "내 위치 확인", de: "Wo bin ich?")
    }
    static func whereAmIDetail(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Your current address in Chinese",
            zh: "当前位置的中文地址",
            fr: "Votre adresse actuelle en chinois",
            ja: "現在地の中国語住所",
            ru: "Ваш текущий адрес на китайском",
            es: "Tu dirección actual en chino",
            ko: "현재 위치의 중국어 주소",
            de: "Deine aktuelle Adresse auf Chinesisch"
        )
    }
    static func consulatesGeneral(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Consulates General", zh: "总领馆", fr: "Consulats généraux", ja: "総領事館", ru: "Генеральные консульства", es: "Consulados generales", ko: "총영사관", de: "Generalkonsulate")
    }
    static func consulatesDetail(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Find a consulate by city", zh: "按城市查找总领馆", fr: "Trouver un consulat par ville", ja: "都市別に総領事館を探す", ru: "Найти консульство по городу", es: "Buscar consulado por ciudad", ko: "도시별 총영사관 찾기", de: "Konsulat nach Stadt finden")
    }
    static func embassyLoadFailed(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Embassy contacts couldn’t be loaded.",
            zh: "暂时无法显示使馆联系方式。",
            fr: "Impossible de charger les coordonnées des ambassades.",
            ja: "大使館の連絡先を読み込めませんでした。",
            ru: "Не удалось загрузить контакты посольств.",
            es: "No se pudieron cargar los contactos de las embajadas.",
            ko: "대사관 연락처를 불러올 수 없어요.",
            de: "Botschaftskontakte konnten nicht geladen werden."
        )
    }
    static func consumerServices(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Consumer services", zh: "消费者服务", fr: "Services consommateurs", ja: "消費者相談", ru: "Защита потребителей", es: "Servicios al consumidor", ko: "소비자 서비스", de: "Verbraucherservice")
    }
    static func verifiedAsOf(_ date: String, _ l: LioLanguage) -> String {
        switch l {
        case .english: "Verified as of \(date)"
        case .chinese: "信息核对至 \(date)"
        case .french: "Vérifié au \(date)"
        case .japanese: "\(date) 時点の確認情報"
        case .russian: "Проверено на \(date)"
        case .spanish: "Comprobado a fecha \(date)"
        case .korean: "\(date) 기준 확인됨"
        case .german: "Geprüft am \(date)"
        }
    }
    static func availabilityMayChange(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Phone services and availability may change.",
            zh: "电话服务和接听情况可能变化。",
            fr: "Les services téléphoniques et leur disponibilité peuvent évoluer.",
            ja: "電話サービスや対応状況は変更される場合があります。",
            ru: "Телефонные службы и их доступность могут меняться.",
            es: "Los servicios telefónicos y su disponibilidad pueden cambiar.",
            ko: "전화 서비스 및 응대 가능 여부는 변경될 수 있어요.",
            de: "Telefondienste und Erreichbarkeit können sich ändern."
        )
    }
    static func callPrefix(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Call", zh: "拨打", fr: "Appeler", ja: "電話する", ru: "Позвонить", es: "Llamar a", ko: "전화 걸기", de: "Anrufen")
    }
    static func myEmbassy(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "My embassy", zh: "我的使馆", fr: "Mon ambassade", ja: "自国の大使館", ru: "Моё посольство", es: "Mi embajada", ko: "내 대사관", de: "Meine Botschaft")
    }
    static func embassyUnavailable(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Embassy contacts are unavailable.",
            zh: "使馆联系方式暂不可用。",
            fr: "Les coordonnées de l'ambassade sont indisponibles.",
            ja: "大使館の連絡先は現在利用できません。",
            ru: "Контакты посольства недоступны.",
            es: "Los contactos de la embajada no están disponibles.",
            ko: "대사관 연락처를 이용할 수 없어요.",
            de: "Botschaftskontakte sind nicht verfügbar."
        )
    }
    static func chooseNationality(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Choose your nationality", zh: "选择你的国籍", fr: "Choisir votre nationalité", ja: "国籍を選択", ru: "Выберите гражданство", es: "Elegir nacionalidad", ko: "국적 선택", de: "Staatsangehörigkeit wählen")
    }
    static func changeNationality(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Change nationality", zh: "更改国籍", fr: "Changer de nationalité", ja: "国籍を変更", ru: "Изменить гражданство", es: "Cambiar nacionalidad", ko: "국적 변경", de: "Staatsangehörigkeit ändern")
    }
    static func cannotOpenDialer(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "This device couldn’t open the phone dialler.",
            zh: "此设备无法打开拨号界面。",
            fr: "Cet appareil n'a pas pu ouvrir l'application Téléphone.",
            ja: "この端末では電話アプリを開けませんでした。",
            ru: "На этом устройстве не удалось открыть набор номера.",
            es: "Este dispositivo no pudo abrir el marcador telefónico.",
            ko: "이 기기에서 전화 앱을 열 수 없어요.",
            de: "Die Telefon-App konnte auf diesem Gerät nicht geöffnet werden."
        )
    }
    static func callEmbassy(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Call embassy", zh: "拨打使馆总机", fr: "Appeler l'ambassade", ja: "大使館代表番号に電話", ru: "Позвонить в посольство", es: "Llamar a la embajada", ko: "대사관 대표번호로 전화", de: "Botschaft anrufen")
    }
    static func switchboardUnavailable(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "An embassy switchboard number is unavailable.",
            zh: "暂无使馆总机号码。",
            fr: "Numéro de standard de l'ambassade indisponible.",
            ja: "大使館の代表番号は掲載されていません。",
            ru: "Номер коммутатора посольства недоступен.",
            es: "Número central de la embajada no disponible.",
            ko: "대사관 대표번호 정보가 없어요.",
            de: "Keine Zentrale der Botschaft verfügbar."
        )
    }
    static func callConsular(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Call consular assistance", zh: "拨打领事协助", fr: "Appeler l'assistance consulaire", ja: "領事支援に電話", ru: "Позвонить в консульскую помощь", es: "Llamar a asistencia consular", ko: "영사 지원 전화", de: "Konsularhilfe anrufen")
    }
    static func copyAddress(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Copy address", zh: "复制地址", fr: "Copier l'adresse", ja: "住所をコピー", ru: "Скопировать адрес", es: "Copiar dirección", ko: "주소 복사", de: "Adresse kopieren")
    }
    static func openInMaps(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Open in Maps", zh: "在地图中打开", fr: "Ouvrir dans Plans", ja: "マップで開く", ru: "Открыть на карте", es: "Abrir en Mapas", ko: "지도에서 열기", de: "In Karten öffnen")
    }
    static func mapsOfflineNote(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Maps searches by address. If you’re offline, you can copy it.",
            zh: "地图会按地址搜索。离线时可以复制地址。",
            fr: "Plans recherche par adresse. Hors ligne, vous pouvez la copier.",
            ja: "マップは住所で検索します。オフライン時は住所をコピーできます。",
            ru: "Карты ищут по адресу. Без сети адрес можно скопировать.",
            es: "Mapas busca por dirección. Sin conexión puedes copiarla.",
            ko: "지도는 주소로 검색해요. 오프라인에서는 주소를 복사할 수 있어요.",
            de: "Karten sucht nach der Adresse. Offline kannst du sie kopieren."
        )
    }
    static func mapsOpenFailed(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Maps couldn’t open this address.",
            zh: "地图无法打开此地址。",
            fr: "Impossible d'ouvrir cette adresse dans Plans.",
            ja: "マップでこの住所を開けませんでした。",
            ru: "Не удалось открыть этот адрес на карте.",
            es: "Mapas no pudo abrir esta dirección.",
            ko: "지도에서 이 주소를 열 수 없어요.",
            de: "Karten konnte diese Adresse nicht öffnen."
        )
    }
    static func noMatchingCountries(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "No matching countries or regions",
            zh: "未找到匹配的国家或地区",
            fr: "Aucun pays ou région correspondant",
            ja: "一致する国・地域が見つかりません",
            ru: "Совпадающие страны или регионы не найдены",
            es: "No hay países ni regiones coincidentes",
            ko: "일치하는 국가 또는 지역이 없어요",
            de: "Keine passenden Länder oder Regionen"
        )
    }
    static func searchCountries(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Search countries", zh: "搜索国家", fr: "Rechercher un pays", ja: "国・地域を検索", ru: "Поиск страны", es: "Buscar país", ko: "국가 검색", de: "Länder suchen")
    }
}


private enum DirectoryJSONPolicy: StrictJSONPolicy {
    static var failure: LocalSupportDirectory.Failure { .invalidMetadata }
    static var requiresObjectRoot: Bool { true }
}
