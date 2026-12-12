import SwiftUI

/// Only the traveller's saved stay supplies a destination. Never fall back to a plan or an English address.
extension LioArrivalHotel {
    var shortcutAddress: String? {
        // Exclude recommendations, city-only labels and repeated names.
        let name = nameZH.trimmingCharacters(in: .whitespacesAndNewlines)
        guard source == .myHotel, !name.isEmpty,
              let saved = addressZH?.trimmingCharacters(in: .whitespacesAndNewlines),
              saved != name, saved.range(of: #"未知|待确认|不详|不知道"#, options: .regularExpression) == nil,
              saved.range(of: #"\p{Han}.*(?:[路街巷道弄号村镇段栋座楼]|大厦|广场|小区|胡同|机场)"#, options: .regularExpression) != nil else { return nil }
        return saved
    }
}

#if os(iOS)
struct LioArrivalHotelCard: View {
    let language: LioLanguage
    let hotel: LioArrivalHotel?
    let showDriver: () -> Void
    let chooseHotel: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(language.text("Your hotel", "我的酒店"))
                .lioTypeface(.kicker).foregroundStyle(LioTheme.inkSecondary)
                .accessibilityAddTraits(.isHeader)
            if let hotel, !hotel.nameZH.isEmpty {
                Text(hotel.nameZH).lioTypeface(LioTripHomeTypeRoles.nowTitle(hotel.nameZH), text: hotel.nameZH)
                if language == .english, let english = hotel.nameEN, !english.isEmpty, english != hotel.nameZH {
                    Text(english).font(.subheadline)
                }
            }
            if let address = hotel?.shortcutAddress {
                Text(address).font(.headline)
                    .accessibilityLabel(LioSpeech.chinese(address))
                    .accessibilityIdentifier("lio.trip-home.arrival.address")
                Text(language.text("Saved on this phone. Works offline.", "已保存在本机，离线也能出示。"))
                    .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                Button(language.text("Show the driver", "给司机看"), action: showDriver)
                    .buttonStyle(LioPrimaryButtonStyle())
                    .accessibilityIdentifier("lio.trip-home.arrival.driver")
            } else {
                Text(hotel == nil
                     ? language.text("No saved hotel available. If you're offline, check your booking.",
                                     "暂无可用的已保存酒店。网络不佳时，请查看预订凭证。")
                     : language.text("No usable Chinese address. Check your booking or select the hotel again when online.",
                                     "暂无可用的中文地址。请查看预订凭证，或联网后重新选择酒店。"))
                    .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
            }
            Button(hotel == nil ? language.text("Set my hotel", "设置我的酒店") : language.text("Change hotel", "更换酒店"),
                   action: chooseHotel)
                .buttonStyle(LioSecondaryButtonStyle())
                .accessibilityIdentifier("lio.trip-home.arrival.hotel")
        }
        Divider()
    }
}
#endif
