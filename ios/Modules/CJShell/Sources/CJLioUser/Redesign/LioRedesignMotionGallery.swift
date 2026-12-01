#if DEBUG
import SwiftUI

struct LioRedesignMotionGallery: View {
    let language: LioLanguage
    @State private var press = 0
    @State private var wake = 0
    @State private var unroll = 0
    @State private var flip = false

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            Text(verbatim: language.text("Motion gallery", "动效画廊"))
                .lioTypeface(.pageTitle)
                .accessibilityAddTraits(.isHeader)
            row("Replay press", "重播落印", id: "press", action: { press += 1 }) {
                LioSeal("已存", sub: "SAVED", accessibilityLabel: language.text("Saved", "已保存"))
                    .lioPress(trigger: press)
                    .padding(LioTheme.Spacing.sm)
                    .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                    .lioPress(trigger: press, element: .hostCard)
            }
            row("Replay wake", "重播唤醒", id: "wake", action: { wake += 1 }) {
                HStack(spacing: LioTheme.Spacing.xs) {
                    LioEyes(state: .wide, size: .large)
                        .lioWake(trigger: wake)
                    Image("LioAvatar", bundle: .module)
                        .resizable()
                        .scaledToFill()
                        .frame(width: LioTheme.Spacing.xl, height: LioTheme.Spacing.xl)
                        .clipShape(Circle())
                        .accessibilityHidden(true)
                        .lioWake(trigger: wake, element: .avatar)
                }
            }
            row("Replay unroll", "重播铺展", id: "unroll", action: { unroll += 1 }) {
                timeline
                    .id(unroll)
            }
            row("Flip card", "翻面", id: "flip", action: { flip.toggle() }) {
                cardFace("Front", "正面", ink: LioTheme.ink, fill: LioTheme.surface)
                    .lioFlip(isFlipped: flip) {
                        cardFace("Back", "背面", ink: LioTheme.onVermilion, fill: LioTheme.porcelain)
                    }
            }
        }
        .accessibilityIdentifier("lio.rd.motion")
    }

    private var timeline: some View {
        let labels = [
            language.text("Start", "起点"), language.text("Visit", "游览"), language.text("Rest", "休息")
        ]
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            ForEach(labels.indices, id: \.self) { index in
                Text(verbatim: labels[index])
                    .lioTypeface(.meta)
                    .lioUnroll(index: index, total: labels.count)
            }
        }
        .padding(.leading, LioTheme.Spacing.xs)
        .overlay(alignment: .leading) {
            Rectangle()
                .fill(LioTheme.porcelain)
                .frame(width: LioTheme.outlineWidth)
                .lioUnroll(index: 0, total: labels.count, element: .line)
                .accessibilityHidden(true)
        }
    }

    private func cardFace(_ en: String, _ zh: String, ink: Color, fill: Color) -> some View {
        Text(verbatim: language.text(en, zh))
            .lioTypeface(.cardTitle)
            .foregroundStyle(ink)
            .padding(LioTheme.Spacing.sm)
            .frame(minWidth: LioTheme.Spacing.xl * 3)
            .background(fill, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
    }

    private func row<Example: View>(_ en: String, _ zh: String, id: String,
                                   action: @escaping () -> Void, @ViewBuilder example: () -> Example) -> some View {
        HStack(spacing: LioTheme.Spacing.md) {
            Button(action: action) {
                Text(verbatim: language.text(en, zh))
                    .lioTypeface(.cardTitle)
                    .frame(minHeight: LioTheme.TapTarget.minimum)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .contentShape(Rectangle())
            }
            .accessibilityIdentifier("lio.rd.motion.\(id)")
            example()
        }
    }
}

private extension LioTheme {
    enum TapTarget {
        static let minimum: CGFloat = 44
    }
}
#endif
