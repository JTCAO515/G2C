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

    func message(_ language: LioLanguage,
                 source: LioTranslationLanguage? = nil,
                 target: LioTranslationLanguage? = nil) -> String {
        switch self {
        case .unsupportedSystem:
            return switch language {
            case .english: "Offline translation works on iOS 26 or later. Connect to the internet to translate."
            case .chinese: "离线翻译需要 iOS 26 或更高版本。请联网后翻译。"
            case .french: "La traduction hors ligne nécessite iOS 26 ou une version ultérieure. Connectez-vous pour traduire."
            case .japanese: "オフライン翻訳は iOS 26 以降で利用できます。翻訳するには接続してください。"
            case .russian: "Офлайн-перевод работает на iOS 26 и выше. Подключитесь к сети для перевода."
            case .spanish: "La traducción sin conexión funciona en iOS 26 o posterior. Conéctate para traducir."
            case .korean: "오프라인 번역은 iOS 26 이상에서 사용할 수 있습니다. 번역하려면 인터넷에 연결하세요."
            case .german: "Offline-Übersetzung funktioniert ab iOS 26. Verbinde dich zum Übersetzen mit dem Internet."
            }
        case .languageNotInstalled:
            if let source, let target {
                let first = source.displayName(in: language)
                let second = target.displayName(in: language)
                return switch language {
                case .english: "For offline translation, download \(first) and \(second) first: Settings > Apps > Translate > Downloaded Languages. Then try again."
                case .chinese: "离线翻译需要先下载\(first)和\(second)语言包：前往「设置」>「App」>「翻译」>「已下载的语言」，下载后再试。"
                case .french: "Pour traduire hors ligne, téléchargez d’abord \(first) et \(second) : Réglages > Apps > Traduire > Langues téléchargées. Réessayez ensuite."
                case .japanese: "オフライン翻訳を使うには、先に\(first)と\(second)をダウンロードしてください：「設定」>「アプリ」>「翻訳」>「ダウンロードされた言語」。"
                case .russian: "Для офлайн-перевода сначала скачайте языковые пакеты (\(first) и \(second)): Настройки > Приложения > Перевод > Загруженные языки. Затем повторите."
                case .spanish: "Para traducir sin conexión, descarga primero \(first) y \(second): Ajustes > Apps > Traducir > Idiomas descargados. Luego intenta de nuevo."
                case .korean: "오프라인 번역을 사용하려면 먼저 \(first) 및 \(second) 언어를 다운로드하세요: 설정 > 앱 > 번역 > 다운로드된 언어."
                case .german: "Für die Offline-Übersetzung lade zuerst \(first) und \(second) herunter: Einstellungen > Apps > Übersetzen > Geladene Sprachen. Versuche es dann erneut."
                }
            }
            return switch language {
            case .english: "For offline translation, download Chinese and English first: Settings > Apps > Translate > Downloaded Languages. Then try again."
            case .chinese: "离线翻译需要先下载中文和英文语言包：前往「设置」>「App」>「翻译」>「已下载的语言」，下载后再试。"
            case .french: "Pour traduire hors ligne, téléchargez d’abord le chinois et le français : Réglages > Apps > Traduire > Langues téléchargées. Réessayez ensuite."
            case .japanese: "オフライン翻訳を使うには、先に中国語と日本語をダウンロードしてください：「設定」>「アプリ」>「翻訳」>「ダウンロードされた言語」。"
            case .russian: "Для офлайн-перевода сначала скачайте китайский и русский языки: Настройки > Приложения > Перевод > Загруженные языки. Затем повторите."
            case .spanish: "Para traducir sin conexión, descarga primero chino y español: Ajustes > Apps > Traducir > Idiomas descargados. Luego intenta de nuevo."
            case .korean: "오프라인 번역을 사용하려면 먼저 중국어와 한국어를 다운로드하세요: 설정 > 앱 > 번역 > 다운로드된 언어."
            case .german: "Für die Offline-Übersetzung lade zuerst Chinesisch und Deutsch herunter: Einstellungen > Apps > Übersetzen > Geladene Sprachen. Versuche es dann erneut."
            }
        case .voiceNeedsConnection:
            return switch language {
            case .english: "Voice translation works only with a connection. Type or take a photo instead."
            case .chinese: "语音翻译需要联网。可以改用文字或拍照翻译。"
            case .french: "La traduction vocale nécessite une connexion. Saisissez du texte ou prenez une photo."
            case .japanese: "音声翻訳にはネット接続が必要です。文字入力または写真翻訳をご利用ください。"
            case .russian: "Голосовой перевод работает только с интернетом. Введите текст или сфотографируйте."
            case .spanish: "La traducción por voz solo funciona con conexión. Escribe o toma una foto."
            case .korean: "음성 번역은 인터넷 연결이 필요합니다. 대신 입력하거나 사진으로 번역하세요."
            case .german: "Sprachübersetzung funktioniert nur mit Internetverbindung. Tippe stattdessen oder mach ein Foto."
            }
        case .noText:
            return LioEmptyTranslationMedia.photo.recoveryText(language)
        case .failed:
            return switch language {
            case .english: "Offline translation didn’t work. Try again, or connect to the internet."
            case .chinese: "离线翻译没有成功。请重试，或联网后再翻译。"
            case .french: "La traduction hors ligne n’a pas fonctionné. Réessayez ou connectez-vous."
            case .japanese: "オフライン翻訳に失敗しました。もう一度試すか、接続して翻訳してください。"
            case .russian: "Офлайн-перевод не удался. Попробуйте снова или подключитесь к сети."
            case .spanish: "La traducción sin conexión no funcionó. Intenta de nuevo o conéctate a internet."
            case .korean: "오프라인 번역에 실패했어요. 다시 시도하거나 인터넷에 연결하세요."
            case .german: "Offline-Übersetzung hat nicht funktioniert. Versuche es erneut oder verbinde dich mit dem Internet."
            }
        }
    }
}

/// Device-side availability state derived from `LanguageAvailability` without touching the network.
enum LioLocalTranslationAvailability: Equatable, Sendable {
    case installed, supported, unsupported, unavailable

    func hint(source: LioTranslationLanguage,
              target: LioTranslationLanguage,
              language: LioLanguage) -> String? {
        switch self {
        case .installed:
            return nil
        case .supported:
            return LioLocalTranslationFailure.languageNotInstalled.message(language, source: source, target: target)
        case .unsupported:
            let first = source.displayName(in: language)
            let second = target.displayName(in: language)
            return switch language {
            case .english: "Offline translation isn’t available for \(first) and \(second) on this device. Connect to the internet to translate."
            case .chinese: "此设备暂不支持\(first)和\(second)的离线翻译。请联网后翻译。"
            case .french: "La traduction hors ligne n’est pas disponible pour \(first) et \(second) sur cet appareil. Connectez-vous pour traduire."
            case .japanese: "この端末では\(first)と\(second)のオフライン翻訳を利用できません。接続して翻訳してください。"
            case .russian: "Офлайн-перевод для пары \(first) — \(second) недоступен на этом устройстве. Подключитесь к сети."
            case .spanish: "La traducción sin conexión no está disponible para \(first) y \(second) en este dispositivo. Conéctate para traducir."
            case .korean: "이 기기에서는 \(first)와 \(second) 오프라인 번역을 사용할 수 없습니다. 인터넷에 연결하세요."
            case .german: "Offline-Übersetzung ist für \(first) und \(second) auf diesem Gerät nicht verfügbar. Verbinde dich zum Übersetzen mit dem Internet."
            }
        case .unavailable:
            return LioLocalTranslationFailure.unsupportedSystem.message(language)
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
    func lines(in image: Data, source: LioTranslationLanguage, target: LioTranslationLanguage) async throws -> [String]
}

extension LioLocalTextReading {
    func lines(in image: Data, source: LioTranslationLanguage, target: LioTranslationLanguage) async throws -> [String] {
        try await lines(in: image)
    }
}

extension LioTranslationLanguage {
    var localeLanguage: Locale.Language {
        Locale.Language(identifier: bcp47)
    }

    /// Recognition language list for `VNRecognizeTextRequest`, prioritizing `source` then `target`.
    static func visionRecognitionLanguages(source: LioTranslationLanguage,
                                           target: LioTranslationLanguage) -> [String] {
        var ordered: [String] = []
        for tag in [source.visionRecognitionLanguage, target.visionRecognitionLanguage] where !ordered.contains(tag) {
            ordered.append(tag)
        }
        return ordered
    }
}

/// The system's Translation framework, with installed languages only: it never downloads or asks the network.
struct LioSystemTranslator: LioLocalTranslating {
    static func availability(from source: LioTranslationLanguage,
                             to target: LioTranslationLanguage) async -> LioLocalTranslationAvailability {
        #if canImport(Translation)
        guard #available(iOS 26.0, macOS 26.0, *) else { return .unavailable }
        switch await LanguageAvailability().status(from: source.localeLanguage, to: target.localeLanguage) {
        case .installed: return .installed
        case .supported: return .supported
        case .unsupported: return .unsupported
        @unknown default: return .unavailable
        }
        #else
        return .unavailable
        #endif
    }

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

/// Vision's text recognition, run on this phone, using BCP-47 tags for the selected language pair.
struct LioSystemTextReader: LioLocalTextReading {
    func lines(in image: Data) async throws -> [String] {
        try await lines(in: image, source: .chinese, target: .english)
    }

    func lines(in image: Data, source: LioTranslationLanguage,
               target: LioTranslationLanguage) async throws -> [String] {
        #if canImport(Vision)
        let recognitionLanguages = LioTranslationLanguage.visionRecognitionLanguages(source: source, target: target)
        return try await Task.detached(priority: .userInitiated) {
            let request = VNRecognizeTextRequest()
            request.recognitionLevel = .accurate
            request.recognitionLanguages = recognitionLanguages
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
            lines = try await reader.lines(in: photo, source: source, target: target)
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
