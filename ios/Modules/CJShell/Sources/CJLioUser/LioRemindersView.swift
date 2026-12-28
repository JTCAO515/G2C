#if os(iOS)
import SwiftUI

/// #1790 (59C-2): the Reminders tool. A-8 (#2852): every kind of reminder with three levels (off, in the app, in the
/// app plus a notification), and what the time-to-leave and visa-free stay reminders have set. Everything is computed
/// on the phone and scheduled as local notifications; the page only reads the trip.
/// Shown only when `G2CRemindersEnabled` is YES (see `LioReminderFeature`).
struct LioRemindersView: View {
    let language: LioLanguage
    /// The trip as the tools read it, read again each time the page sets reminders.
    let profile: @MainActor () -> LioTravelProfile
    var rules: LioArrivalRules? = try? LioArrivalRules.bundled()
    var center: any LioAttractionReminderCenter = LioSystemReminderCenter()
    var defaults: UserDefaults = .standard

    private var settings: LioReminderSettings { store.load() }
    @State private var loaded = false
    @State private var result: LioReminderSync.Outcome?
    @State private var failed = false
    @State private var sharingFailed = false
    /// The last `apply` started; the next one waits for it, so a slow permission prompt cannot finish after a newer choice.
    @State private var pending: Task<Void, Never>?
    @Environment(\.scenePhase) private var scenePhase
    /// The passport country the signed-in account chose in Arrival Mode or Local Support. The trip profile reads only
    /// the device-wide key from before #1741, which is empty once an account has its own, so this wins when set.
    @LioNationalityBinding private var nationality: String
    /// The signed-in account (#1922), the same scope the sight booking reminders use; signed out or in a preview,
    /// one shared scope that no account deletion targets.
    @Environment(\.lioReminderScope) private var accountScope
    @Environment(\.lioConsent) private var consent
    @Environment(\.lioConsentSessionIsCurrent) private var sessionIsCurrent

    private var scope: LioAttractionReminderScope { accountScope ?? LioAttractionReminderScope(account: nil) }

    private func currentProfile() -> LioTravelProfile { profile().withNationality(nationality) }

    private var store: LioReminderSettingsStore { .init(defaults: defaults, scope: scope) }
    private var sync: LioReminderSync {
        .init(center: center, scope: scope, defaults: defaults, sessionIsCurrent: sessionIsCurrent)
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                if LioReminderMutedKinds.enabledInBuild, let consent, let accountScope,
                   accountScope != LioAttractionReminderScope(account: nil) {
                    sharingCard(consent)
                }
                ForEach(LioReminderKind.pageOrder, id: \.key) { kind in kindCard(kind) }
                notice
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.vertical, 18)
        }
        .lioPageCanvas()
        .lioNavigationBarBackground()
        .navigationTitle(LioTool.reminders.name(language))
        .navigationBarTitleDisplayMode(.inline)
        .task(id: scope.segment) {
            sharingFailed = false
            loaded = true
            schedule()
            await pending?.value
        }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active, loaded { schedule() }
        }
    }

    private func sharingCard(_ consent: LioConsent) -> some View {
        let detail = LioTripLocaleCopy.pick(
            language,
            en: "When you turn this on, new messages from this account on this device include muted categories, even those off by default. Our Hong Kong service receives the categories without reminder content. The model answering you may receive them to reduce unwanted reminders. We keep these categories in a record of each message until you delete your account. Clearing chat won’t remove them. Turning off sharing or AI processing stops sharing with new messages. Turning AI back on won’t restart sharing.",
            zh: "开启后，本机当前账号每次发新消息都会把关闭的提醒类别（含默认关闭项）发给香港服务，不含具体提醒内容。回答模型可能收到这些类别，以减少主动提醒。系统会为每条消息单独记录这些类别，保留至你注销账号，清空聊天不会删除。关闭分享或 AI 处理后，新消息不再分享。重新开启 AI 不会自动恢复分享。",
            fr: "Si cette option est activée, vos nouveaux messages sur cet appareil incluent les catégories désactivées (y compris celles désactivées par défaut), sans le contenu des rappels. Notre service à Hong Kong et le modèle qui vous répond peuvent les recevoir pour limiter les rappels indésirables. Elles restent associées à chaque message jusqu’à la suppression du compte (vider le chat ne les efface pas). Désactiver le partage ou l’IA arrête l’envoi pour les nouveaux messages ; réactiver l’IA ne le relance pas.",
            ja: "オンにすると、この端末の現在のアカウントから送る新しいメッセージにオフにした通知区分（初期状態でオフの項目を含む）が付与されます（通知内容自体は含まれません）。香港のサービスおよび応答モデルが不要な通知を減らすために受け取ることがあります。これらの区分は各メッセージの記録としてアカウント削除まで保持され、チャット消去では削除されません。共有または AI 処理をオフにすると新しいメッセージでは共有されず、AI を再びオンにしても自動再開しません。",
            ru: "Когда эта опция включена, новые сообщения этого аккаунта на этом устройстве передают отключённые категории (включая отключённые по умолчанию) без текста напоминаний в наш сервис в Гонконге и модели ответа, чтобы уменьшить лишние уведомления. Категории сохраняются в записи каждого сообщения до удаления аккаунта (очистка чата их не удаляет). Отключение обмена или ИИ останавливает передачу в новых сообщениях; повторное включение ИИ не возобновляет её автоматически.",
            es: "Al activarlo, los nuevos mensajes de esta cuenta en este dispositivo incluyen las categorías silenciadas (incluso las desactivadas por defecto), sin el contenido del recordatorio. Nuestro servicio en Hong Kong y el modelo que responde pueden recibirlas para reducir avisos no deseados. Se conservan en el registro de cada mensaje hasta que elimines tu cuenta; vaciar el chat no las borra. Desactivar esta opción o la IA detiene el envío en nuevos mensajes y volver a activar la IA no lo reanuda.",
            ko: "이 옵션을 켜면 이 기기의 현재 계정에서 보내는 새 메시지에 끈 알림 범주(기본 꺼짐 항목 포함)가 알림 내용 없이 홍콩 서비스와 응답 모델에 전달되어 불필요한 알림을 줄입니다. 해당 범주는 각 메시지 기록에 계정 삭제 시까지 보관되며 대화 비우기로는 지워지지 않습니다. 공유나 AI 처리를 끄면 새 메시지에서 중단되며 AI를 다시 켜도 자동 재개되지 않습니다.",
            de: "Wenn aktiviert, enthalten neue Nachrichten dieses Kontos auf diesem Gerät stummgeschaltete Kategorien (auch standardmäßig deaktivierte), jedoch keine Erinnerungsinhalte. Unser Dienst in Hongkong und das Antwortmodell können sie erhalten, um unerwünschte Hinweise zu reduzieren. Sie bleiben bis zur Kontolöschung im Nachrichtenprotokoll gespeichert; das Leeren des Chats entfernt sie nicht. Das Ausschalten von Teilen oder KI-Verarbeitung stoppt die Übermittlung für neue Nachrichten; ein erneutes Aktivieren der KI schaltet sie nicht automatisch wieder ein."
        )
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Toggle(LioTripLocaleCopy.pick(
                language,
                en: "Share muted categories with Lio",
                zh: "与 Lio 分享静音类别",
                fr: "Partager les catégories masquées avec Lio",
                ja: "オフにした通知区分を Lio に共有",
                ru: "Делиться отключёнными категориями с Lio",
                es: "Compartir categorías silenciadas con Lio",
                ko: "끈 알림 범주를 Lio와 공유",
                de: "Stummgeschaltete Kategorien mit Lio teilen"
            ), isOn: Binding(
                get: { consent.sharesMutedReminders },
                set: { sharingFailed = !consent.setMutedReminderSharing($0, isCurrent: sessionIsCurrent) }
            ))
            .font(.headline).foregroundStyle(LioTheme.ink)
            .disabled(!loaded || !sessionIsCurrent() || !consent.aiProcessing)
            .accessibilityIdentifier("lio.reminders.shareMuted")
            .accessibilityHint(detail)
            if !consent.aiProcessing {
                Text(LioTripLocaleCopy.pick(
                    language,
                    en: "Sharing requires AI processing in Privacy.",
                    zh: "分享需要先在「隐私」中开启 AI 处理。",
                    fr: "Le partage nécessite le traitement IA dans Confidentialité.",
                    ja: "共有するには「プライバシー」で AI 処理をオンにしてください。",
                    ru: "Для этого нужно включить обработку ИИ в разделе «Конфиденциальность».",
                    es: "Compartir requiere activar el procesamiento de IA en Privacidad.",
                    ko: "공유하려면 ‘개인정보’에서 AI 처리를 켜야 합니다.",
                    de: "Zum Teilen muss die KI-Verarbeitung unter Datenschutz aktiviert sein."
                ))
                    .font(.subheadline).foregroundStyle(LioTheme.ink)
            }
            Text(detail).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            if sharingFailed {
                Text(LioTripLocaleCopy.pick(
                    language,
                    en: "Couldn’t save. Your previous choice still applies.",
                    zh: "保存失败，之前的选择仍然有效。",
                    fr: "Impossible d’enregistrer. Votre choix précédent reste actif.",
                    ja: "保存できませんでした。以前の設定が維持されます。",
                    ru: "Не удалось сохранить. Действует прежний выбор.",
                    es: "No se pudo guardar. Sigue vigente tu elección anterior.",
                    ko: "저장하지 못했습니다. 이전 선택이 그대로 유지됩니다.",
                    de: "Konnte nicht gespeichert werden. Deine vorherige Auswahl gilt weiter."
                ))
                    .font(.subheadline.weight(.semibold)).foregroundStyle(LioTheme.ink)
                    .accessibilityIdentifier("lio.reminders.shareMuted.failed")
            }
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    // MARK: - One kind

    private func kindCard(_ kind: LioReminderKind) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(kind.name(language)).font(.headline).foregroundStyle(LioTheme.ink)
            Text(kind.summary(language))
                .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            ViewThatFits(in: .horizontal) {
                HStack(spacing: LioTheme.Spacing.xs) { levelChips(kind) }
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) { levelChips(kind) }
            }
            .accessibilityElement(children: .contain)
            .accessibilityLabel(kind.name(language))
            .accessibilityIdentifier("lio.reminders.\(kind.key)")
            if kind == .leave { leaveDetail }
            if kind == .visaStay { stayDetail }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private func levelChips(_ kind: LioReminderKind) -> some View {
        ForEach(kind.levels, id: \.self) { level in
            LioFilterChip(title: level.name(language), selected: settings.level(kind) == level,
                          identifier: "lio.reminders.\(kind.key).\(level.identifier)") {
                edit { $0.set(kind, level) }
            }
            .fixedSize()
        }
    }

    // MARK: - Time to leave

    @ViewBuilder private var leaveDetail: some View {
        if settings.notifies(.leave) {
            let stops = LioReminderPlanner.leaveRequests(stops: currentProfile().stops, now: .now,
                                                         leadMinutes: settings.leadMinutes, language: language, scope: scope)
            // R1 (#2781): the same selection chips as Nearby, not a system-grey segmented control.
            ViewThatFits(in: .horizontal) {
                HStack(spacing: LioTheme.Spacing.xs) { leadChips }
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) { leadChips }
            }
            .accessibilityElement(children: .contain)
            .accessibilityLabel(LioTripLocaleCopy.pick(language, en: "Remind me", zh: "提前", fr: "Me rappeler", ja: "事前通知", ru: "Напомнить за", es: "Avisarme con", ko: "미리 알림", de: "Erinnern"))
            .accessibilityIdentifier("lio.reminders.lead")
            Text(leaveStatus(stops.count))
                .font(.subheadline.weight(.semibold)).foregroundStyle(LioTheme.ink)
                .accessibilityIdentifier("lio.reminders.leave.status")
        }
    }

    private var leadChips: some View {
        ForEach(LioReminderPlanner.leadChoices, id: \.self) { minutes in
            LioFilterChip(title: LioTripLocaleCopy.pick(language, en: "\(minutes) min", zh: "\(minutes) 分钟", fr: "\(minutes) min", ja: "\(minutes)分", ru: "\(minutes) мин", es: "\(minutes) min", ko: "\(minutes)분", de: "\(minutes) Min."),
                          selected: settings.leadMinutes == minutes,
                          identifier: "lio.reminders.lead.\(minutes)") {
                edit { $0.leadMinutes = minutes }
            }
            .fixedSize()
        }
    }

    private func leaveStatus(_ count: Int) -> String {
        if case .notAllowed = result { return notAllowedText }
        if failed { return failedText }
        let horizon = LioReminderPlanner.horizonDays
        let horizonSpan = LioTripLocaleCopy.days(horizon, language)
        if count == 0 {
            return LioTripLocaleCopy.pick(
                language,
                en: "Nothing to remind about in the next \(horizon) days. Places need a day and a start time in your plan.",
                zh: "接下来 \(horizon) 天没有要提醒的地方。计划里的地方要有日期和开始时间。",
                fr: "Rien à rappeler au cours des \(horizonSpan) prochains. Les lieux doivent avoir un jour et une heure de début dans votre programme.",
                ja: "今後\(horizonSpan)に通知する予定はありません。計画のスポットには日付と開始時刻が必要です。",
                ru: "На ближайшие \(horizonSpan) напоминаний нет. У мест в плане должны быть указаны дата и время начала.",
                es: "No hay nada que recordar en los próximos \(horizonSpan). Los lugares deben tener día y hora de inicio en tu plan.",
                ko: "앞으로 \(horizonSpan) 동안 알릴 일정이 없습니다. 계획의 장소에 날짜와 시작 시각이 있어야 합니다.",
                de: "In den nächsten \(horizonSpan) stehen keine Erinnerungen an. Orte in deinem Plan brauchen Datum und Startzeit."
            )
        }
        return LioTripLocaleCopy.plural(
            count,
            language: language,
            en: LioPluralForms(
                one: "{count} reminder set for the next \(horizon) days.",
                other: "{count} reminders set for the next \(horizon) days."
            ),
            zh: LioPluralForms(other: "已设置 {count} 条，覆盖接下来 \(horizon) 天。"),
            fr: LioPluralForms(
                one: "{count} rappel défini pour les \(horizonSpan) prochains.",
                other: "{count} rappels définis pour les \(horizonSpan) prochains."
            ),
            ja: LioPluralForms(other: "今後\(horizonSpan)に {count}件のリマインダーを設定しました。"),
            ru: LioPluralForms(
                one: "Настроено {count} напоминание на ближайшие \(horizonSpan).",
                few: "Настроено {count} напоминания на ближайшие \(horizonSpan).",
                many: "Настроено {count} напоминаний на ближайшие \(horizonSpan).",
                other: "Настроено {count} напоминания на ближайшие \(horizonSpan)."
            ),
            es: LioPluralForms(
                one: "{count} recordatorio activado para los próximos \(horizonSpan).",
                other: "{count} recordatorios activados para los próximos \(horizonSpan)."
            ),
            ko: LioPluralForms(other: "앞으로 \(horizonSpan) 동안 알림 {count}개가 설정되었습니다."),
            de: LioPluralForms(
                one: "{count} Erinnerung für die nächsten \(horizonSpan) gesetzt.",
                other: "{count} Erinnerungen für die nächsten \(horizonSpan) gesetzt."
            )
        )
    }

    // MARK: - Visa-free stay countdown

    @ViewBuilder private var stayDetail: some View {
        if settings.level(.visaStay) != .off {
            let current = currentProfile()
            let today = LioArrivalDay(date: .now)
            let stay = LioReminderPlanner.stay(profile: current, rules: rules, today: today)
            stayStatusText(stayStatus(stay, today: LioTripDay(today.description) ?? LioTripDay(date: .now)))
                .font(.subheadline)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("lio.reminders.stay.status")
            if let stay, stay.isTransit, settings.notifies(.visaStay) {
                // A-1 §2: a transit stay is shown in the app only, whatever the level.
                Text(LioTripLocaleCopy.pick(
                    language,
                    en: "A transit stay is shown in the app only; no notification is set for it.",
                    zh: "过境停留只在 App 里显示，不设通知。",
                    fr: "Un séjour en transit s’affiche uniquement dans l’app ; aucune notification n’est créée.",
                    ja: "トランジット滞在はアプリ内表示のみで、通知は設定されません。",
                    ru: "Транзитное пребывание отображается только в приложении, без уведомлений.",
                    es: "Una estancia en tránsito solo se muestra en la app; no se crea notificación.",
                    ko: "경유 체류는 앱 안에서만 표시되며 알림은 설정되지 않습니다.",
                    de: "Ein Transitaufenthalt wird nur in der App angezeigt; dafür wird keine Mitteilung gesetzt."
                ))
                    .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.reminders.stay.transit")
            }
        }
    }

    /// R1 (#2781): only the day count is bold ink; the rule, the check date and the source note are secondary.
    /// The words are unchanged: `lead` and `detail` join back into the same sentence as before.
    private func stayStatusText(_ status: (lead: String, detail: String)) -> Text {
        let lead = Text(status.lead).fontWeight(.semibold).foregroundStyle(LioTheme.ink)
        guard !status.detail.isEmpty else { return lead }
        let detail = Text(status.detail).foregroundStyle(LioTheme.inkSecondary)
        return status.lead.isEmpty ? detail : lead + detail
    }

    private func stayStatus(_ stay: LioReminderPlanner.Stay?, today: LioTripDay) -> (lead: String, detail: String) {
        if settings.notifies(.visaStay), case .notAllowed = result { return (notAllowedText, "") }
        guard let stay else {
            return ("", LioTripLocaleCopy.pick(
                language,
                en: "No visa-free answer for this trip yet. Add your passport, arrival day and days in China in Arrival Mode, or check the official sources.",
                zh: "这趟行程暂时没有免签结论。请在落地模式里补上护照、入境日期和停留天数，或查看官方渠道。",
                fr: "Aucune indication d’exemption de visa pour ce voyage. Ajoutez votre passeport, date d’arrivée et durée en mode Arrivée, ou consultez les sources officielles.",
                ja: "この旅行のビザ免除判定はまだありません。到着モードでパスポート・入国日・滞在日数を入力するか、公式情報をご確認ください。",
                ru: "Пока нет вывода по безвизовому режиму для этой поездки. Укажите паспорт, дату въезда и срок в «Режиме прибытия» или проверьте официальные источники.",
                es: "Aún no hay resultado de exención de visa para este viaje. Añade tu pasaporte, fecha de llegada y días en China en Modo Llegada o revisa las fuentes oficiales.",
                ko: "이 여행의 무비자 판단이 아직 없습니다. 도착 모드에서 여권, 입국일, 체류 일수를 입력하거나 공식 출처를 확인하세요.",
                de: "Noch keine Angabe zur Visumfreiheit für diese Reise. Ergänze Pass, Ankunftstag und Aufenthaltsdauer im Ankunftsmodus oder prüfe die offiziellen Quellen."
            ))
        }
        let last = LioAttractionBookingRule.day(stay.lastAllowedDay.description)
            .map { LioAttractionReminder.visitText($0, language) } ?? stay.lastAllowedDay.description
        let maxSpan = LioTripLocaleCopy.days(stay.maxDays, language)
        let rule = LioTripLocaleCopy.pick(
            language,
            en: "Up to \(stay.maxDays) days from arrival, so the last day is \(last). Rule checked on \(stay.checkedOn); confirm with the official source.",
            zh: "自入境当天起最多 \(stay.maxDays) 天，最后一天是 \(last)。规则核对于 \(stay.checkedOn)，请以官方渠道为准。",
            fr: "Jusqu’à \(maxSpan) à compter de l’arrivée, soit jusqu’au \(last). Règle vérifiée le \(stay.checkedOn) ; confirmez auprès de la source officielle.",
            ja: "入国日から最大\(maxSpan)で、最終日は\(last)です。確認日：\(stay.checkedOn)。公式情報でご確認ください。",
            ru: "До \(maxSpan) со дня въезда, последний день — \(last). Правило проверено \(stay.checkedOn); уточните в официальном источнике.",
            es: "Hasta \(maxSpan) desde la llegada; el último día es el \(last). Regla revisada el \(stay.checkedOn); confírmalo en la fuente oficial.",
            ko: "입국일로부터 최대 \(maxSpan)이며 마지막 날은 \(last)입니다. 규정 확인일: \(stay.checkedOn). 공식 출처에서 확인하세요.",
            de: "Bis zu \(maxSpan) ab Ankunft, letzter Tag ist der \(last). Regel geprüft am \(stay.checkedOn); bitte bei der offiziellen Quelle bestätigen."
        )
        guard let number = stay.dayNumber(today: today) else { return ("", rule) }
        let left = stay.daysLeft(today: today)
        if left < 0 {
            return (LioTripLocaleCopy.pick(
                language,
                en: "Day \(number). This is past the day the rule counts to. Check the official sources now.",
                zh: "第 \(number) 天，已超过规则算到的那一天，请立即查看官方渠道。",
                fr: "Jour \(number). La durée calculée par la règle est dépassée. Consultez immédiatement les sources officielles.",
                ja: "\(number)日目です。規定の上限日を超えています。直ちに公式情報をご確認ください。",
                ru: "День \(number). Расчётный срок по правилу уже истёк. Срочно проверьте официальные источники.",
                es: "Día \(number). Se superó la fecha límite calculada. Consulta las fuentes oficiales ahora.",
                ko: "\(number)일차입니다. 규정상 계산된 기간을 지났습니다. 지금 공식 출처를 확인하세요.",
                de: "Tag \(number). Das berechnete Limit ist überschritten. Prüfe sofort die offiziellen Quellen."
            ), "")
        }
        let lead = LioTripLocaleCopy.plural(
            left,
            language: language,
            en: LioPluralForms(
                one: "Day \(number); {count} day to the last allowed day. ",
                other: "Day \(number); {count} days to the last allowed day. "
            ),
            zh: LioPluralForms(other: "今天是第 \(number) 天，离最后允许的那天还有 {count} 天。"),
            fr: LioPluralForms(
                one: "Jour \(number) ; encore {count} jour jusqu’au dernier jour autorisé. ",
                other: "Jour \(number) ; encore {count} jours jusqu’au dernier jour autorisé. "
            ),
            ja: LioPluralForms(other: "本日\(number)日目、滞在最終日まであと{count}日です。"),
            ru: LioPluralForms(
                one: "День \(number); до последнего разрешённого дня остался {count} день. ",
                few: "День \(number); до последнего разрешённого дня осталось {count} дня. ",
                many: "День \(number); до последнего разрешённого дня осталось {count} дней. ",
                other: "День \(number); до последнего разрешённого дня осталось {count} дня. "
            ),
            es: LioPluralForms(
                one: "Día \(number); falta {count} día para el último día permitido. ",
                other: "Día \(number); faltan {count} días para el último día permitido. "
            ),
            ko: LioPluralForms(other: "오늘 \(number)일차이며 허용 최종일까지 {count}일 남았습니다. "),
            de: LioPluralForms(
                one: "Tag \(number); noch {count} Tag bis zum letzten erlaubten Tag. ",
                other: "Tag \(number); noch {count} Tage bis zum letzten erlaubten Tag. "
            )
        )
        return (lead, rule)
    }

    // MARK: - Shared

    private var notice: some View {
        let local = LioTripLocaleCopy.pick(
            language,
            en: "“In the app” shows a card in Go2China only. “App and notification” also sets a notification on this phone based on your plan when you last opened this page. If you don’t get notifications, allow them for Go2China in iOS Settings.",
            zh: "「只在 App 里」只在 Go2China 里出卡片。「App 里加通知」还会按你上次打开本页时的计划，在本机设置通知。收不到时，请在 iOS 设置里允许 Go2China 的通知。",
            fr: "« Dans l’app » affiche uniquement une carte dans Go2China. « App et notification » crée aussi une notification sur ce téléphone selon votre programme lors de votre dernière visite ici. Si vous ne les recevez pas, autorisez-les dans les Réglages iOS.",
            ja: "「アプリ内のみ」は Go2China 内にカードを表示します。「アプリ＋通知」はこのページを最後に開いた時点の計画に基づき端末通知も設定します。届かない場合は iOS の設定で Go2China の通知を許可してください。",
            ru: "«В приложении» показывает карточку только в Go2China. «Приложение и уведомление» также создаёт уведомление на этом телефоне по плану на момент последнего открытия страницы. Если уведомления не приходят, разрешите их в настройках iOS.",
            es: "«En la app» solo muestra una tarjeta en Go2China. «App y notificación» también programa una notificación local según tu plan al abrir esta página. Si no las recibes, actívalas para Go2China en los Ajustes de iOS.",
            ko: "‘앱 내에서만’은 Go2China 안에 카드만 표시합니다. ‘앱 및 알림’은 이 페이지를 마지막으로 열었을 때의 계획에 따라 기기 알림도 설정합니다. 알림이 오지 않으면 iOS 설정에서 Go2China 알림을 허용해 주세요.",
            de: "„In der App“ zeigt nur eine Karte in Go2China. „App und Mitteilung“ setzt zusätzlich eine Mitteilung auf diesem iPhone anhand deines Plans beim letzten Öffnen dieser Seite. Falls keine ankommen, erlaube sie für Go2China in den iOS-Einstellungen."
        )
        let localOnly = LioTripLocaleCopy.pick(
            language,
            en: "“In the app” shows a card in Go2China only; “App and notification” also sets a notification on this phone. Reminders are set on this phone only; nothing is sent anywhere. They follow your plan as it was when you last opened this page. If you do not get them, allow notifications for Go2China in iOS Settings.",
            zh: "「只在 App 里」只在 Go2China 里出卡片；「App 里加通知」还会在这部手机上设通知。提醒只设在这部手机上，不会发送到任何地方。它们按你上次打开本页时的计划设置。收不到时，请在 iOS 设置里允许 Go2China 的通知。",
            fr: "« Dans l’app » affiche uniquement une carte dans Go2China ; « App et notification » crée aussi une notification sur ce téléphone. Les rappels restent uniquement sur cet appareil et ne sont envoyés nulle part. Ils suivent votre programme tel qu’il était à votre dernière visite. Si vous ne les recevez pas, autorisez les notifications dans les Réglages iOS.",
            ja: "「アプリ内のみ」は Go2China 内にカードを表示し、「アプリ＋通知」はこの端末に通知も設定します。リマインダーはこの端末のみに保存され、外部へは送信されません。最後にこのページを開いた時点の計画に従います。届かない場合は iOS の設定で Go2China の通知を許可してください。",
            ru: "«В приложении» показывает карточку только в Go2China; «Приложение и уведомление» также создаёт уведомление на этом телефоне. Напоминания хранятся только на этом устройстве и никуда не отправляются. Они опираются на план при последнем открытии этой страницы. Если уведомления не приходят, разрешите их в настройках iOS.",
            es: "«En la app» solo muestra una tarjeta en Go2China; «App y notificación» también programa una notificación local. Los recordatorios solo se guardan en este teléfono y no se envían a ningún sitio. Siguen tu plan tal como estaba la última vez que abriste esta página. Si no los recibes, permite las notificaciones de Go2China en los Ajustes de iOS.",
            ko: "‘앱 내에서만’은 Go2China 안에 카드만 표시하며, ‘앱 및 알림’은 이 기기에 알림도 설정합니다. 알림은 이 기기에만 저장되고 외부로 전송되지 않습니다. 이 페이지를 마지막으로 열었을 때의 계획을 따릅니다. 알림이 오지 않으면 iOS 설정에서 Go2China 알림을 허용해 주세요.",
            de: "„In der App“ zeigt nur eine Karte in Go2China; „App und Mitteilung“ setzt zusätzlich eine lokale Mitteilung. Erinnerungen bleiben ausschließlich auf diesem iPhone und werden nirgendwohin gesendet. Sie richten sich nach dem Plan beim letzten Öffnen dieser Seite. Falls sie nicht ankommen, erlaube Mitteilungen für Go2China in den iOS-Einstellungen."
        )
        return Text(LioReminderMutedKinds.enabledInBuild ? local : localOnly)
            .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityIdentifier("lio.reminders.notice")
    }

    private var notAllowedText: String {
        LioTripLocaleCopy.pick(
            language,
            en: "Notifications are off for Go2China. Turn them on in iOS Settings to get reminders.",
            zh: "Go2China 的通知没有打开。请在 iOS 设置里打开，才能收到提醒。",
            fr: "Les notifications sont désactivées pour Go2China. Activez-les dans les Réglages iOS pour recevoir des rappels.",
            ja: "Go2China の通知がオフです。リマインダーを受け取るには iOS の設定でオンにしてください。",
            ru: "Уведомления для Go2China выключены. Включите их в настройках iOS, чтобы получать напоминания.",
            es: "Las notificaciones de Go2China están desactivadas. Actívalas en los Ajustes de iOS para recibir recordatorios.",
            ko: "Go2China 알림이 꺼져 있습니다. 알림을 받으려면 iOS 설정에서 켜 주세요.",
            de: "Mitteilungen für Go2China sind deaktiviert. Aktiviere sie in den iOS-Einstellungen, um Erinnerungen zu erhalten."
        )
    }

    private var failedText: String {
        LioTripLocaleCopy.pick(
            language,
            en: "Could not set the reminders. Try again.",
            zh: "提醒没设成功，请再试一次。",
            fr: "Impossible de définir les rappels. Veuillez réessayer.",
            ja: "リマインダーを設定できませんでした。もう一度お試しください。",
            ru: "Не удалось настроить напоминания. Повторите попытку.",
            es: "No se pudieron configurar los recordatorios. Inténtalo de nuevo.",
            ko: "알림을 설정하지 못했습니다. 다시 시도해 주세요.",
            de: "Erinnerungen konnten nicht gesetzt werden. Bitte erneut versuchen."
        )
    }

    private func edit(_ change: (inout LioReminderSettings) -> Void) {
        guard loaded, sessionIsCurrent() else { return }
        schedule(sync.editingSettings(change))
    }

    private func schedule(_ edit: LioReminderSync? = nil) {
        let work = edit ?? sync
        let previous = pending
        pending = Task {
            await previous?.value
            await apply(work)
        }
    }

    private func apply(_ sync: LioReminderSync) async {
        guard loaded, sessionIsCurrent(), scope == sync.scope else { return }
        // Load the latest preferences inside the common scheduling line. Neither reopening
        // this page nor resuming a queued task should write an old snapshot back.
        do {
            let outcome = try await LioReminderSyncLine.apply {
                guard sync.sessionIsCurrent(), sync.scope == scope else { throw CancellationError() }
                return try await sync.apply(settings: settings, profile: currentProfile(), rules: rules, now: .now,
                                            language: language, isCurrent: sync.sessionIsCurrent)
            }
            guard sync.sessionIsCurrent() else { return }
            result = outcome
            failed = false
        } catch {
            if sync.sessionIsCurrent() { failed = true }
        }
    }
}

#if DEBUG
/// Screenshots and the simulator: a made-up trip and a notification centre that grants and keeps nothing, so the page
/// shows both switches on without asking the system for permission. Launch with `--lio-reminders-sample`.
extension LioRemindersView {
    static func sample(language: LioLanguage, now: Date = .now) -> LioRemindersView {
        let today = LioTripDay(date: now, timeZone: LioAttractionBookingRule.calendar.timeZone)
        var profile = LioTravelProfile()
        profile.nationality = "DE"
        profile.arrival = today.adding(days: -2)
        profile.stayDays = 20
        profile.stops = [
            .init(day: today.adding(days: 1), time: "09:30", nameZH: "故宫博物院", nameEN: "Palace Museum"),
            .init(day: today.adding(days: 1), time: "14:00", nameZH: "景山公园", nameEN: "Jingshan Park"),
            .init(day: today.adding(days: 2), time: "08:00", nameZH: "八达岭长城", nameEN: "Badaling Great Wall"),
        ]
        let defaults = UserDefaults(suiteName: "g2c.reminders.sample") ?? .standard
        var settings = LioReminderSettings()
        settings.set(.leave, .inAppAndNotify)
        settings.set(.visaStay, .inAppAndNotify)
        LioReminderSettingsStore(defaults: defaults, scope: LioAttractionReminderScope(account: nil)).save(settings)
        return LioRemindersView(language: language, profile: { profile }, center: SampleCenter(), defaults: defaults)
    }

    private struct SampleCenter: LioAttractionReminderCenter {
        func requestAuthorization() async -> Bool { true }
        func add(_ request: LioAttractionReminder.Request) async throws {}
        func pendingIDs() async -> Set<String> { [] }
        func remove(_ id: String) async {}
    }
}
#endif
#endif
