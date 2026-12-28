#if os(iOS)
import SwiftUI

extension View {
    /// Shows the setup steps over this view while the signed-in account's profile lacks a name or a birth month
    /// (build 101, #1883). `client` is nil while the build switch is off. `presenting` follows whether they are up, for
    /// the host's emergency-help button.
    /// `accountDeletion` is the host's own "Delete account" page: the steps cover the menu it is otherwise reached from.
    public func lioProfileSetup(client: LioProfileSetupClient?, avatar: LioAvatarClient? = nil, ready: Bool,
                                presenting: Binding<Bool>,
                                signOut: @escaping @MainActor () -> Void,
                                accountDeletion: @escaping @MainActor () -> AnyView) -> some View {
        modifier(LioProfileSetupHost(client: client, avatar: avatar, ready: ready, presenting: presenting, signOut: signOut,
                                     accountDeletion: accountDeletion))
    }
}

private struct LioProfileSetupHost: ViewModifier {
    let client: LioProfileSetupClient?
    let avatar: LioAvatarClient?
    let ready: Bool
    @Binding var presenting: Bool
    let signOut: @MainActor () -> Void
    let accountDeletion: @MainActor () -> AnyView
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var model = LioProfileSetupModel()

    private struct Session: Equatable {
        let owner: LioProfileSetupClient.Owner?
        let avatar: UUID?
    }

    func body(content: Content) -> some View {
        let notice = ready && avatar?.owner == client?.owner ? model.avatarNotice(for: client?.owner) : nil
        content
            .environment(model.avatarModel)
            .accessibilityHidden(model.isPresenting)
            .overlay {
                if let step = model.step {
                    LioProfileSetupView(model: model, step: step, signOut: signOut, accountDeletion: accountDeletion)
                        .transition(.opacity)
                }
            }
            .alert("Avatar · 头像", isPresented: Binding(
                get: { notice != nil },
                set: { if !$0 { model.avatarNotice = nil } }
            ), presenting: notice) { _ in
                Button("OK · 好", role: .cancel) {}
            } message: { notice in
                Text(verbatim: notice.text(.english) + "\n" + notice.text(.chinese))
            }
            .animation(LioTheme.Motion.animation(.easeOut(duration: 0.2), reduceMotion: reduceMotion), value: model.step)
            .task(id: ready ? Session(owner: client?.owner, avatar: avatar?.sessionID) : nil) {
                guard ready else { return }
                await model.check(with: client, avatars: avatar)
            }
            .onChange(of: model.isPresenting, initial: true) { _, up in presenting = up }
            .onDisappear { presenting = false }
    }
}

/// One line of English with the same line in Chinese under it (#2136 bilingual layout for these steps).
private struct LioBilingual: View {
    let english: String
    let chinese: String
    var font: Font = .body
    var secondaryFont: Font = .subheadline
    var color: Color = LioTheme.ink
    var secondaryColor: Color = LioTheme.inkSecondary
    var alignment: HorizontalAlignment = .leading

    var body: some View {
        VStack(alignment: alignment, spacing: 2) {
            Text(verbatim: english).font(font).foregroundStyle(color)
            Text(verbatim: chinese).font(secondaryFont).foregroundStyle(secondaryColor)
                .environment(\.locale, Locale(identifier: "zh-Hans"))
        }
        .multilineTextAlignment(alignment == .center ? .center : .leading)
        .fixedSize(horizontal: false, vertical: true)
    }
}

struct LioProfileSetupView: View {
    @Bindable var model: LioProfileSetupModel
    let step: LioProfileSetupModel.Step
    let signOut: @MainActor () -> Void
    let accountDeletion: @MainActor () -> AnyView
    @State private var showsAccountDeletion = false
    @FocusState private var typing: Bool
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        VStack(spacing: 0) {
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.lg) {
                    header
                    switch step {
                    case .name: nameStep
                    case .birth: birthStep
                    case .help: helpStep
                    }
                    if typeSize.isAccessibilitySize { paddedFooter }
                }
                .padding(.horizontal, LioTheme.Spacing.lg)
                // Room for the host's emergency-help button in the top corner.
                .padding(.top, 64)
                .padding(.bottom, LioTheme.Spacing.lg)
            }
            .scrollDismissesKeyboard(.interactively)
            .id(typeSize.isAccessibilitySize ? step.rawValue : 0)
            if !typeSize.isAccessibilitySize {
                paddedFooter.padding(.horizontal, LioTheme.Spacing.lg)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(LioTheme.paper.ignoresSafeArea())
        .sheet(isPresented: $showsAccountDeletion) {
            NavigationStack {
                accountDeletion()
                    .toolbar {
                        ToolbarItem(placement: .cancellationAction) {
                            Button { showsAccountDeletion = false } label: { Text(verbatim: "Close · 关闭") }
                        }
                    }
            }
        }
        .accessibilityAddTraits(.isModal)
        .accessibilityIdentifier("lio.profileSetup.\(step.rawValue)")
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(verbatim: "\(step.rawValue) / 3")
                .font(.footnote.weight(.semibold).monospacedDigit())
                .foregroundStyle(LioTheme.inkSecondary)
            switch step {
            case .name: title("What should Lio call you?", "Lio 该怎么称呼你？")
            case .birth: title("Your birth month and year", "你的出生年月")
            case .help: title("What do you most often need help with?", "你最常需要哪些帮助？")
            }
        }
    }

    private func title(_ english: String, _ chinese: String) -> some View {
        LioBilingual(english: english, chinese: chinese, font: LioTheme.display(.title).weight(.semibold),
                     secondaryFont: .title3, color: LioTheme.ink)
            .accessibilityAddTraits(.isHeader)
    }

    private var nameStep: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            TextField("", text: $model.name, prompt: Text(verbatim: "Name or nickname · 名字或昵称"))
                .font(.title3)
                .textContentType(.givenName)
                .submitLabel(.continue)
                .focused($typing)
                .onSubmit { Task { await model.advance() } }
                .padding(LioTheme.Spacing.md)
                .frame(minHeight: 56)
                .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                .overlay {
                    RoundedRectangle(cornerRadius: LioTheme.Radius.card)
                        .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                        .allowsHitTesting(false)
                }
                .accessibilityLabel(Text(verbatim: "What should Lio call you? Lio 该怎么称呼你？"))
                .accessibilityIdentifier("lio.profileSetup.name")
            LioBilingual(english: "Up to 30 characters. You can change it later in Me.",
                         chinese: "最多 30 个字，以后可以在「我的」里改。", font: .footnote, secondaryFont: .footnote,
                         color: LioTheme.inkSecondary)
            if model.avatarOffered {
                LioBilingual(english: "Pick an avatar, optional", chinese: "选一个头像，选填", font: .headline,
                             color: LioTheme.ink)
                    .padding(.top, LioTheme.Spacing.sm)
                    .accessibilityAddTraits(.isHeader)
                LioAvatarGrid(selected: model.avatar, label: { "\($0.english) \($0.chinese)" }) { preset in
                    typing = false
                    model.avatar = model.avatar == preset ? nil : preset
                }
                .disabled(model.busy)
            }
        }
    }

    private var birthStep: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            HStack(spacing: 0) {
                Picker(selection: $model.year) {
                    Text(verbatim: "Year 年").tag(Int?.none)
                    ForEach(Array((1900...currentYear).reversed()), id: \.self) { year in
                        Text(verbatim: String(year)).tag(Int?.some(year))
                    }
                } label: { Text(verbatim: "Year 年") }
                .pickerStyle(.wheel)
                .accessibilityIdentifier("lio.profileSetup.year")
                Picker(selection: $model.month) {
                    Text(verbatim: "Month 月").tag(Int?.none)
                    ForEach(1...12, id: \.self) { month in
                        Text(verbatim: "\(Self.months[month - 1]) \(month)月").tag(Int?.some(month))
                    }
                } label: { Text(verbatim: "Month 月") }
                .pickerStyle(.wheel)
                .accessibilityIdentifier("lio.profileSetup.month")
            }
            .frame(height: 180)
            .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card))
            .disabled(model.busy)
            .onChange(of: model.year) { model.birthChanged() }
            .onChange(of: model.month) { model.birthChanged() }
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                LioBilingual(english: "Why we ask", chinese: "为什么问", font: .subheadline.weight(.semibold),
                             secondaryFont: .subheadline.weight(.semibold))
                LioBilingual(english: LioProfileSetupCopy.birthReasonEnglish, chinese: LioProfileSetupCopy.birthReasonChinese,
                             font: .footnote, secondaryFont: .footnote, color: LioTheme.inkSecondary)
            }
            problem
        }
    }

    private var helpStep: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            LioBilingual(english: "Optional. Pick any.", chinese: "选填，可多选。", font: .subheadline,
                         color: LioTheme.inkSecondary)
            LioChipFlow(spacing: LioTheme.Spacing.xs) {
                ForEach(LioProfileHelp.allCases, id: \.self) { item in
                    chip(item.english, item.chinese, id: item.rawValue, on: model.help.contains(item)) {
                        model.help.formSymmetricDifference([item])
                    }
                }
            }
            LioBilingual(english: "Anything to note in your profile?", chinese: "有什么需要记在你的资料里？",
                         font: .headline, color: LioTheme.ink)
                .padding(.top, LioTheme.Spacing.xs)
                .accessibilityAddTraits(.isHeader)
            LioBilingual(english: LioProfileSetupCopy.needsConsentEnglish, chinese: LioProfileSetupCopy.needsConsentChinese,
                         font: .footnote, secondaryFont: .footnote, color: LioTheme.inkSecondary)
                .accessibilityIdentifier("lio.profileSetup.consent")
            LioBilingual(english: LioProfileSetupCopy.notUsedInAnswersEnglish,
                         chinese: LioProfileSetupCopy.notUsedInAnswersChinese,
                         font: .footnote, secondaryFont: .footnote, color: LioTheme.inkSecondary)
                .accessibilityIdentifier("lio.profileSetup.notUsedInAnswers")
            LioChipFlow(spacing: LioTheme.Spacing.xs) {
                ForEach(LioProfileNeed.allCases, id: \.self) { item in
                    chip(item.english, item.chinese, id: item.rawValue, on: model.needs.contains(item)) {
                        model.needs.formSymmetricDifference([item])
                    }
                }
            }
            if model.needs.contains(.other) {
                TextField("", text: $model.other, prompt: Text(verbatim: "One line, optional · 一句话，选填"))
                    .padding(LioTheme.Spacing.sm)
                    .frame(minHeight: 48)
                    .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                    .overlay {
                        RoundedRectangle(cornerRadius: LioTheme.Radius.card)
                            .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                            .allowsHitTesting(false)
                    }
                    .accessibilityLabel(Text(verbatim: "Something else 其他"))
                    .accessibilityIdentifier("lio.profileSetup.other")
            }
            problem
        }
        .disabled(model.busy)
    }

    private func chip(_ english: String, _ chinese: String, id: String, on: Bool,
                      toggle: @escaping () -> Void) -> some View {
        Button(action: toggle) {
            LioBilingual(english: english, chinese: chinese, font: .subheadline.weight(.medium), secondaryFont: .caption,
                         color: on ? LioTheme.onVermilion : LioTheme.ink,
                         secondaryColor: on ? LioTheme.onVermilion : LioTheme.inkSecondary)
                .padding(.horizontal, LioTheme.Spacing.sm)
                .padding(.vertical, LioTheme.Spacing.xs)
                .frame(minHeight: 44)
                .background(on ? LioTheme.vermilion : LioTheme.surface,
                            in: RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                .overlay {
                    RoundedRectangle(cornerRadius: LioTheme.Radius.card)
                        .stroke(on ? Color.clear : LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                        .allowsHitTesting(false)
                }
                .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(on ? .isSelected : [])
        .accessibilityIdentifier("lio.profileSetup.\(id)")
    }

    @ViewBuilder private var problem: some View {
        switch model.problem {
        case .underMinAge(let age):
            notice("Go2China is for adults aged \(age) and over, so we can’t continue. Nothing was saved. If you picked the wrong month or year, change it above.",
                   "Go2China 面向 \(age) 周岁及以上的成年人，所以暂时不能继续。刚才填的没有保存。如果年月选错了，改一下就好。")
        case .invalid:
            notice("That didn’t look right. Please check it and try again.", "填的内容有问题，请检查后再试。")
        case .unavailable:
            notice("We couldn’t save this just now. Check your connection and try again.", "暂时没能保存，请检查网络后再试。")
        case nil:
            EmptyView()
        }
    }

    private func notice(_ english: String, _ chinese: String) -> some View {
        LioBilingual(english: english, chinese: chinese, font: .footnote, secondaryFont: .footnote,
                     color: LioTheme.danger, secondaryColor: LioTheme.danger)
            .accessibilityIdentifier("lio.profileSetup.problem")
    }

    private var paddedFooter: some View {
        footer.padding(.vertical, LioTheme.Spacing.sm)
    }

    private var secondaryActions: AnyLayout {
        typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(spacing: LioTheme.Spacing.xs))
            : AnyLayout(HStackLayout())
    }

    @ViewBuilder private var footer: some View {
        VStack(spacing: LioTheme.Spacing.xs) {
            Button {
                typing = false
                Task { await model.advance() }
            } label: {
                if model.busy {
                    ProgressView()
                } else {
                    label(step == .help ? "Done" : "Continue", step == .help ? "完成" : "继续")
                }
            }
            .buttonStyle(LioPrimaryButtonStyle())
            .disabled(!model.canContinue)
            .accessibilityIdentifier("lio.profileSetup.continue")
            switch step {
            case .name:
                secondaryActions {
                    quiet("Sign out", "退出登录", id: "signOut") { signOut() }
                    deleteAccount
                }
            case .birth:
                secondaryActions {
                    quiet("Back", "上一步", id: "back") { model.back() }
                    if model.problem == .unavailable {
                        quiet("Maybe later", "以后再说", id: "later") { model.later() }
                    }
                }
                if model.problem != nil {
                    secondaryActions {
                        quiet("Sign out", "退出登录", id: "signOut") { signOut() }
                        deleteAccount
                    }
                }
            case .help:
                quiet("Maybe later", "以后再说", id: "later") { model.later() }
            }
        }
    }

    private var deleteAccount: some View {
        quiet("Delete account", "注销账号", id: "deleteAccount") {
            typing = false
            showsAccountDeletion = true
        }
    }

    private func label(_ english: String, _ chinese: String) -> some View {
        VStack(spacing: 0) {
            Text(verbatim: english).font(.headline)
            Text(verbatim: chinese).font(.caption)
        }
        .multilineTextAlignment(.center)
        .fixedSize(horizontal: false, vertical: true)
    }

    private func quiet(_ english: String, _ chinese: String, id: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            LioBilingual(english: english, chinese: chinese, font: .subheadline, secondaryFont: .caption,
                         color: LioTheme.inkSecondary, alignment: .center)
                .frame(maxWidth: .infinity, minHeight: 44)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .disabled(model.busy)
        .accessibilityIdentifier("lio.profileSetup.\(id)")
    }

    private var currentYear: Int { Calendar(identifier: .gregorian).component(.year, from: Date()) }
    private static let months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
}

#if DEBUG
/// `--lio-profile-setup-preview <1|2|3>` in a Debug simulator build: one step with made-up values and no server.
public struct LioProfileSetupPreview: View {
    @State private var model = LioProfileSetupModel()
    private let language: LioLanguage

    public init(language: LioLanguage, arguments: [String] = ProcessInfo.processInfo.arguments) {
        self.language = language
        let value = arguments.firstIndex(of: "--lio-profile-setup-preview")
            .flatMap { arguments.indices.contains($0 + 1) ? Int(arguments[$0 + 1]) : nil }
        let model = LioProfileSetupModel()
        model.preview(value.flatMap(LioProfileSetupModel.Step.init(rawValue:)) ?? .name)
        _model = State(initialValue: model)
    }

    public var body: some View {
        LioProfileSetupView(model: model, step: model.step ?? .name, signOut: {},
                            accountDeletion: { AnyView(EmptyView()) })
            .lioEmergencySupportFallback(language: language, enabled: true)
    }
}
#endif
#endif
