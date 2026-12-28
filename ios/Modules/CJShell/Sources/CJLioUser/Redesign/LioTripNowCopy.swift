enum LioTripNowCopy {
    static func kicker(time: String?, departureIn minutes: Int?, language: LioLanguage) -> String {
        let label = language.pick(
            en: "NEXT STOP",
            zh: "下一站",
            fr: "PROCHAINE ÉTAPE",
            ja: "次のスポット",
            ru: "СЛЕДУЮЩАЯ ТОЧКА",
            es: "SIGUIENTE PARADA",
            ko: "다음 장소",
            de: "NÄCHSTER STOPP"
        )
        if let minutes {
            if minutes == 0 {
                return label + language.pick(
                    en: " · Leave now",
                    zh: " · 现在出发",
                    fr: " · Partir maintenant",
                    ja: " · 今すぐ出発",
                    ru: " · Выходить сейчас",
                    es: " · Sal ahora",
                    ko: " · 지금 출발",
                    de: " · Jetzt losgehen"
                )
            }
            return label + language.pick(
                en: " · Leave in \(minutes) min",
                zh: " · \(minutes) 分钟后出发",
                fr: " · Départ dans \(minutes) min",
                ja: " · あと \(minutes) 分で出発",
                ru: " · Выход через \(minutes) мин",
                es: " · Sal en \(minutes) min",
                ko: " · \(minutes)분 후 출발",
                de: " · In \(minutes) Min. losgehen"
            )
        }
        return time.map { label + " · " + $0 } ?? label
    }

    static func driver(_ language: LioLanguage) -> String {
        language.pick(en: "Show the driver", zh: "给司机看", fr: "Montrer au chauffeur", ja: "運転手に見せる", ru: "Показать водителю", es: "Mostrar al conductor", ko: "기사님께 보여주기", de: "Fahrer zeigen")
    }
    static func today(_ language: LioLanguage) -> String {
        language.pick(en: "See today", zh: "查看今天", fr: "Voir aujourd’hui", ja: "今日の予定を見る", ru: "План на сегодня", es: "Ver hoy", ko: "오늘 일정 보기", de: "Heute ansehen")
    }
}
