import Foundation

struct LioNowStripCopy: Equatable {
    let leading: String
    let next: String?
    let note: String?

    init?(checklist: LioTripChecklist, city: String, now: Date, timeZone: TimeZone, language: LioLanguage) {
        guard checklist.hasTrip else { return nil }
        switch checklist.phase {
        case .ended:
            return nil
        case .beforeTrip(let days?):
            let countdown = LioTripLocaleCopy.daysToGo(days, language)
            leading = "\(city) · \(countdown)"
            note = nil
        case .beforeTrip(nil):
            leading = city
            note = nil
        case .arrivalDay:
            // Do not claim the traveller has landed based only on a planned date.
            leading = LioTripLocaleCopy.pick(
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
            note = LioTripLocaleCopy.pick(
                language,
                en: "Confirm once you arrive",
                zh: "请以实际抵达为准",
                fr: "À confirmer à votre arrivée",
                ja: "実際の到着に合わせてご確認ください",
                ru: "Подтвердите после прибытия",
                es: "Confirma al llegar",
                ko: "실제 도착 후 확인해 주세요",
                de: "Nach der Ankunft bestätigen"
            )
        case .inChina(let day):
            let time = LioTripLocaleCopy.shortTime(now, language: language, timeZone: timeZone)
            leading = LioTripLocaleCopy.pick(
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
            note = nil
        case .departureDay(let day):
            let time = LioTripLocaleCopy.shortTime(now, language: language, timeZone: timeZone)
            leading = LioTripLocaleCopy.pick(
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
            note = LioTripLocaleCopy.pick(
                language,
                en: "Planned schedule — check live status",
                zh: "计划时间，请核对实时动态",
                fr: "Horaire prévu — vérifiez le statut en direct",
                ja: "予定時刻です。最新状況をご確認ください",
                ru: "Плановое время — проверьте актуальный статус",
                es: "Horario previsto — revisa el estado en directo",
                ko: "예정 시각입니다. 실시간 현황을 확인하세요",
                de: "Geplanter Zeitplan — aktuellen Status prüfen"
            )
        }

        switch checklist.now {
        case .prepare(_, _, let task), .landingTasks(_, _, let task):
            next = task.map { task in
                let title = LioTripHomeCopy.title(task, language)
                return LioTripLocaleCopy.pick(
                    language,
                    en: "Next: \(title)",
                    zh: "下一步：\(title)",
                    fr: "Ensuite : \(title)",
                    ja: "次へ：\(title)",
                    ru: "Далее: \(title)",
                    es: "Siguiente: \(title)",
                    ko: "다음: \(title)",
                    de: "Als Nächstes: \(title)"
                )
            }
        case .landing:
            next = LioTripLocaleCopy.pick(
                language,
                en: "Next: Arrival checklist",
                zh: "下一步：落地清单",
                fr: "Ensuite : liste d’arrivée",
                ja: "次へ：到着チェックリスト",
                ru: "Далее: список прибытия",
                es: "Siguiente: lista de llegada",
                ko: "다음: 도착 체크리스트",
                de: "Als Nächstes: Ankunfts-Checkliste"
            )
        case .today(_, let stop, _):
            next = stop.map {
                let stopName = $0.name(language)
                return LioTripLocaleCopy.pick(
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
        case .backToHotel:
            next = LioTripLocaleCopy.pick(
                language,
                en: "Optional: hotel card",
                zh: "需要时出示酒店卡",
                fr: "En option : carte d’hôtel",
                ja: "必要時：ホテルカード",
                ru: "По желанию: карточка отеля",
                es: "Opcional: tarjeta del hotel",
                ko: "선택: 호텔 카드",
                de: "Optional: Hotelkarte"
            )
        case .ready, .ended, nil:
            next = nil
        }
    }
}

#if os(iOS)
import SwiftUI

struct LioNowStrip: View {
    let copy: LioNowStripCopy
    let action: () -> Void
    var onDismiss: (() -> Void)? = nil
    var dismissLabel: String = ""
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        HStack(spacing: 2) {
            Button(action: action) {
                VStack(alignment: .leading, spacing: 2) {
                    HStack(spacing: LioTheme.Spacing.xs) {
                        if typeSize.isAccessibilitySize {
                            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                                leading
                                next
                            }
                            .fixedSize(horizontal: false, vertical: true)
                            Spacer(minLength: 0)
                        } else {
                            leading.lineLimit(1).layoutPriority(1)
                            Spacer(minLength: 0)
                            next.lineLimit(1)
                        }
                        Image(systemName: "chevron.right")
                            .lioTypeface(.meta)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .accessibilityHidden(true)
                    }
                    if let note = copy.note {
                        Text(note)
                            .font(.caption2)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
                    }
                }
                .padding(.leading, LioTheme.Spacing.sm)
                .padding(.trailing, onDismiss == nil ? LioTheme.Spacing.sm : 2)
                .padding(.vertical, LioTheme.Spacing.xxs)
                .frame(minHeight: 44)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel([copy.leading, copy.next, copy.note].compactMap { $0 }.joined(separator: ", "))
            .accessibilityIdentifier("lio.chat-home.now")

            if let onDismiss {
                Button(action: onDismiss) {
                    Image(systemName: "xmark")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .frame(width: 44, height: 44)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(dismissLabel)
                .accessibilityIdentifier("lio.chat-home.now.dismiss")
            }
        }
        .background(LioTheme.surface, in: Capsule())
    }

    private var leading: some View {
        Text(copy.leading).lioTypeface(.cardTitle).foregroundStyle(LioTheme.ink)
    }

    @ViewBuilder private var next: some View {
        if let next = copy.next {
            Text(next).lioTypeface(.secondary).foregroundStyle(LioTheme.inkSecondary)
        }
    }
}
#endif
