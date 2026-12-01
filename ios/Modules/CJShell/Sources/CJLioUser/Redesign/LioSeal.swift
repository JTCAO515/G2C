import SwiftUI

public struct LioSeal: View {
    public typealias Size = LioTheme.SealSize

    public enum Style: CaseIterable, Sendable {
        case solid, outline, pending
    }

    private enum Mark {
        case text(String)
        case eyes(LioEyes.State)
    }

    private let mark: Mark
    private let sub: String?
    private let style: Style
    private let size: Size
    private let label: String

    public init(_ text: String, sub: String? = nil, style: Style = .solid,
                size: Size = .medium, accessibilityLabel: String) {
        mark = .text(text)
        self.sub = sub
        self.style = style
        self.size = size
        label = accessibilityLabel
    }

    public init(eyes: LioEyes.State, sub: String? = nil, accessibilityLabel: String) {
        mark = .eyes(eyes)
        self.sub = sub
        style = .solid
        size = .large
        label = accessibilityLabel
    }

    public var body: some View {
        Group {
            if style != .pending, let texture = LioSealGrain.image {
                seal.mask(Image(decorative: texture, scale: 1).resizable(resizingMode: .tile))
            } else {
                seal
            }
        }
        .rotationEffect(.degrees(LioTheme.Seal.rotation))
        .accessibilityRepresentation { Text(verbatim: label) }
    }

    private var seal: some View {
        let shape = RoundedRectangle(cornerRadius: LioTheme.Radius.seal(size))
        return VStack(spacing: LioTheme.Seal.lineGap) {
            switch mark {
            case let .text(text):
                Text(verbatim: text)
                    .lioTypeface(.sealText(size), text: text)
                    .fixedSize()
            case let .eyes(state):
                LioEyes(state: state, size: .large, palette: .onVermilion)
            }
            if let sub, size != .small {
                Text(verbatim: sub)
                    .modifier(LioSealSubtitle(size: size))
                    .fixedSize()
            }
        }
        .foregroundStyle(ink)
        .padding(.horizontal, size == .medium ? LioTheme.Spacing.xs : 0)
        .frame(minWidth: size.sealWidth, maxWidth: size == .medium ? nil : size.sealWidth,
               minHeight: size.sealHeight, maxHeight: size.sealHeight)
        .background {
            switch style {
            case .solid:
                shape.fill(LioTheme.seal)
            case .outline:
                shape.strokeBorder(LioTheme.seal, lineWidth: size.sealStroke)
            case .pending:
                shape.strokeBorder(ink, style: StrokeStyle(lineWidth: size.sealStroke, dash: LioTheme.Seal.pendingDash))
            }
        }
        .accessibilityHidden(true)
    }

    private var ink: Color {
        switch style {
        case .solid: LioTheme.onVermilion
        case .outline: LioTheme.seal
        case .pending: LioTheme.inkSecondary.opacity(LioTheme.Seal.pendingOpacity)
        }
    }
}

extension LioTheme {
    enum Seal {
        static let rotation: Double = -5
        static let lineGap: CGFloat = 1
        static let largeSubtitleSize: CGFloat = 7
        static let subtitleTracking: CGFloat = 1.2
        static let pendingOpacity = 0.6
        static let pendingDash: [CGFloat] = [4, 3]
        static let grainSide = 64
        static let grainMinimumOpacity = 0.82
    }
}

extension LioTheme.SealSize {
    var sealWidth: CGFloat {
        switch self {
        case .small: 28
        case .medium: 52
        case .large: 76
        }
    }

    var sealHeight: CGFloat {
        self == .medium ? 44 : sealWidth
    }

    var sealStroke: CGFloat {
        self == .small ? 1.5 : 2.5
    }
}

@MainActor
enum LioSealGrain {
    static let image: CGImage? = {
        let side = LioTheme.Seal.grainSide
        let minOpacity = LioTheme.Seal.grainMinimumOpacity
        let grain = Canvas(opaque: false, colorMode: .nonLinear, rendersAsynchronously: false) { context, _ in
            var seed: UInt32 = 47
            for y in 0..<side {
                for x in 0..<side {
                    seed = 1_664_525 &* seed &+ 1_013_904_223
                    let value = Double(seed >> 24) / 255
                    let rect = CGRect(x: x, y: y, width: 1, height: 1)
                    context.fill(Path(rect), with: .color(.white.opacity(minOpacity + (1 - minOpacity) * value)))
                }
            }
        }
        let renderer = ImageRenderer(content: grain.frame(width: CGFloat(side), height: CGFloat(side)))
        return renderer.cgImage
    }()
}

private struct LioSealSubtitle: ViewModifier {
    let size: LioSeal.Size

    func body(content: Content) -> some View {
        if size == .large {
            content
                .font(.system(size: LioTheme.Seal.largeSubtitleSize, weight: .semibold))
                .tracking(LioTheme.Seal.subtitleTracking)
        } else {
            content.lioTypeface(.sealSub)
        }
    }
}
