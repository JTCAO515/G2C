#if os(iOS)
import AVFoundation
import SwiftUI

/// Show Cards as a tool of its own (#1742). Phrases and help cards are part of it, and every card is shown with
/// `LioShowCardSheet`: the one "show it to someone" screen. The cards with the traveller's own details (#1572)
/// stay behind Back to Hotel's switch (`G2CShowCardEnabled`, off by default), as before.
@MainActor enum LioShowCardTool {
    /// `section` is the part of the page a route asks for (`section=business`, #1765); nil opens it at the top.
    /// `hotelContext` (P02/P0) validates the saved hotel against the active trip/city/date window before passing it to Show Cards.
    @ViewBuilder static func page(language: LioLanguage, roadbookDirectory: URL?,
                                  isCurrent: @escaping @MainActor () -> Bool,
                                  section: LioShowCardSection? = nil,
                                  hotelContext: LioStayHotelContext? = nil) -> some View {
        #if DEBUG
        if LioReturnHotelPreview.requested {
            LioShowCardsView(language: language, hotel: LioReturnHotelPreview.hotel, section: section)
        } else {
            built(language: language, roadbookDirectory: roadbookDirectory, isCurrent: isCurrent,
                  section: section, hotelContext: hotelContext)
        }
        #else
        built(language: language, roadbookDirectory: roadbookDirectory, isCurrent: isCurrent,
              section: section, hotelContext: hotelContext)
        #endif
    }

    @ViewBuilder private static func built(language: LioLanguage, roadbookDirectory: URL?,
                                           isCurrent: @escaping @MainActor () -> Bool,
                                           section: LioShowCardSection?,
                                           hotelContext: LioStayHotelContext?) -> some View {
        if LioReturnHotelTools.storageAccessEnabled {
            let store = LioReturnHotelTools.hotelStore(roadbookDirectory: roadbookDirectory, isCurrent: isCurrent)
            let loaded = (try? store?.load()) ?? nil
            let confirmedHotel = LioStayHotelMatcher.confirmedHotelForTool(loaded, context: hotelContext)
            // A damaged, unbound, or cross-city hotel file reads as no hotel so drivers never get a stale address.
            LioShowCardsView(language: language, hotel: confirmedHotel,
                             detailsStore: LioReturnHotelTools.detailsStore(roadbookDirectory: roadbookDirectory,
                                                                            isCurrent: isCurrent),
                             section: section)
        } else {
            LioShowCardsView(language: language, hotel: nil, detailScenes: false, section: section)
        }
    }
}

/// One phrase category (formerly a page of the Phrase Cards tool). A phrase opens full screen with read-aloud.
struct LioShowCardPhraseList: View {
    let category: LioPhraseCategory
    let language: LioLanguage
    @State private var selected: LioTravelPhrase?

    var body: some View {
        ScrollView {
            VStack(spacing: 12) {
                ForEach(category.phrases) { phrase in
                    Button {
                        selected = phrase
                    } label: {
                        VStack(alignment: .leading, spacing: 5) {
                            Text(phrase.text(in: language))
                                .foregroundStyle(LioTheme.ink)
                            Text(language == .chinese ? phrase.english : phrase.chinese)
                                .font(.subheadline)
                                .foregroundStyle(LioTheme.inkSecondary)
                        }
                        .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                        .padding(14)
                        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.phrases.card." + phrase.id)
                }
            }
            .padding(18)
        }
        .background(LioTheme.paper)
        .navigationTitle(category.title(in: language))
        .navigationBarTitleDisplayMode(.inline)
        .lioHidesTabBar()
        .fullScreenCover(item: $selected) { phrase in
            LioShowCardSheet(language: language, content: .phrase(phrase), title: category.title(in: language),
                             identifierPrefix: "lio.phrases") {
                LioShowCardSpeech(language: language, chinese: phrase.chinese, english: phrase.english,
                                  identifierPrefix: "lio.phrases")
            }
        }
    }
}

/// The help cards (formerly Local Support's "Show a Local" page). Local Support links here; so does Show Cards.
struct LioShowCardHelpView: View {
    let language: LioLanguage
    @Environment(\.lioMedicalCard) private var medicalCard
    @State private var showing: LioShowCardHelp?
    @State private var showsMedicalCard = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                Text(LioShowCardI18n.text(
                    language,
                    en: "Pick what you need, then turn the screen towards the other person.",
                    zh: "选你需要的那张，再把屏幕转给对方看。",
                    fr: "Choisissez la carte nécessaire, puis tournez l'écran vers votre interlocuteur.",
                    ja: "必要なカードを選び、画面を相手に見せてください。",
                    ru: "Выберите нужную карточку и поверните экран к собеседнику.",
                    es: "Elige lo que necesites y gira la pantalla hacia la otra persona.",
                    ko: "필요한 카드를 선택한 뒤 화면을 상대방에게 보여주세요.",
                    de: "Wähle die passende Karte und zeige den Bildschirm deinem Gegenüber."
                ))
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
                if let medicalCard, medicalCard.isCurrent() {
                    Button {
                        showsMedicalCard = true
                    } label: {
                        Label(LioShowCardI18n.text(language, en: "Medical card", zh: "医疗卡", fr: "Carte médicale", ja: "医療カード", ru: "Медицинская карта", es: "Tarjeta médica", ko: "의료 카드", de: "Medizinische Karte"), systemImage: "cross.case")
                            .frame(minHeight: 44)
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.support.help-card.medical-card")
                }
                VStack(spacing: 0) {
                    ForEach(LioShowCardHelp.allCases) { help in
                        Button {
                            showing = help
                        } label: {
                            LioShowCardRow(title: help.title(language), detail: help.content.mainZH)
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier(help.identifier)
                        if help != LioShowCardHelp.allCases.last {
                            Divider().padding(.leading, LioTheme.Spacing.md)
                        }
                    }
                }
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(LioTheme.Spacing.md)
        }
        .foregroundStyle(LioTheme.ink)
        .background(LioTheme.paper)
        .navigationTitle(LioShowCardI18n.text(language, en: "Show a Local", zh: "给当地人看", fr: "Montrer à un habitant", ja: "現地の人に見せる", ru: "Показать местным", es: "Mostrar a alguien local", ko: "현지인에게 보여주기", de: "Vor Ort zeigen"))
        .navigationBarTitleDisplayMode(.inline)
        .lioHidesTabBar()
        .fullScreenCover(item: $showing) { help in
            LioShowCardSheet(language: language, content: help.content(for: language), title: help.title(language),
                             identifierPrefix: "lio.support.help-card")
        }
        .fullScreenCover(isPresented: $showsMedicalCard) {
            if let medicalCard {
                NavigationStack {
                    LioMedicalCardView(language: language, storage: medicalCard, opensDisplay: true)
                }
            }
        }
    }
}

/// A row in a show-card list: the title and, under it, the whole Chinese line (never cut short).
struct LioShowCardRow: View {
    let title: String
    var detail: String?
    var symbol: String?

    var body: some View {
        HStack(spacing: LioTheme.Spacing.sm) {
            if let symbol {
                Image(systemName: symbol)
                    .foregroundStyle(LioTheme.vermilion)
                    .accessibilityHidden(true)
            }
            VStack(alignment: .leading, spacing: 2) {
                Text(title).foregroundStyle(LioTheme.ink)
                if let detail {
                    Text(detail)
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
            }
            .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
            Image(systemName: "chevron.right")
                .font(.footnote.weight(.semibold))
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityHidden(true)
        }
        .padding(.horizontal, LioTheme.Spacing.md)
        .padding(.vertical, LioTheme.Spacing.xs)
        .frame(maxWidth: .infinity, minHeight: 56, alignment: .leading)
        .contentShape(Rectangle())
    }
}

/// Read-aloud under a card (`LioShowCardSheet`'s accessory): Chinese (`zh-CN`) for the local listener, plus the
/// traveler's own language BCP-47 voice (or `en-US` fallback when no localized text is provided).
struct LioShowCardSpeech: View {
    let language: LioLanguage
    let chinese: String
    let english: String
    /// Optional traveler-language text when it differs from `english`; when nil, `fr/ja/ru/es/ko` fall back to `en-US`.
    var localized: String? = nil
    /// Buttons are `<prefix>.read.<locale>` (always including `.read.zh-CN`).
    var identifierPrefix: String
    @State private var speaker = AVSpeechSynthesizer()

    var body: some View {
        let buttons = LioShowCardSpeechPlan.buttons(
            language: language,
            chinese: chinese,
            english: english,
            localized: localized
        )
        VStack(alignment: .leading, spacing: 12) {
            ForEach(Array(buttons.enumerated()), id: \.offset) { _, button in
                read(button.title, button.text, locale: button.locale)
            }
        }
        .buttonStyle(.bordered)
        .onDisappear { speaker.stopSpeaking(at: .immediate) }
    }

    private func read(_ title: String, _ text: String, locale: String) -> some View {
        Button {
            speaker.stopSpeaking(at: .immediate)
            let utterance = AVSpeechUtterance(string: text)
            utterance.voice = AVSpeechSynthesisVoice(language: locale)
            speaker.speak(utterance)
        } label: {
            Label(title, systemImage: "speaker.wave.2")
                .frame(minHeight: 44)
        }
        .accessibilityIdentifier(identifierPrefix + ".read." + locale)
    }
}
#endif
