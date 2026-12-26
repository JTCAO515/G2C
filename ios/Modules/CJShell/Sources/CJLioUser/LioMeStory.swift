#if os(iOS)
import SwiftUI

extension View {
    func meGlassCard() -> some View {
        let shape = RoundedRectangle(cornerRadius: LioTheme.Radius.hero, style: .continuous)
        return background(LioTheme.surface.opacity(0.56), in: shape)
            .overlay(shape.strokeBorder(LioGlassPalette.rimTop, lineWidth: 1))
    }
}

struct LioMeBackButton: View {
    let language: LioLanguage
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        Button { dismiss() } label: {
            Image(systemName: "chevron.backward").font(.title3.bold()).dynamicTypeSize(...DynamicTypeSize.xxxLarge)
                .frame(width: 44, height: 44).lioFloatingSurface(Circle(), interactive: true, style: .clear)
        }
        .foregroundStyle(LioGlassPalette.selected)
        .accessibilityLabel(language.text("Back", "返回"))
    }
}

struct LioMeStory: View {
    let language: LioLanguage
    let profile: LioMeProfile?
    let state: LioUnderstandingMemoryState
    let updated: String?
    let status: String?
    let preview: Bool
    @ScaledMetric private var previewHeight: CGFloat = 228
    @ScaledMetric private var previewMinHeight: CGFloat = 155
    @Environment(\.colorScheme) private var scheme
    @Environment(\.dynamicTypeSize) private var typeSize

    private var previewLineLimit: Int {
        typeSize.isAccessibilitySize ? 5 : 7
    }

    var body: some View {
        let paragraphs = LioMeUnderstanding.paragraphs(profile: profile, memories: state.items, language: language)
        VStack(alignment: .leading, spacing: 0) {
            LioHeadImage(size: 54).padding(.bottom, 9)
            Text(language.text("What Lio knows about you", "Lio 对你的了解"))
                .lioScaledFont(24, weight: .heavy, relativeTo: .title2)
                .foregroundStyle(LioGlassPalette.selected)
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier("lio.me.understanding.title")
            if let updated {
                Text(verbatim: updated).font(.subheadline).monospacedDigit()
                    .foregroundStyle(LioGlassPalette.muted).padding(.top, 5)
                    .accessibilityIdentifier("lio.me.understanding.updated")
            }
            Divider().padding(.vertical, 16)
            if preview {
                // Single-pass bounded text layout without offscreen alpha-mask passes:
                // short stories stay crisp and complete; overflowing stories truncate cleanly at a line boundary.
                prose(paragraphs, lineLimit: previewLineLimit)
                    .frame(
                        maxWidth: .infinity,
                        minHeight: min(previewMinHeight, previewHeight),
                        maxHeight: previewHeight,
                        alignment: .topLeading
                    )
                    .clipped()
                HStack(spacing: 8) {
                    Text(language.text("Read more", "阅读全文"))
                    Image(systemName: "chevron.forward").font(.subheadline.bold())
                }
                .font(.headline)
                .foregroundStyle(scheme == .dark ? LioTheme.jade : Color(red: 0, green: 0.4, blue: 0.44))
                .padding(.top, 14)
            } else {
                prose(paragraphs, lineLimit: nil)
                if profile != nil {
                    Text(language.text("Lio doesn’t use your profile details when answering.", "Lio 回答时不会使用你填写的个人资料。"))
                        .font(.footnote).foregroundStyle(LioGlassPalette.muted)
                        .padding(.top, 24)
                }
            }
        }
        .multilineTextAlignment(.leading)
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, 20).padding(.vertical, 18)
    }

    private func prose(_ paragraphs: [String], lineLimit: Int?) -> some View {
        VStack(alignment: .leading, spacing: 16) {
            if !paragraphs.isEmpty {
                Text(verbatim: paragraphs.joined(separator: "\n\n"))
                    .lioScaledFont(19).lineSpacing(2)
                    .lineLimit(lineLimit)
                    .truncationMode(.tail)
            }
            if let status {
                Text(verbatim: status).font(.subheadline)
            } else {
                switch state {
                case .loading:
                    ProgressView()
                case .failed:
                    Text(language.text("Couldn’t load your memories.", "暂时看不到你的记忆。"))
                        .accessibilityIdentifier("lio.me.understanding.failed")
                case .loaded(_, false):
                    Text(language.text("Only part of your memory list has loaded.", "这里只显示了部分记忆。"))
                case .loaded(_, true):
                    if paragraphs.isEmpty {
                        Text(language.text("No personal memories to show yet.", "暂无可展示的本人记忆。"))
                            .accessibilityIdentifier("lio.me.understanding.empty")
                    }
                }
            }
        }
        .foregroundStyle(LioTheme.ink)
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}
#endif
