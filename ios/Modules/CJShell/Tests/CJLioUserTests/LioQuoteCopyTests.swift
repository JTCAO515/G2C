import Testing
@testable import CJLioUser

struct LioQuoteCopyTests {
    @Test func truncatesAfterThe280thVisibleCharacter() {
        let source = String(repeating: "👨‍👩‍👦去e\u{301}。", count: 70)
        #expect(source.count == 280)
        #expect(LioQuoteCopy.excerpt("") == "")
        #expect(LioQuoteCopy.excerpt("你好，Lio！") == "你好，Lio！")
        #expect(LioQuoteCopy.excerpt(source) == source)
        #expect(LioQuoteCopy.excerpt(source + "🇨🇳") == source + "…")
    }
}
