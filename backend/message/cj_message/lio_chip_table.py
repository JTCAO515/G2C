"""Reviewed tap-to-ask questions by topic and by missing information (#1978, P0-4).

Pure data in the C6 draft shape (`coord/codex/C6-followup-chips.md`): `topics` and `missing_info`
map a group to rows `{"zh": ..., "en": ...}`, each written the way the traveler would say it.
The server picks from this table; the model never writes a chip. Rows are checked by
`lio_followups.chips()` when they are used and by `validate()` in the tests, so a row that is too long
or has a control character can never reach a traveler.

Adding rows: a Codex draft (`codex-inbox/C6/chips.json`) is a draft. After a human has reviewed it,
paste its rows here; nothing is loaded from `codex-inbox/`. Limits: Chinese at most 12 characters,
English at most 24, one line. No medical, religious or visa-type judgement; no business or trade-fair
content (59 is travel only).
"""

# C6 topic names; `trip` doubles as the general fallback when a question matches no other topic.
TOPICS = ('trip', 'route', 'food', 'stay', 'sight', 'money', 'network', 'entry')
# C6 missing-information groups. The task guidance's missing facts map onto them (`MISSING_TO_GROUP`).
GROUPS = ('arrival_date', 'days', 'party', 'budget', 'city', 'interests')
# lio_tasks.MISSING_FIELDS -> group; a fact without a group (venue, hotel, nationality) adds no answer chip.
MISSING_TO_GROUP = {'dates': 'arrival_date', 'days': 'days', 'party': 'party', 'budget': 'budget', 'city': 'city'}

TABLE = {
    'topics': {
        'trip': [
            {'zh': '帮我排三天行程', 'en': 'Plan 3 days for me'},
            {'zh': '第一次来玩什么', 'en': 'First-visit must-dos'},
            {'zh': '想轻松点怎么排', 'en': 'Plan a relaxed pace'},
            {'zh': '带小孩怎么安排', 'en': 'Plan a trip with kids'},
            {'zh': '第一天从哪开始', 'en': 'Where to start on day 1'},
            {'zh': '帮我加上美食', 'en': 'Add food stops'},
            {'zh': '雨天有什么备选', 'en': 'Rainy-day backup ideas'},
            {'zh': '行程里留点空闲', 'en': 'Leave some free time'},
        ],
        'route': [
            {'zh': '机场怎么进市区', 'en': 'Airport to city center'},
            {'zh': '地铁怎么坐', 'en': 'How to ride the metro'},
            {'zh': '高铁怎么买票', 'en': 'How to buy train tickets'},
            {'zh': '两城之间怎么走', 'en': 'Getting between cities'},
            {'zh': '步行距离远吗', 'en': 'Is it walkable?'},
            {'zh': '末班车是几点', 'en': 'When is the last metro?'},
            {'zh': '共享单车能用吗', 'en': 'Can I use bike sharing?'},
            {'zh': '换乘要走多远', 'en': 'How far is the transfer?'},
        ],
        'food': [
            {'zh': '附近有清真餐厅吗', 'en': 'Any halal food nearby?'},
            {'zh': '有不辣的菜吗', 'en': "Dishes that aren't spicy"},
            {'zh': '推荐当地特色菜', 'en': 'Local dishes to try'},
            {'zh': '怎么点菜', 'en': 'How do I order food?'},
            {'zh': '素食者吃什么', 'en': 'Vegetarian food options'},
            {'zh': '早餐吃什么', 'en': "What's for breakfast?"},
            {'zh': '可以叫外卖吗', 'en': 'Can I order delivery?'},
            {'zh': '小吃街在哪', 'en': 'Where are street snacks?'},
        ],
        'stay': [
            {'zh': '住哪个区域好', 'en': 'Best area to stay in'},
            {'zh': '怎么办理入住', 'en': 'How does check-in work?'},
            {'zh': '酒店怎么预订', 'en': 'How to book a hotel'},
            {'zh': '酒店能寄存行李吗', 'en': 'Can hotels hold luggage?'},
            {'zh': '民宿可以住吗', 'en': 'Are homestays okay?'},
            {'zh': '退房后行李怎么办', 'en': 'Luggage after check-out'},
            {'zh': '机场附近住哪', 'en': 'Hotels near the airport'},
            {'zh': '酒店要付押金吗', 'en': 'Do hotels take deposits?'},
        ],
        'sight': [
            {'zh': '景点要预约吗', 'en': 'Do sights need booking?'},
            {'zh': '哪些景点免费', 'en': 'Which sights are free?'},
            {'zh': '什么时候去最好', 'en': 'Best time to visit'},
            {'zh': '一个景点逛多久', 'en': 'How long per sight?'},
            {'zh': '拍照有什么限制', 'en': 'Photo rules at sights'},
            {'zh': '有适合亲子的吗', 'en': 'Any kid-friendly sights?'},
            {'zh': '景点要带护照吗', 'en': 'Do I need my passport?'},
            {'zh': '夜景去哪看', 'en': 'Where to see night views'},
        ],
        'money': [
            {'zh': '怎么换人民币', 'en': 'How to get RMB?'},
            {'zh': '外国卡能用吗', 'en': 'Do foreign cards work?'},
            {'zh': '哪里有ATM', 'en': 'Where is an ATM?'},
            {'zh': '要给小费吗', 'en': 'Do I need to tip?'},
            {'zh': '还需要现金吗', 'en': 'Is cash still needed?'},
            {'zh': '微信支付怎么开', 'en': 'Set up WeChat Pay'},
            {'zh': '每天大概花多少', 'en': 'Daily budget estimate'},
            {'zh': '汇率怎么查', 'en': 'Where to check rates'},
        ],
        'network': [
            {'zh': '怎么买手机卡', 'en': 'How to get a SIM card'},
            {'zh': '谷歌地图能用吗', 'en': 'Does Google Maps work?'},
            {'zh': '国际漫游行不行', 'en': 'Is roaming an option?'},
            {'zh': '哪里有免费WiFi', 'en': 'Where is free WiFi?'},
            {'zh': 'eSIM怎么用', 'en': 'How do eSIMs work?'},
            {'zh': '用哪个地图App', 'en': 'Which map app to use'},
            {'zh': '有翻译App吗', 'en': 'Best translation apps'},
            {'zh': '微信怎么注册', 'en': 'Sign up for WeChat'},
        ],
        'entry': [
            {'zh': '去哪查官方签证信息', 'en': 'Where to check visa info'},
            {'zh': '入境要填什么', 'en': 'What to fill at entry'},
            {'zh': '要带哪些证件', 'en': 'Which documents to bring'},
            {'zh': '免签政策怎么查', 'en': 'Where to check visa-free'},
            {'zh': '住宿登记怎么办', 'en': 'How to register lodging'},
            {'zh': '过境要看什么政策', 'en': 'Transit rules to check'},
            {'zh': '护照要有效多久', 'en': 'Passport validity rules?'},
            {'zh': '海关能带什么', 'en': 'What can I bring in?'},
        ],
    },
    'missing_info': {
        'arrival_date': [
            {'zh': '我 12 月 5 日到', 'en': 'I arrive on Dec 5'},
            {'zh': '还没定哪天到', 'en': "Dates aren't set yet"},
        ],
        'days': [
            {'zh': '大概玩三天', 'en': 'About 3 days'},
            {'zh': '还没想好几天', 'en': 'Not sure how long'},
        ],
        'party': [
            {'zh': '我一个人', 'en': "I'm traveling alone"},
            {'zh': '我们两个人', 'en': 'There are two of us'},
        ],
        'budget': [
            {'zh': '预算中等就行', 'en': 'Mid-range budget'},
            {'zh': '想省点钱', 'en': 'Keep it low-budget'},
        ],
        'city': [
            {'zh': '先去北京', 'en': 'Beijing first'},
            {'zh': '先去上海', 'en': 'Shanghai first'},
        ],
        'interests': [
            {'zh': '喜欢历史文化', 'en': 'Into history and culture'},
            {'zh': '喜欢美食', 'en': 'Love trying food'},
        ],
    },
}

MIN_PER_TOPIC = 6
LIMIT = {'zh': 12, 'en': 24}
EXTRA_LOCALES = ('fr', 'ja', 'ru', 'es', 'ko', 'de')
LIMIT_I18N = {lang: 24 for lang in EXTRA_LOCALES}

# Parallel 6-locale chip labels aligned row-for-row with TABLE (keeps TABLE strictly {'zh', 'en'} for existing checks).
TABLE_I18N = {
    'topics': {
        'trip': [
            {'fr': 'Itinéraire sur 3 jours', 'ja': '3日間の旅程を作って', 'ru': 'План на 3 дня', 'es': 'Plan de 3 días', 'ko': '3일 일정 짜줘', 'de': '3-Tage-Plan erstellen'},
            {'fr': 'Incontournables 1re fois', 'ja': '初回のおすすめは？', 'ru': 'Главное в первый раз', 'es': 'Imprescindibles 1ª vez', 'ko': '첫 방문 필수 코스', 'de': 'Highlights fürs 1. Mal'},
            {'fr': 'Rythme plus tranquille', 'ja': 'ゆったりした日程', 'ru': 'Спокойный темп плана', 'es': 'Plan a ritmo tranquilo', 'ko': '여유로운 일정으로', 'de': 'Entspanntes Tempo'},
            {'fr': 'Voyager avec enfants', 'ja': '子連れプラン', 'ru': 'План с детьми', 'es': 'Planear con niños', 'ko': '아이와 함께 일정', 'de': 'Reiseplan mit Kindern'},
            {'fr': 'Où débuter le jour 1 ?', 'ja': '1日目はどこから？', 'ru': 'С чего начать день 1?', 'es': '¿Dónde empezar día 1?', 'ko': '첫날 어디서 시작?', 'de': 'Wo startet Tag 1?'},
            {'fr': 'Ajouter des repas', 'ja': '食事スポットも追加', 'ru': 'Добавить места еды', 'es': 'Añadir paradas comida', 'ko': '맛집도 넣어줘', 'de': 'Essensstopps ergänzen'},
            {'fr': 'Idées en cas de pluie', 'ja': '雨の日の代案は？', 'ru': 'Идеи на случай дождя', 'es': 'Ideas si llueve', 'ko': '비 올 때 대안', 'de': 'Ideen bei Regenwetter'},
            {'fr': 'Laisser du temps libre', 'ja': '自由時間を残して', 'ru': 'Оставить время себе', 'es': 'Dejar tiempo libre', 'ko': '자유 시간 남겨줘', 'de': 'Etwas Freizeit lassen'},
        ],
        'route': [
            {'fr': 'Aéroport vers le centre', 'ja': '空港から市内へ', 'ru': 'Из аэропорта в центр', 'es': 'Aeropuerto al centro', 'ko': '공항에서 시내까지', 'de': 'Flughafen ins Zentrum'},
            {'fr': 'Prendre le métro', 'ja': '地下鉄の乗り方', 'ru': 'Как ездить на метро', 'es': 'Cómo usar el metro', 'ko': '지하철 타는 법', 'de': 'U-Bahn fahren'},
            {'fr': 'Billets de train rapide', 'ja': '高速鉄道の買い方', 'ru': 'Билеты на поезд', 'es': 'Comprar billetes tren', 'ko': '고속열차 예매법', 'de': 'Zugtickets kaufen'},
            {'fr': 'Aller entre deux villes', 'ja': '都市間の移動方法', 'ru': 'Между городами', 'es': 'Ir entre ciudades', 'ko': '도시간 이동 방법', 'de': 'Zwischen zwei Städten'},
            {'fr': 'Est-ce faisable à pied ?', 'ja': '歩いて行ける距離？', 'ru': 'Далеко ли пешком?', 'es': '¿Se llega caminando?', 'ko': '걸어갈 만해?', 'de': 'Zu Fuß erreichbar?'},
            {'fr': 'Heure du dernier métro', 'ja': '終電は何時？', 'ru': 'Когда последний поезд?', 'es': '¿Último metro hoy?', 'ko': '막차는 몇 시야?', 'de': 'Wann fährt letzte Bahn?'},
            {'fr': 'Vélos en libre-service ?', 'ja': 'シェア自転車は使える？', 'ru': 'Можно ли велопрокат?', 'es': '¿Bicis compartidas?', 'ko': '공유 자전거 가능?', 'de': 'Leihräder nutzen?'},
            {'fr': 'Correspondance longue ?', 'ja': '乗り換えは遠い？', 'ru': 'Долгая ли пересадка?', 'es': '¿Transbordo largo?', 'ko': '환승 거리 멀어?', 'de': 'Wie weit beim Umstieg?'},
        ],
        'food': [
            {'fr': 'Resto halal à côté ?', 'ja': '近くにハラール食？', 'ru': 'Есть халяль рядом?', 'es': '¿Comida halal cerca?', 'ko': '근처 할랄 식당?', 'de': 'Halal-Essen in der Nähe?'},
            {'fr': 'Plats non épicés', 'ja': '辛くない料理はある？', 'ru': 'Неострые блюда есть?', 'es': 'Platos sin picante', 'ko': '안 매운 요리 있어?', 'de': 'Gerichte ohne Schärfe'},
            {'fr': 'Spécialités locales', 'ja': 'ご当地料理のおすすめ', 'ru': 'Местные блюда', 'es': 'Platos locales típicos', 'ko': '현지 특색 음식', 'de': 'Lokale Spezialitäten'},
            {'fr': 'Comment commander ?', 'ja': '注文の仕方は？', 'ru': 'Как заказать еду?', 'es': '¿Cómo pido comida?', 'ko': '주문은 어떻게 해?', 'de': 'Wie bestelle ich Essen?'},
            {'fr': 'Options végétariennes', 'ja': 'ベジタリアン向け料理', 'ru': 'Вегетарианская еда', 'es': 'Opciones vegetarianas', 'ko': '채식 메뉴 뭐 있어?', 'de': 'Vegetarische Optionen'},
            {'fr': 'Quoi au petit-déjeuner ?', 'ja': '朝食のおすすめは？', 'ru': 'Что на завтрак?', 'es': '¿Qué desayunar?', 'ko': '아침 뭐 먹을까?', 'de': 'Tipps fürs Frühstück?'},
            {'fr': 'Livraison possible ?', 'ja': 'デリバリー頼める？', 'ru': 'Можно заказать домой?', 'es': '¿Pido a domicilio?', 'ko': '배달 시킬 수 있어?', 'de': 'Lieferdienst nutzbar?'},
            {'fr': 'Où manger de rue ?', 'ja': '屋台通りはどこ？', 'ru': 'Где уличная еда?', 'es': '¿Dónde comer en calle?', 'ko': '야시장 어디야?', 'de': 'Wo gibt es Streetfood?'},
        ],
        'stay': [
            {'fr': 'Meilleur quartier ?', 'ja': '泊まるおすすめエリア', 'ru': 'Лучший район жилья', 'es': 'Mejor zona para dormir', 'ko': '묵기 좋은 구역', 'de': 'Welches Viertel passt?'},
            {'fr': 'Comment s’enregistrer ?', 'ja': 'チェックイン方法', 'ru': 'Как проходит заселение', 'es': '¿Cómo es el check-in?', 'ko': '체크인 방법', 'de': 'Wie klappt der Check-in?'},
            {'fr': 'Réserver un hôtel', 'ja': 'ホテルの予約方法', 'ru': 'Как забронировать отель', 'es': 'Cómo reservar hotel', 'ko': '호텔 예약 방법', 'de': 'Hotel richtig buchen'},
            {'fr': 'Consigne bagages hôtel ?', 'ja': '荷物預かりはある？', 'ru': 'Можно оставить багаж?', 'es': '¿Guardan equipaje?', 'ko': '짐 보관 가능해?', 'de': 'Gepäck im Hotel lagern?'},
            {'fr': 'Logement chez habitant ?', 'ja': '民宿に泊まれる？', 'ru': 'Можно ли гостевой дом?', 'es': '¿Sirve alojamiento?', 'ko': '민박 이용 가능?', 'de': 'Sind Homestays erlaubt?'},
            {'fr': 'Bagages après départ', 'ja': 'チェックアウト後の荷物', 'ru': 'Багаж после выезда', 'es': 'Equipaje tras salida', 'ko': '체크아웃 후 짐', 'de': 'Gepäck nach Check-out'},
            {'fr': 'Hôtels près aéroport', 'ja': '空港近くのホテル', 'ru': 'Отели у аэропорта', 'es': 'Hoteles en aeropuerto', 'ko': '공항 근처 호텔', 'de': 'Hotels am Flughafen'},
            {'fr': 'Caution à l’hôtel ?', 'ja': 'デポジットは必要？', 'ru': 'Нужен ли залог в отеле', 'es': '¿Piden depósito hotel?', 'ko': '보증금 내야 해?', 'de': 'Kaution im Hotel nötig?'},
        ],
        'sight': [
            {'fr': 'Réservation requise ?', 'ja': '観光地は予約必要？', 'ru': 'Нужна ли бронь?', 'es': '¿Requiere reserva?', 'ko': '예약해야 해?', 'de': 'Buchung vorab nötig?'},
            {'fr': 'Sites gratuits ?', 'ja': '無料の観光地は？', 'ru': 'Какие места бесплатны?', 'es': '¿Sitios gratuitos?', 'ko': '무료 명소 어디?', 'de': 'Welche Orte sind gratis?'},
            {'fr': 'Meilleur moment ?', 'ja': '行くのにベストな時間', 'ru': 'Когда лучше идти?', 'es': 'Mejor hora para ir', 'ko': '언제 가면 좋아?', 'de': 'Beste Besuchszeit'},
            {'fr': 'Durée par visite ?', 'ja': '1か所の滞在時間', 'ru': 'Сколько времени нужно?', 'es': '¿Cuánto por sitio?', 'ko': '한 곳당 소요시간', 'de': 'Wie viel Zeit pro Ort?'},
            {'fr': 'Règles photo sur place', 'ja': '写真撮影のルール', 'ru': 'Правила фотосъёмки', 'es': 'Normas para fotos', 'ko': '사진 촬영 규칙', 'de': 'Fotoregeln vor Ort'},
            {'fr': 'Visites pour enfants ?', 'ja': '子連れ向けスポット', 'ru': 'Места для детей?', 'es': '¿Sitios para niños?', 'ko': '아이와 가기 좋은 곳', 'de': 'Orte für Kinder?'},
            {'fr': 'Passeport requis ?', 'ja': 'パスポートは必要？', 'ru': 'Нужен ли паспорт?', 'es': '¿Llevar pasaporte?', 'ko': '여권 필요해?', 'de': 'Reisepass mitnehmen?'},
            {'fr': 'Où voir vues de nuit ?', 'ja': '夜景のおすすめは？', 'ru': 'Где ночные виды?', 'es': '¿Vistas nocturnas?', 'ko': '야경 명소 어디?', 'de': 'Wo gibt es Nachtblicke?'},
        ],
        'money': [
            {'fr': 'Comment avoir des RMB ?', 'ja': '人民元の両替方法', 'ru': 'Как получить юани?', 'es': '¿Cómo consigo yuanes?', 'ko': '위안화 환전 방법', 'de': 'Wie bekomme ich RMB?'},
            {'fr': 'Cartes étrangères ok ?', 'ja': '海外カード使える？', 'ru': 'Работают ли карты?', 'es': '¿Sirven tarjetas?', 'ko': '해외 카드 돼?', 'de': 'Gehen fremde Karten?'},
            {'fr': 'Où trouver un DAB ?', 'ja': 'ATMはどこにある？', 'ru': 'Где ближайший ATM?', 'es': '¿Dónde hay un ATM?', 'ko': 'ATM 어디 있어?', 'de': 'Wo ist ein Geldautomat?'},
            {'fr': 'Faut-il un pourboire ?', 'ja': 'チップは必要？', 'ru': 'Нужны ли чаевые?', 'es': '¿Se deja propina?', 'ko': '팁 줘야 해?', 'de': 'Ist Trinkgeld üblich?'},
            {'fr': 'Espèces encore utiles ?', 'ja': '現金はまだ必要？', 'ru': 'Нужны ли наличные?', 'es': '¿Se usa efectivo?', 'ko': '현금 필요해?', 'de': 'Brauche ich Bargeld?'},
            {'fr': 'Configurer WeChat Pay', 'ja': 'WeChat Pay設定', 'ru': 'Настроить WeChat Pay', 'es': 'Activar WeChat Pay', 'ko': '위챗페이 설정법', 'de': 'WeChat Pay einrichten'},
            {'fr': 'Budget par jour ?', 'ja': '1日の予算目安', 'ru': 'Бюджет на день', 'es': 'Gasto diario aprox.', 'ko': '하루 예상 경비', 'de': 'Tagesbudget schätzen'},
            {'fr': 'Où voir le taux ?', 'ja': '為替の確認先は？', 'ru': 'Где смотреть курс?', 'es': '¿Dónde ver el cambio?', 'ko': '환율 어디서 봐?', 'de': 'Wo Wechselkurs prüfen?'},
        ],
        'network': [
            {'fr': 'Acheter une carte SIM', 'ja': 'SIMカードの買い方', 'ru': 'Как купить SIM-карту', 'es': 'Cómo comprar una SIM', 'ko': '유심 사는 법', 'de': 'Wie kaufe ich eine SIM?'},
            {'fr': 'Google Maps marche ?', 'ja': 'Googleマップ使える？', 'ru': 'Работает Google Maps?', 'es': '¿Funciona Google Maps?', 'ko': '구글맵 되나?', 'de': 'Geht Google Maps dort?'},
            {'fr': 'Option itinérance ?', 'ja': 'ローミング使える？', 'ru': 'Подходит ли роуминг?', 'es': '¿Sirve el roaming?', 'ko': '로밍 괜찮아?', 'de': 'Ist Roaming sinnvoll?'},
            {'fr': 'Où trouver du WiFi ?', 'ja': '無料WiFiはどこ？', 'ru': 'Где есть WiFi?', 'es': '¿Dónde hay WiFi gratis?', 'ko': '무료 와이파이 어디?', 'de': 'Wo gibt es gratis WLAN?'},
            {'fr': 'Comment marche l’eSIM ?', 'ja': 'eSIMの使い方は？', 'ru': 'Как работает eSIM?', 'es': '¿Cómo va la eSIM?', 'ko': '이심 사용법', 'de': 'Wie funktioniert eSIM?'},
            {'fr': 'Quelle appli carte ?', 'ja': 'おすすめの地図アプリ', 'ru': 'Какую карту выбрать', 'es': 'Qué app de mapas usar', 'ko': '어떤 지도 앱 써?', 'de': 'Welche Karten-App?'},
            {'fr': 'Applis de traduction', 'ja': 'おすすめ翻訳アプリ', 'ru': 'Лучшие переводчики', 'es': 'Apps de traducción', 'ko': '번역 앱 추천', 'de': 'Beste Übersetzer-Apps'},
            {'fr': 'Créer compte WeChat', 'ja': 'WeChat登録方法', 'ru': 'Регистрация в WeChat', 'es': 'Registrarse en WeChat', 'ko': '위챗 가입 방법', 'de': 'WeChat-Konto anlegen'},
        ],
        'entry': [
            {'fr': 'Infos visa officielles', 'ja': '公式ビザ情報の確認先', 'ru': 'Где инфо о визе?', 'es': 'Dónde ver info visado', 'ko': '공식 비자 정보 확인', 'de': 'Offizielle Visainfos'},
            {'fr': 'Quoi remplir à l’entrée', 'ja': '入国時に書く書類', 'ru': 'Что заполнить на въезд', 'es': 'Qué llenar al entrar', 'ko': '입국 시 작성할 것', 'de': 'Was bei Einreise zeigen?'},
            {'fr': 'Documents à apporter', 'ja': '必要な持ち物書類', 'ru': 'Какие документы взять', 'es': 'Qué documentos llevar', 'ko': '챙길 서류는?', 'de': 'Welche Papiere nötig?'},
            {'fr': 'Vérifier sans visa', 'ja': 'ビザ免除の確認先', 'ru': 'Где проверить безвиз', 'es': 'Ver reglas sin visado', 'ko': '무비자 정책 확인', 'de': 'Visafreie Regeln prüfen'},
            {'fr': 'Enregistrer hébergement', 'ja': '宿泊登録の方法', 'ru': 'Регистрация жилья', 'es': 'Registro de estancia', 'ko': '숙소 등록 방법', 'de': 'Unterkunft anmelden'},
            {'fr': 'Règles de transit', 'ja': '乗り継ぎ規則を確認', 'ru': 'Правила транзита', 'es': 'Reglas de tránsito', 'ko': '경유 규정 확인', 'de': 'Transitregeln prüfen'},
            {'fr': 'Validité passeport ?', 'ja': 'パスポート有効期間', 'ru': 'Срок паспорта', 'es': '¿Validez pasaporte?', 'ko': '여권 유효기간 규정', 'de': 'Gültigkeit Reisepass?'},
            {'fr': 'Limites de douane ?', 'ja': '持ち込み可能な物', 'ru': 'Что можно ввозить?', 'es': '¿Qué puedo traer?', 'ko': '반입 가능 물품', 'de': 'Was darf durch den Zoll?'},
        ],
    },
    'missing_info': {
        'arrival_date': [
            {'fr': 'J’arrive le 5 décembre', 'ja': '12月5日に到着予定', 'ru': 'Прилетаю 5 декабря', 'es': 'Llego el 5 de dic.', 'ko': '12월 5일 도착', 'de': 'Ankunft am 5. Dezember'},
            {'fr': 'Dates pas encore fixées', 'ja': '日程はまだ未定', 'ru': 'Даты ещё не выбраны', 'es': 'Fechas aún sin definir', 'ko': '날짜 미정', 'de': 'Datum noch nicht fest'},
        ],
        'days': [
            {'fr': 'Environ 3 jours', 'ja': 'だいたい3日間', 'ru': 'Около 3 дней', 'es': 'Unos 3 días', 'ko': '약 3일 정도', 'de': 'Etwa 3 Tage'},
            {'fr': 'Durée pas encore fixée', 'ja': '日数はまだ未定', 'ru': 'Срок ещё не решил', 'es': 'Aún no sé cuántos días', 'ko': '며칠일지 미정', 'de': 'Dauer noch offen'},
        ],
        'party': [
            {'fr': 'Je voyage seul(e)', 'ja': '一人旅です', 'ru': 'Еду один', 'es': 'Viajo solo', 'ko': '혼자 여행해요', 'de': 'Ich reise allein'},
            {'fr': 'Nous sommes deux', 'ja': '二人で旅行', 'ru': 'Нас двое', 'es': 'Somos dos', 'ko': '둘이서 여행해요', 'de': 'Wir sind zu zweit'},
        ],
        'budget': [
            {'fr': 'Budget moyen', 'ja': '予算は中くらい', 'ru': 'Средний бюджет', 'es': 'Presupuesto medio', 'ko': '예산은 중간', 'de': 'Mittleres Budget'},
            {'fr': 'Plutôt économique', 'ja': '節約したい', 'ru': 'Бюджетный вариант', 'es': 'Bajo presupuesto', 'ko': '아끼고 싶어요', 'de': 'Eher sparsam reisen'},
        ],
        'city': [
            {'fr': 'Pékin d’abord', 'ja': 'まず北京から', 'ru': 'Сначала Пекин', 'es': 'Primero Pekín', 'ko': '베이징 먼저', 'de': 'Zuerst nach Peking'},
            {'fr': 'Shanghai d’abord', 'ja': 'まず上海から', 'ru': 'Сначала Шанхай', 'es': 'Primero Shanghái', 'ko': '상하이 먼저', 'de': 'Zuerst nach Shanghai'},
        ],
        'interests': [
            {'fr': 'Histoire et culture', 'ja': '歴史と文化が好き', 'ru': 'История и культура', 'es': 'Historia y cultura', 'ko': '역사와 문화', 'de': 'Geschichte & Kultur'},
            {'fr': 'Découvrir la cuisine', 'ja': 'グルメを楽しみたい', 'ru': 'Люблю местную еду', 'es': 'Probar comida local', 'ko': '현지 음식 좋아함', 'de': 'Lokales Essen probieren'},
        ],
    },
}


def pick_row(base_row, i18n_row, locale):
    """Pick a chip label from base {'zh', 'en'} + i18n 5-locale rows, gated by CJ_I18N_7LANG."""
    from cj_api.i18n_locales import i18n_7lang_enabled, normalize_locale
    if not i18n_7lang_enabled():
        return base_row['zh' if locale == 'zh' else 'en']
    code = normalize_locale(locale)
    if code in base_row:
        return base_row[code]
    return i18n_row.get(code, base_row['en'])


def validate_i18n(table_i18n=None):
    """Validate TABLE_I18N mirrors TABLE with 1..24-char single-line unique labels per group and locale."""
    table_i18n = TABLE_I18N if table_i18n is None else table_i18n
    if type(table_i18n) is not dict or set(table_i18n) != {'topics', 'missing_info'}:
        raise ValueError('i18n chip table needs exactly topics and missing_info')
    for key, names in (('topics', TOPICS), ('missing_info', GROUPS)):
        groups = table_i18n[key]
        if type(groups) is not dict or set(groups) != set(names):
            raise ValueError(f'{key} must have exactly {sorted(names)}')
        for name, rows in groups.items():
            if type(rows) is not list or len(rows) != len(TABLE[key][name]):
                raise ValueError(f'{key}.{name} row count must match TABLE')
            seen = set()
            for row in rows:
                if type(row) is not dict or set(row) != set(EXTRA_LOCALES):
                    raise ValueError(f'{key}.{name} row needs exactly {sorted(EXTRA_LOCALES)}')
                for lang, text in row.items():
                    if (type(text) is not str or text != ' '.join(text.split())
                            or not 1 <= len(text) <= LIMIT_I18N[lang]
                            or any(ord(c) < 32 or 127 <= ord(c) < 160 for c in text)):
                        raise ValueError(f'{key}.{name} {lang} label is not a single short line: {text!r}')
                    if (lang, text) in seen:
                        raise ValueError(f'{key}.{name} repeats {text!r}')
                    seen.add((lang, text))
    return True


def validate(table=None):
    """Raise ValueError when the table breaks its own rules; used by the tests and a table review."""
    table = TABLE if table is None else table
    if type(table) is not dict or set(table) != {'topics', 'missing_info'}:
        raise ValueError('chip table needs exactly topics and missing_info')
    for key, names, minimum in (('topics', TOPICS, MIN_PER_TOPIC), ('missing_info', GROUPS, 2)):
        groups = table[key]
        if type(groups) is not dict or set(groups) != set(names):
            raise ValueError(f'{key} must have exactly {sorted(names)}')
        for name, rows in groups.items():
            if type(rows) is not list or len(rows) < minimum:
                raise ValueError(f'{key}.{name} needs at least {minimum} rows')
            seen = set()
            for row in rows:
                if type(row) is not dict or set(row) != {'zh', 'en'}:
                    raise ValueError(f'{key}.{name} row needs zh and en')
                for lang, text in row.items():
                    if (type(text) is not str or text != ' '.join(text.split()) or not 1 <= len(text) <= LIMIT[lang]
                            or any(ord(c) < 32 or 127 <= ord(c) < 160 for c in text)):
                        raise ValueError(f'{key}.{name} {lang} label is not a single short line: {text!r}')
                    if (lang, text) in seen:
                        raise ValueError(f'{key}.{name} repeats {text!r}')
                    seen.add((lang, text))
    return True
