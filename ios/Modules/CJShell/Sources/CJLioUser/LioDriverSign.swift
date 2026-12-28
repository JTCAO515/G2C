import Foundation

/// Mandatory R12 privacy entry point for all driver ShowCards (`LioDriverSign` and wallet cards).
/// Strips/blocks passport numbers, phone numbers, PNR/confirmation codes, room numbers, messaging handles,
/// personal notes, and medical/allergy info; fails closed (`nil`) when no safe public destination remains.
enum LioDriverSignSanitizer {
    static func content(
        nameZH: String,
        nameEN: String?,
        addressZH: String?,
        requestZH: String?
    ) -> LioShowCardContent? {
        guard let safe = LioTripPublicShowCardSanitizer.makePublicShowCard(
            id: "driver-sign",
            requestZH: requestZH,
            placeNameZH: nameZH,
            placeNameEN: nameEN,
            addressZH: addressZH
        ) else {
            return nil
        }
        return safe.showCardContent
    }
}

#if os(iOS)
import SwiftUI

/// The one "show the driver" card: the Chinese name large, the Chinese address under it, the English name small.
/// It takes plain text, so a station or airport without coordinates can use it without a made-up location.
/// The screen stays awake while it is shown. Taxi, trip, hotel, roadbook and transport cards all present this view.
/// All inputs are unconditionally filtered through `LioDriverSignSanitizer` (R12 privacy isolation).
struct LioDriverSign: View {
    let language: LioLanguage
    let nameZH: String
    var nameEN: String?
    var addressZH: String?
    /// An optional Chinese request above the name, such as 请送我到这个火车站.
    var requestZH: String?
    /// Accessibility identifiers are `<prefix>.request`, `<prefix>.name`, `<prefix>.address` and `<prefix>.done`.
    var identifierPrefix = "lio.driver"

    var body: some View {
        if let content = LioDriverSignSanitizer.content(
            nameZH: nameZH,
            nameEN: nameEN,
            addressZH: addressZH,
            requestZH: requestZH
        ) {
            LioShowCardSheet(language: language,
                             content: content,
                             title: LioTripsMapScopeCopy.showCard(language),
                             identifierPrefix: identifierPrefix)
        } else {
            LioTripSafeShowCardFallbackSheet(language: language)
        }
    }
}
#endif
