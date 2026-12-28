#if os(iOS)
import SwiftUI

/// 工具 → 景点预约: popular sights grouped by city, each with its booking rule in one line.
struct LioAttractionBookingView: View {
    let language: LioLanguage
    var center: any LioAttractionReminderCenter = LioSystemReminderCenter()
    var today: Date = .now
    /// The signed-in account's reminders (#1922); outside a signed-in host (previews) the shared one.
    @Environment(\.lioReminderScope) private var reminderScope
    private var reminders: LioAttractionReminderScheduler {
        LioAttractionReminderScheduler(center: center, scope: reminderScope ?? LioAttractionReminderScope(account: nil))
    }
    /// #1739: the trip's city (Chinese name) is listed first, and its visit day fills each reminder's date.
    var tripCityZH: String? = nil
    var visit: LioTripDay? = nil

    private var cities: [(String, [LioAttractionBookingRule])] {
        var order: [String] = []
        var groups: [String: [LioAttractionBookingRule]] = [:]
        for rule in LioAttractionBookingRule.all {
            let city = rule.city(language)
            if groups[city] == nil {
                if rule.cityZH == tripCityZH { order.insert(city, at: 0) } else { order.append(city) }
            }
            groups[city, default: []].append(rule)
        }
        return order.map { ($0, groups[$0] ?? []) }
    }

    var body: some View {
        ScrollView { content }
            .foregroundStyle(LioTheme.ink)
            .lioPageCanvas() // G1 (#2681): the Tools canvas, like the hub it opens from.
            .tint(LioTheme.vermilion)
            .navigationTitle(LioTripLocaleCopy.pick(
                language,
                en: "Sight Bookings",
                zh: "景点预约",
                fr: "Réservations de visites",
                ja: "観光スポット予約",
                ru: "Бронирование билетов",
                es: "Reservas de visitas",
                ko: "명소 예약",
                de: "Ticket-Reservierungen"
            ))
            .navigationBarTitleDisplayMode(.inline)
    }

    var content: some View {
            VStack(alignment: .leading, spacing: 20) {
                Text(LioTripLocaleCopy.pick(
                    language,
                    en: "Many museums and landmarks in China need a real-name booking days ahead. Here is when tickets open, and Lio can remind you.",
                    zh: "国内不少博物馆和景点需要提前几天实名预约。这里列出什么时候放票，Lio 可以提醒你。",
                    fr: "De nombreux musées et sites en Chine demandent une réservation nominative plusieurs jours à l’avance. Voici les ouvertures de billets, et Lio peut vous prévenir.",
                    ja: "中国の多くの博物館や名所では数日前の実名予約が必要です。発売時期を確認でき、Lio がリマインドできます。",
                    ru: "Многие музеи и достопримечательности Китая требуют именного бронирования за несколько дней. Здесь указано время открытия продаж, и Lio может напомнить.",
                    es: "Muchos museos y monumentos de China requieren reserva nominativa días antes. Aquí verás cuándo abren las entradas y Lio puede avisarte.",
                    ko: "중국의 많은 박물관과 명소는 며칠 전 실명 예약이 필요합니다. 예매 오픈 시점을 확인하고 Lio 알림을 설정할 수 있습니다.",
                    de: "Viele Museen und Wahrzeichen in China erfordern Tage im Voraus eine namentliche Buchung. Hier siehst du, wann Tickets freigeschaltet werden – und Lio kann dich erinnern."
                ))
                    .foregroundStyle(LioTheme.inkSecondary)
                ForEach(cities, id: \.0) { city, rules in
                    VStack(alignment: .leading, spacing: 10) {
                        // G5 (#2681): the shared section heading.
                        Text(city).lioTypeface(.section).accessibilityAddTraits(.isHeader)
                        ForEach(rules) { rule in
                            NavigationLink {
                                LioAttractionBookingDetail(rule: rule, language: language, reminders: reminders, today: today,
                                                           visit: visit?.start(in: LioAttractionBookingRule.calendar.timeZone))
                            } label: {
                                row(rule)
                            }
                            .buttonStyle(.plain)
                            .accessibilityIdentifier("lio.booking.rule.\(rule.id)")
                        }
                    }
                }
                Text(LioAttractionBookingRule.officialFirst(language))
                    .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
            }
            .padding(18)
            .frame(maxWidth: .infinity, alignment: .leading)
            .foregroundStyle(LioTheme.ink)
            .tint(LioTheme.vermilion)
    }

    private func row(_ rule: LioAttractionBookingRule) -> some View {
        HStack(alignment: .top, spacing: 12) {
            VStack(alignment: .leading, spacing: 6) {
                // G4 (#2681): the Chinese name on top, as on the gate and the booking page; non-Chinese under it.
                Text(rule.nameZH).lioTypeface(.hanziStop, text: rule.nameZH)
                    // R1 (#2782): VoiceOver reads the Chinese name in a Chinese voice on every screen language.
                    .accessibilityLabel(LioSpeech.chinese(rule.nameZH))
                if language != .chinese {
                    Text(rule.nameEN).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                }
                LioAttractionBookingBadge(rule: rule, language: language, today: today)
            }
            Spacer(minLength: 0)
            Image(systemName: "chevron.right").foregroundStyle(LioTheme.inkSecondary).accessibilityHidden(true)
        }
        .padding(14)
        .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }
}

/// One line under an itinerary stop, roadbook entry or Lio answer that names a sight with a rule.
struct LioAttractionBookingBadge: View {
    let rule: LioAttractionBookingRule
    let language: LioLanguage
    var today: Date = .now

    private var symbol: String {
        switch rule.requirement {
        case .required: "ticket"
        case .bookingOrOnSite, .notRequired: "checkmark.circle"
        case .unknown: "questionmark.circle"
        }
    }

    var body: some View {
        Label(rule.summary(language, on: today), systemImage: symbol)
            .font(.subheadline)
            // G2 (#2681): ink for "booking required", secondary otherwise; vermilion stays for the page's one action.
            .foregroundStyle(rule.requirement == .required ? LioTheme.ink : LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityIdentifier("lio.booking.badge.\(rule.id)")
    }
}

/// Opens one sight's rule from a trip place (#1740). The reminders are set under the signed-in account's own
/// identifier prefix (#1922), the same one the list uses, so a place opened from a trip cannot leak into the shared scope.
struct LioAttractionBookingRouteDetail: View {
    let rule: LioAttractionBookingRule
    let language: LioLanguage
    @Environment(\.lioReminderScope) private var reminderScope

    var body: some View {
        LioAttractionBookingDetail(
            rule: rule, language: language,
            reminders: LioAttractionReminderScheduler(
                center: LioSystemReminderCenter(), scope: reminderScope ?? LioAttractionReminderScope(account: nil)))
    }
}

struct LioAttractionBookingDetail: View {
    let rule: LioAttractionBookingRule
    let language: LioLanguage
    let reminders: LioAttractionReminderScheduler
    @Environment(\.lioConsentSessionIsCurrent) private var sessionIsCurrent
    var today: Date = .now
    @State private var visit: Date
    @State private var scheduled = false
    @State private var notice: String?
    @State private var working = false
    @State private var safariTarget: LioSafariDestination?

    init(rule: LioAttractionBookingRule, language: LioLanguage, reminders: LioAttractionReminderScheduler,
         today: Date = .now, visit: Date? = nil) {
        self.rule = rule
        self.language = language
        self.reminders = reminders
        self.today = today
        let calendar = LioAttractionBookingRule.calendar
        _visit = State(initialValue: visit ?? calendar.date(byAdding: .day, value: 10, to: calendar.startOfDay(for: today)) ?? today)
    }

    private var stale: Bool { rule.isStale(on: today) }
    private var request: LioAttractionReminder.Request? {
        reminders.request(for: rule, visit: visit, now: today, language: language)
    }

    var body: some View {
        ScrollView { content }
            .foregroundStyle(LioTheme.ink)
            .lioPageCanvas() // G1 (#2681): the Tools canvas, like the hub it opens from.
            .tint(LioTheme.vermilion)
            .navigationTitle(rule.name(language))
            .navigationBarTitleDisplayMode(.inline)
            .task(id: request?.id) {
                if let id = request?.id { scheduled = await reminders.isScheduled(id) } else { scheduled = false }
            }
            .lioInAppSafari(item: $safariTarget, language: language)
    }

    var content: some View {
            VStack(alignment: .leading, spacing: 20) {
                VStack(alignment: .leading, spacing: 6) {
                    // G4 (#2681): the Chinese name on top, the non-Chinese one under it.
                    Text(rule.nameZH).lioTypeface(.hanziTitle, text: rule.nameZH).accessibilityAddTraits(.isHeader)
                        .accessibilityLabel(LioSpeech.chinese(rule.nameZH))
                    if language != .chinese { Text(rule.nameEN).foregroundStyle(LioTheme.inkSecondary) }
                    LioAttractionBookingBadge(rule: rule, language: language, today: today)
                }
                if !stale { facts }
                reminder
                links
                sources
            }
            .padding(18)
            .frame(maxWidth: .infinity, alignment: .leading)
            .foregroundStyle(LioTheme.ink)
            .tint(LioTheme.vermilion)
            .environment(\.timeZone, LioAttractionBookingRule.calendar.timeZone)
    }

    private var facts: some View {
        VStack(alignment: .leading, spacing: 10) {
            Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 12, verticalSpacing: 10) {
            fact(LioTripLocaleCopy.pick(language, en: "Booking", zh: "预约", fr: "Réservation", ja: "予約", ru: "Бронирование", es: "Reserva", ko: "예약", de: "Buchung"), requirementText)
            if let days = rule.windowDays {
                let dayLabel = LioTripLocaleCopy.days(days, language)
                fact(
                    LioTripLocaleCopy.pick(language, en: "Book ahead", zh: "最多提前", fr: "À l’avance", ja: "予約開始", ru: "За сколько дней", es: "Antelación", ko: "사전 예약", de: "Vorlauf"),
                    LioTripLocaleCopy.pick(
                        language,
                        en: "Up to \(dayLabel)",
                        zh: "\(days) 天",
                        fr: "Jusqu’à \(dayLabel)",
                        ja: "最大\(dayLabel)前",
                        ru: "Максимум за \(dayLabel)",
                        es: "Hasta \(dayLabel)",
                        ko: "최대 \(dayLabel) 전",
                        de: "Bis zu \(dayLabel) vorher"
                    )
                )
            }
            if rule.requirement == .required || rule.requirement == .bookingOrOnSite {
                fact(
                    LioTripLocaleCopy.pick(language, en: "Tickets open", zh: "放票时间", fr: "Ouverture", ja: "発売時刻", ru: "Открытие продаж", es: "Apertura", ko: "예매 오픈", de: "Ticketfreigabe"),
                    rule.releaseTime.map { release in
                        LioTripLocaleCopy.pick(
                            language,
                            en: "\(release.text) Beijing time",
                            zh: "北京时间 \(release.text)",
                            fr: "\(release.text) (heure de Pékin)",
                            ja: "\(release.text)（北京時間）",
                            ru: "\(release.text) (пекинское время)",
                            es: "\(release.text) (hora de Pekín)",
                            ko: "\(release.text)(베이징 시간)",
                            de: "\(release.text) Uhr (Pekinger Zeit)"
                        )
                    } ?? LioTripLocaleCopy.pick(
                        language,
                        en: "Not published",
                        zh: "官方未写",
                        fr: "Non publié",
                        ja: "未公表",
                        ru: "Не опубликовано",
                        es: "No publicado",
                        ko: "미공개",
                        de: "Nicht veröffentlicht"
                    )
                )
            }
            fact(
                LioTripLocaleCopy.pick(language, en: "Passport", zh: "护照", fr: "Passeport", ja: "パスポート", ru: "Паспорт", es: "Pasaporte", ko: "여권", de: "Reisepass"),
                rule.passport == .accepted
                    ? LioTripLocaleCopy.pick(
                        language,
                        en: "Accepted for booking",
                        zh: "可用护照预约",
                        fr: "Accepté pour la réservation",
                        ja: "パスポートで予約可",
                        ru: "Принимается для бронирования",
                        es: "Aceptado para reservar",
                        ko: "여권으로 예약 가능",
                        de: "Für Buchung akzeptiert"
                    )
                    : LioTripLocaleCopy.pick(
                        language,
                        en: "Not mentioned in the rules",
                        zh: "官方规则未提护照",
                        fr: "Non précisé dans les règles",
                        ja: "公式規則に記載なし",
                        ru: "Не указано в правилах",
                        es: "No mencionado en las reglas",
                        ko: "공식 규정에 언급 없음",
                        de: "In den Regeln nicht erwähnt"
                    )
            )
            if let closed = closedText {
                fact(LioTripLocaleCopy.pick(language, en: "Closed", zh: "闭馆", fr: "Fermeture", ja: "休館日", ru: "Выходной", es: "Cerrado", ko: "휴관일", de: "Ruhetag"), closed)
            }
            }
            ForEach(rule.limits(language) + rule.notes(language), id: \.self) { line in
                Label(line, systemImage: "info.circle").font(.subheadline).fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private var requirementText: String {
        switch rule.requirement {
        case .required:
            LioTripLocaleCopy.pick(
                language,
                en: "Real-name booking required",
                zh: "需实名预约",
                fr: "Réservation nominative requise",
                ja: "実名予約必須",
                ru: "Требуется именное бронирование",
                es: "Reserva nominativa obligatoria",
                ko: "실명 예약 필수",
                de: "Namentliche Buchung erforderlich"
            )
        case .bookingOrOnSite:
            LioTripLocaleCopy.pick(
                language,
                en: "Book ahead or buy on site",
                zh: "可预约，也可现场购票",
                fr: "Réservation ou achat sur place",
                ja: "予約または当日券購入",
                ru: "Бронь заранее или билет на месте",
                es: "Reserva previa o compra en el lugar",
                ko: "사전 예약 또는 현장 구매",
                de: "Vorab buchen oder vor Ort kaufen"
            )
        case .notRequired:
            LioTripLocaleCopy.pick(
                language,
                en: "Not needed for regular galleries",
                zh: "常设展免预约",
                fr: "Non requis pour les galeries permanentes",
                ja: "常設展は予約不要",
                ru: "Для постоянных залов не требуется",
                es: "No necesario para salas permanentes",
                ko: "상설 전시 예약 불필요",
                de: "Für Dauerausstellungen nicht nötig"
            )
        case .unknown:
            LioTripLocaleCopy.pick(
                language,
                en: "Not listed yet",
                zh: "暂未收录",
                fr: "Pas encore répertorié",
                ja: "未掲載",
                ru: "Пока нет данных",
                es: "Aún sin listar",
                ko: "아직 미등록",
                de: "Noch nicht aufgeführt"
            )
        }
    }

    private var closedText: String? {
        guard let days = rule.closedWeekdays else { return nil }
        if days.isEmpty {
            return LioTripLocaleCopy.pick(
                language,
                en: "Open every day",
                zh: "每天开放",
                fr: "Ouvert tous les jours",
                ja: "毎日開館",
                ru: "Открыто ежедневно",
                es: "Abierto todos los días",
                ko: "매일 운영",
                de: "Täglich geöffnet"
            )
        }
        let namesArray: [String]
        if language == .english {
            namesArray = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
        } else if language == .chinese {
            namesArray = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"]
        } else {
            var calendar = Calendar(identifier: .gregorian)
            calendar.locale = language.locale
            namesArray = calendar.standaloneWeekdaySymbols
        }
        let selected = days.sorted().map { namesArray[($0 - 1) % 7] }
        let names: String
        if language == .english {
            names = selected.joined(separator: ", ")
        } else if language == .chinese {
            names = selected.joined(separator: "、")
        } else {
            names = LioLocalizedFormat.list(selected, kind: .and, language: language)
        }
        let holidayNote = LioTripLocaleCopy.pick(
            language,
            en: " (open on public holidays)",
            zh: "（法定节假日除外）",
            fr: " (ouvert les jours fériés)",
            ja: "（祝日を除く）",
            ru: " (открыто в праздничные дни)",
            es: " (abierto en festivos)",
            ko: " (공휴일 제외)",
            de: " (an Feiertagen geöffnet)"
        )
        return rule.openOnPublicHolidays ? names + holidayNote : names
    }

    private func fact(_ title: String, _ value: String) -> some View {
        GridRow {
            Text(title).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
            Text(value).font(.body).fixedSize(horizontal: false, vertical: true)
        }
        .accessibilityElement(children: .combine)
    }

    @ViewBuilder private var reminder: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(LioTripLocaleCopy.pick(
                language,
                en: "Release reminder",
                zh: "放票提醒",
                fr: "Rappel d’ouverture",
                ja: "発売リマインダー",
                ru: "Напоминание о старте продаж",
                es: "Recordatorio de apertura",
                ko: "예매 오픈 알림",
                de: "Freigabe-Erinnerung"
            )).lioTypeface(.section).accessibilityAddTraits(.isHeader)
            DatePicker(
                LioTripLocaleCopy.pick(
                    language,
                    en: "Visit day",
                    zh: "参观日",
                    fr: "Jour de visite",
                    ja: "見学日",
                    ru: "Дата визита",
                    es: "Día de visita",
                    ko: "방문일",
                    de: "Besuchstag"
                ),
                selection: $visit,
                in: LioAttractionBookingRule.calendar.startOfDay(for: today)...,
                displayedComponents: .date
            )
                .environment(\.calendar, LioAttractionBookingRule.calendar)
                .environment(\.locale, {
                    switch language {
                    case .chinese: Locale(identifier: "zh_CN")
                    case .english: Locale(identifier: "en_GB")
                    case .french, .japanese, .russian, .spanish, .korean, .german: language.locale
                    }
                }())
                .frame(minHeight: 44)
            if rule.closedOn(visit) {
                Label(LioTripLocaleCopy.pick(
                    language,
                    en: "Closed on this day. Pick another day unless it is a public holiday.",
                    zh: "这一天闭馆（法定节假日除外），建议换一天。",
                    fr: "Fermé ce jour-là (sauf jour férié). Choisissez une autre date.",
                    ja: "この日は休館日です（祝日を除く）。別日をご検討ください。",
                    ru: "В этот день закрыто (кроме праздников). Выберите другую дату.",
                    es: "Cerrado ese día (salvo festivo). Elige otra fecha.",
                    ko: "이날은 휴관일입니다(공휴일 제외). 다른 날을 선택해 주세요.",
                    de: "An diesem Tag geschlossen (außer an Feiertagen). Wähle einen anderen Tag."
                ), systemImage: "exclamationmark.triangle")
                    .font(.subheadline)
            }
            Text(planText).font(.subheadline).fixedSize(horizontal: false, vertical: true)
            if let request {
                Button {
                    Task { await toggle(request) }
                } label: {
                    Label(
                        scheduled
                            ? LioTripLocaleCopy.pick(language, en: "Cancel reminder", zh: "取消提醒", fr: "Annuler le rappel", ja: "リマインダーを解除", ru: "Отменить напоминание", es: "Cancelar recordatorio", ko: "알림 취소", de: "Erinnerung löschen")
                            : LioTripLocaleCopy.pick(language, en: "Remind me", zh: "提醒我", fr: "Me rappeler", ja: "リマインド", ru: "Напомнить", es: "Recordarme", ko: "알림 받기", de: "Erinnern"),
                        systemImage: scheduled ? "bell.slash" : "bell"
                    )
                        .foregroundStyle(LioTheme.onVermilion)
                        .frame(maxWidth: .infinity, minHeight: 44)
                }
                .buttonStyle(.borderedProminent)
                .disabled(working)
                .accessibilityIdentifier("lio.booking.remind")
            }
            if let notice { Text(notice).font(.footnote).foregroundStyle(LioTheme.inkSecondary) }
            Text(LioTripLocaleCopy.pick(
                language,
                en: "Reminders stay on this iPhone as local notifications; nothing is uploaded.",
                zh: "提醒只在本机用系统通知，不上传任何数据。",
                fr: "Les rappels restent sur cet iPhone sous forme de notifications locales ; rien n’est envoyé.",
                ja: "リマインダーはこの iPhone のローカル通知として保存され、送信されません。",
                ru: "Напоминания хранятся только на этом iPhone как локальные уведомления и никуда не отправляются.",
                es: "Los recordatorios permanecen en este iPhone como notificaciones locales; no se sube ningún dato.",
                ko: "알림은 이 iPhone의 로컬 알림으로만 저장되며 외부로 전송되지 않습니다.",
                de: "Erinnerungen bleiben als lokale Mitteilungen auf diesem iPhone; nichts wird hochgeladen."
            ))
                .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private var planText: String {
        let timeZone = LioAttractionBookingRule.calendar.timeZone
        switch LioAttractionReminder.plan(for: rule, visit: visit, now: today) {
        case .exact(let opens, let fire):
            let opensText = LioTripLocaleCopy.abbreviatedDateTime(opens, language: language, timeZone: timeZone)
            let fireText = LioTripLocaleCopy.abbreviatedDateTime(fire, language: language, timeZone: timeZone)
            return LioTripLocaleCopy.pick(
                language,
                en: "Tickets open \(opensText) Beijing time. Lio reminds you at \(fireText).",
                zh: "北京时间 \(opensText) 放票，Lio 会在 \(fireText) 提醒你。",
                fr: "Ouverture des billets le \(opensText) (heure de Pékin). Lio vous rappelle à \(fireText).",
                ja: "北京時間 \(opensText) に発売開始。Lio が \(fireText) にお知らせします。",
                ru: "Продажи откроются \(opensText) (пекинское время). Lio напомнит в \(fireText).",
                es: "Las entradas abren el \(opensText) (hora de Pekín). Lio te avisará el \(fireText).",
                ko: "베이징 시간 \(opensText)에 예매가 열리며 \(fireText)에 알려 드립니다.",
                de: "Ticketverkauf ab \(opensText) Pekinger Zeit. Lio erinnert dich am \(fireText)."
            )
        case .firstDay(let day, _):
            let dayText = LioTripLocaleCopy.abbreviatedDate(day, language: language, timeZone: timeZone)
            return LioTripLocaleCopy.pick(
                language,
                en: "Booking opens on \(dayText); the release time is not published, so Lio reminds you that morning.",
                zh: "\(dayText) 起可预约，官方未写放票时间，Lio 当天上午提醒你。",
                fr: "Réservation ouverte le \(dayText) ; heure non publiée, Lio vous rappellera le matin même.",
                ja: "\(dayText)から予約可。発売時刻は未公表のため、当日午前にお知らせします。",
                ru: "Бронирование откроется \(dayText); время старта не опубликовано, поэтому Lio напомнит утром того дня.",
                es: "Reservas desde el \(dayText); la hora no se ha publicado, así que Lio te avisará esa mañana.",
                ko: "\(dayText)부터 예약 가능하며 오픈 시각이 미공개이므로 당일 오전에 알려 드립니다.",
                de: "Buchung ab \(dayText); die genaue Uhrzeit ist nicht veröffentlicht, daher erinnert Lio dich an diesem Morgen."
            )
        case .opensSoon(let opens):
            let opensText = LioTripLocaleCopy.abbreviatedDateTime(opens, language: language, timeZone: timeZone)
            return LioTripLocaleCopy.pick(
                language,
                en: "Tickets open at \(opensText) Beijing time, in a few minutes.",
                zh: "北京时间 \(opensText) 放票，马上就到。",
                fr: "Ouverture des billets à \(opensText) (heure de Pékin), dans quelques minutes.",
                ja: "北京時間 \(opensText) にまもなく発売開始です。",
                ru: "Продажи откроются в \(opensText) (пекинское время), уже скоро.",
                es: "Las entradas abren el \(opensText) (hora de Pekín), en pocos minutos.",
                ko: "베이징 시간 \(opensText)에 곧 예매가 시작됩니다.",
                de: "Tickets öffnen in wenigen Minuten um \(opensText) Pekinger Zeit."
            )
        case .alreadyOpen:
            return LioTripLocaleCopy.pick(
                language,
                en: "Booking for this day is already open.",
                zh: "这一天已经可以预约。",
                fr: "La réservation est déjà ouverte pour ce jour.",
                ja: "この日の予約はすでに受付中です。",
                ru: "Бронирование на эту дату уже открыто.",
                es: "La reserva para este día ya está abierta.",
                ko: "이 날짜는 이미 예약할 수 있습니다.",
                de: "Für diesen Tag ist die Buchung bereits geöffnet."
            )
        case .unknownWindow:
            return LioTripLocaleCopy.pick(
                language,
                en: "The booking window is not published, so no reminder can be set.",
                zh: "官方未写提前几天放票，暂不能设提醒。",
                fr: "Le délai d’ouverture n’est pas publié : impossible de programmer un rappel.",
                ja: "何日前から予約できるか未公表のため、リマインダーを設定できません。",
                ru: "Срок открытия бронирования не опубликован, поэтому напоминание недоступно.",
                es: "No se publica el plazo de reserva, por lo que no se puede crear un recordatorio.",
                ko: "사전 예약 기간이 미공개여서 알림을 설정할 수 없습니다.",
                de: "Der Buchungszeitraum ist nicht veröffentlicht, daher kann keine Erinnerung gesetzt werden."
            )
        case .notNeeded:
            return LioTripLocaleCopy.pick(
                language,
                en: "No booking needed.",
                zh: "不需要预约。",
                fr: "Aucune réservation requise.",
                ja: "予約は不要です。",
                ru: "Бронирование не требуется.",
                es: "No se requiere reserva.",
                ko: "예약이 필요하지 않습니다.",
                de: "Keine Buchung erforderlich."
            )
        case .pastVisit:
            return LioTripLocaleCopy.pick(
                language,
                en: "Pick a future day.",
                zh: "请选今天以后的日期。",
                fr: "Choisissez une date future.",
                ja: "本日以降の日付を選んでください。",
                ru: "Выберите будущую дату.",
                es: "Elige una fecha futura.",
                ko: "오늘 이후 날짜를 선택하세요.",
                de: "Wähle einen zukünftigen Tag."
            )
        case .stale where stale:
            return LioTripLocaleCopy.pick(
                language,
                en: "These rules are due for review; check the official channel.",
                zh: "规则待复核，请查官方渠道。",
                fr: "Ces règles doivent être revérifiées ; consultez le site officiel.",
                ja: "規則の再確認時期です。公式窓口でご確認ください。",
                ru: "Правила требуют повторной проверки; уточните в официальном источнике.",
                es: "Estas reglas requieren revisión; consulta el canal oficial.",
                ko: "규정 재확인이 필요합니다. 공식 채널을 확인하세요.",
                de: "Diese Regeln müssen erneut geprüft werden; schau auf dem offiziellen Kanal nach."
            )
        case .stale:
            return LioTripLocaleCopy.pick(
                language,
                en: "These rules are due for review before then; check the official channel nearer the time.",
                zh: "到那时规则可能已变化，请临近时查官方渠道。",
                fr: "Ces règles peuvent changer d’ici là ; vérifiez le canal officiel à l’approche de la visite.",
                ja: "その頃には規則が変更されている可能性があります。近づいたら公式窓口をご確認ください。",
                ru: "К этому времени правила могут измениться; проверьте официальный источник ближе к дате.",
                es: "Estas reglas podrían cambiar antes de esa fecha; revisa el canal oficial cuando se acerque.",
                ko: "그때쯤 규정이 바뀔 수 있습니다. 방문 전 공식 채널을 다시 확인하세요.",
                de: "Bis dahin können sich die Regeln ändern; prüfe kurz vorher den offiziellen Kanal."
            )
        }
    }

    private func toggle(_ request: LioAttractionReminder.Request) async {
        working = true
        defer { working = false }
        if scheduled {
            await reminders.cancel(request.id)
            scheduled = false
            notice = LioTripLocaleCopy.pick(
                language,
                en: "Reminder cancelled.",
                zh: "已取消提醒。",
                fr: "Rappel annulé.",
                ja: "リマインダーを解除しました。",
                ru: "Напоминание отменено.",
                es: "Recordatorio cancelado.",
                ko: "알림이 취소되었습니다.",
                de: "Erinnerung gelöscht."
            )
            return
        }
        do {
            switch try await reminders.schedule(request, isCurrent: sessionIsCurrent) {
            case .scheduled:
                scheduled = true
                notice = LioTripLocaleCopy.pick(
                    language,
                    en: "Reminder set.",
                    zh: "已设好提醒。",
                    fr: "Rappel activé.",
                    ja: "リマインダーを設定しました。",
                    ru: "Напоминание настроено.",
                    es: "Recordatorio activado.",
                    ko: "알림이 설정되었습니다.",
                    de: "Erinnerung gesetzt."
                )
            case .off:
                notice = LioTripLocaleCopy.pick(
                    language,
                    en: "Ticket reminders are off. Turn them on in Reminders first.",
                    zh: "放票提醒已关闭，请先在「提醒」中打开。",
                    fr: "Les rappels de billets sont désactivés. Activez-les d’abord dans Rappels.",
                    ja: "発売リマインダーがオフです。先に「リマインダー」でオンにしてください。",
                    ru: "Напоминания о билетах выключены. Сначала включите их в «Напоминаниях».",
                    es: "Los recordatorios de entradas están desactivados. Actívalos primero en Recordatorios.",
                    ko: "예매 알림이 꺼져 있습니다. 먼저 ‘알림’에서 켜 주세요.",
                    de: "Ticket-Erinnerungen sind deaktiviert. Schalte sie zuerst unter Erinnerungen ein."
                )
            case .full:
                notice = LioTripLocaleCopy.pick(
                    language,
                    en: "No space for another reminder. Cancel one before adding a new one.",
                    zh: "提醒名额已满，请先取消一条再添加。",
                    fr: "Limite de rappels atteinte. Annulez-en un avant d’en ajouter un nouveau.",
                    ja: "リマインダーの上限です。1件解除してから追加してください。",
                    ru: "Нет места для нового напоминания. Отмените одно из существующих.",
                    es: "No queda espacio para otro recordatorio. Cancela uno antes de añadir otro.",
                    ko: "알림 한도에 도달했습니다. 기존 알림을 하나 취소한 뒤 추가하세요.",
                    de: "Kein Platz für eine weitere Erinnerung. Lösche erst eine bestehende."
                )
            case .notAllowed:
                notice = LioTripLocaleCopy.pick(
                    language,
                    en: "Turn on notifications for Go2China in Settings to get reminders.",
                    zh: "请在系统设置里允许 Go2China 发送通知。",
                    fr: "Activez les notifications pour Go2China dans les Réglages pour recevoir les rappels.",
                    ja: "リマインダーを受け取るには、設定で Go2China の通知をオンにしてください。",
                    ru: "Включите уведомления для Go2China в настройках, чтобы получать напоминания.",
                    es: "Activa las notificaciones de Go2China en Ajustes para recibir recordatorios.",
                    ko: "알림을 받으려면 설정에서 Go2China 알림을 허용해 주세요.",
                    de: "Aktiviere Mitteilungen für Go2China in den Einstellungen, um Erinnerungen zu erhalten."
                )
            }
        } catch {
            notice = LioTripLocaleCopy.pick(
                language,
                en: "Could not set the reminder. Try again.",
                zh: "提醒没设成功，请重试。",
                fr: "Impossible de créer le rappel. Veuillez réessayer.",
                ja: "リマインダーを設定できませんでした。もう一度お試しください。",
                ru: "Не удалось настроить напоминание. Повторите попытку.",
                es: "No se pudo configurar el recordatorio. Inténtalo de nuevo.",
                ko: "알림을 설정하지 못했습니다. 다시 시도해 주세요.",
                de: "Erinnerung konnte nicht gesetzt werden. Bitte erneut versuchen."
            )
        }
    }

    private var links: some View {
        let partners = LioAttractionPartner.affiliateLinks(for: rule)
        let hasActiveAffiliate = partners.contains(where: \.affiliateActive)
        return VStack(alignment: .leading, spacing: 10) {
            Button {
                safariTarget = LioSafariDestination.official(
                    url: rule.officialChannel.url,
                    name: rule.officialChannel.name(language),
                    language: language
                )
            } label: {
                HStack(spacing: LioTheme.Spacing.xs) {
                    Label(
                        LioTripLocaleCopy.pick(
                            language,
                            en: "Book on \(rule.officialChannel.nameEN)",
                            zh: "去\(rule.officialChannel.nameZH)预约",
                            fr: "Réserver sur \(rule.officialChannel.nameEN)",
                            ja: "\(rule.officialChannel.nameZH)で予約",
                            ru: "Бронировать: \(rule.officialChannel.nameEN)",
                            es: "Reservar en \(rule.officialChannel.nameEN)",
                            ko: "\(rule.officialChannel.nameZH)에서 예약",
                            de: "Auf \(rule.officialChannel.nameEN) buchen"
                        ),
                        systemImage: "arrow.up.right.square"
                    )
                    Spacer(minLength: 4)
                    LioChannelDisclosureBadge(isOfficial: true, language: language)
                }
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            // #2810 (spec §2): porcelain links; the reminder button stays this page's one vermilion action.
            .lioExternalLink()
            .accessibilityIdentifier("lio.booking.official")
            ForEach(partners, id: \.url) { link in
                Button {
                    safariTarget = LioSafariDestination.make(from: link, language: language)
                } label: {
                    let partnerName = link.partner.displayName(language)
                    HStack(spacing: LioTheme.Spacing.xs) {
                        Label(
                            LioTripLocaleCopy.pick(
                                language,
                                en: "Tickets on \(partnerName)",
                                zh: "在 \(partnerName) 看门票",
                                fr: "Billets sur \(partnerName)",
                                ja: "\(partnerName) でチケットを見る",
                                ru: "Билеты на \(partnerName)",
                                es: "Entradas en \(partnerName)",
                                ko: "\(partnerName)에서 티켓 보기",
                                de: "Tickets auf \(partnerName)"
                            ),
                            systemImage: "ticket"
                        )
                        Spacer(minLength: 4)
                        LioChannelDisclosureBadge(
                            isOfficial: false,
                            language: language,
                            affiliateActive: link.affiliateActive
                        )
                    }
                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .lioExternalLink()
                .accessibilityIdentifier("lio.booking.partner")
            }
            Text(LioAttractionPartner.paymentNote(language, for: rule))
                .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            if hasActiveAffiliate, let disclosure = LioAttractionPartner.disclosure(language, affiliate: true) {
                Text(disclosure).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private var sources: some View {
        VStack(alignment: .leading, spacing: 6) {
            let noticeText = LioAttractionBookingRule.officialFirst(language)
            Text(LioTripLocaleCopy.pick(
                language,
                en: "Checked on \(rule.checkedOn). \(noticeText)",
                zh: "核对日期 \(rule.checkedOn)。\(noticeText)",
                fr: "Vérifié le \(rule.checkedOn). \(noticeText)",
                ja: "確認日 \(rule.checkedOn)。\(noticeText)",
                ru: "Проверено \(rule.checkedOn). \(noticeText)",
                es: "Revisado el \(rule.checkedOn). \(noticeText)",
                ko: "확인일 \(rule.checkedOn). \(noticeText)",
                de: "Geprüft am \(rule.checkedOn). \(noticeText)"
            ))
            ForEach(rule.sources, id: \.self) { source in
                Link(destination: source) {
                    Text(source.absoluteString).lineLimit(1).truncationMode(.middle)
                        .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                }
                .lioExternalLink()
            }
        }
        .font(.footnote)
        .foregroundStyle(LioTheme.inkSecondary)
    }
}

#if DEBUG
/// Mock-up of the proposed itinerary hook: a stop whose place matches a rule gets the badge and a
/// "Book" link. The real stop card belongs to the itinerary owner; this only shows the placement.
struct LioAttractionBookingStopSample: View {
    let language: LioLanguage
    var today: Date = LioAttractionBookingRule.day("2026-11-25")!

    private let stops: [(String, String, String, String)] = [
        ("09:00", "故宫博物院", "The Palace Museum", "Enter from the Meridian Gate"),
        ("13:30", "南锣鼓巷", "Nanluoguxiang", "Lunch and a stroll in the hutongs"),
        ("15:30", "中国国家博物馆", "National Museum of China", "Ancient China gallery"),
    ]

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(LioTripLocaleCopy.pick(
                language,
                en: "Day 2 · Central axis",
                zh: "第 2 天 · 中轴线",
                fr: "Jour 2 · Axe central",
                ja: "2日目 · 中軸線",
                ru: "День 2 · Центральная ось",
                es: "Día 2 · Eje central",
                ko: "2일차 · 중축선",
                de: "Tag 2 · Zentralachse"
            )).font(LioTheme.display(.title2))
            ForEach(Array(stops.enumerated()), id: \.offset) { index, stop in
                VStack(alignment: .leading, spacing: 8) {
                    HStack(spacing: 12) {
                        Text("\(index + 1)").font(.headline).foregroundStyle(LioTheme.onVermilion)
                            .frame(minWidth: 32, minHeight: 32).background(LioTheme.vermilion, in: Circle())
                        Text(stop.0).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                    }
                    Text(language == .chinese ? stop.1 : stop.2).font(.headline)
                    Text(stop.3).font(.body)
                    if let rule = LioAttractionBookingRule.match(nameZH: stop.1, nameEN: stop.2) {
                        HStack {
                            LioAttractionBookingBadge(rule: rule, language: language, today: today)
                            Spacer(minLength: 8)
                            Text(LioTripLocaleCopy.pick(
                                language,
                                en: "Book",
                                zh: "预约",
                                fr: "Réserver",
                                ja: "予約",
                                ru: "Бронь",
                                es: "Reservar",
                                ko: "예약",
                                de: "Buchen"
                            )).font(.subheadline.weight(.semibold))
                                .padding(.horizontal, 14).frame(minHeight: 44)
                                .background(LioTheme.surfaceSunken, in: Capsule())
                        }
                    }
                }
                .padding(16)
                .frame(maxWidth: .infinity, alignment: .leading)
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
            }
        }
        .padding(18)
        .foregroundStyle(LioTheme.ink)
    }
}

#Preview("Itinerary hook") {
    ScrollView { LioAttractionBookingStopSample(language: .english) }.background(LioTheme.paper)
}

#Preview("Tools list") {
    NavigationStack {
        LioAttractionBookingView(language: .chinese, today: LioAttractionBookingRule.day("2026-11-25")!)
    }
}

#Preview("Detail") {
    NavigationStack {
        LioAttractionBookingDetail(rule: LioAttractionBookingRule.all[0], language: .english,
                                   reminders: .init(center: LioSystemReminderCenter(), scope: .init(account: nil)),
                                   today: LioAttractionBookingRule.day("2026-11-25")!,
                                   visit: LioAttractionBookingRule.day("2026-12-05")!)
    }
}
#endif
/// R1 (#2782): a Chinese name spoken by a Chinese voice, whatever the screen language.
enum LioSpeech {
    static func chinese(_ text: String) -> Text {
        var spoken = AttributedString(text)
        spoken.languageIdentifier = "zh-Hans"
        return Text(spoken)
    }
}
#endif
