#if os(iOS)
import CJMessageHTTP
import SwiftUI

/// Native SwiftUI renderer for a validated closed `AnswerBlock.v2` batch inside a single chat turn.
///
/// Renders all 9 closed block kinds cleanly while respecting:
/// - WCAG AA Light/Dark contrast tokens (`LioTheme.*`)
/// - Dynamic Type scaling (no hardcoded unscaled font sizes)
/// - `>= 44pt` hit targets on all interactive actions
/// - Bounded off-main-thread `PlaceThumbs` thumbnail decoding (`LioPlaceArtworkView`) with zero misbinding
/// - Automatic degradation of expired `commerce_action_card` / `inline_widget` blocks (zero stale prices)
/// - Fail-closed 22-tool authorization routing (`LioAnswerBlockV2ToolRouter`)
struct LioAnswerBlockV2BatchView: View {
    let batch: LioV4AnswerBlockV2Batch
    let language: LioLanguage
    let routableTools: Set<LioTool>
    let allowsAIProcessing: Bool
    var allowsLocation: Bool = true
    var thumbRegistry: LioPlaceThumbAssetRegistry = .bundled
    var now: Date = Date()
    var onOpenTool: (LioRoute) -> Void = { _ in }
    var onPlaceAction: (LioV4AnswerBlockV2Place, LioV4AnswerBlockV2PlaceAction) -> Void = { _, _ in }
    var onEntityTap: (String, LioV4AnswerBlockV2Slot) -> Void = { _, _ in }
    var onReviewDraft: (LioV4AnswerBlockV2TripDraftCardBlock) -> Void = { _ in }
    var onReviewDiff: (LioV4AnswerBlockV2TripDiffCardBlock) -> Void = { _ in }
    var onReviewSource: (LioV4AnswerBlockV2VerifiedLinkCardBlock) -> Void = { _ in }
    var onReviewPartner: (LioV4AnswerBlockV2CommerceActionCardBlock) -> Void = { _ in }

    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize

    var body: some View {
        let presentation = LioAnswerBlockV2Presentation(
            batch: batch,
            language: language,
            now: now,
            routableTools: routableTools,
            allowsAIProcessing: allowsAIProcessing,
            allowsLocation: allowsLocation
        )
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            ForEach(presentation.blocks) { block in
                blockView(block, presentation: presentation)
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.answer.v2.batch")
    }

    @ViewBuilder
    private func blockView(
        _ block: LioV4AnswerBlockV2Block,
        presentation: LioAnswerBlockV2Presentation
    ) -> some View {
        switch block {
        case .prose(let prose):
            proseView(prose)
        case .placeCard(let card):
            placeCardView(card.place, compact: false)
                .accessibilityIdentifier("lio.answer.v2.place_card.\(card.blockId)")
        case .placeCarousel(let carousel):
            placeCarouselView(carousel)
        case .tripDraftCard(let draft):
            tripDraftCardView(draft)
        case .tripDiffCard(let diff):
            tripDiffCardView(diff)
        case .toolActionStrip(let strip):
            toolActionStripView(strip, presentation: presentation)
        case .inlineWidget(let widget):
            inlineWidgetView(widget)
        case .verifiedLinkCard(let link):
            verifiedLinkCardView(link)
        case .commerceActionCard(let commerce):
            commerceActionCardView(commerce)
        }
    }

    // MARK: - 1. Prose Block

    private func proseView(_ block: LioV4AnswerBlockV2ProseBlock) -> some View {
        let entityRuns: [(String, LioV4AnswerBlockV2Slot)] = block.runs.compactMap { run in
            if case .entity(let label, let slot) = run { return (label, slot) }
            return nil
        }
        let citeRuns: [(String, String)] = block.runs.compactMap { run in
            if case .cite(let label, let ref) = run { return (label, ref) }
            return nil
        }
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(proseAttributedString(block.runs))
                .font(.body)
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("lio.answer.v2.prose")
            if !entityRuns.isEmpty || !citeRuns.isEmpty {
                ScrollView(.horizontal) {
                    HStack(spacing: LioTheme.Spacing.xs) {
                        ForEach(Array(entityRuns.enumerated()), id: \.offset) { _, item in
                            Button {
                                onEntityTap(item.0, item.1)
                            } label: {
                                Label(item.0, systemImage: "mappin.and.ellipse")
                                    .font(.footnote.weight(.medium))
                                    .foregroundStyle(LioTheme.vermilion)
                                    .padding(.horizontal, LioTheme.Spacing.sm)
                                    .frame(minHeight: 44)
                                    .background(LioTheme.surfaceSunken, in: Capsule())
                            }
                            .buttonStyle(.plain)
                            .accessibilityIdentifier("lio.answer.v2.entity.\(item.1.ordinal)")
                        }
                        ForEach(Array(citeRuns.enumerated()), id: \.offset) { _, cite in
                            Label(cite.0, systemImage: "checkmark.seal")
                                .font(.caption.weight(.medium))
                                .foregroundStyle(LioTheme.jade)
                                .padding(.horizontal, LioTheme.Spacing.xs)
                                .padding(.vertical, 4)
                                .background(LioTheme.surfaceSunken, in: Capsule())
                                .accessibilityIdentifier("lio.answer.v2.cite.\(cite.1)")
                        }
                    }
                }
                .scrollIndicators(.hidden)
            }
        }
    }

    private func proseAttributedString(_ runs: [LioV4AnswerBlockV2Run]) -> AttributedString {
        var result = AttributedString()
        for run in runs {
            switch run {
            case .text(let value):
                result.append(AttributedString(value))
            case .entity(let label, _):
                var part = AttributedString(label)
                part.foregroundColor = LioTheme.vermilion
                part.underlineStyle = .single
                result.append(part)
            case .cite(let label, _):
                var part = AttributedString(" [\(label)]")
                part.foregroundColor = LioTheme.jade
                result.append(part)
            }
        }
        return result
    }

    // MARK: - 2 & 3. Place Card & Place Carousel (474 Verified PlaceThumbs)

    private func placeCarouselView(_ carousel: LioV4AnswerBlockV2PlaceCarouselBlock) -> some View {
        ScrollView(.horizontal) {
            HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                ForEach(carousel.places, id: \.placeRef) { place in
                    placeCardView(place, compact: true)
                }
            }
        }
        .scrollIndicators(.hidden)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.answer.v2.place_carousel.\(carousel.blockId)")
    }

    private func placeCardView(_ place: LioV4AnswerBlockV2Place, compact: Bool) -> some View {
        let resolvedMedia = thumbRegistry.primaryMedia(for: place)
        let matchedPlace = thumbRegistry.entry(forPlaceRef: place.placeRef)?.place
        let category = matchedPlace?.category ?? .attraction
        let cardWidth: CGFloat? = compact ? (dynamicTypeSize.isAccessibilitySize ? 280 : 216) : nil
        let shape = RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)

        return VStack(alignment: .leading, spacing: 0) {
            ZStack(alignment: .bottomLeading) {
                if let media = resolvedMedia {
                    LioPlaceArtworkView(
                        url: media.url,
                        language: language,
                        maxPixelSize: 480,
                        showsIllustrationLabel: false,
                        fallbackCategory: category,
                        fallbackSymbol: symbol(for: category)
                    )
                    Text(LioAnswerBlockV2Copy.mediaBadge(media.label, language))
                        .font(.caption2.weight(.medium))
                        .foregroundStyle(Color.white)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(Color.black.opacity(0.56), in: Capsule())
                        .padding(6)
                        .accessibilityIdentifier("lio.answer.v2.place.media_badge")
                } else {
                    LioPicksEditorialPalette.gradient(for: category, colorScheme: colorScheme)
                        .overlay {
                            Image(systemName: symbol(for: category))
                                .font(.title2.weight(.medium))
                                .foregroundStyle(LioPicksEditorialPalette.accent(for: category))
                                .accessibilityHidden(true)
                        }
                }
            }
            .frame(height: 112)
            .frame(maxWidth: .infinity)
            .clipped()

            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Text(place.name)
                    .font(.headline)
                    .foregroundStyle(LioTheme.ink)
                    .lineLimit(dynamicTypeSize.isAccessibilitySize ? nil : 2)
                    .fixedSize(horizontal: false, vertical: true)
                Text(place.areaLabel)
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .lineLimit(dynamicTypeSize.isAccessibilitySize ? nil : 1)
                if !place.actions.isEmpty {
                    ScrollView(.horizontal) {
                        HStack(spacing: LioTheme.Spacing.xs) {
                            ForEach(place.actions, id: \.self) { action in
                                Button {
                                    onPlaceAction(place, action)
                                } label: {
                                    Label(
                                        LioAnswerBlockV2Copy.placeActionTitle(action, language),
                                        systemImage: LioAnswerBlockV2Copy.placeActionSymbol(action)
                                    )
                                    .font(.footnote.weight(.semibold))
                                    .foregroundStyle(action.isReadOnly ? LioTheme.ink : LioTheme.vermilion)
                                    .lineLimit(dynamicTypeSize.isAccessibilitySize ? nil : 1)
                                    .minimumScaleFactor(0.85)
                                    .padding(.horizontal, LioTheme.Spacing.sm)
                                    .frame(minHeight: 44)
                                    .background(LioTheme.surfaceSunken, in: Capsule())
                                }
                                .buttonStyle(.plain)
                                .accessibilityIdentifier("lio.answer.v2.place.action.\(action.rawValue)")
                            }
                        }
                    }
                    .scrollIndicators(.hidden)
                }
            }
            .padding(LioTheme.Spacing.sm)
        }
        .frame(width: cardWidth, alignment: .topLeading)
        .frame(maxWidth: compact ? nil : .infinity, alignment: .topLeading)
        .clipShape(shape)
        .lioElevatedCard(shape)
    }

    private func symbol(for category: LioPlace.Category) -> String {
        switch category {
        case .hotel: return "bed.double"
        case .food: return "fork.knife"
        case .shopping: return "bag"
        case .hub: return "tram.fill"
        case .attraction, .other: return "building.columns"
        }
    }

    // MARK: - 4. Trip Draft Card

    private func tripDraftCardView(_ draft: LioV4AnswerBlockV2TripDraftCardBlock) -> some View {
        let shape = RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            HStack {
                Label(
                    LioAnswerBlockV2Copy.tripDraftTitle(dayCount: draft.dayCount, language),
                    systemImage: "calendar"
                )
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
                Spacer(minLength: LioTheme.Spacing.xs)
            }
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                ForEach(draft.days, id: \.day) { day in
                    HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                        Text(LioAnswerBlockV2Copy.dayLabel(day.day, language))
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(LioTheme.vermilion)
                        VStack(alignment: .leading, spacing: 2) {
                            ForEach(Array(day.segments.enumerated()), id: \.offset) { _, segment in
                                let stopText = LioAnswerBlockV2Copy.stopsCountCaption(segment.stops.count, language)
                                let purposeText = LioAnswerBlockV2Copy.segmentPurpose(segment.purpose, language)
                                Text("\(segment.cityLabel) · \(purposeText) · \(stopText)")
                                    .font(.subheadline)
                                    .foregroundStyle(LioTheme.inkSecondary)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                    }
                }
            }
            Button {
                onReviewDraft(draft)
            } label: {
                Text(LioAnswerBlockV2Copy.tripDraftAction(language))
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioTheme.onVermilion)
                    .multilineTextAlignment(.center)
                    .minimumScaleFactor(0.85)
                    .padding(.horizontal, LioTheme.Spacing.sm)
                    .frame(maxWidth: .infinity, minHeight: 44)
                    .background(LioTheme.vermilion, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.answer.v2.trip_draft.review")
        }
        .padding(LioTheme.Spacing.md)
        .lioElevatedCard(shape)
        .accessibilityIdentifier("lio.answer.v2.trip_draft.\(draft.blockId)")
    }

    // MARK: - 5. Trip Diff Card

    private func tripDiffCardView(_ diff: LioV4AnswerBlockV2TripDiffCardBlock) -> some View {
        let shape = RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
        let titleContent = HStack(spacing: LioTheme.Spacing.sm) {
            Image(systemName: "arrow.triangle.2.circlepath")
                .font(.title3)
                .foregroundStyle(LioTheme.vermilion)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                Text(LioAnswerBlockV2Copy.tripDiffTitle(changeCount: diff.changeCount, language))
                    .font(.headline)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        let reviewButton = Button {
            onReviewDiff(diff)
        } label: {
            Text(LioAnswerBlockV2Copy.tripDiffAction(language))
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.onVermilion)
                .lineLimit(dynamicTypeSize.isAccessibilitySize ? nil : 1)
                .minimumScaleFactor(0.85)
                .padding(.horizontal, LioTheme.Spacing.md)
                .frame(minHeight: 44)
                .background(LioTheme.vermilion, in: Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("lio.answer.v2.trip_diff.review")

        return ViewThatFits(in: .horizontal) {
            HStack(spacing: LioTheme.Spacing.sm) {
                titleContent
                Spacer(minLength: LioTheme.Spacing.xs)
                reviewButton
            }
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                titleContent
                reviewButton
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .padding(LioTheme.Spacing.md)
        .lioElevatedCard(shape)
        .accessibilityIdentifier("lio.answer.v2.trip_diff.\(diff.blockId)")
    }

    // MARK: - 6. Tool Action Strip (22 Registered Tools Authorization Matrix)

    private func toolActionStripView(
        _ strip: LioV4AnswerBlockV2ToolActionStripBlock,
        presentation: LioAnswerBlockV2Presentation
    ) -> some View {
        let authorizedEntries: [(LioV4AnswerBlockV2ToolEntry, LioRoute)] = strip.entries.compactMap { entry in
            guard let route = presentation.executableRoute(for: entry) else { return nil }
            return (entry, route)
        }
        return Group {
            if !authorizedEntries.isEmpty {
                ScrollView(.horizontal) {
                    HStack(spacing: LioTheme.Spacing.xs) {
                        ForEach(Array(authorizedEntries.enumerated()), id: \.offset) { _, item in
                            let tool = LioAnswerBlockV2ToolRouter.lioTool(for: item.0.tool)
                            Button {
                                onOpenTool(item.1)
                            } label: {
                                Label(tool.name(language), systemImage: tool.symbol)
                                    .font(.subheadline.weight(.semibold))
                                    .foregroundStyle(LioTheme.ink)
                                    .padding(.horizontal, LioTheme.Spacing.sm)
                                    .frame(minHeight: 44)
                                    .background(LioTheme.surface, in: Capsule())
                                    .overlay {
                                        Capsule().stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                                    }
                            }
                            .buttonStyle(.plain)
                            .accessibilityIdentifier("lio.answer.v2.tool.\(item.0.tool.rawValue)")
                        }
                    }
                }
                .scrollIndicators(.hidden)
                .accessibilityElement(children: .contain)
                .accessibilityLabel(LioAnswerBlockV2Copy.toolStripAccessibility(language))
            }
        }
    }

    // MARK: - 7. Inline Widget

    private func inlineWidgetView(_ widget: LioV4AnswerBlockV2InlineWidgetBlock) -> some View {
        let shape = RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
        return HStack(spacing: LioTheme.Spacing.sm) {
            Image(systemName: LioAnswerBlockV2Copy.widgetSymbol(widget.widget))
                .font(.title3)
                .foregroundStyle(LioTheme.jade)
                .frame(minWidth: 28)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                Text(LioAnswerBlockV2Copy.widgetTitle(widget.widget, language))
                    .font(.headline)
                    .foregroundStyle(LioTheme.ink)
                Text(LioAnswerBlockV2Copy.observedCaption(widget.observedAt, language))
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
            }
            Spacer(minLength: 0)
        }
        .padding(LioTheme.Spacing.md)
        .lioElevatedCard(shape)
        .accessibilityIdentifier("lio.answer.v2.widget.\(widget.widget.rawValue)")
    }

    // MARK: - 8. Verified Link Card (Official-Only & Authoritative Sources)

    private func verifiedLinkCardView(_ card: LioV4AnswerBlockV2VerifiedLinkCardBlock) -> some View {
        let shape = RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
        let badgeColor = card.linkScope == .officialOnly ? LioTheme.jade : LioTheme.porcelain
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Label(
                LioAnswerBlockV2Copy.linkBadge(card.linkScope, language),
                systemImage: card.linkScope == .officialOnly ? "checkmark.shield.fill" : "doc.text.magnifyingglass"
            )
            .font(.caption.weight(.semibold))
            .foregroundStyle(badgeColor)
            let reviewButton = Button {
                onReviewSource(card)
            } label: {
                Text(LioAnswerBlockV2Copy.linkAction(language))
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(badgeColor)
                    .lineLimit(dynamicTypeSize.isAccessibilitySize ? nil : 1)
                    .minimumScaleFactor(0.85)
                    .padding(.horizontal, LioTheme.Spacing.sm)
                    .frame(minHeight: 44)
                    .background(LioTheme.surfaceSunken, in: Capsule())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.answer.v2.link.review")

            ViewThatFits(in: .horizontal) {
                HStack(spacing: LioTheme.Spacing.sm) {
                    Text(card.label)
                        .font(.headline)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: LioTheme.Spacing.xs)
                    reviewButton
                }
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(card.label)
                        .font(.headline)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    reviewButton
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
        .padding(LioTheme.Spacing.md)
        .lioElevatedCard(shape)
        .accessibilityIdentifier("lio.answer.v2.link.\(card.blockId)")
    }

    // MARK: - 9. Commerce Action Card (Controlled Partner Disclosure)

    private func commerceActionCardView(_ card: LioV4AnswerBlockV2CommerceActionCardBlock) -> some View {
        let shape = RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(spacing: LioTheme.Spacing.xs) {
                Text(LioAnswerBlockV2Copy.partnerBadge(language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.gold)
                    .padding(.horizontal, LioTheme.Spacing.xs)
                    .padding(.vertical, 2)
                    .background(LioTheme.surfaceSunken, in: Capsule())
                Text(LioAnswerBlockV2Copy.commerceCategory(card.category, language))
                    .font(.caption.weight(.medium))
                    .foregroundStyle(LioTheme.inkSecondary)
                Spacer(minLength: 0)
            }
            Text(LioAnswerBlockV2Copy.sellerCaption(seller: card.seller, mor: card.mor, language))
                .font(.subheadline.weight(.medium))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
            Text(LioAnswerBlockV2Copy.suitabilityLabel(card.suitability, language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
            Button {
                onReviewPartner(card)
            } label: {
                Text(LioAnswerBlockV2Copy.commerceAction(language))
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .multilineTextAlignment(.center)
                    .minimumScaleFactor(0.85)
                    .padding(.horizontal, LioTheme.Spacing.sm)
                    .frame(maxWidth: .infinity, minHeight: 44)
                    .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.answer.v2.commerce.review")
        }
        .padding(LioTheme.Spacing.md)
        .lioElevatedCard(shape)
        .accessibilityIdentifier("lio.answer.v2.commerce.\(card.blockId)")
    }
}
#endif
