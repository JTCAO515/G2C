import SwiftUI

/// Timing and geometry tokens for `LioLiquidSegmentedControl` (Wave U1), exposed for unit testing.
public enum LioLiquidSegmentedMetrics {
    public static let activePillID = "lio.segment.active"
    public static let springResponse: Double = 0.32
    public static let springDamping: Double = 0.78
    public static let trackShadowBlur: CGFloat = 8
    public static let pillShadowBlur: CGFloat = 4
    public static let rimWidth: CGFloat = 0.5
    public static let minTouchHeight: CGFloat = 44

    public static var spring: Animation {
        .spring(response: springResponse, dampingFraction: springDamping)
    }

    public static func usesMatchedGeometry(reduceMotion: Bool) -> Bool {
        !reduceMotion
    }

    /// Returns `nil` under Reduce Motion so state updates snap directly to their final frame
    /// (aligned with `LioTheme.Motion.animation(_:reduceMotion:)` and `docs/ui.md`).
    public static func selectionAnimation(reduceMotion: Bool) -> Animation? {
        LioTheme.Motion.animation(spring, reduceMotion: reduceMotion)
    }

    public static func usesStackedLayout(isAccessibilitySize: Bool) -> Bool {
        isAccessibilitySize
    }
}

/// Single source of truth for `LioLiquidSegmentedControl` fill and ink tokens.
/// Verified >= 4.5:1 WCAG AA across base canvas, single aurora peaks, dual aurora overlap,
/// ambient veils, and Reduce Transparency solid fallbacks in both Light and Dark appearances.
public enum LioLiquidSegmentedPalette {
    public struct ColorSpec: Equatable, Sendable {
        public let hex: UInt32
        public let opacity: Double

        public init(hex: UInt32, opacity: Double = 1) {
            self.hex = hex
            self.opacity = opacity
        }
    }

    public static func trackFill(for colorScheme: ColorScheme, reduceTransparency: Bool) -> ColorSpec {
        if reduceTransparency {
            return colorScheme == .dark ? ColorSpec(hex: 0x30263A) : ColorSpec(hex: 0xF3E8F2)
        }
        // Dark uses deep violet translucency to ground bright aurora peaks instead of brightening them with white.
        return colorScheme == .dark
            ? ColorSpec(hex: 0x1E1628, opacity: 0.64)
            : ColorSpec(hex: 0xF6EDF6, opacity: 0.72)
    }

    public static func activePillFill(for colorScheme: ColorScheme, reduceTransparency: Bool) -> ColorSpec {
        if reduceTransparency {
            return colorScheme == .dark ? ColorSpec(hex: 0x4A3D57) : ColorSpec(hex: 0xFFFFFF)
        }
        return colorScheme == .dark
            ? ColorSpec(hex: 0x4B3C5C, opacity: 0.88)
            : ColorSpec(hex: 0xFFFFFF, opacity: 0.96)
    }

    public static func selectedInkHex(for colorScheme: ColorScheme) -> UInt32 {
        colorScheme == .dark ? 0xFFFFFF : 0x463549
    }

    public static func mutedInkHex(for colorScheme: ColorScheme) -> UInt32 {
        colorScheme == .dark ? 0xCDBDD2 : 0x534256
    }

    static func color(_ spec: ColorSpec) -> Color {
        LioElevatedCardPalette.color(hex: spec.hex, opacity: spec.opacity)
    }
}

/// Reusable liquid glass segmented control with `matchedGeometryEffect` sliding capsule,
/// semantic selection haptics, AX5 vertical stacking, and full Reduce Motion / Reduce Transparency degradation.
public struct LioLiquidSegmentedControl<Item: Hashable & Identifiable>: View {
    public let items: [Item]
    @Binding public var selection: Item
    public let title: (Item) -> String
    public let identifier: ((Item) -> String)?
    public let compact: Bool
    public let namespaceID: String

    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.lioHaptics) private var haptics
    @Namespace private var namespace

    public init(
        items: [Item],
        selection: Binding<Item>,
        title: @escaping (Item) -> String,
        identifier: ((Item) -> String)? = nil,
        compact: Bool = false,
        namespaceID: String = LioLiquidSegmentedMetrics.activePillID
    ) {
        self.items = items
        self._selection = selection
        self.title = title
        self.identifier = identifier
        self.compact = compact
        self.namespaceID = namespaceID
    }

    public var body: some View {
        let stacked = LioLiquidSegmentedMetrics.usesStackedLayout(isAccessibilitySize: typeSize.isAccessibilitySize)
        if stacked {
            let layout = VStackLayout(spacing: LioTheme.Spacing.xxs)
            let trackShape = RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
            let pillShape = RoundedRectangle(cornerRadius: LioTheme.Radius.card - 4, style: .continuous)
            styledTrack(
                layout {
                    ForEach(items) { item in
                        segmentButton(item, stacked: true, pillShape: pillShape)
                    }
                }
                .padding(4),
                shape: trackShape
            )
        } else {
            let layout = HStackLayout(spacing: 2)
            styledTrack(
                layout {
                    ForEach(items) { item in
                        segmentButton(item, stacked: false, pillShape: Capsule())
                    }
                }
                .padding(.horizontal, 4)
                .padding(.vertical, 2),
                shape: Capsule()
            )
        }
    }

    @ViewBuilder
    private func styledTrack<Content: View, S: InsettableShape>(_ track: Content, shape: S) -> some View {
        if reduceTransparency {
            track
                .background(
                    LioLiquidSegmentedPalette.color(
                        LioLiquidSegmentedPalette.trackFill(for: colorScheme, reduceTransparency: true)
                    ),
                    in: shape
                )
                .overlay {
                    shape
                        .strokeBorder(LioElevatedCardPalette.solidBorderColor(for: colorScheme), lineWidth: 0.75)
                        .allowsHitTesting(false)
                        .accessibilityHidden(true)
                }
        } else {
            track
                .background {
                    shape
                        .fill(
                            LioLiquidSegmentedPalette.color(
                                LioLiquidSegmentedPalette.trackFill(for: colorScheme, reduceTransparency: false)
                            )
                        )
                        .background(.ultraThinMaterial, in: shape)
                        .shadow(
                            color: LioElevatedCardPalette.shadowColor(for: colorScheme).opacity(0.65),
                            radius: LioLiquidSegmentedMetrics.trackShadowBlur,
                            y: 2
                        )
                }
                .overlay {
                    shape
                        .strokeBorder(
                            LinearGradient(
                                colors: [
                                    LioElevatedCardPalette.rimTopColor(for: colorScheme),
                                    LioElevatedCardPalette.rimBottomColor(for: colorScheme)
                                ],
                                startPoint: .top,
                                endPoint: .bottom
                            ),
                            lineWidth: LioLiquidSegmentedMetrics.rimWidth
                        )
                        .allowsHitTesting(false)
                        .accessibilityHidden(true)
                }
        }
    }

    @ViewBuilder
    private func segmentButton<S: InsettableShape>(_ item: Item, stacked: Bool, pillShape: S) -> some View {
        let isSelected = selection == item
        let button = Button {
            select(item)
        } label: {
            Text(title(item))
                .font(.subheadline.weight(isSelected ? .semibold : .medium))
                .foregroundStyle(isSelected ? selectedInk : mutedInk)
                .lineLimit(stacked ? nil : 1)
                .minimumScaleFactor(stacked ? 1 : 0.85)
                .fixedSize(horizontal: false, vertical: stacked)
                .multilineTextAlignment(.center)
                .padding(.horizontal, compact ? 10 : 12)
                .padding(.vertical, stacked ? 6 : 0)
                .frame(maxWidth: .infinity, minHeight: compact ? 36 : 38)
                .background {
                    if isSelected {
                        activePill(shape: pillShape)
                    }
                }
                .frame(minHeight: LioLiquidSegmentedMetrics.minTouchHeight)
                .contentShape(pillShape)
        }
        .buttonStyle(LioSegmentPressPrepareStyle {
            if !isSelected { haptics.prepare(.selection) }
        })
        .accessibilityAddTraits(isSelected ? .isSelected : [])

        if let id = identifier?(item) {
            button.accessibilityIdentifier(id)
        } else {
            button
        }
    }

    @ViewBuilder
    private func activePill<S: InsettableShape>(shape: S) -> some View {
        let pill = shape
            .fill(activePillFill)
            .shadow(
                color: reduceTransparency
                    ? .clear
                    : LioElevatedCardPalette.shadowColor(for: colorScheme).opacity(colorScheme == .dark ? 0.35 : 0.85),
                radius: LioLiquidSegmentedMetrics.pillShadowBlur,
                y: 1
            )
            .overlay {
                shape
                    .strokeBorder(activePillBorder, lineWidth: LioLiquidSegmentedMetrics.rimWidth)
            }
            .allowsHitTesting(false)
            .accessibilityHidden(true)

        if LioLiquidSegmentedMetrics.usesMatchedGeometry(reduceMotion: reduceMotion) {
            pill.matchedGeometryEffect(id: namespaceID, in: namespace)
        } else {
            pill
        }
    }

    private func select(_ item: Item) {
        guard selection != item else { return }
        haptics.play(.selection)
        withAnimation(LioLiquidSegmentedMetrics.selectionAnimation(reduceMotion: reduceMotion)) {
            selection = item
        }
    }

    private var activePillFill: Color {
        LioLiquidSegmentedPalette.color(
            LioLiquidSegmentedPalette.activePillFill(for: colorScheme, reduceTransparency: reduceTransparency)
        )
    }

    private var activePillBorder: Color {
        if reduceTransparency {
            return LioElevatedCardPalette.solidBorderColor(for: colorScheme)
        }
        return LioElevatedCardPalette.rimTopColor(for: colorScheme).opacity(colorScheme == .dark ? 0.7 : 0.9)
    }

    private var selectedInk: Color {
        LioElevatedCardPalette.color(hex: LioLiquidSegmentedPalette.selectedInkHex(for: colorScheme))
    }

    private var mutedInk: Color {
        LioElevatedCardPalette.color(hex: LioLiquidSegmentedPalette.mutedInkHex(for: colorScheme))
    }
}

private struct LioSegmentPressPrepareStyle: ButtonStyle {
    let onPressDown: () -> Void

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .onChange(of: configuration.isPressed) { wasPressed, isPressed in
                if !wasPressed, isPressed { onPressDown() }
            }
    }
}
