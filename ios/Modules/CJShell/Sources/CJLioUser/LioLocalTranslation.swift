import Foundation
#if canImport(Translation)
import Translation
#endif
#if canImport(Vision)
import Vision
#endif

/// #2854 (A-10): translation without a connection, done on this phone. Nothing here sends anything to a server: text
/// goes to the system's Translation framework with languages already downloaded, and photos are read with Vision.
enum LioLocalTranslationFailure: Error, Equatable, Sendable {
    /// Translation on the phone requires iOS 26 (a session for installed languages only).
    case unsupportedSystem
    /// The language pair is not downloaded on this phone; the system's Translate settings can download it.
    case languageNotInstalled
    /// Voice uses the online service only.
    case voiceNeedsConnection
    case noText
    case failed

    func message(_ language: LioLanguage) -> String {
        switch self {
        case .unsupportedSystem:
            language.text("Offline translation works on iOS 26 or later. Connect to the internet to translate.",
                          "离线翻译需要 iOS 26 或更高版本。请联网后翻译。")
        case .languageNotInstalled:
            language.text("For offline translation, download Chinese and English first: Settings > Apps > Translate > Downloaded Languages. Then try again.",
                          "离线翻译需要先下载中文和英文语言包：前往「设置」>「App」>「翻译」>「已下载的语言」，下载后再试。")
        case .voiceNeedsConnection:
            language.text("Voice translation works only with a connection. Type or take a photo instead.",
                          "语音翻译需要联网。可以改用文字或拍照翻译。")
        case .noText:
            language.text("No text found. Try another angle.", "没有识别到文字，请换个角度重拍")
        case .failed:
            language.text("Offline translation didn’t work. Try again, or connect to the internet.",
                          "离线翻译没有成功。请重试，或联网后再翻译。")
        }
    }
}

/// Translates lines on this phone. Tests use a stand-in.
protocol LioLocalTranslating: Sendable {
    func translate(_ lines: [String], from source: LioTranslationLanguage,
                   to target: LioTranslationLanguage) async throws -> [String]
}

/// Reads the text in a photo on this phone. Tests use a stand-in.
protocol LioLocalTextReading: Sendable {
    func lines(in image: Data) async throws -> [String]
}

extension LioTranslationLanguage {
    var localeLanguage: Locale.Language {
        switch self {
        case .english: Locale.Language(identifier: "en")
        case .chinese: Locale.Language(identifier: "zh-Hans")
        }
    }
}

/// The system's Translation framework, with installed languages only: it never downloads or asks the network.
struct LioSystemTranslator: LioLocalTranslating {
    func translate(_ lines: [String], from source: LioTranslationLanguage,
                   to target: LioTranslationLanguage) async throws -> [String] {
        #if canImport(Translation)
        guard #available(iOS 26.0, macOS 26.0, *) else { throw LioLocalTranslationFailure.unsupportedSystem }
        let from = source.localeLanguage, to = target.localeLanguage
        guard await LanguageAvailability().status(from: from, to: to) == .installed else {
            throw LioLocalTranslationFailure.languageNotInstalled
        }
        let session = TranslationSession(installedSource: from, target: to)
        do {
            let responses = try await session.translations(from: lines.map { .init(sourceText: $0) })
            guard responses.count == lines.count else { throw LioLocalTranslationFailure.failed }
            return responses.map(\.targetText)
        } catch let failure as LioLocalTranslationFailure {
            throw failure
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            throw LioLocalTranslationFailure.failed
        }
        #else
        throw LioLocalTranslationFailure.unsupportedSystem
        #endif
    }
}

/// Vision's text recognition, run on this phone, for Chinese and English.
struct LioSystemTextReader: LioLocalTextReading {
    func lines(in image: Data) async throws -> [String] {
        #if canImport(Vision)
        try await Task.detached(priority: .userInitiated) {
            let request = VNRecognizeTextRequest()
            request.recognitionLevel = .accurate
            request.recognitionLanguages = ["zh-Hans", "en-US"]
            request.usesLanguageCorrection = true
            let handler = VNImageRequestHandler(data: image)
            do { try handler.perform([request]) } catch { throw LioLocalTranslationFailure.failed }
            let lines = (request.results ?? []).compactMap { $0.topCandidates(1).first?.string }
            return LioLocalTranslation.cleaned(lines)
        }.value
        #else
        throw LioLocalTranslationFailure.unsupportedSystem
        #endif
    }
}

enum LioLocalTranslation {
    /// Blank and repeated whitespace lines are dropped; the order is the reading order Vision gives.
    static func cleaned(_ lines: [String]) -> [String] {
        lines.map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }.filter { !$0.isEmpty }
    }

    /// Whether this attempt goes to the phone instead of the online service: only with the offline switch on and no
    /// connection. Voice is never local; it gets its own message.
    /// The connection is only asked about with the offline switch on, so a build with it off never starts the monitor.
    static func usesPhone(offlineMode: Bool, isOffline: @autoclosure () -> Bool) -> Bool { offlineMode && isOffline() }

    /// Reads (for a photo) and translates on the phone. Returns the source lines and their translations, paired.
    static func run(text: [String], photo: Data?, source: LioTranslationLanguage, target: LioTranslationLanguage,
                    translator: LioLocalTranslating, reader: LioLocalTextReading) async throws -> (source: [String], translated: [String]) {
        let lines: [String]
        if let photo {
            lines = try await reader.lines(in: photo)
        } else {
            // Typed text goes as one piece, as the online service gets it, so sentences keep their context.
            lines = cleaned([text.joined(separator: "\n")])
        }
        guard !lines.isEmpty else { throw LioLocalTranslationFailure.noText }
        try Task.checkCancellation()
        let translated = try await translator.translate(lines, from: source, to: target)
        guard translated.count == lines.count else { throw LioLocalTranslationFailure.failed }
        return (lines, translated)
    }
}
