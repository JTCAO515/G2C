@preconcurrency import AVFoundation
import CoreGraphics
import CoreText
import Foundation
import os
import SwiftUI

// MARK: - On-Device 15s 9:16 Route Reel Models & Errors

public enum LioRouteReelError: Error, Equatable, Sendable {
    case emptyTitle
    case emptyStops
    case emptyStopName
    case tooManyStops
    case piiBlocked(LioWalletSurvivalPIIViolation)
    case writerSetupFailed
    case frameRenderFailed
    case exportFailed
    case cancelled
}

public struct LioRouteReelStop: Identifiable, Equatable, Hashable, Sendable {
    public let id: String
    public let dayNumber: Int
    public let cityLabel: String
    public let nameLocalized: String
    public let nameZH: String?
    public let timeLabel: String?

    public init(
        id: String,
        dayNumber: Int,
        cityLabel: String,
        nameLocalized: String,
        nameZH: String? = nil,
        timeLabel: String? = nil
    ) {
        self.id = id
        self.dayNumber = max(1, min(30, dayNumber))
        self.cityLabel = cityLabel
        self.nameLocalized = nameLocalized
        self.nameZH = nameZH
        self.timeLabel = timeLabel
    }
}

public enum LioRouteReelSceneKind: Equatable, Hashable, Sendable {
    case intro
    case stop(index: Int, total: Int, stop: LioRouteReelStop)
    case outro
}

public struct LioRouteReelScene: Identifiable, Equatable, Hashable, Sendable {
    public let id: String
    public let kind: LioRouteReelSceneKind
    public let startSeconds: Double
    public let durationSeconds: Double

    public var endSeconds: Double { startSeconds + durationSeconds }

    public init(id: String, kind: LioRouteReelSceneKind, startSeconds: Double, durationSeconds: Double) {
        self.id = id
        self.kind = kind
        self.startSeconds = startSeconds
        self.durationSeconds = durationSeconds
    }
}

public struct LioRouteReelSpec: Equatable, Sendable {
    public static let standardDurationSeconds: Double = 15.0
    public static let standardWidth: Int = 1080
    public static let standardHeight: Int = 1920
    public static let standardFPS: Int = 30
    public static let watermarkText: String = "go2china.space"
    public static let maxStops: Int = 6

    public let title: String
    public let daysCount: Int
    public let stops: [LioRouteReelStop]
    public let language: LioLanguage
    public let forbiddenTravelerNames: [String]

    public init(
        title: String,
        daysCount: Int,
        stops: [LioRouteReelStop],
        language: LioLanguage = .english,
        forbiddenTravelerNames: [String] = []
    ) {
        self.title = title
        self.daysCount = max(1, min(30, daysCount))
        self.stops = stops
        self.language = language
        self.forbiddenTravelerNames = forbiddenTravelerNames
    }
}

public struct LioRouteReelTimeline: Equatable, Sendable {
    public let title: String
    public let daysCount: Int
    public let cityCount: Int
    public let language: LioLanguage
    public let watermark: String
    public let totalDurationSeconds: Double
    public let canvasWidth: Int
    public let canvasHeight: Int
    public let framesPerSecond: Int
    public let scenes: [LioRouteReelScene]

    public var totalFrames: Int {
        Int((totalDurationSeconds * Double(framesPerSecond)).rounded())
    }

    public func scene(at timeSeconds: Double) -> LioRouteReelScene {
        let clamped = max(0, min(totalDurationSeconds - 0.0001, timeSeconds))
        if let matched = scenes.first(where: { clamped >= $0.startSeconds && clamped < $0.endSeconds }) {
            return matched
        }
        if let fallback = scenes.last {
            return fallback
        }
        return LioRouteReelScene(id: "outro", kind: .outro, startSeconds: 0, durationSeconds: totalDurationSeconds)
    }
}

// MARK: - 8-Language Copy for Route Reel (Zero Banned Terms, Zero Apple 3.1.1 Steering)

public enum LioRouteReelCopy {
    public static func title(_ language: LioLanguage) -> String {
        language.pick(
            en: "15s Route Reel",
            zh: "15 秒路线短片",
            fr: "Vidéo d'itinéraire 15 s",
            ja: "15秒ルート動画",
            ru: "Ролик маршрута 15 с",
            es: "Reel de ruta de 15 s",
            ko: "15초 루트 쇼츠",
            de: "15-Sek.-Routenvideo"
        )
    }

    public static func onDeviceBadge(_ language: LioLanguage) -> String {
        language.pick(
            en: "100% On-Device · Zero Cloud Upload · Zero PII",
            zh: "100% 本机合成 · 零云端上传 · 零个人隐私",
            fr: "100 % sur l'appareil · Zéro envoi cloud · Zéro PII",
            ja: "100%端末内生成・クラウド送信ゼロ・個人情報ゼロ",
            ru: "100% на устройстве · Без загрузки в облако · Без ПДн",
            es: "100 % en el dispositivo · Sin subida a la nube · Cero PII",
            ko: "100% 기기 내 합성 · 클라우드 업로드 없음 · 개인정보 없음",
            de: "100 % auf dem Gerät · Kein Cloud-Upload · Ohne PII"
        )
    }

    public static func exportButton(_ language: LioLanguage) -> String {
        language.pick(
            en: "Export 15s Vertical Video (9:16)",
            zh: "导出 15 秒竖屏短片（9:16）",
            fr: "Exporter la vidéo 15 s (9:16)",
            ja: "15秒縦型動画を書き出す（9:16）",
            ru: "Экспорт видео 15 с (9:16)",
            es: "Exportar vídeo vertical 15 s (9:16)",
            ko: "15초 세로 영상 내보내기 (9:16)",
            de: "15-Sek.-Hochformatvideo exportieren (9:16)"
        )
    }

    public static func exportingLabel(_ language: LioLanguage) -> String {
        language.pick(
            en: "Rendering on device…",
            zh: "正在本机合成中…",
            fr: "Création sur l'appareil…",
            ja: "端末内で書き出し中…",
            ru: "Сборка на устройстве…",
            es: "Generando en el dispositivo…",
            ko: "기기에서 생성 중…",
            de: "Wird auf dem Gerät erstellt…"
        )
    }

    public static func exportReadyLabel(_ language: LioLanguage) -> String {
        language.pick(
            en: "15s MP4 ready on device",
            zh: "15 秒 MP4 短片已在本机就绪",
            fr: "MP4 de 15 s prêt sur l'appareil",
            ja: "15秒MP4が端末に保存されました",
            ru: "MP4 на 15 с готов на устройстве",
            es: "MP4 de 15 s listo en el dispositivo",
            ko: "15초 MP4 영상이 기기에 준비됨",
            de: "15-Sek.-MP4 auf dem Gerät bereit"
        )
    }

    public static func exportFailedLabel(_ language: LioLanguage) -> String {
        language.pick(
            en: "Could not render the 15s video on device. Please try again.",
            zh: "本机视频合成未能完成，请重试。",
            fr: "Impossible de créer la vidéo 15 s sur l'appareil. Réessayez.",
            ja: "端末での15秒動画の作成に失敗しました。もう一度お試しください。",
            ru: "Не удалось собрать ролик на устройстве. Попробуйте ещё раз.",
            es: "No se pudo generar el vídeo de 15 s en el dispositivo. Inténtalo de nuevo.",
            ko: "기기에서 15초 영상을 생성하지 못했습니다. 다시 시도해 주세요.",
            de: "Das 15-Sek.-Video konnte nicht auf dem Gerät erstellt werden. Bitte erneut versuchen."
        )
    }

    public static func shareVideoButton(_ language: LioLanguage) -> String {
        language.pick(
            en: "Share 15s Video",
            zh: "分享 15 秒短片",
            fr: "Partager la vidéo 15 s",
            ja: "15秒動画を共有",
            ru: "Поделиться роликом 15 с",
            es: "Compartir vídeo 15 s",
            ko: "15초 영상 공유",
            de: "15-Sek.-Video teilen"
        )
    }

    public static func outroTagline(_ language: LioLanguage) -> String {
        language.pick(
            en: "Plan & explore China offline with Go2China",
            zh: "用 Go2China 安心规划中国行",
            fr: "Explorez la Chine hors ligne avec Go2China",
            ja: "Go2Chinaで安心の中国旅プラン",
            ru: "Путешествуйте по Китаю с Go2China",
            es: "Explora China sin conexión con Go2China",
            ko: "Go2China와 함께하는 스마트 중국 여행",
            de: "China offline planen & erleben mit Go2China"
        )
    }

    public static func dayStopsCaption(days: Int, stops: Int, language: LioLanguage) -> String {
        switch language {
        case .russian:
            return "\(russianDay(days)) · \(russianStop(stops))"
        case .german:
            let d = days == 1 ? "1 Tag" : "\(days) Tage"
            let s = stops == 1 ? "1 Stopp" : "\(stops) Stopps"
            return "\(d) · \(s)"
        case .chinese:
            return "\(days) 天 · \(stops) 站"
        case .japanese:
            return "\(days)日間 · \(stops)スポット"
        case .korean:
            return "\(days)일 · \(stops)곳"
        case .french:
            let d = days == 1 ? "1 jour" : "\(days) jours"
            let s = stops == 1 ? "1 étape" : "\(stops) étapes"
            return "\(d) · \(s)"
        case .spanish:
            let d = days == 1 ? "1 día" : "\(days) días"
            let s = stops == 1 ? "1 parada" : "\(stops) paradas"
            return "\(d) · \(s)"
        case .english:
            let d = days == 1 ? "1 day" : "\(days) days"
            let s = stops == 1 ? "1 stop" : "\(stops) stops"
            return "\(d) · \(s)"
        }
    }

    public static func stopBadge(day: Int, index: Int, total: Int, language: LioLanguage) -> String {
        language.pick(
            en: "DAY \(day) · STOP \(index)/\(total)",
            zh: "第 \(day) 天 · 第 \(index)/\(total) 站",
            fr: "JOUR \(day) · ÉTAPE \(index)/\(total)",
            ja: "DAY \(day) · スポット \(index)/\(total)",
            ru: "ДЕНЬ \(day) · ТОЧКА \(index)/\(total)",
            es: "DÍA \(day) · PARADA \(index)/\(total)",
            ko: "DAY \(day) · 스톱 \(index)/\(total)",
            de: "TAG \(day) · STOPP \(index)/\(total)"
        )
    }

    public static func zeroPIIBadge(_ language: LioLanguage) -> String {
        language.pick(
            en: "No personal info",
            zh: "无个人隐私",
            fr: "Sans données personnelles",
            ja: "個人情報なし",
            ru: "Без личных данных",
            es: "Sin datos personales",
            ko: "개인정보 없음",
            de: "Keine persönlichen Daten"
        )
    }

    public static func sceneLabel(_ scene: LioRouteReelScene, language: LioLanguage) -> String {
        switch scene.kind {
        case .intro:
            return language.pick(en: "Cover", zh: "片头", fr: "Intro", ja: "表紙", ru: "Обложка", es: "Portada", ko: "인트로", de: "Titel")
        case .stop(let index, _, _):
            return language.pick(en: "Stop \(index)", zh: "第 \(index) 站", fr: "Étape \(index)", ja: "スポット \(index)", ru: "Точка \(index)", es: "Parada \(index)", ko: "스톱 \(index)", de: "Stopp \(index)")
        case .outro:
            return language.pick(en: "Outro", zh: "片尾", fr: "Fin", ja: "締めの画面", ru: "Финал", es: "Cierre", ko: "아웃트로", de: "Abspann")
        }
    }

    private static func russianDay(_ count: Int) -> String {
        let mod10 = count % 10
        let mod100 = count % 100
        if mod10 == 1 && mod100 != 11 { return "\(count) день" }
        if (2...4).contains(mod10) && !(12...14).contains(mod100) { return "\(count) дня" }
        return "\(count) дней"
    }

    private static func russianStop(_ count: Int) -> String {
        let mod10 = count % 10
        let mod100 = count % 100
        if mod10 == 1 && mod100 != 11 { return "\(count) остановка" }
        if (2...4).contains(mod10) && !(12...14).contains(mod100) { return "\(count) остановки" }
        return "\(count) остановок"
    }
}

// MARK: - Storyboard / Timeline Builder (Zero-PII Enforced)

public enum LioRouteReelBuilder {
    private static let introDuration: Double = 2.5
    private static let stopsBudgetDuration: Double = 10.0

    public static func buildTimeline(from spec: LioRouteReelSpec) throws -> LioRouteReelTimeline {
        let cleanTitle = spec.title.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleanTitle.isEmpty else { throw LioRouteReelError.emptyTitle }
        guard !spec.stops.isEmpty else { throw LioRouteReelError.emptyStops }
        guard spec.stops.count <= LioRouteReelSpec.maxStops else { throw LioRouteReelError.tooManyStops }

        if let v = LioWalletSurvivalPIIGuard.firstViolation(
            in: cleanTitle,
            forbiddenNames: spec.forbiddenTravelerNames
        ) {
            throw LioRouteReelError.piiBlocked(v)
        }

        var cleanStops: [LioRouteReelStop] = []
        for stop in spec.stops {
            let trimmedName = stop.nameLocalized.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !trimmedName.isEmpty else { throw LioRouteReelError.emptyStopName }
            let trimmedCity = stop.cityLabel.trimmingCharacters(in: .whitespacesAndNewlines)
            let trimmedZH = stop.nameZH?.trimmingCharacters(in: .whitespacesAndNewlines)
            let trimmedTime = stop.timeLabel?.trimmingCharacters(in: .whitespacesAndNewlines)
            let fields = [trimmedCity, trimmedName, trimmedZH ?? "", trimmedTime ?? ""]
            for field in fields where !field.isEmpty {
                if let v = LioWalletSurvivalPIIGuard.firstViolation(
                    in: field,
                    forbiddenNames: spec.forbiddenTravelerNames
                ) {
                    throw LioRouteReelError.piiBlocked(v)
                }
            }
            cleanStops.append(LioRouteReelStop(
                id: stop.id,
                dayNumber: stop.dayNumber,
                cityLabel: trimmedCity,
                nameLocalized: trimmedName,
                nameZH: trimmedZH?.isEmpty == true ? nil : trimmedZH,
                timeLabel: trimmedTime?.isEmpty == true ? nil : trimmedTime
            ))
        }

        let citySet = Set(cleanStops.map { $0.cityLabel.lowercased() }.filter { !$0.isEmpty })
        let perStop = stopsBudgetDuration / Double(cleanStops.count)

        var scenes: [LioRouteReelScene] = []
        var cursor = 0.0
        scenes.append(LioRouteReelScene(id: "intro", kind: .intro, startSeconds: cursor, durationSeconds: introDuration))
        cursor += introDuration

        for (offset, stop) in cleanStops.enumerated() {
            let isLastStop = offset == cleanStops.count - 1
            let dur = isLastStop ? (introDuration + stopsBudgetDuration - cursor) : perStop
            scenes.append(LioRouteReelScene(
                id: "stop-\(offset + 1)-\(stop.id)",
                kind: .stop(index: offset + 1, total: cleanStops.count, stop: stop),
                startSeconds: cursor,
                durationSeconds: dur
            ))
            cursor += dur
        }

        scenes.append(LioRouteReelScene(
            id: "outro",
            kind: .outro,
            startSeconds: cursor,
            durationSeconds: LioRouteReelSpec.standardDurationSeconds - cursor
        ))

        return LioRouteReelTimeline(
            title: cleanTitle,
            daysCount: spec.daysCount,
            cityCount: max(1, citySet.count),
            language: spec.language,
            watermark: LioRouteReelSpec.watermarkText,
            totalDurationSeconds: LioRouteReelSpec.standardDurationSeconds,
            canvasWidth: LioRouteReelSpec.standardWidth,
            canvasHeight: LioRouteReelSpec.standardHeight,
            framesPerSecond: LioRouteReelSpec.standardFPS,
            scenes: scenes
        )
    }
}

// MARK: - Cached CoreText Typography & Palette (Zero Per-Frame Font Churn)

final class LioRouteReelRenderCache {
    let scale: CGFloat
    let colorSpace: CGColorSpace
    let paperColor: CGColor
    let surfaceColor: CGColor
    let inkColor: CGColor
    let inkSecondaryColor: CGColor
    let vermilionColor: CGColor
    let jadeColor: CGColor
    let hairlineColor: CGColor

    let eyebrowFont: CTFont
    let titleFont: CTFont
    let stopTitleFont: CTFont
    let subtitleFont: CTFont
    let bodyFont: CTFont
    let badgeFont: CTFont
    let footerFont: CTFont
    let wrapStyle: CTParagraphStyle

    init(scale: CGFloat) {
        self.scale = scale
        self.colorSpace = CGColorSpaceCreateDeviceRGB()
        func rgb(_ r: CGFloat, _ g: CGFloat, _ b: CGFloat) -> CGColor {
            CGColor(colorSpace: CGColorSpaceCreateDeviceRGB(), components: [r, g, b, 1.0])!
        }
        self.paperColor = rgb(0xFA / 255.0, 0xF6 / 255.0, 0xEF / 255.0)
        self.surfaceColor = rgb(1.0, 1.0, 1.0)
        self.inkColor = rgb(0x1F / 255.0, 0x1A / 255.0, 0x15 / 255.0)
        self.inkSecondaryColor = rgb(0x56 / 255.0, 0x4E / 255.0, 0x47 / 255.0)
        self.vermilionColor = rgb(0xC0 / 255.0, 0x35 / 255.0, 0x2B / 255.0)
        self.jadeColor = rgb(0x14 / 255.0, 0x5C / 255.0, 0x42 / 255.0)
        self.hairlineColor = rgb(0xE4 / 255.0, 0xDA / 255.0, 0xCB / 255.0)

        func makeCJKFont(bold: Bool, size: CGFloat) -> CTFont {
            let clamped = max(8.0, size)
            // PingFangSC renders Latin + CJK cleanly on both iOS and macOS with automatic CoreText cascade fallback.
            let name: CFString = (bold ? "PingFangSC-Semibold" : "PingFangSC-Regular") as CFString
            return CTFontCreateWithName(name, clamped, nil)
        }

        self.eyebrowFont = makeCJKFont(bold: true, size: 30.0 * scale)
        self.titleFont = makeCJKFont(bold: true, size: 58.0 * scale)
        self.stopTitleFont = makeCJKFont(bold: true, size: 52.0 * scale)
        self.subtitleFont = makeCJKFont(bold: false, size: 40.0 * scale)
        self.bodyFont = makeCJKFont(bold: false, size: 34.0 * scale)
        self.badgeFont = makeCJKFont(bold: true, size: 32.0 * scale)
        self.footerFont = makeCJKFont(bold: true, size: 28.0 * scale)

        var lineBreak = CTLineBreakMode.byWordWrapping
        self.wrapStyle = withUnsafeBytes(of: &lineBreak) { rawBuf in
            var setting = CTParagraphStyleSetting(
                spec: .lineBreakMode,
                valueSize: MemoryLayout<CTLineBreakMode>.size,
                value: rawBuf.baseAddress!
            )
            return CTParagraphStyleCreate(&setting, 1)
        }
    }
}

// MARK: - Pure CoreGraphics + CTFramesetter On-Device Frame Renderer (iOS & macOS)

public enum LioRouteReelFrameRenderer {
    public static func alignedEvenDimension(_ raw: Int, minimum: Int) -> Int {
        let clamped = max(minimum, raw)
        return clamped.isMultiple(of: 2) ? clamped : clamped + 1
    }

    public static func renderFrame(
        timeline: LioRouteReelTimeline,
        at timeSeconds: Double,
        width: Int? = nil,
        height: Int? = nil
    ) -> CGImage? {
        let w = alignedEvenDimension(width ?? timeline.canvasWidth, minimum: 90)
        let h = alignedEvenDimension(height ?? timeline.canvasHeight, minimum: 160)
        let cache = LioRouteReelRenderCache(scale: CGFloat(w) / 1080.0)
        guard let ctx = CGContext(
            data: nil,
            width: w,
            height: h,
            bitsPerComponent: 8,
            bytesPerRow: w * 4,
            space: cache.colorSpace,
            bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue
        ) else {
            return nil
        }
        drawFrame(in: ctx, size: CGSize(width: w, height: h), timeline: timeline, at: timeSeconds, cache: cache)
        return ctx.makeImage()
    }

    static func drawFrame(
        in ctx: CGContext,
        size: CGSize,
        timeline: LioRouteReelTimeline,
        at timeSeconds: Double,
        cache: LioRouteReelRenderCache
    ) {
        let w = size.width
        let h = size.height
        let scale = cache.scale
        let scene = timeline.scene(at: timeSeconds)
        let globalProgress = max(0, min(1, timeSeconds / max(0.01, timeline.totalDurationSeconds)))

        // 1. Warm paper background
        ctx.setFillColor(cache.paperColor)
        ctx.fill(CGRect(origin: .zero, size: size))

        // 2. Editorial card surface
        let margin = 48.0 * scale
        let cardRect = CGRect(x: margin, y: margin, width: w - margin * 2, height: h - margin * 2)
        let corner = LioTheme.Radius.hero * scale
        let cardPath = CGPath(roundedRect: cardRect, cornerWidth: corner, cornerHeight: corner, transform: nil)
        ctx.setFillColor(cache.surfaceColor)
        ctx.addPath(cardPath)
        ctx.fillPath()
        ctx.setStrokeColor(cache.hairlineColor)
        ctx.setLineWidth(max(1, 3.0 * scale))
        ctx.addPath(cardPath)
        ctx.strokePath()

        // 3. Top progress bar
        let barMargin = 88.0 * scale
        let textWidth = max(40.0, w - barMargin * 2)
        let barY = h - 118.0 * scale
        let barH = max(4, 10.0 * scale)
        ctx.setFillColor(cache.hairlineColor)
        ctx.fill(CGRect(x: barMargin, y: barY, width: textWidth, height: barH))
        ctx.setFillColor(cache.vermilionColor)
        ctx.fill(CGRect(x: barMargin, y: barY, width: textWidth * CGFloat(globalProgress), height: barH))

        // 4. Eyebrow brand
        drawWrappedBox(
            in: ctx,
            text: "GO2CHINA · ROUTE REEL",
            rect: CGRect(x: barMargin, y: h - 240.0 * scale, width: textWidth, height: 80.0 * scale),
            font: cache.eyebrowFont,
            color: cache.vermilionColor,
            wrapStyle: cache.wrapStyle
        )

        // 5. Scene editorial content (strictly bounded CTFramesetter boxes — zero horizontal overflow!)
        let stopScenes = timeline.scenes.compactMap { s -> LioRouteReelStop? in
            if case .stop(_, _, let stop) = s.kind { return stop }
            return nil
        }

        switch scene.kind {
        case .intro:
            drawWrappedBox(
                in: ctx,
                text: timeline.title,
                rect: CGRect(x: barMargin, y: h * 0.56, width: textWidth, height: h * 0.22),
                font: cache.titleFont,
                color: cache.inkColor,
                wrapStyle: cache.wrapStyle
            )
            let subtitle = LioRouteReelCopy.dayStopsCaption(days: timeline.daysCount, stops: stopScenes.count, language: timeline.language)
            drawWrappedBox(
                in: ctx,
                text: subtitle,
                rect: CGRect(x: barMargin, y: h * 0.44, width: textWidth, height: h * 0.10),
                font: cache.subtitleFont,
                color: cache.jadeColor,
                wrapStyle: cache.wrapStyle
            )
            drawRouteNodes(in: ctx, count: stopScenes.count, activeIndex: 0, width: w, y: h * 0.34, cache: cache)

        case .stop(let index, let total, let stop):
            let badgeText = LioRouteReelCopy.stopBadge(day: stop.dayNumber, index: index, total: total, language: timeline.language)
            drawWrappedBox(
                in: ctx,
                text: badgeText,
                rect: CGRect(x: barMargin, y: h * 0.72, width: textWidth, height: h * 0.06),
                font: cache.badgeFont,
                color: cache.jadeColor,
                wrapStyle: cache.wrapStyle
            )
            if !stop.cityLabel.isEmpty {
                drawWrappedBox(
                    in: ctx,
                    text: stop.cityLabel,
                    rect: CGRect(x: barMargin, y: h * 0.65, width: textWidth, height: h * 0.06),
                    font: cache.bodyFont,
                    color: cache.inkSecondaryColor,
                    wrapStyle: cache.wrapStyle
                )
            }
            drawWrappedBox(
                in: ctx,
                text: stop.nameLocalized,
                rect: CGRect(x: barMargin, y: h * 0.49, width: textWidth, height: h * 0.15),
                font: cache.stopTitleFont,
                color: cache.inkColor,
                wrapStyle: cache.wrapStyle
            )
            if let zh = stop.nameZH, !zh.isEmpty {
                drawWrappedBox(
                    in: ctx,
                    text: zh,
                    rect: CGRect(x: barMargin, y: h * 0.41, width: textWidth, height: h * 0.08),
                    font: cache.subtitleFont,
                    color: cache.inkSecondaryColor,
                    wrapStyle: cache.wrapStyle
                )
            }
            if let time = stop.timeLabel, !time.isEmpty {
                drawWrappedBox(
                    in: ctx,
                    text: time,
                    rect: CGRect(x: barMargin, y: h * 0.35, width: textWidth, height: h * 0.05),
                    font: cache.badgeFont,
                    color: cache.vermilionColor,
                    wrapStyle: cache.wrapStyle
                )
            }
            drawRouteNodes(in: ctx, count: total, activeIndex: index, width: w, y: h * 0.28, cache: cache)

        case .outro:
            drawWrappedBox(
                in: ctx,
                text: timeline.watermark.uppercased(),
                rect: CGRect(x: barMargin, y: h * 0.60, width: textWidth, height: h * 0.12),
                font: cache.titleFont,
                color: cache.vermilionColor,
                wrapStyle: cache.wrapStyle
            )
            drawWrappedBox(
                in: ctx,
                text: LioRouteReelCopy.outroTagline(timeline.language),
                rect: CGRect(x: barMargin, y: h * 0.47, width: textWidth, height: h * 0.12),
                font: cache.subtitleFont,
                color: cache.inkColor,
                wrapStyle: cache.wrapStyle
            )
            drawWrappedBox(
                in: ctx,
                text: LioRouteReelCopy.onDeviceBadge(timeline.language),
                rect: CGRect(x: barMargin, y: h * 0.37, width: textWidth, height: h * 0.09),
                font: cache.footerFont,
                color: cache.jadeColor,
                wrapStyle: cache.wrapStyle
            )
            drawRouteNodes(in: ctx, count: stopScenes.count, activeIndex: stopScenes.count, width: w, y: h * 0.29, cache: cache)
        }

        // 6. Persistent `go2china.space` watermark & zero-PII footer
        let footerY = 96.0 * scale
        ctx.setStrokeColor(cache.hairlineColor)
        ctx.setLineWidth(max(1, 2.0 * scale))
        ctx.move(to: CGPoint(x: barMargin, y: footerY + 86.0 * scale))
        ctx.addLine(to: CGPoint(x: w - barMargin, y: footerY + 86.0 * scale))
        ctx.strokePath()

        drawWrappedBox(
            in: ctx,
            text: "\(timeline.watermark) · 15s · Zero PII",
            rect: CGRect(x: barMargin, y: footerY, width: textWidth, height: 72.0 * scale),
            font: cache.footerFont,
            color: cache.inkColor,
            wrapStyle: cache.wrapStyle
        )
    }

    private static func drawRouteNodes(
        in ctx: CGContext,
        count: Int,
        activeIndex: Int,
        width: CGFloat,
        y: CGFloat,
        cache: LioRouteReelRenderCache
    ) {
        guard count > 0 else { return }
        let scale = cache.scale
        let startX = 120.0 * scale
        let endX = width - 120.0 * scale
        let span = max(1.0, endX - startX)
        let step = count > 1 ? span / CGFloat(count - 1) : 0
        let dotDiameter = max(8.0, 28.0 * scale)

        if count > 1 {
            ctx.setStrokeColor(cache.hairlineColor)
            ctx.setLineWidth(max(2, 6.0 * scale))
            ctx.move(to: CGPoint(x: startX, y: y))
            ctx.addLine(to: CGPoint(x: endX, y: y))
            ctx.strokePath()

            if activeIndex > 1 {
                let reachedX = startX + step * CGFloat(min(activeIndex - 1, count - 1))
                ctx.setStrokeColor(cache.vermilionColor)
                ctx.move(to: CGPoint(x: startX, y: y))
                ctx.addLine(to: CGPoint(x: reachedX, y: y))
                ctx.strokePath()
            }
        }

        for idx in 0..<count {
            let cx = count > 1 ? startX + step * CGFloat(idx) : width * 0.5
            let isReached = (idx + 1) <= activeIndex
            let rect = CGRect(x: cx - dotDiameter * 0.5, y: y - dotDiameter * 0.5, width: dotDiameter, height: dotDiameter)
            ctx.setFillColor(isReached ? cache.vermilionColor : cache.hairlineColor)
            ctx.fillEllipse(in: rect)
        }
    }

    private static func drawWrappedBox(
        in ctx: CGContext,
        text: String,
        rect: CGRect,
        font: CTFont,
        color: CGColor,
        wrapStyle: CTParagraphStyle
    ) {
        let attrs: [CFString: Any] = [
            kCTFontAttributeName: font,
            kCTForegroundColorAttributeName: color,
            kCTParagraphStyleAttributeName: wrapStyle,
        ]
        let attrStr = CFAttributedStringCreate(nil, text as CFString, attrs as CFDictionary)!
        let framesetter = CTFramesetterCreateWithAttributedString(attrStr)
        let path = CGPath(rect: rect, transform: nil)
        let frame = CTFramesetterCreateFrame(framesetter, CFRangeMake(0, 0), path, nil)
        ctx.saveGState()
        ctx.textMatrix = .identity
        CTFrameDraw(frame, ctx)
        ctx.restoreGState()
    }
}

// MARK: - Non-Blocking, Cancellation-Safe On-Device AVFoundation MP4 Exporter

public enum LioRouteReelExporter {
    private final class ExportCancellationState: @unchecked Sendable {
        private let lock = OSAllocatedUnfairLock()
        private var cancelled = false

        func markCancelled() {
            lock.withLock { cancelled = true }
        }

        var isCancelled: Bool {
            lock.withLock { cancelled }
        }
    }

    /// Exports a 15s 9:16 H.264 MP4 100% on-device using `requestMediaDataWhenReady(on:)`,
    /// per-frame `autoreleasepool`, `withTaskCancellationHandler`, and `await writer.finishWriting()`.
    /// Zero `Thread.sleep`, zero `DispatchSemaphore.wait()`, cleans up partial files on error/cancel.
    public static func exportMP4(
        timeline: LioRouteReelTimeline,
        to outputURL: URL,
        outputWidth: Int? = nil,
        outputHeight: Int? = nil,
        framesPerSecond: Int? = nil
    ) async throws -> URL {
        let width = LioRouteReelFrameRenderer.alignedEvenDimension(outputWidth ?? timeline.canvasWidth, minimum: 90)
        let height = LioRouteReelFrameRenderer.alignedEvenDimension(outputHeight ?? timeline.canvasHeight, minimum: 160)
        let fps = max(1, framesPerSecond ?? timeline.framesPerSecond)
        let totalFrames = max(1, Int((timeline.totalDurationSeconds * Double(fps)).rounded()))

        try Task.checkCancellation()
        if FileManager.default.fileExists(atPath: outputURL.path) {
            try FileManager.default.removeItem(at: outputURL)
        }

        let writer: AVAssetWriter
        do {
            writer = try AVAssetWriter(outputURL: outputURL, fileType: .mp4)
        } catch {
            throw LioRouteReelError.writerSetupFailed
        }

        let videoSettings: [String: Any] = [
            AVVideoCodecKey: AVVideoCodecType.h264,
            AVVideoWidthKey: width,
            AVVideoHeightKey: height,
        ]
        let input = AVAssetWriterInput(mediaType: .video, outputSettings: videoSettings)
        input.expectsMediaDataInRealTime = false

        let pixelAttributes: [String: Any] = [
            kCVPixelBufferPixelFormatTypeKey as String: Int(kCVPixelFormatType_32BGRA),
            kCVPixelBufferWidthKey as String: width,
            kCVPixelBufferHeightKey as String: height,
        ]
        let adaptor = AVAssetWriterInputPixelBufferAdaptor(
            assetWriterInput: input,
            sourcePixelBufferAttributes: pixelAttributes
        )

        guard writer.canAdd(input) else { throw LioRouteReelError.writerSetupFailed }
        writer.add(input)
        guard writer.startWriting() else { throw LioRouteReelError.writerSetupFailed }
        writer.startSession(atSourceTime: .zero)

        let session = ExportSession(
            writer: writer,
            input: input,
            adaptor: adaptor,
            timeline: timeline,
            width: width,
            height: height,
            fps: fps,
            totalFrames: totalFrames,
            queue: DispatchQueue(label: "space.go2china.walletkit.routereel.export", qos: .userInitiated)
        )

        do {
            try await withTaskCancellationHandler {
                try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<Void, Error>) in
                    session.start(continuation: continuation)
                }
            } onCancel: {
                session.cancelFromTask()
            }

            if session.isCancelled || Task.isCancelled {
                await session.cancelWritingOnQueue()
                try? FileManager.default.removeItem(at: outputURL)
                throw LioRouteReelError.cancelled
            }

            let finalStatus = await session.finishWriting()
            guard finalStatus == .completed else {
                try? FileManager.default.removeItem(at: outputURL)
                throw LioRouteReelError.exportFailed
            }
            return outputURL
        } catch {
            await session.cancelWritingOnQueue()
            try? FileManager.default.removeItem(at: outputURL)
            throw error
        }
    }

    /// Serial-queue-confined AVAssetWriter session (Swift 6 strict-concurrency safe, zero Sendable warnings).
    private final class ExportSession: @unchecked Sendable {
        private let writer: AVAssetWriter
        private let input: AVAssetWriterInput
        private let adaptor: AVAssetWriterInputPixelBufferAdaptor
        private let timeline: LioRouteReelTimeline
        private let width: Int
        private let height: Int
        private let fps: Int
        private let totalFrames: Int
        private let queue: DispatchQueue
        private let cancelState = ExportCancellationState()
        private let cache: LioRouteReelRenderCache
        private let bitmapInfo: UInt32 = CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue

        // Mutable state accessed EXCLUSIVELY on `queue`.
        private var frameIdx: Int = 0
        private var settled: Bool = false
        private var continuation: CheckedContinuation<Void, Error>?

        init(
            writer: AVAssetWriter,
            input: AVAssetWriterInput,
            adaptor: AVAssetWriterInputPixelBufferAdaptor,
            timeline: LioRouteReelTimeline,
            width: Int,
            height: Int,
            fps: Int,
            totalFrames: Int,
            queue: DispatchQueue
        ) {
            self.writer = writer
            self.input = input
            self.adaptor = adaptor
            self.timeline = timeline
            self.width = width
            self.height = height
            self.fps = fps
            self.totalFrames = totalFrames
            self.queue = queue
            self.cache = LioRouteReelRenderCache(scale: CGFloat(width) / 1080.0)
        }

        var isCancelled: Bool {
            cancelState.isCancelled
        }

        func start(continuation: CheckedContinuation<Void, Error>) {
            queue.async { [self] in
                if self.settled {
                    continuation.resume(throwing: LioRouteReelError.cancelled)
                    return
                }
                self.continuation = continuation
                if self.cancelState.isCancelled {
                    self.writer.cancelWriting()
                    self.settleOnQueue(.failure(LioRouteReelError.cancelled))
                    return
                }
                self.input.requestMediaDataWhenReady(on: self.queue) { [self] in
                    self.drainReadyFramesOnQueue()
                }
            }
        }

        func cancelFromTask() {
            cancelState.markCancelled()
            queue.async { [self] in
                if self.writer.status == .writing {
                    self.writer.cancelWriting()
                }
                self.settleOnQueue(.failure(LioRouteReelError.cancelled))
            }
        }

        func cancelWritingOnQueue() async {
            await withCheckedContinuation { (done: CheckedContinuation<Void, Never>) in
                queue.async { [self] in
                    if self.writer.status == .writing {
                        self.writer.cancelWriting()
                    }
                    done.resume()
                }
            }
        }

        func finishWriting() async -> AVAssetWriter.Status {
            await writer.finishWriting()
            return writer.status
        }

        private func settleOnQueue(_ result: Result<Void, Error>) {
            guard !settled else { return }
            settled = true
            if case .success = result, writer.status == .writing {
                input.markAsFinished()
            }
            let cont = continuation
            continuation = nil
            cont?.resume(with: result)
        }

        private func drainReadyFramesOnQueue() {
            while !settled && input.isReadyForMoreMediaData {
                if cancelState.isCancelled {
                    if writer.status == .writing {
                        writer.cancelWriting()
                    }
                    settleOnQueue(.failure(LioRouteReelError.cancelled))
                    return
                }
                if writer.status != .writing {
                    settleOnQueue(.failure(LioRouteReelError.exportFailed))
                    return
                }
                if frameIdx >= totalFrames {
                    settleOnQueue(.success(()))
                    return
                }

                let currentIdx = frameIdx
                var stepError: LioRouteReelError?
                autoreleasepool {
                    guard let pool = adaptor.pixelBufferPool else {
                        stepError = .exportFailed
                        return
                    }
                    var pixelBufferOut: CVPixelBuffer?
                    let status = CVPixelBufferPoolCreatePixelBuffer(nil, pool, &pixelBufferOut)
                    guard status == kCVReturnSuccess, let pixelBuffer = pixelBufferOut else {
                        stepError = .frameRenderFailed
                        return
                    }
                    CVPixelBufferLockBaseAddress(pixelBuffer, [])
                    defer { CVPixelBufferUnlockBaseAddress(pixelBuffer, []) }
                    guard let base = CVPixelBufferGetBaseAddress(pixelBuffer),
                          let ctx = CGContext(
                            data: base,
                            width: width,
                            height: height,
                            bitsPerComponent: 8,
                            bytesPerRow: CVPixelBufferGetBytesPerRow(pixelBuffer),
                            space: cache.colorSpace,
                            bitmapInfo: bitmapInfo
                          ) else {
                        stepError = .frameRenderFailed
                        return
                    }

                    let timeSeconds = Double(currentIdx) / Double(fps)
                    LioRouteReelFrameRenderer.drawFrame(
                        in: ctx,
                        size: CGSize(width: width, height: height),
                        timeline: timeline,
                        at: timeSeconds,
                        cache: cache
                    )

                    let pts = CMTime(value: CMTimeValue(currentIdx), timescale: CMTimeScale(fps))
                    if !adaptor.append(pixelBuffer, withPresentationTime: pts) {
                        stepError = .exportFailed
                    }
                }

                if let stepError {
                    settleOnQueue(.failure(stepError))
                    return
                }
                frameIdx += 1
            }
        }
    }
}

// MARK: - Public Entry Point: LioRouteReelPreviewView

/// Public standalone SwiftUI preview & on-device 15s 9:16 route reel exporter view.
public struct LioRouteReelPreviewView: View {
    public let timeline: LioRouteReelTimeline

    @State private var playheadSeconds: Double = 0.0
    @State private var isExporting = false
    @State private var exportedURL: URL?
    @State private var exportFailed = false
    @State private var exportTask: Task<Void, Never>?

    public init(timeline: LioRouteReelTimeline) {
        self.timeline = timeline
    }

    private var activeScene: LioRouteReelScene {
        timeline.scene(at: playheadSeconds)
    }

    public var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                headerSection
                onDevicePrivacyBanner
                verticalPreviewCard
                scrubberControls
                sceneChipStrip
                exportActionButton
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.vertical, LioTheme.Spacing.md)
        }
        .lioPage()
        .onDisappear {
            exportTask?.cancel()
            exportTask = nil
            cleanupExportedTempFile()
        }
    }

    private var headerSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(LioRouteReelCopy.title(timeline.language))
                .font(LioTheme.display(.title2).bold())
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
            Text(timeline.title)
                .font(.subheadline.weight(.medium))
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private var onDevicePrivacyBanner: some View {
        HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
            Image(systemName: "film.stack")
                .foregroundStyle(LioTheme.jade)
                .accessibilityHidden(true)
            Text(LioRouteReelCopy.onDeviceBadge(timeline.language))
                .font(.caption.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            LioTheme.surfaceSunken,
            in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
        )
        .accessibilityIdentifier("lio.routereel.privacy.banner")
    }

    private var verticalPreviewCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            HStack {
                Text(verbatim: "GO2CHINA · 9:16")
                    .font(.caption.weight(.bold))
                    .foregroundStyle(LioTheme.vermilion)
                Spacer()
                Text(formattedSeconds(playheadSeconds) + " / 15.0s")
                    .font(.caption.monospacedDigit().weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
            }

            Spacer(minLength: LioTheme.Spacing.md)

            scenePreviewBody(activeScene)

            Spacer(minLength: LioTheme.Spacing.md)

            Divider().overlay(LioTheme.hairline)

            HStack {
                Text(timeline.watermark)
                    .font(.footnote.weight(.bold))
                    .foregroundStyle(LioTheme.ink)
                Spacer()
                Text(LioRouteReelCopy.zeroPIIBadge(timeline.language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.jade)
                    .lineLimit(1)
                    .minimumScaleFactor(0.75)
                    .allowsTightening(true)
            }
        }
        .padding(LioTheme.Spacing.lg)
        .frame(maxWidth: .infinity, minHeight: 360, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.hero, style: .continuous))
        .accessibilityIdentifier("lio.routereel.preview.canvas")
    }

    @ViewBuilder
    private func scenePreviewBody(_ scene: LioRouteReelScene) -> some View {
        switch scene.kind {
        case .intro:
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Text(timeline.title)
                    .font(LioTheme.display(.title).bold())
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                let stopCount = timeline.scenes.filter {
                    if case .stop = $0.kind { return true }
                    return false
                }.count
                Text(LioRouteReelCopy.dayStopsCaption(days: timeline.daysCount, stops: stopCount, language: timeline.language))
                    .font(.headline)
                    .foregroundStyle(LioTheme.jade)
                    .fixedSize(horizontal: false, vertical: true)
            }
        case .stop(let index, let total, let stop):
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Text(LioRouteReelCopy.stopBadge(day: stop.dayNumber, index: index, total: total, language: timeline.language))
                    .font(.caption.weight(.bold))
                    .foregroundStyle(LioTheme.jade)
                    .fixedSize(horizontal: false, vertical: true)
                if !stop.cityLabel.isEmpty {
                    Text(stop.cityLabel)
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Text(stop.nameLocalized)
                    .font(LioTheme.display(.title2).bold())
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                if let zh = stop.nameZH, !zh.isEmpty {
                    Text(zh)
                        .font(.headline)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if let time = stop.timeLabel, !time.isEmpty {
                    Text(time)
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.vermilion)
                }
            }
        case .outro:
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Text(timeline.watermark)
                    .font(LioTheme.display(.title).bold())
                    .foregroundStyle(LioTheme.vermilion)
                Text(LioRouteReelCopy.outroTagline(timeline.language))
                    .font(.headline)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private var scrubberControls: some View {
        Slider(value: $playheadSeconds, in: 0.0...timeline.totalDurationSeconds, step: 0.5)
            .tint(LioTheme.vermilion)
            .frame(minHeight: 44)
            .accessibilityIdentifier("lio.routereel.scrubber")
    }

    private var sceneChipStrip: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: LioTheme.Spacing.xs) {
                ForEach(timeline.scenes) { scene in
                    let isSelected = scene.id == activeScene.id
                    Button {
                        playheadSeconds = scene.startSeconds
                    } label: {
                        Text(LioRouteReelCopy.sceneLabel(scene, language: timeline.language))
                            .font(.caption.weight(.semibold))
                            .multilineTextAlignment(.center)
                            .fixedSize(horizontal: false, vertical: true)
                            .foregroundStyle(isSelected ? LioTheme.onVermilion : LioTheme.ink)
                            .padding(.horizontal, LioTheme.Spacing.sm)
                            .padding(.vertical, LioTheme.Spacing.xs)
                            .frame(minWidth: 44, minHeight: 44)
                            .background(isSelected ? LioTheme.vermilion : LioTheme.surface, in: Capsule())
                            .overlay {
                                if !isSelected {
                                    Capsule().stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                                }
                            }
                    }
                    .accessibilityIdentifier("lio.routereel.scene.\(scene.id)")
                }
            }
        }
    }

    private var exportActionButton: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Button {
                startOnDeviceExport()
            } label: {
                Text(isExporting ? LioRouteReelCopy.exportingLabel(timeline.language) : LioRouteReelCopy.exportButton(timeline.language))
                    .font(.headline)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
                    .foregroundStyle(LioTheme.onVermilion)
                    .padding(.horizontal, LioTheme.Spacing.md)
                    .padding(.vertical, LioTheme.Spacing.sm)
                    .frame(maxWidth: .infinity, minHeight: 48)
                    .background(LioTheme.vermilion, in: Capsule())
            }
            .disabled(isExporting)
            .accessibilityIdentifier("lio.routereel.export.button")

            if let exportedURL {
                Text(LioRouteReelCopy.exportReadyLabel(timeline.language))
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(LioTheme.jade)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.routereel.export.ready")

                ShareLink(item: exportedURL) {
                    Text(LioRouteReelCopy.shareVideoButton(timeline.language))
                        .font(.subheadline.weight(.semibold))
                        .multilineTextAlignment(.center)
                        .fixedSize(horizontal: false, vertical: true)
                        .foregroundStyle(LioTheme.porcelain)
                        .padding(.horizontal, LioTheme.Spacing.md)
                        .padding(.vertical, LioTheme.Spacing.xs)
                        .frame(maxWidth: .infinity, minHeight: 44)
                        .background(LioTheme.surface, in: Capsule())
                        .overlay {
                            Capsule().stroke(LioTheme.porcelain, lineWidth: LioTheme.outlineWidth)
                        }
                }
                .accessibilityIdentifier("lio.routereel.share.button")
            }

            if exportFailed {
                Text(LioRouteReelCopy.exportFailedLabel(timeline.language))
                    .font(.footnote.weight(.medium))
                    .foregroundStyle(LioTheme.vermilion)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.routereel.export.failed")
            }
        }
    }

    private func cleanupExportedTempFile() {
        if let old = exportedURL {
            try? FileManager.default.removeItem(at: old)
            exportedURL = nil
        }
    }

    private func startOnDeviceExport() {
        guard !isExporting else { return }
        exportTask?.cancel()
        cleanupExportedTempFile()
        isExporting = true
        exportFailed = false

        let destination = FileManager.default.temporaryDirectory
            .appendingPathComponent("go2china-route-reel-\(UUID().uuidString.lowercased()).mp4")
        let snap = timeline

        exportTask = Task {
            do {
                let url = try await LioRouteReelExporter.exportMP4(timeline: snap, to: destination)
                await MainActor.run {
                    guard !Task.isCancelled else {
                        try? FileManager.default.removeItem(at: url)
                        isExporting = false
                        return
                    }
                    exportedURL = url
                    isExporting = false
                }
            } catch {
                await MainActor.run {
                    try? FileManager.default.removeItem(at: destination)
                    exportFailed = !(error is CancellationError || (error as? LioRouteReelError) == .cancelled)
                    isExporting = false
                }
            }
        }
    }

    private func formattedSeconds(_ seconds: Double) -> String {
        let tenths = Int((seconds * 10.0).rounded())
        return "\(tenths / 10).\(tenths % 10)s"
    }
}
