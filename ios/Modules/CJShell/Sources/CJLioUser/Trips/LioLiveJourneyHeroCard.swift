import Foundation
import SwiftUI

/// WCAG AA-verified color tokens for `LioLiveJourneyHeroCard` (Wave U3),
/// shared cleanly with unit tests without UIKit coupling.
enum LioLiveJourneyHeroPalette {
    static func ringTrackHex(for colorScheme: ColorScheme) -> UInt32 {
        colorScheme == .dark ? 0x3E3349 : 0xE5DCE8
    }

    static func ringTintHex(
        urgency: LioVisaStayCountdownState.Urgency?,
        colorScheme: ColorScheme
    ) -> UInt32 {
        switch urgency {
        case .overdue, .critical:
            return colorScheme == .dark ? 0xFF8A80 : 0xA8201A
        case .warning:
            return colorScheme == .dark ? 0xF4B266 : 0x9A3B12
        case .comfortable, .upcoming, nil:
            return colorScheme == .dark ? 0x68D3A8 : 0x1E6B52
        }
    }

    static func primaryFillHex(for colorScheme: ColorScheme) -> UInt32 {
        colorScheme == .dark ? 0xC9A5CC : 0x5D3F5A
    }

    static func primaryInkHex(for colorScheme: ColorScheme) -> UInt32 {
        colorScheme == .dark ? 0x1E1422 : 0xFFFFFF
    }

    static func secondaryFillHex(for colorScheme: ColorScheme) -> UInt32 {
        colorScheme == .dark ? 0x3A2E44 : 0xF3EAF3
    }

    static func secondaryInkHex(for colorScheme: ColorScheme) -> UInt32 {
        colorScheme == .dark ? 0xF5EDF7 : 0x463549
    }

    static func color(_ hex: UInt32, opacity: Double = 1) -> Color {
        LioElevatedCardPalette.color(hex: hex, opacity: opacity)
    }
}

/// Pure presentation model for Trips → Today's Live Journey Hero card (Wave U3).
/// Computes stay-ring progress, numeric rollover labels, and next-stop countdowns
/// strictly from real trip/countdown inputs without fabricating weather or transit telemetry.
struct LioLiveJourneyHeroModel: Equatable, Sendable {
    let cityName: String
    let dateLabel: String
    let phaseLabel: String
    let ringProgress: Double
    let ringCenterValue: String
    let ringCaption: String
    let stayUrgency: LioVisaStayCountdownState.Urgency?
    let staySummaryLine: String?
    let stayPolicyTag: String?
    let nextStopTitle: String?
    let nextStopCountdown: String?
    let nextStopTime: String?
    let hasStayTimer: Bool
    let hasDriverAction: Bool
    let hasNavigateAction: Bool

    static func make(
        cityName: String?,
        dateLabel: String,
        phase: LioTripPhase,
        stayCountdown: LioVisaStayCountdownState?,
        nextStopTitle: String?,
        nextStopTime: String?,
        nextStopMinutesAway: Int?,
        hasDriverAction: Bool,
        hasNavigateAction: Bool,
        language: LioLanguage
    ) -> LioLiveJourneyHeroModel {
        let resolvedCity = cityName?
            .trimmingCharacters(in: .whitespacesAndNewlines)
            .nilIfEmpty
            ?? LioTripLocaleCopy.pick(
                language,
                en: "Your China trip",
                zh: "中国之行",
                fr: "Votre voyage en Chine",
                ja: "中国旅行",
                ru: "Поездка в Китай",
                es: "Tu viaje a China",
                ko: "중국 여행",
                de: "Deine Chinareise"
            )

        let ringProgress: Double
        let ringCenterValue: String
        let ringCaption: String
        let staySummaryLine: String?
        let stayPolicyTag: String?

        if let stayCountdown {
            let maxDays = max(1, stayCountdown.policy.maxStayDays)
            switch stayCountdown.urgency {
            case .upcoming:
                ringProgress = 1.0
                ringCenterValue = "\(maxDays)"
                ringCaption = LioTripLocaleCopy.pick(
                    language,
                    en: "days limit",
                    zh: "最长可停",
                    fr: "jours max",
                    ja: "最大日数",
                    ru: "лимит дн.",
                    es: "días máx.",
                    ko: "최대 체류",
                    de: "Tage max."
                )
            case .overdue:
                ringProgress = 0.0
                ringCenterValue = "\(abs(stayCountdown.remainingDays))"
                ringCaption = LioTripLocaleCopy.pick(
                    language,
                    en: "days over",
                    zh: "已超期天",
                    fr: "j. dépassés",
                    ja: "超過日数",
                    ru: "просроч. дн.",
                    es: "días extra",
                    ko: "초과 일수",
                    de: "Tage über"
                )
            case .comfortable, .warning, .critical:
                let clampedRemaining = max(0, stayCountdown.remainingDays)
                ringProgress = min(max(Double(clampedRemaining) / Double(maxDays), 0), 1)
                ringCenterValue = "\(clampedRemaining)"
                ringCaption = LioTripLocaleCopy.pick(
                    language,
                    en: "days left",
                    zh: "剩余天数",
                    fr: "j. restants",
                    ja: "残り日数",
                    ru: "осталось дн.",
                    es: "días rest.",
                    ko: "남은 일수",
                    de: "Tage übrig"
                )
            }
            staySummaryLine = stayCountdown.headline(language)
            stayPolicyTag = switch stayCountdown.policy {
            case .transit240h:
                LioTripLocaleCopy.pick(
                    language,
                    en: "240h Transit",
                    zh: "240h 过境",
                    fr: "Transit 240h",
                    ja: "240時間トランジット",
                    ru: "Транзит 240 ч",
                    es: "Tránsito 240 h",
                    ko: "240시간 경유",
                    de: "240h Transit"
                )
            case .visaFree30:
                LioTripLocaleCopy.pick(
                    language,
                    en: "30d Visa-free",
                    zh: "30天免签",
                    fr: "30 j sans visa",
                    ja: "30日ビザ免除",
                    ru: "30 дн. без визы",
                    es: "30 d sin visa",
                    ko: "30일 무비자",
                    de: "30 T. visumfrei"
                )
            case .visaFree15:
                LioTripLocaleCopy.pick(
                    language,
                    en: "15d Visa-free",
                    zh: "15天免签",
                    fr: "15 j sans visa",
                    ja: "15日ビザ免除",
                    ru: "15 дн. без визы",
                    es: "15 d sin visa",
                    ko: "15일 무비자",
                    de: "15 T. visumfrei"
                )
            }
        } else {
            ringProgress = 0
            ringCenterValue = "—"
            ringCaption = LioTripLocaleCopy.pick(
                language,
                en: "Stay timer",
                zh: "停留计时",
                fr: "Séjour",
                ja: "滞在タイマー",
                ru: "Срок визы",
                es: "Estancia",
                ko: "체류 타이머",
                de: "Aufenthalt"
            )
            staySummaryLine = nil
            stayPolicyTag = nil
        }

        let countdownText = formatCountdown(minutesAway: nextStopMinutesAway, time: nextStopTime, language: language)
        let cleanedNextTitle = nextStopTitle?.trimmingCharacters(in: .whitespacesAndNewlines).nilIfEmpty

        return LioLiveJourneyHeroModel(
            cityName: resolvedCity,
            dateLabel: dateLabel,
            phaseLabel: LioTripHomeCopy.phase(phase, language),
            ringProgress: ringProgress,
            ringCenterValue: ringCenterValue,
            ringCaption: ringCaption,
            stayUrgency: stayCountdown?.urgency,
            staySummaryLine: staySummaryLine,
            stayPolicyTag: stayPolicyTag,
            nextStopTitle: cleanedNextTitle,
            nextStopCountdown: cleanedNextTitle == nil ? nil : countdownText,
            nextStopTime: cleanedNextTitle == nil ? nil : nextStopTime?.trimmingCharacters(in: .whitespacesAndNewlines).nilIfEmpty,
            hasStayTimer: stayCountdown != nil,
            hasDriverAction: hasDriverAction,
            hasNavigateAction: hasNavigateAction
        )
    }

    /// Parses `HH:mm` (24-hour) against `now` in `timeZone`.
    /// Returns `0` for stops starting within the past 15 minutes; `nil` if invalid or further in the past.
    static func minutesUntil(time: String?, now: Date, timeZone: TimeZone) -> Int? {
        guard let trimmed = time?.trimmingCharacters(in: .whitespacesAndNewlines),
              !trimmed.isEmpty else {
            return nil
        }
        let parts = trimmed.split(separator: ":", omittingEmptySubsequences: false)
        guard parts.count >= 2,
              let hour = Int(parts[0]),
              let minute = Int(parts[1]),
              (0..<24).contains(hour),
              (0..<60).contains(minute) else {
            return nil
        }
        let nowComponents = LioTripDay.gregorian(timeZone).dateComponents([.hour, .minute], from: now)
        guard let nowHour = nowComponents.hour, let nowMinute = nowComponents.minute else {
            return nil
        }
        let delta = (hour * 60 + minute) - (nowHour * 60 + nowMinute)
        if delta < -15 { return nil }
        return max(0, delta)
    }

    static func formatCountdown(minutesAway: Int?, time: String?, language: LioLanguage) -> String? {
        if let minutesAway {
            let clamped = max(0, minutesAway)
            if clamped == 0 {
                return LioTripLocaleCopy.pick(
                    language,
                    en: "Now",
                    zh: "就是现在",
                    fr: "Maintenant",
                    ja: "今すぐ",
                    ru: "Сейчас",
                    es: "Ahora",
                    ko: "지금 바로",
                    de: "Jetzt"
                )
            }
            if clamped < 60 {
                return LioTripLocaleCopy.pick(
                    language,
                    en: "In \(clamped) min",
                    zh: "\(clamped) 分钟后",
                    fr: "Dans \(clamped) min",
                    ja: "\(clamped)分後",
                    ru: "Через \(clamped) мин",
                    es: "En \(clamped) min",
                    ko: "\(clamped)분 후",
                    de: "In \(clamped) Min."
                )
            }
            let hours = clamped / 60
            let mins = clamped % 60
            if mins == 0 {
                return LioTripLocaleCopy.pick(
                    language,
                    en: "In \(hours)h",
                    zh: "\(hours) 小时后",
                    fr: "Dans \(hours) h",
                    ja: "\(hours)時間後",
                    ru: "Через \(hours) ч",
                    es: "En \(hours) h",
                    ko: "\(hours)시간 후",
                    de: "In \(hours) Std."
                )
            }
            return LioTripLocaleCopy.pick(
                language,
                en: "In \(hours)h \(mins)m",
                zh: "\(hours) 小时 \(mins) 分后",
                fr: "Dans \(hours) h \(mins)",
                ja: "\(hours)時間\(mins)分後",
                ru: "Через \(hours) ч \(mins) мин",
                es: "En \(hours) h \(mins) min",
                ko: "\(hours)시간 \(mins)분 후",
                de: "In \(hours) Std. \(mins) Min."
            )
        }
        if let time = time?.trimmingCharacters(in: .whitespacesAndNewlines), !time.isEmpty {
            return time
        }
        return nil
    }
}

private extension String {
    var nilIfEmpty: String? { isEmpty ? nil : self }
}

#if os(iOS)
/// Live Journey Hero card anchored at the top of Trips → Today (Wave U3).
/// Combines current city/date, visa-free / 240h stay countdown ring with `.lioNumericStyle`,
/// next-stop countdown, and one-tap Driver / Navigate actions on a Layer-1 `.lioElevatedCard`.
struct LioLiveJourneyHeroCard: View {
    let model: LioLiveJourneyHeroModel
    let language: LioLanguage
    var onShowDriver: (() -> Void)? = nil
    var onNavigate: (() -> Void)? = nil
    var onTapStayTimer: (() -> Void)? = nil

    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @ScaledMetric(relativeTo: .caption2) private var ringCaptionSize: CGFloat = 10

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            if typeSize.isAccessibilitySize {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                    cityHeader
                    if model.hasStayTimer { stayRingButton }
                }
            } else {
                HStack(alignment: .center, spacing: LioTheme.Spacing.md) {
                    cityHeader
                    Spacer(minLength: LioTheme.Spacing.xs)
                    if model.hasStayTimer { stayRingButton }
                }
            }

            if let staySummary = model.staySummaryLine {
                let stayLayout = typeSize.isAccessibilitySize
                    ? AnyLayout(VStackLayout(alignment: .leading, spacing: LioTheme.Spacing.xxs))
                    : AnyLayout(HStackLayout(spacing: LioTheme.Spacing.xs))
                stayLayout {
                    if let policyTag = model.stayPolicyTag {
                        Text(policyTag)
                            .font(.caption2.weight(.semibold))
                            .foregroundStyle(ringTintColor)
                            .fixedSize(horizontal: false, vertical: true)
                            .padding(.horizontal, 8)
                            .padding(.vertical, 3)
                            .background(
                                ringTintColor.opacity(colorScheme == .dark ? 0.18 : 0.10),
                                in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                            )
                    }
                    Text(staySummary)
                        .font(.caption.weight(.medium))
                        .foregroundStyle(ringTintColor)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .accessibilityElement(children: .combine)
                .accessibilityIdentifier("lio.trips.hero.stay-summary")
            }

            if let nextTitle = model.nextStopTitle {
                Divider().overlay(LioTheme.hairline)
                nextStopRow(title: nextTitle)
            }

            if onShowDriver != nil || onNavigate != nil {
                actionRow
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioElevatedCard(cornerRadius: LioTheme.Radius.hero)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.trips.hero")
    }

    private var cityHeader: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(model.phaseLabel)
                .font(.caption.weight(.semibold))
                .tracking(0.6)
                .foregroundStyle(LioGlassPalette.selected)
                .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
            Text(model.cityName)
                .font(LioTheme.display(.largeTitle).bold())
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
            Text(model.dateLabel)
                .font(.subheadline.weight(.medium))
                .foregroundStyle(LioTheme.inkSecondary)
                .lioNumericStyle(value: model.dateLabel)
                .fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    @ViewBuilder
    private var stayRingButton: some View {
        let ring = stayRing
        if let onTapStayTimer {
            Button(action: onTapStayTimer) { ring }
                .buttonStyle(LioPressableCardStyle(haptic: .lightTap))
                .accessibilityLabel(model.staySummaryLine ?? model.ringCaption)
                .accessibilityIdentifier("lio.trips.hero.stay-ring")
        } else {
            ring
                .accessibilityElement(children: .combine)
                .accessibilityIdentifier("lio.trips.hero.stay-ring")
        }
    }

    private var stayRing: some View {
        let ringSize: CGFloat = typeSize.isAccessibilitySize ? 104 : 74
        let track = LioLiveJourneyHeroPalette.color(LioLiveJourneyHeroPalette.ringTrackHex(for: colorScheme))
        let captionFontSize = min(ringCaptionSize, typeSize.isAccessibilitySize ? 14 : 12)
        return ZStack {
            Circle()
                .stroke(track, lineWidth: 6)
            Circle()
                .trim(from: 0, to: model.ringProgress)
                .stroke(ringTintColor, style: StrokeStyle(lineWidth: 6, lineCap: .round))
                .rotationEffect(.degrees(-90))
                .animation(
                    LioTheme.Motion.animation(.spring(response: 0.5, dampingFraction: 0.82), reduceMotion: reduceMotion),
                    value: model.ringProgress
                )
            VStack(spacing: 0) {
                Text(verbatim: model.ringCenterValue)
                    .font(.title3.weight(.bold))
                    .foregroundStyle(LioTheme.ink)
                    .lioNumericStyle(value: model.ringCenterValue, countsDown: true)
                    .minimumScaleFactor(0.7)
                    .lineLimit(1)
                Text(model.ringCaption)
                    .font(.system(size: captionFontSize, weight: .semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .lineLimit(1)
                    .minimumScaleFactor(0.7)
            }
            .padding(8)
        }
        .frame(width: ringSize, height: ringSize)
    }

    private func nextStopRow(title: String) -> some View {
        let rowLayout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: LioTheme.Spacing.xs))
            : AnyLayout(HStackLayout(alignment: .center, spacing: LioTheme.Spacing.sm))
        return rowLayout {
            HStack(alignment: .center, spacing: LioTheme.Spacing.sm) {
                Image(systemName: "mappin.and.ellipse")
                    .font(.subheadline.weight(.semibold))
                    .dynamicTypeSize(...DynamicTypeSize.xxLarge)
                    .foregroundStyle(LioGlassPalette.selected)
                    .frame(width: 28, height: 28)
                    .background(
                        LioLiveJourneyHeroPalette.color(LioLiveJourneyHeroPalette.secondaryFillHex(for: colorScheme)),
                        in: Circle()
                    )
                    .accessibilityHidden(true)

                VStack(alignment: .leading, spacing: 2) {
                    Text(LioTripLocaleCopy.pick(
                        language,
                        en: "Next stop",
                        zh: "下一站",
                        fr: "Prochaine étape",
                        ja: "次のスポット",
                        ru: "Следующая точка",
                        es: "Siguiente parada",
                        ko: "다음 장소",
                        de: "Nächster Stopp"
                    ))
                        .font(.caption.weight(.medium))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(title)
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }

            if let countdown = model.nextStopCountdown {
                Text(countdown)
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioLiveJourneyHeroPalette.color(LioLiveJourneyHeroPalette.secondaryInkHex(for: colorScheme)))
                    .lioNumericStyle(value: countdown, countsDown: true)
                    .fixedSize(horizontal: !typeSize.isAccessibilitySize, vertical: true)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 5)
                    .background(
                        LioLiveJourneyHeroPalette.color(LioLiveJourneyHeroPalette.secondaryFillHex(for: colorScheme)),
                        in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                    )
                    .accessibilityIdentifier("lio.trips.hero.countdown")
            }
        }
    }

    @ViewBuilder
    private var actionRow: some View {
        let layout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(spacing: LioTheme.Spacing.xs))
            : AnyLayout(HStackLayout(spacing: LioTheme.Spacing.xs))
        layout {
            if let onShowDriver {
                Button(action: onShowDriver) {
                    Label(LioTripLocaleCopy.pick(
                        language,
                        en: "Show driver",
                        zh: "给司机看",
                        fr: "Montrer au chauffeur",
                        ja: "運転手に見せる",
                        ru: "Показать водителю",
                        es: "Mostrar al conductor",
                        ko: "기사님께 보여주기",
                        de: "Dem Fahrer zeigen"
                    ), systemImage: "person.text.rectangle")
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioLiveJourneyHeroPalette.color(LioLiveJourneyHeroPalette.primaryInkHex(for: colorScheme)))
                        .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
                        .minimumScaleFactor(0.85)
                        .padding(.horizontal, LioTheme.Spacing.sm)
                        .frame(maxWidth: .infinity, minHeight: 46)
                        .background(
                            LioLiveJourneyHeroPalette.color(LioLiveJourneyHeroPalette.primaryFillHex(for: colorScheme)),
                            in: Capsule()
                        )
                        .contentShape(Capsule())
                }
                .buttonStyle(LioPressableCardStyle(haptic: .lightTap))
                .accessibilityIdentifier("lio.trips.hero.driver")
            }

            if let onNavigate {
                Button(action: onNavigate) {
                    Label(LioTripLocaleCopy.pick(
                        language,
                        en: "Navigate",
                        zh: "导航",
                        fr: "Itinéraire",
                        ja: "ナビ",
                        ru: "Маршрут",
                        es: "Navegar",
                        ko: "길찾기",
                        de: "Navigieren"
                    ), systemImage: "location.fill")
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioLiveJourneyHeroPalette.color(LioLiveJourneyHeroPalette.secondaryInkHex(for: colorScheme)))
                        .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
                        .minimumScaleFactor(0.85)
                        .padding(.horizontal, LioTheme.Spacing.sm)
                        .frame(maxWidth: .infinity, minHeight: 46)
                        .background(
                            LioLiveJourneyHeroPalette.color(LioLiveJourneyHeroPalette.secondaryFillHex(for: colorScheme)),
                            in: Capsule()
                        )
                        .contentShape(Capsule())
                }
                .buttonStyle(LioPressableCardStyle(haptic: .lightTap))
                .accessibilityIdentifier("lio.trips.hero.navigate")
            }
        }
    }

    private var ringTintColor: Color {
        LioLiveJourneyHeroPalette.color(
            LioLiveJourneyHeroPalette.ringTintHex(urgency: model.stayUrgency, colorScheme: colorScheme)
        )
    }
}
#endif
