#if os(iOS)
import SwiftUI

extension EnvironmentValues {
    @Entry var lioAskLioDraft: ((String) -> Void)?
}

struct LioAskLioBar: View {
    let context: String
    let language: LioLanguage
    var onAsk: ((String) -> Void)? = nil
    @Environment(\.lioAskLioDraft) private var openDraft

    static var enabled: Bool {
        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains("--lio-rd-ask-lio") { return true }
        #endif
        return LioRedesignFlags.current[.askLio]
    }

    var body: some View {
        if let openDraft, Self.enabled {
            Button {
                (onAsk ?? openDraft)(context)
            } label: {
                HStack(spacing: LioTheme.Spacing.xs) {
                    LioPortrait(size: 28)
                        .accessibilityHidden(true)
                    Text(language.pick(
                        en: "Ask Lio…",
                        zh: "问 Lio…",
                        fr: "Demander à Lio…",
                        ja: "Lio に聞く…",
                        ru: "Спросить Lio…",
                        es: "Pregunta a Lio…",
                        ko: "Lio에게 물어보기…",
                        de: "Frag Lio…"
                    ))
                        .lioTypeface(.secondary)
                        .foregroundStyle(LioTheme.ink)
                    Spacer(minLength: 0)
                }
                .padding(.horizontal, LioTheme.Spacing.sm)
                .frame(minHeight: 44)
                .lioCard(Capsule())
                .contentShape(Capsule())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.ask-lio")
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.vertical, LioTheme.Spacing.xxs)
        }
    }
}
#endif
