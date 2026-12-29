import Foundation

/// Complete 8-language (`en / zh / fr / ja / ru / es / ko / de`) catalog for Build 112-B (`#B04 G2C Living`):
/// 1. 8-city 30-day newcomer onboarding checklists + pure-Chinese Landlord 24h Police Registration ShowCard.
/// 2. 12-item Chinese lease red-flag review checklist + polite pure-Chinese negotiation ShowCards.
/// 3. 12 high-frequency daily China message reply templates (CaiNiao/Fengchao, property, landlord, courier).
/// 4. Honest compliance disclosures (no China digital nomad visa, non-legal/non-tax advice, zero-PII local storage).
public enum LioLivingData {
    // MARK: - Entry & Global UI Copy

    public static let entryTitle = LioLivingCopy(
        en: "Living in China",
        zh: "在华长期生活",
        fr: "Vivre en Chine",
        ja: "中国での長期生活",
        ru: "Жизнь в Китае",
        es: "Vivir en China",
        ko: "중국 장기 거주",
        de: "Leben in China"
    )

    public static let entrySubtitle = LioLivingCopy(
        en: "30-day setup, lease check, daily replies & 183d tracker",
        zh: "30 天安家、租房避坑、日常回复与 183 天追踪",
        fr: "Installation 30 j, bail, réponses et suivi 183 j",
        ja: "30日生活立ち上げ・賃貸確認・日常返信・183日管理",
        ru: "Переезд 30 дн., аренда, ответы и трекер 183 дн.",
        es: "Instalación 30 d, contrato, respuestas y 183 días",
        ko: "30일 정착·임대 점검·일상 답장·183일 추적",
        de: "30-Tage-Start, Miet-Check, Antworten & 183-Tage-Tracker"
    )

    public static let leaseDisclaimerFull = LioLivingCopy(
        en: "Informational bilingual checklist only — not PRC legal advice. Contract notes stay strictly on this phone, are never uploaded to long-term memory or AI training pools, and never replace a licensed PRC lawyer.",
        zh: "免责声明：本租房核对清单仅作中英对照信息辅助，不构成中国执业律师法律意见。相关核对记录仅保留在本机，绝不进入长期记忆或模型训练池；重要纠纷请咨询中国执业律师。",
        fr: "Liste bilingue à titre informatif uniquement — ne constitue pas un conseil juridique en Chine. Vos coches restent uniquement sur ce téléphone et n’entrent jamais dans la mémoire long terme ni l’entraînement IA.",
        ja: "本チェックリストは中英対照の情報補助のみであり、中国弁護士による法的助言ではありません。チェック記録は端末内のみに保存され、長期記憶やAI学習には一切送信されません。",
        ru: "Только информационный чек-лист — не является юридической консультацией по праву КНР. Отметки хранятся только на этом устройстве и не передаются в память или обучение ИИ.",
        es: "Lista bilingüe solo informativa: no constituye asesoramiento legal en China. Tus marcas permanecen solo en este teléfono y nunca entran en la memoria a largo plazo ni en el entrenamiento de IA.",
        ko: "중영 대조 정보 참고용이며 중국 공인 변호사의 법률 자문이 아닙니다. 체크 기록은 이 기기에만 저장되며 장기 기억이나 AI 학습에 절대 업로드되지 않습니다.",
        de: "Nur zweisprachige Informationshilfe — keine chinesische Rechtsberatung. Deine Markierungen bleiben lokal auf diesem Gerät und gelangen niemals in Langzeitgedächtnis oder KI-Training."
    )

    public static let leaseDisclaimerShort = LioLivingCopy(
        en: "Bilingual reference only — not licensed PRC legal advice.",
        zh: "仅作双语信息辅助，不构成中国执业法律意见。",
        fr: "Référence bilingue uniquement — pas un avis juridique.",
        ja: "中英対照の情報補助のみ・法的助言ではありません。",
        ru: "Только справочная помощь — не юридическая консультация.",
        es: "Solo referencia bilingüe — no es asesoramiento legal.",
        ko: "정보 참고용이며 법률 자문이 아닙니다.",
        de: "Nur Informationshilfe — keine Rechtsberatung."
    )

    public static let honestNomadNotice = LioLivingCopy(
        en: "Honest compliance notice: Mainland China has no dedicated digital nomad visa. 30-day visa-free stays prohibit local employment in Mainland China; local work requires a valid Z work permit and residence permit.",
        zh: "诚实合规提示：中国目前没有专门的“数字游民签证”。30 天免签不可从事中国境内本地受雇工作；在华受雇工作须依法取得 Z 字工作许可与居留许可。",
        fr: "Avis de conformité : la Chine continentale ne propose pas de visa nomade numérique dédié. Le séjour sans visa de 30 jours interdit l’emploi local en Chine continentale ; un permis de travail Z est obligatoire.",
        ja: "コンプライアンス案内：中国本土には専用のデジタルノマドビザはありません。30日間ビザ免除では中国本土での現地就労は禁止されており、就労にはZビザ・就労許可と居留許可が必要です。",
        ru: "Честное уведомление: в материковом Китае нет специальной визы цифрового кочевника. 30-дневный безвизовый въезд запрещает местную работу по найму в Китае; требуется рабочая виза Z и ВНЖ.",
        es: "Aviso de cumplimiento: China continental no dispone de visado para nómadas digitales. La estancia sin visado de 30 días prohíbe el empleo local en China; trabajar allí exige permiso Z y residencia.",
        ko: "정직한 규정 안내: 중국 본토에는 전용 디지털 노마드 비자가 없습니다. 30일 무비자 체류 중에는 중국 현지 고용 근무가 금지되며, 현지 취업 시 Z 취업허가와 거류허가가 필요합니다.",
        de: "Ehrlicher Compliance-Hinweis: Festlandchina bietet kein spezielles Digital-Nomad-Visum an. Bei einer 30-tägigen visumfreien Einreise ist lokale Beschäftigung in China untersagt; hierfür ist ein Z-Arbeitstitel erforderlich."
    )

    public static let nonTaxDisclaimer = LioLivingCopy(
        en: "Calculated strictly on this phone with zero passport uploads — informational reference only, not licensed immigration or tax advice. Confirm 183-day tax status and renewal documents with official authorities or a licensed advisor.",
        zh: "所有天数与到期提醒均在本机离线计算、绝不上传护照隐私，仅作日程参考，不构成执业律师或注册税务师意见。请以出入境与税务机关或持牌专业人士核定为准。",
        fr: "Calculé localement sur ce téléphone sans aucun envoi de données de passeport — à titre indicatif uniquement, sans valeur de conseil fiscal ou migratoire agréé.",
        ja: "パスポート情報を一切送信せず端末内で計算します。あくまで予定管理の参考であり、弁護士・税理士による公式見解ではありません。",
        ru: "Расчёт выполняется локально на телефоне без отправки паспортных данных — только для справки, не является миграционной или налоговой консультацией.",
        es: "Calculado solo en este teléfono sin subir datos del pasaporte: referencia informativa, no asesoramiento fiscal ni migratorio oficial.",
        ko: "여권 정보를 서버에 올리지 않고 기기에서 직접 계산합니다. 일정 참고용이며 공인 세무·이민 자문이 아닙니다.",
        de: "Wird lokal auf diesem Gerät ohne Pass-Upload berechnet — nur zur Orientierung, keine zugelassene Steuer- oder Einwanderungsberatung."
    )

    // MARK: - Landlord 24h Police Registration Pure-Chinese BrightFace ShowCard

    /// Pure Simplified Chinese card helping foreign tenants explain 24h police registration politely to landlords.
    /// Guarantees single "您好" (via `leadZH`) and single "谢谢" (via `brightFaceClosing`).
    static func landlordRegistrationShowCard(language: LioLanguage) -> LioShowCardContent {
        let gloss = LioLivingCopy(
            en: "According to China Entry-Exit rules, foreign tenants must complete temporary residence registration within 24 hours. Could you please share a copy of the property deed and your ID (marked 'For foreign police registration only') or confirm in the police mini-program?",
            zh: "根据中国出入境管理规定，外籍住户入住后须在 24 小时内办理《临时住宿登记表》。烦请配合提供房产证与房东身份证复印件（可注明“仅限办理外籍住宿登记使用”），或在当地公安线上小程序协助确认。",
            fr: "Selon la réglementation chinoise, les résidents étrangers doivent effectuer l’enregistrement temporaire sous 24 h. Pourriez-vous fournir une copie du titre de propriété et de votre pièce d’identité (annotée « uniquement pour l’enregistrement ») ou valider dans le mini-programme ?",
            ja: "中国の出入国管理規定により、外国人居住者は入居後24時間以内に臨時宿泊登録を行う必要があります。不動産証と身分証のコピー（「外国人宿泊登録専用」と明記可）のご提供、または公安ミニプログラムでの確認にご協力ください。",
            ru: "По правилам въезда и выезда КНР иностранные жильцы обязаны оформить временную регистрацию за 24 часа. Прошу предоставить копии свидетельства о собственности и ID (с пометкой «только для регистрации») или подтвердить в мини-программе полиции.",
            es: "Según la normativa migratoria china, los inquilinos extranjeros deben registrarse en 24 horas. ¿Podría facilitar copia de la escritura y su documento (indicando «solo para registro policial») o confirmar en el miniprograma?",
            ko: "중국 출입국 관리 규정에 따라 외국인 입주자는 입주 후 24시간 이내에 임시 숙박 등록을 해야 합니다. 부동산 등기증과 신분증 사본(‘외국인 숙박 등록 전용’ 기재 가능) 제공 또는 공안 미니프로그램 확인에 협조 부탁드립니다.",
            de: "Nach chinesischem Aufenthaltsrecht müssen ausländische Mieter sich binnen 24 Stunden anmelden. Könnten Sie eine Kopie der Eigentumsurkunde und Ihres Ausweises (Vermerk „Nur zur Polizeimeldung“) bereitstellen oder im Polizei-Miniprogramm bestätigen?"
        )
        return LioLivingShowCardBuilder.makePureChineseCard(
            language: language,
            leadZH: "您好！我是新入住的外籍租客，想请您协助办理住宿登记：",
            mainZH: "入住 24 小时内须办理《临时住宿登记表》",
            detailsZH: [
                "1. 需要房产证复印件与您的身份证复印件（可手写注明“仅限办理外籍住宿登记使用”）。",
                "2. 如本市支持线上申报，也可直接在公安小程序里扫码确认，无需跑腿。",
                "3. 这是外籍住户的法定登记手续，不会给您增加额外麻烦。"
            ],
            english: gloss.en,
            localizedGloss: gloss.text(language),
            noteZH: "办完后我会把登记表拍照留存，方便双方记录。",
            noteLocalized: LioLivingCopy(
                en: "Required within 24 hours after moving into private housing.",
                zh: "入住私人住宅后 24 小时内须完成登记。",
                fr: "Obligatoire dans les 24 heures après l’emménagement.",
                ja: "民間住宅への入居後24時間以内の手続きが必要です。",
                ru: "Обязательно в течение 24 часов после заселения.",
                es: "Obligatorio en las 24 horas posteriores a la entrada.",
                ko: "민간 주택 입주 후 24시간 이내 필수 절차입니다.",
                de: "Pflicht binnen 24 Stunden nach Einzug in eine Privatwohnung."
            ).text(language)
        )
    }

    // MARK: - 1. 8-City 30-Day Newcomer Onboarding Checklists

    private static let stepTitles: [LioLivingOnboardingCategory: LioLivingCopy] = [
        .policeRegistration: LioLivingCopy(
            en: "24h Police Accommodation Registration",
            zh: "24 小时派出所临时住宿登记",
            fr: "Enregistrement police sous 24 h",
            ja: "24時間以内の派出所宿泊登録",
            ru: "Регистрация в полиции за 24 ч",
            es: "Registro policial en 24 horas",
            ko: "24시간 이내 파출소 임시 숙박 등록",
            de: "24-Std.-Polizeianmeldung (Paichusuo)"
        ),
        .simMrz: LioLivingCopy(
            en: "Real-Name SIM & Passport MRZ Name Match",
            zh: "实名手机卡与护照 MRZ 姓名一致防坑",
            fr: "Carte SIM nominative alignée sur la zone MRZ",
            ja: "実名SIMとパスポートMRZ氏名の完全一致",
            ru: "SIM-карта с точным именем из MRZ паспорта",
            es: "SIM nominal idéntica a la zona MRZ del pasaporte",
            ko: "실명 유심 및 여권 MRZ 영문명 일치 확인",
            de: "SIM-Registrierung exakt nach Pass-MRZ"
        ),
        .bankAccount: LioLivingCopy(
            en: "Expat-Friendly Bank Branch Account",
            zh: "涉外友好银行网点开户清单",
            fr: "Compte bancaire en agence adaptée aux expatriés",
            ja: "外国人対応に強い銀行支店での口座開設",
            ru: "Открытие счёта в банке для иностранцев",
            es: "Cuenta bancaria en sucursal para extranjeros",
            ko: "외국인 친화 은행 지점 계좌 개설",
            de: "Bankkonto in expat-erfahrener Filiale"
        ),
        .paymentLimit: LioLivingCopy(
            en: "Alipay & WeChat High-Limit Upgrade",
            zh: "支付宝与微信大额实名认证升级",
            fr: "Plafond élevé Alipay et WeChat Pay",
            ja: "Alipay・WeChat高額決済の本人認証",
            ru: "Повышение лимитов Alipay и WeChat Pay",
            es: "Ampliar límites en Alipay y WeChat Pay",
            ko: "알리페이·위챗페이 고액 실명 인증",
            de: "Alipay- & WeChat-Limit-Erhöhung"
        ),
    ]

    private static let sharedMrzTip = LioLivingCopy(
        en: "Anti-lock tip: Ask the clerk to enter your SURNAME GIVENNAME in the exact MRZ order and spacing. One mismatched space can freeze bank transfers later.",
        zh: "防坑提醒：务必让柜员按护照底部 MRZ 机读码的英文顺序、大写与空格逐字录入；差一个空格都可能导致日后银行卡转账被风控锁死。",
        fr: "Astuce anti-blocage : demandez la saisie exacte dans l’ordre et les espaces de la zone MRZ du passeport ; un seul espace différent peut bloquer votre banque.",
        ja: "口座凍結防止：パスポートMRZの英字順・スペースを1文字違わず登録してもらってください。スペース1つ違いで銀行送金が止まることがあります。",
        ru: "Защита от блокировки: просите ввести имя строго по строке MRZ паспорта с теми же пробелами — лишний пробел позже блокирует банковские переводы.",
        es: "Evita bloqueos: pide que escriban tu nombre en el orden y espacios exactos de la zona MRZ del pasaporte; un solo espacio distinto puede bloquear tu banco.",
        ko: "잠금 방지 팁: 여권 하단 MRZ의 영문 순서와 띄어쓰기를 한 글자도 틀리지 않게 입력해 달라고 요청하세요. 공백 하나 차이로 은행 이체가 막힐 수 있습니다.",
        de: "Sperr-Schutz: Lass deinen Namen exakt in Reihenfolge und Leerzeichen der Pass-MRZ eintragen — schon ein falsches Leerzeichen kann Banküberweisungen sperren."
    )

    private static let sharedPaymentTip = LioLivingCopy(
        en: "Bind your local UnionPay debit card after opening your bank account so monthly rent, smart electricity meters, and broadband bills go through smoothly.",
        zh: "办好境内银联储蓄卡后立刻绑定支付宝与微信，即可突破外卡单笔限额，顺利支付月租、智能电表与宽带账单。",
        fr: "Liez votre carte UnionPay locale dès l’ouverture du compte pour régler loyer, électricité et fibre sans plafond de carte étrangère.",
        ja: "中国銀聯デビットカード開設後すぐに紐付けると、家賃・スマート電力計・光回線の支払いが外貨カード上限なしで通ります。",
        ru: "Привяжите местную карту UnionPay сразу после открытия счёта, чтобы свободно оплачивать аренду, электричество и интернет.",
        es: "Vincula tu tarjeta UnionPay local tras abrir la cuenta para pagar alquiler, luz y fibra sin topes de tarjeta extranjera.",
        ko: "현지 은련 체크카드를 개설 즉시 연동하면 해외 카드 한도 없이 월세·전기요금·인터넷 요금을 원활히 결제할 수 있습니다.",
        de: "Verknüpfe deine lokale UnionPay-Karte direkt nach Kontoeröffnung, damit Miete, Stromzähler und Internet ohne Auslandskarten-Limits laufen."
    )

    public static func onboardingSteps(for city: LioLivingCity) -> [LioLivingOnboardingStep] {
        let policeDetail = cityPoliceDetail(for: city)
        let simDetail = citySimDetail(for: city)
        let bankDetail = cityBankDetail(for: city)
        let payDetail = cityPaymentDetail(for: city)
        let policeTip = LioLivingCopy(
            en: "Tap the Landlord Card button below to show a polite Chinese explanation and save your stamped or PDF registration slip safely.",
            zh: "点击下方“亮给房东看”按钮展示礼貌中文说明卡，办妥后妥善保存纸质盖章表或电子 PDF 登记表。",
            fr: "Touchez le bouton Carte bailleur ci-dessous pour afficher l’explication polie en chinois et conservez le PDF ou le papier tamponné.",
            ja: "下の「大家さんに見せる」ボタンで丁寧な中国語カードを提示し、手続き後の登録票PDFまたは押印用紙を保管してください。",
            ru: "Нажмите кнопку карточки для хозяина ниже, чтобы показать вежливое пояснение на китайском, и сохраните PDF или бланк со штампом.",
            es: "Toca el botón de tarjeta para el propietario abajo para mostrar la explicación cortés en chino y guarda el formulario sellado o en PDF.",
            ko: "아래 ‘집주인에게 보여주기’ 버튼으로 정중한 중국어 설명 카드를 제시하고, 발급된 PDF 또는 도장 찍힌 등록표를 보관하세요.",
            de: "Tippe unten auf die Vermieter-Karte für eine höfliche chinesische Erklärung und bewahre das abgestempelte Formular oder PDF sicher auf."
        )
        let bankTip = LioLivingCopy(
            en: "Bring your passport, 24h police registration slip, mainland SIM card, and Z/X residence permit or employer/university letter.",
            zh: "请带齐护照、24 小时《临时住宿登记表》、本人实名手机号，以及工作/学习居留许可或单位/高校在职在读证明。",
            fr: "Apportez passeport, attestation de police 24 h, carte SIM locale nominative et permis Z/X ou lettre de l’employeur/université.",
            ja: "パスポート、24時間宿泊登録票、本人実名SIM、およびZ/X居留許可（または勤務先・大学証明書）を持参してください。",
            ru: "Возьмите паспорт, справку регистрации из полиции, местную SIM-карту и ВНЖ Z/X либо письмо работодателя или вуза.",
            es: "Lleva pasaporte, registro policial de 24 h, SIM china a tu nombre y permiso Z/X o carta de empresa/universidad.",
            ko: "여권, 24시간 임시 숙박 등록표, 본인 실명 중국 유심, Z/X 거류허가 또는 직장·대학 증명서를 모두 지참하세요.",
            de: "Bring Reisepass, 24-Std.-Polizeimeldung, lokale SIM-Karte und Z/X-Aufenthaltstitel bzw. Arbeitgeber-/Uni-Bescheinigung mit."
        )

        return [
            LioLivingOnboardingStep(
                id: "\(city.rawValue).police",
                city: city,
                category: .policeRegistration,
                order: 1,
                title: stepTitles[.policeRegistration]!,
                detail: policeDetail,
                tip: policeTip,
                showsLandlordRegistrationCard: true
            ),
            LioLivingOnboardingStep(
                id: "\(city.rawValue).sim",
                city: city,
                category: .simMrz,
                order: 2,
                title: stepTitles[.simMrz]!,
                detail: simDetail,
                tip: sharedMrzTip
            ),
            LioLivingOnboardingStep(
                id: "\(city.rawValue).bank",
                city: city,
                category: .bankAccount,
                order: 3,
                title: stepTitles[.bankAccount]!,
                detail: bankDetail,
                tip: bankTip
            ),
            LioLivingOnboardingStep(
                id: "\(city.rawValue).payment",
                city: city,
                category: .paymentLimit,
                order: 4,
                title: stepTitles[.paymentLimit]!,
                detail: payDetail,
                tip: sharedPaymentTip
            ),
        ]
    }

    private static func cityPoliceDetail(for city: LioLivingCity) -> LioLivingCopy {
        switch city {
        case .beijing:
            LioLivingCopy(
                en: "Register within 24h via Beijing Exit-Entry online portal or Chaoyang / Haidian / Dongcheng local Paichusuo counters.",
                zh: "入住 24 小时内可通过北京公安出入境线上平台，或前往朝阳、海淀、东城辖区派出所涉外窗口登记。",
                fr: "Enregistrez-vous sous 24 h sur le portail en ligne de Pékin ou au poste Paichusuo de Chaoyang, Haidian ou Dongcheng.",
                ja: "入居後24時間以内に北京出入国管理オンライン窓口、または朝陽・海淀・東城区の管轄派出所で登録してください。",
                ru: "Пройдите регистрацию за 24 ч через онлайн-портал Пекина или в отделении полиции районов Чаоян, Хайдянь или Дунчэн.",
                es: "Regístrate en 24 h mediante el portal de Pekín o en la comisaría Paichusuo de Chaoyang, Haidian o Dongcheng.",
                ko: "입주 후 24시간 이내에 베이징 출입국 온라인 포털 또는 차오양·하이뎬·둥청 관할 파출소에서 등록하세요.",
                de: "Melde dich binnen 24 Std. über das Online-Portal Peking oder beim Paichusuo in Chaoyang, Haidian oder Dongcheng an."
            )
        case .shanghai:
            LioLivingCopy(
                en: "Submit online within 24h via the official Shanghai Public Security foreign accommodation self-registration portal and save the PDF.",
                zh: "通过“上海公安出入境”官方境外人员住宿自助申报系统在 24 小时内提交，即时保存电子《临时住宿登记单》PDF。",
                fr: "Déclarez votre adresse en ligne sous 24 h sur le portail officiel de la police de Shanghai et enregistrez le PDF.",
                ja: "上海公安の公式オンライン外国人宿泊登録ポータルで24時間以内に申請し、電子PDFを保存してください。",
                ru: "Подайте заявку онлайн за 24 ч через официальный портал полиции Шанхая и сразу сохраните PDF-подтверждение.",
                es: "Completa el autorregistro en línea en 24 h en el portal oficial de la policía de Shanghái y guarda el PDF.",
                ko: "상하이 공안 공식 온라인 외국인 숙박 자진신고 포털에서 24시간 내 신청하고 전자 PDF를 저장하세요.",
                de: "Reiche die Meldung binnen 24 Std. über das offizielle Online-Portal der Polizei Shanghai ein und speichere das PDF."
            )
        case .guangzhou:
            LioLivingCopy(
                en: "Register within 24h via Guangdong Yue Ju online entry or Tianhe / Yuexiu / Haizhu local Paichusuo.",
                zh: "24 小时内可通过“粤居码”/广州涉外住宿线上入口，或前往天河、越秀、海珠辖区派出所办理。",
                fr: "Enregistrez-vous sous 24 h via le portail Yue Ju du Guangdong ou le poste Paichusuo de Tianhe, Yuexiu ou Haizhu.",
                ja: "24時間以内に広東省「粤居碼」オンラインまたは天河・越秀・海珠区の管轄派出所で登録してください。",
                ru: "Оформите регистрацию за 24 ч через сервис Yue Ju Гуандуна или в полиции Тяньхэ, Юэсю либо Хайчжу.",
                es: "Regístrate en 24 h mediante el canal Yue Ju de Cantón o en el Paichusuo de Tianhe, Yuexiu o Haizhu.",
                ko: "24시간 이내에 광둥 ‘웨쥐마’ 온라인 채널 또는 톈허·웨슈·하이주 관할 파출소에서 등록하세요.",
                de: "Melde dich binnen 24 Std. über das Guangdong-Portal Yue Ju oder beim Paichusuo in Tianhe, Yuexiu oder Haizhu an."
            )
        case .shenzhen:
            LioLivingCopy(
                en: "Submit via Shenzhen Police online registration within 24h; Shekou and Futian Paichusuo counters offer bilingual guidance.",
                zh: "通过深圳公安线上通道在 24 小时内自助申报；蛇口、福田涉外片区派出所窗口亦提供双语指引。",
                fr: "Déclarez en ligne via la police de Shenzhen sous 24 h ; les postes de Shekou et Futian offrent une aide bilingue.",
                ja: "深圳公安のオンライン窓口で24時間以内に登録。蛇口・福田の派出所では二言語案内にも対応しています。",
                ru: "Подайте регистрацию онлайн через полицию Шэньчжэня за 24 ч; в Шэкоу и Футянь есть двуязычные памятки.",
                es: "Envía el registro en línea de la policía de Shenzhen en 24 h; Shekou y Futian cuentan con guía bilingüe.",
                ko: "선전 공안 온라인 채널로 24시간 내 신고하세요. 서커우·푸톈 파출소는 이중 언어 안내를 제공합니다.",
                de: "Melde dich binnen 24 Std. online bei der Polizei Shenzhen an; Shekou und Futian bieten zweisprachige Hilfe."
            )
        case .chengdu:
            LioLivingCopy(
                en: "Complete 24h registration via Chengdu Exit-Entry online channel or Wuhou / Jinjiang / Gaoxin Paichusuo.",
                zh: "24 小时内通过成都公安出入境线上平台，或携租房合同与房东证件复印件到武侯、锦江、高新派出所登记。",
                fr: "Effectuez l’enregistrement sous 24 h sur le portail de Chengdu ou au poste de Wuhou, Jinjiang ou Gaoxin.",
                ja: "24時間以内に成都出入国オンライン窓口、または武侯・錦江・高新区の派出所で手続きしてください。",
                ru: "Оформите регистрацию за 24 ч на портале Чэнду или в полиции районов Ухоу, Цзиньцзян или Гаосинь.",
                es: "Completa el registro en 24 h en el portal de Chengdu o en la comisaría de Wuhou, Jinjiang o Gaoxin.",
                ko: "24시간 내 청두 출입국 온라인 포털 또는 우허우·진장·가오신 파출소에서 숙박 등록을 완료하세요.",
                de: "Erledige die 24-Std.-Anmeldung im Online-Portal Chengdu oder beim Paichusuo in Wuhou, Jinjiang oder Gaoxin."
            )
        case .hangzhou:
            LioLivingCopy(
                en: "Register within 24h via Zhejiang police online accommodation reporting or Xihu / Binjiang / Yuhang Paichusuo.",
                zh: "24 小时内可通过浙江公安线上住宿申报通道，或到西湖、滨江、余杭辖区派出所完成《临时住宿登记表》。",
                fr: "Déclarez votre logement sous 24 h via le portail police du Zhejiang ou au poste de Xihu, Binjiang ou Yuhang.",
                ja: "24時間以内に浙江省公安のオンライン宿泊申告、または西湖・浜江・余杭の管轄派出所で手続きしてください。",
                ru: "Зарегистрируйтесь за 24 ч через онлайн-сервис полиции Чжэцзяна или в отделениях Сиху, Биньцзян, Юйхан.",
                es: "Regístrate en 24 h mediante el portal policial de Zhejiang o en el Paichusuo de Xihu, Binjiang o Yuhang.",
                ko: "24시간 내 저장 공안 온라인 신고 채널 또는 시후·빈장·위항 관할 파출소에서 등록하세요.",
                de: "Melde dich binnen 24 Std. über das Polizei-Portal Zhejiang oder beim Paichusuo in Xihu, Binjiang oder Yuhang an."
            )
        case .dali:
            LioLivingCopy(
                en: "Private guesthouses and courtyard rentals require 24h in-person registration at Dali Ancient Town or Xiaguan Paichusuo.",
                zh: "若入住民宿或私人长租院落（非自动联网酒店），须于 24 小时内携房东材料前往大理古城或下关派出所登记。",
                fr: "Pour les maisons d’hôtes ou locations privées, enregistrez-vous sous 24 h au poste de la vieille ville de Dali ou Xiaguan.",
                ja: "民間宿や長期賃貸では、入居後24時間以内に大理古城または下関の管轄派出所での窓口登録が必要です。",
                ru: "При аренде частного жилья или гостевого дома зарегистрируйтесь за 24 ч в полиции Старого города Дали или Сягуань.",
                es: "En casas privadas o alquileres de patio, regístrate en persona en 24 h en el Paichusuo de Dali Antiguo o Xiaguan.",
                ko: "민박이나 개인 장기 임대 숙소 입주 시 24시간 내에 달리 고성 또는 샤관 관할 파출소를 방문해 등록해야 합니다.",
                de: "Bei Privatunterkünften oder Höfen musst du dich binnen 24 Std. persönlich beim Paichusuo in Dali Altstadt oder Xiaguan melden."
            )
        case .sanya:
            LioLivingCopy(
                en: "Hotels report automatically; private coastal apartments in Dadonghai / Sanya Bay / Haitang Bay require 24h Paichusuo registration.",
                zh: "酒店一般自动联网上传；若长租大东海、三亚湾或海棠湾私人公寓，须于 24 小时内携房东材料到辖区派出所登记。",
                fr: "Les hôtels déclarent automatiquement ; pour un appartement privé (Dadonghai, baie de Sanya, Haitang), inscrivez-vous sous 24 h au Paichusuo.",
                ja: "ホテルは自動連携ですが、大東海・三亜湾・海棠湾の民間マンション賃貸は24時間以内の派出所登録が必要です。",
                ru: "Отели регистрируют сами, но при аренде частных апартаментов (Дадунхай, бухта Санья, Хайтан) нужна явка в полицию за 24 ч.",
                es: "Los hoteles reportan automáticamente; en apartamentos privados (Dadonghai, bahía de Sanya, Haitang) regístrate en 24 h en el Paichusuo.",
                ko: "호텔은 자동 신고되지만 다둥하이·싼야만·하이탕만 개인 아파트 임대 시 24시간 내 파출소 방문 등록이 필요합니다.",
                de: "Hotels melden automatisch; bei Privatapartments (Dadonghai, Sanya Bay, Haitang Bay) ist binnen 24 Std. die Anmeldung beim Paichusuo nötig."
            )
        }
    }

    private static func citySimDetail(for city: LioLivingCity) -> LioLivingCopy {
        switch city {
        case .beijing:
            LioLivingCopy(
                en: "Visit China Mobile / China Unicom flagship halls in Sanlitun or Wudaokou and verify passport MRZ exact spelling.",
                zh: "前往三里屯或五道口三大运营商直营旗舰厅办理实名手机卡，离柜前逐字核对护照 MRZ 英文姓名。",
                fr: "Rendez-vous en boutique officielle China Mobile / Unicom à Sanlitun ou Wudaokou et vérifiez l’orthographe exacte MRZ.",
                ja: "三里屯または五道口の中国移動・聯通直営店で実名契約し、パスポートMRZ表記と完全一致するか確認してください。",
                ru: "Оформите SIM в флагманских салонах China Mobile / Unicom в Саньлитунь или Удаокоу, сверив имя с MRZ паспорта.",
                es: "Acude a las tiendas principales de China Mobile / Unicom en Sanlitun o Wudaokou y comprueba el nombre exacto MRZ.",
                ko: "싼리툰 또는 우다오커우 차이나모바일·유니콤 직영점에서 개통하고 여권 MRZ 영문명 일치를 확인하세요.",
                de: "Besuche Flagship-Filialen von China Mobile / Unicom in Sanlitun oder Wudaokou und prüfe die exakte MRZ-Schreibweise."
            )
        case .shanghai:
            LioLivingCopy(
                en: "Register at Jing'an, Xuhui, or Lujiazui main carrier halls and check MRZ surname/given-name spacing on the paper form.",
                zh: "在静安、徐汇或陆家嘴运营商直营主厅开卡，签字前核对受理单上的英文姓氏、名字与空格同 MRZ 一致。",
                fr: "Souscrivez en agence principale à Jing'an, Xuhui ou Lujiazui en vérifiant l’ordre nom/prénom de la zone MRZ.",
                ja: "静安・徐匯・陸家嘴のキャリア直営店で契約し、申込書のMRZ表記の順とスペースを確認してください。",
                ru: "Оформите карту в главных офисах операторов в Цзинъань, Сюйхуэй или Луцзяцзуй со строгой сверкой MRZ.",
                es: "Activa tu SIM en tiendas centrales de Jing'an, Xuhui o Lujiazui verificando el espaciado exacto MRZ.",
                ko: "징안·쉬후이·루자쭈이 통신사 직영점에서 개통하며 신청서의 MRZ 성·이름 순서와 공백을 확인하세요.",
                de: "Registriere die SIM in Hauptfilialen in Jing'an, Xuhui oder Lujiazui und prüfe die MRZ-Leerzeichen auf dem Formular."
            )
        case .guangzhou:
            LioLivingCopy(
                en: "Use Zhujiang New Town or Yuexiu flagship carrier stores to ensure full MRZ English name entry without truncation.",
                zh: "前往珠江新城或越秀运营商主营业厅实名开卡，避免英文中间名被截断而影响后续银行验证。",
                fr: "Passez par les agences phares de Zhujiang New Town ou Yuexiu pour éviter toute troncature du nom MRZ.",
                ja: "珠江新城または越秀のキャリア旗艦店で契約し、MRZのミドルネーム省略が起きないよう確認してください。",
                ru: "Откройте SIM в центральных салонах Чжуцзян или Юэсю, чтобы имя из MRZ не сократили.",
                es: "Usa tiendas centrales en Zhujiang New Town o Yuexiu para evitar recortes en el nombre MRZ.",
                ko: "주장신성 또는 웨슈 통신사 직영점에서 개통해 MRZ 영문 중간 이름이 잘리지 않도록 확인하세요.",
                de: "Nutze Hauptfilialen in Zhujiang New Town oder Yuexiu, damit dein MRZ-Name nicht abgeschnitten wird."
            )
        case .shenzhen:
            LioLivingCopy(
                en: "Register at Futian CBD, Shekou, or Nanshan High-Tech Park main carrier stores with exact MRZ uppercase matching.",
                zh: "在福田中心区、蛇口或南山科技园直营厅开卡，确认英文全名大写与空格同护照 MRZ 零偏差。",
                fr: "Enregistrez votre SIM à Futian CBD, Shekou ou Nanshan High-Tech Park avec correspondance exacte MRZ.",
                ja: "福田CBD・蛇口・南山ハイテク園区の直営店で契約し、MRZ大文字表記と完全一致させてください。",
                ru: "Оформите SIM в главных салонах Футянь, Шэкоу или Наньшань с точным совпадением букв и пробелов MRZ.",
                es: "Activa tu SIM en Futian CBD, Shekou o Nanshan comprobando coincidencia exacta con el MRZ.",
                ko: "푸톈 CBD·서커우·난산 하이테크파크 직영점에서 여권 MRZ 대문자·공백을 정확히 맞춰 개통하세요.",
                de: "Registriere die SIM in Futian CBD, Shekou oder Nanshan mit exakter MRZ-Großschreibung und Leerzeichen."
            )
        case .chengdu:
            LioLivingCopy(
                en: "Visit Chunxi Road or Gaoxin Tianfu carrier flagship stores and double-check middle-name spacing against passport MRZ.",
                zh: "前往春熙路或高新天府运营商直营厅实名开卡，重点确认中间名与空格与护照 MRZ 保持一致。",
                fr: "Allez dans les boutiques principales de Chunxi Road ou Gaoxin Tianfu et contrôlez les espaces MRZ.",
                ja: "春熙路または高新天府の旗艦店で実名契約し、ミドルネームのスペースがMRZ通りか確認してください。",
                ru: "Посетите флагманские офисы на Чуньси-роуд или в Гаосинь и проверьте пробелы MRZ в анкете.",
                es: "Acude a Chunxi Road o Gaoxin Tianfu y verifica los espacios del segundo nombre según el MRZ.",
                ko: "춘시루 또는 가오신 톈푸 직영점에서 개통하며 중간 이름과 공백이 MRZ와 일치하는지 확인하세요.",
                de: "Gehe zu den Flagship-Stores an der Chunxi Road oder in Gaoxin Tianfu und prüfe die MRZ-Leerzeichen."
            )
        case .hangzhou:
            LioLivingCopy(
                en: "Use West Lake, Binjiang, or Future Sci-Tech City flagship halls and verify full MRZ passport name matching.",
                zh: "前往西湖、滨江或未来科技城运营商主营业厅开卡，确保姓名录入与护照 MRZ 字符 100% 一致。",
                fr: "Utilisez les boutiques officielles de Xihu, Binjiang ou Future Sci-Tech City en vérifiant l’exactitude MRZ.",
                ja: "西湖・浜江・未来科技城の直営店で契約し、パスポートMRZ氏名との完全一致を確認してください。",
                ru: "Оформите SIM в центральных салонах у Западного озера, в Биньцзяне или Future Sci-Tech City со сверкой MRZ.",
                es: "Usa tiendas centrales de Xihu, Binjiang o Future Sci-Tech City verificando el nombre exacto MRZ.",
                ko: "시후·빈장·미래과학기술성 통신사 직영점에서 여권 MRZ 영문명이 100% 일치하게 등록하세요.",
                de: "Nutze Hauptfilialen am Westsee, in Binjiang oder der Future Sci-Tech City mit exaktem MRZ-Abgleich."
            )
        case .dali:
            LioLivingCopy(
                en: "Visit Xiaguan or Dali Ancient Town official China Mobile / Unicom halls (avoid small kiosks that mishandle foreign passports).",
                zh: "请直接前往下关或大理古城运营商直营主营业厅（避开无法规范录入外籍护照的小代理点），核对 MRZ 姓名一致。",
                fr: "Rendez-vous dans les agences officielles de Xiaguan ou de la vieille ville de Dali (évitez les petits revendeurs).",
                ja: "下関または大理古城のキャリア直営店を利用し（小規模代理店は避ける）、MRZ表記を厳密に確認してください。",
                ru: "Обратитесь в официальные салоны в Сягуань или Старом городе Дали (избегайте мелких ларьков) и сверьте MRZ.",
                es: "Acude a las tiendas oficiales de Xiaguan o Dali Antiguo (evita kioscos pequeños) y verifica tu nombre MRZ.",
                ko: "샤관 또는 달리 고성의 통신사 공식 직영점을 이용하고(소규모 대리점 주의) 여권 MRZ 일치를 확인하세요.",
                de: "Nutze offizielle Filialen in Xiaguan oder Dali Altstadt (meide kleine Kioske) und prüfe die MRZ-Schreibweise."
            )
        case .sanya:
            LioLivingCopy(
                en: "Visit Jiyang or Tianya downtown main carrier business halls in Sanya and confirm exact passport MRZ spelling.",
                zh: "前往三亚市区吉阳或天涯主营业厅办实名卡，现场核对英文姓名顺序与空格同护照 MRZ 完全一致。",
                fr: "Rendez-vous dans les agences principales de Jiyang ou Tianya au centre de Sanya en vérifiant la ligne MRZ.",
                ja: "三亜市中心部の吉陽・天涯にある直営店で契約し、パスポートMRZ表記の完全一致を確認してください。",
                ru: "Откройте SIM в центральных офисах Цзиян или Тянья в Санье, точно сверив имя с MRZ паспорта.",
                es: "Acude a las tiendas principales de Jiyang o Tianya en el centro de Sanya y comprueba el nombre MRZ.",
                ko: "싼야 시내 지양·톈야 통신사 직영점에서 개통하고 여권 MRZ 영문명이 일치하는지 확인하세요.",
                de: "Besuche die Hauptfilialen in Jiyang oder Tianya im Zentrum von Sanya und prüfe die exakte MRZ-Schreibweise."
            )
        }
    }

    private static func cityBankDetail(for city: LioLivingCity) -> LioLivingCopy {
        switch city {
        case .beijing:
            LioLivingCopy(
                en: "Expat-ready branches: Bank of China Chaoyang / Sanlitun, ICBC Haidian Wudaokou, and CMB Liangmaqiao.",
                zh: "涉外友好网点：中国银行朝阳/三里屯支行、工商银行海淀五道口支行、招商银行亮马桥支行。",
                fr: "Agences recommandées : Bank of China Chaoyang / Sanlitun, ICBC Haidian Wudaokou et CMB Liangmaqiao.",
                ja: "おすすめ支店：中国銀行 朝陽／三里屯支店、中国工商銀行 海淀五道口支店、招商銀行 亮馬橋支店。",
                ru: "Рекомендуемые отделения: Bank of China Чаоян / Саньлитунь, ICBC Удаокоу и CMB Лянмацяо.",
                es: "Sucursales habituales: Bank of China Chaoyang / Sanlitun, ICBC Haidian Wudaokou y CMB Liangmaqiao.",
                ko: "추천 지점: 중국은행 차오양/싼리툰 지점, 공상은행 하이뎬 우다오커우 지점, 초상은행 량마차오 지점.",
                de: "Bewährte Filialen: Bank of China Chaoyang / Sanlitun, ICBC Haidian Wudaokou und CMB Liangmaqiao."
            )
        case .shanghai:
            LioLivingCopy(
                en: "Expat-ready branches: Bank of China Jing'an / Huaihai Rd, ICBC Lujiazui, HSBC IFC, and CMB Xuhui.",
                zh: "涉外友好网点：中国银行静安/淮海中路支行、工商银行陆家嘴支行、汇丰上海国金中心网点、招商银行徐汇支行。",
                fr: "Agences recommandées : Bank of China Jing'an / Huaihai, ICBC Lujiazui, HSBC IFC et CMB Xuhui.",
                ja: "おすすめ支店：中国銀行 静安／淮海中路支店、工商銀行 陸家嘴支店、HSBC IFC、招商銀行 徐匯支店。",
                ru: "Рекомендуемые отделения: Bank of China Цзинъань / Хуайхай, ICBC Луцзяцзуй, HSBC IFC и CMB Сюйхуэй.",
                es: "Sucursales habituales: Bank of China Jing'an / Huaihai, ICBC Lujiazui, HSBC IFC y CMB Xuhui.",
                ko: "추천 지점: 중국은행 징안/화이하이루 지점, 공상은행 루자쭈이 지점, HSBC IFC, 초상은행 쉬후이 지점.",
                de: "Bewährte Filialen: Bank of China Jing'an / Huaihai Rd, ICBC Lujiazui, HSBC IFC und CMB Xuhui."
            )
        case .guangzhou:
            LioLivingCopy(
                en: "Expat-ready branches: Bank of China Zhujiang New Town, ICBC Tianhe Sport Center, and CMB Pazhou / Tianhe.",
                zh: "涉外友好网点：中国银行珠江新城支行、工商银行天河体育中心支行、招商银行天河/琶洲支行。",
                fr: "Agences recommandées : Bank of China Zhujiang New Town, ICBC Tianhe Sport Center et CMB Pazhou / Tianhe.",
                ja: "おすすめ支店：中国銀行 珠江新城支店、工商銀行 天河体育中心支店、招商銀行 天河／琶洲支店。",
                ru: "Рекомендуемые отделения: Bank of China Чжуцзян, ICBC Тяньхэ Спорт-центр и CMB Пачжоу / Тяньхэ.",
                es: "Sucursales habituales: Bank of China Zhujiang New Town, ICBC Tianhe Sport Center y CMB Pazhou / Tianhe.",
                ko: "추천 지점: 중국은행 주장신성 지점, 공상은행 톈허 스포츠센터 지점, 초상은행 톈허/파저우 지점.",
                de: "Bewährte Filialen: Bank of China Zhujiang New Town, ICBC Tianhe Sport Center und CMB Pazhou / Tianhe."
            )
        case .shenzhen:
            LioLivingCopy(
                en: "Expat-ready branches: Bank of China Shekou / Sea World, CMB HQ Futian, and ICBC Nanshan High-Tech Park.",
                zh: "涉外友好网点：中国银行蛇口/海上世界支行、招商银行福田总行营业部、工商银行南山科技园支行。",
                fr: "Agences recommandées : Bank of China Shekou / Sea World, CMB siège Futian et ICBC Nanshan High-Tech Park.",
                ja: "おすすめ支店：中国銀行 蛇口／海上世界支店、招商銀行 福田本店営業部、工商銀行 南山ハイテク園区支店。",
                ru: "Рекомендуемые отделения: Bank of China Шэкоу / Sea World, головной офис CMB Футянь и ICBC Наньшань.",
                es: "Sucursales habituales: Bank of China Shekou / Sea World, sede CMB Futian e ICBC Nanshan High-Tech Park.",
                ko: "추천 지점: 중국은행 서커우/해상세계 지점, 초상은행 푸톈 본점 영업부, 공상은행 난산 하이테크파크 지점.",
                de: "Bewährte Filialen: Bank of China Shekou / Sea World, CMB Zentrale Futian und ICBC Nanshan High-Tech Park."
            )
        case .chengdu:
            LioLivingCopy(
                en: "Expat-ready branches: Bank of China Wuhou / Tongzilin, ICBC Chunxi Road, and CMB Gaoxin Financial City.",
                zh: "涉外友好网点：中国银行武侯/桐梓林支行、工商银行春熙路支行、招商银行高新金融城支行。",
                fr: "Agences recommandées : Bank of China Wuhou / Tongzilin, ICBC Chunxi Road et CMB Gaoxin Financial City.",
                ja: "おすすめ支店：中国銀行 武侯／桐梓林支店、工商銀行 春熙路支店、招商銀行 高新金融城支店。",
                ru: "Рекомендуемые отделения: Bank of China Ухоу / Тунцзылинь, ICBC Чуньси-роуд и CMB Гаосинь.",
                es: "Sucursales habituales: Bank of China Wuhou / Tongzilin, ICBC Chunxi Road y CMB Gaoxin Financial City.",
                ko: "추천 지점: 중국은행 우허우/퉁쯔린 지점, 공상은행 춘시루 지점, 초상은행 가오신 금융성 지점.",
                de: "Bewährte Filialen: Bank of China Wuhou / Tongzilin, ICBC Chunxi Road und CMB Gaoxin Financial City."
            )
        case .hangzhou:
            LioLivingCopy(
                en: "Expat-ready branches: Bank of China West Lake (Xihu), ICBC Binjiang, and CMB Qianjiang New City.",
                zh: "涉外友好网点：中国银行西湖支行、工商银行滨江支行、招商银行钱江新城支行。",
                fr: "Agences recommandées : Bank of China Xihu (Lac de l'Ouest), ICBC Binjiang et CMB Qianjiang New City.",
                ja: "おすすめ支店：中国銀行 西湖支店、工商銀行 浜江支店、招商銀行 銭江新城支店。",
                ru: "Рекомендуемые отделения: Bank of China Сиху, ICBC Биньцзян и CMB Цяньцзян.",
                es: "Sucursales habituales: Bank of China Xihu, ICBC Binjiang y CMB Qianjiang New City.",
                ko: "추천 지점: 중국은행 시후 지점, 공상은행 빈장 지점, 초상은행 첸장신성 지점.",
                de: "Bewährte Filialen: Bank of China Westsee (Xihu), ICBC Binjiang und CMB Qianjiang New City."
            )
        case .dali:
            LioLivingCopy(
                en: "Main expat counters: Bank of China Dali Prefecture Main Branch (Xiaguan) & ICBC Xiaguan. Short-stay visa-free visitors usually cannot open payroll accounts.",
                zh: "涉外主网点：中国银行大理州分行（下关）、工商银行下关主营业部；提示：30 天免签短期旅居者一般无法开立工资结算账户。",
                fr: "Guichets principaux : Bank of China Dali (Xiaguan) et ICBC Xiaguan. Les séjours sans visa de 30 j ne permettent généralement pas d’ouvrir un compte salaire.",
                ja: "主要窓口：中国銀行 大理州支店（下関）・工商銀行 下関本店。30日ビザ免除の短期滞在では給与口座開設は通常不可です。",
                ru: "Основные филиалы: Bank of China Дали (Сягуань) и ICBC Сягуань. По 30-дневному безвизу зарплатный счёт обычно не открывают.",
                es: "Oficinas principales: Bank of China Dali (Xiaguan) e ICBC Xiaguan. Estancias sin visado de 30 d normalmente no abren cuenta nómina.",
                ko: "주요 지점: 중국은행 달리주 지점(샤관), 공상은행 샤관 본점. 30일 무비자 단기 체류자는 보통 급여 계좌 개설이 어렵습니다.",
                de: "Hauptfilialen: Bank of China Dali (Xiaguan) & ICBC Xiaguan. Mit 30-Tage-Visumfrei-Aufenthalt sind Gehaltskonten meist nicht möglich."
            )
        case .sanya:
            LioLivingCopy(
                en: "Main expat counters: Bank of China Sanya Main Branch (Jiefang Rd) & ICBC Sanya Main Branch; bring full Hainan FTP work/residence permits if applicable.",
                zh: "涉外主网点：中国银行三亚分行（解放路）、工商银行三亚主营业部；海南自贸港工作/居留许可持有人请携带全套证明。",
                fr: "Guichets principaux : Bank of China Sanya (Jiefang Rd) et ICBC Sanya ; apportez vos permis Hainan FTP complets le cas échéant.",
                ja: "主要窓口：中国銀行 三亜支店（解放路）・工商銀行 三亜本店。海南自由貿易港の就労・居留許可書類を一式ご持参ください。",
                ru: "Основные филиалы: Bank of China Санья (Цзефан-роуд) и ICBC Санья; при наличии возьмите полный пакет ВНЖ Хайнань.",
                es: "Oficinas principales: Bank of China Sanya (Jiefang Rd) e ICBC Sanya; lleva tus permisos completos de Hainan FTP si aplica.",
                ko: "주요 지점: 중국은행 싼야 지점(제팡루), 공상은행 싼야 본점. 하이난 자유무역항 취업·거류 허가 서류 일체를 지참하세요.",
                de: "Hauptfilialen: Bank of China Sanya (Jiefang Rd) & ICBC Sanya; bring vollständige Hainan-FTP-Aufenthaltsunterlagen mit."
            )
        }
    }

    private static func cityPaymentDetail(for city: LioLivingCity) -> LioLivingCopy {
        switch city {
        case .dali, .sanya:
            LioLivingCopy(
                en: "Complete passport identity upgrade in Alipay & WeChat Pay early for monthly stays and utilities; remember 30-day visa-free stays prohibit local Mainland employment.",
                zh: "尽早在支付宝与微信完成护照实名升级，便于支付月租与水电费；切记 30 天免签不可从事中国境内受雇工作。",
                fr: "Finalisez la vérification passeport sur Alipay/WeChat Pay pour vos factures ; rappel : le séjour sans visa de 30 j interdit l’emploi local en Chine.",
                ja: "滞在費や光熱費のため早めにAlipay・WeChatのパスポート本人認証を完了してください（30日ビザ免除での現地就労は不可）。",
                ru: "Заранее пройдите верификацию паспорта в Alipay и WeChat Pay для оплаты жилья и ЖКХ; помните, что безвиз 30 дн. запрещает найм в Китае.",
                es: "Completa la verificación de pasaporte en Alipay y WeChat Pay para facturas y alquiler; recuerda que la estancia sin visado de 30 d prohíbe empleo local.",
                ko: "월세와 공과금 결제를 위해 알리페이·위챗페이 여권 실명 인증을 미리 완료하세요(30일 무비자 현지 취업 금지 유의).",
                de: "Schließe die Pass-Verifizierung in Alipay & WeChat Pay frühzeitig für Miete und Nebenkosten ab; 30 Tage visumfrei erlauben keine lokale Arbeit."
            )
        default:
            LioLivingCopy(
                en: "Verify passport identity and link your local UnionPay card in Alipay & WeChat Pay to unlock rent transfers, utilities, and monthly transit passes.",
                zh: "在支付宝与微信完成护照大额认证并绑定境内银联储蓄卡，解锁房租转账、水电燃气缴费与本地交通月卡。",
                fr: "Validez votre passeport et liez votre carte UnionPay sur Alipay et WeChat Pay pour loyer, factures et transports.",
                ja: "Alipay・WeChatでパスポート本人認証と銀聯カード紐付けを完了し、家賃送金・光熱費・交通パスを利用可能にします。",
                ru: "Подтвердите паспорт и привяжите местную карту UnionPay в Alipay и WeChat Pay для аренды, ЖКХ и проездных.",
                es: "Verifica tu pasaporte y vincula tu tarjeta UnionPay en Alipay y WeChat Pay para pagar alquiler, suministros y transporte.",
                ko: "알리페이·위챗페이에서 여권 인증 및 현지 은련 카드를 연동해 월세 이체, 공과금, 교통카드 충전을 활성화하세요.",
                de: "Verifiziere deinen Pass und verknüpfe deine UnionPay-Karte in Alipay & WeChat Pay für Miete, Nebenkosten und Nahverkehr."
            )
        }
    }

    // MARK: - 2. 12-Item Chinese Lease Contract Red-Flag Checklist (1:1 with backend living_os.py)

    public static let leaseClauses: [LioLivingLeaseClause] = [
        LioLivingLeaseClause(
            id: "monthly_rent_and_currency",
            number: 1,
            title: LioLivingCopy(
                en: "1. Fixed monthly rent & currency (RMB)",
                zh: "1. 固定月租金与人民币币种",
                fr: "1. Loyer mensuel fixe en RMB",
                ja: "1. 月額家賃の固定と通貨（人民元）",
                ru: "1. Фиксированная аренда в юанях (RMB)",
                es: "1. Renta mensual fija en RMB",
                ko: "1. 고정 월세 및 위안화(RMB) 표기",
                de: "1. Feste Monatsmiete in RMB"
            ),
            redFlag: LioLivingCopy(
                en: "Red flag: Verbal rent promises or wording allowing unilateral mid-lease rent hikes.",
                zh: "红旗警示：仅口头约定租金，或允许房东在租期内单方随时涨租。",
                fr: "Alerte : loyer promis oralement ou clause autorisant une hausse unilatérale en cours de bail.",
                ja: "要注意：口約束の家賃や、契約期間中に大家が一方的に値上げできる条項。",
                ru: "Риск: устные обещания цены или право хозяина повышать аренду в одностороннем порядке.",
                es: "Alerta: renta acordada solo de palabra o cláusula de subida unilateral a mitad de contrato.",
                ko: "주의: 구두 월세 약속 또는 계약 기간 중 임대인의 일방적 인상 조항.",
                de: "Warnsignal: Mündliche Mietabsprachen oder einseitige Mieterhöhung während der Laufzeit."
            ),
            checkAction: LioLivingCopy(
                en: "Confirm exact RMB amount in both digits and Chinese characters for the entire lease term.",
                zh: "确认合同同时以数字和大写中文写明租期内固定人民币月租金。",
                fr: "Vérifiez le montant exact en RMB en chiffres et en caractères chinois pour toute la durée.",
                ja: "契約全期間の正確な人民元金額が数字と漢字で明記されているか確認してください。",
                ru: "Проверьте точную сумму в RMB цифрами и прописью на весь срок договора.",
                es: "Comprueba el importe exacto en RMB en cifras y caracteres chinos para todo el plazo.",
                ko: "전체 계약 기간의 정확한 위안화 월세가 숫자와 한자로 함께 기재되어 있는지 확인하세요.",
                de: "Prüfe den exakten RMB-Betrag in Ziffern und chinesischen Zeichen für die gesamte Laufzeit."
            ),
            politeMainZH: "请问租期内月租金（人民币）是否固定不变？",
            politeDetailsZH: ["方便在合同里写清楚准确数字和大写金额吗？"],
            politeNoteZH: "金额写清楚，双方都更安心。",
            politeGloss: LioLivingCopy(
                en: "Is the monthly RMB rent fixed for the full lease term? Could we write the exact amount clearly in the contract?",
                zh: "请问合同里的月租金（人民币）在租期内是否固定不变？方便把准确金额写清楚吗？",
                fr: "Le loyer mensuel en RMB est-il fixe pendant tout le bail ? Pouvons-nous inscrire le montant exact ?",
                ja: "契約期間中の人民元家賃は固定でしょうか？正確な金額を契約書に明記していただけますか？",
                ru: "Фиксирована ли месячная аренда в RMB на весь срок? Можно точно указать сумму в договоре?",
                es: "¿La renta mensual en RMB es fija durante todo el contrato? ¿Podemos escribir la cifra exacta?",
                ko: "계약 기간 동안 월세(위안화)는 고정인가요? 정확한 금액을 계약서에 명시해 주실 수 있나요?",
                de: "Bleibt die Monatsmiete in RMB über die gesamte Laufzeit fest? Können wir den genauen Betrag festhalten?"
            )
        ),
        LioLivingLeaseClause(
            id: "deposit_ratio_and_refund",
            number: 2,
            title: LioLivingCopy(
                en: "2. Deposit ratio & refund deadline",
                zh: "2. 押金比例与退租退还时限",
                fr: "2. Montant du dépôt et délai de restitution",
                ja: "2. 敷金（押金）割合と返還期限",
                ru: "2. Размер залога и срок возврата",
                es: "2. Proporción de fianza y plazo de devolución",
                ko: "2. 보증금 비율 및 퇴실 환급 기한",
                de: "2. Kautionshöhe & Rückzahlungsfrist"
            ),
            redFlag: LioLivingCopy(
                en: "Red flag: 3+ months deposit, blanket 'non-refundable deposit', or no clear return timeline.",
                zh: "红旗警示：要求押三以上、写明“押金概不退还”，或未写明退房后几天内退还。",
                fr: "Alerte : dépôt de 3 mois ou plus, mention « non remboursable » ou aucun délai précis.",
                ja: "要注意：敷金3か月分以上、「理由問わず返金不可」、または返還期限の記載漏れ。",
                ru: "Риск: залог от 3 месяцев, пункт «залог не возвращается» или отсутствие срока возврата.",
                es: "Alerta: fianza de 3 meses o más, «no reembolsable» o sin plazo concreto de devolución.",
                ko: "주의: 3개월 이상 보증금, ‘무조건 환불 불가’ 문구 또는 환급 기한 미기재.",
                de: "Warnsignal: 3+ Monatsmieten Kaution, pauschaler Verfall oder fehlende Rückzahlungsfrist."
            ),
            checkAction: LioLivingCopy(
                en: "Standard is 1 month (occasionally 2). Specify refund within 3–7 business days after move-out inspection.",
                zh: "常见为押一（少数押二），建议写明退租验收无损后 3–7 个工作日内退回押金。",
                fr: "Standard : 1 mois (parfois 2). Précisez la restitution sous 3 à 7 jours ouvrés après l’état des lieux.",
                ja: "通常は1か月分（稀に2か月分）。退去点検後3〜7営業日以内の返還を明記しましょう。",
                ru: "Обычно 1 месяц (реже 2). Зафиксируйте возврат в течение 3–7 рабочих дней после приёмки.",
                es: "Lo habitual es 1 mes (a veces 2). Especifica devolución en 3–7 días hábiles tras la inspección.",
                ko: "통상 1개월치(드물게 2개월)이며, 퇴실 점검 후 3~7영업일 이내 환급을 명시하세요.",
                de: "Üblich ist 1 Monat (selten 2). Halte eine Rückzahlung binnen 3–7 Werktagen nach Übergabe fest."
            ),
            politeMainZH: "退租验收无损坏后，押金能否在 7 个工作日内退回？",
            politeDetailsZH: ["麻烦把押金金额和退还期限写进合同条款里。"],
            politeNoteZH: "结清水电账单后即可按约定结算。",
            politeGloss: LioLivingCopy(
                en: "After move-out inspection with no damage, can the contract specify refunding the deposit within 7 business days?",
                zh: "退租验收无损坏后，押金能否写明在 7 个工作日内退回给我？",
                fr: "Après l’état des lieux sans dégât, le bail peut-il prévoir la restitution du dépôt sous 7 jours ouvrés ?",
                ja: "退去点検で破損がない場合、7営業日以内の敷金返還を契約書に明記していただけますか？",
                ru: "Можно указать в договоре возврат залога в течение 7 рабочих дней после сдачи квартиры без повреждений?",
                es: "Tras la inspección sin daños, ¿puede figurar la devolución de la fianza en 7 días hábiles?",
                ko: "퇴실 점검 시 파손이 없으면 7영업일 이내 보증금 환급을 계약서에 명시할 수 있을까요?",
                de: "Kann der Vertrag bei schadensfreier Übergabe eine Kautionsrückzahlung binnen 7 Werktagen festlegen?"
            )
        ),
        LioLivingLeaseClause(
            id: "payment_cycle",
            number: 3,
            title: LioLivingCopy(
                en: "3. Payment cycle (Pay-3 / Pay-1) & late fee cap",
                zh: "3. 付款周期（押一付三/付一）与逾期上限",
                fr: "3. Rythme de paiement et plafond de pénalité",
                ja: "3. 支払サイクル（3か月払い等）と遅延金上限",
                ru: "3. График оплаты и предел пени за просрочку",
                es: "3. Ciclo de pago y límite de recargo",
                ko: "3. 납부 주기(분기·월납) 및 연체료 상한",
                de: "3. Zahlungsrhythmus & Verzugsgebühren-Cap"
            ),
            redFlag: LioLivingCopy(
                en: "Red flag: Demanding full-year upfront rent or harsh daily late fines (e.g. >1% per day).",
                zh: "红旗警示：强制年付全款，或设定每天超过 1% 的高额逾期违约金及逾期一天即解约。",
                fr: "Alerte : paiement annuel intégral exigé ou pénalités de retard excessives (>1 %/jour).",
                ja: "要注意：1年分一括前払いの強制や、日歩1%超の高額な遅延損害金。",
                ru: "Риск: требование оплаты сразу за год или чрезмерная пеня (>1% в день).",
                es: "Alerta: exigir pago anual por adelantado o recargos diarios abusivos (>1 %/día).",
                ko: "주의: 1년치 일시불 요구 또는 하루 1% 초과 등 과도한 연체 위약금.",
                de: "Warnsignal: Vollständige Jahresvorauszahlung oder extreme tägliche Verzugsstrafen (>1 %/Tag)."
            ),
            checkAction: LioLivingCopy(
                en: "Negotiate Pay-3 (quarterly) or Pay-1 (monthly) with a 3–5 day grace period for bank transfer delays.",
                zh: "常见为押一付三或月付，建议争取写明 3–5 天跨行转账宽限期。",
                fr: "Privilégiez un paiement trimestriel ou mensuel avec 3 à 5 jours de délai de grâce bancaire.",
                ja: "3か月払いまたは月払いを基本とし、送金遅延に備え3〜5日の猶予期間を入れましょう。",
                ru: "Согласуйте оплату поквартально или помесячно и льготный период 3–5 дней на банковский перевод.",
                es: "Negocia pago trimestral o mensual con 3–5 días de margen por transferencias bancarias.",
                ko: "분기납(付三) 또는 월납으로 협의하고 은행 이체 지연 대비 3~5일 유예 기간을 넣으세요.",
                de: "Vereinbare Quartals- oder Monatszahlung sowie 3–5 Tage Kulanz für Banküberweisungen."
            ),
            politeMainZH: "请问租金能否按押一付三或月付，并留 3 至 5 天转账宽限期？",
            politeDetailsZH: ["外籍银行卡偶有到账延迟，留几天宽限期更稳妥。"],
            politeNoteZH: "我会按期提前安排转账。",
            politeGloss: LioLivingCopy(
                en: "Could we use quarterly (Pay-3) or monthly payments with a 3–5 day grace period for bank transfers?",
                zh: "请问租金能否改为押一付三或按月支付，并写明 3 至 5 天付款宽限期？",
                fr: "Pouvons-nous convenir d’un paiement trimestriel ou mensuel avec 3 à 5 jours de grâce bancaire ?",
                ja: "家賃は3か月払いまたは月払いとし、銀行送金のため3〜5日の猶予期間を設けていただけますか？",
                ru: "Можно оплачивать раз в квартал или месяц и указать 3–5 дней запаса на банковский перевод?",
                es: "¿Podemos pactar pago trimestral o mensual con 3–5 días de margen por transferencia?",
                ko: "월세는 분기납 또는 월납으로 하고 은행 이체 지연 대비 3~5일 유예 기간을 둘 수 있을까요?",
                de: "Können wir quartalsweise oder monatlich zahlen und 3–5 Tage Überweisungskulanz vereinbaren?"
            )
        ),
        LioLivingLeaseClause(
            id: "property_management_and_utilities",
            number: 4,
            title: LioLivingCopy(
                en: "4. Management fee, heating & residential utility rates",
                zh: "4. 物业费、取暖费与民水民电标准",
                fr: "4. Charges de copropriété, chauffage et tarifs eau/élec",
                ja: "4. 管理費・暖房費・民用水道光熱費の確認",
                ru: "4. Коммунальные тарифы, отопление и взносы УК",
                es: "4. Gastos de comunidad, calefacción y tarifas residenciales",
                ko: "4. 관리비·난방비 및 주거용 수도·전기 요금",
                de: "4. Hausgeld, Heizkosten & Wohntarif für Strom/Wasser"
            ),
            redFlag: LioLivingCopy(
                en: "Red flag: Expensive commercial utility rates (商水商电) or vague responsibility for management/heating fees.",
                zh: "红旗警示：商水商电（电价可达民用两倍），或未明确物业费、北方集中供暖费由谁支付。",
                fr: "Alerte : tarifs commerciaux d’eau/électricité (très élevés) ou flou sur le paiement du chauffage/syndic.",
                ja: "要注意：割高な商業用水道・電気料金（商水商電）、または管理費・暖房費負担者の未記載。",
                ru: "Риск: коммерческие тарифы на воду и свет или неясность, кто платит за УК и отопление.",
                es: "Alerta: tarifas comerciales caras de agua/luz o ambigüedad sobre comunidad y calefacción.",
                ko: "주의: 요금이 비싼 상업용 수도·전기(商水商电) 또는 관리비·난방비 부담 주체 불명확.",
                de: "Warnsignal: Teure Gewerbetarife für Strom/Wasser oder unklare Zuständigkeit für Hausgeld/Heizung."
            ),
            checkAction: LioLivingCopy(
                en: "Check utility bills directly and record meter readings on move-in day.",
                zh: "查看官方水电缴费账单确认民用标准，并在入住当天拍照记录水电燃气表底数。",
                fr: "Consultez une facture officielle pour confirmer le tarif résidentiel et photographiez les compteurs.",
                ja: "公式請求書で民用料金か確認し、入居日に水道・電気・ガスメーターを撮影記録しましょう。",
                ru: "Посмотрите официальные счета на предмет жилого тарифа и сфотографируйте счётчики при въезде.",
                es: "Comprueba facturas oficiales para confirmar tarifa residencial y fotografía los contadores al entrar.",
                ko: "공식 고지서로 주거용 요금인지 확인하고 입주 당일 수도·전기·가스 계량기 수치를 촬영하세요.",
                de: "Prüfe offizielle Abrechnungen auf Wohntarif und fotografiere am Einzugstag alle Zählerstände."
            ),
            politeMainZH: "请问这套房是民水民电吗？物业费和取暖费由谁承担？",
            politeDetailsZH: ["入住当天我们一起拍照记录水电燃气表底数，避免后续误会。"],
            politeNoteZH: "方便把各项费用承担方写进合同里。",
            politeGloss: LioLivingCopy(
                en: "Are utilities billed at residential rates, and who pays property management and heating fees? Let's write it in the lease.",
                zh: "请问这套房是民水民电吗？物业费和取暖费由哪一方承担，方便写进合同里吗？",
                fr: "L’eau et l’électricité sont-elles au tarif résidentiel, et qui paie le syndic et le chauffage ?",
                ja: "水道・電気は民用料金でしょうか？管理費と暖房費の負担者も契約書に明記していただけますか？",
                ru: "Вода и свет по жилому тарифу? Кто оплачивает управляющую компанию и отопление?",
                es: "¿El agua y la luz tienen tarifa residencial y quién paga la comunidad y la calefacción?",
                ko: "수도·전기는 주거용 요금인가요? 관리비와 난방비 부담 주체를 계약서에 적어 주실 수 있나요?",
                de: "Gelten für Strom und Wasser Wohntarife, und wer trägt Hausgeld sowie Heizkosten?"
            )
        ),
        LioLivingLeaseClause(
            id: "early_termination_penalty",
            number: 5,
            title: LioLivingCopy(
                en: "5. Early move-out penalty & subletting option",
                zh: "5. 提前退租罚则与协助转租条款",
                fr: "5. Résiliation anticipée et option de reprise de bail",
                ja: "5. 途中解約ペナルティと転貸（引き継ぎ）条件",
                ru: "5. Досрочное расторжение и право перенайма",
                es: "5. Penalización por salida anticipada y cesión",
                ko: "5. 중도 퇴실 위약금 및 승계·전대 조건",
                de: "5. Vorzeitige Kündigung & Nachmieter-Option"
            ),
            redFlag: LioLivingCopy(
                en: "Red flag: Demanding all remaining months of rent or forbidding replacement tenants unconditionally.",
                zh: "红旗警示：提前退租须赔付剩余全部租金，或无条件禁止协助找新租客转租。",
                fr: "Alerte : exiger tous les loyers restants ou interdire tout remplacement de locataire.",
                ja: "要注意：残存期間全額の違約金請求や、後任入居者の紹介を一切認めない条項。",
                ru: "Риск: требование выплатить аренду за все оставшиеся месяцы или полный запрет поиска замены.",
                es: "Alerta: exigir toda la renta restante o prohibir buscar un inquilino sustituto.",
                ko: "주의: 잔여 기간 월세 전액 배상 요구 또는 새 세입자 승계 전면 금지.",
                de: "Warnsignal: Forderung aller restlichen Monatsmieten oder pauschales Nachmieter-Verbot."
            ),
            checkAction: LioLivingCopy(
                en: "Negotiate a 30-day advance notice option or landlord-approved tenant replacement to protect your deposit.",
                zh: "协商约定提前 30 天书面通知，或经房东同意找到新租客承接合同即可合理结算押金。",
                fr: "Négociez un préavis de 30 jours ou un remplacement validé par le bailleur pour protéger le dépôt.",
                ja: "30日前通知や大家承認の引き継ぎ入居で敷金を守る条件を交渉しましょう。",
                ru: "Договоритесь о 30-дневном уведомлении или поиске нового жильца с согласия хозяина.",
                es: "Negocia aviso con 30 días o sustitución aprobada por el propietario para proteger la fianza.",
                ko: "30일 전 사전 통지 또는 집주인 동의하에 후임 세입자 승계 시 보증금 보호 조건을 협의하세요.",
                de: "Verhandle eine 30-Tage-Frist oder einen vom Vermieter akzeptierten Nachmieter zum Schutz der Kaution."
            ),
            politeMainZH: "若因工作变动需提前退租，提前 30 天通知并协助找新租客可行吗？",
            politeDetailsZH: ["经您同意完成无缝交接后，能否按约定退还押金？"],
            politeNoteZH: "提前沟通清楚可减少双方损失。",
            politeGloss: LioLivingCopy(
                en: "If work changes require leaving early, can we give 30 days notice and help find an approved replacement tenant?",
                zh: "如果因工作变动需提前退租，提前 30 天通知并协助找到新租客，能否按约定退还押金？",
                fr: "En cas de départ anticipé pour raison professionnelle, un préavis de 30 jours avec recherche de remplaçant est-il possible ?",
                ja: "仕事都合で途中退去する場合、30日前通知と後任者の紹介で敷金返還に対応いただけますか？",
                ru: "Если придётся уехать раньше по работе, подойдёт ли уведомление за 30 дней и поиск нового жильца?",
                es: "Si un cambio laboral obliga a salir antes, ¿aceptaría aviso de 30 días y buscar un sustituto?",
                ko: "근무지 변경 등으로 중도 퇴실 시 30일 전 통지 후 후임 세입자를 구하면 보증금 정산이 가능할까요?",
                de: "Falls ein Jobwechsel einen früheren Auszug erfordert: wären 30 Tage Frist plus Nachmieter-Suche in Ordnung?"
            )
        ),
        LioLivingLeaseClause(
            id: "police_registration_cooperation",
            number: 6,
            title: LioLivingCopy(
                en: "6. Written landlord cooperation for 24h police registration",
                zh: "6. 书面约定房东配合 24h 派出所住宿登记",
                fr: "6. Coopération écrite du bailleur pour la police (24 h)",
                ja: "6. 24時間派出所登録への大家協力の明記",
                ru: "6. Письменное согласие хозяина на регистрацию (24 ч)",
                es: "6. Cooperación escrita para el registro policial 24 h",
                ko: "6. 24시간 파출소 숙박 등록 집주인 협조 명기",
                de: "6. Schriftliche Vermieter-Mithilfe zur 24-Std.-Meldung"
            ),
            redFlag: LioLivingCopy(
                en: "Red flag: Any clause refusing registration documents or telling foreign tenants to handle registration alone.",
                zh: "红旗警示：合同写明“不配合办理住宿登记”或拒绝提供房产证与身份证复印件——严禁签约！",
                fr: "Alerte : toute clause refusant les documents d’enregistrement police — ne signez pas !",
                ja: "要注意：宿泊登録書類の提供拒否や「各自で対応」と書く契約は絶対に見送るべきです。",
                ru: "Риск: отказ предоставить документы для регистрации в полиции — такой договор подписывать нельзя!",
                es: "Alerta: cualquier cláusula que niegue documentos para el registro policial: ¡no firmes!",
                ko: "주의: 숙박 등록 서류 제공 거부 또는 외국인 등록 불가 조항이 있다면 절대 계약하지 마세요!",
                de: "Warnsignal: Jede Verweigerung der Unterlagen für die Polizeimeldung — auf keinen Fall unterschreiben!"
            ),
            checkAction: LioLivingCopy(
                en: "Add an explicit clause that the landlord provides deed/ID copies or online approval within 24h of move-in.",
                zh: "在补充条款中明确房东须在入住 24 小时内配合提供登记材料或线上确认。",
                fr: "Ajoutez une clause explicite engageant le bailleur à fournir les justificatifs sous 24 h.",
                ja: "入居後24時間以内に登録用書類の提供またはオンライン承認に協力する旨を特約に入れましょう。",
                ru: "Добавьте пункт об обязанности хозяина помочь с регистрацией в течение 24 часов после заселения.",
                es: "Incluye una cláusula expresa de colaboración para el registro en las 24 h siguientes a la entrada.",
                ko: "입주 후 24시간 이내 숙박 등록 서류 제공 또는 온라인 승인에 협조한다는 특약을 반드시 넣으세요.",
                de: "Nimm eine Klausel auf, dass der Vermieter binnen 24 Std. Unterlagen bereitstellt oder online bestätigt."
            ),
            politeMainZH: "麻烦在合同里写明：配合办理 24 小时外籍住宿登记。",
            politeDetailsZH: ["外籍住户续签与办卡都离不开《临时住宿登记表》。"],
            politeNoteZH: "证件复印件可注明“仅限住宿登记使用”。",
            politeGloss: LioLivingCopy(
                en: "Could we note in the lease that you will help provide documents or online approval for 24-hour foreign police registration?",
                zh: "我需要依法办理 24 小时派出所临时住宿登记，方便在合同里写明您配合提供相关材料吗？",
                fr: "Pouvons-nous préciser dans le bail votre aide pour l’enregistrement policier étranger sous 24 h ?",
                ja: "24時間以内の外国人宿泊登録にご協力いただける旨を契約書に明記していただけますか？",
                ru: "Можно прописать в договоре ваше содействие в оформлении регистрации в полиции за 24 часа?",
                es: "¿Podemos incluir en el contrato su colaboración para el registro policial extranjero en 24 horas?",
                ko: "24시간 외국인 임시 숙박 등록에 협조해 주신다는 내용을 계약서에 명시할 수 있을까요?",
                de: "Können wir im Vertrag festhalten, dass Sie die 24-Std.-Polizeimeldung mit Unterlagen oder online unterstützen?"
            )
        ),
        LioLivingLeaseClause(
            id: "ownership_and_sublease_verification",
            number: 7,
            title: LioLivingCopy(
                en: "7. Property ownership deed & sub-landlord authority",
                zh: "7. 房屋产权证与二房东转租授权核对",
                fr: "7. Titre de propriété et autorisation de sous-location",
                ja: "7. 不動産権利証と又貸し（二房東）権限の確認",
                ru: "7. Право собственности и доверенность субарендодателя",
                es: "7. Escritura de propiedad y autorización de subarriendo",
                ko: "7. 부동산 등기증 및 전대인(얼팡둥) 위임장 확인",
                de: "7. Eigentumsurkunde & Untervermietungs-Vollmacht"
            ),
            redFlag: LioLivingCopy(
                en: "Red flag: Sub-landlord cannot show written owner authorization, or refuses to show property ownership proof.",
                zh: "红旗警示：二房东拿不出产权房东的书面转租授权书，或对方拒绝出示不动产权证。",
                fr: "Alerte : sous-bailleur sans mandat écrit du propriétaire ou refus de montrer le titre de propriété.",
                ja: "要注意：転貸人が所有者の書面承諾書を出せない、または不動産権利証の提示を拒む場合。",
                ru: "Риск: посредник без письменной доверенности собственника или отказ показать свидетельство на квартиру.",
                es: "Alerta: subarrendador sin poder escrito del dueño o negativa a mostrar la escritura.",
                ko: "주의: 전대인이 소유주의 서면 전대 동의서를 못 보여주거나 등기증 확인을 거부하는 경우.",
                de: "Warnsignal: Untervermieter ohne schriftliche Eigentümer-Vollmacht oder verweigerte Urkundeneinsicht."
            ),
            checkAction: LioLivingCopy(
                en: "Match the landlord's ID name against the red/green property deed (不动产权证) before paying any deposit.",
                zh: "付押金前务必核对签约人身份证姓名与《不动产权证》一致；如系委托或二房东须看书面授权书。",
                fr: "Comparez la pièce d’identité du signataire avec le titre de propriété avant de verser tout dépôt.",
                ja: "敷金支払い前に契約者の身分証氏名と不動産権利証が一致するか（転貸なら委任状）確認してください。",
                ru: "Сверьте ID подписанта со свидетельством о собственности до внесения залога.",
                es: "Compara el documento del firmante con la escritura antes de pagar cualquier fianza.",
                ko: "보증금 송금 전 계약자 신분증과 부동산 등기증 명의 일치 여부(전대 시 위임장)를 반드시 확인하세요.",
                de: "Vergleiche vor jeder Kautionszahlung Ausweis und Eigentumsurkunde (bei Untermiete: Vollmacht)."
            ),
            politeMainZH: "签约前方便核对一下不动产权证或房主书面授权书吗？",
            politeDetailsZH: ["确认权属清楚，双方签约都更有保障。"],
            politeNoteZH: "只需当面看一下姓名与房屋地址一致即可。",
            politeGloss: LioLivingCopy(
                en: "Before signing, could we briefly check the property ownership deed (or written owner authorization) so both sides feel secure?",
                zh: "为了双方安心，签约前方便看一下不动产权证或房主书面委托授权书吗？",
                fr: "Avant de signer, pourrions-nous vérifier le titre de propriété ou le mandat écrit du propriétaire ?",
                ja: "契約前に双方安心のため、不動産権利証（または所有者の書面委任状）を確認させていただけますか？",
                ru: "Перед подписанием можно сверить свидетельство о собственности или письменную доверенность владельца?",
                es: "Antes de firmar, ¿podríamos comprobar la escritura de propiedad o la autorización escrita del dueño?",
                ko: "계약 전 상호 안심을 위해 부동산 등기증이나 소유주의 서면 위임장을 잠시 확인할 수 있을까요?",
                de: "Dürfen wir vor der Unterschrift kurz die Eigentumsurkunde oder schriftliche Vollmacht einsehen?"
            )
        ),
        LioLivingLeaseClause(
            id: "agency_fee_and_hidden_charges",
            number: 8,
            title: LioLivingCopy(
                en: "8. Agency commission & hidden move-out fees",
                zh: "8. 中介费归属与隐藏服务/保洁费",
                fr: "8. Frais d’agence et frais cachés de sortie",
                ja: "8. 仲介手数料と退去時の隠れ費用",
                ru: "8. Комиссия агента и скрытые сборы при выезде",
                es: "8. Comisión de agencia y cargos ocultos de salida",
                ko: "8. 중개 수수료 및 숨겨진 퇴실 청소비",
                de: "8. Maklerprovision & versteckte Auszugsgebühren"
            ),
            redFlag: LioLivingCopy(
                en: "Red flag: Annual repeat agency fees on renewal, high mandatory exit cleaning fees, or vague service surcharges.",
                zh: "红旗警示：续租仍重复收中介费、退租强制收取高额保洁费或名目不明的管理服务费。",
                fr: "Alerte : commission d’agence répétée au renouvellement ou gros frais de ménage imposés à la sortie.",
                ja: "要注意：更新ごとの再仲介手数料や、高額な強制退去清掃費・不明瞭なサービス料。",
                ru: "Риск: повторная комиссия агента при продлении или обязательная дорогая уборка при выезде.",
                es: "Alerta: comisión repetida al renovar o tarifas altas obligatorias de limpieza al salir.",
                ko: "주의: 갱신 시 중개비 재청구, 고액 강제 퇴실 청소비 또는 불명확한 관리 수수료.",
                de: "Warnsignal: Erneute Maklergebühr bei Verlängerung oder hohe pauschale Auszugsreinigung."
            ),
            checkAction: LioLivingCopy(
                en: "Confirm upfront whether agency fee is one-time only and list every fee explicitly in the lease.",
                zh: "书面确认中介费仅首年一次性收取，并列明是否存在额外服务费或保洁标准。",
                fr: "Confirmez par écrit que les frais d’agence sont uniques et listez chaque frais dans le contrat.",
                ja: "仲介手数料は初回のみか書面で確認し、すべての費用を契約書に列挙してください。",
                ru: "Зафиксируйте, что комиссия агента разовая, и перечислите все дополнительные сборы в договоре.",
                es: "Confirma por escrito que la comisión es única y detalla todos los cargos posibles en el contrato.",
                ko: "중개 수수료가 최초 1회인지 서면으로 확인하고 모든 부대 비용을 계약서에 명시하세요.",
                de: "Lass schriftlich bestätigen, dass die Provision einmalig ist, und liste alle Nebengebühren auf."
            ),
            politeMainZH: "除首年约定的费用外，续租和退房还有其他服务费吗？",
            politeDetailsZH: ["请把全部收费项目一并写进合同，免得以后产生分歧。"],
            politeNoteZH: "提前透明约定最省心。",
            politeGloss: LioLivingCopy(
                en: "Besides the agreed first-year fee, are there any renewal agency fees or mandatory move-out cleaning charges?",
                zh: "请问除首年约定中介费外，后续续租和退房是否还有其他服务费或强制保洁费？",
                fr: "En dehors des frais convenus la première année, y a-t-il d’autres frais au renouvellement ou à la sortie ?",
                ja: "初年度の合意費用以外に、更新時の手数料や強制的な退去清掃費などはありますか？",
                ru: "Кроме согласованной комиссии первого года, есть ли сборы при продлении или обязательная платная уборка?",
                es: "Aparte de la comisión inicial acordada, ¿hay otros cargos al renovar o una limpieza obligatoria al salir?",
                ko: "첫해 약정 수수료 외에 갱신 시 추가 비용이나 강제 퇴실 청소비가 있나요?",
                de: "Fallen außer der vereinbarten Erstgebühr weitere Kosten bei Verlängerung oder Auszug an?"
            )
        ),
        LioLivingLeaseClause(
            id: "appliance_inventory_and_repairs",
            number: 9,
            title: LioLivingCopy(
                en: "9. Furniture inventory & normal wear repairs",
                zh: "9. 家具家电交接清单与自然损耗维修",
                fr: "9. Inventaire mobilier et réparations d’usure normale",
                ja: "9. 家具家電リストと経年劣化の修理負担",
                ru: "9. Опись мебели и ремонт при естественном износе",
                es: "9. Inventario de mobiliario y reparaciones por desgaste",
                ko: "9. 가구·가전 인수 목록 및 노후 수리 책임",
                de: "9. Inventarliste & Reparaturen bei normalem Verschleiß"
            ),
            redFlag: LioLivingCopy(
                en: "Red flag: 'Tenant pays for ALL repairs' including AC, water heater, fridge, or plumbing aging.",
                zh: "红旗警示：写明“一切维修费用均由租客承担”，把空调、热水器、管道自然老化转嫁给租客。",
                fr: "Alerte : clause mettant toutes les réparations (climatisation, chauffe-eau, plomberie) à la charge du locataire.",
                ja: "要注意：エアコン・給湯器・配管などの経年故障まで「すべて借主負担」とする条項。",
                ru: "Риск: пункт «весь ремонт за счёт жильца», включая старение кондиционера, бойлера и труб.",
                es: "Alerta: cláusula de «todas las reparaciones corren a cargo del inquilino» incluso por desgaste normal.",
                ko: "주의: 에어컨·보일러·배관 노후 고장까지 ‘모든 수리비 임차인 부담’으로 적힌 조항.",
                de: "Warnsignal: „Alle Reparaturen zahlt der Mieter“, selbst bei Klimaanlage, Boiler oder Rohralterung."
            ),
            checkAction: LioLivingCopy(
                en: "Inspect and photograph all appliances on day 1; write that normal wear repairs belong to the landlord.",
                zh: "入住首日逐项验收并拍照留存家电清单，明确自然老化维修由房东负责、人为损坏由租客负责。",
                fr: "Photographiez chaque appareil à l’entrée et précisez que l’usure normale incombe au bailleur.",
                ja: "入居初日に家電を撮影確認し、自然劣化は大家負担・過失破損は借主負担と明記しましょう。",
                ru: "Сфотографируйте всю технику при въезде и закрепите, что естественный износ чинит собственник.",
                es: "Fotografía todos los aparatos al entrar y fija que el desgaste normal lo repara el propietario.",
                ko: "입주 첫날 가구·가전을 촬영해 목록을 만들고, 자연 노후 수리는 집주인 부담으로 명시하세요.",
                de: "Fotografiere am ersten Tag alle Geräte und vereinbare, dass normaler Verschleiß Vermietersache ist."
            ),
            politeMainZH: "家电正常使用老化损坏由房东维修，可以写进合同吗？",
            politeDetailsZH: ["入住时我们一起核对并拍照保存家具家电交接清单。"],
            politeNoteZH: "人为损坏我会照价负责。",
            politeGloss: LioLivingCopy(
                en: "Let's check the appliance inventory together on move-in, and specify that normal wear repairs are covered by the landlord.",
                zh: "我们入住时一起核对家具家电清单，家电正常使用老化损坏由房东负责维修，可以写进合同吗？",
                fr: "Faisons l’inventaire ensemble à l’entrée et précisons que les pannes dues à l’usure normale relèvent du bailleur.",
                ja: "入居時に家具家電リストを一緒に確認し、通常の経年劣化による修理は大家負担と明記できますか？",
                ru: "Давайте сверим опись при въезде и пропишем, что ремонт естественного износа техники — за счёт хозяина.",
                es: "Revisemos juntos el inventario al entrar y dejemos por escrito que el desgaste normal lo cubre el propietario.",
                ko: "입주 시 가전 목록을 함께 확인하고 정상 사용 중 노후 고장은 집주인이 수리한다고 명시할 수 있을까요?",
                de: "Lassen Sie uns beim Einzug das Inventar prüfen und festlegen, dass normaler Verschleiß vom Vermieter repariert wird."
            )
        ),
        LioLivingLeaseClause(
            id: "rent_increase_and_renewal_notice",
            number: 10,
            title: LioLivingCopy(
                en: "10. Renewal priority & rent-increase cap",
                zh: "10. 续租优先权与涨幅上限约定",
                fr: "10. Priorité de renouvellement et plafond de hausse",
                ja: "10. 更新優先権と家賃値上げ上限",
                ru: "10. Приоритет продления и предел повышения аренды",
                es: "10. Prioridad de renovación y tope de subida",
                ko: "10. 재계약 우선권 및 인상 상한",
                de: "10. Verlängerungsvorrang & Mieterhöhungs-Deckel"
            ),
            redFlag: LioLivingCopy(
                en: "Red flag: No renewal notice period or unlimited last-minute rent jumps at contract end.",
                zh: "红旗警示：未约定提前续租通知期，或到期前突击大幅涨租无上限。",
                fr: "Alerte : aucun délai de préavis de renouvellement ou hausse illimitée de dernière minute.",
                ja: "要注意：更新通知期限の定めがなく、満了直前に大幅値上げされるリスク。",
                ru: "Риск: нет срока уведомления о продлении или возможно резкое повышение цены в последний момент.",
                es: "Alerta: sin plazo previo de renovación o subidas ilimitadas a última hora.",
                ko: "주의: 만기 전 통지 기한이 없거나 종료 직전 무제한 급격 인상 가능성.",
                de: "Warnsignal: Keine Verlängerungsfrist oder unbegrenzte Mietsprünge kurz vor Vertragsende."
            ),
            checkAction: LioLivingCopy(
                en: "Include a 30-day advance renewal discussion window and priority renewal under equal terms.",
                zh: "约定到期前 30 天协商续租，且同等条件下租客享有优先续租权。",
                fr: "Prévoyez une discussion 30 jours avant l’échéance et la priorité au renouvellement à conditions égales.",
                ja: "満了30日前の更新協議と、同条件での優先更新権を契約書に盛り込みましょう。",
                ru: "Укажите обсуждение продления за 30 дней и приоритетное право аренды на равных условиях.",
                es: "Añade negociación 30 días antes y preferencia de renovación en igualdad de condiciones.",
                ko: "만기 30일 전 재계약 협의 및 동일 조건 우선 재계약권을 계약서에 넣으세요.",
                de: "Vereinbare eine 30-Tage-Vorlauffrist zur Verlängerung sowie Vorrang zu gleichen Konditionen."
            ),
            politeMainZH: "到期前 30 天协商续租，同等条件下我可以优先续租吗？",
            politeDetailsZH: ["方便在合同里写明提前通知期限和大致续租规则。"],
            politeNoteZH: "住得舒心我希望能长期稳定续租。",
            politeGloss: LioLivingCopy(
                en: "Can we discuss renewal 30 days before expiry and note priority renewal under equal market terms?",
                zh: "请问合同到期前 30 天双方协商续租，同等条件下我可以优先续租吗？",
                fr: "Pouvons-nous discuter du renouvellement 30 jours avant la fin avec priorité à conditions égales ?",
                ja: "満了30日前に更新を相談し、同条件での優先更新権を明記していただけますか？",
                ru: "Можем ли мы обсуждать продление за 30 дней с приоритетным правом на равных условиях?",
                es: "¿Podemos hablar de la renovación 30 días antes con prioridad en igualdad de condiciones?",
                ko: "만기 30일 전에 재계약을 협의하고 동일 조건 우선 재계약권을 명시할 수 있을까요?",
                de: "Können wir 30 Tage vor Ablauf über die Verlängerung sprechen und Vorrang zu gleichen Konditionen festhalten?"
            )
        ),
        LioLivingLeaseClause(
            id: "landlord_default_and_entry_notice",
            number: 11,
            title: LioLivingCopy(
                en: "11. Reciprocal landlord default & 24h entry notice",
                zh: "11. 房东违约对等赔偿与入室提前通知权",
                fr: "11. Pénalités réciproques et préavis de visite 24 h",
                ja: "11. 大家違約の対等賠償と立入24時間前通知",
                ru: "11. Взаимная ответственность хозяина и уведомление о визите",
                es: "11. Incumplimiento recíproco y aviso previo de visita 24 h",
                ko: "11. 집주인 위약 배상 대등 및 방문 24시간 전 통지",
                de: "11. Gegenseitige Haftung & 24-Std.-Besuchsanmeldung"
            ),
            redFlag: LioLivingCopy(
                en: "Red flag: 'Landlord may reclaim or enter anytime without notice' or one-sided penalty clauses.",
                zh: "红旗警示：“房东可随时收回房屋/随时入室”或只罚租客、房东单方免责的不对等条款。",
                fr: "Alerte : droit pour le bailleur d’entrer ou de reprendre le logement à tout moment sans préavis.",
                ja: "要注意：「大家はいつでも立入・回収可能」や、借主のみ罰則がある片務条項。",
                ru: "Риск: «хозяин может войти или забрать квартиру в любой момент» либо односторонние штрафы.",
                es: "Alerta: «el propietario puede entrar o recuperar el piso en cualquier momento» o sanciones unilaterales.",
                ko: "주의: ‘임대인 언제든 출입·회수 가능’ 또는 임차인에게만 위약금을 부과하는 불공정 조항.",
                de: "Warnsignal: „Vermieter darf jederzeit betreten oder kündigen“ oder einseitige Vertragsstrafen."
            ),
            checkAction: LioLivingCopy(
                en: "Ensure breach penalties are equal on both sides and require 24h prior consent for any visit or showing.",
                zh: "确认双方违约赔偿对等，且房东或中介入室维修/看房须至少提前 24 小时预约并征得同意。",
                fr: "Assurez la réciprocité des pénalités et exigez un accord préalable 24 h avant toute visite.",
                ja: "双方対等の違約金と、内見・点検時の24時間前事前承諾を明記してもらいましょう。",
                ru: "Убедитесь в равных штрафах для обеих сторон и закрепите согласование визитов за 24 часа.",
                es: "Asegura sanciones recíprocas y exige consentimiento con 24 h de antelación para cualquier visita.",
                ko: "양측 위약 책임을 대등하게 맞추고, 방문·집 보기 시 최소 24시간 전 사전 동의를 명시하세요.",
                de: "Achte auf gegenseitige Vertragsstrafen und eine 24-Std.-Vorankündigung mit Zustimmung vor Besuchen."
            ),
            politeMainZH: "违约责任双方对等，且看房或入室前提前 24 小时预约可以吗？",
            politeDetailsZH: ["我也会全力配合合理的维修与到期看房安排。"],
            politeNoteZH: "提前约好时间更尊重彼此隐私。",
            politeGloss: LioLivingCopy(
                en: "Can we make default terms equal for both sides and require 24-hour advance appointment before visits or showings?",
                zh: "请问合同里能否写明违约责任双方对等，且您或中介看房前需提前 24 小时与我预约？",
                fr: "Pouvons-nous rendre les pénalités réciproques et prévoir un rendez-vous 24 h à l’avance avant toute visite ?",
                ja: "違約責任を双方対等とし、立入や内見の際は24時間前までに予約する旨を明記できますか？",
                ru: "Можно сделать ответственность сторон равной и согласовывать визиты или показы за 24 часа?",
                es: "¿Podemos hacer recíprocas las penalizaciones y acordar citas con 24 h de aviso antes de entrar?",
                ko: "위약 책임을 양측 대등하게 적고, 방문이나 집 보기 전 24시간 전 예약을 명시할 수 있을까요?",
                de: "Können wir gleichwertige Haftung beider Seiten und eine 24-Std.-Terminabsprache vor Besuchen festhalten?"
            )
        ),
        LioLivingLeaseClause(
            id: "fapiao_and_tax_responsibility",
            number: 12,
            title: LioLivingCopy(
                en: "12. Rental fapiao (official tax invoice) & tax rate",
                zh: "12. 租房发票（Fapiao）开具与税点承担",
                fr: "12. Facture fiscale (fapiao) et prise en charge de la taxe",
                ja: "12. 家賃発票（Fapiao）発行と税負担の確認",
                ru: "12. Официальный счёт-фактура (fapiao) и налог",
                es: "12. Factura fiscal (fapiao) y reparto del impuesto",
                ko: "12. 임대 영수증(파퍄오) 발행 및 세금 부담",
                de: "12. Miet-Fapiao (Steuerbeleg) & Steueranteil"
            ),
            redFlag: LioLivingCopy(
                en: "Red flag: Employer requires official rental fapiao for housing allowance, but lease refuses invoices or adds inflated tax rates.",
                zh: "红旗警示：外教或外企报销房补需要正规租房发票，但合同写明“绝不开票”或按虚高税点转嫁税费。",
                fr: "Alerte : besoin d’un fapiao pour votre employeur alors que le bail refuse toute facture ou gonfle le taux.",
                ja: "要注意：住宅手当精算に発票が必要なのに「発行不可」や過大な税率転嫁が書かれている場合。",
                ru: "Риск: работодателю нужен официальный fapiao, а договор запрещает его выдачу или завышает налог.",
                es: "Alerta: tu empresa exige fapiao oficial para el subsidio y el contrato niega factura o infla el impuesto.",
                ko: "주의: 회사 주거비 정산에 공식 파퍄오가 필요한데 발행 거부 또는 과도한 세율 전가가 적힌 경우.",
                de: "Warnsignal: Dein Arbeitgeber verlangt eine Fapiao, aber der Vertrag schließt sie aus oder nennt überhöhte Steuern."
            ),
            checkAction: LioLivingCopy(
                en: "Clarify fapiao eligibility and exact local tax percentage BEFORE signing if you claim housing allowance.",
                zh: "如需公司报销房补，签约前务必书面确认可开正规租房发票及实际税点承担方。",
                fr: "Clarifiez l’émission du fapiao et le taux fiscal exact avant de signer si votre employeur rembourse le loyer.",
                ja: "住宅補助を申請する場合は、契約前に発票発行可否と正確な税率負担を書面で確定させてください。",
                ru: "Если работодатель компенсирует аренду, до подписания уточните выдачу fapiao и точную ставку налога.",
                es: "Aclara antes de firmar si se emite fapiao y el porcentaje exacto de impuesto si solicitas reembolso.",
                ko: "주거비 정산이 필요하다면 계약 전 반드시 파퍄오 발행 가능 여부와 정확한 세율 부담을 서면 확정하세요.",
                de: "Kläre vor der Unterschrift Fapiao-Fähigkeit und den genauen Steuersatz, wenn du einen Mietzuschuss erhältst."
            ),
            politeMainZH: "我公司报销需要正规租房发票，这套房方便开具吗？",
            politeDetailsZH: ["开票对应的税点由哪方承担，我们可以提前写清楚。"],
            politeNoteZH: "确定好发票安排后就能放心签约。",
            politeGloss: LioLivingCopy(
                en: "My employer requires an official rental fapiao for housing reimbursement. Can we issue one and clarify who pays the tax?",
                zh: "我公司报销房租需要正规租房发票，请问这套房子是否方便开具发票？相关税点怎么算？",
                fr: "Mon employeur exige un fapiao officiel pour rembourser le loyer. Pouvons-nous en émettre un et préciser qui paie la taxe ?",
                ja: "会社の住宅補助精算のため正規の家賃発票が必要です。発行可能か、税率負担を事前に確認できますか？",
                ru: "Работодателю нужен официальный счёт fapiao для компенсации аренды. Его можно оформить и кто оплатит налог?",
                es: "Mi empresa exige fapiao oficial para reembolsar la renta. ¿Se puede emitir y aclarar quién cubre el impuesto?",
                ko: "회사 주거비 정산에 공식 임대 파퍄오가 필요합니다. 발행 가능 여부와 세율 부담을 미리 정할 수 있을까요?",
                de: "Mein Arbeitgeber benötigt eine offizielle Miet-Fapiao zur Erstattung. Ist diese möglich und wer trägt die Steuer?"
            )
        ),
    ]

    // MARK: - 3. 12 High-Frequency Daily China Message Bridge Templates (One-Tap Copy + ShowCard)

    public static let messageTemplates: [LioLivingMessageTemplate] = [
        // Parcels (CaiNiao / Fengchao)
        LioLivingMessageTemplate(
            id: "parcel.cainiao.pickup",
            category: .parcel,
            title: LioLivingCopy(
                en: "Ask CaiNiao staff for help finding parcel",
                zh: "菜鸟驿站请店员帮忙找件",
                fr: "Demander aide au point relais CaiNiao",
                ja: "菜鳥駅站で荷物探しを依頼",
                ru: "Попросить помочь найти посылку в CaiNiao",
                es: "Pedir ayuda en punto CaiNiao",
                ko: "차이냐오 역참에서 택배 찾기 요청",
                de: "Bei CaiNiao um Paketsuche bitten"
            ),
            scenario: LioLivingCopy(
                en: "When you have a pickup code or phone last-4 digits at CaiNiao Station.",
                zh: "凭取件码或手机号后四位在菜鸟驿站取件时使用。",
                fr: "Avec votre code de retrait ou les 4 derniers chiffres au relais CaiNiao.",
                ja: "菜鳥駅站で受取コードまたは電話番号下4桁を伝える時。",
                ru: "В пункте выдачи CaiNiao с кодом получения или последними 4 цифрами телефона.",
                es: "Al recoger con código o los últimos 4 dígitos en CaiNiao.",
                ko: "차이냐오 역참에서 수령 코드나 번호 끝 4자리로 찾을 때.",
                de: "Mit Abholcode oder den letzten 4 Telefonziffern bei CaiNiao."
            ),
            chineseReply: "您好，我是小区外籍住户，麻烦帮我找一下这个取件码的包裹，谢谢！",
            brightFaceMainZH: "麻烦帮我找一下这个取件码的包裹。",
            brightFaceDetailsZH: ["这是我的取件码和手机号后四位。"],
            gloss: LioLivingCopy(
                en: "Hello, I'm a foreign resident in this compound. Could you please help me find the parcel for this pickup code? Thank you!",
                zh: "您好，我是小区外籍住户，麻烦帮我找一下这个取件码的包裹，谢谢！",
                fr: "Bonjour, j’habite la résidence. Pourriez-vous m’aider à trouver le colis correspondant à ce code ? Merci !",
                ja: "こんにちは、このマンションの外国人住民です。この受取コードの荷物を探していただけますか？ありがとうございます！",
                ru: "Здравствуйте, я иностранный жилец этого комплекса. Помогите, пожалуйста, найти посылку по этому коду. Спасибо!",
                es: "Hola, soy residente extranjero aquí. ¿Podría ayudarme a encontrar el paquete de este código? ¡Gracias!",
                ko: "안녕하세요, 이 단지 외국인 입주민입니다. 이 수령 코드의 택배를 찾는 걸 도와주실 수 있나요? 감사합니다!",
                de: "Hallo, ich wohne hier als ausländischer Mieter. Könnten Sie mir helfen, das Paket zu diesem Abholcode zu finden? Danke!"
            )
        ),
        LioLivingMessageTemplate(
            id: "parcel.fengchao.locker",
            category: .parcel,
            title: LioLivingCopy(
                en: "Ask to leave parcel in Fengchao smart locker",
                zh: "请放丰巢智能快递柜",
                fr: "Déposer le colis dans un casier Fengchao",
                ja: "豊巣（Fengchao）ロッカー入れを依頼",
                ru: "Оставить посылку в постамате Fengchao",
                es: "Dejar paquete en taquilla Fengchao",
                ko: "펑차오 무인 택배함 보관 요청",
                de: "Paket in Fengchao-Packstation legen"
            ),
            scenario: LioLivingCopy(
                en: "Reply to a courier when you cannot answer the door or prefer smart-locker pickup.",
                zh: "不在家或方便自提时回复快递员放丰巢柜。",
                fr: "Répondre au coursier si vous préférez retirer au casier Fengchao.",
                ja: "不在時やロッカー受取を希望する時の返信。",
                ru: "Ответ курьеру, если вас нет дома и удобнее забрать из постамата.",
                es: "Para responder al repartidor cuando prefieres taquilla automática.",
                ko: "부재중이거나 무인 택배함 수령이 편할 때 기사님께 답장.",
                de: "Antwort an den Kurier, wenn Abholung am Paketfach praktischer ist."
            ),
            chineseReply: "师傅您好，我现在不在家，麻烦直接帮我放小区丰巢柜或菜鸟驿站就行，辛苦您了，谢谢！",
            brightFaceMainZH: "麻烦把包裹放小区丰巢柜或菜鸟驿站。",
            brightFaceDetailsZH: ["我现在不在家，取件码发我手机即可。"],
            gloss: LioLivingCopy(
                en: "Hello, I'm not home right now. Please leave the parcel in our compound's Fengchao locker or CaiNiao station. Thanks for your hard work!",
                zh: "师傅您好，我现在不在家，麻烦直接帮我放小区丰巢柜或菜鸟驿站就行，辛苦您了，谢谢！",
                fr: "Bonjour, je ne suis pas chez moi. Merci de déposer le colis dans le casier Fengchao ou au point CaiNiao de la résidence !",
                ja: "こんにちは、今不在にしています。団地の豊巣ロッカーか菜鳥駅站に入れてください。お疲れさまです、ありがとう！",
                ru: "Здравствуйте, меня сейчас нет дома. Оставьте, пожалуйста, посылку в постамате Fengchao или в CaiNiao. Спасибо!",
                es: "Hola, ahora no estoy en casa. Déjalo por favor en la taquilla Fengchao o en el punto CaiNiao. ¡Muchas gracias!",
                ko: "기사님 안녕하세요, 지금 집에 없어서 단지 내 펑차오 택배함이나 차이냐오 역참에 맡겨 주세요. 감사합니다!",
                de: "Hallo, ich bin gerade nicht zu Hause. Bitte legen Sie das Paket ins Fengchao-Fach oder zur CaiNiao-Station. Vielen Dank!"
            )
        ),
        LioLivingMessageTemplate(
            id: "parcel.leave.at.door",
            category: .parcel,
            title: LioLivingCopy(
                en: "Leave package at apartment door (no call)",
                zh: "快递放家门口、微信留言勿电联",
                fr: "Déposer devant la porte sans appeler",
                ja: "玄関前置き配（電話不要）",
                ru: "Оставить у двери без звонка",
                es: "Dejar en la puerta sin llamar",
                ko: "현관 앞 놓아두기 (전화 대신 문자)",
                de: "Vor der Wohnungstür abstellen"
            ),
            scenario: LioLivingCopy(
                en: "Great when Chinese phone calls are hard to follow during meetings or class.",
                zh: "开会、上课或不方便接听中文电话时一键回复。",
                fr: "Utile si les appels en chinois sont difficiles pendant un cours ou une réunion.",
                ja: "会議中や授業中で中国語の電話に出づらい時に便利。",
                ru: "Удобно во время встреч или учёбы, когда сложно говорить по-китайски по телефону.",
                es: "Útil si estás en clase o reunión y te cuesta atender llamadas en chino.",
                ko: "회의·수업 중이거나 중국어 전화 통화가 부담스러울 때.",
                de: "Ideal bei Meetings oder wenn chinesische Anrufe schwer verständlich sind."
            ),
            chineseReply: "师傅您好，我是外国住户，接电话听不太懂中文。麻烦直接把包裹放在我家门口，拍张照片发我就行，非常感谢！",
            brightFaceMainZH: "麻烦直接把包裹放我家门口，不用打电话。",
            brightFaceDetailsZH: ["放好后拍张照片发给我确认即可。"],
            gloss: LioLivingCopy(
                en: "Hello, I'm a foreign resident and struggle with Chinese phone calls. Please leave the package at my door and send a photo. Thank you so much!",
                zh: "师傅您好，我是外国住户，接电话听不太懂中文。麻烦直接把包裹放在我家门口，拍张照片发我就行，非常感谢！",
                fr: "Bonjour, j’ai du mal avec les appels en chinois. Merci de laisser le colis devant ma porte et d’envoyer une photo !",
                ja: "こんにちは、外国人住民で中国語の電話が苦手です。玄関前に置いて写真を送っていただければ大丈夫です。ありがとうございます！",
                ru: "Здравствуйте, мне трудно понимать китайский по телефону. Оставьте посылку у двери и пришлите фото. Большое спасибо!",
                es: "Hola, soy residente extranjero y me cuesta el chino por teléfono. Déjalo en la puerta y envía una foto. ¡Muchas gracias!",
                ko: "기사님 안녕하세요, 중국어 전화 통화가 어렵습니다. 문 앞에 두고 사진 한 장만 보내 주세요. 정말 감사합니다!",
                de: "Hallo, ich verstehe Chinesisch am Telefon schlecht. Bitte stellen Sie das Paket vor die Tür und senden Sie ein Foto. Vielen Dank!"
            )
        ),
        // Property Management
        LioLivingMessageTemplate(
            id: "property.water.power.outage",
            category: .property,
            title: LioLivingCopy(
                en: "Ask property group about water / power outage",
                zh: "物业群询问停水停电恢复时间",
                fr: "Demander l’heure de retour eau / électricité",
                ja: "管理グループで断水・停電の復旧時刻を確認",
                ru: "Уточнить в чате УК время восстановления воды/света",
                es: "Preguntar en el grupo por corte de agua o luz",
                ko: "관리실 단톡방에 단수·정전 복구 시간 문의",
                de: "Hausverwaltung nach Wasser-/Stromausfall fragen"
            ),
            scenario: LioLivingCopy(
                en: "When your building WeChat group posts a maintenance notice or power/water cuts off.",
                zh: "物业群发布停水停电通知或家中突发断水断电时询问。",
                fr: "Lors d’une coupure d’eau ou d’électricité dans l’immeuble.",
                ja: "マンションのWeChatグループで断水・停電案内が出た時。",
                ru: "Когда в домовом чате сообщают об отключении воды или электричества.",
                es: "Cuando el grupo del edificio anuncia corte de agua o luz.",
                ko: "단지 위챗 방에 단수·정전 공지가 뜨거나 갑자기 끊겼을 때.",
                de: "Wenn in der Hausgruppe eine Wasser- oder Stromabschaltung gemeldet wird."
            ),
            chineseReply: "物业您好，请问我们这栋楼今天的停水/停电大概几点能恢复？感谢通知与辛苦抢修！",
            brightFaceMainZH: "请问本栋楼停水/停电预计几点恢复？",
            brightFaceDetailsZH: ["我想提前安排一下居家用水用电。"],
            gloss: LioLivingCopy(
                en: "Hello property management, roughly what time will water/electricity be restored in our building today? Thanks for the update and hard work!",
                zh: "物业您好，请问我们这栋楼今天的停水/停电大概几点能恢复？感谢通知与辛苦抢修！",
                fr: "Bonjour au syndic, vers quelle heure l’eau / l’électricité reviendra-t-elle dans notre bâtiment aujourd’hui ? Merci !",
                ja: "管理会社様、当棟の断水・停電は何時頃に復旧予定でしょうか？お知らせと対応ありがとうございます！",
                ru: "Здравствуйте, УК! Подскажите, во сколько примерно восстановят воду/электричество в нашем корпусе? Спасибо!",
                es: "Hola administración, ¿sobre qué hora volverá el agua o la luz en nuestro edificio hoy? ¡Gracias!",
                ko: "관리실 안녕하세요, 우리 동 단수/정전은 대략 몇 시쯤 복구될까요? 안내와 수고에 감사드립니다!",
                de: "Hallo Hausverwaltung, wann ungefähr sind Wasser/Strom in unserem Gebäude heute wieder da? Vielen Dank!"
            )
        ),
        LioLivingMessageTemplate(
            id: "property.meter.topup",
            category: .property,
            title: LioLivingCopy(
                en: "Ask how to recharge smart electricity / water meter",
                zh: "询问智能电表/水表怎么充值",
                fr: "Comment recharger le compteur électrique / eau",
                ja: "スマート電気・水道メーターのチャージ方法",
                ru: "Как пополнить умный счётчик света/воды",
                es: "Cómo recargar el contador de luz o agua",
                ko: "스마트 전기·수도 계량기 충전 방법 문의",
                de: "Smart-Strom- oder Wasserzähler aufladen"
            ),
            scenario: LioLivingCopy(
                en: "When your prepaid electricity or gas card is low and requires an app or office top-up.",
                zh: "预付费电表、燃气卡余额不足需要线上或物业充值时。",
                fr: "Quand le solde prépayé d’électricité ou de gaz est bas.",
                ja: "プリペイド式電気・ガス残高が減ってチャージしたい時。",
                ru: "Когда заканчивается баланс на предоплатном счётчике света или газа.",
                es: "Cuando baja el saldo prepago de luz o gas y necesitas recargar.",
                ko: "선불 전기·가스 계량기 잔액이 부족해 충전이 필요할 때.",
                de: "Wenn das Prepaid-Guthaben am Strom- oder Gaszähler knapp wird."
            ),
            chineseReply: "物业您好，请问我们户号的电费/水费可以在微信或支付宝直接缴费吗？还是需要到物业前台购电卡？谢谢帮忙！",
            brightFaceMainZH: "请问我家电费/水费怎么线上充值？",
            brightFaceDetailsZH: ["麻烦发一下户号或充值小程序指引。"],
            gloss: LioLivingCopy(
                en: "Hello property office, can we pay our apartment's electricity/water directly in WeChat/Alipay, or do we top up a card at your desk? Thanks!",
                zh: "物业您好，请问我们户号的电费/水费可以在微信或支付宝直接缴费吗？还是需要到物业前台购电卡？谢谢帮忙！",
                fr: "Bonjour, puis-je payer l’électricité/l’eau directement sur WeChat ou Alipay, ou faut-il recharger une carte à l’accueil ?",
                ja: "管理会社様、我が家の電気・水道料金はWeChatやAlipayで直接チャージできますか？それとも受付でカード購入が必要ですか？",
                ru: "Здравствуйте! Можно оплатить свет/воду через WeChat или Alipay по номеру счёта, или нужна карта в офисе УК?",
                es: "Hola, ¿puedo pagar la luz/agua directamente por WeChat o Alipay, o debo recargar tarjeta en la oficina?",
                ko: "관리실 안녕하세요, 우리 집 전기·수도 요금은 위챗/알리페이로 바로 충전할 수 있나요, 아니면 관리실 카드 충전이 필요한가요?",
                de: "Hallo, kann ich Strom/Wasser direkt per WeChat/Alipay aufladen oder brauche ich eine Karte an der Rezeption?"
            )
        ),
        LioLivingMessageTemplate(
            id: "property.maintenance.repair",
            category: .property,
            title: LioLivingCopy(
                en: "Book building maintenance (AC / plumbing / Wi-Fi)",
                zh: "预约物业上门维修（空调/水管/宽带）",
                fr: "Prendre RDV pour une réparation (clim / plomberie)",
                ja: "設備修理の訪問予約（エアコン・水道・回線）",
                ru: "Вызвать мастера УК (кондиционер / сантехника)",
                es: "Pedir cita de reparación (aire / fontanería)",
                ko: "관리실 방문 수리 예약 (에어컨·배관·인터넷)",
                de: "Hausmeister-Reparatur vereinbaren"
            ),
            scenario: LioLivingCopy(
                en: "Book a technician visit for a leak, broken AC, or smart lock battery issue.",
                zh: "预约师傅上门检修漏水、空调故障或智能门锁问题。",
                fr: "Pour planifier le passage d’un technicien (fuite, clim, serrure).",
                ja: "水漏れ・エアコン故障・スマートロック不調の修理予約に。",
                ru: "Вызов мастера при протечке, поломке кондиционера или замка.",
                es: "Para concertar visita técnica por fuga, aire o cerradura.",
                ko: "누수·에어컨 고장·도어락 점검 기사 방문 예약 시.",
                de: "Für einen Technikertermin bei Leck, Klimaanlage oder Türschloss."
            ),
            chineseReply: "物业您好，家里空调/下水道有点故障，方便安排维修师傅今天下午或明天上午上门看一下吗？进门前请提前发微信联系我，谢谢！",
            brightFaceMainZH: "麻烦安排维修师傅上门检修空调/水管。",
            brightFaceDetailsZH: ["上门前请提前发微信确认时间。"],
            gloss: LioLivingCopy(
                en: "Hello property office, our AC/drain has an issue. Could a repair technician visit this afternoon or tomorrow morning? Please message on WeChat beforehand. Thanks!",
                zh: "物业您好，家里空调/下水道有点故障，方便安排维修师傅今天下午或明天上午上门看一下吗？进门前请提前发微信联系我，谢谢！",
                fr: "Bonjour, la clim / la plomberie a un souci. Un technicien peut-il passer cet après-midi ou demain matin ? Merci de m’écrire sur WeChat avant.",
                ja: "管理会社様、エアコン・排水に不具合があります。本日午後か明日の午前に修理担当の方をお願いできますか？訪問前にWeChatでご連絡ください。",
                ru: "Здравствуйте! Проблема с кондиционером/трубой. Может ли мастер прийти сегодня днём или завтра утром? Напишите, пожалуйста, заранее в WeChat.",
                es: "Hola, tenemos una avería en el aire/desagüe. ¿Puede venir un técnico esta tarde o mañana por la mañana? Escríbame antes por WeChat.",
                ko: "관리실 안녕하세요, 에어컨/배관에 문제가 있어 오늘 오후나 내일 오전 수리 기사님 방문 가능할까요? 방문 전 위챗으로 연락 부탁드립니다.",
                de: "Hallo, Klimaanlage/Abfluss ist defekt. Kann heute Nachmittag oder morgen früh ein Techniker kommen? Bitte vorher per WeChat schreiben."
            )
        ),
        // Landlord Communication
        LioLivingMessageTemplate(
            id: "landlord.rent.paid",
            category: .landlord,
            title: LioLivingCopy(
                en: "Confirm rent transfer sent politely",
                zh: "已转房租礼貌通知房东查收",
                fr: "Confirmer l’envoi du loyer au bailleur",
                ja: "家賃振込完了の丁寧な連絡",
                ru: "Вежливо сообщить хозяину об оплате аренды",
                es: "Confirmar al propietario la transferencia de renta",
                ko: "월세 송금 완료 정중한 안내",
                de: "Mietüberweisung höflich bestätigen"
            ),
            scenario: LioLivingCopy(
                en: "Send right after transferring monthly or quarterly rent along with your screenshot.",
                zh: "转账完当期房租并附截图发给房东时使用。",
                fr: "À envoyer avec la capture juste après le virement du loyer.",
                ja: "家賃振込直後にスクリーンショットと一緒に送信。",
                ru: "Отправьте вместе со скриншотом сразу после перевода аренды.",
                es: "Envíalo junto a la captura justo tras transferir la renta.",
                ko: "월세 이체 직후 캡처 이미지와 함께 집주인에게 전송.",
                de: "Direkt nach der Überweisung zusammen mit dem Screenshot senden."
            ),
            chineseReply: "房东您好，本期房租已经转账给您，附转账截图，麻烦您查收确认一下。祝您生活愉快！",
            brightFaceMainZH: "本期房租已转账，请您查收确认。",
            brightFaceDetailsZH: ["如有任何问题随时微信告诉我。"],
            gloss: LioLivingCopy(
                en: "Hello landlord, I've transferred this period's rent and attached the screenshot. Please check when convenient. Wish you a lovely week!",
                zh: "房东您好，本期房租已经转账给您，附转账截图，麻烦您查收确认一下。祝您生活愉快！",
                fr: "Bonjour, le loyer de cette période a été viré (capture ci-jointe). Merci de confirmer bonne réception !",
                ja: "大家様、今期分の家賃を振り込みました（画面を添付します）。ご確認をお願いいたします！",
                ru: "Здравствуйте! Оплата аренды за этот период отправлена, скриншот прилагаю. Подтвердите, пожалуйста, получение!",
                es: "Hola, ya transferí la renta de este periodo y adjunto captura. Por favor confírmame cuando la veas. ¡Buen día!",
                ko: "집주인님 안녕하세요, 이번 기간 월세를 송금하고 이체 내역을 첨부합니다. 확인 부탁드립니다!",
                de: "Hallo, die Miete für diesen Zeitraum ist überwiesen (Screenshot anbei). Bitte kurz bestätigen. Eine schöne Woche!"
            )
        ),
        LioLivingMessageTemplate(
            id: "landlord.appliance.repair",
            category: .landlord,
            title: LioLivingCopy(
                en: "Report appliance breakdown to landlord",
                zh: "向房东报修自然损坏的家电",
                fr: "Signaler une panne d’appareil au bailleur",
                ja: "大家さんに家電故障を相談",
                ru: "Сообщить хозяину о поломке техники",
                es: "Avisar al propietario de un aparato averiado",
                ko: "집주인에게 가전 고장 수리 요청",
                de: "Defektes Gerät beim Vermieter melden"
            ),
            scenario: LioLivingCopy(
                en: "Polite message when a fridge, washing machine, or AC stops working from normal use.",
                zh: "冰箱、洗衣机或空调正常使用出现故障时礼貌沟通维修。",
                fr: "Message courtois si frigo, lave-linge ou clim tombe en panne.",
                ja: "冷蔵庫・洗濯機・エアコンが通常使用で故障した時の丁寧な連絡。",
                ru: "Вежливое сообщение при поломке холодильника, стиральной машины или кондиционера.",
                es: "Mensaje cortés cuando falla nevera, lavadora o aire acondicionado.",
                ko: "냉장고·세탁기·에어컨이 정상 사용 중 고장 났을 때 정중한 메시지.",
                de: "Höfliche Nachricht bei Ausfall von Kühlschrank, Waschmaschine oder Klimaanlage."
            ),
            chineseReply: "房东您好，家里的洗衣机/空调正常使用中突然不工作了，我拍了小视频发您看看。麻烦您联系售后或师傅维修一下，我可以在家配合开门，谢谢！",
            brightFaceMainZH: "家里的家电正常使用中出现故障，麻烦安排维修。",
            brightFaceDetailsZH: ["我拍了故障视频，师傅上门时我可以配合开门。"],
            gloss: LioLivingCopy(
                en: "Hello landlord, the washing machine/AC stopped working during normal use (short video attached). Could you arrange a repair technician? I can be home to let them in. Thanks!",
                zh: "房东您好，家里的洗衣机/空调正常使用中突然不工作了，我拍了小视频发您看看。麻烦您联系售后或师傅维修一下，我可以在家配合开门，谢谢！",
                fr: "Bonjour, le lave-linge / la clim ne fonctionne plus malgré un usage normal (vidéo jointe). Pouvez-vous faire intervenir un réparateur ? Je serai là pour ouvrir. Merci !",
                ja: "大家様、洗濯機・エアコンが通常使用中に動かなくなりました（動画を添付します）。修理手配をお願いできますか？在宅して開錠できます。",
                ru: "Здравствуйте! Стиральная машина/кондиционер перестали работать при обычном использовании (видео приложил). Вызовите, пожалуйста, мастера, я открою дверь. Спасибо!",
                es: "Hola, la lavadora o el aire dejó de funcionar con uso normal (adjunto vídeo). ¿Podría avisar al técnico? Puedo abrir en casa. ¡Gracias!",
                ko: "집주인님 안녕하세요, 세탁기/에어컨이 정상 사용 중 갑자기 작동하지 않아 영상을 보냅니다. 수리 접수 부탁드리며 기사님 방문 시 문 열어드리겠습니다!",
                de: "Hallo, Waschmaschine/Klimaanlage funktioniert bei normaler Nutzung nicht mehr (Video anbei). Könnten Sie einen Techniker bestellen? Ich bin zum Öffnen da. Danke!"
            )
        ),
        LioLivingMessageTemplate(
            id: "landlord.registration.renew",
            category: .landlord,
            title: LioLivingCopy(
                en: "Ask landlord for registration update after passport/visa renewal",
                zh: "换发护照或续签后请房东协助更新住宿登记",
                fr: "Mise à jour police après renouvellement de visa",
                ja: "ビザ・パスポート更新後の宿泊登録更新を依頼",
                ru: "Обновление регистрации после продления визы/паспорта",
                es: "Actualizar registro policial tras renovar visado o pasaporte",
                ko: "비자·여권 갱신 후 숙박 등록 업데이트 요청",
                de: "Polizeimeldung nach Pass-/Visum-Verlängerung aktualisieren"
            ),
            scenario: LioLivingCopy(
                en: "Remember: after renewing your residence permit or passport, you must re-register within 24h.",
                zh: "提示：每次续签居留许可或换新护照后，同样需在 24 小时内更新派出所住宿登记。",
                fr: "Rappel : après chaque renouvellement de permis ou passeport, il faut mettre à jour la déclaration sous 24 h.",
                ja: "重要：居留許可やパスポート更新後も24時間以内の宿泊登録更新が必要です。",
                ru: "Важно: после продления ВНЖ или смены паспорта регистрацию нужно обновить в течение 24 часов.",
                es: "Recuerda: tras renovar pasaporte o permiso de residencia debes actualizar el registro en 24 h.",
                ko: "중요: 거류허가 연장이나 여권 재발급 후에도 24시간 내에 숙박 등록을 갱신해야 합니다.",
                de: "Wichtig: Nach jeder Pass- oder Aufenthaltstitel-Verlängerung muss die Polizeimeldung binnen 24 Std. aktualisiert werden."
            ),
            chineseReply: "房东您好，我刚办完新的居留许可/新护照，按规定需要更新一次《临时住宿登记表》。如果线上需要您点一下确认，麻烦您顺手帮忙通过一下，非常感谢！",
            brightFaceMainZH: "我刚续签了居留许可，需要更新《临时住宿登记表》。",
            brightFaceDetailsZH: ["若公安小程序发来确认提示，麻烦您帮忙点一下通过。"],
            gloss: LioLivingCopy(
                en: "Hello landlord, I just renewed my residence permit/passport and must update my police registration slip. If the mini-program sends a confirmation prompt, could you kindly tap approve? Many thanks!",
                zh: "房东您好，我刚办完新的居留许可/新护照，按规定需要更新一次《临时住宿登记表》。如果线上需要您点一下确认，麻烦您顺手帮忙通过一下，非常感谢！",
                fr: "Bonjour, je viens de renouveler mon permis/passeport et dois actualiser mon enregistrement. Si le mini-programme demande votre validation, merci de confirmer !",
                ja: "大家様、新しい居留許可・パスポートを取得したため宿泊登録の更新が必要です。オンライン確認通知が届きましたら承認をお願いします！",
                ru: "Здравствуйте! Я продлил(а) ВНЖ/паспорт и нужно обновить регистрацию. Если в мини-программе придёт запрос, нажмите, пожалуйста, подтверждение. Спасибо!",
                es: "Hola, acabo de renovar mi permiso/pasaporte y debo actualizar el registro policial. Si el miniprograma pide confirmación, ¿podría aprobarlo? ¡Gracias!",
                ko: "집주인님 안녕하세요, 새 거류허가/여권을 발급받아 임시 숙박 등록 갱신이 필요합니다. 미니프로그램 확인 알림이 오면 승인 부탁드립니다!",
                de: "Hallo, ich habe meinen Aufenthaltstitel/Pass verlängert und muss die Polizeimeldung aktualisieren. Falls eine Bestätigung im Miniprogramm erscheint, bitte kurz freigeben. Danke!"
            )
        ),
        // Courier & Food Drop-Off
        LioLivingMessageTemplate(
            id: "courier.food.gate",
            category: .courier,
            title: LioLivingCopy(
                en: "Food rider: leave at compound gate shelf",
                zh: "外卖请放小区门口外卖架",
                fr: "Livreur repas : laisser sur l’étagère du portail",
                ja: "フード配達：門の専用棚に置いてください",
                ru: "Курьеру еды: оставьте на полке у ворот",
                es: "Repartidor de comida: dejar en la estantería de la entrada",
                ko: "배달 기사님: 단지 입구 배달 선반에 놓아주세요",
                de: "Essenskurier: am Regal am Eingangstor abstellen"
            ),
            scenario: LioLivingCopy(
                en: "When your compound restricts e-bikes from entering and uses a gate drop-off rack.",
                zh: "小区禁骑手入内、设有门口外卖柜或外卖架时回复。",
                fr: "Si la résidence interdit l’entrée aux scooters et utilise une étagère au portail.",
                ja: "バイク進入禁止のマンションで正門の受け取り棚を使う時。",
                ru: "Если курьеров не пускают во двор и еду оставляют у ворот.",
                es: "Cuando el complejo no deja pasar motos y usa estantería en la puerta.",
                ko: "오토바이 출입 제한 단지에서 정문 배달 선반을 이용할 때.",
                de: "Wenn Roller nicht in die Anlage dürfen und es ein Abholregal am Tor gibt."
            ),
            chineseReply: "骑手您好，辛苦把餐放在小区正门外卖架/外卖柜就好，放好发个消息，我马上下楼拿，谢谢！",
            brightFaceMainZH: "麻烦把餐放在小区正门外卖架/外卖柜。",
            brightFaceDetailsZH: ["放好发消息给我，我马上下楼取。"],
            gloss: LioLivingCopy(
                en: "Hello rider, please leave the meal on the rack/locker at the main compound gate and send a message — I'll come right down. Thanks!",
                zh: "骑手您好，辛苦把餐放在小区正门外卖架/外卖柜就好，放好发个消息，我马上下楼拿，谢谢！",
                fr: "Bonjour, merci de déposer la commande sur l’étagère ou le casier à l’entrée principale et de m’envoyer un message. Je descends tout de suite !",
                ja: "配達員様、正門の専用棚またはロッカーに置いてメッセージをお願いします。すぐ取りに行きます、ありがとう！",
                ru: "Здравствуйте! Оставьте, пожалуйста, заказ на полке/в шкафчике у главного входа и напишите — я сразу спущусь. Спасибо!",
                es: "Hola, deja el pedido en la estantería o taquilla de la puerta principal y avísame por mensaje; bajo enseguida. ¡Gracias!",
                ko: "기사님 안녕하세요, 정문 배달 선반이나 보관함에 두고 메시지 주시면 바로 내려갈게요. 감사합니다!",
                de: "Hallo, bitte stellen Sie das Essen ins Regal/Fach am Haupteingang und schreiben kurz — ich komme sofort runter. Danke!"
            )
        ),
        LioLivingMessageTemplate(
            id: "courier.send.text.instead",
            category: .courier,
            title: LioLivingCopy(
                en: "Polite reply to missed Chinese courier call",
                zh: "未接中文快递电话高情商文字回复",
                fr: "Répondre par texte à un appel manqué du coursier",
                ja: "中国語不在着信への丁寧なテキスト返信",
                ru: "Ответ текстом на пропущенный звонок курьера",
                es: "Responder por texto a una llamada perdida",
                ko: "부재중 중국어 전화에 정중한 문자 답장",
                de: "Höfliche Textantwort auf verpassten Anruf"
            ),
            scenario: LioLivingCopy(
                en: "Send via SMS/WeChat right after missing or struggling with a fast Chinese courier call.",
                zh: "刚挂断或没听清快递员/外卖员中文电话时立刻发短信或微信。",
                fr: "À envoyer par SMS/WeChat juste après un appel en chinois trop rapide.",
                ja: "早口の中国語電話が聞き取れなかった直後のSMS/WeChat返信。",
                ru: "Отправьте в SMS/WeChat сразу после пропущенного или непонятного звонка.",
                es: "Envíalo por SMS/WeChat tras no entender una llamada rápida en chino.",
                ko: "빠른 중국어 전화를 못 알아들었거나 놓친 직후 문자/위챗 답장.",
                de: "Per SMS/WeChat direkt nach einem schwer verständlichen Anruf senden."
            ),
            chineseReply: "师傅您好，不好意思刚没听清您的中文电话。麻烦直接发文字消息告诉我，我用翻译回复您！如果是包裹放丰巢或门口都可以，谢谢您！",
            brightFaceMainZH: "刚没听清电话，请发文字消息联系我。",
            brightFaceDetailsZH: ["包裹放丰巢柜、驿站或我家门口都可以。"],
            gloss: LioLivingCopy(
                en: "Hello, sorry I couldn't follow your Chinese call just now. Please text me so I can translate! If it's a parcel, Fengchao locker or my doorstep is great. Thanks!",
                zh: "师傅您好，不好意思刚没听清您的中文电话。麻烦直接发文字消息告诉我，我用翻译回复您！如果是包裹放丰巢或门口都可以，谢谢您！",
                fr: "Bonjour, désolé de ne pas avoir compris votre appel en chinois. Écrivez-moi par texte ! Pour un colis, casier Fengchao ou devant ma porte, merci !",
                ja: "こんにちは、先ほどの中国語のお電話が聞き取れずすみません。テキストでご連絡ください！荷物はロッカーか玄関前で大丈夫です。",
                ru: "Здравствуйте, извините, не разобрал(а) китайскую речь по телефону. Напишите текстом! Посылку можно в Fengchao или у двери. Спасибо!",
                es: "Hola, perdón por no entender bien la llamada en chino. ¡Escríbeme por texto! Si es paquete, taquilla Fengchao o mi puerta va genial. ¡Gracias!",
                ko: "기사님 안녕하세요, 방금 중국어 전화를 잘 못 알아들어 죄송합니다. 문자로 보내 주시면 번역해서 답장할게요! 택배는 펑차오나 문 앞 모두 괜찮습니다.",
                de: "Hallo, entschuldigen Sie, ich konnte den Anruf auf Chinesisch nicht verstehen. Bitte schreiben Sie kurz! Ein Paket gern ins Fengchao-Fach oder vor die Tür. Danke!"
            )
        ),
        LioLivingMessageTemplate(
            id: "courier.water.gallon",
            category: .courier,
            title: LioLivingCopy(
                en: "Drinking water bottle exchange at door",
                zh: "桶装饮用水放门口换空桶",
                fr: "Échange de bonbonne d’eau devant la porte",
                ja: "飲料水ボトルの玄関先交換",
                ru: "Обмен бутыли питьевой воды у двери",
                es: "Cambio de garrafa de agua en la puerta",
                ko: "생수통 문 앞 빈 통 교환 요청",
                de: "Trinkwasser-Kanister an der Tür tauschen"
            ),
            scenario: LioLivingCopy(
                en: "Everyday China life essential when ordering 18.9L drinking water jugs.",
                zh: "日常订购桶装饮用水、把空桶放门口无接触换水时使用。",
                fr: "Pratique quotidienne en Chine pour échanger les bonbonnes d’eau de 18,9 L.",
                ja: "中国の定番・18.9L飲料水ボトルの非対面交換に。",
                ru: "Повседневный обмен 18,9-литровых бутылей воды у двери.",
                es: "Muy común en China al pedir garrafas de agua de 18,9 L.",
                ko: "중국 생활 필수 18.9L 생수통 비대면 문 앞 교환 시.",
                de: "Alltagshelfer in China beim Tausch von 18,9-L-Trinkwasserkanistern."
            ),
            chineseReply: "师傅您好，空水桶我已经放在门外了，麻烦您把新水放门口并带走空桶，辛苦您了，谢谢！",
            brightFaceMainZH: "空水桶已放门外，请放新水并带走空桶。",
            brightFaceDetailsZH: ["放好发消息告诉我即可。"],
            gloss: LioLivingCopy(
                en: "Hello, I've placed the empty water jug outside my door. Please leave the new bottle there and take the empty one. Thanks for your hard work!",
                zh: "师傅您好，空水桶我已经放在门外了，麻烦您把新水放门口并带走空桶，辛苦您了，谢谢！",
                fr: "Bonjour, la bonbonne vide est devant ma porte. Merci d’y laisser la pleine et de reprendre la vide !",
                ja: "こんにちは、空ボトルは玄関の外に出してあります。新しい水を置いて空ボトルを回収してください。ありがとうございます！",
                ru: "Здравствуйте! Пустую бутыль уже выставил(а) за дверь. Оставьте, пожалуйста, полную и заберите пустую. Спасибо!",
                es: "Hola, ya dejé la garrafa vacía fuera de la puerta. Deja la nueva allí y llévate la vacía. ¡Muchas gracias!",
                ko: "기사님 안녕하세요, 빈 물통을 문 밖에 내놓았습니다. 새 물통을 두시고 빈 통을 가져가 주세요. 감사합니다!",
                de: "Hallo, der leere Wasserkanister steht vor der Tür. Bitte den neuen hinstellen und den leeren mitnehmen. Vielen Dank!"
            )
        ),
    ]
}
