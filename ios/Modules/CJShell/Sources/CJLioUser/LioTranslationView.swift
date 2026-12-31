import Foundation
#if os(iOS)
import AVFoundation
import CJRunClient
import SwiftUI
import UIKit

struct LioTranslationActionStyle: ButtonStyle {
    var prominent = false
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        let accented = prominent && isEnabled
        let subdued = prominent && !isEnabled
        return configuration.label
            .foregroundStyle(accented ? LioTheme.onVermilion : LioTheme.ink)
            .padding(.horizontal, 10)
            .frame(minHeight: 44)
            .background(
                accented ? LioTheme.vermilion : (subdued || configuration.isPressed ? LioTheme.surfaceSunken : LioTheme.surface),
                in: Capsule()
            )
    }
}

struct LioTextTranslationView: View {
    private typealias Mode = LioTranslationPresentation.Mode
    let language: LioLanguage
    let history: LioTranslationHistory?
    let enabled: Bool
    let isCurrent: @MainActor () -> Bool
    let relay: LioRelayTranslationClient?
    /// #2854: the offline view, where the server cannot be reached even when the phone is online, translates on the
    /// phone only and never asks the relay.
    var onPhoneOnly = false
    /// Default-off build switch (`G2CFaceToFaceEnabled`), overridable for tests.
    var faceToFaceEnabled: Bool = LioFaceToFaceFeature.enabledInBuild
    /// Default-off 7-language rollout gate (`[.english, .chinese]` until enabled).
    var i18nPolicy: LioI18nPolicy = .defaultPolicy
    /// Optional embedded Scan builder (merged into unified Translate; nil keeps standalone/offline translation).
    var scanBuilder: (@MainActor (LioScanMode) -> AnyView)? = nil
    @State private var source: LioTranslationLanguage
    @State private var target: LioTranslationLanguage
    @State private var input = ""
    @FocusState private var editingText: Bool
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.self) private var environment
    @State private var presentation = LioTranslationPresentation()
    @State private var activePane: LioTranslationPane = .translate
    @State private var scanInitialMode: LioScanMode = .askLio
    @State private var scanLaunchID = UUID()
    @State private var requestedImageAction: LioTranslationImageAction?
    @State private var voicePrompt: LioVoicePrompt?
    @State private var inputNotice: LioTranslationInputNotice?
    @Environment(\.openURL) private var openURL
    @State private var attempt: Attempt?
    @State private var retryAttempt: Attempt?
    @State private var result: LioTranslationResult?
    @State private var imageLines: [LioImageTranslationLine] = []
    @State private var positionedPhoto: LioPositionedTranslation?
    @State private var photoDisplay = PhotoResultDisplay.translated
    @State private var spokenText: String?
    @State private var problem: LioTranslationFailure?
    /// #2854: a problem with translation on this phone (no connection, offline switch on).
    @State private var localProblem: LioLocalTranslationFailure?
    @State private var localProblemPair: (LioTranslationLanguage, LioTranslationLanguage)?
    @State private var localAvailability: LioLocalTranslationAvailability?
    /// #2854 (E1): with AI processing turned off, translation stops on this phone too, as the privacy policy says.
    @Environment(\.lioConsent) private var consent
    @State private var speaker = AVSpeechSynthesizer()
    @State private var recent: [LioRecentTranslation] = []
    @State private var confirmsClearHistory = false
    @State private var historyError = false
    @State private var relayOriginals = LioRelayOriginalRequests()

    init(
        language: LioLanguage,
        history: LioTranslationHistory?,
        enabled: Bool,
        isCurrent: @escaping @MainActor () -> Bool,
        relay: LioRelayTranslationClient?,
        onPhoneOnly: Bool = false,
        faceToFaceEnabled: Bool = LioFaceToFaceFeature.enabledInBuild,
        i18nPolicy: LioI18nPolicy = .defaultPolicy,
        scanBuilder: (@MainActor (LioScanMode) -> AnyView)? = nil
    ) {
        self.language = language
        self.history = history
        self.enabled = enabled
        self.isCurrent = isCurrent
        self.relay = relay
        self.onPhoneOnly = onPhoneOnly
        self.faceToFaceEnabled = faceToFaceEnabled
        self.i18nPolicy = i18nPolicy
        self.scanBuilder = scanBuilder
        let pair = LioTranslationLanguage.defaultPair(for: language, policy: i18nPolicy)
        _source = State(initialValue: pair.source)
        _target = State(initialValue: pair.target)
    }

    private var translationTitle: String { LioTranslationCopy.title(language) }
    private var historyTitle: String { LioTranslationCopy.historyTitle(language) }
    private var historyPresented: Binding<Bool> {
        Binding(get: { presentation.isHistoryOpen }, set: { presentation.setHistoryOpen($0) })
    }

    private enum PhotoResultDisplay: String {
        case translated, photo, lines
    }

    private struct Attempt: Identifiable {
        enum Input {
            case text, photo(Data), recording(LioTranslationRecording)

            var mode: Mode {
                switch self {
                case .text: .text
                case .photo: .photo
                case .recording: .voice
                }
            }
        }
        let id = UUID()
        var request: LioTranslationRequest
        let input: Input
        /// Decided once when the attempt starts, so a change of connection mid-way never leaves it waiting.
        let onPhone: Bool
        var preparedPayload: LioRelayTranslationRequest.Payload?
        var uploadSent = false

        var fromImage: Bool {
            if case .photo = input { return true }
            return false
        }

        var hasMedia: Bool {
            if case .text = input { return false }
            return true
        }
    }

    private var showsFaceToFace: Bool {
        LioTranslationSurfaceGate.showsFaceToFace(
            flagEnabled: faceToFaceEnabled,
            hasRelay: relay != nil,
            onPhoneOnly: onPhoneOnly,
            voiceLens2Enabled: LioVoiceLensFeature.isEnabledInBuild
        )
    }

    private var showsScan: Bool {
        LioVoiceLensSurfacePolicy.showsLiveLensScan(
            hasScan: scanBuilder != nil,
            onPhoneOnly: onPhoneOnly,
            voiceLens2Enabled: LioVoiceLensFeature.isEnabledInBuild
        )
    }

    private var availablePanes: [LioTranslationPane] {
        LioUnifiedTranslationPaneGate.availablePanes(
            faceToFaceEnabled: faceToFaceEnabled,
            hasRelay: relay != nil,
            onPhoneOnly: onPhoneOnly,
            hasScan: scanBuilder != nil,
            voiceLens2Enabled: LioVoiceLensFeature.isEnabledInBuild
        )
    }

    private var effectivePane: LioTranslationPane {
        LioUnifiedTranslationPaneGate.effectivePane(
            activePane,
            faceToFaceEnabled: faceToFaceEnabled,
            hasRelay: relay != nil,
            onPhoneOnly: onPhoneOnly,
            hasScan: scanBuilder != nil,
            voiceLens2Enabled: LioVoiceLensFeature.isEnabledInBuild
        )
    }

    private var activeNavigationTitle: String {
        switch effectivePane {
        case .translate: translationTitle
        case .faceToFace: LioFaceToFaceCopy.title(language)
        case .scan: LioScanCopy.navigationTitle(language)
        }
    }

    var body: some View {
        VStack(spacing: 0) {
            if availablePanes.count > 1 {
                unifiedPaneSwitcher
            }
            activePaneContent
        }
        // R1 (#2678): the same canvas as the Tools tab the page opens from.
        .lioPageCanvas()
        .navigationTitle(activeNavigationTitle)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .principal) {
                toolbarTitle(activeNavigationTitle)
            }
            if effectivePane == .translate {
                ToolbarItem(placement: .topBarTrailing) {
                    if editingText {
                        Button(LioTranslationCopy.done(language)) { editingText = false }
                            // R1 (#2782): ink like the history button; vermilion stays on the mic.
                            .tint(LioTheme.ink)
                            .accessibilityIdentifier("lio.translation.keyboard-done")
                    } else {
                        Button { presentation.setHistoryOpen(true) } label: {
                            // R1 (#2678): vermilion stays on the one main action (the mic); the toolbar button is ink.
                            Image(systemName: "clock")
                                .foregroundStyle(LioTheme.ink)
                                .frame(minWidth: 44, minHeight: 44)
                        }
                        .accessibilityLabel(historyTitle)
                        .accessibilityIdentifier("lio.translation.history")
                    }
                }
            }
        }
        .onChange(of: activePane) { _, next in
            guard next != .translate else { return }
            if next == .faceToFace && !showsFaceToFace {
                activePane = .translate
                return
            }
            if next == .scan && !showsScan {
                activePane = .translate
                return
            }
            editingText = false
            resetResult()
        }
        .onChange(of: availablePanes) { _, panes in
            if !panes.contains(activePane) {
                activePane = .translate
            }
        }
        .sheet(isPresented: historyPresented) { historySheet }
        .onChange(of: input) { resetResult() }
        .onChange(of: source) { resetResult() }
        .onChange(of: target) { resetResult() }
        .onChange(of: enabled) { _, available in
            guard !available else { return }
            // The root replaces this view on sign-out or owner change. A session
            // pause within the same owner must not discard captured input.
            let retainedInput = attempt ?? retryAttempt
            let retainedProblem = problem ?? .signInRequired
            resetResult()
            if let retainedInput {
                retryAttempt = retainedInput
                problem = retainedProblem
            }
        }
        .onDisappear { resetResult() }
        .task { reloadHistory() }
        .task(id: localAvailabilityTaskID) {
            guard translatesOnPhone else {
                localAvailability = nil
                return
            }
            localAvailability = await LioSystemTranslator.availability(from: source, to: target)
        }
        .task(id: attempt?.id) {
            guard let attempt, isCurrent() else { return }
            if attempt.onPhone {
                await translateOnPhone(attempt)
                return
            }
            guard let relay else {
                self.attempt = nil
                problem = .accessDenied
                return
            }
            await translateWithRelay(attempt, using: relay)
        }
    }

    private var localAvailabilityTaskID: String {
        "\(translatesOnPhone):\(source.rawValue):\(target.rawValue)"
    }

    @ViewBuilder
    private var activePaneContent: some View {
        switch effectivePane {
        case .translate:
            translateContent
        case .faceToFace:
            LioFaceToFaceView(language: language, history: history, enabled: enabled,
                              isCurrent: isCurrent, relay: relay, embedded: true)
        case .scan:
            if let scanBuilder {
                scanBuilder(scanInitialMode)
                    .id(scanLaunchID)
            }
        }
    }

    private var unifiedPaneSwitcher: some View {
        Picker(LioTranslationCopy.surfaceMode(language), selection: $activePane) {
            ForEach(availablePanes) { pane in
                Text(paneTitle(pane)).tag(pane)
            }
        }
        .pickerStyle(.segmented)
        .padding(.horizontal, 18)
        .padding(.vertical, 8)
        .background(LioTheme.paper.opacity(0.96))
        .accessibilityIdentifier("lio.translation.surface-mode")
    }

    private func paneTitle(_ pane: LioTranslationPane) -> String {
        switch pane {
        case .translate: LioTranslationCopy.translateTab(language)
        case .faceToFace: LioFaceToFaceCopy.title(language)
        case .scan: LioTranslationCopy.scanTab(language)
        }
    }

    private var translateContent: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                languages
                quickScanBar
                resultArea
            }
            .padding(18)
            .background {
                ZStack {
                    keyboardDismissArea
                    LioKeyboardScrollObserver(enabled: editingText) { editingText = false }
                        .allowsHitTesting(false)
                }
                .accessibilityHidden(true)
            }
        }
        .accessibilityIdentifier("lio.translation.scroll")
        .scrollDismissesKeyboard(.interactively)
        .scrollBounceBehavior(editingText ? .always : .automatic, axes: .vertical)
        .safeAreaInset(edge: .bottom, spacing: 0) {
            if result != nil, !editingText {
                let original = spokenText ?? (imageLines.isEmpty ? input : imageLines.map(\.original).joined(separator: "\n"))
                LioAskLioBar(context: LioTranslationCopy.askLioPrefix(language) + original,
                             language: language)
            }
        }
        .safeAreaInset(edge: .bottom, spacing: 0) { inputBar }
    }

    private var languages: some View {
        // At accessibility sizes the two names no longer fit side by side and broke mid-word (#2678), so they stack.
        let stacked = typeSize.isAccessibilitySize
        let layout = stacked ? AnyLayout(VStackLayout(spacing: 4)) : AnyLayout(HStackLayout(spacing: 4))
        return layout {
            languagePicker(LioTranslationCopy.from(language), selection: $source, other: $target)
            Button {
                withAnimation(LioTheme.Motion.animation(LioTheme.Motion.change, reduceMotion: reduceMotion)) {
                    let previous = source
                    source = target
                    target = previous
                }
            } label: {
                Image(systemName: stacked ? "arrow.up.arrow.down" : "arrow.left.arrow.right")
                    .foregroundStyle(LioTheme.porcelain)
                    // R1 (#2782): the glyph stays inside its 44pt circle at the largest text sizes.
                    .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
                    .frame(width: 44, height: 44)
                    .background(LioTheme.surfaceSunken, in: Circle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(LioTranslationCopy.swapLanguages(language))
            .accessibilityIdentifier("lio.translation.swap")
            languagePicker(LioTranslationCopy.to(language), selection: $target, other: $source)
        }
        .padding(5)
        .background {
            if stacked {
                RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous).fill(LioTheme.surface)
            } else {
                Capsule().fill(LioTheme.surface)
            }
        }
    }

    /// Voice, photo and typed input share one bar, like a chat composer. Inputs pause
    /// while a translation is in flight or the history sheet is open, which retires any
    /// capture that was still being prepared.
    private var captureEnabled: Bool {
        enabled && !presentation.isHistoryOpen && attempt == nil
    }

    private func captureIsCurrent() -> Bool {
        enabled && isCurrent() && !presentation.isHistoryOpen
    }

    private var hasTypedText: Bool {
        !input.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    private var inputBar: some View {
        VStack(spacing: 8) {
            if let voicePrompt {
                HStack(spacing: 8) {
                    Image(systemName: voicePrompt.cancelling ? "xmark.circle.fill" : "waveform")
                        .foregroundStyle(voicePrompt.cancelling ? LioTheme.danger : LioTheme.vermilion)
                        .accessibilityHidden(true)
                    Text(voicePrompt.text)
                    Spacer(minLength: 8)
                    Text(timerInterval: voicePrompt.startedAt...voicePrompt.startedAt.addingTimeInterval(60),
                         countsDown: false)
                        .monospacedDigit()
                }
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .padding(.horizontal, 16)
                .frame(minHeight: 44)
                .lioCard(Capsule())
                .accessibilityElement(children: .combine)
                .accessibilityIdentifier("lio.translation.recording")
            } else if let inputNotice {
                HStack(spacing: 8) {
                    Text(inputNotice.text)
                        .font(.subheadline)
                        .fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: 8)
                    if inputNotice.opensSettings {
                        Button(LioTranslationCopy.openSettings(language)) {
                            if let url = URL(string: UIApplication.openSettingsURLString) { openURL(url) }
                        }
                        .font(.subheadline.weight(.semibold))
                        .frame(minHeight: 44)
                    }
                }
                .foregroundStyle(LioTheme.ink)
                .padding(.horizontal, 16)
                .padding(.vertical, 6)
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                .accessibilityIdentifier("lio.translation.input-notice")
            }
            HStack(alignment: .bottom, spacing: 8) {
                LioTranslationImageInput(language: language, source: source, enabled: captureEnabled,
                                         isCurrent: captureIsCurrent, onImage: { data in
                    guard captureIsCurrent() else { return }
                    begin(.photo(data))
                }, notice: $inputNotice, requestedAction: $requestedImageAction)
                TextField(LioTranslationCopy.inputPlaceholder(language),
                          text: $input, axis: .vertical)
                    .lineLimit(1...5)
                    .focused($editingText)
                    .font(.body)
                    .foregroundStyle(LioTheme.ink)
                    .padding(.horizontal, 14)
                    .padding(.vertical, 11)
                    .frame(minHeight: 44)
                    .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                    .overlay {
                        RoundedRectangle(cornerRadius: LioTheme.Radius.card).stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                            .allowsHitTesting(false)
                    }
                    // R1 (#2782): the whole rounded field focuses the text, not only the line of text inside its padding.
                    .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                    .simultaneousGesture(TapGesture().onEnded { editingText = true })
                    .accessibilityLabel(LioTranslationCopy.inputAccessibilityLabel(language))
                    .accessibilityIdentifier("lio.translation.input")
                if hasTypedText {
                    Button(action: start) {
                        Image(systemName: "arrow.up")
                            .font(.title3.weight(.bold))
                            .foregroundStyle(LioTheme.onVermilion)
                            .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
                            .frame(width: 44, height: 44)
                            .background(LioTheme.vermilion, in: Circle())
                    }
                    .buttonStyle(.plain)
                    .disabled(attempt != nil || problem == .alreadyAccepted)
                    .opacity(attempt != nil || problem == .alreadyAccepted ? 0.5 : 1)
                    .accessibilityLabel(LioTranslationCopy.translateTab(language))
                    .accessibilityIdentifier("lio.translation.submit")
                } else {
                    LioRelayVoiceInput(language: language, source: source, enabled: captureEnabled,
                                       isCurrent: captureIsCurrent, onRecording: { recording in
                        guard captureIsCurrent() else { return }
                        begin(.recording(recording))
                    }, prompt: $voicePrompt, notice: $inputNotice)
                    .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
                }
            }
        }
        .padding(.horizontal, 12)
        .padding(.top, 8)
        .padding(.bottom, 8)
        .background(LioTheme.paper.opacity(0.96))
        .overlay(alignment: .top) {
            Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth)
                .accessibilityHidden(true)
        }
        .onChange(of: input) { _, _ in inputNotice = nil }
    }

    private var quickScanBar: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(LioTranslationCopy.quickScanHint(language))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
            HStack(spacing: 8) {
                quickScanButton(
                    title: LioTranslationCopy.quickPhotoScan(language),
                    symbol: "camera.fill",
                    identifier: "lio.translation.quick.photo",
                    enabled: captureEnabled
                ) {
                    editingText = false
                    requestedImageAction = .camera
                }
                quickScanButton(
                    title: LioTranslationCopy.quickLibraryScan(language),
                    symbol: "photo.on.rectangle",
                    identifier: "lio.translation.quick.library",
                    enabled: captureEnabled
                ) {
                    editingText = false
                    requestedImageAction = .library
                }
                if showsScan {
                    quickScanButton(
                        title: LioTranslationCopy.quickMenuScan(language),
                        symbol: "fork.knife",
                        identifier: "lio.translation.quick.menu",
                        enabled: enabled
                    ) {
                        editingText = false
                        scanInitialMode = .menu
                        scanLaunchID = UUID()
                        activePane = .scan
                    }
                }
            }
        }
        .accessibilityIdentifier("lio.translation.quick-scan")
    }

    private func quickScanButton(
        title: String,
        symbol: String,
        identifier: String,
        enabled: Bool,
        action: @escaping () -> Void
    ) -> some View {
        Button(action: action) {
            Label(title, systemImage: symbol)
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(enabled ? LioGlassPalette.ink : LioTheme.inkSecondary)
                .lineLimit(1)
                .minimumScaleFactor(0.85)
                .frame(maxWidth: .infinity, minHeight: 44)
                .background(LioGlassPalette.tint.opacity(0.95), in: Capsule())
                .overlay {
                    Capsule().stroke(LioTheme.hairline, lineWidth: 0.75)
                }
        }
        .buttonStyle(.plain)
        .disabled(!enabled)
        .opacity(enabled ? 1 : 0.55)
        .accessibilityIdentifier(identifier)
    }

    @ViewBuilder
    private var keyboardDismissArea: some View {
        if editingText {
            Color.clear
                .contentShape(Rectangle())
                .onTapGesture { editingText = false }
                .accessibilityHidden(true)
        }
    }

    /// The latest translation, its original and any problem; an empty page explains the three inputs.
    private var resultArea: some View {
        VStack(alignment: .leading, spacing: 10) {
            if let attempt {
                ProgressView(progress(for: attempt))
                    .foregroundStyle(LioTheme.inkSecondary)
            }
            if let result {
                if let original = originalText {
                    Text(original)
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .textSelection(.enabled)
                        .accessibilityLabel(LioTranslationCopy.youSaidPrefix(language) + original)
                        .accessibilityIdentifier("lio.translation.transcript")
                }
                resultContent(result)
            }
            if let problem {
                if LioStateKind.redesignEnabled {
                    LioStateView(kind: problemKind(problem), title: message(for: problem),
                                 identifier: "lio.translation.problem", action: retryButton)
                } else {
                    Text(message(for: problem))
                        .foregroundStyle(LioTheme.ink)
                        .accessibilityIdentifier("lio.translation.problem")
                    retryButton()
                }
            }
            if let localProblem {
                let localMessage = localProblem.message(language, source: localProblemPair?.0, target: localProblemPair?.1)
                if LioStateKind.redesignEnabled {
                    LioStateView(kind: localProblem == .noText ? .empty : .offline, title: localMessage,
                                 identifier: "lio.translation.local-problem")
                } else {
                    Text(localMessage)
                        .foregroundStyle(LioTheme.ink)
                        .accessibilityIdentifier("lio.translation.local-problem")
                }
            }
            if attempt == nil, result == nil, problem == nil, localProblem == nil {
                if translatesOnPhone {
                    Text(LioTranslationCopy.onPhoneNotice(language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityIdentifier("lio.translation.on-phone")
                    if let availabilityHint = localAvailability?.hint(source: source, target: target, language: language) {
                        Text(availabilityHint)
                            .font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .accessibilityIdentifier("lio.translation.local-availability")
                    }
                }
                emptyState
            }
        }
        .frame(maxWidth: .infinity, minHeight: 160, alignment: .topLeading)
        .padding(16)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    /// What was translated, when it isn't already on screen in the input field or as a photo.
    private var originalText: String? {
        if let spokenText { return spokenText }
        return nil
    }

    private func problemKind(_ failure: LioTranslationFailure) -> LioStateKind {
        switch failure {
        case .network: .offline
        case .noRecognizedText: .empty
        default: .error
        }
    }

    @ViewBuilder private func retryButton() -> some View {
        if let retryAttempt {
            Button(LioTranslationCopy.retry(language)) {
                begin(retryAttempt.input, text: retryAttempt.request.text,
                      preparedPayload: retryAttempt.preparedPayload)
            }
            .frame(minHeight: 44)
            .disabled(!enabled)
            .accessibilityIdentifier("lio.translation.retry")
        }
    }

    @ViewBuilder private var emptyState: some View {
        let title = LioTranslationCopy.emptyTitle(language)
        if LioStateKind.redesignEnabled {
            LioStateView(kind: .empty, title: title, identifier: "lio.translation.empty",
                         // Centred like the title above them (#2678), not a left-aligned block under a centred title.
                         message: { VStack(alignment: .center, spacing: LioTheme.Spacing.sm) { emptyInstructions(showIcons: false) } },
                         action: { EmptyView() })
        } else {
            VStack(alignment: .leading, spacing: 12) {
                Text(title)
                    .font(LioTheme.display(.title3).weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                emptyInstructions(showIcons: true)
            }
            .accessibilityElement(children: .combine)
            .accessibilityIdentifier("lio.translation.empty")
        }
    }

    @ViewBuilder private func emptyInstructions(showIcons: Bool) -> some View {
        emptyRow("keyboard", LioTranslationCopy.emptyTypeHint(language), showIcon: showIcons)
        emptyRow("mic.fill", LioTranslationCopy.emptyVoiceHint(language), showIcon: showIcons)
        emptyRow("camera", LioTranslationCopy.emptyPhotoHint(language), showIcon: showIcons)
    }

    private func emptyRow(_ symbol: String, _ text: String, showIcon: Bool) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            if showIcon {
                Image(systemName: symbol)
                    .foregroundStyle(LioTheme.vermilion)
                    .frame(width: 22)
                    .accessibilityHidden(true)
            }
            Text(text)
                .font(.subheadline)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private func cardHeading(_ label: String) -> some View {
        Text(label)
            .font(.subheadline.weight(.semibold))
            .foregroundStyle(LioTheme.inkSecondary)
            .accessibilityAddTraits(.isHeader)
    }

    private func toolbarTitle(_ title: String) -> some View {
        RunReadableText(text: title, style: .headline, color: Color(LioTheme.ink.resolve(in: environment)))
            .fixedSize()
            .accessibilityAddTraits(.isHeader)
    }

    private var historySheet: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    if historyError {
                        Text(LioTranslationCopy.historyUnavailable(language))
                        if recent.isEmpty { clearHistoryButton }
                    }
                    if !recent.isEmpty { recentTranslations }
                    if recent.isEmpty && !historyError { Text(LioTranslationCopy.historyEmpty(language)) }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(18)
            }
            .background(LioTheme.paper)
            .navigationTitle(historyTitle)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .principal) { toolbarTitle(historyTitle) }
                ToolbarItem(placement: .topBarTrailing) {
                    Button { presentation.setHistoryOpen(false) } label: {
                        Image(systemName: "xmark")
                            .frame(minWidth: 44, minHeight: 44)
                    }
                    .accessibilityLabel(LioTranslationCopy.closeHistory(language))
                    .accessibilityIdentifier("lio.translation.history-close")
                }
            }
            .confirmationDialog(LioTranslationCopy.clearHistoryPrompt(language),
                                isPresented: $confirmsClearHistory, titleVisibility: .visible) {
                Button(LioTranslationCopy.clearHistory(language), role: .destructive, action: clearHistory)
            }
        }
        .tint(LioTheme.vermilion)
    }

    private var enabledLanguages: [LioTranslationLanguage] {
        LioTranslationLanguage.enabledCases(for: i18nPolicy)
    }

    private func languagePicker(_ title: String, selection: Binding<LioTranslationLanguage>,
                                other: Binding<LioTranslationLanguage>) -> some View {
        let choices = enabledLanguages
        return Menu {
            ForEach(choices, id: \.self) { choice in
                Button(name(choice)) {
                    let previous = selection.wrappedValue
                    selection.wrappedValue = choice
                    if choice == other.wrappedValue {
                        if choices.contains(previous) {
                            other.wrappedValue = previous
                        } else if let fallback = choices.first(where: { $0 != choice }) {
                            other.wrappedValue = fallback
                        }
                    }
                }
            }
        } label: {
            HStack(spacing: 4) {
                Text(name(selection.wrappedValue))
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
                if !typeSize.isAccessibilitySize {
                    Image(systemName: "chevron.down").font(.caption2).accessibilityHidden(true)
                }
            }
            .font(.subheadline.weight(.semibold))
            .foregroundStyle(LioTheme.ink)
            .frame(maxWidth: .infinity, minHeight: 44)
        }
        .accessibilityLabel(title)
        .accessibilityValue(name(selection.wrappedValue))
    }

    private func name(_ value: LioTranslationLanguage) -> String {
        value.displayName(in: language)
    }

    private func resultContent(_ value: LioTranslationResult) -> some View {
        let translated = value.text.joined(separator: "\n")
        let actions = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading))
            : AnyLayout(HStackLayout())
        return VStack(alignment: .leading, spacing: 8) {
            if imageLines.isEmpty {
                Text(translated)
                    .font(LioTheme.display(.title2).weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .textSelection(.enabled)
                    .accessibilityIdentifier("lio.translation.result")
            } else {
                if let positionedPhoto {
                    HStack(spacing: 6) {
                        photoDisplayButton(.translated, title: LioTranslationCopy.photoTranslated(language))
                        photoDisplayButton(.photo, title: LioTranslationCopy.photoOriginal(language))
                        photoDisplayButton(.lines, title: LioTranslationCopy.photoLines(language))
                    }
                    switch photoDisplay {
                    case .translated, .photo:
                        LioPositionedTranslationView(language: language, translation: positionedPhoto,
                                                     showsTranslation: photoDisplay == .translated)
                    case .lines:
                        lineComparison
                    }
                } else {
                    lineComparison
                }
            }
            actions {
                Button(LioTranslationCopy.copy(language)) { UIPasteboard.general.string = translated }
                Button(LioTranslationCopy.listen(language)) {
                    speaker.stopSpeaking(at: .immediate)
                    let utterance = AVSpeechUtterance(string: translated)
                    utterance.voice = AVSpeechSynthesisVoice(language: target.speechSynthesisLanguage)
                    speaker.speak(utterance)
                }
            }
            .buttonStyle(.bordered)
            .controlSize(.large)
        }
    }

    private func photoDisplayButton(_ display: PhotoResultDisplay, title: String) -> some View {
        Button { photoDisplay = display } label: {
            Text(title)
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .frame(maxWidth: .infinity, minHeight: 44)
                .background(photoDisplay == display ? LioTheme.surfaceSunken : LioTheme.surface,
                            in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(photoDisplay == display ? .isSelected : [])
        .accessibilityIdentifier("lio.translation.photo-layout." + display.rawValue)
    }

    private var lineComparison: some View {
        VStack(alignment: .leading, spacing: 8) {
            Label(LioTranslationCopy.lineByLine(language), systemImage: "list.bullet")
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.inkSecondary)
            ForEach(imageLines) { line in
                VStack(alignment: .leading, spacing: 4) {
                    Text(line.original)
                        .font(.subheadline)
                    Text(line.translated).font(.body.weight(.medium))
                }
                .foregroundStyle(LioTheme.ink)
                .textSelection(.enabled)
                .accessibilityElement(children: .combine)
                .accessibilityIdentifier("lio.translation.line.\(line.id)")
            }
        }
    }

    private var clearHistoryButton: some View {
        Button(LioTranslationCopy.clearHistory(language)) { confirmsClearHistory = true }
            .frame(minHeight: 44)
    }

    private var recentTranslations: some View {
        VStack(alignment: .leading, spacing: 12) {
            clearHistoryButton
            ForEach(recent) { entry in
                VStack(alignment: .leading, spacing: 6) {
                    Text(entry.input)
                    Text(entry.output)
                }
                .textSelection(.enabled)
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(12)
                .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
            }
        }
        .foregroundStyle(LioTheme.ink)
    }

    private func reloadHistory() {
        guard let history else { return }
        do {
            recent = try history.load()
            historyError = false
        } catch { historyError = true }
    }

    private func clearHistory() {
        guard let history else { return }
        do {
            try history.clear()
            recent = []
            historyError = false
        } catch { historyError = true }
    }

    private func resetResult() {
        attempt = nil
        result = nil
        imageLines = []
        positionedPhoto = nil
        photoDisplay = .translated
        retryAttempt = nil
        spokenText = nil
        problem = nil
        localProblem = nil
        localProblemPair = nil
        speaker.stopSpeaking(at: .immediate)
    }

    private func start() { begin(.text, text: [input]) }

    private func progress(for attempt: Attempt) -> String {
        guard attempt.hasMedia else { return LioTranslationCopy.translating(language) }
        return LioMediaTranslationProgress(payloadPrepared: attempt.preparedPayload != nil,
                                           bodySent: attempt.uploadSent).label(language)
    }

    private func begin(_ input: Attempt.Input, text: [String] = [],
                       preparedPayload: LioRelayTranslationRequest.Payload? = nil) {
        guard enabled, isCurrent(), !presentation.isHistoryOpen else { return }
        presentation.select(input.mode)
        resetResult()
        let onPhone = translatesOnPhone
        if onPhone, case .recording = input {
            localProblem = .voiceNeedsConnection
            return
        }
        guard relay != nil || onPhone else {
            problem = .accessDenied
            return
        }
        attempt = Attempt(request: .init(source: source, target: target, text: text), input: input, onPhone: onPhone,
                          preparedPayload: preparedPayload)
    }

    /// #2854: with the offline switch on and no connection, text and photos are translated on this phone; nothing is
    /// sent. The check is made when the attempt starts, from the system's own network status.
    private var translatesOnPhone: Bool {
        let offlineSignal = LioVoiceLensFeature.isEnabledInBuild
            ? LioNetworkStatus.shared.isOfflineSurvivalActive
            : LioNetworkStatus.shared.isOffline
        return consent.allowsAIProcessing
            && (onPhoneOnly || LioLocalTranslation.usesPhone(offlineMode: LioOfflineModeFeature.enabledInBuild,
                                                            isOffline: offlineSignal))
    }

    private func translateOnPhone(_ attempt: Attempt) async {
        let photo: Data? = if case .photo(let data) = attempt.input { data } else { nil }
        do {
            let output = try await LioLocalTranslation.run(text: attempt.request.text, photo: photo,
                                                           source: attempt.request.source, target: attempt.request.target,
                                                           translator: LioSystemTranslator(), reader: LioSystemTextReader())
            guard self.attempt?.id == attempt.id, isCurrent() else { return }
            self.attempt?.request = .init(source: attempt.request.source, target: attempt.request.target, text: output.source)
            finish(attempt.id, result: .success(.init(text: output.translated)), offline: true)
        } catch is CancellationError {
            finish(attempt.id, result: nil)
        } catch {
            guard self.attempt?.id == attempt.id, isCurrent() else { return }
            self.attempt = nil
            localProblem = error as? LioLocalTranslationFailure ?? .failed
            localProblemPair = (attempt.request.source, attempt.request.target)
        }
    }

    private func translateWithRelay(_ attempt: Attempt, using relay: LioRelayTranslationClient) async {
        do {
            let payload: LioRelayTranslationRequest.Payload
            if let preparedPayload = attempt.preparedPayload {
                payload = preparedPayload
            } else {
                switch attempt.input {
                case .text: payload = .text(attempt.request.text.joined(separator: "\n"))
                case .photo(let data): payload = .jpeg(try await LioTranslationImageEncoder.jpeg(from: data))
                case .recording(let data): payload = .wav(try data.wireWAV())
                }
            }
            try Task.checkCancellation()
            guard self.attempt?.id == attempt.id, isCurrent() else { return }
            self.attempt?.preparedPayload = payload
            guard !relay.requiresOriginalStore || history != nil else { throw LioRelayTranslationFailure.originalUnavailable }
            let original = try relayOriginals.request(source: attempt.request.source, target: attempt.request.target,
                                                       payload: payload, storage: history,
                                                       prefersImageLayout: attempt.fromImage && relay.supportsImageLayout)
            let reply: LioRelayTranslationResponse
            do {
                let uploadFinished: LioRelayTranslationClient.UploadFinished = { [id = attempt.id] in
                    guard self.attempt?.id == id, isCurrent() else { return }
                    self.attempt?.uploadSent = true
                }
                reply = try await relay.translate(original, uploadFinished: attempt.hasMedia ? uploadFinished : nil)
            } catch LioRelayTranslationFailure.alreadyAccepted {
                guard self.attempt?.id == attempt.id, isCurrent() else { return }
                try relayOriginals.accept(original, storage: history)
                throw LioRelayTranslationFailure.alreadyAccepted
            }
            if case .text(let source) = payload {
                guard let echoed = reply.items.first?.sourceText, echoed.utf8.elementsEqual(source.utf8) else {
                    throw LioTranslationFailure.service
                }
            }
            guard self.attempt?.id == attempt.id, isCurrent() else { return }
            guard !reply.items.isEmpty else {
                try relayOriginals.accept(original, storage: history)
                finish(attempt.id, result: .failure(.noRecognizedText(.init(kind: reply.kind))))
                return
            }
            if original.usesImageLayout, case .jpeg(let preparedImage) = payload {
                positionedPhoto = try LioPositionedTranslation(image: preparedImage, reply: reply)
            }
            if case .recording = attempt.input { spokenText = reply.items.first?.sourceText }
            self.attempt?.request = .init(source: attempt.request.source, target: attempt.request.target,
                                          text: reply.items.map(\.sourceText))
            finish(attempt.id, result: .success(.init(text: reply.items.map(\.translatedText))),
                   relayOriginal: original)
        } catch is CancellationError {
            finish(attempt.id, result: nil)
        } catch LioRelayTranslationFailure.signInRequired {
            finish(attempt.id, result: .failure(.signInRequired))
        } catch LioRelayTranslationFailure.accessDenied {
            finish(attempt.id, result: .failure(.accessDenied))
        } catch LioRelayTranslationFailure.alreadyAccepted {
            finish(attempt.id, result: .failure(.alreadyAccepted))
        } catch LioRelayTranslationFailure.invalidInput {
            switch attempt.input {
            case .text: finish(attempt.id, result: .failure(.tooLong))
            case .photo: finish(attempt.id, result: .failure(.unreadableImage))
            case .recording: finish(attempt.id, result: .failure(.invalidRecording))
            }
        } catch let error as LioTranslationFailure {
            guard !Task.isCancelled else { return }
            finish(attempt.id, result: .failure(error))
        } catch LioTranslationMediaFailure.unreadableImage {
            finish(attempt.id, result: .failure(.unreadableImage))
        } catch {
            finish(attempt.id, result: .failure(.service))
        }
    }

    private func finish(_ id: UUID, result outcome: Result<LioTranslationResult, LioTranslationFailure>?,
                        relayOriginal: LioRelayTranslationRequest? = nil, offline: Bool = false) {
        guard let attempt, attempt.id == id, isCurrent() else { return }
        self.attempt = nil
        switch outcome {
        case .success(let value):
            if attempt.fromImage {
                do { imageLines = try LioImageTranslationLine.pair(attempt.request.text, with: value.text) }
                catch { problem = .service; return }
            }
            let entry = LioRecentTranslation(source: attempt.request.source, target: attempt.request.target,
                                             input: attempt.request.text.joined(separator: "\n"),
                                             output: value.text.joined(separator: "\n"), offline: offline)
            do {
                let saved: [LioRecentTranslation]?
                if let relayOriginal {
                    saved = try relayOriginals.deliver(relayOriginal, entry: entry, storage: history)
                } else {
                    saved = try history?.record(entry)
                }
                if let saved { recent = saved }
                historyError = false
            } catch { historyError = true }
            result = value
        case .failure(let error):
            problem = error
            switch error {
            case .network, .quota, .service, .timedOut, .signInRequired, .accessDenied: retryAttempt = attempt
            default: break
            }
        case nil: break
        }
    }

    private func message(for failure: LioTranslationFailure) -> String {
        LioTranslationCopy.problem(failure, language)
    }
}

/// Observe the existing scroll gesture without replacing it or reserving space.
private struct LioKeyboardScrollObserver: UIViewRepresentable {
    let enabled: Bool
    let onSwipeUp: () -> Void

    func makeUIView(context: Context) -> Marker {
        let marker = Marker()
        marker.isUserInteractionEnabled = false
        return marker
    }

    func updateUIView(_ marker: Marker, context: Context) {
        marker.onSwipeUp = enabled ? onSwipeUp : nil
        marker.attach()
    }

    static func dismantleUIView(_ marker: Marker, coordinator: ()) {
        marker.detach()
    }

    final class Marker: UIView {
        weak var scroll: UIScrollView?
        var onSwipeUp: (() -> Void)?

        override func didMoveToWindow() {
            super.didMoveToWindow()
            if window == nil { detach() } else { attach() }
        }

        func attach() {
            var ancestor = superview
            while let view = ancestor, !(view is UIScrollView) { ancestor = view.superview }
            let enclosing = ancestor as? UIScrollView
            guard enclosing !== scroll else { return }
            detach()
            scroll = enclosing
            enclosing?.panGestureRecognizer.addTarget(self, action: #selector(panEnded(_:)))
        }

        func detach() {
            scroll?.panGestureRecognizer.removeTarget(self, action: #selector(panEnded(_:)))
            scroll = nil
        }

        @objc private func panEnded(_ pan: UIPanGestureRecognizer) {
            let offset = pan.translation(in: scroll)
            guard pan.state == .ended, offset.y < -max(36, abs(offset.x)) else { return }
            onSwipeUp?()
        }
    }
}
#endif

extension LioFaceToFaceFeature {
    static var enabledInBuild: Bool {
        enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey))
    }

    static func enabled(infoValue: Any?) -> Bool {
        (infoValue as? String) == "YES"
    }
}

enum LioTranslationSurfaceMode: String, CaseIterable, Identifiable, Sendable {
    case translate, faceToFace
    var id: String { rawValue }
}

enum LioTranslationPane: String, CaseIterable, Identifiable, Sendable {
    case translate, faceToFace, scan
    var id: String { rawValue }
}

enum LioUnifiedTranslationPaneGate {
    static func availablePanes(
        faceToFaceEnabled: Bool,
        hasRelay: Bool,
        onPhoneOnly: Bool,
        hasScan: Bool,
        voiceLens2Enabled: Bool = false
    ) -> [LioTranslationPane] {
        var panes: [LioTranslationPane] = [.translate]
        if LioTranslationSurfaceGate.showsFaceToFace(
            flagEnabled: faceToFaceEnabled,
            hasRelay: hasRelay,
            onPhoneOnly: onPhoneOnly,
            voiceLens2Enabled: voiceLens2Enabled
        ) {
            panes.append(.faceToFace)
        }
        if LioVoiceLensSurfacePolicy.showsLiveLensScan(
            hasScan: hasScan,
            onPhoneOnly: onPhoneOnly,
            voiceLens2Enabled: voiceLens2Enabled
        ) {
            panes.append(.scan)
        }
        return panes
    }

    static func effectivePane(
        _ requested: LioTranslationPane,
        faceToFaceEnabled: Bool,
        hasRelay: Bool,
        onPhoneOnly: Bool,
        hasScan: Bool,
        voiceLens2Enabled: Bool = false
    ) -> LioTranslationPane {
        let panes = availablePanes(
            faceToFaceEnabled: faceToFaceEnabled,
            hasRelay: hasRelay,
            onPhoneOnly: onPhoneOnly,
            hasScan: hasScan,
            voiceLens2Enabled: voiceLens2Enabled
        )
        return panes.contains(requested) ? requested : .translate
    }
}

enum LioTranslationSurfaceGate {
    static func showsFaceToFace(
        flagEnabled: Bool,
        hasRelay: Bool,
        onPhoneOnly: Bool,
        voiceLens2Enabled: Bool = false
    ) -> Bool {
        LioVoiceLensSurfacePolicy.showsFaceToFace(
            flagEnabled: flagEnabled,
            hasRelay: hasRelay,
            onPhoneOnly: onPhoneOnly,
            voiceLens2Enabled: voiceLens2Enabled
        )
    }

    static func effectiveMode(
        _ requested: LioTranslationSurfaceMode,
        flagEnabled: Bool,
        hasRelay: Bool,
        onPhoneOnly: Bool,
        voiceLens2Enabled: Bool = false
    ) -> LioTranslationSurfaceMode {
        showsFaceToFace(
            flagEnabled: flagEnabled,
            hasRelay: hasRelay,
            onPhoneOnly: onPhoneOnly,
            voiceLens2Enabled: voiceLens2Enabled
        ) ? requested : .translate
    }
}
