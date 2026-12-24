import SwiftUI

/// Timing and geometry tokens for `LioLiquidSegmentedControl` (Wave U1), exposed for unit testing.
public enum LioLiquidSegmentedMetrics {
    public static let activePillID = "lio.segment.active"
    public static let springResponse: Double = 0.32
    public static let springDamping: Double = 0.78
    public static let reducedFadeDuration: Double = 0.14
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

    public static func selectionAnimation(reduceMotion: Bool) -> Animation {
        reduceMotion ? .easeOut(duration: reducedFadeDuration) : spring
    }
}

/// Reusable liquid glass segmented control with `matchedGeometryEffect` sliding capsule,
/// semantic selection haptics, and full Reduce Motion / Reduce Transparency degradation.
/// Ready for direct adoption by Wave U3 Trips, Picks, and Transport segmented bars.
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
        let track = HStack(spacing: 2) {
            ForEach(items) { item in
                segmentButton(item)
            }
        }
        .padding(.horizontal, 4)
        .padding(.vertical, 2)

        Group {
            if reduceTransparency {
                track
                    .background(solidTrackColor, in: Capsule())
                    .overlay {
                        Capsule()
                            .strokeBorder(LioElevatedCardPalette.solidBorderColor(for: colorScheme), lineWidth: 0.75)
                            .allowsHitTesting(false)
                            .accessibilityHidden(true)
                    }
            } else {
                track
                    .background {
                        Capsule()
                            .fill(glassTrackFill)
                            .background(.ultraThinMaterial, in: Capsule())
                    }
                    .overlay {
                        Capsule()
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
                    .shadow(
                        color: LioElevatedCardPalette.shadowColor(for: colorScheme).opacity(0.65),
                        radius: LioLiquidSegmentedMetrics.trackShadowBlur,
                        y: 2
                    )
            }
        }
    }

    @ViewBuilder
    private func segmentButton(_ item: Item) -> some View {
        let isSelected = selection == item
        let button = Button {
            select(item)
        } label: {
            Text(title(item))
                .font(.subheadline.weight(isSelected ? .semibold : .medium))
                .foregroundStyle(isSelected ? selectedInk : mutedInk)
                .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
                .minimumScaleFactor(0.85)
                .multilineTextAlignment(.center)
                .padding(.horizontal, compact ? 10 : 12)
                .frame(maxWidth: .infinity, minHeight: compact ? 36 : 38)
                .background {
                    if isSelected {
                        activePill
                    }
                }
                .frame(minHeight: LioLiquidSegmentedMetrics.minTouchHeight)
                .contentShape(Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(isSelected ? .isSelected : [])

        if let id = identifier?(item) {
            button.accessibilityIdentifier(id)
        } else {
            button
        }
    }

    @ViewBuilder
    private var activePill: some View {
        let pill = Capsule()
            .fill(activePillFill)
            .overlay {
                Capsule()
                    .strokeBorder(activePillBorder, lineWidth: LioLiquidSegmentedMetrics.rimWidth)
            }
            .shadow(
                color: reduceTransparency
                    ? .clear
                    : LioElevatedCardPalette.shadowColor(for: colorScheme).opacity(colorScheme == .dark ? 0.35 : 0.85),
                radius: LioLiquidSegmentedMetrics.pillShadowBlur,
                y: 1
            )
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

    private var glassTrackFill: Color {
        colorScheme == .dark
            ? LioElevatedCardPalette.color(hex: 0xFFFFFF, opacity: 0.08)
            : LioElevatedCardPalette.color(hex: 0xF6EDF6, opacity: 0.56)
    }

    private var solidTrackColor: Color {
        colorScheme == .dark
            ? LioElevatedCardPalette.color(hex: 0x30263A)
            : LioElevatedCardPalette.color(hex: 0xF3E8F2)
    }

    private var activePillFill: Color {
        if reduceTransparency {
            return colorScheme == .dark
                ? LioElevatedCardPalette.color(hex: 0x4A3D57)
                : LioElevatedCardPalette.color(hex: 0xFFFFFF)
        }
        return colorScheme == .dark
            ? LioElevatedCardPalette.color(hex: 0xFFFFFF, opacity: 0.20)
            : LioElevatedCardPalette.color(hex: 0xFFFFFF, opacity: 0.96)
    }

    private var activePillBorder: Color {
        if reduceTransparency {
            return LioElevatedCardPalette.solidBorderColor(for: colorScheme)
        }
        return LioElevatedCardPalette.rimTopColor(for: colorScheme).opacity(colorScheme == .dark ? 0.7 : 0.9)
    }

    private var selectedInk: Color {
        colorScheme == .dark
            ? LioElevatedCardPalette.color(hex: 0xFFFFFF)
            : LioElevatedCardPalette.color(hex: 0x463549)
    }

    private var mutedInk: Color {
        colorScheme == .dark
            ? LioElevatedCardPalette.color(hex: 0xCDBDD2)
            : LioElevatedCardPalette.color(hex: 0x5E4D60)
    }
}
