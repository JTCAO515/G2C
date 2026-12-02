enum LioTripNowCopy {
    static func kicker(time: String?, departureIn minutes: Int?, language: LioLanguage) -> String {
        let label = language.text("NEXT STOP", "下一站")
        if let minutes {
            if minutes == 0 { return label + language.text(" · Leave now", " · 现在出发") }
            return label + language.text(" · Leave in \(minutes) min", " · \(minutes) 分钟后出发")
        }
        return time.map { label + " · " + $0 } ?? label
    }

    static func driver(_ language: LioLanguage) -> String { language.text("Show the driver", "给司机看") }
    static func today(_ language: LioLanguage) -> String { language.text("See today", "查看今天") }
}
