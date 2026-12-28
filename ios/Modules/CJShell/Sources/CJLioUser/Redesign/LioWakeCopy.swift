enum LioWakeCopy {
    static let title = (en: "Dot the eyes to wake the lion", zh: "点睛，唤醒 Lio")
    static let greeting = (en: "Hi, I'm Lio.", zh: "你好，我是 Lio")

    static func title(_ language: LioLanguage) -> String {
        language.pick(
            en: title.en,
            zh: title.zh,
            fr: "Touchez les yeux pour réveiller Lio",
            ja: "瞳を描いて Lio を起こそう",
            ru: "Коснитесь глаз, чтобы разбудить Lio",
            es: "Toca los ojos para despertar a Lio",
            ko: "눈에 점을 찍어 Lio를 깨워 보세요",
            de: "Tupfe die Augen an, um Lio zu wecken"
        )
    }

    static func greeting(_ language: LioLanguage) -> String {
        language.pick(
            en: greeting.en,
            zh: greeting.zh,
            fr: "Bonjour, je suis Lio.",
            ja: "こんにちは、Lio です。",
            ru: "Привет, я Lio.",
            es: "Hola, soy Lio.",
            ko: "안녕하세요, Lio예요.",
            de: "Hi, ich bin Lio."
        )
    }

    static func guidance(_ language: LioLanguage) -> String {
        language.pick(
            en: "In lion dance, a new lion wakes when its eyes are dotted.",
            zh: "醒狮要点了眼睛才算醒。",
            fr: "Dans la danse du lion, le lion s’éveille quand on peint ses yeux.",
            ja: "獅子舞では、瞳を描き入れて初めて獅子が目覚めます。",
            ru: "В танце льва новый лев оживает, когда ему рисуют глаза.",
            es: "En la danza del león, el león despierta cuando se pintan sus ojos.",
            ko: "사자춤에서는 눈에 점을 찍어야 사자가 깨어납니다.",
            de: "Beim Löwentanz erwacht ein neuer Löwe, wenn seine Augen betupft werden."
        )
    }

    static func activate(_ language: LioLanguage) -> String {
        language.pick(en: "Wake Lio", zh: "唤醒 Lio", fr: "Réveiller Lio", ja: "Lio を起こす", ru: "Разбудить Lio", es: "Despertar a Lio", ko: "Lio 깨우기", de: "Lio wecken")
    }

    static func leftEye(_ language: LioLanguage) -> String {
        language.pick(en: "Dot the left eye", zh: "点左眼", fr: "Peindre l’œil gauche", ja: "左目を描く", ru: "Коснуться левого глаза", es: "Pintar el ojo izquierdo", ko: "왼쪽 눈 점찍기", de: "Linkes Auge antupfen")
    }

    static func rightEye(_ language: LioLanguage) -> String {
        language.pick(en: "Dot the right eye", zh: "点右眼", fr: "Peindre l’œil droit", ja: "右目を描く", ru: "Коснуться правого глаза", es: "Pintar el ojo derecho", ko: "오른쪽 눈 점찍기", de: "Rechtes Auge antupfen")
    }

    static func skip(_ language: LioLanguage) -> String {
        language.pick(en: "Skip", zh: "跳过", fr: "Passer", ja: "スキップ", ru: "Пропустить", es: "Omitir", ko: "건너뛰기", de: "Überspringen")
    }
}
