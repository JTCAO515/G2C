import SwiftUI

/// #2693: the trip home's entries and header with `RDTripHome` on.
enum LioTripHomeChrome {
    /// The category key each "For this trip" entry is drawn under, so it uses the same badge as "Useful right now".
    static func badgeKey(shortcut id: String) -> Character {
        switch id {
        case "arrival": "行"
        case "hotel": "住"
        default: "游"
        }
    }
}

#if os(iOS)
/// One "For this trip" entry's icon: the `LioGlyphBadge` of "Useful right now" with the entry's own pictogram.
struct LioTripShortcutBadge: View {
    let id: String
    let symbol: String

    var body: some View {
        LioGlyphBadge(LioTripHomeChrome.badgeKey(shortcut: id), symbol: symbol, size: .regular)
            .accessibilityHidden(true)
    }
}

#endif
