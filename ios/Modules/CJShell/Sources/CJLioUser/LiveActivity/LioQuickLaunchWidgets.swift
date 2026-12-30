import Foundation
#if os(iOS) && canImport(WidgetKit)
import SwiftUI
import WidgetKit
#if canImport(AppIntents)
import AppIntents
#endif
#endif

// MARK: - Shared Widget Metadata & Cross-Platform Timeline Entry Model

/// Extension-safe widget identifiers and configuration constants.
public nonisolated enum LioQuickLaunchWidgetMetadata {
    public static let kind = "space.go2china.app.widget.quick-launch"
    public static let scanMenuControlKind = LioQuickActionKind.scanMenu.controlIdentifier
    public static let faceToFaceControlKind = LioQuickActionKind.faceToFace.controlIdentifier
    public static let hotelDriverCardControlKind = LioQuickActionKind.returnHotelDriverCard.controlIdentifier
}

/// Pure, cross-platform zero-PII model projected onto Lock Screen & Home Screen Widgets.
public nonisolated struct LioQuickLaunchWidgetSnapshot: Equatable, Hashable, Sendable {
    public let date: Date
    public let language: LioLanguage
    public let cityLabel: String
    public let headline: String
    public let subheadline: String?
    public let countdownLabel: String
    public let remainingStayDays: Int
    public let isStayOverdue: Bool
    public let overdueDays: Int
    public let deepLinkURL: URL

    public init(date: Date, state: LioSharedQuickJourneyState?) {
        self.date = date
        let lang = state?.language ?? .english
        self.language = lang
        let cleanCity = state.map {
            LioLiveActivityPrivacyGuard.stripPII($0.cityLabel, maxLength: 32)
        } ?? ""
        self.cityLabel = cleanCity.isEmpty ? LioLiveActivityCopy.brandName : cleanCity

        if let stop = state?.currentStop {
            self.headline = stop.primaryTitle(for: lang)
            self.subheadline = stop.resolvedSubtitle(for: lang)
            self.countdownLabel = stop.countdownLabel
            self.deepLinkURL = stop.deepLinkURL
        } else if let hotel = (lang == .chinese ? state?.hotelDisplayNameZH : state?.hotelDisplayNameEN)
                    ?? state?.hotelDisplayNameZH ?? state?.hotelDisplayNameEN,
                  !hotel.isEmpty {
            self.headline = hotel
            self.subheadline = LioQuickActionCopy.title(.returnHotelDriverCard, language: lang)
            self.countdownLabel = ""
            self.deepLinkURL = LioLiveActivityDeepLink.driverCard
        } else {
            self.headline = LioQuickActionCopy.readyInChina(lang)
            self.subheadline = LioQuickActionCopy.shortTitle(.scanMenu, language: lang)
                + " · " + LioQuickActionCopy.shortTitle(.faceToFace, language: lang)
            self.countdownLabel = ""
            self.deepLinkURL = LioLiveActivityDeepLink.driverCard
        }

        self.remainingStayDays = max(state?.remainingStayDays ?? 0, 0)
        self.isStayOverdue = state?.isStayOverdue ?? false
        self.overdueDays = max(state?.overdueDays ?? 0, 0)
    }

    public static func placeholder(date: Date = .now, language: LioLanguage = .english) -> Self {
        let sample = LioSharedQuickJourneyState(
            language: language,
            cityLabel: language == .chinese ? "北京" : "Beijing",
            stops: [
                LioSharedJourneyStop(
                    kind: .nextStop,
                    titleZH: "故宫博物院",
                    titleEN: "Forbidden City",
                    countdownLabel: "25m",
                    progress: 0.45
                )
            ],
            rawRemainingStayDays: 7
        )
        return LioQuickLaunchWidgetSnapshot(date: date, state: sample)
    }

    public var inlineSummary: String {
        if isStayOverdue {
            return "\(LioLiveActivityCopy.brandName) · !\(overdueDays)d"
        }
        if !countdownLabel.isEmpty {
            return "\(headline) · \(countdownLabel)"
        }
        if remainingStayDays > 0 {
            return "\(headline) · \(remainingStayDays)d"
        }
        return headline
    }
}

#if os(iOS) && canImport(WidgetKit)

// MARK: - Lock Screen & Home Screen Interactive Widget

@available(iOS 17.0, *)
public struct LioQuickLaunchEntry: TimelineEntry {
    public let date: Date
    public let snapshot: LioQuickLaunchWidgetSnapshot

    public init(date: Date, snapshot: LioQuickLaunchWidgetSnapshot) {
        self.date = date
        self.snapshot = snapshot
    }
}

@available(iOS 17.0, *)
public struct LioQuickLaunchTimelineProvider: TimelineProvider {
    private let store: LioLiveActivityInteractiveStore

    public init(store: LioLiveActivityInteractiveStore = .shared) {
        self.store = store
    }

    public func placeholder(in context: Context) -> LioQuickLaunchEntry {
        LioQuickLaunchEntry(date: .now, snapshot: .placeholder())
    }

    public func getSnapshot(in context: Context, completion: @escaping (LioQuickLaunchEntry) -> Void) {
        let now = Date.now
        let state = store.loadJourneyState()
        let snapshot = context.isPreview && state == nil
            ? LioQuickLaunchWidgetSnapshot.placeholder(date: now)
            : LioQuickLaunchWidgetSnapshot(date: now, state: state)
        completion(LioQuickLaunchEntry(date: now, snapshot: snapshot))
    }

    public func getTimeline(in context: Context, completion: @escaping (Timeline<LioQuickLaunchEntry>) -> Void) {
        let now = Date.now
        let snapshot = LioQuickLaunchWidgetSnapshot(date: now, state: store.loadJourneyState())
        let entry = LioQuickLaunchEntry(date: now, snapshot: snapshot)
        let nextRefresh = Calendar.current.date(byAdding: .minute, value: 30, to: now)
            ?? now.addingTimeInterval(1800)
        completion(Timeline(entries: [entry], policy: .after(nextRefresh)))
    }
}

@available(iOS 17.0, *)
private struct LioQuickLaunchWidgetView: View {
    let entry: LioQuickLaunchEntry

    @Environment(\.widgetFamily) private var family
    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency

    var body: some View {
        switch family {
        case .accessoryCircular:
            circularAccessory
        case .accessoryRectangular:
            rectangularAccessory
        case .accessoryInline:
            inlineAccessory
        case .systemSmall:
            smallHomeWidget
        default:
            mediumHomeWidget
        }
    }

    private var circularAccessory: some View {
        let snap = entry.snapshot
        return ZStack {
            AccessoryWidgetBackground()
            VStack(spacing: 1) {
                Image(systemName: snap.isStayOverdue ? "exclamationmark.triangle.fill" : "seal.fill")
                    .font(.caption2.weight(.bold))
                if snap.isStayOverdue {
                    Text(verbatim: "!\(snap.overdueDays)d")
                        .font(.caption.weight(.bold))
                        .monospacedDigit()
                } else if snap.remainingStayDays > 0 {
                    Text(verbatim: "\(snap.remainingStayDays)d")
                        .font(.caption.weight(.bold))
                        .monospacedDigit()
                } else {
                    Text(verbatim: "行")
                        .font(.caption.weight(.bold))
                }
            }
        }
        .widgetURL(snap.deepLinkURL)
        .accessibilityLabel(snap.inlineSummary)
    }

    private var rectangularAccessory: some View {
        let snap = entry.snapshot
        return VStack(alignment: .leading, spacing: 2) {
            HStack(spacing: 4) {
                Text(verbatim: snap.cityLabel)
                    .font(.caption2.weight(.semibold))
                    .lineLimit(1)
                    .minimumScaleFactor(0.75)
                    .allowsTightening(true)
                Spacer(minLength: 4)
                if !snap.countdownLabel.isEmpty {
                    Text(verbatim: snap.countdownLabel)
                        .font(.caption2.weight(.bold))
                        .monospacedDigit()
                        .lineLimit(1)
                        .minimumScaleFactor(0.75)
                        .allowsTightening(true)
                } else if snap.remainingStayDays > 0 {
                    Text(verbatim: "\(snap.remainingStayDays)d")
                        .font(.caption2.weight(.bold))
                        .monospacedDigit()
                }
            }
            Text(snap.headline)
                .font(.headline.weight(.semibold))
                .lineLimit(1)
                .minimumScaleFactor(0.8)
            if let sub = snap.subheadline, !sub.isEmpty {
                Text(sub)
                    .font(.caption2)
                    .lineLimit(1)
                    .minimumScaleFactor(0.8)
            }
        }
        .widgetURL(snap.deepLinkURL)
        .accessibilityElement(children: .combine)
        .accessibilityLabel(snap.inlineSummary)
    }

    private var inlineAccessory: some View {
        Label {
            Text(verbatim: entry.snapshot.inlineSummary)
                .monospacedDigit()
        } icon: {
            Image(systemName: "car.fill")
        }
        .widgetURL(entry.snapshot.deepLinkURL)
    }

    private var smallHomeWidget: some View {
        let snap = entry.snapshot
        let isDark = colorScheme == .dark
        let ink = LioLiveActivityColorPalette.color(
            isDark ? LioLiveActivityColorPalette.darkInk : LioLiveActivityColorPalette.lightInk
        )
        let inkSecondary = LioLiveActivityColorPalette.color(
            isDark ? LioLiveActivityColorPalette.darkInkSecondary : LioLiveActivityColorPalette.lightInkSecondary
        )
        let accent = LioLiveActivityColorPalette.color(
            isDark ? LioLiveActivityColorPalette.darkVermilion : LioLiveActivityColorPalette.lightVermilion
        )
        let badgeFG = LioLiveActivityColorPalette.color(
            isDark ? LioLiveActivityColorPalette.onDarkAccent : LioLiveActivityColorPalette.onLightAccent
        )

        return VStack(alignment: .leading, spacing: LioLiveActivityLayout.Spacing.xs) {
            HStack(spacing: 6) {
                Text(verbatim: "行")
                    .font(.system(.caption, design: .serif).weight(.bold))
                    .foregroundStyle(badgeFG)
                    .frame(width: 22, height: 22)
                    .background(RoundedRectangle(cornerRadius: LioLiveActivityLayout.mediumSealCornerRadius, style: .continuous).fill(accent))
                Text(verbatim: snap.cityLabel)
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(inkSecondary)
                    .lineLimit(1)
                    .minimumScaleFactor(0.75)
                    .allowsTightening(true)
                Spacer(minLength: 2)
            }

            Text(snap.headline)
                .font(.system(.headline, design: .serif).weight(.semibold))
                .foregroundStyle(ink)
                .lineLimit(2)
                .minimumScaleFactor(0.8)

            Spacer(minLength: 4)

            #if canImport(AppIntents)
            Button(intent: LioReturnHotelDriverCardIntent()) {
                Label(
                    LioQuickActionCopy.shortTitle(.returnHotelDriverCard, language: snap.language),
                    systemImage: LioQuickActionKind.returnHotelDriverCard.systemImageName
                )
                .font(.caption.weight(.semibold))
                .foregroundStyle(badgeFG)
                .frame(maxWidth: .infinity)
                .padding(.vertical, 6)
                .background(Capsule().fill(accent))
            }
            .buttonStyle(.plain)
            #endif
        }
        .contentTransition(reduceMotion ? .identity : .numericText())
        .widgetURL(snap.deepLinkURL)
        .containerBackground(for: .widget) {
            widgetBackground(isDark: isDark)
        }
    }

    private var mediumHomeWidget: some View {
        let snap = entry.snapshot
        let isDark = colorScheme == .dark
        let ink = LioLiveActivityColorPalette.color(
            isDark ? LioLiveActivityColorPalette.darkInk : LioLiveActivityColorPalette.lightInk
        )
        let inkSecondary = LioLiveActivityColorPalette.color(
            isDark ? LioLiveActivityColorPalette.darkInkSecondary : LioLiveActivityColorPalette.lightInkSecondary
        )
        let accent = LioLiveActivityColorPalette.color(
            isDark ? LioLiveActivityColorPalette.darkVermilion : LioLiveActivityColorPalette.lightVermilion
        )
        let track = LioLiveActivityColorPalette.color(
            isDark ? LioLiveActivityColorPalette.darkTrack : LioLiveActivityColorPalette.lightTrack
        )
        let badgeFG = LioLiveActivityColorPalette.color(
            isDark ? LioLiveActivityColorPalette.onDarkAccent : LioLiveActivityColorPalette.onLightAccent
        )

        return HStack(spacing: LioLiveActivityLayout.Spacing.sm) {
            VStack(alignment: .leading, spacing: LioLiveActivityLayout.Spacing.xxs) {
                HStack(spacing: 6) {
                    Text(verbatim: "行")
                        .font(.system(.caption, design: .serif).weight(.bold))
                        .foregroundStyle(badgeFG)
                        .frame(width: 22, height: 22)
                        .background(RoundedRectangle(cornerRadius: LioLiveActivityLayout.mediumSealCornerRadius, style: .continuous).fill(accent))
                    Text(verbatim: snap.cityLabel)
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(inkSecondary)
                        .lineLimit(1)
                        .minimumScaleFactor(0.75)
                        .allowsTightening(true)
                }

                Text(snap.headline)
                    .font(.system(.headline, design: .serif).weight(.semibold))
                    .foregroundStyle(ink)
                    .lineLimit(2)
                    .minimumScaleFactor(0.8)

                if let sub = snap.subheadline, !sub.isEmpty {
                    Text(sub)
                        .font(.caption)
                        .foregroundStyle(inkSecondary)
                        .lineLimit(1)
                        .minimumScaleFactor(0.8)
                }

                Spacer(minLength: 2)

                if snap.isStayOverdue {
                    Text(LioLiveActivityCopy.stayOverdue(snap.overdueDays, language: snap.language))
                        .font(.caption2.weight(.bold))
                        .monospacedDigit()
                        .foregroundStyle(accent)
                        .lineLimit(1)
                        .minimumScaleFactor(0.75)
                        .allowsTightening(true)
                } else if snap.remainingStayDays > 0 {
                    Text(LioLiveActivityCopy.stayDaysRemaining(snap.remainingStayDays, language: snap.language))
                        .font(.caption2.weight(.semibold))
                        .monospacedDigit()
                        .foregroundStyle(inkSecondary)
                        .lineLimit(1)
                        .minimumScaleFactor(0.75)
                        .allowsTightening(true)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)

            #if canImport(AppIntents)
            VStack(spacing: 6) {
                quickActionPill(
                    action: .scanMenu,
                    intent: LioScanMenuIntent(),
                    language: snap.language,
                    foreground: badgeFG,
                    background: accent
                )
                quickActionPill(
                    action: .faceToFace,
                    intent: LioFaceToFaceIntent(),
                    language: snap.language,
                    foreground: ink,
                    background: track
                )
                quickActionPill(
                    action: .returnHotelDriverCard,
                    intent: LioReturnHotelDriverCardIntent(),
                    language: snap.language,
                    foreground: ink,
                    background: track
                )
            }
            .frame(width: 118)
            #endif
        }
        .contentTransition(reduceMotion ? .identity : .numericText())
        .widgetURL(snap.deepLinkURL)
        .containerBackground(for: .widget) {
            widgetBackground(isDark: isDark)
        }
    }

    #if canImport(AppIntents)
    private func quickActionPill<IntentType: AppIntent>(
        action: LioQuickActionKind,
        intent: IntentType,
        language: LioLanguage,
        foreground: Color,
        background: Color
    ) -> some View {
        Button(intent: intent) {
            HStack(spacing: 5) {
                Image(systemName: action.systemImageName)
                    .font(.caption2.weight(.semibold))
                Text(LioQuickActionCopy.shortTitle(action, language: language))
                    .font(.caption2.weight(.semibold))
                    .lineLimit(1)
                    .minimumScaleFactor(0.75)
                Spacer(minLength: 0)
            }
            .foregroundStyle(foreground)
            .padding(.horizontal, 9)
            .padding(.vertical, 6)
            .background(Capsule().fill(background))
        }
        .buttonStyle(.plain)
        .accessibilityLabel(LioQuickActionCopy.title(action, language: language))
    }
    #endif

    private func widgetBackground(isDark: Bool) -> Color {
        let hex = isDark
            ? LioLiveActivityColorPalette.darkCardSurface
            : (reduceTransparency ? LioLiveActivityColorPalette.lightElevatedSurface : LioLiveActivityColorPalette.lightCardSurface)
        return LioLiveActivityColorPalette.color(hex)
    }
}

@available(iOS 17.0, *)
public struct LioQuickLaunchWidget: Widget {
    public init() {}

    public var body: some WidgetConfiguration {
        let lang = LioQuickActionCopy.currentSystemLanguage()
        return StaticConfiguration(
            kind: LioQuickLaunchWidgetMetadata.kind,
            provider: LioQuickLaunchTimelineProvider()
        ) { entry in
            LioQuickLaunchWidgetView(entry: entry)
        }
        .configurationDisplayName(LioQuickActionCopy.widgetDisplayName(lang))
        .description(LioQuickActionCopy.widgetDescription(lang))
        .supportedFamilies([
            .accessoryCircular,
            .accessoryRectangular,
            .accessoryInline,
            .systemSmall,
            .systemMedium
        ])
    }
}

// MARK: - iOS 18+ ControlWidgets (Control Center, Lock Screen Slots & Action Button)

#if canImport(AppIntents)
/// Control Center / Lock Screen / Action Button shortcut for Chinese menu photo translation.
@available(iOS 18.0, *)
public struct LioScanMenuControlWidget: ControlWidget {
    public init() {}

    public var body: some ControlWidgetConfiguration {
        let lang = LioQuickActionCopy.currentSystemLanguage()
        return StaticControlConfiguration(kind: LioQuickLaunchWidgetMetadata.scanMenuControlKind) {
            ControlWidgetButton(action: LioScanMenuIntent()) {
                Label(
                    LioQuickActionCopy.shortTitle(.scanMenu, language: lang),
                    systemImage: LioQuickActionKind.scanMenu.systemImageName
                )
            }
        }
        .displayName(LocalizedStringResource(stringLiteral: LioQuickActionCopy.controlDisplayName(.scanMenu, language: lang)))
        .description(LocalizedStringResource(stringLiteral: LioQuickActionCopy.controlDescription(.scanMenu, language: lang)))
    }
}

/// Control Center / Lock Screen / Action Button shortcut for face-to-face live interpretation.
@available(iOS 18.0, *)
public struct LioFaceToFaceControlWidget: ControlWidget {
    public init() {}

    public var body: some ControlWidgetConfiguration {
        let lang = LioQuickActionCopy.currentSystemLanguage()
        return StaticControlConfiguration(kind: LioQuickLaunchWidgetMetadata.faceToFaceControlKind) {
            ControlWidgetButton(action: LioFaceToFaceIntent()) {
                Label(
                    LioQuickActionCopy.shortTitle(.faceToFace, language: lang),
                    systemImage: LioQuickActionKind.faceToFace.systemImageName
                )
            }
        }
        .displayName(LocalizedStringResource(stringLiteral: LioQuickActionCopy.controlDisplayName(.faceToFace, language: lang)))
        .description(LocalizedStringResource(stringLiteral: LioQuickActionCopy.controlDescription(.faceToFace, language: lang)))
    }
}

/// Control Center / Lock Screen / Action Button shortcut for the large Chinese hotel driver card.
@available(iOS 18.0, *)
public struct LioHotelDriverCardControlWidget: ControlWidget {
    public init() {}

    public var body: some ControlWidgetConfiguration {
        let lang = LioQuickActionCopy.currentSystemLanguage()
        return StaticControlConfiguration(kind: LioQuickLaunchWidgetMetadata.hotelDriverCardControlKind) {
            ControlWidgetButton(action: LioReturnHotelDriverCardIntent()) {
                Label(
                    LioQuickActionCopy.shortTitle(.returnHotelDriverCard, language: lang),
                    systemImage: LioQuickActionKind.returnHotelDriverCard.systemImageName
                )
            }
        }
        .displayName(LocalizedStringResource(stringLiteral: LioQuickActionCopy.controlDisplayName(.returnHotelDriverCard, language: lang)))
        .description(LocalizedStringResource(stringLiteral: LioQuickActionCopy.controlDescription(.returnHotelDriverCard, language: lang)))
    }
}
#endif

private extension LioLiveActivityLayout {
    /// Mirrors `LioTheme.Radius.seal(.medium)` for extension-safe widget seal badges.
    static let mediumSealCornerRadius: CGFloat = 6
}
#endif
