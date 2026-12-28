/// Names for the same destinations and sections across all 8 supported languages. Turning off RDNaming restores each
/// surface's existing wording, including the action labels.
enum LioNaming: CaseIterable {
    case editTrip, openCanvas, popularRoutes, savedRoutes, dayByDay, seePlan, arrivalDay, openArrival

    func text(_ language: LioLanguage, flags: LioRedesignFlags = .current) -> String {
        if flags[.naming] {
            switch self {
            case .editTrip, .openCanvas:
                return language.pick(
                    en: "Edit trip", zh: "编辑行程", fr: "Modifier le voyage", ja: "旅程を編集",
                    ru: "Изменить поездку", es: "Editar viaje", ko: "여행 편집", de: "Reise bearbeiten"
                )
            case .popularRoutes:
                return language.pick(
                    en: "Popular routes", zh: "热门路线", fr: "Itinéraires populaires", ja: "人気のルート",
                    ru: "Популярные маршруты", es: "Rutas populares", ko: "인기 코스", de: "Beliebte Routen"
                )
            case .savedRoutes:
                return language.pick(
                    en: "Saved routes", zh: "已保存的路线", fr: "Itinéraires enregistrés", ja: "保存したルート",
                    ru: "Сохранённые маршруты", es: "Rutas guardadas", ko: "저장한 코스", de: "Gespeicherte Routen"
                )
            case .dayByDay:
                return language.pick(
                    en: "Day by day", zh: "每天安排", fr: "Jour par jour", ja: "日ごとの予定",
                    ru: "По дням", es: "Día a día", ko: "일차별 일정", de: "Tag für Tag"
                )
            case .seePlan:
                return language.pick(
                    en: "See the plan", zh: "查看每天安排", fr: "Voir le programme", ja: "予定を見る",
                    ru: "Смотреть план", es: "Ver el plan", ko: "일정 보기", de: "Plan ansehen"
                )
            case .arrivalDay, .openArrival:
                return language.pick(
                    en: "Arrival day", zh: "落地当天要办的事", fr: "Jour d’arrivée", ja: "到着当日の準備",
                    ru: "День прибытия", es: "Día de llegada", ko: "도착 당일 준비", de: "Ankunftstag"
                )
            }
        }
        switch self {
        case .editTrip:
            return language.pick(
                en: "Trip canvas", zh: "行程画布", fr: "Atelier de voyage", ja: "旅程キャンバス",
                ru: "Холст поездки", es: "Lienzo del viaje", ko: "여행 캔버스", de: "Reise-Übersicht"
            )
        case .openCanvas:
            return language.pick(
                en: "Open trip canvas", zh: "打开行程画布", fr: "Ouvrir l’atelier", ja: "旅程キャンバスを開く",
                ru: "Открыть холст поездки", es: "Abrir lienzo del viaje", ko: "여행 캔버스 열기", de: "Reise-Übersicht öffnen"
            )
        case .popularRoutes, .savedRoutes:
            return language.pick(
                en: "Roadbook", zh: "路书", fr: "Carnet", ja: "ロードブック",
                ru: "Дорожная книга", es: "Cuaderno", ko: "로드북", de: "Reisebuch"
            )
        case .dayByDay:
            return language.pick(
                en: "Day by day", zh: "日程", fr: "Jour par jour", ja: "スケジュール",
                ru: "Расписание", es: "Día a día", ko: "일정", de: "Tagesplan"
            )
        case .seePlan:
            return language.pick(
                en: "See the plan", zh: "查看日程", fr: "Voir le programme", ja: "スケジュールを見る",
                ru: "Смотреть расписание", es: "Ver el plan", ko: "일정 보기", de: "Plan ansehen"
            )
        case .arrivalDay:
            return language.pick(
                en: "Arrival Mode", zh: "落地模式", fr: "Mode arrivée", ja: "到着モード",
                ru: "Режим прибытия", es: "Modo llegada", ko: "도착 모드", de: "Ankunftsmodus"
            )
        case .openArrival:
            return language.pick(
                en: "Open Arrival Mode", zh: "打开落地模式", fr: "Ouvrir le mode arrivée", ja: "到着モードを開く",
                ru: "Открыть режим прибытия", es: "Abrir modo llegada", ko: "도착 모드 열기", de: "Ankunftsmodus öffnen"
            )
        }
    }

    static func todoCount(_ count: Int, _ language: LioLanguage, flags: LioRedesignFlags = .current) -> String {
        if flags[.naming] {
            return language.pick(
                en: "To-do · \(count)",
                zh: "要办的事 · \(count) 项",
                fr: "À faire · \(count)",
                ja: "やること · \(count)件",
                ru: "Дела · \(count)",
                es: "Por hacer · \(count)",
                ko: "할 일 · \(count)개",
                de: "Aufgaben · \(count)"
            )
        }
        return language.pick(
            en: "\(count) to do",
            zh: "\(count) 项待办",
            fr: "\(count) à faire",
            ja: "残り\(count)件",
            ru: "Осталось: \(count)",
            es: "\(count) pendientes",
            ko: "할 일 \(count)개",
            de: "\(count) offen"
        )
    }

    static func scheduleDay(_ day: LioTripScheduleDay, today: LioTripDay, _ language: LioLanguage,
                            flags: LioRedesignFlags = .current) -> String {
        if flags[.naming] {
            if day.isToday {
                return language.pick(
                    en: "Today", zh: "今天", fr: "Aujourd’hui", ja: "今日",
                    ru: "Сегодня", es: "Hoy", ko: "오늘", de: "Heute"
                )
            }
            if day.date == today.adding(days: 1) {
                return language.pick(
                    en: "Tomorrow", zh: "明天", fr: "Demain", ja: "明日",
                    ru: "Завтра", es: "Mañana", ko: "내일", de: "Morgen"
                )
            }
        }
        return language.pick(
            en: "Day \(day.number)",
            zh: "第 \(day.number) 天",
            fr: "Jour \(day.number)",
            ja: "\(day.number)日目",
            ru: "День \(day.number)",
            es: "Día \(day.number)",
            ko: "\(day.number)일차",
            de: "Tag \(day.number)"
        )
    }

    static func showAllDays(_ count: Int, _ language: LioLanguage, flags: LioRedesignFlags = .current) -> String {
        let ruDays = LioPluralForms(
            one: "{count} день",
            few: "{count} дня",
            many: "{count} дней",
            other: "{count} дней"
        ).resolve(count: count, for: .russian).replacingOccurrences(of: "{count}", with: String(count))
        let deDays = count == 1 ? "1 Tag" : "\(count) Tage"
        let frDays = count <= 1 ? "\(count) jour" : "\(count) jours"
        let esDays = count == 1 ? "1 día" : "\(count) días"
        let zhText = flags[.naming] ? "查看每天安排（共 \(count) 天）" : "查看完整日程（共 \(count) 天）"
        return language.pick(
            en: "See all \(count) days",
            zh: zhText,
            fr: "Voir les \(frDays)",
            ja: "全\(count)日分を見る",
            ru: "Все \(ruDays)",
            es: "Ver los \(esDays)",
            ko: "전체 \(count)일 보기",
            de: "Alle \(deDays) ansehen"
        )
    }
}

/// Shared copy and order for the floating 4-tab bar (Trips · Toolkit · Me · Lio).
enum LioTabCopy {
    static let displayOrder: [LioTab] = [.trips, .tools, .me, .chat]

    static func identifier(_ tab: LioTab) -> String {
        switch tab {
        case .trips: "lio.tab.trips"
        case .tools: "lio.tab.tools"
        case .me: "lio.tab.me"
        case .chat: "lio.tab.chat"
        }
    }

    static func title(_ tab: LioTab, language: LioLanguage) -> String {
        switch tab {
        case .trips:
            language.pick(en: "Trips", zh: "行程", fr: "Voyages", ja: "旅程", ru: "Поездки", es: "Viajes", ko: "여행", de: "Reisen")
        case .tools:
            language.pick(en: "Toolkit", zh: "工具箱", fr: "Outils", ja: "ツール", ru: "Инструменты", es: "Herramientas", ko: "도구", de: "Tools")
        case .me:
            language.pick(en: "Me", zh: "我的", fr: "Moi", ja: "マイ", ru: "Профиль", es: "Yo", ko: "내 정보", de: "Ich")
        case .chat:
            "Lio"
        }
    }

    static func symbol(_ tab: LioTab) -> String {
        switch tab {
        case .trips: "calendar"
        case .tools: "circle.grid.2x2"
        case .me: "person.crop.circle"
        case .chat: "sparkles"
        }
    }
}

/// Pure layout specification for the Wave 1 Toolkit screen (`01-Go2China-产品结论与技术构想.md` §三).
enum LioToolkitLayout {
    static func title(_ language: LioLanguage) -> String {
        LioTabCopy.title(.tools, language: language)
    }

    enum QuickSlot: String, CaseIterable, Identifiable, Sendable {
        case translate, shop, ride, transport, roadbook, nearby

        var id: String { rawValue }

        var symbol: String {
            switch self {
            case .translate: "character.bubble"
            case .shop: "bag.fill"
            case .ride: "car.fill"
            case .transport: "tram.fill"
            case .roadbook: "book.closed"
            case .nearby: "mappin.and.ellipse"
            }
        }

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .translate:
                language.pick(en: "Translate", zh: "翻译", fr: "Traduire", ja: "翻訳", ru: "Перевод", es: "Traducir", ko: "번역", de: "Übersetzen")
            case .shop:
                language.pick(en: "Shop", zh: "购物", fr: "Achats", ja: "買い物", ru: "Покупки", es: "Compras", ko: "쇼핑", de: "Einkauf")
            case .ride:
                language.pick(en: "Ride", zh: "打车", fr: "Taxi", ja: "配車", ru: "Такси", es: "Taxi", ko: "택시", de: "Taxi")
            case .transport:
                language.pick(en: "Transport", zh: "交通", fr: "Transports", ja: "交通", ru: "Транспорт", es: "Transporte", ko: "교통", de: "Verkehr")
            case .roadbook:
                language.pick(en: "Roadbook", zh: "路书", fr: "Carnet", ja: "ロードブック", ru: "Книга", es: "Cuaderno", ko: "로드북", de: "Reisebuch")
            case .nearby:
                language.pick(en: "Nearby", zh: "附近", fr: "À proximité", ja: "周辺", ru: "Рядом", es: "Cerca", ko: "주변", de: "In der Nähe")
            }
        }

        func subtitle(_ language: LioLanguage) -> String {
            switch self {
            case .translate:
                language.pick(
                    en: "Text, voice & photo scan", zh: "文字、语音与拍照扫描",
                    fr: "Texte, voix et scan photo", ja: "テキスト・音声・写真スキャン",
                    ru: "Текст, голос и фотоскан", es: "Texto, voz y escaneo",
                    ko: "텍스트·음성·사진 스캔", de: "Text, Sprache & Foto-Scan"
                )
            case .shop:
                language.pick(
                    en: "Barcode, compare & gifts", zh: "条码、比价与挑礼物",
                    fr: "Code-barres, prix et cadeaux", ja: "バーコード・価格比較・お土産",
                    ru: "Штрихкод, цены и подарки", es: "Código, precios y regalos",
                    ko: "바코드·비교·선물 고르기", de: "Barcode, Vergleich & Geschenke"
                )
            case .ride:
                language.pick(
                    en: "Instant ride & address", zh: "即时打车",
                    fr: "Trajet rapide et adresse", ja: "配車と中国語住所",
                    ru: "Быстрое такси и адрес", es: "Taxi rápido y dirección",
                    ko: "즉시 호출과 주소 카드", de: "Sofort-Fahrt & Adresse"
                )
            case .transport:
                language.pick(
                    en: "Metro, rail, flights & hubs", zh: "地铁、列车、航班与枢纽",
                    fr: "Métro, trains, vols et gares", ja: "地下鉄・鉄道・フライト・拠点",
                    ru: "Метро, поезда, рейсы и узлы", es: "Metro, trenes, vuelos y estaciones",
                    ko: "지하철·기차·항공·교통 허브", de: "U-Bahn, Zug, Flug & Knoten"
                )
            case .roadbook:
                language.pick(
                    en: "Your travel handbook", zh: "旅行手册",
                    fr: "Votre carnet de voyage", ja: "あなたの旅ハンドブック",
                    ru: "Ваш путеводитель поездки", es: "Tu manual de viaje",
                    ko: "나만의 여행 핸드북", de: "Dein Reisehandbuch"
                )
            case .nearby:
                language.pick(
                    en: "Food, sights & shops", zh: "餐饮、咖啡、景点与购物",
                    fr: "Tables, lieux et boutiques", ja: "グルメ・見どころ・買い物",
                    ru: "Еда, места и магазины", es: "Comida, lugares y tiendas",
                    ko: "맛집·명소·쇼핑", de: "Essen, Orte & Läden"
                )
            }
        }

        func identifier(visible: Set<LioTool>) -> String {
            switch self {
            case .shop: "lio.tools.shop"
            default: tool(visible: visible).identifier
            }
        }

        /// Resolves the target tool for this slot. Transport falls back to Metro when full Transport isn't enabled.
        func tool(visible: Set<LioTool>) -> LioTool {
            switch self {
            case .translate: .translation
            case .shop: .scan
            case .ride: .taxi
            case .transport: visible.contains(.transport) ? .transport : .metro
            case .roadbook: .roadbook
            case .nearby: .nearby
            }
        }

        func route(visible: Set<LioTool>) -> LioRoute? {
            switch self {
            case .shop:
                LioRoute(tool: .scan, parameters: ["mode": "shop"])
            default:
                LioRoute(tool: tool(visible: visible))
            }
        }
    }

    enum PicksSlot: String, CaseIterable, Identifiable, Sendable {
        case hotels, food, sights, all

        var id: String { rawValue }

        static let primaryCards: [PicksSlot] = [.hotels, .food, .sights]

        var category: String {
            switch self {
            case .hotels: "hotels"
            case .food: "food"
            case .sights: "sights"
            case .all: "for-you"
            }
        }

        var symbol: String {
            switch self {
            case .hotels: "bed.double"
            case .food: "fork.knife"
            case .sights: "sparkles"
            case .all: "chevron.right"
            }
        }

        var identifier: String { "lio.tools.picks.\(rawValue)" }

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .hotels:
                language.pick(en: "Hotels", zh: "酒店", fr: "Hôtels", ja: "ホテル", ru: "Отели", es: "Hoteles", ko: "호텔", de: "Hotels")
            case .food:
                language.pick(en: "Food", zh: "美食", fr: "Tables", ja: "グルメ", ru: "Еда", es: "Comida", ko: "맛집", de: "Essen")
            case .sights:
                language.pick(en: "Sights", zh: "景点", fr: "Lieux", ja: "観光", ru: "Места", es: "Lugares", ko: "명소", de: "Orte")
            case .all:
                language.pick(en: "See all", zh: "查看全部", fr: "Tout voir", ja: "すべて見る", ru: "Все", es: "Ver todo", ko: "전체 보기", de: "Alle")
            }
        }

        var route: LioRoute? {
            LioRoute(tool: .picks, parameters: ["category": category])
        }
    }

    enum SectionID: String, CaseIterable, Identifiable, Sendable {
        case money, transit, dining, talk, help

        var id: String { rawValue }

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .money:
                language.pick(
                    en: "Money & Payments", zh: "支付与换汇", fr: "Paiements et change", ja: "決済・両替",
                    ru: "Оплата и валюта", es: "Pagos y divisas", ko: "결제 및 환전", de: "Geld & Bezahlen"
                )
            case .transit:
                language.pick(
                    en: "Getting around", zh: "出行", fr: "Se déplacer", ja: "移動",
                    ru: "Передвижение", es: "Moverse", ko: "이동", de: "Unterwegs"
                )
            case .dining:
                language.pick(
                    en: "Dining & experiences", zh: "餐饮与体验", fr: "Repas et visites", ja: "食事と体験",
                    ru: "Еда и впечатления", es: "Comida y visitas", ko: "식사 및 체험", de: "Essen & Erlebnisse"
                )
            case .talk:
                language.pick(
                    en: "Communication", zh: "沟通与出示", fr: "Communication", ja: "コミュニケーション",
                    ru: "Общение", es: "Comunicación", ko: "소통 및 카드", de: "Verständigung"
                )
            case .help:
                language.pick(
                    en: "Help & essentials", zh: "帮助与便利", fr: "Aide et essentiels", ja: "サポートと便利",
                    ru: "Помощь и важное", es: "Ayuda y básicos", ko: "도움 및 편의", de: "Hilfe & Wichtiges"
                )
            }
        }
    }

    struct Section: Identifiable, Equatable, Sendable {
        let id: SectionID
        let tools: [LioTool]
    }

    static func picksTitle(_ language: LioLanguage) -> String {
        language.pick(
            en: "Lio’s Picks", zh: "Lio 精选", fr: "Sélection de Lio", ja: "Lio のおすすめ",
            ru: "Выбор Lio", es: "Selección de Lio", ko: "Lio 추천", de: "Lios Empfehlungen"
        )
    }

    /// Flat 4-column compact secondary tools shown below Lio's Picks:
    /// - Omits `.metro` (already merged into `Transport`).
    /// - Omits standalone `.returnHotel` and `.hotels`.
    static func compactTools(visible: [LioTool]) -> [LioTool] {
        let available = Set(visible)
        let candidates: [LioTool] = [
            .payment, .currency,
            .menuOrder, .attractionBooking,
            .showCards, .faceToFace,
            .reminders, .convenience, .localSupport,
        ]
        let tools = candidates.filter(available.contains)
        if !available.contains(.payment), !available.contains(.currency), available.contains(.money) {
            return [.money] + tools
        }
        return tools
    }

    static func compactTitle(_ tool: LioTool, language: LioLanguage) -> String {
        switch tool {
        case .payment:
            language.pick(en: "Pay", zh: "支付", fr: "Payer", ja: "決済", ru: "Оплата", es: "Pagar", ko: "결제", de: "Zahlen")
        case .currency:
            language.pick(en: "FX", zh: "汇率", fr: "Devises", ja: "為替", ru: "Курс", es: "Divisas", ko: "환율", de: "Kurse")
        case .money:
            language.pick(en: "Money", zh: "支付换汇", fr: "Argent", ja: "お金", ru: "Деньги", es: "Dinero", ko: "결제·환전", de: "Geld")
        case .menuOrder:
            language.pick(en: "Menu", zh: "点餐", fr: "Menu", ja: "注文", ru: "Меню", es: "Menú", ko: "메뉴", de: "Menü")
        case .attractionBooking:
            language.pick(en: "Tickets", zh: "预约", fr: "Billets", ja: "予約", ru: "Билеты", es: "Entradas", ko: "예약", de: "Tickets")
        case .showCards:
            language.pick(en: "Cards", zh: "出示卡", fr: "Cartes", ja: "提示カード", ru: "Карточки", es: "Tarjetas", ko: "카드", de: "Karten")
        case .faceToFace:
            language.pick(en: "Face-to-Face", zh: "面对面", fr: "Face à face", ja: "対面翻訳", ru: "Диалог", es: "Cara a cara", ko: "대면 번역", de: "Gegenüber")
        case .reminders:
            language.pick(en: "Reminders", zh: "提醒", fr: "Rappels", ja: "リマインダー", ru: "Напоминания", es: "Avisos", ko: "알림", de: "Termine")
        case .convenience:
            language.pick(en: "Essentials", zh: "便利", fr: "Pratique", ja: "便利", ru: "Важное", es: "Básicos", ko: "편의", de: "Nützlich")
        case .localSupport:
            language.pick(en: "SOS", zh: "求助", fr: "SOS", ja: "緊急", ru: "SOS", es: "SOS", ko: "긴급", de: "Notfall")
        default:
            tool.name(language)
        }
    }

    static func compactSymbol(_ tool: LioTool) -> String {
        switch tool {
        case .payment: "wallet.pass"
        case .currency: "yensign.circle"
        case .money: "yensign.circle"
        case .menuOrder: "fork.knife"
        case .attractionBooking: "ticket"
        case .showCards: "person.text.rectangle"
        case .faceToFace: "person.2.wave.2"
        case .reminders: "bell.badge"
        case .convenience: "cross.case"
        case .localSupport: "lifepreserver"
        default: tool.symbol
        }
    }

    /// Categorised sections retained for compatibility; omits `.metro` (merged into `Transport`),
    /// standalone `.returnHotel`, and standalone `.hotels`.
    static func sections(visible: [LioTool]) -> [Section] {
        let available = Set(visible)
        let moneyCandidates: [LioTool] = [.payment, .currency]
        let moneyTools = moneyCandidates.filter(available.contains)
        let transitTools = [LioTool.reminders].filter(available.contains)
        let diningTools = [LioTool.menuOrder, .attractionBooking].filter(available.contains)
        let talkTools = [LioTool.showCards, .faceToFace].filter(available.contains)
        let helpTools = [LioTool.convenience, .localSupport].filter(available.contains)

        let raw: [(SectionID, [LioTool])] = [
            (.money, moneyTools.isEmpty && available.contains(.money) ? [.money] : moneyTools),
            (.transit, transitTools),
            (.dining, diningTools),
            (.talk, talkTools),
            (.help, helpTools)
        ]
        return raw.compactMap { id, tools in
            tools.isEmpty ? nil : Section(id: id, tools: tools)
        }
    }
}

/// First-use lightweight 3-entry welcome cards inside an empty Lio chat (`01` §二).
/// Never auto-sends or writes permanent history; tapping prefills a starter draft or skips immediately.
enum LioWelcomeEntry: String, CaseIterable, Identifiable, Sendable {
    case planTrip, alreadyInChina, needHelpNow

    var id: String { rawValue }

    var symbol: String {
        switch self {
        case .planTrip: "map"
        case .alreadyInChina: "mappin.circle"
        case .needHelpNow: "lifepreserver"
        }
    }

    var identifier: String {
        switch self {
        case .planTrip: "lio.welcome.plan"
        case .alreadyInChina: "lio.welcome.in-china"
        case .needHelpNow: "lio.welcome.help"
        }
    }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .planTrip:
            language.pick(
                en: "Plan a trip", zh: "规划旅行", fr: "Planifier un voyage", ja: "旅を計画する",
                ru: "Спланировать поездку", es: "Planificar un viaje", ko: "여행 계획하기", de: "Reise planen"
            )
        case .alreadyInChina:
            language.pick(
                en: "Already in China", zh: "已经在中国", fr: "Déjà en Chine", ja: "すでに中国に滞在中",
                ru: "Уже в Китае", es: "Ya estoy en China", ko: "이미 중국에 있어요", de: "Schon in China"
            )
        case .needHelpNow:
            language.pick(
                en: "Need help now", zh: "现在需要帮助", fr: "Besoin d’aide maintenant", ja: "今すぐ助けが必要",
                ru: "Нужна помощь сейчас", es: "Necesito ayuda ahora", ko: "지금 도움이 필요해요", de: "Jetzt Hilfe holen"
            )
        }
    }

    func subtitle(_ language: LioLanguage) -> String {
        switch self {
        case .planTrip:
            language.pick(
                en: "Cities, days & a flexible draft", zh: "城市、天数与可调整草案",
                fr: "Villes, jours et ébauche souple", ja: "都市・日数と柔軟な下書き",
                ru: "Города, дни и гибкий черновик", es: "Ciudades, días y borrador flexible",
                ko: "도시·일수와 유연한 초안", de: "Städte, Tage & flexibler Entwurf"
            )
        case .alreadyInChina:
            language.pick(
                en: "Getting around, food & daily tools", zh: "出行、餐饮与当下工具",
                fr: "Déplacements, repas et outils", ja: "移動・食事と現地ツール",
                ru: "Транспорт, еда и инструменты", es: "Transporte, comida y herramientas",
                ko: "이동·식사와 현지 도구", de: "Unterwegs, Essen & Alltagstools"
            )
        case .needHelpNow:
            language.pick(
                en: "Step-by-step troubleshooting first", zh: "先解决眼前阻碍",
                fr: "Dépannage étape par étape", ja: "目の前の困りごとを順番に解決",
                ru: "Пошаговое решение прямо сейчас", es: "Solución paso a paso primero",
                ko: "당장 급한 문제부터 단계별 해결", de: "Erst Schritt-für-Schritt-Hilfe"
            )
        }
    }

    func starterDraft(_ language: LioLanguage) -> String {
        switch self {
        case .planTrip:
            language.pick(
                en: "I want to plan a trip to China: ",
                zh: "我想规划一趟中国旅行：",
                fr: "Je souhaite planifier un voyage en Chine : ",
                ja: "中国旅行を計画したいです：",
                ru: "Хочу спланировать поездку в Китай: ",
                es: "Quiero planificar un viaje a China: ",
                ko: "중국 여행을 계획하고 싶어요: ",
                de: "Ich möchte eine Reise nach China planen: "
            )
        case .alreadyInChina:
            language.pick(
                en: "I’m already in China. Right now I need help with: ",
                zh: "我已经在国内了，现在想请你帮我处理：",
                fr: "Je suis déjà en Chine. En ce moment, j’ai besoin d’aide pour : ",
                ja: "すでに中国にいます。今助けてほしいこと：",
                ru: "Я уже в Китае. Сейчас мне нужна помощь с: ",
                es: "Ya estoy en China. Ahora mismo necesito ayuda con: ",
                ko: "이미 중국에 있어요. 지금 도움이 필요한 일은: ",
                de: "Ich bin bereits in China. Gerade brauche ich Hilfe bei: "
            )
        case .needHelpNow:
            language.pick(
                en: "I need help right now: ",
                zh: "我现在遇到一个问题需要帮助：",
                fr: "J’ai besoin d’aide maintenant : ",
                ja: "今すぐ助けてほしいことがあります：",
                ru: "Мне срочно нужна помощь: ",
                es: "Necesito ayuda ahora mismo: ",
                ko: "지금 바로 도움이 필요해요: ",
                de: "Ich brauche jetzt sofort Hilfe bei: "
            )
        }
    }

    static func heading(_ language: LioLanguage) -> String {
        language.pick(
            en: "Where should we start?", zh: "想从哪里开始？", fr: "Par où commencer ?", ja: "どこから始めましょうか？",
            ru: "С чего начнём?", es: "¿Por dónde empezamos?", ko: "어디서부터 시작할까요?", de: "Womit sollen wir starten?"
        )
    }

    static func skipTitle(_ language: LioLanguage) -> String {
        language.pick(en: "Skip", zh: "跳过", fr: "Passer", ja: "スキップ", ru: "Пропустить", es: "Omitir", ko: "건너뛰기", de: "Überspringen")
    }

    static func shouldShow(hasRestoredHistory: Bool, hasTrip: Bool, dismissed: Bool) -> Bool {
        !hasRestoredHistory && !hasTrip && !dismissed
    }
}
