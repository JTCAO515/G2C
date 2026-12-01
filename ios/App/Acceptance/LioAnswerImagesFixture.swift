// Generated simulator acceptance project only. Artwork uses the manifest's test swatch.
#if DEBUG && G2C_LIO_APP && targetEnvironment(simulator)
private struct LioAnswerImagesFixture: View {
    let language: LioLanguage
    private let repository = LioPlaceRepository.samples

    var body: some View {
        let enabled = ProcessInfo.processInfo.arguments.contains("--lio-place-images-on")
        let flags = LioRedesignFlags(info: enabled ? [LioRedesignFlags.Flag.placeImages.rawValue: "YES"] : [:])
        let spans = [
            LioPlaceSpan(start: 0, end: 4, placeID: "pl_bj_gugong"),
            LioPlaceSpan(start: 7, end: 10, placeID: "pl_bj_jingshan")
        ]
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                Text(language.text("Explore the Palace Museum and nearby Jingshan Park.",
                                   "可以看看故宫博物院和附近的景山公园。"))
                    .accessibilityIdentifier("fixture.answer.text")
                if flags[.placeImages] {
                    LioAnswerPlaceCards(spans: spans, language: language, animateImages: true, repository: repository,
                                       artworkForPlace: {
                        $0.id == "pl_bj_gugong" ? LioRedesignAssets.asset(id: "fixture.ra1.placeholder") : nil
                    })
                    if ProcessInfo.processInfo.arguments.contains("--lio-howto-fixture") {
                        LioHowToCard(guide: guide, language: language)
                    }
                }
            }
            .padding(LioTheme.Spacing.md)
        }
        .foregroundStyle(LioTheme.ink)
        .background(LioTheme.paper)
        .preferredColorScheme(UserDefaults.standard.string(forKey: "lio.ui.appearance.v1") == "dark" ? .dark : .light)
    }

    private var guide: LioHowToGuide {
        LioHowToGuide(id: "sample", titleZH: "三步说明", titleEN: "Three illustrated steps", steps: [
            .init(textZH: "第一步", textEN: "First step", asset: "RDAssetFixture"),
            .init(textZH: "第二步", textEN: "Second step", asset: "RDAssetFixture"),
            .init(textZH: "第三步", textEN: "Third step", asset: "RDAssetFixture")
        ])
    }
}
#endif
