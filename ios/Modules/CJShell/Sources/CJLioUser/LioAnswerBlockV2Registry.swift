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

// MARK: - Pure Presentation Copy & Display Helpers (Zero Technical Jargon)

enum LioAnswerBlockV2Copy {
    static func mediaBadge(_ label: LioV4AnswerBlockV2MediaLabel, _ language: LioLanguage) -> String {
        switch label {
        case .illustration:
            return language.text("Illustration", "示意图")
        case .licensedPhoto:
            return language.text("Licensed photo", "授权实景")
        }
    }

    static func placeActionTitle(_ action: LioV4AnswerBlockV2PlaceAction, _ language: LioLanguage) -> String {
        switch action {
        case .focus: return language.text("Details", "查看")
        case .navigate: return language.text("Directions", "导航")
        case .proposeStop: return language.text("Suggest stop", "建议加入")
        case .proposeWish: return language.text("Save to wishlist", "收藏想去")
        case .showDriver: return language.text("Show driver", "给司机看")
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
        language.text("Day \(day)", "第 \(day) 天")
    }

    static func tripDraftTitle(dayCount: Int, _ language: LioLanguage) -> String {
        language.text("\(dayCount)-day itinerary draft", "\(dayCount) 天行程草案")
    }

    static func tripDraftAction(_ language: LioLanguage) -> String {
        language.text("Review plan", "查看方案")
    }

    static func tripDiffTitle(changeCount: Int, _ language: LioLanguage) -> String {
        language.text("\(changeCount) suggested changes", "共 \(changeCount) 处行程调整")
    }

    static func tripDiffAction(_ language: LioLanguage) -> String {
        language.text("Review changes", "查看调整")
    }

    static func segmentPurpose(_ purpose: LioV4AnswerBlockV2SegmentPurpose, _ language: LioLanguage) -> String {
        switch purpose {
        case .visit: return language.text("Visit", "游览")
        case .transfer: return language.text("Transfer", "城际换乘")
        case .rest: return language.text("Rest", "休整")
        case .arrival: return language.text("Arrival", "抵达")
        case .departure: return language.text("Departure", "返程")
        }
    }

    static func widgetTitle(_ widget: LioV4AnswerBlockV2WidgetKind, _ language: LioLanguage) -> String {
        switch widget {
        case .weather: return language.text("Weather", "实时天气")
        case .fx: return language.text("Exchange rate", "参考汇率")
        case .route: return language.text("Route overview", "路线参考")
        case .reminder: return language.text("Reminder", "出行提醒")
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
        case .officialOnly: return language.text("Official channel only", "仅限官方渠道")
        case .source: return language.text("Authoritative source", "权威信息")
        }
    }

    static func linkAction(_ language: LioLanguage) -> String {
        language.text("Review source", "查看来源")
    }

    static func partnerBadge(_ language: LioLanguage) -> String {
        language.text("Partner", "合作方")
    }

    static func commerceCategory(_ category: LioV4AnswerBlockV2CommerceCategory, _ language: LioLanguage) -> String {
        switch category {
        case .hotel: return language.text("Hotel", "酒店")
        case .flight: return language.text("Flight", "机票")
        case .pickup: return language.text("Airport pickup", "接送机")
        case .connectivity: return language.text("Connectivity", "上网服务")
        case .localService: return language.text("Local service", "当地服务")
        }
    }

    static func suitabilityLabel(_ suitability: LioV4AnswerBlockV2Suitability, _ language: LioLanguage) -> String {
        switch suitability {
        case .verified: return language.text("Eligibility confirmed", "接待政策已确认")
        case .unknown: return language.text("Confirm on partner page", "请以合作方页面为准")
        }
    }

    static func sellerCaption(seller: String, mor: String, _ language: LioLanguage) -> String {
        language.text("Provider: \(seller) · Billed by: \(mor)", "服务方：\(seller) · 收款方：\(mor)")
    }

    static func commerceAction(_ language: LioLanguage) -> String {
        language.text("Review partner", "查看合作详情")
    }

    static func observedCaption(_ observedAt: String, _ language: LioLanguage) -> String {
        language.text("Updated \(observedAt)", "更新于 \(observedAt)")
    }

    static func stopsCountCaption(_ count: Int, _ language: LioLanguage) -> String {
        language.text("\(count) stops", "\(count) 站")
    }

    static func toolStripAccessibility(_ language: LioLanguage) -> String {
        language.text("Tools for this reply", "这条回答的工具")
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

    func executableRoute(for entry: LioV4AnswerBlockV2ToolEntry) -> LioRoute? {
        LioAnswerBlockV2ToolRouter.route(for: entry, authorized: authorizedTools)
    }
}
