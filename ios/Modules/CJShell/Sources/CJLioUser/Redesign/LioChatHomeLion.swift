import Foundation

/// Build 60 feedback (#2328, JT 2026-12-03): the empty chat leads with Lio the lion instead of square picture cards.
/// One pose at a time, from the bundled stickers (#2275); a shortcut tap changes the pose and what Lio says.
enum LioChatHomePose: CaseIterable, Sendable {
    case hello, eat, walk, photo, night

    /// The sticker's id in the redesign asset manifest.
    var assetID: String {
        switch self {
        case .hello: "lio.sticker.hello"
        case .eat: "lio.sticker.eat"
        case .walk: "lio.sticker.walk"
        case .photo: "lio.sticker.photo"
        case .night: "lio.sticker.night"
        }
    }

    /// What Lio says above the picture in this pose.
    func line(_ language: LioLanguage) -> String {
        switch self {
        case .hello:
            language.pick(
                en: "Hi, I'm Lio. Where are you headed?",
                zh: "你好，我是 Lio。这次想去哪儿？",
                fr: "Bonjour, je suis Lio. Où allez-vous ?",
                ja: "こんにちは、Lio です。どちらへ行かれますか？",
                ru: "Привет, я Lio. Куда вы направляетесь?",
                es: "Hola, soy Lio. ¿Adónde vas?",
                ko: "안녕하세요, Lio예요. 어디로 가시나요?",
                de: "Hi, ich bin Lio. Wohin geht es?"
            )
        case .eat:
            language.pick(
                en: "Hungry? Tell me the city and what you like.",
                zh: "饿了吗？告诉我城市和口味。",
                fr: "Une petite faim ? Dites-moi la ville et vos envies.",
                ja: "お腹がすきましたか？都市とお好みの料理を教えてください。",
                ru: "Проголодались? Назовите город и что вы любите.",
                es: "¿Tienes hambre? Dime la ciudad y qué te apetece.",
                ko: "배고프신가요? 도시와 원하시는 음식을 알려주세요.",
                de: "Hunger? Sag mir die Stadt und worauf du Lust hast."
            )
        case .walk:
            language.pick(
                en: "Where to? I'll work out the way.",
                zh: "要去哪儿？我帮你想怎么走。",
                fr: "Où allez-vous ? Je calcule l’itinéraire.",
                ja: "どこへ向かいますか？行き方を調べます。",
                ru: "Куда едем? Я подскажу маршрут.",
                es: "¿Adónde vas? Te ayudo con la ruta.",
                ko: "어디로 가시나요? 가는 길을 찾아드릴게요.",
                de: "Wohin soll es gehen? Ich finde den Weg."
            )
        case .photo:
            language.pick(
                en: "What would you like to see?",
                zh: "想去看点什么？",
                fr: "Qu’aimeriez-vous voir ?",
                ja: "何を見てみたいですか？",
                ru: "Что вы хотите посмотреть?",
                es: "¿Qué te gustaría ver?",
                ko: "무엇을 보고 싶으신가요?",
                de: "Was möchtest du sehen?"
            )
        case .night:
            language.pick(
                en: "Which area are you staying in?",
                zh: "想住在哪一片？",
                fr: "Dans quel quartier séjournez-vous ?",
                ja: "どのエリアに泊まる予定ですか？",
                ru: "В каком районе вы останавливаетесь?",
                es: "¿En qué zona te alojas?",
                ko: "어느 지역에 머무실 예정인가요?",
                de: "In welchem Viertel übernachtest du?"
            )
        }
    }

    var line: LioTripText {
        .init(en: line(.english), zh: line(.chinese))
    }
}

#if os(iOS)
import SwiftUI

/// The lion at the top of the empty chat: a speech bubble and the current pose. It breathes slowly while idle and
/// hops once when the pose changes; with Reduce Motion it stays still. Without the bundled stickers it shows the
/// round portrait, so the empty chat is never blank.
struct LioChatHomeLion: View {
    let pose: LioChatHomePose
    let hops: Int
    let language: LioLanguage

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var breathing = false
    @State private var hopping = false

    var body: some View {
        VStack(spacing: LioTheme.Spacing.sm) {
            Text(pose.line(language))
                .lioTypeface(.secondary)
                .foregroundStyle(LioTheme.ink)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.horizontal, LioTheme.Spacing.md)
                .padding(.vertical, LioTheme.Spacing.sm)
                .lioElevatedCard(Capsule())
                // One element: left apart, the card and its text both carried the identifier, so the line was found twice.
                .accessibilityElement(children: .combine)
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier("lio.opening")
                .id(pose)
                .transition(.opacity)
            figure
                .frame(width: LioTheme.ChatHomeLion.side, height: LioTheme.ChatHomeLion.side)
                .scaleEffect(breathing ? 1.02 : 1, anchor: .bottom)
                .offset(y: hopping ? -LioTheme.ChatHomeLion.hop : 0)
                .accessibilityHidden(true)
        }
        .frame(maxWidth: .infinity)
        .animation(LioTheme.Motion.animation(LioTheme.Motion.change, reduceMotion: reduceMotion), value: pose)
        .onAppear {
            guard !reduceMotion else { return }
            withAnimation(.easeInOut(duration: LioTheme.ChatHomeLion.breath).repeatForever(autoreverses: true)) {
                breathing = true
            }
        }
        // Coming back to the chat starts the breath again rather than leaving it stopped half way.
        .onDisappear { breathing = false }
        .task(id: hops) {
            guard hops > 0, !reduceMotion else { return }
            withAnimation(LioTheme.Motion.emphasis) { hopping = true }
            try? await Task.sleep(for: .milliseconds(180))
            withAnimation(LioTheme.Motion.emphasis) { hopping = false }
        }
    }

    @ViewBuilder private var figure: some View {
        if let image = LioRedesignAssets.image(id: pose.assetID) {
            image.resizable().scaledToFit()
        } else {
            LioPortrait(size: LioTheme.ChatHomeLion.side * 0.6)
        }
    }
}

/// One idea as a line of text: the place, then the hook. Tapping puts the idea's question in the draft.
struct LioIdeaLine: View {
    let idea: LioChatIdea
    let language: LioLanguage
    let useDraft: (String) -> Void

    var body: some View {
        let asset = LioRedesignAssets.asset(id: idea.id)
        let hook = idea.hook(asset, language: language)
        Button { useDraft(idea.prompt(asset, language: language)) } label: {
            HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.xs) {
                Text(idea.title.text(language))
                    .lioTypeface(.secondary)
                    .foregroundStyle(LioTheme.ink)
                Text(hook)
                    .lioTypeface(.meta)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .frame(minHeight: 44)
            .lioElevatedCard(Capsule())
            .contentShape(Capsule())
        }
        .buttonStyle(.lioHapticPressableCard)
        .accessibilityLabel(idea.title.text(language) + ", " + hook)
        .accessibilityHint(language.pick(
            en: "Adds to your draft.",
            zh: "填入草稿。",
            fr: "Ajoute à votre brouillon.",
            ja: "下書きに入力します。",
            ru: "Добавляет в черновик.",
            es: "Se añade a tu borrador.",
            ko: "입력창에 채워집니다.",
            de: "Wird in deinen Entwurf eingefügt."
        ))
        .accessibilityIdentifier("lio.chat-home." + idea.id)
    }
}

extension LioTheme {
    enum ChatHomeLion {
        static let side: CGFloat = 200
        static let shortcutSide: CGFloat = 52
        static let hop: CGFloat = 12
        static let breath: Double = 2.4
    }
}
#endif
