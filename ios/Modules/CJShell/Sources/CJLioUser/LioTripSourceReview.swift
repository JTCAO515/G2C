import Foundation

/// `G2CTripSourceReviewEnabled` in the build's Info.plist (#2838); off unless it says YES. With it on, an open booking
/// row on the trip home says when its rule's check is past the review period, in the words and by the clock of the
/// answer's source card (`LioCatalogCardCopy`). Business rows are left out: each entry has its own `expires_on` and
/// already says so once it is past. With the switch off the rows are exactly as before.
enum LioTripSourceReview {
    static let infoKey = "G2CTripSourceReviewEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    static var enabledInBuild: Bool { enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) }

    /// The line under the row's source, or nil: the switch is off, the check is still fresh, or the day cannot be read.
    static func line(checkedOn: String, now: Date, _ language: LioLanguage, enabled: Bool = enabledInBuild) -> String? {
        guard enabled, LioCatalogCardCopy.isPastReview(checkedOn, now: now) else { return nil }
        return LioCatalogCardCopy.pastReview(language)
    }

    /// The same for a booking row, whose check day is its bundled rule's; an id with no rule has no source line.
    static func line(bookingID: String, now: Date, _ language: LioLanguage, enabled: Bool = enabledInBuild) -> String? {
        guard let rule = LioAttractionBookingRule.all.first(where: { $0.id == bookingID }) else { return nil }
        return line(checkedOn: rule.checkedOn, now: now, language, enabled: enabled)
    }
}
