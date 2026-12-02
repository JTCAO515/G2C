// Generated simulator acceptance project only. No service or model calls.
#if DEBUG && G2C_LIO_APP && targetEnvironment(simulator)
private struct LioQuestionPagerFixture: View {
    let language: LioLanguage
    @State private var draft: LioQuestionDraft
    @State private var sent = ""
    @State private var count = 0

    init(language: LioLanguage) {
        self.language = language
        func option(_ id: String, _ english: String, _ chinese: String, _ englishSend: String, _ chineseSend: String) -> LioQuestionOption {
            LioQuestionOption(id: id, displayText: language.text(english, chinese),
                              sendText: language.text(englishSend, chineseSend))
        }
        _draft = State(initialValue: LioQuestionDraft(messageID: "pager-sample", questions: [
            .init(id: "interests", question: language.text("Which experiences appeal to you?", "你喜欢哪些体验？"), multiple: true,
                  options: [option("interests.history", "History", "历史文化", "Interests: History", "兴趣：历史文化"),
                            option("interests.food", "Local food", "当地美食", "Interests: Food", "兴趣：当地美食"),
                            option("interests.nature", "Nature", "自然风光", "Interests: Nature", "兴趣：自然风光")]),
            .init(id: "pace", question: language.text("What travel pace do you prefer?", "你喜欢什么旅行节奏？"), multiple: false,
                  options: [option("pace.relaxed", "Relaxed", "轻松", "Pace: Relaxed", "节奏：轻松"),
                            option("pace.moderate", "Moderate", "适中", "Pace: Moderate", "节奏：适中"),
                            option("pace.packed", "Packed", "紧凑", "Pace: Packed", "节奏：紧凑")]),
            .init(id: "city", question: language.text("Which city would you like to explore?", "你想探索哪座城市？"), multiple: false,
                  options: [option("city.beijing", "Beijing", "北京", "City: Beijing", "城市：北京"),
                            option("city.shanghai", "Shanghai", "上海", "City: Shanghai", "城市：上海"),
                            option("city.chengdu", "Chengdu", "成都", "City: Chengdu", "城市：成都")])
        ]))
    }

    var body: some View {
        let flags = LioRedesignFlags(info: ProcessInfo.processInfo.arguments.contains("--lio-question-cards-on")
                                    ? [LioRedesignFlags.Flag.questionCards.rawValue: "YES"] : [:])
        let presentation = LioExplorationPresentation(segments: [], profile: [], notices: [], exits: [
            .init(id: "plan_now",
                  displayText: language.text("Make a plan now", "直接出方案"),
                  sendText: language.text("Please make a plan now.", "直接给我一个方案。"))
        ], answer: "")
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                LioExplorationReplyView(presentation: presentation, questions: $draft, language: language,
                                        canSend: count == 0, redesignFlags: flags) { reply in
                    sent = reply
                    count += 1
                }
                Text(String(count)).accessibilityIdentifier("fixture.pager.send-count")
                Text(sent).accessibilityIdentifier("fixture.pager.sent")
            }
            .padding(LioTheme.Spacing.md)
        }
        .foregroundStyle(LioTheme.ink)
        .background(LioTheme.paper)
        .preferredColorScheme(UserDefaults.standard.string(forKey: "lio.ui.appearance.v1") == "dark" ? .dark : .light)
    }
}
#endif
