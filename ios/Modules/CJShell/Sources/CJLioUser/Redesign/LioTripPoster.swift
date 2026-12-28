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
        /// #2341: the walking lion that signs the poster in place of the round portrait.
        static let signatureLion: CGFloat = 240
        /// The walking sticker is square with the lion in its middle 53% (alpha bounds x 224…768 of 1024): this much
        /// clear canvas each side, at 240pt, is pulled back so the lion lines up with the poster's text.
        static let signatureLionMargin: CGFloat = 52
        /// #2341: the soft shadow that keeps the day list legible over the tall cover.
        static let dayListShadow: CGFloat = 10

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

struct LioShareSignature: View {
    let language: LioLanguage
    var caption: LioTripText = LioShareCopy.plannedWithLio
    /// Off where a full-body lion already stands on the same image: one lion per picture.
    var showsPortrait = true
    /// #2341: a full-body lion sticker drawn where the round portrait would be; nil keeps the portrait.
    var lion: String? = nil

    var body: some View {
        HStack(spacing: LioTheme.Share.gap) {
            if let lion, let image = LioRedesignAssets.image(id: lion) {
                image.resizable().scaledToFit()
                    .frame(width: LioTheme.Share.signatureLion, height: LioTheme.Share.signatureLion)
                    .padding(.horizontal, -LioTheme.Share.signatureLionMargin)
                    .accessibilityHidden(true)
            } else if showsPortrait {
                LioPortrait(size: LioTheme.Share.portrait)
            }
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
            case .illustrated: LioShareCopy.illustrated.text(language)
            case .map: LioShareCopy.map.text(language)
            case .type: LioShareCopy.type.text(language)
            }
        }
    }

    let data: LioTripPosterData
    let template: Template
    let language: LioLanguage
    let qr: CGImage
    /// #2341: the walking lion signs the poster and the illustrated template takes the tall cover.
    var shareLion = LioShareLion.enabled

    private var cover: Image? {
        guard template == .illustrated,
              let id = LioPosterLion.coverID(city: data.cityID, prefersTall: shareLion) else { return nil }
        return LioRedesignAssets.image(id: id)
    }

    private var city: String { data.city?.nameZH ?? LioShareCopy.china.zh }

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
                // The tall cover is busiest mid-height, where neither half of the scrim reaches the day list.
                .shadow(color: .black.opacity(shareLion && cover != nil ? 0.6 : 0),
                        radius: shareLion && cover != nil ? LioTheme.Share.dayListShadow : 0)
                Spacer(minLength: 0)
                HStack(alignment: shareLion ? .bottom : .center) {
                    LioShareSignature(language: language, lion: shareLion ? LioPosterLion.signatureID : nil)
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
            let name = data.city?.nameEN ?? LioShareCopy.china.en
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
                    Text(LioShareCopy.calendarDay(day.id).text(language))
                        .font(LioTheme.Share.Role.caption.font)
                        .tracking(LioTheme.Share.labelTracking)
                    if !day.names.isEmpty {
                        Text(verbatim: day.names)
                            .font(LioTheme.Share.Role.stop.font)
                            .lineLimit(1)
                            .minimumScaleFactor(0.75)
                    }
                }
            }
            if data.days.count > limit {
                let count = data.days.count - limit
                Text(LioShareCopy.moreDays(count).text(language))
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
            var labelCentres: [CGPoint] = []
            let diameter = LioTheme.Share.routeMarker
            for (index, point) in locations.enumerated() {
                let center = labelCenter(near: point, used: labelCentres, in: size)
                labelCentres.append(center)
                if center != point {
                    var leader = Path()
                    leader.addLines([point, center])
                    context.stroke(leader, with: .color(LioTheme.porcelain), lineWidth: LioTheme.outlineWidth)
                }
                let marker = CGRect(x: center.x - diameter / 2, y: center.y - diameter / 2, width: diameter, height: diameter)
                context.fill(Path(ellipseIn: marker), with: .color(LioTheme.seal))
                context.draw(Text(verbatim: String(index + 1)).font(LioTheme.Share.Role.caption.font)
                    .foregroundStyle(LioTheme.onVermilion), at: center)
            }
        }
    }

    private func labelCenter(near point: CGPoint, used: [CGPoint], in size: CGSize) -> CGPoint {
        let radius = LioTheme.Share.routeMarker / 2
        let gap = LioTheme.Share.routeMarker + LioTheme.Spacing.xs
        let bounds = CGRect(origin: .zero, size: size).insetBy(dx: radius, dy: radius)
        let directions: [(CGFloat, CGFloat)] = [(0, -1), (1, 0), (0, 1), (-1, 0), (1, -1), (1, 1), (-1, 1), (-1, -1)]
        let neighbours = [point] + (1...3).flatMap { ring in
            directions.map { x, y in
                CGPoint(x: point.x + x * gap * CGFloat(ring), y: point.y + y * gap * CGFloat(ring))
            }
        }
        return neighbours.first { candidate in
            bounds.contains(candidate) && used.allSatisfy { hypot($0.x - candidate.x, $0.y - candidate.y) >= gap }
        } ?? point
    }
}

struct LioTripPosterComposer: View {
    let data: LioTripPosterData
    let language: LioLanguage
    var attribution: LioShareAttribution? = nil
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
                        .accessibilityLabel(LioShareCopy.preview.text(language))
                }
                if failed {
                    Text(LioShareCopy.failed.text(language))
                }
                Button(LioShareCopy.share.text(language)) { shared = preview }
                    .buttonStyle(LioPrimaryButtonStyle())
                    .disabled(preview == nil)
                    .accessibilityIdentifier("lio.poster.share")
            }
            .padding(LioTheme.Spacing.gutter)
        }
        .background(LioTheme.paper)
        .navigationTitle(LioShareCopy.poster.text(language))
        .navigationBarTitleDisplayMode(.inline)
        .sheet(item: $shared) { LioShareSheet($0).ignoresSafeArea() }
        .task(id: renderKey) {
            guard let qr = LioShareRenderer.attributionQRCode(for: attribution),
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
