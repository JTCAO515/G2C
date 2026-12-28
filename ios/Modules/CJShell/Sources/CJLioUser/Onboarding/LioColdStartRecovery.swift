import Foundation

// MARK: - Accessibility Identifiers

/// Stable accessibility identifiers shared by cold-start onboarding and recovery surfaces (`#3646`).
public enum LioColdStartIdentifiers {
    public static let valueCard = "lio.onboarding.value.card"
    public static let valueContinue = "lio.onboarding.value.continue"
    public static let valueSkip = "lio.onboarding.value.skip"
    public static let permissionPrePrompt = "lio.onboarding.permission.preprompt"
    public static let permissionAllow = "lio.onboarding.permission.allow"
    public static let permissionNotNow = "lio.onboarding.permission.not-now"
    public static let recoveryCard = "lio.recovery.card"
    public static let recoveryRetry = "lio.recovery.retry"
    public static let recoveryOfflineTools = "lio.recovery.offline-tools"

    public static func offlineTool(_ tool: LioOfflineFallbackTool) -> String {
        "\(recoveryOfflineTools).\(tool.rawValue)"
    }
}

// MARK: - Color Contrast & Palette Math (Cross-Platform)

/// Pure sRGB palette and WCAG 2.x contrast utilities aligned with `LioTheme` and `LioElevatedCardPalette`.
public enum LioColdStartPalette {
    // Matches `LioTheme.swatches` so cross-platform tests verify every pairing deterministically.
    public static let lightPaper: UInt32 = 0xFAF6EF
    public static let lightSurface: UInt32 = 0xFFFFFF
    public static let lightSurfaceSunken: UInt32 = 0xF1EADF
    public static let lightInk: UInt32 = 0x1F1A15
    public static let lightInkSecondary: UInt32 = 0x564E47
    public static let lightHairline: UInt32 = 0xE4DACB
    public static let lightVermilion: UInt32 = 0xC0352B
    public static let lightOnVermilion: UInt32 = 0xFFFFFF
    public static let lightJade: UInt32 = 0x145C42
    public static let lightGold: UInt32 = 0x866116
    public static let lightPorcelain: UInt32 = 0x1F3A68

    public static let darkPaper: UInt32 = 0x16130F
    public static let darkSurface: UInt32 = 0x211D18
    public static let darkSurfaceSunken: UInt32 = 0x2B2620
    public static let darkInk: UInt32 = 0xF3EDE4
    public static let darkInkSecondary: UInt32 = 0xA89E92
    public static let darkHairline: UInt32 = 0x3A332B
    public static let darkVermilion: UInt32 = 0xE86655
    public static let darkOnVermilion: UInt32 = 0x16130F
    public static let darkJade: UInt32 = 0x4FB893
    public static let darkGold: UInt32 = 0xD4AE5C
    public static let darkPorcelain: UInt32 = 0x8FB0E8

    // Matches `LioElevatedCardPalette` glass card surfaces.
    public static let lightElevatedFill: UInt32 = 0xFFFFFF
    public static let darkElevatedFill: UInt32 = 0x241D2B
    public static let elevatedFillOpacity: Double = 0.88

    public static let wcagAAMinimumContrast: Double = 4.5

    /// Alpha-composites an opaque sRGB foreground over an opaque sRGB background.
    public static func blend(_ foreground: UInt32, alpha: Double, over background: UInt32) -> UInt32 {
        let clamped = min(max(alpha, 0), 1)
        func channel(_ color: UInt32, shift: UInt32) -> Double {
            Double((color >> shift) & 0xFF)
        }
        let r = UInt32((channel(foreground, shift: 16) * clamped + channel(background, shift: 16) * (1 - clamped)).rounded())
        let g = UInt32((channel(foreground, shift: 8) * clamped + channel(background, shift: 8) * (1 - clamped)).rounded())
        let b = UInt32((channel(foreground, shift: 0) * clamped + channel(background, shift: 0) * (1 - clamped)).rounded())
        return (min(r, 255) << 16) | (min(g, 255) << 8) | min(b, 255)
    }

    /// Computes WCAG 2.x relative luminance for an opaque 24-bit sRGB color.
    public static func relativeLuminance(_ color: UInt32) -> Double {
        let channels = [(color >> 16) & 0xFF, (color >> 8) & 0xFF, color & 0xFF].map { raw -> Double in
            let value = Double(raw) / 255
            return value <= 0.04045 ? value / 12.92 : pow((value + 0.055) / 1.055, 2.4)
        }
        return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]
    }

    /// Computes WCAG 2.x contrast ratio between two opaque 24-bit sRGB colors.
    public static func contrastRatio(_ first: UInt32, _ second: UInt32) -> Double {
        let a = relativeLuminance(first)
        let b = relativeLuminance(second)
        return (max(a, b) + 0.05) / (min(a, b) + 0.05)
    }
}

// MARK: - First-3-Minutes Value Showcase

/// Ordered steps in the first-3-minutes value deck shown to brand-new overseas travelers
/// before any optional system permission is ever requested.
public enum LioOnboardingValueStep: String, CaseIterable, Codable, Hashable, Sendable {
    case offlineSafetyCards
    case tripAndTransit
    case contextAwareGuide
}

/// Pure, localized model for a single cold-start onboarding value card.
public struct LioOnboardingValueCard: Identifiable, Equatable, Hashable, Sendable {
    public let step: LioOnboardingValueStep
    public let symbol: String

    public var id: String { step.rawValue }

    public init(step: LioOnboardingValueStep, symbol: String) {
        self.step = step
        self.symbol = symbol
    }

    public func eyebrow(for language: LioLanguage) -> String {
        switch step {
        case .offlineSafetyCards:
            LioTripLocaleCopy.pick(
                language,
                en: "Works offline",
                zh: "离线可用",
                fr: "Hors ligne",
                ja: "オフライン対応",
                ru: "Без интернета",
                es: "Sin conexión",
                ko: "오프라인 지원",
                de: "Offline nutzbar"
            )
        case .tripAndTransit:
            LioTripLocaleCopy.pick(
                language,
                en: "Ready on arrival",
                zh: "落地即用",
                fr: "Prêt à l’arrivée",
                ja: "到着してすぐ",
                ru: "С первых минут",
                es: "Listo al llegar",
                ko: "도착 즉시 사용",
                de: "Sofort nach Ankunft"
            )
        case .contextAwareGuide:
            LioTripLocaleCopy.pick(
                language,
                en: "Your pace, your privacy",
                zh: "按需授权",
                fr: "À votre rythme",
                ja: "必要な時だけ",
                ru: "Только по запросу",
                es: "A tu ritmo",
                ko: "필요할 때만",
                de: "Dein Tempo, deine Daten"
            )
        }
    }

    public func title(for language: LioLanguage) -> String {
        switch step {
        case .offlineSafetyCards:
            LioTripLocaleCopy.pick(
                language,
                en: "Essential cards when signal drops",
                zh: "没网也能拿出关键卡片",
                fr: "Vos cartes essentielles sans réseau",
                ja: "電波がなくても使える安心カード",
                ru: "Главные карточки даже без связи",
                es: "Tarjetas clave incluso sin señal",
                ko: "신호가 끊겨도 바로 쓰는 필수 카드",
                de: "Wichtige Karten auch ohne Netz"
            )
        case .tripAndTransit:
            LioTripLocaleCopy.pick(
                language,
                en: "Metro maps, payments & 240h stay check",
                zh: "地铁图、支付指引与 240h 停留倒计时",
                fr: "Métro, paiements et séjour 240h",
                ja: "地下鉄マップ・決済案内・240時間滞在確認",
                ru: "Метро, оплата и отсчёт 240 часов",
                es: "Metro, pagos y control de 240h",
                ko: "지하철 노선도·결제 안내·240시간 체류 확인",
                de: "U-Bahn-Pläne, Zahlungen & 240-Std.-Check"
            )
        case .contextAwareGuide:
            LioTripLocaleCopy.pick(
                language,
                en: "Permissions wait until you ask",
                zh: "需要时再请求定位与通知",
                fr: "Les autorisations attendent votre feu vert",
                ja: "位置情報や通知は使う時だけ確認します",
                ru: "Доступы запрашиваются только по делу",
                es: "Solo pedimos permisos cuando los necesitas",
                ko: "위치와 알림은 필요할 때만 요청해요",
                de: "Freigaben erst, wenn du sie brauchst"
            )
        }
    }

    public func body(for language: LioLanguage) -> String {
        switch step {
        case .offlineSafetyCards:
            LioTripLocaleCopy.pick(
                language,
                en: "Driver and hotel cards, allergy alerts, and calm anti-scam refusal scripts stay saved on your phone with no invite code required.",
                zh: "司机与回酒店卡、过敏饮食卡和防骗拒单卡都保存在本机，无需邀请码，断网也能清晰展示。",
                fr: "Cartes chauffeur et hôtel, allergies alimentaires et messages anti-arnaque restent sur votre téléphone, sans code d’invitation.",
                ja: "運転手・ホテルカード、アレルギー確認、トラブル回避フレーズは端末に保存され、招待コードなしで使えます。",
                ru: "Карточки для водителя и отеля, памятки об аллергии и защита от навязчивых предложений сохраняются на телефоне без кода приглашения.",
                es: "Tarjetas para taxistas y hoteles, alergias y mensajes contra estafas quedan guardados en tu teléfono, sin código de invitación.",
                ko: "기사·호텔 카드, 알레르기 안내, 바가지 방지 카드는 초대 코드 없이 기기에 저장되어 오프라인에서도 보여줄 수 있어요.",
                de: "Fahrer- und Hotelkarten, Allergiehinweise sowie höfliche Ablehnungskarten bleiben auf deinem Handy gespeichert — ganz ohne Einladungscode."
            )
        case .tripAndTransit:
            LioTripLocaleCopy.pick(
                language,
                en: "Check major-city metro lines, prepare payment apps before checkout, and track a conservative 240h transit or visa-free stay date.",
                zh: "随时查看主要城市地铁线路、结账前做好支付准备，并按保守口径查看 240 小时过境或免签停留天数。",
                fr: "Consultez les plans de métro, préparez vos moyens de paiement et suivez un calcul prudent de votre séjour de transit 240h.",
                ja: "主要都市の地下鉄路線を確認し、支払いアプリを事前に準備。240時間トランジットなどの滞在日数も保守的に確認できます。",
                ru: "Смотрите схемы метро, заранее настройте оплату и отслеживайте консервативный срок пребывания по правилу 240 часов.",
                es: "Consulta mapas de metro, prepara tus pagos antes de comprar y lleva una cuenta conservadora de tu estancia de 240h.",
                ko: "주요 도시 지하철 노선을 확인하고 결제 앱을 미리 준비하며, 240시간 경유·무비자 체류 기한을 보수적으로 관리할 수 있어요.",
                de: "Sieh dir U-Bahn-Linien großer Städte an, richte Zahlungs-Apps rechtzeitig ein und behalte dein 240-Std.-Transit- oder visafreies Datum im Blick."
            )
        case .contextAwareGuide:
            LioTripLocaleCopy.pick(
                language,
                en: "Explore first without pop-ups. We explain why location or reminders help right before you choose whether to turn them on.",
                zh: "冷启动不会突然弹窗索权。只有当你用到附近探索、打车定位或行程提醒时，我们才会先说明用途再由你决定。",
                fr: "Découvrez d’abord l’app sans fenêtre intrusive. Nous expliquons l’utilité de la position ou des rappels avant que vous décidiez.",
                ja: "起動直後に突然許可を求めることはありません。周辺検索やリマインダーを使う前に理由をご説明し、ご自身で選べます。",
                ru: "Никаких внезапных окон при первом запуске. Мы заранее объясняем пользу геолокации и уведомлений — решение всегда за вами.",
                es: "Explora primero sin ventanas invasivas. Te explicamos para qué sirve la ubicación o los avisos antes de que decidas activarlos.",
                ko: "첫 화면에서 바로 권한을 묻지 않아요. 주변 검색이나 일정 알림을 쓸 때 먼저 이유를 안내하고 직접 선택할 수 있어요.",
                de: "Erkunde die App zuerst ohne Pop-ups. Wir erklären dir vorab, wofür Standort oder Erinnerungen helfen, bevor du entscheidest."
            )
        }
    }

    public func primaryActionTitle(for language: LioLanguage, isLast: Bool) -> String {
        if isLast {
            return LioTripLocaleCopy.pick(
                language,
                en: "Start exploring",
                zh: "开始体验",
                fr: "Commencer",
                ja: "はじめる",
                ru: "Начать",
                es: "Empezar",
                ko: "시작하기",
                de: "Jetzt starten"
            )
        }
        return LioTripLocaleCopy.pick(
            language,
            en: "Next",
            zh: "下一步",
            fr: "Suivant",
            ja: "次へ",
            ru: "Далее",
            es: "Siguiente",
            ko: "다음",
            de: "Weiter"
        )
    }

    public func skipActionTitle(for language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Skip",
            zh: "跳过",
            fr: "Passer",
            ja: "スキップ",
            ru: "Пропустить",
            es: "Omitir",
            ko: "건너뛰기",
            de: "Überspringen"
        )
    }
}

/// Canonical 3-card onboarding value deck.
public enum LioOnboardingValueDeck {
    public static let cards: [LioOnboardingValueCard] = [
        LioOnboardingValueCard(step: .offlineSafetyCards, symbol: "shield.checkered"),
        LioOnboardingValueCard(step: .tripAndTransit, symbol: "tram.fill"),
        LioOnboardingValueCard(step: .contextAwareGuide, symbol: "hand.raised.fill")
    ]
}

// MARK: - Permission Timing Guard

/// OS permissions guarded against cold-start prompts.
public enum LioProtectedPermission: String, CaseIterable, Codable, Hashable, Sendable {
    case locationWhenInUse
    case notifications
}

/// Context in which code attempts to ask for a protected permission.
public enum LioPermissionScene: String, CaseIterable, Codable, Hashable, Sendable {
    /// Forbidden for all permissions: never prompt immediately on cold launch.
    case coldLaunchFirstScreen
    /// Forbidden for all permissions: never interrupt the value showcase.
    case onboardingValueShowcase
    /// Contextual scenes permitting `.locationWhenInUse` after pre-explanation.
    case nearbyPlaceLookup
    case taxiPickupPin
    case tripStopNavigation
    /// Contextual scenes permitting `.notifications` after pre-explanation.
    case attractionBookingReminder
    case arrivalChecklistReminder
    case visaStayExpiryReminder

    /// Whether this scene occurs during cold start / first-impression browsing.
    public var isColdStartSurface: Bool {
        switch self {
        case .coldLaunchFirstScreen, .onboardingValueShowcase: true
        case .nearbyPlaceLookup, .taxiPickupPin, .tripStopNavigation,
             .attractionBookingReminder, .arrivalChecklistReminder, .visaStayExpiryReminder: false
        }
    }

    /// The single permission relevant to this scene, or `nil` when no OS prompt is allowed.
    public var allowedPermission: LioProtectedPermission? {
        switch self {
        case .coldLaunchFirstScreen, .onboardingValueShowcase:
            nil
        case .nearbyPlaceLookup, .taxiPickupPin, .tripStopNavigation:
            .locationWhenInUse
        case .attractionBookingReminder, .arrivalChecklistReminder, .visaStayExpiryReminder:
            .notifications
        }
    }
}

/// Localized pre-explanation shown before invoking iOS's native permission dialog.
public struct LioPermissionPrePromptCopy: Equatable, Hashable, Sendable {
    public let permission: LioProtectedPermission
    public let scene: LioPermissionScene

    public init(permission: LioProtectedPermission, scene: LioPermissionScene) {
        self.permission = permission
        self.scene = scene
    }

    public var symbol: String {
        switch permission {
        case .locationWhenInUse: "location.circle.fill"
        case .notifications: "bell.badge.fill"
        }
    }

    public func title(for language: LioLanguage) -> String {
        switch permission {
        case .locationWhenInUse:
            LioTripLocaleCopy.pick(
                language,
                en: "Use your location only when needed?",
                zh: "仅在使用时启用定位？",
                fr: "Utiliser votre position seulement si nécessaire ?",
                ja: "必要な時だけ位置情報を使いますか？",
                ru: "Использовать геолокацию только по делу?",
                es: "¿Usar tu ubicación solo cuando la necesites?",
                ko: "필요할 때만 위치를 사용할까요?",
                de: "Standort nur bei Bedarf nutzen?"
            )
        case .notifications:
            LioTripLocaleCopy.pick(
                language,
                en: "Turn on helpful trip reminders?",
                zh: "开启贴心的行程提醒？",
                fr: "Activer les rappels de voyage utiles ?",
                ja: "旅行に役立つリマインダーを有効にしますか？",
                ru: "Включить полезные напоминания о поездке?",
                es: "¿Activar avisos útiles para tu viaje?",
                ko: "여행에 도움이 되는 알림을 켤까요?",
                de: "Hilfreiche Reise-Erinnerungen aktivieren?"
            )
        }
    }

    public func reason(for language: LioLanguage) -> String {
        switch scene {
        case .taxiPickupPin:
            LioTripLocaleCopy.pick(
                language,
                en: "Helps place your pickup spot accurately when you open taxi directions.",
                zh: "帮你在打开打车指引时更准确地标注上车点。",
                fr: "Aide à placer précisément votre point de prise en charge pour un taxi.",
                ja: "タクシー案内を開いた時、乗車地点を正確に指定するのに役立ちます。",
                ru: "Поможет точно отметить точку посадки при заказе такси.",
                es: "Ayuda a marcar con precisión tu punto de recogida para el taxi.",
                ko: "택시 안내를 열 때 탑승 위치를 정확하게 표시하는 데 도움이 돼요.",
                de: "Hilft, deinen Abholort beim Öffnen der Taxi-Hinweise genau zu setzen."
            )
        case .tripStopNavigation:
            LioTripLocaleCopy.pick(
                language,
                en: "Shows which direction to head toward your next saved stop.",
                zh: "帮你判断前往下一个行程地点的方向与距离。",
                fr: "Indique la direction vers la prochaine étape enregistrée.",
                ja: "次の目的地への方角と距離を確認しやすくなります。",
                ru: "Подскажет направление и расстояние до следующей точки маршрута.",
                es: "Muestra hacia dónde ir para llegar a tu siguiente parada.",
                ko: "다음 일정 장소로 가는 방향과 거리를 쉽게 확인할 수 있어요.",
                de: "Zeigt dir die Richtung zu deinem nächsten gespeicherten Stopp."
            )
        case .nearbyPlaceLookup, .coldLaunchFirstScreen, .onboardingValueShowcase:
            switch permission {
            case .locationWhenInUse:
                LioTripLocaleCopy.pick(
                    language,
                    en: "Helps highlight nearby metro exits, pharmacies, and essentials while the app is open.",
                    zh: "仅在你打开应用查找附近地铁口、药店和便利设施时提供更近的结果。",
                    fr: "Aide à trouver les bouches de métro et services proches lorsque l’app est ouverte.",
                    ja: "アプリを開いている間、近くの地下鉄出口や施設を探しやすくなります。",
                    ru: "Помогает находить ближайшие выходы метро и сервисы, пока приложение открыто.",
                    es: "Ayuda a mostrar estaciones de metro y servicios cercanos mientras usas la app.",
                    ko: "앱을 열고 있을 때 가까운 지하철 출구와 편의시설을 찾는 데 도움이 돼요.",
                    de: "Hilft, nahe U-Bahn-Ausgänge, Apotheken und wichtige Orte anzuzeigen, solange die App geöffnet ist."
                )
            case .notifications:
                LioTripLocaleCopy.pick(
                    language,
                    en: "Sends only the trip alerts you choose—never promotional spam.",
                    zh: "只会发送你亲自开启的行程提醒，不会推送营销打扰。",
                    fr: "Envoie uniquement les rappels que vous choisissez, sans publicité.",
                    ja: "ご自身で選んだ旅行リマインダーのみを通知します。広告は送りません。",
                    ru: "Приходят только выбранные вами напоминания — без рекламы.",
                    es: "Solo envía los recordatorios que elijas, sin mensajes promocionales.",
                    ko: "직접 선택한 여행 알림만 보내며 광고 알림은 보내지 않아요.",
                    de: "Sendet nur die von dir gewählten Reisehinweise — niemals Werbung."
                )
            }
        case .attractionBookingReminder:
            LioTripLocaleCopy.pick(
                language,
                en: "Reminds you before official booking windows open for saved landmarks.",
                zh: "在你收藏的景点官方放票前及时提醒，避免错过预约。",
                fr: "Vous prévient avant l’ouverture officielle des réservations de vos visites.",
                ja: "保存した観光地の公式予約開始前にそっとお知らせします。",
                ru: "Напомнит перед открытием официальной записи в выбранные места.",
                es: "Te avisa antes de que abran las reservas oficiales de tus visitas.",
                ko: "저장한 명소의 공식 예약이 열리기 전에 미리 알려줘요.",
                de: "Erinnert dich rechtzeitig vor dem offiziellen Buchungsstart gespeicherter Orte."
            )
        case .arrivalChecklistReminder:
            LioTripLocaleCopy.pick(
                language,
                en: "Gives a gentle nudge for arrival steps like payment setup or hotel check-in details.",
                zh: "提醒你完成落地准备，例如支付设置与酒店地址保存。",
                fr: "Vous rappelle vos étapes d’arrivée comme le paiement ou l’adresse d’hôtel.",
                ja: "決済準備やホテル住所の保存など、到着時の確認をお手伝いします。",
                ru: "Мягко напомнит о шагах по прибытии: оплате и адресе отеля.",
                es: "Te recuerda pasos clave al llegar, como pagos o la dirección del hotel.",
                ko: "결제 준비나 호텔 주소 저장 같은 도착 체크리스트를 알려줘요.",
                de: "Erinnert dich sanft an Ankunftsschritte wie Zahlungseinrichtung oder Hoteladresse."
            )
        case .visaStayExpiryReminder:
            LioTripLocaleCopy.pick(
                language,
                en: "Alerts you ahead of your planned 240h transit or visa-free departure date.",
                zh: "在你设定的 240h 过境或免签离境日期前提前提醒。",
                fr: "Vous alerte avant la date limite prévue pour votre séjour 240h.",
                ja: "予定している240時間滞在やビザ免除の出発日前に余裕をもって通知します。",
                ru: "Предупредит заранее до плановой даты выезда по сроку 240 часов.",
                es: "Te avisa con antelación antes de la fecha límite de tu estancia de 240h.",
                ko: "설정한 240시간 경유·무비자 출국 기한 전에 미리 알려줘요.",
                de: "Warnt dich rechtzeitig vor deinem geplanten 240-Std.-Transit- oder visafreien Ausreisedatum."
            )
        }
    }

    public func privacyNote(for language: LioLanguage) -> String {
        switch permission {
        case .locationWhenInUse:
            LioTripLocaleCopy.pick(
                language,
                en: "Only while using the app. All offline cards keep working even if you choose Not now.",
                zh: "仅在使用期间获取，绝不后台追踪；即使暂不开启，离线卡片仍可正常使用。",
                fr: "Uniquement pendant l’utilisation. Les cartes hors ligne restent disponibles sans activer.",
                ja: "アプリ使用中のみ利用します。今はしないを選んでもオフラインカードは使えます。",
                ru: "Только во время использования. Офлайн-карточки работают и без этого доступа.",
                es: "Solo mientras usas la app. Las tarjetas sin conexión funcionan aunque elijas Ahora no.",
                ko: "앱 사용 중에만 확인해요. 지금 안 함을 선택해도 오프라인 카드는 계속 쓸 수 있어요.",
                de: "Nur während der App-Nutzung. Alle Offline-Karten funktionieren auch bei „Später“."
            )
        case .notifications:
            LioTripLocaleCopy.pick(
                language,
                en: "You can turn reminders off anytime in Settings. Offline tools stay fully available.",
                zh: "可随时在系统设置中关闭；不开启也不会影响任何离线工具。",
                fr: "Désactivable à tout moment dans les réglages. Tous les outils hors ligne restent accessibles.",
                ja: "いつでも設定でオフにできます。許可しなくてもオフラインツールはすべて使えます。",
                ru: "Можно отключить в настройках в любой момент. Офлайн-инструменты доступны всегда.",
                es: "Puedes desactivarlos cuando quieras en Ajustes. Todo lo offline sigue disponible.",
                ko: "언제든 설정에서 끌 수 있고, 끄더라도 오프라인 도구는 모두 그대로 사용할 수 있어요.",
                de: "Du kannst Erinnerungen jederzeit in den Einstellungen ausschalten. Alle Offline-Tools bleiben verfügbar."
            )
        }
    }

    public func allowTitle(for language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Continue to system prompt",
            zh: "去开启",
            fr: "Continuer",
            ja: "次へ進む",
            ru: "Продолжить",
            es: "Continuar",
            ko: "계속하기",
            de: "Weiter zur Freigabe"
        )
    }

    public func notNowTitle(for language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Not now",
            zh: "暂不开启",
            fr: "Plus tard",
            ja: "今はしない",
            ru: "Не сейчас",
            es: "Ahora no",
            ko: "지금 안 함",
            de: "Später"
        )
    }
}

/// Explicit per-permission state inside `LioPermissionTimingGuard`.
public enum LioPermissionGuardState: Equatable, Sendable {
    case idle
    case prePromptPresented(scene: LioPermissionScene)
    case declinedByUser(scene: LioPermissionScene, cooledDownUntil: Date)
    case readyToRequestSystem(scene: LioPermissionScene)
    case systemPromptDispatched(scene: LioPermissionScene)
}

/// Result of consulting `LioPermissionTimingGuard` before presenting a permission flow.
public enum LioPermissionDecision: Equatable, Sendable {
    case blockedColdStart
    case blockedWrongScene
    case blockedCooldown(retryAt: Date)
    case showPrePrompt(LioPermissionPrePromptCopy)
    case allowSystemPrompt
    case alreadyDispatched
}

/// Enforceable state machine ensuring overseas newcomers never see a cold-start OS location
/// or notification prompt before contextual value has been explained and accepted.
public struct LioPermissionTimingGuard: Equatable, Sendable {
    public static let defaultDeclineCooldown: TimeInterval = 24 * 60 * 60

    public let declineCooldown: TimeInterval
    private var states: [LioProtectedPermission: LioPermissionGuardState]

    public init(declineCooldown: TimeInterval = LioPermissionTimingGuard.defaultDeclineCooldown) {
        self.declineCooldown = max(0, declineCooldown)
        self.states = [:]
    }

    public func state(for permission: LioProtectedPermission) -> LioPermissionGuardState {
        states[permission] ?? .idle
    }

    /// Always refuses an unguarded direct system prompt; returns `.showPrePrompt` when eligible.
    public mutating func requestDirectSystemPrompt(
        _ permission: LioProtectedPermission,
        scene: LioPermissionScene,
        now: Date = Date()
    ) -> LioPermissionDecision {
        beginPrePrompt(permission, scene: scene, now: now)
    }

    /// Enters the pre-explanation state when the scene is contextual, matched, and off cooldown.
    public mutating func beginPrePrompt(
        _ permission: LioProtectedPermission,
        scene: LioPermissionScene,
        now: Date = Date()
    ) -> LioPermissionDecision {
        if scene.isColdStartSurface {
            return .blockedColdStart
        }
        guard scene.allowedPermission == permission else {
            return .blockedWrongScene
        }
        switch state(for: permission) {
        case .systemPromptDispatched:
            return .alreadyDispatched
        case .readyToRequestSystem(let approvedScene) where approvedScene == scene:
            return .showPrePrompt(LioPermissionPrePromptCopy(permission: permission, scene: scene))
        case .declinedByUser(_, let retryAt) where now < retryAt:
            return .blockedCooldown(retryAt: retryAt)
        case .idle, .prePromptPresented, .declinedByUser, .readyToRequestSystem:
            states[permission] = .prePromptPresented(scene: scene)
            return .showPrePrompt(LioPermissionPrePromptCopy(permission: permission, scene: scene))
        }
    }

    /// Records the user's explicit response on the pre-explanation prompt.
    /// Returns `.allowSystemPrompt` ONLY after a matching `.prePromptPresented(scene:)` is accepted.
    public mutating func recordUserConsent(
        _ permission: LioProtectedPermission,
        scene: LioPermissionScene,
        accepted: Bool,
        now: Date = Date()
    ) -> LioPermissionDecision {
        if scene.isColdStartSurface {
            return .blockedColdStart
        }
        guard scene.allowedPermission == permission else {
            return .blockedWrongScene
        }
        if case .systemPromptDispatched = state(for: permission) {
            return .alreadyDispatched
        }
        if case .readyToRequestSystem(let approvedScene) = state(for: permission),
           approvedScene == scene,
           !accepted {
            let retryAt = now.addingTimeInterval(declineCooldown)
            states[permission] = .declinedByUser(scene: scene, cooledDownUntil: retryAt)
            return .blockedCooldown(retryAt: retryAt)
        }
        guard case .prePromptPresented(let activeScene) = state(for: permission),
              activeScene == scene else {
            return beginPrePrompt(permission, scene: scene, now: now)
        }
        if accepted {
            states[permission] = .readyToRequestSystem(scene: scene)
            return .allowSystemPrompt
        }
        let retryAt = now.addingTimeInterval(declineCooldown)
        states[permission] = .declinedByUser(scene: scene, cooledDownUntil: retryAt)
        return .blockedCooldown(retryAt: retryAt)
    }

    /// Pure check for callers immediately before triggering CoreLocation or UserNotifications.
    public func canPresentSystemPrompt(for permission: LioProtectedPermission, in scene: LioPermissionScene) -> Bool {
        guard !scene.isColdStartSurface, scene.allowedPermission == permission else { return false }
        return state(for: permission) == .readyToRequestSystem(scene: scene)
    }

    /// Consumes `.readyToRequestSystem(scene:)` so an OS prompt cannot be dispatched twice.
    @discardableResult
    public mutating func markSystemPromptDispatched(
        _ permission: LioProtectedPermission,
        scene: LioPermissionScene
    ) -> Bool {
        guard canPresentSystemPrompt(for: permission, in: scene) else { return false }
        states[permission] = .systemPromptDispatched(scene: scene)
        return true
    }

    /// Resets stored state when the user explicitly revisits permission settings.
    public mutating func resetForSettings(_ permission: LioProtectedPermission) {
        states.removeValue(forKey: permission)
    }
}

// MARK: - Recoverable Network / Service States

/// Safe countdown bounds used for rate-limit retries.
public enum LioRecoveryTiming {
    public static let minRetryAfterSeconds = 5
    public static let maxRetryAfterSeconds = 300
    public static let defaultRateLimitSeconds = 30

    /// Clamps any server-supplied retry delay into `5...300` seconds (`nil` -> `30`).
    public static func clampedRetryAfterSeconds(_ raw: Int?) -> Int {
        guard let raw else { return defaultRateLimitSeconds }
        return min(max(raw, minRetryAfterSeconds), maxRetryAfterSeconds)
    }

    /// Parses an integer `Retry-After` header safely; ignores HTTP dates, text, or overflow.
    public static func parseRetryAfterHeader(_ raw: String?) -> Int? {
        guard let raw else { return nil }
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty, trimmed.utf8.allSatisfy({ $0 >= 0x30 && $0 <= 0x39 }) else {
            return nil
        }
        return Int(trimmed)
    }

    /// Formats a non-negative countdown duration compactly for tabular display (`"30s"` or `"1:05"`).
    public static func formattedCountdown(seconds: Int) -> String {
        let safe = max(0, seconds)
        if safe >= 60 {
            let mins = safe / 60
            let secs = safe % 60
            return String(format: "%d:%02d", mins, secs)
        }
        return "\(safe)s"
    }
}

/// Semantic accent role chosen from WCAG AA-verified `LioTheme` colors.
public enum LioRecoveryAccentRole: String, CaseIterable, Codable, Hashable, Sendable {
    case porcelain
    case gold
    case jade
    case vermilion
}

/// 100% local / offline tools surfaced whenever live guidance is paused or unreachable.
public enum LioOfflineFallbackTool: String, CaseIterable, Codable, Hashable, Identifiable, Sendable {
    case driverCard = "driver-card"
    case allergyCard = "allergy-card"
    case antiScamGuide = "anti-scam-guide"
    case visaStay240h = "visa-stay-240h"
    case offlineMetroMap = "offline-metro-map"

    public var id: String { rawValue }

    /// Corresponding `LioTool.rawValue` route when wired inside the host shell.
    public var routeToolRawValue: String {
        switch self {
        case .driverCard: "return-hotel"
        case .allergyCard: "show-cards"
        case .antiScamGuide: "local-support"
        case .visaStay240h: "arrival"
        case .offlineMetroMap: "metro-guide"
        }
    }

    public var symbol: String {
        switch self {
        case .driverCard: "car.fill"
        case .allergyCard: "cross.case.fill"
        case .antiScamGuide: "exclamationmark.shield.fill"
        case .visaStay240h: "calendar.badge.clock"
        case .offlineMetroMap: "tram.fill"
        }
    }

    public func title(for language: LioLanguage) -> String {
        switch self {
        case .driverCard:
            LioTripLocaleCopy.pick(
                language,
                en: "Driver & hotel card",
                zh: "司机与回酒店卡",
                fr: "Carte chauffeur et hôtel",
                ja: "運転手・ホテルカード",
                ru: "Карточка для водителя",
                es: "Tarjeta para el taxista",
                ko: "기사·호텔 카드",
                de: "Fahrer- & Hotelkarte"
            )
        case .allergyCard:
            LioTripLocaleCopy.pick(
                language,
                en: "Allergy & dietary card",
                zh: "过敏与忌口卡",
                fr: "Carte allergies et régime",
                ja: "アレルギー・食事制限カード",
                ru: "Карточка об аллергии",
                es: "Tarjeta de alergias",
                ko: "알레르기·식이 카드",
                de: "Allergie- & Ernährungskarte"
            )
        case .antiScamGuide:
            LioTripLocaleCopy.pick(
                language,
                en: "Anti-scam warnings",
                zh: "防骗预警与拒单卡",
                fr: "Alertes anti-arnaque",
                ja: "トラブル防止ガイド",
                ru: "Памятка по безопасности",
                es: "Avisos contra estafas",
                ko: "바가지·사기 방지 가이드",
                de: "Betrugsschutz-Hinweise"
            )
        case .visaStay240h:
            LioTripLocaleCopy.pick(
                language,
                en: "240h stay countdown",
                zh: "240h 停留倒计时",
                fr: "Décompte séjour 240h",
                ja: "240時間滞在カウントダウン",
                ru: "Отсчёт пребывания 240ч",
                es: "Cuenta de estancia 240h",
                ko: "240시간 체류 카운트다운",
                de: "240-Std.-Aufenthalts-Countdown"
            )
        case .offlineMetroMap:
            LioTripLocaleCopy.pick(
                language,
                en: "Offline metro maps",
                zh: "离线地铁线路图",
                fr: "Plans de métro hors ligne",
                ja: "オフライン地下鉄マップ",
                ru: "Офлайн-схемы метро",
                es: "Mapas de metro offline",
                ko: "오프라인 지하철 노선도",
                de: "Offline-U-Bahn-Pläne"
            )
        }
    }

    public func subtitle(for language: LioLanguage) -> String {
        switch self {
        case .driverCard:
            LioTripLocaleCopy.pick(
                language,
                en: "Full-screen Chinese address ready to show",
                zh: "大字中文地址，随时亮给司机看",
                fr: "Adresse en chinois plein écran à montrer",
                ja: "大きな中国語住所をそのまま提示",
                ru: "Крупный адрес на китайском для показа",
                es: "Dirección en chino a pantalla completa",
                ko: "큰 글씨 중국어 주소를 바로 보여줘요",
                de: "Chinesische Adresse im Vollbild zum Vorzeigen"
            )
        case .allergyCard:
            LioTripLocaleCopy.pick(
                language,
                en: "Clear food notes saved on your phone",
                zh: "保存在本机的饮食忌口说明",
                fr: "Consignes alimentaires gardées hors ligne",
                ja: "端末に保存された食事の注意点",
                ru: "Важные пометки о еде прямо на телефоне",
                es: "Indicaciones de comida guardadas en local",
                ko: "기기에 저장된 식사 주의사항 안내",
                de: "Klare Essenshinweise auf deinem Handy gespeichert"
            )
        case .antiScamGuide:
            LioTripLocaleCopy.pick(
                language,
                en: "Polite refusal cards & local help",
                zh: "礼貌拒绝卡片与本地求助信息",
                fr: "Refus polis et contacts utiles locaux",
                ja: "丁寧な断りカードと現地の相談先",
                ru: "Вежливые отказы и полезные контакты",
                es: "Tarjetas para rechazar con calma y ayuda local",
                ko: "정중한 거절 카드와 현지 도움 정보",
                de: "Höfliche Ablehnungskarten & Hilfe vor Ort"
            )
        case .visaStay240h:
            LioTripLocaleCopy.pick(
                language,
                en: "Check days left conservatively",
                zh: "按保守口径查看剩余可停留天数",
                fr: "Vérifiez prudemment les jours restants",
                ja: "残りの滞在日数を保守的に確認",
                ru: "Консервативный подсчёт оставшихся дней",
                es: "Revisa los días restantes con margen",
                ko: "남은 체류 일수를 보수적으로 확인",
                de: "Verbleibende Tage mit Sicherheitsmarge prüfen"
            )
        case .offlineMetroMap:
            LioTripLocaleCopy.pick(
                language,
                en: "Browse lines & transfers with zero data",
                zh: "无需流量即可浏览线路与换乘",
                fr: "Lignes et correspondances sans données",
                ja: "通信なしで路線と乗換を確認",
                ru: "Линии и пересадки без мобильного интернета",
                es: "Consulta líneas y transbordos sin datos",
                ko: "데이터 없이 노선과 환승을 확인",
                de: "Linien und Umstiege ohne mobile Daten ansehen"
            )
        }
    }
}

/// Five friendly, recoverable states presented to travelers instead of raw HTTP or backend errors.
public enum LioRecoveryState: Equatable, Hashable, Sendable {
    case offline
    case rateLimited(retryAfterSeconds: Int)
    case freeQuotaExhausted
    case serviceDegraded
    case budgetPaused

    public static let sampleCases: [LioRecoveryState] = [
        .offline,
        .rateLimited(retryAfterSeconds: LioRecoveryTiming.defaultRateLimitSeconds),
        .freeQuotaExhausted,
        .serviceDegraded,
        .budgetPaused
    ]

    /// Classifies raw transport or service outcomes into a traveler-safe recovery state.
    /// Raw codes stay strictly internal to this mapper and never appear in user-facing copy.
    public static func classify(
        httpStatus: Int?,
        errorCode: String? = nil,
        retryAfterHeader: String? = nil,
        isOffline: Bool = false
    ) -> LioRecoveryState? {
        if isOffline { return .offline }
        let normalizedCode = errorCode?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if normalizedCode == "service_budget_paused" {
            return .budgetPaused
        }
        if normalizedCode == "free_daily_quota_exceeded"
            || normalizedCode == "free_quota_exhausted"
            || normalizedCode == "quota_exhausted" {
            return .freeQuotaExhausted
        }
        if httpStatus == 429 || normalizedCode == "free_rpm_limit_exceeded" {
            let parsed = LioRecoveryTiming.parseRetryAfterHeader(retryAfterHeader)
            return .rateLimited(retryAfterSeconds: LioRecoveryTiming.clampedRetryAfterSeconds(parsed))
        }
        if let httpStatus, (500...599).contains(httpStatus) {
            return .serviceDegraded
        }
        return nil
    }

    public func descriptor(for language: LioLanguage) -> LioRecoveryDescriptor {
        LioRecoveryDescriptor(state: self, defaultLanguage: language)
    }
}

/// Traveler-safe presentation descriptor for a `LioRecoveryState`.
public struct LioRecoveryDescriptor: Equatable, Hashable, Sendable {
    public let state: LioRecoveryState
    public let defaultLanguage: LioLanguage

    public init(state: LioRecoveryState, defaultLanguage: LioLanguage = .english) {
        self.state = state
        self.defaultLanguage = defaultLanguage
    }

    public var symbol: String {
        switch state {
        case .offline: "wifi.slash"
        case .rateLimited: "clock.arrow.circlepath"
        case .freeQuotaExhausted: "sparkles"
        case .serviceDegraded: "cloud.drizzle.fill"
        case .budgetPaused: "pause.circle.fill"
        }
    }

    public var accentRole: LioRecoveryAccentRole {
        switch state {
        case .offline: .porcelain
        case .rateLimited: .gold
        case .freeQuotaExhausted: .jade
        case .serviceDegraded: .porcelain
        case .budgetPaused: .vermilion
        }
    }

    public var showsCountdown: Bool {
        if case .rateLimited = state { return true }
        return false
    }

    public var initialCountdownSeconds: Int {
        switch state {
        case .rateLimited(let seconds):
            LioRecoveryTiming.clampedRetryAfterSeconds(seconds)
        case .offline, .freeQuotaExhausted, .serviceDegraded, .budgetPaused:
            0
        }
    }

    /// Always surfaces the four core offline safety tools so travelers are never stranded.
    public var recommendedOfflineTools: [LioOfflineFallbackTool] {
        switch state {
        case .offline, .budgetPaused:
            [.driverCard, .allergyCard, .antiScamGuide, .visaStay240h, .offlineMetroMap]
        case .rateLimited, .freeQuotaExhausted, .serviceDegraded:
            [.driverCard, .allergyCard, .antiScamGuide, .visaStay240h]
        }
    }

    public func retryAllowed(remainingSeconds: Int) -> Bool {
        guard showsCountdown else { return true }
        return max(0, remainingSeconds) == 0
    }

    public func badge(for language: LioLanguage) -> String {
        switch state {
        case .offline:
            LioTripLocaleCopy.pick(
                language,
                en: "No connection",
                zh: "当前离线",
                fr: "Hors ligne",
                ja: "オフライン",
                ru: "Нет связи",
                es: "Sin conexión",
                ko: "오프라인",
                de: "Offline"
            )
        case .rateLimited:
            LioTripLocaleCopy.pick(
                language,
                en: "Short pause",
                zh: "请稍候片刻",
                fr: "Courte pause",
                ja: "少し休憩中",
                ru: "Короткая пауза",
                es: "Breve pausa",
                ko: "잠시 쉬는 중",
                de: "Kurze Pause"
            )
        case .freeQuotaExhausted:
            LioTripLocaleCopy.pick(
                language,
                en: "Today’s free replies used",
                zh: "今日免费次数已用完",
                fr: "Crédits gratuits utilisés",
                ja: "本日の無料分を利用済み",
                ru: "Бесплатный лимит исчерпан",
                es: "Consultas gratuitas usadas",
                ko: "오늘 무료 횟수 소진",
                de: "Heutiges Freikontingent aufgebraucht"
            )
        case .serviceDegraded:
            LioTripLocaleCopy.pick(
                language,
                en: "Service busy",
                zh: "服务繁忙中",
                fr: "Service très sollicité",
                ja: "ただいま混雑中",
                ru: "Сервис перегружен",
                es: "Servicio muy ocupado",
                ko: "서비스가 붐비고 있어요",
                de: "Dienst stark ausgelastet"
            )
        case .budgetPaused:
            LioTripLocaleCopy.pick(
                language,
                en: "Temporarily paused",
                zh: "暂时休息中",
                fr: "En pause temporaire",
                ja: "一時お休み中",
                ru: "Временная пауза",
                es: "En pausa temporal",
                ko: "잠시 중단 중",
                de: "Vorübergehend pausiert"
            )
        }
    }

    public func title(for language: LioLanguage) -> String {
        switch state {
        case .offline:
            LioTripLocaleCopy.pick(
                language,
                en: "You’re offline — your travel kit is ready",
                zh: "暂时没连上网，随身工具照样能用",
                fr: "Hors ligne : vos outils essentiels restent prêts",
                ja: "オフラインですが、必須ツールはすぐ使えます",
                ru: "Связи нет, но главные инструменты под рукой",
                es: "Sin conexión, pero tu kit de viaje sigue listo",
                ko: "오프라인이지만 필수 여행 도구는 그대로 쓸 수 있어요",
                de: "Du bist offline — dein Reise-Kit ist startklar"
            )
        case .rateLimited:
            LioTripLocaleCopy.pick(
                language,
                en: "Lots of travelers asking right now",
                zh: "提问有点太快啦，稍等几秒再试",
                fr: "Un instant avant votre prochaine question",
                ja: "ただいま質問が集中しています",
                ru: "Подождите немного перед новым запросом",
                es: "Espera un momento antes de volver a preguntar",
                ko: "지금 요청이 많아 잠시 쉬고 있어요",
                de: "Gerade fragen viele Reisende gleichzeitig"
            )
        case .freeQuotaExhausted:
            LioTripLocaleCopy.pick(
                language,
                en: "You’ve used today’s free guide replies",
                zh: "今天的免费问答额度已经用完啦",
                fr: "Vous avez utilisé vos réponses gratuites du jour",
                ja: "本日の無料ガイド枠を使い切りました",
                ru: "Вы использовали сегодняшние бесплатные ответы",
                es: "Has usado las respuestas gratuitas de hoy",
                ko: "오늘의 무료 안내 횟수를 모두 사용했어요",
                de: "Du hast die heutigen kostenlosen Antworten aufgebraucht"
            )
        case .serviceDegraded:
            LioTripLocaleCopy.pick(
                language,
                en: "Lio is taking a quick breather",
                zh: "Lio 正在喘口气，马上回来",
                fr: "Lio reprend son souffle un instant",
                ja: "Lio は少し混み合っています",
                ru: "Lio ненадолго притормозил",
                es: "Lio se toma un breve respiro",
                ko: "Lio가 잠시 숨을 고르고 있어요",
                de: "Lio holt kurz Luft"
            )
        case .budgetPaused:
            LioTripLocaleCopy.pick(
                language,
                en: "Live replies are paused for today",
                zh: "实时问答今天先暂停休息一下",
                fr: "Les réponses en direct sont en pause pour aujourd’hui",
                ja: "リアルタイム案内は本日一時休止中です",
                ru: "Живые ответы временно приостановлены на сегодня",
                es: "Las respuestas en directo están en pausa hoy",
                ko: "실시간 답변은 오늘 잠시 쉬어가고 있어요",
                de: "Live-Antworten sind für heute pausiert"
            )
        }
    }

    public func message(for language: LioLanguage) -> String {
        switch state {
        case .offline:
            LioTripLocaleCopy.pick(
                language,
                en: "Check Wi-Fi or mobile data and tap retry when ready. Your saved drafts and offline cards stay safe on this device.",
                zh: "请检查无线网络或移动数据后重试。你的草稿和离线卡片都安全保存在本机。",
                fr: "Vérifiez votre Wi-Fi ou vos données puis réessayez. Vos brouillons et cartes restent en sécurité sur cet appareil.",
                ja: "Wi-Fi やモバイル通信をご確認のうえ再試行してください。下書きとオフラインカードは端末に安全に残っています。",
                ru: "Проверьте Wi-Fi или мобильную сеть и попробуйте снова. Черновики и карточки остаются на этом устройстве.",
                es: "Comprueba tu Wi-Fi o datos móviles y reintenta. Tus borradores y tarjetas siguen a salvo en este dispositivo.",
                ko: "Wi-Fi나 모바일 데이터를 확인한 뒤 다시 시도해 주세요. 작성한 내용과 오프라인 카드는 기기에 안전하게 남아 있어요.",
                de: "Prüfe WLAN oder mobile Daten und versuche es erneut. Deine Entwürfe und Offline-Karten bleiben sicher auf diesem Gerät."
            )
        case .rateLimited:
            LioTripLocaleCopy.pick(
                language,
                en: "Please wait for the short countdown to finish so Lio can answer smoothly. Your offline safety cards work anytime.",
                zh: "等倒计时结束后就可以继续提问啦。等待期间，所有离线安心卡片都能随时打开。",
                fr: "Patientez pendant ce court décompte pour que Lio puisse répondre tranquillement. Vos cartes hors ligne restent ouvertes.",
                ja: "短いカウントダウンが終わると続けて質問できます。待っている間もオフラインカードはいつでも使えます。",
                ru: "Подождите, пока закончится короткий отсчёт, чтобы Lio ответил без задержек. Офлайн-карточки доступны сразу.",
                es: "Espera a que termine esta breve cuenta para volver a preguntar con fluidez. Tus tarjetas offline siguen disponibles.",
                ko: "짧은 카운트다운이 끝나면 바로 다시 질문할 수 있어요. 기다리는 동안에도 오프라인 카드는 언제든 열 수 있어요.",
                de: "Bitte warte den kurzen Countdown ab, damit Lio reibungslos antworten kann. Deine Offline-Karten funktionieren jederzeit."
            )
        case .freeQuotaExhausted:
            LioTripLocaleCopy.pick(
                language,
                en: "Live answers will refresh on your next allowance window. Meanwhile, all local safety cards and trip guides remain completely free and offline.",
                zh: "实时问答会在下一个周期恢复。在此之前，司机卡、过敏卡、防骗预警和停留倒计时都可以继续免费离线使用。",
                fr: "Les réponses en direct reprendront au prochain renouvellement. En attendant, toutes vos cartes locales restent gratuites et hors ligne.",
                ja: "リアルタイム案内は次回の回復タイミングで再開します。それまでの間も、端末に保存された安心カードは無料でずっと使えます。",
                ru: "Живые ответы снова станут доступны в следующем периоде. Пока что все локальные карточки полностью бесплатны и работают офлайн.",
                es: "Las respuestas en directo volverán en el próximo periodo. Mientras tanto, todas tus tarjetas locales siguen gratis y sin conexión.",
                ko: "실시간 답변은 다음 충전 시점에 다시 열려요. 그동안에도 기기에 저장된 안전 카드는 무료로 계속 사용할 수 있어요.",
                de: "Live-Antworten werden im nächsten Zeitraum wieder aufgefüllt. Bis dahin bleiben alle lokalen Sicherheitskarten und Guides kostenlos offline nutzbar."
            )
        case .serviceDegraded:
            LioTripLocaleCopy.pick(
                language,
                en: "It’s not your phone’s connection—our guide service is briefly busy. Please retry shortly, or open your offline cards below.",
                zh: "不是你的网络问题，是我们这边暂时有点忙。请稍后再试，或者先打开下方离线工具继续行程。",
                fr: "Votre connexion n’est pas en cause : notre service est momentanément chargé. Réessayez bientôt ou ouvrez vos cartes ci-dessous.",
                ja: "お客様の通信環境の問題ではなく、こちら側が一時的に混み合っています。少し待ってから再試行するか、下のオフラインカードをご利用ください。",
                ru: "Дело не в вашем интернете — наш сервис временно загружен. Попробуйте чуть позже или откройте офлайн-карточки ниже.",
                es: "No es problema de tu conexión: nuestro servicio está momentáneamente ocupado. Reintenta en unos instantes o abre tus tarjetas abajo.",
                ko: "네트워크 문제가 아니라 안내 서비스가 잠시 붐비고 있어요. 잠시 후 다시 시도하거나 아래 오프라인 도구를 열어 보세요.",
                de: "Es liegt nicht an deiner Verbindung — unser Dienst ist kurzzeitig stark ausgelastet. Versuche es gleich erneut oder nutze deine Offline-Karten unten."
            )
        case .budgetPaused:
            LioTripLocaleCopy.pick(
                language,
                en: "To keep service reliable for everyone, live guide replies are briefly paused. Every offline card, safety guide, and metro map still works right here.",
                zh: "为了保障整体服务稳定，实时问答已暂时停用。你依然可以正常使用司机卡、过敏卡、防骗预警、240h 倒计时和离线地铁图。",
                fr: "Pour préserver la fiabilité du service, les réponses en direct sont momentanément suspendues. Vos cartes et plans hors ligne restent disponibles.",
                ja: "サービスの安定を守るため、リアルタイム案内を一時的に止めています。運転手カード・安全ガイド・地下鉄マップは引き続き使えます。",
                ru: "Чтобы сохранить стабильность сервиса, живые ответы временно на паузе. Все карточки, памятки и схемы метро продолжают работать.",
                es: "Para mantener la estabilidad del servicio, las respuestas en directo están en pausa temporal. Tus tarjetas, guías y mapas siguen listos.",
                ko: "안정적인 서비스를 위해 실시간 답변을 잠시 멈춰 두었어요. 기사 카드, 안전 가이드, 지하철 노선도는 지금도 그대로 쓸 수 있어요.",
                de: "Damit der Dienst für alle zuverlässig bleibt, sind Live-Antworten kurz pausiert. Alle Offline-Karten, Sicherheitshinweise und U-Bahn-Pläne funktionieren weiter."
            )
        }
    }

    public func offlineSectionTitle(for language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Keep going offline",
            zh: "离线也能继续用",
            fr: "Continuer hors ligne",
            ja: "オフラインで使える機能",
            ru: "Продолжить без интернета",
            es: "Sigue usando sin conexión",
            ko: "오프라인으로 계속 이용하기",
            de: "Offline weiter nutzen"
        )
    }

    public func retryTitle(for language: LioLanguage, remainingSeconds: Int = 0) -> String {
        let safe = max(0, remainingSeconds)
        if showsCountdown && safe > 0 {
            let clock = LioRecoveryTiming.formattedCountdown(seconds: safe)
            return LioTripLocaleCopy.pick(
                language,
                en: "Try again in \(clock)",
                zh: "\(clock) 后重试",
                fr: "Réessayer dans \(clock)",
                ja: "\(clock) 後に再試行",
                ru: "Повторить через \(clock)",
                es: "Reintentar en \(clock)",
                ko: "\(clock) 후 다시 시도",
                de: "In \(clock) erneut versuchen"
            )
        }
        switch state {
        case .offline, .rateLimited, .serviceDegraded:
            return LioTripLocaleCopy.pick(
                language,
                en: "Try again",
                zh: "再试一次",
                fr: "Réessayer",
                ja: "再試行",
                ru: "Повторить",
                es: "Reintentar",
                ko: "다시 시도",
                de: "Erneut versuchen"
            )
        case .freeQuotaExhausted, .budgetPaused:
            return LioTripLocaleCopy.pick(
                language,
                en: "Check again",
                zh: "重新检查",
                fr: "Vérifier à nouveau",
                ja: "もう一度確認",
                ru: "Проверить снова",
                es: "Comprobar de nuevo",
                ko: "다시 확인",
                de: "Erneut prüfen"
            )
        }
    }
}

// MARK: - Copy Hygiene Guard

/// Shared list of technical tokens and placeholder markers forbidden in traveler-facing copy.
public enum LioColdStartCopySafety {
    public static let forbiddenSubstrings: [String] = [
        "503", "429", "500", "502", "504",
        "service_budget_paused", "free_daily_quota_exceeded", "free_rpm_limit_exceeded",
        "free_quota_exhausted", "quota_exhausted", "rate_limit",
        "traceback", "exception", "openai", "gemini", "deepseek", "supabase",
        "bearer ", "{{", "}}", "%@", "%d", "lorem ipsum", "placeholder"
    ]

    public static let forbiddenWholeWords: [String] = [
        "http", "api", "llm", "json", "stack", "timeout"
    ]

    /// Uppercase placeholder tokens matched case-sensitively so natural Spanish words like "todo" pass.
    public static let forbiddenPlaceholderWords: [String] = [
        "TODO", "FIXME", "TBD"
    ]

    /// Returns any forbidden technical or placeholder tokens found in `text`.
    public static func violations(in text: String) -> [String] {
        let lower = text.lowercased()
        var found: [String] = []
        for token in forbiddenSubstrings where lower.contains(token) {
            found.append(token)
        }
        for word in forbiddenWholeWords {
            let pattern = "\\b\(NSRegularExpression.escapedPattern(for: word))\\b"
            if lower.range(of: pattern, options: .regularExpression) != nil {
                found.append(word)
            }
        }
        for marker in forbiddenPlaceholderWords {
            let pattern = "\\b\(NSRegularExpression.escapedPattern(for: marker))\\b"
            if text.range(of: pattern, options: .regularExpression) != nil {
                found.append(marker)
            }
        }
        return found
    }
}
