enum LioTripCanvasCopy {
    static func askLio(_ language: LioLanguage) -> String {
        language.text("Ask Lio to change this", "让 Lio 改这里")
    }

    static func changePrefix(day: Int?, name: String, language: LioLanguage) -> String {
        if let day {
            return language.text("Change \(name) on day \(day): ", "改一下第 \(day) 天的\(name)：")
        }
        return language.text("Change \(name) in Want to go: ", "改一下我想去的\(name)：")
    }

    static func prefill(_ prefix: String, keeping draft: String) -> String {
        draft.hasPrefix(prefix) ? draft : prefix + draft
    }

    static func mapPlaceholder(_ language: LioLanguage) -> String {
        language.text("When the map is available, it will follow the stop you scroll to.",
                      "地图接入后，会跟随时间线滚到的站点。")
    }

    static func markArrival(_ language: LioLanguage) -> String {
        language.text("I’m here", "我到了")
    }

    static func arrived(_ language: LioLanguage) -> String {
        language.text("Been here", "到此")
    }

    static func stampProblem(_ language: LioLanguage) -> String {
        language.text("Arrival stamps are unavailable on this phone right now.", "这台手机上的到达印暂时打不开。")
    }
}
