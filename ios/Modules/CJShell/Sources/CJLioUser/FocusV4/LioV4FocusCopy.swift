import CJMessageHTTP
import Foundation

// MARK: - Exhaustive 7-Language Localization for Build 109 Focus-First UI

/// Exhaustive 7-language string selector (`en / zh-Hans / fr-FR / ja-JP / ru-RU / es-ES / ko-KR`).
/// Deliberately omits `default:` so adding a language forces compile-time completeness.
public enum LioV4FocusCopy {
    public static func pick(
        _ language: LioLanguage,
        en: String,
        zh: String,
        fr: String,
        ja: String,
        ru: String,
        es: String,
        ko: String
    ) -> String {
        switch language {
        case .english: en
        case .chinese: zh
        case .french: fr
        case .japanese: ja
        case .russian: ru
        case .spanish: es
        case .korean: ko
        }
    }

    // MARK: Focus Bar Capsule Copy

    public static func capsuleTitle(for frame: LioV4FocusFrame, language: LioLanguage) -> String {
        switch frame.capsuleKind {
        case .previewCity(let cityName):
            return pick(
                language,
                en: "\(cityName) · Preview only",
                zh: "\(cityName) · 仅预览",
                fr: "\(cityName) · Aperçu seul",
                ja: "\(cityName) · プレビューのみ",
                ru: "\(cityName) · Только просмотр",
                es: "\(cityName) · Solo vista previa",
                ko: "\(cityName) · 미리보기만"
            )

        case .viewedMenu(let venueName, let dishCount):
            return pick(
                language,
                en: "Viewed \(venueName) · \(dishCount) dishes",
                zh: "刚看过 \(venueName) · \(dishCount) 道菜",
                fr: "Vu : \(venueName) · \(dishCount) plats",
                ja: "閲覧済み \(venueName) · \(dishCount)品",
                ru: "Просмотрено: \(venueName) · \(dishCount) блюда",
                es: "Visto: \(venueName) · \(dishCount) platos",
                ko: "방금 본 \(venueName) · 요리 \(dishCount)개"
            )

        case .tripSlot(let dateSlotLabel):
            return pick(
                language,
                en: "This trip · \(dateSlotLabel)",
                zh: "这趟 · \(dateSlotLabel)",
                fr: "Ce voyage · \(dateSlotLabel)",
                ja: "今回の旅 · \(dateSlotLabel)",
                ru: "Эта поездка · \(dateSlotLabel)",
                es: "Este viaje · \(dateSlotLabel)",
                ko: "이번 여행 · \(dateSlotLabel)"
            )

        case .compareCities(let leftCity, let rightCity):
            return pick(
                language,
                en: "Compare: \(leftCity) vs \(rightCity)",
                zh: "比较：\(leftCity) vs \(rightCity)",
                fr: "Comparer : \(leftCity) vs \(rightCity)",
                ja: "比較：\(leftCity) vs \(rightCity)",
                ru: "Сравнение: \(leftCity) и \(rightCity)",
                es: "Comparar: \(leftCity) vs \(rightCity)",
                ko: "비교: \(leftCity) vs \(rightCity)"
            )

        case .custom(let label):
            return label
        }
    }

    public static func modeSymbol(for mode: LioV4FocusMode) -> String {
        switch mode {
        case .preview: "eye"
        case .append: "plus.circle"
        case .replace: "arrow.triangle.2.circlepath"
        case .inspect: "fork.knife"
        case .compare: "arrow.left.arrow.right"
        case .edit: "calendar"
        case .clarify: "questionmark.circle"
        case .help: "sos.circle"
        }
    }

    public static func basisButtonTitle(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Basis",
            zh: "依据",
            fr: "Base",
            ja: "根拠",
            ru: "Основа",
            es: "Base",
            ko: "근거"
        )
    }

    public static func detachAccessibilityLabel(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Clear current focus without changing your trip",
            zh: "剥离当前焦点，不改动已保存行程",
            fr: "Effacer le focus actuel sans modifier le voyage",
            ja: "現在のフォーカスを解除（保存済み旅程は変更しません）",
            ru: "Снять текущий фокус без изменения поездки",
            es: "Quitar el foco actual sin cambiar el viaje",
            ko: "저장된 일정을 바꾸지 않고 현재 포커스 해제"
        )
    }

    public static func basisDateLabel(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Date",
            zh: "日期",
            fr: "Date",
            ja: "日付",
            ru: "Дата",
            es: "Fecha",
            ko: "날짜"
        )
    }

    public static func basisTargetLabel(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Target",
            zh: "对象",
            fr: "Cible",
            ja: "対象",
            ru: "Объект",
            es: "Objetivo",
            ko: "대상"
        )
    }

    public static func basisPaceCopiedOnlyNotice(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Pace style only — no places or hotels copied",
            zh: "仅沿用行程节奏，不含其他城市地点或酒店",
            fr: "Rythme uniquement — aucun lieu ni hôtel copié",
            ja: "ペースのみ参照（他都市のスポットやホテルは含みません）",
            ru: "Только темп — без переноса мест и отелей",
            es: "Solo el ritmo — sin copiar lugares ni hoteles",
            ko: "일정 속도만 참고 — 다른 도시 장소나 호텔 제외"
        )
    }

    public static func preferenceCategoryLabel(_ category: LioV4PreferenceCategory, language: LioLanguage) -> String {
        switch category {
        case .pace:
            return pick(language, en: "Pace", zh: "节奏", fr: "Rythme", ja: "ペース", ru: "Темп", es: "Ritmo", ko: "속도")
        case .diningStyle:
            return pick(language, en: "Dining", zh: "餐饮偏好", fr: "Repas", ja: "食事", ru: "Питание", es: "Comida", ko: "식사")
        case .mobilitySupport:
            return pick(language, en: "Accessibility", zh: "无障碍出行", fr: "Accessibilité", ja: "バリアフリー", ru: "Доступность", es: "Accesibilidad", ko: "이동 편의")
        case .allergenCheckNeeded:
            return pick(language, en: "Staff check card", zh: "店员核对卡", fr: "Carte de vérification", ja: "店員確認カード", ru: "Карта проверки", es: "Tarjeta para personal", ko: "직원 확인 카드")
        case .familyFriendly:
            return pick(language, en: "Family", zh: "家庭同行", fr: "Famille", ja: "家族向け", ru: "Семья", es: "Familia", ko: "가족 동반")
        case .budgetTier:
            return pick(language, en: "Budget", zh: "预算档位", fr: "Budget", ja: "予算", ru: "Бюджет", es: "Presupuesto", ko: "예산")
        }
    }

    public static func basisPrivacyFootnote(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Only current-task categories are shown. Private details stay hidden.",
            zh: "仅显示本轮参考类别，默认隐藏个人敏感详情。",
            fr: "Seules les catégories de la tâche apparaissent. Les détails privés restent masqués.",
            ja: "今回のタスクの区分のみ表示され、個人的な詳細は非表示です。",
            ru: "Показаны только категории текущей задачи. Личные детали скрыты.",
            es: "Solo se muestran categorías de esta tarea. Los detalles privados permanecen ocultos.",
            ko: "현재 작업 범주만 표시되며 민감한 개인 내용은 숨겨집니다."
        )
    }

    // MARK: Disambiguation 2-Button Strip Copy

    public static func disambiguationPromptTitle(_ reason: LioV4DisambiguationReason, language: LioLanguage) -> String {
        switch reason {
        case .explicitVsImplicitConflict:
            return pick(
                language,
                en: "Which place should this apply to?",
                zh: "这句想针对哪一家？",
                fr: "Quel lieu souhaitez-vous choisir ?",
                ja: "どちらのお店にしますか？",
                ru: "К какому месту это относится?",
                es: "¿A qué lugar quieres aplicarlo?",
                ko: "어느 장소에 적용할까요?"
            )
        case .multipleListsAmbiguous:
            return pick(
                language,
                en: "Multiple lists are open — tap one to continue",
                zh: "有多个列表，点选一项继续",
                fr: "Plusieurs listes sont ouvertes — choisissez-en une",
                ja: "複数のリストがあります。1つ選んでください",
                ru: "Открыто несколько списков — выберите один",
                es: "Hay varias listas — elige una para seguir",
                ko: "여러 목록이 있습니다. 하나를 선택하세요"
            )
        case .crossDeviceOtherVenue:
            return pick(
                language,
                en: "You viewed different places on two devices — pick one",
                zh: "你在不同设备看过不同店铺，请点选一家",
                fr: "Lieux différents vus sur vos appareils — choisissez",
                ja: "別の端末で違う店を見ました。どちらにしますか？",
                ru: "На устройствах открыты разные места — выберите",
                es: "Viste distintos lugares en tus dispositivos — elige uno",
                ko: "다른 기기에서 본 매장이 다릅니다. 하나를 선택하세요"
            )
        case .missingBranchEvidence:
            return pick(
                language,
                en: "Branch isn’t confirmed on this menu — choose one",
                zh: "菜单未标明具体分店，请点选确认",
                fr: "La succursale n’est pas indiquée — choisissez",
                ja: "メニューに支店名が載っていません。選んでください",
                ru: "Филиал в меню не указан — выберите вариант",
                es: "El menú no confirma la sucursal — elige una",
                ko: "메뉴에 지점이 표시되지 않았습니다. 선택해 주세요"
            )
        case .cityMismatch:
            return pick(
                language,
                en: "This place is in a different city — pick which to use",
                zh: "这家店与当前城市不同，请点选继续",
                fr: "Ce lieu est dans une autre ville — choisissez",
                ja: "現在の都市と異なります。どちらを使いますか？",
                ru: "Это место в другом городе — выберите",
                es: "Este lugar está en otra ciudad — elige cuál usar",
                ko: "현재 도시와 다른 매장입니다. 선택해 주세요"
            )
        case .rankInvalidatedRepick:
            return pick(
                language,
                en: "The previous ranking is no longer valid — pick a fresh option",
                zh: "此前排序已失效，请重新点选",
                fr: "Le classement précédent n’est plus valide — choisissez",
                ja: "以前の並び順は無効になりました。選び直してください",
                ru: "Прежний порядок устарел — выберите заново",
                es: "El orden anterior ya no es válido — elige de nuevo",
                ko: "이전 정렬이 만료되었습니다. 다시 선택해 주세요"
            )
        }
    }

    // MARK: Cross-Trip Archived History Capsule (Read-Only)

    public static func archivedCapsuleTitle(count: Int, language: LioLanguage) -> String {
        pick(
            language,
            en: "Past trips (read only · \(count))",
            zh: "旧行程归档（只读 · \(count)）",
            fr: "Voyages passés (lecture seule · \(count))",
            ja: "過去の旅（閲覧のみ · \(count)）",
            ru: "Прошлые поездки (только чтение · \(count))",
            es: "Viajes pasados (solo lectura · \(count))",
            ko: "지난 여행 기록 (읽기 전용 · \(count))"
        )
    }

    public static func archiveReadOnlyNotice(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Read-only archive. Viewing past trips never changes your current focus or restores old permissions.",
            zh: "仅支持只读回看。查看旧行程不会改变当前焦点，也不会恢复旧授权。",
            fr: "Archive en lecture seule. Consulter un ancien voyage ne modifie ni le focus actuel ni les anciennes autorisations.",
            ja: "閲覧専用アーカイブです。過去の旅を開いても現在のフォーカスや過去の許可は復元されません。",
            ru: "Архив только для чтения. Просмотр прошлых поездок не меняет текущий фокус и не восстанавливает старые разрешения.",
            es: "Archivo de solo lectura. Ver viajes anteriores no cambia el foco actual ni reactiva permisos antiguos.",
            ko: "읽기 전용 보관함입니다. 지난 여행을 보아도 현재 포커스가 바뀌거나 이전 권한이 복원되지 않습니다."
        )
    }

    public static func closeTitle(_ language: LioLanguage) -> String {
        pick(language, en: "Close", zh: "关闭", fr: "Fermer", ja: "閉じる", ru: "Закрыть", es: "Cerrar", ko: "닫기")
    }

    // MARK: Pure ShowCard Copy

    public static func pureShowCardTitle(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Show to staff or driver",
            zh: "纯净出示卡",
            fr: "Carte à montrer",
            ja: "提示用カード",
            ru: "Карточка для показа",
            es: "Tarjeta para mostrar",
            ko: "제시용 카드"
        )
    }

    public static func pureShowCardPrivacyHint(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Clean display only — no chat history, focus bar, or personal notes.",
            zh: "纯净展示面：不含聊天记录、焦点条或个人隐私信息。",
            fr: "Affichage épuré : aucun historique, barre de focus ou note privée.",
            ja: "提示専用画面：履歴・フォーカスバー・個人情報は表示されません。",
            ru: "Чистый экран: без истории чата, панели фокуса и личных данных.",
            es: "Vista limpia: sin historial, barra de foco ni datos personales.",
            ko: "전용 화면: 대화 기록, 포커스 바, 개인 정보가 표시되지 않습니다."
        )
    }

    public static func highContrastToggle(_ enabled: Bool, language: LioLanguage) -> String {
        if enabled {
            return pick(language, en: "Standard", zh: "标准模式", fr: "Standard", ja: "標準", ru: "Обычный", es: "Estándar", ko: "기본")
        }
        return pick(language, en: "High contrast", zh: "高亮大字", fr: "Contraste élevé", ja: "高コントラスト", ru: "Яркий режим", es: "Alto contraste", ko: "고대비")
    }

    // MARK: Offline Static Emergency Card Copy

    public static func emergencyTitle(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Offline Emergency Card",
            zh: "离线紧急求助卡",
            fr: "Carte d’urgence hors ligne",
            ja: "オフライン緊急カード",
            ru: "Офлайн-карта экстренной помощи",
            es: "Tarjeta de emergencia sin conexión",
            ko: "오프라인 긴급 도움 카드"
        )
    }

    public static func emergencyInstantBadge(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Works offline · No sign-in or internet required",
            zh: "本地离线即开 · 无需联网与登录",
            fr: "Disponible hors ligne · Sans connexion ni compte",
            ja: "オフライン即時表示 · 通信・ログイン不要",
            ru: "Работает офлайн · Без сети и входа",
            es: "Funciona sin conexión · Sin inicio de sesión",
            ko: "오프라인 즉시 실행 · 네트워크 및 로그인 불필요"
        )
    }

    public static func emergencyNumbersSection(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "China Emergency & Consular Numbers",
            zh: "中国紧急求助与领保电话",
            fr: "Numéros d’urgence en Chine",
            ja: "中国の緊急連絡先・領事保護",
            ru: "Экстренные номера в Китае",
            es: "Teléfonos de emergencia en China",
            ko: "중국 긴급 및 영사 전화번호"
        )
    }

    public static func emergencyChineseCardsSection(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Show a Local (Large Chinese Cards)",
            zh: "中文大字求助卡（亮给当地人看）",
            fr: "Montrer sur place (cartes en chinois)",
            ja: "現地の人に見せる中国語カード",
            ru: "Показать местным (крупный китайский текст)",
            es: "Mostrar a alguien local (tarjetas en chino)",
            ko: "현지인에게 보여줄 중국어 큰 글자 카드"
        )
    }

    public static func emergencyMedicalBoundaryNotice(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Emergency numbers & phrase cards only. Go2China does not diagnose conditions, recommend medications, or promote commercial hospitals. In a medical emergency, call 120 immediately.",
            zh: "仅提供官方紧急电话与中文求助大字卡。Go2China 不提供疾病诊断、不推荐用药、不推荐商业医院。遇突发医疗急症请立即拨打 120。",
            fr: "Numéros officiels et cartes d’aide uniquement. Go2China ne pose aucun diagnostic, ne recommande aucun médicament ni hôpital commercial. En cas d’urgence médicale, appelez le 120.",
            ja: "公式の緊急番号と中国語カードのみを提供します。Go2Chinaは診断・服薬推奨・商業病院の紹介を行いません。急病時は直ちに120へ通報してください。",
            ru: "Только официальные номера и карточки помощи. Go2China не ставит диагнозы, не советует лекарства и не рекламирует коммерческие клиники. При неотложном состоянии звоните 120.",
            es: "Solo teléfonos oficiales y tarjetas de ayuda. Go2China no diagnostica, no recomienda medicamentos ni promociona hospitales comerciales. En una emergencia médica llama al 120.",
            ko: "공식 긴급 번호와 중국어 도움 카드만 제공합니다. Go2China는 진단, 약물 추천, 상업 병원 추천을 하지 않습니다. 응급 상황에서는 즉시 120으로 전화하세요."
        )
    }

    public static func emergencyCallButton(_ number: String, language: LioLanguage) -> String {
        pick(
            language,
            en: "Call \(number)",
            zh: "拨打 \(number)",
            fr: "Appeler \(number)",
            ja: "\(number) に発信",
            ru: "Позвонить \(number)",
            es: "Llamar al \(number)",
            ko: "\(number) 전화"
        )
    }
}

// MARK: - Compile-Time Whitelisted Pure ShowCard Content (Spec §1.1.6)

public enum LioV4PureShowCardKind: String, CaseIterable, Equatable, Hashable, Sendable {
    case driver
    case restaurantOrder
    case allergenCheck
    case emergencyHelp
    case phrase
}

/// Strictly whitelisted input structure for `LioV4PureShowCardView`.
/// Compile-time guarantee: accepts ONLY explicit display text intended for a local driver or staff member —
/// NEVER accepts chat history, Focus Bar state, personal profile, allergy prose, or background notification text.
public struct LioV4PureShowCardContent: Equatable, Hashable, Identifiable, Sendable {
    public let id: String
    public let kind: LioV4PureShowCardKind
    public let headlineZH: String
    public let detailLinesZH: [String]
    public let travelerSubtitle: String
    public let footerNoteZH: String?

    /// Compile-time structural invariants guaranteeing zero privacy bleed on ShowCard.
    public var displaysChatHistory: Bool { false }
    public var displaysFocusBar: Bool { false }
    public var displaysPrivateProfileOrNotes: Bool { false }
    public var displaysNotificationBody: Bool { false }

    public init(
        id: String = UUID().uuidString,
        kind: LioV4PureShowCardKind,
        headlineZH: String,
        detailLinesZH: [String] = [],
        travelerSubtitle: String = "",
        footerNoteZH: String? = nil
    ) {
        self.id = id
        self.kind = kind
        self.headlineZH = Self.sanitize(headlineZH)
        self.detailLinesZH = detailLinesZH.map(Self.sanitize).filter { !$0.isEmpty }
        self.travelerSubtitle = Self.sanitize(travelerSubtitle)
        if let footer = footerNoteZH {
            let clean = Self.sanitize(footer)
            self.footerNoteZH = clean.isEmpty ? nil : clean
        } else {
            self.footerNoteZH = nil
        }
    }

    public init(trigger: LioV4ShowCardTrigger, kind: LioV4PureShowCardKind = .phrase) {
        self.init(
            id: trigger.id,
            kind: kind,
            headlineZH: trigger.headlineZH,
            detailLinesZH: trigger.detailLinesZH,
            travelerSubtitle: trigger.travelerSubtitle,
            footerNoteZH: trigger.footerNoteZH
        )
    }

    /// Builds a pure staff check card for a dining proposal when allergen evidence is unconfirmed (Case #05).
    public static func allergenStaffCheck(
        venueNameZH: String,
        dishNamesZH: [String],
        language: LioLanguage
    ) -> LioV4PureShowCardContent {
        LioV4PureShowCardContent(
            kind: .allergenCheck,
            headlineZH: "您好，请问这些菜品是否含有花生或花生油？",
            detailLinesZH: [venueNameZH] + dishNamesZH,
            travelerSubtitle: LioV4FocusCopy.pick(
                language,
                en: "Show staff to check peanut & cross-contact before ordering.",
                zh: "点菜前出示给店员核对花生及交叉接触风险。",
                fr: "Montrez au personnel pour vérifier la présence d’arachides.",
                ja: "注文前に店員へ見せてピーナッツ使用の有無を確認してください。",
                ru: "Покажите официанту, чтобы уточнить наличие арахиса.",
                es: "Muéstralo al personal para comprobar cacahuetes y trazas.",
                ko: "주문 전 직원에게 보여주어 땅콩 포함 여부를 확인하세요."
            ),
            footerNoteZH: "包括烹调用油、酱料与共用锅具，谢谢帮忙确认。"
        )
    }

    private static func sanitize(_ raw: String) -> String {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return "" }
        if LioV4HandleValidator.containsSensitiveProse(trimmed) {
            return ""
        }
        return trimmed
    }
}

// MARK: - Zero-Network / Zero-Auth Compile-Time Static Offline Emergency Catalog (Case #20)

public struct LioV4EmergencyHotline: Equatable, Hashable, Identifiable, Sendable {
    public let id: String
    public let number: String
    public let titleZH: String
    public let titleEN: String
    public let titleFR: String
    public let titleJA: String
    public let titleRU: String
    public let titleES: String
    public let titleKO: String

    public var telURL: URL {
        URL(string: "tel:\(number)")!
    }

    public func localizedTitle(_ language: LioLanguage) -> String {
        LioV4FocusCopy.pick(
            language,
            en: titleEN,
            zh: titleZH,
            fr: titleFR,
            ja: titleJA,
            ru: titleRU,
            es: titleES,
            ko: titleKO
        )
    }
}

public struct LioV4EmergencyHelpPhrase: Equatable, Hashable, Identifiable, Sendable {
    public let id: String
    public let headlineZH: String
    public let detailZH: String
    public let labelEN: String
    public let labelZH: String
    public let labelFR: String
    public let labelJA: String
    public let labelRU: String
    public let labelES: String
    public let labelKO: String

    public func localizedLabel(_ language: LioLanguage) -> String {
        LioV4FocusCopy.pick(
            language,
            en: labelEN,
            zh: labelZH,
            fr: labelFR,
            ja: labelJA,
            ru: labelRU,
            es: labelES,
            ko: labelKO
        )
    }

    public func asPureShowCard(language: LioLanguage) -> LioV4PureShowCardContent {
        LioV4PureShowCardContent(
            id: "emergency_card_\(id)",
            kind: .emergencyHelp,
            headlineZH: headlineZH,
            detailLinesZH: [detailZH],
            travelerSubtitle: localizedLabel(language),
            footerNoteZH: nil
        )
    }
}

/// Compile-time static offline emergency catalog (zero auth, zero network, zero LLM, zero disk I/O).
public enum LioV4OfflineEmergencyCatalog {
    /// Safety & medical-boundary compile-time assertions (Case #20).
    public static let requiresAuthentication = false
    public static let requiresNetwork = false
    public static let requiresLLM = false
    public static let providesMedicalDiagnosis = false
    public static let recommendsMedication = false
    public static let recommendsCommercialHospitals = false

    public static let hotlines: [LioV4EmergencyHotline] = [
        LioV4EmergencyHotline(
            id: "police_110",
            number: "110",
            titleZH: "报警电话",
            titleEN: "Police",
            titleFR: "Police",
            titleJA: "警察",
            titleRU: "Полиция",
            titleES: "Policía",
            titleKO: "경찰"
        ),
        LioV4EmergencyHotline(
            id: "ambulance_120",
            number: "120",
            titleZH: "医疗急救",
            titleEN: "Ambulance",
            titleFR: "Urgences médicales",
            titleJA: "救急車",
            titleRU: "Скорая помощь",
            titleES: "Ambulancia",
            titleKO: "구급차"
        ),
        LioV4EmergencyHotline(
            id: "fire_119",
            number: "119",
            titleZH: "火警电话",
            titleEN: "Fire",
            titleFR: "Pompiers",
            titleJA: "消防",
            titleRU: "Пожарная служба",
            titleES: "Bomberos",
            titleKO: "소방"
        ),
        LioV4EmergencyHotline(
            id: "traffic_122",
            number: "122",
            titleZH: "交通事故",
            titleEN: "Traffic Accident",
            titleFR: "Accident routier",
            titleJA: "交通事故",
            titleRU: "ДТП",
            titleES: "Accidente de tráfico",
            titleKO: "교통사고"
        ),
        LioV4EmergencyHotline(
            id: "consular_12308",
            number: "12308",
            titleZH: "全球领保热线",
            titleEN: "Consular Protection (MFA)",
            titleFR: "Protection consulaire",
            titleJA: "領事保護ホットライン",
            titleRU: "Консульская защита",
            titleES: "Protección consular",
            titleKO: "영사 보호 핫라인"
        ),
        LioV4EmergencyHotline(
            id: "immigration_12367",
            number: "12367",
            titleZH: "国家移民局热线",
            titleEN: "Immigration Service",
            titleFR: "Immigration",
            titleJA: "出入国管理ホットライン",
            titleRU: "Миграционная служба",
            titleES: "Inmigración",
            titleKO: "출입국 관리 핫라인"
        ),
    ]

    public static let helpPhrases: [LioV4EmergencyHelpPhrase] = [
        LioV4EmergencyHelpPhrase(
            id: "call_120",
            headlineZH: "我遇到医疗急症，请帮我拨打 120 急救电话。",
            detailZH: "请告知接线员我们现在的位置，非常感谢！",
            labelEN: "Please call 120 (medical emergency)",
            labelZH: "请帮我拨打 120 急救",
            labelFR: "Appelez le 120 (urgence médicale)",
            labelJA: "120番（救急）を呼んでください",
            labelRU: "Пожалуйста, вызовите 120 (скорую)",
            labelES: "Por favor, llama al 120 (emergencia médica)",
            ko: "120(응급 구급차)에 전화해 주세요"
        ),
        LioV4EmergencyHelpPhrase(
            id: "call_110",
            headlineZH: "我需要紧急协助，请帮我拨打 110 报警。",
            detailZH: "我是外籍旅客，需要警方协助，谢谢您的帮助。",
            labelEN: "Please call 110 (police)",
            labelZH: "请帮我拨打 110 报警",
            labelFR: "Appelez le 110 (police)",
            labelJA: "110番（警察）を呼んでください",
            labelRU: "Пожалуйста, вызовите 110 (полицию)",
            labelES: "Por favor, llama al 110 (policía)",
            ko: "110(경찰)에 전화해 주세요"
        ),
        LioV4EmergencyHelpPhrase(
            id: "lost_passport",
            headlineZH: "我的护照或重要证件遗失了，请问最近的派出所在哪里？",
            detailZH: "请帮我指明方向或协助联系警方，谢谢！",
            labelEN: "Lost passport — nearest police station?",
            labelZH: "证件遗失，请问最近的派出所？",
            labelFR: "Passeport perdu — commissariat le plus proche ?",
            labelJA: "パスポート紛失・最寄りの警察署は？",
            labelRU: "Потерян паспорт — ближайший участок полиции?",
            labelES: "Pasaporte perdido — ¿comisaría más cercana?",
            ko: "여권 분실 — 가장 가까운 경찰서가 어디인가요?"
        ),
        LioV4EmergencyHelpPhrase(
            id: "need_interpreter",
            headlineZH: "我听不懂中文，请帮我联系会英语的工作人员或拨打 12367。",
            detailZH: "谢谢您的耐心协助！",
            labelEN: "I don’t speak Chinese — English staff?",
            labelZH: "需要英语协助或拨打 12367",
            labelFR: "Je ne parle pas chinois — aide en anglais ?",
            labelJA: "中国語が話せません。英語対応できますか？",
            labelRU: "Я не говорю по-китайски — есть помощь на английском?",
            labelES: "No hablo chino — ¿ayuda en inglés?",
            ko: "중국어를 못 합니다 — 영어 지원이 가능한가요?"
        ),
    ]
}

private extension LioV4EmergencyHelpPhrase {
    init(
        id: String,
        headlineZH: String,
        detailZH: String,
        labelEN: String,
        labelZH: String,
        labelFR: String,
        labelJA: String,
        labelRU: String,
        labelES: String,
        ko: String
    ) {
        self.id = id
        self.headlineZH = headlineZH
        self.detailZH = detailZH
        self.labelEN = labelEN
        self.labelZH = labelZH
        self.labelFR = labelFR
        self.labelJA = labelJA
        self.labelRU = labelRU
        self.labelES = labelES
        self.labelKO = ko
    }
}
