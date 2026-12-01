#if os(iOS)
import SwiftUI

extension LioTheme {
    /// Export layouts use fixed pixel sizes. The interactive controls still use Dynamic Type.
    enum Share {
        static let poster = CGSize(width: 1080, height: 1920)
        static let card = CGSize(width: 1080, height: 1350)
        static let arrival = CGSize(width: 1200, height: 630)
        static let inset: CGFloat = 72
        static let gap: CGFloat = 32
        static let portrait: CGFloat = 96
        static let qr: CGFloat = 150
        static let routeHeight: CGFloat = 450
        static let citySeal: CGFloat = 120
        static let routeStroke: CGFloat = 5
        static let routeMarker: CGFloat = 44
        static let qrQuietZone: CGFloat = 12
        static let cityTracking: CGFloat = 8
        static let labelTracking: CGFloat = 2
        static let quoteLeading: CGFloat = 22

        static func cityFont(_ city: String, enlarged: Bool) -> Font {
            .custom(LioRedesignFont.fontName(for: city), fixedSize: enlarged ? 320 : 200)
        }

        enum Role {
            case caption, metadata, stop, quote

            var font: Font {
                switch self {
                case .caption: .system(size: 28, weight: .semibold)
                case .metadata: .system(size: 36, weight: .semibold)
                case .stop: .system(size: 40, weight: .medium)
                case .quote: .system(size: 44)
                }
            }
        }
    }
}

struct LioTripPosterData {
    struct Day: Identifiable {
        let id: Int
        let names: String
    }

    let city: LioRoadbook.City?
    let cityID: String?
    let dateRange: String?
    let days: [Day]
    let route: [LioItinerary.Point]

    init(book: LioRoadbook, language: LioLanguage) {
        city = book.city
        let name = book.city?.nameZH
        cityID = LioMetroCity.allCases.first { $0.nameZH == name }?.id
        dateRange = book.dateRange(language)
        days = book.itinerary.days.map { day in
            // Exclude lodging, free-form notes, trip titles, addresses and travel reservation information.
            let stops = day.stops.filter { $0.kind != .hotel && $0.kind != .transport }
            return Day(id: day.number, names: stops.map { $0.place.displayName(language) }.joined(separator: " · "))
        }
        route = book.itinerary.days.flatMap(\.stops).filter { $0.kind != .hotel && $0.kind != .transport }
            .compactMap(\.place.mapPoint)
    }
}

struct LioShareSignature: View {
    let language: LioLanguage
    var caption: LioTripText = .init(en: "Planned with Lio", zh: "和 Lio 一起规划")

    var body: some View {
        HStack(spacing: LioTheme.Share.gap) {
            LioPortrait(size: LioTheme.Share.portrait)
            VStack(alignment: .leading) {
                Text(caption.text(language)).font(LioTheme.Share.Role.metadata.font)
                Text(verbatim: "go2china.space").font(LioTheme.Share.Role.caption.font)
            }
        }
    }
}

struct LioTripPoster: View {
    enum Template: String, CaseIterable, Identifiable {
        case illustrated, map, type
        var id: Self { self }

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .illustrated: language.text("Illustrated", "插画款")
            case .map: language.text("Map", "地图款")
            case .type: language.text("Typography", "纯字款")
            }
        }
    }

    let data: LioTripPosterData
    let template: Template
    let language: LioLanguage
    let qr: CGImage

    private var cover: Image? {
        guard template == .illustrated, let cityID = data.cityID,
              let entry = LioRedesignAssets.assets(city: cityID, kind: .cover).first else { return nil }
        return LioRedesignAssets.image(id: entry.id)
    }

    private var city: String { data.city?.nameZH ?? "中国" }

    private var cityGlyph: String {
        switch data.cityID {
        case "beijing": "京"
        case "shanghai": "沪"
        case "guangzhou": "穗"
        default: String(city.prefix(1))
        }
    }

    var body: some View {
        let cover = cover
        ZStack {
            LioTheme.paper
            if template == .illustrated {
                if let cover {
                    cover.resizable().scaledToFill()
                        .frame(width: LioTheme.Share.poster.width, height: LioTheme.Share.poster.height)
                        .clipped()
                    VStack(spacing: 0) {
                        LioTheme.photoScrim.rotationEffect(.degrees(180))
                        LioTheme.photoScrim
                    }
                } else {
                    LioTheme.surfaceSunken
                }
            }
            VStack(alignment: .leading, spacing: LioTheme.Share.gap) {
                header
                if template == .map {
                    routeMap.frame(height: LioTheme.Share.routeHeight)
                } else {
                    Spacer(minLength: 0)
                }
                ViewThatFits(in: .vertical) {
                    dayList(limit: data.days.count)
                    dayList(limit: 8)
                    dayList(limit: 5)
                }
                Spacer(minLength: 0)
                HStack {
                    LioShareSignature(language: language)
                    Spacer()
                    Image(decorative: qr, scale: 1)
                        .interpolation(.none)
                        .resizable()
                        .padding(LioTheme.Share.qrQuietZone)
                        .frame(width: LioTheme.Share.qr, height: LioTheme.Share.qr)
                        .background(.white)
                }
            }
            .padding(LioTheme.Share.inset)
            .foregroundStyle(cover == nil ? LioTheme.ink : LioTheme.onPhoto)
        }
        .frame(width: LioTheme.Share.poster.width, height: LioTheme.Share.poster.height)
        .clipped()
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: LioTheme.Share.gap) {
            HStack(alignment: .top) {
                Text(verbatim: city)
                    .font(LioTheme.Share.cityFont(city, enlarged: template == .type))
                    .minimumScaleFactor(0.4)
                    .lineLimit(1)
                Spacer(minLength: LioTheme.Share.gap)
                LioSeal(cityGlyph, style: .solid, size: .large, accessibilityLabel: city)
                    .scaleEffect(LioTheme.Share.citySeal / LioSeal.Size.large.sealWidth)
                    .frame(width: LioTheme.Share.citySeal, height: LioTheme.Share.citySeal)
            }
            let name = data.city?.nameEN ?? "China"
            let count = data.days.count
            Text(verbatim: "\(name.uppercased()) · \(count) \(count == 1 ? "DAY" : "DAYS")")
                .font(LioTheme.Share.Role.metadata.font)
                .tracking(LioTheme.Share.cityTracking)
            if let dateRange = data.dateRange {
                Text(verbatim: dateRange).font(LioTheme.Share.Role.caption.font)
            }
        }
    }

    private func dayList(limit: Int) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Share.gap) {
            ForEach(data.days.prefix(limit)) { day in
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(language.text("DAY \(day.id)", "第 \(day.id) 天"))
                        .font(LioTheme.Share.Role.caption.font)
                        .tracking(LioTheme.Share.labelTracking)
                    if !day.names.isEmpty {
                        Text(verbatim: day.names)
                            .font(LioTheme.Share.Role.stop.font)
                            .lineLimit(1)
                    }
                }
            }
            if data.days.count > limit {
                let count = data.days.count - limit
                Text(language.text("+\(count) more days", "另有 \(count) 天"))
                    .font(LioTheme.Share.Role.caption.font)
            }
        }
    }

    private var routeMap: some View {
        Canvas { context, size in
            let points = data.route
            let latitudes = points.map(\.latitude), longitudes = points.map(\.longitude)
            guard let south = latitudes.min(), let north = latitudes.max(),
                  let west = longitudes.min(), let east = longitudes.max() else { return }
            let inset = LioTheme.Share.gap
            let spanX = east - west, spanY = north - south
            let locations = points.map { point in
                CGPoint(x: spanX == 0 ? size.width / 2 : inset + (point.longitude - west) / spanX * (size.width - 2 * inset),
                        y: spanY == 0 ? size.height / 2 : inset + (north - point.latitude) / spanY * (size.height - 2 * inset))
            }
            var line = Path()
            line.addLines(locations)
            context.stroke(line, with: .color(LioTheme.porcelain), style: StrokeStyle(lineWidth: LioTheme.Share.routeStroke, lineCap: .round))
            for (index, point) in locations.enumerated() {
                let diameter = LioTheme.Share.routeMarker
                let marker = CGRect(x: point.x - diameter / 2, y: point.y - diameter / 2, width: diameter, height: diameter)
                context.fill(Path(ellipseIn: marker), with: .color(LioTheme.seal))
                context.draw(Text(verbatim: String(index + 1)).font(LioTheme.Share.Role.caption.font)
                    .foregroundStyle(LioTheme.onVermilion), at: point)
            }
        }
    }
}

struct LioTripPosterComposer: View {
    let data: LioTripPosterData
    let language: LioLanguage
    @Environment(\.colorScheme) private var colorScheme
    @State private var template: LioTripPoster.Template = .illustrated
    @State private var preview: LioSharedImage?
    @State private var shared: LioSharedImage?
    @State private var failed = false

    var body: some View {
        ScrollView {
            VStack(spacing: LioTheme.Spacing.md) {
                ForEach(LioTripPoster.Template.allCases) { choice in
                    Button {
                        template = choice
                        preview = nil
                    } label: {
                        HStack {
                            Text(choice.title(language))
                            Spacer()
                            if template == choice { Image(systemName: "checkmark").accessibilityHidden(true) }
                        }
                        .frame(minHeight: 44)
                    }
                    .disabled(choice == template || (choice == .map && data.route.isEmpty))
                    .accessibilityAddTraits(choice == template ? .isSelected : [])
                    .accessibilityIdentifier("lio.poster.template.\(choice.rawValue)")
                }
                if let preview {
                    Image(uiImage: preview.image).resizable().scaledToFit()
                        .clipShape(.rect(cornerRadius: LioTheme.Radius.hero))
                        .accessibilityLabel(language.text("Trip poster preview", "行程海报预览"))
                }
                if failed {
                    Text(language.text("Couldn’t make the poster.", "暂时无法生成海报。"))
                }
                Button(language.text("Share", "分享")) { shared = preview }
                    .buttonStyle(LioPrimaryButtonStyle())
                    .disabled(preview == nil)
                    .accessibilityIdentifier("lio.poster.share")
            }
            .padding(LioTheme.Spacing.gutter)
        }
        .background(LioTheme.paper)
        .navigationTitle(language.text("Make a poster", "生成海报"))
        .navigationBarTitleDisplayMode(.inline)
        .sheet(item: $shared) { LioShareSheet($0).ignoresSafeArea() }
        .task(id: renderKey) {
            guard let qr = LioShareRenderer.siteQRCode(),
                  let image = LioShareRenderer.render(LioTripPoster(data: data, template: template, language: language, qr: qr),
                                                    pixels: LioTheme.Share.poster, colorScheme: colorScheme) else {
                failed = true
                preview = nil
                return
            }
            failed = false
            preview = LioSharedImage(image)
        }
    }

    private var renderKey: String { template.rawValue + (colorScheme == .dark ? "-dark" : "-light") }
}
#endif
