enum LioArrivalInviteCopy {
    static let heading = "ARRIVAL CARD · 入境卡"
    static let seal = (zh: "准入", en: "ADMIT ONE")

    static func title(_ language: LioLanguage) -> String {
        language.pick(en: "Invite a friend", zh: "邀请朋友", fr: "Inviter un ami", ja: "友達を招待", ru: "Пригласить друга", es: "Invitar a un amigo", ko: "친구 초대", de: "Freunde einladen")
    }

    static func greeting(_ language: LioLanguage) -> String {
        language.pick(en: "You're invited to China, with Lio.", zh: "和 Lio 一起来中国吧。", fr: "Vous êtes invité en Chine avec Lio.", ja: "Lio と一緒に中国へ出かけましょう。", ru: "Приглашаем в Китай вместе с Lio.", es: "Te invitamos a China con Lio.", ko: "Lio와 함께 중국으로 떠나보세요.", de: "Du bist mit Lio nach China eingeladen.")
    }

    static func code(_ language: LioLanguage) -> String {
        language.pick(en: "Invitation code", zh: "邀请码", fr: "Code d’invitation", ja: "招待コード", ru: "Код приглашения", es: "Código de invitación", ko: "초대 코드", de: "Einladungscode")
    }

    static func paste(_ language: LioLanguage) -> String {
        language.pick(en: "Paste your invitation code", zh: "粘贴你收到的邀请码", fr: "Collez votre code d’invitation", ja: "受け取った招待コードを貼り付け", ru: "Вставьте ваш код приглашения", es: "Pega tu código de invitación", ko: "받은 초대 코드를 붙여넣으세요", de: "Einladungscode einfügen")
    }

    static func preview(_ language: LioLanguage) -> String {
        language.pick(en: "Arrival card preview", zh: "入境卡预览", fr: "Aperçu de la carte d’arrivée", ja: "入国カードのプレビュー", ru: "Предпросмотр карты прибытия", es: "Vista previa de tarjeta de llegada", ko: "입국 카드 미리보기", de: "Vorschau der Ankunftskarte")
    }

    static func share(_ language: LioLanguage) -> String {
        language.pick(en: "Share", zh: "分享", fr: "Partager", ja: "共有", ru: "Поделиться", es: "Compartir", ko: "공유", de: "Teilen")
    }

    static func failure(_ language: LioLanguage) -> String {
        language.pick(en: "Couldn’t make the arrival card.", zh: "暂时无法生成入境卡。", fr: "Impossible de créer la carte d’arrivée.", ja: "入国カードを作成できませんでした。", ru: "Не удалось создать карту прибытия.", es: "No se pudo crear la tarjeta de llegada.", ko: "입국 카드를 만들지 못했습니다.", de: "Die Ankunftskarte konnte nicht erstellt werden.")
    }
}
