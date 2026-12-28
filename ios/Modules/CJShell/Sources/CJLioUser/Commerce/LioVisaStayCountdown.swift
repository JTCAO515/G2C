import Foundation

/// Policy presets for the on-device visa-free / 240h transit stay countdown card (L0 trust tool).
/// Counts conservatively with arrival day as Day 1, matching `LioVisaStayTrigger`.
enum LioVisaStayPolicy: String, CaseIterable, Identifiable, Sendable {
    case visaFree30
    case transit240h
    case visaFree15

    var id: String { rawValue }

    /// Maximum allowed stay days under a conservative Day-1-inclusive count.
    var maxStayDays: Int {
        switch self {
        case .visaFree30: 30
        case .transit240h: 10
        case .visaFree15: 15
        }
    }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .visaFree30:
            language.pick(
                en: "30-day visa-free",
                zh: "30 天免签",
                fr: "Sans visa 30 jours",
                ja: "30日間ビザ免除",
                ru: "Без визы 30 дней",
                es: "Sin visado 30 días",
                ko: "30일 무비자",
                de: "30 Tage visumfrei"
            )
        case .transit240h:
            language.pick(
                en: "240h transit (10 days)",
                zh: "240 小时过境免签",
                fr: "Transit 240 h (10 jours)",
                ja: "240時間トランジット免除（10日間）",
                ru: "Транзит 240 ч (10 дней)",
                es: "Tránsito 240 h (10 días)",
                ko: "240시간 환승 무비자(10일)",
                de: "240-Std.-Transit (10 Tage)"
            )
        case .visaFree15:
            language.pick(
                en: "15-day visa-free",
                zh: "15 天免签",
                fr: "Sans visa 15 jours",
                ja: "15日間ビザ免除",
                ru: "Без визы 15 дней",
                es: "Sin visado 15 días",
                ko: "15일 무비자",
                de: "15 Tage visumfrei"
            )
        }
    }

    func detail(_ language: LioLanguage) -> String {
        switch self {
        case .visaFree30:
            language.pick(
                en: "Conservative count: arrival day is Day 1, up to 30 calendar days.",
                zh: "按保守口径计：入境当日算第 1 天，最长停留 30 天。",
                fr: "Décompte prudent : le jour d'entrée compte comme jour 1, jusqu'à 30 jours calendaires.",
                ja: "安全側の計算：入国当日を1日目とし、最長30日間です。",
                ru: "Осторожный расчёт: день въезда считается 1-м днём, до 30 календарных дней.",
                es: "Cálculo prudente: el día de entrada cuenta como día 1, hasta 30 días naturales.",
                ko: "보수적 계산 기준: 입국 당일을 1일째로 계산하며 최대 30일입니다.",
                de: "Konservative Zählung: Der Einreisetag zählt als Tag 1, bis zu 30 Kalendertage."
            )
        case .transit240h:
            language.pick(
                en: "Conservative 10-day count. Always verify the exact date stamped in your passport by immigration.",
                zh: "按保守 10 天口径计算；务必以边检护照印章上的准予停留截止日期为准。",
                fr: "Décompte prudent de 10 jours. Vérifiez toujours la date exacte tamponnée dans votre passeport par l'immigration.",
                ja: "安全側の10日間で計算しています。必ず入国審査でパスポートに押印された滞在期限をご確認ください。",
                ru: "Осторожный расчёт на 10 дней. Всегда сверяйтесь с точной датой в штампе пограничного контроля в паспорте.",
                es: "Cálculo prudente de 10 días. Compruebe siempre la fecha exacta sellada en su pasaporte por inmigración.",
                ko: "보수적 10일 기준 계산입니다. 반드시 출입국 심사 시 여권에 찍힌 정확한 체류 만료일을 확인하세요.",
                de: "Konservative 10-Tage-Zählung. Prüfe immer das genaue Datum auf dem Einreisestempel im Reisepass."
            )
        case .visaFree15:
            language.pick(
                en: "Conservative count: arrival day is Day 1, up to 15 calendar days.",
                zh: "按保守口径计：入境当日算第 1 天，最长停留 15 天。",
                fr: "Décompte prudent : le jour d'entrée compte comme jour 1, jusqu'à 15 jours calendaires.",
                ja: "安全側の計算：入国当日を1日目とし、最長15日間です。",
                ru: "Осторожный расчёт: день въезда считается 1-м днём, до 15 календарных дней.",
                es: "Cálculo prudente: el día de entrada cuenta como día 1, hasta 15 días naturales.",
                ko: "보수적 계산 기준: 입국 당일을 1일째로 계산하며 최대 15일입니다.",
                de: "Konservative Zählung: Der Einreisetag zählt als Tag 1, bis zu 15 Kalendertage."
            )
        }
    }
}

/// Eight-language UI labels and passport-stamp disclaimer for the visa/240h stay timer (cross-platform testable).
enum LioVisaStayCopy {
    static func cardTitle(_ language: LioLanguage) -> String {
        language.pick(
            en: "Visa-free / 240h stay timer",
            zh: "免签 / 240h 停留倒计时",
            fr: "Compteur sans visa / 240 h",
            ja: "ビザ免除・240時間滞在タイマー",
            ru: "Таймер безвизового пребывания / 240 ч",
            es: "Contador sin visado / 240 h",
            ko: "무비자 / 240시간 체류 타이머",
            de: "Visumfrei- / 240-Std.-Aufenthaltstimer"
        )
    }

    static func tapToSet(_ language: LioLanguage) -> String {
        language.pick(
            en: "Tap to set entry date & policy",
            zh: "点开设置入境日期与政策",
            fr: "Appuyez pour définir la date d'entrée et la règle",
            ja: "タップして入国日と制度を設定",
            ru: "Нажмите, чтобы указать дату въезда и правило",
            es: "Toque para fijar fecha de entrada y norma",
            ko: "탭하여 입국일과 제도 설정",
            de: "Tippen, um Einreisedatum & Regel festzulegen"
        )
    }

    static func stayPolicy(_ language: LioLanguage) -> String {
        language.pick(
            en: "Stay policy",
            zh: "停留政策",
            fr: "Règle de séjour",
            ja: "滞在制度",
            ru: "Правило пребывания",
            es: "Norma de estancia",
            ko: "체류 제도",
            de: "Aufenthaltsregelung"
        )
    }

    static func entryDate(_ language: LioLanguage) -> String {
        language.pick(
            en: "Entry date",
            zh: "入境日期",
            fr: "Date d'entrée",
            ja: "入国日",
            ru: "Дата въезда",
            es: "Fecha de entrada",
            ko: "입국일",
            de: "Einreisedatum"
        )
    }

    static func latestAllowedExit(_ language: LioLanguage) -> String {
        language.pick(
            en: "Latest allowed exit",
            zh: "最晚离境日",
            fr: "Sortie au plus tard le",
            ja: "最終出国期限",
            ru: "Крайний срок выезда",
            es: "Salida máxima permitida",
            ko: "최종 출국 기한",
            de: "Späteste zulässige Ausreise"
        )
    }

    static func clearSavedEntryDate(_ language: LioLanguage) -> String {
        language.pick(
            en: "Clear saved entry date",
            zh: "清除入境日期",
            fr: "Effacer la date d'entrée",
            ja: "保存した入国日を消去",
            ru: "Очистить дату въезда",
            es: "Borrar fecha de entrada",
            ko: "저장된 입국일 지우기",
            de: "Gespeichertes Einreisedatum löschen"
        )
    }

    static func onDeviceDisclaimer(_ language: LioLanguage) -> String {
        language.pick(
            en: "Stored on this iPhone only. Always follow the official date stamped on your passport by immigration.",
            zh: "仅保存在本机，不上传。具体离境期限请以边检护照印章及官方公告为准。",
            fr: "Stocké uniquement sur cet iPhone. Fiez-vous toujours à la date officielle tamponnée sur votre passeport par l'immigration.",
            ja: "この iPhone 内のみに保存されます。必ず入国審査でパスポートに押印された公式の期限に従ってください。",
            ru: "Хранится только на этом iPhone. Всегда ориентируйтесь на официальную дату в штампе пограничного контроля в паспорте.",
            es: "Guardado solo en este iPhone. Siga siempre la fecha oficial sellada en su pasaporte por inmigración.",
            ko: "이 iPhone에만 저장되며 업로드되지 않습니다. 항상 출입국 심사 시 여권에 찍힌 공식 체류 기한을 따르세요.",
            de: "Nur auf diesem iPhone gespeichert. Maßgeblich ist immer das offizielle Datum auf dem Einreisestempel im Reisepass."
        )
    }

    static func russianDays(_ count: Int) -> String {
        switch LioPluralCategory.integer(count, for: .russian) {
        case .one: "\(count) день"
        case .few: "\(count) дня"
        default: "\(count) дней"
        }
    }

    /// Russian genitive case after preposition `до` ("up to N days"): 1/21/31 -> "дня", all others -> "дней".
    static func russianDaysGenitive(_ count: Int) -> String {
        LioPluralCategory.integer(count, for: .russian) == .one ? "\(count) дня" : "\(count) дней"
    }

    static func frenchDays(_ count: Int) -> String {
        LioPluralCategory.integer(count, for: .french) == .one ? "\(count) jour" : "\(count) jours"
    }

    static func spanishDays(_ count: Int) -> String {
        LioPluralCategory.integer(count, for: .spanish) == .one ? "\(count) día" : "\(count) días"
    }

    static func germanDays(_ count: Int) -> String {
        LioPluralCategory.integer(count, for: .german) == .one ? "\(count) Tag" : "\(count) Tage"
    }

    static func germanDaysDative(_ count: Int) -> String {
        LioPluralCategory.integer(count, for: .german) == .one ? "\(count) Tag" : "\(count) Tagen"
    }
}

/// Pure, deterministic calculation for stay countdown boundaries and urgency alerts.
struct LioVisaStayCountdownState: Equatable, Sendable {
    enum Urgency: Equatable, Sendable {
        case upcoming
        case comfortable
        case warning      // 2..3 days remaining
        case critical     // 0..1 days remaining
        case overdue      // past lastAllowedDay
    }

    let arrivalDay: LioArrivalDay
    let policy: LioVisaStayPolicy
    let today: LioArrivalDay
    let lastAllowedDay: LioArrivalDay
    /// Number of calendar days from `today` until `lastAllowedDay` (`0` = today is last allowed day, negative = overdue).
    let remainingDays: Int
    let urgency: Urgency

    var isWarningOrOverdue: Bool {
        urgency == .warning || urgency == .critical || urgency == .overdue
    }

    static func compute(
        arrivalDay: LioArrivalDay,
        policy: LioVisaStayPolicy,
        today: LioArrivalDay = LioArrivalDay(date: .now)
    ) -> LioVisaStayCountdownState {
        let lastAllowed = arrivalDay.adding(days: policy.maxStayDays - 1)
        let remaining = daysBetween(from: today, to: lastAllowed)
        let urgency: Urgency
        if today < arrivalDay {
            urgency = .upcoming
        } else if remaining < 0 {
            urgency = .overdue
        } else if remaining <= 1 {
            urgency = .critical
        } else if remaining <= 3 {
            urgency = .warning
        } else {
            urgency = .comfortable
        }
        return LioVisaStayCountdownState(
            arrivalDay: arrivalDay,
            policy: policy,
            today: today,
            lastAllowedDay: lastAllowed,
            remainingDays: remaining,
            urgency: urgency
        )
    }

    func headline(_ language: LioLanguage) -> String {
        switch urgency {
        case .upcoming:
            let daysUntilEntry = Self.daysBetween(from: today, to: arrivalDay)
            return switch language {
            case .english: "Entry in \(daysUntilEntry)d · \(policy.maxStayDays)d limit"
            case .chinese: "距入境 \(daysUntilEntry) 天 · 可停留 \(policy.maxStayDays) 天"
            case .french: "Entrée dans \(LioVisaStayCopy.frenchDays(daysUntilEntry)) · max \(policy.maxStayDays) j"
            case .japanese: "入国まであと\(daysUntilEntry)日 · 最長\(policy.maxStayDays)日"
            case .russian: "Въезд через \(LioVisaStayCopy.russianDays(daysUntilEntry)) · лимит \(LioVisaStayCopy.russianDays(policy.maxStayDays))"
            case .spanish: "Entrada en \(LioVisaStayCopy.spanishDays(daysUntilEntry)) · límite \(policy.maxStayDays) d"
            case .korean: "입국까지 \(daysUntilEntry)일 · 최대 \(policy.maxStayDays)일"
            case .german: "Einreise in \(LioVisaStayCopy.germanDaysDative(daysUntilEntry)) · max. \(LioVisaStayCopy.germanDays(policy.maxStayDays))"
            }
        case .comfortable:
            return switch language {
            case .english: "\(remainingDays) days left to exit"
            case .chinese: "距最晚离境还剩 \(remainingDays) 天"
            case .french: "\(LioVisaStayCopy.frenchDays(remainingDays)) avant sortie"
            case .japanese: "出国期限まであと\(remainingDays)日"
            case .russian: "До выезда: \(LioVisaStayCopy.russianDays(remainingDays))"
            case .spanish: "Quedan \(LioVisaStayCopy.spanishDays(remainingDays)) para salir"
            case .korean: "출국 기한까지 \(remainingDays)일 남음"
            case .german: "Noch \(LioVisaStayCopy.germanDays(remainingDays)) bis zur Ausreise"
            }
        case .warning:
            return switch language {
            case .english: "\(remainingDays) days left — plan exit"
            case .chinese: "仅剩 \(remainingDays) 天 · 请确认离境"
            case .french: "Plus que \(LioVisaStayCopy.frenchDays(remainingDays)) — préparez la sortie"
            case .japanese: "残り\(remainingDays)日 · 出国予定を確認"
            case .russian: "Осталось \(LioVisaStayCopy.russianDays(remainingDays)) — планируйте выезд"
            case .spanish: "Quedan \(LioVisaStayCopy.spanishDays(remainingDays)) — prepare la salida"
            case .korean: "\(remainingDays)일 남음 · 출국 일정을 확인하세요"
            case .german: "Noch \(LioVisaStayCopy.germanDays(remainingDays)) — Ausreise planen"
            }
        case .critical:
            if remainingDays == 0 {
                return language.pick(
                    en: "Last allowed day is today",
                    zh: "今天是最晚离境日",
                    fr: "Dernier jour autorisé aujourd'hui",
                    ja: "本日が最終出国日です",
                    ru: "Сегодня последний разрешённый день",
                    es: "Hoy es el último día permitido",
                    ko: "오늘이 최종 출국 가능일입니다",
                    de: "Heute ist der letzte zulässige Ausreisetag"
                )
            }
            return language.pick(
                en: "1 day left — exit by tomorrow",
                zh: "仅剩 1 天 · 须于明日离境",
                fr: "Plus que 1 jour — sortie d'ici demain",
                ja: "残り1日 · 明日までに出国してください",
                ru: "Остался 1 день — выезд до завтра",
                es: "Queda 1 día — salga antes de mañana",
                ko: "1일 남음 · 내일까지 출국하세요",
                de: "Noch 1 Tag — Ausreise bis morgen"
            )
        case .overdue:
            let overdueDays = abs(remainingDays)
            return switch language {
            case .english: "Overdue by \(overdueDays)d — check immigration"
            case .chinese: "已超期 \(overdueDays) 天 · 请立即确认出入境状态"
            case .french: "Dépassé de \(LioVisaStayCopy.frenchDays(overdueDays)) — contactez l'immigration"
            case .japanese: "\(overdueDays)日超過 · 直ちに出入国管理局へ確認してください"
            case .russian: "Просрочено на \(LioVisaStayCopy.russianDays(overdueDays)) — обратитесь в миграционную службу"
            case .spanish: "Excedido en \(LioVisaStayCopy.spanishDays(overdueDays)) — consulte a inmigración"
            case .korean: "\(overdueDays)일 초과 · 즉시 출입국 당국에 확인하세요"
            case .german: "Um \(LioVisaStayCopy.germanDays(overdueDays)) überschritten — Einwanderungsbehörde prüfen"
            }
        }
    }

    private static func daysBetween(from start: LioArrivalDay, to end: LioArrivalDay) -> Int {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "Asia/Shanghai")!
        let startDate = calendar.date(from: DateComponents(year: start.year, month: start.month, day: start.day))!
        let endDate = calendar.date(from: DateComponents(year: end.year, month: end.month, day: end.day))!
        return calendar.dateComponents([.day], from: startDate, to: endDate).day ?? 0
    }
}

/// On-device-only persistence for the stay countdown card (zero uploads, zero PII).
/// When an account-scoped directory is supplied, stores into an account-isolated file with
/// `.completeFileProtection` and `isExcludedFromBackup = true` (never enters iCloud backup or bleeds across accounts).
public enum LioVisaStayCountdownStore {
    public static let arrivalKey = "lio.visaStay.arrivalDay"
    public static let policyKey = "lio.visaStay.policy"
    public static let directoryName = "visa-stay-countdown"
    public static let fileName = "visa-stay-countdown.json"
    public static let didChangeNotification = Notification.Name("lio.visaStayCountdown.didChange")

    public static func storageDirectory(inMessageDirectory directory: URL) -> URL {
        directory.appendingPathComponent(directoryName, isDirectory: true)
    }

    private struct Record: Codable {
        let arrivalDay: String?
        let policy: String
    }

    private static func fileURL(in directory: URL) -> URL {
        directory.appendingPathComponent(fileName, isDirectory: false)
    }

    static func load(from directory: URL) -> (arrival: LioArrivalDay?, policy: LioVisaStayPolicy)? {
        let url = fileURL(in: directory)
        guard let data = try? Data(contentsOf: url),
              let record = try? JSONDecoder().decode(Record.self, from: data) else {
            return nil
        }
        let arrival = record.arrivalDay.flatMap(LioArrivalDay.init)
        let policy = LioVisaStayPolicy(rawValue: record.policy) ?? .visaFree30
        return (arrival, policy)
    }

    static func save(arrival: LioArrivalDay?, policy: LioVisaStayPolicy, in directory: URL) throws {
        try FileManager.default.createDirectory(
            at: directory,
            withIntermediateDirectories: true,
            attributes: [.posixPermissions: 0o700]
        )
        var folder = directory
        var dirValues = URLResourceValues()
        dirValues.isExcludedFromBackup = true
        try folder.setResourceValues(dirValues)

        let record = Record(arrivalDay: arrival?.description, policy: policy.rawValue)
        let data = try JSONEncoder().encode(record)
        var url = fileURL(in: directory)
        #if os(iOS)
        try data.write(to: url, options: [.atomic, .completeFileProtection])
        #else
        try data.write(to: url, options: [.atomic])
        #endif
        try? FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: url.path)
        var fileValues = URLResourceValues()
        fileValues.isExcludedFromBackup = true
        try url.setResourceValues(fileValues)
        NotificationCenter.default.post(name: didChangeNotification, object: nil)
    }

    static func clear(in directory: URL) {
        try? FileManager.default.removeItem(at: fileURL(in: directory))
        NotificationCenter.default.post(name: didChangeNotification, object: nil)
    }

    static func load(defaults: UserDefaults = .standard) -> (arrival: LioArrivalDay?, policy: LioVisaStayPolicy) {
        let rawArrival = defaults.string(forKey: arrivalKey)
        let arrival = rawArrival.flatMap(LioArrivalDay.init)
        let rawPolicy = defaults.string(forKey: policyKey)
        let policy = rawPolicy.flatMap(LioVisaStayPolicy.init(rawValue:)) ?? .visaFree30
        return (arrival, policy)
    }

    static func save(
        arrival: LioArrivalDay?,
        policy: LioVisaStayPolicy,
        defaults: UserDefaults = .standard
    ) {
        if let arrival {
            defaults.set(arrival.description, forKey: arrivalKey)
        } else {
            defaults.removeObject(forKey: arrivalKey)
        }
        defaults.set(policy.rawValue, forKey: policyKey)
        NotificationCenter.default.post(name: didChangeNotification, object: nil)
    }

    public static func clear(defaults: UserDefaults = .standard) {
        defaults.removeObject(forKey: arrivalKey)
        defaults.removeObject(forKey: policyKey)
        NotificationCenter.default.post(name: didChangeNotification, object: nil)
    }
}

#if os(iOS)
import SwiftUI

/// Collapsible visa-free / 240h transit stay countdown card mounted at the top of Trips.
struct LioVisaStayCountdownCard: View {
    let language: LioLanguage
    var fixedNow: Date? = nil
    var defaultArrival: LioArrivalDay? = nil
    var defaults: UserDefaults = .standard
    var expandTrigger: Int = 0
    var onDidChange: (() -> Void)? = nil

    @Environment(\.lioMessageDirectory) private var messageDirectory
    @Environment(\.lioRoadbookDirectory) private var roadbookDirectory
    @State private var arrivalDay: LioArrivalDay?
    @State private var policy: LioVisaStayPolicy = .visaFree30
    @State private var expanded = false
    @State private var loadedScopeKey: String?

    private var stayDirectory: URL? {
        let root = messageDirectory ?? LioReturnHotelTools.messageDirectory(roadbookDirectory: roadbookDirectory)
        return root.map(LioVisaStayCountdownStore.storageDirectory(inMessageDirectory:))
    }

    private var today: LioArrivalDay {
        LioArrivalDay(date: fixedNow ?? .now)
    }

    private var countdown: LioVisaStayCountdownState? {
        guard let arrivalDay else { return nil }
        return LioVisaStayCountdownState.compute(arrivalDay: arrivalDay, policy: policy, today: today)
    }

    private var urgencyTint: Color {
        guard let countdown else { return LioTheme.inkSecondary }
        switch countdown.urgency {
        case .overdue, .critical:
            return LioTheme.danger
        case .warning:
            return LioTheme.vermilion
        case .comfortable, .upcoming:
            return LioTheme.jade
        }
    }

    var body: some View {
        DisclosureGroup(isExpanded: $expanded) {
            expandedBody
                .padding(.top, LioTheme.Spacing.sm)
        } label: {
            headerLabel
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .overlay {
            if countdown?.isWarningOrOverdue == true {
                RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                    .stroke(urgencyTint, lineWidth: 1.5)
                    .allowsHitTesting(false)
            }
        }
        .accessibilityIdentifier("lio.visa-stay.card")
        .onAppear(perform: loadInitial)
        .onChange(of: stayDirectory) { _, _ in
            loadedScopeKey = nil
            loadInitial()
        }
        .onChange(of: expandTrigger) { _, trigger in
            if trigger > 0 { expanded = true }
        }
    }

    private var headerLabel: some View {
        HStack(alignment: .center, spacing: LioTheme.Spacing.xs) {
            Image(systemName: countdown?.isWarningOrOverdue == true ? "exclamationmark.triangle.fill" : "calendar.badge.clock")
                .font(.body.weight(.semibold))
                .foregroundStyle(countdown == nil ? LioTheme.inkSecondary : urgencyTint)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(LioVisaStayCopy.cardTitle(language))
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                if let countdown {
                    Text(countdown.headline(language))
                        .font(.caption.weight(countdown.isWarningOrOverdue ? .bold : .medium))
                        .foregroundStyle(countdown.isWarningOrOverdue ? urgencyTint : LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.visa-stay.status")
                } else {
                    Text(LioVisaStayCopy.tapToSet(language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
            }
            Spacer(minLength: 4)
        }
    }

    private var expandedBody: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Picker(LioVisaStayCopy.stayPolicy(language), selection: $policy) {
                ForEach(LioVisaStayPolicy.allCases) { option in
                    Text(option.title(language)).tag(option)
                }
            }
            .pickerStyle(.menu)
            .onChange(of: policy) { _, next in
                persist(arrival: arrivalDay, policy: next)
            }
            .accessibilityIdentifier("lio.visa-stay.policy")

            DatePicker(
                LioVisaStayCopy.entryDate(language),
                selection: Binding(
                    get: { (arrivalDay ?? today).pickerDate() },
                    set: { picked in
                        let day = LioArrivalDay(picked: picked)
                        arrivalDay = day
                        persist(arrival: day, policy: policy)
                    }
                ),
                displayedComponents: .date
            )
            .environment(\.locale, language.locale)
            .frame(minHeight: 44)
            .accessibilityIdentifier("lio.visa-stay.entry-date")

            if let countdown {
                VStack(alignment: .leading, spacing: 4) {
                    HStack {
                        Text(LioVisaStayCopy.latestAllowedExit(language))
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
                        Spacer()
                        Text(countdown.lastAllowedDay.description)
                            .font(.subheadline.weight(.bold).monospacedDigit())
                            .foregroundStyle(countdown.isWarningOrOverdue ? urgencyTint : LioTheme.ink)
                            .accessibilityIdentifier("lio.visa-stay.last-day")
                    }
                    Text(policy.detail(language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(LioTheme.Spacing.sm)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))

                Button(role: .destructive) {
                    arrivalDay = nil
                    persist(arrival: nil, policy: policy)
                } label: {
                    Text(LioVisaStayCopy.clearSavedEntryDate(language))
                        .font(.caption.weight(.semibold))
                }
                .frame(minHeight: 44, alignment: .leading)
                .accessibilityIdentifier("lio.visa-stay.clear")
            }

            Text(LioVisaStayCopy.onDeviceDisclaimer(language))
            .font(.caption2)
            .foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)
        }
    }

    private func persist(arrival: LioArrivalDay?, policy: LioVisaStayPolicy) {
        if let stayDirectory {
            try? LioVisaStayCountdownStore.save(arrival: arrival, policy: policy, in: stayDirectory)
        } else {
            LioVisaStayCountdownStore.save(arrival: arrival, policy: policy, defaults: defaults)
        }
        onDidChange?()
    }

    private func loadInitial() {
        let scopeKey = stayDirectory?.path ?? "__defaults__"
        guard loadedScopeKey != scopeKey else { return }
        loadedScopeKey = scopeKey
        let saved: (arrival: LioArrivalDay?, policy: LioVisaStayPolicy)
        if let stayDirectory, let scoped = LioVisaStayCountdownStore.load(from: stayDirectory) {
            saved = scoped
        } else if stayDirectory != nil {
            saved = (nil, .visaFree30)
        } else {
            saved = LioVisaStayCountdownStore.load(defaults: defaults)
        }
        policy = saved.policy
        arrivalDay = saved.arrival ?? defaultArrival
        if let countdown, countdown.isWarningOrOverdue {
            expanded = true
        }
    }
}
#endif
