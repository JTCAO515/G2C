import Foundation

/// Popular routes (JT 2026-11-25): Beijing 3 days and Shanghai 2 days first; Xi'an and Chengdu follow.
/// Written by hand across all 8 supported languages: well-known public places, suggested times, general reminders only.
/// No prices, no live information and no travel times. Every place carries the Chinese address and GCJ-02
/// point G2C - S checked with Gaode (M4 item 18, ids bj-001…, sh-001…), so taxi and the driver card work.
enum LioRoadbookTemplates {
    static func all(_ language: LioLanguage) -> [LioRoadbook] {
        [beijing(language), shanghai(language)]
    }

    /// Checked by G2C - S with Gaode on 2026-11-25 (roadbook-template-places.chosen.json): address, latitude,
    /// longitude (GCJ-02). An address that was only a district has the place name added for the driver.
    static let checked: [String: (address: String, latitude: Double, longitude: Double)] = [
        "bj-001": ("东长安街", 39.903182, 116.397755),
        "bj-002": ("景山前街4号", 39.917839, 116.397029),
        "bj-003": ("景山西街44号", 39.925875, 116.396551),
        "bj-004": ("东城区王府井大街", 39.916176, 116.411122),
        "bj-005": ("渤海镇慕田峪村", 40.431668, 116.565052),
        "bj-006": ("东直门大街5-11号", 39.941746, 116.424768),
        "bj-007": ("天坛东里甲1号", 39.881913, 116.410829),
        "bj-008": ("交道口街道南大街(南锣鼓巷地铁站E西北口旁)", 39.937182, 116.402394),
        "bj-009": ("地安门西大街49号", 39.941893, 116.385121),
        "bj-010": ("钟楼湾胡同临字9号(什刹海地铁站A2西北口步行240米)", 39.940781, 116.395937),
        "bj-011": ("东城区王府井", 39.908966, 116.412422),
        "bj-012": ("东城区东四", 39.929562, 116.425171),
        "sh-001": ("福佑路168号", 31.227714, 121.492497),
        "sh-002": ("黄浦区城隍庙", 31.224865, 121.493520),
        "sh-003": ("南京东路558号", 31.235983, 121.479494),
        "sh-004": ("中山东二路1号", 31.233516, 121.492127),
        "sh-005": ("人民大道201号", 31.228231, 121.475480),
        "sh-006": ("徐汇区武康路", 31.209252, 121.440627),
        "sh-007": ("太仓路181弄6-15号", 31.220351, 121.474491),
        "sh-008": ("浦东新区陆家嘴", 31.237015, 121.502500),
        "sh-009": ("黄浦区人民广场", 31.228818, 121.475233),
    ]

    private struct Copy {
        let zh: String
        let en: String
        let fr: String
        let ja: String
        let ru: String
        let es: String
        let ko: String
        let de: String

        func resolve(_ language: LioLanguage) -> String {
            LioTripLocaleCopy.pick(language, en: en, zh: zh, fr: fr, ja: ja, ru: ru, es: es, ko: ko, de: de)
        }
    }

    private struct Spot {
        let id: String
        let zh: String
        let en: String
        let kind: LioRichItinerary.Kind
        let time: String
        let text: Copy
        let note: Copy
        let tip: Copy?
    }

    private static func book(
        _ id: String,
        city: LioRoadbook.City,
        title: Copy,
        days: [(theme: Copy, area: Copy, spots: [Spot])],
        lodging: Copy,
        hotels: [(String, String, String)],
        _ language: LioLanguage
    ) -> LioRoadbook {
        func place(_ id: String, _ zh: String, _ en: String) -> LioRichItinerary.Place {
            guard let checked = checked[id] else {
                return .init(nameZH: zh, nameEN: en, address: nil, matched: false, point: nil)
            }
            return .init(
                nameZH: zh,
                nameEN: en,
                address: checked.address,
                matched: true,
                point: .init(latitude: checked.latitude, longitude: checked.longitude)
            )
        }
        let builtDays = days.enumerated().map { offset, day in
            let stops = day.spots.map { spot in
                LioRichItinerary.Stop(
                    id: spot.id,
                    kind: spot.kind,
                    text: spot.text.resolve(language),
                    time: spot.time,
                    place: place(spot.id, spot.zh, spot.en),
                    note: spot.note.resolve(language),
                    tip: spot.tip?.resolve(language)
                )
            }
            // No legs: travel between stops is not estimated for a route nobody has planned yet.
            return LioRichItinerary.Day(
                number: offset + 1,
                date: nil,
                theme: day.theme.resolve(language),
                area: day.area.resolve(language),
                stops: stops,
                legs: []
            )
        }
        let itinerary = LioRichItinerary(
            title: title.resolve(language),
            undated: true,
            days: builtDays,
            lodgingArea: lodging.resolve(language),
            hotels: hotels.map { .init(id: $0.0, place: place($0.0, $0.1, $0.2), note: nil) }
        )
        return LioRoadbook(
            id: id,
            source: .template,
            city: city,
            createdAt: Date(timeIntervalSince1970: 0),
            itinerary: itinerary
        )
    }

    static func beijing(_ language: LioLanguage) -> LioRoadbook {
        let security = Copy(
            zh: "需提前实名预约，进入时安检，带好护照。",
            en: "Book ahead with your passport; there is a security check at the entrance.",
            fr: "Réservez à l’avance avec votre passeport ; contrôle de sécurité à l’entrée.",
            ja: "パスポートで事前実名予約が必要です。入場時に保安検査があります。",
            ru: "Бронируйте заранее по паспорту; на входе действует досмотр.",
            es: "Reserva con antelación usando tu pasaporte; hay control de seguridad en la entrada.",
            ko: "여권으로 사전 실명 예약이 필요하며 입장 시 보안 검색이 있습니다.",
            de: "Vorab mit Reisepass reservieren; am Eingang gibt es eine Sicherheitskontrolle."
        )
        return book(
            "template.beijing-3d",
            city: .init(nameZH: "北京", nameEN: "Beijing"),
            title: Copy(
                zh: "北京三日经典路线",
                en: "Three classic days in Beijing",
                fr: "Trois jours classiques à Pékin",
                ja: "北京 定番3日間コース",
                ru: "Три классических дня в Пекине",
                es: "Tres días clásicos en Pekín",
                ko: "베이징 클래식 3일 코스",
                de: "Drei klassische Tage in Peking"
            ),
            days: [
                (
                    theme: Copy(
                        zh: "皇城中轴",
                        en: "The imperial axis",
                        fr: "L’axe impérial",
                        ja: "皇城の中軸線",
                        ru: "Императорская ось",
                        es: "El eje imperial",
                        ko: "황성 중축선",
                        de: "Die Kaiserachse"
                    ),
                    area: Copy(
                        zh: "东城区",
                        en: "Dongcheng",
                        fr: "Dongcheng",
                        ja: "東城区",
                        ru: "Дунчэн",
                        es: "Dongcheng",
                        ko: "둥청구",
                        de: "Dongcheng"
                    ),
                    spots: [
                        Spot(
                            id: "bj-001", zh: "天安门广场", en: "Tian'anmen Square", kind: .sight, time: "08:30",
                            text: Copy(
                                zh: "从广场走到天安门城楼前。",
                                en: "Walk the square up to Tian'anmen Gate.",
                                fr: "Traversez la place jusqu’à la porte Tian’anmen.",
                                ja: "広場から天安門楼前まで歩きます。",
                                ru: "Пройдите по площади к воротам Тяньаньмэнь.",
                                es: "Camina por la plaza hasta la Puerta de Tiananmén.",
                                ko: "광장에서 톈안먼 성루 앞까지 걸어갑니다.",
                                de: "Über den Platz bis zum Tian’anmen-Tor spazieren."
                            ),
                            note: Copy(
                                zh: "约 1 小时",
                                en: "About 1 hour",
                                fr: "Environ 1 heure",
                                ja: "約1時間",
                                ru: "Около 1 часа",
                                es: "Unos 60 minutos",
                                ko: "약 1시간",
                                de: "Etwa 1 Stunde"
                            ),
                            tip: security
                        ),
                        Spot(
                            id: "bj-002", zh: "故宫博物院", en: "Palace Museum", kind: .sight, time: "09:45",
                            text: Copy(
                                zh: "由南向北看大殿、院落和御花园。",
                                en: "Halls, courtyards and the imperial garden, from south to north.",
                                fr: "Pavillons, cours et jardin impérial, du sud au nord.",
                                ja: "南から北へ大殿・中庭・御花園をめぐります。",
                                ru: "Павильоны, дворы и императорский сад с юга на север.",
                                es: "Salones, patios y jardín imperial, de sur a norte.",
                                ko: "남쪽에서 북쪽으로 전각과 중정, 어화원을 둘러봅니다.",
                                de: "Hallen, Höfe und der kaiserliche Garten von Süden nach Norden."
                            ),
                            note: Copy(
                                zh: "约 3 小时",
                                en: "About 3 hours",
                                fr: "Environ 3 heures",
                                ja: "約3時間",
                                ru: "Около 3 часов",
                                es: "Unas 3 horas",
                                ko: "약 3시간",
                                de: "Etwa 3 Stunden"
                            ),
                            tip: Copy(
                                zh: "需提前实名预约，通常周一闭馆。",
                                en: "Book ahead with your passport; usually closed on Mondays.",
                                fr: "Réservez à l’avance avec votre passeport ; généralement fermé le lundi.",
                                ja: "パスポートで事前実名予約が必要です。通常は月曜休館です。",
                                ru: "Бронируйте заранее по паспорту; обычно закрыто по понедельникам.",
                                es: "Reserva con antelación usando tu pasaporte; suele cerrar los lunes.",
                                ko: "여권으로 사전 실명 예약이 필요하며 보통 월요일 휴관입니다.",
                                de: "Vorab mit Reisepass reservieren; montags meist geschlossen."
                            )
                        ),
                        Spot(
                            id: "bj-003", zh: "景山公园", en: "Jingshan Park", kind: .sight, time: "14:30",
                            text: Copy(
                                zh: "登上万春亭，俯瞰故宫全景。",
                                en: "Climb to Wanchun Pavilion for the view over the Forbidden City.",
                                fr: "Montez au pavillon Wanchun pour admirer la vue sur la Cité interdite.",
                                ja: "万春亭に上り、故宮の全景を一望します。",
                                ru: "Поднимитесь к павильону Ваньчунь ради панорамы Запретного города.",
                                es: "Sube al pabellón Wanchun para contemplar la Ciudad Prohibida.",
                                ko: "만춘정에 올라 자금성 전경을 내려다봅니다.",
                                de: "Zum Wanchun-Pavillon hinaufsteigen für den Blick über die Verbotene Stadt."
                            ),
                            note: Copy(
                                zh: "约 1 小时",
                                en: "About 1 hour",
                                fr: "Environ 1 heure",
                                ja: "約1時間",
                                ru: "Около 1 часа",
                                es: "Unos 60 minutos",
                                ko: "약 1시간",
                                de: "Etwa 1 Stunde"
                            ),
                            tip: nil
                        ),
                        Spot(
                            id: "bj-004", zh: "王府井大街", en: "Wangfujing Street", kind: .meal, time: "18:30",
                            text: Copy(
                                zh: "晚饭和夜间散步。",
                                en: "Dinner and an evening walk.",
                                fr: "Dîner et promenade en soirée.",
                                ja: "夕食と夜の散策。",
                                ru: "Ужин и вечерняя прогулка.",
                                es: "Cena y paseo nocturno.",
                                ko: "저녁 식사와 야간 산책.",
                                de: "Abendessen und Abendspaziergang."
                            ),
                            note: Copy(
                                zh: "约 2 小时",
                                en: "About 2 hours",
                                fr: "Environ 2 heures",
                                ja: "約2時間",
                                ru: "Около 2 часов",
                                es: "Unas 2 horas",
                                ko: "약 2시간",
                                de: "Etwa 2 Stunden"
                            ),
                            tip: nil
                        ),
                    ]
                ),
                (
                    theme: Copy(
                        zh: "长城一日",
                        en: "A day on the Great Wall",
                        fr: "Une journée sur la Grande Muraille",
                        ja: "万里の長城 一日コース",
                        ru: "День на Великой стене",
                        es: "Un día en la Gran Muralla",
                        ko: "만리장성 하루 코스",
                        de: "Ein Tag an der Großen Mauer"
                    ),
                    area: Copy(
                        zh: "怀柔区",
                        en: "Huairou",
                        fr: "Huairou",
                        ja: "懐柔区",
                        ru: "Хуайжоу",
                        es: "Huairou",
                        ko: "화이러우구",
                        de: "Huairou"
                    ),
                    spots: [
                        Spot(
                            id: "bj-005", zh: "慕田峪长城", en: "Mutianyu Great Wall", kind: .sight, time: "08:00",
                            text: Copy(
                                zh: "修复完好的一段长城，可坐缆车上下。",
                                en: "A restored section; cable cars go up and down.",
                                fr: "Une section restaurée ; des télécabines assurent la montée et la descente.",
                                ja: "よく整備された区間で、ロープウェイで往復できます。",
                                ru: "Отреставрированный участок; вверх и вниз ходит канатная дорога.",
                                es: "Una sección restaurada; hay teleférico de subida y bajada.",
                                ko: "잘 복원된 구간으로 케이블카를 타고 오르내릴 수 있습니다.",
                                de: "Ein gut restaurierter Abschnitt mit Seilbahn für Hin- und Rückfahrt."
                            ),
                            note: Copy(
                                zh: "约 4 小时，不含往返市区",
                                en: "About 4 hours, plus the ride from the city",
                                fr: "Environ 4 heures, hors trajet depuis le centre",
                                ja: "約4時間（市内からの往復時間は別）",
                                ru: "Около 4 часов без учёта дороги из города",
                                es: "Unas 4 horas, sin contar el trayecto desde la ciudad",
                                ko: "약 4시간(시내 왕복 이동 시간 별도)",
                                de: "Etwa 4 Stunden zuzüglich Fahrt aus der Stadt"
                            ),
                            tip: Copy(
                                zh: "出发前确认往返交通和缆车开放情况。",
                                en: "Arrange the ride back and check the cable car before you go.",
                                fr: "Prévoyez le trajet retour et vérifiez l’ouverture du téléphérique avant de partir.",
                                ja: "出発前に往復の交通手段とロープウェイの営業状況を確認してください。",
                                ru: "Заранее продумайте обратную дорогу и проверьте работу канатной дороги.",
                                es: "Organiza el regreso y revisa el estado del teleférico antes de salir.",
                                ko: "출발 전 왕복 교통편과 케이블카 운영 여부를 확인하세요.",
                                de: "Rückfahrt vorab planen und Seilbahnbetrieb vor der Abfahrt prüfen."
                            )
                        ),
                        Spot(
                            id: "bj-006", zh: "簋街", en: "Guijie Food Street", kind: .meal, time: "18:30",
                            text: Copy(
                                zh: "回城后在灯笼街吃晚饭。",
                                en: "Dinner back in town on the lantern-lit food street.",
                                fr: "Dîner de retour en ville dans la rue gastronomique éclairée de lanternes.",
                                ja: "市内へ戻り、提灯の並ぶグルメ通りで夕食。",
                                ru: "Ужин после возвращения в город на улице с фонарями и ресторанами.",
                                es: "Cena al volver a la ciudad en la calle gastronómica iluminada con farolillos.",
                                ko: "시내로 돌아와 홍등이 빛나는 먹자골목에서 저녁 식사.",
                                de: "Zurück in der Stadt Abendessen in der laternengesäumten Restaurantstraße."
                            ),
                            note: Copy(
                                zh: "约 1.5 小时",
                                en: "About 1.5 hours",
                                fr: "Environ 1 h 30",
                                ja: "約1.5時間",
                                ru: "Около 1,5 часа",
                                es: "Alrededor de 1,5 horas",
                                ko: "약 1.5시간",
                                de: "Etwa 1,5 Stunden"
                            ),
                            tip: nil
                        ),
                    ]
                ),
                (
                    theme: Copy(
                        zh: "天坛与胡同",
                        en: "Temples and hutongs",
                        fr: "Temples et hutongs",
                        ja: "天壇と胡同さんぽ",
                        ru: "Храмы и хутуны",
                        es: "Templos y hutongs",
                        ko: "천단과 후통 산책",
                        de: "Tempel und Hutongs"
                    ),
                    area: Copy(
                        zh: "东城区、西城区",
                        en: "Dongcheng and Xicheng",
                        fr: "Dongcheng et Xicheng",
                        ja: "東城区・西城区",
                        ru: "Дунчэн и Сичэн",
                        es: "Dongcheng y Xicheng",
                        ko: "둥청구·시청구",
                        de: "Dongcheng und Xicheng"
                    ),
                    spots: [
                        Spot(
                            id: "bj-007", zh: "天坛公园", en: "Temple of Heaven", kind: .sight, time: "08:30",
                            text: Copy(
                                zh: "看晨练和祈年殿。",
                                en: "Morning exercises in the park and the Hall of Prayer.",
                                fr: "Exercices matinaux dans le parc et salle des Prières.",
                                ja: "公園での朝の運動と祈年殿を見学します。",
                                ru: "Утренняя гимнастика в парке и Зал молитвы о хорошем урожае.",
                                es: "Ejercicios matinales en el parque y el Salón de la Oración.",
                                ko: "공원 아침 풍경과 기년전을 둘러봅니다.",
                                de: "Morgengymnastik im Park und die Halle des Erntegebets."
                            ),
                            note: Copy(
                                zh: "约 2 小时",
                                en: "About 2 hours",
                                fr: "Environ 2 heures",
                                ja: "約2時間",
                                ru: "Около 2 часов",
                                es: "Unas 2 horas",
                                ko: "약 2시간",
                                de: "Etwa 2 Stunden"
                            ),
                            tip: nil
                        ),
                        Spot(
                            id: "bj-008", zh: "南锣鼓巷", en: "Nanluoguxiang", kind: .freeTime, time: "13:00",
                            text: Copy(
                                zh: "逛胡同，吃午饭。",
                                en: "Hutong lanes and lunch.",
                                fr: "Ruelles de hutongs et déjeuner.",
                                ja: "胡同を散策しながら昼食。",
                                ru: "Прогулка по хутунам и обед.",
                                es: "Callejones de hutongs y almuerzo.",
                                ko: "후통 골목 산책과 점심 식사.",
                                de: "Hutong-Gassen und Mittagessen."
                            ),
                            note: Copy(
                                zh: "约 1.5 小时",
                                en: "About 1.5 hours",
                                fr: "Environ 1 h 30",
                                ja: "約1.5時間",
                                ru: "Около 1,5 часа",
                                es: "Alrededor de 1,5 horas",
                                ko: "약 1.5시간",
                                de: "Etwa 1,5 Stunden"
                            ),
                            tip: nil
                        ),
                        Spot(
                            id: "bj-010", zh: "鼓楼", en: "Drum Tower", kind: .sight, time: "15:00",
                            text: Copy(
                                zh: "登楼看老城屋顶。",
                                en: "Climb for the view over the old city's rooftops.",
                                fr: "Montez admirer les toits de la vieille ville.",
                                ja: "楼上から旧市街の屋根並みを望みます。",
                                ru: "Поднимитесь, чтобы увидеть крыши старого города.",
                                es: "Sube para ver los tejados del casco antiguo.",
                                ko: "누각에 올라 옛 시가지의 지붕 풍경을 봅니다.",
                                de: "Hinaufsteigen für den Blick über die Dächer der Altstadt."
                            ),
                            note: Copy(
                                zh: "约 1 小时",
                                en: "About 1 hour",
                                fr: "Environ 1 heure",
                                ja: "約1時間",
                                ru: "Около 1 часа",
                                es: "Unos 60 minutos",
                                ko: "약 1시간",
                                de: "Etwa 1 Stunde"
                            ),
                            tip: Copy(
                                zh: "登楼可能要预约，傍晚前停止售票。",
                                en: "Climbing may require a booking; ticket sales stop before evening.",
                                fr: "La montée peut demander une réservation ; la billetterie ferme avant le soir.",
                                ja: "登楼には予約が必要な場合があり、夕方前に受付が終了します。",
                                ru: "Для подъёма может потребоваться бронь; билеты перестают продавать до вечера.",
                                es: "Subir puede requerir reserva; la venta termina antes del anochecer.",
                                ko: "입장에 예약이 필요할 수 있으며 해 질 녘 전에 매표가 마감됩니다.",
                                de: "Für den Aufstieg kann eine Reservierung nötig sein; die Kasse schließt vor dem Abend."
                            )
                        ),
                        Spot(
                            id: "bj-009", zh: "什刹海", en: "Shichahai", kind: .sight, time: "16:30",
                            text: Copy(
                                zh: "沿后海散步，看老北京胡同人家。",
                                en: "Walk around Houhai lake past old courtyard homes.",
                                fr: "Promenade autour du lac Houhai le long des maisons à cour.",
                                ja: "後海沿いを歩き、古い四合院の街並みを楽しみます。",
                                ru: "Прогулка вокруг озера Хоухай мимо старых дворов-сыхэюань.",
                                es: "Paseo junto al lago Houhai entre antiguas casas con patio.",
                                ko: "허우하이 호수를 따라 걸으며 오래된 골목과 사합원을 봅니다.",
                                de: "Spaziergang am Houhai-See vorbei an historischen Hofhäusern."
                            ),
                            note: Copy(
                                zh: "约 1.5 小时",
                                en: "About 1.5 hours",
                                fr: "Environ 1 h 30",
                                ja: "約1.5時間",
                                ru: "Около 1,5 часа",
                                es: "Alrededor de 1,5 horas",
                                ko: "약 1.5시간",
                                de: "Etwa 1,5 Stunden"
                            ),
                            tip: nil
                        ),
                    ]
                ),
            ],
            lodging: Copy(
                zh: "住王府井或东四一带，地铁方便，步行可到故宫和胡同。",
                en: "Stay around Wangfujing or Dongsi: easy metro and a walk to the palace and hutongs.",
                fr: "Logez près de Wangfujing ou Dongsi : métro pratique et accès à pied au palais et aux hutongs.",
                ja: "王府井や東四エリアが便利です。地下鉄が使いやすく、故宮や胡同にも歩いて行けます。",
                ru: "Удобно остановиться у Ванфуцзин или Дунсы: рядом метро, пешком до дворца и хутунов.",
                es: "Alójate cerca de Wangfujing o Dongsi: buen metro y paseo a pie hasta el palacio y los hutongs.",
                ko: "왕푸징이나 둥쓰 일대가 편리합니다. 지하철 이용이 쉽고 자금성과 후통까지 걸어갈 수 있습니다.",
                de: "Rund um Wangfujing oder Dongsi übernachten: gute U-Bahn-Anbindung und zu Fuß zum Palast und in die Hutongs."
            ),
            hotels: [("bj-011", "王府井", "Wangfujing area"), ("bj-012", "东四", "Dongsi area")],
            language
        )
    }

    static func shanghai(_ language: LioLanguage) -> LioRoadbook {
        book(
            "template.shanghai-2d",
            city: .init(nameZH: "上海", nameEN: "Shanghai"),
            title: Copy(
                zh: "上海两日经典路线",
                en: "Two classic days in Shanghai",
                fr: "Deux jours classiques à Shanghai",
                ja: "上海 定番2日間コース",
                ru: "Два классических дня в Шанхае",
                es: "Dos días clásicos en Shanghái",
                ko: "상하이 클래식 2일 코스",
                de: "Zwei klassische Tage in Shanghai"
            ),
            days: [
                (
                    theme: Copy(
                        zh: "老城厢与外滩",
                        en: "Old town and the Bund",
                        fr: "Vieille ville et le Bund",
                        ja: "旧市街と外灘",
                        ru: "Старый город и набережная Вайтань",
                        es: "Casco antiguo y el Bund",
                        ko: "옛 시가지와 와이탄",
                        de: "Altstadt und Bund"
                    ),
                    area: Copy(
                        zh: "黄浦区",
                        en: "Huangpu",
                        fr: "Huangpu",
                        ja: "黄浦区",
                        ru: "Хуанпу",
                        es: "Huangpu",
                        ko: "황푸구",
                        de: "Huangpu"
                    ),
                    spots: [
                        Spot(
                            id: "sh-001", zh: "豫园", en: "Yu Garden", kind: .sight, time: "09:00",
                            text: Copy(
                                zh: "明代园林，亭台假山。",
                                en: "A Ming-dynasty garden of pavilions and rockeries.",
                                fr: "Un jardin de la dynastie Ming entre pavillons et rocailles.",
                                ja: "東屋と築山が美しい明代の古典庭園。",
                                ru: "Сад эпохи Мин с павильонами и искусственными скалами.",
                                es: "Un jardín de la dinastía Ming con pabellones y rocallas.",
                                ko: "정자와 가산이 어우러진 명나라 시대 정원.",
                                de: "Ein Garten aus der Ming-Zeit mit Pavillons und Felslandschaften."
                            ),
                            note: Copy(
                                zh: "约 1.5 小时",
                                en: "About 1.5 hours",
                                fr: "Environ 1 h 30",
                                ja: "約1.5時間",
                                ru: "Около 1,5 часа",
                                es: "Alrededor de 1,5 horas",
                                ko: "약 1.5시간",
                                de: "Etwa 1,5 Stunden"
                            ),
                            tip: Copy(
                                zh: "周末和节假日人多，建议早到；除节假日外通常周一闭园。",
                                en: "Busy at weekends and holidays; arrive early. Usually closed on Mondays except public holidays.",
                                fr: "Affluence le week-end et les jours fériés : venez tôt. Généralement fermé le lundi hors jours fériés.",
                                ja: "週末や祝日は混み合うため早めの来園がおすすめです。祝日を除き通常は月曜休園です。",
                                ru: "Много людей по выходным и праздникам — приходите пораньше. Обычно закрыт по понедельникам, кроме праздников.",
                                es: "Mucha afluencia fines de semana y festivos; llega temprano. Suele cerrar los lunes salvo festivos.",
                                ko: "주말과 공휴일에는 붐비므로 일찍 도착하세요. 공휴일을 제외하고 보통 월요일 휴원입니다.",
                                de: "An Wochenenden und Feiertagen viel Betrieb – früh kommen. Außer an Feiertagen montags meist geschlossen."
                            )
                        ),
                        Spot(
                            id: "sh-002", zh: "城隍庙", en: "City God Temple", kind: .meal, time: "11:30",
                            text: Copy(
                                zh: "在老街吃小笼包等小吃。",
                                en: "Soup dumplings and snacks in the old streets.",
                                fr: "Raviolis au bouillon et en-cas dans les rues anciennes.",
                                ja: "旧市街で小籠包などの食べ歩き。",
                                ru: "Сяолунбао и уличные закуски в старых переулках.",
                                es: "Dumplings con caldo y bocados en las calles antiguas.",
                                ko: "옛 거리에서 샤오룽바오와 현지 간식 즐기기.",
                                de: "Suppendumplings und Snacks in den Altstadtgassen."
                            ),
                            note: Copy(
                                zh: "约 1 小时",
                                en: "About 1 hour",
                                fr: "Environ 1 heure",
                                ja: "約1時間",
                                ru: "Около 1 часа",
                                es: "Unos 60 minutos",
                                ko: "약 1시간",
                                de: "Etwa 1 Stunde"
                            ),
                            tip: nil
                        ),
                        Spot(
                            id: "sh-003", zh: "南京路步行街", en: "Nanjing Road Pedestrian Street", kind: .freeTime, time: "14:30",
                            text: Copy(
                                zh: "逛老字号和商场。",
                                en: "Old shops and department stores.",
                                fr: "Boutiques historiques et grands magasins.",
                                ja: "老舗や百貨店をぶらり散策。",
                                ru: "Старинные магазины и универмаги.",
                                es: "Tiendas tradicionales y grandes almacenes.",
                                ko: "오래된 상점과 백화점 구경.",
                                de: "Traditionsgeschäfte und Kaufhäuser."
                            ),
                            note: Copy(
                                zh: "约 2 小时",
                                en: "About 2 hours",
                                fr: "Environ 2 heures",
                                ja: "約2時間",
                                ru: "Около 2 часов",
                                es: "Unas 2 horas",
                                ko: "약 2시간",
                                de: "Etwa 2 Stunden"
                            ),
                            tip: nil
                        ),
                        Spot(
                            id: "sh-004", zh: "外滩", en: "The Bund", kind: .sight, time: "18:00",
                            text: Copy(
                                zh: "沿江散步，看对岸陆家嘴夜景。",
                                en: "Walk the riverfront and watch Lujiazui light up across the river.",
                                fr: "Promenade le long du fleuve face aux lumières de Lujiazui.",
                                ja: "川沿いを歩き、対岸の陸家嘴の夜景を眺めます。",
                                ru: "Прогулка вдоль реки с видом на огни Луцзяцзуй на другом берегу.",
                                es: "Paseo por la ribera contemplando las luces de Lujiazui al otro lado.",
                                ko: "강변을 따라 걸으며 건너편 루자쭈이 야경을 감상합니다.",
                                de: "Am Flussufer entlangspazieren und die beleuchtete Skyline von Lujiazui betrachten."
                            ),
                            note: Copy(
                                zh: "约 1.5 小时",
                                en: "About 1.5 hours",
                                fr: "Environ 1 h 30",
                                ja: "約1.5時間",
                                ru: "Около 1,5 часа",
                                es: "Alrededor de 1,5 horas",
                                ko: "약 1.5시간",
                                de: "Etwa 1,5 Stunden"
                            ),
                            tip: nil
                        ),
                    ]
                ),
                (
                    theme: Copy(
                        zh: "博物馆与梧桐街区",
                        en: "Museums and leafy streets",
                        fr: "Musées et avenues arborées",
                        ja: "博物館とプラタナスの街並み",
                        ru: "Музеи и тенистые улицы",
                        es: "Museos y calles arboladas",
                        ko: "박물관과 가로수 거리",
                        de: "Museen und Platanenalleen"
                    ),
                    area: Copy(
                        zh: "黄浦区、徐汇区、浦东新区",
                        en: "Huangpu, Xuhui and Pudong",
                        fr: "Huangpu, Xuhui et Pudong",
                        ja: "黄浦区・徐匯区・浦東新区",
                        ru: "Хуанпу, Сюйхуэй и Пудун",
                        es: "Huangpu, Xuhui y Pudong",
                        ko: "황푸구·쉬후이구·푸둥신구",
                        de: "Huangpu, Xuhui und Pudong"
                    ),
                    spots: [
                        Spot(
                            id: "sh-005", zh: "上海博物馆", en: "Shanghai Museum", kind: .sight, time: "09:30",
                            text: Copy(
                                zh: "青铜器、陶瓷和书画。",
                                en: "Bronzes, ceramics and painting.",
                                fr: "Bronzes, céramiques et calligraphie-peinture.",
                                ja: "青銅器・陶磁器・書画の展示。",
                                ru: "Бронза, керамика и живопись.",
                                es: "Bronces, cerámica y pintura.",
                                ko: "청동기, 도자기, 서화 전시.",
                                de: "Bronzen, Keramik und Malerei."
                            ),
                            note: Copy(
                                zh: "约 2.5 小时",
                                en: "About 2.5 hours",
                                fr: "Environ 2 h 30",
                                ja: "約2.5時間",
                                ru: "Около 2,5 часа",
                                es: "Unas 2,5 horas",
                                ko: "약 2.5시간",
                                de: "Etwa 2,5 Stunden"
                            ),
                            tip: Copy(
                                zh: "节假日和特展期间通常要预约，周一闭馆。",
                                en: "Booking is usually required on holidays and for special shows; closed on Mondays.",
                                fr: "Réservation souvent requise les jours fériés et pour les expositions temporaires ; fermé le lundi.",
                                ja: "祝日や特別展は予約が必要な場合が多く、月曜は休館です。",
                                ru: "В праздники и на спецвыставки обычно нужна бронь; закрыто по понедельникам.",
                                es: "Suele requerir reserva en festivos y exposiciones especiales; cierra los lunes.",
                                ko: "공휴일이나 특별전은 보통 예약이 필요하며 월요일 휴관입니다.",
                                de: "An Feiertagen und für Sonderausstellungen meist Reservierung nötig; montags geschlossen."
                            )
                        ),
                        Spot(
                            id: "sh-006", zh: "武康路", en: "Wukang Road", kind: .freeTime, time: "13:30",
                            text: Copy(
                                zh: "走梧桐树下的老洋房街区。",
                                en: "Plane trees and old villas in the former French Concession.",
                                fr: "Platanes et anciennes villas de l’ancienne concession française.",
                                ja: "プラタナス並木の下、洋館が並ぶ通りを歩きます。",
                                ru: "Платаны и старинные виллы бывшей французской концессии.",
                                es: "Plátanos de sombra y villas antiguas en la antigua concesión francesa.",
                                ko: "플라타너스 가로수 아래 옛 양옥 거리를 걷습니다.",
                                de: "Platanen und historische Villen in der ehemaligen Französischen Konzession."
                            ),
                            note: Copy(
                                zh: "约 2 小时",
                                en: "About 2 hours",
                                fr: "Environ 2 heures",
                                ja: "約2時間",
                                ru: "Около 2 часов",
                                es: "Unas 2 horas",
                                ko: "약 2시간",
                                de: "Etwa 2 Stunden"
                            ),
                            tip: nil
                        ),
                        Spot(
                            id: "sh-007", zh: "新天地", en: "Xintiandi", kind: .meal, time: "17:30",
                            text: Copy(
                                zh: "在石库门弄堂里吃晚饭。",
                                en: "Dinner among restored shikumen lane houses.",
                                fr: "Dîner au cœur des maisons shikumen rénovées.",
                                ja: "修復された石庫門の路地で夕食。",
                                ru: "Ужин среди отреставрированных домов шикумэнь.",
                                es: "Cena entre casas shikumen restauradas.",
                                ko: "복원된 스쿠먼 골목에서 저녁 식사.",
                                de: "Abendessen zwischen restaurierten Shikumen-Gassenhäusern."
                            ),
                            note: Copy(
                                zh: "约 1.5 小时",
                                en: "About 1.5 hours",
                                fr: "Environ 1 h 30",
                                ja: "約1.5時間",
                                ru: "Около 1,5 часа",
                                es: "Alrededor de 1,5 horas",
                                ko: "약 1.5시간",
                                de: "Etwa 1,5 Stunden"
                            ),
                            tip: nil
                        ),
                        Spot(
                            id: "sh-008", zh: "陆家嘴", en: "Lujiazui", kind: .sight, time: "19:30",
                            text: Copy(
                                zh: "看摩天楼群和江景。",
                                en: "Skyscrapers and the river at night.",
                                fr: "Gratte-ciel et vue sur le fleuve la nuit.",
                                ja: "高層ビル群と夜の川景色。",
                                ru: "Небоскрёбы и ночная панорама реки.",
                                es: "Rascacielos y vista nocturna del río.",
                                ko: "마천루와 강변 야경 감상.",
                                de: "Wolkenkratzer und Flussblick bei Nacht."
                            ),
                            note: Copy(
                                zh: "约 1.5 小时",
                                en: "About 1.5 hours",
                                fr: "Environ 1 h 30",
                                ja: "約1.5時間",
                                ru: "Около 1,5 часа",
                                es: "Alrededor de 1,5 horas",
                                ko: "약 1.5시간",
                                de: "Etwa 1,5 Stunden"
                            ),
                            tip: Copy(
                                zh: "观光厅要另外购票。",
                                en: "Observation decks charge for entry.",
                                fr: "L’accès aux belvédères est payant séparément.",
                                ja: "展望台は別途チケットが必要です。",
                                ru: "На смотровые площадки нужен отдельный билет.",
                                es: "Los miradores requieren entrada aparte.",
                                ko: "전망대는 별도 티켓이 필요합니다.",
                                de: "Für Aussichtsplattformen ist ein separates Ticket erforderlich."
                            )
                        ),
                    ]
                ),
            ],
            lodging: Copy(
                zh: "住人民广场附近，地铁 1、2、8 号线方便。",
                en: "Stay near People's Square for metro lines 1, 2 and 8.",
                fr: "Logez près de la place du Peuple pour les lignes de métro 1, 2 et 8.",
                ja: "地下鉄1・2・8号線が使える人民広場付近が便利です。",
                ru: "Удобно жить у Народной площади рядом с линиями метро 1, 2 и 8.",
                es: "Alójate cerca de la Plaza del Pueblo para las líneas 1, 2 y 8 de metro.",
                ko: "지하철 1·2·8호선이 지나는 인민광장 근처가 편리합니다.",
                de: "In der Nähe des Volksplatzes übernachten – bequem für die U-Bahn-Linien 1, 2 und 8."
            ),
            hotels: [("sh-009", "人民广场", "People's Square area")],
            language
        )
    }
}
