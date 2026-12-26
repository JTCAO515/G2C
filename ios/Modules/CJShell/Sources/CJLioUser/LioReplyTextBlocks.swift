import Foundation
import SwiftUI

/// Layout the existing Markdown result with one text style per native Text view.
/// Inline emphasis, links and list indentation stay in the attributed content.
struct LioReplyTextBlock: Equatable {
    var text: AttributedString
    let font: Font?
    let leadingSeparator: String

    init(text: AttributedString, font: Font?, leadingSeparator: String = "") {
        self.text = text
        self.font = font
        self.leadingSeparator = leadingSeparator
    }

    static func make(from rendered: AttributedString) -> [Self] {
        var blocks: [Self] = []
        for run in rendered.runs {
            var text = AttributedString(rendered[run.range])
            text.font = nil
            if let last = blocks.last, last.font == run.font {
                blocks[blocks.count - 1].text += text
            } else {
                blocks.append(Self(text: text, font: run.font))
            }
        }
        var result: [Self] = []
        var separator = ""
        for block in blocks {
            var block = block
            while block.text.characters.first == "\n" {
                separator += "\n"
                block.text.removeSubrange(block.text.startIndex..<block.text.characters.index(after: block.text.startIndex))
            }
            if block.text.characters.isEmpty { continue }
            var trailing = ""
            while block.text.characters.last == "\n" {
                trailing += "\n"
                block.text.removeSubrange(block.text.characters.index(before: block.text.endIndex)..<block.text.endIndex)
            }
            result.append(Self(text: block.text, font: block.font, leadingSeparator: separator))
            separator = trailing
        }
        if !separator.isEmpty, !result.isEmpty {
            result[result.count - 1].text += AttributedString(separator)
        }
        return result
    }
}

/// Presentation-scoped main-actor cache of parsed Markdown reply blocks so exploration segments
/// and notices do not re-run CommonMark parsing and display-guard checks on every parent re-render.
/// Intentionally NOT a process-wide singleton: each `LioHome` presentation owns its own instance
/// via `@State` + Environment and resets it on disappear, preventing any cross-account plaintext retention.
@MainActor final class LioReplyMarkdownBlockCache {
    private enum Entry {
        case rendered([LioReplyTextBlock])
        case rejected
    }

    private let capacity: Int
    private var entries: [String: Entry] = [:]
    private var order: [String] = []
    private(set) var parseCount = 0
    private(set) var hitCount = 0
    var entryCount: Int { entries.count }

    init(capacity: Int = 128) {
        self.capacity = max(1, capacity)
    }

    func blocks(for source: String) -> [LioReplyTextBlock]? {
        if let cached = entries[source] {
            hitCount += 1
            switch cached {
            case .rendered(let blocks): return blocks
            case .rejected: return nil
            }
        }
        parseCount += 1
        let parsed = LioReplyMarkdown.render(source).map(LioReplyTextBlock.make(from:))
        if entries.count >= capacity, let oldest = order.first {
            order.removeFirst()
            entries.removeValue(forKey: oldest)
        }
        entries[source] = parsed.map(Entry.rendered) ?? .rejected
        order.append(source)
        return parsed
    }

    func reset() {
        entries.removeAll(keepingCapacity: false)
        order.removeAll(keepingCapacity: false)
        parseCount = 0
        hitCount = 0
    }
}

extension EnvironmentValues {
    @Entry var lioReplyMarkdownBlockCache: LioReplyMarkdownBlockCache? = nil
}
