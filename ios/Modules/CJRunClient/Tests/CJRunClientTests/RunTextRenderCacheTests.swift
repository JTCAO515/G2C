import SwiftUI
import Testing
@testable import CJRunClient

struct RunTextRenderCacheTests {
    @Test func readableRenderStateDistinguishesStyleColorSpacingTypeSizeSchemeAndExactUTF8() {
        let base = RunReadableTextRenderState(
            text: "Hello 北京",
            style: .body,
            color: .primary,
            lineSpacing: 4,
            size: .large,
            colorScheme: .light
        )
        let same = RunReadableTextRenderState(
            text: "Hello 北京",
            style: .body,
            color: .primary,
            lineSpacing: 4,
            size: .large,
            colorScheme: .light
        )
        #expect(base == same)
        #expect(base != RunReadableTextRenderState(text: "Hello 上海", style: .body, color: .primary, lineSpacing: 4, size: .large, colorScheme: .light))
        #expect(base != RunReadableTextRenderState(text: "Hello 北京", style: .headline, color: .primary, lineSpacing: 4, size: .large, colorScheme: .light))
        #expect(base != RunReadableTextRenderState(text: "Hello 北京", style: .body, color: .secondary, lineSpacing: 4, size: .large, colorScheme: .light))
        #expect(base != RunReadableTextRenderState(text: "Hello 北京", style: .body, color: nil, lineSpacing: 4, size: .large, colorScheme: .light))
        #expect(base != RunReadableTextRenderState(text: "Hello 北京", style: .body, color: .primary, lineSpacing: 0, size: .large, colorScheme: .light))
        #expect(base != RunReadableTextRenderState(text: "Hello 北京", style: .body, color: .primary, lineSpacing: 4, size: .accessibility3, colorScheme: .light))
        #expect(base != RunReadableTextRenderState(text: "Hello 北京", style: .body, color: .primary, lineSpacing: 4, size: .large, colorScheme: .dark))

        // Canonical Unicode equivalents with distinct UTF-8 bytes must not be collapsed.
        let precomposed = RunReadableTextRenderState(text: "\u{00E9}", style: .body, color: nil, lineSpacing: 0, size: .large, colorScheme: .light)
        let decomposed = RunReadableTextRenderState(text: "e\u{0301}", style: .body, color: nil, lineSpacing: 0, size: .large, colorScheme: .light)
        #expect(precomposed != decomposed)
    }

    @Test func selectableRenderStateDistinguishesExactUTF8ColorTypeSizeAndScheme() {
        let base = RunSelectableTextRenderState(text: "Ask Lio", color: .primary, size: .large, colorScheme: .light)
        let same = RunSelectableTextRenderState(text: "Ask Lio", color: .primary, size: .large, colorScheme: .light)
        #expect(base == same)
        #expect(base != RunSelectableTextRenderState(text: "Ask Lio!", color: .primary, size: .large, colorScheme: .light))
        #expect(base != RunSelectableTextRenderState(text: "Ask Lio", color: nil, size: .large, colorScheme: .light))
        #expect(base != RunSelectableTextRenderState(text: "Ask Lio", color: .primary, size: .xxLarge, colorScheme: .light))
        #expect(base != RunSelectableTextRenderState(text: "Ask Lio", color: .primary, size: .large, colorScheme: .dark))

        let crlf = RunSelectableTextRenderState(text: "a\r\nb", color: nil, size: .large, colorScheme: .light)
        let lf = RunSelectableTextRenderState(text: "a\nb", color: nil, size: .large, colorScheme: .light)
        #expect(crlf != lf)
    }
}
