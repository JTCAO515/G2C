enum LioShareCopy {
    static let poster = LioTripText(en: "Make a poster", zh: "生成海报")
    static let preview = LioTripText(en: "Trip poster preview", zh: "行程海报预览")
    static let failed = LioTripText(en: "Couldn’t make the poster.", zh: "暂时无法生成海报。")
    static let share = LioTripText(en: "Share", zh: "分享")
    static let illustrated = LioTripText(en: "Illustrated", zh: "插画款")
    static let map = LioTripText(en: "Map", zh: "地图款")
    static let type = LioTripText(en: "Typography", zh: "纯字款")
    static let china = LioTripText(en: "China", zh: "中国")
    static let plannedWithLio = LioTripText(en: "Planned with Lio", zh: "和 Lio 一起规划")
    static let quoteSignature = LioTripText(en: "Lio · Go2China", zh: "Lio · Go2China")
    static let quoteSeal = LioTripText(en: "Lio seal", zh: "Lio 印章")

    /// Count displayed characters so a combined emoji or accented letter stays intact.
    static func quoteExcerpt(_ text: String) -> String {
        let excerpt = text.prefix(280)
        return excerpt.endIndex == text.endIndex ? text : String(excerpt) + "…"
    }

    static func calendarDay(_ number: Int) -> LioTripText {
        .init(en: "DAY \(number)", zh: "第 \(number) 天")
    }

    static func moreDays(_ count: Int) -> LioTripText {
        .init(en: "+\(count) more days", zh: "另有 \(count) 天")
    }
}
