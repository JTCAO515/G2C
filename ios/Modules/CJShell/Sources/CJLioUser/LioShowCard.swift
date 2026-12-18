#if os(iOS)
import CJRunClient
import SwiftUI
import UIKit

/// The full-screen card a traveller turns towards someone (#1572): Chinese large, English small, screen kept awake.
/// It is the app's only "show it to someone" screen (#1742): driver signs, show cards, phrases, help cards, the
/// ordering card and Nearby's address all present it. Accessibility identifiers are `<prefix>.request`, `<prefix>.name`,
/// `<prefix>.address`, `<prefix>.english`, `<prefix>.note` and `<prefix>.done`, matching the driver sign's.
/// An optional accessory (for example the ordering card's note checklist) sits under the card.
struct LioShowCardSheet<Accessory: View>: View {
    let language: LioLanguage
    let content: LioShowCardContent
    var title: String?
    var identifierPrefix = "lio.show-card.sheet"
    @ViewBuilder var accessory: () -> Accessory
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var scenePhase
    @State private var priorIdleTimer: Bool?
    @State private var flipped = false
    @State private var brightness = LioShowCardBrightness()

    private var redesignEnabled: Bool {
        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains("--lio-rd-show-card") { return true }
        #endif
        return LioRedesignFlags.current[.showCard]
    }

    init(language: LioLanguage, content: LioShowCardContent, title: String? = nil,
         identifierPrefix: String = "lio.show-card.sheet", @ViewBuilder accessory: @escaping () -> Accessory) {
        self.language = language
        self.content = content
        self.title = title
        self.identifierPrefix = identifierPrefix
        self.accessory = accessory
    }

    var body: some View {
        NavigationStack {
            if redesignEnabled {
                front(showButton: true)
                    .lioFlip(isFlipped: flipped) {
                        LioShowCardBrightFace(content: content, language: language, identifierPrefix: identifierPrefix) {
                            setFlipped(false)
                        }
                    }
                    .toolbar(flipped ? .hidden : .visible, for: .navigationBar)
                    .lioHidesTabBar()
                    .statusBarHidden(flipped)
                    .background(LioShowCardScreenAnchor(brightness: brightness).allowsHitTesting(false))
                    .onChange(of: scenePhase, initial: true) { _, phase in
                        brightness.setActive(phase == .active)
                        if phase != .active { setFlipped(false) }
                    }
                    .onDisappear { brightness.disappear() }
            } else {
                front(showButton: false)
            }
        }
        .tint(LioTheme.vermilion)
        .onAppear {
            guard priorIdleTimer == nil else { return }
            priorIdleTimer = UIApplication.shared.isIdleTimerDisabled
            UIApplication.shared.isIdleTimerDisabled = true
        }
        .onDisappear {
            if let priorIdleTimer {
                UIApplication.shared.isIdleTimerDisabled = priorIdleTimer
                self.priorIdleTimer = nil
            }
        }
    }

    private func setFlipped(_ value: Bool) {
        flipped = value
        brightness.setShowing(value)
    }

    @ViewBuilder private func front(showButton: Bool) -> some View {
        if showButton {
            frontCard.safeAreaInset(edge: .bottom, spacing: 0) {
                Button(language.text("Show", "亮给对方看")) { setFlipped(true) }
                    .buttonStyle(LioPrimaryButtonStyle())
                    .accessibilityIdentifier(identifierPrefix + ".flip")
                    .padding(LioTheme.Spacing.md)
                    .frame(maxWidth: .infinity)
                    .background(LioTheme.paper)
            }
        } else {
            frontCard
        }
    }

    private var frontCard: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.lg) {
                LioShowCardFace(content: content, identifierPrefix: identifierPrefix)
                    .textSelection(.enabled)
                accessory()
            }
            .padding(LioTheme.Spacing.lg)
        }
        .background(LioTheme.paper)
        .foregroundStyle(LioTheme.ink)
        .navigationTitle(title ?? language.text("Show this card", "出示给对方"))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                // Navigation-bar text does not follow Dynamic Type; this label does.
                Button { dismiss() } label: {
                    // R1 G2 (#2782): ink, not vermilion; closing is not the card's action.
                    RunReadableText(text: language.text("Close", "关闭"), color: LioTheme.ink).fixedSize()
                        .frame(minHeight: 44)
                }
                .accessibilityLabel(language.text("Close", "关闭"))
                .accessibilityIdentifier(identifierPrefix + ".done")
            }
        }
    }
}

extension LioShowCardSheet where Accessory == EmptyView {
    init(language: LioLanguage, content: LioShowCardContent, title: String? = nil,
         identifierPrefix: String = "lio.show-card.sheet") {
        self.init(language: language, content: content, title: title, identifierPrefix: identifierPrefix) { EmptyView() }
    }
}

/// The card's text, used full screen and as the smaller preview while filling in details.
struct LioShowCardFace: View {
    let content: LioShowCardContent
    var compact = false
    var identifierPrefix = "lio.show-card.sheet"

    var body: some View {
        VStack(alignment: .leading, spacing: compact ? 10 : 18) {
            if let lead = content.leadZH {
                Text(lead).font((compact ? Font.subheadline : .title3).weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier(identifierPrefix + ".request")
            }
            Text(content.mainZH)
                .font(compact ? LioTheme.display(.title2).weight(.bold) : LioTheme.display(.largeTitle).weight(.bold))
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier(identifierPrefix + ".name")
            // One text per block, so UI tests read `<prefix>.address` as a static text (the driver sign's address).
            if !content.detailsZH.isEmpty {
                Text(content.detailsZH.joined(separator: "\n"))
                    .font((compact ? Font.headline : .title2).weight(.semibold))
                    .lineSpacing(compact ? 4 : 8)
                    .accessibilityIdentifier(identifierPrefix + ".address")
            }
            if !content.english.isEmpty {
                Text(content.english.joined(separator: "\n"))
                    .font(compact ? .footnote : .body)
                    .lineSpacing(4)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier(identifierPrefix + ".english")
            }
            if let noteZH = content.noteZH {
                VStack(alignment: .leading, spacing: 4) {
                    Text(noteZH).font(.footnote.weight(.semibold))
                    if let noteEN = content.noteEN { Text(noteEN).font(.footnote) }
                }
                .foregroundStyle(LioTheme.inkSecondary)
                .padding(LioTheme.Spacing.sm)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                .accessibilityElement(children: .combine)
                .accessibilityIdentifier(identifierPrefix + ".note")
            }
        }
        .fixedSize(horizontal: false, vertical: true)
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// The Show Cards page (#1742): the cards with the traveller's details by scene (#1572), then common phrases and
/// help cards. Details typed here stay on this screen; the hotel and room come from the saved stay hotel (#1573).
struct LioShowCardsView: View {
    let language: LioLanguage
    let hotel: LioStayHotel?
    /// Remembers the booking name, allergies and similar on this device (JT, 2026-11-25); nil keeps nothing.
    let detailsStore: LioShowCardDetailsStore?
    /// The cards with the traveller's own details (#1572), shown only with Back to Hotel's switch on.
    let detailScenes: Bool
    /// The section a route asked for (#1765); the page scrolls to it once when it opens.
    let opensAt: LioShowCardSection?
    /// #2854: the offline view reads the saved details but never writes or clears them; changes stay on screen.
    let readOnly: Bool
    /// #2853: which kinds of travel info the traveller agreed to share (R-2a #2669). Read when the page opens, comes
    /// back from a card or returns to the foreground, never while a card is being edited (a row that vanished under
    /// an open editor would pop it). It must read in-memory state, not a file. Until that layer lands the default is
    /// `Consent.current`: off unless `G2CShowCardPinsEnabled` is on.
    let pinConsent: @MainActor () -> LioShowCardPins.Consent
    @State private var pins: [LioShowCardKind] = []
    /// False while an editor covers the list: the lifted rows do not change until the list is back.
    @State private var listVisible = false
    @State private var scrolledToSection = false
    @State private var input: LioShowCardInput
    @State private var loaded = false
    /// Saving starts only after a successful read, so a file that could not be read is never overwritten.
    @State private var canSave = false
    /// #2853: the details as last read or saved here; a save keeps only what changed since, onto the file as it is.
    @State private var baseline = LioShowCardDetails()
    @State private var confirmsClear = false
    @State private var notice: String?
    /// The first read failed, so `notice` says changes are not kept; a later successful read clears it.
    @State private var readFailed = false
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.lioTaxiEntry) private var taxiEntry

    init(language: LioLanguage, hotel: LioStayHotel?, detailsStore: LioShowCardDetailsStore? = nil,
         detailScenes: Bool = true, section: LioShowCardSection? = nil, readOnly: Bool = false,
         pinConsent: @escaping @MainActor () -> LioShowCardPins.Consent = { .current }) {
        self.language = language
        self.pinConsent = pinConsent
        self.readOnly = readOnly
        self.hotel = hotel
        self.detailsStore = detailsStore
        self.detailScenes = detailScenes
        self.opensAt = section
        var input = LioShowCardInput(hotel: hotel?.showCardHotel)
        input.roomNumber = hotel?.roomNumber
        _input = State(initialValue: input)
    }

    var body: some View {
        ScrollViewReader { proxy in
            page
                .task {
                    guard let opensAt, !scrolledToSection else { return }
                    scrolledToSection = true
                    // After the first layout, so the section exists to scroll to.
                    await Task.yield()
                    proxy.scrollTo(opensAt, anchor: .top)
                }
        }
    }

    private var page: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.lg) {
                Text(detailScenes
                     ? language.text("Pick a card, add your details, then turn the screen towards the other person.",
                                     "选一张卡，填上你的信息，再把屏幕转给对方看。")
                     : language.text("Pick a card, then turn the screen towards the other person.",
                                     "选一张卡，再把屏幕转给对方看。"))
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
                if detailScenes, !pins.isEmpty {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        Label(language.text("For this trip", "这趟出行"), systemImage: "pin")
                            .font(.headline)
                            .foregroundStyle(LioTheme.ink)
                            .accessibilityAddTraits(.isHeader)
                        VStack(spacing: 0) {
                            ForEach(Array(pins.enumerated()), id: \.element) { index, kind in
                                NavigationLink {
                                    LioShowCardEditor(language: language, kind: kind, input: $input, keepsDetails: canSave)
                                } label: {
                                    row(kind)
                                }
                                .buttonStyle(.plain)
                                .accessibilityIdentifier("lio.show-card.pinned." + kind.rawValue)
                                if index < pins.count - 1 {
                                    Divider().padding(.leading, LioTheme.Spacing.md)
                                }
                            }
                        }
                        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                    }
                }
                ForEach(detailScenes ? LioShowCardScene.allCases : []) { scene in
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        Label(scene.title(language), systemImage: scene.symbol)
                            .font(.headline)
                            .foregroundStyle(LioTheme.ink)
                            .accessibilityAddTraits(.isHeader)
                        VStack(spacing: 0) {
                            ForEach(Array(scene.cards.enumerated()), id: \.element) { index, kind in
                                NavigationLink {
                                    LioShowCardEditor(language: language, kind: kind, input: $input, keepsDetails: canSave)
                                } label: {
                                    row(kind)
                                }
                                .buttonStyle(.plain)
                                .accessibilityIdentifier(kind.identifier)
                                if index < scene.cards.count - 1 {
                                    Divider().padding(.leading, LioTheme.Spacing.md)
                                }
                            }
                        }
                        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                    }
                }
                section(language.text("Common phrases", "常用语"), symbol: "text.bubble") {
                    ForEach(LioPhraseCategory.allCases) { category in
                        NavigationLink {
                            LioShowCardPhraseList(category: category, language: language)
                        } label: {
                            LioShowCardRow(title: category.title(in: language), symbol: category.icon)
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.phrases.category." + category.rawValue)
                        if category != LioPhraseCategory.allCases.last {
                            Divider().padding(.leading, LioTheme.Spacing.md)
                        }
                    }
                }
                section(language.text("Business", "商务"), symbol: "briefcase") {
                    NavigationLink {
                        LioMeetingCardView(language: language)
                    } label: {
                        LioShowCardRow(title: language.text("Meeting card", "会面卡"),
                                       detail: language.text("Who you are meeting, when and where", "约见的人、时间和地点"))
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.business.meeting")
                    Divider().padding(.leading, LioTheme.Spacing.md)
                    if let taxiEntry {
                        NavigationLink {
                            LioTaxiView(language: language, service: taxiEntry.service, tripPlaces: taxiEntry.tripPlaces,
                                        recentStore: taxiEntry.recentStore, opensDestinationPicker: true)
                        } label: {
                            LioShowCardRow(title: language.text("Show an address", "出示地址"),
                                           detail: language.text("Find it on the map, show the driver, call a taxi",
                                                                 "搜地点，给司机看，一键打车"))
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.business.address")
                        Divider().padding(.leading, LioTheme.Spacing.md)
                    }
                    NavigationLink {
                        LioShowCardPhraseList(category: .business, language: language)
                    } label: {
                        LioShowCardRow(title: language.text("Business phrases", "商务常用语"),
                                       detail: language.text("Quote, minimum order, lead time, samples, payment",
                                                             "报价、起订量、交期、样品、付款方式"))
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.business.phrases")
                }
                .id(LioShowCardSection.business)
                section(language.text("Asking for help", "求助"), symbol: "hand.raised") {
                    NavigationLink {
                        LioShowCardHelpView(language: language)
                    } label: {
                        LioShowCardRow(title: language.text("Show a Local", "给当地人看"),
                                       detail: language.text("Large Chinese cards for asking for help", "大字中文求助卡"))
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.show-card.help")
                }
                if detailScenes, detailsStore != nil, !readOnly {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        Text(language.text("Your name, allergies and similar details are kept on this phone only.",
                                           "你填的姓名、过敏等信息只保存在这台手机上。"))
                            .font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                        Button(role: .destructive) {
                            confirmsClear = true
                        } label: {
                            Text(language.text("Clear what I've entered", "清除我填过的信息"))
                                .frame(minHeight: 44)
                                .contentShape(Rectangle())
                        }
                        .accessibilityIdentifier("lio.show-card.clear-details")
                    }
                }
                if let notice {
                    Text(notice).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                }
            }
            .padding(LioTheme.Spacing.md)
        }
        // R1 (#2676): the list sits on the same canvas as the Tools tab it opens from.
        .lioPageCanvas()
        .navigationTitle(language.text("Show Cards", "出示卡"))
        .navigationBarTitleDisplayMode(.inline)
        .lioHidesTabBar()
        .task {
            guard !loaded else { return }
            loaded = true
            defer { refreshPins() }
            guard let detailsStore else { return }
            do {
                let saved = try detailsStore.load()
                saved.apply(to: &input)
                baseline = saved
                canSave = !readOnly
            } catch is CancellationError {
                return
            } catch {
                readFailed = true
                notice = language.text("Your saved details could not be read, so changes here are not kept.",
                                       "读不到之前保存的信息，这次填写的内容不会保存。")
            }
        }
        // #2853: the menu page may have ticked diets or allergies meanwhile; read the file again when the page comes
        // back (from a card, or from another tab) and when the app returns to the foreground.
        .onAppear { reread() }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active { reread() }
        }
        // #2853: after the read above, so the lifted cards follow what the page now holds.
        .onAppear {
            listVisible = true
            refreshPins()
        }
        .onDisappear { listVisible = false }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active { refreshPins() }
        }
        .onChange(of: LioShowCardDetails(input)) { _, details in persist(details) }
        .confirmationDialog(language.text("Clear what you've entered?", "清除你填过的信息？"),
                            isPresented: $confirmsClear, titleVisibility: .visible) {
            Button(language.text("Clear", "清除"), role: .destructive) { clearDetails() }
        } message: {
            Text(language.text("Your name, allergies, usual medicine and similar details are removed from this phone. Your hotel stays.",
                               "姓名、过敏、常用药等信息会从这台手机上删除，酒店不受影响。"))
        }
    }

    private func refreshPins() {
        // From what is kept on this phone, not from ticks that could not be saved.
        pins = LioShowCardPins.shown(pins, listVisible: listVisible,
                                     details: detailScenes ? baseline : LioShowCardDetails(), consent: pinConsent())
    }

    /// Keeps what changed on this page, onto the file as it is now (#2853: the menu page writes here too).
    private func persist(_ details: LioShowCardDetails) {
        guard canSave, let detailsStore else { return }
        do {
            // Only what changed on this page replaces the file's values.
            let saved = try detailsStore.load()
            let merged = details.merged(onto: saved, since: baseline)
            // Nothing left to remember means no file, the same as after "Clear".
            if merged == LioShowCardDetails() {
                if saved != merged { try detailsStore.clear() }
            } else if merged != saved {
                try detailsStore.save(merged)
            }
            baseline = merged
            if merged != details { merged.apply(to: &input) }
        } catch is CancellationError {
            return
        } catch {
            notice = language.text("Your details could not be kept on this phone.", "你填的信息没能保存在这台手机上。")
        }
    }

    /// #2853: shows what the menu page kept meanwhile. Anything changed here and not yet in the file stays; a first
    /// read that failed and now succeeds starts saving, so the "not kept" notice goes. The read-only offline view
    /// (#2854) shows what it read when it opened and does not read again.
    private func reread() {
        guard loaded, !readOnly, let detailsStore else { return }
        guard let saved = try? detailsStore.load() else { return }
        // After this read and any save it makes, whichever of the two `onAppear`s ran first.
        defer { refreshPins() }
        let current = LioShowCardDetails(input)
        let next = current.merged(onto: saved, since: baseline)
        baseline = saved
        if !canSave {
            canSave = true
            if readFailed { readFailed = false; notice = nil }
        }
        if next != current { next.apply(to: &input) }
        if next != saved { persist(next) }
    }

    private func section<Rows: View>(_ title: String, symbol: String, @ViewBuilder rows: () -> Rows) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Label(title, systemImage: symbol)
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
                .accessibilityAddTraits(.isHeader)
            VStack(spacing: 0) { rows() }
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        }
    }

    private func clearDetails() {
        LioShowCardDetails().apply(to: &input)
        baseline = LioShowCardDetails()
        refreshPins()  // what the traveller just cleared is not lifted any more
        guard let detailsStore else { return }
        do {
            try detailsStore.clear()
            notice = language.text("Cleared.", "已清除。")
        } catch is CancellationError {
            return
        } catch {
            notice = language.text("Could not clear right now. Try again.", "暂时没能清除，请再试一次。")
        }
    }

    private func row(_ kind: LioShowCardKind) -> some View {
        HStack(spacing: LioTheme.Spacing.sm) {
            VStack(alignment: .leading, spacing: 2) {
                Text(kind.title(language)).foregroundStyle(LioTheme.ink)
                Text(kind.canShow(input) ? kind.content(input).mainZH : LioAllergyOfferCopy.pickOne(language))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .lineLimit(1)
            }
            Spacer(minLength: 0)
            Image(systemName: "chevron.right")
                .font(.footnote.weight(.semibold))
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityHidden(true)
        }
        .padding(.horizontal, LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, minHeight: 56, alignment: .leading)
        .contentShape(Rectangle())
    }
}

/// One card: its details, a live preview, and the button that shows it full screen.
struct LioShowCardEditor: View {
    let language: LioLanguage
    let kind: LioShowCardKind
    @Binding var input: LioShowCardInput
    /// #2853: whether details are kept on this page; the halal and vegetarian switch only appears when they are
    /// (not in #2854's read-only offline view, nor when the saved details could not be read).
    var keepsDetails = true
    @Environment(\.lioMedicalCard) private var medicalCard
    @State private var showing = false
    @State private var showsMedicalCard = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                if kind.canShow(input) {
                    LioShowCardFace(content: kind.content(input), compact: true, identifierPrefix: "lio.show-card.preview")
                        .padding(LioTheme.Spacing.md)
                        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                } else {
                    // Only for the traveller, never on a card: an allergy card needs at least one choice.
                    Text(LioAllergyOfferCopy.pickOne(language)).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                        .padding(LioTheme.Spacing.md)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                        .accessibilityIdentifier("lio.show-card.pick-one")
                }
                Button {
                    showing = true
                } label: {
                    Label(language.text("Show full screen", "全屏出示"), systemImage: "arrow.up.left.and.arrow.down.right")
                }
                .buttonStyle(LioPrimaryButtonStyle())
                .disabled(!kind.canShow(input))
                .accessibilityIdentifier("lio.show-card.show")
                ForEach(kind.fields, id: \.self) { field in
                    fieldView(field)
                }
                if kind.scene == .pharmacy, let medicalCard, medicalCard.isCurrent() {
                    Button {
                        showsMedicalCard = true
                    } label: {
                        Label(language.text("Show my medical card", "出示我的医疗卡"), systemImage: "cross.case")
                            .frame(minHeight: 44)
                    }
                    .accessibilityIdentifier("lio.show-card.medical-card")
                }
            }
            .padding(LioTheme.Spacing.md)
        }
        .lioPageCanvas()
        .foregroundStyle(LioTheme.ink)
        .navigationTitle(kind.title(language))
        .navigationBarTitleDisplayMode(.inline)
        .lioHidesTabBar()
        .fullScreenCover(isPresented: $showing) {
            if kind.canShow(input) {
                LioShowCardSheet(language: language, content: kind.content(input), title: kind.title(language))
            }
        }
        .fullScreenCover(isPresented: $showsMedicalCard) {
            if let medicalCard {
                NavigationStack {
                    LioMedicalCardView(language: language, storage: medicalCard, opensDisplay: true)
                }
            }
        }
    }

    @ViewBuilder private func fieldView(_ field: LioShowCardField) -> some View {
        switch field {
        case .bookingName:
            text(language.text("Name on the booking (as in your passport)", "预订姓名（与护照一致）"), $input.bookingName)
        case .nights:
            Stepper(value: $input.nights, in: 1...30) {
                Text(language.text("Extra nights: \(input.nights)", "续住：\(input.nights) 晚"))
            }
            .frame(minHeight: 44)
        case .roomNumber:
            text(language.text("Room number", "房间号"), $input.roomNumber, keyboard: .numbersAndPunctuation)
        case .pickUpTime:
            text(language.text("Back to collect at (e.g. 18:00)", "回来取的时间（如 18:00）"), $input.pickUpTime,
                 keyboard: .numbersAndPunctuation)
        case .destination:
            text(language.text("Destination (Chinese name works best)", "目的地（最好写中文名）"), $input.destinationZH)
        case .symptoms:
            multiSelect(language.text("Symptoms", "症状"), LioSymptom.allCases, $input.symptoms) {
                language == .chinese ? $0.chinese : $0.english
            }
        case .conditions:
            multiSelect(language.text("Also tell them", "其他情况（选填）"), LioPharmacyCondition.allCases, $input.conditions) {
                $0.title(language)
            }
            if input.conditions.contains(.forChild) {
                text(language.text("Child's age in years", "孩子几岁"), $input.childAge, keyboard: .numberPad)
            }
        case .symptomDays:
            picker(language.text("How long", "持续多久"), LioSymptomDays.allCases, optional: $input.symptomDays) {
                language == .chinese ? $0.chinese : $0.english
            }
        case .medicineName:
            text(language.text("Medicine name or ingredient (copy it from the box)", "药名或成分（照包装抄写）"),
                 $input.medicineName)
        case .drugAllergies:
            multiSelect(language.text("Allergic to", "过敏的药物"), LioDrugAllergen.allCases, $input.drugAllergies) {
                language == .chinese ? $0.chinese : $0.english
            }
        case .spice:
            Picker(language.text("Spice", "辣度"), selection: $input.spice) {
                ForEach(LioSpiceLevel.allCases) { Text($0.title(language)).tag($0) }
            }
            .pickerStyle(.segmented)
        case .foodAllergies:
            multiSelect(language.text("Allergic to", "过敏的食物"), LioFoodAllergen.allCases, $input.foodAllergies) {
                language == .chinese ? $0.chinese : $0.english
            }
        case .rememberDiet:
            if let need = kind.dietaryNeed, keepsDetails {
                LioShowCardDietSwitch(language: language, need: need, input: $input)
            }
        case .wallet:
            picker(language.text("I'm paying with", "我用的是"), LioPaymentWallet.allCases, optional: $input.wallet) {
                $0.title(language)
            }
        case .place:
            text(language.text("Place (Chinese name works best)", "地点（最好写中文名）"), $input.placeZH)
        case .nearest:
            picker(language.text("Looking for", "要找"), LioNearestPlace.allCases, selection: $input.nearest) {
                $0.title(language)
            }
        case .hotel:
            if let hotel = input.hotel {
                Label(hotel.nameZH, systemImage: "bed.double").font(.subheadline)
            } else {
                Text(language.text("Set your hotel in Back to Hotel to add its address here.",
                                   "在「回酒店」里设置酒店后，这里会带上酒店地址。"))
                    .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
            }
        case .amount:
            text(language.text("Amount", "金额"), $input.amount, keyboard: .decimalPad)
        case .currency:
            picker(language.text("Currency", "币种"), LioExchangeCurrency.allCases, selection: $input.currency) {
                $0.title(language)
            }
        case .atmLocation:
            text(language.text("Where is the ATM", "ATM 位置"), $input.atmLocation)
        }
    }

    private func text(_ title: String, _ value: Binding<String?>, keyboard: UIKeyboardType = .default) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
            // R1 (#2676): a `surface` field with a `hairline` outline, like the cards around it; the label above
            // already names it, so no placeholder repeats it.
            TextField(title, text: Binding(get: { value.wrappedValue ?? "" }, set: { value.wrappedValue = $0 }),
                      prompt: Text(verbatim: ""))
                .keyboardType(keyboard)
                .textFieldStyle(.plain)
                .padding(.horizontal, LioTheme.Spacing.sm)
                .frame(minHeight: 44)
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
        }
    }

    private func multiSelect<Item: Identifiable & Hashable>(_ title: String, _ items: [Item], _ selection: Binding<Set<Item>>,
                                                             label: @escaping (Item) -> String) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(title).font(.subheadline).foregroundStyle(LioTheme.inkSecondary).padding(.bottom, 4)
            ForEach(items) { item in
                Button {
                    if selection.wrappedValue.contains(item) { selection.wrappedValue.remove(item) }
                    else { selection.wrappedValue.insert(item) }
                } label: {
                    HStack {
                        Text(label(item)).foregroundStyle(LioTheme.ink)
                        Spacer()
                        Image(systemName: selection.wrappedValue.contains(item) ? "checkmark.circle.fill" : "circle")
                            .foregroundStyle(selection.wrappedValue.contains(item) ? LioTheme.porcelain : LioTheme.inkSecondary)
                            .accessibilityHidden(true)
                    }
                    .frame(minHeight: 44)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(selection.wrappedValue.contains(item) ? [.isSelected] : [])
            }
        }
    }

    private func picker<Item: Identifiable & Hashable>(_ title: String, _ items: [Item], selection: Binding<Item>,
                                                       label: @escaping (Item) -> String) -> some View {
        HStack {
            Text(title).foregroundStyle(LioTheme.inkSecondary)
            Spacer()
            Picker(title, selection: selection) {
                ForEach(items) { Text(label($0)).tag($0) }
            }
        }
        .frame(minHeight: 44)
    }

    private func picker<Item: Identifiable & Hashable>(_ title: String, _ items: [Item], optional: Binding<Item?>,
                                                       label: @escaping (Item) -> String) -> some View {
        HStack {
            Text(title).foregroundStyle(LioTheme.inkSecondary)
            Spacer()
            Picker(title, selection: optional) {
                Text(language.text("Not given", "不填")).tag(Item?.none)
                ForEach(items) { Text(label($0)).tag(Optional($0)) }
            }
        }
        .frame(minHeight: 44)
    }
}

/// #2853: on the halal and vegetarian cards, keeps the diet with the show-card details so the menu ticks it too.
/// Wording JT approved 2026-12-10.
struct LioShowCardDietSwitch: View {
    let language: LioLanguage
    let need: LioDietaryNeed
    @Binding var input: LioShowCardInput

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Toggle(language.text("Remember: tick it when I order from a menu", "记住，点餐时自动勾选"),
                   isOn: Binding(get: { input.diet.contains(need) },
                                 set: { if $0 { input.diet.insert(need) } else { input.diet.remove(need) } }))
                .tint(LioTheme.vermilion)
                .frame(minHeight: 44)
                .accessibilityIdentifier("lio.show-card.remember-diet")
            Text(language.text("Kept on this phone only. Never uploaded.", "只存在这台手机上，不会上传。"))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
        }
    }
}
#endif
