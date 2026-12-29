#if os(iOS)
import AVFoundation
import CoreImage.CIFilterBuiltins
import SwiftUI

/// Shareable 9:16 portrait (1080×1920) China Ready Passport Stamp card with zero-PII QR attribution.
struct LioChinaSimPassportStampPoster: View {
    let stamp: LioChinaSimStampSummary
    let qr: CGImage

    var body: some View {
        ZStack {
            LioTheme.paper
            VStack(alignment: .leading, spacing: LioTheme.Spacing.lg) {
                Text(verbatim: "GO2CHINA · CHINA SIM")
                    .font(.system(size: 32, weight: .bold))
                    .tracking(4)
                    .foregroundStyle(LioTheme.vermilion)

                Text(verbatim: "CHINA READY PASS")
                    .font(.system(size: 72, weight: .heavy, design: .serif))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)

                Text("\(stamp.nickname) · \(stamp.departureCity)")
                    .font(.system(size: 38, weight: .semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .lineLimit(1)
                    .minimumScaleFactor(0.75)

                Spacer(minLength: LioTheme.Spacing.md)

                // Circular vermilion passport seal
                VStack(spacing: LioTheme.Spacing.xs) {
                    Text(verbatim: "CHINA READY")
                        .font(.system(size: 30, weight: .bold))
                        .tracking(4)
                        .foregroundStyle(LioTheme.vermilion)
                    Text(stamp.rank.rawValue)
                        .font(.system(size: 148, weight: .heavy, design: .serif))
                        .foregroundStyle(LioTheme.vermilion)
                    Text("TOP \(stamp.rank.topPercentile)%")
                        .font(.system(size: 34, weight: .bold))
                        .foregroundStyle(LioTheme.jade)
                    Text(verbatim: "GO2CHINA.SPACE/SIM")
                        .font(.system(size: 22, weight: .semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                .frame(width: 470, height: 470)
                .background(LioTheme.vermilion.opacity(0.06), in: Circle())
                .overlay {
                    Circle().stroke(LioTheme.vermilion, lineWidth: 10)
                }
                .rotationEffect(.degrees(-7))
                .frame(maxWidth: .infinity)

                Text(LioChinaSimCopy.rankHeadline(stamp.rank, stamp.language))
                    .font(.system(size: 38, weight: .bold))
                    .foregroundStyle(LioTheme.ink)
                    .multilineTextAlignment(.center)
                    .frame(maxWidth: .infinity)
                    .fixedSize(horizontal: false, vertical: true)

                HStack(spacing: LioTheme.Spacing.md) {
                    stampMetricBox(
                        title: LioChinaSimCopy.stampClearedLabel(stamp.language),
                        value: "\(stamp.clearedLevels)/\(stamp.totalLevels)",
                        tint: LioTheme.jade
                    )
                    stampMetricBox(
                        title: LioChinaSimCopy.stampTimeLabel(stamp.language),
                        value: stamp.formattedDuration,
                        tint: LioTheme.ink
                    )
                    stampMetricBox(
                        title: LioChinaSimCopy.stampSavedLabel(stamp.language),
                        value: String(format: "¥%.2f", stamp.feeSavedRMB),
                        tint: LioTheme.vermilion
                    )
                }

                Spacer(minLength: LioTheme.Spacing.md)

                Divider().overlay(LioTheme.hairline)

                HStack(alignment: .bottom, spacing: LioTheme.Spacing.md) {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        Text(LioChinaSimCopy.stampScanCta(stamp.language))
                            .font(.system(size: 30, weight: .bold))
                            .foregroundStyle(LioTheme.ink)
                            .fixedSize(horizontal: false, vertical: true)
                        Text("Ref: \(stamp.anonymousRef) · Zero PII")
                            .font(.system(size: 24, weight: .semibold))
                            .foregroundStyle(LioTheme.gold)
                        Text(LioChinaSimConstants.disclaimerEN)
                            .font(.system(size: 20))
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    Spacer(minLength: LioTheme.Spacing.sm)
                    Image(decorative: qr, scale: 1)
                        .interpolation(.none)
                        .resizable()
                        .padding(LioTheme.Spacing.sm)
                        .frame(width: 260, height: 260)
                        .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                        .overlay {
                            RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                                .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                        }
                }
            }
            .padding(64)
            .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.hero, style: .continuous))
            .overlay {
                RoundedRectangle(cornerRadius: LioTheme.Radius.hero, style: .continuous)
                    .stroke(LioTheme.hairline, lineWidth: 3)
            }
            .padding(44)
        }
        .frame(width: 1080, height: 1920)
        .clipped()
    }

    private func stampMetricBox(title: String, value: String, tint: Color) -> some View {
        VStack(spacing: LioTheme.Spacing.xs) {
            Text(title)
                .font(.system(size: 24, weight: .semibold))
                .foregroundStyle(LioTheme.inkSecondary)
            Text(value)
                .font(.system(size: 46, weight: .heavy))
                .foregroundStyle(tint)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 26)
        .background(LioTheme.paper, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                .stroke(LioTheme.hairline, lineWidth: 2)
        }
    }
}

/// Pure Simplified Chinese BrightFace modal sheet shown in Level 3 (strictly zero non-Chinese clutter).
private struct LioChinaSimBrightFaceSheet: View {
    let language: LioLanguage
    let onConfirmed: () -> Void

    var body: some View {
        VStack(spacing: LioTheme.Spacing.lg) {
            ScrollView {
                Text(LioChinaSimConstants.brightFaceAllergyZH)
                    .font(.system(.largeTitle, weight: .bold))
                    .foregroundStyle(LioTheme.ink)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(LioTheme.Spacing.lg)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
                    .overlay {
                        RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                            .stroke(LioTheme.vermilion, lineWidth: 2)
                    }
                    .accessibilityIdentifier("lio.chinasim.brightface.zh")
            }
            Button(action: onConfirmed) {
                Text(LioChinaSimCopy.l3BrightFaceConfirm(language))
                    .font(.headline)
                    .foregroundStyle(LioTheme.onVermilion)
                    .frame(maxWidth: .infinity, minHeight: 50)
                    .background(LioTheme.vermilion, in: Capsule())
            }
            .accessibilityIdentifier("lio.chinasim.brightface.confirm")
        }
        .padding(LioTheme.Spacing.lg)
        .background(LioTheme.paper)
    }
}

/// Native iOS SwiftUI interactive 5-minute China Survival Sandbox (zero network, zero LLM, zero PII).
struct LioChinaSimView: View {
    private static let qrCIContext = CIContext()

    let language: LioLanguage

    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.scenePhase) private var scenePhase
    @State private var simState = LioChinaSimEngine.start(mode: .fullFive)
    @State private var speechEnabled = true
    @State private var speaker: AVSpeechSynthesizer?
    @State private var isSceneActive = true
    @State private var showsBrightFace = false
    @State private var nicknameInput = ""
    @State private var cityInput = ""
    @State private var sharedStamp: LioSharedImage?
    @State private var clockTaskStarted = false

    private var timerLoopID: String {
        "\(simState.mode.rawValue)-\(simState.isCompleted)"
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                headerSection
                disclaimerBanner
                modeAndControlsBar
                metricsGrid
                feedbackBanner
                if simState.isCompleted {
                    completedSection
                } else if let level = simState.currentLevel {
                    activeLevelCard(level)
                }
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.vertical, LioTheme.Spacing.md)
        }
        .lioPage()
        .navigationTitle(LioChinaSimCopy.title(language))
        .navigationBarTitleDisplayMode(.inline)
        .onAppear {
            isSceneActive = (scenePhase == .active)
        }
        .onChange(of: scenePhase) { _, newPhase in
            isSceneActive = (newPhase == .active)
            if newPhase != .active {
                speaker?.stopSpeaking(at: .immediate)
            }
        }
        .task(id: timerLoopID) {
            guard !simState.isCompleted else { return }
            while !Task.isCancelled && !simState.isCompleted {
                try? await Task.sleep(for: .seconds(1))
                guard !Task.isCancelled else { break }
                if clockTaskStarted && isSceneActive {
                    simState = LioChinaSimEngine.advanceClock(simState, by: 1)
                }
            }
        }
        .onDisappear {
            speaker?.stopSpeaking(at: .immediate)
        }
        .sheet(isPresented: $showsBrightFace) {
            LioChinaSimBrightFaceSheet(language: language) {
                showsBrightFace = false
                perform(.menuConfirmBrightFaceShown)
            }
        }
        .sheet(item: $sharedStamp) { item in
            LioShareSheet(item)
        }
    }

    private var headerSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(LioChinaSimCopy.title(language))
                .font(LioTheme.display(.title2).bold())
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
            Text(LioChinaSimCopy.introLede(language))
                .font(.subheadline)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private var disclaimerBanner: some View {
        HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
            Image(systemName: "info.circle.fill")
                .foregroundStyle(LioTheme.gold)
                .accessibilityHidden(true)
            Text(LioChinaSimCopy.disclaimer(language))
                .font(.caption.weight(.medium))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
        .accessibilityIdentifier("lio.chinasim.disclaimer")
    }

    private var modeAndControlsBar: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: LioTheme.Spacing.xs) {
                modeButtons
                Spacer(minLength: LioTheme.Spacing.xs)
                audioAndResetButtons
            }
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                HStack(spacing: LioTheme.Spacing.xs) { modeButtons }
                HStack(spacing: LioTheme.Spacing.xs) { audioAndResetButtons }
            }
        }
    }

    @ViewBuilder
    private var modeButtons: some View {
        ForEach(LioChinaSimMode.allCases, id: \.self) { mode in
            let selected = simState.mode == mode
            Button {
                restart(mode: mode)
            } label: {
                Text(LioChinaSimCopy.modeLabel(mode, language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(selected ? LioTheme.onVermilion : LioTheme.ink)
                    .padding(.horizontal, LioTheme.Spacing.sm)
                    .frame(minHeight: 38)
                    .background(selected ? LioTheme.vermilion : LioTheme.surface, in: Capsule())
                    .overlay {
                        Capsule().stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                    }
                    .minimumScaleFactor(0.82)
            }
            .accessibilityIdentifier("lio.chinasim.mode.\(mode.rawValue)")
        }
    }

    @ViewBuilder
    private var audioAndResetButtons: some View {
        Button {
            speechEnabled.toggle()
            if !speechEnabled {
                speaker?.stopSpeaking(at: .immediate)
            }
        } label: {
            Text(LioChinaSimCopy.soundToggle(speechEnabled, language))
                .font(.caption.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .padding(.horizontal, LioTheme.Spacing.sm)
                .frame(minHeight: 38)
                .background(LioTheme.surface, in: Capsule())
                .overlay { Capsule().stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth) }
                .minimumScaleFactor(0.82)
        }
        .accessibilityIdentifier("lio.chinasim.audio.toggle")

        Button {
            restart(mode: simState.mode)
        } label: {
            Text(LioChinaSimCopy.resetButton(language))
                .font(.caption.weight(.semibold))
                .foregroundStyle(LioTheme.porcelain)
                .padding(.horizontal, LioTheme.Spacing.sm)
                .frame(minHeight: 38)
                .background(LioTheme.surface, in: Capsule())
                .overlay { Capsule().stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth) }
                .minimumScaleFactor(0.82)
        }
        .accessibilityIdentifier("lio.chinasim.reset")
    }

    private var metricsGrid: some View {
        let cols = typeSize.isAccessibilitySize ? 2 : 4
        return LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: LioTheme.Spacing.xs), count: cols), spacing: LioTheme.Spacing.xs) {
            metricTile(
                label: LioChinaSimCopy.metricLevel(language),
                value: "\(min(simState.currentIndex + 1, simState.levels.count))/\(simState.levels.count)"
            )
            metricTile(
                label: LioChinaSimCopy.metricTime(language),
                value: "\(simState.totalElapsedSeconds)s"
            )
            metricTile(
                label: LioChinaSimCopy.metricScore(language),
                value: "\(simState.score)"
            )
            metricTile(
                label: LioChinaSimCopy.metricMistakes(language),
                value: "\(simState.mistakes)"
            )
        }
    }

    private func metricTile(label: String, value: String) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            Text(label)
                .font(.caption2)
                .foregroundStyle(LioTheme.inkSecondary)
                .lineLimit(1)
                .minimumScaleFactor(0.8)
            Text(value)
                .font(.headline.weight(.bold))
                .foregroundStyle(LioTheme.ink)
                .monospacedDigit()
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
    }

    private var feedbackBanner: some View {
        let accent: Color = switch simState.feedbackKind {
        case .success: LioTheme.jade
        case .easterEgg: LioTheme.gold
        case .mistake: LioTheme.vermilion
        case .idle, .info: LioTheme.inkSecondary
        }
        return Text(LioChinaSimCopy.feedback(simState.feedbackCode, language))
            .font(.subheadline.weight(.semibold))
            .foregroundStyle(accent)
            .fixedSize(horizontal: false, vertical: true)
            .padding(LioTheme.Spacing.sm)
            .frame(maxWidth: .infinity, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
            .accessibilityIdentifier("lio.chinasim.feedback")
    }

    private func activeLevelCard(_ level: LioChinaSimLevel) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(LioChinaSimCopy.levelTitle(level, language))
                .font(.title3.weight(.bold))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)

            if let subtitleZH = simState.voiceSubtitleZH {
                voiceCueBanner(subtitleZH)
            }

            Text(LioChinaSimCopy.prompt(for: level, subStep: simState.subStep, language))
                .font(.body.weight(.medium))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)

            switch level {
            case .breakfastScanPay:
                level1Controls
            case .highSpeedRailGate:
                level2Controls
            case .tableMenuDecode:
                level3Controls
            case .rideTailCode:
                level4Controls
            case .airportTaxAndNia:
                level5Controls
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private func voiceCueBanner(_ chinese: String) -> some View {
        let speechText = Text(chinese)
            .font(.headline)
            .foregroundStyle(LioTheme.ink)
            .fixedSize(horizontal: false, vertical: true)
        let replayButton = Button {
            speakMandarin(chinese)
        } label: {
            Label(LioChinaSimCopy.replayVoice(language), systemImage: "speaker.wave.2.fill")
                .font(.caption.weight(.semibold))
                .foregroundStyle(LioTheme.porcelain)
                .padding(.horizontal, LioTheme.Spacing.sm)
                .frame(minHeight: 36)
                .background(LioTheme.surfaceSunken, in: Capsule())
        }
        return ViewThatFits(in: .horizontal) {
            HStack(spacing: LioTheme.Spacing.sm) {
                speechText
                Spacer(minLength: LioTheme.Spacing.xs)
                replayButton
            }
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                speechText
                replayButton
            }
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(LioTheme.paper, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
    }

    @ViewBuilder
    private var level1Controls: some View {
        if simState.subStep == 0 {
            primaryActionButton(LioChinaSimCopy.l1Pay28(language)) { perform(.payConfirm28) }
            secondaryActionButton(LioChinaSimCopy.l1Cash100(language)) { perform(.payTryCash) }
        } else {
            primaryActionButton(LioChinaSimCopy.l1Split240(language)) { perform(.paySplit240) }
            secondaryActionButton(LioChinaSimCopy.l1Single240(language)) { perform(.paySingle240) }
        }
    }

    @ViewBuilder
    private var level2Controls: some View {
        if simState.subStep == 0 {
            secondaryActionButton(LioChinaSimCopy.l2MainlandIDLane(language)) { perform(.hsrChooseMainlandIDLane) }
            primaryActionButton(LioChinaSimCopy.l2PassportLane(language)) { perform(.hsrChoosePassportLane) }
        } else {
            let cols = typeSize.isAccessibilitySize ? 1 : 2
            LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: LioTheme.Spacing.xs), count: cols), spacing: LioTheme.Spacing.xs) {
                ForEach(LioChinaSimPlatformColor.allCases) { color in
                    Button {
                        perform(.hsrChoosePlatformColor(color))
                    } label: {
                        HStack(spacing: LioTheme.Spacing.xs) {
                            Circle()
                                .fill(platformBadgeColor(color))
                                .frame(width: 14, height: 14)
                                .overlay {
                                    Circle().stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                                }
                                .accessibilityHidden(true)
                            Text(LioChinaSimCopy.platformColorLabel(color, language))
                                .font(.subheadline.weight(.bold))
                                .foregroundStyle(LioTheme.ink)
                                .multilineTextAlignment(.leading)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        .frame(maxWidth: .infinity, minHeight: 48, alignment: .leading)
                        .padding(.horizontal, LioTheme.Spacing.sm)
                        .padding(.vertical, LioTheme.Spacing.xs)
                        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                        .overlay {
                            RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                                .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                        }
                    }
                }
            }
        }
    }

    @ViewBuilder
    private var level3Controls: some View {
        if simState.subStep == 0 {
            Button {
                perform(.menuActivateLens)
            } label: {
                Label(LioChinaSimCopy.l3ActivateLens(simState.menuLensActive, language), systemImage: "viewfinder")
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(simState.menuLensActive ? LioTheme.onVermilion : LioTheme.ink)
                    .frame(maxWidth: .infinity, minHeight: 46)
                    .padding(.horizontal, LioTheme.Spacing.sm)
                    .background(simState.menuLensActive ? LioTheme.jade : LioTheme.surfaceSunken, in: Capsule())
            }

            Toggle(isOn: Binding(
                get: { !simState.menuTeaFeeRemoved },
                set: { _ in perform(.menuToggleTeaFee) }
            )) {
                Text(LioChinaSimCopy.l3TeaFeeToggle(language))
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .tint(LioTheme.vermilion)

            dishOptionButton(zh: "担担面（含花生碎、花生酱）", decodedIndex: 0, safe: false) {
                perform(.menuChoosePeanutDish)
            }
            dishOptionButton(zh: "猪油拌饭（含猪油）", decodedIndex: 1, safe: false) {
                perform(.menuChooseLardDish)
            }
            dishOptionButton(zh: "清炒时蔬豆腐煲（菜籽油）", decodedIndex: 2, safe: true) {
                perform(.menuChooseSafeDish)
            }
        } else {
            Text(LioChinaSimConstants.brightFaceAllergyZH)
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
                .padding(LioTheme.Spacing.sm)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(LioTheme.paper, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                .overlay {
                    RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                        .stroke(LioTheme.vermilion, lineWidth: LioTheme.outlineWidth)
                }
            primaryActionButton(LioChinaSimCopy.l3ShowBrightFace(language)) {
                showsBrightFace = true
            }
        }
    }

    private func dishOptionButton(zh: String, decodedIndex: Int, safe: Bool, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                Text(zh)
                    .font(.body.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                if simState.menuLensActive {
                    Text(LioChinaSimCopy.l3DishDecoded(decodedIndex, language))
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(safe ? LioTheme.jade : LioTheme.vermilion)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(LioTheme.Spacing.sm)
            .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
        }
    }

    @ViewBuilder
    private var level4Controls: some View {
        voiceCueBanner("“\(LioChinaSimConstants.ridePromptVoiceZH)”")
        if simState.subStep == 0 {
            let cols = typeSize.isAccessibilitySize ? 2 : 4
            LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: LioTheme.Spacing.xs), count: cols), spacing: LioTheme.Spacing.xs) {
                ForEach(["3729", "7392", "7329", "8829"], id: \.self) { digits in
                    secondaryActionButton(digits) {
                        perform(.rideChooseTail4(digits))
                    }
                }
            }
        } else {
            ForEach(["沪A·D8892", LioChinaSimConstants.virtualPlateZH, "沪B·D8829"], id: \.self) { plate in
                secondaryActionButton(plate) {
                    perform(.rideChoosePlate(plate))
                }
            }
        }
    }

    @ViewBuilder
    private var level5Controls: some View {
        if simState.subStep == 0 {
            secondaryActionButton(LioChinaSimCopy.l5FakePaid(language)) { perform(.niaChooseFakePaid49) }
            primaryActionButton(LioChinaSimCopy.l5OfficialFree(language)) { perform(.niaChooseOfficialFree) }
            secondaryActionButton(LioChinaSimCopy.l5TerminalTout(language)) { perform(.niaChooseTerminalTout) }
        } else {
            primaryActionButton(LioChinaSimCopy.l5CustomsVerify(language)) { perform(.taxChooseCustomsBeforeBagDrop) }
            secondaryActionButton(LioChinaSimCopy.l5PackChecked(language)) { perform(.taxChoosePackCheckedFirst) }
            secondaryActionButton(LioChinaSimCopy.l5SkipCustoms(language)) { perform(.taxChooseSkipCustoms) }
        }
    }

    private var completedSection: some View {
        let stamp = LioChinaSimStampSummary.make(
            from: simState,
            language: language,
            rawNickname: nicknameInput,
            rawCity: cityInput
        )
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            Text(LioChinaSimCopy.completedHeading(language))
                .font(LioTheme.display(.title2).bold())
                .foregroundStyle(LioTheme.jade)
                .fixedSize(horizontal: false, vertical: true)

            VStack(spacing: LioTheme.Spacing.xs) {
                Text(verbatim: "CHINA READY · \(stamp.rank.rawValue)")
                    .font(.title.weight(.heavy))
                    .foregroundStyle(LioTheme.vermilion)
                Text("TOP \(stamp.rank.topPercentile)% · \(stamp.formattedDuration) · ¥\(String(format: "%.2f", stamp.feeSavedRMB))")
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                Text(LioChinaSimCopy.rankHeadline(stamp.rank, language))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .multilineTextAlignment(.center)
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity)
            .background(LioTheme.paper, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
            .overlay {
                RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                    .stroke(LioTheme.vermilion, lineWidth: 2)
            }

            TextField(LioChinaSimCopy.nicknameField(language), text: $nicknameInput)
                .textFieldStyle(.roundedBorder)
            TextField(LioChinaSimCopy.cityField(language), text: $cityInput)
                .textFieldStyle(.roundedBorder)

            if stamp.piiBlocked {
                Text(LioChinaSimCopy.piiFilteredNote(language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.vermilion)
                    .fixedSize(horizontal: false, vertical: true)
            }

            primaryActionButton(LioChinaSimCopy.shareStampButton(language)) {
                exportNineSixteenStamp(stamp)
            }
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.chinasim.completed")
    }

    private func primaryActionButton(_ title: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(title)
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.onVermilion)
                .multilineTextAlignment(.leading)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, minHeight: 48, alignment: .leading)
                .padding(.horizontal, LioTheme.Spacing.md)
                .padding(.vertical, LioTheme.Spacing.xs)
                .background(LioTheme.vermilion, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
        }
    }

    private func secondaryActionButton(_ title: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(title)
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .multilineTextAlignment(.leading)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, minHeight: 48, alignment: .leading)
                .padding(.horizontal, LioTheme.Spacing.md)
                .padding(.vertical, LioTheme.Spacing.xs)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                .overlay {
                    RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                        .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                }
        }
    }

    private func platformBadgeColor(_ color: LioChinaSimPlatformColor) -> Color {
        switch color {
        case .blue: .blue
        case .yellow: .yellow
        case .green: .green
        case .purple: .purple
        case .orange: .orange
        }
    }

    private func perform(_ action: LioChinaSimAction) {
        clockTaskStarted = true
        let previousVoice = simState.voiceSubtitleZH
        simState = LioChinaSimEngine.apply(action, to: simState)
        if let voice = simState.voiceSubtitleZH, voice != previousVoice, speechEnabled {
            speakMandarin(voice)
        }
    }

    private func restart(mode: LioChinaSimMode) {
        speaker?.stopSpeaking(at: .immediate)
        clockTaskStarted = false
        simState = LioChinaSimEngine.start(mode: mode)
    }

    private func speakMandarin(_ textZH: String) {
        let activeSpeaker = speaker ?? {
            let created = AVSpeechSynthesizer()
            speaker = created
            return created
        }()
        activeSpeaker.stopSpeaking(at: .immediate)
        let utterance = AVSpeechUtterance(string: textZH)
        utterance.voice = AVSpeechSynthesisVoice(language: "zh-CN")
        utterance.rate = AVSpeechUtteranceDefaultSpeechRate * 0.92
        activeSpeaker.speak(utterance)
    }

    private func exportNineSixteenStamp(_ stamp: LioChinaSimStampSummary) {
        let filter = CIFilter.qrCodeGenerator()
        filter.message = Data(stamp.universalLinkURL.utf8)
        filter.correctionLevel = "M"
        guard let output = filter.outputImage,
              let qrCG = Self.qrCIContext.createCGImage(output, from: output.extent) else {
            return
        }
        let poster = LioChinaSimPassportStampPoster(stamp: stamp, qr: qrCG)
        if let rendered = LioShareRenderer.render(
            poster,
            pixels: CGSize(width: 1080, height: 1920),
            colorScheme: colorScheme
        ) {
            sharedStamp = LioSharedImage(rendered)
        }
    }
}
#endif
