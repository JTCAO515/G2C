import SwiftUI

/// The illustration on cards for popular routes. The route title and days stay in the card below it.
struct LioRoadbookCover: View {
    let city: LioRoadbook.City
    let language: LioLanguage
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.dynamicTypeSize) private var typeSize

    private static let height: CGFloat = 120
    nonisolated private static let parallaxTravel = LioTheme.Spacing.xs

    nonisolated static func parallaxOffset(phase: ScrollTransitionPhase, reduceMotion: Bool) -> CGFloat {
        reduceMotion ? 0 : CGFloat(phase.value) * parallaxTravel
    }

    var body: some View {
        let id = "city.\(city.nameEN.lowercased()).cover.wide"
        let image = LioRedesignAssets.image(id: id)
        VStack(alignment: .leading, spacing: 0) {
            artwork(image)
                .overlay(alignment: .bottomLeading) {
                    if !typeSize.isAccessibilitySize {
                        cityTitle
                            .foregroundStyle(image == nil ? LioTheme.ink : LioTheme.onPhoto)
                            .padding(.horizontal, LioTheme.Spacing.md)
                            .padding(.bottom, LioTheme.Spacing.xs)
                    }
                }
            if typeSize.isAccessibilitySize || language == .english {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    if typeSize.isAccessibilitySize { cityTitle }
                    if language == .english {
                        Text(city.nameEN)
                            .lioTypeface(.secondary)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                .padding(.horizontal, LioTheme.Spacing.md)
                .padding(.top, LioTheme.Spacing.xs)
            }
        }
    }

    private var cityTitle: some View {
        Text(city.nameZH)
            // #2696: in the serif face like the trip home's header (the role picks it from the text).
            .lioTypeface(.hanziTitle, text: LioRedesignFlags.current[.tripHome] ? city.nameZH : nil)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityHidden(language == .english)
    }

    private func artwork(_ image: Image?) -> some View {
        let reduceMotion = reduceMotion
        return Rectangle()
            .fill(LioTheme.surfaceSunken)
            .frame(height: Self.height)
            .overlay {
                if let image {
                    GeometryReader { geometry in
                        image
                            .resizable()
                            .scaledToFill()
                            .frame(width: geometry.size.width, height: Self.height + 2 * Self.parallaxTravel)
                            .clipped()
                            .scrollTransition(.interactive, axis: .vertical) { content, phase in
                                content.offset(y: Self.parallaxOffset(phase: phase, reduceMotion: reduceMotion))
                            }
                            .frame(width: geometry.size.width, height: Self.height)
                    }
                    .clipped()
                }
            }
            .overlay(alignment: .bottom) {
                if image != nil {
                    LioTheme.photoScrim
                        .frame(height: Self.height * LioTheme.photoScrimHeightRatio)
                }
            }
            .accessibilityHidden(true)
            .allowsHitTesting(false)
    }
}
