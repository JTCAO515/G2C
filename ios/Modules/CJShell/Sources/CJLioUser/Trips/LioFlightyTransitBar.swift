import Foundation
import SwiftUI

/// WCAG AA-verified color tokens for `LioFlightyTransitBar` (Wave U3).
public enum LioFlightyTransitBarPalette {
    public static func trackUnfilledHex(for colorScheme: ColorScheme) -> UInt32 {
        colorScheme == .dark ? 0x3D3248 : 0xE4DBE7
    }

    public static func trackFilledHex(hasAmberAlert: Bool, colorScheme: ColorScheme) -> UInt32 {
        if hasAmberAlert {
            return colorScheme == .dark ? 0xFFB85C : 0xB25A00
        }
        return colorScheme == .dark ? 0xC9A5CC : 0x5D3F5A
    }

    public static func amberBackgroundHex(for colorScheme: ColorScheme) -> UInt32 {
        colorScheme == .dark ? 0x3A2914 : 0xFFF4E0
    }

    public static func amberInkHex(for colorScheme: ColorScheme) -> UInt32 {
        colorScheme == .dark ? 0xFFD08A : 0x7A4200
    }

    public static func amberBorderHex(for colorScheme: ColorScheme) -> UInt32 {
        colorScheme == .dark ? 0x8A6228 : 0xE2B26B
    }

    public static func neutralChipBackgroundHex(for colorScheme: ColorScheme) -> UInt32 {
        colorScheme == .dark ? 0x3A2E44 : 0xF3EAF3
    }

    public static func neutralChipInkHex(for colorScheme: ColorScheme) -> UInt32 {
        colorScheme == .dark ? 0xF5EDF7 : 0x463549
    }

    public static func arrivedChipBackgroundHex(for colorScheme: ColorScheme) -> UInt32 {
        colorScheme == .dark ? 0x1D3830 : 0xE7F4EE
    }

    public static func arrivedChipInkHex(for colorScheme: ColorScheme) -> UInt32 {
        colorScheme == .dark ? 0x7DE0B8 : 0x1E6B52
    }

    static func color(_ hex: UInt32, opacity: Double = 1) -> Color {
        LioElevatedCardPalette.color(hex: hex, opacity: opacity)
    }
}

/// Pure Flighty-style transit progress model for flights and high-speed rail (Wave U3).
/// Progress is strictly clamped to `[0, 1]`; never fabricates live delays or positions.
struct LioFlightyTransitModel: Equatable, Sendable {
    enum Mode: String, Equatable, Sendable {
        case flight
        case rail

        var symbol: String {
            switch self {
            case .flight: "airplane"
            case .rail: "tram.fill"
            }
        }
    }

    enum Status: Equatable, Sendable {
        case scheduled
        case boarding
        case inTransit
        case delayed(minutes: Int)
        case crossDay(arrivalOffsetDays: Int)
        case arrived
    }

    let id: String
    let code: String
    let mode: Mode
    let originCode: String
    let destinationCode: String
    let rawProgress: Double
    let status: Status
    let subtitle: String?
    let bookingStatus: LioTripsBookingClaim?

    /// Progress clamped safely into `[0, 1]`. Non-finite inputs (`NaN`, `inf`) degrade to `0`.
    var clampedProgress: Double {
        guard rawProgress.isFinite else { return 0 }
        return min(max(rawProgress, 0), 1)
    }

    var hasAmberAlert: Bool {
        switch status {
        case .delayed(let minutes): minutes > 0
        case .crossDay(let offset): offset != 0
        case .scheduled, .boarding, .inTransit, .arrived: false
        }
    }

    func statusLabel(_ language: LioLanguage) -> String {
        switch status {
        case .scheduled:
            language.text("Scheduled", "待出发")
        case .boarding:
            language.text("Boarding", "登机/检票中")
        case .inTransit:
            language.text("En route", "行程中")
        case .delayed(let minutes):
            language.text("Delayed \(max(0, minutes))m", "延误 \(max(0, minutes)) 分钟")
        case .crossDay(let offset):
            offset > 0
                ? language.text("+\(offset) day arrival", "+\(offset) 天到达")
                : language.text("Schedule alert", "跨日提醒")
        case .arrived:
            language.text("Arrived", "已到达")
        }
    }

    func alertMessage(_ language: LioLanguage) -> String? {
        switch status {
        case .delayed(let minutes) where minutes > 0:
            return language.text(
                "Delayed \(minutes) min · Check transfer & hotel check-in time",
                "预计延误 \(minutes) 分钟 · 请留意接驳与入住时间"
            )
        case .crossDay(let offset) where offset > 0:
            return language.text(
                "Arrives +\(offset) day later · Confirm late check-in with your hotel",
                "次日到达 (+\(offset) 天) · 建议与酒店确认晚入住"
            )
        case .crossDay(let offset) where offset < 0:
            return language.text(
                "Date shift across time zones · Double-check arrival date",
                "跨时区日期变化 · 请核对实际到达日期"
            )
        default:
            return nil
        }
    }

    static func shouldPulseIndicator(status: Status, reduceMotion: Bool, isAppActive: Bool) -> Bool {
        guard !reduceMotion, isAppActive else { return false }
        switch status {
        case .boarding, .inTransit: return true
        case .delayed(let minutes): return minutes > 0
        case .scheduled, .crossDay, .arrived: return false
        }
    }

    /// Infers a clean Flighty transit card from a real user-recorded transport item
    /// without inventing live telemetry, fake airports, or synthetic delay alerts.
    static func infer(from item: LioTripsFixedItemStatus) -> LioFlightyTransitModel? {
        guard item.kind == "transport" else { return nil }
        return infer(
            id: item.id,
            description: item.description,
            bookingStatus: item.bookingStatus,
            progress: 0,
            status: .scheduled
        )
    }

    /// Infers mode, code, and optional origin/destination labels from a real flight or train string.
    static func infer(
        id: String,
        description: String,
        bookingStatus: LioTripsBookingClaim? = nil,
        progress: Double = 0,
        status: Status = .scheduled
    ) -> LioFlightyTransitModel? {
        let trimmed = description.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }

        let parts = trimmed.split(whereSeparator: \.isWhitespace).map(String.init)
        let firstToken = parts.first ?? trimmed
        let upperToken = firstToken.uppercased()
        let isRail = Self.looksLikeRailCode(upperToken)
        let mode: Mode = isRail ? .rail : .flight
        let code = upperToken.count <= 12 ? upperToken : trimmed

        let (origin, dest) = Self.parseRouteEndpoints(from: trimmed)
        return LioFlightyTransitModel(
            id: id,
            code: code,
            mode: mode,
            originCode: origin,
            destinationCode: dest,
            rawProgress: progress,
            status: status,
            subtitle: trimmed == code ? nil : trimmed,
            bookingStatus: bookingStatus
        )
    }

    private static func looksLikeRailCode(_ token: String) -> Bool {
        guard let first = token.first, "GDCKTZ".contains(first), token.count >= 2, token.count <= 6 else {
            return false
        }
        return token.dropFirst().allSatisfy(\.isNumber)
    }

    private static func parseRouteEndpoints(from text: String) -> (String, String) {
        let separators = ["→", "->", " to ", " - "]
        for sep in separators {
            if let range = text.range(of: sep, options: .caseInsensitive) {
                let leftRaw = text[..<range.lowerBound].trimmingCharacters(in: .whitespacesAndNewlines)
                let rightRaw = text[range.upperBound...].trimmingCharacters(in: .whitespacesAndNewlines)
                let leftTokens = leftRaw.split(whereSeparator: \.isWhitespace).map(String.init)
                let left = leftTokens.last ?? leftRaw
                let right = rightRaw.split(whereSeparator: \.isWhitespace).first.map(String.init) ?? rightRaw
                if !left.isEmpty, !right.isEmpty {
                    return (left, right)
                }
            }
        }
        return ("DEP", "ARR")
    }
}

#if os(iOS)
/// Minimalist Flighty-style route progress bar card (Wave U3).
/// Renders mode symbol, origin/destination endpoints, clamped progress rail with a breathing status dot
/// (static under Reduce Motion or backgrounded scene), and an optional amber cross-day/delay alert strip.
struct LioFlightyTransitBar: View {
    let model: LioFlightyTransitModel
    let language: LioLanguage
    var bookingIdentifier: String? = nil
    var onAdjust: (() -> Void)? = nil

    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase
    @State private var pulseExpanded = false

    private var shouldPulse: Bool {
        LioFlightyTransitModel.shouldPulseIndicator(
            status: model.status,
            reduceMotion: reduceMotion,
            isAppActive: scenePhase == .active
        )
    }

    private var fillColor: Color {
        LioFlightyTransitBarPalette.color(
            LioFlightyTransitBarPalette.trackFilledHex(hasAmberAlert: model.hasAmberAlert, colorScheme: colorScheme)
        )
    }

    private var trackColor: Color {
        LioFlightyTransitBarPalette.color(LioFlightyTransitBarPalette.trackUnfilledHex(for: colorScheme))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            headerRow
            progressTrack
            if model.hasAmberAlert, let alert = model.alertMessage(language) {
                amberAlertStrip(alert)
            }
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioElevatedCard(cornerRadius: LioTheme.Radius.card)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.trips.transit.\(model.id)")
        .onAppear(perform: syncPulse)
        .onChange(of: shouldPulse) { _, _ in syncPulse() }
    }

    @ViewBuilder
    private var headerRow: some View {
        let codeLabel = HStack(spacing: 6) {
            Image(systemName: model.mode.symbol)
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(fillColor)
                .accessibilityHidden(true)
            Text(verbatim: model.code)
                .font(.subheadline.weight(.bold))
                .foregroundStyle(LioTheme.ink)
                .lioNumericStyle(value: model.code)
        }

        let statusChip = Text(model.statusLabel(language))
            .font(.caption2.weight(.semibold))
            .foregroundStyle(statusChipInk)
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .background(statusChipBackground, in: Capsule())

        if typeSize.isAccessibilitySize {
            VStack(alignment: .leading, spacing: 6) {
                codeLabel
                HStack(spacing: 6) {
                    statusChip
                    bookingChip
                }
            }
        } else {
            HStack(alignment: .center, spacing: 8) {
                codeLabel
                Spacer(minLength: 4)
                statusChip
                bookingChip
            }
        }
    }

    @ViewBuilder
    private var bookingChip: some View {
        if let booking = model.bookingStatus {
            let chip = Text(booking.label(language))
                .font(.caption2.weight(.semibold))
                .foregroundStyle(
                    booking == .booked
                        ? LioFlightyTransitBarPalette.color(LioFlightyTransitBarPalette.arrivedChipInkHex(for: colorScheme))
                        : LioFlightyTransitBarPalette.color(LioFlightyTransitBarPalette.neutralChipInkHex(for: colorScheme))
                )
                .padding(.horizontal, 8)
                .padding(.vertical, 3)
                .background(
                    booking == .booked
                        ? LioFlightyTransitBarPalette.color(LioFlightyTransitBarPalette.arrivedChipBackgroundHex(for: colorScheme))
                        : LioFlightyTransitBarPalette.color(LioFlightyTransitBarPalette.neutralChipBackgroundHex(for: colorScheme)),
                    in: Capsule()
                )
            if let bookingIdentifier {
                chip.accessibilityIdentifier(bookingIdentifier)
            } else {
                chip
            }
        }
    }

    private var progressTrack: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 8) {
                Text(verbatim: model.originCode)
                    .font(.caption.weight(.bold))
                    .foregroundStyle(LioTheme.ink)
                    .lioNumericStyle()
                    .lineLimit(1)

                GeometryReader { proxy in
                    let width = max(proxy.size.width, 1)
                    let xOffset = width * model.clampedProgress
                    ZStack(alignment: .leading) {
                        Capsule()
                            .fill(trackColor)
                            .frame(height: 4)
                        Capsule()
                            .fill(fillColor)
                            .frame(width: max(4, xOffset), height: 4)
                        ZStack {
                            if shouldPulse {
                                Circle()
                                    .fill(fillColor.opacity(0.32))
                                    .frame(width: 18, height: 18)
                                    .scaleEffect(pulseExpanded ? 1.35 : 0.72)
                                    .opacity(pulseExpanded ? 0.0 : 0.75)
                            }
                            Circle()
                                .fill(fillColor)
                                .frame(width: 10, height: 10)
                                .overlay {
                                    Circle().stroke(LioTheme.surface, lineWidth: 1.5)
                                }
                        }
                        .offset(x: min(max(xOffset - 9, -4), width - 14))
                        .accessibilityHidden(true)
                    }
                    .frame(height: 18)
                }
                .frame(height: 18)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(language.text("Transit progress", "行程进度"))
                .accessibilityValue("\(Int((model.clampedProgress * 100).rounded()))%")

                Text(verbatim: model.destinationCode)
                    .font(.caption.weight(.bold))
                    .foregroundStyle(LioTheme.ink)
                    .lioNumericStyle()
                    .lineLimit(1)
            }

            if let subtitle = model.subtitle, !subtitle.isEmpty {
                Text(subtitle)
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private func amberAlertStrip(_ message: String) -> some View {
        let ink = LioFlightyTransitBarPalette.color(LioFlightyTransitBarPalette.amberInkHex(for: colorScheme))
        let bg = LioFlightyTransitBarPalette.color(LioFlightyTransitBarPalette.amberBackgroundHex(for: colorScheme))
        let border = LioFlightyTransitBarPalette.color(LioFlightyTransitBarPalette.amberBorderHex(for: colorScheme))
        return HStack(spacing: 8) {
            Image(systemName: "exclamationmark.triangle.fill")
                .font(.caption.weight(.semibold))
                .foregroundStyle(ink)
                .accessibilityHidden(true)
            Text(message)
                .font(.caption.weight(.medium))
                .foregroundStyle(ink)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
            if let onAdjust {
                Button(language.text("Adjust", "调整"), action: onAdjust)
                    .font(.caption.weight(.bold))
                    .foregroundStyle(ink)
                    .frame(minHeight: 36)
                    .accessibilityIdentifier("lio.trips.transit.adjust.\(model.id)")
            }
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 7)
        .background(bg, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                .strokeBorder(border, lineWidth: 0.75)
                .allowsHitTesting(false)
        }
        .accessibilityIdentifier("lio.trips.transit.alert.\(model.id)")
    }

    private var statusChipBackground: Color {
        if model.hasAmberAlert {
            return LioFlightyTransitBarPalette.color(LioFlightyTransitBarPalette.amberBackgroundHex(for: colorScheme))
        }
        if case .arrived = model.status {
            return LioFlightyTransitBarPalette.color(LioFlightyTransitBarPalette.arrivedChipBackgroundHex(for: colorScheme))
        }
        return LioFlightyTransitBarPalette.color(LioFlightyTransitBarPalette.neutralChipBackgroundHex(for: colorScheme))
    }

    private var statusChipInk: Color {
        if model.hasAmberAlert {
            return LioFlightyTransitBarPalette.color(LioFlightyTransitBarPalette.amberInkHex(for: colorScheme))
        }
        if case .arrived = model.status {
            return LioFlightyTransitBarPalette.color(LioFlightyTransitBarPalette.arrivedChipInkHex(for: colorScheme))
        }
        return LioFlightyTransitBarPalette.color(LioFlightyTransitBarPalette.neutralChipInkHex(for: colorScheme))
    }

    private func syncPulse() {
        if shouldPulse {
            pulseExpanded = false
            withAnimation(.easeInOut(duration: 1.5).repeatForever(autoreverses: false)) {
                pulseExpanded = true
            }
        } else {
            var transaction = Transaction()
            transaction.disablesAnimations = true
            withTransaction(transaction) { pulseExpanded = false }
        }
    }
}
#endif
