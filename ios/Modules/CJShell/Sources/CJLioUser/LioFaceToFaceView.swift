import Foundation
#if os(iOS)
import AVFoundation
import SwiftUI

/// #1796 Face-to-face translation: one panel for each person. Hold your button and speak; release, and the other
/// panel shows (and reads out) the translation. The other person holds theirs and the words come back the other way.
/// It uses the same relay, recording and idempotent-request machinery as the Translation tool's voice mode.
struct LioFaceToFaceView: View {
    let language: LioLanguage
    let history: LioTranslationHistory?
    let enabled: Bool
    let isCurrent: @MainActor () -> Bool
    let relay: LioRelayTranslationClient?
    /// When embedded inside `LioTextTranslationView`, controls sit inline instead of overriding the host toolbar.
    let embedded: Bool

    @State private var conversation: LioFaceToFaceConversation
    @State private var relayOriginals = LioRelayOriginalRequests()
    @State private var attempt: Attempt?
    @State private var problem: LioTranslationFailure?
    @State private var prompts: [Side: LioVoicePrompt] = [:]
    @State private var notices: [Side: LioTranslationInputNotice] = [:]
    @State private var facing = true
    @State private var readsAloud = true
    @State private var showsTranscript = false
    @State private var typingSide: Side?
    @State private var typedDraft = ""
    @State private var problemSide: Side = .other
    @State private var speaker = AVSpeechSynthesizer()
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.openURL) private var openURL

    private typealias Side = LioFaceToFaceSide

    private struct Attempt: Identifiable {
        enum Input {
            case recording(LioTranslationRecording)
            case text(String)
        }
        let id = UUID()
        let speaker: Side
        let input: Input
    }

    init(language: LioLanguage, history: LioTranslationHistory?, enabled: Bool,
         isCurrent: @escaping @MainActor () -> Bool, relay: LioRelayTranslationClient?,
         embedded: Bool = false) {
        self.language = language
        self.history = history
        self.enabled = enabled
        self.isCurrent = isCurrent
        self.relay = relay
        self.embedded = embedded
        var start = LioFaceToFaceConversation(appLanguage: language)
        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains("--lio-face-to-face-sample") {
            let english = ("Where is the nearest metro station?", "Walk straight for two hundred metres, then turn left at the junction.")
            let chinese = ("最近的地铁站在哪里？", "往前走两百米，在路口左转就到了。")
            let (mine, theirs) = start.language(of: .me) == .english ? (english, chinese) : (chinese, english)
            start.add(speaker: .me, original: mine.0, translated: theirs.0)
            start.add(speaker: .other, original: theirs.1, translated: mine.1)
        }
        #endif
        _conversation = State(initialValue: start)
    }

    private var busy: Bool { attempt != nil }

    var body: some View {
        let content = VStack(spacing: 0) {
            panel(.other)
                .rotationEffect(.degrees(facing ? 180 : 0))
            if embedded {
                embeddedControlsBar
            } else {
                Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth).accessibilityHidden(true)
            }
            panel(.me)
        }
        .background(LioTheme.paper)
        .task(id: attempt?.id) {
            guard let attempt, let relay else { return }
            await translate(attempt, using: relay)
        }
        .onChange(of: language) { _, newLanguage in
            speaker.stopSpeaking(at: .immediate)
            attempt = nil
            typingSide = nil
            typedDraft = ""
            conversation = LioFaceToFaceConversation(appLanguage: newLanguage)
        }
        .onDisappear {
            speaker.stopSpeaking(at: .immediate)
            attempt = nil
            typingSide = nil
            typedDraft = ""
        }
        .sheet(isPresented: $showsTranscript) { transcript }
        .sheet(item: typingBinding) { side in typedInputSheet(for: side) }

        if embedded {
            content
        } else {
            content
                .navigationTitle(LioFaceToFaceCopy.title(language))
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItemGroup(placement: .topBarTrailing) {
                        controlButtons
                    }
                }
        }
    }

    private var embeddedControlsBar: some View {
        HStack(spacing: LioTheme.Spacing.sm) {
            Spacer(minLength: 0)
            controlButtons
            Spacer(minLength: 0)
        }
        .padding(.vertical, 4)
        .background(LioTheme.surfaceSunken.opacity(0.6))
        .overlay(alignment: .top) {
            Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth).accessibilityHidden(true)
        }
        .overlay(alignment: .bottom) {
            Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth).accessibilityHidden(true)
        }
    }

    @ViewBuilder private var controlButtons: some View {
        Button { facing.toggle() } label: {
            Image(systemName: facing ? "arrow.up.and.down.righttriangle.up.righttriangle.down" : "rectangle.split.1x2")
                .frame(minWidth: 44, minHeight: 44)
        }
        .accessibilityLabel(facing ? language.text("Same direction", "同一方向")
                                   : language.text("Face each other", "面对面"))
        .accessibilityIdentifier("lio.face.facing")
        Button { readsAloud.toggle(); if !readsAloud { speaker.stopSpeaking(at: .immediate) } } label: {
            Image(systemName: readsAloud ? "speaker.wave.2.fill" : "speaker.slash")
                .frame(minWidth: 44, minHeight: 44)
        }
        .accessibilityLabel(readsAloud ? language.text("Reading aloud is on", "朗读已开")
                                       : language.text("Reading aloud is off", "朗读已关"))
        .accessibilityIdentifier("lio.face.reads-aloud")
        Button { showsTranscript = true } label: {
            Image(systemName: "text.bubble")
                .frame(minWidth: 44, minHeight: 44)
        }
        .accessibilityLabel(language.text("Transcript", "对话记录"))
        .accessibilityIdentifier("lio.face.transcript")
    }

    private struct TypingTarget: Identifiable {
        let side: Side
        var id: Side { side }
    }

    private var typingBinding: Binding<TypingTarget?> {
        Binding(
            get: { typingSide.map { TypingTarget(side: $0) } },
            set: { typingSide = $0?.side }
        )
    }

    private func typedInputSheet(for target: TypingTarget) -> some View {
        let spoken = conversation.language(of: target.side)
        let spokenLanguage: LioLanguage = spoken == .chinese ? .chinese : .english
        return NavigationStack {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                TextField(
                    spokenLanguage.text("Type your message", "输入要翻译的内容"),
                    text: $typedDraft,
                    axis: .vertical
                )
                .lineLimit(2...6)
                .padding(LioTheme.Spacing.sm)
                .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                .accessibilityIdentifier("lio.face.\(target.side == .me ? "me" : "other").type-input")
                Button(spokenLanguage.text("Translate", "翻译")) {
                    let trimmed = typedDraft.trimmingCharacters(in: .whitespacesAndNewlines)
                    guard LioFaceToFaceValidation.canSendTypedInput(
                        trimmedText: trimmed,
                        enabled: enabled,
                        busy: busy,
                        hasRelay: relay != nil,
                        isCurrent: isCurrent(),
                        oppositeRecording: prompts[target.side.opposite] != nil
                    ) else { return }
                    typingSide = nil
                    typedDraft = ""
                    problem = nil
                    problemSide = target.side.opposite
                    speaker.stopSpeaking(at: .immediate)
                    attempt = Attempt(speaker: target.side, input: .text(trimmed))
                }
                .buttonStyle(LioPrimaryButtonStyle())
                .disabled(!LioFaceToFaceValidation.canSendTypedInput(
                    trimmedText: typedDraft.trimmingCharacters(in: .whitespacesAndNewlines),
                    enabled: enabled,
                    busy: busy,
                    hasRelay: relay != nil,
                    isCurrent: true,
                    oppositeRecording: prompts[target.side.opposite] != nil
                ))
                .accessibilityIdentifier("lio.face.\(target.side == .me ? "me" : "other").type-send")
                Spacer()
            }
            .padding(LioTheme.Spacing.md)
            .background(LioTheme.paper)
            .navigationTitle(LioFaceToFaceCopy.languageName(spoken, spokenLanguage))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button(spokenLanguage.text("Cancel", "取消")) {
                        typingSide = nil
                        typedDraft = ""
                    }
                }
            }
        }
    }

    // MARK: panels

    private func panel(_ side: Side) -> some View {
        let spoken = conversation.language(of: side)
        let mine = side == .me
        let latest = conversation.latest
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            HStack {
                Text(LioFaceToFaceCopy.languageName(spoken, mine ? language : (spoken == .chinese ? .chinese : .english)))
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                Spacer(minLength: 8)
                if let latest, latest.speaker == side.opposite {
                    Button { speak(latest.translated, as: spoken) } label: {
                        Label(LioFaceToFaceCopy.listen(spoken), systemImage: "speaker.wave.2")
                            .frame(minHeight: 44)
                    }
                    .accessibilityIdentifier("lio.face.\(mine ? "me" : "other").listen")
                }
                if mine {
                    Button { swapLanguages() } label: {
                        Label(language.text("Swap languages", "对调语言"), systemImage: "arrow.left.arrow.right")
                            .labelStyle(.iconOnly)
                            .frame(minWidth: 44, minHeight: 44)
                    }
                    .disabled(busy)
                    .accessibilityIdentifier("lio.face.swap")
                }
            }
            ScrollView {
                Group {
                    if let latest {
                        Text(latest.text(for: side))
                            .font(.title.weight(.semibold))
                            .foregroundStyle(LioTheme.ink)
                            .textSelection(.enabled)
                    } else {
                        Text(mine ? LioFaceToFaceCopy.waitingForYou(language, spoken: spoken)
                                  : LioFaceToFaceCopy.waiting(spoken))
                            .font(.body)
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .accessibilityIdentifier("lio.face.\(mine ? "me" : "other").text")
            }
            status(for: side)
            talkButton(side, spoken: spoken)
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }

    @ViewBuilder private func status(for side: Side) -> some View {
        let spokenLanguage: LioLanguage = conversation.language(of: side) == .chinese ? .chinese : .english
        if let attempt, attempt.speaker.opposite == side {
            ProgressView(LioFaceToFaceCopy.translating(spokenLanguage))
                .accessibilityIdentifier("lio.face.\(side == .me ? "me" : "other").busy")
        } else if let notice = notices[side] {
            // What the talk button says about the press in progress comes before an old problem, so a retry after a
            // failed recording shows "release to cancel" and the microphone notice, not the old line.
            VStack(alignment: .leading, spacing: 4) {
                Text(notice.text)
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                if notice.opensSettings {
                    Button(spokenLanguage.text("Open Settings", "打开设置")) {
                        if let url = URL(string: UIApplication.openSettingsURLString) { openURL(url) }
                    }
                    .font(.footnote.weight(.semibold))
                    .frame(minHeight: 44)
                    .accessibilityIdentifier("lio.face.\(side == .me ? "me" : "other").settings")
                }
            }
        } else if let prompt = prompts[side] {
            Text(prompt.text)
                .font(.footnote)
                .foregroundStyle(prompt.cancelling ? LioTheme.danger : LioTheme.inkSecondary)
        } else if let problem, problemSide == side {
            Text(LioFaceToFaceCopy.problem(problem, spokenLanguage))
                .font(.footnote)
                .foregroundStyle(LioTheme.danger)
                .accessibilityIdentifier("lio.face.\(side == .me ? "me" : "other").problem")
        }
    }

    private func talkButton(_ side: Side, spoken: LioTranslationLanguage) -> some View {
        let spokenLanguage: LioLanguage = spoken == .chinese ? .chinese : .english
        let title = side == .me ? LioFaceToFaceCopy.holdToTalk(spoken, language)
                                : LioFaceToFaceCopy.holdToTalkInOwnLanguage(spoken)
        return HStack(spacing: LioTheme.Spacing.xs) {
            LioRelayVoiceInput(
                language: spokenLanguage, source: spoken,
                enabled: enabled && !busy && prompts[side.opposite] == nil && relay != nil,
                isCurrent: isCurrent,
                onRecording: { recording in
                    guard isCurrent() else { return }
                    problem = nil
                    problemSide = side.opposite
                    speaker.stopSpeaking(at: .immediate)
                    attempt = Attempt(speaker: side, input: .recording(recording))
                },
                prompt: promptBinding(side), notice: noticeBinding(side),
                appearance: .panel(title: title), identifier: "lio.face.\(side == .me ? "me" : "other").voice")
            Button {
                typedDraft = ""
                typingSide = side
            } label: {
                Image(systemName: "keyboard")
                    .font(.title3.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .frame(width: 48, height: 48)
                    .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
            }
            .buttonStyle(.plain)
            .disabled(!enabled || busy || prompts[side.opposite] != nil || relay == nil)
            .accessibilityLabel(spokenLanguage.text("Type instead", "改为打字"))
            .accessibilityIdentifier("lio.face.\(side == .me ? "me" : "other").type")
        }
    }

    private func promptBinding(_ side: Side) -> Binding<LioVoicePrompt?> {
        Binding(get: { prompts[side] }, set: { prompts[side] = $0 })
    }

    private func noticeBinding(_ side: Side) -> Binding<LioTranslationInputNotice?> {
        Binding(get: { notices[side] }, set: { notices[side] = $0 })
    }

    // MARK: transcript

    private var transcript: some View {
        NavigationStack {
            List {
                if conversation.turns.isEmpty {
                    Text(language.text("Nothing said yet.", "还没有对话。"))
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                ForEach(conversation.turns.reversed()) { turn in
                    VStack(alignment: .leading, spacing: 4) {
                        Text(turn.speaker == .me ? language.text("You", "你") : language.text("Other person", "对方"))
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(LioTheme.inkSecondary)
                        Text(turn.original).font(.body)
                        Text(turn.translated).font(.body).foregroundStyle(LioTheme.inkSecondary)
                    }
                    .padding(.vertical, 2)
                    .accessibilityElement(children: .combine)
                }
            }
            .navigationTitle(language.text("Transcript", "对话记录"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button(language.text("Clear", "清空")) { conversation.clear(); showsTranscript = false }
                        .disabled(conversation.turns.isEmpty)
                        .accessibilityIdentifier("lio.face.clear")
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button(language.text("Done", "完成")) { showsTranscript = false }
                }
            }
        }
    }

    // MARK: actions

    private func swapLanguages() {
        speaker.stopSpeaking(at: .immediate)
        problem = nil
        conversation.swapLanguages()
    }

    private func speak(_ text: String, as spoken: LioTranslationLanguage) {
        speaker.stopSpeaking(at: .immediate)
        let utterance = AVSpeechUtterance(string: text)
        utterance.voice = AVSpeechSynthesisVoice(language: spoken.rawValue)
        speaker.speak(utterance)
    }

    private func translate(_ attempt: Attempt, using relay: LioRelayTranslationClient) async {
        let route = conversation.route(for: attempt.speaker)
        do {
            let payload: LioRelayTranslationRequest.Payload
            let isSpeech: Bool
            switch attempt.input {
            case .recording(let recording):
                payload = .wav(try recording.wireWAV())
                isSpeech = true
            case .text(let value):
                payload = .text(value)
                isSpeech = false
            }
            try Task.checkCancellation()
            guard !relay.requiresOriginalStore || history != nil else { throw LioRelayTranslationFailure.originalUnavailable }
            let original = try relayOriginals.request(source: route.source, target: route.target, payload: payload,
                                                       storage: history)
            let reply: LioRelayTranslationResponse
            do {
                reply = try await relay.translate(original)
            } catch LioRelayTranslationFailure.alreadyAccepted {
                guard self.attempt?.id == attempt.id else { return }
                guard isCurrent() else { finish(attempt.id, problem: nil); return }
                try relayOriginals.accept(original, storage: history)
                throw LioRelayTranslationFailure.alreadyAccepted
            }
            guard self.attempt?.id == attempt.id else { return }
            // The app went to the background or the session ended while the answer was on its way: drop it, and
            // free both buttons instead of leaving "translating" on screen.
            guard isCurrent() else { finish(attempt.id, problem: nil); return }
            if case .text(let source) = payload {
                guard LioFaceToFaceValidation.echoesSource(expected: source, actual: reply.items.first?.sourceText) else {
                    throw LioTranslationFailure.service
                }
            }
            guard let line = reply.items.first else {
                try relayOriginals.accept(original, storage: history)
                finish(attempt.id, problem: isSpeech ? .noRecognizedText(.speech) : .service)
                return
            }
            let entry = LioRecentTranslation(source: route.source, target: route.target, input: line.sourceText,
                                             output: line.translatedText, offline: false)
            _ = try? relayOriginals.deliver(original, entry: entry, storage: history)
            let turn = conversation.add(speaker: attempt.speaker, original: line.sourceText,
                                        translated: line.translatedText)
            finish(attempt.id, problem: nil)
            if readsAloud { speak(turn.translated, as: route.target) }
        } catch is CancellationError {
            finish(attempt.id, problem: nil)
        } catch LioRelayTranslationFailure.signInRequired {
            finish(attempt.id, problem: .signInRequired)
        } catch LioRelayTranslationFailure.accessDenied {
            finish(attempt.id, problem: .accessDenied)
        } catch LioRelayTranslationFailure.alreadyAccepted {
            finish(attempt.id, problem: .alreadyAccepted)
        } catch LioRelayTranslationFailure.invalidInput, LioRelayTranslationFailure.invalidAudio {
            if case .text = attempt.input { finish(attempt.id, problem: .tooLong) }
            else { finish(attempt.id, problem: .invalidRecording) }
        } catch let error as LioTranslationFailure {
            finish(attempt.id, problem: error)
        } catch {
            finish(attempt.id, problem: .service)
        }
    }

    private func finish(_ id: UUID, problem failure: LioTranslationFailure?) {
        guard attempt?.id == id else { return }
        // A recording that held no speech or an invalid/overlong input belongs to the speaker to fix; other errors go to the listener.
        let ownInput: Bool = {
            switch failure {
            case .noRecognizedText, .invalidRecording, .tooLong: true
            default: false
            }
        }()
        if let who = attempt?.speaker { problemSide = ownInput ? who : who.opposite }
        attempt = nil
        problem = failure
        // An old hint on that side (a press that was too short, say) would sit in front of the new problem.
        if failure != nil { notices[problemSide] = nil }
    }
}
#endif

enum LioFaceToFaceValidation {
    static func echoesSource(expected: String, actual: String?) -> Bool {
        guard let actual else { return false }
        return actual.utf8.elementsEqual(expected.utf8)
    }

    static func canSendTypedInput(
        trimmedText: String,
        enabled: Bool,
        busy: Bool,
        hasRelay: Bool,
        isCurrent: Bool,
        oppositeRecording: Bool = false
    ) -> Bool {
        !trimmedText.isEmpty && enabled && !busy && hasRelay && isCurrent && !oppositeRecording
    }
}
