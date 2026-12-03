import Foundation

/// A tool request that failed because the phone has no connection (#2342). Saying so tells the traveller what to
/// do; "isn't available right now" reads as our service being down.
enum LioToolOffline {
    static func matches(_ error: Error) -> Bool {
        guard let code = (error as? URLError)?.code else { return false }
        return [.notConnectedToInternet, .networkConnectionLost, .dataNotAllowed].contains(code)
    }

    static func message(_ language: LioLanguage) -> String {
        language.text("No connection. Check your network and try again.", "没有网络，请检查网络后再试。")
    }
}
