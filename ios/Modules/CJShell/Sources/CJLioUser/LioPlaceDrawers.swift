#if os(iOS)
import SwiftUI

/// One expanded section at a time. Keep the selection readable when collapsed.
struct LioPlaceDrawers<Panel: Hashable, Content: View>: View {
    let prefix: String
    let options: [(id: Panel, key: String, label: String, value: String)]
    @Binding var open: Panel?
    @ViewBuilder var content: (Panel) -> Content
    @Environment(\.dynamicTypeSize) private var typeSize

    func toggle(_ panel: Panel) {
        open = open == panel ? nil : panel
    }

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            LazyVGrid(columns: Array(repeating: GridItem(.flexible()),
                                     count: typeSize.isAccessibilitySize ? 1 : (options.count == 3 ? 3 : 2))) {
                ForEach(options, id: \.id) { option in
                    let expanded = open == option.id
                    Button { toggle(option.id) } label: {
                        HStack {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(option.label).font(.caption).foregroundStyle(LioTheme.inkSecondary)
                                Text(option.value).font(.subheadline.weight(.semibold))
                            }
                            .multilineTextAlignment(.leading)
                            .fixedSize(horizontal: false, vertical: true)
                            Spacer(minLength: 0)
                            Image(systemName: expanded ? "chevron.up" : "chevron.down")
                                .font(.caption).accessibilityHidden(true)
                        }
                        .padding(.horizontal, 10).padding(.vertical, 6)
                        .frame(maxWidth: .infinity, minHeight: 44)
                        .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                        .overlay {
                            RoundedRectangle(cornerRadius: LioTheme.Radius.small)
                                .stroke(expanded ? LioTheme.vermilion : LioTheme.hairline)
                        }
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(option.label)
                    .accessibilityValue(option.value)
                    .accessibilityAddTraits(expanded ? .isSelected : [])
                    .accessibilityIdentifier(prefix + "." + option.key)
                }
            }
            if let open { content(open) }
        }
    }
}
#endif
