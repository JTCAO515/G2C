import Foundation
import SwiftUI

/// Verified source item rendered by `LioHarnessSourcesBadge`.
public struct LioHarnessSource: Identifiable, Equatable, Sendable {
    public let id: String
    public let title: String
    public let url: URL?
    public let hostLabel: String?

    public static func safeWebURL(_ url: URL?) -> URL? {
        guard let url,
              let scheme = url.scheme?.lowercased(),
              scheme == "https" || scheme == "http",
              let host = url.host,
              !host.isEmpty,
              url.user == nil,
              url.password == nil else {
            return nil
        }
        return url
    }

    public init(id: String, title: String, url: URL? = nil, hostLabel: String? = nil) {
        let safeURL = Self.safeWebURL(url)
        self.id = id
        self.title = title
        self.url = safeURL
        self.hostLabel = safeURL.flatMap { safe in
            hostLabel ?? safe.host?.replacingOccurrences(of: "www.", with: "")
        }
    }
}

extension LioHarnessSource {
    init(_ source: LioSource) {
        self.init(id: source.id, title: source.title, url: source.url)
    }
}

/// Lifecycle state for the Harness 2.0 thinking/tool execution status pill.
public enum LioHarnessPhase: Equatable, Sendable {
    case idle
    case working(label: String, symbol: String)
    case completed(sources: [LioHarnessSource])
}

/// Collapse/expand state for verified source badges beneath completed replies.
public struct LioHarnessSourcesState: Equatable, Sendable {
    public private(set) var isExpanded: Bool = false
    public let sources: [LioHarnessSource]

    public init(sources: [LioHarnessSource], isExpanded: Bool = false) {
        self.sources = sources
        self.isExpanded = sources.isEmpty ? false : isExpanded
    }

    public var hasSources: Bool { !sources.isEmpty }

    public mutating func toggle() {
        guard hasSources else { return }
        isExpanded.toggle()
    }

    public mutating func collapse() {
        isExpanded = false
    }
}

/// Pure presentation & accessibility rules for `LioHarnessStatusPill` and `LioHarnessSourcesBadge`.
public enum LioHarnessStatusPresentation {
    public static let statusPillIdentifier = "lio.harness.status"
    public static let sourcesToggleIdentifier = "lio.harness.sources.toggle"
    public static let sourcesListIdentifier = "lio.harness.sources.list"
    public static let transitionResponse: Double = 0.32
    public static let transitionDamping: Double = 0.80

    public static func sourceCountLabel(count: Int, language: LioLanguage) -> String {
        if count == 1 {
            return language.text("1 verified source", "1 条已核验来源")
        }
        return language.text("\(count) verified sources", "\(count) 条已核验来源")
    }

    public static func usesVariableColorSymbol(reduceMotion: Bool, isAppActive: Bool) -> Bool {
        !reduceMotion && isAppActive
    }

    public static func usesShimmer(reduceMotion: Bool, isAppActive: Bool) -> Bool {
        !reduceMotion && isAppActive
    }

    public static func transitionAnimation(reduceMotion: Bool) -> Animation? {
        LioTheme.Motion.animation(
            .spring(response: transitionResponse, dampingFraction: transitionDamping),
            reduceMotion: reduceMotion
        )
    }

    static func symbol(for category: LioThinkingCategory) -> String {
        LioThinkingCopy(category).symbol ?? "sparkles"
    }
}

#if os(iOS)
/// Breathing glass pill displayed while Harness 2.0 is thinking or calling tools
/// (checking maps, weather, hotels, travel times, or memories).
/// Degrades to a crisp static indicator under Reduce Motion.
struct LioHarnessStatusPill: View {
    let text: String
    let symbol: String?
    let animating: Bool

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.scenePhase) private var scenePhase

    private var activeMotion: Bool {
        animating && LioHarnessStatusPresentation.usesVariableColorSymbol(
            reduceMotion: reduceMotion,
            isAppActive: scenePhase == .active
        )
    }

    private var shimmerActive: Bool {
        animating && LioHarnessStatusPresentation.usesShimmer(
            reduceMotion: reduceMotion,
            isAppActive: scenePhase == .active
        )
    }

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: 18, style: .continuous)
        HStack(spacing: LioTheme.Spacing.xs) {
            if let symbol {
                symbolIcon(symbol)
            }
            LioShimmerText(text: text, animating: shimmerActive)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.horizontal, LioTheme.Spacing.sm)
        .padding(.vertical, 5)
        .background {
            shape.fill(LioElevatedCardPalette.fillColor(for: colorScheme, reduceTransparency: reduceTransparency))
        }
        .overlay {
            shape.strokeBorder(
                reduceTransparency
                    ? AnyShapeStyle(LioElevatedCardPalette.solidBorderColor(for: colorScheme))
                    : AnyShapeStyle(
                        LinearGradient(
                            colors: [
                                LioElevatedCardPalette.rimTopColor(for: colorScheme),
                                LioElevatedCardPalette.rimBottomColor(for: colorScheme)
                            ],
                            startPoint: .top,
                            endPoint: .bottom
                        )
                    ),
                lineWidth: reduceTransparency
                    ? LioElevatedCardPalette.solidBorderWidth
                    : LioElevatedCardPalette.rimWidth
            )
            .allowsHitTesting(false)
            .accessibilityHidden(true)
        }
        .animation(LioHarnessStatusPresentation.transitionAnimation(reduceMotion: reduceMotion), value: text)
    }

    @ViewBuilder
    private func symbolIcon(_ name: String) -> some View {
        let image = Image(systemName: name)
            .font(.footnote.weight(.semibold))
            .foregroundStyle(LioTheme.vermilion)
            .accessibilityHidden(true)
        if activeMotion {
            image.symbolEffect(.variableColor.iterative.reversing, options: .repeating)
        } else {
            image
        }
    }
}

/// Minimal collapsible verified-sources badge shown after a Harness 2.0 reply finishes.
/// Tapping expands or collapses the underlying `LioHarnessSource` list smoothly.
struct LioHarnessSourcesBadge: View {
    let sources: [LioHarnessSource]
    let language: LioLanguage

    @State private var expanded = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.lioHaptics) private var haptics

    init(sources: [LioHarnessSource], language: LioLanguage) {
        self.sources = sources
        self.language = language
    }

    init(sources: [LioSource], language: LioLanguage) {
        self.init(sources: sources.map(LioHarnessSource.init), language: language)
    }

    var body: some View {
        if !sources.isEmpty {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Button {
                    haptics.play(.selection)
                    withAnimation(LioHarnessStatusPresentation.transitionAnimation(reduceMotion: reduceMotion)) {
                        expanded.toggle()
                    }
                } label: {
                    HStack(spacing: LioTheme.Spacing.xs) {
                        Image(systemName: "checkmark.seal.fill")
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(LioTheme.jade)
                            .accessibilityHidden(true)
                        Text(LioHarnessStatusPresentation.sourceCountLabel(count: sources.count, language: language))
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(LioTheme.ink)
                            .lioNumericStyle(value: sources.count)
                        Image(systemName: "chevron.down")
                            .font(.caption2.weight(.semibold))
                            .foregroundStyle(LioTheme.inkSecondary)
                            .rotationEffect(.degrees(expanded ? 180 : 0))
                            .accessibilityHidden(true)
                    }
                    .padding(.horizontal, LioTheme.Spacing.sm)
                    .frame(minHeight: 44)
                    .lioElevatedCard(RoundedRectangle(cornerRadius: 22, style: .continuous))
                    .contentShape(RoundedRectangle(cornerRadius: 22, style: .continuous))
                }
                .buttonStyle(.lioPressableCard)
                .accessibilityLabel(LioHarnessStatusPresentation.sourceCountLabel(count: sources.count, language: language))
                .accessibilityValue(expanded
                    ? language.text("Expanded", "已展开")
                    : language.text("Collapsed", "已收起"))
                .accessibilityHint(expanded
                    ? language.text("Double tap to hide sources", "轻点两下收起来源")
                    : language.text("Double tap to view verified sources", "轻点两下查看已核验来源"))
                .accessibilityIdentifier(LioHarnessStatusPresentation.sourcesToggleIdentifier)

                if expanded {
                    VStack(alignment: .leading, spacing: 0) {
                        ForEach(Array(sources.enumerated()), id: \.element.id) { index, source in
                            sourceRow(source)
                            if index < sources.count - 1 {
                                Divider()
                                    .overlay(LioTheme.hairline)
                                    .padding(.leading, LioTheme.Spacing.md)
                            }
                        }
                    }
                    .lioElevatedCard(cornerRadius: LioTheme.Radius.small)
                    .transition(reduceMotion ? .opacity : .opacity.combined(with: .move(edge: .top)))
                    .accessibilityElement(children: .contain)
                    .accessibilityIdentifier(LioHarnessStatusPresentation.sourcesListIdentifier)
                }
            }
        }
    }

    @ViewBuilder
    private func sourceRow(_ source: LioHarnessSource) -> some View {
        let safeURL = LioHarnessSource.safeWebURL(source.url)
        let content = HStack(alignment: .center, spacing: LioTheme.Spacing.sm) {
            Image(systemName: safeURL == nil ? "doc.text" : "link")
                .font(.footnote.weight(.medium))
                .foregroundStyle(safeURL == nil ? LioTheme.inkSecondary : LioTheme.porcelain)
                .frame(width: 20)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(verbatim: source.title)
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(safeURL == nil ? LioTheme.ink : LioTheme.porcelain)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                if safeURL != nil, let hostLabel = source.hostLabel, !hostLabel.isEmpty {
                    Text(verbatim: hostLabel)
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            Spacer(minLength: LioTheme.Spacing.xs)
            if safeURL != nil {
                Image(systemName: "arrow.up.right")
                    .font(.caption2.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityHidden(true)
            }
        }
        .padding(.horizontal, LioTheme.Spacing.md)
        .padding(.vertical, LioTheme.Spacing.xs)
        .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
        .contentShape(Rectangle())

        if let url = safeURL {
            Link(destination: url) { content }
                .buttonStyle(.plain)
                .lioExternalLink()
        } else {
            content
        }
    }
}
#endif
