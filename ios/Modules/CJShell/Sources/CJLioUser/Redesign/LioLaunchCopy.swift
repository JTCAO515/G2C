enum LioLaunchCopy {
    static let departure = LioTripText(en: "Departure day", zh: "出发")

    static func welcome(_ city: LioMetroCity) -> LioTripText {
        .init(en: "Welcome to \(city.nameEN)", zh: "欢迎来到\(city.nameZH)")
    }
}
