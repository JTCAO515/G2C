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
    static let controlShadowBlur: CGFloat = 6
}

/// Shared light-glass capsule styling for city location pills and single-row Picks filter capsules.
/// Matches `LioPicksGlassSegment` and degrades cleanly under Reduce Transparency.
private struct LioPicksGlassCapsuleStyle: ViewModifier {
    let active: Bool

    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency

    func body(content: Content) -> some View {
        if reduceTransparency {
            content
                .background(active ? LioTheme.surface : LioGlassPalette.solid, in: Capsule())
                .overlay {
                    Capsule()
                        .stroke(active ? activeStroke : LioGlassPalette.ring, lineWidth: active ? 1 : 0.75)
                        .allowsHitTesting(false)
                }
        } else {
            content
                .background {
                    Capsule()
                        .fill(fill)
                        .background(.ultraThinMaterial, in: Capsule())
                }
                .overlay {
                    Capsule()
                        .stroke(
                            active
                                ? AnyShapeStyle(activeStroke)
                                : AnyShapeStyle(LinearGradient(
                                    colors: [LioGlassPalette.rimTop, LioGlassPalette.rimBottom],
                                    startPoint: .top,
                                    endPoint: .bottom
                                )),
                            lineWidth: active ? 1 : 0.9
                        )
                        .allowsHitTesting(false)
                }
                .shadow(
                    color: LioGlassPalette.shadow.opacity(active ? 0.65 : 0.45),
                    radius: LioPicksSegmentMetrics.controlShadowBlur,
                    y: 1.5
                )
        }
    }

    private var fill: Color {
        if active {
            return colorScheme == .dark ? Color.white.opacity(0.20) : Color.white.opacity(0.95)
        }
        return colorScheme == .dark ? Color.white.opacity(0.08) : LioGlassPalette.tint.opacity(0.84)
    }

    private var activeStroke: Color {
        colorScheme == .dark ? Color.white.opacity(0.45) : LioGlassPalette.ink.opacity(0.40)
    }
}

extension View {
    func lioPicksGlassCapsule(active: Bool = false) -> some View {
        modifier(LioPicksGlassCapsuleStyle(active: active))
    }
}

/// Shared light-glass city location selector pill used in Toolkit header and `LioPicksView` top bar.
struct LioPicksGlassCityPill: View {
    let language: LioLanguage
    let activeCity: String?
    let availableCities: [LioStayFilter.City]
    let identifier: String
    var prominent = false
    let onSelect: (String?) -> Void

    @Environment(\.colorScheme) private var colorScheme

    var body: some View {
        Menu {
            Button { onSelect(nil) } label: {
                HStack {
                    Text(LioPicksCopy.allCities(language))
                    if activeCity == nil { Image(systemName: "checkmark") }
                }
            }
            ForEach(availableCities) { city in
                Button { onSelect(city.id) } label: {
                    HStack {
                        Text(LioPicksCopy.cityLabel(id: city.id, language))
                        if activeCity == city.id { Image(systemName: "checkmark") }
                    }
                }
            }
        } label: {
            HStack(spacing: prominent ? 6 : 5) {
                Image(systemName: "mappin.and.ellipse")
                    .font(prominent ? .subheadline.weight(.semibold) : .caption.weight(.semibold))
                    .foregroundStyle(LioTheme.vermilion)
                    .accessibilityHidden(true)
                Text(LioPicksCopy.cityLabel(id: activeCity, language))
                    .font(prominent ? .subheadline.weight(.semibold) : .footnote.weight(.semibold))
                    .foregroundStyle(colorScheme == .dark ? Color.white : LioGlassPalette.ink)
                    .lineLimit(1)
                Image(systemName: "chevron.down")
                    .font(.system(size: prominent ? 10 : 9, weight: .bold))
                    .foregroundStyle(LioGlassPalette.muted)
                    .accessibilityHidden(true)
            }
            .padding(.horizontal, prominent ? 14 : 12)
            .frame(minHeight: prominent ? 38 : 34)
            .lioPicksGlassCapsule(active: activeCity != nil)
            .frame(minHeight: 44)
            .contentShape(Capsule())
        }
        .accessibilityLabel(LioPicksCopy.city(language))
        .accessibilityValue(LioPicksCopy.cityLabel(id: activeCity, language))
        .accessibilityIdentifier(identifier)
    }
}

/// Compact light-glass label used across the single-row filter capsule bar in `LioPicksView`.
struct LioPicksGlassFilterPillLabel: View {
    let title: String
    var symbol: String? = nil
    var showsChevron = false
    var active = false

    @Environment(\.colorScheme) private var colorScheme

    var body: some View {
        HStack(spacing: 5) {
            if let symbol {
                Image(systemName: symbol)
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(iconColor)
                    .accessibilityHidden(true)
            }
            Text(title)
                .font(.subheadline.weight(active ? .semibold : .medium))
                .foregroundStyle(textColor)
                .lineLimit(1)
            if showsChevron {
                Image(systemName: "chevron.down")
                    .font(.caption2.weight(.semibold))
                    .foregroundStyle(LioGlassPalette.muted)
                    .accessibilityHidden(true)
            }
        }
        .padding(.horizontal, 12)
        .frame(minHeight: 36)
        .lioPicksGlassCapsule(active: active)
        .frame(minHeight: 44)
        .contentShape(Capsule())
    }

    private var textColor: Color {
        if active {
            return colorScheme == .dark ? Color.white : LioGlassPalette.selected
        }
        return LioTheme.ink
    }

    private var iconColor: Color {
        if active {
            return colorScheme == .dark ? LioTheme.seal : LioTheme.vermilion
        }
        return LioGlassPalette.muted
    }
}
#endif
