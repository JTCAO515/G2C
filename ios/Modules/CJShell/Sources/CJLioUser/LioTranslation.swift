import Darwin
import Foundation

enum LioTranslationLanguage: String, CaseIterable, Codable, Sendable {
    case english = "en-US"
    case chinese = "zh-CN"
    case french = "fr-FR"
    case japanese = "ja-JP"
    case russian = "ru-RU"
    case spanish = "es"
    case korean = "ko-KR"
    case german = "de-DE"

    init(appLanguage: LioLanguage) {
        switch appLanguage {
        case .english: self = .english
        case .chinese: self = .chinese
        case .french: self = .french
        case .japanese: self = .japanese
        case .russian: self = .russian
        case .spanish: self = .spanish
        case .korean: self = .korean
        case .german: self = .german
        }
    }

    init(from decoder: any Decoder) throws {
        let container = try decoder.singleValueContainer()
        let raw = try container.decode(String.self)
        if let exact = Self(rawValue: raw) {
            self = exact
        } else if let supported = LioLanguage.parseSupported(raw) {
            self = Self(appLanguage: supported)
        } else {
            throw DecodingError.dataCorruptedError(
                in: container,
                debugDescription: "Unsupported translation language: \(raw)"
            )
        }
    }

    func encode(to encoder: any Encoder) throws {
        var container = encoder.singleValueContainer()
        try container.encode(rawValue)
    }

    var appLanguage: LioLanguage {
        switch self {
        case .english: .english
        case .chinese: .chinese
        case .french: .french
        case .japanese: .japanese
        case .russian: .russian
        case .spanish: .spanish
        case .korean: .korean
        case .german: .german
        }
    }

    /// Canonical BCP-47 tag reused from `LioLanguage`.
    var bcp47: String { appLanguage.bcp47 }

    /// Short wire code shared with backend APIs (`en`, `zh`, `fr`, `ja`, `ru`, `es`, `ko`, `de`).
    var wireCode: String { appLanguage.wireCode }

    /// BCP-47 tag passed to `AVSpeechSynthesisVoice(language:)`.
    var speechSynthesisLanguage: String { rawValue }

    /// BCP-47 tag used for speech recognition metadata/locale mapping.
    var speechRecognitionLanguage: String { rawValue }

    /// BCP-47 tag passed to `VNRecognizeTextRequest.recognitionLanguages` (Vision accurate set).
    var visionRecognitionLanguage: String {
        switch self {
        case .english: "en-US"
        case .chinese: "zh-Hans"
        case .french: "fr-FR"
        case .japanese: "ja-JP"
        case .russian: "ru-RU"
        case .spanish: "es-ES"
        case .korean: "ko-KR"
        case .german: "de-DE"
        }
    }

    /// Autonym reused from `LioLanguage.nativeDisplayName`.
    var nativeDisplayName: String { appLanguage.nativeDisplayName }

    /// Enabled translation languages in canonical picker order, gated by `policy`.
    static func enabledCases(for policy: LioI18nPolicy = .defaultPolicy) -> [LioTranslationLanguage] {
        policy.orderedEnabledLanguages.map(Self.init(appLanguage:))
    }

    /// Default source/target pair for the Translation tool.
    /// Chinese UI keeps `en -> zh`; non-Chinese UI opens as `traveller -> zh`.
    static func defaultPair(for appLanguage: LioLanguage) -> (source: LioTranslationLanguage, target: LioTranslationLanguage) {
        if appLanguage == .chinese {
            return (.english, .chinese)
        }
        return (LioTranslationLanguage(appLanguage: appLanguage), .chinese)
    }

    /// Policy-gated default pair so disabled app languages fall back safely to `en -> zh`.
    static func defaultPair(
        for appLanguage: LioLanguage,
        policy: LioI18nPolicy
    ) -> (source: LioTranslationLanguage, target: LioTranslationLanguage) {
        defaultPair(for: policy.effectiveLanguage(for: appLanguage))
    }

    /// Localized name of this translation language in each of the 8 app languages.
    func displayName(in language: LioLanguage) -> String {
        switch language {
        case .english:
            switch self {
            case .english: "English"
            case .chinese: "Chinese"
            case .french: "French"
            case .japanese: "Japanese"
            case .russian: "Russian"
            case .spanish: "Spanish"
            case .korean: "Korean"
            case .german: "German"
            }
        case .chinese:
            switch self {
            case .english: "英文"
            case .chinese: "中文"
            case .french: "法文"
            case .japanese: "日文"
            case .russian: "俄文"
            case .spanish: "西班牙文"
            case .korean: "韩文"
            case .german: "德文"
            }
        case .french:
            switch self {
            case .english: "Anglais"
            case .chinese: "Chinois"
            case .french: "Français"
            case .japanese: "Japonais"
            case .russian: "Russe"
            case .spanish: "Espagnol"
            case .korean: "Coréen"
            case .german: "Allemand"
            }
        case .japanese:
            switch self {
            case .english: "英語"
            case .chinese: "中国語"
            case .french: "フランス語"
            case .japanese: "日本語"
            case .russian: "ロシア語"
            case .spanish: "スペイン語"
            case .korean: "韓国語"
            case .german: "ドイツ語"
            }
        case .russian:
            switch self {
            case .english: "Английский"
            case .chinese: "Китайский"
            case .french: "Французский"
            case .japanese: "Японский"
            case .russian: "Русский"
            case .spanish: "Испанский"
            case .korean: "Корейский"
            case .german: "Немецкий"
            }
        case .spanish:
            switch self {
            case .english: "Inglés"
            case .chinese: "Chino"
            case .french: "Francés"
            case .japanese: "Japonés"
            case .russian: "Ruso"
            case .spanish: "Español"
            case .korean: "Coreano"
            case .german: "Alemán"
            }
        case .korean:
            switch self {
            case .english: "영어"
            case .chinese: "중국어"
            case .french: "프랑스어"
            case .japanese: "일본어"
            case .russian: "러시아어"
            case .spanish: "스페인어"
            case .korean: "한국어"
            case .german: "독일어"
            }
        case .german:
            switch self {
            case .english: "Englisch"
            case .chinese: "Chinesisch"
            case .french: "Französisch"
            case .japanese: "Japanisch"
            case .russian: "Russisch"
            case .spanish: "Spanisch"
            case .korean: "Koreanisch"
            case .german: "Deutsch"
            }
        }
    }

    /// Natural inline name for sentences in languages that inflect or lowercase language names.
    func sentenceName(in language: LioLanguage) -> String {
        switch language {
        case .french:
            displayName(in: .french).lowercased(with: language.locale)
        case .spanish:
            displayName(in: .spanish).lowercased(with: language.locale)
        case .russian:
            switch self {
            case .english: "по-английски"
            case .chinese: "по-китайски"
            case .french: "по-французски"
            case .japanese: "по-японски"
            case .russian: "по-русски"
            case .spanish: "по-испански"
            case .korean: "по-корейски"
            case .german: "по-немецки"
            }
        case .english, .chinese, .japanese, .korean, .german:
            displayName(in: language)
        }
    }
}

struct LioTranslationPresentation {
    enum Mode: String, CaseIterable {
        case text, voice, photo
    }

    private(set) var mode: Mode = .text
    private(set) var isHistoryOpen = false
    private(set) var captureID = UUID()

    mutating func select(_ mode: Mode) {
        guard self.mode != mode else { return }
        self.mode = mode
        captureID = UUID()
    }

    mutating func setHistoryOpen(_ open: Bool) {
        guard isHistoryOpen != open else { return }
        isHistoryOpen = open
        if open { captureID = UUID() }
    }

    func acceptsCapture(_ mode: Mode, id: UUID) -> Bool {
        self.mode == mode && !isHistoryOpen && captureID == id
    }
}

struct LioTranslationRequest: Sendable {
    let source: LioTranslationLanguage
    let target: LioTranslationLanguage
    let text: [String]
}

enum LioTranslationFailure: Error, Equatable, Sendable {
    case network, quota, service, timedOut
    case signInRequired, accessDenied, alreadyAccepted, tooLong, unreadableImage
    case noRecognizedText(LioEmptyTranslationMedia)
    case invalidRecording

}

enum LioEmptyTranslationMedia: Equatable, Sendable {
    case speech, photo

    init(kind: LioRelayTranslationRequest.Kind) {
        self = kind == .image ? .photo : .speech
    }

    func recoveryText(_ language: LioLanguage) -> String {
        switch self {
        case .speech:
            switch language {
            case .english: "Didn't catch that. Please try again."
            case .chinese: "没有听清，请再说一遍"
            case .french: "Je n’ai pas bien compris. Veuillez réessayer."
            case .japanese: "聞き取れませんでした。もう一度お試しください。"
            case .russian: "Не расслышали. Пожалуйста, попробуйте ещё раз."
            case .spanish: "No se entendió. Intenta de nuevo."
            case .korean: "잘 듣지 못했어요. 다시 말씀해 주세요."
            case .german: "Das habe ich nicht verstanden. Bitte versuche es noch einmal."
            }
        case .photo:
            switch language {
            case .english: "No text found. Try another angle."
            case .chinese: "没有识别到文字，请换个角度重拍"
            case .french: "Aucun texte détecté. Essayez sous un autre angle."
            case .japanese: "文字が見つかりませんでした。別の角度でお試しください。"
            case .russian: "Текст не найден. Попробуйте другой ракурс."
            case .spanish: "No se encontró texto. Prueba desde otro ángulo."
            case .korean: "텍스트를 찾지 못했어요. 다른 각도에서 다시 찍어 주세요."
            case .german: "Kein Text gefunden. Versuche einen anderen Winkel."
            }
        }
    }
}

struct LioTranslationResult: Equatable, Sendable {
    let text: [String]
}

struct LioRecentTranslation: Codable, Equatable, Identifiable {
    var id = UUID()
    let source: LioTranslationLanguage
    let target: LioTranslationLanguage
    let input: String
    let output: String
    let offline: Bool
}

@MainActor public struct LioTranslationHistory {
    public static let directoryName = "translation-history"
    public static let fileName = "recent.json"
    public static let relayOriginalsFileName = "relay-originals.json"
    private let directory: URL
    private let isCurrent: @MainActor () -> Bool
    private var file: URL { directory.appendingPathComponent(Self.fileName) }

    public init(directory: URL, isCurrent: @escaping @MainActor () -> Bool) {
        self.directory = directory
        self.isCurrent = isCurrent
    }

    init(directory: URL) {
        self.init(directory: directory, isCurrent: { true })
    }

    private func requireCurrent() throws {
        guard isCurrent() else { throw CancellationError() }
    }

    func load() throws -> [LioRecentTranslation] {
        try requireCurrent()
        do {
            return try JSONDecoder().decode([LioRecentTranslation].self, from: Data(contentsOf: file))
        } catch let error as CocoaError where error.code == .fileReadNoSuchFile {
            return []
        }
    }

    func record(_ entry: LioRecentTranslation) throws -> [LioRecentTranslation] {
        let entries = try Array(([entry] + load()).prefix(20))
        try save(entries)
        return entries
    }

    func save(_ entries: [LioRecentTranslation]) throws {
        let data = try JSONEncoder().encode(Array(entries.prefix(20)))
        try protectedWrite(data, to: file)
    }

    func loadRelayOriginals() throws -> Data? {
        try requireCurrent()
        let path = directory.appendingPathComponent(Self.relayOriginalsFileName)
        do { return try Data(contentsOf: path) }
        catch let error as CocoaError where error.code == .fileReadNoSuchFile { return nil }
    }

    func saveRelayOriginals(_ data: Data) throws {
        try protectedWrite(data, to: directory.appendingPathComponent(Self.relayOriginalsFileName))
    }

    private func protectedWrite(_ data: Data, to destination: URL) throws {
        try requireCurrent()
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        var localDirectory = directory
        var backup = URLResourceValues()
        backup.isExcludedFromBackup = true
        try localDirectory.setResourceValues(backup)
        try data.write(to: destination, options: [.atomic, .completeFileProtection])
        try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: destination.path)
        try sync(destination, access: O_RDWR)
        try sync(directory, access: O_RDONLY | O_DIRECTORY)
        try sync(directory.deletingLastPathComponent(), access: O_RDONLY | O_DIRECTORY)
    }

    private func sync(_ path: URL, access: Int32) throws {
        let descriptor = open(path.path, access | O_NOFOLLOW | O_CLOEXEC)
        guard descriptor >= 0 else { throw CocoaError(.fileWriteUnknown) }
        defer { close(descriptor) }
        guard fsync(descriptor) == 0 else { throw CocoaError(.fileWriteUnknown) }
    }

    func clear() throws {
        try requireCurrent()
        do {
            try FileManager.default.removeItem(at: file)
        } catch let error as CocoaError where error.code == .fileNoSuchFile {
        }
    }
}

/// A short message shown above the translation input bar, such as a denied permission.
struct LioTranslationInputNotice: Equatable, Sendable {
    let text: String
    var opensSettings = false
}

/// Press-and-hold voice input: hold the microphone, release to translate, slide up to cancel.
enum LioHoldToTalk {
    enum Release: Equatable { case translate, tooShort, cancel }

    static let minimumDuration: TimeInterval = 0.4
    static let cancelDistance: CGFloat = 70

    static func isCancelling(dragHeight: CGFloat) -> Bool { dragHeight < -cancelDistance }

    static func release(recordingStartedAt start: Date?, at end: Date, dragHeight: CGFloat) -> Release {
        if isCancelling(dragHeight: dragHeight) { return .cancel }
        guard let start, end.timeIntervalSince(start) >= minimumDuration else { return .tooShort }
        return .translate
    }

    static func hint(_ release: Release, language: LioLanguage) -> String? {
        guard release == .tooShort else { return nil }
        return switch language {
        case .english: "Hold to talk, release to translate"
        case .chinese: "按住说话，松开即翻译"
        case .french: "Maintenez pour parler, relâchez pour traduire"
        case .japanese: "長押しして話し、離すと翻訳"
        case .russian: "Удерживайте, чтобы говорить, отпустите для перевода"
        case .spanish: "Mantén presionado para hablar y suelta para traducir"
        case .korean: "길게 눌러 말하고 떼면 번역돼요"
        case .german: "Zum Sprechen halten, zum Übersetzen loslassen"
        }
    }

    static func recordingPrompt(cancelling: Bool, language: LioLanguage) -> String {
        if cancelling {
            return switch language {
            case .english: "Release to cancel"
            case .chinese: "松开取消"
            case .french: "Relâchez pour annuler"
            case .japanese: "離してキャンセル"
            case .russian: "Отпустите для отмены"
            case .spanish: "Suelta para cancelar"
            case .korean: "떼어서 취소"
            case .german: "Loslassen zum Abbrechen"
            }
        }
        return switch language {
        case .english: "Release to translate, slide up to cancel"
        case .chinese: "松开翻译，上滑取消"
        case .french: "Relâchez pour traduire, glissez vers le haut pour annuler"
        case .japanese: "離して翻訳、上にスワイプしてキャンセル"
        case .russian: "Отпустите для перевода, проведите вверх для отмены"
        case .spanish: "Suelta para traducir, desliza hacia arriba para cancelar"
        case .korean: "떼면 번역, 위로 밀어 취소"
        case .german: "Loslassen zum Übersetzen, nach oben wischen zum Abbrechen"
        }
    }
}

/// 8-language UI copy shared by `LioTextTranslationView` and `LioFaceToFaceCopy` (Foundation-only for host tests).
enum LioTranslationCopy {
    static func title(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Translation"
        case .chinese: "翻译"
        case .french: "Traduction"
        case .japanese: "翻訳"
        case .russian: "Перевод"
        case .spanish: "Traducción"
        case .korean: "번역"
        case .german: "Übersetzung"
        }
    }

    static func historyTitle(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Recent translations"
        case .chinese: "最近翻译"
        case .french: "Traductions récentes"
        case .japanese: "最近の翻訳"
        case .russian: "Недавние переводы"
        case .spanish: "Traducciones recientes"
        case .korean: "최근 번역"
        case .german: "Letzte Übersetzungen"
        }
    }

    static func done(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Done"
        case .chinese: "完成"
        case .french: "Terminé"
        case .japanese: "完了"
        case .russian: "Готово"
        case .spanish: "Listo"
        case .korean: "완료"
        case .german: "Fertig"
        }
    }

    static func surfaceMode(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Translation mode"
        case .chinese: "翻译模式"
        case .french: "Mode de traduction"
        case .japanese: "翻訳モード"
        case .russian: "Режим перевода"
        case .spanish: "Modo de traducción"
        case .korean: "번역 모드"
        case .german: "Übersetzungsmodus"
        }
    }

    static func translateTab(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Translate"
        case .chinese: "翻译"
        case .french: "Traduire"
        case .japanese: "翻訳"
        case .russian: "Перевод"
        case .spanish: "Traducir"
        case .korean: "번역"
        case .german: "Übersetzen"
        }
    }

    static func scanTab(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Scan"
        case .chinese: "扫描"
        case .french: "Scanner"
        case .japanese: "スキャン"
        case .russian: "Скан"
        case .spanish: "Escanear"
        case .korean: "스캔"
        case .german: "Scannen"
        }
    }

    static func quickPhotoScan(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Photo"
        case .chinese: "拍照译"
        case .french: "Photo"
        case .japanese: "写真"
        case .russian: "Фото"
        case .spanish: "Foto"
        case .korean: "사진"
        case .german: "Foto"
        }
    }

    static func quickLibraryScan(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Library"
        case .chinese: "相册译"
        case .french: "Galerie"
        case .japanese: "写真選ぶ"
        case .russian: "Галерея"
        case .spanish: "Galería"
        case .korean: "앨범"
        case .german: "Mediathek"
        }
    }

    static func quickMenuScan(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Menu"
        case .chinese: "扫菜单"
        case .french: "Menu"
        case .japanese: "メニュー"
        case .russian: "Меню"
        case .spanish: "Menú"
        case .korean: "메뉴"
        case .german: "Speisekarte"
        }
    }

    static func quickScanHint(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Snap signs, labels or menus"
        case .chinese: "拍路牌、标签或菜单，图中直译"
        case .french: "Scannez panneaux, étiquettes ou menus"
        case .japanese: "看板・ラベル・メニューを撮影して翻訳"
        case .russian: "Снимайте вывески, этикетки или меню"
        case .spanish: "Escanea carteles, etiquetas o menús"
        case .korean: "표지판·라벨·메뉴를 찍어 번역"
        case .german: "Schilder, Etiketten oder Speisekarten scannen"
        }
    }

    static func askLioPrefix(_ language: LioLanguage) -> String {
        switch language {
        case .english: "About this translation: "
        case .chinese: "这句翻译："
        case .french: "À propos de cette traduction : "
        case .japanese: "この翻訳について："
        case .russian: "Об этом переводе: "
        case .spanish: "Sobre esta traducción: "
        case .korean: "이 번역에 대해: "
        case .german: "Zu dieser Übersetzung: "
        }
    }

    static func from(_ language: LioLanguage) -> String {
        switch language {
        case .english: "From"
        case .chinese: "源语言"
        case .french: "De"
        case .japanese: "翻訳元"
        case .russian: "С языка"
        case .spanish: "De"
        case .korean: "출발 언어"
        case .german: "Von"
        }
    }

    static func to(_ language: LioLanguage) -> String {
        switch language {
        case .english: "To"
        case .chinese: "目标语言"
        case .french: "Vers"
        case .japanese: "翻訳先"
        case .russian: "На язык"
        case .spanish: "A"
        case .korean: "도착 언어"
        case .german: "Nach"
        }
    }

    static func swapLanguages(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Swap languages"
        case .chinese: "互换语言"
        case .french: "Inverser les langues"
        case .japanese: "言語を入れ替え"
        case .russian: "Поменять языки местами"
        case .spanish: "Intercambiar idiomas"
        case .korean: "언어 바꾸기"
        case .german: "Sprachen tauschen"
        }
    }

    static func openSettings(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Open Settings"
        case .chinese: "打开设置"
        case .french: "Ouvrir Réglages"
        case .japanese: "設定を開く"
        case .russian: "Открыть настройки"
        case .spanish: "Abrir Ajustes"
        case .korean: "설정 열기"
        case .german: "Einstellungen öffnen"
        }
    }

    static func inputPlaceholder(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Type, or hold the mic to talk"
        case .chinese: "输入文字，或按住麦克风说话"
        case .french: "Écrivez ou maintenez le micro pour parler"
        case .japanese: "入力するか、マイクを長押しして話す"
        case .russian: "Введите текст или удерживайте микрофон"
        case .spanish: "Escribe o mantén el micrófono para hablar"
        case .korean: "입력하거나 마이크를 길게 눌러 말하세요"
        case .german: "Tippen oder Mikrofon zum Sprechen halten"
        }
    }

    static func inputAccessibilityLabel(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Text to translate"
        case .chinese: "要翻译的文本"
        case .french: "Texte à traduire"
        case .japanese: "翻訳するテキスト"
        case .russian: "Текст для перевода"
        case .spanish: "Texto para traducir"
        case .korean: "번역할 텍스트"
        case .german: "Zu übersetzender Text"
        }
    }

    static func youSaidPrefix(_ language: LioLanguage) -> String {
        switch language {
        case .english: "You said: "
        case .chinese: "你说的："
        case .french: "Vous avez dit : "
        case .japanese: "話した内容："
        case .russian: "Вы сказали: "
        case .spanish: "Dijiste: "
        case .korean: "말한 내용: "
        case .german: "Du hast gesagt: "
        }
    }

    static func onPhoneNotice(_ language: LioLanguage) -> String {
        switch language {
        case .english: "No connection: text and photos are translated on this phone."
        case .chinese: "没有网络：文字和拍照翻译会在本机完成。"
        case .french: "Hors ligne : le texte et les photos sont traduits sur cet appareil."
        case .japanese: "オフライン：テキストと写真の翻訳はこの端末で行われます。"
        case .russian: "Нет сети: текст и фото переводятся на этом устройстве."
        case .spanish: "Sin conexión: el texto y las fotos se traducen en este teléfono."
        case .korean: "오프라인: 텍스트와 사진 번역이 이 기기에서 처리됩니다."
        case .german: "Keine Verbindung: Text und Fotos werden auf diesem iPhone übersetzt."
        }
    }

    static func retry(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Retry"
        case .chinese: "重试"
        case .french: "Réessayer"
        case .japanese: "再試行"
        case .russian: "Повторить"
        case .spanish: "Reintentar"
        case .korean: "다시 시도"
        case .german: "Erneut versuchen"
        }
    }

    static func emptyTitle(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Translations appear here"
        case .chinese: "译文会显示在这里"
        case .french: "Les traductions s’affichent ici"
        case .japanese: "翻訳結果がここに表示されます"
        case .russian: "Здесь появится перевод"
        case .spanish: "Las traducciones aparecen aquí"
        case .korean: "번역 결과가 여기에 표시됩니다"
        case .german: "Übersetzungen erscheinen hier"
        }
    }

    static func emptyTypeHint(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Type below and tap the arrow"
        case .chinese: "在下方输入文字，点箭头翻译"
        case .french: "Écrivez ci-dessous et touchez la flèche"
        case .japanese: "下に入力して矢印をタップ"
        case .russian: "Введите текст ниже и нажмите стрелку"
        case .spanish: "Escribe abajo y toca la flecha"
        case .korean: "아래에 입력하고 화살표를 탭하세요"
        case .german: "Unten tippen und auf den Pfeil tippen"
        }
    }

    static func emptyVoiceHint(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Hold the mic, speak, then release"
        case .chinese: "按住麦克风说话，松开即翻译"
        case .french: "Maintenez le micro, parlez, puis relâchez"
        case .japanese: "マイクを長押しして話し、離すと翻訳"
        case .russian: "Удерживайте микрофон, говорите и отпустите"
        case .spanish: "Mantén el micrófono, habla y suelta"
        case .korean: "마이크를 길게 눌러 말하고 떼세요"
        case .german: "Mikrofon halten, sprechen und loslassen"
        }
    }

    static func emptyPhotoHint(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Tap the camera to take or choose a photo"
        case .chinese: "点相机，拍照或从相册选图"
        case .french: "Touchez la caméra pour prendre ou choisir une photo"
        case .japanese: "カメラをタップして撮影または写真を選択"
        case .russian: "Нажмите камеру, чтобы снять или выбрать фото"
        case .spanish: "Toca la cámara para tomar o elegir una foto"
        case .korean: "카메라를 탭해 촬영하거나 사진을 선택하세요"
        case .german: "Auf die Kamera tippen, um ein Foto aufzunehmen oder auszuwählen"
        }
    }

    static func historyUnavailable(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Translation history is temporarily unavailable."
        case .chinese: "暂时无法访问翻译记录。"
        case .french: "L’historique de traduction est temporairement indisponible."
        case .japanese: "翻訳履歴は一時的に利用できません。"
        case .russian: "История переводов временно недоступна."
        case .spanish: "El historial de traducciones no está disponible por ahora."
        case .korean: "번역 기록을 일시적으로 불러올 수 없습니다."
        case .german: "Der Übersetzungsverlauf ist vorübergehend nicht verfügbar."
        }
    }

    static func historyEmpty(_ language: LioLanguage) -> String {
        switch language {
        case .english: "No recent translations."
        case .chinese: "暂无翻译记录。"
        case .french: "Aucune traduction récente."
        case .japanese: "最近の翻訳はありません。"
        case .russian: "Пока нет недавних переводов."
        case .spanish: "No hay traducciones recientes."
        case .korean: "최근 번역이 없습니다."
        case .german: "Keine letzten Übersetzungen."
        }
    }

    static func closeHistory(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Close history"
        case .chinese: "关闭翻译记录"
        case .french: "Fermer l’historique"
        case .japanese: "履歴を閉じる"
        case .russian: "Закрыть историю"
        case .spanish: "Cerrar historial"
        case .korean: "기록 닫기"
        case .german: "Verlauf schließen"
        }
    }

    static func clearHistoryPrompt(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Clear recent translations?"
        case .chinese: "清除最近翻译？"
        case .french: "Effacer les traductions récentes ?"
        case .japanese: "最近の翻訳を消去しますか？"
        case .russian: "Очистить недавние переводы?"
        case .spanish: "¿Borrar traducciones recientes?"
        case .korean: "최근 번역을 지울까요?"
        case .german: "Letzte Übersetzungen löschen?"
        }
    }

    static func clearHistory(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Clear history"
        case .chinese: "清除记录"
        case .french: "Effacer l’historique"
        case .japanese: "履歴を消去"
        case .russian: "Очистить историю"
        case .spanish: "Borrar historial"
        case .korean: "기록 지우기"
        case .german: "Verlauf löschen"
        }
    }

    static func photoTranslated(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Translated"
        case .chinese: "译图"
        case .french: "Traduit"
        case .japanese: "翻訳"
        case .russian: "Перевод"
        case .spanish: "Traducido"
        case .korean: "번역"
        case .german: "Übersetzt"
        }
    }

    static func photoOriginal(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Photo"
        case .chinese: "照片"
        case .french: "Photo"
        case .japanese: "写真"
        case .russian: "Фото"
        case .spanish: "Foto"
        case .korean: "사진"
        case .german: "Foto"
        }
    }

    static func photoLines(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Lines"
        case .chinese: "逐行"
        case .french: "Lignes"
        case .japanese: "行ごと"
        case .russian: "Строки"
        case .spanish: "Líneas"
        case .korean: "줄별"
        case .german: "Zeilen"
        }
    }

    static func copy(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Copy"
        case .chinese: "复制"
        case .french: "Copier"
        case .japanese: "コピー"
        case .russian: "Копировать"
        case .spanish: "Copiar"
        case .korean: "복사"
        case .german: "Kopieren"
        }
    }

    static func listen(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Listen"
        case .chinese: "朗读"
        case .french: "Écouter"
        case .japanese: "読み上げ"
        case .russian: "Озвучить"
        case .spanish: "Escuchar"
        case .korean: "듣기"
        case .german: "Anhören"
        }
    }

    static func lineByLine(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Line by line"
        case .chinese: "逐行对照"
        case .french: "Ligne par ligne"
        case .japanese: "行ごとの対訳"
        case .russian: "Построчно"
        case .spanish: "Línea por línea"
        case .korean: "줄별 대조"
        case .german: "Zeile für Zeile"
        }
    }

    static func translating(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Translating…"
        case .chinese: "正在翻译…"
        case .french: "Traduction en cours…"
        case .japanese: "翻訳中…"
        case .russian: "Переводим…"
        case .spanish: "Traduciendo…"
        case .korean: "번역 중…"
        case .german: "Wird übersetzt…"
        }
    }

    static func problem(_ failure: LioTranslationFailure, _ language: LioLanguage) -> String {
        switch failure {
        case .signInRequired:
            switch language {
            case .english: "Sign in again to use online translation."
            case .chinese: "请重新登录后使用在线翻译。"
            case .french: "Reconnectez-vous pour utiliser la traduction en ligne."
            case .japanese: "オンライン翻訳を使うには再ログインしてください。"
            case .russian: "Войдите снова, чтобы пользоваться онлайн-переводом."
            case .spanish: "Inicia sesión de nuevo para usar la traducción en línea."
            case .korean: "온라인 번역을 사용하려면 다시 로그인해 주세요."
            case .german: "Melde dich erneut an, um die Online-Übersetzung zu nutzen."
            }
        case .accessDenied:
            switch language {
            case .english: "Online translation isn’t available for this account."
            case .chinese: "此账号暂未开通在线翻译。"
            case .french: "La traduction en ligne n’est pas disponible pour ce compte."
            case .japanese: "このアカウントではオンライン翻訳を利用できません。"
            case .russian: "Онлайн-перевод недоступен для этого аккаунта."
            case .spanish: "La traducción en línea no está disponible para esta cuenta."
            case .korean: "이 계정에서는 온라인 번역을 사용할 수 없습니다."
            case .german: "Die Online-Übersetzung ist für dieses Konto nicht verfügbar."
            }
        case .alreadyAccepted:
            switch language {
            case .english: "This translation was already sent."
            case .chinese: "这次翻译已发送。"
            case .french: "Cette traduction a déjà été envoyée."
            case .japanese: "この翻訳はすでに送信されています。"
            case .russian: "Этот перевод уже был отправлен."
            case .spanish: "Esta traducción ya se envió."
            case .korean: "이 번역은 이미 전송되었습니다."
            case .german: "Diese Übersetzung wurde bereits gesendet."
            }
        case .noRecognizedText(let media):
            media.recoveryText(language)
        case .invalidRecording:
            switch language {
            case .english: "Couldn’t use this recording. Try recording again."
            case .chinese: "无法使用这段录音，请重新录制。"
            case .french: "Impossible d’utiliser cet enregistrement. Veuillez réessayer."
            case .japanese: "この録音は使えませんでした。もう一度録音してください。"
            case .russian: "Не удалось использовать эту запись. Попробуйте записать снова."
            case .spanish: "No se pudo usar esta grabación. Intenta grabar de nuevo."
            case .korean: "이 녹음을 사용할 수 없어요. 다시 녹음해 주세요."
            case .german: "Diese Aufnahme konnte nicht verwendet werden. Nimm bitte erneut auf."
            }
        case .unreadableImage:
            switch language {
            case .english: "Couldn’t read this photo. Try another image."
            case .chinese: "暂时无法识别这张图片，请换一张。"
            case .french: "Impossible de lire cette photo. Essayez une autre image."
            case .japanese: "この写真を読み取れませんでした。別の画像をお試しください。"
            case .russian: "Не удалось распознать это фото. Попробуйте другое изображение."
            case .spanish: "No se pudo leer esta foto. Prueba con otra imagen."
            case .korean: "이 사진을 읽을 수 없어요. 다른 이미지를 시도해 주세요."
            case .german: "Dieses Foto konnte nicht erkannt werden. Versuche ein anderes Bild."
            }
        case .tooLong:
            switch language {
            case .english: "Use up to 4,000 characters at a time."
            case .chinese: "每次最多翻译 4000 字。"
            case .french: "Limitez chaque traduction à 4 000 caractères."
            case .japanese: "一度に翻訳できるのは4,000文字までです。"
            case .russian: "За раз можно перевести до 4 000 символов."
            case .spanish: "Usa hasta 4000 caracteres cada vez."
            case .korean: "한 번에 최대 4,000자까지 번역할 수 있습니다."
            case .german: "Maximal 4.000 Zeichen pro Übersetzung."
            }
        case .service:
            switch language {
            case .english: "Translation is temporarily unavailable. Try again."
            case .chinese: "翻译暂时不可用，请重试。"
            case .french: "La traduction est temporairement indisponible. Réessayez."
            case .japanese: "翻訳は一時的に利用できません。もう一度お試しください。"
            case .russian: "Перевод временно недоступен. Попробуйте ещё раз."
            case .spanish: "La traducción no está disponible por ahora. Intenta de nuevo."
            case .korean: "번역을 일시적으로 사용할 수 없습니다. 다시 시도해 주세요."
            case .german: "Die Übersetzung ist vorübergehend nicht verfügbar. Versuche es erneut."
            }
        case .network:
            switch language {
            case .english: "You're offline. Connect to the internet to translate."
            case .chinese: "网络不可用，翻译需要联网。"
            case .french: "Vous êtes hors ligne. Connectez-vous pour traduire."
            case .japanese: "オフラインです。翻訳するにはインターネットに接続してください。"
            case .russian: "Нет подключения к сети. Подключитесь к интернету для перевода."
            case .spanish: "Estás sin conexión. Conéctate a internet para traducir."
            case .korean: "오프라인 상태입니다. 번역하려면 인터넷에 연결하세요."
            case .german: "Du bist offline. Verbinde dich zum Übersetzen mit dem Internet."
            }
        case .quota:
            switch language {
            case .english: "Translation limit reached. Try again later."
            case .chinese: "翻译额度已用完，请稍后重试。"
            case .french: "Limite de traduction atteinte. Réessayez plus tard."
            case .japanese: "翻訳の上限に達しました。しばらくしてからお試しください。"
            case .russian: "Лимит переводов исчерпан. Попробуйте позже."
            case .spanish: "Se alcanzó el límite de traducciones. Intenta más tarde."
            case .korean: "번역 한도에 도달했습니다. 나중에 다시 시도해 주세요."
            case .german: "Übersetzungslimit erreicht. Versuche es später erneut."
            }
        case .timedOut:
            switch language {
            case .english: "Translation timed out. Try again."
            case .chinese: "翻译超时，请重试。"
            case .french: "La traduction a expiré. Réessayez."
            case .japanese: "翻訳がタイムアウトしました。もう一度お試しください。"
            case .russian: "Время ожидания перевода истекло. Попробуйте ещё раз."
            case .spanish: "La traducción tardó demasiado. Intenta de nuevo."
            case .korean: "번역 시간이 초과되었습니다. 다시 시도해 주세요."
            case .german: "Zeitüberschreitung bei der Übersetzung. Versuche es erneut."
            }
        }
    }
}

/// 8-language copy for voice input controls (`LioRelayVoiceInput`).
enum LioVoiceInputCopy {
    static func stopAndTranslate(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Stop and translate"
        case .chinese: "停止并翻译"
        case .french: "Arrêter et traduire"
        case .japanese: "停止して翻訳"
        case .russian: "Остановить и перевести"
        case .spanish: "Detener y traducir"
        case .korean: "중지하고 번역"
        case .german: "Stoppen und übersetzen"
        }
    }

    static func releaseHint(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Release to translate."
        case .chinese: "松开即翻译。"
        case .french: "Relâchez pour traduire."
        case .japanese: "離すと翻訳します。"
        case .russian: "Отпустите для перевода."
        case .spanish: "Suelta para traducir."
        case .korean: "떼면 번역합니다."
        case .german: "Loslassen zum Übersetzen."
        }
    }

    static func recordFailed(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Couldn’t record speech. Try again."
        case .chinese: "暂时无法录音，请再试一次。"
        case .french: "Impossible d’enregistrer. Veuillez réessayer."
        case .japanese: "録音できませんでした。もう一度お試しください。"
        case .russian: "Не удалось записать речь. Попробуйте ещё раз."
        case .spanish: "No se pudo grabar el audio. Intenta de nuevo."
        case .korean: "녹음하지 못했어요. 다시 시도해 주세요."
        case .german: "Sprache konnte nicht aufgenommen werden. Versuche es erneut."
        }
    }

    static func holdToTalk(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Hold to talk"
        case .chinese: "按住说话"
        case .french: "Maintenir pour parler"
        case .japanese: "長押しして話す"
        case .russian: "Удерживайте, чтобы говорить"
        case .spanish: "Mantén presionado para hablar"
        case .korean: "길게 눌러 말하기"
        case .german: "Zum Sprechen halten"
        }
    }

    static func micDenied(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Allow microphone access in Settings to use voice input."
        case .chinese: "请在设置中允许使用麦克风。"
        case .french: "Autorisez l’accès au micro dans Réglages pour utiliser la voix."
        case .japanese: "音声入力を使うには設定でマイクを許可してください。"
        case .russian: "Разрешите доступ к микрофону в настройках для голосового ввода."
        case .spanish: "Permite el acceso al micrófono en Ajustes para usar la voz."
        case .korean: "음성 입력을 사용하려면 설정에서 마이크 접근을 허용하세요."
        case .german: "Erlaube den Mikrofonzugriff in den Einstellungen, um Spracheingabe zu nutzen."
        }
    }
}
