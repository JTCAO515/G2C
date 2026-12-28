enum LioTripCanvasCopy {
    static func askLio(_ language: LioLanguage) -> String {
        language.pick(en: "Ask Lio to change this", zh: "让 Lio 改这里", fr: "Demander à Lio de modifier", ja: "Lio に変更を頼む", ru: "Попросить Lio изменить", es: "Pedir a Lio que cambie esto", ko: "Lio에게 변경 요청", de: "Lio bitten, dies zu ändern")
    }

    static func changePrefix(day: Int?, name: String, language: LioLanguage) -> String {
        if let day {
            return language.pick(
                en: "Change \(name) on day \(day): ",
                zh: "改一下第 \(day) 天的\(name)：",
                fr: "Modifier \(name) au jour \(day) : ",
                ja: "\(day)日目の「\(name)」を変更：",
                ru: "Изменить \(name) в день \(day): ",
                es: "Cambiar \(name) el día \(day): ",
                ko: "\(day)일차 '\(name)' 변경: ",
                de: "\(name) an Tag \(day) ändern: "
            )
        }
        return language.pick(
            en: "Change \(name) in Want to go: ",
            zh: "改一下我想去的\(name)：",
            fr: "Modifier \(name) dans Mes envies : ",
            ja: "行きたいリストの「\(name)」を変更：",
            ru: "Изменить \(name) в «Хочу посетить»: ",
            es: "Cambiar \(name) en Quiero ir: ",
            ko: "가고 싶은 곳의 '\(name)' 변경: ",
            de: "\(name) unter Merkliste ändern: "
        )
    }

    static func prefill(_ prefix: String, keeping draft: String) -> String {
        draft.hasPrefix(prefix) ? draft : prefix + draft
    }

    static func mapPlaceholder(_ language: LioLanguage) -> String {
        language.pick(
            en: "When the map is available, it will follow the stop you scroll to.",
            zh: "地图接入后，会跟随时间线滚到的站点。",
            fr: "Lorsque la carte sera disponible, elle suivra l’étape affichée.",
            ja: "地図が利用可能になると、スクロールしたスポットに連動します。",
            ru: "Когда карта будет доступна, она будет следовать за выбранной точкой.",
            es: "Cuando el mapa esté disponible, seguirá la parada que estés viendo.",
            ko: "지도가 활성화되면 스크롤한 일정 지점을 따라 이동합니다.",
            de: "Sobald die Karte verfügbar ist, folgt sie dem Stopp, zu dem du scrollst."
        )
    }

    static func markArrival(_ language: LioLanguage) -> String {
        language.pick(en: "I’m here", zh: "我到了", fr: "J’y suis", ja: "到着しました", ru: "Я здесь", es: "Ya llegué", ko: "도착했어요", de: "Ich bin da")
    }

    static func arrived(_ language: LioLanguage) -> String {
        language.pick(en: "Been here", zh: "到此", fr: "Visité", ja: "訪問済み", ru: "Побывал(а)", es: "Visitado", ko: "방문함", de: "Besucht")
    }

    static func stampProblem(_ language: LioLanguage) -> String {
        language.pick(
            en: "Arrival stamps are unavailable on this phone right now.",
            zh: "这台手机上的到达印暂时打不开。",
            fr: "Les tampons d’arrivée ne sont pas disponibles sur cet appareil pour le moment.",
            ja: "現在この端末では到着スタンプを利用できません。",
            ru: "Штампы прибытия сейчас недоступны на этом телефоне.",
            es: "Los sellos de llegada no están disponibles en este teléfono ahora mismo.",
            ko: "지금은 이 기기에서 도착 스탬프를 사용할 수 없습니다.",
            de: "Ankunftsstempel sind auf diesem Telefon gerade nicht verfügbar."
        )
    }
}
