import Foundation

struct LioPaymentGuideStep: Identifiable {
    /// An official page the advice comes from, shown as a link under the card.
    struct Source {
        let name: String
        let url: URL
    }

    let id: String
    let icon: String
    let title: String
    let detail: String
    var source: Source?
}

enum LioPaymentGuideProvider: String, CaseIterable, Identifiable {
    case alipay, weixin
    var id: Self { self }

    func title(in language: LioLanguage) -> String {
        switch self {
        case .alipay:
            language.pick(
                en: "Alipay",
                zh: "支付宝",
                fr: "Alipay",
                ja: "Alipay（支付宝）",
                ru: "Alipay",
                es: "Alipay",
                ko: "알리페이 (Alipay)",
                de: "Alipay"
            )
        case .weixin:
            language.pick(
                en: "Weixin Pay",
                zh: "微信支付",
                fr: "Weixin Pay",
                ja: "Weixin Pay（微信支付）",
                ru: "Weixin Pay",
                es: "Weixin Pay",
                ko: "위챗페이 (Weixin Pay)",
                de: "Weixin Pay"
            )
        }
    }

    /// The pictogram on the guide's first page (#2677), so the two apps are told apart at a glance.
    var symbol: String {
        switch self {
        case .alipay: "wallet.pass.fill"
        case .weixin: "message.fill"
        }
    }

    var officialInstructions: URL {
        switch self {
        case .alipay:
            URL(string: "https://english.beijing.gov.cn/latest/specials/essentialtipsfornewarrivals/paymentservices/202408/t20240830_3785647.html")!
        case .weixin:
            URL(string: "https://www.tenpayglobal.com/en/consumption/wechat/")!
        }
    }

    func steps(in language: LioLanguage) -> [LioPaymentGuideStep] {
        [
            .init(
                id: "register",
                icon: "iphone",
                title: language.pick(
                    en: "Set up the official app",
                    zh: "在官方 App 开通",
                    fr: "Configurer l'app officielle",
                    ja: "公式アプリを設定する",
                    ru: "Настройте официальное приложение",
                    es: "Configura la app oficial",
                    ko: "공식 앱 설정",
                    de: "Offizielle App einrichten"
                ),
                detail: language.pick(
                    en: "Install the official app and follow its sign-in or registration prompts. Choose the country code for your mobile number.",
                    zh: "安装官方 App，按页面提示登录或注册。填写手机号时选择正确的国家或地区区号。",
                    fr: "Installez l'app officielle et suivez les instructions de connexion ou d'inscription. Choisissez l'indicatif de votre numéro mobile.",
                    ja: "公式アプリをインストールし、画面の案内に従ってログインまたは登録します。携帯番号の国番号を正しく選んでください。",
                    ru: "Установите официальное приложение и следуйте подсказкам входа или регистрации. Выберите правильный код страны для номера телефона.",
                    es: "Instala la app oficial y sigue las indicaciones para iniciar sesión o registrarte. Elige el prefijo de país de tu número móvil.",
                    ko: "공식 앱을 설치하고 안내에 따라 로그인 또는 가입하세요. 휴대폰 번호 입력 시 올바른 국가 번호를 선택합니다.",
                    de: "Installiere die offizielle App und folge den Anmelde- oder Registrierungsschritten. Wähle die passende Ländervorwahl für deine Mobilnummer."
                )
            ),
            .init(
                id: "find-card",
                icon: "wallet.pass",
                title: language.pick(
                    en: "Find bank cards",
                    zh: "找到银行卡入口",
                    fr: "Ouvrir la section cartes bancaires",
                    ja: "銀行カードのメニューを開く",
                    ru: "Откройте раздел банковских карт",
                    es: "Busca la sección de tarjetas",
                    ko: "은행 카드 메뉴 찾기",
                    de: "Bankkarten-Bereich öffnen"
                ),
                detail: cardPath(in: language)
            ),
            .init(
                id: "add-card",
                icon: "creditcard",
                title: language.pick(
                    en: "Add your international card",
                    zh: "绑定境外银行卡",
                    fr: "Ajouter votre carte internationale",
                    ja: "海外カードを追加する",
                    ru: "Добавьте международную карту",
                    es: "Añade tu tarjeta internacional",
                    ko: "해외 은행 카드 등록",
                    de: "Internationale Karte hinzufügen"
                ),
                detail: language.pick(
                    en: "Use Add Card or Link a Card in the official app. Confirm your card details and follow any verification prompts from the card issuer.",
                    zh: "在官方 App 里选择添加或绑定银行卡，核对卡片资料并按发卡行提示完成验证。",
                    fr: "Sélectionnez Ajouter ou Lier une carte dans l'app officielle. Confirmez les données de la carte et suivez la validation de votre banque.",
                    ja: "公式アプリでカードの追加・連携を選び、カード情報を確認してカード発行元の認証手順を完了します。",
                    ru: "Выберите добавление или привязку карты в официальном приложении. Проверьте данные карты и пройдите подтверждение от банка.",
                    es: "Usa Añadir o Vincular tarjeta en la app oficial. Confirma los datos de la tarjeta y sigue la verificación del banco emisor.",
                    ko: "공식 앱에서 카드 추가 또는 연결을 선택하고 카드 정보를 확인한 뒤 카드사 인증 절차를 완료하세요.",
                    de: "Wähle in der offiziellen App „Karte hinzufügen“ oder „Karte verknüpfen“. Bestätige die Kartendaten und folge den Bestätigungsschritten deiner Bank."
                )
            ),
            .init(
                id: "verify",
                icon: "checkmark.shield",
                title: language.pick(
                    en: "Finish any verification",
                    zh: "按提示完成验证",
                    fr: "Terminer la vérification",
                    ja: "本人確認を完了する",
                    ru: "Завершите проверку личности",
                    es: "Completa la verificación",
                    ko: "본인 인증 완료",
                    de: "Bestätigung abschließen"
                ),
                detail: language.pick(
                    en: "If the app asks you to verify your identity, enter the details from the accepted document in that app. Check its confirmation before relying on the card.",
                    zh: "如果官方 App 要求实名，请按其提示填写支持的证件信息。看到绑卡成功提示后，再用这张卡支付。",
                    fr: "Si l'app demande une vérification d'identité, saisissez les informations d'un document accepté. Attendez la confirmation avant de payer avec la carte.",
                    ja: "アプリから本人確認を求められた場合は、対応する身分証情報を入力します。登録完了の表示を確認してから利用してください。",
                    ru: "Если приложение запросит подтверждение личности, введите данные подходящего документа. Дождитесь подтверждения перед оплатой картой.",
                    es: "Si la app pide verificar tu identidad, introduce los datos de un documento admitido y espera la confirmación antes de usar la tarjeta.",
                    ko: "앱에서 실명 인증을 요청하면 지원되는 신분증 정보를 입력하세요. 카드 등록 완료 안내를 확인한 뒤 결제에 사용합니다.",
                    de: "Falls die App eine Identitätsprüfung verlangt, gib die Daten eines akzeptierten Ausweises ein. Warte die Bestätigung ab, bevor du mit der Karte bezahlst."
                )
            ),
        ]
    }

    static func problems(in language: LioLanguage) -> [LioPaymentGuideStep] {
        [
            .init(
                id: "sms",
                icon: "message",
                title: language.pick(
                    en: "Verification message missing",
                    zh: "收不到验证码",
                    fr: "Code de vérification non reçu",
                    ja: "認証コードが届かない",
                    ru: "Не приходит SMS с кодом",
                    es: "No llega el código de verificación",
                    ko: "인증 문자가 오지 않음",
                    de: "Bestätigungscode kommt nicht an"
                ),
                detail: language.pick(
                    en: "Check the country code and phone number. If you still cannot receive the message, use the official app's help.",
                    zh: "核对区号和手机号。仍收不到短信时，使用官方 App 的帮助入口。",
                    fr: "Vérifiez l'indicatif pays et le numéro de téléphone. Si le SMS n'arrive toujours pas, utilisez l'aide de l'app officielle.",
                    ja: "国番号と電話番号を確認してください。それでも届かない場合は公式アプリのヘルプを利用します。",
                    ru: "Проверьте код страны и номер телефона. Если сообщение всё ещё не приходит, обратитесь в справку официального приложения.",
                    es: "Comprueba el prefijo del país y el número de teléfono. Si sigues sin recibirlo, usa la ayuda de la app oficial.",
                    ko: "국가 번호와 휴대폰 번호를 확인하세요. 계속 문자를 받지 못하면 공식 앱의 고객센터를 이용하세요.",
                    de: "Prüfe Ländervorwahl und Rufnummer. Wenn weiterhin keine SMS ankommt, nutze die Hilfe in der offiziellen App."
                )
            ),
            .init(
                id: "issuer",
                icon: "exclamationmark.triangle",
                title: language.pick(
                    en: "Card linking rejected",
                    zh: "绑卡被拒绝",
                    fr: "Liaison de carte refusée",
                    ja: "カード登録が拒否された",
                    ru: "Привязка карты отклонена",
                    es: "Vinculación de tarjeta rechazada",
                    ko: "카드 연결이 거부됨",
                    de: "Kartenverknüpfung abgelehnt"
                ),
                detail: language.pick(
                    en: "Check the app's supported card types. The card issuer may need to approve linking. Contact the issuer or the payment app's support if verification fails.",
                    zh: "在官方 App 检查支持的卡种。绑卡可能需要发卡行验证，验证失败时联系发卡行或支付平台客服。",
                    fr: "Vérifiez les types de cartes pris en charge par l'app. Votre banque peut devoir approuver la liaison ; contactez-la ou le support de l'app en cas d'échec.",
                    ja: "アプリが対応するカードブランドを確認してください。発行会社の承認が必要な場合があるため、失敗時は発行会社または決済アプリのサポートに連絡してください。",
                    ru: "Проверьте поддерживаемые типы карт в приложении. Возможно, требуется одобрение банка-эмитента; при сбое обратитесь в банк или поддержку приложения.",
                    es: "Comprueba los tipos de tarjeta admitidos en la app. Puede requerirse autorización del banco emisor; contacta con el banco o el soporte de la app si falla.",
                    ko: "공식 앱에서 지원하는 카드 종류를 확인하세요. 카드사 승인이 필요할 수 있으며 인증 실패 시 카드사나 결제 앱 고객센터에 문의하세요.",
                    de: "Prüfe die unterstützten Kartentypen der App. Eventuell muss deine Bank die Verknüpfung freigeben; wende dich bei Fehlschlag an deine Bank oder den App-Support."
                )
            ),
            .init(
                id: "identity",
                icon: "person.text.rectangle",
                title: language.pick(
                    en: "Identity details rejected",
                    zh: "证件核验失败",
                    fr: "Vérification d'identité refusée",
                    ja: "身分証の認証に失敗した",
                    ru: "Данные документа отклонены",
                    es: "Datos de identidad rechazados",
                    ko: "신분증 인증 실패",
                    de: "Ausweisdaten abgelehnt"
                ),
                detail: language.pick(
                    en: "Check that the selected document type, name and number match your document. Follow any correction instructions in the official app.",
                    zh: "核对证件类型、姓名和号码是否与证件一致，按官方 App 的修正提示继续。",
                    fr: "Vérifiez que le type de document, le nom et le numéro correspondent exactement à votre pièce. Suivez les instructions de correction dans l'app officielle.",
                    ja: "選択した書類種別、氏名、番号が身分証と一致しているか確認し、公式アプリの修正案内に従ってください。",
                    ru: "Убедитесь, что тип документа, имя и номер точно совпадают с документом. Следуйте подсказкам исправления в официальном приложении.",
                    es: "Comprueba que el tipo de documento, el nombre y el número coincidan exactamente con tu documento y sigue las indicaciones en la app oficial.",
                    ko: "선택한 신분증 유형, 성명, 번호가 실제 신분증과 일치하는지 확인하고 공식 앱의 수정 안내를 따르세요.",
                    de: "Prüfe, ob Dokumenttyp, Name und Nummer exakt mit deinem Ausweis übereinstimmen, und folge den Korrekturhinweisen in der offiziellen App."
                )
            ),
        ]
    }

    /// When a payment fails (JT, 2026-11-25): only what an official or government page states, checked
    /// 2026-11-25. Amounts can change, so every number points to the payment page.
    static func paymentFailures(in language: LioLanguage) -> [LioPaymentGuideStep] {
        let pbocNews = LioPaymentGuideStep.Source(
            name: language.pick(
                en: "Guangdong government website: PBOC payment guide for foreign visitors (news, 2024)",
                zh: "广东省政府网转载：人民银行发布外籍来华人员支付指南（2024）",
                fr: "Site du gouvernement du Guangdong : guide de paiement PBOC pour visiteurs étrangers (2024)",
                ja: "広東省政府サイト：中国人民銀行・訪中外国人向け決済ガイド（2024）",
                ru: "Сайт правительства Гуандуна: гид НБК по оплате для иностранных гостей (2024)",
                es: "Web del gobierno de Guangdong: guía de pagos del PBOC para visitantes extranjeros (2024)",
                ko: "광둥성 정부 웹사이트: 중국인민은행 외국인 결제 가이드 (2024)",
                de: "Regierungsportal Guangdong: PBOC-Zahlungsleitfaden für ausländische Besucher (2024)"
            ),
            url: URL(string: "https://www.gd.gov.cn/zwgk/zcjd/gnzcsd/content/post_4391477.html")!)
        let weixinHelp = LioPaymentGuideStep.Source(
            name: language.pick(
                en: "WeChat Help Center: international cards",
                zh: "微信帮助中心：国际卡",
                fr: "Centre d'aide WeChat : cartes internationales",
                ja: "WeChat ヘルプセンター：国際カード",
                ru: "Справочный центр WeChat: международные карты",
                es: "Centro de ayuda de WeChat: tarjetas internacionales",
                ko: "WeChat 고객센터: 국제 카드",
                de: "WeChat-Hilfecenter: Internationale Karten"
            ),
            url: URL(string: "https://help.wechat.com/cgi-bin/micromsg-bin/oshelpcenter?t=help_center%2Fw_topic_detail&opcode=2&id=2307252mur7f2307257zfyfe&lang=en&plat=ios&Channel=helpcenter")!)
        return [
            .init(
                id: "scan-fails",
                icon: "qrcode.viewfinder",
                title: language.pick(
                    en: "If a QR payment won't go through",
                    zh: "扫码付不了时",
                    fr: "Si un paiement QR échoue",
                    ja: "QR決済ができないとき",
                    ru: "Если оплата по QR-коду не проходит",
                    es: "Si un pago con código QR no pasa",
                    ko: "QR 결제가 되지 않을 때",
                    de: "Wenn eine QR-Zahlung nicht durchgeht"
                ),
                detail: language.pick(
                    en: "At shops showing the Visa, Mastercard or UnionPay logo, you can pay with that card directly instead. If there is no logo, ask the cashier whether cards are accepted.",
                    zh: "在有 Visa、Mastercard、银联等受理标识的商户，可以直接用对应的卡刷卡付款；没有标识的，可以问收银员能不能刷卡。",
                    fr: "Dans les commerces affichant le logo Visa, Mastercard ou UnionPay, payez directement avec la carte correspondante. Sans logo, demandez à la caisse si les cartes sont acceptées.",
                    ja: "Visa・Mastercard・銀聯などのマークがある店舗では、そのままカード決済できます。表示がない場合はレジでカード可否を尋ねてください。",
                    ru: "В магазинах с логотипом Visa, Mastercard или UnionPay можно оплатить картой напрямую. Если логотипа нет, уточните на кассе, принимают ли карты.",
                    es: "En comercios con el logotipo de Visa, Mastercard o UnionPay puedes pagar directamente con esa tarjeta. Si no hay logotipo, pregunta en caja si aceptan tarjeta.",
                    ko: "Visa, Mastercard, 유니온페이 로고가 표시된 매장에서는 해당 카드로 직접 결제할 수 있습니다. 표시가 없으면 계산대에 카드 결제 가능 여부를 문의하세요.",
                    de: "In Geschäften mit Visa-, Mastercard- oder UnionPay-Logo kannst du direkt mit dieser Karte bezahlen. Ohne Logo frage an der Kasse nach Kartenzahlung."
                ),
                source: pbocNews
            ),
            .init(
                id: "limit",
                icon: "gauge.with.dots.needle.67percent",
                title: language.pick(
                    en: "Over the limit",
                    zh: "超过限额",
                    fr: "Plafond dépassé",
                    ja: "利用上限を超えたとき",
                    ru: "Превышен лимит",
                    es: "Por encima del límite",
                    ko: "결제 한도 초과",
                    de: "Limit überschritten"
                ),
                detail: language.pick(
                    en: "Weixin Pay states that international cards can pay up to RMB 6,500 per payment, RMB 50,000 a month and RMB 65,000 a year. For Alipay's limit, check the payment page. For more, pay by card or in cash. Limits can change; check the payment page for the current one.",
                    zh: "微信支付写明，外卡单笔最多 6,500 元、每月累计 50,000 元、每年累计 65,000 元；支付宝的外卡限额请看付款页面。超过时请刷卡或付现金。限额可能调整，以付款页面显示为准。",
                    fr: "Weixin Pay indique un plafond pour cartes internationales de 6 500 RMB par paiement, 50 000 RMB par mois et 65 000 RMB par an. Pour le plafond d'Alipay, consultez la page de paiement. Au-delà, payez par carte ou en espèces. Les plafonds peuvent évoluer ; vérifiez la page de paiement.",
                    ja: "Weixin Pay の案内では、海外カードの上限は1回 6,500 元、月間 50,000 元、年間 65,000 元です。Alipay の上限は決済画面で確認してください。超過時はカードまたは現金で支払います。上限は変わる場合があるため、決済画面の表示を基準にしてください。",
                    ru: "По данным Weixin Pay, лимиты для международных карт: до 6 500 RMB за платёж, 50 000 RMB в месяц и 65 000 RMB в год. Лимит Alipay смотрите на экране оплаты. Свыше лимита платите картой или наличными. Лимиты могут меняться — ориентируйтесь на экран оплаты.",
                    es: "Weixin Pay indica para tarjetas internacionales un máximo de 6.500 RMB por pago, 50.000 RMB al mes y 65.000 RMB al año. Consulta el límite de Alipay en la pantalla de pago. Si lo superas, paga con tarjeta o en efectivo. Los límites pueden cambiar; revisa la pantalla de pago.",
                    ko: "Weixin Pay 안내에 따르면 해외카드는 건당 최대 6,500위안, 월 50,000위안, 연 65,000위안까지 결제할 수 있습니다. Alipay 한도는 결제 화면에서 확인하세요. 초과 시 카드나 현금으로 결제하며, 한도는 변경될 수 있으므로 결제 화면 표시를 기준으로 하세요.",
                    de: "Laut Weixin Pay gelten für internationale Karten Limits von 6.500 RMB pro Zahlung, 50.000 RMB pro Monat und 65.000 RMB pro Jahr. Das Alipay-Limit steht auf der Zahlungsseite. Darüber hinaus zahle per Karte oder bar. Limits können sich ändern; maßgeblich ist die Zahlungsseite."
                ),
                source: weixinHelp
            ),
            .init(
                id: "fee",
                icon: "percent",
                title: language.pick(
                    en: "A 3% fee was added",
                    zh: "多收了 3% 服务费",
                    fr: "Frais de 3 % ajoutés",
                    ja: "3% の手数料が加算された",
                    ru: "Добавлена комиссия 3%",
                    es: "Se añadió una comisión del 3 %",
                    ko: "3% 수수료가 추가됨",
                    de: "3 % Servicegebühr berechnet"
                ),
                detail: language.pick(
                    en: "This applies to payments with an international card in Alipay or Weixin Pay: up to RMB 200 has no service fee, and above RMB 200 a 3% fee is added. It is not a failed payment. Check the payment page for the final fee.",
                    zh: "这是支付宝、微信支付用外卡付款的规则：单笔不超过 200 元免服务费，超过 200 元收 3%。这不是付款失败；费用以付款页面显示为准。",
                    fr: "Cette règle s'applique aux paiements par carte internationale dans Alipay ou Weixin Pay : sans frais jusqu'à 200 RMB, puis 3 % au-delà de 200 RMB. Ce n'est pas un échec de paiement. Vérifiez les frais finaux sur la page de paiement.",
                    ja: "Alipay・Weixin Pay での海外カード決済ルールです。1回 200 元以下は手数料無料、200 元超は 3% が加算されます。決済エラーではありません。最終手数料は決済画面で確認してください。",
                    ru: "Это правило для оплаты международной картой в Alipay и Weixin Pay: до 200 RMB комиссии нет, свыше 200 RMB добавляется 3%. Это не ошибка оплаты. Итоговую комиссию смотрите на экране оплаты.",
                    es: "Aplica a pagos con tarjeta internacional en Alipay o Weixin Pay: hasta 200 RMB no hay comisión y por encima de 200 RMB se añade un 3 %. No es un fallo de pago. Comprueba la comisión final en la pantalla de pago.",
                    ko: "Alipay 및 Weixin Pay의 해외카드 결제 규정입니다. 건당 200위안 이하는 수수료 무료, 200위안 초과는 3%가 부과됩니다. 결제 오류가 아니며, 최종 수수료는 결제 화면에서 확인하세요.",
                    de: "Dies gilt für Zahlungen mit internationaler Karte in Alipay oder Weixin Pay: Bis 200 RMB fallen keine Gebühren an, darüber 3 %. Es handelt sich nicht um eine fehlgeschlagene Zahlung. Prüfe die endgültige Gebühr auf der Zahlungsseite."
                ),
                source: .init(
                    name: language.pick(
                        en: "Guizhou Foreign Affairs Office guide for foreigners (Dec 2024)",
                        zh: "贵州省外办外籍人士指南（2024 年 12 月）",
                        fr: "Guide pour étrangers du Bureau des affaires étrangères du Guizhou (déc. 2024)",
                        ja: "貴州省外事弁公室・外国人向けガイド（2024年12月）",
                        ru: "Гид для иностранцев Управления иностранных дел Гуйчжоу (дек. 2024)",
                        es: "Guía para extranjeros de la Oficina de Asuntos Exteriores de Guizhou (dic. 2024)",
                        ko: "구이저우성 외사판공실 외국인 가이드 (2024년 12월)",
                        de: "Leitfaden des Außenamts Guizhou für ausländische Besucher (Dez. 2024)"
                    ),
                    url: URL(string: "https://www.eguizhou.gov.cn/2024-12/25/c_1059232.htm")!
                )
            ),
            .init(
                id: "transfer",
                icon: "person.2.slash",
                title: language.pick(
                    en: "Transfers and red packets aren't supported",
                    zh: "转账和发红包用不了",
                    fr: "Virements et enveloppes rouges indisponibles",
                    ja: "送金と紅包（お年玉）は利用不可",
                    ru: "Переводы и красные конверты недоступны",
                    es: "No se admiten transferencias ni sobres rojos",
                    ko: "송금과 홍바오는 지원되지 않음",
                    de: "Überweisungen & rote Umschläge nicht verfügbar"
                ),
                detail: language.pick(
                    en: "Weixin Pay states that international cards do not support transfers or red packets. To pay a person, you can pay in cash.",
                    zh: "微信支付写明，外卡不支持转账和发红包。需要给个人付钱时，可以改付现金。",
                    fr: "Weixin Pay indique que les cartes internationales ne prennent pas en charge les virements ni les enveloppes rouges. Pour régler une personne, payez en espèces.",
                    ja: "Weixin Pay の案内では、海外カードは送金や紅包に対応していません。個人への支払いが必要な場合は現金を利用できます。",
                    ru: "Weixin Pay указывает, что международные карты не поддерживают переводы и красные конверты. Для расчёта с частным лицом используйте наличные.",
                    es: "Weixin Pay indica que las tarjetas internacionales no admiten transferencias ni sobres rojos. Para pagar a una persona, puedes usar efectivo.",
                    ko: "Weixin Pay 안내에 따르면 해외카드는 송금과 홍바오를 지원하지 않습니다. 개인에게 지불할 때는 현금을 이용할 수 있습니다.",
                    de: "Laut Weixin Pay unterstützen internationale Karten weder Überweisungen noch rote Umschläge. Für Zahlungen an Privatpersonen kannst du bar bezahlen."
                ),
                source: weixinHelp
            ),
            .init(
                id: "cash",
                icon: "banknote",
                title: language.pick(
                    en: "When you need cash",
                    zh: "需要现金时",
                    fr: "Si vous avez besoin d'espèces",
                    ja: "現金が必要なとき",
                    ru: "Если нужны наличные",
                    es: "Cuando necesites efectivo",
                    ko: "현금이 필요할 때",
                    de: "Wenn du Bargeld brauchst"
                ),
                detail: language.pick(
                    en: "Withdraw yuan with your bank card at an ATM showing its card network's logo, or exchange foreign cash at a bank branch, exchange counter or exchange machine showing the currency exchange sign.",
                    zh: "可以用银行卡在有对应卡组织标识的 ATM 取人民币，也可以在有货币兑换标识的银行网点、兑换机构或自助兑换机，用外币现金换人民币。",
                    fr: "Retirez des yuans avec votre carte à un distributeur affichant le logo de votre réseau, ou changez vos devises en banque, bureau de change ou borne affichant le signe de change.",
                    ja: "対応ブランド表示のあるATMで銀行カードから人民元を引き出すか、両替表示のある銀行窓口・両替所・自動両替機で外貨現金を両替できます。",
                    ru: "Снимите юани картой в банкомате с логотипом вашей платёжной системы либо обменяйте наличную валюту в банке, обменном пункте или автомате со знаком обмена.",
                    es: "Retira yuanes con tu tarjeta en un cajero con el logotipo de tu red o cambia divisas en efectivo en un banco, casa de cambio o máquina con el símbolo de cambio.",
                    ko: "해당 카드사 로고가 있는 ATM에서 위안화를 출금하거나, 환전 표시가 있는 은행 지점·환전소·무인 환전기에서 외화 현금을 환전할 수 있습니다.",
                    de: "Hebe Yuan mit deiner Bankkarte an einem Geldautomaten mit passendem Kartenlogo ab oder tausche Bargeld bei Bankfilialen, Wechselstuben oder Wechselautomaten mit Geldwechsel-Zeichen."
                ),
                source: pbocNews
            ),
        ]
    }

    private func cardPath(in language: LioLanguage) -> String {
        switch self {
        case .alipay:
            language.pick(
                en: "In Alipay, open Me, then Bank Cards. If the menus look different, use the current official guide.",
                zh: "在支付宝打开「我的」，再进入「银行卡」。如菜单与说明不同，请查看当前官方指南。",
                fr: "Dans Alipay, ouvrez Moi puis Cartes bancaires. Si les menus diffèrent, consultez le guide officiel actuel.",
                ja: "Alipayで「Me」→「Bank Cards」を開きます。メニュー構成が異なる場合は最新の公式ガイドを参照してください。",
                ru: "В Alipay откройте «Me», затем «Bank Cards». Если меню отличается, сверьтесь с актуальным официальным гидом.",
                es: "En Alipay, abre Yo y luego Tarjetas bancarias. Si los menús cambian, consulta la guía oficial vigente.",
                ko: "Alipay에서 「Me」 → 「Bank Cards」로 이동하세요. 메뉴가 다르면 최신 공식 가이드를 참고하세요.",
                de: "Öffne in Alipay „Ich“ und dann „Bankkarten“. Falls die Menüs anders aussehen, nutze den aktuellen offiziellen Leitfaden."
            )
        case .weixin:
            language.pick(
                en: "In WeChat, look for Services under Me, then open Wallet and Bank Cards. Refer to the official guide if the menu differs.",
                zh: "在微信的「我」中找到「服务」，再进入「钱包」和「银行卡」。如菜单与说明不同，请查看官方指南。",
                fr: "Dans WeChat, ouvrez Services sous Moi, puis Portefeuille et Cartes bancaires. Consultez le guide officiel si le menu diffère.",
                ja: "WeChatの「Me」から「Services」を開き、「Wallet」→「Bank Cards」へ進みます。異なる場合は公式ガイドを確認してください。",
                ru: "В WeChat найдите «Services» в разделе «Me», затем откройте «Wallet» и «Bank Cards». При отличиях сверьтесь с официальным гидом.",
                es: "En WeChat, entra en Servicios dentro de Yo y luego abre Cartera y Tarjetas bancarias. Consulta la guía oficial si el menú cambia.",
                ko: "WeChat의 「Me」에서 「Services」를 찾은 뒤 「Wallet」과 「Bank Cards」를 여세요. 메뉴가 다르면 공식 가이드를 확인하세요.",
                de: "Öffne in WeChat unter „Ich“ den Punkt „Dienste“ und dann „Wallet“ sowie „Bankkarten“. Bei Abweichungen hilft der offizielle Leitfaden."
            )
        }
    }
}
