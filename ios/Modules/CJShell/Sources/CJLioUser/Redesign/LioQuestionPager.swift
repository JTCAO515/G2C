enum LioQuestionPage: Hashable {
    case question(String)
    case actions

    /// The same draft transition as the vertical form, with a presentation-only advance hint.
    static func select(_ option: LioQuestionOption, in question: LioQuestionGroup,
                       draft: inout LioQuestionDraft) -> Bool {
        draft.toggle(option, in: question)
        return !question.multiple && draft.isSelected(option, in: question)
    }
}

#if os(iOS)
import SwiftUI
import UIKit

struct LioQuestionPager<Exits: View>: View {
    @Binding var draft: LioQuestionDraft
    let language: LioLanguage
    let canSend: Bool
    let onSend: (String) -> Void
    @ViewBuilder let exits: () -> Exits

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.colorScheme) private var colorScheme
    @State private var page: LioQuestionPage?
    @State private var advance: Advance?
    @State private var selectionFeedback = 0

    private struct Advance: Equatable {
        let source: LioQuestionPage
        let optionID: String
        let destination: LioQuestionPage
    }

    var body: some View {
        ScrollView(.horizontal) {
            HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                ForEach(Array(draft.questions.enumerated()), id: \.element.id) { index, question in
                    questionPage(question, index: index)
                        .containerRelativeFrame(.horizontal)
                        .id(LioQuestionPage.question(question.id))
                }
                VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                    LioQuestionContinueButton(draft: $draft, language: language, canSend: canSend, onSend: onSend)
                    exits()
                }
                .containerRelativeFrame(.horizontal)
                .id(LioQuestionPage.actions)
            }
            .scrollTargetLayout()
        }
        .scrollIndicators(.hidden)
        .scrollTargetBehavior(.viewAligned(limitBehavior: .always))
        .scrollPosition(id: $page, anchor: .leading)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.questions.\(draft.messageID)")
        .sensoryFeedback(.selection, trigger: selectionFeedback)
        .onChange(of: page) { _, _ in advance = nil }
        .onChange(of: draft.questions) { _, questions in
            advance = nil
            if case let .question(id) = page, !questions.contains(where: { $0.id == id }) {
                page = nil
            }
        }
        .onChange(of: canSend) { _, enabled in
            if !enabled { advance = nil }
        }
        .task(id: advance) {
            guard let advance else { return }
            if !reduceMotion {
                do {
                    try await Task.sleep(for: LioTheme.Motion.questionAutoAdvanceDelay)
                } catch {
                    // The delay throws only when the page disappears or a newer tap cancels it.
                    return
                }
            }
            guard !Task.isCancelled, (page ?? firstPage) == advance.source else { return }
            show(advance.destination)
        }
    }

    private var firstPage: LioQuestionPage? {
        draft.questions.first.map { .question($0.id) }
    }

    private func questionPage(_ question: LioQuestionGroup, index: Int) -> some View {
        let following = draft.questions.dropFirst(index + 1).first.map { LioQuestionPage.question($0.id) } ?? .actions
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text("\(index + 1) / \(draft.questions.count)")
                .lioTypeface(.kicker)
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityHidden(true)
            Text(question.question)
                .lioTypeface(.cardTitle)
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
                .accessibilityValue(language.text("Question \(index + 1) of \(draft.questions.count)",
                                                  "第 \(index + 1) 题，共 \(draft.questions.count) 题"))
                .accessibilityIdentifier("lio.questions.page.\(question.id)")
            ForEach(question.options) { option in
                optionButton(option, in: question, following: following)
            }
            if question.multiple {
                Button {
                    show(following)
                } label: {
                    Text(language.text("Next question", "下一题"))
                        .lioTypeface(.cardTitle)
                        .foregroundStyle(canSend ? LioTheme.vermilion : LioTheme.inkSecondary)
                        .frame(maxWidth: .infinity, minHeight: LioTheme.Spacing.questionTapTarget)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .disabled(!canSend)
                .accessibilityIdentifier("lio.questions.next.\(question.id)")
            }
        }
    }

    private func optionButton(_ option: LioQuestionOption, in question: LioQuestionGroup,
                              following: LioQuestionPage) -> some View {
        let selected = draft.isSelected(option, in: question)
        let shape = RoundedRectangle(cornerRadius: LioTheme.Radius.small)
        return Button {
            if LioQuestionPage.select(option, in: question, draft: &draft) {
                selectionFeedback += 1
                advance = Advance(source: .question(question.id), optionID: option.id, destination: following)
            } else {
                advance = nil
            }
        } label: {
            HStack(spacing: LioTheme.Spacing.sm) {
                LioQuestionOptionArtwork(optionID: option.id, groupID: question.id)
                Text(option.displayText)
                    .lioTypeface(.body)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
                Image(systemName: selected ? "checkmark.circle.fill" : "circle")
                    .foregroundStyle(selected ? LioTheme.vermilion : LioTheme.inkSecondary)
                    .accessibilityHidden(true)
            }
            .padding(.horizontal, LioTheme.Spacing.sm)
            .padding(.vertical, LioTheme.Spacing.xxs)
            .frame(maxWidth: .infinity, minHeight: LioTheme.Spacing.questionTapTarget, alignment: .leading)
            .background(selected ? LioTheme.wash(colorScheme) : LioTheme.surface, in: shape)
            .overlay {
                shape.strokeBorder(selected ? LioTheme.vermilion : LioTheme.hairline,
                                   lineWidth: LioTheme.outlineWidth)
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .disabled(!canSend)
        .accessibilityLabel(option.displayText)
        .accessibilityAddTraits(selected ? .isSelected : [])
        .accessibilityIdentifier("lio.questions.\(draft.messageID).\(option.id)")
    }

    private func show(_ destination: LioQuestionPage) {
        withAnimation(LioTheme.Motion.animation(LioTheme.Motion.change, reduceMotion: reduceMotion)) {
            page = destination
        }
    }
}

private struct LioQuestionOptionArtwork: View {
    let optionID: String
    let groupID: String

    var body: some View {
        Group {
            if let name = Self.bundledArtwork[optionID],
               let image = UIImage(named: name, in: .module, compatibleWith: nil) {
                Image(uiImage: image).resizable().scaledToFill()
            } else {
                LioGlyphBadge(Self.optionGlyphs[optionID] ?? Self.groupGlyphs[groupID] ?? "游")
            }
        }
        .frame(width: LioTheme.Spacing.questionTapTarget, height: LioTheme.Spacing.questionTapTarget)
        .clipShape(RoundedRectangle(cornerRadius: LioTheme.Radius.small))
        .contentShape(Rectangle())
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }

    // Fixed names from the optional option artwork catalog in #2138.
    private static let bundledArtwork: [String: String] = [
        "pace.relaxed": "RDOptionPaceSlow",
        "pace.moderate": "RDOptionPaceMedium",
        "pace.packed": "RDOptionPaceFull",
        "interests.history": "RDOptionArchitecture",
        "interests.food": "RDOptionFood",
        "interests.nature": "RDOptionNature",
        "must_see.market": "RDOptionMarket",
        "party_type.solo": "RDOptionSolo",
        "party_type.two_adults": "RDOptionPair",
        "party_type.family": "RDOptionFamily"
    ]

    private static let optionGlyphs: [String: Character] = [
        "interests.food": "食", "must_see.market": "购", "avoid.shopping": "购", "avoid.late": "娱"
    ]

    private static let groupGlyphs: [String: Character] = [
        "duration_days": "行", "pace": "行", "party_type": "行", "mobility": "行",
        "arrival": "行", "departure": "行", "lodging_tier": "住", "dietary": "食"
    ]
}

extension LioTheme.Spacing {
    fileprivate static let questionTapTarget: CGFloat = 44
}

extension LioTheme.Motion {
    fileprivate static let questionAutoAdvanceDelay: Duration = .milliseconds(250)
}
#endif
