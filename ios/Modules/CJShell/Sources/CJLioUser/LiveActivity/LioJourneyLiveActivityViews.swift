#if os(iOS)
import SwiftUI
import UIKit
#if canImport(WidgetKit) && canImport(ActivityKit)
import ActivityKit
import WidgetKit
#endif

// MARK: - Shared Styling Helpers (WCAG AA + Reduce Motion + Dynamic Type)

private extension LioLiveActivityColorPalette {
    static func adaptiveColor(light: UInt32, dark: UInt32) -> Color {
        Color(
            uiColor: UIColor { traits in
                let hex = traits.userInterfaceStyle == .dark ? dark : light
                return UIColor(
                    red: CGFloat((hex >> 16) & 0xFF) / 255,
                    green: CGFloat((hex >> 8) & 0xFF) / 255,
                    blue: CGFloat(hex & 0xFF) / 255,
                    alpha: 1
                )
            }
        )
    }
}

private extension LioJourneyLiveActivityKind {
    var symbolName: String {
        switch self {
        case .nextStop: "mappin.and.ellipse"
        case .transitCountdown: "tram.fill"
        case .visaStayCountdown: "calendar.badge.clock"
        }
    }

    func accentHex(for colorScheme: ColorScheme, isOverdue: Bool) -> UInt32 {
        if isOverdue {
            return colorScheme == .dark ? LioLiveActivityColorPalette.darkVermilion : LioLiveActivityColorPalette.lightVermilion
        }
        return switch self {
        case .nextStop:
            colorScheme == .dark ? LioLiveActivityColorPalette.darkVermilion : LioLiveActivityColorPalette.lightVermilion
        case .transitCountdown:
            colorScheme == .dark ? LioLiveActivityColorPalette.darkPorcelain : LioLiveActivityColorPalette.lightPorcelain
        case .visaStayCountdown:
            colorScheme == .dark ? LioLiveActivityColorPalette.darkJade : LioLiveActivityColorPalette.lightJade
        }
    }

    func paletteTint(for colorScheme: ColorScheme, isOverdue: Bool) -> Color {
        LioLiveActivityColorPalette.color(accentHex(for: colorScheme, isOverdue: isOverdue))
    }
}

private extension LioJourneyLiveActivityContentState {
    var resolvedSymbolName: String {
        if kind == .transitCountdown,
           let code = transitCode,
           code.count >= 2,
           code.prefix(2).allSatisfy(\.isLetter) {
            return "airplane"
        }
        return kind.symbolName
    }

    var primaryMetricText: String {
        if kind == .visaStayCountdown || isStayOverdue {
            return LioLiveActivityCopy.staySummary(for: self)
        }
        return countdownLabel
    }

    func statusBadgeText() -> String {
        if isStayOverdue {
            return LioLiveActivityCopy.overdueBadge(language)
        }
        if kind == .visaStayCountdown && remainingStayDays <= 1 {
            return LioLiveActivityCopy.stayLastDayToday(language)
        }
        return LioLiveActivityCopy.onTrackBadge(language)
    }

    func statusAccentColor(for colorScheme: ColorScheme) -> Color {
        if isStayOverdue || (kind == .visaStayCountdown && remainingStayDays <= 1) {
            return LioLiveActivityColorPalette.color(
                colorScheme == .dark ? LioLiveActivityColorPalette.darkVermilion : LioLiveActivityColorPalette.lightVermilion
            )
        }
        if kind == .visaStayCountdown && remainingStayDays <= 3 {
            return LioLiveActivityColorPalette.color(
                colorScheme == .dark ? LioLiveActivityColorPalette.darkAmber : LioLiveActivityColorPalette.lightAmber
            )
        }
        return kind.paletteTint(for: colorScheme, isOverdue: false)
    }

    func badgeForegroundColor(for colorScheme: ColorScheme) -> Color {
        LioLiveActivityColorPalette.color(
            colorScheme == .dark ? LioLiveActivityColorPalette.onDarkAccent : LioLiveActivityColorPalette.onLightAccent
        )
    }
}

// MARK: - Compact Oriental Seal Mark

private struct LioLiveActivitySealMark: View {
    let colorScheme: ColorScheme
    let size: CGFloat

    var body: some View {
        let sealColor = LioLiveActivityColorPalette.color(
            colorScheme == .dark ? LioLiveActivityColorPalette.darkVermilion : LioLiveActivityColorPalette.lightVermilion
        )
        let glyphColor = LioLiveActivityColorPalette.color(
            colorScheme == .dark ? LioLiveActivityColorPalette.onDarkAccent : LioLiveActivityColorPalette.onLightAccent
        )
        ZStack {
            RoundedRectangle(cornerRadius: max(4, size * 0.24), style: .continuous)
                .fill(sealColor)
            Text(verbatim: "行")
                .font(.system(size: size * 0.58, weight: .bold, design: .serif))
                .foregroundStyle(glyphColor)
                .minimumScaleFactor(0.7)
        }
        .frame(width: size, height: size)
        .accessibilityHidden(true)
    }
}

// MARK: - Slim Progress Track (Reduce Motion Aware)

private struct LioLiveActivityProgressBar: View {
    let progress: Double
    let tint: Color
    let track: Color
    let haloColor: Color
    let symbolName: String

    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        let clamped = LioJourneyLiveActivitySnapshot.clampProgress(progress)
        GeometryReader { proxy in
            let width = max(proxy.size.width, 1)
            let markerX = min(max(width * clamped, 6), max(width - 6, 6))
            ZStack(alignment: .leading) {
                Capsule()
                    .fill(track)
                    .frame(height: 5)
                Capsule()
                    .fill(tint)
                    .frame(width: max(width * clamped, 6), height: 5)
                Image(systemName: symbolName)
                    .font(.system(size: 10, weight: .semibold))
                    .foregroundStyle(tint)
                    .padding(3)
                    .background(Circle().fill(haloColor))
                    .offset(x: markerX - 8)
            }
            .frame(maxHeight: .infinity, alignment: .center)
            .animation(reduceMotion ? nil : .easeOut(duration: 0.28), value: clamped)
        }
        .frame(height: 16)
        .accessibilityHidden(true)
    }
}

// MARK: - Lock Screen & In-App Preview Banner

/// Lock Screen Live Activity banner card (also reusable inside Settings/Trips previews).
/// Follows Oriental vermilion/porcelain/jade tokens, WCAG AA contrast >= 4.5:1,
/// `.monospacedDigit()` readouts, Dynamic Type graceful truncation, and Reduce Motion safety.
public struct LioJourneyLockScreenBannerView: View {
    public let state: LioJourneyLiveActivityContentState

    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    public init(state: LioJourneyLiveActivityContentState) {
        self.state = state
    }

    public var body: some View {
        let isDark = colorScheme == .dark
        let surface = LioLiveActivityColorPalette.color(
            isDark ? LioLiveActivityColorPalette.darkCardSurface : LioLiveActivityColorPalette.lightCardSurface
        )
        let ink = LioLiveActivityColorPalette.color(
            isDark ? LioLiveActivityColorPalette.darkInk : LioLiveActivityColorPalette.lightInk
        )
        let inkSecondary = LioLiveActivityColorPalette.color(
            isDark ? LioLiveActivityColorPalette.darkInkSecondary : LioLiveActivityColorPalette.lightInkSecondary
        )
        let track = LioLiveActivityColorPalette.color(
            isDark ? LioLiveActivityColorPalette.darkTrack : LioLiveActivityColorPalette.lightTrack
        )
        let accent = state.statusAccentColor(for: colorScheme)
        let badgeFG = state.badgeForegroundColor(for: colorScheme)

        VStack(alignment: .leading, spacing: LioLiveActivityLayout.Spacing.xs) {
            HStack(spacing: LioLiveActivityLayout.Spacing.xs) {
                LioLiveActivitySealMark(colorScheme: colorScheme, size: 22)
                Text(LioLiveActivityCopy.kindLabel(state.kind, language: state.language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(inkSecondary)
                    .lineLimit(1)
                    .minimumScaleFactor(0.8)

                if let code = state.transitCode, !code.isEmpty {
                    Text(verbatim: code)
                        .font(.caption.weight(.bold))
                        .monospacedDigit()
                        .foregroundStyle(accent)
                        .lineLimit(1)
                }

                Spacer(minLength: LioLiveActivityLayout.Spacing.xs)

                Text(state.statusBadgeText())
                    .font(.caption2.weight(.semibold))
                    .foregroundStyle(badgeFG)
                    .padding(.horizontal, 8)
                    .padding(.vertical, 3)
                    .background(Capsule().fill(accent))
                    .lineLimit(1)
                    .minimumScaleFactor(0.75)
            }

            HStack(alignment: .firstTextBaseline, spacing: LioLiveActivityLayout.Spacing.sm) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(state.primaryTitle)
                        .font(.system(.title3, design: .serif).weight(.semibold))
                        .foregroundStyle(ink)
                        .lineLimit(1)
                        .minimumScaleFactor(0.78)
                        .truncationMode(.tail)

                    if let subtitle = state.secondarySubtitle, !subtitle.isEmpty {
                        Text(subtitle)
                            .font(.subheadline)
                            .foregroundStyle(inkSecondary)
                            .lineLimit(1)
                            .minimumScaleFactor(0.8)
                            .truncationMode(.tail)
                    }
                }

                Spacer(minLength: LioLiveActivityLayout.Spacing.xs)

                metricReadout(color: accent)
            }

            LioLiveActivityProgressBar(
                progress: state.progress,
                tint: accent,
                track: track,
                haloColor: surface,
                symbolName: state.resolvedSymbolName
            )

            HStack(spacing: LioLiveActivityLayout.Spacing.sm) {
                if state.kind != .visaStayCountdown && (state.remainingStayDays > 0 || state.isStayOverdue) {
                    Label {
                        Text(LioLiveActivityCopy.staySummary(for: state))
                            .monospacedDigit()
                            .lineLimit(1)
                            .minimumScaleFactor(0.8)
                    } icon: {
                        Image(systemName: state.isStayOverdue ? "exclamationmark.triangle.fill" : "calendar")
                    }
                    .font(.caption2.weight(.medium))
                    .foregroundStyle(state.isStayOverdue ? accent : inkSecondary)
                }

                Spacer(minLength: LioLiveActivityLayout.Spacing.xxs)

                Link(destination: state.deepLinkURL) {
                    HStack(spacing: 4) {
                        Text(state.kind == .nextStop
                             ? LioLiveActivityCopy.driverCardAction(state.language)
                             : LioLiveActivityCopy.openJourneyAction(state.language))
                            .lineLimit(1)
                            .minimumScaleFactor(0.8)
                        Image(systemName: "arrow.up.right")
                            .font(.system(size: 10, weight: .bold))
                    }
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(accent)
                }
                .accessibilityIdentifier("lio.live-activity.action-link")
            }
        }
        .padding(.horizontal, LioLiveActivityLayout.Spacing.md)
        .padding(.vertical, LioLiveActivityLayout.Spacing.sm)
        .background(surface, in: RoundedRectangle(cornerRadius: LioLiveActivityLayout.cardCornerRadius, style: .continuous))
        .accessibilityElement(children: .contain)
        .accessibilityLabel(LioLiveActivityCopy.accessibilitySummary(for: state))
        .accessibilityHint(
            state.kind == .nextStop
                ? LioLiveActivityCopy.driverCardAction(state.language)
                : LioLiveActivityCopy.openJourneyAction(state.language)
        )
    }

    @ViewBuilder
    private func metricReadout(color: Color) -> some View {
        let metric = state.primaryMetricText
        if !metric.isEmpty {
            Text(verbatim: metric)
                .font(.headline.weight(.bold))
                .monospacedDigit()
                .contentTransition(reduceMotion ? .identity : .numericText())
                .foregroundStyle(color)
                .lineLimit(1)
                .minimumScaleFactor(0.75)
        }
    }
}

// MARK: - Dynamic Island Region Views (Reusable for Previews & WidgetKit)

public struct LioDynamicIslandCompactLeadingView: View {
    public let state: LioJourneyLiveActivityContentState

    public init(state: LioJourneyLiveActivityContentState) {
        self.state = state
    }

    public var body: some View {
        let accent = state.statusAccentColor(for: .dark)
        Image(systemName: state.resolvedSymbolName)
            .font(.caption.weight(.semibold))
            .foregroundStyle(accent)
            .accessibilityLabel(LioLiveActivityCopy.kindLabel(state.kind, language: state.language))
    }
}

public struct LioDynamicIslandCompactTrailingView: View {
    public let state: LioJourneyLiveActivityContentState
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    public init(state: LioJourneyLiveActivityContentState) {
        self.state = state
    }

    public var body: some View {
        let accent = state.statusAccentColor(for: .dark)
        let text: String = {
            if state.isStayOverdue {
                return "!\(state.overdueDays)d"
            }
            if state.kind == .visaStayCountdown {
                return "\(state.remainingStayDays)d"
            }
            return state.countdownLabel.isEmpty ? (state.transitCode ?? "") : state.countdownLabel
        }()
        let accessibilityText: String = {
            if state.isStayOverdue {
                return LioLiveActivityCopy.stayOverdue(state.overdueDays, language: state.language)
            }
            if state.kind == .visaStayCountdown {
                return LioLiveActivityCopy.stayDaysRemaining(state.remainingStayDays, language: state.language)
            }
            return state.countdownLabel.isEmpty
                ? (state.transitCode ?? LioLiveActivityCopy.kindLabel(state.kind, language: state.language))
                : state.countdownLabel
        }()
        Text(verbatim: text)
            .font(.caption.weight(.bold))
            .monospacedDigit()
            .contentTransition(reduceMotion ? .identity : .numericText())
            .foregroundStyle(accent)
            .lineLimit(1)
            .minimumScaleFactor(0.75)
            .accessibilityLabel(accessibilityText)
    }
}

public struct LioDynamicIslandMinimalView: View {
    public let state: LioJourneyLiveActivityContentState

    public init(state: LioJourneyLiveActivityContentState) {
        self.state = state
    }

    public var body: some View {
        let accent = state.statusAccentColor(for: .dark)
        if state.isStayOverdue {
            Image(systemName: "exclamationmark.triangle.fill")
                .font(.caption2.weight(.bold))
                .foregroundStyle(accent)
                .accessibilityLabel(LioLiveActivityCopy.minimalAccessibilityLabel(for: state))
        } else {
            Image(systemName: state.resolvedSymbolName)
                .font(.caption2.weight(.semibold))
                .foregroundStyle(accent)
                .accessibilityLabel(LioLiveActivityCopy.minimalAccessibilityLabel(for: state))
        }
    }
}

public struct LioDynamicIslandExpandedContentView: View {
    public let state: LioJourneyLiveActivityContentState
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    public init(state: LioJourneyLiveActivityContentState) {
        self.state = state
    }

    public var body: some View {
        let ink = LioLiveActivityColorPalette.color(LioLiveActivityColorPalette.darkInk)
        let inkSecondary = LioLiveActivityColorPalette.color(LioLiveActivityColorPalette.darkInkSecondary)
        let track = LioLiveActivityColorPalette.color(LioLiveActivityColorPalette.darkTrack)
        let accent = state.statusAccentColor(for: .dark)

        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .firstTextBaseline, spacing: LioLiveActivityLayout.Spacing.xs) {
                Text(state.primaryTitle)
                    .font(.system(.headline, design: .serif).weight(.semibold))
                    .foregroundStyle(ink)
                    .lineLimit(1)
                    .minimumScaleFactor(0.78)
                Spacer(minLength: 4)
                if !state.primaryMetricText.isEmpty {
                    Text(verbatim: state.primaryMetricText)
                        .font(.subheadline.weight(.bold))
                        .monospacedDigit()
                        .contentTransition(reduceMotion ? .identity : .numericText())
                        .foregroundStyle(accent)
                        .lineLimit(1)
                        .minimumScaleFactor(0.75)
                }
            }

            if let subtitle = state.secondarySubtitle, !subtitle.isEmpty {
                Text(subtitle)
                    .font(.caption)
                    .foregroundStyle(inkSecondary)
                    .lineLimit(1)
                    .minimumScaleFactor(0.8)
            }

            LioLiveActivityProgressBar(
                progress: state.progress,
                tint: accent,
                track: track,
                haloColor: LioLiveActivityColorPalette.color(LioLiveActivityColorPalette.dynamicIslandBlack),
                symbolName: state.resolvedSymbolName
            )

            HStack {
                Text(state.statusBadgeText())
                    .font(.caption2.weight(.semibold))
                    .foregroundStyle(state.isStayOverdue ? accent : inkSecondary)
                    .lineLimit(1)
                Spacer(minLength: 8)
                Text(state.kind == .nextStop
                     ? LioLiveActivityCopy.driverCardAction(state.language)
                     : LioLiveActivityCopy.openJourneyAction(state.language))
                    .font(.caption2.weight(.semibold))
                    .foregroundStyle(accent)
                    .lineLimit(1)
            }
        }
        .accessibilityElement(children: .combine)
        .accessibilityLabel(LioLiveActivityCopy.accessibilitySummary(for: state))
    }
}

// MARK: - WidgetKit ActivityConfiguration (Ready for `space.go2china.app.widgets`)

#if canImport(WidgetKit) && canImport(ActivityKit)
@available(iOS 17.0, *)
public struct LioJourneyLiveActivityWidget: Widget {
    public init() {}

    public var body: some WidgetConfiguration {
        ActivityConfiguration(for: LioJourneyActivityAttributes.self) { context in
            LioJourneyLockScreenBannerView(state: context.state)
                .activityBackgroundTint(
                    LioLiveActivityColorPalette.adaptiveColor(
                        light: LioLiveActivityColorPalette.lightCardSurface,
                        dark: LioLiveActivityColorPalette.darkCardSurface
                    )
                )
                .activitySystemActionForegroundColor(
                    LioLiveActivityColorPalette.adaptiveColor(
                        light: LioLiveActivityColorPalette.lightInk,
                        dark: LioLiveActivityColorPalette.darkInk
                    )
                )
                .widgetURL(context.state.deepLinkURL)
        } dynamicIsland: { context in
            DynamicIsland {
                DynamicIslandExpandedRegion(.leading) {
                    HStack(spacing: 6) {
                        LioLiveActivitySealMark(colorScheme: .dark, size: 20)
                        if let code = context.state.transitCode, !code.isEmpty {
                            Text(verbatim: code)
                                .font(.caption.weight(.bold))
                                .monospacedDigit()
                                .foregroundStyle(context.state.statusAccentColor(for: .dark))
                                .lineLimit(1)
                        } else {
                            Text(LioLiveActivityCopy.kindLabel(context.state.kind, language: context.state.language))
                                .font(.caption2.weight(.semibold))
                                .foregroundStyle(
                                    LioLiveActivityColorPalette.color(LioLiveActivityColorPalette.darkInkSecondary)
                                )
                                .lineLimit(1)
                        }
                    }
                }
                DynamicIslandExpandedRegion(.trailing) {
                    LioDynamicIslandCompactTrailingView(state: context.state)
                }
                DynamicIslandExpandedRegion(.bottom) {
                    LioDynamicIslandExpandedContentView(state: context.state)
                }
            } compactLeading: {
                LioDynamicIslandCompactLeadingView(state: context.state)
            } compactTrailing: {
                LioDynamicIslandCompactTrailingView(state: context.state)
            } minimal: {
                LioDynamicIslandMinimalView(state: context.state)
            }
            .widgetURL(context.state.deepLinkURL)
            .keylineTint(context.state.statusAccentColor(for: .dark))
        }
    }
}
#endif
#endif
