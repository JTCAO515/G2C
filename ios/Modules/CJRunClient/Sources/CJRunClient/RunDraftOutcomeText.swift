import SwiftUI

public enum RunReadableTextStyle: Sendable, Equatable { case body, bodyMedium, caption, footnote, subheadlineSemibold, headline, displayTitle, displayTitle2, displayHeadline }

/// Byte-exact render cache key shared by `RunReadableText` and `RunSelectableText` to avoid
/// redundant UIKit / TextKit relayouts when SwiftUI re-evaluates unchanged text views.
struct RunReadableTextRenderState: Equatable {
    let text: String
    let style: RunReadableTextStyle
    let color: Color?
    let lineSpacing: CGFloat
    let size: DynamicTypeSize
    let colorScheme: ColorScheme

    static func == (lhs: Self, rhs: Self) -> Bool {
        lhs.style == rhs.style
            && lhs.color == rhs.color
            && lhs.lineSpacing == rhs.lineSpacing
            && lhs.size == rhs.size
            && lhs.colorScheme == rhs.colorScheme
            && lhs.text.utf8.elementsEqual(rhs.text.utf8)
    }
}

struct RunSelectableTextRenderState: Equatable {
    let text: String
    let color: Color?
    let size: DynamicTypeSize
    let colorScheme: ColorScheme

    static func == (lhs: Self, rhs: Self) -> Bool {
        lhs.color == rhs.color
            && lhs.size == rhs.size
            && lhs.colorScheme == rhs.colorScheme
            && lhs.text.utf8.elementsEqual(rhs.text.utf8)
    }
}

#if os(iOS)
import UIKit

/// Multiline UIKit measurement avoids the reproducible SwiftUI Text clipping
/// at the largest accessibility size. The font follows the SwiftUI environment;
/// there is no size cap, alternate accessibility text or filtered audit result.
public struct RunReadableText: UIViewRepresentable {
    public final class Coordinator {
        var rendered: RunReadableTextRenderState?
    }

    let text: String
    let style: RunReadableTextStyle
    let color: Color?
    let lineSpacing: CGFloat
    public init(text: String, style: RunReadableTextStyle = .body, color: Color? = nil, lineSpacing: CGFloat = 0) {
        self.text = text; self.style = style; self.color = color; self.lineSpacing = lineSpacing
    }
    @Environment(\.dynamicTypeSize) private var size
    @Environment(\.colorScheme) private var colorScheme

    public func makeCoordinator() -> Coordinator { Coordinator() }

    public func makeUIView(context: Context) -> UILabel {
        let label = UILabel()
        label.numberOfLines = 0
        label.lineBreakMode = .byWordWrapping
        label.textColor = .label
        label.adjustsFontForContentSizeCategory = true
        label.setContentCompressionResistancePriority(.required, for: .vertical)
        return label
    }
    public func updateUIView(_ label: UILabel, context: Context) {
        let next = RunReadableTextRenderState(
            text: text, style: style, color: color, lineSpacing: lineSpacing, size: size, colorScheme: colorScheme
        )
        let previous = context.coordinator.rendered
        guard previous != next else { return }
        context.coordinator.rendered = next

        if previous == nil || previous?.style != style || previous?.size != size {
            let textStyle: UIFont.TextStyle
            switch style {
            case .body, .bodyMedium: textStyle = .body
            case .caption: textStyle = .caption1
            case .footnote: textStyle = .footnote
            case .subheadlineSemibold: textStyle = .subheadline
            case .headline, .displayHeadline: textStyle = .headline
            case .displayTitle: textStyle = .title1
            case .displayTitle2: textStyle = .title2
            }
            let preferred = UIFont.preferredFont(forTextStyle: textStyle,
                compatibleWith: UITraitCollection(preferredContentSizeCategory: UIContentSizeCategory(size)))
            let descriptor: UIFontDescriptor
            switch style {
            case .displayTitle, .subheadlineSemibold:
                descriptor = preferred.fontDescriptor.addingAttributes([.traits: [UIFontDescriptor.TraitKey.weight: UIFont.Weight.semibold]])
            case .bodyMedium:
                descriptor = preferred.fontDescriptor.addingAttributes([.traits: [UIFontDescriptor.TraitKey.weight: UIFont.Weight.medium]])
            default:
                descriptor = preferred.fontDescriptor
            }
            if (style == .displayTitle || style == .displayTitle2 || style == .displayHeadline), let serif = descriptor.withDesign(.serif) {
                label.font = UIFont(descriptor: serif, size: preferred.pointSize)
            } else if style == .displayTitle || style == .subheadlineSemibold || style == .bodyMedium {
                label.font = UIFont(descriptor: descriptor, size: preferred.pointSize)
            } else {
                // UIKit retains its preferred font when the requested family has no serif design.
                label.font = preferred
            }
        }
        if previous == nil || previous?.color != color || previous?.colorScheme != colorScheme {
            if let color { label.textColor = UIColor(color) }
            else { label.textColor = .label }
        }
        if previous == nil || previous?.lineSpacing != lineSpacing || previous?.text.utf8.elementsEqual(text.utf8) != true {
            if lineSpacing == 0 {
                label.text = text
            } else {
                let paragraph = NSMutableParagraphStyle()
                paragraph.lineSpacing = lineSpacing
                label.attributedText = NSAttributedString(string: text, attributes: [.paragraphStyle: paragraph])
            }
        }
    }
    public func sizeThatFits(_ proposal: ProposedViewSize, uiView: UILabel, context: Context) -> CGSize? {
        guard let width = proposal.width, width.isFinite, width > 0 else { return nil }
        return uiView.sizeThatFits(CGSize(width: width, height: .greatestFiniteMagnitude))
    }
    public static func dismantleUIView(_ uiView: UILabel, coordinator: Coordinator) {
        uiView.text = nil
        coordinator.rendered = nil
    }
}

public struct RunSelectableText: UIViewRepresentable {
    public final class Coordinator {
        var rendered: RunSelectableTextRenderState?
    }

    let text: String
    let minimumHeight: CGFloat
    let color: Color?
    let fitsContentWidth: Bool
    public init(text: String, minimumHeight: CGFloat = 0, color: Color? = nil, fitsContentWidth: Bool = false) {
        self.text = text; self.minimumHeight = minimumHeight; self.color = color; self.fitsContentWidth = fitsContentWidth
    }
    @Environment(\.dynamicTypeSize) private var size
    @Environment(\.colorScheme) private var colorScheme

    public func makeCoordinator() -> Coordinator { Coordinator() }

    public func makeUIView(context: Context) -> UITextView {
        let view = UITextView()
        view.isEditable = false; view.isSelectable = true; view.isScrollEnabled = false
        view.dataDetectorTypes = []; view.backgroundColor = .clear; view.textColor = .label
        view.textContainerInset = .zero; view.textContainer.lineFragmentPadding = 0
        view.adjustsFontForContentSizeCategory = true
        view.setContentCompressionResistancePriority(.required, for: .vertical)
        return view
    }
    public func updateUIView(_ view: UITextView, context: Context) {
        let next = RunSelectableTextRenderState(text: text, color: color, size: size, colorScheme: colorScheme)
        let previous = context.coordinator.rendered
        guard previous != next else { return }
        context.coordinator.rendered = next

        if previous == nil || previous?.text.utf8.elementsEqual(text.utf8) != true {
            if view.text?.utf8.elementsEqual(text.utf8) != true { view.text = text }
        }
        if previous == nil || previous?.color != color || previous?.colorScheme != colorScheme {
            let resolvedColor = color.map(UIColor.init) ?? .label
            if view.textColor != resolvedColor { view.textColor = resolvedColor }
        }
        if previous == nil || previous?.size != size {
            let resolvedFont = UIFont.preferredFont(forTextStyle: .body,
                compatibleWith: UITraitCollection(preferredContentSizeCategory: UIContentSizeCategory(size)))
            if view.font != resolvedFont { view.font = resolvedFont }
        }
    }
    public func sizeThatFits(_ proposal: ProposedViewSize, uiView: UITextView, context: Context) -> CGSize? {
        guard let width = proposal.width, width.isFinite, width > 0 else { return nil }
        let fittingWidth: CGFloat
        if fitsContentWidth {
            let bounds = uiView.attributedText.boundingRect(with: CGSize(width: width, height: .greatestFiniteMagnitude),
                                                           options: [.usesLineFragmentOrigin, .usesFontLeading], context: nil)
            fittingWidth = max(1, min(width, ceil(bounds.width)))
        } else {
            fittingWidth = width
        }
        let measured = uiView.sizeThatFits(CGSize(width: fittingWidth, height: .greatestFiniteMagnitude))
        return CGSize(width: measured.width, height: max(minimumHeight, measured.height))
    }
    public static func dismantleUIView(_ uiView: UITextView, coordinator: Coordinator) {
        uiView.text = nil
        coordinator.rendered = nil
    }
}
#else
public struct RunReadableText: View {
    let text: String
    let style: RunReadableTextStyle
    let color: Color?
    let lineSpacing: CGFloat
    public init(text: String, style: RunReadableTextStyle = .body, color: Color? = nil, lineSpacing: CGFloat = 0) {
        self.text = text; self.style = style; self.color = color; self.lineSpacing = lineSpacing
    }
    private var font: Font {
        switch style {
        case .body: .body
        case .bodyMedium: .body.weight(.medium)
        case .caption: .caption
        case .footnote: .footnote
        case .subheadlineSemibold: .subheadline.weight(.semibold)
        case .headline: .headline
        case .displayTitle: .system(.title, design: .serif).weight(.semibold)
        case .displayTitle2: .system(.title2, design: .serif)
        case .displayHeadline: .system(.headline, design: .serif)
        }
    }
    private var label: some View { Text(text).font(font).lineSpacing(lineSpacing).fixedSize(horizontal: false, vertical: true) }
    @ViewBuilder public var body: some View {
        if let color { label.foregroundStyle(color) }
        else { label }
    }
}
public struct RunSelectableText: View {
    let text: String
    let minimumHeight: CGFloat
    let color: Color?
    let fitsContentWidth: Bool
    public init(text: String, minimumHeight: CGFloat = 0, color: Color? = nil, fitsContentWidth: Bool = false) {
        self.text = text; self.minimumHeight = minimumHeight; self.color = color; self.fitsContentWidth = fitsContentWidth
    }
    private var content: some View { Text(text).textSelection(.enabled).fixedSize(horizontal: false, vertical: true).frame(minHeight: minimumHeight) }
    @ViewBuilder public var body: some View {
        if let color { content.foregroundStyle(color) }
        else { content }
    }
}
#endif
