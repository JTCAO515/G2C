import Foundation

/// What the edit page (#3375) holds while the traveller changes it, and what that asks to be saved.
struct LioMeProfileDraft: Equatable {
    var name: String
    var year: Int?
    var month: Int?
    var help: Set<String>
    var ticked: Set<String>
    var other: String

    static let otherLimit = 60

    init(_ profile: LioMeProfile) {
        name = profile.preferredName ?? ""
        let birth = profile.birthYearMonth.flatMap(LioMeUnderstanding.birthComponents)
        year = birth?.year
        month = birth?.month
        help = Set(profile.helpWith)
        ticked = Set(profile.needs)
        other = profile.needsOther ?? ""
    }

    private var trimmedName: String { name.trimmingCharacters(in: .whitespacesAndNewlines) }
    private var trimmedOther: String { other.trimmingCharacters(in: .whitespacesAndNewlines) }

    /// An empty name deletes it; otherwise it must be one the profile accepts. A birth month needs both halves.
    var valid: Bool {
        (trimmedName.isEmpty || LioMeUnderstanding.validName(name) != nil)
            && (year == nil) == (month == nil)
            && (!ticked.contains("other") || trimmedOther.unicodeScalars.count <= Self.otherLimit)
    }

    /// The profile as the traveller wants it, starting from what the page opened with. Codes this build does not know
    /// stay where they were.
    func wanted(from shown: LioMeProfile) -> LioMeProfile {
        let opened = LioMeProfileDraft(shown)
        var next = shown
        if name != opened.name { next.preferredName = trimmedName.isEmpty ? nil : trimmedName }
        if year != opened.year || month != opened.month {
            next.birthYearMonth = if let year, let month { String(format: "%04d-%02d", year, month) } else { nil }
        }
        func list(_ before: [String], _ now: Set<String>, order: [String]) -> [String] {
            before.filter(now.contains) + order.filter { now.contains($0) && !before.contains($0) }
        }
        next.helpWith = list(shown.helpWith, help, order: LioProfileHelp.allCases.map(\.rawValue))
        next.needs = list(shown.needs, ticked, order: LioProfileNeed.allCases.map(\.rawValue))
        if !ticked.contains("other") {
            next.needsOther = nil
        } else if other != opened.other {
            next.needsOther = trimmedOther.isEmpty ? nil : trimmedOther
        }
        return next
    }

    /// What saving would delete, in the words the page uses, for the question asked before it does.
    static func deletions(from shown: LioMeProfile, to wanted: LioMeProfile, language l: LioLanguage) -> [String] {
        var gone: [String] = []
        if shown.preferredName != nil, wanted.preferredName == nil { gone.append(l.text("Name", "称呼")) }
        if shown.birthYearMonth != nil, wanted.birthYearMonth == nil { gone.append(l.text("Birth month and year", "出生年月")) }
        for code in shown.helpWith where !wanted.helpWith.contains(code) {
            if let word = LioProfileHelp(rawValue: code) { gone.append(l.text(word.english, word.chinese)) }
        }
        for code in shown.needs where !wanted.needs.contains(code) && code != "other" {
            if let word = LioProfileNeed(rawValue: code) { gone.append(l.text(word.english, word.chinese)) }
        }
        if let words = shown.needsOther, wanted.needsOther == nil {
            gone.append(words)
        } else if shown.needs.contains("other"), !wanted.needs.contains("other"), shown.needsOther == nil {
            gone.append(l.text("Something else", "其他"))
        }
        return gone
    }
}

/// The draft and what it started from. It starts once, from the first profile the page is given, which may arrive
/// after the page is open; later reads do not touch what the traveller is editing.
struct LioMeEditSession: Equatable {
    private(set) var opened: LioMeProfile?
    var draft = LioMeProfileDraft(LioMeProfile())

    mutating func take(_ profile: LioMeProfile?) {
        guard opened == nil, let profile else { return }
        opened = profile
        draft = LioMeProfileDraft(profile)
    }

    var changed: Bool { opened.map { draft != LioMeProfileDraft($0) } ?? false }

    /// The profile service compares months in UTC and returns a generic 400 for future dates.
    func birthProblem(at now: Date, language: LioLanguage) -> String? {
        guard let year = draft.year, let month = draft.month else { return nil }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = .gmt
        let current = (calendar.component(.year, from: now), calendar.component(.month, from: now))
        guard (year, month) > current else { return nil }
        return language.text("Your birth month can’t be in the future.", "出生年月不能晚于本月。")
    }
}

extension LioMeProfileModel {
    fileprivate func unavailableMessage(_ language: LioLanguage) -> String {
        language.text("What you filled in isn’t available right now.", "暂时看不到你填的资料。")
    }

    func editFailureMessage(_ language: LioLanguage) -> String {
        guard editable else { return unavailableMessage(language) }
        if conflicted {
            return language.text("Your profile changed elsewhere. Nothing was saved. Close and reopen the editor to review the latest details.",
                                 "资料已在别处更改，本次没有保存。请关闭并重新打开编辑页，核对最新资料。")
        }
        if let age = refusedUnderAge {
            return language.text("Go2China is for travellers aged \(age) and over. Nothing was changed.",
                                 "Go2China 面向 \(age) 周岁及以上的用户。没有改动任何内容。")
        }
        return language.text("Couldn’t confirm that your changes were saved. Try again.", "暂时无法确认是否已保存，请再试一次。")
    }
}

#if os(iOS)
import SwiftUI

/// Edit what the traveller filled in (#3375), opened from the "What Lio knows about you" card. Saved memories are
/// changed on their own page.
struct LioMeEditPage: View {
    let language: LioLanguage
    let model: LioMeProfileModel
    /// Opens the memory page after this one closes; nil where the host has none.
    let openMemories: (@MainActor () -> Void)?
    @State private var session = LioMeEditSession()
    @State private var deleting: (shown: LioMeProfile, wanted: LioMeProfile, labels: [String])?
    @State private var problem: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            Form {
                if model.editable, session.opened != nil {
                    nameSection
                    birthSection
                    helpSection
                    tickSection
                } else {
                    Section {
                        Text(model.unavailableMessage(language))
                            .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                            .frame(minHeight: 44)
                            .accessibilityIdentifier("lio.me.edit.unavailable")
                    }
                    .lioRow()
                }
                if let openMemories {
                    Section {
                        Button(language.text("Change, pause or delete memories", "修改、停用或删除记忆")) {
                            dismiss()
                            openMemories()
                        }
                        .frame(minHeight: 44)
                        .disabled(model.saving || session.changed)
                        .accessibilityIdentifier("lio.me.edit.memories")
                    } header: {
                        header(language.text("What Lio remembers", "Lio 记住的"))
                    }
                    .lioRow()
                }
            }
            .lioPage()
            .scrollDismissesKeyboard(.interactively)
            .disabled(model.saving)
            .navigationTitle(language.text("Edit", "编辑"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(language.text("Cancel", "取消")) { dismiss() }.disabled(model.saving)
                }
                if model.editable, session.opened != nil {
                    ToolbarItem(placement: .confirmationAction) {
                        Button(language.text("Save", "保存")) { askOrSave() }
                            .disabled(model.saving || !session.draft.valid)
                            .accessibilityIdentifier("lio.me.edit.save")
                    }
                }
            }
            .alert(problem ?? "", isPresented: Binding(get: { problem != nil }, set: { if !$0 { problem = nil } })) {
                Button(language.text("OK", "好"), role: .cancel) {}
            }
            .alert(language.text("Save and delete these?", "保存并删除这些？"),
                   isPresented: Binding(get: { deleting != nil }, set: { if !$0 { deleting = nil } }),
                   presenting: deleting) { pending in
                Button(language.text("Save and delete", "保存并删除"), role: .destructive) {
                    save(from: pending.shown, to: pending.wanted)
                }
                Button(language.text("Cancel", "取消"), role: .cancel) {}
            } message: { pending in
                Text(verbatim: pending.labels.joined(separator: language == .chinese ? "、" : ", "))
            }
        }
        .tint(LioTheme.vermilion)
        .interactiveDismissDisabled(model.saving || session.changed)
        .onChange(of: model.profile, initial: true) { _, profile in
            if let shown = session.opened, !model.isCurrent(shown) { dismiss(); return }
            session.take(profile)
        }
    }

    private var nameSection: some View {
        Section {
            TextField(language.text("Name or nickname", "名字或昵称"), text: $session.draft.name)
                .frame(minHeight: 44)
                .accessibilityIdentifier("lio.me.edit.name")
        } header: {
            header(language.text("What should Lio call you?", "Lio 该怎么称呼你？"))
        } footer: {
            Text(language.text("1 to 30 characters. Leave it empty to delete it; we’ll ask you again the next time you open the app.",
                               "1–30 字。清空就是删除，下次打开 App 时会再问你。"))
        }
        .lioRow()
    }

    private var years: [Int] {
        Array((1900...Calendar(identifier: .gregorian).component(.year, from: .now)).reversed())
    }

    private var birthSection: some View {
        Section {
            Picker(language.text("Year", "年"), selection: $session.draft.year) {
                Text(language.text("Not set", "未填")).tag(Int?.none)
                ForEach(years, id: \.self) { Text(verbatim: String($0)).tag(Int?.some($0)) }
            }
            .accessibilityIdentifier("lio.me.edit.year")
            Picker(language.text("Month", "月"), selection: $session.draft.month) {
                Text(language.text("Not set", "未填")).tag(Int?.none)
                ForEach(1...12, id: \.self) { Text(verbatim: String($0)).tag(Int?.some($0)) }
            }
            .accessibilityIdentifier("lio.me.edit.month")
        } header: {
            header(language.text("Your birth month and year", "你的出生年月"))
        } footer: {
            Text(language.text("Only the month and year are kept. Set both to “Not set” to delete it.",
                               "只保存年和月。两项都选「未填」就是删除。"))
        }
        .lioRow()
    }

    private var helpSection: some View {
        Section {
            LioChipFlow(spacing: LioTheme.Spacing.xs) {
                ForEach(LioProfileHelp.allCases, id: \.self) { item in
                    chip(language.text(item.english, item.chinese), id: item.rawValue,
                         on: session.draft.help.contains(item.rawValue)) { session.draft.help.formSymmetricDifference([item.rawValue]) }
                }
            }
            .padding(.vertical, 4)
        } header: {
            header(language.text("What do you most often need help with?", "你最常需要哪些帮助？"))
        }
        .lioRow()
    }

    private var tickSection: some View {
        Section {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                // The setup step's own words: what a tick agrees to, under the consent text version that is sent.
                Text(verbatim: language.text(LioProfileSetupCopy.needsConsentEnglish, LioProfileSetupCopy.needsConsentChinese))
                    .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.me.edit.consent")
                Text(verbatim: language.text(LioProfileSetupCopy.notUsedInAnswersEnglish, LioProfileSetupCopy.notUsedInAnswersChinese))
                    .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                LioChipFlow(spacing: LioTheme.Spacing.xs) {
                    ForEach(LioProfileNeed.allCases, id: \.self) { item in
                        chip(language.text(item.english, item.chinese), id: item.rawValue,
                             on: session.draft.ticked.contains(item.rawValue)) { session.draft.ticked.formSymmetricDifference([item.rawValue]) }
                    }
                }
                if session.draft.ticked.contains("other") {
                    TextField(language.text("One line, optional", "一句话，选填"), text: $session.draft.other)
                        .frame(minHeight: 44)
                        .padding(.horizontal, LioTheme.Spacing.sm)
                        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                        .accessibilityIdentifier("lio.me.edit.other")
                    if session.draft.other.unicodeScalars.count > LioMeProfileDraft.otherLimit {
                        Text(language.text("Up to 60 characters.", "最多 60 个字。"))
                            .font(.footnote).foregroundStyle(LioTheme.vermilion)
                    }
                }
            }
            .padding(.vertical, 4)
        } header: {
            header(language.text("Anything to note in your profile?", "有什么需要记在你的资料里？"))
        }
        .lioRow()
    }

    private func chip(_ title: String, id: String, on: Bool, toggle: @escaping () -> Void) -> some View {
        Button(action: toggle) {
            Text(verbatim: title)
                .font(.subheadline.weight(.medium))
                .foregroundStyle(on ? LioTheme.onVermilion : LioTheme.ink)
                .padding(.horizontal, LioTheme.Spacing.sm)
                .padding(.vertical, LioTheme.Spacing.xs)
                .frame(minHeight: 44)
                .background(on ? LioTheme.vermilion : LioTheme.surfaceSunken,
                            in: RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        }
        .buttonStyle(.borderless)
        .accessibilityAddTraits(on ? .isSelected : [])
        .accessibilityIdentifier("lio.me.edit.choice.\(id)")
    }

    private func header(_ text: String) -> some View {
        Text(text).font(.subheadline.weight(.semibold)).foregroundStyle(LioTheme.ink).textCase(nil)
            .accessibilityAddTraits(.isHeader)
    }

    private func askOrSave() {
        guard let shown = session.opened else { return }
        let wanted = session.draft.wanted(from: shown)
        if wanted.birthYearMonth != shown.birthYearMonth, let message = session.birthProblem(at: .now, language: language) {
            problem = message
            return
        }
        let gone = LioMeProfileDraft.deletions(from: shown, to: wanted, language: language)
        if gone.isEmpty { save(from: shown, to: wanted) } else { deleting = (shown, wanted, gone) }
    }

    private func save(from shown: LioMeProfile, to wanted: LioMeProfile) {
        guard wanted != shown else { dismiss(); return }
        Task {
            if await model.saveEdits(from: shown, to: wanted) {
                dismiss()
            } else if model.shouldReportFailure(for: shown) {
                problem = model.editFailureMessage(language)
            }
        }
    }
}
#endif
