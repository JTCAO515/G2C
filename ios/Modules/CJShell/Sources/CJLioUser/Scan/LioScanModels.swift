import CoreGraphics
import Foundation
#if canImport(Vision)
import Vision
#endif

// Unified Scan (拍照/选图三模式): Ask Lio, Menu, Shop.
// Privacy: this module never reads dietary or allergy memory and never adds unauthorized third-party
// commerce/image-search calls. Local barcode detection uses Vision on-device only.

enum LioScanMode: String, CaseIterable, Identifiable, Sendable {
    case askLio
    case menu
    case shop

    var id: String { rawValue }

    init?(routeParameter value: String?) {
        guard let normalized = value?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased(),
              !normalized.isEmpty else { return nil }
        switch normalized {
        case "ask", "asklio", "ask-lio":
            self = .askLio
        case "menu":
            self = .menu
        case "shop":
            self = .shop
        default:
            return nil
        }
    }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .askLio:
            switch language {
            case .english: "Ask Lio"
            case .chinese: "问 Lio"
            case .french: "Demander à Lio"
            case .japanese: "Lio に聞く"
            case .russian: "Спросить Lio"
            case .spanish: "Preguntar a Lio"
            case .korean: "Lio에게 묻기"
            case .german: "Lio fragen"
            }
        case .menu:
            switch language {
            case .english: "Menu"
            case .chinese: "菜单"
            case .french: "Menu"
            case .japanese: "メニュー"
            case .russian: "Меню"
            case .spanish: "Menú"
            case .korean: "메뉴"
            case .german: "Speisekarte"
            }
        case .shop:
            switch language {
            case .english: "Shop"
            case .chinese: "购物"
            case .french: "Achats"
            case .japanese: "買い物"
            case .russian: "Покупки"
            case .spanish: "Compras"
            case .korean: "쇼핑"
            case .german: "Einkaufen"
            }
        }
    }

    var symbolName: String {
        switch self {
        case .askLio: "sparkles"
        case .menu: "fork.knife"
        case .shop: "barcode.viewfinder"
        }
    }

    func preCaptureHint(_ language: LioLanguage) -> String {
        switch self {
        case .askLio:
            switch language {
            case .english:
                "Photograph signs, buildings, products, or Chinese screens. Lio explains what you select; it never enters passwords or confirms payments."
            case .chinese:
                "拍摄路牌、建筑、商品或中文界面。Lio 只解释你选中的内容，不会代填密码或确认支付。"
            case .french:
                "Photographiez des panneaux, bâtiments, produits ou écrans chinois. Lio explique votre sélection sans jamais saisir de mots de passe ni confirmer de paiements."
            case .japanese:
                "看板、建物、商品、中国語の画面を撮影できます。Lio は選んだ内容を説明するだけで、パスワード入力や支払い確定は行いません。"
            case .russian:
                "Сфотографируйте вывеску, здание, товар или экран на китайском. Lio объяснит выбранный фрагмент, но никогда не вводит пароли и не подтверждает оплату."
            case .spanish:
                "Fotografía carteles, edificios, productos o pantallas en chino. Lio explica lo que seleccionas y nunca introduce contraseñas ni confirma pagos."
            case .korean:
                "표지판, 건물, 상품, 중국어 화면을 촬영하세요. Lio는 선택한 내용만 설명하며 비밀번호를 입력하거나 결제를 확정하지 않습니다."
            case .german:
                "Fotografiere Schilder, Gebäude, Produkte oder chinesische Bildschirme. Lio erklärt deine Auswahl, gibt aber niemals Passwörter ein und bestätigt keine Zahlungen."
            }
        case .menu:
            switch language {
            case .english:
                "Frame dish names and prices clearly so you can translate, pick dishes, and check confirmable subtotals."
            case .chinese:
                "请尽量把菜名和价格拍全，方便翻译、选菜并核对可确认小计。"
            case .french:
                "Cadrez clairement les noms des plats et les prix pour traduire, choisir vos plats et vérifier le sous-total confirmable."
            case .japanese:
                "料理名と価格がはっきり写るように撮影すると、翻訳や注文選び、確認可能な小計のチェックがしやすくなります。"
            case .russian:
                "Сфотографируйте названия блюд и цены чётко, чтобы перевести меню, выбрать блюда и сверить подтверждаемый подытог."
            case .spanish:
                "Encuadra bien los nombres de los platos y los precios para traducir, elegir platos y revisar el subtotal confirmable."
            case .korean:
                "요리 이름과 가격이 잘 보이도록 찍으면 번역, 메뉴 선택, 확인 가능한 소계 점검이 쉬워집니다."
            case .german:
                "Erfasse Gerichtnamen und Preise deutlich, damit du übersetzen, Gerichte wählen und die bestätigte Zwischensumme prüfen kannst."
            }
        case .shop:
            switch language {
            case .english:
                "Aim at the item, packaging, model label, or barcode. Enter an in-store quote to keep a clear local comparison note."
            case .chinese:
                "对准实物、包装、型号标签或条码；补充店内报价后可在本地整理比价笔记。"
            case .french:
                "Visez l’article, l’emballage, l’étiquette du modèle ou le code-barres. Saisissez le prix en magasin pour garder une note locale claire."
            case .japanese:
                "商品、パッケージ、型番ラベル、バーコードに向けて撮影してください。店頭価格を入力すると、この端末に分かりやすく比較メモを整理できます。"
            case .russian:
                "Наведите камеру на товар, упаковку, бирку модели или штрихкод. Укажите цену в магазине, чтобы вести понятную локальную заметку для сравнения."
            case .spanish:
                "Apunta al artículo, al envase, a la etiqueta del modelo o al código de barras. Añade el precio de la tienda para guardar una nota local clara."
            case .korean:
                "상품, 포장, 모델 라벨 또는 바코드를 비추세요. 매장 가격을 입력하면 이 기기에 비교 메모를 깔끔하게 정리할 수 있습니다."
            case .german:
                "Richte die Kamera auf den Artikel, die Verpackung, das Modelletikett oder den Barcode. Gib den Ladenpreis ein, um eine übersichtliche lokale Vergleichsnotiz zu führen."
            }
        }
    }

    func primaryActionTitle(_ language: LioLanguage) -> String {
        switch self {
        case .askLio:
            switch language {
            case .english: "Ask Lio"
            case .chinese: "问 Lio"
            case .french: "Demander à Lio"
            case .japanese: "Lio に聞く"
            case .russian: "Спросить Lio"
            case .spanish: "Preguntar a Lio"
            case .korean: "Lio에게 묻기"
            case .german: "Lio fragen"
            }
        case .menu:
            switch language {
            case .english: "Read menu"
            case .chinese: "识别菜单"
            case .french: "Lire le menu"
            case .japanese: "メニューを読む"
            case .russian: "Распознать меню"
            case .spanish: "Leer menú"
            case .korean: "메뉴 인식"
            case .german: "Speisekarte lesen"
            }
        case .shop:
            switch language {
            case .english: "Save local note"
            case .chinese: "整理本地记录"
            case .french: "Enregistrer la note locale"
            case .japanese: "端末メモに整理"
            case .russian: "Сохранить заметку"
            case .spanish: "Guardar nota local"
            case .korean: "기기 메모 저장"
            case .german: "Lokale Notiz speichern"
            }
        }
    }
}

enum LioScanPermissionState: Equatable, Sendable {
    enum RawAuthorization: Equatable, Sendable {
        case notDetermined
        case authorized
        case denied
        case restricted
        case unknown
    }

    case notDetermined
    case authorized
    case cameraDenied
    case cameraRestricted
    case hardwareUnavailable

    var canCapturePhoto: Bool { self == .authorized }

    var prioritizesPhotoLibrary: Bool {
        switch self {
        case .cameraDenied, .cameraRestricted, .hardwareUnavailable: true
        case .notDetermined, .authorized: false
        }
    }

    /// Only `.cameraDenied` can be changed by the user in Settings; restricted/missing hardware hides Settings.
    var opensSettings: Bool { self == .cameraDenied }

    var isUnavailable: Bool {
        self == .cameraRestricted || self == .hardwareUnavailable
    }

    static func resolve(
        hasCameraHardware: Bool,
        hasUsageDescription: Bool,
        authorization: RawAuthorization
    ) -> LioScanPermissionState {
        guard hasCameraHardware, hasUsageDescription else {
            return .hardwareUnavailable
        }
        switch authorization {
        case .authorized:
            return .authorized
        case .notDetermined:
            return .notDetermined
        case .denied:
            return .cameraDenied
        case .restricted:
            return .cameraRestricted
        case .unknown:
            return .hardwareUnavailable
        }
    }

    static func afterRequest(granted: Bool, updatedAuthorization: RawAuthorization) -> LioScanPermissionState {
        if granted { return .authorized }
        switch updatedAuthorization {
        case .restricted: return .cameraRestricted
        case .unknown: return .hardwareUnavailable
        default: return .cameraDenied
        }
    }

    func noticeText(_ language: LioLanguage) -> String? {
        switch self {
        case .notDetermined, .authorized:
            return nil
        case .cameraDenied:
            return switch language {
            case .english:
                "Camera access is off. Choose a photo from your library instead, or allow access in Settings."
            case .chinese:
                "相机权限未开启，推荐从相册选图，也可前往设置开启。"
            case .french:
                "L’accès à la caméra est désactivé. Choisissez une photo dans votre galerie ou autorisez la caméra dans Réglages."
            case .japanese:
                "カメラのアクセスがオフになっています。写真ライブラリから選ぶか、設定で許可してください。"
            case .russian:
                "Доступ к камере выключен. Выберите фото из галереи или разрешите доступ в Настройках."
            case .spanish:
                "El acceso a la cámara está desactivado. Elige una foto de la galería o permítelo en Ajustes."
            case .korean:
                "카메라 접근이 꺼져 있습니다. 사진 보관함에서 선택하거나 설정에서 허용해 주세요."
            case .german:
                "Der Kamerazugriff ist aus. Wähle stattdessen ein Foto aus deiner Mediathek oder erlaube den Zugriff in den Einstellungen."
            }
        case .cameraRestricted:
            return switch language {
            case .english:
                "Camera access is restricted on this device and can’t be changed in Settings. Choose a photo from your library instead."
            case .chinese:
                "此设备的相机使用受限，无法在设置中开启，请从相册选图。"
            case .french:
                "L’accès à la caméra est restreint sur cet appareil et ne peut pas être modifié dans Réglages. Choisissez une photo dans votre galerie."
            case .japanese:
                "この端末ではカメラの使用が制限されており、設定から変更できません。写真ライブラリから選んでください。"
            case .russian:
                "Доступ к камере ограничен на этом устройстве и недоступен для изменения в Настройках. Выберите фото из галереи."
            case .spanish:
                "El acceso a la cámara está restringido en este dispositivo y no se puede cambiar en Ajustes. Elige una foto de la galería."
            case .korean:
                "이 기기에서는 카메라 사용이 제한되어 설정에서 변경할 수 없습니다. 사진 보관함에서 선택해 주세요."
            case .german:
                "Der Kamerazugriff ist auf diesem Gerät eingeschränkt und lässt sich in den Einstellungen nicht ändern. Wähle stattdessen ein Foto aus deiner Mediathek."
            }
        case .hardwareUnavailable:
            return switch language {
            case .english:
                "This device doesn’t have an available camera here. Choose a photo from your library instead."
            case .chinese:
                "此设备当前没有可用相机，请从相册选图。"
            case .french:
                "Aucune caméra n’est disponible sur cet appareil ici. Choisissez une photo dans votre galerie."
            case .japanese:
                "この端末では現在カメラを利用できません。写真ライブラリから選んでください。"
            case .russian:
                "На этом устройстве сейчас нет доступной камеры. Выберите фото из галереи."
            case .spanish:
                "No hay una cámara disponible en este dispositivo ahora. Elige una foto de la galería."
            case .korean:
                "이 기기에서는 현재 카메라를 사용할 수 없습니다. 사진 보관함에서 선택해 주세요."
            case .german:
                "Auf diesem Gerät steht hier keine Kamera zur Verfügung. Wähle stattdessen ein Foto aus deiner Mediathek."
            }
        }
    }

    func inputNotice(_ language: LioLanguage) -> LioTranslationInputNotice? {
        noticeText(language).map { LioTranslationInputNotice(text: $0, opensSettings: opensSettings) }
    }
}

struct LioScanCrop: Equatable, Sendable {
    /// Normalized rectangle clamped within `[0, 1] × [0, 1]`.
    let rect: CGRect

    init?(normalizedRect: CGRect) {
        let bounds = CGRect(x: 0, y: 0, width: 1, height: 1)
        let clamped = normalizedRect.standardized.intersection(bounds)
        guard !clamped.isNull, !clamped.isEmpty, clamped.width > 0.01, clamped.height > 0.01 else {
            return nil
        }
        rect = clamped
    }

    static let centerFocus = LioScanCrop(normalizedRect: CGRect(x: 0.12, y: 0.2, width: 0.76, height: 0.6))!
}

enum LioScanOrigin: String, Equatable, Sendable {
    case scan
    case translate
    case restaurant
    case shopping

    var defaultMode: LioScanMode {
        switch self {
        case .scan, .translate: .askLio
        case .restaurant: .menu
        case .shopping: .shop
        }
    }
}

struct LioScanAsset: Equatable, Sendable {
    enum Source: Equatable, Sendable {
        case camera
        case photoLibrary
        case injected(origin: LioScanOrigin)
    }

    let id: UUID
    let source: Source
    let jpegData: Data
    let pixelSize: CGSize
    /// Barcodes read on this device via Vision; never sent to third-party commerce APIs.
    let detectedBarcodes: [String]
    /// Text lines read on this device via Vision (`zh-Hans` + `en-US`); unconfirmed hints only.
    let recognizedTextLines: [String]

    init(
        id: UUID = UUID(),
        source: Source,
        jpegData: Data,
        pixelSize: CGSize,
        detectedBarcodes: [String] = [],
        recognizedTextLines: [String] = []
    ) {
        self.id = id
        self.source = source
        self.jpegData = jpegData
        self.pixelSize = pixelSize
        var seen = Set<String>()
        self.detectedBarcodes = detectedBarcodes.compactMap { raw in
            let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !trimmed.isEmpty, seen.insert(trimmed).inserted else { return nil }
            return trimmed
        }
        self.recognizedTextLines = LioShopOCR.sanitizeLines(recognizedTextLines)
    }
}

struct LioScanModeDraft: Equatable, Sendable {
    var askQuestion: String = ""
    var menuOrder: LioMenuOrder = .init()
    var shopQuotedPriceText: String = "" {
        didSet {
            if shopQuotedPriceText.count > LioMenuSubtotal.maxPriceTextLength {
                shopQuotedPriceText = String(shopQuotedPriceText.prefix(LioMenuSubtotal.maxPriceTextLength))
            }
        }
    }
    var shopNote: String = ""
    /// In-memory Shop with Lio workspace (specs, OCR hints, reference screenshot, gift state). Zero persistence.
    var shopDraft: LioShopDraft = .init()

    var shopQuotedPriceCNY: Decimal? {
        LioMenuSubtotal.parseCNYPrice(shopQuotedPriceText)
    }
}

/// Request token gate for asynchronous media adoption (`loadTransferable`, JPEG encode, barcode scan).
/// Prevents stale completions from resurrecting or overwriting `session.asset` after Replace, a newer pick,
/// `onDisappear`, or consent revocation.
struct LioScanMediaAdoptionState: Equatable, Sendable {
    private(set) var adoptRequest: UUID?

    mutating func begin(id: UUID = UUID()) -> UUID {
        adoptRequest = id
        return id
    }

    mutating func cancel() {
        adoptRequest = nil
    }

    func accepts(_ request: UUID, isCurrent: Bool, allowsAIProcessing: Bool) -> Bool {
        adoptRequest == request && isCurrent && allowsAIProcessing
    }

    mutating func complete(_ request: UUID) {
        if adoptRequest == request {
            adoptRequest = nil
        }
    }

    @MainActor
    mutating func commit(
        _ request: UUID,
        asset: LioScanAsset,
        to session: LioScanSession,
        isCurrent: Bool,
        allowsAIProcessing: Bool
    ) -> Bool {
        guard accepts(request, isCurrent: isCurrent, allowsAIProcessing: allowsAIProcessing) else {
            return false
        }
        adoptRequest = nil
        session.setAsset(asset)
        return true
    }

    @MainActor
    mutating func retireAll(in session: LioScanSession) {
        adoptRequest = nil
        session.reset()
    }
}

/// Modal sheet presentation flags reconciled whenever `session.asset?.id` changes
/// (external `retireAll(in:)` / `session.reset()`, Replace, or adopting a new main photo).
struct LioScanSheetState: Equatable, Sendable {
    var showsOrderCard = false
    var showsShopInquiryCard = false

    mutating func dismissAll() {
        showsOrderCard = false
        showsShopInquiryCard = false
    }

    mutating func handleAssetChange(newAssetID: UUID?) {
        _ = newAssetID
        dismissAll()
    }
}

struct LioScanJobToken: Equatable, Sendable {
    let assetID: UUID
    let crop: LioScanCrop?
    let mode: LioScanMode
    let sequence: UInt64
}

struct LioScanTextLine: Identifiable, Equatable, Sendable {
    let id: Int
    let original: String
    let translated: String

    init(id: Int, original: String, translated: String) {
        self.id = id
        self.original = original
        self.translated = translated
    }

    init(from line: LioImageTranslationLine) {
        id = line.id
        original = line.original
        translated = line.translated
    }
}

struct LioScanAskResult: Equatable, Sendable {
    let summary: String
    let lines: [LioScanTextLine]
    let question: String

    init(summary: String, lines: [LioScanTextLine] = [], question: String = "") {
        self.summary = summary
        self.lines = lines
        self.question = question
    }
}

struct LioScanShopSummary: Equatable, Sendable {
    let barcodes: [String]
    let quotedPriceCNY: Decimal?
    let note: String
    let recognizedText: String

    init(barcodes: [String], quotedPriceCNY: Decimal?, note: String, recognizedText: String = "") {
        self.barcodes = barcodes
        self.quotedPriceCNY = quotedPriceCNY
        self.note = note
        self.recognizedText = recognizedText
    }
}

enum LioScanResult: Equatable, Sendable {
    case ask(LioScanAskResult)
    case menu(LioMenuReading)
    case shop(LioScanShopSummary)
}

enum LioScanFailure: Error, Equatable, Sendable {
    case noAsset
    case aiProcessingNotAllowed
    case serviceUnavailable
    case offline
    case timedOut
    case quota
    case signInRequired
    case unreadableImage
    case noText

    func message(_ language: LioLanguage) -> String {
        switch self {
        case .noAsset:
            switch language {
            case .english: "Take or choose a photo first."
            case .chinese: "请先拍照或从相册选图。"
            case .french: "Prenez ou choisissez d’abord une photo."
            case .japanese: "先に写真を撮るか、ライブラリから選んでください。"
            case .russian: "Сначала сделайте или выберите фото."
            case .spanish: "Primero haz o elige una foto."
            case .korean: "먼저 사진을 찍거나 보관함에서 선택해 주세요."
            case .german: "Mach zuerst ein Foto oder wähle eines aus."
            }
        case .aiProcessingNotAllowed:
            switch language {
            case .english: "AI processing is turned off in Settings."
            case .chinese: "AI 处理已在设置中关闭。"
            case .french: "Le traitement IA est désactivé dans Réglages."
            case .japanese: "設定で AI 処理がオフになっています。"
            case .russian: "Обработка ИИ выключена в Настройках."
            case .spanish: "El procesamiento de IA está desactivado en Ajustes."
            case .korean: "설정에서 AI 처리가 꺼져 있습니다."
            case .german: "Die KI-Verarbeitung ist in den Einstellungen ausgeschaltet."
            }
        case .serviceUnavailable:
            switch language {
            case .english: "Scan service is temporarily unavailable. Try again."
            case .chinese: "扫描服务暂时不可用，请重试。"
            case .french: "Le service d’analyse est temporairement indisponible. Réessayez."
            case .japanese: "スキャン機能を一時的に利用できません。もう一度お試しください。"
            case .russian: "Служба сканирования временно недоступна. Попробуйте снова."
            case .spanish: "El servicio de escaneo no está disponible por ahora. Inténtalo de nuevo."
            case .korean: "스캔 서비스를 일시적으로 이용할 수 없습니다. 다시 시도해 주세요."
            case .german: "Der Scan-Dienst ist vorübergehend nicht verfügbar. Versuche es erneut."
            }
        case .offline:
            switch language {
            case .english: "You’re offline. Connect to the internet and try again."
            case .chinese: "当前无网络，联网后再试。"
            case .french: "Vous êtes hors ligne. Connectez-vous à Internet et réessayez."
            case .japanese: "オフラインです。インターネットに接続してからお試しください。"
            case .russian: "Нет подключения к сети. Подключитесь к интернету и попробуйте снова."
            case .spanish: "No hay conexión. Conéctate a internet e inténtalo de nuevo."
            case .korean: "오프라인 상태입니다. 인터넷에 연결한 후 다시 시도해 주세요."
            case .german: "Du bist offline. Verbinde dich mit dem Internet und versuche es erneut."
            }
        case .timedOut:
            switch language {
            case .english: "This took too long. Please try again."
            case .chinese: "请求超时，请重试。"
            case .french: "Le délai est dépassé. Veuillez réessayer."
            case .japanese: "時間がかかりすぎました。もう一度お試しください。"
            case .russian: "Запрос занял слишком много времени. Попробуйте снова."
            case .spanish: "Tardó demasiado. Inténtalo de nuevo."
            case .korean: "시간이 초과되었습니다. 다시 시도해 주세요."
            case .german: "Das hat zu lange gedauert. Bitte versuche es erneut."
            }
        case .quota:
            switch language {
            case .english: "Usage limit reached. Try again later."
            case .chinese: "当前额度已用完，请稍后重试。"
            case .french: "La limite d’utilisation est atteinte. Réessayez plus tard."
            case .japanese: "利用上限に達しました。しばらくしてからお試しください。"
            case .russian: "Достигнут лимит использования. Попробуйте позже."
            case .spanish: "Se alcanzó el límite de uso. Inténtalo más tarde."
            case .korean: "사용 한도에 도달했습니다. 잠시 후 다시 시도해 주세요."
            case .german: "Nutzungslimit erreicht. Versuche es später erneut."
            }
        case .signInRequired:
            switch language {
            case .english: "Sign in again to continue."
            case .chinese: "请重新登录后再试。"
            case .french: "Reconnectez-vous pour continuer."
            case .japanese: "続けるにはもう一度サインインしてください。"
            case .russian: "Войдите снова, чтобы продолжить."
            case .spanish: "Vuelve a iniciar sesión para continuar."
            case .korean: "계속하려면 다시 로그인해 주세요."
            case .german: "Melde dich erneut an, um fortzufahren."
            }
        case .unreadableImage:
            switch language {
            case .english: "Couldn’t read this photo. Try another image."
            case .chinese: "无法识别这张图片，请换一张重试。"
            case .french: "Impossible d’analyser cette photo. Essayez une autre image."
            case .japanese: "この写真を認識できませんでした。別の画像でお試しください。"
            case .russian: "Не удалось распознать это фото. Попробуйте другое изображение."
            case .spanish: "No se pudo interpretar esta foto. Prueba con otra imagen."
            case .korean: "이 사진을 인식할 수 없습니다. 다른 이미지로 시도해 주세요."
            case .german: "Dieses Foto konnte nicht erkannt werden. Versuche ein anderes Bild."
            }
        case .noText:
            switch language {
            case .english: "No text was found in this selection. Try another angle."
            case .chinese: "当前选区未识别到文字，请调整后重试。"
            case .french: "Aucun texte trouvé dans cette zone. Essayez un autre angle."
            case .japanese: "選択範囲に文字が見つかりませんでした。角度を変えてお試しください。"
            case .russian: "В выбранной области не найден текст. Попробуйте другой ракурс."
            case .spanish: "No se encontró texto en esta selección. Prueba desde otro ángulo."
            case .korean: "선택 영역에서 텍스트를 찾지 못했습니다. 각도를 조정해 다시 시도해 주세요."
            case .german: "In dieser Auswahl wurde kein Text gefunden. Versuche einen anderen Winkel."
            }
        }
    }
}

/// Eight-language UI copy for `LioScanView` (kept in models so non-iOS unit tests verify every language).
enum LioScanCopy {
    static func navigationTitle(_ language: LioLanguage) -> String {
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

    static func modePickerLabel(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Scan mode"
        case .chinese: "扫描模式"
        case .french: "Mode de scan"
        case .japanese: "スキャンモード"
        case .russian: "Режим сканирования"
        case .spanish: "Modo de escaneo"
        case .korean: "스캔 모드"
        case .german: "Scan-Modus"
        }
    }

    static func orderCardTitle(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Order card"
        case .chinese: "点餐卡"
        case .french: "Fiche de commande"
        case .japanese: "注文カード"
        case .russian: "Карточка заказа"
        case .spanish: "Tarjeta de pedido"
        case .korean: "주문 카드"
        case .german: "Bestellkarte"
        }
    }

    static func takePhoto(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Take photo"
        case .chinese: "拍照"
        case .french: "Prendre une photo"
        case .japanese: "写真を撮る"
        case .russian: "Сделать фото"
        case .spanish: "Hacer foto"
        case .korean: "사진 찍기"
        case .german: "Foto aufnehmen"
        }
    }

    static func chooseFromLibrary(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Choose from library"
        case .chinese: "从相册选图"
        case .french: "Choisir dans la galerie"
        case .japanese: "ライブラリから選ぶ"
        case .russian: "Выбрать из галереи"
        case .spanish: "Elegir de la galería"
        case .korean: "보관함에서 선택"
        case .german: "Aus Mediathek wählen"
        }
    }

    static func selectCenter(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Select center"
        case .chinese: "框选中心"
        case .french: "Cadrer le centre"
        case .japanese: "中央を選択"
        case .russian: "Выбрать центр"
        case .spanish: "Seleccionar centro"
        case .korean: "중앙 선택"
        case .german: "Mitte auswählen"
        }
    }

    static func useFullPhoto(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Use full photo"
        case .chinese: "使用全图"
        case .french: "Photo entière"
        case .japanese: "写真全体を使う"
        case .russian: "Всё фото"
        case .spanish: "Usar foto completa"
        case .korean: "전체 사진 사용"
        case .german: "Ganzes Foto nutzen"
        }
    }

    static func replace(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Replace"
        case .chinese: "重选"
        case .french: "Remplacer"
        case .japanese: "選び直す"
        case .russian: "Заменить"
        case .spanish: "Cambiar"
        case .korean: "다시 선택"
        case .german: "Ersetzen"
        }
    }

    static func askQuestionLabel(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Question (optional)"
        case .chinese: "想问什么（可选）"
        case .french: "Question (facultatif)"
        case .japanese: "質問（任意）"
        case .russian: "Вопрос (необязательно)"
        case .spanish: "Pregunta (opcional)"
        case .korean: "질문 (선택)"
        case .german: "Frage (optional)"
        }
    }

    static func askQuestionPlaceholder(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Explain this sign or translate the selection"
        case .chinese: "解释这块牌子，或翻译选区文字"
        case .french: "Expliquer ce panneau ou traduire la sélection"
        case .japanese: "この看板を説明して、または選択部分を翻訳して"
        case .russian: "Объясните вывеску или переведите выбранный текст"
        case .spanish: "Explica este cartel o traduce la selección"
        case .korean: "이 표지판을 설명하거나 선택한 글자를 번역해 줘"
        case .german: "Dieses Schild erklären oder Auswahl übersetzen"
        }
    }

    static func menuModeHint(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Tap “Read menu” to extract dishes. Mode switching never uploads automatically."
        case .chinese: "点击“识别菜单”后才会发送图片。切换模式不会自动上传。"
        case .french: "Touchez « Lire le menu » pour extraire les plats. Changer de mode n’envoie jamais la photo automatiquement."
        case .japanese: "「メニューを読む」を押したときだけ写真を送信します。モード切り替えだけでは自動送信されません。"
        case .russian: "Нажмите «Распознать меню», чтобы извлечь блюда. Переключение режима ничего не отправляет автоматически."
        case .spanish: "Toca «Leer menú» para extraer los platos. Cambiar de modo nunca sube la foto automáticamente."
        case .korean: "「메뉴 인식」을 눌러야 사진이 전송됩니다. 모드를 바꿔도 자동으로 업로드되지 않습니다."
        case .german: "Tippe auf „Speisekarte lesen“, um Gerichte auszulesen. Ein Moduswechsel lädt niemals automatisch hoch."
        }
    }

    static func shopToolsLabel(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Shop tools"
        case .chinese: "购物辅助"
        case .french: "Outils d’achat"
        case .japanese: "買い物ツール"
        case .russian: "Инструменты покупок"
        case .spanish: "Herramientas de compra"
        case .korean: "쇼핑 도구"
        case .german: "Einkaufshilfen"
        }
    }

    static func recordedQuote(_ amount: String, language: LioLanguage) -> String {
        switch language {
        case .english: "Recorded quote: \(amount)"
        case .chinese: "已记录报价：\(amount)"
        case .french: "Prix noté : \(amount)"
        case .japanese: "記録した価格：\(amount)"
        case .russian: "Записанная цена: \(amount)"
        case .spanish: "Precio anotado: \(amount)"
        case .korean: "기록된 가격: \(amount)"
        case .german: "Notierter Preis: \(amount)"
        }
    }

    static func barcodes(_ joined: String, language: LioLanguage) -> String {
        switch language {
        case .english: "Barcodes: \(joined)"
        case .chinese: "条码：\(joined)"
        case .french: "Codes-barres : \(joined)"
        case .japanese: "バーコード：\(joined)"
        case .russian: "Штрихкоды: \(joined)"
        case .spanish: "Códigos de barras: \(joined)"
        case .korean: "바코드: \(joined)"
        case .german: "Barcodes: \(joined)"
        }
    }

    static func shopLocalNoteOnly(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Local note only — no live third-party shopping prices connected."
        case .chinese: "仅本机记录，当前未接入第三方实时商品比价。"
        case .french: "Note locale uniquement — aucun prix en direct d’un service tiers n’est connecté."
        case .japanese: "この端末内のメモのみです。第三者のリアルタイム価格比較には接続していません。"
        case .russian: "Только локальная заметка — живые цены сторонних площадок не подключены."
        case .spanish: "Solo nota local: no hay precios en directo de tiendas de terceros conectados."
        case .korean: "이 기기에만 저장되는 메모이며, 외부 실시간 상품 가격 비교는 연결되어 있지 않습니다."
        case .german: "Nur lokale Notiz – keine Live-Preise von Drittanbietern verbunden."
        }
    }

    static func unreadableDish(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Unreadable dish"
        case .chinese: "未识别菜名"
        case .french: "Plat illisible"
        case .japanese: "判読できない料理"
        case .russian: "Неразборчивое блюдо"
        case .spanish: "Plato ilegible"
        case .korean: "판독할 수 없는 요리"
        case .german: "Unlesbares Gericht"
        }
    }

    static func priceToConfirm(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Price to confirm"
        case .chinese: "价格待确认"
        case .french: "Prix à confirmer"
        case .japanese: "価格は要確認"
        case .russian: "Цену уточнить"
        case .spanish: "Precio por confirmar"
        case .korean: "가격 확인 필요"
        case .german: "Preis bestätigen"
        }
    }

    static func confirmableSubtotal(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Confirmable subtotal"
        case .chinese: "可确认小计"
        case .french: "Sous-total confirmable"
        case .japanese: "確認可能な小計"
        case .russian: "Подтверждаемый подытог"
        case .spanish: "Subtotal confirmable"
        case .korean: "확인 가능한 소계"
        case .german: "Bestätigte Zwischensumme"
        }
    }

    static func showStaff(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Show staff"
        case .chinese: "给店员看"
        case .french: "Montrer au serveur"
        case .japanese: "店員に見せる"
        case .russian: "Показать персоналу"
        case .spanish: "Mostrar al personal"
        case .korean: "직원에게 보여주기"
        case .german: "Personal zeigen"
        }
    }

    static func openSettings(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Open Settings"
        case .chinese: "打开设置"
        case .french: "Ouvrir Réglages"
        case .japanese: "設定を開く"
        case .russian: "Открыть Настройки"
        case .spanish: "Abrir Ajustes"
        case .korean: "설정 열기"
        case .german: "Einstellungen öffnen"
        }
    }
}

enum LioScanResultState: Equatable, Sendable {
    case idle
    case loading(LioScanJobToken)
    case ready(LioScanJobToken, LioScanResult)
    case failed(LioScanJobToken, LioScanFailure)
}

/// Minimal payload handed out only when the user explicitly submits the active mode.
struct LioScanSubmission: Equatable, Sendable {
    let token: LioScanJobToken
    let mode: LioScanMode
    let asset: LioScanAsset
    let crop: LioScanCrop?
    let askQuestion: String
    let shopQuotedPriceCNY: Decimal?
    let shopNote: String
}

struct LioScanDependencies: Sendable {
    let aiProcessingAllowed: @MainActor @Sendable () -> Bool
    let submit: @MainActor @Sendable (LioScanSubmission) async throws -> LioScanResult
    let detectBarcodes: @Sendable (Data) async -> [String]
    let recognizeShopText: @Sendable (Data, LioScanCrop?) async -> [String]
    /// Live gate check before jumping from the Shop inquiry card to Face to Face.
    let canOpenFaceToFace: @MainActor @Sendable () -> Bool
    /// Optional ECB rate snapshot supplied by the caller; Shop never fetches rates on its own.
    let currencyRates: LioCurrencyRates?
    /// Optional read-only departure date supplied by the trip context for arrival timing checks.
    let departureDay: LioArrivalDay?

    init(
        aiProcessingAllowed: @escaping @MainActor @Sendable () -> Bool,
        submit: @escaping @MainActor @Sendable (LioScanSubmission) async throws -> LioScanResult,
        detectBarcodes: @escaping @Sendable (Data) async -> [String] = LioScanLocalBarcodeDetector.detect,
        recognizeShopText: @escaping @Sendable (Data, LioScanCrop?) async -> [String] = LioShopOCR.recognizeLines,
        canOpenFaceToFace: @escaping @MainActor @Sendable () -> Bool = { LioFaceToFaceFeature.enabledInBuild },
        currencyRates: LioCurrencyRates? = nil,
        departureDay: LioArrivalDay? = nil
    ) {
        self.aiProcessingAllowed = aiProcessingAllowed
        self.submit = submit
        self.detectBarcodes = detectBarcodes
        self.recognizeShopText = recognizeShopText
        self.canOpenFaceToFace = canOpenFaceToFace
        self.currencyRates = currencyRates
        self.departureDay = departureDay
    }

    static func localOnly(
        aiProcessingAllowed: @escaping @MainActor @Sendable () -> Bool,
        menuService: LioMenuService? = nil,
        canOpenFaceToFace: @escaping @MainActor @Sendable () -> Bool = { LioFaceToFaceFeature.enabledInBuild },
        currencyRates: LioCurrencyRates? = nil,
        departureDay: LioArrivalDay? = nil,
        askHandler: (@MainActor @Sendable (LioScanSubmission) async throws -> LioScanResult)? = nil
    ) -> LioScanDependencies {
        LioScanDependencies(
            aiProcessingAllowed: aiProcessingAllowed,
            submit: { submission in
                switch submission.mode {
                case .shop:
                    return .shop(LioScanShopSummary(
                        barcodes: submission.asset.detectedBarcodes,
                        quotedPriceCNY: submission.shopQuotedPriceCNY,
                        note: submission.shopNote.trimmingCharacters(in: .whitespacesAndNewlines),
                        recognizedText: submission.asset.recognizedTextLines.joined(separator: "\n")
                    ))
                case .menu:
                    guard let menuService else { throw LioScanFailure.serviceUnavailable }
                    do {
                        return .menu(try await menuService.read(submission.asset.jpegData))
                    } catch let failure as LioMenuFailure {
                        switch failure {
                        case .signInRequired: throw LioScanFailure.signInRequired
                        case .quota: throw LioScanFailure.quota
                        case .timedOut: throw LioScanFailure.timedOut
                        case .offline: throw LioScanFailure.offline
                        case .unreadablePhoto: throw LioScanFailure.unreadableImage
                        case .notEnabled, .alreadyUsed, .unavailable: throw LioScanFailure.serviceUnavailable
                        }
                    }
                case .askLio:
                    if let askHandler {
                        return try await askHandler(submission)
                    }
                    throw LioScanFailure.serviceUnavailable
                }
            },
            canOpenFaceToFace: canOpenFaceToFace,
            currencyRates: currencyRates,
            departureDay: departureDay
        )
    }
}

enum LioScanLocalBarcodeDetector {
    static func detect(in imageData: Data) async -> [String] {
        #if canImport(Vision)
        let request = VNDetectBarcodesRequest()
        let handler = VNImageRequestHandler(data: imageData, options: [:])
        do {
            try handler.perform([request])
            let observations = request.results ?? []
            var seen = Set<String>()
            return observations.compactMap { item in
                guard let value = item.payloadStringValue?.trimmingCharacters(in: .whitespacesAndNewlines),
                      !value.isEmpty,
                      seen.insert(value).inserted else { return nil }
                return value
            }
        } catch {
            return []
        }
        #else
        return []
        #endif
    }
}
