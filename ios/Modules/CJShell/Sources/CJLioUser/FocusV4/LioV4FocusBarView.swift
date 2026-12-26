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

    nonisolated static func == (lhs: Self, rhs: Self) -> Bool {
        ObjectIdentifier(lhs.controller) == ObjectIdentifier(rhs.controller)
            && lhs.language == rhs.language
    }

    var body: some View {
        let frame = controller.activeFrame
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

    private func focusCapsule(frame: LioV4FocusFrame, basisExpanded: Bool) -> some View {
        HStack(spacing: LioTheme.Spacing.xxs) {
            HStack(spacing: 6) {
                Image(systemName: LioV4FocusCopy.modeSymbol(for: frame.mode))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioGlassPalette.selected)
                    .accessibilityHidden(true)
                Text(LioV4FocusCopy.capsuleTitle(for: frame, language: language))
                    .font(.subheadline.weight(.medium))
                    .foregroundStyle(LioTheme.ink)
                    .lineLimit(1)
                    .truncationMode(.tail)
                    .environment(\.locale, language.locale)
            }
            .padding(.leading, LioTheme.Spacing.sm)
            .accessibilityIdentifier("lio.v4.focus.label")

            if !frame.basis.isEmpty {
                Button {
                    controller.toggleBasisExpanded()
                } label: {
                    HStack(spacing: 3) {
                        Text(LioV4FocusCopy.basisButtonTitle(language))
                            .font(.caption.weight(.semibold))
                        Image(systemName: basisExpanded ? "chevron.up" : "chevron.down")
                            .font(.caption2.weight(.semibold))
                            .accessibilityHidden(true)
                    }
                    .foregroundStyle(LioGlassPalette.selected)
                    .padding(.horizontal, 8)
                    .frame(minHeight: 44)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.v4.focus.basis.toggle")
            }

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
            .accessibilityIdentifier("lio.v4.focus.detach")
        }
        .frame(minHeight: 44)
        .lioFloatingSurface(Capsule(), style: .clear)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.v4.focus.capsule")
    }

    private func basisDisclosure(frame: LioV4FocusFrame) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            if let dateLabel = frame.basis.tripDateLabel {
                HStack(spacing: 6) {
                    Text(LioV4FocusCopy.basisDateLabel(language))
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                    Text(dateLabel)
                        .font(.caption)
                        .foregroundStyle(LioTheme.ink)
                }
            }
            if let objectLabel = frame.basis.objectLabel {
                HStack(spacing: 6) {
                    Text(LioV4FocusCopy.basisTargetLabel(language))
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                    Text(objectLabel)
                        .font(.caption)
                        .foregroundStyle(LioTheme.ink)
                }
            }
            if frame.basis.copiedPaceOnly {
                Text(LioV4FocusCopy.basisPaceCopiedOnlyNotice(language))
                    .font(.caption)
                    .foregroundStyle(LioTheme.ink)
            }
            if !frame.basis.preferenceCategories.isEmpty {
                HStack(spacing: 6) {
                    ForEach(frame.basis.preferenceCategories, id: \.self) { category in
                        Text(LioV4FocusCopy.preferenceCategoryLabel(category, language: language))
                            .font(.caption2.weight(.medium))
                            .foregroundStyle(LioTheme.ink)
                            .padding(.horizontal, 8)
                            .padding(.vertical, 4)
                            .background(LioTheme.surfaceSunken, in: Capsule())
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
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(LioV4FocusCopy.disambiguationPromptTitle(prompt.reason, language: language))
                .font(.caption.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)

            HStack(spacing: LioTheme.Spacing.xs) {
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
                .lineLimit(2)
                .multilineTextAlignment(.center)
                .frame(maxWidth: .infinity, minHeight: 44)
                .padding(.horizontal, 10)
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
    @State private var showsArchiveSheet = false

    nonisolated static func == (lhs: Self, rhs: Self) -> Bool {
        ObjectIdentifier(lhs.controller) == ObjectIdentifier(rhs.controller)
            && lhs.language == rhs.language
    }

    var body: some View {
        let count = controller.archivedEpisodes.count
        if count > 0 {
            Button {
                showsArchiveSheet = true
            } label: {
                HStack(spacing: 6) {
                    Image(systemName: "clock.arrow.circlepath")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioGlassPalette.selected)
                        .accessibilityHidden(true)
                    Text(LioV4FocusCopy.archivedCapsuleTitle(count: count, language: language))
                        .font(.caption.weight(.medium))
                        .foregroundStyle(LioTheme.ink)
                        .lineLimit(1)
                    Image(systemName: "chevron.right")
                        .font(.caption2.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityHidden(true)
                }
                .padding(.horizontal, LioTheme.Spacing.sm)
                .frame(minHeight: 44)
                .lioFloatingSurface(Capsule(), style: .clear)
            }
            .buttonStyle(.plain)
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

    var body: some View {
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
                            HStack {
                                Text(episode.title)
                                    .font(.headline)
                                    .foregroundStyle(LioTheme.ink)
                                Spacer(minLength: 8)
                                Text(episode.dateRangeLabel)
                                    .font(.caption)
                                    .foregroundStyle(LioTheme.inkSecondary)
                            }
                            if !episode.cityLabels.isEmpty {
                                Text(episode.cityLabels.joined(separator: " · "))
                                    .font(.subheadline)
                                    .foregroundStyle(LioTheme.inkSecondary)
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
                    .frame(minHeight: 44)
                    .accessibilityIdentifier("lio.v4.archive.close")
                }
            }
        }
        .lioV4BackgroundOcclusion()
    }
}
#endif
