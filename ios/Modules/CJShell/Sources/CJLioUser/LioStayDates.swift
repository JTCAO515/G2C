#if os(iOS)
import SwiftUI

/// Local dates only. HOTEL.2 has no property-specific, dated rates.
struct LioStayDates: View {
    let language: LioLanguage
    private let calendar = LioHotelSearch.calendar
    @State private var stay = LioStayWindow()

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            DatePicker(language.text("Check-in", "入住"), selection: Binding(
                get: { stay.arrival }, set: { stay.checkIn($0) }
            ), in: calendar.startOfDay(for: .now)..., displayedComponents: .date)
            .accessibilityIdentifier("lio.stay.arrival")
            DatePicker(language.text("Check-out", "退房"), selection: Binding(
                get: { stay.departure }, set: { stay.checkOut($0) }
            ), in: stay.departureRange, displayedComponents: .date)
            .accessibilityIdentifier("lio.stay.departure")
            Text(language.text("Rates unavailable for these dates. Direct booking is not available yet.",
                               "所选日期暂无报价，暂不支持直接预订。"))
                .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                .accessibilityIdentifier("lio.stay.rates.unavailable")
                .id(stay.rateIdentity)
            Button(language.text("Book directly", "直接预订")) {}
                .buttonStyle(LioSecondaryButtonStyle())
                .disabled(true)
                .accessibilityIdentifier("lio.stay.booking.disabled")
        }
        .environment(\.calendar, calendar)
        .environment(\.timeZone, calendar.timeZone)
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }
}
#endif
