import SwiftUI

/// Only the traveller's saved stay supplies a destination. Never fall back to a plan or an English address.
extension LioArrivalHotel {
    var shortcutAddress: String? {
        // Require a named street or village followed by a house number. A district or 街道 alone
        // cannot distinguish branches, even if the traveller explicitly saved the hotel.
        let numberedAddress = #"\p{Han}(?:路|街|巷|(?<!街)道|弄|村|胡同)\s*[甲乙丙丁]?\s*[1-9１-９一二三四五六七八九十百千][0-9０-９零〇一二三四五六七八九十百千]*\s*号"#
        let name = nameZH.trimmingCharacters(in: .whitespacesAndNewlines)
        guard source == .myHotel, !name.isEmpty,
              let saved = addressZH?.trimmingCharacters(in: .whitespacesAndNewlines),
              saved != name, saved.range(of: #"未知|待确认|不详|不知道|暂无|缺失|无门牌|未提供"#, options: .regularExpression) == nil,
              saved.range(of: numberedAddress, options: .regularExpression) != nil else { return nil }
        return saved
    }
}

#if os(iOS)
struct LioArrivalHotelCard: View {
    let language: LioLanguage
    let hotel: LioArrivalHotel?
    /// P02: set when a hotel was saved earlier (another city, trip, or date window) and must be
    /// reselected or confirmed before showing a driver or ordering a ride.
    var lastSavedHotel: LioStayHotel? = nil
    var mismatchReason: LioStayHotelResolution.MismatchReason? = nil
    var confirmLastSaved: (() -> Void)? = nil
    let showDriver: () -> Void
    let chooseHotel: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            if hotel == nil, let lastSavedHotel, let mismatchReason {
                HStack(spacing: LioTheme.Spacing.xs) {
                    Text(LioStayHotelSafetyCopy.lastSavedBadge(language))
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.vermilion)
                        .padding(.horizontal, LioTheme.Spacing.xs)
                        .padding(.vertical, 3)
                        .background(LioTheme.surfaceSunken, in: Capsule())
                        .accessibilityIdentifier("lio.trip-home.arrival.last-saved.badge")
                }
                if !lastSavedHotel.place.nameZH.isEmpty {
                    Text(lastSavedHotel.place.nameZH)
                        .lioTypeface(LioTripHomeTypeRoles.nowTitle(lastSavedHotel.place.nameZH),
                                     text: lastSavedHotel.place.nameZH)
                }
                Text(LioStayHotelSafetyCopy.mismatchNotice(
                    reason: mismatchReason,
                    hotelName: lastSavedHotel.place.name(in: language),
                    language: language
                ))
                .font(.subheadline)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("lio.trip-home.arrival.last-saved.notice")
                Button(LioStayHotelSafetyCopy.chooseHotelAction(language), action: chooseHotel)
                    .buttonStyle(LioPrimaryButtonStyle())
                    .accessibilityIdentifier("lio.trip-home.arrival.hotel")
                if let confirmLastSaved {
                    Button(LioStayHotelSafetyCopy.confirmForThisStayAction(language), action: confirmLastSaved)
                        .buttonStyle(LioSecondaryButtonStyle())
                        .accessibilityIdentifier("lio.trip-home.arrival.last-saved.confirm")
                }
            } else {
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
        }
        Divider()
    }
}
#endif
