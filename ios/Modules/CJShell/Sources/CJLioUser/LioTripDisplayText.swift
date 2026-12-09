import CJMessageHTTP

/// #2831 review / #2297: a trip's title and its stops' names come from the server (or the model behind it), so every
/// page that lists or opens a trip runs them through the public display rules (`LioPublicDisplay`): a refused title
/// is replaced, a refused stop name is never shown. Text that passes is shown exactly as before.
enum LioTripDisplayText {
    /// Where the data has no language yet (a trip a page will read in either): both names, the way the server writes
    /// a place's name.
    static let fallbackTitle = "这趟中国之行 / Your China trip"

    static func permits(_ text: String) -> Bool { LioPublicDisplay.permitsText(text) }

    static func title(_ text: String) -> String { permits(text) ? text : fallbackTitle }

    static func title(_ text: String, _ language: LioLanguage) -> String {
        permits(text) ? text : language.text("Your China trip", "这趟中国之行")
    }
}
