#if os(iOS)
import CJMessageHTTP
import SwiftUI

/// Live Focus Bar pinned directly above `LioComposerView` so it stays visible and single-hand reachable
/// when the keyboard rises.
///
/// PR-A 120Hz typing isolation:
/// - Conforms to `Equatable` comparing only `(ObjectIdentifier(controller), language)`.
/// - Never reads `LioComposerDraftState.currentText`, so keystrokes emit ZERO Focus Bar or `LioHome.body` invalidations.
/// - PR-B zero offscreen FBO: uses lightweight `.lioFloatingSurface(Capsule(), style: .clear)` and solid/material fills
///   with zero offscreen shadow masks.
struct LioV4FocusBarView: View, Equatable {
    let controller: LioV4FocusController
    let language: LioLanguage

    @Environment(\.dynamicTypeSize) private var typeSize

    nonisolated static func == (lhs: Self, rhs: Self) -> Bool {
        ObjectIdentifier(lhs.controller) == ObjectIdentifier(rhs.controller)
            && lhs.language == rhs.language
    }

    /// PR #3698 R2 P2-1 empty capsule gate: frames with an empty/whitespace-only localized title
    /// (e.g. default fallback `.custom(label: "")`) must never render an empty focus capsule.
    static func hasVisibleCapsuleTitle(for frame: LioV4FocusFrame, language: LioLanguage) -> Bool {
        LioV4FocusCopy.hasVisibleCapsuleTitle(for: frame, language: language)
    }

    var body: some View {
        let frame: LioV4FocusFrame? = {
            guard let active = controller.activeFrame,
                  Self.hasVisibleCapsuleTitle(for: active, language: language) else {
                return nil
            }
            return active
        }()
        let prompt = controller.disambiguationPrompt
        let basisExpanded = controller.isBasisExpanded

        if frame != nil || prompt != nil {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                if let prompt {
                    disambiguationStrip(prompt)
                }
                if let frame {
                    focusCapsule(frame: frame, basisExpanded: basisExpanded)
                    if basisExpanded {
                        basisDisclosure(frame: frame)
                    }
                }
            }
            .accessibilityElement(children: .contain)
            .accessibilityIdentifier("lio.v4.focus.bar")
        }
    }

    @ViewBuilder
    private func focusCapsule(frame: LioV4FocusFrame, basisExpanded: Bool) -> some View {
        let title = LioV4FocusCopy.capsuleTitle(for: frame, language: language)
        if typeSize.isAccessibilitySize {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                HStack(alignment: .top, spacing: 6) {
                    Image(systemName: LioV4FocusCopy.modeSymbol(for: frame.mode))
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioGlassPalette.selected)
                        .accessibilityHidden(true)
                    Text(title)
                        .font(.subheadline.weight(.medium))
                        .foregroundStyle(LioTheme.ink)
                        .multilineTextAlignment(.leading)
                        .minimumScaleFactor(0.8)
                        .allowsTightening(true)
                        .fixedSize(horizontal: false, vertical: true)
                        .environment(\.locale, language.locale)
                }
                .accessibilityIdentifier("lio.v4.focus.label")

                HStack(spacing: LioTheme.Spacing.xs) {
                    if !frame.basis.isEmpty {
                        basisToggleButton(basisExpanded: basisExpanded)
                    }
                    Spacer(minLength: 4)
                    detachFocusButton
                }
            }
            .padding(.horizontal, LioTheme.Spacing.sm)
            .padding(.vertical, LioTheme.Spacing.xs)
            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
            .lioFloatingSurface(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous), style: .clear)
            .accessibilityElement(children: .contain)
            .accessibilityIdentifier("lio.v4.focus.capsule")
        } else {
            HStack(spacing: LioTheme.Spacing.xxs) {
                HStack(spacing: 6) {
                    Image(systemName: LioV4FocusCopy.modeSymbol(for: frame.mode))
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioGlassPalette.selected)
                        .accessibilityHidden(true)
                    Text(title)
                        .font(.subheadline.weight(.medium))
                        .foregroundStyle(LioTheme.ink)
                        .lineLimit(2)
                        .minimumScaleFactor(0.8)
                        .allowsTightening(true)
                        .multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                        .truncationMode(.tail)
                        .environment(\.locale, language.locale)
                }
                .padding(.leading, LioTheme.Spacing.sm)
                .padding(.vertical, 6)
                .layoutPriority(1)
                .accessibilityIdentifier("lio.v4.focus.label")

                if !frame.basis.isEmpty {
                    basisToggleButton(basisExpanded: basisExpanded)
                }

                detachFocusButton
            }
            .frame(minHeight: 44)
            .lioFloatingSurface(Capsule(), style: .clear)
            .accessibilityElement(children: .contain)
            .accessibilityIdentifier("lio.v4.focus.capsule")
        }
    }

    private func basisToggleButton(basisExpanded: Bool) -> some View {
        Button {
            controller.toggleBasisExpanded()
        } label: {
            HStack(spacing: 3) {
                Text(LioV4FocusCopy.basisButtonTitle(language))
                    .font(.caption.weight(.semibold))
                    .lineLimit(typeSize.isAccessibilitySize ? 2 : 1)
                    .minimumScaleFactor(0.8)
                    .allowsTightening(true)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                Image(systemName: basisExpanded ? "chevron.up" : "chevron.down")
                    .font(.caption2.weight(.semibold))
                    .accessibilityHidden(true)
            }
            .foregroundStyle(LioGlassPalette.selected)
            .padding(.horizontal, 8)
            .frame(minWidth: 44, minHeight: 44)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(LioV4FocusCopy.basisButtonTitle(language))
        .accessibilityValue(LioV4FocusCopy.basisAccessibilityValue(basisExpanded, language: language))
        .accessibilityHint(LioV4FocusCopy.basisAccessibilityHint(basisExpanded, language: language))
        .accessibilityIdentifier("lio.v4.focus.basis.toggle")
    }

    private var detachFocusButton: some View {
        Button {
            controller.detachFocus()
        } label: {
            Image(systemName: "xmark")
                .font(.caption.weight(.semibold))
                .foregroundStyle(LioGlassPalette.muted)
                .frame(width: 44, height: 44)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(LioV4FocusCopy.detachAccessibilityLabel(language))
        .accessibilityHint(LioV4FocusCopy.detachAccessibilityHint(language))
        .accessibilityIdentifier("lio.v4.focus.detach")
    }

    private func basisDisclosure(frame: LioV4FocusFrame) -> some View {
        let pairLayout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: 2))
            : AnyLayout(HStackLayout(alignment: .firstTextBaseline, spacing: 6))
        return VStack(alignment: .leading, spacing: 6) {
            if let dateLabel = frame.basis.tripDateLabel {
                pairLayout {
                    Text(LioV4FocusCopy.basisDateLabel(language))
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(dateLabel)
                        .font(.caption)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            if let objectLabel = frame.basis.objectLabel {
                pairLayout {
                    Text(LioV4FocusCopy.basisTargetLabel(language))
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(objectLabel)
                        .font(.caption)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            if frame.basis.copiedPaceOnly {
                Text(LioV4FocusCopy.basisPaceCopiedOnlyNotice(language))
                    .font(.caption)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if !frame.basis.preferenceCategories.isEmpty {
                LioChipFlow(spacing: 6) {
                    ForEach(frame.basis.preferenceCategories, id: \.self) { category in
                        Text(LioV4FocusCopy.preferenceCategoryLabel(category, language: language))
                            .font(.caption2.weight(.medium))
                            .foregroundStyle(LioTheme.ink)
                            .minimumScaleFactor(0.8)
                            .allowsTightening(true)
                            .fixedSize(horizontal: false, vertical: true)
                            .padding(.horizontal, 8)
                            .padding(.vertical, 4)
                            .background(
                                LioTheme.surfaceSunken,
                                in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                            )
                    }
                }
            }
            Text(LioV4FocusCopy.basisPrivacyFootnote(language))
                .font(.caption2)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.horizontal, LioTheme.Spacing.sm)
        .padding(.vertical, LioTheme.Spacing.xs)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                .allowsHitTesting(false)
                .accessibilityHidden(true)
        }
        .accessibilityIdentifier("lio.v4.focus.basis.panel")
    }

    private func disambiguationStrip(_ prompt: LioV4DisambiguationPrompt) -> some View {
        let buttonLayout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(spacing: LioTheme.Spacing.xs))
            : AnyLayout(HStackLayout(spacing: LioTheme.Spacing.xs))
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(LioV4FocusCopy.disambiguationPromptTitle(prompt.reason, language: language))
                .font(.caption.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)

            buttonLayout {
                disambiguationButton(prompt.firstOption, identifier: "lio.v4.disambiguate.first")
                disambiguationButton(prompt.secondOption, identifier: "lio.v4.disambiguate.second")
            }
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                .allowsHitTesting(false)
                .accessibilityHidden(true)
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.v4.disambiguate")
    }

    private func disambiguationButton(_ option: LioV4DisambiguationOption, identifier: String) -> some View {
        Button {
            controller.selectDisambiguationOption(option)
        } label: {
            Text(LioV4FocusCopy.disambiguationOptionLabel(option, language: language))
                .font(.subheadline.weight(.medium))
                .foregroundStyle(LioTheme.ink)
                .lineLimit(typeSize.isAccessibilitySize ? nil : 2)
                .minimumScaleFactor(0.8)
                .allowsTightening(true)
                .fixedSize(horizontal: false, vertical: true)
                .multilineTextAlignment(.center)
                .padding(.horizontal, 10)
                .padding(.vertical, 8)
                .frame(maxWidth: .infinity, minHeight: 44)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier(identifier)
    }
}

/// PR-B background aurora occlusion lease for FocusV4 modal sheets (P2-1).
/// Acquires an async coalesced token on appear and releases on disappear/deinit so the root aurora
/// never ticks behind full-screen or modal overlays.
struct LioV4BackgroundOcclusionModifier: ViewModifier {
    @Environment(\.lioBackgroundPlayback) private var playback
    @State private var occlusionLease = LioBackgroundOcclusionLease()

    func body(content: Content) -> some View {
        content
            .onAppear {
                occlusionLease.set(playback: playback, occluding: true)
            }
            .onDisappear {
                occlusionLease.set(playback: playback, occluding: false)
            }
    }
}

extension View {
    func lioV4BackgroundOcclusion() -> some View {
        modifier(LioV4BackgroundOcclusionModifier())
    }
}

/// Top lightweight read-only archive capsule shown only when cross-trip/cross-year history is folded.
/// Opening an archived trip NEVER mutates active focus or restores old permissions (Case #17).
struct LioV4ArchivedHistoryCapsule: View, Equatable {
    let controller: LioV4FocusController
    let language: LioLanguage
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var showsArchiveSheet = false

    nonisolated static func == (lhs: Self, rhs: Self) -> Bool {
        ObjectIdentifier(lhs.controller) == ObjectIdentifier(rhs.controller)
            && lhs.language == rhs.language
    }

    var body: some View {
        let count = controller.archivedEpisodes.count
        if count > 0 {
            let label = HStack(spacing: 6) {
                Image(systemName: "clock.arrow.circlepath")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioGlassPalette.selected)
                    .accessibilityHidden(true)
                Text(LioV4FocusCopy.archivedCapsuleTitle(count: count, language: language))
                    .font(.caption.weight(.medium))
                    .foregroundStyle(LioTheme.ink)
                    .lineLimit(typeSize.isAccessibilitySize ? nil : 2)
                    .minimumScaleFactor(0.8)
                    .allowsTightening(true)
                    .fixedSize(horizontal: false, vertical: true)
                    .multilineTextAlignment(.leading)
                Image(systemName: "chevron.right")
                    .font(.caption2.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityHidden(true)
            }
            .padding(.horizontal, LioTheme.Spacing.sm)
            .padding(.vertical, typeSize.isAccessibilitySize ? LioTheme.Spacing.xs : 0)
            .frame(minHeight: 44)

            Button {
                showsArchiveSheet = true
            } label: {
                if typeSize.isAccessibilitySize {
                    label.lioFloatingSurface(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous), style: .clear)
                } else {
                    label.lioFloatingSurface(Capsule(), style: .clear)
                }
            }
            .buttonStyle(.plain)
            .accessibilityLabel(LioV4FocusCopy.archivedCapsuleTitle(count: count, language: language))
            .accessibilityHint(LioV4FocusCopy.archivedCapsuleAccessibilityHint(language))
            .accessibilityIdentifier("lio.v4.archive.capsule")
            .sheet(isPresented: $showsArchiveSheet) {
                LioV4ArchivedHistorySheet(controller: controller, language: language)
            }
        }
    }
}

struct LioV4ArchivedHistorySheet: View {
    let controller: LioV4FocusController
    let language: LioLanguage
    @Environment(\.dismiss) private var dismiss
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        let headerLayout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: 2))
            : AnyLayout(HStackLayout(alignment: .firstTextBaseline, spacing: 8))
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                    Text(LioV4FocusCopy.archiveReadOnlyNotice(language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.v4.archive.notice")

                    ForEach(controller.archivedEpisodes) { episode in
                        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                            headerLayout {
                                Text(episode.title)
                                    .font(.headline)
                                    .foregroundStyle(LioTheme.ink)
                                    .fixedSize(horizontal: false, vertical: true)
                                if !typeSize.isAccessibilitySize {
                                    Spacer(minLength: 8)
                                }
                                Text(episode.dateRangeLabel)
                                    .font(.caption)
                                    .foregroundStyle(LioTheme.inkSecondary)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                            if !episode.cityLabels.isEmpty {
                                Text(episode.cityLabels.joined(separator: " · "))
                                    .font(.subheadline)
                                    .foregroundStyle(LioTheme.inkSecondary)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                            ForEach(episode.messages) { msg in
                                Text(msg.text)
                                    .font(.footnote)
                                    .foregroundStyle(LioTheme.ink)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                        .padding(LioTheme.Spacing.md)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
                        .overlay {
                            RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                                .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                                .allowsHitTesting(false)
                                .accessibilityHidden(true)
                        }
                        .accessibilityIdentifier("lio.v4.archive.episode.\(episode.id)")
                    }
                }
                .padding(LioTheme.Spacing.md)
            }
            .background(LioTheme.paper)
            .navigationTitle(LioV4FocusCopy.archivedCapsuleTitle(count: controller.archivedEpisodes.count, language: language))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(LioV4FocusCopy.closeTitle(language)) {
                        controller.closeArchivedEpisode()
                        dismiss()
                    }
                    .frame(minWidth: 44, minHeight: 44)
                    .accessibilityLabel(LioV4FocusCopy.closeTitle(language))
                    .accessibilityIdentifier("lio.v4.archive.close")
                }
            }
        }
        .lioV4BackgroundOcclusion()
    }
}
#endif
