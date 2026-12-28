import CoreGraphics
import CoreText
import Foundation

/// Lays a roadbook out as an A4 PDF with Core Text, entirely on the device: no web view, no server, no third party.
/// Cover, then each day starting on a new page, then where to stay and the essentials. Long days continue
/// on the next page. Places keep their Chinese name and address in English roadbooks so a driver can read them.
enum LioRoadbookPDF {
    enum ExportError: Error, Equatable {
        /// The roadbook being exported does not match the latest confirmed trip canvas (P05).
        case canvasMismatch
    }

    static let pageSize = CGSize(width: 595, height: 842)
    private static let margin: CGFloat = 48
    private static let footerHeight: CGFloat = 28

    /// Verifies `roadbook` matches the current confirmed `canvas` (when provided) before generating PDF bytes (P05).
    static func verifiedData(
        for roadbook: LioRoadbook,
        canvas: LioTripCanvas?,
        language: LioLanguage,
        bookingRules: Bool = LioAttractionBookingFeature.enabledInBuild,
        today: Date = .now
    ) throws -> Data {
        if let canvas, !roadbook.matchesCanvas(canvas) {
            throw ExportError.canvasMismatch
        }
        return data(for: roadbook, language: language, bookingRules: bookingRules, today: today)
    }

    /// Writes a canvas-verified PDF into `directory` for the share sheet (P05).
    static func writeVerified(
        _ roadbook: LioRoadbook,
        canvas: LioTripCanvas?,
        language: LioLanguage,
        to directory: URL
    ) throws -> URL {
        let bytes = try verifiedData(for: roadbook, canvas: canvas, language: language)
        let files = FileManager.default
        if files.fileExists(atPath: directory.path) { try files.removeItem(at: directory) }
        try files.createDirectory(at: directory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        let url = directory.appendingPathComponent(fileName(for: roadbook, language: language))
        #if os(iOS)
        try bytes.write(to: url, options: [.atomic, .completeFileProtection])
        #else
        try bytes.write(to: url, options: [.atomic])
        #endif
        return url
    }

    /// `bookingRules` adds the ticket-booking line to sights we have a rule for (#1592), as of `today`.
    static func data(for roadbook: LioRoadbook, language: LioLanguage,
                     bookingRules: Bool = LioAttractionBookingFeature.enabledInBuild, today: Date = .now) -> Data {
        let output = NSMutableData()
        var box = CGRect(origin: .zero, size: pageSize)
        let info = [kCGPDFContextTitle as String: roadbook.itinerary.title, kCGPDFContextCreator as String: "Go2China"]
        guard let consumer = CGDataConsumer(data: output as CFMutableData),
              let context = CGContext(consumer: consumer, mediaBox: &box, info as CFDictionary) else { return Data() }
        var writer = Writer(
            context: context,
            footer: roadbook.coverTitle(language) + " · " + LioRoadbook.officialNotice(language),
            language: language
        )
        writer.chapter(cover(roadbook, language), accent: true)
        for day in roadbook.itinerary.days {
            writer.chapter(dayPages(roadbook, day, language, bookingDate: bookingRules ? today : nil))
        }
        writer.chapter(backMatter(roadbook, language))
        context.closePDF()
        return output as Data
    }

    static func fileName(for roadbook: LioRoadbook, language: LioLanguage) -> String {
        let source = roadbook.city?.name(language) ?? roadbook.itinerary.title
        var name = ""
        for character in source {
            if character.isLetter || character.isNumber { name.append(character) }
            else if !name.isEmpty, name.last != "-" { name.append("-") }
        }
        while name.last == "-" { name.removeLast() }
        if name.isEmpty {
            name = LioTripLocaleCopy.pick(
                language,
                en: "Trip",
                zh: "行程",
                fr: "Voyage",
                ja: "旅行",
                ru: "Поездка",
                es: "Viaje",
                ko: "여행",
                de: "Reise"
            )
        }
        let suffix = LioTripLocaleCopy.pick(
            language,
            en: "-roadbook.pdf",
            zh: "-路书.pdf",
            fr: "-carnet.pdf",
            ja: "-ロードブック.pdf",
            ru: "-маршрут.pdf",
            es: "-guia.pdf",
            ko: "-로드북.pdf",
            de: "-reisehandbuch.pdf"
        )
        return name + suffix
    }

    /// The one folder exports go to: the app's temporary folder, never the account's roadbook folder
    /// (whose cleanup accepts only roadbook copies). Removed when sharing ends.
    static var exportDirectory: URL {
        FileManager.default.temporaryDirectory.appendingPathComponent("LioRoadbookExport", isDirectory: true)
    }

    /// Removes every exported PDF; a missing folder is fine.
    static func removeExports() {
        try? FileManager.default.removeItem(at: exportDirectory)
    }

    /// Writes into a folder inside the app (normally its temporary folder) for the share sheet.
    /// Earlier exports in the folder are removed first so only the file being shared stays on the phone.
    static func write(_ roadbook: LioRoadbook, language: LioLanguage, to directory: URL) throws -> URL {
        let files = FileManager.default
        if files.fileExists(atPath: directory.path) { try files.removeItem(at: directory) }
        try files.createDirectory(at: directory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        var folder = directory
        var dirValues = URLResourceValues()
        dirValues.isExcludedFromBackup = true
        try folder.setResourceValues(dirValues)
        var url = directory.appendingPathComponent(fileName(for: roadbook, language: language))
        #if os(iOS)
        try data(for: roadbook, language: language).write(to: url, options: [.atomic, .completeFileProtection])
        #else
        try data(for: roadbook, language: language).write(to: url, options: [.atomic])
        #endif
        var fileValues = URLResourceValues()
        fileValues.isExcludedFromBackup = true
        try url.setResourceValues(fileValues)
        return url
    }

    // MARK: content

    private static func placeName(_ place: LioRichItinerary.Place, _ language: LioLanguage) -> String {
        language != .chinese && place.nameEN != place.nameZH ? "\(place.nameEN)  \(place.nameZH)" : place.nameZH
    }

    private static func cover(_ roadbook: LioRoadbook, _ language: LioLanguage) -> NSAttributedString {
        let text = Text(language: language)
        text.add(LioTripLocaleCopy.pick(
            language,
            en: "Travel roadbook",
            zh: "自由行路书",
            fr: "Carnet de voyage",
            ja: "旅のロードブック",
            ru: "Путевой маршрут",
            es: "Guía de viaje",
            ko: "여행 로드북",
            de: "Reisehandbuch"
        ), .accent)
        text.add(roadbook.coverTitle(language), .cover)
        if roadbook.city != nil { text.add(roadbook.itinerary.title, .subheading) }
        text.add(roadbook.coverLine(language), .secondary)
        text.add(" ", .body)
        for day in roadbook.itinerary.days {
            text.add(roadbook.dayTitle(day, language) + " · " + [day.theme, day.area].filter { !$0.isEmpty }.joined(separator: " · "), .body)
        }
        text.add(" ", .body)
        text.add(LioRoadbook.officialNotice(language), .caption)
        text.add(LioTripLocaleCopy.pick(
            language,
            en: "Made on this phone by Go2China. Works offline.",
            zh: "由 Go2China 在本机生成，可离线查看。",
            fr: "Créé sur ce téléphone par Go2China. Fonctionne hors ligne.",
            ja: "Go2China によりこの端末で作成されました。オフラインで閲覧できます。",
            ru: "Создано на этом телефоне в Go2China. Работает без сети.",
            es: "Generado en este teléfono por Go2China. Funciona sin conexión.",
            ko: "Go2China에서 이 기기에 생성했으며 오프라인으로 볼 수 있습니다.",
            de: "Auf diesem iPhone mit Go2China erstellt. Funktioniert offline."
        ), .caption)
        return text.value
    }

    private static func dayPages(_ roadbook: LioRoadbook, _ day: LioRichItinerary.Day, _ language: LioLanguage,
                                 bookingDate: Date?) -> NSAttributedString {
        let text = Text(language: language)
        text.add(roadbook.dayTitle(day, language), .title)
        let summary = [day.theme, day.area].filter { !$0.isEmpty }.joined(separator: " · ")
        if !summary.isEmpty { text.add(summary, .secondary) }
        let segments = LioRoadbook.segments(day)
        if segments.isEmpty {
            text.add(LioTripLocaleCopy.pick(
                language,
                en: "No activities planned for this day yet.",
                zh: "这一天还没有安排。",
                fr: "Aucune activité prévue pour cette journée.",
                ja: "この日の予定はまだありません。",
                ru: "На этот день пока ничего не запланировано.",
                es: "Todavía no hay actividades previstas para este día.",
                ko: "아직 이 날짜의 일정이 없습니다.",
                de: "Für diesen Tag sind noch keine Aktivitäten geplant."
            ), .body)
        }
        for segment in segments {
            text.add(segment.period.title(language), .heading)
            for entry in segment.entries {
                let stop = entry.stop
                text.add("\(entry.number). " + placeName(stop.place, language), .subheading)
                let meta = [stop.kind.title(language), stop.time, stop.note].compactMap { $0 }.filter { !$0.isEmpty }
                text.add(meta.joined(separator: " · "), .secondary)
                if !stop.text.isEmpty { text.add(stop.text, .body) }
                if let address = LioRoadbook.driverAddress(stop.place) {
                    // Driver address itself stays pure Chinese for local drivers.
                    let label = LioTripLocaleCopy.pick(
                        language,
                        en: "Address: ",
                        zh: "地址：",
                        fr: "Adresse : ",
                        ja: "住所：",
                        ru: "Адрес: ",
                        es: "Dirección: ",
                        ko: "주소: ",
                        de: "Adresse: "
                    )
                    text.add(label + address, .body)
                } else {
                    text.add(LioTripLocaleCopy.pick(
                        language,
                        en: "Suggested place — check the address before you go.",
                        zh: "地点建议，出发前请再确认地址。",
                        fr: "Lieu suggéré — vérifiez l’adresse avant de partir.",
                        ja: "候補スポットです。出発前に住所をご確認ください。",
                        ru: "Рекомендуемое место — уточните адрес перед выездом.",
                        es: "Lugar sugerido — comprueba la dirección antes de salir.",
                        ko: "추천 장소입니다. 출발 전 주소를 다시 확인하세요.",
                        de: "Vorgeschlagener Ort – prüfe die Adresse vor der Abfahrt."
                    ), .caption)
                }
                if let tip = stop.tip, !tip.isEmpty {
                    let prefix = LioTripLocaleCopy.pick(
                        language,
                        en: "Reminder: ",
                        zh: "提醒：",
                        fr: "Rappel : ",
                        ja: "メモ：",
                        ru: "Напоминание: ",
                        es: "Recordatorio: ",
                        ko: "참고: ",
                        de: "Hinweis: "
                    )
                    let official = LioTripLocaleCopy.pick(
                        language,
                        en: " (check official sources)",
                        zh: "（以官方为准）",
                        fr: " (vérifier les sources officielles)",
                        ja: "（公式情報をご確認ください）",
                        ru: " (проверьте официальные источники)",
                        es: " (consulta fuentes oficiales)",
                        ko: " (공식 정보 기준)",
                        de: " (offizielle Quellen prüfen)"
                    )
                    text.add(prefix + tip + official, .accentBody)
                }
                if let bookingDate, let line = LioAttractionBookingRule.roadbookLine(for: stop.place, language: language,
                                                                                    on: bookingDate) {
                    text.add(line, .accentBody)
                }
                if let detail = roadbook.details[stop.id] {
                    let colon = LioTripLocaleCopy.pick(language, en: ": ", zh: "：", fr: " : ", ja: "：", ru: ": ", es: ": ", ko: ": ", de: ": ")
                    for field in LioRoadbookDetail.Field.allCases {
                        text.add(field.title(language) + colon + detail.field(field, language), .body)
                    }
                    if !detail.metro.isEmpty {
                        let metroLabel = LioTripLocaleCopy.pick(
                            language,
                            en: "Metro nearby: ",
                            zh: "附近地铁：",
                            fr: "Métro à proximité : ",
                            ja: "最寄り地下鉄：",
                            ru: "Метро рядом: ",
                            es: "Metro cercano: ",
                            ko: "인근 지하철: ",
                            de: "U-Bahn in der Nähe: "
                        )
                        let sep = LioTripLocaleCopy.pick(language, en: "; ", zh: "；", fr: " ; ", ja: "、", ru: "; ", es: "; ", ko: "; ", de: "; ")
                        text.add(metroLabel + detail.metro.map { $0.text(language) }.joined(separator: sep), .secondary)
                    }
                    for restaurant in detail.restaurants {
                        text.add(restaurant.nameZH + "  " + restaurant.addressZH, .secondary)
                    }
                }
                if let leg = entry.legAfter { text.add("↓ " + leg.description(language), .secondary) }
            }
        }
        return text.value
    }

    private static func backMatter(_ roadbook: LioRoadbook, _ language: LioLanguage) -> NSAttributedString {
        let text = Text(language: language)
        let itinerary = roadbook.itinerary
        if !itinerary.lodgingArea.isEmpty || !itinerary.hotels.isEmpty {
            text.add(LioTripLocaleCopy.pick(
                language,
                en: "Where to stay",
                zh: "住宿区域",
                fr: "Où séjourner",
                ja: "宿泊エリア",
                ru: "Где остановиться",
                es: "Dónde alojarse",
                ko: "숙박 지역",
                de: "Übernachten"
            ), .title)
            if !itinerary.lodgingArea.isEmpty { text.add(itinerary.lodgingArea, .body) }
            for hotel in itinerary.hotels {
                text.add(placeName(hotel.place, language), .subheading)
                if let note = LioRoadbook.visibleNote(hotel.note) { text.add(note, .secondary) }
            }
        }
        for section in LioRoadbookEssentials.sections(language) {
            text.add(section.title, .title)
            for item in section.items {
                let phone = item.phone.map { "  " + $0 } ?? ""
                text.add(item.title + phone, .subheading)
                if language != .chinese, let chinese = item.chinese, chinese != item.title { text.add(chinese, .body) }
                if let detail = item.detail { text.add(detail, .secondary) }
            }
        }
        return text.value
    }

    // MARK: drawing

    private enum Style {
        case cover, title, heading, subheading, body, secondary, caption, accent, accentBody

        var size: CGFloat {
            switch self {
            case .cover: 40
            case .title: 22
            case .heading: 15
            case .subheading: 13
            case .body, .accentBody: 11
            case .secondary: 10
            case .caption, .accent: 9
            }
        }
        var bold: Bool { [.cover, .title, .heading, .subheading, .accent].contains(self) }
        var colour: String {
            switch self {
            case .accent, .heading, .accentBody: "vermilion"
            case .secondary, .caption: "inkSecondary"
            default: "ink"
            }
        }
        var spacingBefore: CGFloat {
            switch self {
            case .title: 6
            case .heading: 12
            case .subheading: 8
            default: 0
            }
        }
        var spacingAfter: CGFloat { self == .cover || self == .title ? 10 : 3 }
    }

    /// Font family selection tailored to the roadbook language while keeping Simplified Chinese fallback
    /// so pure Chinese driver addresses never render missing glyphs in any script (Latin / Cyrillic / CJK).
    static func fontCascadeNames(for language: LioLanguage, bold: Bool) -> [String] {
        let chinese = bold ? "PingFangSC-Semibold" : "PingFangSC-Regular"
        let latin = bold ? "HelveticaNeue-Bold" : "HelveticaNeue"
        switch language {
        case .chinese:
            return [chinese]
        case .japanese:
            return [bold ? "HiraginoSans-W6" : "HiraginoSans-W3", chinese]
        case .korean:
            return [bold ? "AppleSDGothicNeo-SemiBold" : "AppleSDGothicNeo-Regular", chinese]
        case .russian, .english, .french, .spanish, .german:
            return [latin, chinese]
        }
    }

    static func font(for language: LioLanguage, size: CGFloat, bold: Bool) -> CTFont {
        let chineseFallback = bold ? "PingFangSC-Semibold" : "PingFangSC-Regular"
        switch language {
        case .japanese:
            let base = CTFontCreateWithName((bold ? "HiraginoSans-W6" : "HiraginoSans-W3") as CFString, size, nil)
            let fallback = CTFontDescriptorCreateWithNameAndSize(chineseFallback as CFString, size)
            let descriptor = CTFontDescriptorCreateCopyWithAttributes(
                CTFontCopyFontDescriptor(base),
                [kCTFontCascadeListAttribute: [fallback]] as CFDictionary
            )
            return CTFontCreateWithFontDescriptor(descriptor, size, nil)
        case .korean:
            let base = CTFontCreateWithName((bold ? "AppleSDGothicNeo-SemiBold" : "AppleSDGothicNeo-Regular") as CFString, size, nil)
            let fallback = CTFontDescriptorCreateWithNameAndSize(chineseFallback as CFString, size)
            let descriptor = CTFontDescriptorCreateCopyWithAttributes(
                CTFontCopyFontDescriptor(base),
                [kCTFontCascadeListAttribute: [fallback]] as CFDictionary
            )
            return CTFontCreateWithFontDescriptor(descriptor, size, nil)
        case .chinese, .russian, .english, .french, .spanish, .german:
            if let uiFont = CTFontCreateUIFontForLanguage(bold ? .emphasizedSystem : .system, size, language.bcp47 as CFString) {
                return uiFont
            }
            let base = CTFontCreateWithName((language == .chinese ? chineseFallback : (bold ? "HelveticaNeue-Bold" : "HelveticaNeue")) as CFString, size, nil)
            guard language != .chinese else { return base }
            let fallback = CTFontDescriptorCreateWithNameAndSize(chineseFallback as CFString, size)
            let descriptor = CTFontDescriptorCreateCopyWithAttributes(
                CTFontCopyFontDescriptor(base),
                [kCTFontCascadeListAttribute: [fallback]] as CFDictionary
            )
            return CTFontCreateWithFontDescriptor(descriptor, size, nil)
        }
    }

    private struct Text {
        let language: LioLanguage
        let value = NSMutableAttributedString()

        func add(_ string: String, _ style: Style) {
            let font = LioRoadbookPDF.font(for: language, size: style.size, bold: style.bold)
            var attributes: [NSAttributedString.Key: Any] = [
                NSAttributedString.Key(kCTFontAttributeName as String): font,
                NSAttributedString.Key(kCTForegroundColorAttributeName as String): LioRoadbookPDF.colour(style.colour),
            ]
            attributes[NSAttributedString.Key(kCTParagraphStyleAttributeName as String)] =
                LioRoadbookPDF.paragraph(before: style.spacingBefore, after: style.spacingAfter)
            value.append(NSAttributedString(string: string + "\n", attributes: attributes))
        }
    }

    private static func colour(_ name: String) -> CGColor {
        let hex = LioTheme.swatches.first { $0.name == name }?.light ?? 0x1F1A15
        return CGColor(srgbRed: CGFloat((hex >> 16) & 0xFF) / 255, green: CGFloat((hex >> 8) & 0xFF) / 255,
                       blue: CGFloat(hex & 0xFF) / 255, alpha: 1)
    }

    private static func paragraph(before: CGFloat, after: CGFloat) -> CTParagraphStyle {
        var before = before, after = after, lineSpacing: CGFloat = 2
        return withUnsafeBytes(of: &before) { beforeBytes in
            withUnsafeBytes(of: &after) { afterBytes in
                withUnsafeBytes(of: &lineSpacing) { lineBytes in
                    let size = MemoryLayout<CGFloat>.size
                    let settings = [
                        CTParagraphStyleSetting(spec: .paragraphSpacingBefore, valueSize: size, value: beforeBytes.baseAddress!),
                        CTParagraphStyleSetting(spec: .paragraphSpacing, valueSize: size, value: afterBytes.baseAddress!),
                        CTParagraphStyleSetting(spec: .lineSpacingAdjustment, valueSize: size, value: lineBytes.baseAddress!),
                    ]
                    return CTParagraphStyleCreate(settings, settings.count)
                }
            }
        }
    }

    private struct Writer {
        let context: CGContext
        let footer: String
        let language: LioLanguage
        var page = 0

        init(context: CGContext, footer: String, language: LioLanguage) {
            self.context = context
            self.footer = footer
            self.language = language
        }

        /// Starts on a new page and keeps adding pages until every character has been drawn.
        mutating func chapter(_ text: NSAttributedString, accent: Bool = false) {
            let framesetter = CTFramesetterCreateWithAttributedString(text)
            let body = CGRect(x: LioRoadbookPDF.margin, y: LioRoadbookPDF.margin + LioRoadbookPDF.footerHeight,
                              width: LioRoadbookPDF.pageSize.width - 2 * LioRoadbookPDF.margin,
                              height: LioRoadbookPDF.pageSize.height - 2 * LioRoadbookPDF.margin - LioRoadbookPDF.footerHeight)
            var location = 0
            repeat {
                let frame = CTFramesetterCreateFrame(framesetter, CFRange(location: location, length: 0),
                                                     CGPath(rect: body, transform: nil), nil)
                let drawn = CTFrameGetVisibleStringRange(frame).length
                // Nothing fits (a line taller than the page): stop rather than add blank pages.
                guard drawn > 0 else { break }
                begin(accent: accent && location == 0)
                CTFrameDraw(frame, context)
                context.endPDFPage()
                location += drawn
            } while location < text.length
        }

        private mutating func begin(accent: Bool) {
            page += 1
            context.beginPDFPage(nil)
            context.textMatrix = .identity
            context.setFillColor(LioRoadbookPDF.colour("vermilion"))
            let size = LioRoadbookPDF.pageSize
            context.fill(CGRect(x: 0, y: size.height - (accent ? 12 : 4), width: size.width, height: accent ? 12 : 4))
            context.setFillColor(LioRoadbookPDF.colour("hairline"))
            context.fill(CGRect(x: LioRoadbookPDF.margin, y: LioRoadbookPDF.margin + 18,
                                width: size.width - 2 * LioRoadbookPDF.margin, height: 0.5))
            let footer = Text(language: language)
            footer.add("\(self.footer)   \(page)", .caption)
            let line = CTLineCreateWithAttributedString(footer.value)
            context.textPosition = CGPoint(x: LioRoadbookPDF.margin, y: LioRoadbookPDF.margin)
            CTLineDraw(line, context)
        }
    }
}
