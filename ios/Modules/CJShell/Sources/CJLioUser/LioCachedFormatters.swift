import Foundation
import os

/// Thread-safe static cache of Foundation formatters so scrolling, decoding, and view updates never allocate
/// fresh `DateFormatter`, `ISO8601DateFormatter`, or `NumberFormatter` instances on hot paths.
enum LioCachedFormatters {
    /// Serializes access to a single Foundation formatter instance using an uncontended unfair lock.
    final class Locked<Formatter>: @unchecked Sendable {
        private let lock = OSAllocatedUnfairLock()
        private let formatter: Formatter

        init(_ make: () -> Formatter) {
            formatter = make()
        }

        func withFormatter<T>(_ body: (Formatter) -> T) -> T {
            lock.lock()
            defer { lock.unlock() }
            return body(formatter)
        }
    }

    // MARK: - DateFormatters

    static let isoDayUTC = Locked<DateFormatter> {
        let formatter = DateFormatter()
        formatter.calendar = Calendar(identifier: .gregorian)
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(identifier: "UTC")
        formatter.dateFormat = "yyyy-MM-dd"
        return formatter
    }

    static let isoDayShanghai = Locked<DateFormatter> {
        let formatter = DateFormatter()
        formatter.calendar = Calendar(identifier: .gregorian)
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(identifier: "Asia/Shanghai")
        formatter.dateFormat = "yyyy-MM-dd"
        return formatter
    }

    static let shortDateChineseUTC = Locked<DateFormatter> {
        let formatter = DateFormatter()
        formatter.calendar = Calendar(identifier: .gregorian)
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(identifier: "UTC")
        formatter.dateFormat = "M月d日"
        return formatter
    }

    static let shortDateEnglishUTC = Locked<DateFormatter> {
        let formatter = DateFormatter()
        formatter.calendar = Calendar(identifier: .gregorian)
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(identifier: "UTC")
        formatter.dateFormat = "MMM d"
        return formatter
    }

    static let timestamp = Locked<DateFormatter> {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.calendar = Calendar(identifier: .gregorian)
        formatter.dateFormat = "yyyy-MM-dd HH:mm"
        return formatter
    }

    static let timestampShanghai = Locked<DateFormatter> {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.calendar = Calendar(identifier: .gregorian)
        formatter.timeZone = TimeZone(identifier: "Asia/Shanghai")
        formatter.dateFormat = "yyyy-MM-dd HH:mm"
        return formatter
    }

    static let supplierTimeWithSecondsUTC = Locked<DateFormatter> {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(identifier: "UTC")
        formatter.dateFormat = "yyyy-MM-dd HH:mm:ss"
        return formatter
    }

    static let supplierTimeMinutesUTC = Locked<DateFormatter> {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(identifier: "UTC")
        formatter.dateFormat = "yyyy-MM-dd HH:mm"
        return formatter
    }

    static let bookingInstantShanghai = Locked<DateFormatter> {
        let formatter = DateFormatter()
        formatter.calendar = LioAttractionBookingRule.calendar
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = LioAttractionBookingRule.calendar.timeZone
        formatter.dateFormat = "yyyy-MM-dd'T'HH:mm:ssxxx"
        return formatter
    }

    static let hotelLinkDay = Locked<DateFormatter> {
        let formatter = DateFormatter()
        formatter.calendar = LioHotelSearch.calendar
        formatter.timeZone = LioHotelSearch.calendar.timeZone
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.dateFormat = "yyyy-MM-dd"
        return formatter
    }

    static let mediumDateLocalized = Locked<DateFormatter> {
        let formatter = DateFormatter()
        formatter.dateStyle = .medium
        formatter.timeStyle = .none
        return formatter
    }

    // MARK: - ISO8601DateFormatters

    static let iso8601InternetDateTime = Locked<ISO8601DateFormatter> {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        return formatter
    }

    static let iso8601InternetDateTimeFractional = Locked<ISO8601DateFormatter> {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return formatter
    }

    static let iso8601FullDate = Locked<ISO8601DateFormatter> {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withFullDate]
        return formatter
    }

    static let iso8601InternetDateTimeVariableTimeZone = Locked<ISO8601DateFormatter> {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        return formatter
    }

    // MARK: - NumberFormatters

    static let cnyWhole = Locked<NumberFormatter> {
        let formatter = NumberFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.numberStyle = .decimal
        formatter.usesGroupingSeparator = false
        formatter.minimumFractionDigits = 0
        formatter.maximumFractionDigits = 2
        return formatter
    }

    static let cnyFractional = Locked<NumberFormatter> {
        let formatter = NumberFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.numberStyle = .decimal
        formatter.usesGroupingSeparator = false
        formatter.minimumFractionDigits = 2
        formatter.maximumFractionDigits = 2
        return formatter
    }

    // MARK: - Convenience helpers

    static func parseISO8601InternetDateTime(_ text: String, allowFractionalSeconds: Bool = false) -> Date? {
        if allowFractionalSeconds && text.contains(".") {
            return iso8601InternetDateTimeFractional.withFormatter { $0.date(from: text) }
        }
        if let standard = iso8601InternetDateTime.withFormatter({ $0.date(from: text) }) {
            return standard
        }
        guard allowFractionalSeconds else { return nil }
        return iso8601InternetDateTimeFractional.withFormatter { $0.date(from: text) }
    }

    static func formatTimestamp(_ date: Date, timeZone: TimeZone = .current) -> String {
        timestamp.withFormatter { formatter in
            if formatter.timeZone != timeZone { formatter.timeZone = timeZone }
            return formatter.string(from: date)
        }
    }

    static func formatISO8601InternetDateTime(_ date: Date, timeZone: TimeZone = .current) -> String {
        iso8601InternetDateTimeVariableTimeZone.withFormatter { formatter in
            if formatter.timeZone != timeZone { formatter.timeZone = timeZone }
            return formatter.string(from: date)
        }
    }

    static func isValidISO8601FullDate(_ text: String) -> Bool {
        iso8601FullDate.withFormatter { formatter in
            guard let parsed = formatter.date(from: text) else { return false }
            return formatter.string(from: parsed) == text
        }
    }

    static func formatMediumDate(_ date: Date, localeIdentifier: String) -> String {
        mediumDateLocalized.withFormatter { formatter in
            if formatter.locale.identifier != localeIdentifier {
                formatter.locale = Locale(identifier: localeIdentifier)
            }
            return formatter.string(from: date)
        }
    }

    static func formatCNY(rounded: Decimal, whole: Bool) -> String {
        let box = whole ? cnyWhole : cnyFractional
        let digits = box.withFormatter { $0.string(from: NSDecimalNumber(decimal: rounded)) } ?? "\(rounded)"
        return "¥" + digits
    }
}
