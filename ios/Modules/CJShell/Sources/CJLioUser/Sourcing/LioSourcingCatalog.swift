import Foundation

/// Anti-counterfeit static guard mirroring `knowledge/sourcing/validate.py` so Swift catalog & tests
/// can never introduce counterfeit/replica markets or infringing merchandise guidance.
public enum LioSourcingAntiCounterfeitGuard {
    private static let pattern = #"(?:高仿|超A货?|精仿|复刻表|复刻包|仿牌|假名牌|A货市场|山寨名牌|\b(?:counterfeit|superfake|knockoff|replica\s+(?:watch|bag|shoe|luxury|market)|fake\s+(?:luxury|designer|rolex|gucci|bag|watch)|1:1\s+(?:copy|replica))\b|contrefa[çc]on|fausse\s+marque|f[äa]lschung|plagiat|コピー品|偽ブランド|짝퉁|이미테이션|подделк|контрафакт|falsificaci)"#
    private static let regex = try! NSRegularExpression(pattern: pattern, options: [.caseInsensitive])

    public static func containsProhibitedTerm(_ text: String) -> Bool {
        let range = NSRange(text.startIndex..., in: text)
        return regex.firstMatch(in: text, range: range) != nil
    }
}

/// Bilingual foreign-trade negotiation & sampling ShowCards (`BrightFace` locked to pure Simplified Chinese).
public enum LioSourcingShowCardKind: String, CaseIterable, Identifiable, Sendable {
    case factoryVsTrader
    case moqAndIncoterms
    case sampleFeeAndLeadTime
    case complianceReports
    case wechatSafeConnect

    public var id: String { rawValue }

    public var symbol: String {
        switch self {
        case .factoryVsTrader: "building.2"
        case .moqAndIncoterms: "shippingbox"
        case .sampleFeeAndLeadTime: "clock.badge.checkmark"
        case .complianceReports: "checkmark.shield"
        case .wechatSafeConnect: "qrcode"
        }
    }

    public func title(_ language: LioLanguage) -> String {
        switch self {
        case .factoryVsTrader:
            return language.pick(
                en: "Factory or trading booth?",
                zh: "确认源头工厂或贸易档口",
                fr: "Usine ou comptoir commercial ?",
                ja: "直接工場か卸売ブースか確認",
                ru: "Фабрика или торговый посредник?",
                es: "¿Fábrica directa o puesto comercial?",
                ko: "직접 공장인지 도매 부스인지 확인",
                de: "Direkte Fabrik oder Handelsstand?"
            )
        case .moqAndIncoterms:
            return language.pick(
                en: "MOQ & EXW / FOB pricing",
                zh: "起订量 MOQ 与 EXW / FOB 报价",
                fr: "MOQ et tarifs EXW / FOB",
                ja: "MOQ・EXW/FOB見積もり",
                ru: "MOQ и цены EXW / FOB",
                es: "MOQ y precios EXW / FOB",
                ko: "MOQ 및 EXW / FOB 단가 문의",
                de: "MOQ & EXW- / FOB-Preise"
            )
        case .sampleFeeAndLeadTime:
            return language.pick(
                en: "Sample fee & lead time",
                zh: "打样费、退费条款与交期",
                fr: "Frais d'échantillon et délai",
                ja: "サンプル費用と納期確認",
                ru: "Стоимость образца и сроки",
                es: "Costo de muestra y plazo",
                ko: "샘플 비용 및 제작 기간",
                de: "Mustergebühr & Lieferzeit"
            )
        case .complianceReports:
            return language.pick(
                en: "CE / FCC / UL / RoHS reports",
                zh: "索要 CE / FCC / UL / RoHS 检测报告",
                fr: "Rapports CE / FCC / UL / RoHS",
                ja: "CE・FCC・UL・RoHS証明書の確認",
                ru: "Сертификаты CE / FCC / UL / RoHS",
                es: "Informes CE / FCC / UL / RoHS",
                ko: "CE / FCC / UL / RoHS 성적서 요청",
                de: "CE- / FCC- / UL- / RoHS-Prüfberichte"
            )
        case .wechatSafeConnect:
            return language.pick(
                en: "Safe WeChat contact card",
                zh: "微信防风控互加与档口备注引导",
                fr: "Ajout WeChat sécurisé",
                ja: "WeChat連絡先交換（制限対策）",
                ru: "Безопасный обмен контактом WeChat",
                es: "Intercambio seguro de WeChat",
                ko: "위챗 계정 제한 방지 연락처 교환",
                de: "Sicherer WeChat-Kontaktaustausch"
            )
        }
    }

    public func subtitle(_ language: LioLanguage) -> String {
        switch self {
        case .factoryVsTrader:
            return language.pick(
                en: "Ask if they own the factory and support custom OEM/ODM labeling",
                zh: "询问是否自有工厂、工厂所在城市及是否支持贴牌定制",
                fr: "Vérifiez s'ils possèdent l'usine et proposent l'OEM/ODM",
                ja: "自社工場の有無とOEM/ODM対応を確認",
                ru: "Уточните наличие собственной фабрики и OEM/ODM",
                es: "Pregunta si tienen fábrica propia y personalización OEM/ODM",
                ko: "자체 공장 보유 여부와 OEM/ODM 가능 여부 확인",
                de: "Frage nach eigener Fertigung und OEM-/ODM-Optionen"
            )
        case .moqAndIncoterms:
            return language.pick(
                en: "Compare small test-batch price vs 300-unit EXW / FOB port quote",
                zh: "对比小单测款价与 300 件返单 EXW / FOB 离岸价",
                fr: "Comparez le prix test et le tarif EXW / FOB dès 300 unités",
                ja: "少量テスト発注と300個EXW/FOB単価を比較",
                ru: "Сравните цену пробной партии и EXW / FOB от 300 шт.",
                es: "Compara precio de lote inicial y EXW / FOB desde 300 uds.",
                ko: "소량 테스트 단가와 300개 EXW/FOB 단가 비교",
                de: "Vergleiche Testbestellung mit 300-Stück-EXW-/FOB-Preis"
            )
        case .sampleFeeAndLeadTime:
            return language.pick(
                en: "Confirm sample cost, refund on bulk order, and production days",
                zh: "确认打样费能否在正式下单时抵扣及大货生产天数",
                fr: "Confirmez le coût, le remboursement sur commande et le délai",
                ja: "サンプル代の本発注充当と量産日数を確認",
                ru: "Уточните цену образца, зачёт в заказ и срок производства",
                es: "Confirma costo de muestra, abono en pedido y días de producción",
                ko: "샘플비 본주문 차감 여부와 양산 소요일 확인",
                de: "Kläre Musterkosten, Anrechnung und Produktionsdauer"
            )
        case .complianceReports:
            return language.pick(
                en: "Check export test reports and material specs before sampling",
                zh: "确认出口欧美澳必需的合规测试报告与材质说明",
                fr: "Vérifiez les certificats export avant toute commande",
                ja: "輸出向け安全試験レポートと素材仕様を確認",
                ru: "Проверьте экспортные сертификаты и состав материалов",
                es: "Verifica certificados de exportación y ficha de materiales",
                ko: "수출용 인증 시험 성적서 및 소재 명세 확인",
                de: "Prüfe Exportzertifikate und Materialdaten vorab"
            )
        case .wechatSafeConnect:
            return language.pick(
                en: "Have the booth scan your QR or share WeCom to avoid new-account limits",
                zh: "请对方扫你的码或加企业微信，避免新号高频加人受限",
                fr: "Faites scanner votre QR ou utilisez WeCom pour éviter un blocage",
                ja: "新規アカウント制限を避けるため相手にQRを読み取ってもらう",
                ru: "Попросите отсканировать ваш QR или дать WeCom без лимитов",
                es: "Pide que escaneen tu QR o usen WeCom para evitar límites",
                ko: "신규 계정 제한 방지를 위해 상대가 내 QR을 스캔하도록 안내",
                de: "Lass deinen QR-Code scannen oder nutze WeCom ohne Limit"
            )
        }
    }

    /// Dual-track ShowCard: pure Simplified Chinese for BrightFace, 8-language gloss for buyer.
    func showCard(language: LioLanguage) -> LioShowCardContent {
        switch self {
        case .factoryVsTrader:
            let buyerLine = language.pick(
                en: "Are you a direct factory or a trading booth? Where is your factory located, and do you support private-label OEM/ODM?",
                zh: "请问您是源头工厂直营，还是贸易档口？工厂在哪个城市？支持贴牌定制（OEM/ODM）吗？",
                fr: "Êtes-vous une usine directe ou un comptoir commercial ? Où se situe votre usine et proposez-vous l'OEM/ODM ?",
                ja: "こちらは直接工場ですか、それとも卸売ブースですか？工場の所在地とOEM/ODM対応可否を教えてください。",
                ru: "Вы прямая фабрика или торговый посредник? Где находится производство и работаете ли вы по OEM/ODM?",
                es: "¿Son fábrica directa o puesto comercial? ¿Dónde está su fábrica y ofrecen fabricación OEM/ODM?",
                ko: "직접 공장 직영인가요, 도매 부스인가요? 공장 위치와 OEM/ODM 가능 여부를 알려주세요.",
                de: "Sind Sie eine direkte Fabrik oder ein Handelsstand? Wo liegt Ihre Fertigung und bieten Sie OEM/ODM an?"
            )
            return makeCard(
                language: language,
                leadZH: "您好，老板，我想了解供货资质：",
                mainZH: "请问您是源头工厂，还是贸易档口？",
                detailsZH: ["1. 工厂位于哪个城市？", "2. 支持换标贴牌定制（OEM / ODM）吗？"],
                english: "Are you a direct factory or trading booth? Where is your factory located, and do you support OEM/ODM?",
                buyerGloss: buyerLine,
                noteZH: "我会先记下您的名片与报价，回去对比后再联系下单。"
            )

        case .moqAndIncoterms:
            let buyerLine = language.pick(
                en: "What is your MOQ for a first test batch, and what is your EXW or FOB port quote for 300+ units?",
                zh: "请问首单测款的最低起订量（MOQ）是多少？如果后续返单 300 件以上，EXW 出厂价和 FOB 港口离岸价分别是多少？",
                fr: "Quelle est votre MOQ pour un lot test, et quels sont vos tarifs EXW ou FOB pour 300 unités ou plus ?",
                ja: "初回テスト発注の最小発注数（MOQ）と、300個以上リピート時のEXW・FOB単価を教えてください。",
                ru: "Каков минимальный заказ (MOQ) для пробной партии и какая цена EXW или FOB от 300 штук?",
                es: "¿Cuál es su pedido mínimo (MOQ) para prueba y su precio EXW o FOB para 300 unidades o más?",
                ko: "첫 테스트 주문의 최소 주문량(MOQ)과 300개 이상 재주문 시 EXW / FOB 단가를 알려주세요.",
                de: "Wie hoch ist Ihre Mindestmenge (MOQ) für eine Testbestellung und Ihr EXW- bzw. FOB-Preis ab 300 Stück?"
            )
            return makeCard(
                language: language,
                leadZH: "您好，老板，这款产品我想询价：",
                mainZH: "起订量（MOQ）和 EXW / FOB 怎么报？",
                detailsZH: ["1. 首单小批量测款最低几件起拿？", "2. 返单 300 件以上，EXW 厂价 / FOB 离岸价是多少？", "3. 报价是否含税与英文中性包装？"],
                english: "What is your MOQ for a first test batch, and your EXW / FOB quote for 300+ units (tax & neutral packaging)?",
                buyerGloss: buyerLine,
                noteZH: "请把阶梯单价写在名片背面或发文字给我，方便记录。"
            )

        case .sampleFeeAndLeadTime:
            let buyerLine = language.pick(
                en: "How much is a sample, can the sample fee be credited toward a bulk order, and how many days for sampling vs mass production?",
                zh: "请问拿样费多少钱？正式下大货后样品费可以退还或抵扣货款吗？打样需要几天，大货生产交期多久？",
                fr: "Combien coûte un échantillon ? Est-il déductible d'une commande en gros ? Quels sont les délais d'échantillonnage et de production ?",
                ja: "サンプル費用はおいくらですか？本発注時に充当できますか？サンプル製作と量産の所要日数を教えてください。",
                ru: "Сколько стоит образец, засчитывается ли он при оптовом заказе, и каковы сроки образца и партии?",
                es: "¿Cuánto cuesta la muestra, se descuenta en el pedido mayorista y cuántos días tardan muestra y producción?",
                ko: "샘플 비용은 얼마인가요? 본주문 시 차감 가능한가요? 샘플 제작 기간과 대량 생산 납기를 알려주세요.",
                de: "Was kostet ein Muster, wird es auf die Hauptbestellung angerechnet und wie lange dauern Muster und Serienfertigung?"
            )
            return makeCard(
                language: language,
                leadZH: "您好，老板，关于拿样与交期：",
                mainZH: "请问打样费多少？大货交期几天？",
                detailsZH: ["1. 现货样品今天可以带走吗？", "2. 打样费下大货时能否抵扣货款？", "3. 定制打样和批量大货各需几天？"],
                english: "How much is a sample, can it be credited on a bulk order, and how many days for sampling vs bulk production?",
                buyerGloss: buyerLine,
                noteZH: "我可以通过顺丰国际把样品寄回公司确认。"
            )

        case .complianceReports:
            let buyerLine = language.pick(
                en: "Can you share valid CE, FCC, UL, or RoHS lab test reports and material composition sheets for export?",
                zh: "请问这款产品能提供有效的 CE / FCC / UL / RoHS 实验室检测报告和材质成分清单吗？",
                fr: "Pouvez-vous fournir des rapports de laboratoire valides CE, FCC, UL ou RoHS ainsi que la fiche matériaux ?",
                ja: "輸出向けに有効なCE・FCC・UL・RoHS試験報告書および素材成分表を提供いただけますか？",
                ru: "Можете ли вы предоставить действующие протоколы испытаний CE, FCC, UL или RoHS и состав материалов?",
                es: "¿Pueden facilitar informes de laboratorio vigentes CE, FCC, UL o RoHS y la ficha de materiales?",
                ko: "수출용 유효 CE / FCC / UL / RoHS 시험 성적서와 소재 성분표를 제공해 주실 수 있나요?",
                de: "Können Sie gültige CE-, FCC-, UL- oder RoHS-Prüfberichte sowie Materialdatenblätter für den Export bereitstellen?"
            )
            return makeCard(
                language: language,
                leadZH: "您好，老板，出口合规文件确认：",
                mainZH: "能提供 CE / FCC / UL / RoHS 检测报告吗？",
                detailsZH: ["1. 现有报告是否在有效期内、与本型号一致？", "2. 能否提供英文说明书和材质成分说明？", "3. 大货出运前我们可安排持牌第三方验货（如 QIMA / SGS）。"],
                english: "Can you provide valid CE / FCC / UL / RoHS lab reports, material specs, and allow third-party pre-shipment QC?",
                buyerGloss: buyerLine,
                noteZH: "合规文件齐全可大幅加快目的国清关与上架审核。"
            )

        case .wechatSafeConnect:
            let buyerLine = language.pick(
                en: "My overseas WeChat account has strict daily add limits. Could you scan my QR code or share your WeCom / business card so I can tag your booth number?",
                zh: "我的海外微信新号主动加人容易触发风控限制，麻烦您扫我的二维码，或者先给我企业微信 / 纸质名片，我立刻备注好您的档口号和样品编号。",
                fr: "Mon compte WeChat étranger a des limites d'ajout strictes. Pouvez-vous scanner mon QR code ou partager votre WeCom / carte de visite ?",
                ja: "海外WeChatアカウントは追加制限が厳しいため、私のQRコードをスキャンいただくかWeCom・名刺をいただけますか？",
                ru: "У зарубежного WeChat строгие лимиты на добавление. Отсканируйте мой QR-код или дайте WeCom / визитку, пожалуйста.",
                es: "Mi cuenta extranjera de WeChat tiene límites estrictos. ¿Puede escanear mi QR o compartir su WeCom / tarjeta?",
                ko: "해외 위챗 계정은 친구 추가 제한이 엄격합니다. 제 QR코드를 스캔해 주시거나 기업위챗(WeCom) 또는 명함을 주세요.",
                de: "Mein ausländisches WeChat-Konto hat strenge Kontaktlimits. Könnten Sie meinen QR-Code scannen oder WeCom / Visitenkarte teilen?"
            )
            return makeCard(
                language: language,
                leadZH: "您好，老板，方便加一下联系方式：",
                mainZH: "麻烦您扫我的微信码，或发我企业微信",
                detailsZH: ["海外微信号连续主动加人容易受限。", "请把您的【档口号 + 产品编号 + 报价】发给我，方便我回去精准核对！"],
                english: "Overseas WeChat accounts hit add limits easily. Please scan my QR or share WeCom plus your booth number and quote.",
                buyerGloss: buyerLine,
                noteZH: "纸质名片也可以给我一张，我拍进手机本地加密档口本。"
            )
        }
    }

    private func makeCard(
        language: LioLanguage,
        leadZH: String,
        mainZH: String,
        detailsZH: [String],
        english: String,
        buyerGloss: String,
        noteZH: String
    ) -> LioShowCardContent {
        let useGloss = language != .english && language != .chinese
        return LioShowCardContent(
            leadZH: leadZH,
            mainZH: mainZH,
            detailsZH: detailsZH,
            english: [english],
            noteZH: noteZH,
            noteEN: nil,
            gloss: useGloss ? [buyerGloss] : [],
            glossLanguage: useGloss ? language : .english
        )
    }
}

/// Curated, compliant 4-hub sourcing playbook + SF International & QIMA/SGS guidance (strictly 8 languages).
public enum LioSourcingCatalog {
    public struct PartnerGuide: Identifiable, Equatable, Sendable {
        public let id: String
        public let name: String
        public let categoryBadge: LioSourcingCopy
        public let summary: LioSourcingCopy
        public let officialURL: URL
        public let symbol: String
    }

    public static let adr0010BoundaryNote = LioSourcingCopy(
        en: "Advisory & on-device tools only: Go2China never signs contracts, pays supplier invoices, performs inspections, or guarantees supplier credit.",
        zh: "仅作买手导航与端侧私密工具：Go2China 绝不代签约、代付货款、代为验货背书或提供供应商信用担保。",
        fr: "Outils de guide et coffre local uniquement : Go2China ne signe jamais de contrats, ne paie pas les fournisseurs, n'inspecte pas et ne garantit aucun fournisseur.",
        ja: "市場ガイドと端末内ツールのみ：Go2Chinaは契約代行・代金立替・検品保証・サプライヤー信用保証を一切行いません。",
        ru: "Только справочник и локальное хранилище: Go2China не подписывает контракты, не оплачивает поставщиков, не проводит инспекции и не гарантирует их надёжность.",
        es: "Solo guía y herramienta local: Go2China nunca firma contratos, paga a proveedores, realiza inspecciones ni garantiza solvencia.",
        ko: "가이드 및 기기 내 도구 전용: Go2China는 계약 대행, 대금 대납, 검품 보증 및 공급업체 신용 보증을 일절 제공하지 않습니다.",
        de: "Nur Leitfaden & lokales Tool: Go2China unterzeichnet niemals Verträge, bezahlt keine Lieferanten, führt keine Prüfungen durch und gibt keine Lieferantengarantie."
    )

    public static let sfSampleGuideSummary = LioSourcingCopy(
        en: "Ship heavy swatches & prototypes directly home from market booths or your hotel front desk via SF International. Never put hotel room numbers or passport numbers on any waybill.",
        zh: "逛完档口可将大件布样与产品样机通过顺丰国际从市场或酒店前台直寄回国。运单严禁填写房间号与护照号。",
        fr: "Expédiez vos échantillons lourds directement chez vous via SF International depuis le marché ou la réception de l'hôtel. N'inscrivez jamais de numéro de chambre ni de passeport.",
        ja: "重いサンプルは市場ブースやホテルフロントから順豊国際便で直送可能。伝票に部屋番号やパスポート番号は記載しないでください。",
        ru: "Отправляйте тяжёлые образцы домой через SF International с рынка или ресепшена отеля. Не указывайте номер комнаты и паспорт в накладной.",
        es: "Envía muestras pesadas a tu país con SF International desde el mercado o recepción del hotel. Nunca pongas número de habitación ni pasaporte en la guía.",
        ko: "무거운 샘플은 시장 부스나 호텔 프런트에서 순펑 국제택배로 바로 발송할 수 있습니다. 운송장에 객실 번호나 여권 번호는 절대 적지 마세요.",
        de: "Versende schwere Muster per SF International direkt vom Marktstand oder der Hotelrezeption nach Hause. Trage niemals Zimmer- oder Passnummern auf dem Frachtbrief ein."
    )

    public static let partners: [PartnerGuide] = [
        PartnerGuide(
            id: "qima",
            name: "QIMA",
            categoryBadge: LioSourcingCopy(
                en: "Licensed QC Inspection",
                zh: "持牌第三方验货",
                fr: "Inspection QC agréée",
                ja: "認可第三者検品",
                ru: "Лицензированная инспекция QC",
                es: "Inspección QC autorizada",
                ko: "인가 제3자 검품",
                de: "Lizenzierte QC-Prüfung"
            ),
            summary: LioSourcingCopy(
                en: "Independent pre-shipment inspection, factory audits & CE/FCC/RoHS lab testing.",
                zh: "独立装运前抽检（PSI）、工厂审核与 CE/FCC/RoHS 实验室检测。",
                fr: "Inspections avant expédition, audits d'usine et tests CE/FCC/RoHS.",
                ja: "出荷前検品（PSI）・工場監査・CE/FCC/RoHS試験。",
                ru: "Предотгрузочная инспекция, аудит фабрик и тесты CE/FCC/RoHS.",
                es: "Inspección previa al embarque, auditorías y pruebas CE/FCC/RoHS.",
                ko: "선적 전 검품(PSI), 공장 실사 및 CE/FCC/RoHS 시험.",
                de: "Unabhängige Vorversandprüfung, Fabrikaudits & CE/FCC/RoHS-Labortests."
            ),
            officialURL: URL(string: "https://www.qima.com/")!,
            symbol: "checkmark.seal"
        ),
        PartnerGuide(
            id: "sgs",
            name: "SGS",
            categoryBadge: LioSourcingCopy(
                en: "Accredited Lab & QC",
                zh: "国际认可检测与认证",
                fr: "Laboratoire & QC accrédité",
                ja: "国際認定試験・検品",
                ru: "Аккредитованная лаборатория",
                es: "Laboratorio y QC acreditado",
                ko: "국제 공인 시험·인증",
                de: "Akkreditiertes Labor & QC"
            ),
            summary: LioSourcingCopy(
                en: "Global accredited product safety certification (CE, FCC, UL, RoHS) & shipment checks.",
                zh: "全球认可的产品安全认证（CE/FCC/UL/RoHS）与装柜前抽检。",
                fr: "Certification mondiale sécurité produit (CE, FCC, UL, RoHS) et contrôles.",
                ja: "世界基準の製品安全認証（CE/FCC/UL/RoHS）と出荷検査。",
                ru: "Международная сертификация (CE, FCC, UL, RoHS) и проверка партий.",
                es: "Certificación internacional (CE, FCC, UL, RoHS) y control de embarque.",
                ko: "글로벌 제품 안전 인증(CE/FCC/UL/RoHS) 및 선적 검사.",
                de: "Weltweit akkreditierte Produktsicherheit (CE, FCC, UL, RoHS) & Warenprüfung."
            ),
            officialURL: URL(string: "https://www.sgs.com/")!,
            symbol: "shield.lefthalf.filled"
        ),
        PartnerGuide(
            id: "freightos",
            name: "Freightos",
            categoryBadge: LioSourcingCopy(
                en: "Compliant Freight LCL/Air",
                zh: "合规跨境集运比价",
                fr: "Fret LCL / Aérien conforme",
                ja: "国際混載・航空貨物",
                ru: "Легальные сборные грузы",
                es: "Carga consolidada LCL / Aérea",
                ko: "합법 국제 혼적·항공 화물",
                de: "Konforme LCL-/Luftfracht"
            ),
            summary: LioSourcingCopy(
                en: "Compare licensed LCL ocean & air freight forwarders for formal customs export.",
                zh: "对比持牌海运拼箱（LCL）与空运货代报价，走正规出口报关。",
                fr: "Comparez des transitaires agréés en fret maritime LCL et aérien.",
                ja: "認可フォワーダーの海上混載（LCL）・航空便を比較手配。",
                ru: "Сравнение лицензированных морских (LCL) и авиаперевозчиков.",
                es: "Compara transitarios autorizados de carga marítima LCL y aérea.",
                ko: "인가 포워더의 해상 LCL 및 항공 화물 운임 비교.",
                de: "Vergleiche lizenzierte LCL-See- und Luftfrachtspediteure für reguläre Ausfuhr."
            ),
            officialURL: URL(string: "https://www.freightos.com/")!,
            symbol: "ferry"
        ),
        PartnerGuide(
            id: "flexport",
            name: "Flexport",
            categoryBadge: LioSourcingCopy(
                en: "Licensed Forwarding",
                zh: "持牌国际货代清关",
                fr: "Transitaire agréé",
                ja: "国際フォワーディング",
                ru: "Лицензированный экспедитор",
                es: "Transitario autorizado",
                ko: "인가 국제 포워딩",
                de: "Lizenzierte Spedition"
            ),
            summary: LioSourcingCopy(
                en: "Full container (FCL), LCL consolidation, and destination customs clearance.",
                zh: "支持整柜（FCL）、拼箱（LCL）与目的国合规清关。",
                fr: "Conteneur complet (FCL), groupage LCL et dédouanement.",
                ja: "コンテナ（FCL）・混載（LCL）および輸入通関サポート。",
                ru: "Контейнерные (FCL), сборные (LCL) перевозки и таможенное оформление.",
                es: "Contenedor completo (FCL), consolidación LCL y despacho aduanero.",
                ko: "FCL/LCL 해상·항공 운송 및 목적지 통관 지원.",
                de: "Vollcontainer (FCL), LCL-Sammelgut und Zollabfertigung."
            ),
            officialURL: URL(string: "https://www.flexport.com/")!,
            symbol: "shippingbox.and.arrow.backward"
        ),
    ]

    public static func transitDaysRange(forISOCountry code: String) -> (min: Int, max: Int) {
        switch code.trimmingCharacters(in: .whitespacesAndNewlines).uppercased() {
        case "HK", "MO": (2, 3)
        case "TW", "JP", "KR", "SG": (3, 5)
        case "MY": (4, 6)
        case "AU", "US", "GB": (5, 8)
        case "CA", "DE", "FR", "ES": (5, 9)
        default: (6, 12)
        }
    }

    public static func transitCards(for hub: LioSourcingHub) -> [LioSourcingTransitCard] {
        allTransitCards.filter { $0.hub == hub }
    }

    public static func markets(for hub: LioSourcingHub) -> [LioSourcingMarket] {
        allMarkets.filter { $0.hub == hub }
    }

    public static let allTransitCards: [LioSourcingTransitCard] = [
        LioSourcingTransitCard(
            id: "gz.transit.pazhou-complex",
            hub: .guangzhou,
            nameZH: "琶洲广交会展馆",
            addressZH: "广州市海珠区阅江中路380号（广交会展馆 A/B/C/D 区）",
            name: LioSourcingCopy(
                en: "Canton Fair Complex (Pazhou)",
                zh: "琶洲广交会展馆",
                fr: "Complexe de la Foire de Canton (Pazhou)",
                ja: "広交会展示館（琶洲）",
                ru: "Выставочный комплекс Пачжоу (Кантонская ярмарка)",
                es: "Complejo de la Feria de Cantón (Pazhou)",
                ko: "파저우 캔톤페어 전시장",
                de: "Kanton-Messe-Komplex (Pazhou)"
            ),
            metro: LioSourcingCopy(
                en: "Metro Line 8 (Pazhou / Xingangdong) or Line 11 (Pazhou)",
                zh: "地铁8号线琶洲站 / 新港东站，或地铁11号线琶洲站",
                fr: "Métro Ligne 8 (Pazhou / Xingangdong) ou Ligne 11 (Pazhou)",
                ja: "地下鉄8号線（琶洲/新港東）または11号線（琶洲）",
                ru: "Метро линия 8 (Пачжоу / Синьгандун) или линия 11 (Пачжоу)",
                es: "Metro Línea 8 (Pazhou / Xingangdong) o Línea 11 (Pazhou)",
                ko: "지하철 8호선(파저우/신강둥) 또는 11호선(파저우)",
                de: "U-Bahn Linie 8 (Pazhou / Xingangdong) oder Linie 11 (Pazhou)"
            ),
            note: LioSourcingCopy(
                en: "Permanent metro lines; session road closures follow the latest official notice for the 141st Canton Fair.",
                zh: "常设地铁直达；展期路面管制与打车点以第141届官方最新通告为准。",
                fr: "Lignes de métro permanentes ; restrictions routières selon l'avis officiel de la 141e session.",
                ja: "常設地下鉄アクセス；会期中の交通規制は第141回公式案内をご確認ください。",
                ru: "Постоянные линии метро; ограничения движения уточняйте по уведомлению 141-й сессии.",
                es: "Metro permanente; los cortes de tráfico siguen el aviso oficial de la 141.ª edición.",
                ko: "상시 지하철 연결; 회기 중 교통 통제는 제141회 공식 공지를 확인하세요.",
                de: "Dauerhafte U-Bahn-Anbindung; Straßensperrungen gemäß aktuellem Hinweis zur 141. Messe."
            )
        ),
        LioSourcingTransitCard(
            id: "gz.transit.baiyun-airport",
            hub: .guangzhou,
            nameZH: "广州白云国际机场（T1/T2）",
            addressZH: "广州市白云区机场大道",
            name: LioSourcingCopy(
                en: "Guangzhou Baiyun International Airport (T1/T2)",
                zh: "广州白云国际机场（T1/T2）",
                fr: "Aéroport international de Guangzhou Baiyun (T1/T2)",
                ja: "広州白雲国際空港（T1/T2）",
                ru: "Международный аэропорт Гуанчжоу Байюнь (T1/T2)",
                es: "Aeropuerto Internacional de Cantón Baiyun (T1/T2)",
                ko: "광저우 바이윈 국제공항 (T1/T2)",
                de: "Internationaler Flughafen Guangzhou Baiyun (T1/T2)"
            ),
            metro: LioSourcingCopy(
                en: "Metro Line 3 North Extension (Airport South T1 / Airport North T2)",
                zh: "地铁3号线北延段（机场南 T1 / 机场北 T2）",
                fr: "Métro Ligne 3 Nord (Airport South T1 / Airport North T2)",
                ja: "地下鉄3号線北延伸（機場南T1 / 機場北T2）",
                ru: "Метро линия 3 Север (Аэропорт Юг T1 / Аэропорт Север T2)",
                es: "Metro Línea 3 Norte (Airport South T1 / Airport North T2)",
                ko: "지하철 3호선 북연장 (공항남 T1 / 공항북 T2)",
                de: "U-Bahn Linie 3 Nord (Airport South T1 / Airport North T2)"
            ),
            note: LioSourcingCopy(
                en: "Allow 50–75 minutes to central apparel and textile wholesale districts.",
                zh: "前往市区服装及面料批发商圈建议预留 50–75 分钟车程。",
                fr: "Prévoyez 50–75 min vers les quartiers de gros textiles et vêtements.",
                ja: "市内の衣料・生地卸売エリアまでは50〜75分を目安にしてください。",
                ru: "Закладывайте 50–75 мин до центральных оптовых рынков одежды и тканей.",
                es: "Calcula 50–75 min hasta los mercados mayoristas centrales de moda y textiles.",
                ko: "시내 의류·원단 도매 상권까지 50–75분 여유를 두세요.",
                de: "Plane 50–75 Min. zu den zentralen Bekleidungs- und Textilmärkten ein."
            )
        ),
        LioSourcingTransitCard(
            id: "sz.transit.huaqiangbei",
            hub: .shenzhen,
            nameZH: "华强北电子商圈",
            addressZH: "深圳市福田区华强北路步行街",
            name: LioSourcingCopy(
                en: "Huaqiangbei Electronics District",
                zh: "华强北电子商圈",
                fr: "Quartier électronique de Huaqiangbei",
                ja: "華強北エレクトロニクス街",
                ru: "Электронный квартал Хуацянбэй",
                es: "Distrito electrónico de Huaqiangbei",
                ko: "화창베이 전자상가 거리",
                de: "Elektronikviertel Huaqiangbei"
            ),
            metro: LioSourcingCopy(
                en: "Metro Line 2 / 7 (Huaqiang North) or Line 1 (Huaqiang Road)",
                zh: "地铁2号线 / 7号线 华强北站，或地铁1号线 华强路站",
                fr: "Métro Lignes 2 / 7 (Huaqiang North) ou Ligne 1 (Huaqiang Road)",
                ja: "地下鉄2/7号線（華強北）または1号線（華強路）",
                ru: "Метро линии 2 / 7 (Хуацянбэй) или линия 1 (Хуацянлу)",
                es: "Metro Líneas 2 / 7 (Huaqiang North) o Línea 1 (Huaqiang Road)",
                ko: "지하철 2·7호선(화창베이) 또는 1호선(화창루)",
                de: "U-Bahn Linie 2 / 7 (Huaqiang North) oder Linie 1 (Huaqiang Road)"
            ),
            note: LioSourcingCopy(
                en: "14 min HSR from Hong Kong West Kowloon to Futian, then 2 metro stops.",
                zh: "香港西九龙高铁14分钟到福田站，转地铁2号线2站直达。",
                fr: "14 min en TGV depuis Hong Kong West Kowloon vers Futian, puis 2 stations.",
                ja: "香港西九龍から高速鉄道14分で福田駅、地下鉄2号線で2駅。",
                ru: "14 мин на поезде из Гонконга (West Kowloon) до Футяня + 2 станции метро.",
                es: "14 min en tren de alta velocidad desde Hong Kong West Kowloon a Futian + 2 paradas.",
                ko: "홍콩 서구룡에서 고속철 14분(푸톈역) 후 지하철 2호선 2정거장.",
                de: "14 Min. per Hochgeschwindigkeitszug ab Hongkong West Kowloon nach Futian + 2 U-Bahn-Stationen."
            )
        ),
        LioSourcingTransitCard(
            id: "sz.transit.shuibei",
            hub: .shenzhen,
            nameZH: "深圳水贝珠宝商圈",
            addressZH: "深圳市罗湖区贝丽北路 / 水贝一路一带",
            name: LioSourcingCopy(
                en: "Shenzhen Shuibei Jewelry District",
                zh: "深圳水贝珠宝商圈",
                fr: "Quartier bijouterie de Shuibei (Shenzhen)",
                ja: "深圳・水貝ジュエリー街",
                ru: "Ювелирный квартал Шуйбэй (Шэньчжэнь)",
                es: "Distrito de joyería Shuibei (Shenzhen)",
                ko: "선전 수이베이 주얼리 상권",
                de: "Schmuckviertel Shuibei (Shenzhen)"
            ),
            metro: LioSourcingCopy(
                en: "Metro Line 7 (Shuibei) or Lines 3 & 7 (Tianbei)",
                zh: "地铁7号线 水贝站 / 地铁3号线、7号线 田贝站",
                fr: "Métro Ligne 7 (Shuibei) ou Lignes 3 & 7 (Tianbei)",
                ja: "地下鉄7号線（水貝）または3・7号線（田貝）",
                ru: "Метро линия 7 (Шуйбэй) или линии 3 и 7 (Тяньбэй)",
                es: "Metro Línea 7 (Shuibei) o Líneas 3 y 7 (Tianbei)",
                ko: "지하철 7호선(수이베이) 또는 3·7호선(톈베이)",
                de: "U-Bahn Linie 7 (Shuibei) oder Linien 3 & 7 (Tianbei)"
            ),
            note: LioSourcingCopy(
                en: "Check customs declaration rules and carry-on transit insurance for high-value jewelry samples.",
                zh: "大宗珠宝样品出境请提前确认海关申报要求与随身保险。",
                fr: "Vérifiez les règles de déclaration en douane et l'assurance pour les échantillons de valeur.",
                ja: "高額ジュエリーサンプルの国外持ち出しは税関申告と保険を事前確認してください。",
                ru: "Заранее уточните таможенное декларирование и страховку для ювелирных образцов.",
                es: "Comprueba las normas de declaración aduanera y el seguro para muestras de joyería.",
                ko: "고가 주얼리 샘플 반출 전 세관 신고 규정과 보험을 확인하세요.",
                de: "Prüfe vorab Zollanmeldung und Versicherung für hochwertige Schmuckmuster."
            )
        ),
        LioSourcingTransitCard(
            id: "fs.transit.lecong-corridor",
            hub: .foshan,
            nameZH: "佛山乐从家具商圈（罗浮宫 / 顺联）",
            addressZH: "广东省佛山市顺德区乐从镇325国道家具大道",
            name: LioSourcingCopy(
                en: "Foshan Lecong Furniture Corridor",
                zh: "佛山乐从家具商圈",
                fr: "Corridor du meuble de Lecong (Foshan)",
                ja: "仏山・楽従家具ストリート",
                ru: "Мебельный квартал Лэцун (Фошань)",
                es: "Corredor del Mueble de Lecong (Foshan)",
                ko: "포산 러충 가구 거리",
                de: "Möbelkorridor Lecong (Foshan)"
            ),
            metro: LioSourcingCopy(
                en: "Guangfo Metro (Shijilian / Dongping) + 10–15 min taxi",
                zh: "广佛地铁 世纪莲站 / 东平站转打车约10–15分钟",
                fr: "Métro Guangfo (Shijilian / Dongping) + 10–15 min en taxi",
                ja: "広仏線（世紀蓮/東平）からタクシー約10〜15分",
                ru: "Метро Гуанфо (Шицзилянь / Дунпин) + 10–15 мин на такси",
                es: "Metro Guangfo (Shijilian / Dongping) + 10–15 min en taxi",
                ko: "광포선(스지롄/둥핑역) 하차 후 택시 10–15분",
                de: "Guangfo-U-Bahn (Shijilian / Dongping) + 10–15 Min. Taxi"
            ),
            note: LioSourcingCopy(
                en: "35–45 min taxi from Guangzhou South HSR Station; easy half-day trip during Canton Fair.",
                zh: "从广州南站打车约 35–45 分钟，广交会期间可半日往返。",
                fr: "35–45 min en taxi depuis Guangzhou South HSR ; aller-retour facile en demi-journée.",
                ja: "広州南駅からタクシー35〜45分。広交会期間中の半日訪問にも便利。",
                ru: "35–45 мин на такси от вокзала Гуанчжоу-Южный; удобно совместить с выставкой.",
                es: "35–45 min en taxi desde Guangzhou South; fácil excursión de medio día.",
                ko: "광저우남역에서 택시 35–45분 거리로 반나절 일정에 적합합니다.",
                de: "35–45 Min. per Taxi ab Guangzhou Süd; ideal als Halbtagesausflug während der Messe."
            )
        ),
        LioSourcingTransitCard(
            id: "yw.transit.trade-city",
            hub: .yiwu,
            nameZH: "义乌国际商贸城（一区至六区）",
            addressZH: "浙江省金华市义乌市稠州北路 / 福田市场商圈",
            name: LioSourcingCopy(
                en: "Yiwu International Trade City (Districts 1–6)",
                zh: "义乌国际商贸城（一区至六区）",
                fr: "Yiwu International Trade City (Zones 1–6)",
                ja: "義烏国際商貿城（1〜6区）",
                ru: "Международный торговый город Иу (секции 1–6)",
                es: "Yiwu International Trade City (Distritos 1–6)",
                ko: "이우 국제상무성 (1–6구)",
                de: "Yiwu International Trade City (Bezirke 1–6)"
            ),
            metro: LioSourcingCopy(
                en: "Jinyidong Rail (International Trade City) or 20 min taxi from Yiwu HSR",
                zh: "金义东市域轨交 国际商贸城站，或义乌高铁站打车约20分钟",
                fr: "Rail Jinyidong (International Trade City) ou 20 min en taxi depuis Yiwu HSR",
                ja: "金義東線（国際商貿城駅）または義烏高速鉄道駅からタクシー約20分",
                ru: "Линия Цзиньидун (International Trade City) или 20 мин на такси от вокзала Иу",
                es: "Tren Jinyidong (International Trade City) o 20 min en taxi desde estación Yiwu",
                ko: "진이둥 경전철(국제상무성역) 또는 이우역에서 택시 약 20분",
                de: "Jinyidong-Bahn (International Trade City) oder 20 Min. Taxi ab Bahnhof Yiwu"
            ),
            note: LioSourcingCopy(
                en: "35 min HSR from Hangzhou East or ~95 min from Shanghai Hongqiao; skybridges link Districts 1–6.",
                zh: "杭州东高铁约35分钟、上海虹桥约95分钟直达义乌站；各区有连廊与接驳车。",
                fr: "35 min en TGV de Hangzhou Est ou ~95 min de Shanghai Hongqiao ; passerelles entre zones 1–6.",
                ja: "杭州東から高速鉄道35分、上海虹橋から約95分。1〜6区は連絡通路・シャトルで接続。",
                ru: "35 мин на поезде из Ханчжоу или ~95 мин из Шанхая; секции 1–6 связаны переходами.",
                es: "35 min en tren desde Hangzhou Este o ~95 min desde Shanghái Hongqiao; pasarelas conectan distritos 1–6.",
                ko: "항저우둥역 고속철 35분, 상하이 훙차오 약 95분. 1–6구는 연결 통로와 셔틀로 이동합니다.",
                de: "35 Min. per Zug ab Hangzhou Ost oder ~95 Min. ab Shanghai Hongqiao; Brücken verbinden Bezirke 1–6."
            )
        ),
    ]

    public static let allMarkets: [LioSourcingMarket] = [
        // MARK: Guangzhou (5)
        LioSourcingMarket(
            id: "gz.shisanhang-new-china",
            hub: .guangzhou,
            nameZH: "十三行新中国大厦服装批发市场",
            addressZH: "广州市荔湾区十三行路1号（新中国大厦）",
            name: LioSourcingCopy(
                en: "Shisanhang New China Building",
                zh: "十三行新中国大厦",
                fr: "Shisanhang New China Building",
                ja: "十三行・新中国大厦アパレル市場",
                ru: "Шисаньхан (New China Building)",
                es: "Shisanhang New China Building",
                ko: "스산항 신중국빌딩 의류 도매시장",
                de: "Shisanhang New China Building"
            ),
            metro: LioSourcingCopy(
                en: "Metro Line 6 / 8, Cultural Park Station (Exit D/E, 5 min walk)",
                zh: "地铁6/8号线 文化公园站（D/E 口步行5分钟）",
                fr: "Métro L6 / L8, Cultural Park (Sortie D/E, 5 min)",
                ja: "地下鉄6/8号線 文化公園駅（D/E出口徒歩5分）",
                ru: "Метро Л6/Л8, Cultural Park (выход D/E, 5 мин)",
                es: "Metro L6/L8, Cultural Park (Salida D/E, 5 min)",
                ko: "지하철 6·8호선 원화궁위안역(D/E 출구 도보 5분)",
                de: "U-Bahn L6 / L8, Cultural Park (Ausgang D/E, 5 Min.)"
            ),
            hours: LioSourcingCopy(
                en: "07:00–14:00 (morning rush; stalls close early afternoon)",
                zh: "07:00–14:00（上午为主，13:00 后陆续收档）",
                fr: "07h00–14h00 (rush matinal, fermeture tôt l'après-midi)",
                ja: "07:00〜14:00（午前中心、午後早く閉店）",
                ru: "07:00–14:00 (пик утром, закрытие в начале дня)",
                es: "07:00–14:00 (actividad matinal, cierre temprano)",
                ko: "07:00–14:00 (오전 도매 집중, 오후 일찍 마감)",
                de: "07:00–14:00 Uhr (Morgengeschäft, früher Schluss)"
            ),
            floors: [
                LioSourcingFloor(
                    id: "gz.shisanhang.f1-3",
                    floorCode: "B2–F3",
                    focus: LioSourcingCopy(
                        en: "Fast-turn women's fashion, ready-stock basics & pack wholesale",
                        zh: "快时尚女装、现货基础款与小批量混批",
                        fr: "Prêt-à-porter féminin rapide et lots en stock",
                        ja: "ファストファッション・即納ベーシック卸",
                        ru: "Женская мода в наличии и мелкий опт",
                        es: "Moda femenina rápida y stock mayorista",
                        ko: "패스트 패션 여성복·즉시 출고 도매",
                        de: "Schnelle Damenmode & Lagerware im Großhandel"
                    )
                ),
                LioSourcingFloor(
                    id: "gz.shisanhang.f4-20",
                    floorCode: "F4–F20",
                    focus: LioSourcingCopy(
                        en: "Design studio showrooms & private-label OEM/ODM lines",
                        zh: "写字楼设计展厅与品牌代工（OEM/ODM）",
                        fr: "Showrooms créateurs et ateliers OEM/ODM",
                        ja: "スタジオショールーム・OEM/ODMライン",
                        ru: "Дизайнерские шоурумы и пошив OEM/ODM",
                        es: "Showrooms de diseño y confección OEM/ODM",
                        ko: "디자이너 쇼룸 및 OEM/ODM 생산 라인",
                        de: "Design-Showrooms & Private-Label OEM/ODM"
                    )
                ),
            ],
            buyerTips: [
                LioSourcingCopy(
                    en: "Arrive 08:00–11:30; F1–F3 are wholesale only (no trying on)—state pack quantity upfront.",
                    zh: "建议 08:00–11:30 到场；1–3 楼不试穿、不零售，直接报每款拿货件数询价。",
                    fr: "Venez entre 8h et 11h30 ; pas d'essayage aux étages 1–3, annoncez vos quantités d'emblée.",
                    ja: "8:00〜11:30の訪問がおすすめ。1〜3階は試着不可のため希望数量を先に伝えましょう。",
                    ru: "Приходите в 08:00–11:30; на 1–3 этажах примерки нет, сразу называйте объём партии.",
                    es: "Llega entre 08:00 y 11:30; plantas 1–3 sin probadores, indica tu cantidad por modelo.",
                    ko: "08:00–11:30 방문 권장. 1–3층은 시착 불가하므로 수량을 먼저 제시해 단가를 문의하세요.",
                    de: "Komm zwischen 08:00 und 11:30 Uhr; Etagen 1–3 ohne Anprobe, nenne direkt deine Stückzahl."
                ),
            ]
        ),
        LioSourcingMarket(
            id: "gz.baima-garment",
            hub: .guangzhou,
            nameZH: "广州白马服装市场",
            addressZH: "广州市越秀区站南路16号",
            name: LioSourcingCopy(
                en: "Guangzhou Baima Garment Market",
                zh: "广州白马服装市场",
                fr: "Marché textile Baima de Canton",
                ja: "広州白馬アパレル市場",
                ru: "Рынок одежды Байма (Гуанчжоу)",
                es: "Mercado textil Baima de Cantón",
                ko: "광저우 바이마 의류 시장",
                de: "Guangzhou Baima Bekleidungsmarkt"
            ),
            metro: LioSourcingCopy(
                en: "Metro Line 2 / 5, Guangzhou Railway Station (Exit F/G)",
                zh: "地铁2/5号线 广州火车站（F/G 口步行6分钟）",
                fr: "Métro L2 / L5, Gare de Guangzhou (Sortie F/G)",
                ja: "地下鉄2/5号線 広州火車駅（F/G出口）",
                ru: "Метро Л2/Л5, Вокзал Гуанчжоу (выход F/G)",
                es: "Metro L2/L5, Estación de Cantón (Salida F/G)",
                ko: "지하철 2·5호선 광저우기차역(F/G 출구)",
                de: "U-Bahn L2 / L5, Bahnhof Guangzhou (Ausgang F/G)"
            ),
            hours: LioSourcingCopy(
                en: "09:00–17:30",
                zh: "09:00–17:30",
                fr: "09h00–17h30",
                ja: "09:00〜17:30",
                ru: "09:00–17:30",
                es: "09:00–17:30",
                ko: "09:00–17:30",
                de: "09:00–17:30 Uhr"
            ),
            floors: [
                LioSourcingFloor(
                    id: "gz.baima.f1-4",
                    floorCode: "F1–F4",
                    focus: LioSourcingCopy(
                        en: "Mid-to-upper women's collections & studio garment sampling",
                        zh: "中高端成熟女装、设计师品牌档口与打样",
                        fr: "Collections féminines milieu/haut de gamme et patronage",
                        ja: "中高級レディース・スタジオサンプル",
                        ru: "Женские коллекции среднего и высокого сегмента",
                        es: "Moda femenina gama media-alta y muestrarios",
                        ko: "중고급 여성복 및 스튜디오 샘플링",
                        de: "Gehobene Damenkollektionen & Musterfertigung"
                    )
                ),
                LioSourcingFloor(
                    id: "gz.baima.f5-8",
                    floorCode: "F5–F8",
                    focus: LioSourcingCopy(
                        en: "Men's tailored lines, knitwear & export OEM showrooms",
                        zh: "精品男装、大衣针织与出口贴牌展厅",
                        fr: "Prêt-à-porter masculin, maille et showrooms export OEM",
                        ja: "メンズ・ニット・輸出向けOEMショールーム",
                        ru: "Мужская одежда, трикотаж и экспортные OEM-шоурумы",
                        es: "Moda masculina, punto y showrooms OEM exportación",
                        ko: "남성복·니트웨어 및 수출 OEM 쇼룸",
                        de: "Herrenmode, Strickwaren & Export-OEM-Showrooms"
                    )
                ),
            ],
            buyerTips: [
                LioSourcingCopy(
                    en: "Ask for US/EU size grading and custom care-label MOQ before confirming sample price.",
                    zh: "议价前先确认是否自有工厂、欧美尺码打版及自定义水洗标起订量。",
                    fr: "Demandez la gradation US/UE et la MOQ d'étiquettes personnalisées avant de commander.",
                    ja: "サンプル前に欧米サイズ展開とオリジナル品質表示タグのMOQを確認しましょう。",
                    ru: "Заранее уточните размерную сетку US/EU и MOQ для собственных бирок.",
                    es: "Confirma tallaje US/UE y MOQ de etiquetas propias antes de pagar muestras.",
                    ko: "샘플 주문 전 구미 사이즈 그레이딩과 라벨 맞춤 MOQ를 확인하세요.",
                    de: "Kläre US-/EU-Größenspiegel und Mindestmenge für eigene Pflegeetiketten vorab."
                ),
            ]
        ),
        LioSourcingMarket(
            id: "gz.shahe-garment",
            hub: .guangzhou,
            nameZH: "沙河服装批发市场（万佳 / 金马）",
            addressZH: "广州市天河区濂泉路 / 先烈东路一带",
            name: LioSourcingCopy(
                en: "Shahe Garment Market (Wanjia / Jinma)",
                zh: "沙河服装批发市场（万佳 / 金马）",
                fr: "Marché de gros Shahe (Wanjia / Jinma)",
                ja: "沙河アパレル卸売市場（万佳・金馬）",
                ru: "Оптовый рынок Шахэ (Wanjia / Jinma)",
                es: "Mercado mayorista Shahe (Wanjia / Jinma)",
                ko: "사허 의류 도매시장 (완자/진마)",
                de: "Shahe Bekleidungsgroßmarkt (Wanjia / Jinma)"
            ),
            metro: LioSourcingCopy(
                en: "Metro Line 6, Shaheding or Shahe Station",
                zh: "地铁6号线 沙河顶站 / 沙河站",
                fr: "Métro L6, Shaheding ou Shahe",
                ja: "地下鉄6号線 沙河頂駅 / 沙河駅",
                ru: "Метро Л6, Шахэдин или Шахэ",
                es: "Metro L6, Shaheding o Shahe",
                ko: "지하철 6호선 사허딩역 / 사허역",
                de: "U-Bahn L6, Shaheding oder Shahe"
            ),
            hours: LioSourcingCopy(
                en: "05:30–13:00 (very early open, midday close)",
                zh: "05:30–13:00（极早开市、午间闭市）",
                fr: "05h30–13h00 (ouverture très matinale)",
                ja: "05:30〜13:00（早朝開場・昼頃閉店）",
                ru: "05:30–13:00 (раннее открытие, закрытие к обеду)",
                es: "05:30–13:00 (apertura muy temprana)",
                ko: "05:30–13:00 (새벽 개장, 정오 마감)",
                de: "05:30–13:00 Uhr (sehr früher Beginn, mittags Schluss)"
            ),
            floors: [
                LioSourcingFloor(
                    id: "gz.shahe.f1-4",
                    floorCode: "F1–F4",
                    focus: LioSourcingCopy(
                        en: "High-volume value basics, denim, tees & e-commerce fast stock",
                        zh: "高性价比走量基础款、牛仔裤、T 恤与跨境电商现货",
                        fr: "Basiques volume, denim, t-shirts et stock e-commerce",
                        ja: "量販ベーシック・デニム・Tシャツ・EC即納在庫",
                        ru: "Базовая одежда оптом, деним и быстрые остатки для маркетплейсов",
                        es: "Básicos de volumen, denim, camisetas y stock e-commerce",
                        ko: "대량 베이직·데님·티셔츠 및 이커머스 즉시 재고",
                        de: "Volumen-Basics, Denim, Shirts & schneller E-Commerce-Bestand"
                    )
                ),
            ],
            buyerTips: [
                LioSourcingCopy(
                    en: "Travel light without rolling suitcases—aisles are packed with wholesale handcarts.",
                    zh: "场内拉货手推车极密集，建议轻装出行，勿拖大件行李箱进场。",
                    fr: "Voyagez léger sans valise à roulettes : les allées sont saturées de chariots.",
                    ja: "通路は台車が多く混雑するためスーツケースを持たず軽装で訪問しましょう。",
                    ru: "Приходите налегке без чемоданов — проходы плотно заняты тележками.",
                    es: "Ve ligero sin maletas con ruedas: los pasillos están llenos de carros de carga.",
                    ko: "통로에 화물 수레가 매우 많으므로 캐리어 없이 가볍게 방문하세요.",
                    de: "Reise leicht ohne Rollkoffer – die Gänge sind voller Großhandelskarren."
                ),
            ]
        ),
        LioSourcingMarket(
            id: "gz.zhongda-textile",
            hub: .guangzhou,
            nameZH: "中大国际轻纺城（中大布匹市场）",
            addressZH: "广州市海珠区瑞康路 / 新港西路144号",
            name: LioSourcingCopy(
                en: "Zhongda International Textile City",
                zh: "中大国际轻纺城（布匹市场）",
                fr: "Cité internationale du textile Zhongda",
                ja: "中大国際軽紡城（生地市場）",
                ru: "Международный текстильный город Чжунда",
                es: "Ciudad Textil Internacional Zhongda",
                ko: "중다 국제 방직성 (원단 시장)",
                de: "Zhongda International Textile City"
            ),
            metro: LioSourcingCopy(
                en: "Metro Line 8, Zhongda Station (Exit D directly into market)",
                zh: "地铁8号线 中大站（D 口出站即达）",
                fr: "Métro L8, Zhongda (Sortie D directe)",
                ja: "地下鉄8号線 中大駅（D出口直結）",
                ru: "Метро Л8, Чжунда (выход D прямо к рынку)",
                es: "Metro L8, Zhongda (Salida D directa)",
                ko: "지하철 8호선 중다역(D 출구 바로 연결)",
                de: "U-Bahn L8, Zhongda (Ausgang D direkt am Markt)"
            ),
            hours: LioSourcingCopy(
                en: "09:30–18:30",
                zh: "09:30–18:30",
                fr: "09h30–18h30",
                ja: "09:30〜18:30",
                ru: "09:30–18:30",
                es: "09:30–18:30",
                ko: "09:30–18:30",
                de: "09:30–18:30 Uhr"
            ),
            floors: [
                LioSourcingFloor(
                    id: "gz.zhongda.f1-3",
                    floorCode: "F1–F3",
                    focus: LioSourcingCopy(
                        en: "Woven/knit fabrics, activewear textiles, linen, denim & swatch cards",
                        zh: "梭织/针织面料、运动功能布、亚麻牛仔与色卡专区",
                        fr: "Tissus chaîne et trame, maille, sport, lin, denim et nuanciers",
                        ja: "織物・ニット生地・機能性素材・リネン・色見本帳",
                        ru: "Ткани, трикотаж, спортивные полотна, лён, деним и образцы",
                        es: "Tejidos planos, punto, telas técnicas, lino, denim y muestrarios",
                        ko: "직물·니트 원단, 기능성 소재, 린넨·데님 스와치",
                        de: "Web- & Strickstoffe, Funktionsstoffe, Leinen, Denim & Farbkarten"
                    )
                ),
                LioSourcingFloor(
                    id: "gz.zhongda.trims",
                    floorLabel: LioSourcingCopy(
                        en: "B1 & Trims",
                        zh: "B1 及辅料区",
                        fr: "B1 & Mercerie",
                        ja: "B1・副資材",
                        ru: "B1 и фурнитура",
                        es: "B1 y fornituras",
                        ko: "B1 및 부자재",
                        de: "B1 & Zubehör"
                    ),
                    focus: LioSourcingCopy(
                        en: "Zippers, buttons, hangtags, webbing & embroidery accessories",
                        zh: "拉链、纽扣、吊牌、织带与刺绣辅料",
                        fr: "Fermetures éclair, boutons, étiquettes, sangles et broderies",
                        ja: "ファスナー・ボタン・下げ札・テープ・刺繍資材",
                        ru: "Молнии, пуговицы, бирки, стропы и вышивальная фурнитура",
                        es: "Cremalleras, botones, etiquetas, cintas y bordados",
                        ko: "지퍼·단추·행택·웨빙 및 자수 부자재",
                        de: "Reißverschlüsse, Knöpfe, Hangtags, Gurtband & Stickerei-Zubehör"
                    )
                ),
            ],
            buyerTips: [
                LioSourcingCopy(
                    en: "Staple the booth card onto every swatch immediately and record GSM weight, width & OEKO-TEX status.",
                    zh: "拿到色卡立刻订上档口名片并拍照建档，写明克重（GSM）、幅宽与环保检测报告。",
                    fr: "Agrafez la carte du stand sur chaque échantillon et notez le grammage (GSM), la laize et OEKO-TEX.",
                    ja: "生地見本にはすぐ名刺をホチキス留めし、GSM・生地幅・OEKO-TEX有無を記録しましょう。",
                    ru: "Сразу скрепляйте визитку с образцом ткани и записывайте плотность (GSM), ширину и OEKO-TEX.",
                    es: "Grapa la tarjeta del puesto a cada muestra y anota gramaje (GSM), ancho y certificado OEKO-TEX.",
                    ko: "원단 스와치에 부스 명함을 바로 부착하고 GSM 중량·폭·OEKO-TEX 여부를 기록하세요.",
                    de: "Hefte die Standkarte direkt an jedes Stoffmuster und notiere GSM-Gewicht, Breite & OEKO-TEX."
                ),
            ]
        ),
        LioSourcingMarket(
            id: "gz.guihuagang-leather",
            hub: .guangzhou,
            nameZH: "桂花岗皮具箱包产业带（白云世界皮具贸易中心）",
            addressZH: "广州市白云区解放北路1356–1358号（桂花岗商圈）",
            name: LioSourcingCopy(
                en: "Guihuagang Leather & Luggage Hub",
                zh: "桂花岗皮具箱包（白云世界皮具城）",
                fr: "Pôle maroquinerie et bagages Guihuagang",
                ja: "桂花崗レザー・バッグ産業帯（白雲世界皮具城）",
                ru: "Кожгалантерейный центр Гуйхуаган",
                es: "Centro de marroquinería y equipaje Guihuagang",
                ko: "구이화강 가죽·가방 산업단지",
                de: "Guihuagang Lederwaren- & Gepäckzentrum"
            ),
            metro: LioSourcingCopy(
                en: "Metro Line 2 (Sanyuanli) or Line 11 (Ziyuangang)",
                zh: "地铁2号线 三元里站 / 地铁11号线 梓元岗站",
                fr: "Métro L2 (Sanyuanli) ou L11 (Ziyuangang)",
                ja: "地下鉄2号線（三元里）または11号線（梓元崗）",
                ru: "Метро Л2 (Саньюаньли) или Л11 (Цзыюаньган)",
                es: "Metro L2 (Sanyuanli) o L11 (Ziyuangang)",
                ko: "지하철 2호선(싼위안리) 또는 11호선(쯔위안강)",
                de: "U-Bahn L2 (Sanyuanli) oder L11 (Ziyuangang)"
            ),
            hours: LioSourcingCopy(
                en: "09:30–18:00",
                zh: "09:30–18:00",
                fr: "09h30–18h00",
                ja: "09:30〜18:00",
                ru: "09:30–18:00",
                es: "09:30–18:00",
                ko: "09:30–18:00",
                de: "09:30–18:00 Uhr"
            ),
            floors: [
                LioSourcingFloor(
                    id: "gz.guihuagang.f1-3",
                    floorCode: "F1–F3",
                    focus: LioSourcingCopy(
                        en: "Independent-design handbags, commuter packs & travel luggage",
                        zh: "自主设计女包、商务背包、旅行箱与真皮/素皮制品",
                        fr: "Sacs au design indépendant, sacs à dos et valises",
                        ja: "独自デザインバッグ・通勤リュック・スーツケース",
                        ru: "Сумки собственного дизайна, рюкзаки и чемоданы",
                        es: "Bolsos de diseño propio, mochilas y equipaje",
                        ko: "자체 디자인 핸드백·백팩 및 여행용 캐리어",
                        de: "Eigenständige Handtaschen, Rucksäcke & Reisegepäck"
                    )
                ),
                LioSourcingFloor(
                    id: "gz.guihuagang.f4-11",
                    floorCode: "F4–F11",
                    focus: LioSourcingCopy(
                        en: "Factory-direct private-label OEM/ODM showrooms & sample rooms",
                        zh: "工厂直营写字楼展厅、OEM/ODM 贴牌定制与打样工作室",
                        fr: "Showrooms usine directe OEM/ODM et ateliers prototypes",
                        ja: "工場直営OEM/ODMショールーム・試作スタジオ",
                        ru: "Прямые шоурумы фабрик OEM/ODM и комнаты образцов",
                        es: "Showrooms directos de fábrica OEM/ODM y muestrarios",
                        ko: "공장 직영 OEM/ODM 쇼룸 및 샘플실",
                        de: "Direkte Fabrik-Showrooms für Private-Label OEM/ODM"
                    )
                ),
            ],
            buyerTips: [
                LioSourcingCopy(
                    en: "Work strictly with licensed private-label OEM/ODM factories to protect customs & payment accounts.",
                    zh: "仅选择自有设计或合规 OEM/ODM 贴牌工厂，严守品牌知识产权合规以保护清关与收款通道。",
                    fr: "Travaillez uniquement avec des usines OEM/ODM sous marque propre pour rester conforme.",
                    ja: "通関・決済リスクを避けるため、自社ブランドOEM/ODM対応の正規工場のみと取引しましょう。",
                    ru: "Работайте только с легальными OEM/ODM-фабриками под собственным брендом для чистого экспорта.",
                    es: "Trabaja solo con fábricas OEM/ODM de marca propia para proteger aduanas y cobros.",
                    ko: "통관 및 결제 안전을 위해 반드시 자체 브랜드 OEM/ODM 정식 공장과 거래하세요.",
                    de: "Arbeite ausschließlich mit regulären Private-Label-OEM/ODM-Fabriken für Zoll- und Zahlungssicherheit."
                ),
            ]
        ),

        // MARK: Shenzhen (3)
        LioSourcingMarket(
            id: "sz.huaqiangbei-seg",
            hub: .shenzhen,
            nameZH: "华强北赛格电子市场",
            addressZH: "深圳市福田区华强北路1002号（赛格广场1–10层）",
            name: LioSourcingCopy(
                en: "Huaqiangbei SEG Electronics Market",
                zh: "华强北赛格电子市场",
                fr: "Marché électronique SEG de Huaqiangbei",
                ja: "華強北・賽格（SEG）電子市場",
                ru: "Рынок электроники SEG (Хуацянбэй)",
                es: "Mercado electrónico SEG de Huaqiangbei",
                ko: "화창베이 싸이거(SEG) 전자시장",
                de: "Huaqiangbei SEG Elektronikmarkt"
            ),
            metro: LioSourcingCopy(
                en: "Metro Line 1 (Huaqiang Road Exit A) / Lines 2 & 7 (Huaqiang North)",
                zh: "地铁1号线 华强路站 A 口 / 2、7号线 华强北站",
                fr: "Métro L1 (Huaqiang Road) / L2 & L7 (Huaqiang North)",
                ja: "地下鉄1号線（華強路A出口）/ 2・7号線（華強北）",
                ru: "Метро Л1 (Хуацянлу) / Л2 и Л7 (Хуацянбэй)",
                es: "Metro L1 (Huaqiang Road) / L2 y L7 (Huaqiang North)",
                ko: "지하철 1호선(화창루 A출구) / 2·7호선(화창베이)",
                de: "U-Bahn L1 (Huaqiang Road) / L2 & L7 (Huaqiang North)"
            ),
            hours: LioSourcingCopy(
                en: "10:00–18:00 (some IC counters close Sundays)",
                zh: "10:00–18:00（部分元器件柜台周日休息）",
                fr: "10h00–18h00 (certains comptoirs fermés le dimanche)",
                ja: "10:00〜18:00（一部IC店舗は日曜休業）",
                ru: "10:00–18:00 (часть лавок закрыта по воскресеньям)",
                es: "10:00–18:00 (algunos puestos cierran domingos)",
                ko: "10:00–18:00 (일부 IC 매장은 일요일 휴무)",
                de: "10:00–18:00 Uhr (einzelne IC-Stände sonntags zu)"
            ),
            floors: [
                LioSourcingFloor(
                    id: "sz.seg.f1-2",
                    floorCode: "F1–F2",
                    focus: LioSourcingCopy(
                        en: "ICs, passives, connectors, sensors & electromechanical counters",
                        zh: "IC 芯片、阻容、连接器、传感器与开关现货柜台",
                        fr: "Circuits intégrés, composants passifs, connecteurs et capteurs",
                        ja: "ICチップ・受動部品・コネクタ・センサー即納",
                        ru: "Микросхемы, резисторы, разъёмы и датчики",
                        es: "Circuitos integrados, conectores y sensores",
                        ko: "IC 칩·수동소자·커넥터·센서 즉시 구매",
                        de: "ICs, passive Bauteile, Stecker & Sensoren"
                    )
                ),
                LioSourcingFloor(
                    id: "sz.seg.f3-10",
                    floorCode: "F3–F10",
                    focus: LioSourcingCopy(
                        en: "Dev boards, test meters, power modules & small-batch PCBA offices",
                        zh: "开发板、测试仪表、电源方案与小批量 PCBA 接单处",
                        fr: "Cartes de développement, appareils de mesure et PCBA petites séries",
                        ja: "開発ボード・測定器・電源モジュール・少量PCBA",
                        ru: "Отладочные платы, измерители и мелкосерийный PCBA",
                        es: "Placas de desarrollo, medidores y PCBA en lotes pequeños",
                        ko: "개발보드·계측기·전원 모듈 및 소량 PCBA",
                        de: "Entwicklungsboards, Messgeräte & Kleinserien-PCBA"
                    )
                ),
            ],
            buyerTips: [
                LioSourcingCopy(
                    en: "Request lot batch codes for critical ICs and verify CE/FCC/UL/RoHS & UN38.3 before bulk orders.",
                    zh: "关键芯片务必索要批次号与授权溯源，批量下单前先确认 CE/FCC/UL/RoHS 与 UN38.3 报告。",
                    fr: "Exigez les codes de lot pour les IC critiques et vérifiez CE/FCC/UL/RoHS et UN38.3.",
                    ja: "主要ICはロット番号を確認し、量産前にCE/FCC/UL/RoHS・UN38.3報告書を取り寄せましょう。",
                    ru: "Запрашивайте номера партий для ключевых чипов и проверяйте CE/FCC/UL/RoHS и UN38.3.",
                    es: "Pide códigos de lote en chips clave y confirma informes CE/FCC/UL/RoHS y UN38.3.",
                    ko: "핵심 IC는 로트 번호를 확인하고 대량 발주 전 CE/FCC/UL/RoHS·UN38.3 성적서를 확보하세요.",
                    de: "Fordere Chargencodes für kritische ICs an und prüfe CE/FCC/UL/RoHS sowie UN38.3 vorab."
                ),
            ]
        ),
        LioSourcingMarket(
            id: "sz.huaqiang-electronic-world",
            hub: .shenzhen,
            nameZH: "华强电子世界（一号店 / 二号店）",
            addressZH: "深圳市福田区华强北路1019号 / 1020号",
            name: LioSourcingCopy(
                en: "Huaqiang Electronic World",
                zh: "华强电子世界（一号/二号店）",
                fr: "Huaqiang Electronic World",
                ja: "華強電子世界（1号店・2号店）",
                ru: "Huaqiang Electronic World",
                es: "Huaqiang Electronic World",
                ko: "화창 전자세계 (1·2호점)",
                de: "Huaqiang Electronic World"
            ),
            metro: LioSourcingCopy(
                en: "Metro Line 2 / 7, Huaqiang North Station (Exit A/B)",
                zh: "地铁2/7号线 华强北站（A/B 口）",
                fr: "Métro L2 / L7, Huaqiang North (Sortie A/B)",
                ja: "地下鉄2/7号線 華強北駅（A/B出口）",
                ru: "Метро Л2/Л7, Хуацянбэй (выход A/B)",
                es: "Metro L2/L7, Huaqiang North (Salida A/B)",
                ko: "지하철 2·7호선 화창베이역(A/B 출구)",
                de: "U-Bahn L2 / L7, Huaqiang North (Ausgang A/B)"
            ),
            hours: LioSourcingCopy(
                en: "10:00–18:30",
                zh: "10:00–18:30",
                fr: "10h00–18h30",
                ja: "10:00〜18:30",
                ru: "10:00–18:30",
                es: "10:00–18:30",
                ko: "10:00–18:30",
                de: "10:00–18:30 Uhr"
            ),
            floors: [
                LioSourcingFloor(
                    id: "sz.hqew.f1-2",
                    floorCode: "F1–F2",
                    focus: LioSourcingCopy(
                        en: "LED lighting, charging accessories, cables & power adapters",
                        zh: "LED 照明、充电配件、线材连接器与电源适配器",
                        fr: "Éclairage LED, accessoires de charge, câbles et adaptateurs",
                        ja: "LED照明・充電アクセサリ・ケーブル・電源アダプタ",
                        ru: "LED-освещение, зарядные аксессуары, кабели и блоки питания",
                        es: "Iluminación LED, carga, cables y adaptadores",
                        ko: "LED 조명·충전 액세서리·케이블·어댑터",
                        de: "LED-Beleuchtung, Ladezubehör, Kabel & Netzteile"
                    )
                ),
                LioSourcingFloor(
                    id: "sz.hqew.f3-6",
                    floorCode: "F3–F6",
                    focus: LioSourcingCopy(
                        en: "Smart-home modules, security & consumer electronics OEM/ODM",
                        zh: "智能家居模块、安防与消费电子 OEM/ODM 贴牌展厅",
                        fr: "Domotique, sécurité et électronique grand public OEM/ODM",
                        ja: "スマートホーム・防犯・家電OEM/ODMブース",
                        ru: "Умный дом, камеры и OEM/ODM электроника",
                        es: "Hogar inteligente, seguridad y electrónica OEM/ODM",
                        ko: "스마트홈·보안 기기 및 가전 OEM/ODM 쇼룸",
                        de: "Smart-Home-Module, Sicherheit & Elektronik OEM/ODM"
                    )
                ),
            ],
            buyerTips: [
                LioSourcingCopy(
                    en: "Compare standard-housing OEM vs private tooling fees, and follow lithium-battery export declaration rules.",
                    zh: "重点对比公模贴牌与私模开模费；含锂电池样品须走合规含电寄送申报。",
                    fr: "Comparez OEM boîtier standard vs moule privé ; déclarez les batteries lithium.",
                    ja: "既存筐体OEMと専用金型費用を比較し、リチウム電池品は航空輸送申告規定を守りましょう。",
                    ru: "Сравнивайте стандартный корпус и пресс-форму; соблюдайте правила перевозки литиевых батарей.",
                    es: "Compara carcasa estándar vs molde propio y declara baterías de litio al enviar muestras.",
                    ko: "공용 금형 OEM과 전용 금형 비용을 비교하고 리튬배터리 샘플 신고 규정을 준수하세요.",
                    de: "Vergleiche Standardgehäuse-OEM mit Werkzeugkosten und beachte Lithium-Akku-Versandregeln."
                ),
            ]
        ),
        LioSourcingMarket(
            id: "sz.shuibei-jewelry",
            hub: .shenzhen,
            nameZH: "水贝珠宝交易中心（水贝国际 / 水贝万山 / 水贝金座）",
            addressZH: "深圳市罗湖区贝丽北路与水贝一路交汇处",
            name: LioSourcingCopy(
                en: "Shuibei Jewelry Hub (IBC / Wanshan / Jinzuo)",
                zh: "水贝珠宝交易中心（国际 / 万山 / 金座）",
                fr: "Centre joaillier de Shuibei (IBC / Wanshan)",
                ja: "水貝ジュエリー取引センター",
                ru: "Ювелирный центр Шуйбэй (IBC / Wanshan)",
                es: "Centro de Joyería Shuibei (IBC / Wanshan)",
                ko: "수이베이 주얼리 거래센터",
                de: "Shuibei Schmuckhandelszentrum (IBC / Wanshan)"
            ),
            metro: LioSourcingCopy(
                en: "Metro Line 7 (Shuibei Exit B) or Lines 3 & 7 (Tianbei Exit F)",
                zh: "地铁7号线 水贝站 B 口 / 3、7号线 田贝站 F 口",
                fr: "Métro L7 (Shuibei B) ou L3/L7 (Tianbei F)",
                ja: "地下鉄7号線（水貝B出口）/ 3・7号線（田貝F出口）",
                ru: "Метро Л7 (Шуйбэй B) или Л3/Л7 (Тяньбэй F)",
                es: "Metro L7 (Shuibei B) o L3/L7 (Tianbei F)",
                ko: "지하철 7호선(수이베이 B출구) / 3·7호선(톈베이 F출구)",
                de: "U-Bahn L7 (Shuibei B) oder L3/L7 (Tianbei F)"
            ),
            hours: LioSourcingCopy(
                en: "10:00–18:30",
                zh: "10:00–18:30",
                fr: "10h00–18h30",
                ja: "10:00〜18:30",
                ru: "10:00–18:30",
                es: "10:00–18:30",
                ko: "10:00–18:30",
                de: "10:00–18:30 Uhr"
            ),
            floors: [
                LioSourcingFloor(
                    id: "sz.shuibei.b1-2",
                    floorCode: "B1–F2",
                    focus: LioSourcingCopy(
                        en: "Fine gold, 18K & 925 silver priced by spot weight + crafting fee",
                        zh: "足金、18K 金与 925 银饰（实时金价 × 克重 + 工费）",
                        fr: "Or fin, 18K et argent 925 au cours du gramme + façon",
                        ja: "純金・18K・925シルバー（相場重量＋加工費）",
                        ru: "Золото, 18K и серебро 925 (биржевая цена за грамм + работа)",
                        es: "Oro fino, 18K y plata 925 (cotización por gramo + mano de obra)",
                        ko: "순금·18K·925 실버 (시세 중량 + 공임 투명 견적)",
                        de: "Feingold, 18K & 925 Silber nach Tageskurs + Arbeitslohn"
                    )
                ),
                LioSourcingFloor(
                    id: "sz.shuibei.f3-5",
                    floorCode: "F3–F5",
                    focus: LioSourcingCopy(
                        en: "Lab-grown diamonds, gemstones, pearls & bespoke OEM studios",
                        zh: "培育钻石、彩宝珍珠裸石与海外独立品牌定制工作室",
                        fr: "Diamants de laboratoire, pierres, perles et ateliers OEM",
                        ja: "ラボグロウンダイヤ・天然石・パール・OEMスタジオ",
                        ru: "Лабораторные бриллианты, камни, жемчуг и OEM-мастерские",
                        es: "Diamantes de laboratorio, gemas, perlas y talleres OEM",
                        ko: "랩그로운 다이아·원석·진주 및 OEM 맞춤 스튜디오",
                        de: "Labordiamanten, Edelsteine, Perlen & OEM-Ateliers"
                    )
                ),
            ],
            buyerTips: [
                LioSourcingCopy(
                    en: "Use accredited on-site gem labs (such as NGTC) to independently certify precious metals and stones.",
                    zh: "商圈内设有 NGTC 等持牌检测机构，贵重样品建议现场送检出具独立证书。",
                    fr: "Faites certifier pierres et métaux sur place par un laboratoire accrédité (ex. NGTC).",
                    ja: "市場内の公認鑑定機関（NGTC等）で貴金属・宝石の証明書をその場で発行できます。",
                    ru: "Проверяйте драгметаллы и камни на месте в аккредитованных лабораториях (например, NGTC).",
                    es: "Usa laboratorios gemológicos acreditados en la zona (como NGTC) para certificar tus piezas.",
                    ko: "단지 내 공인 감정원(NGTC 등)에서 귀금속·보석 감별서를 현장에서 바로 발급받으세요.",
                    de: "Nutze akkreditierte Prüflabore vor Ort (z. B. NGTC) für unabhängige Edelmetall- & Steinzertifikate."
                ),
            ]
        ),

        // MARK: Foshan (3)
        LioSourcingMarket(
            id: "fs.lecong-louvre",
            hub: .foshan,
            nameZH: "乐从罗浮宫国际家具博览中心",
            addressZH: "佛山市顺德区乐从镇河滨南路3号",
            name: LioSourcingCopy(
                en: "Louvre International Furniture Center",
                zh: "乐从罗浮宫国际家具博览中心",
                fr: "Centre international du meuble Louvre (Lecong)",
                ja: "楽従ルーヴル国際家具博覧センター",
                ru: "Международный мебельный центр Louvre (Лэцун)",
                es: "Centro Internacional de Muebles Louvre (Lecong)",
                ko: "러충 루브르 국제 가구 박람센터",
                de: "Louvre International Furniture Center (Lecong)"
            ),
            metro: LioSourcingCopy(
                en: "Guangfo Line (Shijilian / Dongping) + 10 min taxi",
                zh: "广佛线 世纪莲站 / 东平站转打车约10分钟",
                fr: "Ligne Guangfo (Shijilian / Dongping) + 10 min taxi",
                ja: "広仏線（世紀蓮/東平）からタクシー約10分",
                ru: "Линия Гуанфо (Шицзилянь / Дунпин) + 10 мин такси",
                es: "Línea Guangfo (Shijilian / Dongping) + 10 min taxi",
                ko: "광포선(스지롄/둥핑) + 택시 약 10분",
                de: "Guangfo-Linie (Shijilian / Dongping) + 10 Min. Taxi"
            ),
            hours: LioSourcingCopy(
                en: "09:00–18:30",
                zh: "09:00–18:30",
                fr: "09h00–18h30",
                ja: "09:00〜18:30",
                ru: "09:00–18:30",
                es: "09:00–18:30",
                ko: "09:00–18:30",
                de: "09:00–18:30 Uhr"
            ),
            floors: [
                LioSourcingFloor(
                    id: "fs.louvre.f1-3",
                    floorCode: "F1–F3",
                    focus: LioSourcingCopy(
                        en: "Modern sofas, solid-wood dining, upholstered beds & design galleries",
                        zh: "现代沙发、实木餐厅、软体床具与设计品牌馆",
                        fr: "Canapés modernes, salles à manger bois massif et galeries design",
                        ja: "モダンソファ・無垢材ダイニング・デザインギャラリー",
                        ru: "Современные диваны, массив дерева и дизайнерские залы",
                        es: "Sofás modernos, comedores de madera maciza y galerías",
                        ko: "모던 소파·원목 다이닝·디자인 브랜드관",
                        de: "Moderne Sofas, Massivholz-Esszimmer & Designgalerien"
                    )
                ),
                LioSourcingFloor(
                    id: "fs.louvre.f4-6",
                    floorCode: "F4–F6",
                    focus: LioSourcingCopy(
                        en: "Lighting, hospitality contract suites & export trade service desk",
                        zh: "灯饰软装、户外家具、酒店工程定制与外贸服务区",
                        fr: "Luminaires, mobilier hôtelier et bureau export",
                        ja: "照明・ホテル向け特注家具・輸出サービス窓口",
                        ru: "Освещение, мебель для отелей и отдел экспорта",
                        es: "Iluminación, proyectos hoteleros y oficina de exportación",
                        ko: "조명·호텔 프로젝트 맞춤 가구 및 수출 지원 데스크",
                        de: "Beleuchtung, Hotel-Objektmöbel & Exportservice"
                    )
                ),
            ],
            buyerTips: [
                LioSourcingCopy(
                    en: "Ask for container FOB Foshan/Shenzhen quotes plus ISPM-15 fumigation and TB117 / BS5852 fire specs.",
                    zh: "请按工程或拼柜口径询 FOB 佛山/深圳价，并确认 ISPM-15 熏蒸与 TB117 / BS5852 阻燃标准。",
                    fr: "Demandez les tarifs FOB conteneur, fumigation ISPM-15 et normes feu TB117 / BS5852.",
                    ja: "展示小売価格ではなくFOBコンテナ単価、ISPM-15燻蒸・TB117/BS5852防炎規格を確認しましょう。",
                    ru: "Запрашивайте FOB-цены на контейнер, фумигацию ISPM-15 и нормы огнестойкости TB117 / BS5852.",
                    es: "Pide precios FOB contenedor, fumigación ISPM-15 y certificaciones ignífugas TB117 / BS5852.",
                    ko: "컨테이너 기준 FOB 단가와 ISPM-15 훈증·TB117/BS5852 난연 규격을 확인하세요.",
                    de: "Frage nach Container-FOB-Preisen sowie ISPM-15-Begasung und TB117-/BS5852-Brandschutz."
                ),
            ]
        ),
        LioSourcingMarket(
            id: "fs.sunlink-furniture",
            hub: .foshan,
            nameZH: "顺联家具城（北区 / 南区）",
            addressZH: "佛山市顺德区乐从镇325国道顺联家具城北区/南区",
            name: LioSourcingCopy(
                en: "Sunlink Furniture City (North & South)",
                zh: "顺联家具城（北区 / 南区）",
                fr: "Sunlink Furniture City (Nord & Sud)",
                ja: "順聯家具城（北区・南区）",
                ru: "Мебельный город Sunlink (Север и Юг)",
                es: "Sunlink Furniture City (Norte y Sur)",
                ko: "순롄 가구타운 (북구/남구)",
                de: "Sunlink Furniture City (Nord & Süd)"
            ),
            metro: LioSourcingCopy(
                en: "Guangfo Line (Dongping Station) + 12 min taxi",
                zh: "广佛线 东平站转打车约12分钟",
                fr: "Ligne Guangfo (Dongping) + 12 min taxi",
                ja: "広仏線（東平駅）からタクシー約12分",
                ru: "Линия Гуанфо (Дунпин) + 12 мин такси",
                es: "Línea Guangfo (Dongping) + 12 min taxi",
                ko: "광포선(둥핑역) + 택시 약 12분",
                de: "Guangfo-Linie (Dongping) + 12 Min. Taxi"
            ),
            hours: LioSourcingCopy(
                en: "09:00–18:00",
                zh: "09:00–18:00",
                fr: "09h00–18h00",
                ja: "09:00〜18:00",
                ru: "09:00–18:00",
                es: "09:00–18:00",
                ko: "09:00–18:00",
                de: "09:00–18:00 Uhr"
            ),
            floors: [
                LioSourcingFloor(
                    id: "fs.sunlink.north",
                    floorLabel: LioSourcingCopy(
                        en: "North F1–F4",
                        zh: "北区 F1–F4",
                        fr: "Nord F1–F4",
                        ja: "北館 F1–F4",
                        ru: "Север F1–F4",
                        es: "Norte F1–F4",
                        ko: "북관 F1–F4",
                        de: "Nord F1–F4"
                    ),
                    focus: LioSourcingCopy(
                        en: "Residential furniture, dining sets & factory-direct wholesale halls",
                        zh: "中高档民用家具、餐桌椅与源头工厂直营批发馆",
                        fr: "Mobilier résidentiel et halls de vente directe d'usine",
                        ja: "住宅向け家具・ダイニングセット・工場直営館",
                        ru: "Жилая мебель и прямые оптовые залы фабрик",
                        es: "Mueble residencial y pabellones directos de fábrica",
                        ko: "주거용 가구·식탁 세트 및 공장 직영 도매관",
                        de: "Wohnmöbel, Essgruppen & direkte Fabrikhallen"
                    )
                ),
                LioSourcingFloor(
                    id: "fs.sunlink.south",
                    floorLabel: LioSourcingCopy(
                        en: "South F1–F4",
                        zh: "南区 F1–F4",
                        fr: "Sud F1–F4",
                        ja: "南館 F1–F4",
                        ru: "Юг F1–F4",
                        es: "Sur F1–F4",
                        ko: "남관 F1–F4",
                        de: "Süd F1–F4"
                    ),
                    focus: LioSourcingCopy(
                        en: "Commercial office, cafe/restaurant seating & export volume lines",
                        zh: "商用办公、餐厅咖啡馆桌椅与高性价比出口款",
                        fr: "Mobilier de bureau, cafés/restaurants et gammes export",
                        ja: "オフィス・飲食店向け家具・輸出量販ライン",
                        ru: "Офисная мебель, HoReCa и экспортные линейки",
                        es: "Oficina, hostelería y líneas de exportación",
                        ko: "사무용·카페/레스토랑 가구 및 수출 주력 라인",
                        de: "Büro-, Gastronomiemöbel & Export-Volumenlinien"
                    )
                ),
            ],
            buyerTips: [
                LioSourcingCopy(
                    en: "Record carton CBM volume and knock-down (KD) flat-pack options to optimize sea freight.",
                    zh: "建档时顺手记下外箱体积（CBM）与平板拆装（KD）方案，可显著降低海运头程成本。",
                    fr: "Notez le volume CBM et les options démontables (KD) pour réduire le fret maritime.",
                    ja: "海上運賃を抑えるため梱包体積（CBM）と組立式（KD）対応もメモしておきましょう。",
                    ru: "Записывайте объём упаковки (CBM) и разборную упаковку (KD) для экономии на морской доставке.",
                    es: "Registra el volumen CBM y opciones desmontables (KD) para ahorrar en flete marítimo.",
                    ko: "해상 운임 절감을 위해 포장 부피(CBM)와 조립식(KD) 포장 가능 여부를 함께 기록하세요.",
                    de: "Notiere Kartonvolumen (CBM) und Flat-Pack-Optionen (KD) zur Seefrachtoptimierung."
                ),
            ]
        ),
        LioSourcingMarket(
            id: "fs.lecong-longjiang-supply",
            hub: .foshan,
            nameZH: "龙江家具材料市场与工厂配套带",
            addressZH: "佛山市顺德区龙江镇325国道亚洲国际家具材料交易中心一带",
            name: LioSourcingCopy(
                en: "Longjiang Furniture Materials Belt",
                zh: "龙江家具材料与工厂配套带",
                fr: "Pôle matériaux d'ameublement de Longjiang",
                ja: "龍江家具資材・工場ベルト",
                ru: "Кластер мебельных материалов Лунцзян",
                es: "Cinturón de materiales de muebles Longjiang",
                ko: "룽장 가구 자재 및 공장 벨트",
                de: "Longjiang Möbelmaterialien-Zentrum"
            ),
            metro: LioSourcingCopy(
                en: "20–25 min taxi south from Lecong along G325",
                zh: "从乐从商圈沿325国道打车约20–25分钟",
                fr: "20–25 min en taxi au sud de Lecong (G325)",
                ja: "楽従からG325沿いにタクシー20〜25分",
                ru: "20–25 мин на такси на юг от Лэцуна по G325",
                es: "20–25 min en taxi al sur de Lecong por G325",
                ko: "러충에서 G325 도로 따라 택시 20–25분",
                de: "20–25 Min. Taxi südlich von Lecong entlang G325"
            ),
            hours: LioSourcingCopy(
                en: "09:00–18:00",
                zh: "09:00–18:00",
                fr: "09h00–18h00",
                ja: "09:00〜18:00",
                ru: "09:00–18:00",
                es: "09:00–18:00",
                ko: "09:00–18:00",
                de: "09:00–18:00 Uhr"
            ),
            floors: [
                LioSourcingFloor(
                    id: "fs.longjiang.materials",
                    floorLabel: LioSourcingCopy(
                        en: "Material Halls",
                        zh: "材料展馆",
                        fr: "Halls matériaux",
                        ja: "資材館",
                        ru: "Залы материалов",
                        es: "Naves materiales",
                        ko: "자재 전시관",
                        de: "Materialhallen"
                    ),
                    focus: LioSourcingCopy(
                        en: "Upholstery fabrics, foam, hinges, solid-wood frames & export packing",
                        zh: "沙发面料、海绵、五金铰链、实木框架与出口包装材料",
                        fr: "Tissus d'ameublement, mousses, charnières, bois et emballages",
                        ja: "張り地・ウレタン・金具・木枠・輸出梱包材",
                        ru: "Обивочные ткани, фурнитура, каркасы и экспортная упаковка",
                        es: "Tapicería, espumas, herrajes, estructuras y embalaje export",
                        ko: "소파 원단·폼·하드웨어·원목 프레임 및 수출 포장재",
                        de: "Polsterstoffe, Schaumstoffe, Beschläge, Holzrahmen & Exportverpackung"
                    )
                ),
            ],
            buyerTips: [
                LioSourcingCopy(
                    en: "Book licensed third-party QC (QIMA / SGS) for carton drop tests & timber moisture checks pre-shipment.",
                    zh: "大货装柜前建议预约持牌第三方机构（QIMA / SGS）做包装跌落测试与木材含水率抽检。",
                    fr: "Planifiez une inspection tierce agréée (QIMA / SGS) pour les tests de chute et d'humidité.",
                    ja: "出荷前に認可第三者検品（QIMA / SGS）で落下試験と木材含水率検査を依頼すると安心です。",
                    ru: "Закажите инспекцию QIMA / SGS для дроп-теста упаковки и проверки влажности древесины.",
                    es: "Programa inspección externa (QIMA / SGS) para prueba de caída y humedad de madera.",
                    ko: "선적 전 인가 제3자 검품(QIMA / SGS)으로 낙하 테스트와 목재 함수율을 점검하세요.",
                    de: "Buche vor Versand eine lizenzierte QC-Prüfung (QIMA / SGS) für Falltests & Holzfeuchte."
                ),
            ]
        ),

        // MARK: Yiwu (Districts 1-6 including District 6 Global Digital Trade Center)
        LioSourcingMarket(
            id: "yw.futian-d1",
            hub: .yiwu,
            nameZH: "义乌国际商贸城一区",
            addressZH: "义乌市稠州北路与福田路交叉口（一区）",
            name: LioSourcingCopy(
                en: "Yiwu Trade City — District 1",
                zh: "义乌国际商贸城一区",
                fr: "Yiwu Trade City — Zone 1",
                ja: "義烏国際商貿城 1区",
                ru: "Рынок Иу — Секция 1",
                es: "Yiwu Trade City — Distrito 1",
                ko: "이우 국제상무성 1구",
                de: "Yiwu Trade City — Bezirk 1"
            ),
            metro: LioSourcingCopy(
                en: "International Trade City Station / District 1 West Gate",
                zh: "国际商贸城站 / 一区西大门公交枢纽",
                fr: "Station International Trade City / Porte Ouest Zone 1",
                ja: "国際商貿城駅 / 1区西門",
                ru: "Станция International Trade City / Западные ворота 1",
                es: "Estación International Trade City / Puerta Oeste D1",
                ko: "국제상무성역 / 1구 서문",
                de: "Station International Trade City / Westtor Bezirk 1"
            ),
            hours: LioSourcingCopy(
                en: "09:00–17:00",
                zh: "09:00–17:00",
                fr: "09h00–17h00",
                ja: "09:00〜17:00",
                ru: "09:00–17:00",
                es: "09:00–17:00",
                ko: "09:00–17:00",
                de: "09:00–17:00 Uhr"
            ),
            floors: [
                LioSourcingFloor(
                    id: "yw.d1.f1-4",
                    floorCode: "F1–F4",
                    focus: LioSourcingCopy(
                        en: "F1 flowers & toys · F2–F3 fashion jewelry & crafts · F4 factory outlets",
                        zh: "1楼仿真花与玩具 · 2–3楼饰品工艺品 · 4楼工厂直销馆",
                        fr: "É1 fleurs & jouets · É2–3 bijoux & déco · É4 usines",
                        ja: "1F造花・玩具 / 2-3Fアクセサリー・工芸 / 4F工場直営",
                        ru: "1 эт. цветы и игрушки · 2–3 эт. бижутерия · 4 эт. фабрики",
                        es: "P1 flores y juguetes · P2–3 bisutería · P4 fábricas",
                        ko: "1층 조화·완구 · 2–3층 액세서리·공예 · 4층 공장 직영",
                        de: "E1 Blumen & Spielzeug · E2–3 Schmuck · E4 Fabrik-Outlets"
                    )
                ),
            ],
            buyerTips: [
                LioSourcingCopy(
                    en: "For kids' toys, request EN71 / ASTM F963 / CPSIA reports and save exact District-Floor-Street-Booth IDs.",
                    zh: "儿童玩具须索要 EN71 / ASTM F963 / CPSIA 检测报告，并立刻记下「区-楼-街-门牌号」。",
                    fr: "Pour les jouets, demandez EN71 / ASTM F963 / CPSIA et notez l'adresse exacte du stand.",
                    ja: "子供向け玩具はEN71/ASTM F963/CPSIA報告書を確認し、区・階・通り・ブース番号を必ず控えてください。",
                    ru: "Для детских игрушек требуйте EN71 / ASTM F963 / CPSIA и записывайте точный номер павильона.",
                    es: "Para juguetes pide informes EN71 / ASTM F963 / CPSIA y guarda el número exacto de puesto.",
                    ko: "어린이 완구는 EN71/ASTM F963/CPSIA 성적서를 요청하고 구·층·거리·부스 번호를 정확히 기록하세요.",
                    de: "Fordere für Spielzeug EN71-/ASTM-F963-/CPSIA-Berichte an und notiere die genaue Standnummer."
                ),
            ]
        ),
        LioSourcingMarket(
            id: "yw.futian-d2",
            hub: .yiwu,
            nameZH: "义乌国际商贸城二区",
            addressZH: "义乌市稠州北路（国际商贸城二区）",
            name: LioSourcingCopy(
                en: "Yiwu Trade City — District 2",
                zh: "义乌国际商贸城二区",
                fr: "Yiwu Trade City — Zone 2",
                ja: "義烏国際商貿城 2区",
                ru: "Рынок Иу — Секция 2",
                es: "Yiwu Trade City — Distrito 2",
                ko: "이우 국제상무성 2구",
                de: "Yiwu Trade City — Bezirk 2"
            ),
            metro: LioSourcingCopy(
                en: "Skybridge east from District 1",
                zh: "一区东侧连廊步行直达",
                fr: "Passerelle depuis la Zone 1",
                ja: "1区東側の連絡通路から徒歩",
                ru: "Переход на восток от Секции 1",
                es: "Pasarela al este del Distrito 1",
                ko: "1구 동쪽 연결 통로 도보 이동",
                de: "Fußgängerbrücke östlich von Bezirk 1"
            ),
            hours: LioSourcingCopy(
                en: "09:00–17:00",
                zh: "09:00–17:00",
                fr: "09h00–17h00",
                ja: "09:00〜17:00",
                ru: "09:00–17:00",
                es: "09:00–17:00",
                ko: "09:00–17:00",
                de: "09:00–17:00 Uhr"
            ),
            floors: [
                LioSourcingFloor(
                    id: "yw.d2.f1-4",
                    floorCode: "F1–F4",
                    focus: LioSourcingCopy(
                        en: "F1 bags & umbrellas · F2 hardware & tools · F3–F4 kitchenware & small appliances",
                        zh: "1楼箱包雨具 · 2楼五金工具 · 3–4楼厨卫小家电与数码配件",
                        fr: "É1 bagages · É2 quincaillerie/outils · É3–4 petit électroménager",
                        ja: "1Fバッグ・傘 / 2F工具・金物 / 3-4F小型家電・キッチン",
                        ru: "1 эт. сумки · 2 эт. инструменты · 3–4 эт. мелкая техника",
                        es: "P1 bolsos · P2 ferretería · P3–4 pequeños electrodomésticos",
                        ko: "1층 가방·우산 · 2층 공구·철물 · 3–4층 소형가전·주방",
                        de: "E1 Taschen · E2 Werkzeuge · E3–4 Küchen- & Kleingeräte"
                    )
                ),
            ],
            buyerTips: [
                LioSourcingCopy(
                    en: "Confirm destination voltage (110V/220V), plug type & UL/CE/UKCA safety reports for corded items.",
                    zh: "插电小家电务必确认目标国电压（110V/220V）、插头制式及 UL/CE/UKCA 安全认证。",
                    fr: "Vérifiez la tension (110V/220V), la prise et les certificats UL/CE/UKCA.",
                    ja: "家電類は仕向地の電圧・プラグ形状とUL/CE/UKCA認証を必ず確認してください。",
                    ru: "Уточняйте напряжение (110V/220V), тип вилки и сертификаты UL/CE/UKCA.",
                    es: "Confirma voltaje (110V/220V), enchufe y certificados UL/CE/UKCA.",
                    ko: "전기 제품은 국가별 전압(110V/220V)·플러그·UL/CE/UKCA 인증을 확인하세요.",
                    de: "Prüfe Zielspannung (110V/220V), Steckertyp und UL-/CE-/UKCA-Zertifikate."
                ),
            ]
        ),
        LioSourcingMarket(
            id: "yw.futian-d3",
            hub: .yiwu,
            nameZH: "义乌国际商贸城三区",
            addressZH: "义乌市稠州北路（国际商贸城三区）",
            name: LioSourcingCopy(
                en: "Yiwu Trade City — District 3",
                zh: "义乌国际商贸城三区",
                fr: "Yiwu Trade City — Zone 3",
                ja: "義烏国際商貿城 3区",
                ru: "Рынок Иу — Секция 3",
                es: "Yiwu Trade City — Distrito 3",
                ko: "이우 국제상무성 3구",
                de: "Yiwu Trade City — Bezirk 3"
            ),
            metro: LioSourcingCopy(
                en: "Skybridge from District 2",
                zh: "二区连廊步行可达",
                fr: "Passerelle depuis la Zone 2",
                ja: "2区から連絡通路で徒歩",
                ru: "Переход от Секции 2",
                es: "Pasarela desde el Distrito 2",
                ko: "2구 연결 통로 도보 이동",
                de: "Brücke von Bezirk 2"
            ),
            hours: LioSourcingCopy(
                en: "09:00–17:00",
                zh: "09:00–17:00",
                fr: "09h00–17h00",
                ja: "09:00〜17:00",
                ru: "09:00–17:00",
                es: "09:00–17:00",
                ko: "09:00–17:00",
                de: "09:00–17:00 Uhr"
            ),
            floors: [
                LioSourcingFloor(
                    id: "yw.d3.f1-4",
                    floorCode: "F1–F4",
                    focus: LioSourcingCopy(
                        en: "Stationery, sports gear, beauty tools/packaging & garment trims",
                        zh: "文具办公、户外运动、美妆包材工具与服装拉链辅料",
                        fr: "Papeterie, sport, packaging beauté et mercerie",
                        ja: "文具・スポーツ用品・美容容器ツール・服飾資材",
                        ru: "Канцтовары, спорт, бьюти-упаковка и фурнитура",
                        es: "Papelería, deporte, envases de belleza y fornituras",
                        ko: "문구·스포츠 용품·뷰티 용기/도구 및 의류 부자재",
                        de: "Schreibwaren, Sport, Kosmetikverpackung & Kurzwaren"
                    )
                ),
            ],
            buyerTips: [
                LioSourcingCopy(
                    en: "Empty cosmetic packaging & brushes clear customs faster than filled liquid formulas.",
                    zh: "空瓶包材与化妆刷工具清关更便捷；含内容物彩妆护肤须核对目的地 FDA / CPNP 要求。",
                    fr: "Les flacons vides et pinceaux passent plus vite en douane que les cosmétiques remplis.",
                    ja: "空容器やブラシは通関がスムーズです。中身入り化粧品はFDA/CPNP規制を確認してください。",
                    ru: "Пустая тара и кисти проходят таможню проще, чем наполненная косметика.",
                    es: "Los envases vacíos y brochas pasan aduana más rápido que cosméticos con fórmula.",
                    ko: "공병 용기와 브러시는 완제품 화장품보다 통관이 훨씬 빠릅니다.",
                    de: "Leere Kosmetikverpackungen und Pinsel sind im Zoll deutlich unkomplizierter als befüllte Produkte."
                ),
            ]
        ),
        LioSourcingMarket(
            id: "yw.futian-d4",
            hub: .yiwu,
            nameZH: "义乌国际商贸城四区",
            addressZH: "义乌市诚信大道与银海路交汇处（国际商贸城四区）",
            name: LioSourcingCopy(
                en: "Yiwu Trade City — District 4",
                zh: "义乌国际商贸城四区",
                fr: "Yiwu Trade City — Zone 4",
                ja: "義烏国際商貿城 4区",
                ru: "Рынок Иу — Секция 4",
                es: "Yiwu Trade City — Distrito 4",
                ko: "이우 국제상무성 4구",
                de: "Yiwu Trade City — Bezirk 4"
            ),
            metro: LioSourcingCopy(
                en: "Skybridge from District 3 or internal market shuttle",
                zh: "三区连廊步行或区际接驳车",
                fr: "Passerelle Zone 3 ou navette interne",
                ja: "3区連絡通路または場内シャトル",
                ru: "Переход от Секции 3 или шаттл",
                es: "Pasarela D3 o lanzadera interna",
                ko: "3구 연결 통로 또는 단지 셔틀",
                de: "Brücke von Bezirk 3 oder Markt-Shuttle"
            ),
            hours: LioSourcingCopy(
                en: "09:00–17:00",
                zh: "09:00–17:00",
                fr: "09h00–17h00",
                ja: "09:00〜17:00",
                ru: "09:00–17:00",
                es: "09:00–17:00",
                ko: "09:00–17:00",
                de: "09:00–17:00 Uhr"
            ),
            floors: [
                LioSourcingFloor(
                    id: "yw.d4.f1-4",
                    floorCode: "F1–F4",
                    focus: LioSourcingCopy(
                        en: "Socks, daily necessities, home organizers, scarves, hats & knitwear",
                        zh: "袜业、日用百货收纳、鞋帽围巾与针织家居服",
                        fr: "Chaussettes, rangement maison, bonnets, écharpes et maille",
                        ja: "靴下・日用収納・帽子・スカーフ・ニット",
                        ru: "Носки, органайзеры для дома, шапки, шарфы и трикотаж",
                        es: "Calcetines, organización del hogar, gorros, bufandas y punto",
                        ko: "양말·생활 수납용품·모자·스카프·니트웨어",
                        de: "Socken, Haushalts-Organizer, Mützen, Schals & Strickwaren"
                    )
                ),
            ],
            buyerTips: [
                LioSourcingCopy(
                    en: "Many booths accept 1–2 carton minimums—ideal for multi-SKU LCL consolidation.",
                    zh: "日用收纳与袜业常支持 1–2 箱起拼，适合多 SKU 拼柜发货。",
                    fr: "Beaucoup de stands acceptent 1 à 2 cartons, idéal pour le groupage LCL multi-SKU.",
                    ja: "1〜2カートンから注文できる店舗が多く、多SKU混載（LCL）に向いています。",
                    ru: "Многие павильоны отгружают от 1–2 коробок — удобно для сборного LCL-груза.",
                    es: "Muchos puestos aceptan 1–2 cajas, ideal para consolidación LCL multi-SKU.",
                    ko: "1–2박스 소량 주문이 가능한 부스가 많아 다품종 LCL 혼적에 적합합니다.",
                    de: "Viele Stände liefern ab 1–2 Kartons – ideal für Multi-SKU-LCL-Sammelgut."
                ),
            ]
        ),
        LioSourcingMarket(
            id: "yw.futian-d5",
            hub: .yiwu,
            nameZH: "义乌国际商贸城五区",
            addressZH: "义乌市诚信大道与银海路东侧（国际商贸城五区）",
            name: LioSourcingCopy(
                en: "Yiwu Trade City — District 5",
                zh: "义乌国际商贸城五区",
                fr: "Yiwu Trade City — Zone 5",
                ja: "義烏国際商貿城 5区",
                ru: "Рынок Иу — Секция 5",
                es: "Yiwu Trade City — Distrito 5",
                ko: "이우 국제상무성 5구",
                de: "Yiwu Trade City — Bezirk 5"
            ),
            metro: LioSourcingCopy(
                en: "Skybridge east from District 4",
                zh: "四区东侧连廊步行可达",
                fr: "Passerelle à l'est de la Zone 4",
                ja: "4区東側の連絡通路から徒歩",
                ru: "Переход на восток от Секции 4",
                es: "Pasarela al este del Distrito 4",
                ko: "4구 동쪽 연결 통로 도보 이동",
                de: "Brücke östlich von Bezirk 4"
            ),
            hours: LioSourcingCopy(
                en: "09:00–17:00",
                zh: "09:00–17:00",
                fr: "09h00–17h00",
                ja: "09:00〜17:00",
                ru: "09:00–17:00",
                es: "09:00–17:00",
                ko: "09:00–17:00",
                de: "09:00–17:00 Uhr"
            ),
            floors: [
                LioSourcingFloor(
                    id: "yw.d5.f1-4",
                    floorCode: "F1–F4",
                    focus: LioSourcingCopy(
                        en: "Imported pavilion, bedding/home textiles, auto & pet supplies",
                        zh: "进口馆、床品家纺、汽车用品、宠物用品与酒店布草",
                        fr: "Pavillon import, linge de maison, accessoires auto et animaux",
                        ja: "輸入館・寝具ホームテキスタイル・車用品・ペット用品",
                        ru: "Павильон импорта, домашний текстиль, авто и зоотовары",
                        es: "Pabellón importación, textil hogar, auto y mascotas",
                        ko: "수입관·침구 홈텍스타일·자동차·반려동물 용품",
                        de: "Importpavillon, Heimtextilien, Auto- & Haustierbedarf"
                    )
                ),
            ],
            buyerTips: [
                LioSourcingCopy(
                    en: "Ask about vacuum-compressed packing for pet beds and textiles to cut freight volume.",
                    zh: "宠物窝垫与家纺可询问真空压缩包装方案，能大幅节省头程体积重。",
                    fr: "Demandez un emballage sous vide pour les textiles et accessoires animaux.",
                    ja: "ペット用品や寝具は真空圧縮梱包に対応しているか確認すると運賃を節約できます。",
                    ru: "Спросите про вакуумную упаковку для текстиля и лежанок — это снизит объёмный вес.",
                    es: "Pregunta por envasado al vacío para textiles y camas de mascotas para bajar flete.",
                    ko: "반려동물 용품과 침구류는 진공 압축 포장 가능 여부를 물어보면 운임을 크게 줄일 수 있습니다.",
                    de: "Frage nach Vakuumverpackung für Heimtextilien und Tierbetten, um Frachtvolumen zu sparen."
                ),
            ]
        ),
        LioSourcingMarket(
            id: "yw.futian-d6-digital",
            hub: .yiwu,
            nameZH: "义乌国际商贸城六区 · 全球数贸中心",
            addressZH: "义乌市国际商贸城五区东侧 · 全球数贸中心（六区）",
            name: LioSourcingCopy(
                en: "Yiwu District 6 — Global Digital Trade Center",
                zh: "义乌六区 · 全球数贸中心",
                fr: "Yiwu Zone 6 — Global Digital Trade Center",
                ja: "義烏6区・グローバルデジタル貿易センター",
                ru: "Иу Секция 6 — Центр глобальной цифровой торговли",
                es: "Yiwu Distrito 6 — Centro Global de Comercio Digital",
                ko: "이우 6구 · 글로벌 디지털 무역센터",
                de: "Yiwu Bezirk 6 — Global Digital Trade Center"
            ),
            metro: LioSourcingCopy(
                en: "International Trade City Station / shuttle east of District 5",
                zh: "国际商贸城站 / 五区东侧连廊与接驳专线",
                fr: "Station International Trade City / navette à l'est de Zone 5",
                ja: "国際商貿城駅 / 5区東側連絡シャトル",
                ru: "Станция International Trade City / шаттл от Секции 5",
                es: "Estación International Trade City / lanzadera desde D5",
                ko: "국제상무성역 / 5구 동쪽 셔틀 연결",
                de: "Station International Trade City / Shuttle östlich Bezirk 5"
            ),
            hours: LioSourcingCopy(
                en: "09:00–17:30",
                zh: "09:00–17:30",
                fr: "09h00–17h30",
                ja: "09:00〜17:30",
                ru: "09:00–17:30",
                es: "09:00–17:30",
                ko: "09:00–17:30",
                de: "09:00–17:30 Uhr"
            ),
            floors: [
                LioSourcingFloor(
                    id: "yw.d6.dtc",
                    floorLabel: LioSourcingCopy(
                        en: "DTC & Designer",
                        zh: "设计 & DTC",
                        fr: "DTC & Design",
                        ja: "DTC・デザイン",
                        ru: "DTC и дизайн",
                        es: "DTC y diseño",
                        ko: "DTC·디자인",
                        de: "DTC & Design"
                    ),
                    focus: LioSourcingCopy(
                        en: "Original-IP collectibles, desk lifestyle goods & DTC brand showrooms",
                        zh: "自主 IP 潮玩盲盒、设计感桌面好物与跨境 DTC 选品展厅",
                        fr: "Figurines IP originales, lifestyle bureau et showrooms DTC",
                        ja: "独自IPトイ・デスク雑貨・越境DTCショールーム",
                        ru: "Авторские коллекционные игрушки, лайфстайл и DTC-шоурумы",
                        es: "Coleccionables con IP propia, diseño y showrooms DTC",
                        ko: "자체 IP 아트토이·라이프스타일 및 크로스보더 DTC 쇼룸",
                        de: "Eigene-IP-Sammlerartikel, Lifestyle & DTC-Markenshowrooms"
                    )
                ),
                LioSourcingFloor(
                    id: "yw.d6.smart",
                    floorLabel: LioSourcingCopy(
                        en: "Smart & Digital",
                        zh: "智能 & 数贸",
                        fr: "Smart & Digital",
                        ja: "スマート・デジタル",
                        ru: "Умные и цифровые",
                        es: "Smart y digital",
                        ko: "스마트·디지털",
                        de: "Smart & Digital"
                    ),
                    focus: LioSourcingCopy(
                        en: "Smart hardware, AI gadgets & cross-border digital trade desks",
                        zh: "消费级智能硬件、AI 小工具与数字化跨境贸易对接区",
                        fr: "Objets connectés, gadgets IA et comptoirs commerce digital",
                        ja: "スマートハードウェア・AIガジェット・デジタル貿易窓口",
                        ru: "Умные гаджеты, ИИ-устройства и цифровой экспорт",
                        es: "Hardware inteligente, gadgets IA y comercio digital",
                        ko: "스마트 하드웨어·AI 가젯 및 디지털 무역 상담 존",
                        de: "Smart Hardware, KI-Gadgets & digitale Handelsdesks"
                    )
                ),
            ],
            buyerTips: [
                LioSourcingCopy(
                    en: "Booths here support low-MOQ DTC labeling; always confirm full IP copyright ownership on collectibles.",
                    zh: "六区展厅普遍熟悉小单快返与英文贴标；选购潮玩文创须确认供应商持有完整自主版权。",
                    fr: "Les stands gèrent bien les faibles MOQ DTC ; vérifiez toujours la propriété complète des droits IP.",
                    ja: "少量DTCラベル対応に強いブースが多数。トイ類は必ず完全な著作権保有を確認しましょう。",
                    ru: "Здесь удобно делать небольшие DTC-заказы; для игрушек проверяйте полные права на IP.",
                    es: "Apoyan MOQ bajos para DTC; confirma siempre la titularidad completa de derechos de IP.",
                    ko: "소량 DTC 라벨링 대응이 뛰어나며, 아트토이류는 반드시 정식 저작권 보유 여부를 확인하세요.",
                    de: "Stände unterstützen niedrige DTC-MOQs; bestätige bei Sammlerartikeln immer vollständige IP-Rechte."
                ),
            ]
        ),
    ]
}
