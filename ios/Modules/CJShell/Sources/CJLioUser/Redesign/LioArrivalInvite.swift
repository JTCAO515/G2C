import Foundation

/// Only the composer owns the code. Reopening the composer creates a fresh draft.
struct LioArrivalInviteDraft {
    var code = ""

    var renderableCode: String? {
        code.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? nil : code
    }
}

#if os(iOS)
import SwiftUI

extension LioTheme.Share {
    static let arrivalPortrait: CGFloat = 160
    static let arrivalSealScale: CGFloat = 1.75
    static let arrivalColumn: CGFloat = 234
    static let arrivalCodeHeight: CGFloat = 112
    static let arrivalCodeRadius: CGFloat = 16
    static let arrivalCodeInset: CGFloat = 28
    static let arrivalTitle = Font.system(size: 60, weight: .semibold, design: .serif)
    static let arrivalCode = Font.system(size: 40, weight: .semibold, design: .monospaced)
}

struct LioArrivalInviteEntry: View {
    let language: LioLanguage
    /// The rebuilt Me's invite page labels the row itself, English over Chinese.
    var title: (en: String, zh: String)?
    /// Off by default (G2C_RD_POSTCARD_ENABLED): the old card stays until the postcard is switched on.
    var postcard = LioRedesignFlags.current[.postcard]
    /// Shown when embedded outside a `List` (e.g. `LioSettingsGroupCard`), matching `LioMeView.row`.
    var trailingChevron = false

    var body: some View {
        NavigationLink {
            if postcard {
                LioPostcardComposer(language: language)
            } else {
                LioArrivalInviteComposer(language: language)
            }
        } label: {
            // #2683: the same icon well as the other Me rows.
            HStack(spacing: 12) {
                LioMeRowIcon("envelope")
                Group {
                    if postcard {
                        if title != nil {
                            LioMeBilingual(language, "Make a postcard", "制作明信片")
                        } else {
                            Text(language.text("Make a postcard", "制作明信片")).lioTypeface(.body)
                        }
                    } else if let title {
                        LioMeBilingual(language, title.en, title.zh)
                    } else {
                        Text(LioArrivalInviteCopy.title(language)).lioTypeface(.body)
                    }
                }
                .foregroundStyle(LioTheme.ink)
                .multilineTextAlignment(.leading)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
                if trailingChevron {
                    Image(systemName: "chevron.forward")
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityHidden(true)
                }
            }
            .padding(.vertical, 4)
            .frame(maxWidth: .infinity, minHeight: 52, alignment: .leading)
            .contentShape(Rectangle())
        }
        .accessibilityIdentifier(title == nil ? "lio.me.invite" : "lio.me.invite.card")
    }
}

struct LioArrivalInviteArtwork: View {
    let language: LioLanguage
    let code: String?

    var body: some View {
        HStack(spacing: LioTheme.Share.gap) {
            VStack(alignment: .leading, spacing: LioTheme.Share.gap) {
                Text(verbatim: LioArrivalInviteCopy.heading)
                    .font(LioTheme.Share.Role.caption.font)
                    .tracking(LioTheme.Share.labelTracking)
                    .foregroundStyle(LioTheme.inkSecondary)
                Text(verbatim: LioArrivalInviteCopy.greeting(language))
                    .font(LioTheme.Share.arrivalTitle)
                    .fixedSize(horizontal: false, vertical: true)
                VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                    Text(verbatim: LioArrivalInviteCopy.code(language))
                        .font(LioTheme.Share.Role.caption.font)
                        .foregroundStyle(LioTheme.inkSecondary)
                    Text(verbatim: code ?? "—")
                        .font(LioTheme.Share.arrivalCode)
                        .lineLimit(3)
                        .minimumScaleFactor(0.5)
                }
                .padding(LioTheme.Share.arrivalCodeInset)
                .frame(maxWidth: .infinity, minHeight: LioTheme.Share.arrivalCodeHeight, alignment: .leading)
                .lioCard(.rect(cornerRadius: LioTheme.Share.arrivalCodeRadius))
            }
            VStack(spacing: LioTheme.Share.gap) {
                LioPortrait(size: LioTheme.Share.arrivalPortrait)
                LioSeal(LioArrivalInviteCopy.seal.zh, sub: LioArrivalInviteCopy.seal.en, style: .outline,
                        accessibilityLabel: language.text(LioArrivalInviteCopy.seal.en, LioArrivalInviteCopy.seal.zh))
                    .scaleEffect(LioTheme.Share.arrivalSealScale)
                    .padding(.vertical, LioTheme.Spacing.md)
            }
            .frame(width: LioTheme.Share.arrivalColumn)
        }
        .padding(LioTheme.Share.inset)
        .frame(width: LioTheme.Share.arrival.width, height: LioTheme.Share.arrival.height)
        .foregroundStyle(LioTheme.ink)
        .background(LioTheme.paper)
        .clipped()
    }
}

private struct LioArrivalInviteComposer: View {
    let language: LioLanguage
    @Environment(\.colorScheme) private var colorScheme
    @FocusState private var codeFocused: Bool
    @State private var draft = LioArrivalInviteDraft()
    @State private var shared: LioSharedImage?
    @State private var renderFailed = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                TextField(LioArrivalInviteCopy.paste(language), text: $draft.code)
                    .lioTypeface(.body)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .focused($codeFocused)
                    .submitLabel(.done)
                    .onSubmit { codeFocused = false }
                    .padding(.horizontal, LioTheme.Spacing.sm)
                    .frame(minHeight: 44)
                    .lioCard(.rect(cornerRadius: LioTheme.Radius.small))
                    .accessibilityIdentifier("lio.invite.code")

                preview

                Button(LioArrivalInviteCopy.share(language), action: share)
                    .buttonStyle(LioPrimaryButtonStyle())
                    .disabled(draft.renderableCode == nil)
                    .accessibilityIdentifier("lio.invite.share")

                if renderFailed {
                    Text(LioArrivalInviteCopy.failure(language))
                        .lioTypeface(.secondary)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
            }
            .padding(LioTheme.Spacing.gutter)
        }
        .scrollDismissesKeyboard(.interactively)
        .background(LioTheme.paper)
        .navigationTitle(LioArrivalInviteCopy.title(language))
        .navigationBarTitleDisplayMode(.inline)
        .sheet(item: $shared) { LioShareSheet($0).ignoresSafeArea() }
    }

    private var preview: some View {
        let pixels = LioTheme.Share.arrival
        return GeometryReader { proxy in
            LioArrivalInviteArtwork(language: language, code: draft.renderableCode)
                .environment(\.dynamicTypeSize, .large)
                .scaleEffect(proxy.size.width / pixels.width, anchor: .topLeading)
                .frame(width: proxy.size.width, height: proxy.size.height, alignment: .topLeading)
        }
        .aspectRatio(pixels.width / pixels.height, contentMode: .fit)
        .clipShape(.rect(cornerRadius: LioTheme.Radius.hero))
        .overlay { RoundedRectangle(cornerRadius: LioTheme.Radius.hero).strokeBorder(LioTheme.hairline) }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(LioArrivalInviteCopy.preview(language))
        .accessibilityIdentifier("lio.invite.preview")
    }

    private func share() {
        guard let code = draft.renderableCode else { return }
        let artwork = LioArrivalInviteArtwork(language: language, code: code)
        guard let image = LioShareRenderer.render(artwork, pixels: LioTheme.Share.arrival, colorScheme: colorScheme) else {
            renderFailed = true
            return
        }
        renderFailed = false
        shared = LioSharedImage(image)
    }
}
#endif
