import Testing
@testable import CJLioUser

struct LioThinkingCopyTests {
    @Test(arguments: [
        (LioThinkingCategory.none, "Thinking…", "在想…", LioThinkingGaze.idle, nil),
        (.place, "Looking at the map…", "在看地图…", .left, "map"),
        (.weather, "Checking the weather for those days…", "看看那几天的天气…", .up, "cloud"),
        (.travelTime, "Working out travel times…", "在算路上要多久…", .right, "point.topleft.down.to.point.bottomright.curvepath"),
        (.memory, "Flipping through your passport…", "翻翻你的护照…", .down, "bookmark"),
        (.saving, "Stamping it…", "盖章中…", .closed, nil),
        (.planningDay(2), "Putting Day 2 together…", "在排第 2 天…", .idle, nil),
    ] as [(LioThinkingCategory, String, String, LioThinkingGaze, String?)])
    func categories(category: LioThinkingCategory, english: String, chinese: String,
                    gaze: LioThinkingGaze, symbol: String?) {
        let copy = LioThinkingCopy(category)
        #expect(copy.gaze == gaze)
        #expect(copy.symbol == symbol)
        #expect(copy.status(elapsed: 6, serverText: nil, language: .english) == .status(english))
        #expect(copy.status(elapsed: 6, serverText: " ", language: .chinese) == .status(chinese))
        #expect(copy.status(elapsed: 6, serverText: "Original phrase", language: .english) == .status("Original phrase"))
    }

    @Test func keepsLegacyTimingAndServerPriority() {
        let copy = LioThinkingCopy(.place)
        #expect(copy.status(elapsed: 0.29, serverText: nil, language: .english) == .hidden)
        #expect(copy.status(elapsed: 0.3, serverText: nil, language: .english) == .breathing)
        #expect(copy.status(elapsed: 5.99, serverText: "Original", language: .english) == .breathing)
        #expect(copy.status(elapsed: 15, serverText: nil, language: .english) == .status("This one is taking a little longer…"))
        #expect(copy.status(elapsed: 15, serverText: "Original", language: .english) == .status("Original"))
    }
}
