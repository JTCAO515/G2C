import CJLioUser
import Foundation

/// #1880 / #3649: the in-app privacy summary aligned with Go2China Privacy Policy 2.0 (effective 2026-12-28).
/// Reflects the App Store v1.0 overseas release (excluding Mainland China storefront), unified support email
/// `admin@go2china.space`, enabled Sign in with Apple revocation, disabled chat-review sampling in App Store
/// releases, and GB 45438-2025 / EU AI Act Art. 50(2) implicit metadata disclosures.
public enum PrivacySummary {
    struct Paragraph {
        let id: String
        let title: String
        let text: String
    }

    public static let policyURL = "https://go2china.space/privacy"
    public static let currentVersion = "2.0"
    public static let currentEffectiveDate = "2026-12-28"

    public static func title(_ language: ShellLanguage) -> String {
        switch language {
        case .english: "Privacy summary"
        case .chinese: "隐私摘要"
        case .french: "Résumé de confidentialité"
        case .japanese: "プライバシーの概要"
        case .russian: "Кратко о конфиденциальности"
        case .spanish: "Resumen de privacidad"
        case .korean: "개인정보 요약"
        case .german: "Datenschutzübersicht"
        }
    }

    public static func updateNotice(_ language: ShellLanguage) -> String {
        switch language {
        case .english: "Privacy 2.0 · App Store v1.0 overseas release, unified admin@go2china.space support, GDPR/CCPA/PDPO rights, and muted reminder categories when opted in. Read more."
        case .chinese: "隐私政策 2.0 更新了 App Store v1.0 海外发行说明、统一支持邮箱 admin@go2china.space、国际隐私权利，以及选择分享后的静音提醒类别说明。查看详情。"
        case .french: "Confidentialité 2.0 · Sortie App Store v1.0 hors Chine continentale, support unifié admin@go2china.space, droits RGPD/CCPA/PDPO et catégories de rappels en sourdine si activées. En savoir plus."
        case .japanese: "プライバシー 2.0 · App Store v1.0 海外配信、統一サポート窓口 admin@go2china.space、GDPR/CCPA/PDPO の権利、および共有選択時のミュート通知カテゴリ説明を更新しました。詳細を見る。"
        case .russian: "Конфиденциальность 2.0 · Зарубежный релиз App Store v1.0, единая поддержка admin@go2china.space, права GDPR/CCPA/PDPO и категории отключённых напоминаний при согласии. Подробнее."
        case .spanish: "Privacidad 2.0 · Lanzamiento internacional App Store v1.0, soporte unificado admin@go2china.space, derechos RGPD/CCPA/PDPO y categorías de recordatorios silenciados si se activan. Más información."
        case .korean: "개인정보 2.0 · App Store v1.0 해외 출시, 통합 지원 admin@go2china.space, GDPR/CCPA/PDPO 권리 및 공유 선택 시 음소거 알림 카테고리 안내가 업데이트되었습니다. 자세히 보기."
        case .german: "Datenschutz 2.0 · Internationale App-Store-Version v1.0, einheitlicher Support unter admin@go2china.space, DSGVO/CCPA/PDPO-Rechte und stummgeschaltete Erinnerungskategorien bei Freigabe. Mehr erfahren."
        }
    }

    /// Release-aware update notice aligned with `PrivacyPolicyRelease`.
    /// Keeps the approved 2.0 notice verbatim when `release.version` semantically matches `currentVersion`.
    public static func updateNotice(_ language: ShellLanguage, release: PrivacyPolicyRelease) -> String {
        guard PrivacyPolicyVersionPolicy.compareVersions(release.version, currentVersion) != .orderedSame else {
            return updateNotice(language)
        }
        return switch language {
        case .english: "Privacy Policy updated to \(release.version) (effective \(release.effectiveDate)). Read the summary for details."
        case .chinese: "隐私政策已更新至 \(release.version)（生效日期：\(release.effectiveDate)）。查看摘要了解详情。"
        case .french: "Politique de confidentialité mise à jour vers la version \(release.version) (effet le \(release.effectiveDate)). Consultez le résumé."
        case .japanese: "プライバシーポリシーが \(release.version) に更新されました（発効日：\(release.effectiveDate)）。概要をご確認ください。"
        case .russian: "Политика конфиденциальности обновлена до версии \(release.version) (вступает в силу \(release.effectiveDate)). Откройте краткий обзор."
        case .spanish: "Política de privacidad actualizada a la versión \(release.version) (vigente desde el \(release.effectiveDate)). Consulta el resumen."
        case .korean: "개인정보 처리방침이 \(release.version) 버전으로 업데이트되었습니다(시행일: \(release.effectiveDate)). 요약에서 자세히 확인하세요."
        case .german: "Datenschutzerklärung auf Version \(release.version) aktualisiert (gültig ab \(release.effectiveDate)). Details stehen in der Übersicht."
        }
    }

    public static func releaseHeading(_ language: ShellLanguage, release: PrivacyPolicyRelease) -> String {
        switch language {
        case .english: "Policy version \(release.version) · Effective \(release.effectiveDate)"
        case .chinese: "政策版本 \(release.version) · 生效日期 \(release.effectiveDate)"
        case .french: "Version \(release.version) · En vigueur le \(release.effectiveDate)"
        case .japanese: "ポリシー \(release.version) · 発効日 \(release.effectiveDate)"
        case .russian: "Версия политики \(release.version) · С \(release.effectiveDate)"
        case .spanish: "Versión \(release.version) · Vigente desde \(release.effectiveDate)"
        case .korean: "정책 버전 \(release.version) · 시행일 \(release.effectiveDate)"
        case .german: "Richtlinienversion \(release.version) · Gültig ab \(release.effectiveDate)"
        }
    }

    /// Whether `PrivacyNoticeView` should display the mismatch note linking to the full policy.
    /// Semantically equivalent (e.g. `"2.0.0"`) and older versions are not reported as newer than
    /// the bundled summary; malformed versions stay conservative and link to the full policy.
    static func shouldShowReleaseMismatchNote(for release: PrivacyPolicyRelease) -> Bool {
        switch PrivacyPolicyVersionPolicy.compareVersions(release.version, currentVersion) {
        case .orderedDescending, .none: true
        case .orderedSame, .orderedAscending: false
        }
    }

    /// Honest notice when an injected or remote policy release is newer than this build's bundled summary copy.
    public static func releaseMismatchNote(_ language: ShellLanguage, release: PrivacyPolicyRelease) -> String {
        switch language {
        case .english: "Version \(release.version) is newer than this app’s bundled summary (\(currentVersion)). Review the full policy at \(policyURL)."
        case .chinese: "当前提示版本 \(release.version) 新于本机内置摘要（\(currentVersion)）。请前往 \(policyURL) 查看完整政策。"
        case .french: "La version \(release.version) est plus récente que le résumé intégré (\(currentVersion)). Consultez la politique complète sur \(policyURL)."
        case .japanese: "バージョン \(release.version) はアプリ内蔵の概要（\(currentVersion)）より新しい版です。全文は \(policyURL) でご確認ください。"
        case .russian: "Версия \(release.version) новее встроенного обзора (\(currentVersion)). Полный текст доступен на \(policyURL)."
        case .spanish: "La versión \(release.version) es más reciente que el resumen integrado (\(currentVersion)). Consulta la política completa en \(policyURL)."
        case .korean: "버전 \(release.version)은 앱 내장 요약(\(currentVersion))보다 최신입니다. 전체 방침은 \(policyURL)에서 확인하세요."
        case .german: "Version \(release.version) ist neuer als die in dieser App hinterlegte Übersicht (\(currentVersion)). Die vollständige Erklärung findest du unter \(policyURL)."
        }
    }

    static func operatorLine(_ language: ShellLanguage) -> String {
        switch language {
        case .english: "Go2China is operated by Guangzhou Chuangjing Technology Co., Ltd."
        case .chinese: "Go2China 由广州创竞科技有限公司运营。"
        case .french: "Go2China est exploité par Guangzhou Chuangjing Technology Co., Ltd."
        case .japanese: "Go2China は Guangzhou Chuangjing Technology Co., Ltd. が運営しています。"
        case .russian: "Оператор Go2China — Guangzhou Chuangjing Technology Co., Ltd."
        case .spanish: "Go2China está operado por Guangzhou Chuangjing Technology Co., Ltd."
        case .korean: "Go2China는 Guangzhou Chuangjing Technology Co., Ltd.에서 운영합니다."
        case .german: "Go2China wird von Guangzhou Chuangjing Technology Co., Ltd. betrieben."
        }
    }

    static func intro(_ language: ShellLanguage) -> String {
        switch language {
        case .english: "Go2China Privacy Policy 2.0 applies from 28 December 2026. Features depend on your app version and account. Full policy: \(policyURL) ."
        case .chinese: "Go2China 隐私政策 2.0 自 2026 年 12 月 28 日生效。功能以你的版本和账号实际开放情况为准。完整政策见 \(policyURL) 。"
        case .french: "La politique de confidentialité Go2China 2.0 s’applique à compter du 28 décembre 2026. Les fonctions dépendent de votre version et de votre compte. Texte complet : \(policyURL) ."
        case .japanese: "Go2China プライバシーポリシー 2.0 は 2026 年 12 月 28 日より適用されます。機能はお使いのバージョンとアカウントの提供状況により異なります。全文：\(policyURL) 。"
        case .russian: "Политика конфиденциальности Go2China 2.0 действует с 28 декабря 2026 года. Доступность функций зависит от версии приложения и аккаунта. Полный текст: \(policyURL) ."
        case .spanish: "La Política de privacidad 2.0 de Go2China se aplica desde el 28 de diciembre de 2026. Las funciones dependen de tu versión y cuenta. Política completa: \(policyURL) ."
        case .korean: "Go2China 개인정보 처리방침 2.0은 2026년 12월 28일부터 적용됩니다. 기능은 앱 버전과 계정에 따라 달라질 수 있습니다. 전체 정책: \(policyURL) ."
        case .german: "Die Go2China-Datenschutzerklärung 2.0 gilt ab dem 28. Dezember 2026. Der Funktionsumfang hängt von deiner App-Version und deinem Konto ab. Vollständige Erklärung: \(policyURL) ."
        }
    }

    static func paragraphs(
        _ language: ShellLanguage,
        lioPaths: LioPrivacyPaths? = nil,
        aiRegion: LioAIProcessingRegion = .defaultRegion
    ) -> [Paragraph] {
        [
            Paragraph(
                id: "process",
                title: {
                    switch language {
                    case .english: "What we process"
                    case .chinese: "我们处理什么"
                    case .french: "Ce que nous traitons"
                    case .japanese: "処理する情報"
                    case .russian: "Какие данные мы обрабатываем"
                    case .spanish: "Qué datos tratamos"
                    case .korean: "처리하는 정보"
                    case .german: "Welche Daten wir verarbeiten"
                    }
                }(),
                text: {
                    switch language {
                    case .english: "You sign in with Apple, Google or your email, and your sign-in details stay in this device's keychain. We process what you send to Lio, the trips you save, memories you agree to keep, what you enter in the tools, and usage counts. Taxi, Nearby and Where am I? read your location only with your permission in the app and the system prompt. Our Hong Kong service sends the pickup to DiDi and reduces mainland China coordinates to about 100 m for AMap address and nearby searches; coordinates outside mainland China are not forwarded to AMap. We do not store your location with your account. What you fill in on your phone, such as the show cards, medical card and back-to-hotel card, stays only on this phone and is not uploaded; when you take a taxi back to your hotel, its name and location are sent as the destination. After you sign in, we ask you to fill in your profile: what to call you and your birth year and month (no day), to address you and check that you are 18 or over. You can also tell us what you'd like Lio's help with and tick needs (vegetarian, halal, allergies, limited mobility, travelling with children or older people, or a line you write); a need is saved only if you tick it. Your profile is kept with your account on our server for you to view, change and delete; for now it is only stored and shown and is not sent to AI models. An optional avatar saves only a preset ID with your account. No photo is uploaded. Change or remove it in Me. Update times show changes to your profile or saved memories, not what Lio used."
                    case .chinese: "你用 Apple、Google 或邮箱登录，登录凭据保存在本机钥匙串。我们处理你发给 Lio 的内容、你保存的行程、你同意保存的记忆、你在工具里输入的内容和用量计数。你在 App 和系统弹窗里允许后，打车、附近和「我在哪」才会读取位置。香港服务把上车点发给滴滴，查中国大陆境内附近和地址时将位置降到约 100 米精度再发给高德，境外坐标不会发给高德。位置不和账号一起保存。出示卡、医疗卡、回酒店卡等你在手机上填写的内容，只存在这台手机上，不上传；打车回酒店时，酒店名称和位置会作为目的地发出。登录后我们会请你填设置资料：称呼和出生年月（只有年和月，没有日），用于称呼你、确认你年满 18 周岁；你还可以选填希望 Lio 帮你的方面，并勾选需要（素食、清真、过敏、行动不便、带小孩、带老人，和你自己写的一句话），需要里的每一项只有你勾选了才保存。设置资料随账号保存在服务器上，你可以查看、修改和删除；目前只保存和显示，还不会发给 AI 模型。可选头像时，账号只保存预设图编号，不上传照片，可在「我的」更换或去掉。更新时间反映资料或记忆变动，不能说明回答用过哪些内容。"
                    case .french: "Vous vous connectez avec Apple, Google ou votre e-mail, et vos identifiants restent dans le trousseau de cet appareil. Nous traitons vos messages à Lio, les voyages enregistrés, les mémoires acceptées, ce que vous saisissez dans les outils et les compteurs d’usage. Taxi, À proximité et Où suis-je ? lisent votre position uniquement avec votre autorisation dans l’app et le système. Notre service à Hong Kong transmet le point de départ à DiDi et réduit la précision à environ 100 m en Chine continentale pour les recherches AMap ; les coordonnées hors Chine continentale ne sont pas transmises à AMap. Votre position n’est pas conservée avec votre compte. Les informations saisies localement (cartes à montrer, fiche médicale, carte retour à l’hôtel) restent uniquement sur ce téléphone et ne sont pas envoyées ; pour un taxi vers l’hôtel, son nom et sa position servent de destination. Après connexion, nous vous demandons un profil : nom d’usage ainsi que mois et année de naissance (sans jour) pour vous appeler et vérifier que vous avez 18 ans ou plus. Vous pouvez aussi indiquer l’aide souhaitée et cocher des besoins (végétarien, halal, allergies, mobilité réduite, voyage avec enfants ou seniors, ou une note libre) ; chaque besoin n’est enregistré que s’il est coché. Ce profil est conservé sur notre serveur pour consultation, modification et suppression ; il n’est actuellement pas envoyé aux modèles d’IA. Un avatar facultatif n’enregistre qu’un identifiant prédéfini, sans photo envoyée, modifiable dans Moi. Les dates de mise à jour reflètent les changements du profil ou des mémoires, pas ce que Lio a utilisé."
                    case .japanese: "Apple、Google、メールでサインインし、認証情報はこの端末のキーチェーンに保存されます。Lio に送った内容、保存した旅行、同意して保存した記憶、ツール入力内容、利用回数を処理します。タクシー、周辺、「ここはどこ？」はアプリとシステムの許可がある場合のみ位置情報を使います。香港のサービスは乗車地点を DiDi に送り、中国本土での AMap 住所・周辺検索では約 100 m の精度に落として送ります（中国本土外の座標は AMap に送信しません）。位置情報はアカウントに保存されません。見せるカード、医療カード、ホテル帰宅カードなどの端末内入力は本体のみに保存され送信されません。ホテルへタクシーで戻る際はホテル名と位置を目的地として送ります。サインイン後、呼び名と生年月（日は除く）の入力をお願いし、呼びかけと 18 歳以上の確認に使います。手伝ってほしい内容や希望項目（ベジタリアン、ハラール、アレルギー、移動配慮、子ども連れ、高齢者同行、自由入力）も選べます。項目は選択したものだけ保存されます。プロフィールはサーバーのアカウントに保存され閲覧・変更・削除できますが、現時点では保存と表示のみで AI モデルには送られません。任意のアバターはプリセット ID のみ保存し写真は送信せず、「マイページ」で変更・削除できます。更新日時はプロフィールや記憶の変更を示し、回答で利用した内容を示すものではありません。"
                    case .russian: "Вы входите через Apple, Google или почту; данные входа хранятся в связке ключей устройства. Мы обрабатываем сообщения для Lio, сохранённые поездки, согласованные записи памяти, ввод в инструментах и счётчики использования. «Такси», «Рядом» и «Где я?» обращаются к геолокации только с вашего разрешения в приложении и системном окне. Сервис в Гонконге передаёт точку подачи в DiDi и снижает точность примерно до 100 м для поиска AMap в материковом Китае; координаты за его пределами в AMap не отправляются. Геолокация не хранится с аккаунтом. Карточки показа, медицинская карточка и карточка возвращения в отель остаются только на телефоне и не загружаются; при заказе такси в отель его название и координаты отправляются как пункт назначения. После входа мы просим заполнить профиль: как к вам обращаться, месяц и год рождения (без дня) для обращения и проверки возраста 18+. Также можно выбрать темы помощи и отметить потребности (вегетарианство, халяль, аллергии, ограниченная мобильность, дети, пожилые или своя заметка); пункт сохраняется только если отмечен. Профиль хранится на сервере с аккаунтом, доступен для просмотра, изменения и удаления; сейчас он только хранится и не передаётся моделям ИИ. Необязательный аватар сохраняет только ID набора без загрузки фото, его можно сменить или убрать в разделе «Профиль». Время обновления отражает правки профиля или памяти, но не использование в ответах."
                    case .spanish: "Inicias sesión con Apple, Google o correo, y tus credenciales se guardan en el llavero de este dispositivo. Tratamos lo que envías a Lio, los viajes guardados, los recuerdos que aceptas conservar, lo que escribes en las herramientas y los recuentos de uso. Taxi, Cerca y ¿Dónde estoy? acceden a tu ubicación solo con tu permiso en la app y en el aviso del sistema. Nuestro servicio en Hong Kong envía la recogida a DiDi y reduce la precisión a unos 100 m en China continental para búsquedas en AMap; las coordenadas fuera de China continental no se envían a AMap. No guardamos tu ubicación con tu cuenta. Las tarjetas para mostrar, la tarjeta médica y la de regreso al hotel permanecen solo en este teléfono y no se suben; al pedir un taxi al hotel, su nombre y ubicación se envían como destino. Al iniciar sesión pedimos completar tu perfil: cómo llamarte y tu mes y año de nacimiento (sin día) para dirigirnos a ti y confirmar que tienes 18 años o más. También puedes indicar en qué quieres ayuda y marcar necesidades (vegetariano, halal, alergias, movilidad reducida, viaje con niños o mayores, o una línea propia); solo se guarda lo que marcas. El perfil se conserva con tu cuenta en el servidor para verlo, cambiarlo y eliminarlo; por ahora solo se almacena y no se envía a modelos de IA. Un avatar opcional guarda solo un ID predefinido sin subir fotos y se cambia en Yo. Las fechas de actualización reflejan cambios del perfil o recuerdos, no lo que usó Lio."
                    case .korean: "Apple, Google 또는 이메일로 로그인하며 로그인 정보는 기기 키체인에 보관됩니다. Lio에 보낸 내용, 저장한 여행, 저장에 동의한 기억, 도구 입력 내용, 사용 횟수를 처리합니다. 택시, 주변, ‘여기가 어디지?’는 앱과 시스템 권한 허용 시에만 위치를 읽습니다. 홍콩 서비스는 출발지를 DiDi로 보내며 중국 본토의 AMap 주소·주변 검색에는 약 100m 정확도로 낮춰 전송하고 중국 본토 밖 좌표는 AMap으로 보내지 않습니다. 위치는 계정과 함께 저장하지 않습니다. 보여주기 카드, 의료 카드, 호텔 복귀 카드 등 기기에 입력한 정보는 이 휴대전화에만 남고 업로드되지 않으며, 호텔로 택시를 부를 때는 호텔 이름과 위치가 목적지로 전송됩니다. 로그인 후 호칭과 출생 연월(일 제외)을 요청해 호칭과 만 18세 이상 확인에 사용합니다. 도움이 필요한 분야와 항목(채식, 할랄, 알레르기, 거동 불편, 아이·어르신 동행, 직접 입력)도 선택할 수 있으며 체크한 항목만 저장됩니다. 프로필은 서버 계정에 저장되어 조회·수정·삭제할 수 있으며 현재는 저장 및 표시용으로 AI 모델에 전송되지 않습니다. 선택형 아바타는 사진 업로드 없이 프리셋 ID만 저장하며 ‘내 정보’에서 변경하거나 삭제할 수 있습니다. 업데이트 시각은 프로필이나 기억 변경을 나타내며 답변에 사용된 항목을 뜻하지 않습니다."
                    case .german: "Du meldest dich mit Apple, Google oder per E-Mail an; deine Anmeldedaten bleiben im Schlüsselbund dieses Geräts. Wir verarbeiten deine Nachrichten an Lio, gespeicherte Reisen, bestätigte Erinnerungen, Eingaben in den Tools und Nutzungszähler. Taxi, In der Nähe und Wo bin ich? nutzen deinen Standort nur nach deiner Freigabe in der App und im Systemdialog. Unser Dienst in Hongkong sendet den Abholpunkt an DiDi und vergröbert Koordinaten in Festlandchina für AMap-Suchen auf etwa 100 m; Koordinaten außerhalb Festlandchinas werden nicht an AMap übermittelt. Dein Standort wird nicht in deinem Konto gespeichert. Lokal ausgefüllte Karten (Zeigekarten, medizinische Karte, Hotel-Rückfahrkarte) bleiben nur auf diesem Gerät; bei einer Taxifahrt zum Hotel werden Name und Standort des Hotels als Ziel übermittelt. Nach der Anmeldung fragen wir nach deinem Profil: Anrede sowie Geburtsmonat und -jahr (ohne Tag) zur Altersprüfung ab 18 Jahren. Optionale Themen und Hinweise (vegetarisch, halal, Allergien, eingeschränkte Mobilität, Reisen mit Kindern oder Senioren oder eine eigene Zeile) werden nur gespeichert, wenn du sie auswählst; sie bleiben zur Ansicht und Löschung in deinem Konto und werden derzeit nicht an KI-Modelle gesendet. Ein optionaler Avatar speichert nur eine Vorlagen-ID ohne Foto-Upload. Zeitstempel zeigen nur Profil- oder Erinnerungsänderungen."
                    }
                }()
            ),
            Paragraph(
                id: "where",
                title: {
                    switch language {
                    case .english: "Where it is stored and who receives it"
                    case .chinese: "存在哪、发给谁"
                    case .french: "Lieu de stockage et destinataires"
                    case .japanese: "保存場所と送信先"
                    case .russian: "Где хранятся данные и кто их получает"
                    case .spanish: "Dónde se guarda y quién lo recibe"
                    case .korean: "저장 위치 및 수신자"
                    case .german: "Speicherort und Empfänger"
                    }
                }(),
                text: {
                    switch aiRegion {
                    case .singaporeInternational:
                        switch language {
                        case .english: "Your data is stored in Hong Kong, China (Alibaba Cloud). To reply, translate and read menus, the content is sent to Alibaba Cloud Model Studio (International) in Singapore, excluding mainland China nodes. We do not use your inputs to train AI models, and App Store v1.0 builds disable chat-review sampling. If you turn on sharing in Reminders, the answering model receives muted categories, including defaults, to avoid unsolicited reminders. When enabled, Alibaba Cloud Model Studio in Singapore also drafts reminder suggestions from limited facts without your account or trip item name. Tool searches go to AMap, DiDi and VariFlight in mainland China; these requests do not include your account."
                        case .chinese: "你的数据存放在中国香港（阿里云）。生成回答、翻译、识别菜单时，相关内容会发送到新加坡的阿里云百炼国际站（不含中国内地节点）。我们不用你的输入训练 AI 模型，且 App Store v1.0 已关闭对话抽样。如你在「提醒」里开启分享，回答模型会收到关闭的类别（含默认关闭项），以减少主动提醒。提醒建议功能开放后，新加坡阿里云百炼国际站也会按限定事实撰写建议，不含账号或行程项名。工具查询会发给中国大陆的高德、滴滴、飞常准，这些请求不带你的账号。"
                        case .french: "Vos données sont stockées à Hong Kong, Chine (Alibaba Cloud). Pour répondre, traduire et lire des menus, le contenu est transmis à Alibaba Cloud Model Studio (International) à Singapour, hors nœuds de Chine continentale. Nous n’utilisons pas vos saisies pour entraîner des modèles d’IA et la version App Store v1.0 désactive l’échantillonnage de relecture des échanges. Si vous activez le partage dans Rappels, le modèle reçoit les catégories en sourdine (y compris celles par défaut) pour éviter les rappels non souhaités. Si la fonction est active, Alibaba Cloud Model Studio à Singapour rédige aussi des suggestions à partir de faits limités sans votre compte ni le nom des étapes. Les recherches des outils vont vers AMap, DiDi et VariFlight en Chine continentale, sans votre compte."
                        case .japanese: "データは中国香港（Alibaba Cloud）に保存されます。回答、翻訳、メニュー読み取りのため内容はシンガポールの Alibaba Cloud Model Studio（国際版、中国本土ノードを除く）へ送信されます。入力内容は AI モデルの学習に使用せず、App Store v1.0 では会話サンプル抽出を無効にしています。リマインダーで共有をオンにすると、不要な提案を避けるため既定オフを含むミュート中のカテゴリが回答モデルに送られます。機能が有効な場合、シンガポールの Alibaba Cloud Model Studio がアカウントや行程名を含まない限られた事実から提案文を作成します。ツール検索はアカウントを含めず中国本土の AMap、DiDi、VariFlight に送られます。"
                        case .russian: "Ваши данные хранятся в Гонконге, Китай (Alibaba Cloud). Для ответов, перевода и распознавания меню контент отправляется в Alibaba Cloud Model Studio (International) в Сингапуре (без узлов материкового Китая). Мы не обучаем модели ИИ на ваших данных, а в релизе App Store v1.0 выборка чатов отключена. Если включить обмен в «Напоминаниях», модель получает отключённые категории (включая значения по умолчанию), чтобы не присылать лишние напоминания. При включении Alibaba Cloud Model Studio в Сингапуре также готовит подсказки по ограниченным фактам без вашего аккаунта и названий пунктов. Запросы инструментов уходят в AMap, DiDi и VariFlight в материковом Китае без привязки к аккаунту."
                        case .spanish: "Tus datos se almacenan en Hong Kong, China (Alibaba Cloud). Para responder, traducir y leer menús, el contenido se envía a Alibaba Cloud Model Studio (International) en Singapur, sin nodos de China continental. No usamos tus entradas para entrenar modelos de IA y la versión App Store v1.0 desactiva el muestreo de revisión de chats. Si activas compartir en Recordatorios, el modelo recibe las categorías silenciadas, incluidas las predeterminadas, para evitar avisos no deseados. Si está habilitado, Alibaba Cloud Model Studio en Singapur también redacta sugerencias con datos limitados sin tu cuenta ni nombres de actividades. Las búsquedas de herramientas van a AMap, DiDi y VariFlight en China continental sin tu cuenta."
                        case .korean: "데이터는 중국 홍콩(Alibaba Cloud)에 저장됩니다. 답변, 번역, 메뉴 인식을 위해 내용이 싱가포르의 Alibaba Cloud Model Studio(국제판, 중국 본토 노드 제외)로 전송됩니다. 입력 내용은 AI 모델 학습에 사용하지 않으며 App Store v1.0에서는 대화 샘플 검토 기능이 꺼져 있습니다. 알림에서 공유를 켜면 원치 않는 알림을 줄이기 위해 기본 꺼짐 항목을 포함한 음소거 카테고리가 응답 모델에 전달됩니다. 기능 활성화 시 싱가포르의 Alibaba Cloud Model Studio는 계정이나 일정 항목명 없이 제한된 사실만으로 알림 제안을 작성합니다. 도구 검색은 계정 정보 없이 중국 본토의 AMap, DiDi, VariFlight로 전송됩니다."
                        case .german: "Deine Daten werden in Hongkong, China (Alibaba Cloud) gespeichert. Für Antworten, Übersetzungen und Speisekarten-Scans werden Inhalte an Alibaba Cloud Model Studio (International) in Singapur gesendet (ohne Knoten auf dem chinesischen Festland). Wir nutzen deine Eingaben nicht zum Training von KI-Modellen, und in App Store v1.0 ist die Chat-Stichprobenprüfung deaktiviert. Wenn du die Freigabe unter Erinnerungen aktivierst, erhält das Antwortmodell stummgeschaltete Kategorien (inkl. Standardwerte), um unerwünschte Hinweise zu vermeiden. Bei Aktivierung entwirft Alibaba Cloud Model Studio in Singapur zudem Erinnerungsvorschläge aus begrenzten Fakten ohne Konto- oder Programmpunktnamen. Tool-Suchen gehen ohne Kontoangaben an AMap, DiDi und VariFlight in Festlandchina."
                        }
                    case .beijing:
                        switch language {
                        case .english: "Your data is stored in Hong Kong, China (Alibaba Cloud). To reply, translate and read menus, the content is sent to Alibaba Cloud Model Studio in Beijing, mainland China. We do not use your inputs to train AI models, and App Store v1.0 builds disable chat-review sampling. If you turn on sharing in Reminders, the answering model receives muted categories, including defaults, to avoid unsolicited reminders. When enabled, Alibaba Cloud Model Studio in Beijing also drafts reminder suggestions from limited facts without your account or trip item name. Tool searches go to AMap, DiDi and VariFlight in mainland China; these requests do not include your account."
                        case .chinese: "你的数据存放在中国香港（阿里云）。生成回答、翻译、识别菜单时，相关内容会发送到中国北京的阿里云百炼节点。我们不用你的输入训练 AI 模型，且 App Store v1.0 已关闭对话抽样。如你在「提醒」里开启分享，回答模型会收到关闭的类别（含默认关闭项），以减少主动提醒。提醒建议功能开放后，中国北京的阿里云百炼节点也会按限定事实撰写建议，不含账号或行程项名。工具查询会发给中国大陆的高德、滴滴、飞常准，这些请求不带你的账号。"
                        case .french: "Vos données sont stockées à Hong Kong, Chine (Alibaba Cloud). Pour répondre, traduire et lire des menus, le contenu est transmis à Alibaba Cloud Model Studio à Pékin, en Chine continentale. Nous n’utilisons pas vos saisies pour entraîner des modèles d’IA et la version App Store v1.0 désactive l’échantillonnage de relecture des échanges. Si vous activez le partage dans Rappels, le modèle reçoit les catégories en sourdine (y compris celles par défaut) pour éviter les rappels non souhaités. Si la fonction est active, Alibaba Cloud Model Studio à Pékin rédige aussi des suggestions à partir de faits limités sans votre compte ni le nom des étapes. Les recherches des outils vont vers AMap, DiDi et VariFlight en Chine continentale, sans votre compte."
                        case .japanese: "データは中国香港（Alibaba Cloud）に保存されます。回答、翻訳、メニュー読み取りのため内容は中国本土・北京の Alibaba Cloud Model Studio へ送信されます。入力内容は AI モデルの学習に使用せず、App Store v1.0 では会話サンプル抽出を無効にしています。リマインダーで共有をオンにすると、不要な提案を避けるため既定オフを含むミュート中のカテゴリが回答モデルに送られます。機能が有効な場合、北京の Alibaba Cloud Model Studio がアカウントや行程名を含まない限られた事実から提案文を作成します。ツール検索はアカウントを含めず中国本土の AMap、DiDi、VariFlight に送られます。"
                        case .russian: "Ваши данные хранятся в Гонконге, Китай (Alibaba Cloud). Для ответов, перевода и распознавания меню контент отправляется в Alibaba Cloud Model Studio в Пекине (материковый Китай). Мы не обучаем модели ИИ на ваших данных, а в релизе App Store v1.0 выборка чатов отключена. Если включить обмен в «Напоминаниях», модель получает отключённые категории (включая значения по умолчанию), чтобы не присылать лишние напоминания. При включении Alibaba Cloud Model Studio в Пекине также готовит подсказки по ограниченным фактам без вашего аккаунта и названий пунктов. Запросы инструментов уходят в AMap, DiDi и VariFlight в материковом Китае без привязки к аккаунту."
                        case .spanish: "Tus datos se almacenan en Hong Kong, China (Alibaba Cloud). Para responder, traducir y leer menús, el contenido se envía a Alibaba Cloud Model Studio en Pekín, China continental. No usamos tus entradas para entrenar modelos de IA y la versión App Store v1.0 desactiva el muestreo de revisión de chats. Si activas compartir en Recordatorios, el modelo recibe las categorías silenciadas, incluidas las predeterminadas, para evitar avisos no deseados. Si está habilitado, Alibaba Cloud Model Studio en Pekín también redacta sugerencias con datos limitados sin tu cuenta ni nombres de actividades. Las búsquedas de herramientas van a AMap, DiDi y VariFlight en China continental sin tu cuenta."
                        case .korean: "데이터는 중국 홍콩(Alibaba Cloud)에 저장됩니다. 답변, 번역, 메뉴 인식을 위해 내용이 중국 본토 베이징의 Alibaba Cloud Model Studio로 전송됩니다. 입력 내용은 AI 모델 학습에 사용하지 않으며 App Store v1.0에서는 대화 샘플 검토 기능이 꺼져 있습니다. 알림에서 공유를 켜면 원치 않는 알림을 줄이기 위해 기본 꺼짐 항목을 포함한 음소거 카테고리가 응답 모델에 전달됩니다. 기능 활성화 시 베이징의 Alibaba Cloud Model Studio는 계정이나 일정 항목명 없이 제한된 사실만으로 알림 제안을 작성합니다. 도구 검색은 계정 정보 없이 중국 본토의 AMap, DiDi, VariFlight로 전송됩니다."
                        case .german: "Deine Daten werden in Hongkong, China (Alibaba Cloud) gespeichert. Für Antworten, Übersetzungen und Speisekarten-Scans werden Inhalte an Alibaba Cloud Model Studio in Peking, Festlandchina, gesendet. Wir nutzen deine Eingaben nicht zum Training von KI-Modellen, und in App Store v1.0 ist die Chat-Stichprobenprüfung deaktiviert. Wenn du die Freigabe unter Erinnerungen aktivierst, erhält das Antwortmodell stummgeschaltete Kategorien (inkl. Standardwerte), um unerwünschte Hinweise zu vermeiden. Bei Aktivierung entwirft Alibaba Cloud Model Studio in Peking zudem Erinnerungsvorschläge aus begrenzten Fakten ohne Konto- oder Programmpunktnamen. Tool-Suchen gehen ohne Kontoangaben an AMap, DiDi und VariFlight in Festlandchina."
                        }
                    }
                }()
            ),
            Paragraph(
                id: "not",
                title: {
                    switch language {
                    case .english: "What we don't do"
                    case .chinese: "我们不做什么"
                    case .french: "Ce que nous ne faisons pas"
                    case .japanese: "行わないこと"
                    case .russian: "Чего мы не делаем"
                    case .spanish: "Qué no hacemos"
                    case .korean: "하지 않는 일"
                    case .german: "Was wir nicht tun"
                    }
                }(),
                text: {
                    switch language {
                    case .english: "We do not sell your information or use it for advertising. We do not collect passport or ID numbers, payment card numbers or your contacts."
                    case .chinese: "我们不出售你的信息，也不用于广告；不收集护照等证件号码、支付卡号或你的通讯录。"
                    case .french: "Nous ne vendons pas vos informations et ne les utilisons pas pour la publicité. Nous ne collectons ni numéros de passeport ou de pièce d’identité, ni numéros de carte bancaire, ni vos contacts."
                    case .japanese: "情報を販売したり広告に使ったりしません。パスポートや身分証番号、カード番号、連絡先は収集しません。"
                    case .russian: "Мы не продаём ваши данные и не используем их для рекламы. Мы не собираем номера паспортов, удостоверений, банковских карт и ваши контакты."
                    case .spanish: "No vendemos tu información ni la usamos para publicidad. No recopilamos números de pasaporte o documento, tarjetas de pago ni tus contactos."
                    case .korean: "개인정보를 판매하거나 광고에 사용하지 않습니다. 여권·신분증 번호, 결제 카드 번호, 연락처를 수집하지 않습니다."
                    case .german: "Wir verkaufen deine Daten nicht und nutzen sie nicht für Werbung. Wir erfassen keine Pass- oder Ausweisnummern, Zahlungskartennummern und keine Kontakte."
                    }
                }()
            ),
            Paragraph(
                id: "keep",
                title: {
                    switch language {
                    case .english: "How long we keep it"
                    case .chinese: "保存多久"
                    case .french: "Durée de conservation"
                    case .japanese: "保存期間"
                    case .russian: "Срок хранения"
                    case .spanish: "Cuánto tiempo lo guardamos"
                    case .korean: "보관 기간"
                    case .german: "Speicherdauer"
                    }
                }(),
                text: {
                    switch language {
                    case .english: "Chats, trips and memories are kept until you delete them or close your account. Muted categories sent with messages remain on message receipts until account deletion, even if you clear chat history. Submitted feedback and its question ID also stay with your account until deletion. Account deletion revokes sessions immediately and completes server erasure within 7 calendar days at the latest. Backups roll over after 30 days."
                    case .chinese: "对话、行程和记忆保存到你删除或注销账号为止。随消息发送的静音类别保留在消息回执中，清空聊天不会删除。它们和你提交的反馈及相关提问编号都保存至注销账号。确认注销后会即时吊销登录态，后台物理清除最长不超过 7 个自然日完成。备份按 30 天滚动。"
                    case .french: "Discussions, voyages et mémoires sont conservés jusqu’à leur suppression ou la fermeture du compte. Les catégories en sourdine envoyées avec les messages restent dans les reçus jusqu’à la suppression du compte, même si vous effacez l’historique. Les retours envoyés et l’ID de question associé restent aussi jusqu’à la suppression du compte. La suppression du compte révoque immédiatement les sessions et s’achève sur serveur sous 7 jours calendaires au plus tard. Les sauvegardes tournent sur 30 jours."
                    case .japanese: "チャット、旅行、記憶は削除するかアカウントを閉じるまで保存されます。メッセージに添えたミュートカテゴリは履歴を消去してもアカウント削除まで送信記録に残ります。送信済みフィードバックと質問 ID もアカウント削除まで保存されます。アカウント削除を確認するとセッションは直ちに失効し、サーバー上の完全削除は最長 7 暦日以内に完了します。バックアップは 30 日周期で入れ替わります。"
                    case .russian: "Чаты, поездки и память хранятся до удаления вами или закрытия аккаунта. Отправленные с сообщениями отключённые категории остаются в записях сообщений до удаления аккаунта, даже после очистки чата. Отправленные отзывы и ID вопроса также хранятся до удаления аккаунта. Удаление аккаунта сразу отзывает сеансы и завершается на сервере не позднее 7 календарных дней. Резервные копии обновляются через 30 дней."
                    case .spanish: "Chats, viajes y recuerdos se conservan hasta que los borres o cierres tu cuenta. Las categorías silenciadas enviadas con mensajes permanecen en los registros hasta borrar la cuenta, aunque limpies el historial. Los comentarios enviados y el ID de pregunta también quedan hasta borrar la cuenta. Eliminar la cuenta revoca las sesiones al instante y completa el borrado en servidor en un máximo de 7 días naturales. Las copias de seguridad rotan cada 30 días."
                    case .korean: "채팅, 여행, 기억은 직접 삭제하거나 계정을 닫을 때까지 보관됩니다. 메시지와 함께 전송된 음소거 카테고리는 대화 내역을 지워도 계정 삭제 시까지 메시지 기록에 남습니다. 제출한 의견과 관련 질문 ID도 계정 삭제 시까지 보관됩니다. 계정 삭제를 확인하면 세션이 즉시 해제되며 서버 영구 삭제는 늦어도 7일 이내에 완료됩니다. 백업은 30일 주기로 교체됩니다."
                    case .german: "Chats, Reisen und Erinnerungen bleiben gespeichert, bis du sie löschst oder dein Konto schließt. Mit Nachrichten übermittelte stummgeschaltete Kategorien verbleiben bis zur Kontolöschung in den Nachrichtenprotokollen, auch wenn du den Chatverlauf leerst. Gesendetes Feedback und die zugehörige Frage-ID bleiben bis zur Kontolöschung erhalten. Eine Kontolöschung widerruft Sitzungen sofort und löscht Serverdaten spätestens innerhalb von 7 Kalendertagen. Backups laufen nach 30 Tagen aus."
                    }
                }()
            ),
            Paragraph(
                id: "choices",
                title: {
                    switch language {
                    case .english: "Your choices"
                    case .chinese: "你的选择"
                    case .french: "Vos choix"
                    case .japanese: "あなたの選択"
                    case .russian: "Ваш выбор"
                    case .spanish: "Tus opciones"
                    case .korean: "선택 권한"
                    case .german: "Deine Wahlmöglichkeiten"
                    }
                }(),
                text: {
                    let base = switch language {
                    case .english: "AI processing starts off until you explicitly opt in before first use (or re-confirm if the processing region or disclosure changes). If you keep AI off, offline tools, saved items and SOS remain available. Memory suggestions and location each ask first. Where available, each feedback submission needs your agreement. Only if you choose to preview a driving route will the app send both coordinates to Apple Maps, even for manually selected points. "
                    case .chinese: "首次使用 AI 功能前（或处理地域与说明更新时），App 会先弹窗征求你的明确同意，不会默认静默开启 AI 处理。即使暂不开启，离线工具、收藏与 SOS 仍可正常使用。记忆建议和定位分别询问。反馈功能开放后，每次发送前都征求你的同意。只有你选择预览驾车路线，App 才把起点和终点坐标发给 Apple 地图，手动选点也一样。"
                    case .french: "Le traitement par IA reste désactivé jusqu’à votre accord explicite avant la première utilisation (ou une nouvelle confirmation si la région ou les informations changent). Si vous le laissez désactivé, les outils hors ligne, les favoris et le SOS restent disponibles. Les suggestions de mémoire et la localisation demandent chacune votre accord. Si disponible, chaque envoi de retour nécessite votre confirmation. Ce n’est que si vous prévisualisez un itinéraire routier que l’app transmet les deux coordonnées à Plans d’Apple, même pour des points choisis manuellement. "
                    case .japanese: "AI 処理は初回利用前（または処理地域や説明の更新時）に明示的な同意を得るまでオフのままです。オフのままでもオフラインツール、保存項目、SOS は利用できます。記憶の提案と位置情報はそれぞれ事前に確認します。対応時はフィードバック送信のたびに同意を求めます。運転ルートのプレビューを選んだ場合のみ、手動選択の地点でも両座標を Apple マップへ送信します。"
                    case .russian: "Обработка ИИ остаётся выключенной до вашего явного согласия перед первым использованием (или повторного подтверждения при смене региона или условий). Если оставить ИИ выключенным, офлайн-инструменты, сохранённые места и SOS остаются доступны. Предложения памяти и геолокация запрашиваются отдельно. При доступности каждый отзыв требует вашего согласия. Только при предпросмотре автомаршрута приложение отправляет обе координаты в Карты Apple, даже для точек, выбранных вручную. "
                    case .spanish: "El procesamiento de IA permanece desactivado hasta que das tu consentimiento explícito antes del primer uso (o vuelves a confirmar si cambia la región o el aviso). Si lo dejas desactivado, las herramientas sin conexión, los elementos guardados y el SOS siguen disponibles. Las sugerencias de memoria y la ubicación piden permiso por separado. Si está disponible, cada envío de comentario requiere tu acuerdo. Solo al previsualizar una ruta en coche la app envía ambas coordenadas a Mapas de Apple, incluso para puntos manuales. "
                    case .korean: "AI 처리는 처음 사용하기 전(또는 처리 지역·안내가 변경될 때) 명시적으로 동의할 때까지 꺼진 상태를 유지합니다. 꺼 두어도 오프라인 도구, 저장 항목, SOS는 계속 사용할 수 있습니다. 기억 제안과 위치는 각각 먼저 동의를 구합니다. 지원 시 의견 제출마다 동의를 받습니다. 운전 경로 미리보기를 선택한 경우에만 수동 선택 지점을 포함한 양쪽 좌표를 Apple 지도로 전송합니다. "
                    case .german: "Die KI-Verarbeitung bleibt ausgeschaltet, bis du vor der ersten Nutzung ausdrücklich zustimmst (oder erneut bestätigst, wenn sich Region oder Hinweise ändern). Wenn sie aus bleibt, stehen Offline-Tools, Gespeichertes und SOS weiterhin zur Verfügung. Erinnerungsvorschläge und Standort fragen jeweils vorher um Erlaubnis. Sofern verfügbar, erfordert jedes Feedback deine Zustimmung. Nur wenn du eine Fahrroute in der Vorschau öffnest, sendet die App beide Koordinaten an Apple Karten – auch bei manuell gewählten Punkten. "
                    }
                    return base + choices(language, lioPaths: lioPaths)
                }()
            ),
            Paragraph(
                id: "adults",
                title: {
                    switch language {
                    case .english: "Adults only"
                    case .chinese: "成年人使用"
                    case .french: "Réservé aux adultes"
                    case .japanese: "成人のみ利用可能"
                    case .russian: "Только для взрослых"
                    case .spanish: "Solo para adultos"
                    case .korean: "성인 전용"
                    case .german: "Nur für Erwachsene"
                    }
                }(),
                text: {
                    switch language {
                    case .english: "Go2China is for adults aged 18 and over."
                    case .chinese: "Go2China 面向 18 周岁及以上的成年人。"
                    case .french: "Go2China est réservé aux adultes de 18 ans et plus."
                    case .japanese: "Go2China は 18 歳以上の成人を対象としています。"
                    case .russian: "Go2China предназначен для совершеннолетних от 18 лет."
                    case .spanish: "Go2China es para adultos mayores de 18 años."
                    case .korean: "Go2China는 만 18세 이상 성인을 위한 서비스입니다."
                    case .german: "Go2China richtet sich an Erwachsene ab 18 Jahren."
                    }
                }()
            ),
        ]
    }

    private static func choices(_ language: ShellLanguage, lioPaths: LioPrivacyPaths?) -> String {
        guard let lioPaths else {
            return switch language {
            case .english: "You can delete memories and close your account in Me. You can turn off location for Go2China in system Settings. For anything else, email admin@go2china.space."
            case .chinese: "你可以在「我的」里删除记忆、注销账号；在系统设置里关闭 Go2China 的定位权限。其他请求请发邮件至 admin@go2china.space。"
            case .french: "Vous pouvez supprimer des mémoires et fermer votre compte dans Moi. Vous pouvez désactiver la localisation de Go2China dans les Réglages système. Pour toute autre demande, écrivez à admin@go2china.space."
            case .japanese: "記憶の削除とアカウント削除は「マイページ」から行えます。Go2China の位置情報はシステム設定でオフにできます。その他は admin@go2china.space へご連絡ください。"
            case .russian: "Удалить память и закрыть аккаунт можно в разделе «Профиль». Геолокацию для Go2China можно отключить в системных настройках. По другим вопросам пишите на admin@go2china.space."
            case .spanish: "Puedes borrar recuerdos y cerrar tu cuenta en Yo. Puedes desactivar la ubicación de Go2China en Ajustes del sistema. Para cualquier otra consulta, escribe a admin@go2china.space."
            case .korean: "‘내 정보’에서 기억 삭제 및 계정 삭제를 할 수 있으며 시스템 설정에서 Go2China 위치 권한을 끌 수 있습니다. 기타 요청은 admin@go2china.space로 문의해 주세요."
            case .german: "Du kannst Erinnerungen löschen und dein Konto unter „Ich“ schließen. Den Standortzugriff für Go2China kannst du in den Systemeinstellungen deaktivieren. Für weitere Anfragen schreibe an admin@go2china.space."
            }
        }
        let lioLanguage = language.lioLanguage
        var instructions: [String] = []
        if let path = lioPaths.aiChoices(lioLanguage) {
            let line = switch language {
            case .english: "Manage AI processing under \(path)."
            case .chinese: "在\(path)管理 AI 处理。"
            case .french: "Gérez le traitement par IA dans \(path)."
            case .japanese: "AI 処理は \(path) で管理できます。"
            case .russian: "Управление обработкой ИИ: \(path)."
            case .spanish: "Gestiona el procesamiento de IA en \(path)."
            case .korean: "AI 처리는 \(path)에서 관리할 수 있습니다."
            case .german: "Verwalte die KI-Verarbeitung unter \(path)."
            }
            instructions.append(line)
        }
        if let path = lioPaths.locationChoice(lioLanguage) {
            let line = switch language {
            case .english: "Manage location under \(path)."
            case .chinese: "在\(path)管理定位。"
            case .french: "Gérez la localisation dans \(path)."
            case .japanese: "位置情報は \(path) で管理できます。"
            case .russian: "Управление геолокацией: \(path)."
            case .spanish: "Gestiona la ubicación en \(path)."
            case .korean: "위치는 \(path)에서 관리할 수 있습니다."
            case .german: "Verwalte den Standort unter \(path)."
            }
            instructions.append(line)
        }
        if let path = lioPaths.memoryDeletion(lioLanguage) {
            let line = switch language {
            case .english: "You can delete memories under \(path)."
            case .chinese: "你可以在\(path)里删除记忆。"
            case .french: "Vous pouvez supprimer des mémoires dans \(path)."
            case .japanese: "記憶は \(path) から削除できます。"
            case .russian: "Удалить память можно в \(path)."
            case .spanish: "Puedes borrar recuerdos en \(path)."
            case .korean: "기억은 \(path)에서 삭제할 수 있습니다."
            case .german: "Erinnerungen kannst du unter \(path) löschen."
            }
            instructions.append(line)
        }
        if let path = lioPaths.accountDeletion(lioLanguage) {
            let line = switch language {
            case .english: "You can close your account under \(path)."
            case .chinese: "你可以在\(path)里注销账号。"
            case .french: "Vous pouvez fermer votre compte dans \(path)."
            case .japanese: "アカウントは \(path) から削除できます。"
            case .russian: "Закрыть аккаунт можно в \(path)."
            case .spanish: "Puedes cerrar tu cuenta en \(path)."
            case .korean: "계정은 \(path)에서 삭제할 수 있습니다."
            case .german: "Dein Konto kannst du unter \(path) schließen."
            }
            instructions.append(line)
        }
        let closing = switch language {
        case .english: "You can turn off location for Go2China in system Settings. For anything else, email admin@go2china.space."
        case .chinese: "在系统设置里可关闭 Go2China 的定位权限。其他请求请发邮件至 admin@go2china.space。"
        case .french: "Vous pouvez désactiver la localisation de Go2China dans les Réglages système. Pour toute autre demande, écrivez à admin@go2china.space."
        case .japanese: "システム設定で Go2China の位置情報をオフにできます。その他は admin@go2china.space へご連絡ください。"
        case .russian: "Геолокацию для Go2China можно отключить в системных настройках. По другим вопросам пишите на admin@go2china.space."
        case .spanish: "Puedes desactivar la ubicación de Go2China en Ajustes del sistema. Para cualquier otra consulta, escribe a admin@go2china.space."
        case .korean: "시스템 설정에서 Go2China 위치 권한을 끌 수 있습니다. 기타 요청은 admin@go2china.space로 문의해 주세요."
        case .german: "Den Standortzugriff für Go2China kannst du in den Systemeinstellungen deaktivieren. Für weitere Anfragen schreibe an admin@go2china.space."
        }
        instructions.append(closing)
        let separator = switch language {
        case .chinese, .japanese: ""
        case .english, .french, .russian, .spanish, .korean, .german: " "
        }
        return instructions.joined(separator: separator)
    }
}
