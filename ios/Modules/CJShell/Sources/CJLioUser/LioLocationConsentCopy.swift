import Foundation

/// #1748 (W4-4): what the traveller reads before choosing to use location. Wording approved by the coordinator
/// under JT's pre-authorisation (2026-11-26).
enum LioLocationConsentCopy {
    struct Point: Identifiable {
        let id: String
        let symbol: String
        let title: String
        let text: String
    }

    static func title(_ language: LioLanguage) -> String {
        language.pick(
            en: "Use your location?",
            zh: "使用你的位置？",
            fr: "Utiliser votre position ?",
            ja: "位置情報を使用しますか？",
            ru: "Использовать вашу геолокацию?",
            es: "¿Usar tu ubicación?",
            ko: "위치를 사용할까요?",
            de: "Deinen Standort verwenden?"
        )
    }

    /// #2353: the "Where am I?" wording is shown only in builds where that feature is on, so the copy never names a
    /// feature the traveller cannot see. The wording is the coordinator's draft of 2026-12-03 on the ticket.
    static func points(_ language: LioLanguage,
                       whereAmI: Bool = LioLocalAddressFeature.enabledInBuild,
                       paths: LioPrivacyPaths? = nil) -> [Point] {
        let path = paths?.location(language) ?? language.pick(
            en: "Me → Location",
            zh: "「我的 → 位置」",
            fr: "Moi → Localisation",
            ja: "マイページ → 位置情報",
            ru: "Профиль → Геолокация",
            es: "Yo → Ubicación",
            ko: "내 정보 → 위치",
            de: "Ich → Standort"
        )
        return [
            Point(
                id: "purpose",
                symbol: "mappin.and.ellipse",
                title: language.pick(
                    en: "What for",
                    zh: "用途",
                    fr: "Pourquoi",
                    ja: "用途",
                    ru: "Для чего",
                    es: "Para qué",
                    ko: "사용 목적",
                    de: "Wofür"
                ),
                text: whereAmI
                ? language.pick(
                    en: "To set your taxi pickup point, find places near you and show your current address in Chinese (“Where Am I?”).",
                    zh: "用于设置打车起点、查找附近的地点、显示你所在位置的中文地址（「我在哪」）。",
                    fr: "Pour définir votre point de prise en charge en taxi, trouver des lieux à proximité et afficher votre adresse actuelle en chinois (« Où suis-je ? »).",
                    ja: "タクシーの乗車地点の設定、周辺の場所検索、現在地の中国語住所表示（「現在地は？」）に使います。",
                    ru: "Чтобы указать точку посадки для такси, найти места рядом и показать ваш текущий адрес на китайском («Где я?»).",
                    es: "Para fijar tu punto de recogida en taxi, encontrar lugares cercanos y mostrar tu dirección actual en chino («¿Dónde estoy?»).",
                    ko: "택시 탑승 지점 설정, 주변 장소 찾기, 현재 위치의 중국어 주소 표시(‘내 위치’)에 사용됩니다.",
                    de: "Um deinen Taxi-Abholpunkt festzulegen, Orte in deiner Nähe zu finden und deine aktuelle Adresse auf Chinesisch anzuzeigen („Wo bin ich?“)."
                )
                : language.pick(
                    en: "To set your taxi pickup point and find places near you.",
                    zh: "用于设置打车起点、查找附近的地点。",
                    fr: "Pour définir votre point de prise en charge en taxi et trouver des lieux à proximité.",
                    ja: "タクシーの乗車地点の設定と周辺の場所検索に使います。",
                    ru: "Чтобы указать точку посадки для такси и найти места рядом.",
                    es: "Para fijar tu punto de recogida en taxi y encontrar lugares cercanos.",
                    ko: "택시 탑승 지점 설정과 주변 장소 찾기에 사용됩니다.",
                    de: "Um deinen Taxi-Abholpunkt festzulegen und Orte in deiner Nähe zu finden."
                )
            ),
            Point(
                id: "when",
                symbol: "clock",
                title: language.pick(
                    en: "When",
                    zh: "何时",
                    fr: "Quand",
                    ja: "使用するタイミング",
                    ru: "Когда",
                    es: "Cuándo",
                    ko: "사용 시점",
                    de: "Wann"
                ),
                text: language.pick(
                    en: "Only when you use these, while the app is open. Never in the background.",
                    zh: whereAmI ? "只在你使用这些功能、App 打开期间使用，不在后台使用。"
                                 : "只在你使用这两项、App 打开期间使用，不在后台使用。",
                    fr: "Uniquement lorsque vous utilisez ces fonctions, pendant que l’app est ouverte. Jamais en arrière-plan.",
                    ja: "これらの機能を使い、アプリが開いている間だけ使用します。バックグラウンドでは使いません。",
                    ru: "Только когда вы пользуетесь этими функциями при открытом приложении. В фоновом режиме не используется.",
                    es: "Solo cuando usas estas funciones, mientras la app está abierta. Nunca en segundo plano.",
                    ko: "이 기능을 사용할 때 앱이 열려 있는 동안에만 사용합니다. 백그라운드에서는 사용하지 않습니다.",
                    de: "Nur wenn du diese Funktionen nutzt und die App geöffnet ist. Niemals im Hintergrund."
                )
            ),
            Point(
                id: "where",
                symbol: "arrow.up.forward.app",
                title: language.pick(
                    en: "Where it goes",
                    zh: "去向",
                    fr: "Où elle est envoyée",
                    ja: "送信先",
                    ru: "Куда передаётся",
                    es: "A dónde se envía",
                    ko: "전송 대상",
                    de: "Wohin sie gehen"
                ),
                text: whereAmI
                ? language.pick(
                    en: "Your precise location is sent to our service in Hong Kong. For Taxi it is passed to DiDi; for Nearby and “Where Am I?” it is reduced to about 100 m before it goes to Amap.",
                    zh: "精确位置会发送到我们在香港的服务。打车时转给滴滴；查找附近和「我在哪」时，先降到约 100 米的精度再发给高德。",
                    fr: "Votre position précise est envoyée à notre service à Hong Kong. Pour Taxi, elle est transmise à DiDi ; pour À proximité et « Où suis-je ? », sa précision est réduite à environ 100 m avant l’envoi à Amap.",
                    ja: "正確な位置情報は香港の当社サービスに送信されます。タクシーでは DiDi に引き継がれ、周辺検索と「現在地は？」では約 100 m の精度に落としてから Amap に送られます。",
                    ru: "Ваша точная геолокация отправляется в наш сервис в Гонконге. Для такси она передаётся в DiDi, а для «Рядом» и «Где я?» округляется примерно до 100 м перед отправкой в Amap.",
                    es: "Tu ubicación precisa se envía a nuestro servicio en Hong Kong. Para Taxi se pasa a DiDi; para Cerca y «¿Dónde estoy?» se reduce a unos 100 m antes de enviarse a Amap.",
                    ko: "정확한 위치는 홍콩의 당사 서비스로 전송됩니다. 택시 이용 시 DiDi로 전달되며, 주변 찾기와 ‘내 위치’에서는 약 100m 정밀도로 낮춘 뒤 Amap으로 전송됩니다.",
                    de: "Dein genauer Standort wird an unseren Dienst in Hongkong gesendet. Für Taxi wird er an DiDi weitergegeben; für In der Nähe und „Wo bin ich?“ wird er vor der Weitergabe an Amap auf etwa 100 m vergröbert."
                )
                : language.pick(
                    en: "Your precise location is sent to our service in Hong Kong. For Taxi it is passed to DiDi; for Nearby it is reduced to about 100 m before it goes to Amap.",
                    zh: "精确位置会发送到我们在香港的服务。打车时转给滴滴；查找附近时，先降到约 100 米的精度再发给高德。",
                    fr: "Votre position précise est envoyée à notre service à Hong Kong. Pour Taxi, elle est transmise à DiDi ; pour À proximité, sa précision est réduite à environ 100 m avant l’envoi à Amap.",
                    ja: "正確な位置情報は香港の当社サービスに送信されます。タクシーでは DiDi に引き継がれ、周辺検索では約 100 m の精度に落としてから Amap に送られます。",
                    ru: "Ваша точная геолокация отправляется в наш сервис в Гонконге. Для такси она передаётся в DiDi, а для «Рядом» округляется примерно до 100 м перед отправкой в Amap.",
                    es: "Tu ubicación precisa se envía a nuestro servicio en Hong Kong. Para Taxi se pasa a DiDi; para Cerca se reduce a unos 100 m antes de enviarse a Amap.",
                    ko: "정확한 위치는 홍콩의 당사 서비스로 전송됩니다. 택시 이용 시 DiDi로 전달되며, 주변 찾기에서는 약 100m 정밀도로 낮춘 뒤 Amap으로 전송됩니다.",
                    de: "Dein genauer Standort wird an unseren Dienst in Hongkong gesendet. Für Taxi wird er an DiDi weitergegeben; für In der Nähe wird er vor der Weitergabe an Amap auf etwa 100 m vergröbert."
                )
            ),
            Point(
                id: "keep",
                symbol: "tray",
                title: language.pick(
                    en: "What is kept",
                    zh: "留存",
                    fr: "Ce qui est conservé",
                    ja: "保存について",
                    ru: "Что хранится",
                    es: "Qué se conserva",
                    ko: "보관 내용",
                    de: "Was gespeichert wird"
                ),
                text: language.pick(
                    en: "We don't keep your location with your account. Amap and DiDi handle it under their own privacy policies.",
                    zh: "我们不会把你的位置和账号一起保存。高德和滴滴按各自的隐私政策处理。",
                    fr: "Nous ne conservons pas votre position avec votre compte. Amap et DiDi la traitent selon leurs propres politiques de confidentialité.",
                    ja: "アカウントに位置情報を保存しません。Amap と DiDi はそれぞれのプライバシーポリシーに従って取り扱います。",
                    ru: "Мы не сохраняем вашу геолокацию в аккаунте. Amap и DiDi обрабатывают её по своим политикам конфиденциальности.",
                    es: "No guardamos tu ubicación en tu cuenta. Amap y DiDi la tratan según sus propias políticas de privacidad.",
                    ko: "위치 정보를 계정에 저장하지 않습니다. Amap과 DiDi는 각자의 개인정보 처리방침에 따라 처리합니다.",
                    de: "Wir speichern deinen Standort nicht mit deinem Konto. Amap und DiDi verarbeiten ihn gemäß ihren eigenen Datenschutzrichtlinien."
                )
            ),
            Point(
                id: "change",
                symbol: "switch.2",
                title: language.pick(
                    en: "Change your mind",
                    zh: "撤回",
                    fr: "Changer d’avis",
                    ja: "あとから変更",
                    ru: "Изменить решение",
                    es: "Cambiar de opinión",
                    ko: "설정 변경",
                    de: "Meinung ändern"
                ),
                text: language.pick(
                    en: "Turn this off anytime in \(path), or in iOS Settings.",
                    zh: "可随时在\(path)或系统设置中关闭。",
                    fr: "Désactivez cette option à tout moment dans \(path) ou dans les Réglages iOS.",
                    ja: "\(path) または iOS の設定からいつでもオフにできます。",
                    ru: "Это можно выключить в любой момент в разделе «\(path)» или в настройках iOS.",
                    es: "Puedes desactivarlo en cualquier momento en \(path) o en los Ajustes de iOS.",
                    ko: "\(path) 또는 iOS 설정에서 언제든 끌 수 있습니다.",
                    de: "Du kannst dies jederzeit unter \(path) oder in den iOS-Einstellungen ausschalten."
                )
            ),
            Point(
                id: "without",
                symbol: "keyboard",
                title: language.pick(
                    en: "Without it",
                    zh: "不同意",
                    fr: "Sans position",
                    ja: "使わない場合",
                    ru: "Без геолокации",
                    es: "Sin ubicación",
                    ko: "허용하지 않는 경우",
                    de: "Ohne Standort"
                ),
                text: language.pick(
                    en: "You can type a place instead; everything else still works.",
                    zh: "不同意也可以手动输入地点，其他功能不受影响。",
                    fr: "Vous pouvez saisir un lieu manuellement ; tout le reste fonctionne normalement.",
                    ja: "代わりに場所を手入力できます。その他の機能もそのまま使えます。",
                    ru: "Место можно ввести вручную — всё остальное будет работать как обычно.",
                    es: "Puedes escribir el lugar manualmente; todo lo demás sigue funcionando.",
                    ko: "대신 장소를 직접 입력할 수 있으며 다른 기능은 모두 그대로 작동합니다.",
                    de: "Du kannst stattdessen einen Ort eingeben; alles andere funktioniert wie gewohnt."
                )
            ),
        ]
    }

    static func allow(_ language: LioLanguage) -> String {
        language.pick(
            en: "Allow location",
            zh: "允许使用位置",
            fr: "Autoriser la position",
            ja: "位置情報を許可",
            ru: "Разрешить геолокацию",
            es: "Permitir ubicación",
            ko: "위치 허용",
            de: "Standort erlauben"
        )
    }
    static func decline(_ language: LioLanguage) -> String {
        language.pick(
            en: "Not now, I'll type a place",
            zh: "暂不，我手动输入",
            fr: "Pas maintenant, je saisirai un lieu",
            ja: "今はしない（手入力する）",
            ru: "Не сейчас, введу место вручную",
            es: "Ahora no, escribiré el lugar",
            ko: "나중에, 직접 입력할게요",
            de: "Jetzt nicht, ich gebe den Ort ein"
        )
    }
    static func useMyLocation(_ language: LioLanguage) -> String {
        language.pick(
            en: "Use my location",
            zh: "使用我的位置",
            fr: "Utiliser ma position",
            ja: "現在地を使う",
            ru: "Использовать мою геолокацию",
            es: "Usar mi ubicación",
            ko: "내 위치 사용",
            de: "Meinen Standort verwenden"
        )
    }

    /// Me → Location, explaining the current choice (#2353: names "Where Am I?" only when the feature is on).
    static func settingsDetail(_ language: LioLanguage, allowed: Bool,
                               whereAmI: Bool = LioLocalAddressFeature.enabledInBuild) -> String {
        switch (allowed, whereAmI) {
        case (true, true):
            language.pick(
                en: "Taxi, Nearby and “Where Am I?” can use your location while the app is open.",
                zh: "打车、附近和「我在哪」可以在 App 打开期间使用你的位置。",
                fr: "Taxi, À proximité et « Où suis-je ? » peuvent utiliser votre position pendant que l’app est ouverte.",
                ja: "アプリが開いている間、タクシー、周辺検索、「現在地は？」で位置情報を使用できます。",
                ru: "Такси, «Рядом» и «Где я?» могут использовать вашу геолокацию, пока открыто приложение.",
                es: "Taxi, Cerca y «¿Dónde estoy?» pueden usar tu ubicación mientras la app está abierta.",
                ko: "앱이 열려 있는 동안 택시, 주변 찾기, ‘내 위치’에서 위치를 사용할 수 있습니다.",
                de: "Taxi, In der Nähe und „Wo bin ich?“ dürfen deinen Standort verwenden, solange die App geöffnet ist."
            )
        case (true, false):
            language.pick(
                en: "Taxi and Nearby can use your location while the app is open.",
                zh: "打车和附近可以在 App 打开期间使用你的位置。",
                fr: "Taxi et À proximité peuvent utiliser votre position pendant que l’app est ouverte.",
                ja: "アプリが開いている間、タクシーと周辺検索で位置情報を使用できます。",
                ru: "Такси и «Рядом» могут использовать вашу геолокацию, пока открыто приложение.",
                es: "Taxi y Cerca pueden usar tu ubicación mientras la app está abierta.",
                ko: "앱이 열려 있는 동안 택시와 주변 찾기에서 위치를 사용할 수 있습니다.",
                de: "Taxi und In der Nähe dürfen deinen Standort verwenden, solange die App geöffnet ist."
            )
        case (false, true):
            language.pick(
                en: "Taxi, Nearby and “Where Am I?” ask before using your location. For Taxi and Nearby you can type a place instead.",
                zh: "打车、附近和「我在哪」使用位置前会先问你。打车和附近也可以手动输入地点。",
                fr: "Taxi, À proximité et « Où suis-je ? » vous demandent avant d’utiliser votre position. Pour Taxi et À proximité, vous pouvez aussi saisir un lieu.",
                ja: "タクシー、周辺検索、「現在地は？」は位置情報を使う前に確認します。タクシーと周辺検索では場所を手入力することもできます。",
                ru: "Такси, «Рядом» и «Где я?» спрашивают разрешение перед использованием геолокации. Для такси и «Рядом» место можно ввести вручную.",
                es: "Taxi, Cerca y «¿Dónde estoy?» preguntan antes de usar tu ubicación. Para Taxi y Cerca puedes escribir un lugar en su lugar.",
                ko: "택시, 주변 찾기, ‘내 위치’는 위치를 사용하기 전에 먼저 물어봅니다. 택시와 주변 찾기에서는 장소를 직접 입력할 수도 있습니다.",
                de: "Taxi, In der Nähe und „Wo bin ich?“ fragen vor der Nutzung deines Standorts nach. Für Taxi und In der Nähe kannst du stattdessen einen Ort eingeben."
            )
        case (false, false):
            language.pick(
                en: "Taxi and Nearby ask before using your location. You can type a place instead.",
                zh: "打车和附近会先询问再使用位置，也可以手动输入地点。",
                fr: "Taxi et À proximité vous demandent avant d’utiliser votre position. Vous pouvez aussi saisir un lieu.",
                ja: "タクシーと周辺検索は位置情報を使う前に確認します。場所を手入力することもできます。",
                ru: "Такси и «Рядом» спрашивают разрешение перед использованием геолокации. Место можно ввести вручную.",
                es: "Taxi y Cerca preguntan antes de usar tu ubicación. Puedes escribir un lugar en su lugar.",
                ko: "택시와 주변 찾기는 위치를 사용하기 전에 먼저 물어봅니다. 장소를 직접 입력할 수도 있습니다.",
                de: "Taxi und In der Nähe fragen vor der Nutzung deines Standorts nach. Du kannst stattdessen einen Ort eingeben."
            )
        }
    }

    /// The Me row's short state when location is on.
    static func meRowOn(_ language: LioLanguage, whereAmI: Bool = LioLocalAddressFeature.enabledInBuild) -> String {
        whereAmI
        ? language.pick(
            en: "On for Taxi, Nearby and Where Am I?",
            zh: "打车、附近和「我在哪」可使用",
            fr: "Activé pour Taxi, À proximité et Où suis-je ?",
            ja: "タクシー・周辺検索・現在地は？でオン",
            ru: "Вкл. для такси, «Рядом» и «Где я?»",
            es: "Activado para Taxi, Cerca y ¿Dónde estoy?",
            ko: "택시, 주변 찾기, 내 위치에서 켜짐",
            de: "Ein für Taxi, In der Nähe und Wo bin ich?"
        )
        : language.pick(
            en: "On for Taxi and Nearby",
            zh: "打车和附近可使用",
            fr: "Activé pour Taxi et À proximité",
            ja: "タクシーと周辺検索でオン",
            ru: "Вкл. для такси и «Рядом»",
            es: "Activado para Taxi y Cerca",
            ko: "택시와 주변 찾기에서 켜짐",
            de: "Ein für Taxi und In der Nähe"
        )
    }
}
