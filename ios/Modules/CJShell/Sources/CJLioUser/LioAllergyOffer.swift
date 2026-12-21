import Foundation

/// The allergy card the traveller confirms (JT 2026-12-18, "旅客确认式"). The server only offers: a card of kind
/// `allergy_offer` carries up to nine allergen keys and no words. The traveller ticks the closed list of nine
/// (`LioFoodAllergen`), taps Confirm, and only then does a card for the staff exist, written from the confirmed
/// names and JT's approved sentence (2026-12-16). Nothing the server or the traveller typed ever reaches that card.
///
/// Off unless the build turns it on: a card of this kind is left out of the answer while the switch is off.
enum LioAllergyOfferFeature {
    static let infoKey = "G2CAllergyOfferEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    static var enabledInBuild: Bool {
        if enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) { return true }
        #if DEBUG
        return ProcessInfo.processInfo.arguments.contains("--lio-allergy-offer")
        #else
        return false
        #endif
    }
}

/// What the offer card, the choosing page and the staff card say.
enum LioAllergyOfferCopy {
    /// JT-approved titles for the offer card, 2026-12-18.
    static func title(_ language: LioLanguage) -> String {
        language.text("Make an allergy card to show restaurant staff?", "要做一张给店员看的过敏卡吗？")
    }

    static func button(_ language: LioLanguage) -> String {
        language.text("Make the allergy card", "做一张给店员看的过敏卡")
    }

    static func pageTitle(_ language: LioLanguage) -> String { language.text("Allergy card", "过敏卡") }
    static func listTitle(_ language: LioLanguage) -> String { language.text("Allergic to", "过敏的食物") }
    static func confirm(_ language: LioLanguage) -> String { language.text("Confirm", "确认") }
    static func close(_ language: LioLanguage) -> String { language.text("Close", "关闭") }
    static func showFull(_ language: LioLanguage) -> String { language.text("Show full screen", "全屏出示") }
    static func selected(_ language: LioLanguage) -> String { language.text("Selected", "已选") }
    static func notSelected(_ language: LioLanguage) -> String { language.text("Not selected", "未选") }

    /// Shown to the traveller under the list only, never on the card. Chinese wording approved 2026-12-18.
    static func outsideTheList(_ language: LioLanguage) -> String {
        language.text("For any allergy that is not on this list, please tell the staff directly.",
                      "清单以外的过敏请直接告诉店员。")
    }

    static func needsConfirm(_ language: LioLanguage) -> String {
        language.text("The card changes only when you tap Confirm.", "点「确认」后，卡片才会更新。")
    }

    static func pickOne(_ language: LioLanguage) -> String {
        language.text("Choose at least one to make the card.", "至少选一项，才能做卡。")
    }

    static func notKept(_ language: LioLanguage) -> String {
        language.text("This could not be kept on this phone, but you can still show the card.",
                      "没能记在这部手机上，但仍可以出示这张卡。")
    }

    static func readFailed(_ language: LioLanguage) -> String {
        language.text("Your saved details are unavailable. You can show this card, but changes won’t be saved. Reopen the list to try again.",
                      "暂时打不开已存资料。你可以出示卡片，这次的改动不会保存。请重新打开清单再试。")
    }
}

/// The card for the staff. The sentence is JT's, word for word (2026-12-16); `{}` takes the confirmed names in the
/// list's fixed order. Nothing else is ever written on the card: no names the server or the traveller typed, no
/// "complete" or "confirmed all" claim.
enum LioAllergyStaffCard {
    static let chineseTemplate = "我们这桌有人对{}过敏。请不要放，包括调料、酱汁和高汤，也请不要共用锅和油。不确定请告诉我们。"
    static let englishTemplate = "Someone at our table is allergic to {}. Please leave it out, including in seasonings, sauces and stock, and please don't cook our food in a shared wok or shared oil. If you're not sure, please tell us."
    static let chineseSeparator = "、"

    /// English names, JT 2026-12-18: one name alone; two joined by " and " with no comma; three or more with commas
    /// and "and" before the last, the comma before it included (Peanuts, Tree nuts (…), and Sesame).
    static func englishNames(_ names: [String]) -> String {
        switch names.count {
        case 0, 1: return names.first ?? ""
        case 2: return "\(names[0]) and \(names[1])"
        default: return names.dropLast().joined(separator: ", ") + ", and " + names[names.count - 1]
        }
    }

    /// The allergens in the list's own order, once each.
    static func ordered(_ allergens: some Collection<LioFoodAllergen>) -> [LioFoodAllergen] {
        let chosen = Set(allergens)
        return LioFoodAllergen.allCases.filter(chosen.contains)
    }

    static func chinese(_ allergens: some Collection<LioFoodAllergen>) -> String? {
        let list = ordered(allergens)
        guard !list.isEmpty else { return nil }
        return chineseTemplate.replacingOccurrences(of: "{}", with: list.map(\.chinese).joined(separator: chineseSeparator))
    }

    static func english(_ allergens: some Collection<LioFoodAllergen>) -> String? {
        let list = ordered(allergens)
        guard !list.isEmpty else { return nil }
        return englishTemplate.replacingOccurrences(of: "{}", with: englishNames(list.map(\.english)))
    }

    /// The card, or nil when nothing is confirmed: an empty card is never made.
    static func content(_ allergens: some Collection<LioFoodAllergen>) -> LioShowCardContent? {
        guard let zh = chinese(allergens), let en = english(allergens) else { return nil }
        return LioShowCardContent(mainZH: zh, english: [en], presentation: .allergy)
    }

    /// Every sentence the card can show for these allergens, for tests that read the face.
    static func faceLines(_ content: LioShowCardContent) -> [String] {
        [content.leadZH].compactMap { $0 } + [content.mainZH] + content.detailsZH + content.english
            + [content.noteZH, content.noteEN].compactMap { $0 }
    }
}

/// The wire's `items`: known keys only, once each, in the list's order. Anything else is dropped.
extension LioFoodAllergen {
    static func offered(keys: [Any]) -> [LioFoodAllergen] {
        LioAllergyStaffCard.ordered(keys.compactMap { ($0 as? String).flatMap(LioFoodAllergen.init(rawValue:)) })
    }
}

/// The choosing page's state. The traveller starts from what Lio offered plus what is already kept; the card is
/// made from `confirmed` only, so a change that is not confirmed never reaches it.
struct LioAllergyConfirmState: Equatable, Sendable {
    private(set) var selected: Set<LioFoodAllergen>
    private(set) var confirmed: [LioFoodAllergen] = []
    private var openedDirectory: URL?
    private var baseline: [LioFoodAllergen]
    private(set) var readFailed = false

    init(offered: [LioFoodAllergen], kept: [LioFoodAllergen]) {
        selected = Set(offered).union(kept)
        baseline = kept
    }

    func isSelected(_ allergen: LioFoodAllergen) -> Bool { selected.contains(allergen) }

    mutating func toggle(_ allergen: LioFoodAllergen) {
        if selected.contains(allergen) { selected.remove(allergen) } else { selected.insert(allergen) }
    }

    /// Confirm is off while nothing is ticked.
    var canConfirm: Bool { !selected.isEmpty }

    /// Ticks that differ from the card that is showing, once there is one.
    var hasUnconfirmedChanges: Bool { !confirmed.isEmpty && Set(confirmed) != selected }

    /// Makes the card from the ticks, and returns what to keep on the phone; nil when nothing is ticked.
    mutating func confirm() -> [LioFoodAllergen]? {
        guard canConfirm else { return nil }
        confirmed = LioAllergyStaffCard.ordered(selected)
        return confirmed
    }

    var card: LioShowCardContent? { LioAllergyStaffCard.content(confirmed) }
}

extension LioAllergyConfirmState {
    @MainActor init(offered: [LioFoodAllergen], store: LioShowCardDetailsStore?) {
        do {
            let kept = try store?.load(requiresReadableArchive: true).foodAllergies ?? []
            self.init(offered: offered, kept: kept)
            openedDirectory = store?.directory
        } catch {
            self.init(offered: offered, kept: [])
            readFailed = true
        }
    }

    /// A failed first read leaves this presentation display-only, even if the file later becomes readable.
    @MainActor mutating func confirm(in store: LioShowCardDetailsStore?) throws {
        guard let list = confirm() else { return }
        guard let store, store.directory == openedDirectory else { throw CancellationError() }
        try Self.keep(list, in: store, replacing: baseline)
        baseline = list
    }

    /// Keeps the confirmed list in the show-card details on this phone, next to everything else kept there. A file
    /// that cannot be read is not overwritten.
    @MainActor static func keep(_ confirmed: [LioFoodAllergen], in store: LioShowCardDetailsStore,
                                replacing baseline: [LioFoodAllergen]? = nil) throws {
        var details = try store.load(requiresReadableArchive: true)
        if let baseline, details.foodAllergies != baseline { throw CancellationError() }
        details.foodAllergies = LioAllergyStaffCard.ordered(confirmed)
        try store.save(details)
    }
}

#if os(iOS)
import SwiftUI

/// The page the offer card opens: the choosing page, with the phone's show-card details found the way the menu page
/// finds them. A host that keeps none leaves the confirmed list unkept (the card can still be shown).
struct LioAllergyOfferSheet: View {
    let language: LioLanguage
    let offered: [LioFoodAllergen]
    @Environment(\.lioToolServices) private var services

    var body: some View {
        LioAllergyConfirmView(language: language, offered: offered,
                              store: services.get(LioTravelProfileSource.self)?.showCardDetails())
    }
}

/// Opened from the offer card: tick the allergies, confirm, then show the card to the staff.
struct LioAllergyConfirmView: View {
    let language: LioLanguage
    let offered: [LioFoodAllergen]
    /// Where the confirmed list is kept (this phone only); nil keeps nothing.
    let store: LioShowCardDetailsStore?
    @Environment(\.dismiss) private var dismiss

    init(language: LioLanguage, offered: [LioFoodAllergen], store: LioShowCardDetailsStore?) {
        self.language = language
        self.offered = offered
        self.store = store
    }

    var body: some View {
        ScrollView {
            LioAllergyConfirmContent(language: language, offered: offered, store: store)
                .id(store?.directory)
                .padding(LioTheme.Spacing.md)
        }
        .lioPageCanvas()
        .navigationTitle(LioAllergyOfferCopy.pageTitle(language))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button(LioAllergyOfferCopy.close(language)) { dismiss() }
                    .accessibilityIdentifier("lio.allergy.close")
            }
        }
    }
}

/// The list, the Confirm button and the card once there is one; the page above only scrolls it.
struct LioAllergyConfirmContent: View {
    let language: LioLanguage
    /// Where the confirmed list is kept (this phone only); nil keeps nothing.
    let store: LioShowCardDetailsStore?
    @State private var state: LioAllergyConfirmState
    @State private var keptFailed = false
    @State private var showsFull = false

    init(language: LioLanguage, offered: [LioFoodAllergen], store: LioShowCardDetailsStore?) {
        self.language = language
        self.store = store
        _state = State(initialValue: LioAllergyConfirmState(offered: offered, store: store))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            Text(LioAllergyOfferCopy.listTitle(language)).font(.headline).foregroundStyle(LioTheme.ink)
                .accessibilityAddTraits(.isHeader)
            if state.readFailed {
                Text(LioAllergyOfferCopy.readFailed(language)).font(.footnote)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.allergy.read-failed")
            }
            VStack(spacing: 0) {
                ForEach(Array(LioFoodAllergen.allCases.enumerated()), id: \.element) { index, allergen in
                    row(allergen)
                    if index < LioFoodAllergen.allCases.count - 1 { Divider() }
                }
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
            Text(LioAllergyOfferCopy.outsideTheList(language)).font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("lio.allergy.outside")
            if !state.canConfirm {
                Text(LioAllergyOfferCopy.pickOne(language)).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.allergy.pick-one")
            }
            Button { confirm() } label: {
                Text(LioAllergyOfferCopy.confirm(language)).frame(maxWidth: .infinity, minHeight: 44)
            }
            .buttonStyle(LioPrimaryButtonStyle())
            .disabled(!state.canConfirm)
            .accessibilityIdentifier("lio.allergy.confirm")
            if let card = state.card {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                    if state.hasUnconfirmedChanges {
                        Text(LioAllergyOfferCopy.needsConfirm(language)).font(.footnote.weight(.semibold))
                            .foregroundStyle(LioTheme.vermilion)
                            .accessibilityIdentifier("lio.allergy.unconfirmed")
                    }
                    LioShowCardFace(content: card, compact: true, identifierPrefix: "lio.allergy.card")
                        .padding(LioTheme.Spacing.md)
                        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                    if keptFailed && !state.readFailed {
                        Text(LioAllergyOfferCopy.notKept(language)).font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .accessibilityIdentifier("lio.allergy.not-kept")
                    }
                    Button { showsFull = true } label: {
                        Label(LioAllergyOfferCopy.showFull(language), systemImage: "arrow.up.left.and.arrow.down.right")
                            .frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(.bordered)
                    .tint(LioTheme.vermilion)
                    .accessibilityIdentifier("lio.allergy.show")
                }
            }
        }
        .fullScreenCover(isPresented: $showsFull) {
            if let card = state.card {
                LioShowCardSheet(language: language, content: card, title: LioAllergyOfferCopy.pageTitle(language),
                                 identifierPrefix: "lio.allergy.sheet")
            }
        }
    }

    private func row(_ allergen: LioFoodAllergen) -> some View {
        let on = state.isSelected(allergen)
        return Button { state.toggle(allergen) } label: {
            HStack(spacing: LioTheme.Spacing.sm) {
                Text(language == .chinese ? allergen.chinese : allergen.english)
                    .foregroundStyle(LioTheme.ink)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: LioTheme.Spacing.xs)
                Image(systemName: on ? "checkmark.circle.fill" : "circle")
                    .foregroundStyle(on ? LioTheme.porcelain : LioTheme.inkSecondary)
                    .accessibilityHidden(true)
            }
            .padding(.vertical, LioTheme.Spacing.xs)
            .frame(minHeight: 44)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(language == .chinese ? allergen.chinese : allergen.english)
        .accessibilityValue(on ? LioAllergyOfferCopy.selected(language) : LioAllergyOfferCopy.notSelected(language))
        .accessibilityAddTraits(on ? [.isButton, .isSelected] : .isButton)
        .accessibilityIdentifier("lio.allergy.option.\(allergen.rawValue)")
    }

    private func confirm() {
        do {
            try state.confirm(in: store)
            keptFailed = false
        } catch {
            keptFailed = true
        }
    }
}
#endif
