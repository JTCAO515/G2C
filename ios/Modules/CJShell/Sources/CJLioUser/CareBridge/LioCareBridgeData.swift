import Foundation

/// Authoritative offline 8-language catalog for `#B02 China Care & Wellness Bridge`.
/// Strictly non-clinical administrative navigation only: public Grade-A Tertiary windows (`officialOnly: true`,
/// `partnerLinks: false`, 0% commission), `GB/T 47801-2026` 12 positive vs. 7 negative rules, GOP & checkup prep,
/// 120/12320/12345/12315 triage, and 4 BrightFace pure Simplified Chinese front-desk ShowCards.
public enum LioCareBridgeData {
    // MARK: - Entry & Section Chrome

    public static let entryTitle = LioCareCopy(
        en: "Hospital & Care Guide",
        zh: "涉外就医行政导航",
        fr: "Guide Hôpital & Soins",
        ja: "公立病院・窓口案内",
        ru: "Гид по госбольницам",
        es: "Guía de Hospitales",
        ko: "공립병원·접수 가이드",
        de: "Klinik- & Wegweiser"
    )

    public static let entrySubtitle = LioCareCopy(
        en: "Public 3A desks, GOP & 120",
        zh: "公立三甲国际部·商保·陪诊边界",
        fr: "Hôpitaux 3A, GOP & 120",
        ja: "三甲国際部・GOP・120番",
        ru: "Госбольницы 3A, GOP и 120",
        es: "Hospitales 3A, GOP y 120",
        ko: "삼갑 국제부·GOP·120",
        de: "3A-Kliniken, GOP & 120"
    )

    public static let nonClinicalDisclaimer = LioCareCopy(
        en: "Administrative navigation only — strictly non-clinical. Zero diagnosis, clinical advice, medication or dosage guidance, or therapeutic claims. In any emergency, dial 120 immediately.",
        zh: "严正非临床免责声明：本工具仅提供公立三甲医院行政建档、公开挂号窗口、国际商保直付清单与陪诊行政边界导航，绝不提供任何临床诊断、诊疗意见、用药剂量建议或疗效宣称。突发急症请立即拨打 120。",
        fr: "Navigation administrative strictement non clinique : aucun diagnostic, aucun avis médical, aucun conseil sur les médicaments ou dosages et aucune promesse thérapeutique. En urgence, appelez le 120.",
        ja: "非臨床の行政・窓口ナビゲーション専用です。診断、臨床助言、服薬や用量の案内、効能の保証は一切行いません。緊急時は直ちに120番へ通報してください。",
        ru: "Только строго неклиническая административная навигация: без диагнозов, клинических советов, лекарств, дозировок и обещаний эффекта. В экстренной ситуации сразу звоните 120.",
        es: "Navegación administrativa estrictamente no clínica: cero diagnósticos, cero consejos clínicos, cero pautas de medicamentos o dosis y cero afirmaciones terapéuticas. En urgencias llama al 120.",
        ko: "엄격한 비임상 행정·접수 내비게이션 전용입니다. 진단, 임상 조언, 복약·용량 안내 및 치료 효능 주장을 일절 제공하지 않습니다. 응급 상황에는 즉시 120에 전화하세요.",
        de: "Ausschließlich streng nicht-klinische Verwaltungs- und Wegweiser-Hilfe: keine Diagnose, keine medizinische Beratung, keine Medikamenten- oder Dosierhinweise und keine Heilversprechen. Im Notfall sofort 120 wählen."
    )

    public static let adr0018Badge = LioCareCopy(
        en: "Official Public 3A Only · 0% Commission",
        zh: "仅收录公立三甲官方窗口 · 零佣金",
        fr: "Public 3A officiel · 0 % commission",
        ja: "公立三甲公式窓口のみ・紹介料 0%",
        ru: "Только госбольницы 3A · 0% комиссии",
        es: "Solo público 3A oficial · 0 % comisión",
        ko: "공립 삼갑 공식 창구 전용 · 수수료 0%",
        de: "Nur staatliche 3A-Kliniken · 0 % Provision"
    )

    public static let adr0018Notice = LioCareCopy(
        en: "ADR-0018 Public Neutrality: Verified official public Grade-A Tertiary hospital windows only. Zero private clinics, zero partner links, and zero paid escort ads.",
        zh: "ADR-0018 公立中立准则：仅收录官方公开的公立三甲医院国际部与特需窗口，零商业外链、零转诊返佣，严禁私立诊所或付费陪诊商单。",
        fr: "Neutralité ADR-0018 : guichets officiels d’hôpitaux publics tertiaires uniquement. Zéro lien partenaire, zéro commission, zéro clinique privée ni accompagnant payant.",
        ja: "ADR-0018 公立中立基準：検証済みの公立三甲病院の公式国際窓口のみを掲載。提携リンク・紹介料・民間クリニックや有料付添業者の宣伝は一切ありません。",
        ru: "Нейтральность ADR-0018: только официальные окна госбольниц 3A. Без партнёрских ссылок, без комиссий, без рекламы частных клиник и платных посредников.",
        es: "Neutralidad ADR-0018: únicamente ventanillas oficiales de hospitales públicos terciarios. Cero enlaces de socios, cero comisiones y cero anuncios privados.",
        ko: "ADR-0018 공공 중립 기준: 검증된 공립 삼갑 병원 공식 창구만 수록합니다. 제휴 링크·수수료·민간 병원 및 유료 동행 광고를 일절 배제합니다.",
        de: "ADR-0018 Öffentliche Neutralität: Nur offizielle Schalter staatlicher 3A-Kliniken. Keine Partnerlinks, keine Provisionen, keine Privatklinik- oder Vermittlerwerbung."
    )

    public static let zeroPiiNotice = LioCareCopy(
        en: "Offline zero-PII tool: checklist ticks stay in temporary memory on this screen only and are never uploaded or saved to shared storage.",
        zh: "离线零隐私上传工具：清单勾选仅保留在本页临时内存中，绝不上传服务器，也不写入全局共享存储。",
        fr: "Outil hors ligne zéro donnée personnelle : vos coches restent uniquement en mémoire temporaire sur cet écran et ne sont jamais envoyées.",
        ja: "オフライン・個人情報ゼロ設計：チェック状態はこの画面の一時メモリのみに保持され、外部送信や共有保存は一切行いません。",
        ru: "Офлайн-инструмент без персональных данных: отметки хранятся только во временной памяти этого экрана и никуда не отправляются.",
        es: "Herramienta sin conexión y cero datos personales: las casillas permanecen solo en memoria temporal de esta pantalla y nunca se suben.",
        ko: "오프라인 무개인정보 도구: 체크 표시는 이 화면의 임시 메모리에만 유지되며 서버 전송이나 공용 저장소에 기록되지 않습니다.",
        de: "Offline-Tool ohne personenbezogene Daten: Haken bleiben nur flüchtig im Arbeitsspeicher dieser Ansicht und werden niemals hochgeladen."
    )

    public static let peizhenHeader = LioCareCopy(
        en: "GB/T 47801-2026 (effective 2026-11-01): Commercial medical escorts must operate through legally registered institutions — never informal freelance transfers — with written contracts, transparent fees, valid health certificates, and strict privacy protection.",
        zh: "国家标准 GB/T 47801-2026（2026-11-01 实施）：商业陪诊提供方必须为依法登记的正规机构（严禁零散个人私下接单），须签书面合同、明码标价、人员持有效健康证并严格保护隐私。",
        fr: "GB/T 47801-2026 (en vigueur le 01/11/2026) : les accompagnants commerciaux doivent dépendre d’organismes légalement enregistrés (jamais de particuliers informels), avec contrat écrit, tarifs clairs et certificat sanitaire.",
        ja: "国家標準 GB/T 47801-2026（2026-11-01施行）：商業付添サービスは個人ではなく登記済みの正規機関に限定され、書面契約・明朗会計・有効な健康証・個人情報保護が求められます。",
        ru: "GB/T 47801-2026 (с 01.11.2026): сопровождающие должны работать через официально зарегистрированные организации (не частные переводы), с письменным договором, прозрачными ценами и медкнижкой.",
        es: "GB/T 47801-2026 (vigente desde 01/11/2026): el acompañamiento comercial debe brindarse mediante instituciones registradas (nunca particulares informales), con contrato escrito, precios claros y privacidad.",
        ko: "국가표준 GB/T 47801-2026(2026-11-01 시행): 상업 동행 서비스는 개인이 아닌 정식 등록 기관만 운영하며 서면 계약, 투명 요금, 유효 건강증 및 개인정보 보호가 필수입니다.",
        de: "GB/T 47801-2026 (ab 01.11.2026): Kommerzielle Klinikbegleitung darf nur durch registrierte Träger erfolgen (keine informellen Einzelpersonen) — mit schriftlichem Vertrag, klaren Preisen und Datenschutz."
    )

    // MARK: - 6 Cities / 8 Official Public Grade-A Tertiary Hospital Windows

    public static let hospitals: [LioCareHospitalWindow] = [
        LioCareHospitalWindow(
            id: "beijing-pumch-ims",
            city: .beijing,
            nameZH: "北京协和医院国际医疗部（东单院区）",
            name: LioCareCopy(
                en: "Peking Union Medical College Hospital (PUMCH) — IMS",
                zh: "北京协和医院国际医疗部（东单院区）",
                fr: "Hôpital Peking Union (PUMCH) — IMS",
                ja: "北京協和医院 国際医療部（東単院区）",
                ru: "Больница Peking Union (PUMCH) — IMS",
                es: "Hospital Peking Union (PUMCH) — IMS",
                ko: "베이징 셰허병원 국제의료부 (둥단 본원)",
                de: "Peking Union Hospital (PUMCH) — IMS"
            ),
            addressZH: "北京市东城区帅府园1号（东单院区国际医疗部）",
            addressEN: "No. 1 Shuaifuyuan, Dongcheng District, Beijing",
            phones: ["010-69156698", "010-69156699", "010-69156114"],
            officialEmail: nil,
            officialURL: "https://ims.pumch.cn/index.html",
            englishDeskAvailable: true,
            directBillingDesk: true,
            bookingNote: LioCareCopy(
                en: "Book via ims.pumch.cn, official PUMCH bilingual app/WeChat, Beijing Jingtong 114 English pilot, or 010-69156698 / 010-69156699. Bring valid physical passport.",
                zh: "通过 ims.pumch.cn、北京协和医院官方中英文 APP/小程序、北京“京通”114 英文试点或专线 010-69156698 / 010-69156699 实名预约，就诊须带有效护照实体本。",
                fr: "Réservez via ims.pumch.cn, l’application officielle bilingue PUMCH, Beijing 114 (Jingtong) ou le 010-69156698 / 010-69156699 avec votre passeport.",
                ja: "ims.pumch.cn、公式二言語アプリ、北京「京通」114英語窓口、または 010-69156698 / 010-69156699 で実名予約。有効パスポート実物必携。",
                ru: "Запись через ims.pumch.cn, официальное двуязычное приложение PUMCH, портал Пекина 114 или по тел. 010-69156698 / 010-69156699 с паспортом.",
                es: "Reserva en ims.pumch.cn, la app oficial bilingüe de PUMCH, Beijing 114 (Jingtong) o al 010-69156698 / 010-69156699 con pasaporte vigente.",
                ko: "ims.pumch.cn, 공식 중영문 앱/위챗, 베이징 114 영문 파일럿 또는 010-69156698 / 010-69156699로 실명 예약하세요. 유효 여권 실물 지참.",
                de: "Buchung über ims.pumch.cn, offizielle PUMCH-App, Peking-114-Pilot oder telefonisch unter 010-69156698 / 010-69156699 mit gültigem Reisepass."
            ),
            gopNote: LioCareCopy(
                en: "Dedicated commercial insurance direct-billing desk on-site. Confirm active network & GOP pre-authorization before visit (excluded from China domestic basic medicare).",
                zh: "院内设有商业医疗保险直付专窗，赴院前请向保司与院方双重确认当期合作名单及担保函（GOP）；不纳入国内基本医保。",
                fr: "Guichet de facturation directe d’assurance internationale sur place ; confirmez réseau actif et lettre GOP avant la visite (hors assurance de base chinoise).",
                ja: "商業医療保険の直接決済専用窓口あり。来院前に保険会社と病院双方へ提携状況とGOP要否を確認（中国基本医保対象外）。",
                ru: "Есть окно прямого расчёта по международной страховке; заранее подтвердите сеть и гарантийное письмо GOP (базовая страховка КНР не действует).",
                es: "Ventanilla de facturación directa de seguro internacional; confirma red vigente y carta GOP antes de acudir (excluido del seguro básico chino).",
                ko: "국제 상업보험 직불 전용 창구 운영. 방문 전 보험사·병원에 제휴 여부와 GOP 사전승인을 확인하세요(중국 기본의료보험 제외).",
                de: "Eigener Schalter für internationale Direktabrechnung vorhanden; Netzwerk und GOP-Kostenübernahme vorab klären (keine chinesische Grundversicherung)."
            ),
            warning: LioCareCopy(
                en: "Confirm Dongdan (No. 1 Shuaifuyuan) vs. Xidan campus on your confirmation slip; decline all unofficial scalpers.",
                zh: "出行前核对预约单标注的东单院区（帅府园1号）或西单院区，严禁通过非官方“号贩子”购号。",
                fr: "Vérifiez le campus (Dongdan ou Xidan) sur votre confirmation ; refusez tout revendeur non officiel.",
                ja: "予約票で東単院区（帥府園1号）か西単院区かを必ず確認し、非公式の仲介・ダフ屋は利用しないでください。",
                ru: "Сверьте кампус (Дундань или Сидань) в подтверждении записи и отказывайтесь от перекупщиков.",
                es: "Comprueba en tu confirmación si es campus Dongdan o Xidan y rechaza intermediarios no oficiales.",
                ko: "예약 확인서에서 둥단 본원(솨이푸위안 1호)인지 시단 분원인지 확인하고 비공식 브로커를 거절하세요.",
                de: "Auf der Bestätigung Dongdan- vs. Xidan-Campus prüfen und inoffizielle Vermittler ablehnen."
            )
        ),
        LioCareHospitalWindow(
            id: "shanghai-huashan-imc",
            city: .shanghai,
            nameZH: "复旦大学附属华山医院国际医疗中心",
            name: LioCareCopy(
                en: "Huashan Hospital (Fudan) — International Medical Center",
                zh: "复旦大学附属华山医院国际医疗中心（静安总院）",
                fr: "Hôpital Huashan (Fudan) — Centre Médical International",
                ja: "復旦大学付属華山医院 国際医療センター（静安本院）",
                ru: "Больница Хуашань (Фудань) — Международный центр",
                es: "Hospital Huashan (Fudan) — Centro Médico Internacional",
                ko: "푸단대 부속 화산병원 국제의료센터 (징안 본원)",
                de: "Huashan-Krankenhaus (Fudan) — Internationales Zentrum"
            ),
            addressZH: "上海市静安区乌鲁木齐中路12号1号楼8层",
            addressEN: "8F, Building 1, No. 12 Middle Wulumuqi Rd, Jing'an, Shanghai",
            phones: ["021-62483986", "021-52889998"],
            officialEmail: "hwmc@huashan.org.cn",
            officialURL: "https://www.huashan.org.cn/",
            englishDeskAvailable: true,
            directBillingDesk: true,
            bookingNote: LioCareCopy(
                en: "Workdays 08:00–17:00 via 021-62483986 / 021-52889998 or hwmc@huashan.org.cn. Lead drafter of Shanghai DB31/T 1487-2024.",
                zh: "工作日 08:00–17:00 致电 021-62483986 / 021-52889998 或邮件 hwmc@huashan.org.cn 预约；系上海地方标准 DB31/T 1487-2024 牵头单位。",
                fr: "Jours ouvrés 08h00–17h00 au 021-62483986 / 021-52889998 ou hwmc@huashan.org.cn (norme DB31/T 1487-2024).",
                ja: "平日 08:00–17:00 に 021-62483986 / 021-52889998 または hwmc@huashan.org.cn へ予約（上海基準 DB31/T 1487-2024 主導）。",
                ru: "По будням 08:00–17:00 по тел. 021-62483986 / 021-52889998 или hwmc@huashan.org.cn (стандарт DB31/T 1487-2024).",
                es: "Días laborables 08:00–17:00 en 021-62483986 / 021-52889998 o hwmc@huashan.org.cn (norma DB31/T 1487-2024).",
                ko: "평일 08:00–17:00 전화 021-62483986 / 021-52889998 또는 hwmc@huashan.org.cn 예약(상하이 표준 DB31/T 1487-2024 주도).",
                de: "Werktags 08:00–17:00 unter 021-62483986 / 021-52889998 oder hwmc@huashan.org.cn (Standard DB31/T 1487-2024)."
            ),
            gopNote: LioCareCopy(
                en: "Commercial insurance direct-billing desk on-site; verify active insurer network and GOP requirement by phone or email beforehand.",
                zh: "设有商业保险直付窗口，因合作保司名录动态调整，赴院前请致电或邮件确认直付资格与 GOP 要求。",
                fr: "Guichet de tiers payant international sur place ; confirmez la liste actualisée des assureurs et la GOP par téléphone ou e-mail.",
                ja: "商業保険の直接決済窓口あり。提携保険会社は変動するため、来院前に電話・メールで対象とGOP要否を確認してください。",
                ru: "Есть окно прямого расчёта со страховыми; заранее уточните список страховщиков и GOP по телефону или почте.",
                es: "Ventanilla de pago directo internacional; confirma el listado vigente de aseguradoras y la GOP antes de llegar.",
                ko: "국제 상업보험 직불 창구 운영. 제휴 목록은 수시 변동되므로 방문 전 전화·이메일로 직불과 GOP를 확인하세요.",
                de: "Direktabrechnungsschalter vorhanden; aktuelle Versicherungsliste und GOP-Pflicht vorab per Telefon oder E-Mail klären."
            ),
            warning: LioCareCopy(
                en: "Huashan operates Jing'an main and Pudong campuses; confirm your exact campus before taking a taxi.",
                zh: "华山医院分静安总院与浦东等分院，打车前务必核对预约单注明的具体院区。",
                fr: "Huashan dispose de plusieurs campus (Jing’an, Pudong) ; vérifiez l’adresse exacte avant de partir.",
                ja: "華山医院は静安本院・浦東など複数院区があるため、移動前に予約票の院区を必ず確認してください。",
                ru: "У больницы несколько корпусов (Цзинъань, Пудун); уточните нужный кампус до поездки.",
                es: "Huashan tiene varios campus (Jing’an, Pudong); verifica la sede exacta antes de salir.",
                ko: "화산병원은 징안 본원과 푸둥 분원 등 여러 캠퍼스가 있으므로 이동 전 예약 캠퍼스를 확인하세요.",
                de: "Huashan betreibt mehrere Standorte (Jing’an, Pudong); genauen Campus vor der Anfahrt prüfen."
            )
        ),
        LioCareHospitalWindow(
            id: "shanghai-ruijin-imc",
            city: .shanghai,
            nameZH: "上海交通大学医学院附属瑞金医院国际医疗部",
            name: LioCareCopy(
                en: "Ruijin Hospital (SJTU) — International Medical Center",
                zh: "上海交通大学医学院附属瑞金医院国际医疗部",
                fr: "Hôpital Ruijin (SJTU) — Centre Médical International",
                ja: "上海交通大学医学院付属瑞金医院 国際医療部",
                ru: "Больница Жуйцзинь (SJTU) — Международный центр",
                es: "Hospital Ruijin (SJTU) — Centro Médico Internacional",
                ko: "상하이 자오퉁대 부속 루이진병원 국제의료부",
                de: "Ruijin-Krankenhaus (SJTU) — Internationales Zentrum"
            ),
            addressZH: "上海市黄浦区瑞金二路197号10号楼B1层及1层",
            addressEN: "B1F & 1F, Building 10, No. 197 Ruijin Rd No. 2, Huangpu, Shanghai",
            phones: ["021-64678970"],
            officialEmail: "vip@rjh.com.cn",
            officialURL: "https://www.rjh.com.cn/",
            englishDeskAvailable: true,
            directBillingDesk: true,
            bookingNote: LioCareCopy(
                en: "Open Mon–Sat 08:00–17:00 (phone booking 08:00–11:30, 13:30–16:30) at 021-64678970 or vip@rjh.com.cn.",
                zh: "周一至周六 08:00–17:00（电话预约 08:00–11:30、13:30–16:30），专线 021-64678970 或邮箱 vip@rjh.com.cn。",
                fr: "Lun–sam 08h00–17h00 (tél. 08h00–11h30, 13h30–16h30) au 021-64678970 ou vip@rjh.com.cn.",
                ja: "月〜土 08:00–17:00（電話受付 08:00–11:30、13:30–16:30）：021-64678970 または vip@rjh.com.cn。",
                ru: "Пн–Сб 08:00–17:00 (тел. 08:00–11:30, 13:30–16:30): 021-64678970 или vip@rjh.com.cn.",
                es: "Lun–Sáb 08:00–17:00 (tel. 08:00–11:30, 13:30–16:30): 021-64678970 o vip@rjh.com.cn.",
                ko: "월–토 08:00–17:00 (전화 08:00–11:30, 13:30–16:30) 021-64678970 또는 vip@rjh.com.cn.",
                de: "Mo–Sa 08:00–17:00 (Telefon 08:00–11:30, 13:30–16:30) unter 021-64678970 oder vip@rjh.com.cn."
            ),
            gopNote: LioCareCopy(
                en: "Direct commercial insurance desk available (domestic basic medicare excluded). Confirm active TPA/insurer network before check-in.",
                zh: "设有商业医疗保险直付专窗（不适用国内基本医保），报到前请确认当期合作保司与 TPA 直付资格。",
                fr: "Guichet d’assurance privée internationale disponible (hors assurance publique chinoise) ; vérifiez la prise en charge avant l’enregistrement.",
                ja: "商業医療保険の直接決済窓口あり（中国基本医保対象外）。来院前に提携TPA・保険会社の対象を確認してください。",
                ru: "Есть стойка прямого расчёта с международными страховщиками (вне базовой страховки КНР); уточните покрытие заранее.",
                es: "Ventanilla de pago directo internacional (sin seguro básico chino); confirma cobertura vigente antes del registro.",
                ko: "국제 상업보험 직불 데스크 운영(중국 기본의료보험 제외). 접수 전 제휴 보험사·TPA 적용 여부를 확인하세요.",
                de: "Schalter für internationale Direktabrechnung (ohne chinesische Grundversicherung); Deckung vorab beim Versicherer klären."
            ),
            warning: LioCareCopy(
                en: "Confirm Huangpu main campus (No. 197 Ruijin Rd No. 2) rather than suburban or Hainan branches.",
                zh: "预约时确认目的地为上海黄浦区瑞金二路197号主院区，勿与外区或海南分院混淆。",
                fr: "Confirmez bien le campus principal de Huangpu (197 Ruijin Rd No. 2) et non une antenne périphérique.",
                ja: "予約時は上海黄浦区の瑞金二路197号本院であることを確認し、他院区と混同しないでください。",
                ru: "Убедитесь, что запись оформлена в главный корпус Хуанпу (197 Ruijin Rd No. 2), а не в филиал.",
                es: "Confirma que tu cita es en la sede principal de Huangpu (197 Ruijin Rd No. 2) y no en una sucursal.",
                ko: "예약 시 상하이 황푸구 루이진2로 197호 본원인지 확인하고 외곽·하이난 분원과 혼동하지 마세요.",
                de: "Vorab bestätigen, dass der Termin am Hauptcampus Huangpu (197 Ruijin Rd No. 2) stattfindet."
            )
        ),
        LioCareHospitalWindow(
            id: "guangzhou-fahsysu-ims",
            city: .guangzhou,
            nameZH: "中山大学附属第一医院国际医疗部（中山一院）",
            name: LioCareCopy(
                en: "FAH-SYSU (Sun Yat-sen Univ.) — International Medical Services",
                zh: "中山大学附属第一医院国际医疗部（中山一院）",
                fr: "FAH-SYSU (Univ. Sun Yat-sen) — Services Internationaux",
                ja: "中山大学付属第一医院 国際医療部（越秀・南沙）",
                ru: "Первая клиника Сунь Ятсена (FAH-SYSU) — IMS",
                es: "Primer Hospital Univ. Sun Yat-sen (FAH-SYSU) — IMS",
                ko: "중산대 부속 제1병원 국제의료부 (웨슈·난사)",
                de: "Universitätsklinikum Sun Yat-sen (FAH-SYSU) — IMS"
            ),
            addressZH: "广东省广州市越秀区中山二路58号（南沙：横顺二路8号）",
            addressEN: "No. 58 Zhongshan Er Rd, Yuexiu, Guangzhou (Nansha: No. 8 Hengshun Er Rd)",
            phones: ["020-87332200", "020-87334605", "020-89998001"],
            officialEmail: nil,
            officialURL: "https://www.fahsysu.org.cn/",
            englishDeskAvailable: true,
            directBillingDesk: false,
            bookingNote: LioCareCopy(
                en: "Yuexiu Main: 020-87332200 ext. 8225 (IMS booking) / 8228 (reports) or 020-87334605 (checkups). Nansha IMC: 020-89998001. Portal: www.fahsysu.org.cn.",
                zh: "越秀本部拨 020-87332200 转 8225（国际部预约）/ 转 8228（报告）或体检专线 020-87334605；南沙院区拨 020-89998001；认准官网 www.fahsysu.org.cn。",
                fr: "Yuexiu : 020-87332200 poste 8225 (IMS) / 8228 (rapports) ou 020-87334605 (bilans). Nansha : 020-89998001. Site : www.fahsysu.org.cn.",
                ja: "越秀本院：020-87332200 内線8225（国際部予約）／8228（報告）または 020-87334605（健診）。南沙：020-89998001。公式：www.fahsysu.org.cn。",
                ru: "Юэсю: 020-87332200 доб. 8225 (запись) / 8228 (отчёты) или 020-87334605 (чекап). Наньша: 020-89998001. Сайт: www.fahsysu.org.cn.",
                es: "Yuexiu: 020-87332200 ext. 8225 (IMS) / 8228 (informes) o 020-87334605 (chequeos). Nansha: 020-89998001. Web: www.fahsysu.org.cn.",
                ko: "웨슈 본원: 020-87332200 내선 8225(국제부 예약) / 8228(보고서) 또는 020-87334605(검진). 난사: 020-89998001. 공식: www.fahsysu.org.cn.",
                de: "Yuexiu: 020-87332200 Durchwahl 8225 (IMS) / 8228 (Berichte) oder 020-87334605 (Checkup). Nansha: 020-89998001. Portal: www.fahsysu.org.cn."
            ),
            gopNote: LioCareCopy(
                en: "Direct-billing insurer roster is not published on the public summary page; confirm direct billing vs. pay-and-claim e-invoice by phone beforehand.",
                zh: "公开摘要页未列明最新直付保司清单，就诊前请致电分机确认直付支持或按电子票据事后理赔。",
                fr: "Liste des assureurs directs non publiée en ligne ; confirmez par téléphone avant la visite (ou prévoyez facture électronique).",
                ja: "最新の直接決済保険一覧は公開ページ未掲載のため、来院前に電話で直接決済または電子領収書請求を確認してください。",
                ru: "Актуальный список страховых онлайн не опубликован; уточните по телефону до визита или используйте электронный счёт.",
                es: "Lista vigente de pago directo no publicada en línea; confirma por teléfono antes de acudir.",
                ko: "최신 직불 보험사 목록이 온라인에 미기재되어 있으므로 방문 전 전화로 직불 또는 전자영수증 청구를 확인하세요.",
                de: "Aktuelle Direktabrechnungsliste online nicht veröffentlicht; vorab telefonisch klären oder E-Rechnung einplanen."
            ),
            warning: LioCareCopy(
                en: "Yuexiu Main Campus and Nansha Campus are far apart; verify exact campus and official domain www.fahsysu.org.cn.",
                zh: "越秀本部与南沙院区相距甚远，预约前务必确认院区并认准唯一官网域名 www.fahsysu.org.cn。",
                fr: "Yuexiu et Nansha sont très éloignés ; confirmez le campus exact et le domaine officiel www.fahsysu.org.cn.",
                ja: "越秀本院と南沙院区は大きく離れています。予約院区と公式ドメイン www.fahsysu.org.cn を必ず確認してください。",
                ru: "Кампусы Юэсю и Наньша далеко друг от друга; уточните адрес и используйте только www.fahsysu.org.cn.",
                es: "Yuexiu y Nansha están muy alejados; verifica la sede exacta y el dominio oficial www.fahsysu.org.cn.",
                ko: "웨슈 본원과 난사 분원은 거리가 매우 멀므로 예약 캠퍼스와 공식 도메인 www.fahsysu.org.cn을 확인하세요.",
                de: "Yuexiu und Nansha liegen weit auseinander; genauen Standort prüfen und nur www.fahsysu.org.cn nutzen."
            )
        ),
        LioCareHospitalWindow(
            id: "guangzhou-gyfyy-public",
            city: .guangzhou,
            nameZH: "广州医科大学附属第一医院（广医一院）",
            name: LioCareCopy(
                en: "First Affiliated Hospital of Guangzhou Medical University",
                zh: "广州医科大学附属第一医院（广医一院公开窗口）",
                fr: "Premier Hôpital de l’Univ. Médicale de Canton",
                ja: "広州医科大学付属第一医院（公式予約窓口）",
                ru: "Первая больница Медуниверситета Гуанчжоу",
                es: "Primer Hospital Univ. Médica de Cantón",
                ko: "광저우의과대 부속 제1병원 공식 창구",
                de: "Erstes Klinikum der Med. Univ. Guangzhou"
            ),
            addressZH: "广东省广州市越秀区沿江西路151号（大坦沙院区：荔湾区桥中中路28号；海印院区：海珠区康大路1号）",
            addressEN: "Yanjiang Main: No. 151 Yanjiang West Rd, Yuexiu; Datansha: No. 28 Qiaozhong Middle Rd; Haiyin: No. 1 Kangda Rd",
            phones: ["020-83062114"],
            officialEmail: nil,
            officialURL: "https://guahao.wjw.gz.gov.cn/hospdetail.xhtml?HIS_CD=1004",
            englishDeskAvailable: false,
            directBillingDesk: false,
            bookingNote: LioCareCopy(
                en: "Connected to Guangzhou Jiankangtong (Foreign Permanent Resident ID online). Ordinary passports: call 020-83062114 or register in person at the lobby manual counter.",
                zh: "已接入“广州健康通”（外国人永居证支持线上绑定）；持普通护照请致电 020-83062114 或携护照至大厅人工窗口首诊建档。",
                fr: "Connecté à Guangzhou Jiankangtong (carte de résident permanent en ligne) ; avec passeport ordinaire, appelez le 020-83062114 ou passez au guichet manuel.",
                ja: "「広州健康通」対応（外国人永住証はオンライン登録可）。一般パスポートは 020-83062114 へ確認の上、有人窓口で初回登録。",
                ru: "Подключена к Guangzhou Jiankangtong (для ВНЖ); с обычным паспортом звоните 020-83062114 или обращайтесь в окно ручной регистрации.",
                es: "Conectado a Guangzhou Jiankangtong (residencia permanente en línea); con pasaporte ordinario llama al 020-83062114 o acude a ventanilla manual.",
                ko: "‘광저우 젠캉퉁’ 연동(영주권자 온라인 등록 가능). 일반 여권은 020-83062114 문의 후 대면 접수 창구에서 등록하세요.",
                de: "Über Guangzhou Jiankangtong angebunden (online mit Daueraufenthaltskarte); mit regulärem Pass 020-83062114 anrufen oder zum manuellen Schalter gehen."
            ),
            gopNote: LioCareCopy(
                en: "No separate verified English line or direct-billing roster published; prepare for pay-and-claim with official electronic medical invoice & itemized sheet.",
                zh: "公开渠道未列独立英文专线及直付名单，建议准备自费结算并现场领取《医疗收费电子票据》与《费用明细清单》。",
                fr: "Pas de ligne anglaise dédiée ni de tiers payant publié ; prévoyez avance de frais avec facture électronique officielle et détail.",
                ja: "独立英語線や直接決済一覧は公開未確認のため、現地決済後に公式電子医療領収書と明細を取得する事後請求を想定してください。",
                ru: "Отдельная англоязычная линия и прямой расчёт не опубликованы; планируйте оплату со сбором электронного счёта и детализации.",
                es: "Sin línea en inglés dedicada ni lista de pago directo; prevé pago local y reembolso posterior con factura electrónica y desglose.",
                ko: "별도 영문 직통선 및 직불 목록 미확인 상태입니다. 현장 결제 후 공식 전자영수증과 세부 내역서로 사후 청구를 준비하세요.",
                de: "Keine eigene englische Hotline oder Direktabrechnungsliste veröffentlicht; Vorleistung mit offizieller E-Rechnung und Aufstellung einplanen."
            ),
            warning: LioCareCopy(
                en: "Yanjiang, Datansha, and Haiyin campuses sit in different districts; confirm exact campus before departure.",
                zh: "沿江、大坦沙与海印三院区分属不同行政区，出行前务必核对预约确认单上的院区地址。",
                fr: "Les campus Yanjiang, Datansha et Haiyin sont dans des districts différents ; confirmez le vôtre avant de partir.",
                ja: "沿江・大坦沙・海印の3院区は別区にあるため、出発前に予約院区を必ず確認してください。",
                ru: "Три корпуса (Яньцзян, Датаньша, Хайинь) расположены в разных районах; уточните адрес заранее.",
                es: "Las sedes Yanjiang, Datansha y Haiyin están en distritos distintos; confirma tu sede antes de salir.",
                ko: "옌장·다탄사·하이인 세 분원이 서로 다른 행정구에 있으므로 출발 전 정확한 분원을 확인하세요.",
                de: "Die Standorte Yanjiang, Datansha und Haiyin liegen in verschiedenen Bezirken; Zielcampus vorab prüfen."
            )
        ),
        LioCareHospitalWindow(
            id: "chengdu-wchscu-ims",
            city: .chengdu,
            nameZH: "四川大学华西医院特需医疗中心（国际医疗部）",
            name: LioCareCopy(
                en: "West China Hospital (Sichuan Univ.) — International Center",
                zh: "四川大学华西医院特需医疗中心（国际医疗部）",
                fr: "Hôpital West China (Sichuan) — Centre International",
                ja: "四川大学華西医院 特需医療センター（国際医療部）",
                ru: "Западно-Китайская больница (Сычуань) — IMC",
                es: "Hospital West China (Sichuan) — Centro Internacional",
                ko: "쓰촨대 화시병원 특수의료센터 (국제의료부)",
                de: "West China Hospital (Sichuan) — Internationales Zentrum"
            ),
            addressZH: "四川省成都市武侯区国学巷37号",
            addressEN: "No. 37 Guoxue Alley, Wuhou District, Chengdu, Sichuan",
            phones: ["028-85422114"],
            officialEmail: nil,
            officialURL: "https://www.wchscu.cn/",
            englishDeskAvailable: false,
            directBillingDesk: false,
            bookingNote: LioCareCopy(
                en: "Full real-name advance booking via official WeChat or Huayitong (华医通) app; if passport binding hits limits, call 028-85422114 for manual counter steps.",
                zh: "实行全实名预约制，可通过官方微信公众号或“华医通”APP 预约；护照线上绑卡受限时，提前致电 028-85422114 确认人工建档流程。",
                fr: "Réservation nominative via WeChat officiel ou l’appli Huayitong ; en cas de limite passeport, appelez le 028-85422114.",
                ja: "完全実名予約制（公式WeChatまたは「華医通」アプリ）。外国パスポート登録に制限がある場合は 028-85422114 で有人登録を確認。",
                ru: "Полная именная запись через официальный WeChat или приложение Huayitong; при ограничениях по паспорту звоните 028-85422114.",
                es: "Cita nominativa vía WeChat oficial o app Huayitong; si el pasaporte tiene límites en línea, llama al 028-85422114.",
                ko: "전면 실명 예약제(공식 위챗 또는 화이퉁 앱). 외국 여권 온라인 연동 제한 시 028-85422114로 대면 등록을 미리 확인하세요.",
                de: "Vollständige Klarnamen-Terminpflicht über offizielles WeChat oder Huayitong-App; bei Pass-Hürden vorab 028-85422114 anrufen."
            ),
            gopNote: LioCareCopy(
                en: "Direct-billing insurer list is not uniformly published online; confirm payment/insurance options via 028-85422114 and collect e-invoices for claims.",
                zh: "官网未统一公示直付商保名单，赴院前请致电 028-85422114 确认结算方式，并保存电子票据及明细清单。",
                fr: "Aucune liste uniforme de tiers payant publiée ; confirmez les modalités au 028-85422114 et gardez les factures électroniques.",
                ja: "直接決済保険一覧は統一公表されていないため、来院前に 028-85422114 で決済方法を確認し電子領収書を保管してください。",
                ru: "Единый список прямых страховщиков онлайн не опубликован; уточните оплату по тел. 028-85422114 и сохраните электронные счета.",
                es: "Sin lista pública uniforme de pago directo; confirma en el 028-85422114 y conserva la factura electrónica.",
                ko: "직불 보험사 목록이 온라인에 일괄 공개되어 있지 않으므로 방문 전 028-85422114로 확인하고 전자영수증을 보관하세요.",
                de: "Keine einheitliche Online-Liste für Direktabrechnung; Zahlungsart unter 028-85422114 klären und E-Rechnungen aufbewahren."
            ),
            warning: LioCareCopy(
                en: "Separate from West China Hospital of Stomatology (No. 14 Sec. 3 South Renmin Rd, 028-85501437). Reject all scalpers.",
                zh: "华西医院本部（国学巷37号）与华西口腔医院（人民南路三段14号，028-85501437）为两家独立医院，勿走错并严防黄牛。",
                fr: "Distinct de l’Hôpital dentaire West China (14 Sec. 3 South Renmin Rd, 028-85501437). Refusez tout intermédiaire.",
                ja: "華西医院本院（国学巷37号）と華西口腔医院（人民南路三段14号、028-85501437）は別病院です。ダフ屋にも注意。",
                ru: "Не путайте основную больницу West China со Стоматологической больницей West China (028-85501437).",
                es: "Distinto del Hospital de Estomatología West China (028-85501437). Rechaza revendedores.",
                ko: "화시병원 본원(궈쉐샹 37호)과 화시구강병원(028-85501437)은 별도 기관입니다. 암표상을 거절하세요.",
                de: "Nicht mit der separaten Zahnklinik West China (028-85501437) verwechseln; keine Vermittler."
            )
        ),
        LioCareHospitalWindow(
            id: "shenzhen-hkuszh-imc",
            city: .shenzhen,
            nameZH: "香港大学深圳医院国际医疗中心（HKU-SZH）",
            name: LioCareCopy(
                en: "HKU–Shenzhen Hospital (HKU-SZH) — IMC",
                zh: "香港大学深圳医院国际医疗中心",
                fr: "Hôpital HKU–Shenzhen (HKU-SZH) — IMC",
                ja: "香港大学深圳医院 国際医療センター",
                ru: "Больница HKU–Шэньчжэнь (HKU-SZH) — IMC",
                es: "Hospital HKU–Shenzhen (HKU-SZH) — IMC",
                ko: "홍콩대 선전병원 국제의료센터",
                de: "HKU–Shenzhen-Krankenhaus (HKU-SZH) — IMC"
            ),
            addressZH: "广东省深圳市福田区海园一路1号",
            addressEN: "No. 1 Haiyuan 1st Road, Futian District, Shenzhen, Guangdong",
            phones: ["+86-755-86913388", "+852-67053932", "+86-755-86913333"],
            officialEmail: nil,
            officialURL: "https://www.hku-szh.org/xgdxszyy/jyzn/yygh/",
            englishDeskAvailable: true,
            directBillingDesk: true,
            bookingNote: LioCareCopy(
                en: "IMC Shenzhen +86-755-86913388, Hong Kong +852-67053932, general +86-755-86913333, or official WeChat. Checkup changes/cancellations typically close 16:00 day prior.",
                zh: "国际医疗中心深圳专线 +86-755-86913388、香港专线 +852-67053932、总机 +86-755-86913333 或官方微信预约；体检改约通常须于前一日 16:00 前办理。",
                fr: "IMC Shenzhen +86-755-86913388, Hong Kong +852-67053932, standard +86-755-86913333. Annulation de bilan généralement avant 16h00 la veille.",
                ja: "IMC深圳 +86-755-86913388、香港 +852-67053932、代表 +86-755-86913333 または公式WeChat。健診の変更・取消は前日16:00締切が基本です。",
                ru: "IMC Шэньчжэнь +86-755-86913388, Гонконг +852-67053932, общая +86-755-86913333. Отмена чекапа обычно до 16:00 накануне.",
                es: "IMC Shenzhen +86-755-86913388, Hong Kong +852-67053932, general +86-755-86913333. Cambios de chequeo suelen cerrar a las 16:00 del día anterior.",
                ko: "IMC 선전 +86-755-86913388, 홍콩 +852-67053932, 대표 +86-755-86913333 또는 공식 위챗. 건강검진 변경은 통상 전날 16:00 마감.",
                de: "IMC Shenzhen +86-755-86913388, Hongkong +852-67053932, Zentrale +86-755-86913333. Checkup-Storno meist bis 16:00 Uhr am Vortag."
            ),
            gopNote: LioCareCopy(
                en: "IMC coordinates commercial insurance direct billing (excluded from mainland basic medicare). Confirm active partner insurer when booking.",
                zh: "国际医疗中心提供商保直付对接（不适用内地基本医保），预约时请确认保司当期直付名单。",
                fr: "L’IMC coordonne le tiers payant international (hors assurance de base chinoise) ; confirmez votre assureur à la réservation.",
                ja: "IMCは商業保険の直接決済窓口を運営（中国基本医保対象外）。予約時に提携保険リストを確認してください。",
                ru: "В IMC работает прямой расчёт по международной страховке (вне базовой страховки КНР); уточните партнёра при записи.",
                es: "El IMC coordina facturación directa internacional (sin seguro básico chino); confirma tu aseguradora al reservar.",
                ko: "IMC 국제 상업보험 직불 창구 지원(중국 본토 기본의료보험 제외). 예약 시 보험사 제휴 여부를 확인하세요.",
                de: "IMC koordiniert internationale Direktabrechnung (ohne chinesische Grundversicherung); Versicherungspartner bei Buchung klären."
            ),
            warning: LioCareCopy(
                en: "Specify Standard Public Outpatient vs. IMC clearly when booking, as fees and English support differ.",
                zh: "港大深圳医院同时提供普通公立门诊与国际医疗中心（IMC），收费与语言支持不同，预约时务必说明通道。",
                fr: "Précisez clairement consultation publique standard ou IMC lors de la réservation.",
                ja: "一般公立外来と国際医療センター（IMC）は料金・言語対応が異なるため、予約時に必ず指定してください。",
                ru: "При записи чётко укажите обычное отделение или IMC — тарифы и языковая поддержка различаются.",
                es: "Indica claramente si solicitas consulta pública general o IMC, ya que tarifas e idioma difieren.",
                ko: "일반 공립 외래와 국제의료센터(IMC)는 비용·언어 지원이 다르므로 예약 시 원하는 채널을 명확히 밝히세요.",
                de: "Bei der Buchung klar zwischen regulärer öffentlicher Ambulanz und IMC unterscheiden."
            )
        ),
        LioCareHospitalWindow(
            id: "hainan-boao-lecheng",
            city: .hainan,
            nameZH: "海南博鳌乐城国际医疗旅游先行区官方门户",
            name: LioCareCopy(
                en: "Hainan Boao Lecheng Pilot Zone — Official Administration Portal",
                zh: "海南博鳌乐城国际医疗旅游先行区官方门户",
                fr: "Zone Pilote Boao Lecheng (Hainan) — Portail Officiel",
                ja: "海南ボアオ楽城先行区 公式管理局ポータル",
                ru: "Пилотная зона Боао Лэчэн — Официальный портал",
                es: "Zona Piloto Boao Lecheng — Portal Oficial",
                ko: "하이난 보아오 러청 시범구 공식 포털",
                de: "Pilotzone Boao Lecheng — Offizielles Portal"
            ),
            addressZH: "海南省琼海市博鳌镇乐城国际医疗旅游先行区",
            addressEN: "Boao Lecheng International Medical Tourism Pilot Zone, Qionghai, Hainan",
            phones: [],
            officialEmail: nil,
            officialURL: "https://www.hainanlecheng.com/",
            englishDeskAvailable: false,
            directBillingDesk: false,
            bookingNote: LioCareCopy(
                en: "Check licensed public branches (Ruijin Hainan Hospital, West China Lecheng Hospital) strictly via www.hainanlecheng.com and each hospital's own official booking portal.",
                zh: "通过管理局唯一官网 www.hainanlecheng.com 核对入驻公立院区（瑞金医院海南医院、华西乐城医院等），直接通过各院官方挂号通道预约。",
                fr: "Vérifiez les antennes publiques agréées (Ruijin Hainan, West China Lecheng) uniquement sur www.hainanlecheng.com et le canal officiel de chaque hôpital.",
                ja: "管理局公式サイト www.hainanlecheng.com で認定公立病院（瑞金海南・華西楽城等）を確認し、各病院の公式窓口から直接予約してください。",
                ru: "Проверяйте государственные филиалы (Ruijin Hainan, West China Lecheng) только на www.hainanlecheng.com и записывайтесь напрямую в больницу.",
                es: "Verifica las sedes públicas autorizadas (Ruijin Hainan, West China Lecheng) solo en www.hainanlecheng.com y reserva directo en cada hospital.",
                ko: "관리국 공식 사이트 www.hainanlecheng.com에서 공립 입주 병원(루이진 하이난·화시 러청 등)을 확인하고 각 병원의 공식 채널로 직접 예약하세요.",
                de: "Zugelassene staatliche Klinikstandorte (Ruijin Hainan, West China Lecheng) nur über www.hainanlecheng.com prüfen und direkt beim Krankenhaus buchen."
            ),
            gopNote: LioCareCopy(
                en: "No unified public English hotline verified; confirm fee schedules and insurance directly with the licensed public hospital.",
                zh: "无统一核验外语预约总机，费用标准与商保结算请直接向目标公立院区官方窗口确认。",
                fr: "Aucune ligne anglaise unifiée vérifiée ; confirmez facturation et assurance directement auprès de l’hôpital public.",
                ja: "統一英語予約窓口は未確認のため、費用や保険対応は各公立病院の公式窓口へ直接確認してください。",
                ru: "Единая англоязычная линия не подтверждена; уточняйте оплату и страховку напрямую в выбранной государственной больнице.",
                es: "No hay línea única en inglés verificada; confirma tarifas y seguro directamente con el hospital público.",
                ko: "통합 영문 예약 직통선은 미확인 상태이므로 비용·보험 정산은 해당 공립병원 공식 창구에 직접 확인하세요.",
                de: "Keine verifizierte zentrale englische Hotline; Kosten und Versicherung direkt mit dem staatlichen Krankenhaus klären."
            ),
            warning: LioCareCopy(
                en: "Beware third-party commercial broker sites impersonating Boao Lecheng. Zero referral fees, zero drug or device efficacy claims.",
                zh: "警惕仿冒博鳌乐城名义的第三方商业中介网站；本指南零返佣、零转诊费，绝不宣传任何药械疗效。",
                fr: "Méfiez-vous des courtiers commerciaux imitant Boao Lecheng. Aucune commission ni promesse d’efficacité.",
                ja: "ボアオ楽城を装う民間仲介サイトに注意。紹介料ゼロ、医薬品や機器の効能宣伝は一切行いません。",
                ru: "Остерегайтесь коммерческих посредников под видом Боао Лэчэн. Нулевая комиссия и без обещаний эффекта.",
                es: "Desconfía de intermediarios comerciales que imitan Boao Lecheng. Cero comisiones y cero afirmaciones de eficacia.",
                ko: "보아오 러청을 사칭하는 민간 중개 사이트를 주의하세요. 수수료 0%, 의약품·기기 효능 홍보는 일절 금지합니다.",
                de: "Vorsicht vor kommerziellen Vermittlern im Namen von Boao Lecheng. Keine Provisionen, keinerlei Wirksamkeitsversprechen."
            )
        ),
    ]

    public static func hospitals(for city: LioCareCity) -> [LioCareHospitalWindow] {
        hospitals.filter { $0.city == city }
    }

    // MARK: - GB/T 47801-2026: 12 Positive Permitted Duties vs 7 Negative Clinical/Legal Redlines

    public static let peizhenPositiveRules: [LioCarePeizhenRule] = [
        LioCarePeizhenRule(
            id: "pos-01",
            number: 1,
            isAllowed: true,
            title: LioCareCopy(
                en: "Official channel booking support",
                zh: "协助官方渠道预约挂号",
                fr: "Aide à la réservation officielle",
                ja: "公式窓口での予約補助",
                ru: "Помощь с официальной записью",
                es: "Apoyo en cita oficial",
                ko: "공식 채널 예약 접수 지원",
                de: "Hilfe bei offizieller Buchung"
            ),
            detail: LioCareCopy(
                en: "Navigate official hospital apps, portals, or published hotlines only — zero scalping.",
                zh: "仅通过医院官方 APP、小程序或公开热线协助挂号，严禁非官方抢号或加价。",
                fr: "Uniquement via les applis, portails et numéros officiels, sans revente de créneaux.",
                ja: "病院公式アプリ・公式サイト・公開電話のみを用いた予約補助（転売・割増厳禁）。",
                ru: "Только через официальные приложения, порталы и телефоны больницы без перекупщиков.",
                es: "Solo mediante apps, portales y líneas oficiales del hospital, sin reventa.",
                ko: "병원 공식 앱·웹·공개 전화로만 예약을 돕고 비공식 암표 채널은 금지합니다.",
                de: "Unterstützung ausschließlich über offizielle Klinik-Apps, Portale oder Hotlines."
            )
        ),
        LioCarePeizhenRule(
            id: "pos-02",
            number: 2,
            isAllowed: true,
            title: LioCareCopy(
                en: "Ticket pickup & queue support",
                zh: "协助取号与排队候诊",
                fr: "Retrait de ticket et file",
                ja: "受付票受取・待合列補助",
                ru: "Получение талона и очередь",
                es: "Recogida de turno y fila",
                ko: "접수표 수령 및 대기 지원",
                de: "Ticketabholung & Warteschlange"
            ),
            detail: LioCareCopy(
                en: "Assist with kiosk/window check-in slips and queue screens during peak hours.",
                zh: "协助办理现场取号、核对候诊号序与叫号屏提示。",
                fr: "Aide au retrait des tickets aux bornes/guichets et au suivi d’appel.",
                ja: "受付機・窓口での発券や待合モニターの呼び出し確認を補助します。",
                ru: "Помощь с получением талона в киоске/окне и отслеживанием табло.",
                es: "Ayuda con el turno en quiosco o ventanilla y pantallas de llamada.",
                ko: "키오스크·창구 접수표 출력과 대기 화면 호출 확인을 보조합니다.",
                de: "Hilfe beim Ziehen der Wartenummer und Verfolgen der Aufrufanzeige."
            )
        ),
        LioCarePeizhenRule(
            id: "pos-03",
            number: 3,
            isAllowed: true,
            title: LioCareCopy(
                en: "In-hospital building & floor wayfinding",
                zh: "院内楼宇与科室动线导引",
                fr: "Orientation dans les bâtiments",
                ja: "院内の棟・フロア案内",
                ru: "Навигация по корпусам и этажам",
                es: "Orientación por edificios y plantas",
                ko: "원내 건물·층별·진료과 길안내",
                de: "Orientierung in Klinikgebäuden"
            ),
            detail: LioCareCopy(
                en: "Guide visitors across multi-building campuses to clinics, labs, and imaging floors.",
                zh: "在大型三甲医院多楼栋间引导前往门诊诊区、检验科、放射科及国际医疗部。",
                fr: "Accompagnement entre bâtiments, consultations, laboratoires et imagerie.",
                ja: "大規模病院内の外来区画・検査室・画像室・国際部への移動を案内します。",
                ru: "Сопровождение между корпусами, кабинетами, лабораторией и диагностикой.",
                es: "Guía entre edificios, consultas, laboratorio e imagenología.",
                ko: "대형 삼갑 병원 내 외래 구역, 검사실, 영상실, 국제부 이동을 안내합니다.",
                de: "Begleitung zwischen Gebäuden, Ambulanzen, Labor und Radiologie."
            )
        ),
        LioCarePeizhenRule(
            id: "pos-04",
            number: 4,
            isAllowed: true,
            title: LioCareCopy(
                en: "Manual passport counter & triage check-in",
                zh: "协助人工窗口护照建档与分诊报到",
                fr: "Guichet passeport et tri d’étage",
                ja: "有人窓口パスポート登録・分診受付",
                ru: "Паспортная регистрация и стойка триажа",
                es: "Registro manual de pasaporte y triaje",
                ko: "여권 대면 등록 및 층별 접수 지원",
                de: "Pass-Schalter & Etagen-Check-in"
            ),
            detail: LioCareCopy(
                en: "Direct passport holders to manual profile counters and remind to scan in at floor triage desks.",
                zh: "引导外籍人士前往人工建档窗口核对护照拼写，并在楼层分诊台完成报到扫码。",
                fr: "Orientation vers le guichet manuel passeport et rappel du scan à l’étage.",
                ja: "初回外籍来院者を有人登録窓口へ案内し、各階分診台での受付を補助します。",
                ru: "Направление к окну ручной регистрации по паспорту и помощь со сканированием на этаже.",
                es: "Guía hacia la ventanilla manual de pasaporte y escaneo en triaje de planta.",
                ko: "외국인 초진 여권 대면 등록 창구 안내 및 각 층 분진대 바코드 접수를 돕습니다.",
                de: "Führung zum manuellen Pass-Schalter und Erinnerung an den Etagen-Check-in."
            )
        ),
        LioCarePeizhenRule(
            id: "pos-05",
            number: 5,
            isAllowed: true,
            title: LioCareCopy(
                en: "Lab sample drop-off logistics",
                zh: "协助送检检验样本",
                fr: "Dépôt administratif d’échantillons",
                ja: "検査検体の窓口提出補助",
                ru: "Передача образцов в лабораторию",
                es: "Entrega de muestras en laboratorio",
                ko: "검사 검체 창구 제출 보조",
                de: "Abgabe von Laborproben am Schalter"
            ),
            detail: LioCareCopy(
                en: "Hand sealed routine lab containers to designated intake windows as directed by staff.",
                zh: "按院内指示协助将已封存的常规检验样本送交指定检验科接收窗口。",
                fr: "Remise des flacons scellés au guichet du laboratoire indiqué par le personnel.",
                ja: "院内指示に従い、封済みの検査容器を指定の検査科受付窓口へ提出します。",
                ru: "Передача запечатанных контейнеров в указанное окно лаборатории по инструкции.",
                es: "Entrega de recipientes sellados en la ventanilla de laboratorio indicada.",
                ko: "병원 안내에 따라 밀봉된 검사 용기를 지정 검사실 접수 창구에 전달합니다.",
                de: "Abgabe versiegelter Probenbehälter am vorgesehenen Laborschalter nach Vorgabe."
            )
        ),
        LioCarePeizhenRule(
            id: "pos-06",
            number: 6,
            isAllowed: true,
            title: LioCareCopy(
                en: "Official cashier payment guidance",
                zh: "协助正规收费窗口缴费流程",
                fr: "Accompagnement à la caisse officielle",
                ja: "公式会計窓口での支払い案内",
                ru: "Сопровождение в официальную кассу",
                es: "Guía en caja oficial de pagos",
                ko: "공식 수납 창구 결제 절차 안내",
                de: "Begleitung zur offiziellen Klinikkasse"
            ),
            detail: LioCareCopy(
                en: "Guide visitors to official cashiers/kiosks while the patient personally verifies and pays bills.",
                zh: "引导至正规收费处或自助机，由本人核对金额并亲自扫码或刷卡结算，避免资金混同。",
                fr: "Accompagnement vers la caisse officielle ; le patient vérifie la facture et paie lui-même.",
                ja: "公式会計へ案内します。金額確認と決済は必ず患者本人が直接行います。",
                ru: "Сопровождение в кассу; пациент лично проверяет счёт и производит оплату.",
                es: "Acompañamiento a caja oficial; el paciente revisa el importe y paga directamente.",
                ko: "공식 수납 창구로 안내하며 금액 확인과 결제는 반드시 본인이 직접 진행합니다.",
                de: "Begleitung zur offiziellen Kasse; Patienten prüfen und bezahlen jede Rechnung selbst."
            )
        ),
        LioCarePeizhenRule(
            id: "pos-07",
            number: 7,
            isAllowed: true,
            title: LioCareCopy(
                en: "Printing & collecting lab/checkup reports",
                zh: "协助打印或领取检验检查报告",
                fr: "Impression et retrait de rapports",
                ja: "検査報告書の印刷・受取補助",
                ru: "Печать и получение бланков отчётов",
                es: "Impresión y recogida de informes",
                ko: "검사 결과지 출력·수령 보조",
                de: "Ausdruck & Abholung von Befundblättern"
            ),
            detail: LioCareCopy(
                en: "Assist with report printers or authorized counter pickup — strictly without interpreting numbers.",
                zh: "协助在自助打印机或窗口领取纸质检验检查报告（绝不判读结果内容）。",
                fr: "Aide aux bornes d’impression ou au guichet autorisé, sans interpréter les résultats.",
                ja: "自動発行機や窓口での報告書受取を補助します（内容の判読は一切不可）。",
                ru: "Помощь с печатью бланков в терминале или получением в окне — без толкования.",
                es: "Ayuda con impresoras de informes o recogida autorizada, sin interpretar datos.",
                ko: "무인 출력기 또는 창구에서 결과지 수령을 돕습니다(결과 판독 절대 금지).",
                de: "Hilfe am Befunddrucker oder Schalter — streng ohne inhaltliche Auswertung."
            )
        ),
        LioCarePeizhenRule(
            id: "pos-08",
            number: 8,
            isAllowed: true,
            title: LioCareCopy(
                en: "E-invoice & authorized record-copy logistics",
                zh: "协助领取电子票据与依规复印病历",
                fr: "Factures électroniques & copies autorisées",
                ja: "電子領収書・委任状付きカルテ複写補助",
                ru: "Электронные счета и копии по доверенности",
                es: "Factura electrónica y copias con poder",
                ko: "전자영수증·위임장 기반 기록 복사 지원",
                de: "E-Rechnung & bevollmächtigte Aktenkopie"
            ),
            detail: LioCareCopy(
                en: "Guide e-invoice downloads and proxy record copying strictly with both IDs plus signed Power of Attorney.",
                zh: "指引获取医疗收费电子票据与费用明细；代办病历复印须严格提供双方有效证件及本人签字《授权委托书》。",
                fr: "Aide au téléchargement de la facture électronique et copie uniquement avec procuration signée.",
                ja: "電子医療領収書・明細書の取得を案内。代理複写は双方身分証と自筆委任状が必須です。",
                ru: "Помощь с электронным счётом; копирование карты представителем — только по подписанной доверенности.",
                es: "Guía para factura electrónica y desglose; copias por tercero solo con poder firmado.",
                ko: "전자영수증·세부내역서 발급 안내. 대리 복사는 양측 신분증과 자필 위임장이 필수입니다.",
                de: "Hilfe bei E-Rechnung & Einzelaufstellung; Aktenkopie durch Dritte nur mit unterschriebener Vollmacht."
            )
        ),
        LioCarePeizhenRule(
            id: "pos-09",
            number: 9,
            isAllowed: true,
            title: LioCareCopy(
                en: "Hospital pharmacy window pickup",
                zh: "协助院内药房窗口排队取件",
                fr: "Retrait au guichet pharmacie",
                ja: "院内薬局窓口での受取待機補助",
                ru: "Получение в окне больничной аптеки",
                es: "Recogida en ventanilla de farmacia",
                ko: "원내 약국 창구 수령 대기 보조",
                de: "Abholung am Klinikapotheken-Schalter"
            ),
            detail: LioCareCopy(
                en: "Locate the assigned hospital pharmacy window after official billing — zero medication advice.",
                zh: "按缴费指引单协助定位院内药房窗口核对姓名取件，严禁任何用药建议或推销。",
                fr: "Repérage du guichet pharmacie indiqué sur le billet officiel, sans aucun conseil sur le traitement.",
                ja: "会計案内票に従い院内薬局窓口での受取を補助します（服薬助言・勧誘は禁止）。",
                ru: "Помощь с поиском окна больничной аптеки после оплаты — без любых советов по приёму.",
                es: "Ubicación de la ventanilla asignada tras el pago oficial, sin consejos sobre fármacos.",
                ko: "수납 안내표에 따른 원내 약국 창구 위치 안내만 수행하며 복약 조언은 금지합니다.",
                de: "Begleitung zum zugewiesenen Ausgabeschalter nach Abrechnung — keinerlei Medikationshinweise."
            )
        ),
        LioCarePeizhenRule(
            id: "pos-10",
            number: 10,
            isAllowed: true,
            title: LioCareCopy(
                en: "Objective verbatim note-taking & relay",
                zh: "客观逐字记录医嘱与忠实传译",
                fr: "Prise de notes objective et fidèle",
                ja: "医師発言の客観的な逐語メモ・忠実伝達",
                ru: "Объективная дословная запись слов врача",
                es: "Toma objetiva y literal de notas",
                ko: "의사 설명의 객관적 그대로 메모·전달",
                de: "Objektives wörtliches Mitschreiben"
            ),
            detail: LioCareCopy(
                en: "Record licensed physicians' spoken instructions faithfully without personal judgment; written hospital records govern.",
                zh: "仅如实逐字记录或忠实翻译执业医师完整口头说明，不篡改、不掺杂个人判断，最终以医院书面病历为准。",
                fr: "Transcription fidèle des propos du médecin agréé sans avis personnel ; le dossier écrit fait foi.",
                ja: "医師の発言を改変や私見なしに忠実に記録します。最終的には必ず病院の公式書面記録を基準とします。",
                ru: "Точная фиксация слов врача без искажений и личных оценок; приоритет у письменной записи.",
                es: "Registro fiel de las palabras del médico sin alteraciones ni juicios propios; prevalece el informe escrito.",
                ko: "의사의 설명을 왜곡이나 사견 없이 그대로 기록하며 최종 기준은 병원의 공식 서면 기록입니다.",
                de: "Wörtliches Festhalten ärztlicher Aussagen ohne eigene Bewertung; maßgeblich bleibt der schriftliche Bericht."
            )
        ),
        LioCarePeizhenRule(
            id: "pos-11",
            number: 11,
            isAllowed: true,
            title: LioCareCopy(
                en: "Admission & discharge admin paperwork",
                zh: "协助办理出入院行政手续",
                fr: "Formalités d’admission et de sortie",
                ja: "入退院の行政手続き補助",
                ru: "Оформление поступления и выписки",
                es: "Trámites de ingreso y alta",
                ko: "입·퇴원 행정 수속 지원",
                de: "Verwaltung bei Aufnahme & Entlassung"
            ),
            detail: LioCareCopy(
                en: "Locate admission/discharge billing counters and organize non-clinical documents (never sign medical consent).",
                zh: "协助定位出入院结账窗口、整理非临床行政单据与电子票据清单（严禁代签医疗知情同意书）。",
                fr: "Aide aux bureaux d’admission/sortie et classement des factures (sans signer de consentement médical).",
                ja: "入退院窓口の案内や一般書類・領収書の整理を補助（医療同意書の代理署名は厳禁）。",
                ru: "Помощь в окнах оформления и сборе справок (подписывать медицинские согласия запрещено).",
                es: "Ayuda en mostradores de ingreso/alta y facturas (prohibido firmar consentimientos médicos).",
                ko: "입·퇴원 수납 창구 안내 및 영수증 정리를 돕습니다(의료 동의서 대리 서명 금지).",
                de: "Hilfe an Aufnahme-/Entlassungsschaltern für Belege (keine Unterschrift auf Einwilligungen)."
            )
        ),
        LioCarePeizhenRule(
            id: "pos-12",
            number: 12,
            isAllowed: true,
            title: LioCareCopy(
                en: "Wheelchair mobility & calm companionship",
                zh: "轮椅无障碍协助与情绪陪伴安抚",
                fr: "Aide en fauteuil roulant et soutien",
                ja: "車椅子移動補助と安心の付き添い",
                ru: "Помощь с коляской и поддержка",
                es: "Apoyo en silla de ruedas y compañía",
                ko: "휠체어 이동 지원 및 정서적 동행",
                de: "Rollstuhlhilfe & ruhige Begleitung"
            ),
            detail: LioCareCopy(
                en: "Assist with hospital wheelchair borrowing, everyday non-medical comfort items, and reassuring companionship.",
                zh: "协助借用院内轮椅、照顾行动不便访客出行、代买基础生活用品并提供文明陪伴安抚。",
                fr: "Aide à l’emprunt de fauteuil roulant, achats courants et présence rassurante.",
                ja: "院内車椅子の借用、移動介助、日用品の購入補助や安心感を与える付き添いを行います。",
                ru: "Помощь с больничной коляской, бытовыми мелочами и спокойная поддержка во время ожидания.",
                es: "Ayuda con sillas de ruedas del hospital, artículos cotidianos y acompañamiento tranquilo.",
                ko: "원내 휠체어 대여, 이동 보조, 기본 생필품 구매 및 정서적 안정을 돕습니다.",
                de: "Hilfe beim Klinikrollstuhl, Besorgungen des täglichen Bedarfs und ruhige Begleitung."
            )
        ),
    ]

    public static let peizhenNegativeRules: [LioCarePeizhenRule] = [
        LioCarePeizhenRule(
            id: "neg-01",
            number: 1,
            isAllowed: false,
            title: LioCareCopy(
                en: "NEVER interpret lab or imaging results",
                zh: "严禁判读检查检验结果或医学影像",
                fr: "JAMAIS interpréter d’analyses ni d’imageries",
                ja: "検査数値・画像結果の判読は厳禁",
                ru: "ЗАПРЕЩЕНО расшифровывать анализы и снимки",
                es: "NUNCA interpretar análisis ni imágenes",
                ko: "검사 수치·영상 결과 판독 절대 금지",
                de: "NIEMALS Labor- oder Bildbefunde deuten"
            ),
            detail: LioCareCopy(
                en: "Only the hospital's licensed physician may explain lab values, scans, or diagnostic findings.",
                zh: "任何化验数值与影像报告含义均须由医院当值执业医师亲自向患者说明。",
                fr: "Seul le médecin agréé de l’hôpital peut expliquer les résultats biologiques ou radiologiques.",
                ja: "血液検査や画像の所見説明は必ず病院の執業医師のみが行います。",
                ru: "Объяснять показатели анализов и снимков имеет право исключительно лечащий врач больницы.",
                es: "Solo el médico licenciado del hospital puede explicar resultados de laboratorio o imagen.",
                ko: "모든 검사 수치와 영상 소견 설명은 병원의 면허 의사만 수행할 수 있습니다.",
                de: "Nur zugelassene Klinikärzte dürfen Laborwerte oder radiologische Aufnahmen erläutern."
            )
        ),
        LioCarePeizhenRule(
            id: "neg-02",
            number: 2,
            isAllowed: false,
            title: LioCareCopy(
                en: "NEVER diagnose or suggest medications",
                zh: "严禁提供医疗诊断或用药调药建议",
                fr: "JAMAIS diagnostiquer ni conseiller de médicament",
                ja: "医療診断・服薬提案・用量調整は厳禁",
                ru: "ЗАПРЕЩЕНО ставить диагнозы и советовать лекарства",
                es: "NUNCA diagnosticar ni recomendar medicamentos",
                ko: "의료 진단·약물 추천·복용량 조정 절대 금지",
                de: "NIEMALS Diagnosen stellen oder Medikamente empfehlen"
            ),
            detail: LioCareCopy(
                en: "Commercial escorts are non-medical staff; offering diagnoses or drug suggestions violates GB/T 47801-2026 and PRC law.",
                zh: "商业陪诊员非执业医师，擅自诊断或推荐用药违反 GB/T 47801-2026 及中国《医师法》。",
                fr: "Les accompagnants ne sont pas médecins ; diagnostiquer ou conseiller un traitement viole GB/T 47801-2026.",
                ja: "商業付添員は医師ではなく、診断や服薬指導は GB/T 47801-2026 および中国医師法違反となります。",
                ru: "Сопровождающие не являются врачами; диагностика или подбор лекарств нарушают GB/T 47801-2026.",
                es: "Los acompañantes no son médicos; diagnosticar o sugerir medicamentos infringe GB/T 47801-2026.",
                ko: "상업 동행인은 비의료인이며 진단이나 약물 제안은 GB/T 47801-2026 및 중국 의사법 위반입니다.",
                de: "Begleitpersonen sind kein medizinisches Personal; Diagnosen oder Medikationstipps verstoßen gegen GB/T 47801-2026."
            )
        ),
        LioCarePeizhenRule(
            id: "neg-03",
            number: 3,
            isAllowed: false,
            title: LioCareCopy(
                en: "NEVER choose or consent to care plans",
                zh: "严禁代替患者或家属选择治疗方案",
                fr: "JAMAIS choisir de plan de soins à votre place",
                ja: "患者・家族に代わる治療方針の選択は厳禁",
                ru: "ЗАПРЕЩЕНО выбирать план лечения за пациента",
                es: "NUNCA elegir planes médicos por el paciente",
                ko: "환자·가족 대신 치료 방안 선택 절대 금지",
                de: "NIEMALS Behandlungspläne stellvertretend wählen"
            ),
            detail: LioCareCopy(
                en: "Every clinical choice belongs exclusively to the patient or legally recognized guardian.",
                zh: "所有医疗方案取舍必须由患者本人或法定近亲属/监护人自主决定。",
                fr: "Chaque décision clinique appartient exclusivement au patient ou à son représentant légal.",
                ja: "あらゆる診療方針の決定権は患者本人または法定代理人のみに帰属します。",
                ru: "Любое медицинское решение принимает только сам пациент или его законный представитель.",
                es: "Toda decisión clínica corresponde exclusivamente al paciente o a su tutor legal.",
                ko: "모든 의료적 결정은 오직 환자 본인 또는 법정 보호자만 내릴 수 있습니다.",
                de: "Jede klinische Entscheidung obliegt allein der Patientin/dem Patienten oder gesetzlichen Vertretern."
            )
        ),
        LioCarePeizhenRule(
            id: "neg-04",
            number: 4,
            isAllowed: false,
            title: LioCareCopy(
                en: "NEVER withhold or alter medical information",
                zh: "严禁隐瞒、篡改或选择性传递关键信息",
                fr: "JAMAIS dissimuler ni modifier une info médicale",
                ja: "重要医療情報の隠蔽・改ざん・選別伝達は厳禁",
                ru: "ЗАПРЕЩЕНО скрывать или искажать медданные",
                es: "NUNCA ocultar ni alterar información médica",
                ko: "핵심 의료 정보 은폐·변조·선별 전달 금지",
                de: "NIEMALS medizinische Infos verschweigen oder ändern"
            ),
            detail: LioCareCopy(
                en: "Language relay must stay complete and neutral; ask the hospital IMC directly whenever unclear.",
                zh: "语言传递须完整客观，切勿省略风险告知；如遇疑问应请国际医疗部直接双语确认。",
                fr: "La traduction doit rester intégrale et neutre ; demandez confirmation directe au service IMC en cas de doute.",
                ja: "通訳・伝達は完全かつ中立である必要があり、不明点は国際医療部へ直接確認してください。",
                ru: "Передача информации должна быть полной и точной; при сомнениях обращайтесь напрямую в IMC.",
                es: "La traducción debe ser íntegra y neutral; ante dudas solicita confirmación directa al IMC.",
                ko: "전달은 누락 없이 중립적이어야 하며 불명확한 사항은 병원 국제의료부에 직접 확인하세요.",
                de: "Sprachmittlung muss vollständig und neutral bleiben; bei Unklarheiten direkt das IMC hinzuziehen."
            )
        ),
        LioCarePeizhenRule(
            id: "neg-05",
            number: 5,
            isAllowed: false,
            title: LioCareCopy(
                en: "NEVER sign legal medical consent forms",
                zh: "严禁代签具有法律效力的医疗文书",
                fr: "JAMAIS signer de consentement médical légal",
                ja: "法的効力のある医療同意書の代理署名は厳禁",
                ru: "ЗАПРЕЩЕНО подписывать медицинские согласия",
                es: "NUNCA firmar consentimientos médicos legales",
                ko: "법적 효력이 있는 의료 동의서 대리 서명 금지",
                de: "NIEMALS medizinische Einwilligungen unterschreiben"
            ),
            detail: LioCareCopy(
                en: "Informed-consent, procedure, and anesthesia forms must be read and signed personally (or by legal next-of-kin).",
                zh: "所有知情同意书及法定医疗文书须由本人或法定监护人完整理解后亲笔签署，绝不可交由陪诊员代签。",
                fr: "Les formulaires de consentement éclairé doivent être lus et signés par le patient ou son proche légal.",
                ja: "インフォームドコンセント等の法的文書は必ず本人または法定代理人が内容確認の上で自署してください。",
                ru: "Информированные согласия подписываются исключительно пациентом или законным представителем.",
                es: "Los consentimientos informados deben ser leídos y firmados personalmente o por un representante legal.",
                ko: "모든 설명·동의 문서는 환자 본인 또는 법정 보호자가 직접 확인하고 서명해야 합니다.",
                de: "Aufklärungs- und Einwilligungsbögen müssen persönlich oder von gesetzlichen Vertretern unterzeichnet werden."
            )
        ),
        LioCarePeizhenRule(
            id: "neg-06",
            number: 6,
            isAllowed: false,
            title: LioCareCopy(
                en: "NEVER perform clinical nursing procedures",
                zh: "严禁从事打针、换药等专业医疗护理操作",
                fr: "JAMAIS pratiquer d’acte infirmier ou clinique",
                ja: "注射・処置など専門医療看護行為は厳禁",
                ru: "ЗАПРЕЩЕНО выполнять медицинские манипуляции",
                es: "NUNCA realizar procedimientos de enfermería",
                ko: "주사·드레싱 등 전문 의료 간호 행위 금지",
                de: "NIEMALS medizinische Pflegeeingriffe durchführen"
            ),
            detail: LioCareCopy(
                en: "Injections, wound care, IV handling, and invasive actions belong exclusively to licensed hospital medical staff.",
                zh: "注射、输液调整、换药等专业护理必须由医院持证医护人员操作。",
                fr: "Injections, pansements et perfusions relèvent exclusivement du personnel soignant diplômé.",
                ja: "注射・点滴操作・創傷処置などは病院の有資格医療従事者のみが行えます。",
                ru: "Инъекции, перевязки и любые инвазивные процедуры выполняет только лицензированный медперсонал.",
                es: "Inyecciones, curas o vías intravenosas corresponden únicamente al personal sanitario titulado.",
                ko: "주사, 수액 조작, 상처 처치 등 모든 임상 행위는 병원 면허 의료진만 수행할 수 있습니다.",
                de: "Injektionen, Verbandswechsel und Infusionen dürfen nur zugelassene Fachkräfte durchführen."
            )
        ),
        LioCarePeizhenRule(
            id: "neg-07",
            number: 7,
            isAllowed: false,
            title: LioCareCopy(
                en: "NEVER scalp slots or steer to outside sales",
                zh: "严禁倒卖号源充当“黄牛”或推销产品",
                fr: "JAMAIS revendre de créneaux ni démarcher",
                ja: "予約枠の転売（ダフ屋）・院外勧誘は厳禁",
                ru: "ЗАПРЕЩЕНЫ перекупка талонов и навязывание продаж",
                es: "NUNCA revender citas ni derivar a ventas externas",
                ko: "예약 암표 거래 및 외부 클리닉·상품 판촉 금지",
                de: "NIEMALS Termine weiterverkaufen oder Produkte bewerben"
            ),
            detail: LioCareCopy(
                en: "Stop immediately and report to hospital security, 12315, or 110 if anyone asks for slot markups or pushes outside clinics.",
                zh: "遇索要“加价专家号”或诱导赴院外指定机构消费，立即中止服务并向医院投诉窗、12315 或 110 举报。",
                fr: "Interrompez immédiatement et signalez au 12315 ou 110 toute majoration de rendez-vous ou rabattage.",
                ja: "割増予約や外部施設への誘導があった場合は即座に中止し、病院窓口・12315・110へ通報してください。",
                ru: "При требовании доплаты за запись или навязывании сторонних клиник прекратите услугу и сообщите в 12315 или 110.",
                es: "Detén el servicio de inmediato y denuncia al 12315 o 110 cualquier reventa de citas o desvío comercial.",
                ko: "웃돈 예약이나 외부 기관 유도 시 즉시 중단하고 병원 민원창구·12315·110에 신고하세요.",
                de: "Bei Terminaufpreisen oder Abwerbung sofort abbrechen und an Kliniksicherheit, 12315 oder 110 melden."
            )
        ),
    ]

    // MARK: - GOP Direct Billing, Pay-and-Claim, Checkup Prep & Cultural Wellness Checklist

    public static let prepItems: [LioCarePrepItem] = [
        LioCarePrepItem(
            id: "gop-medicare-exclusion",
            category: .gopDirectBilling,
            title: LioCareCopy(
                en: "Public IMS excluded from China domestic basic medicare",
                zh: "国际医疗部不纳入中国国内基本医保",
                fr: "IMC exclu de l’assurance de base chinoise",
                ja: "公立国際医療部は中国基本医療保険の対象外",
                ru: "Международные отделения вне базовой страховки КНР",
                es: "IMC excluido del seguro básico chino",
                ko: "공립 국제의료부는 중국 기본의료보험 제외",
                de: "IMC von chinesischer Grundversicherung ausgeschlossen"
            ),
            detail: LioCareCopy(
                en: "Public international wings use market-regulated pricing; pay out-of-pocket or via international commercial insurance covering public VIP/IMS wings.",
                zh: "公立医院国际医疗部与特需门诊实行市场调节价，须全额自费或由涵盖公立国际部的国际商保按条款赔付。",
                fr: "Tarifs de marché ; règlement personnel ou via assurance santé internationale couvrant les ailes publiques IMC.",
                ja: "市場調整価格のため、全額自己負担または公立国際部を対象に含む海外旅行・国際商業保険で精算します。",
                ru: "Тарифы рыночные; оплата за свой счёт либо международной страховкой с покрытием отделений IMC.",
                es: "Tarifas de mercado; pago particular o seguro internacional que cubra explícitamente alas IMC públicas.",
                ko: "시장조정 수가가 적용되므로 본인 부담 또는 공립 국제부를 보장하는 국제 상업·여행자 보험으로 정산합니다.",
                de: "Marktregulierte Tarife; Selbstzahlung oder internationale Krankenversicherung mit expliziter IMC-Deckung erforderlich."
            )
        ),
        LioCarePrepItem(
            id: "gop-preauth",
            category: .gopDirectBilling,
            title: LioCareCopy(
                en: "Confirm direct-billing network & GOP before arrival",
                zh: "预约前双重确认直付名单与担保函（GOP）",
                fr: "Confirmer réseau tiers payant et lettre GOP",
                ja: "直接決済ネットワークと支払保証書（GOP）の事前確認",
                ru: "Проверка сети прямого расчёта и письма GOP",
                es: "Verificar red de pago directo y Carta GOP",
                ko: "직불 제휴 네트워크 및 지급보증서(GOP) 사전 확인",
                de: "Direktabrechnungsnetz & GOP vorab klären"
            ),
            detail: LioCareCopy(
                en: "Call your insurer's 24h desk before booking to verify the specific public IMS is in-network and request GOP pre-authorization for inpatient stays or major imaging; bring passport + insurance card + GOP.",
                zh: "预约前致电保司 24 小时客服确认目标公立国际部在当期直付名单内，住院或大额影像提前申请书面 GOP；就诊带齐有效护照、保险卡与 GOP。",
                fr: "Appelez votre assureur 24h/24 pour confirmer le réseau et obtenir une GOP ; apportez passeport, carte d’assurance et GOP.",
                ja: "予約前に保険会社24時間窓口で提携可否と入院・高額検査のGOP要否を確認し、当日はパスポート・保険証・GOPを持参してください。",
                ru: "До визита позвоните страховщику, подтвердите сеть и запросите GOP для госпитализации или крупной диагностики.",
                es: "Llama a tu aseguradora 24 h antes para confirmar red y solicitar GOP en ingresos o pruebas mayores; lleva pasaporte, tarjeta y GOP.",
                ko: "예약 전 보험사 24시간 센터에서 제휴 여부와 입원·고액 영상 GOP 사전승인을 확인하고 여권·보험카드·GOP를 지참하세요.",
                de: "Vorab 24h-Hotline der Versicherung kontaktieren, Netzwerk prüfen und GOP für stationäre/größere Untersuchungen einholen."
            )
        ),
        LioCarePrepItem(
            id: "claim-einvoice",
            category: .payAndClaim,
            title: LioCareCopy(
                en: "Collect Official Medical E-Invoice + Itemized Bill",
                zh: "离院前集齐《医疗收费电子票据》与《费用明细清单》",
                fr: "Facture électronique officielle + détail complet",
                ja: "公式「医療費電子領収書」と「明細一覧」を当日入手",
                ru: "Электронный медсчёт и детализация (не только чек POS)",
                es: "Factura médica electrónica oficial y desglose",
                ko: "공식 전자 의료영수증 + 세부 내역서 당일 수령",
                de: "Offizielle E-Rechnung & Einzelaufstellung sichern"
            ),
            detail: LioCareCopy(
                en: "Under MOF Notice Cai Zong [2019] No. 29, public hospital e-invoices carry full legal equivalence with QR verification. Payment screenshots alone are rejected by insurers.",
                zh: "依财政部财综〔2019〕29号规定，公立医院电子票据与纸质发票同等有效并支持官方扫码查验；仅凭刷卡小票或支付截图无法理赔。",
                fr: "Selon Cai Zong [2019] n° 29, la facture électronique publique a valeur légale vérifiable par QR ; un ticket CB ou Alipay seul ne suffit pas.",
                ja: "財政部規定（財綜〔2019〕29号）により電子医療領収書は紙と同等の法的効力を持ちQR検証可能です。決済スクショのみでは請求不可。",
                ru: "По реформе Cai Zong [2019] № 29 электронный счёт госбольницы равнозначен бумажному и проверяется по QR; чека терминала недостаточно.",
                es: "Según Cai Zong [2019] n.º 29, la factura electrónica equivale al papel y es verificable por QR; los comprobantes de tarjeta solos no bastan.",
                ko: "재정부 규정(재종〔2019〕29호)상 공립병원 전자영수증은 종이 영수증과 동일 효력 및 QR 검증을 지원합니다. 카드 전표만으로는 청구 불가.",
                de: "Gemäß Cai Zong [2019] Nr. 29 ist die staatliche E-Rechnung rechtlich gleichwertig und per QR prüfbar; Kartenzahlungsbelege allein reichen nicht."
            )
        ),
        LioCarePrepItem(
            id: "claim-poa",
            category: .payAndClaim,
            title: LioCareCopy(
                en: "English summaries & signed Power of Attorney for proxy copies",
                zh: "英文摘要提前申请与病历复印授权委托规范",
                fr: "Résumés anglais & procuration signée pour copies",
                ja: "英文サマリー申請・代理複写の委任状ルール",
                ru: "Английская выписка и доверенность на копии",
                es: "Resúmenes en inglés y poder firmado para copias",
                ko: "영문 요약본 사전 신청 및 대리 복사 위임장",
                de: "Englischer Bericht & Vollmacht für Aktenkopien"
            ),
            detail: LioCareCopy(
                en: "Request English summaries at check-in in public IMS (standard clinics issue Chinese only). Third-party record pickup requires both valid physical IDs plus a signed Power of Attorney.",
                zh: "英文摘要须在国际部报到时提前申请（普通门诊默认全中文）；委托他人复印领取病历必须提供双方有效证件及本人亲笔签字《授权委托书》。",
                fr: "Demandez le résumé anglais dès l’accueil IMC (cliniques standard en chinois). Le retrait par tiers exige les deux pièces d’identité et une procuration signée.",
                ja: "英文要約は国際部受付時に事前申請（一般外来は中国語のみ）。代理でのカルテ複写は双方身分証と自筆委任状が必要です。",
                ru: "Запрашивайте выписку на английском при регистрации в IMC (обычные отделения — только китайский). Копии представителю — строго по подписанной доверенности.",
                es: "Solicita resumen en inglés al registrarte en IMC (clínicas generales solo chino). Copias por terceros exigen ambos documentos y poder firmado.",
                ko: "영문 요약본은 국제부 접수 시 미리 신청하세요(일반 외래는 중국어 기본). 대리 복사는 양측 신분증과 자필 위임장이 필요합니다.",
                de: "Englische Zusammenfassung beim IMC-Check-in anfragen (Standardambulanzen nur Chinesisch). Aktenkopie durch Dritte nur mit beiden Ausweisen & Vollmacht."
            )
        ),
        LioCarePrepItem(
            id: "checkup-fasting",
            category: .checkupAdmin,
            title: LioCareCopy(
                en: "Checkup cancel deadlines, fasting notice & payment backups",
                zh: "体检改约时限、空腹行政须知与多元支付兜底",
                fr: "Délais d’annulation, consignes de jeûne et paiements",
                ja: "健診キャンセル期限・絶食案内と複数決済手段",
                ru: "Сроки отмены чекапа, правила натощак и оплата",
                es: "Plazos de cancelación, ayuno y respaldos de pago",
                ko: "검진 취소 마감·금식 안내 및 다중 결제 수단",
                de: "Stornofristen, Nüchtern-Hinweise & Zahlungs-Backups"
            ),
            detail: LioCareCopy(
                en: "Follow your hospital's written fasting/bladder-filling notice and day-prior cancel cutoff (e.g., 16:00 at HKU-SZH); never self-adjust regular prescriptions — ask your physician. Carry Alipay/WeChat + Visa/Mastercard + RMB cash.",
                zh: "严格遵照医院书面《体检须知》执行空腹/憋尿及前一日改约截止（如港大深圳医院 16:00）；绝不自行停药调药，须提前咨询执业医师。备齐支付宝/微信、国际卡及人民币现金。",
                fr: "Suivez la notice écrite de l’hôpital (jeûne, annulation la veille, ex. 16h00 à HKU-SZH) sans modifier vos traitements sans avis médical. Prévoyez Alipay/WeChat, carte et RMB.",
                ja: "絶食・蓄尿や前日変更期限（例：港大深圳医院は16:00）は病院の公式案内書に従い、常用薬の自己判断中止は厳禁。Alipay/WeChat・国際カード・人民元現金を併携。",
                ru: "Соблюдайте письменную памятку больницы (натощак, отмена до 16:00 в HKU-SZH) и не отменяйте лекарства сами. Возьмите Alipay/WeChat, карту и наличные RMB.",
                es: "Sigue el aviso escrito del hospital (ayuno, cancelación el día previo, p. ej. 16:00 en HKU-SZH) y nunca ajustes medicación sin médico. Lleva Alipay/WeChat, tarjeta y RMB.",
                ko: "금식·소변 참기 및 전날 취소 마감(예: 홍콩대 선전병원 16:00)은 병원 공식 안내문을 따르고 복용 약물을 임의 중단하지 마세요. 알리페이·위챗·카드·위안화 현금을 준비하세요.",
                de: "Schriftliche Klinikhinweise zu Nüchternheit und Vortags-Storno (z. B. 16:00 HKU-SZH) beachten; Medikamente nie eigenmächtig absetzen. Alipay/WeChat, Karte & RMB mitführen."
            )
        ),
        LioCarePrepItem(
            id: "checkup-mri",
            category: .checkupAdmin,
            title: LioCareCopy(
                en: "MRI/CT metal removal, implant cards & pregnancy disclosure",
                zh: "MRI/CT 金属摘除、植入物证明与孕期提前申报",
                fr: "IRM/Scanner : métaux, carte d’implant et grossesse",
                ja: "MRI/CT 金属除去・体内インプラント証明・妊娠申告",
                ru: "МРТ/КТ: снятие металла, паспорт импланта и беременность",
                es: "RM/TC: retirar metales, tarjeta de implante y embarazo",
                ko: "MRI/CT 금속 제거·체내 삽입물 카드·임신 사전 고지",
                de: "MRT/CT: Metall ablegen, Implantatausweis & Schwangerschaft"
            ),
            detail: LioCareCopy(
                en: "Wear metal-free cotton clothes, lock phones/cards/keys outside MRI rooms, bring manufacturer implant cards for any internal device, and notify staff upfront if pregnant or trying to conceive.",
                zh: "穿着无金属纯棉衣物，进 MRI 室前将手机/磁卡/钥匙存入室外储物柜；体内有任何植入物须携带厂商材质卡提前申报；怀孕或备孕务必在报到第一步告知前台与放射科。",
                fr: "Portez du coton sans métal, laissez téléphones/cartes hors de la salle IRM, apportez la carte d’implant et signalez toute grossesse dès l’accueil.",
                ja: "金属のない綿服で受診し、MRI室にはスマホ・磁気カード・鍵を持ち込まないこと。体内機器はメーカー証明を携行し、妊娠・妊活中は受付時に必ず申告。",
                ru: "Наденьте хлопковую одежду без металла, оставьте телефон и карты вне кабинета МРТ, возьмите паспорт импланта и заранее сообщите о беременности.",
                es: "Usa ropa de algodón sin metal, guarda móvil y tarjetas fuera de la sala de RM, lleva tarjeta de implante y avisa de embarazo al registrarte.",
                ko: "금속 없는 면 의류를 입고 MRI실 외부에 휴대폰·카드·열쇠를 보관하세요. 체내 삽입물 제조사 카드를 지참하고 임신·임신 준비 중이면 접수 즉시 알리세요.",
                de: "Metallfreie Baumwollkleidung tragen, Handy/Karten vor MRT einschließen, Implantatausweis mitbringen und Schwangerschaft direkt am Empfang melden."
            )
        ),
        LioCarePrepItem(
            id: "wellness-natcm",
            category: .culturalWellness,
            title: LioCareCopy(
                en: "Non-clinical cultural wellness boundary (NATCM 2023)",
                zh: "非医疗康养文化体验法定红线（2023 规范）",
                fr: "Limites légales du bien-être non médical (NATCM 2023)",
                ja: "非医療ウェルネス施設との法的境界（NATCM 2023）",
                ru: "Правовая граница немедицинского велнеса (NATCM 2023)",
                es: "Límites del bienestar cultural no médico (NATCM 2023)",
                ko: "비의료 웰니스·문화 체험의 법적 경계 (NATCM 2023)",
                de: "Gesetzliche Grenze nicht-medizinischer Wellness (NATCM 2023)"
            ),
            detail: LioCareCopy(
                en: "Commercial massage and foot-bath venues are strictly leisure-only (zero curative claims) and barred from acupuncture, bloodletting, forceful spinal manipulation, or prescribing herbs. Public TCM heritage museums offer pressure-free history (BUCM closed Sun/Mon; Guangdong TCM Museum closed Fri).",
                zh: "商业推拿、足浴与非医疗养生馆仅为休闲文化体验（无治病疗效），法禁针刺、放血、强力脊柱“扳法”与开具方剂。了解传统医药历史可预约公立博物馆（北中医博物馆周日周一闭馆，广东中医药博物馆逢周五闭馆）。",
                fr: "Les salons de massage et bains de pieds sont purement récréatifs (zéro promesse curative) : acupuncture, saignée et manipulations vertébrales forcées y sont interdites.",
                ja: "商業推拿・足浴は純粋なレジャー体験であり治療効能はありません（鍼・瀉血・強い矯正・処方は禁止）。公立中医薬博物館見学も安心です（広東は金曜休館）。",
                ru: "Коммерческие салоны массажа и ножных ванн — исключительно досуг без лечебных заявлений; акупунктура, кровопускание и силовые правки запрещены.",
                es: "Los salones comerciales de masaje y baños de pies son recreativos (sin fines curativos) y tienen prohibida acupuntura, sangría o manipulaciones forzadas.",
                ko: "상업 추나·족욕 업소는 순수 휴식 문화 체험이며 치료 효능이 없습니다(침술·사혈·강한 척추 교정·처방 금지). 공립 중의약 박물관 관람도 안전합니다.",
                de: "Kommerzielle Massage- und Fußbad-Studios dienen rein der Entspannung ohne Heilanspruch; Akupunktur, Aderlass oder ruckartige Wirbelsäulengriffe sind untersagt."
            )
        ),
        LioCarePrepItem(
            id: "wellness-prepaid",
            category: .culturalWellness,
            title: LioCareCopy(
                en: "Pay-per-visit rule (2024 Decree 778) & bathhouse passport check-in",
                zh: "康养消费单次结清防坑（2024 条例）与洗浴过夜护照登记",
                fr: "Paiement à la séance (2024) & passeport en bains 24h",
                ja: "都度払い推奨（2024条例）と24時間浴場のパスポート登録",
                ru: "Разовая оплата (2024) и паспорт в круглосуточных банях",
                es: "Pago por sesión (2024) y pasaporte en baños 24 h",
                ko: "단건 결제 권장(2024 조례) 및 24시간 목욕탕 여권 등록",
                de: "Einzelzahlung (2024) & Passpflicht in 24h-Badehäusern"
            ),
            detail: LioCareCopy(
                en: "Short-term travelers should always pay per visit and decline large prepaid top-up cards (report disputes via 12315). Overnight stays at 24h bath centers require your valid physical passport, and Chinese public hot springs require swimwear.",
                zh: "短期访客坚持“单次消费、当次结清”，婉拒大额充值卡（纠纷拨 12315）；24 小时洗浴中心过夜须带有效护照实体本实名登记，中国公共温泉多须着泳衣入池。",
                fr: "Payez toujours à la séance et refusez les cartes prépayées élevées (litiges au 12315). Passer la nuit dans un centre de bains 24h exige le passeport ; maillot requis dans les sources chaudes.",
                ja: "短期旅行者は都度払いを徹底し高額プリペイド勧誘を断りましょう（トラブルは12315）。24時間大型浴場の宿泊にはパスポート実物必携、中国の公共温泉は水着着用が一般的です。",
                ru: "Оплачивайте разовые визиты и отказывайтесь от крупных предоплатных карт (жалобы в 12315). Для ночёвки в круглосуточных банях нужен паспорт; в горячих источниках обязателен купальник.",
                es: "Paga siempre por sesión y rechaza recargas prepago grandes (quejas al 12315). Pernoctar en baños 24 h exige pasaporte y las aguas termales públicas requieren bañador.",
                ko: "단기 방문객은 단건 결제를 우선하고 고액 선불카드 가입을 거절하세요(분쟁 시 12315). 24시간 대형 목욕탕 숙박은 여권 실물이 필요하며 중국 공용 온천은 수영복 착용이 일반적입니다.",
                de: "Kurzbesucher sollten einzeln zahlen und hohe Prepaid-Karten ablehnen (Beschwerden an 12315). Übernachtung in 24h-Badezentren erfordert Reisepass; öffentliche Thermalbäder verlangen Badekleidung."
            )
        ),
    ]

    // MARK: - 120 / 12320 / 12345 / 12315 Hotline Triage

    public static let hotlines: [LioCareHotline] = [
        LioCareHotline(
            number: "120",
            isEmergency: true,
            title: LioCareCopy(
                en: "120 — Medical Emergency Ambulance (24/7)",
                zh: "120 — 全国医疗急救电话（24 小时）",
                fr: "120 — Ambulance d’urgence médicale (24h/24)",
                ja: "120 — 医療救急車（24時間）",
                ru: "120 — Скорая медицинская помощь (24/7)",
                es: "120 — Ambulancia de urgencias médicas (24 h)",
                ko: "120 — 의료 응급 구급차 (24시간)",
                de: "120 — Medizinischer Notruf / Rettungswagen (24/7)"
            ),
            purpose: LioCareCopy(
                en: "Acute or life-threatening emergencies. Ambulances transport to the nearest capable ER (never wait for routine IMS booking).",
                zh: "突发危重症或严重外伤第一时间直拨；救护车就近送往具备急救能力的医院急诊科，切勿等待国际门诊预约。",
                fr: "Urgences aiguës ou vitales ; l’ambulance transporte aux urgences les plus proches sans attendre de rendez-vous IMC.",
                ja: "急性重症・重大外傷時に即通報。救急車は最寄りの対応救急外来へ搬送します（国際部予約待機は厳禁）。",
                ru: "Острые и угрожающие жизни состояния; скорая везёт в ближайшую дежурную приёмную, не ждите записи в IMC.",
                es: "Emergencias agudas o vitales; la ambulancia lleva a urgencias más cercanas sin esperar cita en IMC.",
                ko: "급성 중증·심각한 외상 시 즉시 신고. 구급차는 가장 가까운 응급실로 이송합니다(국제부 예약 대기 금지).",
                de: "Akute oder lebensbedrohliche Notfälle; Rettungswagen fahren zur nächstgelegenen Notaufnahme."
            ),
            dialTip: LioCareCopy(
                en: "Ask a nearby Chinese speaker or hotel desk to read your exact Chinese street address and entrance gate.",
                zh: "紧急时请身边中文人士或酒店前台向调度员报出精确中文街道地址、大门地标与回拨电话。",
                fr: "Demandez à une personne sinophone ou à l’hôtel de donner l’adresse exacte en chinois et le numéro de rappel.",
                ja: "周囲の中国語話者やホテルフロントに正確な中国語住所と連絡先を伝えてもらってください。",
                ru: "Попросите китайскоговорящего рядом или отель назвать точный адрес на китайском и телефон.",
                es: "Pide a alguien que hable chino o al hotel indicar la dirección exacta en chino y número de contacto.",
                ko: "주변 중국어 가능자나 호텔 프런트에 정확한 중국어 주소와 연락처 전달을 요청하세요.",
                de: "Chinesischsprachige Personen oder das Hotel bitten, die genaue chinesische Adresse durchzugeben."
            )
        ),
        LioCareHotline(
            number: "12320",
            isEmergency: false,
            title: LioCareCopy(
                en: "12320 — Public Health Hotline",
                zh: "12320 — 地方公共卫生公益热线",
                fr: "12320 — Ligne publique d’information santé",
                ja: "12320 — 公衆衛生インフォメーション",
                ru: "12320 — Линия общественного здравоохранения",
                es: "12320 — Línea pública de información sanitaria",
                ko: "12320 — 공중위생 안내 핫라인",
                de: "12320 — Hotline für öffentliche Gesundheitsinfo"
            ),
            purpose: LioCareCopy(
                en: "Non-emergency public health policy and hospital admin guidance (integrated with 12345 in several cities).",
                zh: "非紧急公共卫生政策与就医行政流程咨询（部分城市已与 12345 整合联动）；切勿替代 120 急救。",
                fr: "Informations non urgentes de santé publique et démarches hospitalières (souvent intégrée au 12345).",
                ja: "非緊急の公衆衛生政策・病院手続き案内（一部都市では12345と統合）。救急時は必ず120番。",
                ru: "Неэкстренные вопросы здравоохранения и порядка обращения в больницы (в ряде городов объединена с 12345).",
                es: "Consultas no urgentes de políticas sanitarias y trámites hospitalarios (integrada con 12345 en varias ciudades).",
                ko: "비응급 공중위생 정책 및 병원 행정 안내(일부 도시는 12345와 통합 운영). 응급 시에는 반드시 120.",
                de: "Nicht-dringende Auskünfte zu Gesundheitspolitik und Klinikverwaltung (oft mit 12345 verknüpft)."
            ),
            dialTip: LioCareCopy(
                en: "Add city area code (e.g., 010, 021) when calling from a roaming or out-of-city SIM.",
                zh: "使用外地或境外漫游手机号拨打时需加拨当地区号（如北京 010、上海 021）。",
                fr: "Ajoutez l’indicatif local (ex. 010, 021) avec une SIM étrangère ou d’une autre ville.",
                ja: "海外ローミングや市外SIMからかける場合は市外局番（北京010、上海021等）を付加。",
                ru: "При звонке в роуминге или из другого города добавьте код города (напр. 010, 021).",
                es: "Añade prefijo local (p. ej. 010, 021) desde una SIM en itinerancia o de otra ciudad.",
                ko: "해외 로밍이나 타 지역 유심으로 걸 때는 지역번호(베이징 010, 상하이 021 등)를 앞에 붙이세요.",
                de: "Bei Roaming- oder ortsfremder SIM die Ortsvorwahl (z. B. 010, 021) vorwählen."
            )
        ),
        LioCareHotline(
            number: "12345",
            isEmergency: false,
            title: LioCareCopy(
                en: "12345 — Multilingual Municipal Service",
                zh: "12345 — 多语种政务便民服务热线",
                fr: "12345 — Ligne municipale multilingue",
                ja: "12345 — 多言語行政サービス（非緊急）",
                ru: "12345 — Многоязычная городская линия",
                es: "12345 — Línea municipal multilingüe",
                ko: "12345 — 다국어 시정부 민원·안내",
                de: "12345 — Mehrsprachige Service-Hotline"
            ),
            purpose: LioCareCopy(
                en: "Non-emergency hospital wayfinding referrals, multilingual assistance (24/7 in Beijing/Shanghai), and public complaints.",
                zh: "非紧急就医导航、多语种政务咨询与公共投诉（北京、上海等主要城市常态化提供 24 小时外语坐席）。",
                fr: "Orientation non urgente, assistance municipale multilingue 24h/24 (Pékin/Shanghai) et réclamations.",
                ja: "非緊急の医療機関案内・行政相談・苦情受付（北京・上海では24時間英語等多言語対応あり）。",
                ru: "Неэкстренная помощь по городским и медуслугам (в Пекине и Шанхае 24/7 на нескольких языках).",
                es: "Orientación no urgente, asistencia multilingüe 24 h en Pekín/Shanghái y quejas administrativas.",
                ko: "비응급 병원 안내, 다국어 행정 지원(베이징·상하이 24시간 영어 등) 및 공공 민원 접수.",
                de: "Nicht-dringende Wegweiserhilfe, mehrsprachiger Bürgerservice (24/7 in Peking/Shanghai) und Beschwerden."
            ),
            dialTip: LioCareCopy(
                en: "Request foreign-language service via voice prompt; prefix area code (010/021/020/0755) on roaming SIMs.",
                zh: "接通后按语音提示或用外语请求转接外语坐席；漫游号加拨当地区号（010/021/020/0755）。",
                fr: "Demandez l’opérateur en langue étrangère ; ajoutez l’indicatif local (010/021/020/0755) en itinérance.",
                ja: "音声案内または英語で外語窓口を依頼。ローミング時は市外局番（010/021/020/0755）を付加。",
                ru: "Запросите оператора на иностранном языке; в роуминге добавьте код города (010/021/020/0755).",
                es: "Solicita operador en inglés en el menú vocal; en roaming añade prefijo (010/021/020/0755).",
                ko: "음성 안내에 따라 외국어 상담원을 요청하세요. 로밍 유심은 지역번호(010/021/020/0755)를 붙입니다.",
                de: "Im Sprachmenü Fremdsprachen-Desk anfordern; bei Roaming Ortsvorwahl (010/021/020/0755) vorwählen."
            )
        ),
        LioCareHotline(
            number: "12315",
            isEmergency: false,
            title: LioCareCopy(
                en: "12315 — Consumer Rights & Anti-Fraud",
                zh: "12315 — 全国市场监管消费者维权热线",
                fr: "12315 — Protection des consommateurs",
                ja: "12315 — 消費者権益保護・不正取引通報",
                ru: "12315 — Защита прав потребителей",
                es: "12315 — Defensa del consumidor",
                ko: "12315 — 소비자 권익 보호·부당거래 신고",
                de: "12315 — Verbraucherschutz & Beschwerden"
            ),
            purpose: LioCareCopy(
                en: "Report commercial escort overcharging, illegal slot scalping, prepaid card refund refusals, or false curative advertising.",
                zh: "举报商业陪诊乱收费、虚假疗效宣传、非医疗养生馆违规行医或预付卡拒绝退费。",
                fr: "Signalez surfacturations d’accompagnants, fausses promesses curatives ou refus de remboursement prépayé.",
                ja: "商業付添の不当請求、虚偽効能広告、プリペイド返金拒否などの消費者トラブル通報窓口です。",
                ru: "Жалобы на скрытые наценки сопровождающих, ложные лечебные обещания и отказ вернуть предоплату.",
                es: "Denuncia cobros abusivos de acompañantes, publicidad curativa falsa o negativa a reembolsar tarjetas prepago.",
                ko: "상업 동행 바가지요금, 허위 치료 광고, 선불카드 환불 거부 등 소비자 피해 신고 창구입니다.",
                de: "Meldung von Begleit-Überteuerung, falschen Heilversprechen oder verweigerten Prepaid-Erstattungen."
            ),
            dialTip: LioCareCopy(
                en: "Save written contracts, price menu photos, official invoices, and chat logs; also available via 12315 WeChat mini-program.",
                zh: "务必保留书面合同、价目表照片、收款凭证与聊天记录；亦可通过微信“全国12315”小程序提交证据。",
                fr: "Conservez contrat écrit, photos des tarifs et factures ; aussi disponible via le mini-programme WeChat 12315.",
                ja: "契約書・料金表写真・領収書・チャット履歴を保管し、WeChat公式「全国12315」ミニプログラムでも申告可能。",
                ru: "Сохраняйте договор, фото прайса и платёжные документы; доступно также в мини-программе WeChat 12315.",
                es: "Conserva contrato, fotos de precios y facturas; también disponible en el miniprograma WeChat 12315.",
                ko: "서면 계약서, 가격표 사진, 결제 영수증과 대화 내역을 보관하고 위챗 ‘전국12315’ 미니프로그램으로도 접수 가능합니다.",
                de: "Vertrag, Preisfotos und Belege aufbewahren; auch über das offizielle 12315-WeChat-Miniprogramm nutzbar."
            )
        ),
    ]

    // MARK: - 4 High-Contrast BrightFace Pure Simplified Chinese Hospital Front-Desk ShowCards
    // Strict invariants: ZERO Latin letters, ZERO Kana/Hangul/Cyrillic, single 您好 (== 1), single 谢谢/多谢/感谢 (== 1).

    public static let showCards: [LioCareShowCard] = [
        LioCareShowCard(
            id: "passport-registration",
            title: LioCareCopy(
                en: "Foreign Passport Profile & Counter Card",
                zh: "外籍护照建档挂号卡",
                fr: "Carte passeport étranger (accueil)",
                ja: "外国パスポート初回登録・受付カード",
                ru: "Карточка регистрации по паспорту",
                es: "Tarjeta de registro con pasaporte",
                ko: "외국 여권 초진 등록·접수 카드",
                de: "Ausländischer Pass — Anmeldekarte"
            ),
            subtitle: LioCareCopy(
                en: "Show at hospital lobby manual counter or IMS reception desk",
                zh: "在医院大厅人工窗口或国际医疗部服务台出示",
                fr: "À montrer au guichet manuel du hall ou à l’accueil IMC",
                ja: "病院ロビーの有人窓口または国際医療部受付で提示",
                ru: "Покажите в окне ручной регистрации или на стойке IMC",
                es: "Mostrar en ventanilla manual del vestíbulo o recepción IMC",
                ko: "병원 로비 대면 접수 창구 또는 국제의료부 데스크에 제시",
                de: "Am manuellen Schalter in der Halle oder am IMC-Empfang zeigen"
            ),
            presentation: .frontDesk,
            mainZH: "外籍护照首次建档与人工挂号",
            detailsZH: [
                "我持有效护照，自助机无法识读证件。",
                "请问人工建档窗口和国际医疗部服务台在哪里？",
                "请按护照英文姓名顺序录入，并协助提供就诊编号。",
            ],
            noteZH: "纯行政窗口沟通卡，不涉及临床诊疗。",
            travelerGloss: LioCareCopy(
                en: "First-time foreign passport registration: self-service kiosks cannot scan my passport. Where is the manual registration counter or IMS desk? Please match my exact passport name order and share my patient ID.",
                zh: "外籍护照首次人工建档挂号：自助机无法识读护照，请指引人工窗口或国际医疗部服务台，并按护照姓名顺序建档。",
                fr: "Première inscription avec passeport étranger : la borne ne le lit pas. Où est le guichet manuel ou l’accueil IMC ? Merci de respecter l’ordre exact du nom et d’indiquer mon numéro de dossier.",
                ja: "外国パスポートでの初回登録です。自動機で読み取れないため有人窓口または国際部受付の場所を教えてください。氏名順の一致と診察番号の案内をお願いします。",
                ru: "Первичная регистрация по иностранному паспорту: терминал его не считывает. Подскажите окно ручной регистрации или стойку IMC и оформите карту с точным написанием имени.",
                es: "Registro inicial con pasaporte extranjero: el quiosco no lo lee. ¿Dónde está la ventanilla manual o recepción IMC? Por favor, mantengan el orden exacto del nombre y mi número de paciente.",
                ko: "외국 여권 초진 등록입니다. 키오스크 인식이 불가하여 대면 접수 창구 또는 국제의료부 위치를 안내해 주시고 여권 영문명 순서대로 등록번호를 알려주세요.",
                de: "Erstanmeldung mit ausländischem Reisepass: Der Automat liest ihn nicht. Wo ist der manuelle Schalter oder das IMC? Bitte exakte Pass-Namensfolge und Patienten-ID angeben."
            ),
            travelerNote: LioCareCopy(
                en: "Administrative front-desk card only — strictly non-clinical.",
                zh: "纯行政窗口沟通卡，不涉及任何临床诊疗。",
                fr: "Carte administrative de guichet uniquement — strictement non clinique.",
                ja: "行政・受付窓口専用のコミュニケーションカードです（非臨床）。",
                ru: "Только административная карточка для регистратуры — строго неклиническая.",
                es: "Tarjeta administrativa de ventanilla únicamente — estrictamente no clínica.",
                ko: "행정·접수 창구 전용 소통 카드입니다(엄격한 비임상).",
                de: "Ausschließlich nicht-klinische Verwaltungs- und Schalterkarte."
            )
        ),
        LioCareShowCard(
            id: "insurance-gop",
            title: LioCareCopy(
                en: "International Insurance Direct-Billing & GOP Card",
                zh: "国际商保直付确认卡",
                fr: "Carte tiers payant assurance & GOP",
                ja: "国際商業保険 直接決済・GOP確認カード",
                ru: "Карточка прямого расчёта и GOP",
                es: "Tarjeta de pago directo y garantía GOP",
                ko: "국제 상업보험 직불·GOP 확인 카드",
                de: "Internationale Versicherung & GOP"
            ),
            subtitle: LioCareCopy(
                en: "Show at the hospital Commercial Insurance Desk before checkout",
                zh: "在医院国际医疗部商业保险专窗出示",
                fr: "À présenter au guichet d’assurance commerciale de l’hôpital",
                ja: "病院の商業医療保険専用窓口で提示",
                ru: "Покажите в окне коммерческого страхования больницы",
                es: "Mostrar en la ventanilla de seguros comerciales del hospital",
                ko: "병원 국제의료부 상업보험 전용 창구에 제시",
                de: "Am Schalter für internationale Krankenversicherungen zeigen"
            ),
            presentation: .frontDesk,
            mainZH: "国际商业医疗保险直付核验与担保函确认",
            detailsZH: [
                "我持有国际商业医疗保险卡，请指引商业保险专窗。",
                "请协助确认本院国际医疗部是否在直付合作范围内，以及是否需要提前向保险公司申请担保函。",
                "免赔额及自付部分我可现场结算。",
            ],
            noteZH: "纯保险行政与结算确认卡，不含任何医疗建议。",
            travelerGloss: LioCareCopy(
                en: "I hold international commercial health insurance. Please direct me to the Commercial Insurance Desk to confirm whether direct billing is active and whether a Guarantee of Payment (GOP) is required. I will pay any deductible or co-pay onsite.",
                zh: "国际商业医疗保险直付确认：请指引商业保险专窗，核验当期直付合作资格与担保函（GOP）要求，免赔额与自付部分可现场支付。",
                fr: "Je dispose d’une assurance santé internationale. Où se trouve le guichet dédié pour vérifier le tiers payant et la lettre GOP ? Je réglerai la franchise sur place.",
                ja: "国際商業医療保険を保有しています。商業保険窓口へ案内いただき、直接決済の対象可否と支払保証書（GOP）要否の確認をお願いします。自己負担分は現地精算します。",
                ru: "У меня международная медицинская страховка. Подскажите окно страхования для проверки прямого расчёта и необходимости GOP. Франшизу и доплату внесу на месте.",
                es: "Tengo seguro médico comercial internacional. Indíqueme la ventanilla de seguros para confirmar pago directo y si se requiere GOP. Pagaré deducible o copago en el lugar.",
                ko: "국제 상업 의료보험을 보유하고 있습니다. 상업보험 전용 창구를 안내해 주시고 직불 적용 여부와 지급보증서(GOP) 필요 여부를 확인해 주세요. 본인부담금은 현장 결제합니다.",
                de: "Ich habe eine internationale Krankenversicherung. Bitte zeigen Sie mir den Versicherungsschalter zur Klärung von Direktabrechnung und GOP. Selbstbehalt zahle ich vor Ort."
            ),
            travelerNote: LioCareCopy(
                en: "Insurance & billing administration card only — zero medical advice.",
                zh: "纯保险行政与结算确认卡，不含任何医疗建议。",
                fr: "Carte administrative d’assurance uniquement — aucun avis médical.",
                ja: "保険・精算手続き専用カードです（医療助言なし）。",
                ru: "Только административная карточка по страховке — без медсоветов.",
                es: "Tarjeta administrativa de seguro y cobro — cero asesoramiento médico.",
                ko: "보험·정산 행정 확인 전용 카드입니다(의료 조언 없음).",
                de: "Reine Versicherungs- und Abrechnungskarte — keine medizinische Beratung."
            )
        ),
        LioCareShowCard(
            id: "records-einvoice",
            title: LioCareCopy(
                en: "English Summary, Record Copy & E-Invoice Card",
                zh: "英文病历与发票复印申请卡",
                fr: "Carte facture électronique & copie de dossier",
                ja: "英文サマリー・カルテ複写・電子領収書カード",
                ru: "Карточка электронного счёта и копии карты",
                es: "Tarjeta de factura electrónica y copias",
                ko: "전자영수증·기록 복사·영문 요약본 카드",
                de: "E-Rechnung, Aktenkopie & englischer Bericht"
            ),
            subtitle: LioCareCopy(
                en: "Show at cashier or medical records window for overseas insurance claims",
                zh: "在收费窗口或病历复印窗口出示（用于境外理赔）",
                fr: "À présenter en caisse ou au service des dossiers médicaux",
                ja: "会計窓口またはカルテ複写窓口で提示（海外保険請求用）",
                ru: "Покажите в кассе или окне копирования медицинских записей",
                es: "Mostrar en caja o ventanilla de copias para reembolso exterior",
                ko: "수납 창구 또는 의무기록 복사 창구에 제시(해외 보험 청구용)",
                de: "An der Kasse oder am Aktenkopie-Schalter für Erstattungen zeigen"
            ),
            presentation: .frontDesk,
            mainZH: "医疗收费电子票据、费用明细清单及病历复印申请",
            detailsZH: [
                "我需要办理境外商业保险事后理赔，请问收费专窗与病历复印窗口在哪里？",
                "请协助提供医疗收费电子票据、逐项费用明细清单，以及门急诊病历或检查报告复印件。",
                "请问是否支持申请英文版就诊摘要，以及大致领取时间？",
            ],
            noteZH: "如委托他人代办，我将按院方规定提供双方有效证件及本人签字授权委托书。",
            travelerGloss: LioCareCopy(
                en: "For overseas insurance reimbursement, please direct me to the billing and medical-record copying counters for my official Electronic Medical Invoice, itemized fee list, record copies, and to ask about English summary availability and turnaround.",
                zh: "境外商保理赔资料申请：请指引收费专窗与病历复印窗口，协助获取电子票据、费用明细清单、病历复印件，并询问英文摘要办理及领取时间。",
                fr: "Pour un remboursement d’assurance à l’étranger, merci d’indiquer les guichets de facturation et de copies afin d’obtenir la facture électronique officielle, le détail, les copies et un éventuel résumé en anglais.",
                ja: "海外保険請求のため、公式電子医療領収書・詳細明細・カルテや検査報告の複写、ならびに英文要約の申請可否と受取時期を確認できる窓口をご案内ください。",
                ru: "Для возмещения по зарубежной страховке подскажите кассу и окно копирования для получения электронного счёта, детализации, копий документов и уточнения сроков выписки на английском.",
                es: "Para reembolso de seguro extranjero, indíqueme caja y archivo para obtener factura electrónica oficial, desglose, copias de registros y disponibilidad de resumen en inglés.",
                ko: "해외 보험 청구를 위해 공식 전자 의료영수증, 세부 내역서, 기록·검사지 사본 발급 창구와 영문 요약본 신청 가능 여부·소요 기간을 안내해 주세요.",
                de: "Für meine Auslandserstattung benötige ich Kasse und Aktenstelle für die offizielle E-Rechnung, Einzelaufstellung, Aktenkopien sowie Auskunft zu einem englischen Bericht."
            ),
            travelerNote: LioCareCopy(
                en: "Proxy record copying requires both valid physical IDs plus a signed Power of Attorney.",
                zh: "委托他人代办病历复印须提供双方有效证件及患者本人亲笔签字《授权委托书》。",
                fr: "Le retrait de copies par un tiers exige les deux pièces d’identité et une procuration signée.",
                ja: "第三者による代理複写には双方の有効身分証と本人自筆の委任状が必要です。",
                ru: "Копирование записей представителем требует оба удостоверения и подписанную доверенность.",
                es: "Las copias por terceros requieren ambos documentos válidos y un poder firmado.",
                ko: "제3자 대리 복사 시 양측 유효 신분증과 본인 자필 위임장이 필수입니다.",
                de: "Aktenkopien durch Bevollmächtigte erfordern beide gültigen Ausweise und eine unterschriebene Vollmacht."
            )
        ),
        LioCareShowCard(
            id: "emergency-120-help",
            title: LioCareCopy(
                en: "Emergency 120 & Language Help Admin Card",
                zh: "紧急 120 与语言协助行政卡",
                fr: "Carte d’urgence 120 & assistance langue",
                ja: "緊急120通報・言語サポート依頼カード",
                ru: "Экстренная карточка 120 и помощь с языком",
                es: "Tarjeta de urgencia 120 y asistencia de idioma",
                ko: "긴급 120 신고 및 언어 지원 요청 카드",
                de: "Notfall 120 & Sprachhilfe-Karte"
            ),
            subtitle: LioCareCopy(
                en: "Show immediately to a bystander, hotel staff, or hospital lobby desk",
                zh: "突发紧急情况立即向身边路人、酒店前台或导医台出示",
                fr: "À montrer immédiatement à un passant, à l’hôtel ou à l’accueil",
                ja: "緊急時に周囲の方・ホテル・病院案内デスクへ即座に提示",
                ru: "Немедленно покажите прохожему, персоналу отеля или на стойке",
                es: "Mostrar de inmediato a un transeúnte, recepción de hotel o vestíbulo",
                ko: "긴급 상황 시 주변 사람·호텔 프런트·병원 안내데스크에 즉시 제시",
                de: "Im Notfall sofort Passanten, Hotelpersonal oder dem Empfang zeigen"
            ),
            presentation: .general,
            mainZH: "紧急求助，请帮我拨打 120 医疗急救电话",
            detailsZH: [
                "我是外籍访客，中文沟通有限，急需前往就近公立医院急诊科。",
                "请帮我向 120 调度中心准确报出当前中文街道地址与门牌地标。",
                "如需联系外语协助，请同步指引医院导医台或拨打当地 12345 外语热线。",
            ],
            noteZH: "突发紧急情况请第一时间拨打 120，本卡仅用于急救联络与行政沟通。",
            travelerGloss: LioCareCopy(
                en: "Urgent help: please call 120 medical ambulance for me and give our exact Chinese street address and landmark. I am a foreign visitor heading to the nearest public hospital ER (and 12345 foreign-language desk if helpful).",
                zh: "紧急求助：请立即代拨 120 医疗急救电话并准确报出当前中文街道地址与地标，协助送往就近公立医院急诊科。",
                fr: "Urgence : veuillez appeler le 120 (ambulance) pour moi et donner l’adresse exacte en chinois. Je suis un visiteur étranger devant rejoindre les urgences publiques les plus proches.",
                ja: "緊急のお願いです。120番（救急車）に電話して現在の正確な中国語住所を伝えてください。最寄りの公立病院救急外来へ向かう必要があります。",
                ru: "Срочно: пожалуйста, позвоните в скорую 120 и назовите точный адрес на китайском. Мне нужно в ближайшее государственное приёмное отделение.",
                es: "Urgencia: por favor llama a la ambulancia 120 e indica nuestra dirección exacta en chino. Debo acudir a urgencias del hospital público más cercano.",
                ko: "긴급 도움 요청: 120 구급대에 전화해 현재 정확한 중국어 주소를 전달해 주세요. 가장 가까운 공립병원 응급실로 이동해야 합니다.",
                de: "Dringende Hilfe: Bitte rufen Sie für mich 120 (Rettungsdienst) an und nennen Sie unsere genaue chinesische Adresse. Ich muss zur nächsten staatlichen Notaufnahme."
            ),
            travelerNote: LioCareCopy(
                en: "For acute emergencies always dial 120 first — communication & dispatch aid only.",
                zh: "突发紧急情况请第一时间拨打 120，本卡仅用于急救联络与行政沟通。",
                fr: "En cas d’urgence aiguë, appelez toujours le 120 en premier — aide à la communication uniquement.",
                ja: "急変時は必ず最初に120番へ通報してください（連絡・意思疎通補助専用）。",
                ru: "При острой угрозе всегда сначала звоните 120 — только помощь в связи.",
                es: "Ante emergencias agudas llama siempre primero al 120 — solo apoyo de comunicación.",
                ko: "급성 응급 상황에서는 반드시 120을 먼저 호출하세요(연락·소통 보조 전용).",
                de: "Bei akuten Notfällen immer zuerst 120 wählen — reine Kommunikationshilfe."
            )
        ),
    ]
}
