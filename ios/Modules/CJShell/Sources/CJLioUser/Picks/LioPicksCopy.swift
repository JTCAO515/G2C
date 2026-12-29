import Foundation

/// Eight-language copy table for Lio's Picks and Toolkit inline showcase (`en`, `zh-Hans`, `fr-FR`, `ja-JP`, `ru-RU`, `es`, `ko-KR`, `de-DE`).
enum LioPicksCopy {
    static func picksTitle(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Lio’s Picks",
            zh: "Lio 精选",
            fr: "Sélection de Lio",
            ja: "Lio の厳選",
            ru: "Выбор Lio",
            es: "Selección de Lio",
            ko: "Lio 추천",
            de: "Lios Tipps"
        )
    }

    static func seeAll(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "See all",
            zh: "查看全部",
            fr: "Tout voir",
            ja: "すべて見る",
            ru: "Смотреть все",
            es: "Ver todo",
            ko: "전체 보기",
            de: "Alle ansehen"
        )
    }

    static func seeMore(for category: LioPicksCategory, _ language: LioLanguage) -> String {
        switch category {
        case .forYou:
            LioTripLocaleCopy.pick(
                language,
                en: "See all picks",
                zh: "查看全部精选",
                fr: "Voir toute la sélection",
                ja: "厳選をすべて見る",
                ru: "Все рекомендации",
                es: "Ver toda la selección",
                ko: "추천 전체 보기",
                de: "Alle Tipps ansehen"
            )
        case .hotels:
            LioTripLocaleCopy.pick(
                language,
                en: "See more Hotels",
                zh: "查看更多酒店",
                fr: "Plus d’hôtels",
                ja: "ホテルをもっと見る",
                ru: "Ещё отели",
                es: "Ver más hoteles",
                ko: "호텔 더 보기",
                de: "Mehr Hotels"
            )
        case .food:
            LioTripLocaleCopy.pick(
                language,
                en: "See more Food",
                zh: "查看更多美食",
                fr: "Plus de restaurants",
                ja: "グルメをもっと見る",
                ru: "Ещё еда",
                es: "Ver más gastronomía",
                ko: "맛집 더 보기",
                de: "Mehr Essen"
            )
        case .sights:
            LioTripLocaleCopy.pick(
                language,
                en: "See more Sights",
                zh: "查看更多景点",
                fr: "Plus de lieux à voir",
                ja: "観光地をもっと見る",
                ru: "Ещё места",
                es: "Ver más lugares",
                ko: "명소 더 보기",
                de: "Mehr Sehenswertes"
            )
        }
    }

    static func allCities(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "All cities",
            zh: "全部城市",
            fr: "Toutes les villes",
            ja: "すべての都市",
            ru: "Все города",
            es: "Todas las ciudades",
            ko: "전체 도시",
            de: "Alle Städte"
        )
    }

    static func city(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "City",
            zh: "城市",
            fr: "Ville",
            ja: "都市",
            ru: "Город",
            es: "Ciudad",
            ko: "도시",
            de: "Stadt"
        )
    }

    static func cityLabel(id: String?, _ language: LioLanguage) -> String {
        guard let normalized = LioPicksNavigation.normalizedCity(id) else {
            return allCities(language)
        }
        switch normalized {
        case "beijing":
            return LioTripLocaleCopy.pick(language, en: "Beijing", zh: "北京", fr: "Pékin", ja: "北京", ru: "Пекин", es: "Pekín", ko: "베이징", de: "Peking")
        case "shanghai":
            return LioTripLocaleCopy.pick(language, en: "Shanghai", zh: "上海", fr: "Shanghai", ja: "上海", ru: "Шанхай", es: "Shanghái", ko: "상하이", de: "Shanghai")
        case "guangzhou":
            return LioTripLocaleCopy.pick(language, en: "Guangzhou", zh: "广州", fr: "Canton", ja: "広州", ru: "Гуанчжоу", es: "Cantón", ko: "광저우", de: "Guangzhou")
        case "shenzhen":
            return LioTripLocaleCopy.pick(language, en: "Shenzhen", zh: "深圳", fr: "Shenzhen", ja: "深セン", ru: "Шэньчжэнь", es: "Shenzhen", ko: "선전", de: "Shenzhen")
        case "chengdu":
            return LioTripLocaleCopy.pick(language, en: "Chengdu", zh: "成都", fr: "Chengdu", ja: "成都", ru: "Чэнду", es: "Chengdu", ko: "청두", de: "Chengdu")
        case "chongqing":
            return LioTripLocaleCopy.pick(language, en: "Chongqing", zh: "重庆", fr: "Chongqing", ja: "重慶", ru: "Чунцин", es: "Chongqing", ko: "충칭", de: "Chongqing")
        case "xian":
            return LioTripLocaleCopy.pick(language, en: "Xi’an", zh: "西安", fr: "Xi’an", ja: "西安", ru: "Сиань", es: "Xi’an", ko: "시안", de: "Xi’an")
        case "hangzhou":
            return LioTripLocaleCopy.pick(language, en: "Hangzhou", zh: "杭州", fr: "Hangzhou", ja: "杭州", ru: "Ханчжоу", es: "Hangzhou", ko: "항저우", de: "Hangzhou")
        case "suzhou":
            return LioTripLocaleCopy.pick(language, en: "Suzhou", zh: "苏州", fr: "Suzhou", ja: "蘇州", ru: "Сучжоу", es: "Suzhou", ko: "쑤저우", de: "Suzhou")
        case "nanjing":
            return LioTripLocaleCopy.pick(language, en: "Nanjing", zh: "南京", fr: "Nankin", ja: "南京", ru: "Нанкин", es: "Nankín", ko: "난징", de: "Nanjing")
        case "xiamen":
            return LioTripLocaleCopy.pick(language, en: "Xiamen", zh: "厦门", fr: "Xiamen", ja: "厦門", ru: "Сямынь", es: "Xiamen", ko: "샤먼", de: "Xiamen")
        case "guilin":
            return LioTripLocaleCopy.pick(language, en: "Guilin", zh: "桂林", fr: "Guilin", ja: "桂林", ru: "Гуйлинь", es: "Guilin", ko: "구이린", de: "Guilin")
        case "qingdao":
            return LioTripLocaleCopy.pick(language, en: "Qingdao", zh: "青岛", fr: "Qingdao", ja: "青島", ru: "Циндао", es: "Qingdao", ko: "칭다오", de: "Qingdao")
        case "kunming":
            return LioTripLocaleCopy.pick(language, en: "Kunming", zh: "昆明", fr: "Kunming", ja: "昆明", ru: "Куньмин", es: "Kunming", ko: "쿤밍", de: "Kunming")
        case "zhangjiajie":
            return LioTripLocaleCopy.pick(language, en: "Zhangjiajie", zh: "张家界", fr: "Zhangjiajie", ja: "張家界", ru: "Чжанцзяцзе", es: "Zhangjiajie", ko: "장자제", de: "Zhangjiajie")
        case "lijiang":
            return LioTripLocaleCopy.pick(language, en: "Lijiang", zh: "丽江", fr: "Lijiang", ja: "麗江", ru: "Лицзян", es: "Lijiang", ko: "리장", de: "Lijiang")
        case "dali":
            return LioTripLocaleCopy.pick(language, en: "Dali", zh: "大理", fr: "Dali", ja: "大理", ru: "Дали", es: "Dali", ko: "다리", de: "Dali")
        case "jiuzhaigou":
            return LioTripLocaleCopy.pick(language, en: "Jiuzhaigou", zh: "九寨沟", fr: "Jiuzhaigou", ja: "九寨溝", ru: "Цзючжайгоу", es: "Jiuzhaigou", ko: "주자이거우", de: "Jiuzhaigou")
        case "wuhan":
            return LioTripLocaleCopy.pick(language, en: "Wuhan", zh: "武汉", fr: "Wuhan", ja: "武漢", ru: "Ухань", es: "Wuhan", ko: "우한", de: "Wuhan")
        case "harbin":
            return LioTripLocaleCopy.pick(language, en: "Harbin", zh: "哈尔滨", fr: "Harbin", ja: "ハルビン", ru: "Харбин", es: "Harbin", ko: "하얼빈", de: "Harbin")
        case "sanya":
            return LioTripLocaleCopy.pick(language, en: "Sanya", zh: "三亚", fr: "Sanya", ja: "三亜", ru: "Санья", es: "Sanya", ko: "싼야", de: "Sanya")
        case "dunhuang":
            return LioTripLocaleCopy.pick(language, en: "Dunhuang", zh: "敦煌", fr: "Dunhuang", ja: "敦煌", ru: "Дуньхуан", es: "Dunhuang", ko: "둔황", de: "Dunhuang")
        case "huangshan":
            return LioTripLocaleCopy.pick(language, en: "Huangshan", zh: "黄山", fr: "Huangshan", ja: "黄山", ru: "Хуаншань", es: "Huangshan", ko: "황산", de: "Huangshan")
        case "tianjin":
            return LioTripLocaleCopy.pick(language, en: "Tianjin", zh: "天津", fr: "Tianjin", ja: "天津", ru: "Тяньцзинь", es: "Tianjin", ko: "톈진", de: "Tianjin")
        case "foshan":
            return LioTripLocaleCopy.pick(language, en: "Foshan", zh: "佛山", fr: "Foshan", ja: "仏山", ru: "Фошань", es: "Foshan", ko: "포산", de: "Foshan")
        default:
            if let city = LioPicksCatalog.city(id: normalized) {
                return language == .chinese ? city.zh : city.en
            }
            return normalized.capitalized
        }
    }

    static func illustration(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Illustration",
            zh: "示意图",
            fr: "Illustration",
            ja: "イメージ図",
            ru: "Иллюстрация",
            es: "Ilustración",
            ko: "예시 이미지",
            de: "Illustration"
        )
    }

    static func lioRecommended(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Lio Recommended",
            zh: "Lio 推荐",
            fr: "Recommandé par Lio",
            ja: "Lio おすすめ",
            ru: "Рекомендовано Lio",
            es: "Recomendado por Lio",
            ko: "Lio 추천",
            de: "Von Lio empfohlen"
        )
    }

    static func lioRecommendedShort(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Lio Pick",
            zh: "Lio 精选",
            fr: "Choix Lio",
            ja: "Lio 厳選",
            ru: "Выбор Lio",
            es: "Elección Lio",
            ko: "Lio 픽",
            de: "Lio-Tipp"
        )
    }

    static func stampTitle(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "RECOMMENDED",
            zh: "编辑精选",
            fr: "RECOMMANDÉ",
            ja: "編集部厳選",
            ru: "РЕКОМЕНДУЕМ",
            es: "RECOMENDADO",
            ko: "에디터 추천",
            de: "EMPFOHLEN"
        )
    }

    static func verifiedByLio(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Verified by Lio",
            zh: "Lio 已核对",
            fr: "Vérifié par Lio",
            ja: "Lio 確認済み",
            ru: "Проверено Lio",
            es: "Verificado por Lio",
            ko: "Lio 확인 완료",
            de: "Von Lio geprüft"
        )
    }

    static func verifiedShort(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Verified",
            zh: "已核对",
            fr: "Vérifié",
            ja: "確認済",
            ru: "Проверено",
            es: "Verificado",
            ko: "확인됨",
            de: "Geprüft"
        )
    }

    static func bestMatchForYou(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Best match for you",
            zh: "最适合你",
            fr: "Idéal pour vous",
            ja: "あなたに最適",
            ru: "Лучше всего для вас",
            es: "La mejor opción para ti",
            ko: "당신에게 딱 맞음",
            de: "Passt am besten zu dir"
        )
    }

    static func bestMatchShort(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Match",
            zh: "适合你",
            fr: "Pour vous",
            ja: "適合",
            ru: "Вам подойдёт",
            es: "Para ti",
            ko: "맞춤",
            de: "Passend"
        )
    }

    static func detailsPendingVerification(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Details pending verification",
            zh: "信息待核对",
            fr: "Informations en attente de vérification",
            ja: "詳細は確認待ちです",
            ru: "Данные ожидают проверки",
            es: "Datos pendientes de verificación",
            ko: "세부 정보 확인 대기 중",
            de: "Angaben noch nicht geprüft"
        )
    }

    static func verificationExpired(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Verification expired — re-check pending",
            zh: "核对已过期，待复查",
            fr: "Vérification expirée — nouvelle vérification en attente",
            ja: "確認期限切れ・再確認待ち",
            ru: "Проверка устарела — требуется перепроверка",
            es: "Verificación caducada — pendiente de revisión",
            ko: "확인 기한 만료 — 재확인 대기 중",
            de: "Prüfung abgelaufen – Neuprüfung offen"
        )
    }

    static func notVerified(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Not verified",
            zh: "待核对",
            fr: "Non vérifié",
            ja: "未確認",
            ru: "Не проверено",
            es: "Sin verificar",
            ko: "미확인",
            de: "Nicht geprüft"
        )
    }

    static func tradeOff(_ detail: String, _ language: LioLanguage) -> String {
        let prefix = LioTripLocaleCopy.pick(
            language,
            en: "Trade-off: ",
            zh: "留意：",
            fr: "À noter : ",
            ja: "留意点：",
            ru: "Нюанс: ",
            es: "A tener en cuenta: ",
            ko: "참고: ",
            de: "Hinweis: "
        )
        return prefix + detail
    }

    static func advanceBookingRequired(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Advance booking required",
            zh: "需提前预约",
            fr: "Réservation préalable requise",
            ja: "事前予約が必要です",
            ru: "Требуется предварительное бронирование",
            es: "Requiere reserva previa",
            ko: "사전 예약 필요",
            de: "Vorabbuchung erforderlich"
        )
    }

    static func starRating(_ star: Int, _ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "\(star)-star",
            zh: "\(star) 星",
            fr: "\(star) étoiles",
            ja: "\(star)つ星",
            ru: "\(star)★",
            es: "\(star) estrellas",
            ko: "\(star)성급",
            de: "\(star) Sterne"
        )
    }

    static func starAndUp(_ star: Int, _ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "\(star)★ and up",
            zh: "\(star) 星及以上",
            fr: "\(star)★ et plus",
            ja: "\(star)つ星以上",
            ru: "От \(star)★",
            es: "\(star)★ o más",
            ko: "\(star)성급 이상",
            de: "Ab \(star)★"
        )
    }

    static func priceBand(_ band: LioPlaceCatalog.PriceBand, _ language: LioLanguage) -> String {
        switch band {
        case .under500:
            LioTripLocaleCopy.pick(language, en: "Under ¥500", zh: "¥500 以下", fr: "Moins de 500 ¥", ja: "500元未満", ru: "До 500 ¥", es: "Menos de ¥500", ko: "¥500 미만", de: "Unter ¥500")
        case .from500:
            LioTripLocaleCopy.pick(language, en: "¥500–1,000", zh: "¥500–1000", fr: "500–1 000 ¥", ja: "500〜1,000元", ru: "500–1 000 ¥", es: "¥500–1.000", ko: "¥500–1,000", de: "¥500–1.000")
        case .from1000:
            LioTripLocaleCopy.pick(language, en: "¥1,000–2,000", zh: "¥1000–2000", fr: "1 000–2 000 ¥", ja: "1,000〜2,000元", ru: "1 000–2 000 ¥", es: "¥1.000–2.000", ko: "¥1,000–2,000", de: "¥1.000–2.000")
        case .over2000:
            LioTripLocaleCopy.pick(language, en: "Over ¥2,000", zh: "¥2000 以上", fr: "Plus de 2 000 ¥", ja: "2,000元超", ru: "Более 2 000 ¥", es: "Más de ¥2.000", ko: "¥2,000 초과", de: "Über ¥2.000")
        }
    }

    static func guidePrice(_ band: LioPlaceCatalog.PriceBand, _ language: LioLanguage) -> String {
        let value = priceBand(band, language)
        return LioTripLocaleCopy.pick(
            language,
            en: "Guide \(value)",
            zh: "参考 \(value)",
            fr: "Indicatif \(value)",
            ja: "目安 \(value)",
            ru: "Ориентир \(value)",
            es: "Referencia \(value)",
            ko: "참고 \(value)",
            de: "Richtwert \(value)"
        )
    }

    static func guideRangesOnly(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Guide ranges only",
            zh: "仅供参考的价位区间",
            fr: "Fourchettes indicatives uniquement",
            ja: "参考価格帯のみ",
            ru: "Только ориентировочный диапазон цен",
            es: "Solo rangos orientativos",
            ko: "참고 가격대입니다",
            de: "Nur unverbindliche Preisspannen"
        )
    }

    static func noStarInformation(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "No star information yet",
            zh: "暂无星级信息",
            fr: "Aucune information de classement pour le moment",
            ja: "星評価の情報はまだありません",
            ru: "Данных о звёздности пока нет",
            es: "Aún no hay información de estrellas",
            ko: "아직 성급 정보가 없습니다",
            de: "Noch keine Sternebewertung"
        )
    }

    static func inTodayPlan(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "In today’s plan",
            zh: "在今日行程中",
            fr: "Au programme aujourd’hui",
            ja: "本日の予定に含まれています",
            ru: "В плане на сегодня",
            es: "En tu plan de hoy",
            ko: "오늘 일정에 포함",
            de: "Im heutigen Plan"
        )
    }

    static func inYourPlan(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "In your plan",
            zh: "已在行程中",
            fr: "Dans votre programme",
            ja: "旅程に含まれています",
            ru: "В вашей поездке",
            es: "En tu viaje",
            ko: "일정에 포함",
            de: "In deinem Plan"
        )
    }

    static func openDetails(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Open details",
            zh: "打开详情",
            fr: "Voir les détails",
            ja: "詳細を開く",
            ru: "Открыть подробности",
            es: "Ver detalles",
            ko: "상세 보기",
            de: "Details öffnen"
        )
    }

    static func ctaTitle(_ cta: LioPicksCTA, _ language: LioLanguage) -> String {
        switch cta {
        case .viewHotel:
            LioTripLocaleCopy.pick(language, en: "View hotel", zh: "查看酒店", fr: "Voir l’hôtel", ja: "ホテルを見る", ru: "Открыть отель", es: "Ver hotel", ko: "호텔 보기", de: "Hotel ansehen")
        case .helpMeOrder:
            LioTripLocaleCopy.pick(language, en: "Help me order", zh: "帮我点餐", fr: "Aide à commander", ja: "注文を手伝う", ru: "Помочь заказать", es: "Ayúdame a pedir", ko: "주문 도와줘", de: "Beim Bestellen helfen")
        case .viewInToday:
            LioTripLocaleCopy.pick(language, en: "View in Today", zh: "在今日行程查看", fr: "Voir dans Aujourd’hui", ja: "今日の予定で見る", ru: "Открыть в «Сегодня»", es: "Ver en Hoy", ko: "오늘 일정에서 보기", de: "In Heute ansehen")
        case .viewInTrips:
            LioTripLocaleCopy.pick(language, en: "View in Trips", zh: "在行程中查看", fr: "Voir dans Voyages", ja: "旅程で見る", ru: "Открыть в «Поездки»", es: "Ver en Viajes", ko: "여행 일정에서 보기", de: "In Reisen ansehen")
        case .viewSight:
            LioTripLocaleCopy.pick(language, en: "View sight", zh: "查看景点", fr: "Voir le lieu", ja: "観光地を見る", ru: "Открыть место", es: "Ver lugar", ko: "명소 보기", de: "Ort ansehen")
        case .previewPick:
            LioTripLocaleCopy.pick(language, en: "Preview pick", zh: "查看详情", fr: "Aperçu", ja: "詳細を見る", ru: "Подробнее", es: "Ver selección", ko: "자세히 보기", de: "Tipp ansehen")
        }
    }

    static func alternativeLowerPrice(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(language, en: "Lower guide price", zh: "参考价位更低", fr: "Budget indicatif plus bas", ja: "目安価格が安め", ru: "Ниже ориентировочная цена", es: "Precio orientativo menor", ko: "더 낮은 참고 가격대", de: "Günstigere Preisklasse")
    }

    static func alternativeHigherTier(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(language, en: "Higher guide tier", zh: "参考价位更高", fr: "Gamme indicative supérieure", ja: "目安価格が高め", ru: "Более высокая ценовая категория", es: "Gama orientativa superior", ko: "더 높은 참고 가격대", de: "Höhere Preisklasse")
    }

    static func alternativeQuickerStop(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(language, en: "A quicker stop", zh: "游览更省时", fr: "Visite plus courte", ja: "短時間で回れる", ru: "Более короткая остановка", es: "Una visita más breve", ko: "더 짧은 코스", de: "Kürzerer Stopp")
    }

    static func alternativeLongerVisit(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(language, en: "A longer visit", zh: "可慢慢逛", fr: "Visite plus longue", ja: "じっくり楽しめる", ru: "Более долгая прогулка", es: "Una visita más larga", ko: "여유롭게 둘러보기", de: "Längerer Besuch")
    }

    static func durationText(minutes: Int, _ language: LioLanguage) -> String {
        if minutes < 60 {
            return LioTripLocaleCopy.pick(
                language,
                en: "\(minutes) min",
                zh: "\(minutes) 分钟",
                fr: "\(minutes) min",
                ja: "\(minutes)分",
                ru: "\(minutes) мин",
                es: "\(minutes) min",
                ko: "\(minutes)분",
                de: "\(minutes) Min."
            )
        }
        if minutes % 60 == 0 {
            let whole = minutes / 60
            return LioTripLocaleCopy.pick(
                language,
                en: whole == 1 ? "1 hr" : "\(whole) hrs",
                zh: "\(whole) 小时",
                fr: "\(whole) h",
                ja: "\(whole)時間",
                ru: "\(whole) ч",
                es: "\(whole) h",
                ko: "\(whole)시간",
                de: "\(whole) Std."
            )
        }
        let rounded = String(format: "%.1f", Double(minutes) / 60.0)
        return LioTripLocaleCopy.pick(
            language,
            en: "\(rounded) hrs",
            zh: "\(rounded) 小时",
            fr: "\(rounded) h",
            ja: "\(rounded)時間",
            ru: "\(rounded) ч",
            es: "\(rounded) h",
            ko: "\(rounded)시간",
            de: "\(rounded) Std."
        )
    }

    static func durationFilterTitle(_ filter: LioPicksNavigation.DurationFilter, _ language: LioLanguage) -> String {
        switch filter {
        case .any:
            LioTripLocaleCopy.pick(language, en: "Any duration", zh: "不限时长", fr: "Toute durée", ja: "指定なし", ru: "Любая длительность", es: "Cualquier duración", ko: "전체 시간", de: "Beliebige Dauer")
        case .underHour:
            LioTripLocaleCopy.pick(language, en: "Under 1 hr", zh: "1 小时内", fr: "Moins d’1 h", ja: "1時間以内", ru: "До 1 ч", es: "Menos de 1 h", ko: "1시간 이내", de: "Unter 1 Std.")
        case .oneToTwoHours:
            LioTripLocaleCopy.pick(language, en: "1–2 hrs", zh: "1–2 小时", fr: "1–2 h", ja: "1〜2時間", ru: "1–2 ч", es: "1–2 h", ko: "1–2시간", de: "1–2 Std.")
        case .overTwoHours:
            LioTripLocaleCopy.pick(language, en: "Over 2 hrs", zh: "2 小时以上", fr: "Plus de 2 h", ja: "2時間超", ru: "Более 2 ч", es: "Más de 2 h", ko: "2시간 초과", de: "Über 2 Std.")
        }
    }

    static func durationLabel(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(language, en: "Duration", zh: "时长", fr: "Durée", ja: "所要時間", ru: "Длительность", es: "Duración", ko: "소요 시간", de: "Dauer")
    }

    static func cuisineLabel(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(language, en: "Cuisine", zh: "菜系", fr: "Cuisine", ja: "ジャンル", ru: "Кухня", es: "Cocina", ko: "종류", de: "Küche")
    }

    static func typeLabel(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(language, en: "Type", zh: "类型", fr: "Type", ja: "タイプ", ru: "Тип", es: "Tipo", ko: "유형", de: "Typ")
    }

    static func allTypes(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(language, en: "All types", zh: "全部类型", fr: "Tous les types", ja: "すべて", ru: "Все типы", es: "Todos los tipos", ko: "전체 유형", de: "Alle Typen")
    }

    static func allFilter(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(language, en: "All", zh: "不限", fr: "Tout", ja: "すべて", ru: "Все", es: "Todo", ko: "전체", de: "Alle")
    }

    static func priceLabel(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Price",
            zh: "价位",
            fr: "Prix",
            ja: "価格帯",
            ru: "Цена",
            es: "Precio",
            ko: "가격대",
            de: "Preis"
        )
    }

    static func priceAndStars(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(language, en: "Price & stars", zh: "价格与星级", fr: "Prix et étoiles", ja: "価格と星評価", ru: "Цена и звёзды", es: "Precio y estrellas", ko: "가격 및 성급", de: "Preis & Sterne")
    }

    static func recommendedOnlyFilter(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Lio Recommended",
            zh: "仅看 Lio 推荐",
            fr: "Recommandé Lio",
            ja: "Lio おすすめのみ",
            ru: "Только выбор Lio",
            es: "Solo Lio",
            ko: "Lio 추천만",
            de: "Nur Lio-Tipps"
        )
    }

    static func searchLabel(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Search",
            zh: "搜索",
            fr: "Rechercher",
            ja: "検索",
            ru: "Поиск",
            es: "Buscar",
            ko: "검색",
            de: "Suchen"
        )
    }

    static func clearSearchLabel(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Clear search",
            zh: "清除搜索",
            fr: "Effacer la recherche",
            ja: "検索をクリア",
            ru: "Очистить поиск",
            es: "Borrar búsqueda",
            ko: "검색 지우기",
            de: "Suche löschen"
        )
    }

    static func doneLabel(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Done",
            zh: "完成",
            fr: "Terminé",
            ja: "完了",
            ru: "Готово",
            es: "Listo",
            ko: "완료",
            de: "Fertig"
        )
    }

    static func browseCityPicks(city: String, _ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Browse \(city) picks",
            zh: "查看 \(city) 精选",
            fr: "Voir la sélection à \(city)",
            ja: "\(city)の厳選を見る",
            ru: "Подборка: \(city)",
            es: "Ver selección en \(city)",
            ko: "\(city) 추천 보기",
            de: "Tipps für \(city) ansehen"
        )
    }

    static func sortLabel(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(language, en: "Sort", zh: "排序", fr: "Trier", ja: "並び替え", ru: "Сортировка", es: "Ordenar", ko: "정렬", de: "Sortieren")
    }

    static func filtersLabel(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(language, en: "Filters", zh: "筛选", fr: "Filtres", ja: "絞り込み", ru: "Фильтры", es: "Filtros", ko: "필터", de: "Filter")
    }

    static func anyPrice(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(language, en: "Any price", zh: "不限价位", fr: "Tout budget", ja: "指定なし", ru: "Любая цена", es: "Cualquier precio", ko: "전체 가격", de: "Jeder Preis")
    }

    static func anyRating(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(language, en: "Any rating", zh: "不限星级", fr: "Tout classement", ja: "指定なし", ru: "Любой рейтинг", es: "Cualquier categoría", ko: "전체 성급", de: "Jede Kategorie")
    }

    static func hotelNamePlaceholder(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(language, en: "Hotel name", zh: "酒店名称", fr: "Nom de l’hôtel", ja: "ホテル名", ru: "Название отеля", es: "Nombre del hotel", ko: "호텔 이름", de: "Hotelname")
    }

    static func topPicksIn(city: String, _ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Top picks in \(city)",
            zh: "\(city) 精选推荐",
            fr: "Incontournables à \(city)",
            ja: "\(city)のおすすめ厳選",
            ru: "Лучший выбор: \(city)",
            es: "Selección destacada en \(city)",
            ko: "\(city) 추천 명소",
            de: "Top-Tipps in \(city)"
        )
    }

    static func curatedForYou(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Curated for you",
            zh: "为你精选",
            fr: "Sélection pour vous",
            ja: "あなたへの厳選",
            ru: "Подобрано для вас",
            es: "Seleccionado para ti",
            ko: "맞춤 추천",
            de: "Für dich ausgewählt"
        )
    }

    static func moreToExplore(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "More to explore",
            zh: "更多推荐",
            fr: "À découvrir aussi",
            ja: "ほかのおすすめ",
            ru: "Что ещё посмотреть",
            es: "Más para explorar",
            ko: "더 둘러보기",
            de: "Mehr entdecken"
        )
    }

    static func emptyHotelsLibrary(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "We’re still collecting hotels for foreign travellers. Nothing to show yet.",
            zh: "适合外国游客的酒店还在收录中，暂时没有可看的。",
            fr: "Nous recensons encore des hôtels adaptés aux voyageurs étrangers. Rien à afficher pour l’instant.",
            ja: "外国人旅行者向けホテルを収集中です。まだ表示できる項目はありません。",
            ru: "Мы продолжаем собирать отели для иностранных гостей. Пока здесь пусто.",
            es: "Aún estamos recopilando hoteles para viajeros extranjeros. Nada que mostrar todavía.",
            ko: "외국인 여행객용 호텔을 수집 중입니다. 아직 표시할 항목이 없습니다.",
            de: "Wir sammeln noch Hotels für internationale Reisende. Derzeit noch keine Einträge."
        )
    }

    static func emptyHotelsFiltered(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "No hotels match your filters.",
            zh: "没找到符合条件的酒店。",
            fr: "Aucun hôtel ne correspond à vos filtres.",
            ja: "条件に合うホテルが見つかりませんでした。",
            ru: "Отели по заданным фильтрам не найдены.",
            es: "Ningún hotel coincide con tus filtros.",
            ko: "조건에 맞는 호텔이 없습니다.",
            de: "Keine Hotels passen zu deinen Filtern."
        )
    }

    static func emptyPicksFiltered(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "No picks match your filters yet.",
            zh: "暂无符合条件的精选地点。",
            fr: "Aucune sélection ne correspond à vos filtres pour le moment.",
            ja: "条件に合う厳選スポットはまだありません。",
            ru: "Подходящих мест по фильтрам пока нет.",
            es: "Aún no hay selecciones que coincidan con tus filtros.",
            ko: "조건에 맞는 추천 장소가 없습니다.",
            de: "Noch keine Tipps für deine Filter."
        )
    }

    static func emptyCityCategory(category: LioPicksCategory, cityLabel: String, _ language: LioLanguage) -> String {
        let cat = category.title(language)
        return LioTripLocaleCopy.pick(
            language,
            en: "No \(cat.lowercased()) in \(cityLabel) yet.",
            zh: "\(cityLabel) 暂无\(cat)精选。",
            fr: "Pas encore de « \(cat) » à \(cityLabel).",
            ja: "\(cityLabel)の「\(cat)」はまだありません。",
            ru: "В городе \(cityLabel) пока нет раздела «\(cat)».",
            es: "Aún no hay «\(cat)» en \(cityLabel).",
            ko: "\(cityLabel)에는 아직 \(cat) 항목이 없습니다.",
            de: "Noch keine Einträge unter „\(cat)“ in \(cityLabel)."
        )
    }

    static func changeFilters(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Change filters",
            zh: "调整筛选",
            fr: "Modifier les filtres",
            ja: "条件を変更",
            ru: "Изменить фильтры",
            es: "Cambiar filtros",
            ko: "필터 변경",
            de: "Filter ändern"
        )
    }

    /// Eight-language labels covering all real `kind` values present in `LioPlaces.v1.json` plus common extras.
    static func kindLabel(_ kind: String, _ language: LioLanguage) -> String {
        switch kind.lowercased() {
        // Attractions
        case "history":
            LioTripLocaleCopy.pick(language, en: "Historic site", zh: "历史古迹", fr: "Site historique", ja: "歴史的建造物", ru: "Историческое место", es: "Sitio histórico", ko: "역사 유적", de: "Historischer Ort")
        case "museum":
            LioTripLocaleCopy.pick(language, en: "Museum", zh: "博物馆", fr: "Musée", ja: "博物館", ru: "Музей", es: "Museo", ko: "박물관", de: "Museum")
        case "park":
            LioTripLocaleCopy.pick(language, en: "Park", zh: "公园", fr: "Parc", ja: "公園", ru: "Парк", es: "Parque", ko: "공원", de: "Park")
        case "street":
            LioTripLocaleCopy.pick(language, en: "Street", zh: "街区", fr: "Quartier", ja: "街並み", ru: "Улица", es: "Barrio", ko: "거리", de: "Viertel")
        case "landmark":
            LioTripLocaleCopy.pick(language, en: "Landmark", zh: "地标", fr: "Monument", ja: "ランドマーク", ru: "Достопримечательность", es: "Lugar emblemático", ko: "랜드마크", de: "Wahrzeichen")
        case "experience":
            LioTripLocaleCopy.pick(language, en: "Experience", zh: "体验", fr: "Expérience", ja: "体験", ru: "Впечатление", es: "Experiencia", ko: "체험", de: "Erlebnis")
        case "garden":
            LioTripLocaleCopy.pick(language, en: "Garden", zh: "园林", fr: "Jardin", ja: "庭園", ru: "Сад", es: "Jardín", ko: "정원", de: "Garten")
        // Food (all 10 real LioPlaces.v1.json values + extras)
        case "local_cuisine":
            LioTripLocaleCopy.pick(language, en: "Local cuisine", zh: "本地菜", fr: "Cuisine locale", ja: "郷土料理", ru: "Местная кухня", es: "Cocina local", ko: "현지 요리", de: "Lokale Küche")
        case "local_restaurant":
            LioTripLocaleCopy.pick(language, en: "Local restaurant", zh: "本地餐馆", fr: "Restaurant local", ja: "地元食堂", ru: "Местный ресторан", es: "Restaurante local", ko: "현지 식당", de: "Lokales Restaurant")
        case "regional_chinese":
            LioTripLocaleCopy.pick(language, en: "Regional Chinese", zh: "地方菜系", fr: "Cuisine régionale", ja: "中国地方料理", ru: "Региональная кухня", es: "Cocina regional", ko: "지역 요리", de: "Regionale Küche")
        case "time_honored_snack":
            LioTripLocaleCopy.pick(language, en: "Heritage snack", zh: "老字号小吃", fr: "Spécialité historique", ja: "老舗の軽食", ru: "Традиционные закуски", es: "Bocado tradicional", ko: "전통 간식", de: "Traditioneller Snack")
        case "fine_dining":
            LioTripLocaleCopy.pick(language, en: "Fine dining", zh: "精致餐饮", fr: "Gastronomie", ja: "ファインダイニング", ru: "Высокая кухня", es: "Alta cocina", ko: "파인 다이닝", de: "Gehobene Küche")
        case "hotel_dining":
            LioTripLocaleCopy.pick(language, en: "Hotel dining", zh: "酒店餐厅", fr: "Table d’hôtel", ja: "ホテルダイニング", ru: "Ресторан при отеле", es: "Restaurante de hotel", ko: "호텔 다이닝", de: "Hotelrestaurant")
        case "western":
            LioTripLocaleCopy.pick(language, en: "Western", zh: "西餐", fr: "Cuisine occidentale", ja: "洋食", ru: "Западная кухня", es: "Cocina occidental", ko: "양식", de: "Westliche Küche")
        case "halal":
            LioTripLocaleCopy.pick(language, en: "Halal", zh: "清真", fr: "Halal", ja: "ハラール", ru: "Халяль", es: "Halal", ko: "할랄", de: "Halal")
        case "vegetarian":
            LioTripLocaleCopy.pick(language, en: "Vegetarian", zh: "素食", fr: "Végétarien", ja: "ベジタリアン", ru: "Вегетарианское", es: "Vegetariano", ko: "채식", de: "Vegetarisch")
        case "international_brand":
            LioTripLocaleCopy.pick(language, en: "International brand", zh: "国际连锁", fr: "Enseigne internationale", ja: "国際チェーン", ru: "Международный бренд", es: "Marca internacional", ko: "글로벌 브랜드", de: "Internationale Kette")
        case "restaurant":
            LioTripLocaleCopy.pick(language, en: "Restaurant", zh: "餐厅", fr: "Restaurant", ja: "レストラン", ru: "Ресторан", es: "Restaurante", ko: "레스토랑", de: "Restaurant")
        case "cafe":
            LioTripLocaleCopy.pick(language, en: "Cafe", zh: "咖啡", fr: "Café", ja: "カフェ", ru: "Кафе", es: "Cafetería", ko: "카페", de: "Café")
        case "bakery":
            LioTripLocaleCopy.pick(language, en: "Bakery", zh: "烘焙", fr: "Boulangerie", ja: "ベーカリー", ru: "Пекарня", es: "Panadería", ko: "베이커리", de: "Bäckerei")
        case "snack":
            LioTripLocaleCopy.pick(language, en: "Local eats", zh: "小吃", fr: "Snacks locaux", ja: "軽食", ru: "Закуски", es: "Bocados locales", ko: "간식", de: "Lokale Snacks")
        case "tea":
            LioTripLocaleCopy.pick(language, en: "Tea house", zh: "茶馆", fr: "Salon de thé", ja: "茶館", ru: "Чайная", es: "Casa de té", ko: "찻집", de: "Teehaus")
        // Hotels, hubs & shopping
        case "hotel":
            LioTripLocaleCopy.pick(language, en: "Hotel", zh: "酒店", fr: "Hôtel", ja: "ホテル", ru: "Отель", es: "Hotel", ko: "호텔", de: "Hotel")
        case "boutique":
            LioTripLocaleCopy.pick(language, en: "Boutique hotel", zh: "精品酒店", fr: "Hôtel-boutique", ja: "ブティックホテル", ru: "Бутик-отель", es: "Hotel boutique", ko: "부티크 호텔", de: "Boutique-Hotel")
        case "heritage_luxury":
            LioTripLocaleCopy.pick(language, en: "Heritage luxury", zh: "历史奢华酒店", fr: "Palace historique", ja: "歴史的ラグジュアリー", ru: "Исторический люкс", es: "Lujo histórico", ko: "헤리티지 럭셔리", de: "Historisches Luxushotel")
        case "luxury":
            LioTripLocaleCopy.pick(language, en: "Luxury hotel", zh: "奢华酒店", fr: "Hôtel de luxe", ja: "ラグジュアリーホテル", ru: "Отель класса люкс", es: "Hotel de lujo", ko: "럭셔리 호텔", de: "Luxushotel")
        case "resort":
            LioTripLocaleCopy.pick(language, en: "Resort", zh: "度假酒店", fr: "Resort", ja: "リゾート", ru: "Курортный отель", es: "Resort", ko: "리조트", de: "Resort")
        case "upscale":
            LioTripLocaleCopy.pick(language, en: "Upscale hotel", zh: "高端酒店", fr: "Hôtel haut de gamme", ja: "アッパーグレードホテル", ru: "Отель высокого класса", es: "Hotel de gama alta", ko: "업스케일 호텔", de: "Gehobenes Hotel")
        case "airport":
            LioTripLocaleCopy.pick(language, en: "Airport", zh: "机场", fr: "Aéroport", ja: "空港", ru: "Аэропорт", es: "Aeropuerto", ko: "공항", de: "Flughafen")
        case "rail":
            LioTripLocaleCopy.pick(language, en: "Train station", zh: "火车站", fr: "Gare", ja: "駅", ru: "Вокзал", es: "Estación de tren", ko: "기차역", de: "Bahnhof")
        case "bookstore":
            LioTripLocaleCopy.pick(language, en: "Bookstore", zh: "书店", fr: "Librairie", ja: "書店", ru: "Книжный", es: "Librería", ko: "서점", de: "Buchhandlung")
        case "crafts":
            LioTripLocaleCopy.pick(language, en: "Crafts", zh: "手工艺", fr: "Artisanat", ja: "工芸品", ru: "Ремесла", es: "Artesanía", ko: "공예품", de: "Kunsthandwerk")
        case "district":
            LioTripLocaleCopy.pick(language, en: "Shopping district", zh: "商圈", fr: "Quartier commerçant", ja: "商業エリア", ru: "Торговый квартал", es: "Zona comercial", ko: "쇼핑 지구", de: "Einkaufsviertel")
        case "duty_free":
            LioTripLocaleCopy.pick(language, en: "Duty-free", zh: "免税店", fr: "Hors taxes", ja: "免税店", ru: "Дьюти-фри", es: "Libre de impuestos", ko: "면세점", de: "Duty-free")
        case "mall":
            LioTripLocaleCopy.pick(language, en: "Shopping mall", zh: "商场", fr: "Centre commercial", ja: "ショッピングモール", ru: "ТЦ", es: "Centro comercial", ko: "쇼핑몰", de: "Einkaufszentrum")
        case "market":
            LioTripLocaleCopy.pick(language, en: "Market", zh: "市集", fr: "Marché", ja: "市場", ru: "Рынок", es: "Mercado", ko: "시장", de: "Markt")
        case "souvenir":
            LioTripLocaleCopy.pick(language, en: "Souvenirs", zh: "伴手礼", fr: "Souvenirs", ja: "お土産", ru: "Сувениры", es: "Recuerdos", ko: "기념품", de: "Souvenirs")
        case "time_honored_brand":
            LioTripLocaleCopy.pick(language, en: "Heritage shop", zh: "老字号", fr: "Maison historique", ja: "老舗", ru: "Исторический бренд", es: "Tienda tradicional", ko: "노포", de: "Traditionshaus")
        default:
            kind.replacingOccurrences(of: "_", with: " ").capitalized
        }
    }
}
