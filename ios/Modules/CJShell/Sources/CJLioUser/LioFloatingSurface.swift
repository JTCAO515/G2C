#if os(iOS)
import SwiftUI

/// How a floating control's glass looks. `.clear` is the Ask Lio chrome's pale pink-lavender glass
/// (`LioGlassPalette`), used by the header circles, the composer and the tab bar.
enum LioGlassStyle {
    case standard, clear
}

/// Glass belongs to the controls floating over the conversation, not to its contents.
extension View {
    func lioFloatingSurface<S: Shape>(_ shape: S, interactive: Bool = false, style: LioGlassStyle = .standard) -> some View {
        modifier(LioFloatingSurface(shape: shape, interactive: interactive, style: style))
    }

    @ViewBuilder
    func lioFloatingGroup() -> some View {
        if #available(iOS 26, *) {
            GlassEffectContainer(spacing: 16) { self }
        } else {
            self
        }
    }
}

private struct LioFloatingSurface<S: Shape>: ViewModifier {
    let shape: S
    let interactive: Bool
    let style: LioGlassStyle
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency

    @ViewBuilder
    func body(content: Content) -> some View {
        switch style {
        case .standard: standard(content)
        case .clear: clear(content)
        }
    }

    @ViewBuilder
    private func standard(_ content: Content) -> some View {
        if reduceTransparency {
            content.lioCard(shape)
        } else if #available(iOS 26, *) {
            content.glassEffect(.regular.interactive(interactive), in: shape)
        } else {
            content.background(.ultraThinMaterial, in: shape)
                .overlay { shape.stroke(LioTheme.hairline, lineWidth: 1).allowsHitTesting(false).accessibilityHidden(true) }
        }
    }

    /// The bright rim is stronger along the top edge and fades towards the bottom.
    private var rim: some View {
        shape.stroke(LinearGradient(colors: [LioGlassPalette.rimTop, LioGlassPalette.rimBottom],
                                    startPoint: .top, endPoint: .bottom), lineWidth: 1)
            .allowsHitTesting(false)
            .accessibilityHidden(true)
    }

    @ViewBuilder
    private func clear(_ content: Content) -> some View {
        if reduceTransparency {
            content
                .background {
                    shape.fill(LioGlassPalette.solid)
                        .shadow(color: LioGlassPalette.shadow, radius: LioGlassMetrics.surfaceShadowBlur, y: 4)
                }
                .overlay { shape.stroke(LioGlassPalette.ring, lineWidth: 0.5).allowsHitTesting(false).accessibilityHidden(true) }
        } else if #available(iOS 26, *) {
            // Native Liquid Glass supplies its own elevation shadow in a single GPU pass;
            // avoid dual offscreen shadow mask cutouts behind translucent glass.
            content
                .glassEffect(.regular.tint(LioGlassPalette.tint).interactive(interactive), in: shape)
                .overlay { rim }
        } else {
            content
                .background {
                    ZStack {
                        shape.fill(.ultraThinMaterial)
                            .shadow(color: LioGlassPalette.shadow, radius: LioGlassMetrics.surfaceShadowBlur, y: 4)
                        shape.fill(LioGlassPalette.fill)
                    }
                }
                .overlay { rim }
        }
    }
}
#endif
