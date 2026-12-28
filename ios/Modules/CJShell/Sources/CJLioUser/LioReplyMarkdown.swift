import CJMessageHTTP
import Foundation
import SwiftUI

/// Centralized external link safety gate for chat Markdown rendering (P1-07).
/// Prevents arbitrary or prompt-injected Markdown URLs from rendering as tappable links or
/// jumping directly to external Safari via `.systemAction`.
enum LioExternalLinkGate {
    enum OpenDecision: Equatable, Sendable {
        case blocked
        case confirmInApp(url: URL, host: String)
    }

    /// Official mainland China travel, weather, transit, immigration, and attraction domains.
    private static let baseTrustedOfficialDomains: Set<String> = [
        "weather.com.cn",
        "dpm.org.cn",
        "chnmuseum.cn",
        "12306.cn",
        "nia.gov.cn",
        "shanghaimuseum.net",
        "pgm.org.cn",
        "sxhm.com",
        "bmy.com.cn",
        "cdmuseum.com",
        "beilin-museum.com",
        "go2china.space",
    ]

    private static let trustedOfficialDomains: Set<String> = {
        var domains = baseTrustedOfficialDomains
        for rule in LioAttractionBookingRule.all {
            if let host = normalizedHost(rule.officialChannel.url) {
                domains.insert(host)
            }
            for url in rule.sources {
                if let host = normalizedHost(url) {
                    domains.insert(host)
                }
            }
        }
        return domains
    }()

    static func normalizedHost(_ url: URL) -> String? {
        guard let raw = url.host?.trimmingCharacters(in: .whitespacesAndNewlines), !raw.isEmpty else {
            return nil
        }
        let host = raw.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: "."))
        return host.isEmpty ? nil : host
    }

    static func normalizedURLString(_ url: URL) -> String? {
        guard let scheme = url.scheme?.lowercased(), scheme == "https",
              url.user == nil, url.password == nil,
              LioInAppSafariValidation.isAllowedURL(url),
              LioPublicDisplay.permitsSource(url),
              let host = normalizedHost(url) else {
            return nil
        }
        var components = URLComponents(url: url, resolvingAgainstBaseURL: false)
        components?.scheme = "https"
        components?.host = host
        components?.fragment = nil
        return components?.url?.absoluteString
    }

    static func isTrustedOfficialHost(_ host: String) -> Bool {
        let lower = host.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: "."))
        guard !lower.isEmpty else { return false }
        for domain in trustedOfficialDomains {
            if lower == domain || lower.hasSuffix("." + domain) {
                return true
            }
        }
        return false
    }

    /// Returns true ONLY when `url` is a safe HTTPS URL passing `LioPublicDisplay.permitsSource` AND:
    /// - if `allowedSourceURLs` is supplied: exact normalized match against server-verified `turn.sources`;
    /// - otherwise: host strictly matches `trustedOfficialDomains`.
    static func isAllowedMarkdownLink(_ url: URL, allowedSourceURLs: Set<URL>? = nil) -> Bool {
        guard let normalized = normalizedURLString(url), let host = normalizedHost(url) else {
            return false
        }
        if let allowedSourceURLs {
            let normalizedAllowed = Set(allowedSourceURLs.compactMap(normalizedURLString))
            return normalizedAllowed.contains(normalized)
        }
        return isTrustedOfficialHost(host)
    }

    /// Evaluates a tapped URL in chat Markdown: never returns `.systemAction`; either blocks or requires
    /// explicit domain confirmation before opening inside `LioInAppSafariPresentation`.
    static func openDecision(for url: URL, allowedSourceURLs: Set<URL>? = nil) -> OpenDecision {
        guard isAllowedMarkdownLink(url, allowedSourceURLs: allowedSourceURLs),
              let host = normalizedHost(url) else {
            return .blocked
        }
        return .confirmInApp(url: url, host: host)
    }
}

enum LioReplyMarkdown {
    private static let dayHeadingRegex = try! NSRegularExpression(
        pattern: #"^(?:Day [0-9]{1,2}|第[0-9一二三四五六七八九十]{1,3}天)[ \t]*[:：–—]"#,
        options: [.caseInsensitive]
    )

    /// `places` (LIO-answer-rich.1, #1991) are words of `source` the server named as places: each becomes a link that
    /// only this call can make (a fresh nonce in its scheme; see `LioPlaceLinkMarker`). Every other `g2c-place` link,
    /// such as one the model wrote, is removed along with any external URL failing `LioExternalLinkGate`.
    static func render(_ source: String, places: [LioPlaceSpan] = [], allowedSourceURLs: Set<URL>? = nil) -> AttributedString? {
        guard LioPublicDisplay.permitsText(source) else { return nil }
        let marker = places.isEmpty ? nil : LioPlaceLinkMarker()
        let marked = marker?.mark(source, spans: places)
        let options = AttributedString.MarkdownParsingOptions(interpretedSyntax: .full)
        guard let parsed = try? AttributedString(markdown: marked?.text ?? source, options: options) else { return nil }
        let sectionHeadings = headingParagraphs(in: parsed)

        // SwiftUI Text handles inline attributes. Add the spacing, markers and
        // fonts for block attributes explicitly, keeping one selectable reply.
        var answer = AttributedString()
        var lastBlock: Int?
        var startedListItems: Set<Int> = []
        for run in parsed.runs {
            let components = run.presentationIntent?.components ?? []
            let block = components.first
            let items = components.filter {
                if case .listItem = $0.kind { return true }
                return false
            }
            let item = items.first
            if block?.identity != lastBlock {
                if !answer.characters.isEmpty {
                    answer += AttributedString(item == nil ? "\n\n" : "\n")
                }
                if let item, case .listItem(let ordinal) = item.kind {
                    let indent = String(repeating: "  ", count: items.count - 1)
                    if startedListItems.insert(item.identity).inserted {
                        let list = components.drop(while: { $0.identity != item.identity }).dropFirst().first
                        if case .orderedList? = list?.kind {
                            answer += AttributedString(indent + "\(ordinal). ")
                        } else {
                            answer += AttributedString(indent + "• ")
                        }
                    } else {
                        answer += AttributedString(indent + "  ")
                    }
                }
                lastBlock = block?.identity
            }

            var text = AttributedString(parsed[run.range])
            text.presentationIntent = nil
            if case .header(let level)? = block?.kind {
                text.font = (level == 1 ? Font.title2 : Font.title3).weight(.semibold)
            } else if let block, sectionHeadings.contains(block.identity) {
                text.font = Font.title3.weight(.semibold)
            }
            if let url = run.link,
               !LioExternalLinkGate.isAllowedMarkdownLink(url, allowedSourceURLs: allowedSourceURLs) {
                text.link = nil
            }
            answer += text
        }
        // The links of the places the server named are made last, on the parsed text: the only `g2c-place` links.
        if let marker, let marked { answer = marker.link(answer, words: marked.words) }
        guard LioPublicDisplay.permitsText(String(answer.characters)) else { return nil }
        return answer
    }

    private static func headingParagraphs(in answer: AttributedString) -> Set<Int> {
        let blocks = Dictionary(grouping: answer.runs) { $0.presentationIntent?.components.first?.identity }
        return Set(blocks.compactMap { identity, runs in
            guard let identity, let first = runs.first, let last = runs.last,
                  let components = first.presentationIntent?.components, components.count == 1,
                  case .paragraph? = components.first?.kind
            else { return nil }
            let text = String(answer[first.range.lowerBound..<last.range.upperBound].characters)
                .trimmingCharacters(in: .whitespacesAndNewlines)
            guard !text.isEmpty, text.count <= 90, !text.contains("•"), !text.contains("\n") else { return nil }
            let bold = runs.allSatisfy { $0.inlinePresentationIntent?.contains(.stronglyEmphasized) == true }
            let range = NSRange(text.startIndex..<text.endIndex, in: text)
            let day = dayHeadingRegex.firstMatch(in: text, range: range) != nil
            return bold || day ? identity : nil
        })
    }
}
