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
        case .askLio: language.text("Ask Lio", "问 Lio")
        case .menu: language.text("Menu", "菜单")
        case .shop: language.text("Shop", "购物")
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
            language.text("Photograph signs, buildings, products, or Chinese screens. Lio explains what you select; it never enters passwords or confirms payments.",
                          "拍摄路牌、建筑、商品或中文界面。Lio 只解释你选中的内容，不会代填密码或确认支付。")
        case .menu:
            language.text("Frame dish names and prices clearly so you can translate, pick dishes, and check confirmable subtotals.",
                          "请尽量把菜名和价格拍全，方便翻译、选菜并核对可确认小计。")
        case .shop:
            language.text("Aim at the item, packaging, model label, or barcode. Enter an in-store quote to keep a clear local comparison note.",
                          "对准实物、包装、型号标签或条码；补充店内报价后可在本地整理比价笔记。")
        }
    }

    func primaryActionTitle(_ language: LioLanguage) -> String {
        switch self {
        case .askLio: language.text("Ask Lio", "问 Lio")
        case .menu: language.text("Read menu", "识别菜单")
        case .shop: language.text("Save local note", "整理本地记录")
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
            return language.text(
                "Camera access is off. Choose a photo from your library instead, or allow access in Settings.",
                "相机权限未开启，推荐从相册选图，也可前往设置开启。"
            )
        case .cameraRestricted:
            return language.text(
                "Camera access is restricted on this device and can’t be changed in Settings. Choose a photo from your library instead.",
                "此设备的相机使用受限，无法在设置中开启，请从相册选图。"
            )
        case .hardwareUnavailable:
            return language.text(
                "This device doesn’t have an available camera here. Choose a photo from your library instead.",
                "此设备当前没有可用相机，请从相册选图。"
            )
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
            language.text("Take or choose a photo first.", "请先拍照或从相册选图。")
        case .aiProcessingNotAllowed:
            language.text("AI processing is turned off in Settings.", "AI 处理已在设置中关闭。")
        case .serviceUnavailable:
            language.text("Scan service is temporarily unavailable. Try again.", "扫描服务暂时不可用，请重试。")
        case .offline:
            language.text("You’re offline. Connect to the internet and try again.", "当前无网络，联网后再试。")
        case .timedOut:
            language.text("This took too long. Please try again.", "请求超时，请重试。")
        case .quota:
            language.text("Usage limit reached. Try again later.", "当前额度已用完，请稍后重试。")
        case .signInRequired:
            language.text("Sign in again to continue.", "请重新登录后再试。")
        case .unreadableImage:
            language.text("Couldn’t read this photo. Try another image.", "无法识别这张图片，请换一张重试。")
        case .noText:
            language.text("No text was found in this selection. Try another angle.", "当前选区未识别到文字，请调整后重试。")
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
