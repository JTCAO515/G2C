import CJMessageHTTP
import Foundation

// MARK: - 474 Bundled PlaceThumbs Deterministic Registry (Zero Misbinding, Zero External URLs)

/// Deterministic 1:1 offline index binding all 474 `LioPlaces.v1.json` entries and
/// `Resources/PlaceThumbs/<place_id>_thumb.jpg` files to their canonical UUIDv5 `place_ref`
/// and `asset_ref` identifiers (`AnswerBlock.v2`).
///
/// Guarantees:
/// - Zero cross-place misbinding: an `asset_ref` only resolves when its `place_ref` matches
///   the card's `place_ref` and the verified local JPEG exists in `PlaceThumbs/`.
/// - Zero guessed external URLs: missing or unknown assets return `nil` so cards gracefully
///   render the editorial category placeholder.
/// - Zero main-thread directory scans per render: reuses `LioBundledPlaces.places` and
///   `LioPlaceThumbnailResolver.bundledIndex`.
struct LioPlaceThumbAssetRegistry: Sendable {
    struct Entry: Equatable, Sendable {
        let placeID: String
        let placeRef: String
        let assetRef: String
        let creditRef: String
        let jpgFilename: String
        let fileURL: URL
        let place: LioPlace
    }

    static let bundled = LioPlaceThumbAssetRegistry(
        places: LioBundledPlaces.places,
        resolver: .bundled
    )

    let entries: [Entry]
    private let byPlaceID: [String: Entry]
    private let byPlaceRef: [String: Entry]
    private let byAssetRef: [String: Entry]

    init(places: [LioPlace], resolver: LioPlaceThumbnailResolver) {
        var list: [Entry] = []
        var placeIDMap: [String: Entry] = [:]
        var placeRefMap: [String: Entry] = [:]
        var assetRefMap: [String: Entry] = [:]
        var seenJPGs = Set<String>()

        for place in places {
            guard placeIDMap[place.id] == nil,
                  let jpgFilename = LioPlaceThumbnailResolver.bundledFilename(for: place.thumb),
                  jpgFilename == "\(place.id)_thumb.jpg",
                  seenJPGs.insert(jpgFilename).inserted,
                  let url = resolver.url(for: place),
                  url.isFileURL else {
                continue
            }
            let pRef = LioV4AnswerBlockV2Identity.placeRef(forPlaceID: place.id)
            let aRef = LioV4AnswerBlockV2Identity.placeThumbAssetRef(placeID: place.id, jpgFilename: jpgFilename)
            let cRef = LioV4AnswerBlockV2Identity.placeThumbCreditRef(placeID: place.id, label: "illustration")
            let entry = Entry(
                placeID: place.id,
                placeRef: pRef,
                assetRef: aRef,
                creditRef: cRef,
                jpgFilename: jpgFilename,
                fileURL: url,
                place: place
            )
            list.append(entry)
            placeIDMap[place.id] = entry
            placeRefMap[pRef] = entry
            assetRefMap[aRef] = entry
        }

        self.entries = list
        self.byPlaceID = placeIDMap
        self.byPlaceRef = placeRefMap
        self.byAssetRef = assetRefMap
    }

    var count: Int { entries.count }

    func entry(forPlaceID placeID: String) -> Entry? {
        byPlaceID[placeID]
    }

    func entry(forPlaceRef placeRef: String) -> Entry? {
        byPlaceRef[placeRef]
    }

    func entry(forAssetRef assetRef: String) -> Entry? {
        byAssetRef[assetRef]
    }

    /// Resolves a local `file://` thumbnail URL ONLY when `media.assetRef` is a verified bundled asset
    /// belonging to the exact `placeRef` (never misbinds another place's photo, never fabricates a URL).
    func resolvedThumbnailURL(
        for media: LioV4AnswerBlockV2Media,
        placeRef: String
    ) -> URL? {
        guard let entry = byAssetRef[media.assetRef],
              entry.placeRef == placeRef,
              entry.fileURL.isFileURL else {
            return nil
        }
        return entry.fileURL
    }

    /// Resolves the first valid local thumbnail (and its declared media label) for a block's place.
    /// When `place.media` is empty, falls back deterministically to the local `byPlaceRef` index so
    /// all 474 bundled thumbnails still render with zero cross-place misbinding and zero external URLs.
    func primaryMedia(for place: LioV4AnswerBlockV2Place) -> (url: URL, label: LioV4AnswerBlockV2MediaLabel)? {
        for item in place.media {
            if let url = resolvedThumbnailURL(for: item, placeRef: place.placeRef) {
                return (url, item.label)
            }
        }
        if place.media.isEmpty,
           let entry = byPlaceRef[place.placeRef],
           entry.fileURL.isFileURL {
            return (entry.fileURL, .illustration)
        }
        return nil
    }
}

// MARK: - Full Bundled Place Lookup Registry (RT-16: Decoupled from 474-Thumb Table)

/// Full offline index of all bundled `LioPlaces.v1.json` entries (including places without thumbnails)
/// keyed by `place.id` and canonical UUIDv5 `place_ref`. Decouples coordinate and place-metadata lookup
/// from `LioPlaceThumbAssetRegistry` so thumbnail-less places with verified coordinates still resolve
/// cleanly instead of missing coordinates on navigation (RT-16).
struct LioPlaceLookupRegistry: Sendable {
    static let bundled = LioPlaceLookupRegistry(places: LioBundledPlaces.places)

    let places: [LioPlace]
    private let byPlaceID: [String: LioPlace]
    private let byPlaceRef: [String: LioPlace]

    init(places: [LioPlace]) {
        var list: [LioPlace] = []
        var placeIDMap: [String: LioPlace] = [:]
        var placeRefMap: [String: LioPlace] = [:]
        list.reserveCapacity(places.count)

        for place in places {
            guard placeIDMap[place.id] == nil else { continue }
            let pRef = LioV4AnswerBlockV2Identity.placeRef(forPlaceID: place.id)
            list.append(place)
            placeIDMap[place.id] = place
            placeRefMap[pRef] = place
        }

        self.places = list
        self.byPlaceID = placeIDMap
        self.byPlaceRef = placeRefMap
    }

    var count: Int { places.count }

    func place(forPlaceID placeID: String) -> LioPlace? {
        byPlaceID[placeID]
    }

    func place(forPlaceRef placeRef: String) -> LioPlace? {
        byPlaceRef[placeRef]
    }
}

// MARK: - 22-Tool Authorization Matrix & Fail-Closed Router

/// Routes `AnswerBlock.v2` `tool_action_strip` chips strictly across the 22 registered tools in
/// `LioToolRegistry`, enforcing build availability, AI consent, and location consent fail-closed.
enum LioAnswerBlockV2ToolRouter {
    /// Exact 22-tool set aligned 1:1 with `AnswerBlock-v2.schema.json` `$defs.tool`.
    static let registeredTools: [LioV4AnswerBlockV2Tool] = LioV4AnswerBlockV2Tool.allCases

    struct Policy: Equatable, Sendable {
        let requiresAIProcessing: Bool
        let requiresLocationConsent: Bool
        let offlineSafe: Bool
    }

    static func policy(for tool: LioV4AnswerBlockV2Tool) -> Policy {
        switch tool {
        case .translation, .faceToFace, .menuOrder, .scan:
            return Policy(requiresAIProcessing: true, requiresLocationConsent: false, offlineSafe: false)
        case .convenience, .nearby:
            return Policy(requiresAIProcessing: false, requiresLocationConsent: true, offlineSafe: false)
        case .showCards, .metroGuide, .money, .attractionBooking, .paymentGuide,
             .returnHotel, .arrival, .roadbook, .localSupport, .picks:
            return Policy(requiresAIProcessing: false, requiresLocationConsent: false, offlineSafe: true)
        case .taxi, .transport, .hotels, .eatPlay, .currency, .reminders:
            return Policy(requiresAIProcessing: false, requiresLocationConsent: false, offlineSafe: false)
        }
    }

    /// Maps a closed `LioV4AnswerBlockV2Tool` to its registered `LioTool` in `LioToolRegistry`.
    static func lioTool(for tool: LioV4AnswerBlockV2Tool) -> LioTool {
        LioTool(tool.rawValue)
    }

    /// Computes the fail-closed authorized subset of the 22 tools given current build availability & consent.
    static func authorizedTools(
        routable: Set<LioTool>,
        allowsAIProcessing: Bool = true,
        allowsLocation: Bool = true,
        entries: [LioToolEntry] = LioToolRegistry.entries
    ) -> Set<LioV4AnswerBlockV2Tool> {
        let registeredIDs = Set(entries.map(\.tool))
        var allowed = Set<LioV4AnswerBlockV2Tool>()
        for tool in LioV4AnswerBlockV2Tool.allCases {
            let mapped = lioTool(for: tool)
            guard registeredIDs.contains(mapped), routable.contains(mapped) else { continue }
            let toolPolicy = policy(for: tool)
            if toolPolicy.requiresAIProcessing && !allowsAIProcessing { continue }
            if toolPolicy.requiresLocationConsent && !allowsLocation { continue }
            allowed.insert(tool)
        }
        return allowed
    }

    /// Builds an executable `LioRoute` ONLY when `tool` is registered AND present in `authorized`.
    /// Any unregistered or unauthorized tool returns `nil` (fail-closed).
    static func route(
        for entry: LioV4AnswerBlockV2ToolEntry,
        authorized: Set<LioV4AnswerBlockV2Tool>,
        parameters: [String: String] = [:],
        entries: [LioToolEntry] = LioToolRegistry.entries
    ) -> LioRoute? {
        guard authorized.contains(entry.tool) else { return nil }
        return LioRoute(tool: lioTool(for: entry.tool), parameters: parameters, entries: entries)
    }

    /// Convenience route lookup from raw string ID (used by fail-closed boundary tests).
    static func route(
        rawToolID: String,
        authorized: Set<LioV4AnswerBlockV2Tool>,
        parameters: [String: String] = [:],
        entries: [LioToolEntry] = LioToolRegistry.entries
    ) -> LioRoute? {
        guard let tool = LioV4AnswerBlockV2Tool(rawValue: rawToolID) else { return nil }
        return route(
            for: LioV4AnswerBlockV2ToolEntry(tool: tool, parametersRef: nil),
            authorized: authorized,
            parameters: parameters,
            entries: entries
        )
    }
}

// MARK: - Pure Presentation Copy & Display Helpers (8 Languages, Zero Technical Jargon)

enum LioAnswerBlockV2Copy {
    static func mediaBadge(_ label: LioV4AnswerBlockV2MediaLabel, _ language: LioLanguage) -> String {
        switch label {
        case .illustration:
            return LioTripLocaleCopy.pick(
                language,
                en: "Illustration",
                zh: "示意图",
                fr: "Illustration",
                ja: "イラスト",
                ru: "Иллюстрация",
                es: "Ilustración",
                ko: "일러스트",
                de: "Illustration"
            )
        case .licensedPhoto:
            return LioTripLocaleCopy.pick(
                language,
                en: "Licensed photo",
                zh: "授权实景",
                fr: "Photo sous licence",
                ja: "許諾済み実景写真",
                ru: "Лицензионное фото",
                es: "Foto con licencia",
                ko: "정식 실사 사진",
                de: "Lizenziertes Foto"
            )
        }
    }

    static func placeActionTitle(_ action: LioV4AnswerBlockV2PlaceAction, _ language: LioLanguage) -> String {
        switch action {
        case .focus:
            return LioTripLocaleCopy.pick(
                language,
                en: "Details",
                zh: "查看",
                fr: "Détails",
                ja: "詳細",
                ru: "Подробнее",
                es: "Detalles",
                ko: "상세 보기",
                de: "Details"
            )
        case .navigate:
            return LioTripLocaleCopy.pick(
                language,
                en: "Directions",
                zh: "导航",
                fr: "Itinéraire",
                ja: "ルート案内",
                ru: "Маршрут",
                es: "Cómo llegar",
                ko: "길찾기",
                de: "Route"
            )
        case .proposeStop:
            return LioTripLocaleCopy.pick(
                language,
                en: "Suggest stop",
                zh: "建议加入",
                fr: "Proposer l'étape",
                ja: "予定に追加提案",
                ru: "Предложить точку",
                es: "Sugerir parada",
                ko: "일정 추가 제안",
                de: "Stopp vorschlagen"
            )
        case .proposeWish:
            return LioTripLocaleCopy.pick(
                language,
                en: "Save to wishlist",
                zh: "收藏想去",
                fr: "Enregistrer",
                ja: "行きたいリストへ",
                ru: "В избранное",
                es: "Guardar en favoritos",
                ko: "위시리스트 저장",
                de: "Merken"
            )
        case .showDriver:
            return LioTripLocaleCopy.pick(
                language,
                en: "Show driver",
                zh: "给司机看",
                fr: "Montrer au chauffeur",
                ja: "運転手に見せる",
                ru: "Показать водителю",
                es: "Mostrar al conductor",
                ko: "기사님께 보여주기",
                de: "Fahrer zeigen"
            )
        }
    }

    static func placeActionSymbol(_ action: LioV4AnswerBlockV2PlaceAction) -> String {
        switch action {
        case .focus: return "info.circle"
        case .navigate: return "arrow.triangle.turn.up.right.diamond"
        case .proposeStop: return "calendar.badge.plus"
        case .proposeWish: return "heart"
        case .showDriver: return "person.text.rectangle"
        }
    }

    static func dayLabel(_ day: Int, _ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Day \(day)",
            zh: "第 \(day) 天",
            fr: "Jour \(day)",
            ja: "\(day)日目",
            ru: "День \(day)",
            es: "Día \(day)",
            ko: "\(day)일차",
            de: "Tag \(day)"
        )
    }

    static func tripDraftTitle(dayCount: Int, _ language: LioLanguage) -> String {
        let ruTitle: String = switch LioPluralCategory.integer(dayCount, for: .russian) {
        case .one: "Черновик маршрута на \(dayCount) день"
        case .few: "Черновик маршрута на \(dayCount) дня"
        case .zero, .two, .many, .other: "Черновик маршрута на \(dayCount) дней"
        }
        return LioTripLocaleCopy.pick(
            language,
            en: "\(dayCount)-day itinerary draft",
            zh: "\(dayCount) 天行程草案",
            fr: dayCount == 1 ? "Ébauche d’itinéraire sur 1 jour" : "Ébauche d’itinéraire sur \(dayCount) jours",
            ja: "\(dayCount)日間の旅程案",
            ru: ruTitle,
            es: dayCount == 1 ? "Borrador de itinerario de 1 día" : "Borrador de itinerario de \(dayCount) días",
            ko: "\(dayCount)일 일정 초안",
            de: dayCount == 1 ? "1-Tages-Reiseentwurf" : "\(dayCount)-Tage-Reiseentwurf"
        )
    }

    static func tripDraftAction(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Review plan",
            zh: "查看方案",
            fr: "Voir le plan",
            ja: "プランを確認",
            ru: "Открыть план",
            es: "Revisar plan",
            ko: "일정 검토",
            de: "Plan ansehen"
        )
    }

    static func tripDiffTitle(changeCount: Int, _ language: LioLanguage) -> String {
        let ruTitle: String = switch LioPluralCategory.integer(changeCount, for: .russian) {
        case .one: "\(changeCount) предложенное изменение"
        case .few: "\(changeCount) предложенных изменения"
        case .zero, .two, .many, .other: "\(changeCount) предложенных изменений"
        }
        return LioTripLocaleCopy.pick(
            language,
            en: changeCount == 1 ? "1 suggested change" : "\(changeCount) suggested changes",
            zh: "共 \(changeCount) 处行程调整",
            fr: changeCount == 1 ? "1 ajustement proposé" : "\(changeCount) ajustements proposés",
            ja: "\(changeCount)件の変更案",
            ru: ruTitle,
            es: changeCount == 1 ? "1 cambio sugerido" : "\(changeCount) cambios sugeridos",
            ko: "일정 변경 제안 \(changeCount)건",
            de: changeCount == 1 ? "1 Änderungsvorschlag" : "\(changeCount) Änderungsvorschläge"
        )
    }

    static func tripDiffAction(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Review changes",
            zh: "查看调整",
            fr: "Voir les changements",
            ja: "変更点を確認",
            ru: "Проверить изменения",
            es: "Revisar cambios",
            ko: "변경 사항 검토",
            de: "Änderungen prüfen"
        )
    }

    static func segmentPurpose(_ purpose: LioV4AnswerBlockV2SegmentPurpose, _ language: LioLanguage) -> String {
        switch purpose {
        case .visit:
            return LioTripLocaleCopy.pick(
                language,
                en: "Visit",
                zh: "游览",
                fr: "Visite",
                ja: "観光",
                ru: "Прогулка",
                es: "Visita",
                ko: "관광",
                de: "Besichtigung"
            )
        case .transfer:
            return LioTripLocaleCopy.pick(
                language,
                en: "Transfer",
                zh: "城际换乘",
                fr: "Transfert",
                ja: "都市間移動",
                ru: "Переезд",
                es: "Traslado",
                ko: "도시 간 이동",
                de: "Transfer"
            )
        case .rest:
            return LioTripLocaleCopy.pick(
                language,
                en: "Rest",
                zh: "休整",
                fr: "Repos",
                ja: "休憩",
                ru: "Отдых",
                es: "Descanso",
                ko: "휴식",
                de: "Ruhezeit"
            )
        case .arrival:
            return LioTripLocaleCopy.pick(
                language,
                en: "Arrival",
                zh: "抵达",
                fr: "Arrivée",
                ja: "到着",
                ru: "Прибытие",
                es: "Llegada",
                ko: "도착",
                de: "Ankunft"
            )
        case .departure:
            return LioTripLocaleCopy.pick(
                language,
                en: "Departure",
                zh: "返程",
                fr: "Départ",
                ja: "出発",
                ru: "Выезд",
                es: "Salida",
                ko: "출발",
                de: "Abreise"
            )
        }
    }

    static func widgetTitle(_ widget: LioV4AnswerBlockV2WidgetKind, _ language: LioLanguage) -> String {
        switch widget {
        case .weather:
            return LioTripLocaleCopy.pick(
                language,
                en: "Weather",
                zh: "实时天气",
                fr: "Météo",
                ja: "天気",
                ru: "Погода",
                es: "Clima",
                ko: "날씨",
                de: "Wetter"
            )
        case .fx:
            return LioTripLocaleCopy.pick(
                language,
                en: "Exchange rate",
                zh: "参考汇率",
                fr: "Taux de change",
                ja: "参考為替レート",
                ru: "Курс валют",
                es: "Tipo de cambio",
                ko: "참고 환율",
                de: "Wechselkurs"
            )
        case .route:
            return LioTripLocaleCopy.pick(
                language,
                en: "Route overview",
                zh: "路线参考",
                fr: "Aperçu du trajet",
                ja: "ルート概要",
                ru: "Обзор маршрута",
                es: "Resumen de ruta",
                ko: "경로 안내",
                de: "Routenübersicht"
            )
        case .reminder:
            return LioTripLocaleCopy.pick(
                language,
                en: "Reminder",
                zh: "出行提醒",
                fr: "Rappel",
                ja: "リマインダー",
                ru: "Напоминание",
                es: "Recordatorio",
                ko: "알림",
                de: "Erinnerung"
            )
        }
    }

    static func widgetSymbol(_ widget: LioV4AnswerBlockV2WidgetKind) -> String {
        switch widget {
        case .weather: return "cloud.sun"
        case .fx: return "yensign.circle"
        case .route: return "map"
        case .reminder: return "bell.badge"
        }
    }

    static func linkBadge(_ linkScope: LioV4AnswerBlockV2LinkScope, _ language: LioLanguage) -> String {
        switch linkScope {
        case .officialOnly:
            return LioTripLocaleCopy.pick(
                language,
                en: "Official channel only",
                zh: "仅限官方渠道",
                fr: "Canal officiel uniquement",
                ja: "公式窓口のみ",
                ru: "Только официальный канал",
                es: "Solo canal oficial",
                ko: "공식 채널 전용",
                de: "Nur offizieller Kanal"
            )
        case .source:
            return LioTripLocaleCopy.pick(
                language,
                en: "Authoritative source",
                zh: "权威信息",
                fr: "Source vérifiée",
                ja: "公式情報源",
                ru: "Проверенный источник",
                es: "Fuente oficial",
                ko: "공신력 있는 출처",
                de: "Offizielle Quelle"
            )
        }
    }

    static func linkAction(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Review source",
            zh: "查看来源",
            fr: "Voir la source",
            ja: "出典を確認",
            ru: "Открыть источник",
            es: "Ver fuente",
            ko: "출처 확인",
            de: "Quelle prüfen"
        )
    }

    static func partnerBadge(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Partner",
            zh: "合作方",
            fr: "Partenaire",
            ja: "提携先",
            ru: "Партнёр",
            es: "Socio",
            ko: "제휴사",
            de: "Partner"
        )
    }

    static func commerceCategory(_ category: LioV4AnswerBlockV2CommerceCategory, _ language: LioLanguage) -> String {
        switch category {
        case .hotel:
            return LioTripLocaleCopy.pick(
                language,
                en: "Hotel",
                zh: "酒店",
                fr: "Hôtel",
                ja: "ホテル",
                ru: "Отель",
                es: "Hotel",
                ko: "호텔",
                de: "Hotel"
            )
        case .flight:
            return LioTripLocaleCopy.pick(
                language,
                en: "Flight",
                zh: "机票",
                fr: "Vol",
                ja: "航空券",
                ru: "Авиабилет",
                es: "Vuelo",
                ko: "항공편",
                de: "Flug"
            )
        case .pickup:
            return LioTripLocaleCopy.pick(
                language,
                en: "Airport pickup",
                zh: "接送机",
                fr: "Transfert aéroport",
                ja: "空港送迎",
                ru: "Трансфер из аэропорта",
                es: "Traslado al aeropuerto",
                ko: "공항 픽업",
                de: "Flughafentransfer"
            )
        case .connectivity:
            return LioTripLocaleCopy.pick(
                language,
                en: "Connectivity",
                zh: "上网服务",
                fr: "Connexion mobile",
                ja: "通信・eSIM",
                ru: "Связь и eSIM",
                es: "Conectividad",
                ko: "데이터·eSIM",
                de: "Mobilfunk & eSIM"
            )
        case .localService:
            return LioTripLocaleCopy.pick(
                language,
                en: "Local service",
                zh: "当地服务",
                fr: "Service local",
                ja: "現地サービス",
                ru: "Местный сервис",
                es: "Servicio local",
                ko: "현지 서비스",
                de: "Vor-Ort-Service"
            )
        }
    }

    static func suitabilityLabel(_ suitability: LioV4AnswerBlockV2Suitability, _ language: LioLanguage) -> String {
        switch suitability {
        case .verified:
            return LioTripLocaleCopy.pick(
                language,
                en: "Eligibility confirmed",
                zh: "接待政策已确认",
                fr: "Accueil confirmé",
                ja: "利用条件を確認済み",
                ru: "Условия подтверждены",
                es: "Condiciones confirmadas",
                ko: "이용 조건 확인됨",
                de: "Voraussetzungen bestätigt"
            )
        case .unknown:
            return LioTripLocaleCopy.pick(
                language,
                en: "Confirm on partner page",
                zh: "请以合作方页面为准",
                fr: "À vérifier chez le partenaire",
                ja: "提携先ページでご確認ください",
                ru: "Уточните на странице партнёра",
                es: "Confirmar en la página del socio",
                ko: "제휴사 페이지에서 확인",
                de: "Auf der Partnerseite prüfen"
            )
        }
    }

    static func sellerCaption(seller: String, mor: String, _ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Provider: \(seller) · Billed by: \(mor)",
            zh: "服务方：\(seller) · 收款方：\(mor)",
            fr: "Fournisseur : \(seller) · Facturé par : \(mor)",
            ja: "提供元：\(seller) · 請求元：\(mor)",
            ru: "Поставщик: \(seller) · Получатель платежа: \(mor)",
            es: "Proveedor: \(seller) · Facturado por: \(mor)",
            ko: "제공사: \(seller) · 결제 청구: \(mor)",
            de: "Anbieter: \(seller) · Abrechnung: \(mor)"
        )
    }

    static func commerceAction(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Review partner",
            zh: "查看合作详情",
            fr: "Voir le partenaire",
            ja: "提携先の詳細を見る",
            ru: "Подробнее о партнёре",
            es: "Ver detalles del socio",
            ko: "제휴 상세 보기",
            de: "Partnerdetails ansehen"
        )
    }

    static func observedCaption(_ observedAt: String, _ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Updated \(observedAt)",
            zh: "更新于 \(observedAt)",
            fr: "Mis à jour : \(observedAt)",
            ja: "更新：\(observedAt)",
            ru: "Обновлено: \(observedAt)",
            es: "Actualizado: \(observedAt)",
            ko: "업데이트: \(observedAt)",
            de: "Aktualisiert: \(observedAt)"
        )
    }

    static func stopsCountCaption(_ count: Int, _ language: LioLanguage) -> String {
        let ruStops: String = switch LioPluralCategory.integer(count, for: .russian) {
        case .one: "\(count) остановка"
        case .few: "\(count) остановки"
        case .zero, .two, .many, .other: "\(count) остановок"
        }
        return LioTripLocaleCopy.pick(
            language,
            en: count == 1 ? "1 stop" : "\(count) stops",
            zh: "\(count) 站",
            fr: count == 1 ? "1 étape" : "\(count) étapes",
            ja: "\(count)か所",
            ru: ruStops,
            es: count == 1 ? "1 parada" : "\(count) paradas",
            ko: "\(count)곳",
            de: count == 1 ? "1 Stopp" : "\(count) Stopps"
        )
    }

    static func toolStripAccessibility(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Tools for this reply",
            zh: "这条回答的工具",
            fr: "Outils pour cette réponse",
            ja: "この回答に関連するツール",
            ru: "Инструменты для этого ответа",
            es: "Herramientas para esta respuesta",
            ko: "이 답변의 도구",
            de: "Tools für diese Antwort"
        )
    }
}

// MARK: - AnswerBlock.v2 7-Route Action Resolver (WS3-P1-1)

/// Pure, unit-testable route resolver for all 7 `AnswerBlock.v2` interactive actions in `LioHome`.
enum LioAnswerBlockV2ActionResolver {
    enum PartnerDestination: Equatable, Sendable {
        case toolRoute(LioRoute)
        case openESIMStore
        case unavailable
    }

    /// 1. `.navigate` -> `.taxi` route carrying full coordinates (`lat`, `lng`, `destination`, `destinationEN`, `address`)
    /// resolved from the full `LioPlaceLookupRegistry` (decoupled from the 474-thumbnail table, RT-16).
    /// When coordinates are unavailable, still passes explicit `destination` so `LioToolRegistry` enters address
    /// confirmation instead of silently falling back to the user's saved hotel.
    static func taxiRoute(
        for place: LioV4AnswerBlockV2Place,
        authorized: Set<LioV4AnswerBlockV2Tool>,
        placeRegistry: LioPlaceLookupRegistry = .bundled
    ) -> LioRoute? {
        guard authorized.contains(.taxi) else { return nil }
        var params: [String: String] = ["destination": place.name]
        if let matched = placeRegistry.place(forPlaceRef: place.placeRef) {
            params["destination"] = matched.nameZH
            if !matched.nameEN.isEmpty { params["destinationEN"] = matched.nameEN }
            if let addr = matched.addressZH, !addr.isEmpty { params["address"] = addr }
            if let point = matched.point {
                params["lat"] = String(point.latitude)
                params["lng"] = String(point.longitude)
            }
        }
        return LioAnswerBlockV2ToolRouter.route(
            for: .init(tool: .taxi, parametersRef: nil),
            authorized: authorized,
            parameters: params
        )
    }

    /// 2. `.focus` / fallback `.picks` route preserving city & category parameters instead of opening generic Picks home.
    static func picksRoute(
        for place: LioV4AnswerBlockV2Place,
        authorized: Set<LioV4AnswerBlockV2Tool>,
        placeRegistry: LioPlaceLookupRegistry = .bundled
    ) -> LioRoute? {
        guard authorized.contains(.picks) else { return nil }
        var params: [String: String] = [:]
        if let matched = placeRegistry.place(forPlaceRef: place.placeRef) {
            if let city = matched.city, !city.isEmpty { params["city"] = city }
            switch matched.category {
            case .hotel: params["category"] = "hotels"
            case .food: params["category"] = "food"
            case .attraction, .shopping, .hub, .other: params["category"] = "sights"
            }
        }
        return LioAnswerBlockV2ToolRouter.route(
            for: .init(tool: .picks, parametersRef: nil),
            authorized: authorized,
            parameters: params
        )
    }

    /// 3. `verified_link_card` (`.officialOnly`) -> `.attractionBooking` with resolved `"sight"` rule ID.
    static func officialBookingRoute(
        for card: LioV4AnswerBlockV2VerifiedLinkCardBlock,
        authorized: Set<LioV4AnswerBlockV2Tool>
    ) -> LioRoute? {
        guard card.linkScope == .officialOnly, authorized.contains(.attractionBooking) else { return nil }
        var params: [String: String] = [:]
        if let rule = LioAttractionBookingRule.all.first(where: {
            LioV4AnswerBlockV2Identity.officialVenueTargetRef(venueID: $0.id) == card.targetRef
        }) ?? LioAttractionBookingRule.match(nameZH: card.label, nameEN: card.label) {
            params["sight"] = rule.id
        } else if !card.label.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            params["sight"] = card.label
        }
        return LioAnswerBlockV2ToolRouter.route(
            for: .init(tool: .attractionBooking, parametersRef: nil),
            authorized: authorized,
            parameters: params
        )
    }

    /// 4. `commerce_action_card` -> real partner destination.
    /// Critically: `.connectivity` opens the native eSIM store ONLY when `showsESIM` is true (EX-04 gate,
    /// NEVER `.localSupport` emergency hotlines!), and `.localService` routes to `.eatPlay`/`.picks` (NEVER `.localSupport`!).
    static func partnerDestination(
        for card: LioV4AnswerBlockV2CommerceActionCardBlock,
        authorized: Set<LioV4AnswerBlockV2Tool>,
        showsESIM: Bool = LioAppStoreReleaseFeature.showsESIMToolkitEntry()
    ) -> PartnerDestination {
        switch card.category {
        case .connectivity:
            return showsESIM ? .openESIMStore : .unavailable
        case .hotel:
            if let route = LioAnswerBlockV2ToolRouter.route(
                for: .init(tool: .hotels, parametersRef: nil),
                authorized: authorized
            ) {
                return .toolRoute(route)
            }
            return .unavailable
        case .flight, .pickup:
            if let route = LioAnswerBlockV2ToolRouter.route(
                for: .init(tool: .transport, parametersRef: nil),
                authorized: authorized
            ) {
                return .toolRoute(route)
            }
            return .unavailable
        case .localService:
            if let route = LioAnswerBlockV2ToolRouter.route(
                for: .init(tool: .eatPlay, parametersRef: nil),
                authorized: authorized
            ) ?? LioAnswerBlockV2ToolRouter.route(
                for: .init(tool: .picks, parametersRef: nil),
                authorized: authorized
            ) {
                return .toolRoute(route)
            }
            return .unavailable
        }
    }

    /// 5. Resolves an inline prose entity tap `(label, slot)` back to its matching bundled `LioPlace` in the batch.
    static func entityPlace(
        forLabel label: String,
        slot: LioV4AnswerBlockV2Slot,
        in batch: LioV4AnswerBlockV2Batch,
        placeRegistry: LioPlaceLookupRegistry = .bundled
    ) -> LioPlace? {
        for block in batch.blocks {
            switch block {
            case .placeCard(let card):
                if card.place.slot.itemRef == slot.itemRef || card.place.slot == slot,
                   let place = placeRegistry.place(forPlaceRef: card.place.placeRef) {
                    return place
                }
            case .placeCarousel(let carousel):
                for place in carousel.places {
                    if place.slot.itemRef == slot.itemRef || place.slot == slot,
                       let matched = placeRegistry.place(forPlaceRef: place.placeRef) {
                        return matched
                    }
                }
            default:
                continue
            }
        }
        let cleanLabel = label.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleanLabel.isEmpty else { return nil }
        return placeRegistry.places.first(where: {
            $0.nameZH == cleanLabel || $0.nameEN.caseInsensitiveCompare(cleanLabel) == .orderedSame
        })
    }

    /// 6. Builds a localized concrete stop-proposal prompt for `.proposeStop`.
    static func proposeStopDraft(for place: LioV4AnswerBlockV2Place, language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Please suggest adding \(place.name) to my itinerary.",
            zh: "请建议把「\(place.name)」加入我的行程。",
            fr: "Proposez d'ajouter \(place.name) à mon itinéraire.",
            ja: "「\(place.name)」を旅程に追加する案を提案してください。",
            ru: "Предложите добавить «\(place.name)» в мой маршрут.",
            es: "Sugiere añadir \(place.name) a mi itinerario.",
            ko: "'\(place.name)'을(를) 내 일정에 추가하는 안을 제안해 주세요.",
            de: "Bitte schlage vor, \(place.name) zu meiner Route hinzuzufügen."
        )
    }

    private static let blockedSourceHostSuffixes: [String] = [
        ".localhost", ".local", ".internal", ".localdomain", ".lan",
        ".home.arpa", ".corp", ".invalid", ".example", ".test",
    ]

    private static let blockedSourceExactOrParentDomains: Set<String> = [
        "localhost", "example.com", "example.org", "example.net",
        "bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd",
        "buff.ly", "rb.gy", "shorturl.at", "dwz.cn", "url.cn", "suo.im", "t.cn",
    ]

    private static func isIPv4Literal(_ host: String) -> Bool {
        let parts = host.split(separator: ".", omittingEmptySubsequences: false)
        guard parts.count == 4 else { return false }
        return parts.allSatisfy { part in
            guard !part.isEmpty, part.count <= 3, part.allSatisfy(\.isASCII), part.allSatisfy(\.isNumber),
                  let octet = Int(part) else {
                return false
            }
            return octet >= 0 && octet <= 255
        }
    }

    /// Host safety guard for same-turn server-authorized source citations (RT-15):
    /// allows standard official domains (`.gov.cn`/`.gov.hk`/`.gov.mo`/`.edu.cn`/etc. and server-signed
    /// same-turn official source domains like `www.hongkongairport.com`, `www.mtr.com.hk`, `www.pumch.cn`)
    /// while rejecting reserved/test/internal hosts, raw IP literals, malformed labels, and link shorteners.
    static func isPermittedVerifiedSourceHost(_ rawHost: String) -> Bool {
        let trimmed = rawHost.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return false }
        var components = URLComponents()
        components.scheme = "https"
        components.host = trimmed
        guard let asciiHost = components.url?.host?.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: ".")),
              !asciiHost.isEmpty,
              asciiHost.utf8.allSatisfy({ $0 < 128 }),
              !asciiHost.contains(":"),
              !isIPv4Literal(asciiHost) else {
            return false
        }
        let labels = asciiHost.split(separator: ".", omittingEmptySubsequences: false)
        guard labels.count >= 2 else { return false }
        for label in labels {
            guard !label.isEmpty, !label.hasPrefix("-"), !label.hasSuffix("-"),
                  label.allSatisfy({ ($0 >= "a" && $0 <= "z") || ($0 >= "0" && $0 <= "9") || $0 == "-" }) else {
                return false
            }
        }
        for suffix in blockedSourceHostSuffixes {
            if asciiHost.hasSuffix(suffix) { return false }
        }
        for blocked in blockedSourceExactOrParentDomains {
            if asciiHost == blocked || asciiHost.hasSuffix("." + blocked) {
                return false
            }
        }
        return true
    }

    /// 7. Strictly resolves a `verified_link_card` (`.source`) by exact `targetRef` / `sourceID` match
    /// against same-turn authorized `turnSources` + HTTPS / host safety validation (RT-15).
    /// NEVER falls back to `turnSources.first` or fuzzy title matching; returns `nil` on miss or ambiguity.
    static func verifiedSourceURL(
        for card: LioV4AnswerBlockV2VerifiedLinkCardBlock,
        turnSources: [LioSource]
    ) -> URL? {
        guard card.linkScope == .source else { return nil }
        let targetKey = card.targetRef.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        guard !targetKey.isEmpty else { return nil }

        let matchedSources = turnSources.filter { source in
            let candidates = [source.targetRef, source.sourceID, source.id]
                .compactMap { $0?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() }
                .filter { !$0.isEmpty }
            return candidates.contains(targetKey)
        }
        guard !matchedSources.isEmpty else { return nil }

        var resolvedURLs: [URL] = []
        var normalizedSet = Set<String>()
        for source in matchedSources {
            guard let url = source.url,
                  let normalized = LioExternalLinkGate.normalizedURLString(url),
                  let host = LioExternalLinkGate.normalizedHost(url),
                  isPermittedVerifiedSourceHost(host) else {
                continue
            }
            if normalizedSet.insert(normalized).inserted {
                resolvedURLs.append(url)
            }
        }
        // Fail closed when zero valid official HTTPS URLs match or when conflicting URLs share the same ref.
        guard resolvedURLs.count == 1 else { return nil }
        return resolvedURLs[0]
    }

    /// RT-15: hides/disables `.verifiedLinkCard(linkScope == .source)` blocks whose exact `targetRef`
    /// cannot resolve to a verified same-turn official HTTPS URL, preventing dead or hijacked jump buttons.
    static func filteringUnresolvedSourceCards(
        in batch: LioV4AnswerBlockV2Batch,
        turnSources: [LioSource]
    ) -> LioV4AnswerBlockV2Batch {
        let filtered = batch.blocks.filter { block in
            guard case .verifiedLinkCard(let card) = block, card.linkScope == .source else {
                return true
            }
            return verifiedSourceURL(for: card, turnSources: turnSources) != nil
        }
        guard filtered.count != batch.blocks.count else { return batch }
        let finalBlocks: [LioV4AnswerBlockV2Block]
        if filtered.isEmpty {
            // Preserve a non-interactive prose citation label if every block was an unresolved source card.
            finalBlocks = batch.blocks.compactMap { block in
                guard case .verifiedLinkCard(let card) = block else { return block }
                return .prose(LioV4AnswerBlockV2ProseBlock(
                    blockId: card.blockId,
                    runs: [.text(card.label)]
                ))
            }
        } else {
            finalBlocks = filtered
        }
        return LioV4AnswerBlockV2Batch(
            schema: batch.schema,
            batchId: batch.batchId,
            viewRef: batch.viewRef,
            revision: batch.revision,
            risk: batch.risk,
            release: batch.release,
            blocks: finalBlocks,
            projectionId: batch.projectionId,
            authorityRef: batch.authorityRef
        )
    }
}

// MARK: - RT-17 / EX-04: AnswerBlock.v2 + Legacy ShowCard Coexistence Filter

/// Deduplicates legacy `cards.1` catalog cards against an `AnswerBlock.v2` batch so safety-critical and
/// action cards (`driver`, `allergy_offer`, `ask`, `local_help`, `steps`, `save_phrase_hint`, `shop_assist`)
/// NEVER disappear when `answerBlockV2` is rendered alongside `turn.showCards` (RT-17 / EX-04).
enum LioAnswerBlockV2ShowCardCoexistence {
    static func coexistingShowCards(
        from showCards: [LioCatalogCard],
        with batch: LioV4AnswerBlockV2Batch
    ) -> [LioCatalogCard] {
        let renderable = LioCatalogCard.renderableCards(showCards)
        guard !renderable.isEmpty else { return [] }
        let hasV2VerifiedLinks = batch.blocks.contains { block in
            if case .verifiedLinkCard = block { return true }
            return false
        }
        let hasV2Places = batch.blocks.contains { block in
            switch block {
            case .placeCard, .placeCarousel: return true
            default: return false
            }
        }
        return renderable.filter { card in
            switch card {
            case .driver, .allergyOffer, .ask, .localHelp, .steps, .savePhraseHint, .shopAssist:
                return true
            case .source:
                return !hasV2VerifiedLinks
            case .pickChoice:
                return !hasV2Places
            }
        }
    }
}

/// Pure presentation projection of an `AnswerBlock.v2` batch for UI rendering & unit tests.
struct LioAnswerBlockV2Presentation: Equatable, Sendable {
    let effectiveBatch: LioV4AnswerBlockV2Batch
    let authorizedTools: Set<LioV4AnswerBlockV2Tool>

    init(
        batch: LioV4AnswerBlockV2Batch,
        language: LioLanguage,
        now: Date = Date(),
        routableTools: Set<LioTool>,
        allowsAIProcessing: Bool = true,
        allowsLocation: Bool = true
    ) {
        self.effectiveBatch = batch.degradingExpiredBlocks(at: now, isChinese: language == .chinese)
        self.authorizedTools = LioAnswerBlockV2ToolRouter.authorizedTools(
            routable: routableTools,
            allowsAIProcessing: allowsAIProcessing,
            allowsLocation: allowsLocation
        )
    }

    var blocks: [LioV4AnswerBlockV2Block] { effectiveBatch.blocks }

    func executableRoute(
        for entry: LioV4AnswerBlockV2ToolEntry,
        parameters: [String: String] = [:]
    ) -> LioRoute? {
        LioAnswerBlockV2ToolRouter.route(for: entry, authorized: authorizedTools, parameters: parameters)
    }
}
