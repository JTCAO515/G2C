import Foundation

/// Module-internal 8-language copy, CLDR plural, and BCP-47 formatting helpers for the
/// Trip / Picks / Transport / Roadbook package. Reuses `LioPluralForms` and `LioLocalizedFormat`
/// from `LioLocalization.swift` without modifying the foundation API or adding `Info.plist` flags.
enum LioTripLocaleCopy {
    static func pick(
        _ language: LioLanguage,
        en: String,
        zh: String,
        fr: String,
        ja: String,
        ru: String,
        es: String,
        ko: String,
        de: String
    ) -> String {
        switch language {
        case .english: en
        case .chinese: zh
        case .french: fr
        case .japanese: ja
        case .russian: ru
        case .spanish: es
        case .korean: ko
        case .german: de
        }
    }

    static func plural(
        _ count: Int,
        language: LioLanguage,
        en: LioPluralForms,
        zh: LioPluralForms,
        fr: LioPluralForms,
        ja: LioPluralForms,
        ru: LioPluralForms,
        es: LioPluralForms,
        ko: LioPluralForms,
        de: LioPluralForms
    ) -> String {
        let forms: LioPluralForms = switch language {
        case .english: en
        case .chinese: zh
        case .french: fr
        case .japanese: ja
        case .russian: ru
        case .spanish: es
        case .korean: ko
        case .german: de
        }
        let template = forms.resolve(count: count, for: language)
        let formattedCount = LioLocalizedFormat.integer(count, language: language)
        return template.replacingOccurrences(of: "{count}", with: formattedCount)
    }

    /// CLDR-aware day count (`1 day` / `2 days`, `1 день` / `2 дня` / `5 дней` / `11 дней` / `21 день`, etc.).
    static func days(_ count: Int, _ language: LioLanguage) -> String {
        plural(
            count,
            language: language,
            en: LioPluralForms(one: "{count} day", other: "{count} days"),
            zh: LioPluralForms(other: "{count} 天"),
            fr: LioPluralForms(one: "{count} jour", many: "{count} jours", other: "{count} jours"),
            ja: LioPluralForms(other: "{count}日"),
            ru: LioPluralForms(
                one: "{count} день",
                few: "{count} дня",
                many: "{count} дней",
                other: "{count} дня"
            ),
            es: LioPluralForms(one: "{count} día", many: "{count} días", other: "{count} días"),
            ko: LioPluralForms(other: "{count}일"),
            de: LioPluralForms(one: "{count} Tag", other: "{count} Tage")
        )
    }

    /// Short countdown label for banners and strips (`3 days to go`, `Через 21 день`, etc.).
    static func daysToGo(_ count: Int, _ language: LioLanguage) -> String {
        switch language {
        case .english:
            let unit = days(count, language)
            return "\(unit) to go"
        case .chinese:
            return "还有 \(count) 天"
        case .french:
            return "Dans \(days(count, language))"
        case .japanese:
            return "あと\(days(count, language))"
        case .russian:
            return "Через \(days(count, language))"
        case .spanish:
            return plural(
                count,
                language: language,
                en: LioPluralForms(one: "{count} day to go", other: "{count} days to go"),
                zh: LioPluralForms(other: "还有 {count} 天"),
                fr: LioPluralForms(one: "Dans {count} jour", many: "Dans {count} jours", other: "Dans {count} jours"),
                ja: LioPluralForms(other: "あと{count}日"),
                ru: LioPluralForms(one: "Через {count} день", few: "Через {count} дня", many: "Через {count} дней", other: "Через {count} дня"),
                es: LioPluralForms(one: "Falta {count} día", many: "Faltan {count} días", other: "Faltan {count} días"),
                ko: LioPluralForms(other: "{count}일 남음"),
                de: LioPluralForms(one: "Noch {count} Tag", other: "Noch {count} Tage")
            )
        case .korean:
            return "\(days(count, language)) 남음"
        case .german:
            return "Noch \(days(count, language))"
        }
    }

    /// Countdown phrase until arrival (`5 days until you arrive`, `До прибытия 21 день`, etc.).
    static func daysUntilArrival(_ count: Int, _ language: LioLanguage) -> String {
        plural(
            count,
            language: language,
            en: LioPluralForms(one: "{count} day until you arrive", other: "{count} days until you arrive"),
            zh: LioPluralForms(other: "还有 {count} 天到达"),
            fr: LioPluralForms(one: "Arrivée dans {count} jour", many: "Arrivée dans {count} jours", other: "Arrivée dans {count} jours"),
            ja: LioPluralForms(other: "到着まであと{count}日"),
            ru: LioPluralForms(one: "До прибытия {count} день", few: "До прибытия {count} дня", many: "До прибытия {count} дней", other: "До прибытия {count} дня"),
            es: LioPluralForms(one: "Falta {count} día para llegar", many: "Faltan {count} días para llegar", other: "Faltan {count} días para llegar"),
            ko: LioPluralForms(other: "도착까지 {count}일 남음"),
            de: LioPluralForms(one: "Noch {count} Tag bis zur Ankunft", other: "Noch {count} Tage bis zur Ankunft")
        )
    }

    /// CLDR-aware month/day string. Preserves settled `"8 Dec"` (en) and `"12月8日"` (zh) output,
    /// and formats the other 5 languages strictly with `Locale(identifier: language.bcp47)`.
    static func dateMonthDay(_ day: LioTripDay, _ language: LioLanguage) -> String {
        let timeZone = LioTripChecklist.beijing
        let date = day.start(in: timeZone)
        if language == .english {
            var calendar = LioTripDay.gregorian(timeZone)
            let locale = Locale(identifier: "en-GB")
            calendar.locale = locale
            return Date.FormatStyle(locale: locale, calendar: calendar, timeZone: timeZone)
                .day().month(.abbreviated)
                .format(date)
        }
        if language == .chinese {
            return "\(day.month)月\(day.day)日"
        }
        return LioLocalizedFormat.monthDay(date, language: language, timeZone: timeZone)
    }

    /// Locale-explicit short clock time using `language.bcp47`.
    static func shortTime(_ value: Date, language: LioLanguage, timeZone: TimeZone) -> String {
        if language == .chinese {
            var calendar = Calendar(identifier: .gregorian)
            let locale = Locale(identifier: "zh-CN")
            calendar.locale = locale
            calendar.timeZone = timeZone
            return Date.FormatStyle(date: .omitted, time: .shortened, locale: locale, calendar: calendar, timeZone: timeZone)
                .format(value)
        }
        if language == .english {
            var calendar = Calendar(identifier: .gregorian)
            let locale = Locale(identifier: "en")
            calendar.locale = locale
            calendar.timeZone = timeZone
            return Date.FormatStyle(date: .omitted, time: .shortened, locale: locale, calendar: calendar, timeZone: timeZone)
                .format(value)
        }
        return LioLocalizedFormat.time(value, language: language, timeZone: timeZone)
    }

    /// Locale-explicit date formatting using `language.bcp47` (`en-GB` for `.english` to preserve settled date layout).
    static func abbreviatedDateTime(_ value: Date, language: LioLanguage, timeZone: TimeZone) -> String {
        let locale: Locale = switch language {
        case .chinese: Locale(identifier: "zh_CN")
        case .english: Locale(identifier: "en_GB")
        case .french, .japanese, .russian, .spanish, .korean, .german: language.locale
        }
        var calendar = Calendar(identifier: .gregorian)
        calendar.locale = locale
        calendar.timeZone = timeZone
        return Date.FormatStyle(date: .abbreviated, time: .shortened, locale: locale, calendar: calendar, timeZone: timeZone)
            .format(value)
    }

    static func abbreviatedDate(_ value: Date, language: LioLanguage, timeZone: TimeZone) -> String {
        let locale: Locale = switch language {
        case .chinese: Locale(identifier: "zh_CN")
        case .english: Locale(identifier: "en_GB")
        case .french, .japanese, .russian, .spanish, .korean, .german: language.locale
        }
        var calendar = Calendar(identifier: .gregorian)
        calendar.locale = locale
        calendar.timeZone = timeZone
        return Date.FormatStyle(date: .abbreviated, time: .omitted, locale: locale, calendar: calendar, timeZone: timeZone)
            .format(value)
    }
}

/// Trip home wording across all 8 supported languages. Rule facts (days, times, dates) come only from
/// the sourced tables; the wording around them is fixed here.
enum LioTripHomeCopy {
    static func dayText(_ day: LioTripDay, _ language: LioLanguage) -> String {
        LioTripLocaleCopy.dateMonthDay(day, language)
    }

    /// "8–14 Dec · 7 days", "12月8日–12月14日 · 7 天", or that the dates are not set.
    static func dates(arrival: LioTripDay?, lastDay: LioTripDay?, _ language: LioLanguage) -> String {
        guard let arrival else {
            return LioTripLocaleCopy.pick(
                language,
                en: "Dates not set",
                zh: "还没定日期",
                fr: "Dates non définies",
                ja: "日程未定",
                ru: "Даты не заданы",
                es: "Fechas sin definir",
                ko: "날짜 미정",
                de: "Reisedaten offen"
            )
        }
        guard let lastDay else {
            let start = dayText(arrival, language)
            return LioTripLocaleCopy.pick(
                language,
                en: "From \(start)",
                zh: "\(start)起",
                fr: "À partir du \(start)",
                ja: "\(start)から",
                ru: "С \(start)",
                es: "Desde el \(start)",
                ko: "\(start)부터",
                de: "Ab \(start)"
            )
        }
        let days = arrival.days(until: lastDay) + 1
        let span = arrival == lastDay ? dayText(arrival, language)
            : "\(dayText(arrival, language))–\(dayText(lastDay, language))"
        return "\(span) · \(LioTripLocaleCopy.days(days, language))"
    }

    static func phase(_ phase: LioTripPhase, _ language: LioLanguage) -> String {
        switch phase {
        case .beforeTrip(let days?) where days == 1:
            LioTripLocaleCopy.pick(
                language,
                en: "You arrive tomorrow",
                zh: "明天到达",
                fr: "Arrivée demain",
                ja: "明日到着",
                ru: "Прибытие завтра",
                es: "Llegas mañana",
                ko: "내일 도착",
                de: "Ankunft morgen"
            )
        case .beforeTrip(let days?):
            LioTripLocaleCopy.daysUntilArrival(days, language)
        case .beforeTrip(nil):
            LioTripLocaleCopy.pick(
                language,
                en: "Before your trip",
                zh: "出发前",
                fr: "Avant le départ",
                ja: "出発前",
                ru: "До поездки",
                es: "Antes del viaje",
                ko: "출발 전",
                de: "Vor der Reise"
            )
        case .arrivalDay:
            LioTripLocaleCopy.pick(
                language,
                en: "Arrival day · Day 1",
                zh: "今天到达 · 第 1 天",
                fr: "Jour d’arrivée · Jour 1",
                ja: "到着日 · 1日目",
                ru: "День прибытия · День 1",
                es: "Día de llegada · Día 1",
                ko: "도착일 · 1일차",
                de: "Ankunftstag · Tag 1"
            )
        case .inChina(let day):
            LioTripLocaleCopy.pick(
                language,
                en: "Day \(day) in China",
                zh: "在华第 \(day) 天",
                fr: "Jour \(day) en Chine",
                ja: "中国滞在 \(day)日目",
                ru: "День \(day) в Китае",
                es: "Día \(day) en China",
                ko: "중국 체류 \(day)일차",
                de: "Tag \(day) in China"
            )
        case .departureDay(let day):
            LioTripLocaleCopy.pick(
                language,
                en: "Day \(day) · Last day",
                zh: "第 \(day) 天 · 最后一天",
                fr: "Jour \(day) · Dernier jour",
                ja: "\(day)日目 · 最終日",
                ru: "День \(day) · Последний день",
                es: "Día \(day) · Último día",
                ko: "\(day)일차 · 마지막 날",
                de: "Tag \(day) · Letzter Tag"
            )
        case .ended:
            LioTripLocaleCopy.pick(
                language,
                en: "Trip ended",
                zh: "旅行已结束",
                fr: "Voyage terminé",
                ja: "旅行終了",
                ru: "Поездка завершена",
                es: "Viaje finalizado",
                ko: "여행 종료",
                de: "Reise beendet"
            )
        }
    }

    static func stage(_ stage: LioTripStage, _ language: LioLanguage) -> String {
        switch stage {
        case .beforeTrip:
            LioTripLocaleCopy.pick(
                language,
                en: "Before you fly",
                zh: "出发前",
                fr: "Avant le vol",
                ja: "出発前",
                ru: "До вылета",
                es: "Antes de volar",
                ko: "출발 전",
                de: "Vor dem Abflug"
            )
        case .arrivalDay:
            LioTripLocaleCopy.pick(
                language,
                en: "Arrival day",
                zh: "落地当天",
                fr: "Jour d’arrivée",
                ja: "到着当日",
                ru: "День прибытия",
                es: "Día de llegada",
                ko: "도착 당일",
                de: "Ankunftstag"
            )
        case .inChina:
            LioTripLocaleCopy.pick(
                language,
                en: "In China",
                zh: "在华期间",
                fr: "En Chine",
                ja: "滞在中",
                ru: "В Китае",
                es: "En China",
                ko: "중국 체류 중",
                de: "In China"
            )
        case .departure:
            LioTripLocaleCopy.pick(
                language,
                en: "Before you leave",
                zh: "离境前",
                fr: "Avant de repartir",
                ja: "出国前",
                ru: "Перед отъездом",
                es: "Antes de salir",
                ko: "출국 전",
                de: "Vor der Abreise"
            )
        }
    }

    /// The one line for stages already behind the traveller.
    static func pastSummary(open: Int, done: Int, _ language: LioLanguage) -> String {
        switch (open, done) {
        case (0, _):
            LioTripLocaleCopy.plural(
                done,
                language: language,
                en: LioPluralForms(other: "All {count} done"),
                zh: LioPluralForms(other: "已完成 {count} 项"),
                fr: LioPluralForms(one: "{count} terminé", many: "{count} terminés", other: "{count} terminés"),
                ja: LioPluralForms(other: "{count}件すべて完了"),
                ru: LioPluralForms(
                    one: "Выполнен {count} пункт",
                    few: "Выполнено {count} пункта",
                    many: "Выполнено {count} пунктов",
                    other: "Выполнено {count} пункта"
                ),
                es: LioPluralForms(one: "{count} completado", many: "{count} completados", other: "{count} completados"),
                ko: LioPluralForms(other: "{count}개 모두 완료"),
                de: LioPluralForms(one: "{count} erledigt", other: "Alle {count} erledigt")
            )
        case (_, 0):
            openCount(open, language)
        default:
            "\(openCount(open, language)) · \(doneCount(done, language))"
        }
    }

    private static func openCount(_ count: Int, _ language: LioLanguage) -> String {
        LioTripLocaleCopy.plural(
            count,
            language: language,
            en: LioPluralForms(other: "{count} not ticked"),
            zh: LioPluralForms(other: "还有 {count} 项没勾"),
            fr: LioPluralForms(one: "{count} non coché", many: "{count} non cochés", other: "{count} non cochés"),
            ja: LioPluralForms(other: "未チェック {count}件"),
            ru: LioPluralForms(
                one: "{count} пункт не отмечен",
                few: "{count} пункта не отмечено",
                many: "{count} пунктов не отмечено",
                other: "{count} пункта не отмечено"
            ),
            es: LioPluralForms(other: "{count} sin marcar"),
            ko: LioPluralForms(other: "미완료 {count}개"),
            de: LioPluralForms(other: "{count} nicht abgehakt")
        )
    }

    static func doneCount(_ count: Int, _ language: LioLanguage) -> String {
        LioTripLocaleCopy.plural(
            count,
            language: language,
            en: LioPluralForms(other: "{count} done"),
            zh: LioPluralForms(other: "已完成 {count} 项"),
            fr: LioPluralForms(one: "{count} terminé", many: "{count} terminés", other: "{count} terminés"),
            ja: LioPluralForms(other: "完了 {count}件"),
            ru: LioPluralForms(
                one: "{count} пункт выполнен",
                few: "{count} пункта выполнено",
                many: "{count} пунктов выполнено",
                other: "{count} пункта выполнено"
            ),
            es: LioPluralForms(one: "{count} completado", many: "{count} completados", other: "{count} completados"),
            ko: LioPluralForms(other: "완료 {count}개"),
            de: LioPluralForms(other: "{count} erledigt")
        )
    }

    // MARK: - Tasks

    /// The six steps of going to China (#1979) are one line each: the line is the whole row, with no heading above
    /// it and no explanation under it (`detail` is empty for them).
    static func title(_ task: LioTripTask, _ language: LioLanguage) -> String {
        switch task.kind {
        case .entry:
            LioTripLocaleCopy.pick(
                language,
                en: "Visa-free or visa: use the official channels",
                zh: "免签或签证，走官方渠道",
                fr: "Sans visa ou visa : passez par les voies officielles",
                ja: "ビザ免除またはビザ：公式窓口を確認",
                ru: "Безвизовый въезд или виза: официальные каналы",
                es: "Sin visa o con visa: usa los canales oficiales",
                ko: "무비자 또는 비자: 공식 채널 이용",
                de: "Visumfrei oder Visum: offizielle Wege nutzen"
            )
        case .arrival(let day, let number):
            arrival(day: day, number: number, language)
        case .hotel:
            LioTripLocaleCopy.pick(
                language,
                en: "Pick a hotel",
                zh: "选一家酒店",
                fr: "Choisir un hôtel",
                ja: "ホテルを選ぶ",
                ru: "Выбрать отель",
                es: "Elegir un hotel",
                ko: "호텔 선택",
                de: "Hotel auswählen"
            )
        case .payment:
            LioTripLocaleCopy.pick(
                language,
                en: "Set up Alipay or Weixin Pay",
                zh: "开通支付宝或微信支付",
                fr: "Configurer Alipay ou Weixin Pay",
                ja: "Alipay または Weixin Pay を設定",
                ru: "Настроить Alipay или Weixin Pay",
                es: "Configurar Alipay o Weixin Pay",
                ko: "Alipay 또는 Weixin Pay 설정",
                de: "Alipay oder Weixin Pay einrichten"
            )
        case .internet:
            LioTripLocaleCopy.pick(
                language,
                en: "Get an eSIM or roaming",
                zh: "买好 eSIM 或开漫游",
                fr: "Prévoir une eSIM ou l’itinérance",
                ja: "eSIM またはローミングを準備",
                ru: "Оформить eSIM или роуминг",
                es: "Contratar una eSIM o roaming",
                ko: "eSIM 또는 로밍 준비",
                de: "eSIM oder Roaming besorgen"
            )
        case .local:
            LioTripLocaleCopy.pick(
                language,
                en: "Set up ride codes and taxis",
                zh: "设好乘车码和打车",
                fr: "Préparer les codes transport et taxis",
                ja: "乗車コードとタクシーを準備",
                ru: "Настроить проездные коды и такси",
                es: "Preparar códigos de transporte y taxis",
                ko: "교통 코드와 택시 준비",
                de: "ÖPNV-Codes und Taxis einrichten"
            )
        case .booking(let id, _, _, _):
            LioAttractionBookingRule.all.first { $0.id == id }.map { rule in
                LioTripLocaleCopy.pick(
                    language,
                    en: "Book \(rule.nameEN)",
                    zh: "预约\(rule.nameZH)",
                    fr: "Réserver : \(rule.nameEN)",
                    ja: "予約：\(rule.nameZH)",
                    ru: "Забронировать: \(rule.nameEN)",
                    es: "Reservar: \(rule.nameEN)",
                    ko: "예약: \(rule.nameZH)",
                    de: "\(rule.nameEN) buchen"
                )
            } ?? LioTripLocaleCopy.pick(
                language,
                en: "Book a sight",
                zh: "预约景点",
                fr: "Réserver un site",
                ja: "観光スポットを予約",
                ru: "Забронировать билеты",
                es: "Reservar una atracción",
                ko: "명소 예약",
                de: "Sehenswürdigkeit buchen"
            )
        case .medicalCard:
            LioTripLocaleCopy.pick(
                language,
                en: "Fill in your medical card",
                zh: "填医疗卡和紧急联系人",
                fr: "Remplir votre fiche médicale",
                ja: "医療カードと緊急連絡先を入力",
                ru: "Заполнить медицинскую карту",
                es: "Completar tu ficha médica",
                ko: "의료 카드와 비상 연락처 입력",
                de: "Notfallpass ausfüllen"
            )
        case .landing:
            LioTripLocaleCopy.pick(
                language,
                en: "Passport control, data, hotel",
                zh: "过关、上网、去酒店",
                fr: "Contrôle des passeports, données, hôtel",
                ja: "入国審査・通信・ホテル移動",
                ru: "Паспортный контроль, связь, отель",
                es: "Control migratorio, datos y hotel",
                ko: "입국 심사, 데이터, 호텔 이동",
                de: "Passkontrolle, Netz, Hotel"
            )
        case .checkIn:
            LioTripLocaleCopy.pick(
                language,
                en: "Check in at your hotel",
                zh: "办理入住",
                fr: "S’enregistrer à l’hôtel",
                ja: "ホテルにチェックイン",
                ru: "Заселиться в отель",
                es: "Hacer el check-in en el hotel",
                ko: "호텔 체크인",
                de: "Im Hotel einchecken"
            )
        case .business(let business):
            businessTitle(business, language)
        }
    }

    /// Empty for the six steps: their line is `title`.
    static func detail(_ task: LioTripTask, _ language: LioLanguage) -> String {
        switch task.kind {
        case .entry, .arrival, .payment, .internet, .hotel, .local:
            ""
        case .booking(let id, let visit, let timing, _):
            booking(id: id, visit: visit, timing: timing, language)
        case .medicalCard:
            LioTripLocaleCopy.pick(
                language,
                en: "Allergies, medicines and who to call. Kept on this phone only.",
                zh: "过敏、用药和紧急联系人，只存在这台手机。",
                fr: "Allergies, médicaments et contact d’urgence. Conservé uniquement sur ce téléphone.",
                ja: "アレルギー、服薬情報、緊急連絡先。この端末にのみ保存されます。",
                ru: "Аллергии, лекарства и контакты на экстренный случай. Хранится только на этом телефоне.",
                es: "Alergias, medicamentos y contacto de emergencia. Se guarda solo en este teléfono.",
                ko: "알레르기, 복용 약, 비상 연락처. 이 기기에만 저장됩니다.",
                de: "Allergien, Medikamente und Notfallkontakt. Nur auf diesem iPhone gespeichert."
            )
        case .landing:
            LioTripLocaleCopy.pick(
                language,
                en: "Follow the arrival checklist step by step.",
                zh: "跟着落地清单一步步来。",
                fr: "Suivez la liste d’arrivée étape par étape.",
                ja: "到着チェックリストに沿って順に進めてください。",
                ru: "Выполните пункты списка прибытия шаг за шагом.",
                es: "Sigue la lista de llegada paso a paso.",
                ko: "도착 체크리스트를 순서대로 진행하세요.",
                de: "Folge der Ankunfts-Checkliste Schritt für Schritt."
            )
        case .checkIn:
            LioTripLocaleCopy.pick(
                language,
                en: "Show the front desk the check-in card.",
                zh: "给前台看「办理入住」卡。",
                fr: "Montrez la carte d’enregistrement à la réception.",
                ja: "フロントにチェックイン用カードを見せてください。",
                ru: "Покажите на стойке регистрации карточку заселения.",
                es: "Muestra la tarjeta de registro en la recepción.",
                ko: "프런트에 체크인 카드를 보여주세요.",
                de: "Zeige an der Rezeption die Check-in-Karte."
            )
        case .business(let business):
            businessDetail(business, language)
        }
    }

    // MARK: - Business items (#1765)

    /// Sourced titles are shown as they are; the visa item is only ever "the official channels".
    static func businessTitle(_ task: LioTripBusinessTask, _ language: LioLanguage) -> String {
        if let title = task.title { return title.text(language) }
        switch task.item {
        case .visa:
            return LioTripLocaleCopy.pick(
                language,
                en: "Check the official visa channels",
                zh: "查看官方签证渠道",
                fr: "Consulter les canaux officiels de visa",
                ja: "公式のビザ窓口を確認",
                ru: "Проверить официальные каналы по визам",
                es: "Consultar los canales oficiales de visado",
                ko: "공식 비자 채널 확인",
                de: "Offizielle Visakanäle prüfen"
            )
        case .meeting:
            return LioTripLocaleCopy.pick(
                language,
                en: "Make a meeting card",
                zh: "准备会面卡",
                fr: "Créer une carte de rendez-vous",
                ja: "面談カードを用意",
                ru: "Подготовить карточку встречи",
                es: "Preparar una tarjeta de reunión",
                ko: "미팅 카드 준비",
                de: "Terminkarte erstellen"
            )
        case .cards:
            return LioTripLocaleCopy.pick(
                language,
                en: "Bring your business cards",
                zh: "带上名片",
                fr: "Apporter vos cartes de visite",
                ja: "名刺を持参",
                ru: "Взять визитные карточки",
                es: "Llevar tarjetas de presentación",
                ko: "명함 챙기기",
                de: "Visitenkarten mitnehmen"
            )
        case .registration:
            return LioTripLocaleCopy.pick(
                language,
                en: "Pre-register as a buyer",
                zh: "采购商预登记",
                fr: "Se préinscrire comme acheteur",
                ja: "バイヤー事前登録",
                ru: "Предварительная регистрация закупщика",
                es: "Prerregistrarse como comprador",
                ko: "바이어 사전 등록",
                de: "Als Einkäufer vorab registrieren"
            )
        case .phrases:
            return LioTripLocaleCopy.pick(
                language,
                en: "Business phrases and translation",
                zh: "商务常用语和翻译",
                fr: "Phrases d’affaires et traduction",
                ja: "ビジネス表現と翻訳",
                ru: "Деловые фразы и перевод",
                es: "Frases de negocios y traducción",
                ko: "비즈니스 표현 및 번역",
                de: "Business-Sätze und Übersetzung"
            )
        case .venue:
            return LioTripLocaleCopy.pick(
                language,
                en: "Getting to the venue",
                zh: "去展馆",
                fr: "Se rendre au parc des expositions",
                ja: "会場への行き方",
                ru: "Как добраться до площадки",
                es: "Cómo llegar al recinto",
                ko: "행사장 이동",
                de: "Anfahrt zum Messegelände"
            )
        }
    }

    /// An entry's own text while it is within its review period; afterwards only "go by the official notice".
    /// Items without an entry describe the tool they open and state no facts.
    static func businessDetail(_ task: LioTripBusinessTask, _ language: LioLanguage) -> String {
        if task.source?.officialOnly == true {
            return LioTripLocaleCopy.pick(
                language,
                en: "This may have changed since it was checked. Go by the latest official notice; the official pages are below.",
                zh: "核对后可能有变化，以官方最新通知为准，官方页面在下面。",
                fr: "Cela a pu changer depuis la dernière vérification. Suivez le dernier avis officiel ; les pages officielles figurent ci-dessous.",
                ja: "確認後に変更された可能性があります。最新の公式発表に従ってください。公式ページは下にあります。",
                ru: "После проверки правила могли измениться. Ориентируйтесь на последние официальные объявления; ссылки ниже.",
                es: "Esto puede haber cambiado desde la última revisión. Sigue el aviso oficial más reciente; las páginas oficiales están abajo.",
                ko: "확인 이후 변경되었을 수 있습니다. 최신 공식 공지를 따라주세요. 공식 페이지는 아래에 있습니다.",
                de: "Seit der letzten Prüfung kann sich etwas geändert haben. Es gilt die aktuelle offizielle Mitteilung; die offiziellen Seiten stehen unten."
            )
        }
        if let text = task.text { return text.text(language) }
        switch task.item {
        case .meeting:
            return LioTripLocaleCopy.pick(
                language,
                en: "Who you are meeting, when and where, in large Chinese for the driver or the front desk.",
                zh: "约见的人、时间和地点，用大字中文给司机或前台看。",
                fr: "Interlocuteur, heure et lieu en grands caractères chinois à montrer au chauffeur ou à la réception.",
                ja: "会う相手・日時・場所を大きな中国語で表示し、運転手や受付に見せられます。",
                ru: "С кем, когда и где вы встречаетесь — крупным шрифтом на китайском для водителя или ресепшена.",
                es: "Con quién te reúnes, cuándo y dónde, en caracteres chinos grandes para el conductor o la recepción.",
                ko: "만날 사람, 시간, 장소를 큰 중국어 글씨로 기사나 프런트에 보여줄 수 있습니다.",
                de: "Wen du triffst, wann und wo – in großer chinesischer Schrift für Fahrer oder Rezeption."
            )
        case .cards:
            return LioTripLocaleCopy.pick(
                language,
                en: "For the fair and your meetings. Tick it when they are packed.",
                zh: "展会和会面时用，收好后自己勾上。",
                fr: "Pour le salon et vos rendez-vous. Cochez une fois dans vos bagages.",
                ja: "展示会や打ち合わせ用です。入れたらチェックしてください。",
                ru: "Для выставки и встреч. Отметьте, когда уложите их с собой.",
                es: "Para la feria y tus reuniones. Márcalo cuando las hayas guardado.",
                ko: "전시회와 미팅에 사용합니다. 챙기신 뒤 체크하세요.",
                de: "Für die Messe und deine Termine. Hake es ab, sobald sie eingepackt sind."
            )
        case .phrases:
            return LioTripLocaleCopy.pick(
                language,
                en: "Translation is in Tools; business phrases are under Show Cards › Business.",
                zh: "翻译在工具里；商务常用语在「出示卡」的「商务」里。",
                fr: "La traduction est dans Outils ; les phrases d’affaires se trouvent dans Cartes à montrer › Affaires.",
                ja: "翻訳はツール内に、ビジネス表現は「提示カード › ビジネス」にあります。",
                ru: "Перевод доступен в Инструментах; деловые фразы — в «Карточки › Бизнес».",
                es: "La traducción está en Herramientas; las frases de negocios, en Tarjetas para mostrar › Negocios.",
                ko: "번역은 도구에, 비즈니스 표현은 ‘보여주기 카드 › 비즈니스’에 있습니다.",
                de: "Übersetzung findest du unter Tools; Business-Sätze unter Zeigekarten › Business."
            )
        case .registration, .visa, .venue:
            return LioTripLocaleCopy.pick(
                language,
                en: "Go by the latest official notice.",
                zh: "以官方最新通知为准。",
                fr: "Référez-vous au dernier avis officiel.",
                ja: "最新の公式発表に従ってください。",
                ru: "Ориентируйтесь на последние официальные объявления.",
                es: "Consulta el aviso oficial más reciente.",
                ko: "최신 공식 공지를 기준으로 확인하세요.",
                de: "Richte dich nach der aktuellsten offiziellen Mitteilung."
            )
        }
    }

    /// Under every sourced business item: official rules apply, and the day the entry was checked.
    static func businessSource(_ source: LioTripBusinessTask.Source, _ language: LioLanguage) -> String {
        let checked = dayText(source.checkedOn, language)
        return LioTripLocaleCopy.pick(
            language,
            en: "Official notices apply · checked \(checked)",
            zh: "以官方为准 · 核对于 \(checked)",
            fr: "Les avis officiels font foi · vérifié le \(checked)",
            ja: "公式発表優先 · 確認日 \(checked)",
            ru: "Действуют официальные правила · проверено \(checked)",
            es: "Prevalecen los avisos oficiales · revisado el \(checked)",
            ko: "공식 공지 우선 · 확인일 \(checked)",
            de: "Offizielle Hinweise gelten · geprüft am \(checked)"
        )
    }

    /// "Arriving 8 Dec · CA1234", or the ask while the day is not given.
    static func arrival(day: LioTripDay?, number: String?, _ language: LioLanguage) -> String {
        guard let day else {
            return LioTripLocaleCopy.pick(
                language,
                en: "Add your arrival day and flight or train",
                zh: "填到达日期和航班或车次",
                fr: "Ajoutez votre date d’arrivée et votre vol ou train",
                ja: "到着日と便名または列車番号を入力",
                ru: "Укажите дату прибытия и рейс или поезд",
                es: "Añade tu fecha de llegada y vuelo o tren",
                ko: "도착일과 항공편 또는 열차 번호 입력",
                de: "Ankunftstag sowie Flug oder Zug hinzufügen"
            )
        }
        let date = dayText(day, language)
        let when = LioTripLocaleCopy.pick(
            language,
            en: "Arriving \(date)",
            zh: "\(date)到达",
            fr: "Arrivée le \(date)",
            ja: "\(date) 到着",
            ru: "Прибытие \(date)",
            es: "Llegada el \(date)",
            ko: "\(date) 도착",
            de: "Ankunft am \(date)"
        )
        return [when, number].compactMap { $0 }.joined(separator: " · ")
    }

    static func booking(id: String, visit: LioTripDay?, timing: LioTripBookingTiming, _ language: LioLanguage) -> String {
        let visitText = visit.map { day in
            let date = dayText(day, language)
            return LioTripLocaleCopy.pick(
                language,
                en: "Visit \(date)",
                zh: "\(date)参观",
                fr: "Visite le \(date)",
                ja: "\(date) 見学",
                ru: "Визит \(date)",
                es: "Visita el \(date)",
                ko: "\(date) 방문",
                de: "Besuch am \(date)"
            )
        }
        func joined(_ second: String) -> String { [visitText, second].compactMap { $0 }.joined(separator: " · ") }
        switch timing {
        case .opensAt(let date):
            let day = LioTripDay(date: date, timeZone: LioTripChecklist.beijing)
            let dayLabel = dayText(day, language)
            let clock = LioAttractionBookingRule.Clock(
                hour: LioAttractionBookingRule.calendar.component(.hour, from: date),
                minute: LioAttractionBookingRule.calendar.component(.minute, from: date)
            ).text
            return joined(LioTripLocaleCopy.pick(
                language,
                en: "tickets open \(dayLabel) at \(clock), Beijing time",
                zh: "\(dayLabel) \(clock) 放票（北京时间）",
                fr: "ouverture des billets le \(dayLabel) à \(clock) (heure de Pékin)",
                ja: "\(dayLabel) \(clock) 発売開始（北京時間）",
                ru: "продажа билетов откроется \(dayLabel) в \(clock) (пекинское время)",
                es: "la venta abre el \(dayLabel) a las \(clock) (hora de Pekín)",
                ko: "\(dayLabel) \(clock) 예매 시작(베이징 시간)",
                de: "Ticketverkauf ab \(dayLabel) um \(clock) Uhr (Pekinger Zeit)"
            ))
        case .opensOn(let day):
            let dayLabel = dayText(day, language)
            return joined(LioTripLocaleCopy.pick(
                language,
                en: "booking opens \(dayLabel); release time not published",
                zh: "\(dayLabel)起可约，官方未公布放票时间",
                fr: "réservation ouverte le \(dayLabel) ; heure d’ouverture non publiée",
                ja: "\(dayLabel)から予約可（発売時刻は未公表）",
                ru: "бронирование откроется \(dayLabel); время старта не опубликовано",
                es: "reservas desde el \(dayLabel); hora de apertura no publicada",
                ko: "\(dayLabel)부터 예약 가능(오픈 시각 미공개)",
                de: "Buchung ab \(dayLabel); genaue Uhrzeit nicht veröffentlicht"
            ))
        case .openNow:
            return joined(LioTripLocaleCopy.pick(
                language,
                en: "booking is open now",
                zh: "现在可以预约",
                fr: "réservation ouverte",
                ja: "現在予約できます",
                ru: "бронирование открыто",
                es: "reservas abiertas ahora",
                ko: "지금 예약 가능",
                de: "Buchung jetzt geöffnet"
            ))
        case .windowNotPublished:
            return joined(LioTripLocaleCopy.pick(
                language,
                en: "how far ahead you can book is not published",
                zh: "官方未公布提前几天放票",
                fr: "délai de réservation anticipée non publié",
                ja: "何日前から予約できるかは未公表",
                ru: "срок начала бронирования не опубликован",
                es: "no se publica con cuánta antelación se puede reservar",
                ko: "사전 예약 가능 일수는 미공개",
                de: "Vorlaufzeit für die Buchung nicht veröffentlicht"
            ))
        case .checkOfficial:
            return LioTripLocaleCopy.pick(
                language,
                en: "Rules may have changed; check the official channel.",
                zh: "规则可能已变化，请查官方渠道。",
                fr: "Les règles ont pu changer ; consultez le site officiel.",
                ja: "規則が変更された可能性があります。公式窓口でご確認ください。",
                ru: "Правила могли измениться; проверьте официальный источник.",
                es: "Las reglas pueden haber cambiado; revisa el canal oficial.",
                ko: "규정이 변경되었을 수 있습니다. 공식 채널을 확인하세요.",
                de: "Regeln können sich geändert haben; prüfe den offiziellen Kanal."
            )
        case .noVisitDay:
            return LioTripLocaleCopy.pick(
                language,
                en: "Real-name booking. Pick a visit day to set a release reminder.",
                zh: "需实名预约，选好参观日就能设放票提醒。",
                fr: "Réservation nominative. Choisissez une date de visite pour programmer un rappel.",
                ja: "実名予約が必要です。見学日を選ぶと発売リマインダーを設定できます。",
                ru: "Именное бронирование. Выберите дату визита, чтобы настроить напоминание.",
                es: "Reserva nominativa. Elige el día de visita para crear un recordatorio.",
                ko: "실명 예약 필수입니다. 방문일을 선택하면 예매 알림을 설정할 수 있습니다.",
                de: "Buchung auf deinen Namen. Wähle einen Besuchstag für eine Freigabe-Erinnerung."
            )
        }
    }

    /// The rule's official channel and the day it was checked, under every booking task.
    static func bookingSource(id: String, _ language: LioLanguage) -> String? {
        guard let rule = LioAttractionBookingRule.all.first(where: { $0.id == id }) else { return nil }
        let channel = rule.officialChannel.name(language)
        let checked = checkedText(rule.checkedOn, language)
        return LioTripLocaleCopy.pick(
            language,
            en: "Official rules apply · \(channel) · checked \(checked)",
            zh: "以官方为准 · \(channel) · 核对于 \(checked)",
            fr: "Règles officielles · \(channel) · vérifié le \(checked)",
            ja: "公式規則優先 · \(channel) · 確認日 \(checked)",
            ru: "Действуют официальные правила · \(channel) · проверено \(checked)",
            es: "Reglas oficiales · \(channel) · revisado el \(checked)",
            ko: "공식 규정 우선 · \(channel) · 확인일 \(checked)",
            de: "Offizielle Regeln gelten · \(channel) · geprüft am \(checked)"
        )
    }

    static func checkedText(_ day: String, _ language: LioLanguage) -> String {
        LioTripDay(day).map { dayText($0, language) } ?? day
    }

    static func reminderSet(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Reminder set",
            zh: "已设提醒",
            fr: "Rappel activé",
            ja: "通知設定済み",
            ru: "Напоминание включено",
            es: "Recordatorio activado",
            ko: "알림 설정됨",
            de: "Erinnerung aktiv"
        )
    }

    static func status(_ task: LioTripTask, _ language: LioLanguage) -> String {
        switch task.done {
        case .open:
            LioTripLocaleCopy.pick(
                language,
                en: "Not done",
                zh: "未完成",
                fr: "À faire",
                ja: "未完了",
                ru: "Не выполнено",
                es: "Pendiente",
                ko: "미완료",
                de: "Offen"
            )
        case .ticked:
            LioTripLocaleCopy.pick(
                language,
                en: "Done",
                zh: "已完成",
                fr: "Terminé",
                ja: "完了",
                ru: "Выполнено",
                es: "Hecho",
                ko: "완료",
                de: "Erledigt"
            )
        case .automatic:
            LioTripLocaleCopy.pick(
                language,
                en: "Done, from your saved details",
                zh: "已完成（按已保存的信息）",
                fr: "Terminé selon vos informations enregistrées",
                ja: "完了（保存済みの情報から判定）",
                ru: "Выполнено по сохранённым данным",
                es: "Hecho según tus datos guardados",
                ko: "완료(저장된 정보 기준)",
                de: "Erledigt (aus deinen gespeicherten Angaben)"
            )
        case .followsArrival:
            LioTripLocaleCopy.pick(
                language,
                en: "Done in Arrival Mode",
                zh: "已在落地模式勾选",
                fr: "Terminé dans le mode Arrivée",
                ja: "到着モードで完了済み",
                ru: "Выполнено в режиме прибытия",
                es: "Hecho en el modo Llegada",
                ko: "도착 모드에서 완료됨",
                de: "Im Ankunftsmodus erledigt"
            )
        }
    }

    static func go(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Go",
            zh: "去办",
            fr: "Ouvrir",
            ja: "進む",
            ru: "Открыть",
            es: "Ir",
            ko: "열기",
            de: "Öffnen"
        )
    }
}
