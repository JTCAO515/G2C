import Foundation

/// Eight-language UI labels and safety footnotes for the offline anti-scam & 110 guide (cross-platform testable).
enum LioAntiScamCopy {
    static func navigationTitle(_ l: LioLanguage) -> String {
        l.pick(
            en: "Anti-scam & 110 cards",
            zh: "防骗预警与拒绝卡",
            fr: "Anti-arnaques et cartes 110",
            ja: "詐欺対策と 110 番カード",
            ru: "Антимошенничество и карточки 110",
            es: "Antiestafas y tarjetas 110",
            ko: "사기 주의 및 110 신고 카드",
            de: "Betrugsschutz & 110-Karten"
        )
    }

    static func policeCardHeader(_ l: LioLanguage) -> String {
        l.pick(
            en: "110 Police communication card",
            zh: "110 报警沟通卡",
            fr: "Carte de communication police 110",
            ja: "110 番・警察連絡カード",
            ru: "Карточка вызова полиции 110",
            es: "Tarjeta de comunicación con la policía 110",
            ko: "110 경찰 신고 소통 카드",
            de: "110-Polizei-Kommunikationskarte"
        )
    }

    static func policeCardSubtitle(_ l: LioLanguage) -> String {
        l.pick(
            en: "Show a large Chinese card to staff or bystanders to request police help, or dial 110 directly.",
            zh: "向店员或路人展示大字中文求助卡请求协助报警，或直接拨打 110。",
            fr: "Montrez une carte en grands caractères chinois au personnel ou aux passants pour appeler la police, ou composez directement le 110.",
            ja: "店員や周囲の人に大きな中国語カードを見せて通報を依頼するか、直接 110 に電話してください。",
            ru: "Покажите крупную карточку на китайском персоналу или прохожим, чтобы вызвать полицию, или позвоните 110 напрямую.",
            es: "Muestra una tarjeta grande en chino al personal o a transeúntes para pedir policía, o llama directamente al 110.",
            ko: "직원이나 주변 사람에게 큰 글씨 중국어 카드를 보여 경찰 신고를 요청하거나 110으로 직접 전화하세요.",
            de: "Zeige Personal oder Passanten eine große chinesische Karte, um die Polizei zu rufen, oder wähle direkt 110."
        )
    }

    static func policeCardSheetTitle(_ l: LioLanguage) -> String {
        l.pick(
            en: "110 Police Card",
            zh: "110 报警卡",
            fr: "Carte police 110",
            ja: "110 番通報カード",
            ru: "Карточка полиции 110",
            es: "Tarjeta policía 110",
            ko: "110 경찰 카드",
            de: "110-Polizeikarte"
        )
    }

    static func show110Card(_ l: LioLanguage) -> String {
        l.pick(
            en: "Show 110 card",
            zh: "出示 110 卡",
            fr: "Montrer la carte 110",
            ja: "110 番カードを表示",
            ru: "Показать карточку 110",
            es: "Mostrar tarjeta 110",
            ko: "110 카드 보기",
            de: "110-Karte zeigen"
        )
    }

    static func watchOutFor(_ l: LioLanguage) -> String {
        l.pick(
            en: "Watch out for",
            zh: "常见信号",
            fr: "Signes d'alerte",
            ja: "注意すべきサイン",
            ru: "На что обратить внимание",
            es: "Señales de alerta",
            ko: "주의해야 할 신호",
            de: "Warnsignale"
        )
    }

    static func whatToDo(_ l: LioLanguage) -> String {
        l.pick(
            en: "What to do",
            zh: "应对建议",
            fr: "Que faire",
            ja: "対処法",
            ru: "Что делать",
            es: "Qué hacer",
            ko: "대처 방법",
            de: "Was tun"
        )
    }

    static func showRefusalCard(_ l: LioLanguage) -> String {
        l.pick(
            en: "Show refusal card",
            zh: "出示中文拒绝卡",
            fr: "Montrer la carte de refus",
            ja: "中国語のお断りカードを表示",
            ru: "Показать карточку отказа",
            es: "Mostrar tarjeta de rechazo",
            ko: "중국어 거절 카드 보기",
            de: "Ablehnungskarte zeigen"
        )
    }

    static func offlineFootnote(_ l: LioLanguage) -> String {
        l.pick(
            en: "All warnings and Chinese refusal cards work 100% offline. Call 110 if you feel unsafe; keep receipts and contact 12315 for consumer disputes.",
            zh: "所有防骗预警与中文拒绝对话卡均支持完全离线使用。遇到人身安全风险请立即拨打 110，消费纠纷请保留凭证并联系 12315。",
            fr: "Toutes les alertes et cartes de refus en chinois fonctionnent 100 % hors ligne. Appelez le 110 si vous ne vous sentez pas en sécurité ; gardez vos justificatifs et contactez le 12315 pour les litiges commerciaux.",
            ja: "すべての詐欺対策と中国語のお断りカードは完全オフラインで使えます。身の危険を感じたら直ちに 110 に電話し、料金トラブルは領収書を保管して 12315 へ相談してください。",
            ru: "Все предупреждения и китайские карточки отказа работают полностью офлайн. Если чувствуете угрозу, звоните 110; при потребительских спорах сохраняйте чеки и звоните 12315.",
            es: "Todas las alertas y tarjetas de rechazo en chino funcionan 100 % sin conexión. Llame al 110 si no se siente seguro; conserve los comprobantes y llame al 12315 por disputas de consumo.",
            ko: "모든 사기 주의 안내와 중국어 거절 카드는 100% 오프라인으로 작동합니다. 안전에 위협을 느끼면 즉시 110으로 전화하고, 소비 분쟁 시 영수증을 보관해 12315로 문의하세요.",
            de: "Alle Warnungen und chinesischen Ablehnungskarten funktionieren zu 100 % offline. Wähle 110 bei Unsicherheit; bewahre Belege auf und wende dich bei Verbraucherstreitigkeiten an 12315."
        )
    }

    static func refusalNoteLocalized(_ l: LioLanguage) -> String {
        l.pick(
            en: "Please do not insist or follow. Thank you.",
            zh: "请勿拉扯或强行带离，谢谢。",
            fr: "Merci de ne pas insister et de ne pas me suivre.",
            ja: "無理に引き止めたり後をついて来たりしないでください。ありがとうございます。",
            ru: "Пожалуйста, не настаивайте и не идите за мной. Спасибо.",
            es: "Por favor, no insista ni me siga. Gracias.",
            ko: "억지로 권유하거나 따라오지 마세요. 감사합니다.",
            de: "Bitte drängen Sie nicht und folgen Sie mir nicht. Vielen Dank."
        )
    }
}

/// High-frequency traveler anti-scam warnings and 100% offline refusal/police cards (L0 trust infra).
struct LioAntiScamScenario: Identifiable, Equatable, Sendable {
    let id: String
    let symbol: String
    let cityTagsEN: String
    let cityTagsZH: String
    let cityTagsFR: String
    let cityTagsJA: String
    let cityTagsRU: String
    let cityTagsES: String
    let cityTagsKO: String
    let cityTagsDE: String
    let titleEN: String
    let titleZH: String
    let titleFR: String
    let titleJA: String
    let titleRU: String
    let titleES: String
    let titleKO: String
    let titleDE: String
    let redFlagsEN: [String]
    let redFlagsZH: [String]
    let redFlagsFR: [String]
    let redFlagsJA: [String]
    let redFlagsRU: [String]
    let redFlagsES: [String]
    let redFlagsKO: [String]
    let redFlagsDE: [String]
    let tipsEN: [String]
    let tipsZH: [String]
    let tipsFR: [String]
    let tipsJA: [String]
    let tipsRU: [String]
    let tipsES: [String]
    let tipsKO: [String]
    let tipsDE: [String]
    let refusalZH: String
    let refusalEN: String
    let refusalFR: String
    let refusalJA: String
    let refusalRU: String
    let refusalES: String
    let refusalKO: String
    let refusalDE: String

    func cityTags(_ l: LioLanguage) -> String {
        l.pick(en: cityTagsEN, zh: cityTagsZH, fr: cityTagsFR, ja: cityTagsJA, ru: cityTagsRU, es: cityTagsES, ko: cityTagsKO, de: cityTagsDE)
    }

    func title(_ l: LioLanguage) -> String {
        l.pick(en: titleEN, zh: titleZH, fr: titleFR, ja: titleJA, ru: titleRU, es: titleES, ko: titleKO, de: titleDE)
    }

    func redFlags(_ l: LioLanguage) -> [String] {
        switch l {
        case .english: redFlagsEN
        case .chinese: redFlagsZH
        case .french: redFlagsFR
        case .japanese: redFlagsJA
        case .russian: redFlagsRU
        case .spanish: redFlagsES
        case .korean: redFlagsKO
        case .german: redFlagsDE
        }
    }

    func tips(_ l: LioLanguage) -> [String] {
        switch l {
        case .english: tipsEN
        case .chinese: tipsZH
        case .french: tipsFR
        case .japanese: tipsJA
        case .russian: tipsRU
        case .spanish: tipsES
        case .korean: tipsKO
        case .german: tipsDE
        }
    }

    func refusalLocalized(_ l: LioLanguage) -> String {
        l.pick(en: refusalEN, zh: refusalZH, fr: refusalFR, ja: refusalJA, ru: refusalRU, es: refusalES, ko: refusalKO, de: refusalDE)
    }

    var showCardContent: LioShowCardContent {
        showCardContent(for: .english)
    }

    /// Dual-track refusal card: bright Chinese face stays strictly Simplified Chinese; traveler gloss follows language.
    func showCardContent(for language: LioLanguage) -> LioShowCardContent {
        let localizedGloss = (language == .english || language == .chinese) ? [] : [refusalLocalized(language)]
        let localizedNote = (language == .english || language == .chinese) ? nil : LioAntiScamCopy.refusalNoteLocalized(language)
        return LioShowCardContent(
            leadZH: "您好：",
            mainZH: refusalZH,
            detailsZH: [],
            english: [refusalEN],
            noteZH: "请勿拉扯或强行带离，谢谢。",
            noteEN: "Please do not insist or follow. Thank you.",
            presentation: .general,
            gloss: localizedGloss,
            glossLanguage: (language == .english || language == .chinese) ? .english : language,
            noteLocalized: localizedNote
        )
    }
}

enum LioAntiScamData {
    static let scenarios: [LioAntiScamScenario] = [
        LioAntiScamScenario(
            id: "shanghai-tea-house",
            symbol: "cup.and.saucer.fill",
            cityTagsEN: "Shanghai · Bund / Nanjing Rd / Yu Garden",
            cityTagsZH: "上海 · 外滩 / 南京东路 / 豫园",
            cityTagsFR: "Shanghai · Bund / Rue de Nankin / Jardin Yu",
            cityTagsJA: "上海 · 外灘 / 南京東路 / 豫園",
            cityTagsRU: "Шанхай · Набережная Вайтань / Нанкинская ул. / Сад Юйюань",
            cityTagsES: "Shanghái · Bund / Calle Nanjing / Jardín Yu",
            cityTagsKO: "상하이 · 와이탄 / 난징둥루 / 예원",
            cityTagsDE: "Shanghai · Bund / Nanjing Rd / Yu-Garten",
            titleEN: "Tea house / \"practice English\" invitation",
            titleZH: "茶托 / 「练英语」高价茶局预警",
            titleFR: "Salon de thé / invitation pour « pratiquer l'anglais »",
            titleJA: "高額な茶館・英語練習を装う勧誘",
            titleRU: "Чайная церемония / приглашение «попрактиковать английский»",
            titleES: "Casa de té / invitación para «practicar inglés»",
            titleKO: "고가 찻집 / '영어 연습' 호객 주의",
            titleDE: "Teehaus- / „Englisch üben“-Einladung",
            redFlagsEN: [
                "Friendly strangers invite you to a nearby tea ceremony, art show, or bar.",
                "Menus lack clear prices or list prices per cup/gram rather than total cost.",
            ],
            redFlagsZH: [
                "陌生人热情搭讪，邀请去附近茶馆品茶、看画展或去酒吧。",
                "菜单不明码标价，或按克/按小杯计费导致账单远超预期。",
            ],
            redFlagsFR: [
                "Des inconnus très aimables vous invitent à une cérémonie du thé, une exposition ou un bar à proximité.",
                "Les cartes n'affichent pas clairement le prix total ou facturent par tasse/gramme.",
            ],
            redFlagsJA: [
                "親しげな見知らぬ人が近くの茶館、画廊、バーに誘ってくる。",
                "メニューに総額表示がなく、1杯ごと・グラム単位で高額請求される。",
            ],
            redFlagsRU: [
                "Дружелюбные незнакомцы приглашают на чайную церемонию, выставку или в бар рядом.",
                "В меню нет понятной итоговой цены, либо цена указана за чашку или грамм.",
            ],
            redFlagsES: [
                "Desconocidos amables le invitan a una ceremonia del té, galería o bar cercano.",
                "La carta no muestra precios totales claros o cobra por taza o por gramo.",
            ],
            redFlagsKO: [
                "친절하게 다가온 낯선 사람이 근처 찻집, 전시회, 바에 가자고 권유합니다.",
                "메뉴에 총액이 명확히 없거나 잔·그램 단위로 과도한 요금을 청구합니다.",
            ],
            redFlagsDE: [
                "Freundliche Fremde laden dich spontan zu einer Teezeremonie, Kunstschau oder Bar in der Nähe ein.",
                "Karten nennen keine klaren Gesamtpreise oder berechnen pro Tasse bzw. Gramm.",
            ],
            tipsEN: [
                "Decline politely and walk toward a busy main street or metro entrance.",
                "Choose venues yourself and check the total bill before ordering.",
            ],
            tipsZH: [
                "礼貌拒绝并走向主干道、地铁口或商铺密集区。",
                "自行挑选店铺，点单前务必确认总价。",
            ],
            tipsFR: [
                "Refusez poliment et dirigez-vous vers une grande avenue animée ou une bouche de métro.",
                "Choisissez vous-même le lieu et confirmez le montant total avant de commander.",
            ],
            tipsJA: [
                "丁寧に断り、人通りの多い大通りや地下鉄の入口へ向かいましょう。",
                "お店は自分で選び、注文前に必ず合計金額を確認してください。",
            ],
            tipsRU: [
                "Вежливо откажитесь и идите к оживлённой улице или входу в метро.",
                "Выбирайте заведения сами и уточняйте итоговую сумму до заказа.",
            ],
            tipsES: [
                "Rechace con cortesía y camine hacia una avenida concurrida o una entrada de metro.",
                "Elija usted mismo el local y confirme el precio total antes de pedir.",
            ],
            tipsKO: [
                "정중히 거절하고 사람이 많은 큰길이나 지하철 입구 쪽으로 이동하세요.",
                "가게는 직접 선택하고 주문 전 반드시 총 금액을 확인하세요.",
            ],
            tipsDE: [
                "Lehne höflich ab und gehe Richtung belebter Hauptstraße oder U-Bahn-Eingang.",
                "Wähle Lokale selbst aus und prüfe den Gesamtpreis vor der Bestellung.",
            ],
            refusalZH: "谢谢，我不去喝茶，也不需要导游。我自己有安排，请不要跟着我。",
            refusalEN: "No thank you, I am not going for tea or a tour. I have my own plans—please don't follow me.",
            refusalFR: "Non merci, je ne vais pas prendre le thé ni faire de visite. J'ai mes propres plans, merci de ne pas me suivre.",
            refusalJA: "結構です。お茶にも案内にも行きません。自分の予定がありますので、ついて来ないでください。",
            refusalRU: "Спасибо, я не пойду на чай и мне не нужен гид. У меня свои планы, пожалуйста, не идите за мной.",
            refusalES: "No, gracias, no voy a tomar té ni necesito guía. Tengo mis propios planes, por favor no me siga.",
            refusalKO: "감사하지만 차를 마시러 가지 않으며 가이드도 필요 없습니다. 제 일정이 있으니 따라오지 마세요.",
            refusalDE: "Nein danke, ich komme weder zum Tee noch zu einer Tour mit. Ich habe eigene Pläne – bitte folgen Sie mir nicht."
        ),
        LioAntiScamScenario(
            id: "beijing-fake-guide",
            symbol: "building.columns.fill",
            cityTagsEN: "Beijing · Wangfujing / Forbidden City",
            cityTagsZH: "北京 · 王府井 / 故宫周边",
            cityTagsFR: "Pékin · Wangfujing / Cité interdite",
            cityTagsJA: "北京 · 王府井 / 故宮周辺",
            cityTagsRU: "Пекин · Ванфуцзин / Запретный город",
            cityTagsES: "Pekín · Wangfujing / Ciudad Prohibida",
            cityTagsKO: "베이징 · 왕푸징 / 고궁 주변",
            cityTagsDE: "Peking · Wangfujing / Verbotene Stadt",
            titleEN: "Unlicensed guides & fake ticket offers",
            titleZH: "黑导游与虚假「代购门票」预警",
            titleFR: "Guides non agréés et faux billets",
            titleJA: "無許可ガイドと偽のチケット代行",
            titleRU: "Нелегальные гиды и поддельные билеты",
            titleES: "Guías sin licencia y ofertas falsas de entradas",
            titleKO: "무허가 가이드 및 허위 입장권 대행 주의",
            titleDE: "Unlizenzierte Guides & gefälschte Ticketangebote",
            redFlagsEN: [
                "People claiming the Palace Museum or major landmarks are \"closed today\" or offering \"skip-the-line\" tickets.",
                "Pressuring you to buy unofficial tours outside official entrances.",
            ],
            redFlagsZH: [
                "声称故宫等官方场馆「今日闭馆」或宣称可「免排队内部拿票」。",
                "在景区入口周边催促购买非官方高价一日游。",
            ],
            redFlagsFR: [
                "Des personnes affirment que la Cité interdite est « fermée aujourd'hui » ou proposent des billets coupe-file.",
                "On vous presse d'acheter des visites non officielles devant les entrées.",
            ],
            redFlagsJA: [
                "故宮など主要施設が「本日休館」と言ったり、「並ばず買える特別チケット」を勧めたりする。",
                "入口付近で非公式の高額ツアー購入を急かしてくる。",
            ],
            redFlagsRU: [
                "Утверждают, что Запретный город «сегодня закрыт», или предлагают билеты «без очереди».",
                "Настойчиво продают неофициальные экскурсии у входа.",
            ],
            redFlagsES: [
                "Personas aseguran que la Ciudad Prohibida está «cerrada hoy» u ofrecen entradas «sin colas».",
                "Le presionan para comprar tours no oficiales fuera de las entradas.",
            ],
            redFlagsKO: [
                "고궁 등 주요 명소가 '오늘 휴관'이라거나 '줄 서지 않는 티켓'이 있다고 말합니다.",
                "입구 주변에서 비공식 고가 투어 구매를 재촉합니다.",
            ],
            redFlagsDE: [
                "Personen behaupten, die Verbotene Stadt sei „heute geschlossen“, oder bieten „Ohne-Anstehen“-Tickets an.",
                "Vor offiziellen Eingängen wird Druck gemacht, inoffizielle Touren zu kaufen.",
            ],
            tipsEN: [
                "Palace Museum, National Museum, Tian'anmen, and Shaanxi History Museum are strictly official-channel only.",
                "Verify hours and passport reservations directly on official booking channels.",
            ],
            tipsZH: [
                "故宫、国博、天安门、陕历博均严守官方独家渠道，不授权任何第三方代抢。",
                "开放时间与护照预约状态请直接以官方预约页面为准。",
            ],
            tipsFR: [
                "La Cité interdite, le Musée national, Tian'anmen et le Musée d'histoire du Shaanxi passent exclusivement par les canaux officiels.",
                "Vérifiez les horaires et réservations par passeport directement sur les sites officiels.",
            ],
            tipsJA: [
                "故宮博物院・中国国家博物館・天安門・陝西歴史博物館は公式チャネル限定で、第三者代行はありません。",
                "開館時間とパスポート予約状況は公式予約ページで直接確認してください。",
            ],
            tipsRU: [
                "Запретный город, Национальный музей, Тяньаньмэнь и Музей истории Шэньси доступны строго через официальные каналы.",
                "Проверяйте часы работы и бронь по паспорту напрямую на официальных ресурсах.",
            ],
            tipsES: [
                "La Ciudad Prohibida, el Museo Nacional, Tian'anmen y el Museo de Historia de Shaanxi solo admiten canales oficiales.",
                "Compruebe horarios y reservas con pasaporte directamente en los canales oficiales.",
            ],
            tipsKO: [
                "고궁박물원, 중국국가박물관, 천안문, 산시역사박물관은 공식 채널 전용이며 제3자 대행을 허용하지 않습니다.",
                "운영 시간과 여권 예약 여부는 공식 예약 채널에서 직접 확인하세요.",
            ],
            tipsDE: [
                "Palastmuseum, Nationalmuseum, Tian'anmen und das Historische Museum Shaanxi sind ausschließlich über offizielle Kanäle buchbar.",
                "Prüfe Öffnungszeiten und Pass-Reservierungen direkt auf den offiziellen Buchungsseiten.",
            ],
            refusalZH: "谢谢，我只通过官方渠道预约门票，不需要代购或非官方导游。",
            refusalEN: "Thank you, I only book through official channels and do not need ticket agents or private guides.",
            refusalFR: "Merci, je réserve uniquement par les canaux officiels et je n'ai pas besoin d'intermédiaire ni de guide privé.",
            refusalJA: "結構です。公式チャネルでのみ予約しますので、代行やガイドは必要ありません。",
            refusalRU: "Спасибо, я бронирую только через официальные каналы, посредники и частные гиды мне не нужны.",
            refusalES: "Gracias, solo reservo por canales oficiales y no necesito intermediarios ni guías privados.",
            refusalKO: "감사하지만 공식 채널로만 예약하며 대행이나 개인 가이드는 필요 없습니다.",
            refusalDE: "Danke, ich buche ausschließlich über offizielle Kanäle und brauche keine Ticketvermittler oder privaten Guides."
        ),
        LioAntiScamScenario(
            id: "hub-black-cab",
            symbol: "car.badge.gearshape",
            cityTagsEN: "Airports & Railway Stations",
            cityTagsZH: "机场与火车站出口",
            cityTagsFR: "Aéroports et gares",
            cityTagsJA: "空港・鉄道駅の出口",
            cityTagsRU: "Аэропорты и железнодорожные вокзалы",
            cityTagsES: "Aeropuertos y estaciones de tren",
            cityTagsKO: "공항 및 기차역 출구",
            cityTagsDE: "Flughäfen & Bahnhöfe",
            titleEN: "Unlicensed taxis (\"black cabs\")",
            titleZH: "机场车站黑车拉客预警",
            titleFR: "Taxis clandestins",
            titleJA: "空港・駅の白タク（無許可タクシー）",
            titleRU: "Нелегальные такси («бомбилы»)",
            titleES: "Taxis sin licencia",
            titleKO: "공항·기차역 불법 택시(흑차) 주의",
            titleDE: "Unlizenzierte Taxis („Schwarztaxis“)",
            redFlagsEN: [
                "Drivers approaching inside arrival halls saying \"DiDi can't enter\" or \"metro is closed\".",
                "Refusing to use the meter or quoting a steep flat fare upfront.",
            ],
            redFlagsZH: [
                "在到达大厅主动拉客，声称「滴滴进不来」「地铁已停运」。",
                "拒绝打表计价，或提前报高额一口价。",
            ],
            redFlagsFR: [
                "Des chauffeurs vous abordent dans le hall d'arrivée en affirmant que « DiDi ne peut pas entrer » ou que le métro est fermé.",
                "Refus d'utiliser le compteur ou tarif forfaitaire excessif annoncé d'avance.",
            ],
            redFlagsJA: [
                "到着ロビーで声をかけ、「DiDi は入れない」「地下鉄は終わった」などと言ってくる。",
                "メーター使用を拒否し、高額な定額料金を提示する。",
            ],
            redFlagsRU: [
                "Водители подходят в зале прилёта и говорят, что «DiDi сюда не пускают» или «метро закрыто».",
                "Отказываются включать счётчик или называют завышенную фиксированную цену.",
            ],
            redFlagsES: [
                "Conductores le abordan en la sala de llegadas diciendo que «DiDi no puede entrar» o que el metro está cerrado.",
                "Se niegan a poner el taxímetro o piden una tarifa fija excesiva.",
            ],
            redFlagsKO: [
                "도착 로비에서 다가와 'DiDi는 못 들어온다', '지하철이 끊겼다'고 말합니다.",
                "미터기 사용을 거부하거나 터무니없는 정액 요금을 요구합니다.",
            ],
            redFlagsDE: [
                "Fahrer sprechen dich in der Ankunftshalle an und behaupten, „DiDi darf hier nicht einfahren“ oder die U-Bahn sei geschlossen.",
                "Sie lehnen das Taxameter ab oder nennen vorab einen überhöhten Pauschalpreis.",
            ],
            tipsEN: [
                "Follow official signs to the taxi queue (出租车) or designated ride-hailing pickup zone (网约车).",
                "Always insist on the official meter or pre-booked DiDi fare.",
            ],
            tipsZH: [
                "只跟随机场/车站官方标识前往「出租车候客区」或「网约车上车点」。",
                "坚持按表计价，或直接通过滴滴等正规平台叫车。",
            ],
            tipsFR: [
                "Suivez la signalétique officielle vers la file des taxis (出租车) ou la zone VTC (网约车).",
                "Exigez toujours le compteur officiel ou un trajet réservé dans DiDi.",
            ],
            tipsJA: [
                "空港・駅の公式案内に従い、正規タクシー乗り場（出租车）または配車アプリ乗降場（网约车）へ進んでください。",
                "必ずメーター料金または DiDi の事前確定料金を利用してください。",
            ],
            tipsRU: [
                "Следуйте официальным указателям к очереди такси (出租车) или зоне посадки онлайн-такси (网约车).",
                "Всегда требуйте счётчик или заказывайте поездку через DiDi.",
            ],
            tipsES: [
                "Siga las señales oficiales hacia la fila de taxis (出租车) o zona de vehículos VTC (网约车).",
                "Exija siempre taxímetro oficial o tarifa reservada en DiDi.",
            ],
            tipsKO: [
                "공항·역의 공식 표지판을 따라 정규 택시 승강장(出租车) 또는 호출차량 승차구역(网约车)으로 이동하세요.",
                "항상 미터기 요금이나 DiDi 앱 예약을 이용하세요.",
            ],
            tipsDE: [
                "Folge den offiziellen Schildern zum Taxistand (出租车) oder zur ausgewiesenen Abholzone für Fahrdienste (网约车).",
                "Bestehe immer auf dem offiziellen Taxameter oder einer vorab gebuchten DiDi-Fahrt.",
            ],
            refusalZH: "谢谢，我不坐无牌或议价车。我会去官方出租车排队点或用网约车。",
            refusalEN: "No thank you, I only use the official taxi stand or a ride-hailing app.",
            refusalFR: "Non merci, j'utilise uniquement la station de taxis officielle ou une application de VTC.",
            refusalJA: "結構です。正規のタクシー乗り場か配車アプリを利用します。",
            refusalRU: "Спасибо, я пользуюсь только официальной стоянкой такси или приложением для вызова.",
            refusalES: "No, gracias, solo utilizo la parada oficial de taxis o una aplicación de transporte.",
            refusalKO: "감사하지만 공식 택시 승강장이나 차량 호출 앱만 이용합니다.",
            refusalDE: "Nein danke, ich nutze nur den offiziellen Taxistand oder eine Fahrdienst-App."
        ),
        LioAntiScamScenario(
            id: "unmarked-pricing",
            symbol: "tag.slash.fill",
            cityTagsEN: "Tourist Streets & Markets",
            cityTagsZH: "景区商圈与集市",
            cityTagsFR: "Rues touristiques et marchés",
            cityTagsJA: "観光エリア・市場",
            cityTagsRU: "Туристические улицы и рынки",
            cityTagsES: "Calles turísticas y mercados",
            cityTagsKO: "관광지 거리 및 시장",
            cityTagsDE: "Touristenstraßen & Märkte",
            titleEN: "Unmarked pricing & photo props",
            titleZH: "不明码标价与拉客拍照收费",
            titleFR: "Prix non affichés et photos payantes",
            titleJA: "価格未表示と写真撮影の有料トラブル",
            titleRU: "Отсутствие ценников и платные фото",
            titleES: "Precios sin marcar y fotos de pago",
            titleKO: "가격 미표시 및 사진 촬영 요금 주의",
            titleDE: "Fehlende Preisangaben & bezahlte Fotomotive",
            redFlagsEN: [
                "Items, snacks, or souvenirs without printed price tags.",
                "Costumed performers or photographers handing props and asking for payment afterwards.",
            ],
            redFlagsZH: [
                "商品、小吃或纪念品未明码标价。",
                "穿着道具服的人员主动塞道具合影，随后索要费用。",
            ],
            redFlagsFR: [
                "Articles, snacks ou souvenirs sans prix clairement affiché.",
                "Personnages costumés ou photographes tendant des accessoires avant de réclamer de l'argent.",
            ],
            redFlagsJA: [
                "商品・軽食・お土産に明確な価格表示がない。",
                "着ぐるみや撮影係が小道具を手渡して写真を撮り、後から料金を請求する。",
            ],
            redFlagsRU: [
                "Товары, закуски или сувениры без указанных ценников.",
                "Аниматоры или фотографы вручают реквизит для фото, а затем требуют оплату.",
            ],
            redFlagsES: [
                "Artículos, aperitivos o recuerdos sin precio visible.",
                "Personas disfrazadas o fotógrafos entregan accesorios y luego piden dinero.",
            ],
            redFlagsKO: [
                "물건, 간식, 기념품에 가격이 명확히 표시되어 있지 않습니다.",
                "인형탈이나 사진사가 소품을 건네 사진을 찍은 뒤 요금을 요구합니다.",
            ],
            redFlagsDE: [
                "Waren, Snacks oder Souvenirs ohne gedruckte Preisschilder.",
                "Kostümierte Darsteller oder Fotografen reichen Requisiten und fordern danach Geld.",
            ],
            tipsEN: [
                "Ask \"How much total?\" (一共多少钱？) and verify before accepting or eating anything.",
                "Keep your sales slip or payment record (小票/发票); call 12315 for consumer price disputes.",
            ],
            tipsZH: [
                "拿取或消费前先确认「一共多少钱」，看清总价后再决定。",
                "保留小票或付款记录；遇到消费纠纷可拨打 12315 投诉。",
            ],
            tipsFR: [
                "Demandez le prix total (« 一共多少钱？ ») et confirmez avant d'accepter ou de consommer.",
                "Conservez votre justificatif de paiement (小票/发票) ; appelez le 12315 en cas de litige sur les prix.",
            ],
            tipsJA: [
                "受け取ったり食べたりする前に「一共多少钱？（全部でいくらですか）」と総額を確認しましょう。",
                "領収書や決済履歴（小票/发票）を保管し、料金トラブルは 12315 へ相談してください。",
            ],
            tipsRU: [
                "Спросите «Сколько всего?» (一共多少钱？) и подтвердите сумму до того, как что-то брать или есть.",
                "Сохраняйте чек или запись оплаты (小票/发票); при ценовых спорах звоните 12315.",
            ],
            tipsES: [
                "Pregunte «¿Cuánto es en total?» (一共多少钱？) y confirme antes de aceptar o comer nada.",
                "Conserve su comprobante de pago (小票/发票); llame al 12315 ante disputas de precios.",
            ],
            tipsKO: [
                "물건을 받거나 먹기 전에 '총 얼마인가요?'(一共多少钱？)로 총액을 먼저 확인하세요.",
                "영수증이나 결제 내역(小票/发票)을 보관하고, 가격 분쟁 시 12315로 신고하세요.",
            ],
            tipsDE: [
                "Frage vorab „Wie viel insgesamt?“ (一共多少钱？) und bestätige den Preis, bevor du etwas annimmst oder isst.",
                "Bewahre den Kaufbeleg oder Zahlungsnachweis (小票/发票) auf und rufe bei Preisstreitigkeiten 12315 an.",
            ],
            refusalZH: "请先告诉我一共多少钱。没确认价格之前我不会购买或拍照。",
            refusalEN: "Please tell me the total price first. I won't buy or take photos without a confirmed price.",
            refusalFR: "Veuillez d'abord m'indiquer le prix total. Je n'achète pas et ne prends pas de photo sans prix confirmé.",
            refusalJA: "まず合計金額を教えてください。金額を確認するまで購入や撮影はしません。",
            refusalRU: "Пожалуйста, сначала назовите итоговую цену. Без подтверждения цены я не буду покупать или фотографироваться.",
            refusalES: "Por favor, dígame primero el precio total. No compraré ni haré fotos sin confirmar el precio.",
            refusalKO: "먼저 총 금액을 알려 주세요. 가격을 확인하기 전에는 구매하거나 사진을 찍지 않겠습니다.",
            refusalDE: "Bitte nennen Sie mir zuerst den Gesamtpreis. Ohne bestätigten Preis kaufe ich nichts und mache keine Fotos."
        ),
    ]

    static let police110Card = police110Card(for: .english)

    /// Dual-track 110 police communication card: bright Chinese face stays strictly Simplified Chinese;
    /// traveler-side gloss and hotline note adapt to all 8 languages.
    static func police110Card(for language: LioLanguage) -> LioShowCardContent {
        let englishLines = [
            "Please help me call 110 (Police).",
            "I am a foreign visitor and do not speak Chinese. I have a suspected scam or billing dispute. Please keep receipts and help wait for the police.",
        ]
        let localizedLines: [String] = switch language {
        case .english, .chinese: []
        case .french: [
            "Veuillez m'aider à appeler le 110 (Police).",
            "Je suis un voyageur étranger et je ne parle pas chinois. Je soupçonne une arnaque ou un litige de facturation. Merci de garder les justificatifs et d'aider à attendre la police.",
        ]
        case .japanese: [
            "110 番（警察）への通報を手伝ってください。",
            "私は外国人旅行者で中国語が話せません。詐欺の疑いまたは料金トラブルがあります。領収書を保管し、警察の到着までご協力をお願いします。",
        ]
        case .russian: [
            "Пожалуйста, помогите мне позвонить 110 (полиция).",
            "Я иностранный турист и не говорю по-китайски. Подозреваю мошенничество или спор по счёту. Пожалуйста, сохраните чеки и помогите дождаться полиции.",
        ]
        case .spanish: [
            "Por favor, ayúdeme a llamar al 110 (Policía).",
            "Soy un visitante extranjero y no hablo chino. Sospecho una estafa o disputa de cobro. Por favor, conserve los comprobantes y ayude a esperar a la policía.",
        ]
        case .korean: [
            "110(경찰)에 신고할 수 있도록 도와주세요.",
            "저는 외국인 여행객이며 중국어를 못합니다. 사기 의심 또는 요금 분쟁이 있습니다. 영수증을 보관하고 경찰이 올 때까지 도와주세요.",
        ]
        case .german: [
            "Bitte helfen Sie mir, die Polizei unter 110 anzurufen.",
            "Ich bin ausländischer Besucher und spreche kein Chinesisch. Ich vermute einen Betrug oder Streit bei der Abrechnung. Bitte bewahren Sie die Belege auf und warten Sie mit mir auf die Polizei.",
        ]
        }
        let localizedNote: String? = switch language {
        case .english, .chinese: nil
        case .french: "Plaintes consommateurs : 12315 · Ambulance : 120"
        case .japanese: "消費者相談：12315 · 救急車：120"
        case .russian: "Защита потребителей: 12315 · Скорая: 120"
        case .spanish: "Consumo: 12315 · Ambulancia: 120"
        case .korean: "소비자 신고: 12315 · 구급차: 120"
        case .german: "Verbraucherbeschwerden: 12315 · Notarzt: 120"
        }
        return LioShowCardContent(
            leadZH: "紧急求助 · 报警",
            mainZH: "请帮我拨打 110 报警。",
            detailsZH: [
                "我是外国旅客，不会说中文。",
                "我遇到疑似诈骗或消费纠纷，请帮我保留现场与小票，并联系民警到场协助。",
            ],
            english: englishLines,
            noteZH: "消费投诉热线：12315 · 急救：120",
            noteEN: "Consumer hotline: 12315 · Ambulance: 120",
            presentation: .general,
            gloss: localizedLines,
            glossLanguage: (language == .english || language == .chinese) ? .english : language,
            noteLocalized: localizedNote
        )
    }

    static let policeDialURL = URL(string: "tel://110")!

    /// Offline integrity verification used in unit tests.
    static func validateIntegrity() -> Bool {
        guard !scenarios.isEmpty, !police110Card.mainZH.isEmpty, !police110Card.english.isEmpty else {
            return false
        }
        return scenarios.allSatisfy { scenario in
            !scenario.id.isEmpty
                && !scenario.refusalZH.isEmpty
                && LioLanguage.allCases.allSatisfy { lang in
                    !scenario.cityTags(lang).isEmpty
                        && !scenario.title(lang).isEmpty
                        && !scenario.redFlags(lang).isEmpty
                        && !scenario.tips(lang).isEmpty
                        && !scenario.refusalLocalized(lang).isEmpty
                }
        }
    }
}

#if os(iOS)
import SwiftUI

/// Offline Anti-Scam Warnings & 110 Police Communication Card view (L0 trust infra).
struct LioAntiScamGuideView: View {
    let language: LioLanguage

    @State private var activeCard: CardPresentation?
    @Environment(\.openURL) private var openURL

    private struct CardPresentation: Identifiable {
        let id: String
        let title: String
        let content: LioShowCardContent
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                emergencyCard
                ForEach(LioAntiScamData.scenarios) { scenario in
                    scenarioCard(scenario)
                }
                Text(LioAntiScamCopy.offlineFootnote(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .lioPageCanvas()
        .lioNavigationBarBackground()
        .navigationTitle(LioAntiScamCopy.navigationTitle(language))
        .navigationBarTitleDisplayMode(.inline)
        .sheet(item: $activeCard) { card in
            LioShowCardSheet(
                language: language,
                content: card.content,
                title: card.title,
                identifierPrefix: "lio.antiscam.card"
            ) {
                EmptyView()
            }
        }
    }

    private var emergencyCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Label(LioAntiScamCopy.policeCardHeader(language), systemImage: "shield.lefthalf.filled")
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
                .accessibilityAddTraits(.isHeader)
            Text(LioAntiScamCopy.policeCardSubtitle(language))
            .font(.footnote)
            .foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)

            HStack(spacing: LioTheme.Spacing.xs) {
                Button {
                    activeCard = CardPresentation(
                        id: "police-110",
                        title: LioAntiScamCopy.policeCardSheetTitle(language),
                        content: LioAntiScamData.police110Card(for: language)
                    )
                } label: {
                    Label(LioAntiScamCopy.show110Card(language), systemImage: "person.text.rectangle")
                        .frame(maxWidth: .infinity)
                }
                .buttonStyle(LioPrimaryButtonStyle())
                .accessibilityIdentifier("lio.antiscam.show-110")

                Button {
                    openURL(LioAntiScamData.policeDialURL)
                } label: {
                    Label("110", systemImage: "phone.fill")
                }
                .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
                .accessibilityIdentifier("lio.antiscam.dial-110")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private func scenarioCard(_ scenario: LioAntiScamScenario) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                Image(systemName: scenario.symbol)
                    .font(.body.weight(.semibold))
                    .foregroundStyle(LioTheme.vermilion)
                    .frame(width: 24)
                    .padding(.top, 2)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 2) {
                    Text(scenario.title(language))
                        .font(.headline)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(scenario.cityTags(language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
            }

            VStack(alignment: .leading, spacing: 3) {
                Text(LioAntiScamCopy.watchOutFor(language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                ForEach(scenario.redFlags(language), id: \.self) { line in
                    Text("• \(line)")
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }

            VStack(alignment: .leading, spacing: 3) {
                Text(LioAntiScamCopy.whatToDo(language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                ForEach(scenario.tips(language), id: \.self) { line in
                    Text("• \(line)")
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }

            Button {
                activeCard = CardPresentation(
                    id: scenario.id,
                    title: scenario.title(language),
                    content: scenario.showCardContent(for: language)
                )
            } label: {
                Label(LioAntiScamCopy.showRefusalCard(language), systemImage: "text.bubble")
                    .frame(maxWidth: .infinity)
            }
            .buttonStyle(LioSecondaryButtonStyle())
            .accessibilityIdentifier("lio.antiscam.refusal.\(scenario.id)")
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }
}
#endif
