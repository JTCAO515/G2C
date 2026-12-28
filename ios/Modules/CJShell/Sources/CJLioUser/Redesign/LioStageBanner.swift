import Foundation

/// The six opening contexts defined in `01-Go2China-产品结论与技术构想.md` §二.
/// Purely local evaluation — never calls the network or models, and never writes to permanent chat history.
enum LioOpeningSituation: String, CaseIterable, Equatable, Sendable {
    case firstUse
    case beforeTrip
    case arrivalDay
    case daytime
    case evening
    case departure
}

/// Stable local deduplication key for dismissing a dynamic context banner (`tripID + phase + day`).
struct LioStageBannerDismissalKey: Equatable, Hashable, Sendable {
    let tripID: String
    let situation: LioOpeningSituation
    let dayKey: String

    var rawValue: String {
        "\(tripID)|\(situation.rawValue)|\(dayKey)"
    }
}

/// Pure content model for the six-context dynamic banner.
struct LioStageBannerCopy: Equatable, Sendable {
    let situation: LioOpeningSituation
    let title: String
    let detail: String?
    let note: String?
    let dismissalKey: LioStageBannerDismissalKey
    let actionOpensTrips: Bool

    static func resolve(
        hasRestoredHistory: Bool,
        checklist: LioTripChecklist,
        city: String,
        now: Date,
        timeZone: TimeZone,
        language: LioLanguage,
        hotelSaved: Bool = false,
        confirmedDeparture: String? = nil,
        departureHub: String? = nil,
        urgentActive: Bool = false
    ) -> LioStageBannerCopy? {
        // Dynamic context banners must never interrupt urgent troubleshooting in any phase.
        guard !urgentActive else { return nil }
        let dayKey = LioTripDay(date: now, timeZone: timeZone).description
        let tripID = checklist.plan?.tripID ?? (checklist.hasTrip ? "local-trip" : "no-trip")

        if !checklist.hasTrip {
            guard !hasRestoredHistory else { return nil }
            let key = LioStageBannerDismissalKey(tripID: tripID, situation: .firstUse, dayKey: dayKey)
            return LioStageBannerCopy(
                situation: .firstUse,
                title: LioTripLocaleCopy.pick(
                    language,
                    en: "New to Go2China?",
                    zh: "第一次使用 Go2China？",
                    fr: "Première visite sur Go2China ?",
                    ja: "Go2China は初めてですか？",
                    ru: "Впервые в Go2China?",
                    es: "¿Es tu primera vez en Go2China?",
                    ko: "Go2China가 처음이신가요?",
                    de: "Neu bei Go2China?"
                ),
                detail: LioTripLocaleCopy.pick(
                    language,
                    en: "Plan a trip, pick up in China, or ask for help right away.",
                    zh: "可以规划旅行、在华随手求助，或直接跳过开始聊天。",
                    fr: "Planifiez un voyage, trouvez de l’aide sur place ou commencez à discuter.",
                    ja: "旅行の計画、滞在中のサポート、またはそのままチャットを始められます。",
                    ru: "Спланируйте поездку, получите помощь в Китае или сразу начните чат.",
                    es: "Planifica un viaje, pide ayuda en China o empieza a chatear de inmediato.",
                    ko: "여행을 계획하거나 중국 현지 도움을 받거나 바로 대화를 시작할 수 있습니다.",
                    de: "Plane deine Reise, hol dir Hilfe in China oder frag Lio direkt."
                ),
                note: nil,
                dismissalKey: key,
                actionOpensTrips: false
            )
        }

        let calendar = LioTripDay.gregorian(timeZone)
        let hour = calendar.component(.hour, from: now)

        switch checklist.phase {
        case .ended:
            return nil

        case .beforeTrip(let days):
            let leading: String
            if let days {
                leading = "\(city) · \(LioTripLocaleCopy.daysToGo(days, language))"
            } else {
                leading = LioTripLocaleCopy.pick(
                    language,
                    en: "\(city) · Before your trip",
                    zh: "\(city) · 行前准备",
                    fr: "\(city) · Avant le départ",
                    ja: "\(city) · 出発前",
                    ru: "\(city) · До поездки",
                    es: "\(city) · Antes del viaje",
                    ko: "\(city) · 출발 전",
                    de: "\(city) · Vor der Reise"
                )
            }
            let detail: String?
            if case .prepare(_, _, let task?) = checklist.now {
                let taskTitle = LioTripHomeCopy.title(task, language)
                detail = LioTripLocaleCopy.pick(
                    language,
                    en: "Top priority: \(taskTitle)",
                    zh: "优先准备：\(taskTitle)",
                    fr: "Priorité : \(taskTitle)",
                    ja: "優先事項：\(taskTitle)",
                    ru: "В первую очередь: \(taskTitle)",
                    es: "Prioridad: \(taskTitle)",
                    ko: "우선 준비: \(taskTitle)",
                    de: "Wichtigster Punkt: \(taskTitle)"
                )
            } else {
                detail = LioTripLocaleCopy.pick(
                    language,
                    en: "Check payment, connectivity & entry rules.",
                    zh: "核对支付、上网与入境准备。",
                    fr: "Vérifiez paiement, connexion et règles d’entrée.",
                    ja: "決済・通信・入国準備をご確認ください。",
                    ru: "Проверьте оплату, связь и правила въезда.",
                    es: "Revisa pago, conectividad y reglas de entrada.",
                    ko: "결제, 통신, 입국 준비를 확인하세요.",
                    de: "Zahlung, Mobilfunk und Einreiseregeln prüfen."
                )
            }
            return LioStageBannerCopy(
                situation: .beforeTrip,
                title: leading,
                detail: detail,
                note: LioTripLocaleCopy.pick(
                    language,
                    en: "Personal ticks do not verify payment or entry eligibility.",
                    zh: "已勾选仅作记录，不代表已完成支付或入境核验。",
                    fr: "Vos cases cochées ne valent ni validation du paiement ni éligibilité d’entrée.",
                    ja: "チェックは個人の記録であり、決済や入国条件の確認完了を示すものではありません。",
                    ru: "Личные отметки не подтверждают оплату или право на въезд.",
                    es: "Tus marcas personales no verifican pagos ni requisitos de entrada.",
                    ko: "체크 표시는 개인 기록이며 결제나 입국 자격 확인을 대신하지 않습니다.",
                    de: "Persönliche Haken bestätigen weder Zahlung noch Einreiseberechtigung."
                ),
                dismissalKey: .init(tripID: tripID, situation: .beforeTrip, dayKey: dayKey),
                actionOpensTrips: true
            )

        case .arrivalDay:
            // Never claim the traveller has landed solely from a scheduled date.
            let title = LioTripLocaleCopy.pick(
                language,
                en: "Scheduled arrival · \(city)",
                zh: "计划抵达日 · \(city)",
                fr: "Arrivée prévue · \(city)",
                ja: "到着予定日 · \(city)",
                ru: "Плановое прибытие · \(city)",
                es: "Llegada prevista · \(city)",
                ko: "도착 예정일 · \(city)",
                de: "Geplante Ankunft · \(city)"
            )
            let detail = LioTripLocaleCopy.pick(
                language,
                en: "Get internet, pickup point, hotel branch & Chinese address ready.",
                zh: "提前备好网络、上车点、酒店分店与中文地址。",
                fr: "Préparez connexion, point de prise en charge, établissement et adresse en chinois.",
                ja: "通信、乗車場所、ホテルの支店名、中国語住所をご準備ください。",
                ru: "Подготовьте связь, точку посадки, корпус отеля и адрес на китайском.",
                es: "Prepara datos, punto de recogida, sede del hotel y dirección en chino.",
                ko: "데이터, 탑승 지점, 호텔 지점명, 중국어 주소를 미리 준비하세요.",
                de: "Halte Internet, Abholpunkt, Hotel-Standort und chinesische Adresse bereit."
            )
            return LioStageBannerCopy(
                situation: .arrivalDay,
                title: title,
                detail: detail,
                note: LioTripLocaleCopy.pick(
                    language,
                    en: "Based on your plan date — confirm once you actually arrive.",
                    zh: "仅按计划日期提示，请以实际抵达为准。",
                    fr: "Selon la date prévue — à confirmer une fois arrivé.",
                    ja: "予定日に基づく表示です。実際の到着に合わせてご確認ください。",
                    ru: "По плановой дате — подтвердите после фактического прибытия.",
                    es: "Según tu fecha prevista — confirma cuando llegues.",
                    ko: "계획된 날짜 기준 안내입니다. 실제 도착 후 확인하세요.",
                    de: "Basierend auf dem Plandatum — nach der Ankunft bestätigen."
                ),
                dismissalKey: .init(tripID: tripID, situation: .arrivalDay, dayKey: dayKey),
                actionOpensTrips: true
            )

        case .inChina(let day):
            let isEvening = hour >= LioTripChecklist.eveningHour || hour < LioTripChecklist.nightEndHour
            if isEvening {
                let time = LioTripLocaleCopy.shortTime(now, language: language, timeZone: timeZone)
                let title = LioTripLocaleCopy.pick(
                    language,
                    en: "Day \(day) evening · \(time)",
                    zh: "第 \(day) 天晚间 · \(time)",
                    fr: "Jour \(day), soir · \(time)",
                    ja: "\(day)日目 夜 · \(time)",
                    ru: "День \(day), вечер · \(time)",
                    es: "Día \(day), noche · \(time)",
                    ko: "\(day)일차 저녁 · \(time)",
                    de: "Tag \(day) Abend · \(time)"
                )
                let detail: String
                if case .today(_, let stop?, _) = checklist.now {
                    let stopName = stop.name(language)
                    let stopText = LioTripLocaleCopy.pick(
                        language,
                        en: "Next on plan: \(stopName)",
                        zh: "晚间安排：\(stopName)",
                        fr: "Prévu ensuite : \(stopName)",
                        ja: "夜の予定：\(stopName)",
                        ru: "Далее по плану: \(stopName)",
                        es: "Siguiente en el plan: \(stopName)",
                        ko: "저녁 일정: \(stopName)",
                        de: "Als Nächstes geplant: \(stopName)"
                    )
                    detail = hotelSaved
                        ? LioTripLocaleCopy.pick(
                            language,
                            en: "\(stopText) · Hotel card ready when you head back",
                            zh: "\(stopText) · 需要回程时可出示酒店卡",
                            fr: "\(stopText) · Carte d’hôtel prête pour le retour",
                            ja: "\(stopText) · お帰りの際はホテルカードを提示できます",
                            ru: "\(stopText) · Карточка отеля готова к возвращению",
                            es: "\(stopText) · Tarjeta del hotel lista para volver",
                            ko: "\(stopText) · 돌아갈 때 호텔 카드를 보여줄 수 있습니다",
                            de: "\(stopText) · Hotelkarte für die Rückfahrt bereit"
                        )
                        : stopText
                } else if hotelSaved {
                    detail = LioTripLocaleCopy.pick(
                        language,
                        en: "Optional: open your hotel card or ride back whenever you’re ready.",
                        zh: "需要时可随时出示住宿地址或打车回程。",
                        fr: "En option : affichez votre carte d’hôtel ou commandez un taxi pour rentrer.",
                        ja: "必要なときにホテル住所の提示やタクシー移動ができます。",
                        ru: "По желанию: откройте карточку отеля или вызовите такси обратно.",
                        es: "Opcional: abre la tarjeta del hotel o pide un taxi para volver.",
                        ko: "필요할 때 숙소 주소를 보여주거나 택시로 돌아갈 수 있습니다.",
                        de: "Optional: Hotelkarte öffnen oder Taxi zurück nehmen."
                    )
                } else {
                    detail = LioTripLocaleCopy.pick(
                        language,
                        en: "Optional: save a hotel address anytime for an easier ride back.",
                        zh: "需要时可随时补充当前住宿地址，方便回程出示。",
                        fr: "En option : enregistrez l’adresse de votre hôtel pour faciliter le retour.",
                        ja: "お帰りに備えて、いつでも宿泊先の住所を登録できます。",
                        ru: "По желанию: сохраните адрес отеля для удобного возвращения.",
                        es: "Opcional: guarda la dirección del hotel para facilitar el regreso.",
                        ko: "돌아갈 때 보여주기 편하도록 언제든 숙소 주소를 저장할 수 있습니다.",
                        de: "Optional: Hoteladresse speichern für eine leichtere Rückfahrt."
                    )
                }
                return LioStageBannerCopy(
                    situation: .evening,
                    title: title,
                    detail: detail,
                    note: nil,
                    dismissalKey: .init(tripID: tripID, situation: .evening, dayKey: dayKey),
                    actionOpensTrips: true
                )
            }

            let time = LioTripLocaleCopy.shortTime(now, language: language, timeZone: timeZone)
            let title = LioTripLocaleCopy.pick(
                language,
                en: "Day \(day) · \(time)",
                zh: "第 \(day) 天 · \(time)",
                fr: "Jour \(day) · \(time)",
                ja: "\(day)日目 · \(time)",
                ru: "День \(day) · \(time)",
                es: "Día \(day) · \(time)",
                ko: "\(day)일차 · \(time)",
                de: "Tag \(day) · \(time)"
            )
            let detail: String
            if case .today(_, let stop?, _) = checklist.now {
                let stopName = stop.name(language)
                if let stopTime = Self.formattedStopTime(stop.time) {
                    detail = LioTripLocaleCopy.pick(
                        language,
                        en: "Next stop: \(stopName) · \(stopTime)",
                        zh: "下一站：\(stopName) · \(stopTime)",
                        fr: "Prochaine étape : \(stopName) · \(stopTime)",
                        ja: "次のスポット：\(stopName) · \(stopTime)",
                        ru: "Следующая точка: \(stopName) · \(stopTime)",
                        es: "Siguiente parada: \(stopName) · \(stopTime)",
                        ko: "다음 장소: \(stopName) · \(stopTime)",
                        de: "Nächster Stopp: \(stopName) · \(stopTime)"
                    )
                } else {
                    detail = LioTripLocaleCopy.pick(
                        language,
                        en: "Next stop: \(stopName)",
                        zh: "下一站：\(stopName)",
                        fr: "Prochaine étape : \(stopName)",
                        ja: "次のスポット：\(stopName)",
                        ru: "Следующая точка: \(stopName)",
                        es: "Siguiente parada: \(stopName)",
                        ko: "다음 장소: \(stopName)",
                        de: "Nächster Stopp: \(stopName)"
                    )
                }
            } else {
                detail = LioTripLocaleCopy.pick(
                    language,
                    en: "Open Trips for today’s plan & routes.",
                    zh: "查看今天安排与前往方式。",
                    fr: "Ouvrez Voyages pour le programme et les trajets du jour.",
                    ja: "今日の予定とアクセスを「旅行」で確認できます。",
                    ru: "Откройте «Поездки» для плана и маршрутов на сегодня.",
                    es: "Abre Viajes para ver el plan y las rutas de hoy.",
                    ko: "오늘 일정과 이동 방법을 여행 탭에서 확인하세요.",
                    de: "Öffne Reisen für den Tagesplan und die Routen."
                )
            }
            return LioStageBannerCopy(
                situation: .daytime,
                title: title,
                detail: detail,
                note: nil,
                dismissalKey: .init(tripID: tripID, situation: .daytime, dayKey: dayKey),
                actionOpensTrips: true
            )

        case .departureDay(let day):
            let title = LioTripLocaleCopy.pick(
                language,
                en: "Day \(day) · Planned departure",
                zh: "第 \(day) 天 · 计划返程",
                fr: "Jour \(day) · Départ prévu",
                ja: "\(day)日目 · 出発予定",
                ru: "День \(day) · Плановый отъезд",
                es: "Día \(day) · Salida prevista",
                ko: "\(day)일차 · 출발 예정",
                de: "Tag \(day) · Geplante Abreise"
            )
            let parts = [confirmedDeparture, departureHub].compactMap { raw -> String? in
                let trimmed = raw?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
                return trimmed.isEmpty ? nil : trimmed
            }
            let detail: String
            if !parts.isEmpty {
                detail = parts.joined(separator: " · ")
            } else {
                detail = LioTripLocaleCopy.pick(
                    language,
                    en: "Review your departure point, luggage & check-out timing.",
                    zh: "核对出发地点、行李与退房安排。",
                    fr: "Vérifiez votre point de départ, vos bagages et l’heure de check-out.",
                    ja: "出発地・荷物・チェックアウト時間をご確認ください。",
                    ru: "Проверьте место отправления, багаж и время выселения.",
                    es: "Revisa el punto de salida, el equipaje y la hora de check-out.",
                    ko: "출발 장소, 수하물, 체크아웃 시간을 확인하세요.",
                    de: "Prüfe Abfahrtsort, Gepäck und Check-out-Zeit."
                )
            }
            return LioStageBannerCopy(
                situation: .departure,
                title: title,
                detail: detail,
                note: LioTripLocaleCopy.pick(
                    language,
                    en: "Planned schedule only — check live status before you leave.",
                    zh: "仅为计划时间，出发前请核对实时动态。",
                    fr: "Horaire prévu uniquement — vérifiez le statut en direct avant de partir.",
                    ja: "予定時刻のみです。出発前に最新状況をご確認ください。",
                    ru: "Только плановое время — проверьте актуальный статус перед выездом.",
                    es: "Solo horario previsto — revisa el estado en directo antes de salir.",
                    ko: "예정 시각 기준입니다. 출발 전 실시간 현황을 확인하세요.",
                    de: "Nur geplanter Zeitplan — vor Abfahrt aktuellen Status prüfen."
                ),
                dismissalKey: .init(tripID: tripID, situation: .departure, dayKey: dayKey),
                actionOpensTrips: true
            )
        }
    }

    /// Formats a stop time as `HH:mm`, stripping seconds when present.
    private static func formattedStopTime(_ raw: String?) -> String? {
        guard let trimmed = raw?.trimmingCharacters(in: .whitespacesAndNewlines), !trimmed.isEmpty else { return nil }
        if let hhmm = LioReminderPlanner.clock(trimmed) { return hhmm }
        let parts = trimmed.split(separator: ":", omittingEmptySubsequences: false)
        if parts.count >= 2, parts.count <= 3,
           let hour = Int(parts[0]), let minute = Int(parts[1]),
           (0..<24).contains(hour), (0..<60).contains(minute) {
            return String(format: "%02d:%02d", hour, minute)
        }
        return trimmed
    }
}

/// Bounded, account-scoped local dismissal store for the dynamic context banner and first-use welcome card.
struct LioStageBannerDismissals: Sendable {
    static let maximumEntries = 60
    private static let keyPrefix = "lio.stageBanner.dismissed.v1."
    private static let welcomePrefix = "lio.welcome.dismissed.v1."

    static func scope(for directory: URL?) -> String {
        guard let path = directory?.path, !path.isEmpty else { return "local" }
        var hash: UInt64 = 14695981039346656037
        for byte in path.utf8 {
            hash ^= UInt64(byte)
            hash &*= 1099511628211
        }
        return String(hash, radix: 16)
    }

    static func isDismissed(_ key: LioStageBannerDismissalKey,
                            scope: String,
                            defaults: UserDefaults = .standard) -> Bool {
        storedKeys(scope: scope, defaults: defaults).contains(key.rawValue)
    }

    static func dismiss(_ key: LioStageBannerDismissalKey,
                        scope: String,
                        defaults: UserDefaults = .standard) {
        var list = storedKeys(scope: scope, defaults: defaults)
        if !list.contains(key.rawValue) {
            list.append(key.rawValue)
            if list.count > maximumEntries {
                list.removeFirst(list.count - maximumEntries)
            }
            defaults.set(list, forKey: keyPrefix + scope)
        }
    }

    static func isWelcomeDismissed(scope: String, defaults: UserDefaults = .standard) -> Bool {
        defaults.bool(forKey: welcomePrefix + scope)
    }

    static func dismissWelcome(scope: String, defaults: UserDefaults = .standard) {
        defaults.set(true, forKey: welcomePrefix + scope)
    }

    private static func storedKeys(scope: String, defaults: UserDefaults) -> [String] {
        defaults.stringArray(forKey: keyPrefix + scope) ?? []
    }
}

/// Dismissal rules for Toolkit's standalone Arrival day banner (`01` §三).
/// Dismissing hides the strip for the current trip only without deleting `LioArrivalProgress`.
enum LioArrivalBannerDismissal {
    static let storageKey = "lio.toolkit.arrival.dismissed.v1"
    static let storageKeyPrefix = "lio.toolkit.arrival.dismissed.v1."
    private static let maximumTrips = 30

    static func tripKey(tripID: String?, arrival: LioTripDay?) -> String {
        let id = (tripID?.isEmpty == false ? tripID! : "local-trip")
        let day = arrival?.description ?? "undated"
        return "\(id)|\(day)"
    }

    static func shouldShow(stage: LioTripStage,
                           arrivalToolAvailable: Bool,
                           tripKey: String,
                           dismissedKeys: Set<String>,
                           manuallyExpanded: Bool) -> Bool {
        guard arrivalToolAvailable else { return false }
        if manuallyExpanded { return true }
        return stage == .arrivalDay && !dismissedKeys.contains(tripKey)
    }

    static func canRestore(stage: LioTripStage,
                           arrivalToolAvailable: Bool,
                           tripKey: String,
                           dismissedKeys: Set<String>,
                           manuallyExpanded: Bool) -> Bool {
        arrivalToolAvailable && stage == .arrivalDay && dismissedKeys.contains(tripKey) && !manuallyExpanded
    }

    static func dismissedKeys(scope: String, defaults: UserDefaults = .standard) -> Set<String> {
        Set(defaults.stringArray(forKey: storageKeyPrefix + scope) ?? [])
    }

    static func dismiss(_ tripKey: String, scope: String, defaults: UserDefaults = .standard) {
        let key = storageKeyPrefix + scope
        var list = defaults.stringArray(forKey: key) ?? []
        if !list.contains(tripKey) {
            list.append(tripKey)
            if list.count > maximumTrips {
                list.removeFirst(list.count - maximumTrips)
            }
            defaults.set(list, forKey: key)
        }
    }
}

#if os(iOS)
import SwiftUI

/// Collapsible six-context dynamic card shown in Lio's home view.
struct LioStageBannerView: View {
    let copy: LioStageBannerCopy
    let language: LioLanguage
    let open: () -> Void
    let dismiss: () -> Void

    var body: some View {
        HStack(alignment: .center, spacing: LioTheme.Spacing.xs) {
            Button(action: open) {
                VStack(alignment: .leading, spacing: 3) {
                    Text(copy.title)
                        .lioTypeface(.cardTitle)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    if let detail = copy.detail {
                        Text(detail)
                            .lioTypeface(.secondary)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    if let note = copy.note {
                        Text(note)
                            .font(.caption2)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                .multilineTextAlignment(.leading)
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel([copy.title, copy.detail, copy.note].compactMap { $0 }.joined(separator: ", "))
            .accessibilityIdentifier("lio.chat-home.now")

            Button(action: dismiss) {
                Image(systemName: "xmark")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .frame(width: 44, height: 44)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(LioTripLocaleCopy.pick(
                language,
                en: "Hide for today",
                zh: "今天先收起",
                fr: "Masquer pour aujourd’hui",
                ja: "今日は非表示にする",
                ru: "Скрыть на сегодня",
                es: "Ocultar por hoy",
                ko: "오늘은 숨기기",
                de: "Für heute ausblenden"
            ))
            .accessibilityIdentifier("lio.stage-banner.dismiss")
        }
        .padding(.leading, LioTheme.Spacing.md)
        .padding(.trailing, 4)
        .padding(.vertical, LioTheme.Spacing.xs)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.stage-banner.\(copy.situation.rawValue)")
    }
}

/// Lightweight 3-entry first-use card inside an empty Lio session. All choices are skippable and never write history.
struct LioWelcomeEntryCard: View {
    let language: LioLanguage
    let select: (LioWelcomeEntry) -> Void
    let skip: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(spacing: LioTheme.Spacing.xs) {
                Text(LioWelcomeEntry.heading(language))
                    .lioTypeface(.cardTitle)
                    .foregroundStyle(LioTheme.ink)
                    .accessibilityAddTraits(.isHeader)
                Spacer(minLength: 0)
                Button(action: skip) {
                    Text(LioWelcomeEntry.skipTitle(language))
                        .font(.subheadline.weight(.medium))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .frame(minWidth: 44, minHeight: 44, alignment: .trailing)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.welcome.skip")
            }

            VStack(spacing: LioTheme.Spacing.xs) {
                ForEach(LioWelcomeEntry.allCases) { entry in
                    Button { select(entry) } label: {
                        HStack(spacing: LioTheme.Spacing.sm) {
                            Image(systemName: entry.symbol)
                                .font(.body.weight(.semibold))
                                .foregroundStyle(LioGlassPalette.ink)
                                .frame(width: 28, height: 28)
                                .accessibilityHidden(true)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(entry.title(language))
                                    .font(.subheadline.weight(.semibold))
                                    .foregroundStyle(LioTheme.ink)
                                Text(entry.subtitle(language))
                                    .font(.footnote)
                                    .foregroundStyle(LioTheme.inkSecondary)
                            }
                            .frame(maxWidth: .infinity, alignment: .leading)
                            Image(systemName: "chevron.right")
                                .font(.caption.weight(.semibold))
                                .foregroundStyle(LioTheme.inkSecondary)
                                .accessibilityHidden(true)
                        }
                        .padding(.horizontal, LioTheme.Spacing.sm)
                        .padding(.vertical, 8)
                        .frame(minHeight: 48)
                        .background(LioTheme.surfaceSunken,
                                    in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier(entry.identifier)
                }
            }
        }
        .padding(.horizontal, LioTheme.Spacing.md)
        .padding(.vertical, LioTheme.Spacing.xs)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.welcome.card")
    }
}

/// Dismissible Arrival day strip shown above Toolkit's 6 quick-access tiles.
struct LioArrivalBannerView: View {
    let language: LioLanguage
    let doneCount: Int
    let totalCount: Int
    let open: () -> Void
    let dismiss: () -> Void

    var body: some View {
        HStack(spacing: LioTheme.Spacing.xs) {
            Button(action: open) {
                HStack(spacing: LioTheme.Spacing.sm) {
                    Image(systemName: "airplane.arrival")
                        .font(.body.weight(.semibold))
                        .foregroundStyle(LioGlassPalette.ink)
                        .frame(width: 28, height: 28)
                        .accessibilityHidden(true)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(LioTripLocaleCopy.pick(
                            language,
                            en: "Arrival day",
                            zh: "落地当天要办的事",
                            fr: "Jour d’arrivée",
                            ja: "到着当日のやること",
                            ru: "День прибытия",
                            es: "Día de llegada",
                            ko: "도착 당일 할 일",
                            de: "Ankunftstag"
                        ))
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(LioTheme.ink)
                        Text(LioTripLocaleCopy.pick(
                            language,
                            en: "\(doneCount) of \(totalCount) done · Tap to continue",
                            zh: "已完成 \(doneCount)/\(totalCount) · 点开继续",
                            fr: "\(doneCount) sur \(totalCount) terminé(s) · Touchez pour continuer",
                            ja: "\(doneCount)/\(totalCount) 完了 · タップして続ける",
                            ru: "Готово \(doneCount) из \(totalCount) · Нажмите, чтобы продолжить",
                            es: "\(doneCount) de \(totalCount) completado(s) · Toca para continuar",
                            ko: "\(doneCount)/\(totalCount) 완료 · 탭하여 계속",
                            de: "\(doneCount) von \(totalCount) erledigt · Tippen zum Fortfahren"
                        ))
                            .font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .padding(.vertical, 6)
                .frame(minHeight: 44, alignment: .leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.tools.arrival-banner")

            Button(action: dismiss) {
                Image(systemName: "xmark")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .frame(width: 44, height: 44)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(LioTripLocaleCopy.pick(
                language,
                en: "Dismiss arrival banner",
                zh: "收起落地横条",
                fr: "Masquer la bannière d’arrivée",
                ja: "到着バナーを閉じる",
                ru: "Скрыть баннер прибытия",
                es: "Ocultar aviso de llegada",
                ko: "도착 배너 닫기",
                de: "Ankunftsbanner ausblenden"
            ))
            .accessibilityIdentifier("lio.tools.arrival.dismiss")
        }
        .padding(.leading, LioTheme.Spacing.md)
        .padding(.trailing, 4)
        .padding(.vertical, 4)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }
}
#endif
