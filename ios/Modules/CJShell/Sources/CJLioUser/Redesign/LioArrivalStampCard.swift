import Foundation

/// #2339: what the arrival card prints. Only the passport's own record on this phone: the place, its city, which stamp it
/// was in that city and the day it was marked. No coordinates, no name, nothing uploaded.
struct LioArrivalStampCardData: Identifiable, Equatable {
    let city: String
    let placeKey: String
    let placeZH: String
    let placeEN: String
    let cityZH: String?
    let cityEN: String?
    /// 1 for the first place marked in this city, counted by first arrival.
    let number: Int
    /// The stops the passport lists for this city; nil when the city has no list or this place falls outside it.
    let total: Int?
    let arrivedAt: Date

    var id: String { city + "/" + placeKey }

    /// Nil unless the store already holds this stamp.
    init?(stamp: LioTripCanvasStamp, nameZH: String, nameEN: String, stamps: [LioPassportStamps.Stamp]) {
        let inCity = stamps.filter { $0.city == stamp.city }.sorted {
            $0.arrivedAt != $1.arrivedAt ? $0.arrivedAt < $1.arrivedAt : $0.placeKey < $1.placeKey
        }
        guard let index = inCity.firstIndex(where: { $0.placeKey == stamp.placeKey }) else { return nil }
        let catalog = LioPassportPlaces.cities.first { $0.id == stamp.city }
        let listed = catalog?.stops.first { $0.id == stamp.placeKey }
        let zh = (listed?.nameZH ?? nameZH).trimmingCharacters(in: .whitespacesAndNewlines)
        let en = (listed?.nameEN ?? nameEN).trimmingCharacters(in: .whitespacesAndNewlines)
        guard !zh.isEmpty || !en.isEmpty else { return nil }
        city = stamp.city
        placeKey = stamp.placeKey
        placeZH = zh
        placeEN = en
        cityZH = catalog?.name.nameZH
        cityEN = catalog?.name.nameEN
        number = index + 1
        if let catalog, listed != nil, index < catalog.stops.count {
            total = catalog.stops.count
        } else {
            total = nil
        }
        arrivedAt = inCity[index].arrivedAt
    }

    /// The big name: the Chinese one when there is one, as it reads on the sign at the gate.
    var headline: String { placeZH.isEmpty ? placeEN : placeZH }

    /// "THE PALACE MUSEUM · BEIJING"; the English name is left out when it is already the headline.
    var subtitle: String? {
        let parts = [placeZH.isEmpty ? nil : placeEN, cityEN].compactMap { $0 }.filter { !$0.isEmpty }
        return parts.isEmpty ? nil : parts.joined(separator: " · ").uppercased()
    }

    func stampLine(_ language: LioLanguage) -> String {
        let english = total.map { "STAMP \(number) / \($0)" } ?? "STAMP \(number)"
        return language == .chinese ? "第 \(number) 枚章 · \(english)" : english
    }

    /// "2026 · 12 · 03" in the phone's calendar and time zone, the same in both languages.
    func dateLine(calendar: Calendar = .current) -> String {
        let parts = calendar.dateComponents([.year, .month, .day], from: arrivedAt)
        return String(format: "%04d · %02d · %02d", parts.year ?? 0, parts.month ?? 0, parts.day ?? 0)
    }
}

enum LioArrivalCardCopy {
    static let collected = LioTripText(en: "Collected with Lio", zh: "和 Lio 一起集章")
    static let share = LioTripText(en: "Share arrival card", zh: "分享到访卡")
    static let title = LioTripText(en: "Arrival card", zh: "到访卡")
    static let failed = LioTripText(en: "Couldn’t make the card.", zh: "暂时无法生成到访卡。")
    static let sealLabel = LioTripText(en: "Been here", zh: "到此一游")

    static func accessibilitySummary(_ data: LioArrivalStampCardData, language: LioLanguage) -> String {
        let place = language == .chinese ? data.headline : (data.placeEN.isEmpty ? data.headline : data.placeEN)
        return [title.text(language), place, data.stampLine(language), data.dateLine()].joined(separator: ", ")
    }
}

/// #2339: the share-card lions sit behind their own switch, off by default (G2C_RD_SHARE_LION_ENABLED).
enum LioShareLion {
    static var enabled: Bool {
        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains("--lio-rd-share-lion") { return true }
        #endif
        return LioRedesignFlags.current[.shareLion]
    }
}

#if os(iOS)
import SwiftUI

/// The card itself, 1080 × 1350, drawn on this phone by `LioShareRenderer`.
struct LioArrivalStampCard: View {
    static let pixels: CGSize = LioTheme.Share.card
    static let stickerID = "lio.sticker.stamp"

    let data: LioArrivalStampCardData
    let language: LioLanguage
    let qr: CGImage?

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Share.gap) {
            Text(verbatim: data.stampLine(language))
                .font(LioTheme.Share.Role.caption.font)
                .tracking(LioTheme.Share.labelTracking)
                .foregroundStyle(LioTheme.vermilion)
            Text(verbatim: data.headline)
                .font(LioTheme.Share.cityFont(data.headline, enlarged: false))
                .lineLimit(2)
                .minimumScaleFactor(0.35)
            if let subtitle = data.subtitle {
                Text(verbatim: subtitle)
                    .font(LioTheme.Share.Role.metadata.font)
                    .tracking(LioTheme.Share.labelTracking)
                    .lineLimit(2)
                    .minimumScaleFactor(0.6)
            }
            ZStack(alignment: .bottomTrailing) {
                if let lion = LioRedesignAssets.image(id: Self.stickerID) {
                    lion.resizable().scaledToFit()
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                } else {
                    Color.clear
                }
                LioSeal("到此", style: .solid, size: .large, accessibilityLabel: LioArrivalCardCopy.sealLabel.text(language))
                    .scaleEffect(LioTheme.Share.arrivalSeal / LioSeal.Size.large.sealWidth)
                    .frame(width: LioTheme.Share.arrivalSeal, height: LioTheme.Share.arrivalSeal)
                    .rotationEffect(.degrees(-8))
            }
            .frame(maxHeight: .infinity)
            HStack(alignment: .bottom) {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(verbatim: data.dateLine())
                        .font(LioTheme.Share.Role.metadata.font)
                        .monospacedDigit()
                    Text(LioArrivalCardCopy.collected.text(language))
                        .font(LioTheme.Share.Role.caption.font)
                    Text(verbatim: "go2china.space")
                        .font(LioTheme.Share.Role.caption.font)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                Spacer()
                if let qr {
                    Image(decorative: qr, scale: 1)
                        .interpolation(.none)
                        .resizable()
                        .padding(LioTheme.Share.qrQuietZone)
                        .frame(width: LioTheme.Share.qr, height: LioTheme.Share.qr)
                        .background(.white)
                }
            }
        }
        .padding(LioTheme.Share.inset)
        .frame(width: Self.pixels.width, height: Self.pixels.height, alignment: .leading)
        .foregroundStyle(LioTheme.ink)
        .background(LioTheme.paper)
    }
}

/// Shown after "I'm here" lands a stamp, and from the menu of a place already stamped: the card and one Share button.
struct LioArrivalStampCardSheet: View {
    let data: LioArrivalStampCardData
    let language: LioLanguage

    @Environment(\.dismiss) private var dismiss
    @Environment(\.colorScheme) private var colorScheme
    @State private var shared: LioSharedImage?
    @State private var failed = false
    @State private var qr = LioShareRenderer.siteQRCode()

    var body: some View {
        NavigationStack {
            VStack(spacing: LioTheme.Spacing.md) {
                GeometryReader { proxy in
                    let size = LioArrivalStampCard.pixels
                    let scale = min(proxy.size.width / size.width, proxy.size.height / size.height)
                    LioArrivalStampCard(data: data, language: language, qr: qr)
                        .scaleEffect(scale, anchor: .topLeading)
                        .frame(width: size.width * scale, height: size.height * scale, alignment: .topLeading)
                        .clipShape(RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                        .overlay(RoundedRectangle(cornerRadius: LioTheme.Radius.small).stroke(LioTheme.hairline))
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                        .accessibilityElement(children: .ignore)
                        .accessibilityLabel(LioArrivalCardCopy.accessibilitySummary(data, language: language))
                        .accessibilityAddTraits(.isImage)
                        .accessibilityIdentifier("lio.trip-canvas.arrival-card")
                }
                Button(action: share) {
                    Label(LioShareCopy.share.text(language), systemImage: "square.and.arrow.up")
                        .frame(maxWidth: .infinity)
                }
                .buttonStyle(LioPrimaryButtonStyle())
                .accessibilityIdentifier("lio.trip-canvas.arrival-card.share")
            }
            .padding(LioTheme.Spacing.md)
            .background(LioTheme.paper)
            .navigationTitle(LioArrivalCardCopy.title.text(language))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button { dismiss() } label: { Text(language.text("Done", "完成")).frame(minHeight: 44) }
                        .accessibilityIdentifier("lio.trip-canvas.arrival-card.done")
                }
            }
        }
        .tint(LioTheme.vermilion)
        .sheet(item: $shared) { LioShareSheet($0).ignoresSafeArea() }
        .alert(LioArrivalCardCopy.failed.text(language), isPresented: $failed) {
            Button(language.text("OK", "好"), role: .cancel) {}
        }
    }

    private func share() {
        let card = LioArrivalStampCard(data: data, language: language, qr: qr)
        guard let image = LioShareRenderer.render(card, pixels: LioArrivalStampCard.pixels, colorScheme: colorScheme) else {
            failed = true
            return
        }
        shared = LioSharedImage(image)
    }
}

extension LioTheme.Share {
    /// The "到此" seal stamped over the lion's paw on the arrival card.
    static let arrivalSeal: CGFloat = 220
}

#if DEBUG
extension LioArrivalStampCardData {
    /// `--lio-rd-gallery-arrival-card`: the Palace Museum as the third Beijing stamp, 3 December 2026, noon in Beijing.
    static var gallerySample: LioArrivalStampCardData? {
        guard let city = LioPassportPlaces.cities.first(where: { $0.id == "beijing" }) else { return nil }
        let palace = city.stops.first { $0.nameZH.contains("故宫") } ?? city.stops.last
        let others = city.stops.filter { $0.id != palace?.id }.prefix(2)
        guard let palace, others.count == 2 else { return nil }
        let day = Date(timeIntervalSince1970: 1_796_270_400)
        let stamps = others.enumerated().map {
            LioPassportStamps.Stamp(placeKey: $0.element.id, city: city.id, arrivedAt: day.addingTimeInterval(Double($0.offset - 2) * 3_600))
        } + [LioPassportStamps.Stamp(placeKey: palace.id, city: city.id, arrivedAt: day)]
        return LioArrivalStampCardData(stamp: .init(city: city.id, placeKey: palace.id), nameZH: palace.nameZH,
                                       nameEN: palace.nameEN, stamps: stamps)
    }
}
#endif
#endif
