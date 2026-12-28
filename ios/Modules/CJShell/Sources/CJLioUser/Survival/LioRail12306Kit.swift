import Foundation

/// Platform floor boarding colors painted on China High-Speed Rail platforms to align coach doors.
public enum LioRailPlatformMarkerColor: String, CaseIterable, Identifiable, Equatable, Hashable, Sendable {
    case green
    case blue
    case yellow
    case purple
    case orange

    public var id: String { rawValue }

    func title(_ l: LioLanguage) -> String {
        switch self {
        case .green:
            l.pick(en: "Green marker (绿色地标)", zh: "绿色地标", fr: "Repère vert (绿色)", ja: "緑の乗車位置（绿色）", ru: "Зелёная разметка (绿色)", es: "Marca verde (绿色)", ko: "초록색 표지 (绿色)", de: "Grüne Markierung (绿色)")
        case .blue:
            l.pick(en: "Blue marker (蓝色地标)", zh: "蓝色地标", fr: "Repère bleu (蓝色)", ja: "青の乗車位置（蓝色）", ru: "Синяя разметка (蓝色)", es: "Marca azul (蓝色)", ko: "파란색 표지 (蓝色)", de: "Blaue Markierung (蓝色)")
        case .yellow:
            l.pick(en: "Yellow marker (黄色地标)", zh: "黄色地标", fr: "Repère jaune (黄色)", ja: "黄の乗車位置（黄色）", ru: "Жёлтая разметка (黄色)", es: "Marca amarilla (黄色)", ko: "노란색 표지 (黄色)", de: "Gelbe Markierung (黄色)")
        case .purple:
            l.pick(en: "Purple marker (紫色地标)", zh: "紫色地标", fr: "Repère violet (紫色)", ja: "紫の乗車位置（紫色）", ru: "Фиолетовая разметка (紫色)", es: "Marca morada (紫色)", ko: "보라색 표지 (紫色)", de: "Violette Markierung (紫色)")
        case .orange:
            l.pick(en: "Orange marker (橙色地标)", zh: "橙色地标", fr: "Repère orange (橙色)", ja: "橙の乗車位置（橙色）", ru: "Оранжевая разметка (橙色)", es: "Marca naranja (橙色)", ko: "주황색 표지 (橙色)", de: "Orange Markierung (橙色)")
        }
    }

    func guidance(_ l: LioLanguage) -> String {
        switch self {
        case .green:
            l.pick(
                en: "Commonly used for standard 8-car Fuxing / Hexie trains. Match your car number to the GREEN floor block.",
                zh: "常用于标准 8 编组复兴号/和谐号。看站台上方大屏显示「绿色」时，站在绿色车厢号地标排队。",
                fr: "Souvent utilisé pour les rames de 8 voitures. Placez-vous sur le repère VERT correspondant à votre voiture.",
                ja: "標準8両編成でよく使われます。ホーム電光掲示板が緑の表示なら緑の号車位置で待機します。",
                ru: "Обычно для 8-вагонных составов. Если табло показывает зелёный цвет, вставайте на зелёную цифру вагона.",
                es: "Frecuente en trenes de 8 coches. Si la pantalla indica verde, espera en tu número de coche VERDE.",
                ko: "표준 8량 편성에 자주 쓰입니다. 전광판 안내가 초록색이면 바닥의 초록색 호차 번호에 줄을 서세요.",
                de: "Üblich für 8-Wagen-Fuxing-/Hexie-Züge. Zeigt die Anzeigetafel Grün, stelle dich an deiner GRÜNEN Wagennummer auf."
            )
        case .blue:
            l.pick(
                en: "Commonly used for 16-car long or coupled trains. Stand at the BLUE number matching your coach.",
                zh: "常用于 16 编组长编组或重联列车。大屏提示「蓝色」时，按地面蓝色车厢号排队。",
                fr: "Fréquent sur les trains longs de 16 voitures. Attendez au numéro BLEU de votre voiture.",
                ja: "16両編成や連結列車でよく使われます。青色表示のときは青い号車番号に並びます。",
                ru: "Часто для длинных 16-вагонных поездов. Ориентируйтесь на синие цифры вагона на полу.",
                es: "Común en trenes largos de 16 coches. Espera en el número AZUL de tu coche.",
                ko: "16량 장편성·중련 열차에 자주 쓰입니다. 파란색 안내 시 바닥의 파란 호차 번호에 서세요.",
                de: "Üblich für lange 16-Wagen- oder gekoppelte Züge. Warte an der BLAUEN Nummer deines Wagens."
            )
        case .yellow:
            l.pick(
                en: "Used for alternate trainset door layouts (e.g. CR400BF / CRH variants). Follow the YELLOW coach digits.",
                zh: "用于不同车型车门间距（如部分 CR400BF/CRH 车型）。大屏显示「黄色」时看地面黄色地标。",
                fr: "Utilisé pour d'autres espacements de portes. Suivez les numéros JAUNES au sol.",
                ja: "ドア間隔が異なる車両向けです。黄色表示のときは黄色の号車番号で待機します。",
                ru: "Для составов с другим шагом дверей. Вставайте на жёлтые номера вагонов.",
                es: "Para trenes con otra separación de puertas. Sigue los números AMARILLOS en el andén.",
                ko: "출입문 간격이 다른 편성에 사용됩니다. 노란색 안내 시 바닥의 노란 호차 번호에 서세요.",
                de: "Für Züge mit abweichendem Türabstand (z. B. CR400BF / CRH). Folge den GELBEN Wagennummern auf dem Boden."
            )
        case .purple:
            l.pick(
                en: "Used at major hubs with 4+ distinct train lengths. Always trust the overhead LED screen color first.",
                zh: "大型枢纽站多车型混跑时启用。始终以站台上方电子屏实时播报的颜色为准。",
                fr: "Utilisé dans les grandes gares. Fiez-vous toujours d'abord à la couleur affichée sur l'écran suspendu.",
                ja: "主要ターミナル駅で複数編成が発着する際に使用。常にホーム上の電光掲示板の色を優先してください。",
                ru: "На крупных вокзалах с разными составами. Всегда сверяйтесь с цветом на верхнем электронном табло.",
                es: "Usado en grandes estaciones. Confía siempre primero en el color de la pantalla superior.",
                ko: "대형 환승역에서 여러 편성이 정차할 때 사용됩니다. 항상 상단 전광판 색상을 우선 확인하세요.",
                de: "An großen Knotenbahnhöfen mit vielen Zuglängen. Orientiere dich immer zuerst an der Farbe auf der Überkopf-Anzeige."
            )
        case .orange:
            l.pick(
                en: "Used for specialized intercity / 17-car Fuxing sets. Check the LED sign above before walking down the platform.",
                zh: "常用于部分 17 编组复兴号或城际动车组。下站台前先抬头核对屏幕颜色，避免跑错车头车尾。",
                fr: "Pour certaines rames 17 voitures ou intercités. Vérifiez le panneau lumineux avant d'avancer.",
                ja: "17両編成や都市間列車などで使われます。移動前に頭上の表示色を確認してください。",
                ru: "Для 17-вагонных и пригородных составов. Проверьте цвет на табло перед выходом к вагону.",
                es: "Para trenes de 17 coches o interurbanos. Revisa la pantalla superior antes de caminar por el andén.",
                ko: "17량 편성이나 도시간 열차에 사용됩니다. 이동 전 상단 전광판 색상을 꼭 확인하세요.",
                de: "Für 17-Wagen-Fuxing- oder Intercity-Züge. Prüfe zuerst die Farbe auf der LED-Anzeige, bevor du den Bahnsteig entlanggehst."
            )
        }
    }
}

/// 4 core foreign-passport troubleshooting cards for China Railway 12306.
public enum LioRail12306TroubleshootingTopic: String, CaseIterable, Identifiable, Sendable {
    case officialZeroFeeVsPartner
    case passportVerificationTrick
    case houbuWaitlist
    case manualChannelGate

    public var id: String { rawValue }

    var symbol: String {
        switch self {
        case .officialZeroFeeVsPartner: "ticket"
        case .passportVerificationTrick: "person.text.rectangle"
        case .houbuWaitlist: "clock.arrow.circlepath"
        case .manualChannelGate: "door.left.hand.open"
        }
    }

    func title(_ l: LioLanguage) -> String {
        switch self {
        case .officialZeroFeeVsPartner:
            l.pick(
                en: "Official Railway 12306 (0% fee) vs Trip.com",
                zh: "官方 12306（0 手续费）与第三方平台透明对比",
                fr: "12306 officiel (0 % frais) vs Trip.com",
                ja: "公式 12306（手数料0%）と Trip.com の違い",
                ru: "Официальный 12306 (0% комиссии) vs Trip.com",
                es: "12306 oficial (0 % comisión) frente a Trip.com",
                ko: "공식 12306(수수료 0%) vs Trip.com 비교",
                de: "Offizielles 12306 (0 % Gebühr) vs. Trip.com"
            )
        case .passportVerificationTrick:
            l.pick(
                en: "Foreign passport online verification & 1-min station fallback",
                zh: "外籍护照线上核验排雷与窗口 1 分钟兜底",
                fr: "Vérification de passeport étranger & guichet 1 min",
                ja: "外国パスポート認証のコツ＆駅窓口1分認証",
                ru: "Верификация иностранного паспорта онлайн и в кассе за 1 мин",
                es: "Verificación de pasaporte extranjero y ventanilla en 1 min",
                ko: "외국 여권 온라인 인증 팁 및 역 창구 1분 인증",
                de: "Online-Passprüfung & 1-Min.-Schalterlösung am Bahnhof"
            )
        case .houbuWaitlist:
            l.pick(
                en: "Sold out? Use official Houbu (候补) waitlist queue",
                zh: "车票售罄？优先使用 12306 官方「候补购票」",
                fr: "Complet ? Utilisez la liste d'attente officielle Houbu (候补)",
                ja: "満席時は公式「候補（Houbu）」キャンセル待ちを活用",
                ru: "Нет билетов? Используйте официальный лист ожидания Houbu (候补)",
                es: "¿Agotado? Usa la lista de espera oficial Houbu (候补)",
                ko: "매진 시 공식 '허우부(候补)' 대기 예약 활용",
                de: "Ausverkauft? Offizielle Houbu-(候补-)Warteliste nutzen"
            )
        case .manualChannelGate:
            l.pick(
                en: "No paper ticket needed — e-Gate vs rightmost Manual Channel",
                zh: "无需取纸质票 · 刷护照进站与最右侧「人工通道」",
                fr: "Sans billet papier — Portique passeport ou voie manuelle à droite",
                ja: "紙切符不要 · パスポート自動改札と右端の有人通路（人工通道）",
                ru: "Бумажный билет не нужен — сканер паспорта или правый ручной проход",
                es: "Sin billete en papel — Escáner o carril manual a la derecha",
                ko: "종이 티켓 불필요 · 여권 자동 개찰구 및 맨 오른쪽 유인 통로",
                de: "Kein Papierticket nötig — E-Gate oder manueller Durchgang ganz rechts"
            )
        }
    }

    func detail(_ l: LioLanguage) -> String {
        switch self {
        case .officialZeroFeeVsPartner:
            l.pick(
                en: "Railway 12306 English app charges 0% booking fee and accepts foreign Visa/Mastercard & Alipay. Trip.com adds a small booking fee in exchange for easier English support & pre-booking.",
                zh: "铁路 12306 英文版 0 手续费且支持 Visa/Mastercard 及支付宝；Trip.com 界面和客服友好但会收少量代订费，可按需选择。",
                fr: "L'app 12306 (anglais) est sans frais (0 %) et accepte Visa/Mastercard et Alipay. Trip.com facture de petits frais mais simplifie le support.",
                ja: "公式12306アプリは手数料0%でVisa/Mastercard・Alipay対応。Trip.comは少額手数料と引き換えに英語サポートと事前予約が便利です。",
                ru: "Официальное приложение 12306 берет 0% комиссии и принимает Visa/Mastercard и Alipay. Trip.com берет небольшую комиссию за удобство.",
                es: "La app oficial 12306 cobra 0 % y acepta Visa/Mastercard y Alipay. Trip.com añade una pequeña comisión por soporte simplificado.",
                ko: "공식 12306 앱은 수수료 0%이며 Visa/Mastercard·알리페이 결제가 가능합니다. Trip.com은 소액 수수료 대신 예약 편의성을 제공합니다.",
                de: "Die offizielle 12306-App (Englisch) berechnet 0 % Gebühr und akzeptiert Visa/Mastercard sowie Alipay. Trip.com erhebt eine geringe Gebühr für einfacheren Support und Vorbestellung."
            )
        case .passportVerificationTrick:
            l.pick(
                en: "Enter SURNAME + GIVEN NAME in ALL CAPS with no accents matching your passport MRZ. If online upload stalls, briefly switch 12306 to Chinese UI to trigger OCR, or bring your physical passport to any station ticket window (takes ~1 minute, free).",
                zh: "姓名须严格按护照机读码（MRZ）全大写填写（不含重音符号）。若英文界面上传核验失败，可临时切中文界面扫描，或携带实体护照到任意火车站人工窗口免费核验（约 1 分钟）。",
                fr: "Saisissez NOM et PRÉNOM en MAJUSCULES sans accents (comme la zone MRZ). En cas d'échec, passez 12306 en chinois pour le scan ou faites valider gratuitement au guichet (1 min).",
                ja: "氏名はパスポートMRZ通りに大文字で入力。認証に失敗する場合は一時的に中国語UIでスキャンするか、駅の窓口で無料認証（約1分）できます。",
                ru: "Вводите фамилию и имя ЗАГЛАВНЫМИ как в MRZ. При сбое временно переключите 12306 на китайский интерфейс или подтвердите паспорт бесплатно в кассе за 1 минуту.",
                es: "Escribe APELLIDOS y NOMBRE en MAYÚSCULAS sin tildes (igual que en MRZ). Si falla, cambia a chino brevemente o verifica gratis en ventanilla (1 min).",
                ko: "여권 MRZ와 동일하게 영문 대문자로 입력하세요. 인증 실패 시 중국어 UI로 잠시 바꿔 스캔하거나 역 창구에서 무료로 1분 만에 인증할 수 있습니다.",
                de: "Gib NACHNAME und VORNAME in GROSSBUCHSTABEN ohne Umlaute/Akzente wie in der MRZ-Zeile ein. Stockt der Upload, wechsle kurz auf Chinesisch oder lasse den Pass kostenlos am Bahnhofsschalter prüfen (~1 Min.)."
            )
        case .houbuWaitlist:
            l.pick(
                en: "Tickets open 15 days ahead. If sold out, join the official 12306 Houbu waitlist (auto-fills canceled seats at face value; full refund if unfilled).",
                zh: "高铁票提前 15 天开售。售罄时优先在 12306 提交「候补」订单，系统按序平价自动兑现退票，未兑现全额自动退回。",
                fr: "Vente ouverte 15 j avant. En cas de train complet, utilisez la file Houbu sur 12306 (remboursement intégral automatique si non attribué).",
                ja: "切符は15日前発売。満席時は12306公式の「候補」を申し込むとキャンセル分が定価で自動発券されます（不成立時は全額返金）。",
                ru: "Билеты открываются за 15 дней. При распродаже подайте заявку в лист ожидания Houbu в 12306 (автовозврат, если мест не будет).",
                es: "Los billetes salen 15 días antes. Si están agotados, usa la lista Houbu de 12306 (reembolso automático total si no se asigna).",
                ko: "열차표는 15일 전 오픈됩니다. 매진 시 12306 공식 허우부(候补) 대기를 신청하면 취소표가 정가로 자동 배정되며 미배정 시 전액 환불됩니다.",
                de: "Tickets starten 15 Tage im Voraus. Bei Ausverkauf nutze die offizielle Houbu-Warteliste in 12306 (automatische Zuteilung stornierter Plätze zum Normalpreis; volle Erstattung bei Nichterfolg)."
            )
        case .manualChannelGate:
            l.pick(
                en: "China HSR uses e-tickets tied to your physical passport. Place your passport photo page flat on the e-gate scanner — if it doesn't open in 2 seconds, walk straight to the rightmost Manual Channel (人工通道). Gates open ~15 min and close strictly 5 min before departure.",
                zh: "中国高铁全面实行电子客票，直接刷实体护照进站。若自动闸机 2 秒未识别，请直接走最右侧「人工通道」（无需排大队）。一般开车前 15 分钟开始检票，开车前 5 分钟停止检票。",
                fr: "Billet électronique lié au passeport physique. Si le portique ne lit pas en 2 s, passez directement par la voie manuelle tout à droite (人工通道). Fermeture stricte 5 min avant le départ.",
                ja: "中国高速鉄道はパスポート紐付けの電子乗車券です。自動改札で反応しない場合は迷わず右端の有人通路（人工通道）へ。発車15分前開場・5分前締切です。",
                ru: "Электронный билет привязан к паспорту. Если турникет не считывает за 2 с, идите сразу в крайний правый ручной проход (人工通道). Посадка закрывается ровно за 5 мин до отправления.",
                es: "Billete electrónico vinculado al pasaporte físico. Si el torno no lee en 2 s, ve al carril manual más a la derecha (人工通道). El embarque cierra 5 min antes.",
                ko: "실물 여권에 연동된 전자 티켓입니다. 자동 개찰구가 2초 내 인식하지 않으면 맨 오른쪽 유인 통로(人工通道)로 바로 가세요. 출발 15분 전 개표, 5분 전 마감입니다.",
                de: "Chinesische Hochgeschwindigkeitszüge nutzen E-Tickets am physischen Reisepass. Öffnet das E-Gate nicht in 2 Sek., gehe direkt zum manuellen Durchgang ganz rechts (人工通道). Einstieg ab ~15 Min., strikter Schluss 5 Min. vor Abfahrt."
            )
        }
    }
}

/// In-carriage Chinese ShowCards tailored to China High-Speed Rail travel.
public enum LioRailShowCardKind: String, CaseIterable, Identifiable, Sendable {
    case findSeat
    case manualGateHelp
    case oversizedLuggage

    public var id: String { rawValue }

    func buttonLabel(_ l: LioLanguage) -> String {
        switch self {
        case .findSeat:
            l.pick(en: "Find my coach / seat", zh: "问车厢与座位", fr: "Trouver ma voiture / place", ja: "号車・座席を尋ねる", ru: "Найти вагон и место", es: "Buscar mi coche / asiento", ko: "호차·좌석 물어보기", de: "Wagen & Sitzplatz finden")
        case .manualGateHelp:
            l.pick(en: "Foreign passport manual gate", zh: "护照走人工通道", fr: "Passage manuel passeport", ja: "パスポート有人改札", ru: "Ручной проход по паспорту", es: "Carril manual con pasaporte", ko: "여권 유인 통로 안내", de: "Manueller Pass-Durchgang")
        case .oversizedLuggage:
            l.pick(en: "Large luggage rack help", zh: "大件行李摆放求助", fr: "Aide grand bagage", ja: "大型荷物の置き場", ru: "Место для большого багажа", es: "Ayuda con equipaje grande", ko: "대형 수하물 보관 문의", de: "Hilfe für großes Gepäck")
        }
    }

    func showCard(_ l: LioLanguage, trainCode: String? = nil, coachSeat: String? = nil) -> LioShowCardContent {
        switch self {
        case .findSeat:
            let detail = [trainCode, coachSeat].compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: " · ")
            let gloss = l.pick(
                en: "Excuse me, could you help me find my coach and seat?",
                zh: "您好，请问我的车厢和座位在哪个方向？谢谢！",
                fr: "Excusez-moi, pouvez-vous m'aider à trouver ma voiture et ma place ?",
                ja: "すみません、私の号車と座席はどちらの方向ですか？",
                ru: "Извините, подскажите, пожалуйста, где мой вагон и место?",
                es: "Disculpe, ¿puede ayudarme a encontrar mi coche y asiento?",
                ko: "실례합니다, 제 호차와 좌석이 어느 방향인가요?",
                de: "Entschuldigung, können Sie mir helfen, meinen Wagen und Sitzplatz zu finden?"
            )
            return LioShowCardContent(
                leadZH: "乘务员您好：",
                mainZH: "请问我的车厢和座位在哪个方向？",
                detailsZH: detail.isEmpty ? ["谢谢您的帮助！"] : ["车次与座位（无个人信息）：\(detail)", "谢谢您的帮助！"],
                english: ["Excuse me, could you help me find my coach and seat?"],
                presentation: .general,
                gloss: [gloss],
                glossLanguage: l
            )
        case .manualGateHelp:
            let gloss = l.pick(
                en: "Hello, I have a foreign passport e-ticket. Could I use the manual passport lane?",
                zh: "您好，我用外籍护照买了电子客票，请问可以走人工通道核验进站吗？",
                fr: "Bonjour, j'ai un billet électronique sur passeport étranger. Puis-je passer par la voie manuelle ?",
                ja: "すみません、外国パスポートの電子乗車券です。有人通路で入場できますか？",
                ru: "Здравствуйте, у меня электронный билет по иностранному паспорту. Можно пройти через ручной проход?",
                es: "Hola, tengo billete electrónico con pasaporte extranjero. ¿Puedo pasar por el carril manual?",
                ko: "안녕하세요, 외국 여권 전자 티켓입니다. 유인 통로로 입장할 수 있을까요?",
                de: "Hallo, ich habe ein E-Ticket auf meinem ausländischen Reisepass. Darf ich den manuellen Durchgang nutzen?"
            )
            return LioShowCardContent(
                leadZH: "工作人员您好：",
                mainZH: "我持外国护照已购电子客票，请帮我在人工通道核验进站。",
                detailsZH: [trainCode.map { "车次：\($0)" } ?? "已准备好实体护照，谢谢！"],
                english: ["I have an e-ticket on my foreign passport. Please check me through the manual lane."],
                presentation: .general,
                gloss: [gloss],
                glossLanguage: l
            )
        case .oversizedLuggage:
            let gloss = l.pick(
                en: "Excuse me, where is the large suitcase storage rack in this coach?",
                zh: "您好，请问这节车厢的大件行李架在哪里？谢谢！",
                fr: "Excusez-moi, où se trouve l'espace pour les grandes valises dans cette voiture ?",
                ja: "すみません、この車両の大型スーツケース置き場はどこですか？",
                ru: "Извините, где в этом вагоне полка для больших чемоданов?",
                es: "Disculpe, ¿dónde está el espacio para maletas grandes en este coche?",
                ko: "실례합니다, 이 객차의 대형 캐리어 보관 공간이 어디인가요?",
                de: "Entschuldigung, wo befindet sich in diesem Wagen die Ablage für große Koffer?"
            )
            return LioShowCardContent(
                leadZH: "乘务员您好：",
                mainZH: "请问这节车厢的大件行李可以放在哪里？",
                detailsZH: ["谢谢您的指引！"],
                english: ["Excuse me, where can I place my large suitcase in this coach?"],
                presentation: .general,
                gloss: [gloss],
                glossLanguage: l
            )
        }
    }
}

/// Strictly non-PII on-device boarding summary safe for Lock Screen & Dynamic Island projection.
/// Never carries passenger names, passport numbers, phone numbers, national IDs, or booking/order codes.
public struct LioRailSafeBoardingCard: Equatable, Hashable, Sendable {
    public static let gateOpensMinutesBefore = 15
    public static let gateClosesMinutesBefore = 5

    public let trainCode: String
    public let departureTimeHHmm: String?
    public let checkInGate: String?
    public let coachSeatLabel: String?
    public let platformColor: LioRailPlatformMarkerColor?
    public let scrubbedPIIWarningCount: Int

    /// Projects this redacted boarding card into a strictly zero-PII `LioJourneyLiveActivitySnapshot`.
    public func toLiveActivitySnapshot(
        language: LioLanguage,
        departureDate: Date? = nil,
        now: Date = .now
    ) throws -> LioJourneyLiveActivitySnapshot {
        var subtitleParts: [String] = []
        if let checkInGate {
            let gatePrefix = language.pick(en: "Gate", zh: "检票口", fr: "Porte", ja: "改札", ru: "Выход", es: "Puerta", ko: "개찰구", de: "Tor")
            subtitleParts.append("\(gatePrefix) \(checkInGate)")
        }
        if let coachSeatLabel {
            subtitleParts.append(coachSeatLabel)
        }
        if let platformColor {
            subtitleParts.append(platformColor.title(language))
        }
        let subtitle = subtitleParts.isEmpty ? nil : subtitleParts.joined(separator: " · ")

        let countdownText: String
        let targetEpoch: TimeInterval?
        if let departureDate {
            let closeDate = departureDate.addingTimeInterval(-Double(Self.gateClosesMinutesBefore * 60))
            targetEpoch = closeDate.timeIntervalSince1970
            let mins = max(0, Int(closeDate.timeIntervalSince(now) / 60))
            countdownText = language.pick(
                en: "Closes -\(mins)m",
                zh: "停检倒计时 \(mins)分",
                fr: "Ferme -\(mins)m",
                ja: "締切 -\(mins)分",
                ru: "Закр. -\(mins)м",
                es: "Cierra -\(mins)m",
                ko: "마감 -\(mins)분",
                de: "Schließt -\(mins)m"
            )
        } else if let dep = departureTimeHHmm {
            targetEpoch = nil
            countdownText = dep
        } else {
            targetEpoch = nil
            countdownText = "-5m"
        }

        let title = language.pick(
            en: "HSR \(trainCode) · Gate -5m",
            zh: "高铁 \(trainCode) · 开前5分停检",
            fr: "TGV \(trainCode) · Ferme -5m",
            ja: "高速鉄道 \(trainCode) · 5分前締切",
            ru: "Поезд \(trainCode) · Закр. -5м",
            es: "Tren \(trainCode) · Cierre -5m",
            ko: "고속열차 \(trainCode) · 5분 전 마감",
            de: "HSR \(trainCode) · Tor -5m"
        )

        return try LioJourneyLiveActivitySnapshot(
            kind: .transitCountdown,
            primaryTitle: title,
            secondarySubtitle: subtitle,
            transitCode: trainCode,
            progress: 0.5,
            countdownTargetEpoch: targetEpoch,
            countdownLabel: countdownText,
            language: language,
            deepLinkURL: LioLiveActivityDeepLink.transitCountdown,
            updatedAt: now
        )
    }
}

/// Pure on-device 12306 ticket parser that extracts ONLY operational fields (train, time, gate, coach/seat, color)
/// and discards all PII (names, passport numbers, national IDs, phones, booking/order/PNR codes).
public enum LioRailTicketRedactor {
    private static let trainCodeRegex = try! NSRegularExpression(
        pattern: #"(?<![A-Z0-9])([GDCTKZ][0-9]{1,4})(?![A-Z0-9])"#,
        options: [.caseInsensitive]
    )
    private static let timeRegex = try! NSRegularExpression(
        pattern: #"(?<![0-9])([01]?[0-9]|2[0-3]):([0-5][0-9])(?![0-9])"#,
        options: []
    )
    private static let gateRegex = try! NSRegularExpression(
        pattern: #"(?:检票口|检票|gate|platform\s*gate)\s*[:：#]?\s*([A-Z]?[0-9]{1,2}[A-Z]?)"#,
        options: [.caseInsensitive]
    )
    private static let coachSeatZHRegex = try! NSRegularExpression(
        pattern: #"([0-9]{1,2})\s*车\s*([0-9]{1,2}[A-DF])(?:号|座)?"#,
        options: [.caseInsensitive]
    )
    private static let coachSeatENRegex = try! NSRegularExpression(
        pattern: #"(?:car|coach)\s*([0-9]{1,2})\s*(?:,?\s*seat)?\s*([0-9]{1,2}[A-DF])"#,
        options: [.caseInsensitive]
    )

    public static func parseSanitized(from rawTicketText: String) -> LioRailSafeBoardingCard? {
        let trimmed = rawTicketText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }

        let piiMatches = LioLiveActivityPrivacyGuard.matchedCategories(in: trimmed)
        let fullRange = NSRange(trimmed.startIndex..<trimmed.endIndex, in: trimmed)

        // Extract validated train code strictly via `LioLiveActivityPrivacyGuard.validatedTransitCode`.
        guard let trainMatch = trainCodeRegex.firstMatch(in: trimmed, options: [], range: fullRange),
              let trainSwiftRange = Range(trainMatch.range(at: 1), in: trimmed),
              let trainCode = LioLiveActivityPrivacyGuard.validatedTransitCode(String(trimmed[trainSwiftRange])) else {
            return nil
        }

        // Departure time (HH:mm)
        var depTime: String? = nil
        if let timeMatch = timeRegex.firstMatch(in: trimmed, options: [], range: fullRange),
           let hRange = Range(timeMatch.range(at: 1), in: trimmed),
           let mRange = Range(timeMatch.range(at: 2), in: trimmed) {
            let hh = String(trimmed[hRange])
            let mm = String(trimmed[mRange])
            depTime = (hh.count == 1 ? "0\(hh)" : hh) + ":" + mm
        }

        // Check-in gate (strict allowlist [A-Z]?[0-9]{1,2}[A-Z]?)
        var gate: String? = nil
        if let gateMatch = gateRegex.firstMatch(in: trimmed, options: [], range: fullRange),
           let gRange = Range(gateMatch.range(at: 1), in: trimmed) {
            let candidate = String(trimmed[gRange]).uppercased()
            if !LioLiveActivityPrivacyGuard.containsForbiddenPII(candidate) {
                gate = candidate
            }
        }

        // Coach & seat only (e.g., "C05 04F") — never passenger name!
        var coachSeat: String? = nil
        if let m = coachSeatZHRegex.firstMatch(in: trimmed, options: [], range: fullRange)
            ?? coachSeatENRegex.firstMatch(in: trimmed, options: [], range: fullRange),
           let cRange = Range(m.range(at: 1), in: trimmed),
           let sRange = Range(m.range(at: 2), in: trimmed) {
            let cNum = Int(trimmed[cRange]) ?? 0
            let sCode = String(trimmed[sRange]).uppercased()
            if (1...17).contains(cNum) {
                let candidate = String(format: "%02d车 %@", cNum, sCode)
                if !LioLiveActivityPrivacyGuard.containsForbiddenPII(candidate)
                    && !LioWalletPIIGuard.containsForbiddenPII(in: candidate, forbidRoomNumber: true) {
                    coachSeat = candidate
                }
            }
        }

        // Platform floor color hint
        let lower = trimmed.lowercased()
        let color: LioRailPlatformMarkerColor?
        if lower.contains("绿") || lower.contains("green") || lower.contains("grün") { color = .green }
        else if lower.contains("蓝") || lower.contains("blue") || lower.contains("blau") { color = .blue }
        else if lower.contains("黄") || lower.contains("yellow") || lower.contains("gelb") { color = .yellow }
        else if lower.contains("紫") || lower.contains("purple") || lower.contains("violett") || lower.contains("lila") { color = .purple }
        else if lower.contains("橙") || lower.contains("orange") { color = .orange }
        else { color = nil }

        return LioRailSafeBoardingCard(
            trainCode: trainCode,
            departureTimeHHmm: depTime,
            checkInGate: gate,
            coachSeatLabel: coachSeat,
            platformColor: color,
            scrubbedPIIWarningCount: piiMatches.count
        )
    }
}

/// Complete 8-language copy for HSR 12306 Passport Smooth-Pass Kit.
enum LioRail12306Copy {
    static func title(_ l: LioLanguage) -> String {
        l.pick(
            en: "12306 Foreign Passport & Platform Kit",
            zh: "高铁 12306 护照丝滑通关套件",
            fr: "Kit TGV 12306 passeport & quai",
            ja: "高速鉄道 12306 パスポート乗車キット",
            ru: "Набор ж/д 12306: паспорт и платформа",
            es: "Kit tren 12306: pasaporte y andén",
            ko: "고속열차 12306 여권·승강장 통과 키트",
            de: "12306 Reisepass- & Bahnsteig-Kit"
        )
    }

    static func subtitle(_ l: LioLanguage) -> String {
        l.pick(
            en: "Passport gate tips, 5-color platform floor markers & zero-PII Dynamic Island card.",
            zh: "外籍护照核验排雷、站台 5 色车厢地标指南与零 PII 灵动岛脱敏预览。",
            fr: "Conseils passeport, 5 couleurs de quai et carte Dynamic Island sans PII.",
            ja: "パスポート認証対策・ホーム5色乗車位置・個人情報除去ライブアクティビティ。",
            ru: "Советы по паспорту, 5 цветов разметки платформы и карточка без PII.",
            es: "Guía de pasaporte, 5 colores de andén y tarjeta Dynamic Island sin PII.",
            ko: "여권 인증 팁, 승강장 5색 표지 가이드 및 개인정보 제외 다이나믹 아일랜드 모델.",
            de: "Pass-Durchgangstipps, 5-Farben-Bahnsteigmarkierungen & Dynamic-Island-Karte ohne PII."
        )
    }

    static func fiveColorHeading(_ l: LioLanguage) -> String {
        l.pick(
            en: "5-Color Platform Floor Marker Guide",
            zh: "站台 5 色车厢地标速查",
            fr: "Guide des 5 couleurs de marquage sur le quai",
            ja: "ホーム5色 乗車位置ガイド",
            ru: "5 цветов разметки вагонов на платформе",
            es: "Guía de los 5 colores de marcas del andén",
            ko: "승강장 5색 바닥 호차 표지 가이드",
            de: "5-Farben-Bahnsteigmarkierungen"
        )
    }

    static func dynamicIslandCardHeading(_ l: LioLanguage) -> String {
        l.pick(
            en: "On-Device Ticket Scrubber (Zero-PII Dynamic Island Model)",
            zh: "车票端侧脱敏解析器（灵动岛安全展示模型）",
            fr: "Extracteur de billet local (sans PII pour Dynamic Island)",
            ja: "端末内チケット匿名化（Dynamic Island安全表示モデル）",
            ru: "Локальная очистка билета (без PII для Dynamic Island)",
            es: "Depurador local de billete (sin PII para Dynamic Island)",
            ko: "기기 내 티켓 비식별화 (다이나믹 아일랜드 안전 모델)",
            de: "Lokaler Ticket-Filter (Dynamic Island ohne PII)"
        )
    }

    static func privacyBadge(_ l: LioLanguage) -> String {
        l.pick(
            en: "Zero PII guaranteed: passport number, name, phone & booking order ID are stripped on-device and never shown on Lock Screen.",
            zh: "端侧脱敏保障：自动剔除护照号、姓名、手机号与订单号，绝不外泄到锁屏或灵动岛。",
            fr: "Zéro PII garanti : passeport, nom, téléphone et numéro de commande sont supprimés localement.",
            ja: "個人情報ゼロ保証：パスポート番号・氏名・電話番号・予約番号は端末内で完全除去されます。",
            ru: "Гарантия без PII: паспорт, имя, телефон и номер заказа удаляются на устройстве.",
            es: "Cero PII garantizado: pasaporte, nombre, teléfono y código de reserva se eliminan localmente.",
            ko: "개인정보 제로 보장: 여권번호·성명·전화번호·예약번호는 기기에서 즉시 제거됩니다.",
            de: "Garantiert ohne PII: Passnummer, Name, Telefon und Buchungsnummer werden lokal entfernt und nie auf dem Sperrbildschirm angezeigt."
        )
    }
}

#if os(iOS)
import SwiftUI

/// Interactive HSR 12306 Foreign Passport Smooth-Pass Kit view.
struct LioRail12306KitView: View {
    let language: LioLanguage
    var initialTrainCode: String? = nil

    @State private var rawTicketText: String
    @State private var selectedColor: LioRailPlatformMarkerColor = .green
    @State private var presentedShowCard: LioRailShowCardKind?

    init(language: LioLanguage, initialTrainCode: String? = nil) {
        self.language = language
        self.initialTrainCode = initialTrainCode
        _rawTicketText = State(initialValue: initialTrainCode ?? "")
    }

    private var safeBoarding: LioRailSafeBoardingCard? {
        LioRailTicketRedactor.parseSanitized(from: rawTicketText)
    }

    private var liveSnapshot: LioJourneyLiveActivitySnapshot? {
        try? safeBoarding?.toLiveActivitySnapshot(language: language)
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                redactorCard
                fiveColorPlatformCard
                troubleshootingCard
                showCardsSection
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .lioPageCanvas()
        .lioNavigationBarBackground()
        .navigationTitle(LioRail12306Copy.title(language))
        .navigationBarTitleDisplayMode(.inline)
        .fullScreenCover(item: $presentedShowCard) { kind in
            LioShowCardSheet(
                language: language,
                content: kind.showCard(
                    language,
                    trainCode: safeBoarding?.trainCode,
                    coachSeat: safeBoarding?.coachSeatLabel
                ),
                title: kind.buttonLabel(language),
                identifierPrefix: "lio.rail12306.card.\(kind.rawValue)"
            )
        }
    }

    private var redactorCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Label(LioRail12306Copy.dynamicIslandCardHeading(language), systemImage: "tram.fill")
                .font(.headline)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)

            Text(LioRail12306Copy.privacyBadge(language))
                .font(.caption)
                .foregroundStyle(LioTheme.jade)
                .fixedSize(horizontal: false, vertical: true)

            TextField(
                "G1234 09:30 检票口 A12 05车04F 绿色",
                text: $rawTicketText,
                axis: .vertical
            )
            .lineLimit(2...4)
            .textFieldStyle(.roundedBorder)
            .accessibilityIdentifier("lio.rail12306.ticket-input")

            if let snapshot = liveSnapshot, let card = safeBoarding {
                VStack(alignment: .leading, spacing: 4) {
                    HStack {
                        Text(snapshot.primaryTitle)
                            .font(.subheadline.weight(.bold))
                            .foregroundStyle(LioTheme.ink)
                        Spacer()
                        Text(snapshot.countdownLabel)
                            .font(.caption.weight(.bold).monospacedDigit())
                            .foregroundStyle(LioTheme.vermilion)
                    }
                    if let sub = snapshot.secondarySubtitle {
                        Text(sub)
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                    if card.scrubbedPIIWarningCount > 0 {
                        Label(
                            language.pick(
                                en: "PII detected in pasted text and stripped safely on-device.",
                                zh: "已在端侧安全剥离粘贴文本中的敏感个人信息。",
                                fr: "Données personnelles détectées et supprimées localement.",
                                ja: "貼り付けテキストの個人情報を端末内で安全に除去しました。",
                                ru: "Персональные данные обнаружены и безопасно удалены локально.",
                                es: "Datos personales detectados y eliminados localmente.",
                                ko: "붙여넣은 텍스트의 개인정보를 기기에서 안전하게 제거했습니다.",
                                de: "Persönliche Daten im eingefügten Text erkannt und sicher lokal entfernt."
                            ),
                            systemImage: "checkmark.shield.fill"
                        )
                        .font(.caption2.weight(.semibold))
                        .foregroundStyle(LioTheme.jade)
                    }
                }
                .padding(LioTheme.Spacing.sm)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                .accessibilityIdentifier("lio.rail12306.safe-preview")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var fiveColorPlatformCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Label(LioRail12306Copy.fiveColorHeading(language), systemImage: "paintpalette")
                .font(.headline)
                .accessibilityAddTraits(.isHeader)

            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: LioTheme.Spacing.xs) {
                    ForEach(LioRailPlatformMarkerColor.allCases) { color in
                        Button {
                            selectedColor = color
                        } label: {
                            HStack(spacing: 6) {
                                Circle()
                                    .fill(markerSwiftUIColor(color))
                                    .frame(width: 12, height: 12)
                                Text(color.title(language))
                                    .font(.caption.weight(.semibold))
                            }
                            .padding(.horizontal, 10)
                            .frame(minHeight: 40)
                            .background(
                                selectedColor == color ? LioTheme.surfaceSunken : LioTheme.surface,
                                in: Capsule()
                            )
                            .overlay(
                                Capsule().stroke(selectedColor == color ? markerSwiftUIColor(color) : LioTheme.hairline, lineWidth: 1.5)
                            )
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.rail12306.color.\(color.rawValue)")
                    }
                }
            }

            Text(selectedColor.guidance(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("lio.rail12306.color.guidance")
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var troubleshootingCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            ForEach(Array(LioRail12306TroubleshootingTopic.allCases.enumerated()), id: \.element.id) { index, topic in
                if index > 0 { Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth) }
                VStack(alignment: .leading, spacing: 4) {
                    Label(topic.title(language), systemImage: topic.symbol)
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(topic.detail(language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var showCardsSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            ForEach(LioRailShowCardKind.allCases) { kind in
                Button {
                    presentedShowCard = kind
                } label: {
                    Label(kind.buttonLabel(language), systemImage: "text.viewfinder")
                        .frame(maxWidth: .infinity, minHeight: 44)
                }
                .buttonStyle(LioSecondaryButtonStyle())
                .accessibilityIdentifier("lio.rail12306.show.\(kind.rawValue)")
            }
        }
    }

    private func markerSwiftUIColor(_ color: LioRailPlatformMarkerColor) -> Color {
        switch color {
        case .green: .green
        case .blue: .blue
        case .yellow: .yellow
        case .purple: .purple
        case .orange: .orange
        }
    }
}
#endif
