import Foundation

/// Validated place mentions can name the same place more than once across the two answer bubbles.
enum LioAnswerPlaceSelection {
    static func places(_ spans: [LioPlaceSpan], repository: LioPlaceRepository) -> [LioPlace] {
        var places: [LioPlace] = []
        for span in spans {
            guard !places.contains(where: { $0.id == span.placeID }),
                  let place = repository.place(id: span.placeID) else { continue }
            places.append(place)
            if places.count == 3 { break }
        }
        return places
    }
}

#if os(iOS)
import SwiftUI

struct LioAnswerPlaceCards: View {
    let spans: [LioPlaceSpan]
    let language: LioLanguage
    let finished: Bool
    let animateImages: Bool
    let addToTrip: (@MainActor @Sendable (LioPlace) -> LioPlaceTripAdd)?
    let repository: LioPlaceRepository
    let artworkForPlace: (LioPlace) -> LioRedesignAssets.Asset?

    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var beganUnfinished: Bool

    init(spans: [LioPlaceSpan], language: LioLanguage, finished: Bool = true, animateImages: Bool,
         addToTrip: (@MainActor @Sendable (LioPlace) -> LioPlaceTripAdd)? = nil,
         repository: LioPlaceRepository = .bundled,
         artworkForPlace: @escaping (LioPlace) -> LioRedesignAssets.Asset? = LioAnswerPlaceCards.selectArtwork) {
        self.spans = spans
        self.language = language
        self.finished = finished
        self.animateImages = animateImages
        self.addToTrip = addToTrip
        self.repository = repository
        self.artworkForPlace = artworkForPlace
        _beganUnfinished = State(initialValue: !finished)
    }

    var body: some View {
        if finished {
            let places = LioAnswerPlaceSelection.places(spans, repository: repository)
            if !places.isEmpty { carousel(places) }
        }
    }

    private func carousel(_ places: [LioPlace]) -> some View {
        LioPlaceMentionHost(language: language, repository: repository, addToTrip: addToTrip) { choose in
            ScrollView(.horizontal) {
                HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                    ForEach(places) { place in
                        Button { choose(place.id) } label: {
                            label(for: place)
                        }
                        .buttonStyle(.lioHapticPressableCard)
                        .accessibilityLabel(spoken(place))
                        .accessibilityHint(LioPlaceBubbleCopy.mentionHint.text(language))
                        .accessibilityIdentifier("lio.answer.place.\(place.id)")
                    }
                }
            }
            .scrollIndicators(.hidden)
            .accessibilityElement(children: .contain)
            .accessibilityLabel(language.pick(
                en: "Places in this answer",
                zh: "这条回答里的地点",
                fr: "Lieux de cette réponse",
                ja: "この回答に含まれる場所",
                ru: "Места в этом ответе",
                es: "Lugares en esta respuesta",
                ko: "이 답변의 장소",
                de: "Orte in dieser Antwort"
            ))
        }
    }

    private func label(for place: LioPlace) -> some View {
        let art = artworkForPlace(place)
        let outline = RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
        return VStack(alignment: .leading, spacing: 0) {
            LioRedesignArtwork(assetName: art?.asset, dominant: art?.dominant, animateOnEntry: beganUnfinished || animateImages) {
                LioGlyphBadge(glyph(place.category), size: .header)
            }
            .frame(height: LioTheme.PlaceImage.artworkHeight)
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                Text(place.nameZH).lioTypeface(.hanziStop).lineLimit(typeSize.isAccessibilitySize ? nil : 1)
                if language != .chinese, place.nameEN != place.nameZH {
                    meta(place.nameEN)
                }
                if let duration = duration(place) { meta(duration) }
            }
            .padding(LioTheme.Spacing.xs)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .frame(width: LioTheme.PlaceImage.width, alignment: .topLeading)
        .frame(minHeight: LioTheme.PlaceImage.height, alignment: .topLeading)
        .foregroundStyle(LioTheme.ink)
        .clipShape(outline)
        .lioElevatedCard(outline)
        .contentShape(outline)
    }

    private func meta(_ text: String) -> some View {
        Text(text).lioTypeface(.meta)
            .foregroundStyle(LioTheme.inkSecondary)
            .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
    }

    private func duration(_ place: LioPlace) -> String? {
        place.visitMinutes.map { minutes in
            language.pick(
                en: "\(minutes) min",
                zh: "\(minutes) 分钟",
                fr: "\(minutes) min",
                ja: "\(minutes)分",
                ru: "\(minutes) мин",
                es: "\(minutes) min",
                ko: "\(minutes)분",
                de: "\(minutes) Min."
            )
        }
    }

    private func spoken(_ place: LioPlace) -> String {
        let separator = language.pick(en: ", ", zh: "，", fr: ", ", ja: "、", ru: ", ", es: ", ", ko: ", ", de: ", ")
        return [place.nameZH, language != .chinese && place.nameEN != place.nameZH ? place.nameEN : nil, duration(place)]
            .compactMap { $0 }.joined(separator: separator)
    }

    private func glyph(_ category: LioPlace.Category) -> Character {
        switch category {
        case .food: "食"
        case .hotel: "住"
        case .hub: "行"
        case .shopping: "购"
        case .attraction, .other: "游"
        }
    }

    nonisolated private static func selectArtwork(_ place: LioPlace) -> LioRedesignAssets.Asset? {
        let named = [
            "pl_bj_gugong": "idea.beijing.palace",
            "pl_bj_tiantan": "idea.beijing.heaven"
        ][place.id]
        let city = place.city.map { "city.\($0).cover.wide" }
        for id in [place.id, named, city].compactMap({ $0 }) {
            if let artwork = LioRedesignAssets.asset(id: id) { return artwork }
        }
        return nil
    }
}

extension LioTheme {
    fileprivate enum PlaceImage {
        static let width: CGFloat = 160
        static let height: CGFloat = 180
        static let artworkHeight: CGFloat = 100
    }
}
#endif
