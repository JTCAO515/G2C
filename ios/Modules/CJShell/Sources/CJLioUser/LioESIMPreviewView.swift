#if os(iOS)
import SwiftUI

/// Compatibility wrapper forwarding to the production `LioESIMStoreView` (ADR-0018 Wave C2b).
struct LioESIMPreviewView: View {
    let language: LioLanguage

    var body: some View {
        LioESIMStoreView(language: language)
    }
}

#if DEBUG
#Preview {
    NavigationStack {
        LioESIMPreviewView(language: .english)
    }
}
#endif
#endif
