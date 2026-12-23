#if os(iOS)
import SwiftUI

/// Full-round translucent light-glass capsule segmented bar matching the approved Trips / Toolkit / Lio's Picks design.
/// - No opaque white backdrop strip; floats cleanly directly over `.lioPageCanvas()`.
/// - Selected tab lifts inside a pure white pill (subtle bright glass in dark mode) with animated transition.
/// - Every option maintains ≥44pt touch height, Dynamic Type scaling, and explicit accessibility identifiers.
struct LioPicksGlassSegment<Item: Hashable & Identifiable>: View {
    let items: [Item]
    @Binding var selection: Item
    let title: (Item) -> String
    let identifier: (Item) -> String
    var compact = false

    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    @Environment(\.dynamicTypeSize) private var typeSize
    @Namespace private var namespace

    var body: some View {
        let content = HStack(spacing: 2) {
            ForEach(items) { item in
                let isSelected = selection == item
                Button {
                    guard selection != item else { return }
                    withAnimation(LioTheme.Motion.animation(.spring(response: 0.28, dampingFraction: 0.85),
                                                            reduceMotion: reduceMotion)) {
                        selection = item
                    }
                } label: {
                    Text(title(item))
                        .font(.subheadline.weight(isSelected ? .semibold : .medium))
                        .foregroundStyle(isSelected ? selectedInk : LioGlassPalette.muted)
                        .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
                        .minimumScaleFactor(0.85)
                        .multilineTextAlignment(.center)
                        .padding(.horizontal, compact ? 10 : 12)
                        .frame(maxWidth: .infinity, minHeight: compact ? 36 : 38)
                        .background {
                            if isSelected {
                                selectedPill
                                    .matchedGeometryEffect(id: "lio.picks.segment.active", in: namespace)
                            }
                        }
                        .frame(minHeight: 44)
                        .contentShape(Capsule())
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(isSelected ? .isSelected : [])
                .accessibilityIdentifier(identifier(item))
            }
        }
        .padding(.horizontal, 4)
        .padding(.vertical, 1)

        Group {
            if reduceTransparency {
                content
                    .background(LioGlassPalette.solid, in: Capsule())
                    .overlay {
                        Capsule()
                            .stroke(LioGlassPalette.ring, lineWidth: 0.75)
                            .allowsHitTesting(false)
                    }
            } else {
                content
                    .background {
                        Capsule()
                            .fill(trackFill)
                            .background(.ultraThinMaterial, in: Capsule())
                    }
                    .overlay {
                        Capsule()
                            .stroke(
                                LinearGradient(
                                    colors: [LioGlassPalette.rimTop, LioGlassPalette.rimBottom],
                                    startPoint: .top,
                                    endPoint: .bottom
                                ),
                                lineWidth: 1
                            )
                            .allowsHitTesting(false)
                    }
                    .shadow(color: LioGlassPalette.shadow.opacity(0.6), radius: LioPicksSegmentMetrics.trackShadowBlur, y: 2)
            }
        }
    }

    private var trackFill: Color {
        colorScheme == .dark ? Color.white.opacity(0.08) : LioGlassPalette.tint.opacity(0.85)
    }

    private var selectedInk: Color {
        colorScheme == .dark ? Color.white : LioGlassPalette.selected
    }

    private var selectedPill: some View {
        let fill: Color = if reduceTransparency {
            LioTheme.surface
        } else {
            colorScheme == .dark ? Color.white.opacity(0.20) : Color.white
        }
        return Capsule()
            .fill(fill)
            .shadow(
                color: LioGlassPalette.shadow.opacity(colorScheme == .dark ? 0.35 : 0.9),
                radius: LioPicksSegmentMetrics.pillShadowBlur,
                y: 1
            )
    }
}

private enum LioPicksSegmentMetrics {
    static let trackShadowBlur: CGFloat = 8
    static let pillShadowBlur: CGFloat = 4
}
#endif
