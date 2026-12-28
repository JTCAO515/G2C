enum LioTripHeroCopy {
    static func welcome(_ city: LioMetroCity?, _ language: LioLanguage) -> String {
        if let city {
            let localizedCity = city.name(in: language)
            return language.pick(
                en: "Welcome to \(city.nameEN)",
                zh: "欢迎来到\(city.nameZH)",
                fr: "Bienvenue à \(localizedCity)",
                ja: "\(localizedCity)へようこそ",
                ru: "Добро пожаловать в \(localizedCity)",
                es: "Bienvenido a \(localizedCity)",
                ko: "\(localizedCity)에 오신 것을 환영해요",
                de: "Willkommen in \(localizedCity)"
            )
        }
        return language.pick(
            en: "Welcome to China",
            zh: "欢迎来到中国",
            fr: "Bienvenue en Chine",
            ja: "中国へようこそ",
            ru: "Добро пожаловать в Китай",
            es: "Bienvenido a China",
            ko: "중국에 오신 것을 환영해요",
            de: "Willkommen in China"
        )
    }
}
