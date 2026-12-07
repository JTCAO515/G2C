/// #2341: the trip poster with the share lions on (`G2C_RD_SHARE_LION_ENABLED`, off by default).
enum LioPosterLion {
    /// The lion walking with a backpack, in place of the round portrait in the poster's signature.
    static let signatureID = "lio.sticker.walk"

    /// The illustrated template's cover. The first one listed for a city is the wide cover, which a 9:16 poster can
    /// only fill by cropping it to a narrow strip; with the lions on the poster takes the tall cover instead, and falls
    /// back to the first when a city has no tall one.
    static func coverID(city: String?, prefersTall: Bool) -> String? {
        guard let city else { return nil }
        let covers = LioRedesignAssets.assets(city: city, kind: .cover)
        if prefersTall, let tall = covers.first(where: { $0.height > $0.width }) { return tall.id }
        return covers.first?.id
    }
}
