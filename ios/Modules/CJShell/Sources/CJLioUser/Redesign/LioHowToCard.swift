import Foundation
import OSLog
import SwiftUI

struct LioHowToGuide: Decodable, Identifiable, Sendable {
    struct Step: Decodable, Sendable {
        let textZH: String
        let textEN: String
        let asset: String

        enum CodingKeys: String, CodingKey {
            case textZH = "text_zh"
            case textEN = "text_en"
            case asset
        }
    }

    let id: String
    let titleZH: String
    let titleEN: String
    let steps: [Step]

    enum CodingKeys: String, CodingKey {
        case id, steps
        case titleZH = "title_zh"
        case titleEN = "title_en"
    }
}

enum LioHowToCatalog {
    enum Invalid: Error, Equatable {
        case guide(String)
        case missingArtwork(String)
    }

    static let bundleURL = Bundle.module.url(forResource: "LioHowTo.v1", withExtension: "json")
    static let bundled: [LioHowToGuide] = {
        guard let bundleURL else { return [] } // RA-3 contributes the optional bundled guide catalog.
        do {
            return try decode(Data(contentsOf: bundleURL))
        } catch {
            Logger(subsystem: "CJLioUser", category: "HowToCatalog").error("Could not open the illustrated guide catalog")
            return []
        }
    }()

    static func decode(_ data: Data) throws -> [LioHowToGuide] {
        let guides = try JSONDecoder().decode([LioHowToGuide].self, from: data)
        var seen: Set<String> = []
        for guide in guides {
            guard filled(guide.id), seen.insert(guide.id).inserted,
                  filled(guide.titleZH), filled(guide.titleEN), (3...4).contains(guide.steps.count),
                  guide.steps.allSatisfy({ filled($0.textZH) && filled($0.textEN) && filled($0.asset) }) else {
                throw Invalid.guide(guide.id)
            }
        }
        return guides
    }

    /// Packaging validation. The screen keeps the accompanying text and placeholder if an installed image fails to load.
    static func validateArtwork(_ guides: [LioHowToGuide], exists: (String) -> Bool) throws {
        for step in guides.flatMap(\.steps) where !exists(step.asset) {
            throw Invalid.missingArtwork(step.asset)
        }
    }

    private static func filled(_ text: String) -> Bool {
        !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }
}

/// Bundled, bilingual instructions for a known guide ID. The tool or checklist passes its own fixed ID.
public struct LioHowToCard: View {
    let guide: LioHowToGuide?
    let language: LioLanguage
    @State private var page: Int?

    public init(id: String, language: LioLanguage) {
        self.guide = LioRedesignFlags.current[.placeImages]
            ? LioHowToCatalog.bundled.first { $0.id == id } : nil
        self.language = language
    }

    init(guide: LioHowToGuide, language: LioLanguage) {
        self.guide = guide
        self.language = language
    }

    public var body: some View {
        if let guide {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                Text(language.text(guide.titleEN, guide.titleZH))
                    .lioTypeface(.cardTitle)
                    .foregroundStyle(LioTheme.ink)
                    .accessibilityAddTraits(.isHeader)
                ScrollView(.horizontal) {
                    HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                        ForEach(Array(guide.steps.enumerated()), id: \.offset) { index, step in
                            let art = LioRedesignAssets.asset(id: "howto.\(guide.id).\(index + 1)")
                            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                                LioRedesignArtwork(assetName: step.asset, dominant: art?.dominant, animateOnEntry: true) {
                                    LioGlyphBadge("游", size: .header)
                                }
                                .aspectRatio(1, contentMode: .fit)
                                .clipShape(RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                                Text(language.text(step.textEN, step.textZH))
                                    .lioTypeface(.body)
                                    .foregroundStyle(LioTheme.ink)
                                    .fixedSize(horizontal: false, vertical: true)
                                    .accessibilityValue(language.text("Step \(index + 1) of \(guide.steps.count)",
                                                                      "第 \(index + 1) 步，共 \(guide.steps.count) 步"))
                            }
                            .containerRelativeFrame(.horizontal)
                            .id(index)
                        }
                    }
                    .scrollTargetLayout()
                }
                .scrollIndicators(.hidden)
                .scrollTargetBehavior(.viewAligned(limitBehavior: .always))
                .scrollPosition(id: $page, anchor: .leading)
                .accessibilityIdentifier("lio.howto.pages.\(guide.id)")
                HStack(spacing: LioTheme.Spacing.xs) {
                    ForEach(guide.steps.indices, id: \.self) { index in
                        Circle()
                            .fill(index == (page ?? 0) ? LioTheme.vermilion : LioTheme.hairline)
                            .frame(width: LioTheme.Spacing.xxs, height: LioTheme.Spacing.xxs)
                    }
                }
                .frame(maxWidth: .infinity)
                .accessibilityHidden(true)
            }
            .padding(LioTheme.Spacing.md)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
            .accessibilityElement(children: .contain)
        }
    }
}
