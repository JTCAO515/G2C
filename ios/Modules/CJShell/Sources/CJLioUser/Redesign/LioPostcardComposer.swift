#if os(iOS)
import SwiftUI
#if os(iOS)
import UIKit
#endif

struct LioPostcardComposer: View {
    let language: LioLanguage
    @State private var art = PostcardStampArt()
    @State private var session = PostcardSession()
    @State private var qr: CGImage?

    var body: some View {
        ScrollView {
            PostcardForm(language: language, art: art, session: $session, qr: qr)
                .padding(16)
        }
        .scrollDismissesKeyboard(.interactively)
        .navigationTitle(language.text("Make a postcard", "制作明信片"))
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
        .onChange(of: language, initial: true) {
            qr = PostcardDestination.current.qr()
            let draft = session.draft
            session.update(draft, language: language, art: art.image(for: draft.stamp), qr: qr)
        }
        .sheet(item: $session.sheet) { item in
            LioShareSheet(LioSharedImage(item.image)) { _, failed in
                session.finish(failed ? .failed : .cancel)
            }
            .ignoresSafeArea()
        }
    }
}

struct PostcardForm: View {
    let language: LioLanguage
    let art: PostcardStampArt
    @Binding var session: PostcardSession
    let qr: CGImage?
    @Environment(\.dynamicTypeSize) private var typeSize
    @FocusState private var focused: Field?
    private enum Field { case signature, code }

    var draft: Binding<PostcardDraft> {
        Binding(get: { session.draft }, set: { next in
            session.update(next, language: language, art: art.image(for: next.stamp), qr: qr)
        })
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            if let image = session.preview {
                Image(decorative: image, scale: 1).resizable().scaledToFit()
                    .clipShape(RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel(language.text("Postcard preview", "明信片预览"))
                    .accessibilityValue(session.draft.message.lines(language).0)
                    .accessibilityIdentifier("lio.invite.preview")
            }
            Text(language.text("Stamp", "邮票")).font(.headline)
            if typeSize.isAccessibilitySize {
                stampList
            } else {
                stampRow(width: 112)
            }
            Picker(language.text("Message", "文字模板"), selection: draft.message) {
                ForEach(PostcardMessage.allCases, id: \.self) { message in
                    Text(message.lines(language).0).tag(message)
                }
            }
            .pickerStyle(.menu)
            .tint(.primary)
            .frame(minHeight: 44)
            .accessibilityIdentifier("lio.invite.template")
            Text(language.text("Signature (optional)", "署名（选填）")).font(.headline)
            TextField(language.text("Leave blank to omit", "留空则不署名"), text: draft.signature)
                .focused($focused, equals: .signature)
                .onSubmit { focused = .code }
                .frame(minHeight: 44)
                .accessibilityIdentifier("lio.invite.signature")
            Text(language.text("Invitation code", "邀请码")).font(.headline)
            TextField(LioArrivalInviteCopy.paste(language), text: draft.code)
                #if os(iOS)
                .textInputAutocapitalization(.never)
                #endif
                .focused($focused, equals: .code)
                .submitLabel(.done)
                .onSubmit { focused = nil }
                .frame(minHeight: 44)
                .accessibilityIdentifier("lio.invite.code")
            Text(language.text("Your signature and code appear on the image. Never use your sign-in code.",
                               "署名和邀请码会印在图上。请勿填写自己的登录码。"))
                .font(.footnote).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            if let error = session.problem {
                Text(error.notice(language)).foregroundStyle(.red)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.invite.error")
            }
            Button {
                focused = nil
                session.present()
            } label: {
                Label(language.text("Share postcard", "分享明信片"), systemImage: "square.and.arrow.up")
                    .frame(maxWidth: .infinity, minHeight: 44)
            }
            .buttonStyle(.borderedProminent)
            .disabled(!session.canShare)
            .accessibilityIdentifier("lio.invite.share")
        }
        .tint(Color(red: 0.06, green: 0.43, blue: 0.41))
        .textFieldStyle(.roundedBorder)
        .autocorrectionDisabled()
    }

    /// Large text: one stamp per line. A fixed-size thumbnail on the left, both names on the right.
    private var stampList: some View {
        LazyVStack(spacing: 8) {
            ForEach(PostcardStamp.allCases) { key in
                let selected = key == session.draft.stamp
                Button {
                    focused = nil
                    draft.stamp.wrappedValue = key
                } label: {
                    HStack(spacing: 12) {
                        if let image = art.image(for: key) {
                            Image(decorative: image, scale: 1).resizable().scaledToFit()
                                .frame(width: 96, height: 62)
                        } else {
                            Image(systemName: "exclamationmark.triangle").frame(width: 96, height: 62)
                        }
                        VStack(alignment: .leading, spacing: 2) {
                            // A name is one word: shrink it to fit the line rather than break it mid-word.
                            Text(key.name(language)).font(.body)
                                .lineLimit(1).minimumScaleFactor(0.5)
                            Text(key.label(language)).font(.footnote).foregroundStyle(.secondary)
                                .lineLimit(1).minimumScaleFactor(0.5)
                        }
                        .multilineTextAlignment(.leading)
                        Spacer(minLength: 0)
                    }
                    .padding(8)
                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    .background(.quaternary, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                    .overlay {
                        if selected {
                            RoundedRectangle(cornerRadius: LioTheme.Radius.small).strokeBorder(.tint, lineWidth: 2)
                        }
                    }
                }
                .buttonStyle(.plain)
                .accessibilityLabel(key.name(language))
                .accessibilityAddTraits(selected ? .isSelected : [])
                .accessibilityIdentifier("lio.invite.stamp." + key.id)
            }
        }
    }

    /// Lio and every Metro city, side by side. Swipe along the row; each stamp is made when it first shows.
    private func stampRow(width: CGFloat) -> some View {
        ScrollView(.horizontal, showsIndicators: false) {
            LazyHStack(spacing: 8) {
                ForEach(PostcardStamp.allCases) { key in
                    let selected = key == session.draft.stamp
                    Button {
                        focused = nil
                        draft.stamp.wrappedValue = key
                    } label: {
                        VStack(spacing: 6) {
                            if let image = art.image(for: key) {
                                Image(decorative: image, scale: 1).resizable().scaledToFit()
                            } else {
                                Image(systemName: "exclamationmark.triangle")
                            }
                            Text(key.name(language)).font(.caption).lineLimit(1).minimumScaleFactor(0.8)
                        }
                        .padding(5)
                        .frame(width: width, alignment: .center)
                        .frame(minHeight: 44)
                        .background(.quaternary, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                        .overlay {
                            if selected {
                                RoundedRectangle(cornerRadius: LioTheme.Radius.small).strokeBorder(.tint, lineWidth: 2)
                            }
                        }
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(key.name(language))
                    .accessibilityAddTraits(selected ? .isSelected : [])
                    .accessibilityIdentifier("lio.invite.stamp." + key.id)
                }
            }
        }
    }
}
#endif
