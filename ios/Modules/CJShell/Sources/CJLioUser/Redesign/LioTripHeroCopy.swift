enum LioTripHeroCopy {
    static func welcome(_ city: LioMetroCity?, _ language: LioLanguage) -> String {
        if let city {
            return language.text("Welcome to \(city.nameEN)", "欢迎来到\(city.nameZH)")
        }
        return language.text("Welcome to China", "欢迎来到中国")
    }
}
