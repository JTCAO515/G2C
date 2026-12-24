import SwiftUI

public enum LioAppearance: String, CaseIterable, Sendable {
    case system, light, dark

    public static let preferenceKey = "lio.ui.appearance.v1"

    public var colorScheme: ColorScheme? {
        switch self {
        case .system: nil
        case .light: .light
        case .dark: .dark
        }
    }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .system: language.text("System", "跟随系统")
        case .light: language.text("Light", "浅色")
        case .dark: language.text("Dark", "深色")
        }
    }
}

public struct LioAppearancePicker: View {
    private let language: LioLanguage
    @AppStorage(LioAppearance.preferenceKey) private var appearance = LioAppearance.system
    @Environment(\.dynamicTypeSize) private var typeSize

    public init(language: LioLanguage) {
        self.language = language
    }

    public var body: some View {
        let title = language.text("Appearance", "外观")
        let selected = appearance.title(language)
        Menu {
            Picker(title, selection: $appearance) {
                ForEach(LioAppearance.allCases, id: \.self) { choice in
                    Text(choice.title(language)).tag(choice)
                }
            }
        } label: {
            let stacked = typeSize.isAccessibilitySize
            let layout = stacked
                ? AnyLayout(VStackLayout(alignment: .leading, spacing: 4))
                : AnyLayout(HStackLayout(spacing: 12))
            layout {
                HStack(spacing: 12) {
                    LioMeRowIcon("circle.lefthalf.filled")
                    Text(title)
                        .foregroundStyle(LioTheme.ink)
                        .multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if !stacked { Spacer(minLength: 8) }
                HStack(spacing: 12) {
                    Text(selected)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .multilineTextAlignment(stacked ? .leading : .trailing)
                        .fixedSize(horizontal: !stacked, vertical: true)
                    if stacked { Spacer(minLength: 8) }
                    Image(systemName: "chevron.up.chevron.down")
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityHidden(true)
                }
            }
            .padding(.vertical, 4)
            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
            .contentShape(Rectangle())
        }
        // #2683: the chosen value in secondary ink, like Language beside it; not the inherited vermilion.
        .tint(LioTheme.inkSecondary)
        // Keep the selected choice inside the accessibility label so UI tests checking `appearance.label.contains(...)` keep passing.
        .accessibilityLabel("\(title), \(selected)")
        .accessibilityIdentifier("lio.appearance")
    }
}

/// The icon well of every row on Me (#2683): memory, profile, plans, invite and the host's settings rows share it, so the
/// page has one row style. Ink on `surfaceSunken`: vermilion is kept for the passport's seal (§2).
public struct LioMeRowIcon: View {
    private let symbol: String

    public init(_ symbol: String) {
        self.symbol = symbol
    }

    public var body: some View {
        Image(systemName: symbol)
            .font(.body.weight(.semibold))
            .dynamicTypeSize(...DynamicTypeSize.xLarge)
            .foregroundStyle(LioTheme.ink)
            .frame(width: 36, height: 36)
            .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
            .accessibilityHidden(true)
    }
}
