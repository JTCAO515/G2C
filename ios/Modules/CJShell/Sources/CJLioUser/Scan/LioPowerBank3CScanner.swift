import Foundation

/// High-risk confiscation reasons under CAAC domestic flight 3C power bank enforcement (effective 2025-06-28).
public enum LioPowerBank3CRiskReason: String, Equatable, Hashable, Sendable {
    case missing3CMark = "missing_3c_mark"
    case fadedOrIllegibleLabel = "faded_or_illegible_label"
    case exceeds160WhLimit = "exceeds_160wh_limit"
    case recalledBatch = "recalled_batch"
}

/// Deterministic CAAC domestic flight 3C power bank inspection verdict.
public enum LioPowerBank3CVerdict: Equatable, Hashable, Sendable {
    case pass
    case airlineApprovalRequired
    case highRiskConfiscation(LioPowerBank3CRiskReason)
    case uncertain
}

/// Input to the CAAC 3C Power Bank Security Scanner (from Vision OCR lines and/or manual nameplate input).
public struct LioPowerBank3CInput: Equatable, Sendable {
    public var rawOCRLines: [String]
    public var manualCapacityWh: Double?
    public var manualCapacityMAh: Int?
    public var manualVoltageV: Double?
    public var manualHasClear3CMark: Bool?
    public var isFadedOrDamaged: Bool
    public var isRecalledModel: Bool

    public init(
        rawOCRLines: [String] = [],
        manualCapacityWh: Double? = nil,
        manualCapacityMAh: Int? = nil,
        manualVoltageV: Double? = nil,
        manualHasClear3CMark: Bool? = nil,
        isFadedOrDamaged: Bool = false,
        isRecalledModel: Bool = false
    ) {
        self.rawOCRLines = rawOCRLines
        self.manualCapacityWh = manualCapacityWh
        self.manualCapacityMAh = manualCapacityMAh
        self.manualVoltageV = manualVoltageV
        self.manualHasClear3CMark = manualHasClear3CMark
        self.isFadedOrDamaged = isFadedOrDamaged
        self.isRecalledModel = isRecalledModel
    }
}

/// Deterministic evaluation output for CAAC domestic flight 3C power bank screening.
public struct LioPowerBank3CEvaluation: Equatable, Sendable {
    public let verdict: LioPowerBank3CVerdict
    public let has3CMark: Bool
    public let detectedForeignMarks: [String]
    public let computedWh: Double?
    public let usedDefault37Voltage: Bool
    public let recommendsSFExpressShipping: Bool
    public let recommendsBuyCompliantInChina: Bool
    public let showsHSRAlternativeNote: Bool
}

/// Pure deterministic rule engine for CAAC domestic flight power bank compliance (effective 2025-06-28).
/// Never runs network requests, never collects PII, and always fails closed on missing/unclear labels.
public enum LioPowerBank3CEvaluator {
    public static let effectiveDateISO = "2025-06-28"
    public static let freeCarryOnMaxWh: Double = 100.0
    public static let airlineApprovalMaxWh: Double = 160.0
    public static let defaultCellVoltageV: Double = 3.7

    private static let cccRegex = try! NSRegularExpression(
        pattern: #"(?:(?<![A-Z0-9])(?:CCC|3C)(?![A-Z0-9])|中国强制性产品认证)"#,
        options: [.caseInsensitive]
    )
    /// Word-bounded multi-digit Wh matcher supporting thousand commas (`1,050Wh`, `1050Wh`, `99.9 Wh`, `37瓦时`).
    private static let whRegex = try! NSRegularExpression(
        pattern: #"(?<![0-9.,])([0-9]{1,6}(?:,[0-9]{3})*(?:\.[0-9]{1,2})?)\s*(?:WH|W·H|瓦时)"#,
        options: [.caseInsensitive]
    )
    /// Word-bounded mAh matcher supporting thousand commas (`50,500mAh`, `10000mAh`, `200000mAh`).
    private static let mahRegex = try! NSRegularExpression(
        pattern: #"(?<![0-9.,])([0-9]{1,7}(?:,[0-9]{3})*)\s*MAH"#,
        options: [.caseInsensitive]
    )
    /// Word-bounded voltage matcher supporting 2-digit voltages (`3.7V`, `3.85V`, `12V`, `14.8V`, `24V`).
    private static let voltageRegex = try! NSRegularExpression(
        pattern: #"(?<![0-9.,])([0-9]{1,2}(?:\.[0-9]{1,2})?)\s*V(?:DC|⎓)?(?![A-Z])"#,
        options: [.caseInsensitive]
    )
    private static let foreignMarkPatterns: [(name: String, regex: NSRegularExpression)] = {
        ["CE", "FCC", "UL", "PSE", "KC", "UKCA", "ROHS"].map { mark in
            (mark, try! NSRegularExpression(pattern: #"(?<![A-Z0-9])"# + mark + #"(?![A-Z0-9])"#, options: [.caseInsensitive]))
        }
    }()

    public static func evaluate(_ input: LioPowerBank3CInput) -> LioPowerBank3CEvaluation {
        let joined = input.rawOCRLines.joined(separator: " ")
        let range = NSRange(joined.startIndex..<joined.endIndex, in: joined)

        let ocrHas3C = !joined.isEmpty && cccRegex.firstMatch(in: joined, options: [], range: range) != nil
        let has3C = input.manualHasClear3CMark ?? ocrHas3C

        let foreignMarks: [String] = joined.isEmpty ? [] : foreignMarkPatterns.compactMap { entry in
            entry.regex.firstMatch(in: joined, options: [], range: range) != nil ? entry.name : nil
        }

        // Capacity Wh resolution: keep unrounded `rawWh` for strict safety threshold comparison
        // (so 100.004Wh / 160.004Wh never rounds down across safety limits), and round only for display.
        var rawWh: Double? = nil
        var usedDefaultVoltage = false

        if let manualWh = input.manualCapacityWh, manualWh.isFinite, manualWh > 0 {
            rawWh = manualWh
        } else if let ocrWh = extractMaxDouble(regex: whRegex, in: joined), ocrWh > 0 {
            rawWh = ocrWh
        } else {
            let mAh = input.manualCapacityMAh ?? extractMaxInt(regex: mahRegex, in: joined)
            if let mAh, mAh > 0 {
                let explicitV = input.manualVoltageV ?? extractBatteryVoltage(in: joined)
                let voltage: Double
                if let explicitV, explicitV.isFinite, explicitV >= 3.0, explicitV <= 48.0 {
                    voltage = explicitV
                } else {
                    voltage = defaultCellVoltageV
                    usedDefaultVoltage = true
                }
                rawWh = (Double(mAh) * voltage) / 1000.0
            }
        }
        let displayWh = rawWh.map { ($0 * 100.0).rounded() / 100.0 }

        // Deterministic priority order: recalled -> faded -> >160Wh -> missing 3C -> capacity bucket.
        if input.isRecalledModel {
            return makeResult(.highRiskConfiscation(.recalledBatch), has3C: has3C, foreignMarks: foreignMarks, rawWh: rawWh, displayWh: displayWh, usedDefaultV: usedDefaultVoltage)
        }
        if input.isFadedOrDamaged {
            return makeResult(.highRiskConfiscation(.fadedOrIllegibleLabel), has3C: has3C, foreignMarks: foreignMarks, rawWh: rawWh, displayWh: displayWh, usedDefaultV: usedDefaultVoltage)
        }
        if let wh = rawWh, wh > airlineApprovalMaxWh {
            return makeResult(.highRiskConfiscation(.exceeds160WhLimit), has3C: has3C, foreignMarks: foreignMarks, rawWh: rawWh, displayWh: displayWh, usedDefaultV: usedDefaultVoltage)
        }
        if !has3C {
            if input.manualHasClear3CMark == false || !foreignMarks.isEmpty || rawWh != nil {
                return makeResult(.highRiskConfiscation(.missing3CMark), has3C: false, foreignMarks: foreignMarks, rawWh: rawWh, displayWh: displayWh, usedDefaultV: usedDefaultVoltage)
            }
            return makeResult(.uncertain, has3C: false, foreignMarks: foreignMarks, rawWh: nil, displayWh: nil, usedDefaultV: usedDefaultVoltage)
        }
        guard let wh = rawWh else {
            return makeResult(.uncertain, has3C: true, foreignMarks: foreignMarks, rawWh: nil, displayWh: nil, usedDefaultV: usedDefaultVoltage)
        }
        if wh <= freeCarryOnMaxWh {
            return makeResult(.pass, has3C: true, foreignMarks: foreignMarks, rawWh: rawWh, displayWh: displayWh, usedDefaultV: usedDefaultVoltage)
        }
        return makeResult(.airlineApprovalRequired, has3C: true, foreignMarks: foreignMarks, rawWh: rawWh, displayWh: displayWh, usedDefaultV: usedDefaultVoltage)
    }

    /// Compliant Chinese store ShowCard for buying a 3C-certified power bank in China.
    static func buyCompliantPowerBankShowCard(language: LioLanguage) -> LioShowCardContent {
        let gloss = LioShowCardI18n.text(
            language,
            en: "Hello, I need a power bank with a clear China 3C (CCC) certification mark and ≤ 100Wh capacity for Chinese domestic flights.",
            zh: "您好，我需要买一个带清晰 3C（CCC）认证标志、额定能量 100Wh 以内的充电宝，要坐中国国内航班用。",
            fr: "Bonjour, j'ai besoin d'une batterie externe avec un logo 3C (CCC) lisible et ≤ 100 Wh pour un vol intérieur en Chine.",
            ja: "すみません、中国国内線に持ち込める鮮明な3C（CCC）マーク付き・100Wh以下のモバイルバッテリーをください。",
            ru: "Здравствуйте, мне нужен пауэрбанк с чёткой маркировкой 3C (CCC) и ёмкостью до 100 Вт·ч для внутреннего рейса по Китаю.",
            es: "Hola, necesito una batería externa con marca 3C (CCC) legible y capacidad ≤ 100 Wh para vuelos nacionales en China.",
            ko: "안녕하세요, 중국 국내선 기내 반입용으로 선명한 3C(CCC) 마크가 있고 100Wh 이하인 보조배터리를 사고 싶습니다.",
            de: "Hallo, ich brauche eine Powerbank mit deutlich lesbarem China-3C-(CCC)-Zeichen und ≤ 100 Wh für chinesische Inlandsflüge."
        )
        return LioShowCardContent(
            leadZH: "您好，我想买充电宝：",
            mainZH: "请给我一个带清晰 3C（CCC）认证标志、额定能量不超过 100Wh 的充电宝。",
            detailsZH: [
                "我要乘坐中国国内航班随身携带，包装和机身上都需要有清晰的 CCC 标志。",
                "常用参考：10,000mAh（约 37Wh）或 20,000mAh（约 74Wh）。",
            ],
            english: ["I need a power bank with a clear China 3C (CCC) mark and ≤ 100Wh for a Chinese domestic flight."],
            noteZH: "安检提示：充电宝严禁托运，须随身携带。",
            noteEN: "Security note: Never place power banks in checked luggage; carry-on only.",
            presentation: .general,
            gloss: [gloss],
            glossLanguage: language,
            noteLocalized: LioPowerBank3CCopy.carryOnOnlyNote(language)
        )
    }

    private static func makeResult(
        _ verdict: LioPowerBank3CVerdict,
        has3C: Bool,
        foreignMarks: [String],
        rawWh: Double?,
        displayWh: Double?,
        usedDefaultV: Bool
    ) -> LioPowerBank3CEvaluation {
        let isHighRisk: Bool
        if case .highRiskConfiscation = verdict { isHighRisk = true } else { isHighRisk = false }
        // HSR alternative note ONLY applies when the sole aviation block is missing 3C and capacity is known <= 100Wh
        // (never for faded/illegible labels, recalled batches, unknown capacity, or >100Wh packs).
        let eligibleForHSRNote: Bool
        if case .highRiskConfiscation(.missing3CMark) = verdict, let rawWh, rawWh <= freeCarryOnMaxWh {
            eligibleForHSRNote = true
        } else {
            eligibleForHSRNote = false
        }
        return LioPowerBank3CEvaluation(
            verdict: verdict,
            has3CMark: has3C,
            detectedForeignMarks: foreignMarks,
            computedWh: displayWh,
            usedDefault37Voltage: usedDefaultV,
            recommendsSFExpressShipping: isHighRisk,
            recommendsBuyCompliantInChina: isHighRisk,
            showsHSRAlternativeNote: eligibleForHSRNote
        )
    }

    private static func extractMaxDouble(regex: NSRegularExpression, in text: String) -> Double? {
        let range = NSRange(text.startIndex..<text.endIndex, in: text)
        let values = regex.matches(in: text, options: [], range: range).compactMap { match -> Double? in
            guard let r = Range(match.range(at: 1), in: text) else { return nil }
            let cleaned = String(text[r]).replacingOccurrences(of: ",", with: "")
            guard let parsed = Double(cleaned), parsed.isFinite, parsed > 0 else { return nil }
            return parsed
        }
        return values.max()
    }

    private static func extractMaxInt(regex: NSRegularExpression, in text: String) -> Int? {
        let range = NSRange(text.startIndex..<text.endIndex, in: text)
        let values = regex.matches(in: text, options: [], range: range).compactMap { match -> Int? in
            guard let r = Range(match.range(at: 1), in: text) else { return nil }
            let cleaned = String(text[r]).replacingOccurrences(of: ",", with: "")
            guard let parsed = Int(cleaned), parsed > 0 else { return nil }
            return parsed
        }
        return values.max()
    }

    private static func extractBatteryVoltage(in text: String) -> Double? {
        let range = NSRange(text.startIndex..<text.endIndex, in: text)
        let values = voltageRegex.matches(in: text, options: [], range: range).compactMap { match -> Double? in
            guard let r = Range(match.range(at: 1), in: text) else { return nil }
            guard let parsed = Double(text[r]), parsed.isFinite else { return nil }
            return parsed
        }
        // Prefer nominal lithium cell voltage (3.5V–4.0V) when explicitly printed alongside USB output ports;
        // otherwise select the highest valid battery voltage (e.g. 12V / 14.8V / 24V) so high-voltage packs never under-report Wh.
        if let nominal = values.first(where: { $0 >= 3.5 && $0 <= 4.0 }) {
            return nominal
        }
        return values.filter { $0 >= 3.0 && $0 <= 48.0 }.max()
    }
}

/// Complete 8-language copy for the CAAC 3C Power Bank Security Scanner.
enum LioPowerBank3CCopy {
    static func title(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "3C Power Bank Flight Check",
            zh: "3C 充电宝安检秒扫仪",
            fr: "Contrôle batterie externe 3C",
            ja: "中国国内線 3C モバイルバッテリー判定",
            ru: "Проверка пауэрбанка 3C (авиа)",
            es: "Escáner 3C de batería externa",
            ko: "중국 국내선 3C 보조배터리 검사기",
            de: "3C-Powerbank-Flugcheck"
        )
    }

    static func subtitle(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "CAAC rule (since 2025-06-28): Chinese domestic flights require a clear China 3C (CCC) mark & ≤ 100Wh.",
            zh: "中国民航局规定（2025-06-28 起）：乘坐中国国内航班须有清晰 3C（CCC）标志且额定能量 ≤ 100Wh。",
            fr: "Règle CAAC (depuis le 28/06/2025) : vols intérieurs en Chine = logo 3C (CCC) lisible et ≤ 100 Wh.",
            ja: "中国民用航空局規則（2025-06-28施行）：国内線は鮮明な3C（CCC）マークと100Wh以下が必須です。",
            ru: "Правило CAAC (с 28.06.2025): для внутренних рейсов по Китаю нужна чёткая метка 3C (CCC) и ≤ 100 Вт·ч.",
            es: "Norma CAAC (desde 28/06/2025): vuelos internos en China requieren marca 3C (CCC) legible y ≤ 100 Wh.",
            ko: "중국 민항국 규정(2025-06-28 시행): 중국 국내선은 선명한 3C(CCC) 마크와 100Wh 이하가 필수입니다.",
            de: "CAAC-Regel (seit 28.06.2025): Für chinesische Inlandsflüge sind ein klares China-3C-(CCC)-Zeichen und ≤ 100 Wh Pflicht."
        )
    }

    static func verdictHeadline(_ verdict: LioPowerBank3CVerdict, _ l: LioLanguage) -> String {
        switch verdict {
        case .pass:
            LioShowCardI18n.text(
                l,
                en: "LIKELY COMPLIANT · Carry-on only (3C mark + ≤ 100Wh)",
                zh: "符合国内航班基础标准 · 仅限随身携带（含 3C 标且 ≤ 100Wh）",
                fr: "CONFORME · Bagage cabine uniquement (logo 3C + ≤ 100 Wh)",
                ja: "基準適合の見込み · 機内持ち込みのみ（3Cマーク・100Wh以下）",
                ru: "СООТВЕТСТВУЕТ БАЗОВОЙ НОРМЕ · Только ручная кладь (3C и ≤ 100 Вт·ч)",
                es: "CUMPLE REQUISITO BASE · Solo equipaje de mano (3C y ≤ 100 Wh)",
                ko: "국내선 기준 충족 예상 · 기내 수하물 전용 (3C 마크 · 100Wh 이하)",
                de: "VORAUSSICHTLICH ZULÄSSIG · Nur Handgepäck (3C-Zeichen + ≤ 100 Wh)"
            )
        case .airlineApprovalRequired:
            LioShowCardI18n.text(
                l,
                en: "AIRLINE APPROVAL REQUIRED · 100–160Wh with 3C mark (max 2 units)",
                zh: "需航空公司提前批准 · 100–160Wh 含 3C 标（限带 2 块）",
                fr: "ACCORD COMPAGNIE REQUIS · 100–160 Wh avec logo 3C (2 max)",
                ja: "航空会社の事前承認が必要 · 100〜160Wh（3Cあり・最大2個）",
                ru: "НУЖНО СОГЛАСОВАНИЕ АВИАКОМПАНИИ · 100–160 Вт·ч с 3C (макс. 2)",
                es: "REQUIERE APROBACIÓN AEROLÍNEA · 100–160 Wh con 3C (máx. 2)",
                ko: "항공사 사전 승인 필요 · 100~160Wh 3C 인증 (최대 2개)",
                de: "GENEHMIGUNG DER AIRLINE ERFORDERLICH · 100–160 Wh mit 3C (max. 2 Stück)"
            )
        case .highRiskConfiscation(let reason):
            switch reason {
            case .missing3CMark:
                LioShowCardI18n.text(
                    l,
                    en: "HIGH RISK OF CONFISCATION · No China 3C (CCC) mark detected",
                    zh: "高风险禁带没收 · 未见清晰中国 3C（CCC）认证标志",
                    fr: "RISQUE ÉLEVÉ DE CONFISCATION · Aucun logo 3C (CCC) détecté",
                    ja: "没収の高リスク · 中国3C（CCC）マークが確認できません",
                    ru: "ВЫСОКИЙ РИСК ИЗЪЯТИЯ · Нет маркировки 3C (CCC)",
                    es: "ALTO RIESGO DE CONFISCACIÓN · Sin marca 3C (CCC) detectada",
                    ko: "압수 고위험 · 중국 3C(CCC) 인증 마크가 확인되지 않음",
                    de: "HOHES EINZIEHUNGSRISIKO · Kein China-3C-(CCC)-Zeichen erkannt"
                )
            case .fadedOrIllegibleLabel:
                LioShowCardI18n.text(
                    l,
                    en: "HIGH RISK OF CONFISCATION · Nameplate or 3C mark is faded/illegible",
                    zh: "高风险禁带没收 · 铭牌参数或 3C 标志磨损模糊不清",
                    fr: "RISQUE ÉLEVÉ · Étiquette ou logo 3C effacé/illisible",
                    ja: "没収の高リスク · 仕様表示または3Cマークが擦れて判読不可",
                    ru: "ВЫСОКИЙ РИСК · Маркировка или знак 3C стёрты и нечитаемы",
                    es: "ALTO RIESGO · Etiqueta o marca 3C borrosa o ilegible",
                    ko: "압수 고위험 · 용량 표기 또는 3C 마크가 흐릿해 판독 불가",
                    de: "HOHES EINZIEHUNGSRISIKO · Typenschild oder 3C-Zeichen verblasst/unlesbar"
                )
            case .exceeds160WhLimit:
                LioShowCardI18n.text(
                    l,
                    en: "PROHIBITED ON FLIGHTS · Exceeds 160Wh maximum limit",
                    zh: "禁止登机 · 额定能量超过 160Wh 上限",
                    fr: "INTERDIT EN VOL · Dépasse la limite maximale de 160 Wh",
                    ja: "機内持ち込み不可 · 上限160Whを超過しています",
                    ru: "ЗАПРЕЩЕНО К ПЕРЕВОЗКЕ · Превышен предел 160 Вт·ч",
                    es: "PROHIBIDO EN VUELOS · Supera el límite máximo de 160 Wh",
                    ko: "기내 반입 금지 · 최대 한도 160Wh 초과",
                    de: "IM FLUGZEUG VERBOTEN · Überschreitet das Maximum von 160 Wh"
                )
            case .recalledBatch:
                LioShowCardI18n.text(
                    l,
                    en: "PROHIBITED ON FLIGHTS · Recalled model/batch banned by CAAC",
                    zh: "禁止登机 · 属于召回批次充电宝",
                    fr: "INTERDIT EN VOL · Lot rappelé interdit par la CAAC",
                    ja: "機内持ち込み不可 · リコール対象ロットです",
                    ru: "ЗАПРЕЩЕНО К ПЕРЕВОЗКЕ · Отозванная партия",
                    es: "PROHIBIDO EN VUELOS · Modelo/lote retirado del mercado",
                    ko: "기내 반입 금지 · 리콜 대상 배터리 모델",
                    de: "IM FLUGZEUG VERBOTEN · Rückruf-Charge von der CAAC gesperrt"
                )
            }
        case .uncertain:
            LioShowCardI18n.text(
                l,
                en: "UNCERTAIN · Enter capacity (Wh / mAh) and verify the 3C logo on the casing",
                zh: "无法确认 · 请填写额定能量（Wh / mAh）并目视核对机身是否有清晰 3C 标",
                fr: "INCERTAIN · Saisissez la capacité (Wh / mAh) et vérifiez le logo 3C",
                ja: "判定保留 · 容量（Wh/mAh）を入力し本体の3C表示を確認してください",
                ru: "НЕ ОПРЕДЕЛЕНО · Укажите ёмкость (Вт·ч / мА·ч) и проверьте знак 3C",
                es: "INCIERTO · Introduce capacidad (Wh / mAh) y verifica el sello 3C",
                ko: "확인 필요 · 용량(Wh/mAh)을 입력하고 본체의 3C 로고를 직접 확인하세요",
                de: "UNKLAR · Kapazität (Wh / mAh) eingeben und das 3C-Zeichen am Gehäuse prüfen"
            )
        }
    }

    static func sfExpressGuidance(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Before security: check the airport SF Express (顺丰) counter to see if ground courier to your next Chinese hotel is permitted for your battery specs (subject to carrier lithium-battery rules), or buy a 3C-certified backup locally (~¥69–¥129).",
            zh: "过安检前止损建议：可先咨询机场顺丰柜台能否走陆运寄往下一站酒店（以承运商锂电池收寄规定为准），或在本地门店购买带 3C 标的备用充电宝（约 ¥69–¥129）。",
            fr: "Avant le contrôle : vérifiez au comptoir SF Express (顺丰) si l'envoi terrestre vers votre hôtel est autorisé, ou achetez une batterie certifiée 3C sur place (~69–129 ¥).",
            ja: "保安検査前の対策：空港の順豊（SF Express）カウンターで次のホテルへの陸送可否を確認するか、現地で3C認証品（約69〜129元）を購入できます。",
            ru: "До досмотра: уточните на стойке SF Express (顺丰) возможность наземной пересылки в отель (по правилам перевозки батарей) или купите сертифицированный 3C (~69–129 ¥).",
            es: "Antes del control: consulta en SF Express (顺丰) si permiten envío terrestre a tu hotel (según normas de litio), o compra una batería con sello 3C (~69–129 ¥).",
            ko: "보안검색 전 대안: 공항 순펑(SF Express) 카운터에서 다음 호텔 육상 배송 가능 여부를 확인하거나 현지에서 3C 인증 제품(약 ¥69~129)을 구매하세요.",
            de: "Vor der Sicherheitskontrolle: Frag am SF-Express-(顺丰)-Schalter am Flughafen nach Landversand an dein nächstes Hotel in China (abhängig von den Lithium-Akku-Regeln) oder kaufe vor Ort eine 3C-zertifizierte Powerbank (~69–129 ¥)."
        )
    }

    static func hsrAlternativeNote(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Taking High-Speed Rail instead? China Railway currently permits ≤ 100Wh power banks without the CAAC domestic-flight 3C requirement (always verify local station notices).",
            zh: "改乘高铁提示：目前中国铁路对 ≤ 100Wh 的充电宝暂未要求民航 3C 标，但仍须标识清晰且不超过容量上限（以车站公告为准）。",
            fr: "En train à grande vitesse ? Les chemins de fer chinois acceptent les batteries ≤ 100 Wh sans exigence 3C aérienne (vérifiez l'affichage en gare).",
            ja: "高速鉄道を利用する場合：中国鉄道では100Wh以下であれば航空3C義務は通常対象外です（駅の最新案内をご確認ください）。",
            ru: "Поедете на скоростном поезде? На ж/д Китая допускаются батареи ≤ 100 Вт·ч без авиационного требования 3C (проверьте правила станции).",
            es: "¿Viajas en tren de alta velocidad? El ferrocarril chino permite baterías ≤ 100 Wh sin el requisito aéreo 3C (verifica avisos en estación).",
            ko: "고속열차(HSR) 이용 시: 중국 철도는 100Wh 이하 보조배터리에 항공 3C 의무를 적용하지 않습니다(역 안내 확인 필수).",
            de: "Lieber mit dem Hochgeschwindigkeitszug? China Railway erlaubt derzeit Powerbanks bis ≤ 100 Wh ohne die CAAC-Inlandsflug-3C-Pflicht (beachte stets die Aushänge am Bahnhof)."
        )
    }

    static func carryOnOnlyNote(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Final approval always rests with airport security & your airline. Carry-on only — never pack power banks in checked luggage.",
            zh: "最终放行以机场安检与航空公司现场判定为准。充电宝严禁托运，必须随身携带。",
            fr: "La décision finale revient toujours au contrôle de sécurité et à la compagnie. Cabine uniquement, jamais en soute.",
            ja: "最終判断は空港保安検査および航空会社によります。預け入れ厳禁・機内持ち込みのみです。",
            ru: "Окончательное решение принимает досмотр аэропорта и авиакомпания. Только ручная кладь, сдавать в багаж запрещено.",
            es: "La decisión final corresponde a la seguridad del aeropuerto y la aerolínea. Solo equipaje de mano, nunca facturado.",
            ko: "최종 반입 여부는 공항 보안검색대와 항공사 판단이 우선합니다. 위탁 수하물 금지, 반드시 기내 휴대하세요.",
            de: "Die endgültige Entscheidung liegt immer bei der Flughafensicherheit und deiner Airline. Nur im Handgepäck – Powerbanks gehören niemals ins Aufgabegepäck."
        )
    }

    static func foreignOnlyWarning(_ marks: [String], _ l: LioLanguage) -> String {
        let joined = marks.joined(separator: " / ")
        return switch l {
        case .english: "Foreign mark(s) found (\(joined)), but CE / FCC / UL / PSE do NOT replace China's 3C (CCC) mark on domestic flights."
        case .chinese: "识别到境外认证（\(joined)），但 CE / FCC / UL / PSE 等不能替代中国国内航班要求的 3C（CCC）标志。"
        case .french: "Marques étrangères (\(joined)) détectées, mais CE / FCC / UL / PSE ne remplacent pas le logo 3C (CCC) en Chine."
        case .japanese: "海外認証（\(joined)）を検出しましたが、CE・FCC・UL・PSEは中国国内線の3C（CCC）の代替にはなりません。"
        case .russian: "Найдены зарубежные знаки (\(joined)), но CE / FCC / UL / PSE не заменяют 3C (CCC) на внутренних рейсах."
        case .spanish: "Se detectaron marcas extranjeras (\(joined)), pero CE / FCC / UL / PSE no sustituyen al sello 3C (CCC) en vuelos internos."
        case .korean: "해외 인증(\(joined))이 확인되었으나 CE·FCC·UL·PSE는 중국 국내선 3C(CCC) 마크를 대체할 수 없습니다."
        case .german: "Ausländische Kennzeichnung(en) gefunden (\(joined)), aber CE / FCC / UL / PSE ersetzen auf chinesischen Inlandsflügen NICHT das China-3C-(CCC)-Zeichen."
        }
    }

    static func showStoreCardCTA(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Show Chinese Card to Buy 3C Power Bank",
            zh: "出示「买合规 3C 充电宝」中文卡",
            fr: "Montrer la carte pour acheter une batterie 3C",
            ja: "3C充電池を買う中国語カードを表示",
            ru: "Показать карточку покупки 3C пауэрбанка",
            es: "Mostrar tarjeta para comprar batería 3C",
            ko: "3C 보조배터리 구매 중국어 카드 보기",
            de: "Chinesische Kaufkarte für 3C-Powerbank zeigen"
        )
    }

    static func shareExplainerCTA(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Share 3C Rule Warning Card",
            zh: "生成可分享 3C 避坑科普卡",
            fr: "Partager la carte d'alerte 3C",
            ja: "3Cルール注意カードをシェア",
            ru: "Поделиться памяткой о правиле 3C",
            es: "Compartir tarjeta de aviso 3C",
            ko: "3C 규정 안내 카드 공유하기",
            de: "3C-Regel-Hinweiskarte teilen"
        )
    }
}

#if os(iOS)
import SwiftUI

/// Shareable zero-PII viral explainer poster card with dynamic non-PII attribution QR.
struct LioPowerBank3CShareCard: View {
    let language: LioLanguage
    let evaluation: LioPowerBank3CEvaluation
    let qr: CGImage

    var body: some View {
        ZStack {
            LioTheme.paper
            VStack(alignment: .leading, spacing: LioTheme.Share.gap) {
                Text(verbatim: "CAAC 2025-06-28 · CHINA DOMESTIC FLIGHTS")
                    .font(LioTheme.Share.Role.caption.font)
                    .tracking(LioTheme.Share.labelTracking)
                    .foregroundStyle(LioTheme.vermilion)

                Text(LioPowerBank3CCopy.title(language))
                    .font(.system(size: 72, weight: .heavy))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)

                Text(LioPowerBank3CCopy.verdictHeadline(evaluation.verdict, language))
                    .font(LioTheme.Share.Role.stop.font)
                    .foregroundStyle(LioTheme.vermilion)
                    .fixedSize(horizontal: false, vertical: true)

                if let wh = evaluation.computedWh {
                    Text(String(format: "%.1f Wh · 3C (CCC): %@", wh, evaluation.has3CMark ? "YES" : "NO"))
                        .font(LioTheme.Share.Role.metadata.font)
                        .foregroundStyle(LioTheme.ink)
                }

                Text(LioPowerBank3CCopy.subtitle(language))
                    .font(LioTheme.Share.Role.metadata.font)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)

                Text(LioPowerBank3CCopy.carryOnOnlyNote(language))
                    .font(LioTheme.Share.Role.caption.font)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)

                Spacer(minLength: 0)

                HStack(alignment: .bottom) {
                    LioShareSignature(language: language)
                    Spacer()
                    Image(decorative: qr, scale: 1)
                        .interpolation(.none)
                        .resizable()
                        .padding(LioTheme.Share.qrQuietZone)
                        .frame(width: LioTheme.Share.qr, height: LioTheme.Share.qr)
                        .background(.white)
                }
            }
            .padding(LioTheme.Share.inset)
            .foregroundStyle(LioTheme.ink)
        }
        .frame(width: LioTheme.Share.card.width, height: LioTheme.Share.card.height)
        .clipped()
    }
}

/// Interactive CAAC Domestic Flight 3C Power Bank Security Scanner view.
struct LioPowerBank3CScannerView: View {
    let language: LioLanguage
    var initialOCRLines: [String] = []

    @Environment(\.colorScheme) private var colorScheme
    @State private var ocrText: String
    @State private var capacityWhText = ""
    @State private var capacityMAhText = ""
    /// Empty by default so OCR high-voltage battery labels (e.g. 12V/14.8V) are NEVER silently overridden by 3.7V.
    @State private var voltageText = ""
    @State private var markSelection: MarkSelection = .autoDetect
    @State private var isFaded = false
    @State private var isRecalled = false
    @State private var showsStoreCard = false
    @State private var sharedPoster: LioSharedImage?

    private enum MarkSelection: String, CaseIterable, Identifiable {
        case autoDetect, has3C, no3C
        var id: String { rawValue }
    }

    init(language: LioLanguage, initialOCRLines: [String] = []) {
        self.language = language
        self.initialOCRLines = initialOCRLines
        _ocrText = State(initialValue: initialOCRLines.joined(separator: "\n"))
    }

    private var evaluation: LioPowerBank3CEvaluation {
        let manual3C: Bool? = switch markSelection {
        case .autoDetect: nil
        case .has3C: true
        case .no3C: false
        }
        let lines = ocrText
            .split(whereSeparator: \.isNewline)
            .map { String($0).trimmingCharacters(in: .whitespacesAndNewlines) }
            .filter { !$0.isEmpty }
        let manualVoltage: Double? = {
            let trimmed = voltageText.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !trimmed.isEmpty else { return nil }
            return Double(trimmed.replacingOccurrences(of: ",", with: "."))
        }()
        return LioPowerBank3CEvaluator.evaluate(
            LioPowerBank3CInput(
                rawOCRLines: lines,
                manualCapacityWh: Double(capacityWhText.replacingOccurrences(of: ",", with: ".")),
                manualCapacityMAh: Int(capacityMAhText.replacingOccurrences(of: ",", with: "")),
                manualVoltageV: manualVoltage,
                manualHasClear3CMark: manual3C,
                isFadedOrDamaged: isFaded,
                isRecalledModel: isRecalled
            )
        )
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                verdictCard
                inputCard
                remediationCard
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .lioPageCanvas()
        .lioNavigationBarBackground()
        .navigationTitle(LioPowerBank3CCopy.title(language))
        .navigationBarTitleDisplayMode(.inline)
        .fullScreenCover(isPresented: $showsStoreCard) {
            LioShowCardSheet(
                language: language,
                content: LioPowerBank3CEvaluator.buyCompliantPowerBankShowCard(language: language),
                title: LioPowerBank3CCopy.showStoreCardCTA(language),
                identifierPrefix: "lio.3c.buy-card"
            )
        }
        .sheet(item: $sharedPoster) { LioShareSheet($0).ignoresSafeArea() }
    }

    private var verdictCard: some View {
        let eval = evaluation
        let tint: Color = switch eval.verdict {
        case .pass: LioTheme.jade
        case .airlineApprovalRequired: LioTheme.gold
        case .highRiskConfiscation: LioTheme.vermilion
        case .uncertain: LioTheme.inkSecondary
        }
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Label(LioPowerBank3CCopy.verdictHeadline(eval.verdict, language), systemImage: eval.verdict == .pass ? "checkmark.seal.fill" : "exclamationmark.triangle.fill")
                .font(.headline)
                .foregroundStyle(tint)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("lio.3c.verdict")

            if let wh = eval.computedWh {
                Text(String(format: "%.1f Wh%@", wh, eval.usedDefault37Voltage ? " (3.7V est.)" : ""))
                    .font(.subheadline.weight(.semibold).monospacedDigit())
                    .foregroundStyle(LioTheme.ink)
            }

            if !eval.detectedForeignMarks.isEmpty && !eval.has3CMark {
                Text(LioPowerBank3CCopy.foreignOnlyWarning(eval.detectedForeignMarks, language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.vermilion)
                    .fixedSize(horizontal: false, vertical: true)
            }

            Text(LioPowerBank3CCopy.subtitle(language))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)

            Text(LioPowerBank3CCopy.carryOnOnlyNote(language))
                .font(.caption2)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var inputCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Picker("3C", selection: $markSelection) {
                Text(LioShowCardI18n.text(language, en: "Auto", zh: "自动识别", fr: "Auto", ja: "自動", ru: "Авто", es: "Auto", ko: "자동", de: "Auto")).tag(MarkSelection.autoDetect)
                Text(LioShowCardI18n.text(language, en: "Has 3C (CCC)", zh: "有清晰 3C 标", fr: "Logo 3C", ja: "3Cあり", ru: "Есть 3C", es: "Tiene 3C", ko: "3C 있음", de: "Mit 3C (CCC)")).tag(MarkSelection.has3C)
                Text(LioShowCardI18n.text(language, en: "No 3C", zh: "无 3C 标", fr: "Sans 3C", ja: "3Cなし", ru: "Нет 3C", es: "Sin 3C", ko: "3C 없음", de: "Ohne 3C")).tag(MarkSelection.no3C)
            }
            .pickerStyle(.segmented)
            .accessibilityIdentifier("lio.3c.mark-picker")

            HStack(spacing: LioTheme.Spacing.sm) {
                TextField("Wh (e.g. 37)", text: $capacityWhText)
                    .keyboardType(.decimalPad)
                    .textFieldStyle(.roundedBorder)
                    .accessibilityIdentifier("lio.3c.wh")
                TextField("mAh (e.g. 10000)", text: $capacityMAhText)
                    .keyboardType(.numberPad)
                    .textFieldStyle(.roundedBorder)
                    .accessibilityIdentifier("lio.3c.mah")
                TextField("V (auto)", text: $voltageText)
                    .keyboardType(.decimalPad)
                    .textFieldStyle(.roundedBorder)
                    .frame(maxWidth: 78)
                    .accessibilityIdentifier("lio.3c.voltage")
            }

            TextField(
                LioShowCardI18n.text(
                    language,
                    en: "Paste or scan nameplate text (e.g. 10000mAh 3.7V 37Wh CE FCC)",
                    zh: "粘贴或导入铭牌文字（如 10000mAh 3.7V 37Wh CCC）",
                    fr: "Texte de l'étiquette (ex. 10000mAh 3.7V 37Wh CE)",
                    ja: "仕様表示テキスト（例：10000mAh 3.7V 37Wh CE）",
                    ru: "Текст с корпуса (напр. 10000mAh 3.7V 37Wh CE)",
                    es: "Texto de etiqueta (ej. 10000mAh 3.7V 37Wh CE)",
                    ko: "보조배터리 표기 텍스트 (예: 10000mAh 3.7V 37Wh CE)",
                    de: "Typenschild-Text einfügen/scannen (z. B. 10000mAh 3.7V 37Wh CE)"
                ),
                text: $ocrText,
                axis: .vertical
            )
            .lineLimit(2...4)
            .textFieldStyle(.roundedBorder)
            .accessibilityIdentifier("lio.3c.ocr-text")

            Toggle(
                LioShowCardI18n.text(
                    language,
                    en: "Label or 3C logo is faded / scratched off",
                    zh: "铭牌参数或 3C 标志模糊/磨损",
                    fr: "Étiquette ou logo 3C effacé / illisible",
                    ja: "仕様または3Cロゴが擦れて読めない",
                    ru: "Маркировка или знак 3C стёрты",
                    es: "Etiqueta o sello 3C borroso o dañado",
                    ko: "표기나 3C 마크가 지워져 판독 불가",
                    de: "Etikett oder 3C-Logo ist verblasst / zerkratzt"
                ),
                isOn: $isFaded
            )
            .accessibilityIdentifier("lio.3c.faded")

            Toggle(
                LioShowCardI18n.text(
                    language,
                    en: "Manufacturer recall batch",
                    zh: "属于品牌官方召回批次",
                    fr: "Lot rappelé par le fabricant",
                    ja: "メーカーのリコール対象ロット",
                    ru: "Отозванная партия производителя",
                    es: "Lote retirado por el fabricante",
                    ko: "제조사 리콜 대상 제품",
                    de: "Hersteller-Rückrufcharge"
                ),
                isOn: $isRecalled
            )
            .accessibilityIdentifier("lio.3c.recalled")
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var remediationCard: some View {
        let eval = evaluation
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            if eval.recommendsSFExpressShipping {
                Text(LioPowerBank3CCopy.sfExpressGuidance(language))
                    .font(.caption)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if eval.showsHSRAlternativeNote {
                Text(LioPowerBank3CCopy.hsrAlternativeNote(language))
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }

            Button {
                showsStoreCard = true
            } label: {
                Label(LioPowerBank3CCopy.showStoreCardCTA(language), systemImage: "text.viewfinder")
                    .frame(maxWidth: .infinity, minHeight: 44)
            }
            .buttonStyle(LioPrimaryButtonStyle())
            .accessibilityIdentifier("lio.3c.buy-show-card")

            Button {
                let attribution = LioShareAttribution(card: .powerBank3C, language: language)
                if let qr = LioShareRenderer.attributionQRCode(for: attribution),
                   let image = LioShareRenderer.render(
                       LioPowerBank3CShareCard(language: language, evaluation: eval, qr: qr),
                       pixels: LioTheme.Share.card,
                       colorScheme: colorScheme
                   ) {
                    sharedPoster = LioSharedImage(image)
                }
            } label: {
                Label(LioPowerBank3CCopy.shareExplainerCTA(language), systemImage: "square.and.arrow.up")
                    .frame(maxWidth: .infinity, minHeight: 44)
            }
            .buttonStyle(LioSecondaryButtonStyle())
            .accessibilityIdentifier("lio.3c.share")
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }
}
#endif
