import CryptoKit
import Foundation

// MARK: - Build 109 WS-3 Closed `AnswerBlock.v2` Wire Model & Inbound Validator

/// Shared RFC 4122 UUIDv5 identity helpers & ADR-0018 R11 official-exclusive venue registry.
/// Produces byte-for-byte identical lowercase UUIDs to `backend/cj_api/lio_v4/answer_block_v2.py`.
public enum LioV4AnswerBlockV2Identity {
    public static let schemaVersion = "AnswerBlock.v2"
    public static let maxPayloadUTF8Bytes = 262_144
    public static let maxBlocksPerBatch = 24
    public static let expectedPlaceThumbCount = 474
    public static let expectedOfficialExclusiveCount = 42

    private static let placeRefNamespace = UUID(uuidString: "5e3d4c2b-1a0f-4e7d-8c6b-0f1e2d3c4b5a")!
    private static let placeThumbAssetNamespace = UUID(uuidString: "6f4e5d3c-2b1a-4f8e-9d7c-1a2b3c4d5e6f")!
    private static let placeThumbCreditNamespace = UUID(uuidString: "7a5b6c4d-3e2f-4a9b-8c6d-2b3c4d5e6f7a")!
    private static let officialVenueTargetNamespace = UUID(uuidString: "8b6c7d5e-4f3a-4b0c-9d7e-3c4d5e6f7a8b")!
    private static let degradedBlockNamespace = UUID(uuidString: "9c7d8e6f-5a4b-4c1d-8e9f-4d5e6f7a8b9c")!

    /// Exact 42 official-exclusive venue IDs aligned 1:1 with `knowledge/attractions/booking-rules.v1.json`
    /// (`official_only == true && partner_links == false`, RT-14 / ADR-0018 R11).
    public static let officialExclusiveVenueIDs: [String] = [
        "beijing.palace-museum",
        "beijing.national-museum",
        "beijing.mao-mausoleum",
        "beijing.tiananmen-rostrum",
        "beijing.tiananmen-square",
        "beijing.prince-gong-mansion",
        "xian.shaanxi-history-museum",
        "xian.beilin-museum",
        "chengdu.museum",
        "shanghai.museum-east",
        "suzhou.suzhou-museum-main",
        "deyang.sanxingdui-museum",
        "nanjing.nanjing-museum",
        "nanjing.sun-yat-sen-mausoleum",
        "nanjing.nanjing-massacre-memorial",
        "xiamen.gulangyu-ferry",
        "xiamen.xiamen-university",
        "hangzhou.lingyin-feilaifeng",
        "hangzhou.liangzhu-archaeological-ruins",
        "hangzhou.zhejiang-provincial-museum",
        "wuhan.hubei-provincial-museum",
        "changsha.hunan-museum",
        "dunhuang.mogao-caves",
        "lhasa.potala-palace",
        "beijing.lama-temple",
        "shanghai.astronomy-museum",
        "guangzhou.guangdong-museum",
        "zhengzhou.henan-museum",
        "lijiang.jade-dragon-snow-mountain-cableway",
        "chongqing.three-gorges-museum",
        "guangzhou.nanyue-king-museum",
        "guangzhou.chen-clan-ancestral-hall",
        "shenzhen.shenzhen-museum",
        "shenzhen.mocape",
        "chengdu.sichuan-museum",
        "chengdu.wuhou-shrine",
        "hangzhou.china-national-silk-museum",
        "nanjing.presidential-palace",
        "guilin.elephant-trunk-hill",
        "harbin.unit-731-museum",
        "macau.grand-prix-museum",
        "beijing.china-science-technology-museum",
    ]

    /// Canonical place IDs corresponding to the 42 official-exclusive attractions (aligned with `OfficialExclusiveNeutralityGate`).
    public static let officialExclusivePlaceIDs: [String] = [
        "pl_bj_gugong",
        "pl_bj_guojia_bowuguan",
        "pl_bj_maozhuxi_jiniantang",
        "pl_bj_tiananmen",
        "pl_bj_tiananmen_guangchang",
        "pl_bj_gongwangfu",
        "pl_xa_shaanxi_lishi_bowuguan",
        "pl_xa_beilin",
        "pl_cd_chengdu_bowuguan",
        "pl_sh_shangbo_dongguan",
        "pl_su_suzhou_bowuguan",
        "pl_dy_sanxingdui_museum",
        "pl_nj_nanjing_bowuyuan",
        "pl_nj_zhongshanling",
        "pl_nj_nanjing_massacre_memorial",
        "pl_xm_gulangyu",
        "pl_xm_xiamen_w21t_lujiang_ferry",
        "pl_xm_xiamen_university",
        "pl_hz_lingyin_feilaifeng",
        "pl_hz_liangzhu_yizhi",
        "pl_hz_zhejiang_provincial_museum",
        "pl_wh_hubei_provincial_museum",
        "pl_cs_hunan_museum",
        "pl_dh_mogao_caves",
        "pl_ls_potala_palace",
        "pl_bj_yonghe_lama_temple",
        "pl_sh_astronomy_museum",
        "pl_gz_guangdong_bowuguan",
        "pl_zz_henan_museum",
        "pl_lj_jade_dragon_snow_mountain",
        "pl_cq_sanxia_bowuguan",
        "pl_gz_nanyue_wanggong",
        "pl_gz_nanyue_wangmu",
        "pl_gz_chenjiaci",
        "pl_sz_shenzhen_bowuguan",
        "pl_sz_dangdai_yishu_guihua",
        "pl_cd_sichuan_bowuyuan",
        "pl_cd_wuhouci",
        "pl_hz_sichou_bowuguan",
        "pl_nj_zongtongfu",
        "pl_gl_xiangbishan",
        "pl_hrb_unit_731_museum",
        "pl_mo_macao_grand_prix_museum",
        "pl_bj_cstm",
    ]

    /// Palace Museum disambiguation tokens that MUST NOT match non-Beijing museums (Hong Kong / Taipei / Shenyang).
    private static let palaceMuseumSellerTokens: Set<String> = [
        "故宫博物院", "故宫", "紫禁城", "the palace museum", "palace museum", "palacemuseum",
        "forbidden city", "forbiddencity",
    ]

    private static let nonBeijingPalaceMuseumExclusions: [String] = [
        "香港故宫", "香港故宮", "hong kong palace", "hkpm",
        "台北故宫", "台北故宮", "臺北故宮", "taipei palace", "national palace museum",
        "沈阳故宫", "瀋陽故宮", "shenyang imperial palace", "mukden palace",
    ]

    /// Short ASCII acronyms matched only on ASCII word boundaries so they never collide with unrelated words.
    private static let wordBoundedOfficialAcronyms: Set<String> = [
        "xmu", "cstm", "mocape", "mocaup",
    ]

    /// Complete normalized 42-venue alias table aligned 1:1 with `knowledge/attractions/booking-rules.v1.json`
    /// and Python `OfficialExclusiveNeutralityGate` (RT-14 / ADR-0018 R11).
    private static let officialExclusiveSellerTokens: [String] = [
        "故宫博物院", "the palace museum", "故宫", "紫禁城", "palace museum", "forbidden city",
        "palacemuseum", "forbiddencity",
        "中国国家博物馆", "national museum of china", "国家博物馆", "国博", "national museum",
        "毛主席纪念堂", "chairman mao memorial hall", "chairman mao memorial",
        "mao mausoleum", "chairman mao mausoleum", "mausoleum of mao zedong",
        "天安门城楼", "tian'anmen rostrum", "tiananmen rostrum", "tiananmen gate tower", "tian'anmen gate tower",
        "天安门广场", "tian'anmen square", "tiananmen square", "天安门", "tiananmen", "tian'anmen",
        "恭王府博物馆", "prince gong's mansion", "恭王府", "prince gong mansion",
        "prince kung's mansion", "prince gong's mansion museum", "prince kung's palace museum",
        "陕西历史博物馆", "shaanxi history museum", "陕历博", "陕西历史博物馆本馆",
        "西安碑林博物馆", "xi'an beilin museum", "碑林", "西安碑林", "碑林博物馆",
        "beilin museum", "forest of stone steles", "forest of steles",
        "成都博物馆", "chengdu museum", "成博",
        "上海博物馆东馆", "shanghai museum east", "上博东馆",
        "苏州博物馆本馆", "suzhou museum (main branch)", "苏博本馆", "苏州博物馆", "suzhou museum", "i.m. pei museum",
        "三星堆博物馆", "sanxingdui museum", "三星堆", "广汉三星堆博物馆", "sanxingdui",
        "南京博物院", "nanjing museum", "南博",
        "南京中山陵", "sun yat-sen mausoleum", "中山陵", "中山陵陵寝",
        "侵华日军南京大屠杀遇难同胞纪念馆", "memorial hall of the victims in nanjing massacre",
        "南京大屠杀遇难同胞纪念馆", "江东门纪念馆", "nanjing massacre memorial",
        "鼓浪屿轮渡游客航线(厦门轮渡有限公司)", "gulangyu island official tourist ferry (xiamen ferry)",
        "鼓浪屿轮渡", "鼓浪屿船票", "厦门轮渡", "屿见厦门轮渡", "gulangyu ferry", "kulangsu ferry",
        "厦门大学思明校区", "xiamen university (siming campus)", "厦大", "厦门大学", "xiamen university", "xmu",
        "杭州灵隐飞来峰景区(含灵隐寺)", "lingyin temple & feilai peak scenic area",
        "灵隐寺", "飞来峰", "灵隐飞来峰景区", "lingyin temple",
        "良渚古城遗址公园", "archaeological ruins of liangzhu city", "良渚遗址公园", "良渚古城", "liangzhu ruins",
        "浙江省博物馆之江馆区", "zhejiang provincial museum (zhijiang branch)",
        "浙博之江馆", "浙江省博物馆", "zhejiang museum",
        "湖北省博物馆", "hubei provincial museum", "鄂博", "湖北省博", "hubei museum",
        "湖南博物院", "hunan museum", "湖南省博物馆", "湘博", "马王堆博物馆", "hunan provincial museum",
        "敦煌莫高窟", "mogao caves (dunhuang)", "莫高窟", "千佛洞", "mogao grottoes", "mogao caves",
        "拉萨布达拉宫", "potala palace", "布达拉宫",
        "北京雍和宫", "lama temple (yonghegong)", "雍和宫", "yonghe temple", "lama temple",
        "上海天文馆", "shanghai astronomy museum", "上海科技馆分馆天文馆", "临港天文馆", "shanghai planetarium",
        "广东省博物馆", "guangdong museum", "粤博", "广东博物馆", "guangdong provincial museum",
        "河南博物院", "henan museum", "豫博", "河南省博物馆", "henan provincial museum",
        "丽江玉龙雪山冰川公园大索道", "jade dragon snow mountain glacier park cableway",
        "玉龙雪山大索道", "冰川公园索道", "yulong snow mountain cableway",
        "重庆中国三峡博物馆", "chongqing china three gorges museum", "三峡博物馆", "重庆博物馆", "three gorges museum",
        "南越王博物院", "nanyue king museum", "南越王博物院(王墓展区)", "南越王博物院(王宫展区)",
        "南越王博物馆", "nanyue king museum (tomb exhibition area)", "nanyue king museum (palace exhibition area)",
        "陈家祠", "chen clan ancestral hall", "广东民间工艺博物馆", "陈家祠堂",
        "guangdong folk arts museum", "chen clan academy",
        "深圳博物馆", "shenzhen museum", "深圳博物馆(金田路馆·历史民俗)", "深圳博物馆历史民俗馆",
        "shenzhen museum (jintian road branch · history and folk culture)",
        "深圳市当代艺术与城市规划馆", "shenzhen museum of contemporary art and urban planning",
        "深圳两馆", "深圳当代艺术与城市规划馆", "mocape", "mocaup",
        "四川博物院", "sichuan museum", "川博", "sichuan provincial museum",
        "成都武侯祠博物馆", "wuhou shrine museum", "武侯祠", "成都武侯祠", "wuhou temple", "temple of marquis wu",
        "中国丝绸博物馆", "china national silk museum", "国丝馆", "丝绸博物馆",
        "南京总统府景区", "presidential palace, nanjing", "南京总统府", "总统府", "nanjing presidential palace",
        "象鼻山", "elephant trunk hill", "象鼻山景区", "象山公园", "elephant trunk hill scenic area",
        "侵华日军第七三一部队罪证陈列馆", "exhibition hall of evidences of crime committed by unit 731",
        "731陈列馆", "731罪证陈列馆", "侵华日军第731部队罪证陈列馆", "unit 731 museum",
        "澳门大赛车博物馆", "macao grand prix museum", "大赛车博物馆", "macau grand prix museum",
        "中国科学技术馆", "china science and technology museum", "中国科技馆", "北京科技馆", "cstm",
    ]

    public static let officialExclusiveTargetRefs: Set<String> = {
        var refs = Set<String>()
        for venueID in officialExclusiveVenueIDs {
            refs.insert(officialVenueTargetRef(venueID: venueID))
        }
        for placeID in officialExclusivePlaceIDs {
            refs.insert(placeRef(forPlaceID: placeID))
        }
        return refs
    }()

    public static func uuidV5(namespace: UUID, name: String) -> String {
        var ns = namespace.uuid
        var input = withUnsafeBytes(of: &ns) { Data($0) }
        input.append(contentsOf: name.utf8)
        let digest = Array(Insecure.SHA1.hash(data: input))
        var bytes = Array(digest.prefix(16))
        bytes[6] = (bytes[6] & 0x0F) | 0x50
        bytes[8] = (bytes[8] & 0x3F) | 0x80
        return String(
            format: "%02x%02x%02x%02x-%02x%02x-%02x%02x-%02x%02x-%02x%02x%02x%02x%02x%02x",
            bytes[0], bytes[1], bytes[2], bytes[3],
            bytes[4], bytes[5],
            bytes[6], bytes[7],
            bytes[8], bytes[9],
            bytes[10], bytes[11], bytes[12], bytes[13], bytes[14], bytes[15]
        )
    }

    public static func placeRef(forPlaceID placeID: String) -> String {
        uuidV5(namespace: placeRefNamespace, name: "g2c:place:\(placeID)")
    }

    public static func placeThumbAssetRef(placeID: String, jpgFilename: String) -> String {
        uuidV5(namespace: placeThumbAssetNamespace, name: "g2c:place_thumb:\(placeID):\(jpgFilename)")
    }

    public static func placeThumbCreditRef(placeID: String, label: String = "illustration") -> String {
        uuidV5(namespace: placeThumbCreditNamespace, name: "g2c:place_thumb_credit:\(placeID):\(label)")
    }

    public static func officialVenueTargetRef(venueID: String) -> String {
        uuidV5(namespace: officialVenueTargetNamespace, name: "g2c:official_venue:\(venueID)")
    }

    static func degradedBlockID(originalID: String, index: Int) -> String {
        uuidV5(namespace: degradedBlockNamespace, name: "expired:\(originalID):\(index)")
    }

    private static func normalizeForOfficialExclusiveMatch(_ text: String) -> String {
        let nfkc = text.precomposedStringWithCompatibilityMapping
        var folded = String()
        folded.reserveCapacity(nfkc.count)
        for scalar in nfkc.unicodeScalars {
            switch scalar.value {
            case 0x2018, 0x2019, 0x02BC, 0xFF07, 0x0060:
                folded.append("'")
            default:
                folded.unicodeScalars.append(scalar)
            }
        }
        return folded
            .components(separatedBy: .whitespacesAndNewlines)
            .filter { !$0.isEmpty }
            .joined(separator: " ")
            .lowercased()
    }

    private static func containsWordBounded(_ token: String, in haystack: String) -> Bool {
        var searchStart = haystack.startIndex
        while let range = haystack.range(of: token, range: searchStart..<haystack.endIndex) {
            let leftOK: Bool = {
                guard range.lowerBound > haystack.startIndex else { return true }
                let prev = haystack[haystack.index(before: range.lowerBound)]
                return !(prev.isASCII && (prev.isLetter || prev.isNumber))
            }()
            let rightOK: Bool = {
                guard range.upperBound < haystack.endIndex else { return true }
                let next = haystack[range.upperBound]
                return !(next.isASCII && (next.isLetter || next.isNumber))
            }()
            if leftOK && rightOK { return true }
            searchStart = range.upperBound
        }
        return false
    }

    public static func isOfficialExclusiveTarget(targetRef: String, seller: String, mor: String) -> Bool {
        if officialExclusiveTargetRefs.contains(targetRef) {
            return true
        }
        let haystack = normalizeForOfficialExclusiveMatch("\(seller) \(mor)")
        let isNonBeijingPalace = nonBeijingPalaceMuseumExclusions.contains { haystack.contains($0) }
        for token in officialExclusiveSellerTokens {
            if isNonBeijingPalace && palaceMuseumSellerTokens.contains(token) {
                continue
            }
            if wordBoundedOfficialAcronyms.contains(token) {
                if containsWordBounded(token, in: haystack) { return true }
            } else if haystack.contains(token) {
                return true
            }
        }
        return false
    }
}

// MARK: - Canonical Validation Errors

public enum LioV4AnswerBlockV2ErrorCode: String, Equatable, Hashable, Sendable {
    case payloadTooLarge = "payload_too_large"
    case rawURL = "raw_url"
    case invalidControlOrBiDi = "invalid_control_or_bidi"
    case invalidUUID = "invalid_uuid"
    case invalidType = "invalid_type"
    case progressiveWriteAction = "progressive_write_action"
    case duplicateBlockID = "duplicate_block_id"
    case duplicateSlot = "duplicate_slot"
    case slotOrderInvalid = "slot_order_invalid"
    case mixedListID = "mixed_list_id"
    case invalidDaySequence = "invalid_day_sequence"
    case expiredWidget = "expired_widget"
    case expiredCommerceOffer = "expired_commerce_offer"
    case expiredBlock = "expired_block"
    case invalidTimeWindow = "invalid_time_window"
    case unregisteredTool = "unregistered_tool"
    case toolUnauthorized = "tool_unauthorized"
    case officialExclusiveCommerceForbidden = "official_exclusive_commerce_forbidden"
    case additionalProperty = "additional_property"
    case schemaViolation = "schema_violation"
}

public struct LioV4AnswerBlockV2ValidationError: Error, Equatable, Hashable, Sendable, CustomStringConvertible {
    public let code: LioV4AnswerBlockV2ErrorCode
    public let path: String
    public let message: String

    public init(code: LioV4AnswerBlockV2ErrorCode, path: String = "$", message: String) {
        self.code = code
        self.path = path
        self.message = message
    }

    public var description: String {
        "[\(code.rawValue)] \(path): \(message)"
    }
}

// MARK: - Closed Schema Types (All 9 Block Kinds + All 22 Registered Tools)

public enum LioV4AnswerBlockV2Risk: String, CaseIterable, Equatable, Hashable, Codable, Sendable {
    case r0 = "R0"
    case r1 = "R1"
    case r2 = "R2"
    case r3 = "R3"

    public var isProgressiveAllowed: Bool {
        self == .r0 || self == .r1
    }
}

public enum LioV4AnswerBlockV2Release: String, CaseIterable, Equatable, Hashable, Codable, Sendable {
    case progressive
    case verifiedBatch = "verified_batch"
}

/// Closed 22-tool enum byte-for-byte aligned with `AnswerBlock-v2.schema.json` `$defs.tool` & `LioToolRegistry`.
public enum LioV4AnswerBlockV2Tool: String, CaseIterable, Equatable, Hashable, Codable, Sendable {
    case showCards = "show-cards"
    case translation = "translation"
    case faceToFace = "face-to-face"
    case taxi = "taxi"
    case metroGuide = "metro-guide"
    case transport = "transport"
    case hotels = "hotels"
    case eatPlay = "eat-play"
    case convenience = "convenience"
    case money = "money"
    case nearby = "nearby"
    case attractionBooking = "attraction-booking"
    case menuOrder = "menu-order"
    case paymentGuide = "payment-guide"
    case currency = "currency"
    case returnHotel = "return-hotel"
    case arrival = "arrival"
    case reminders = "reminders"
    case roadbook = "roadbook"
    case localSupport = "local-support"
    case scan = "scan"
    case picks = "picks"
}

public struct LioV4AnswerBlockV2Slot: Equatable, Hashable, Sendable {
    public let listId: String
    public let ordinal: Int
    public let itemRef: String

    public init(listId: String, ordinal: Int, itemRef: String) {
        self.listId = listId
        self.ordinal = ordinal
        self.itemRef = itemRef
    }
}

public enum LioV4AnswerBlockV2Run: Equatable, Hashable, Sendable {
    case text(String)
    case entity(label: String, slot: LioV4AnswerBlockV2Slot)
    case cite(label: String, evidenceRef: String)
}

public enum LioV4AnswerBlockV2MediaLabel: String, CaseIterable, Equatable, Hashable, Sendable {
    case illustration
    case licensedPhoto = "licensed_photo"
}

public struct LioV4AnswerBlockV2Media: Equatable, Hashable, Sendable {
    public let creditRef: String
    public let label: LioV4AnswerBlockV2MediaLabel
    public let assetRef: String

    public init(creditRef: String, label: LioV4AnswerBlockV2MediaLabel, assetRef: String) {
        self.creditRef = creditRef
        self.label = label
        self.assetRef = assetRef
    }
}

public enum LioV4AnswerBlockV2PlaceAction: String, CaseIterable, Equatable, Hashable, Sendable {
    case proposeStop = "propose_stop"
    case proposeWish = "propose_wish"
    case showDriver = "show_driver"
    case navigate = "navigate"
    case focus = "focus"

    public var isReadOnly: Bool {
        self == .focus || self == .navigate
    }
}

public struct LioV4AnswerBlockV2Place: Equatable, Hashable, Sendable {
    public let slot: LioV4AnswerBlockV2Slot
    public let placeRef: String
    public let name: String
    public let areaLabel: String
    public let media: [LioV4AnswerBlockV2Media]
    public let actions: [LioV4AnswerBlockV2PlaceAction]

    public init(
        slot: LioV4AnswerBlockV2Slot,
        placeRef: String,
        name: String,
        areaLabel: String,
        media: [LioV4AnswerBlockV2Media],
        actions: [LioV4AnswerBlockV2PlaceAction]
    ) {
        self.slot = slot
        self.placeRef = placeRef
        self.name = name
        self.areaLabel = areaLabel
        self.media = media
        self.actions = actions
    }
}

public enum LioV4AnswerBlockV2SegmentPurpose: String, CaseIterable, Equatable, Hashable, Sendable {
    case visit
    case transfer
    case rest
    case arrival
    case departure
}

public struct LioV4AnswerBlockV2DaySegment: Equatable, Hashable, Sendable {
    public let legRef: String
    public let cityKey: String
    public let cityLabel: String
    public let stops: [LioV4AnswerBlockV2Slot]
    public let purpose: LioV4AnswerBlockV2SegmentPurpose

    public init(
        legRef: String,
        cityKey: String,
        cityLabel: String,
        stops: [LioV4AnswerBlockV2Slot],
        purpose: LioV4AnswerBlockV2SegmentPurpose
    ) {
        self.legRef = legRef
        self.cityKey = cityKey
        self.cityLabel = cityLabel
        self.stops = stops
        self.purpose = purpose
    }
}

public struct LioV4AnswerBlockV2Day: Equatable, Hashable, Sendable {
    public let day: Int
    public let segments: [LioV4AnswerBlockV2DaySegment]

    public init(day: Int, segments: [LioV4AnswerBlockV2DaySegment]) {
        self.day = day
        self.segments = segments
    }
}

public struct LioV4AnswerBlockV2ToolEntry: Equatable, Hashable, Sendable {
    public let tool: LioV4AnswerBlockV2Tool
    public let parametersRef: String?

    public init(tool: LioV4AnswerBlockV2Tool, parametersRef: String?) {
        self.tool = tool
        self.parametersRef = parametersRef
    }
}

public enum LioV4AnswerBlockV2WidgetKind: String, CaseIterable, Equatable, Hashable, Sendable {
    case weather
    case fx
    case route
    case reminder
}

public enum LioV4AnswerBlockV2LinkScope: String, CaseIterable, Equatable, Hashable, Sendable {
    case officialOnly = "official_only"
    case source
}

public enum LioV4AnswerBlockV2CommerceCategory: String, CaseIterable, Equatable, Hashable, Sendable {
    case hotel
    case flight
    case pickup
    case connectivity
    case localService = "local_service"
}

public enum LioV4AnswerBlockV2Suitability: String, CaseIterable, Equatable, Hashable, Sendable {
    case verified
    case unknown
}

public struct LioV4AnswerBlockV2ProseBlock: Equatable, Hashable, Sendable {
    public let blockId: String
    public let runs: [LioV4AnswerBlockV2Run]

    public init(blockId: String, runs: [LioV4AnswerBlockV2Run]) {
        self.blockId = blockId
        self.runs = runs
    }

    public var plainText: String {
        runs.map { run in
            switch run {
            case .text(let s): return s
            case .entity(let label, _): return label
            case .cite(let label, _): return "[\(label)]"
            }
        }.joined()
    }
}

public struct LioV4AnswerBlockV2PlaceCardBlock: Equatable, Hashable, Sendable {
    public let blockId: String
    public let place: LioV4AnswerBlockV2Place

    public init(blockId: String, place: LioV4AnswerBlockV2Place) {
        self.blockId = blockId
        self.place = place
    }
}

public struct LioV4AnswerBlockV2PlaceCarouselBlock: Equatable, Hashable, Sendable {
    public let blockId: String
    public let places: [LioV4AnswerBlockV2Place]

    public init(blockId: String, places: [LioV4AnswerBlockV2Place]) {
        self.blockId = blockId
        self.places = places
    }
}

public struct LioV4AnswerBlockV2TripDraftCardBlock: Equatable, Hashable, Sendable {
    public let blockId: String
    public let draftRef: String
    public let planRevision: Int
    public let days: [LioV4AnswerBlockV2Day]
    public let action: String
    public let dayCount: Int
    public let verifiedPlanRef: String
    public let transferRefs: [String]

    public init(
        blockId: String,
        draftRef: String,
        planRevision: Int,
        days: [LioV4AnswerBlockV2Day],
        action: String = "review_draft",
        dayCount: Int,
        verifiedPlanRef: String,
        transferRefs: [String]
    ) {
        self.blockId = blockId
        self.draftRef = draftRef
        self.planRevision = planRevision
        self.days = days
        self.action = action
        self.dayCount = dayCount
        self.verifiedPlanRef = verifiedPlanRef
        self.transferRefs = transferRefs
    }
}

public struct LioV4AnswerBlockV2TripDiffCardBlock: Equatable, Hashable, Sendable {
    public let blockId: String
    public let proposalRef: String
    public let expiresAt: String
    public let expiresAtDate: Date
    public let changeCount: Int
    public let action: String
    public let journeyRef: String
    public let readSetRef: String
    public let diffVersion: String

    public init(
        blockId: String,
        proposalRef: String,
        expiresAt: String,
        expiresAtDate: Date,
        changeCount: Int,
        action: String = "review_diff",
        journeyRef: String,
        readSetRef: String,
        diffVersion: String = "journey-diff.2"
    ) {
        self.blockId = blockId
        self.proposalRef = proposalRef
        self.expiresAt = expiresAt
        self.expiresAtDate = expiresAtDate
        self.changeCount = changeCount
        self.action = action
        self.journeyRef = journeyRef
        self.readSetRef = readSetRef
        self.diffVersion = diffVersion
    }
}

public struct LioV4AnswerBlockV2ToolActionStripBlock: Equatable, Hashable, Sendable {
    public let blockId: String
    public let entries: [LioV4AnswerBlockV2ToolEntry]

    public init(blockId: String, entries: [LioV4AnswerBlockV2ToolEntry]) {
        self.blockId = blockId
        self.entries = entries
    }
}

public struct LioV4AnswerBlockV2InlineWidgetBlock: Equatable, Hashable, Sendable {
    public let blockId: String
    public let widget: LioV4AnswerBlockV2WidgetKind
    public let snapshotRef: String
    public let observedAt: String
    public let observedAtDate: Date
    public let expiresAt: String
    public let expiresAtDate: Date

    public init(
        blockId: String,
        widget: LioV4AnswerBlockV2WidgetKind,
        snapshotRef: String,
        observedAt: String,
        observedAtDate: Date,
        expiresAt: String,
        expiresAtDate: Date
    ) {
        self.blockId = blockId
        self.widget = widget
        self.snapshotRef = snapshotRef
        self.observedAt = observedAt
        self.observedAtDate = observedAtDate
        self.expiresAt = expiresAt
        self.expiresAtDate = expiresAtDate
    }
}

public struct LioV4AnswerBlockV2VerifiedLinkCardBlock: Equatable, Hashable, Sendable {
    public let blockId: String
    public let evidenceRef: String
    public let targetRef: String
    public let linkScope: LioV4AnswerBlockV2LinkScope
    public let label: String
    public let expiresAt: String
    public let expiresAtDate: Date
    public let action: String
    public let policyRef: String

    public init(
        blockId: String,
        evidenceRef: String,
        targetRef: String,
        linkScope: LioV4AnswerBlockV2LinkScope,
        label: String,
        expiresAt: String,
        expiresAtDate: Date,
        action: String = "review_source",
        policyRef: String
    ) {
        self.blockId = blockId
        self.evidenceRef = evidenceRef
        self.targetRef = targetRef
        self.linkScope = linkScope
        self.label = label
        self.expiresAt = expiresAt
        self.expiresAtDate = expiresAtDate
        self.action = action
        self.policyRef = policyRef
    }
}

public struct LioV4AnswerBlockV2CommerceActionCardBlock: Equatable, Hashable, Sendable {
    public let blockId: String
    public let category: LioV4AnswerBlockV2CommerceCategory
    public let offerRef: String
    public let targetRef: String
    public let partner: Bool
    public let seller: String
    public let mor: String
    public let cancellationRef: String
    public let suitability: LioV4AnswerBlockV2Suitability
    public let expiresAt: String
    public let expiresAtDate: Date
    public let action: String
    public let policyRef: String

    public init(
        blockId: String,
        category: LioV4AnswerBlockV2CommerceCategory,
        offerRef: String,
        targetRef: String,
        partner: Bool = true,
        seller: String,
        mor: String,
        cancellationRef: String,
        suitability: LioV4AnswerBlockV2Suitability,
        expiresAt: String,
        expiresAtDate: Date,
        action: String = "review_partner",
        policyRef: String
    ) {
        self.blockId = blockId
        self.category = category
        self.offerRef = offerRef
        self.targetRef = targetRef
        self.partner = partner
        self.seller = seller
        self.mor = mor
        self.cancellationRef = cancellationRef
        self.suitability = suitability
        self.expiresAt = expiresAt
        self.expiresAtDate = expiresAtDate
        self.action = action
        self.policyRef = policyRef
    }
}

public enum LioV4AnswerBlockV2Block: Equatable, Hashable, Identifiable, Sendable {
    case prose(LioV4AnswerBlockV2ProseBlock)
    case placeCard(LioV4AnswerBlockV2PlaceCardBlock)
    case placeCarousel(LioV4AnswerBlockV2PlaceCarouselBlock)
    case tripDraftCard(LioV4AnswerBlockV2TripDraftCardBlock)
    case tripDiffCard(LioV4AnswerBlockV2TripDiffCardBlock)
    case toolActionStrip(LioV4AnswerBlockV2ToolActionStripBlock)
    case inlineWidget(LioV4AnswerBlockV2InlineWidgetBlock)
    case verifiedLinkCard(LioV4AnswerBlockV2VerifiedLinkCardBlock)
    case commerceActionCard(LioV4AnswerBlockV2CommerceActionCardBlock)

    public var id: String { blockId }

    public var blockId: String {
        switch self {
        case .prose(let b): return b.blockId
        case .placeCard(let b): return b.blockId
        case .placeCarousel(let b): return b.blockId
        case .tripDraftCard(let b): return b.blockId
        case .tripDiffCard(let b): return b.blockId
        case .toolActionStrip(let b): return b.blockId
        case .inlineWidget(let b): return b.blockId
        case .verifiedLinkCard(let b): return b.blockId
        case .commerceActionCard(let b): return b.blockId
        }
    }

    public var kindName: String {
        switch self {
        case .prose: return "prose"
        case .placeCard: return "place_card"
        case .placeCarousel: return "place_carousel"
        case .tripDraftCard: return "trip_draft_card"
        case .tripDiffCard: return "trip_diff_card"
        case .toolActionStrip: return "tool_action_strip"
        case .inlineWidget: return "inline_widget"
        case .verifiedLinkCard: return "verified_link_card"
        case .commerceActionCard: return "commerce_action_card"
        }
    }
}

public struct LioV4AnswerBlockV2Batch: Equatable, Hashable, Sendable {
    public let schema: String
    public let batchId: String
    public let viewRef: String
    public let revision: Int
    public let risk: LioV4AnswerBlockV2Risk
    public let release: LioV4AnswerBlockV2Release
    public let blocks: [LioV4AnswerBlockV2Block]
    public let projectionId: String
    public let authorityRef: String

    public init(
        schema: String = LioV4AnswerBlockV2Identity.schemaVersion,
        batchId: String,
        viewRef: String,
        revision: Int,
        risk: LioV4AnswerBlockV2Risk,
        release: LioV4AnswerBlockV2Release,
        blocks: [LioV4AnswerBlockV2Block],
        projectionId: String,
        authorityRef: String
    ) {
        self.schema = schema
        self.batchId = batchId
        self.viewRef = viewRef
        self.revision = revision
        self.risk = risk
        self.release = release
        self.blocks = blocks
        self.projectionId = projectionId
        self.authorityRef = authorityRef
    }

    /// Concatenated plain prose summary across all `.prose` blocks (useful for fallback / quote copy).
    public var proseSummary: String {
        blocks.compactMap { block -> String? in
            if case .prose(let p) = block { return p.plainText }
            return nil
        }.joined(separator: "\n\n")
    }

    /// Replaces any naturally expired `commerce_action_card`, `inline_widget`, `verified_link_card`,
    /// or `trip_diff_card` blocks at `now` with explicit expiry prose blocks so stale prices/widgets
    /// are never displayed while preserving safe readable subject & official-channel authority.
    /// When `isChinese` is `nil`, emits a neutral bilingual notice instead of assuming a single language.
    public func degradingExpiredBlocks(at now: Date = Date(), isChinese: Bool? = nil) -> LioV4AnswerBlockV2Batch {
        var existingIDs = Set(blocks.map(\.blockId))
        var out: [LioV4AnswerBlockV2Block] = []
        for (idx, block) in blocks.enumerated() {
            switch block {
            case .commerceActionCard(let card) where card.expiresAtDate <= now:
                let replacementID = nextReplacementID(originalID: card.blockId, index: idx, existingIDs: &existingIDs)
                let notice: String
                switch isChinese {
                case true:
                    notice = "该合作报价已过期，暂不展示旧价格，请重新获取最新报价。"
                case false:
                    notice = "This partner quote has expired. Outdated prices are hidden; request a fresh quote."
                case nil:
                    notice = "This partner quote has expired. Outdated prices are hidden; request a fresh quote. / 该合作报价已过期，暂不展示旧价格，请重新获取最新报价。"
                }
                out.append(.prose(LioV4AnswerBlockV2ProseBlock(blockId: replacementID, runs: [.text(notice)])))
            case .inlineWidget(let widget) where widget.expiresAtDate <= now:
                let replacementID = nextReplacementID(originalID: widget.blockId, index: idx, existingIDs: &existingIDs)
                let notice: String
                switch isChinese {
                case true:
                    notice = "该实时卡片数据已过期，请刷新获取最新信息。"
                case false:
                    notice = "This live card has expired. Refresh to view current information."
                case nil:
                    notice = "This live card has expired. Refresh to view current information. / 该实时卡片数据已过期，请刷新获取最新信息。"
                }
                out.append(.prose(LioV4AnswerBlockV2ProseBlock(blockId: replacementID, runs: [.text(notice)])))
            case .verifiedLinkCard(let card) where card.expiresAtDate <= now:
                let replacementID = nextReplacementID(originalID: card.blockId, index: idx, existingIDs: &existingIDs)
                let label = card.label.trimmingCharacters(in: .whitespacesAndNewlines)
                // Never join label with ASCII ':' (e.g. "Beijing Hotel:" creates "tel:" and triggers RAW_URL_RE!).
                let zhPrefix = label.isEmpty ? "" : "\(label)："
                let enPrefix = label.isEmpty ? "" : "\(label) — "
                let notice: String
                if card.linkScope == .officialOnly {
                    let zh = "\(zhPrefix)该官方渠道核验快照已过期，请直接通过官方渠道核对最新预约与开放信息（本景点仅支持官方渠道，不提供第三方代理链接）。"
                    let en = "\(enPrefix)This verified official-channel snapshot has expired. Please check the official channel directly for current booking and opening details (official channel only; no third-party resale links)."
                    switch isChinese {
                    case true: notice = zh
                    case false: notice = en
                    case nil: notice = "\(en) / \(zh)"
                    }
                } else {
                    let zh = "\(zhPrefix)该核验来源链接已过期，请重新查询以获取最新官方来源信息。"
                    let en = "\(enPrefix)This verified source link has expired. Refresh or ask again to view the latest verified source."
                    switch isChinese {
                    case true: notice = zh
                    case false: notice = en
                    case nil: notice = "\(en) / \(zh)"
                    }
                }
                out.append(.prose(LioV4AnswerBlockV2ProseBlock(blockId: replacementID, runs: [.text(notice)])))
            case .tripDiffCard(let card) where card.expiresAtDate <= now:
                let replacementID = nextReplacementID(originalID: card.blockId, index: idx, existingIDs: &existingIDs)
                let noun = card.changeCount == 1 ? "change" : "changes"
                let zh = "该行程调整方案（\(card.changeCount) 项变更）已过期，原行程保持不变，请重新发起确认以生成最新方案。"
                let en = "This trip change proposal (\(card.changeCount) \(noun)) has expired. Your itinerary remains unchanged; ask again to generate a fresh proposal."
                let notice: String
                switch isChinese {
                case true: notice = zh
                case false: notice = en
                case nil: notice = "\(en) / \(zh)"
                }
                out.append(.prose(LioV4AnswerBlockV2ProseBlock(blockId: replacementID, runs: [.text(notice)])))
            default:
                out.append(block)
            }
        }
        return LioV4AnswerBlockV2Batch(
            schema: schema,
            batchId: batchId,
            viewRef: viewRef,
            revision: revision,
            risk: risk,
            release: release,
            blocks: out,
            projectionId: projectionId,
            authorityRef: authorityRef
        )
    }

    /// Serializes this validated/degraded batch back into a `[String: LioV4JSONValue]` wire payload.
    public func toJSONValueDictionary() -> [String: LioV4JSONValue] {
        func slotJSON(_ s: LioV4AnswerBlockV2Slot) -> LioV4JSONValue {
            .object([
                "list_id": .string(s.listId),
                "ordinal": .int(s.ordinal),
                "item_ref": .string(s.itemRef),
            ])
        }
        func placeJSON(_ p: LioV4AnswerBlockV2Place) -> LioV4JSONValue {
            .object([
                "slot": slotJSON(p.slot),
                "place_ref": .string(p.placeRef),
                "name": .string(p.name),
                "area_label": .string(p.areaLabel),
                "media": .array(p.media.map { m in
                    .object([
                        "credit_ref": .string(m.creditRef),
                        "label": .string(m.label.rawValue),
                        "asset_ref": .string(m.assetRef),
                    ])
                }),
                "actions": .array(p.actions.map { .string($0.rawValue) }),
            ])
        }
        func blockJSON(_ block: LioV4AnswerBlockV2Block) -> LioV4JSONValue {
            switch block {
            case .prose(let b):
                return .object([
                    "kind": .string("prose"),
                    "block_id": .string(b.blockId),
                    "runs": .array(b.runs.map { run in
                        switch run {
                        case .text(let t):
                            return .object(["type": .string("text"), "text": .string(t)])
                        case .entity(let label, let slot):
                            return .object(["type": .string("entity"), "label": .string(label), "slot": slotJSON(slot)])
                        case .cite(let label, let ref):
                            return .object(["type": .string("cite"), "label": .string(label), "evidence_ref": .string(ref)])
                        }
                    }),
                ])
            case .placeCard(let b):
                return .object(["kind": .string("place_card"), "block_id": .string(b.blockId), "place": placeJSON(b.place)])
            case .placeCarousel(let b):
                return .object([
                    "kind": .string("place_carousel"),
                    "block_id": .string(b.blockId),
                    "places": .array(b.places.map(placeJSON)),
                ])
            case .tripDraftCard(let b):
                return .object([
                    "kind": .string("trip_draft_card"),
                    "block_id": .string(b.blockId),
                    "draft_ref": .string(b.draftRef),
                    "plan_revision": .int(b.planRevision),
                    "days": .array(b.days.map { d in
                        .object([
                            "day": .int(d.day),
                            "segments": .array(d.segments.map { seg in
                                .object([
                                    "leg_ref": .string(seg.legRef),
                                    "city_key": .string(seg.cityKey),
                                    "city_label": .string(seg.cityLabel),
                                    "stops": .array(seg.stops.map(slotJSON)),
                                    "purpose": .string(seg.purpose.rawValue),
                                ])
                            }),
                        ])
                    }),
                    "action": .string(b.action),
                    "day_count": .int(b.dayCount),
                    "verified_plan_ref": .string(b.verifiedPlanRef),
                    "transfer_refs": .array(b.transferRefs.map { .string($0) }),
                ])
            case .tripDiffCard(let b):
                return .object([
                    "kind": .string("trip_diff_card"),
                    "block_id": .string(b.blockId),
                    "proposal_ref": .string(b.proposalRef),
                    "expires_at": .string(b.expiresAt),
                    "change_count": .int(b.changeCount),
                    "action": .string(b.action),
                    "journey_ref": .string(b.journeyRef),
                    "read_set_ref": .string(b.readSetRef),
                    "diff_version": .string(b.diffVersion),
                ])
            case .toolActionStrip(let b):
                return .object([
                    "kind": .string("tool_action_strip"),
                    "block_id": .string(b.blockId),
                    "entries": .array(b.entries.map { e in
                        .object([
                            "tool": .string(e.tool.rawValue),
                            "parameters_ref": e.parametersRef.map { .string($0) } ?? .null,
                        ])
                    }),
                ])
            case .inlineWidget(let b):
                return .object([
                    "kind": .string("inline_widget"),
                    "block_id": .string(b.blockId),
                    "widget": .string(b.widget.rawValue),
                    "snapshot_ref": .string(b.snapshotRef),
                    "observed_at": .string(b.observedAt),
                    "expires_at": .string(b.expiresAt),
                ])
            case .verifiedLinkCard(let b):
                return .object([
                    "kind": .string("verified_link_card"),
                    "block_id": .string(b.blockId),
                    "evidence_ref": .string(b.evidenceRef),
                    "target_ref": .string(b.targetRef),
                    "scope": .string(b.linkScope.rawValue),
                    "label": .string(b.label),
                    "expires_at": .string(b.expiresAt),
                    "action": .string(b.action),
                    "policy_ref": .string(b.policyRef),
                ])
            case .commerceActionCard(let b):
                return .object([
                    "kind": .string("commerce_action_card"),
                    "block_id": .string(b.blockId),
                    "category": .string(b.category.rawValue),
                    "offer_ref": .string(b.offerRef),
                    "target_ref": .string(b.targetRef),
                    "partner": .bool(b.partner),
                    "seller": .string(b.seller),
                    "mor": .string(b.mor),
                    "cancellation_ref": .string(b.cancellationRef),
                    "suitability": .string(b.suitability.rawValue),
                    "expires_at": .string(b.expiresAt),
                    "action": .string(b.action),
                    "policy_ref": .string(b.policyRef),
                ])
            }
        }
        return [
            "schema": .string(schema),
            "batch_id": .string(batchId),
            "view_ref": .string(viewRef),
            "revision": .int(revision),
            "risk": .string(risk.rawValue),
            "release": .string(release.rawValue),
            "blocks": .array(blocks.map(blockJSON)),
            "projection_id": .string(projectionId),
            "authority_ref": .string(authorityRef),
        ]
    }

    private func nextReplacementID(originalID: String, index: Int, existingIDs: inout Set<String>) -> String {
        var candidate = LioV4AnswerBlockV2Identity.degradedBlockID(originalID: originalID, index: index)
        var salt = 0
        while existingIDs.contains(candidate) {
            salt += 1
            candidate = LioV4AnswerBlockV2Identity.degradedBlockID(originalID: "\(originalID):\(salt)", index: index)
        }
        existingIDs.insert(candidate)
        return candidate
    }
}

// MARK: - Strict Closed Inbound Validator (100% Parity with Python `answer_block_v2.py`)

public enum LioV4AnswerBlockV2Validator {
    private static let rootAllowedKeys: Set<String> = [
        "schema", "batch_id", "view_ref", "revision", "risk", "release", "blocks", "projection_id", "authority_ref",
    ]
    private static let slotAllowedKeys: Set<String> = ["list_id", "ordinal", "item_ref"]
    private static let mediaAllowedKeys: Set<String> = ["credit_ref", "label", "asset_ref"]
    private static let placeAllowedKeys: Set<String> = ["slot", "place_ref", "name", "area_label", "media", "actions"]
    private static let toolEntryAllowedKeys: Set<String> = ["tool", "parameters_ref"]
    private static let dayAllowedKeys: Set<String> = ["day", "segments"]
    private static let segmentAllowedKeys: Set<String> = ["leg_ref", "city_key", "city_label", "stops", "purpose"]
    private static let proseAllowedKeys: Set<String> = ["kind", "block_id", "runs"]
    private static let placeCardAllowedKeys: Set<String> = ["kind", "block_id", "place"]
    private static let placeCarouselAllowedKeys: Set<String> = ["kind", "block_id", "places"]
    private static let tripDraftAllowedKeys: Set<String> = [
        "kind", "block_id", "draft_ref", "plan_revision", "days", "action", "day_count", "verified_plan_ref", "transfer_refs",
    ]
    private static let tripDiffAllowedKeys: Set<String> = [
        "kind", "block_id", "proposal_ref", "expires_at", "change_count", "action", "journey_ref", "read_set_ref", "diff_version",
    ]
    private static let toolStripAllowedKeys: Set<String> = ["kind", "block_id", "entries"]
    private static let widgetAllowedKeys: Set<String> = [
        "kind", "block_id", "widget", "snapshot_ref", "observed_at", "expires_at",
    ]
    private static let verifiedLinkAllowedKeys: Set<String> = [
        "kind", "block_id", "evidence_ref", "target_ref", "scope", "label", "expires_at", "action", "policy_ref",
    ]
    private static let commerceAllowedKeys: Set<String> = [
        "kind", "block_id", "category", "offer_ref", "target_ref", "partner", "seller", "mor",
        "cancellation_ref", "suitability", "expires_at", "action", "policy_ref",
    ]

    private static let rawURLRegex = try! NSRegularExpression(
        pattern: #"(?:[a-zA-Z][a-zA-Z0-9+.\-]*://|[mM][aA][iI][lL][tT][oO]:|[tT][eE][lL]:)"#
    )
    private static let rfc3339Regex = try! NSRegularExpression(
        pattern: #"^[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?(?:[Zz]|[+-][0-9]{2}:[0-9]{2})$"#
    )
    private static let cityKeyRegex = try! NSRegularExpression(pattern: #"^CN_[0-9]{6}$"#)

    /// Decode and strictly validate raw JSON bytes against the locked closed `AnswerBlock.v2` contract.
    public static func decodeAndValidate(
        _ data: Data,
        now: Date = Date(),
        authorizedTools: Set<LioV4AnswerBlockV2Tool>? = nil
    ) throws -> LioV4AnswerBlockV2Batch {
        guard data.count <= LioV4AnswerBlockV2Identity.maxPayloadUTF8Bytes else {
            throw LioV4AnswerBlockV2ValidationError(
                code: .payloadTooLarge,
                message: "AnswerBlock.v2 payload exceeds \(LioV4AnswerBlockV2Identity.maxPayloadUTF8Bytes) UTF-8 bytes"
            )
        }
        try validateNoDuplicateJSONKeys(data)
        guard let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, message: "root must be a JSON object")
        }
        return try validate(dictionary: object, now: now, authorizedTools: authorizedTools)
    }

    /// Strictly validates ALL closed schema, security, `release`/`risk`, `duplicate_block_id`,
    /// slot, day, strict RFC3339, `expires_at > observed_at`, 22-tool, and R11 official-exclusive
    /// rules on the ORIGINAL batch BEFORE degrading ONLY naturally expired (`expires_at <= now`)
    /// `commerce_action_card` / `inline_widget` blocks into explicit expiry prose notices.
    public static func decodeAndValidateDegradingExpired(
        _ data: Data,
        now: Date = Date(),
        isChinese: Bool? = nil,
        authorizedTools: Set<LioV4AnswerBlockV2Tool>? = nil
    ) throws -> LioV4AnswerBlockV2Batch {
        guard data.count <= LioV4AnswerBlockV2Identity.maxPayloadUTF8Bytes else {
            throw LioV4AnswerBlockV2ValidationError(
                code: .payloadTooLarge,
                message: "AnswerBlock.v2 payload exceeds \(LioV4AnswerBlockV2Identity.maxPayloadUTF8Bytes) UTF-8 bytes"
            )
        }
        try validateNoDuplicateJSONKeys(data)
        guard let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, message: "root must be a JSON object")
        }
        // Step 1: Full closed validation on the ORIGINAL batch (permitting ONLY natural `expires_at <= now`).
        let validatedOriginal = try validateInternal(
            dictionary: root,
            now: now,
            authorizedTools: authorizedTools,
            allowNaturalExpiry: true
        )
        // Step 2: Degrade ONLY naturally expired commerce_action_card / inline_widget / verified_link_card / trip_diff_card blocks.
        let degraded = validatedOriginal.degradingExpiredBlocks(at: now, isChinese: isChinese)
        // Step 3: Strict re-validation on the degraded output (allowNaturalExpiry: false), matching Python & Web 100%.
        let degradedData = try JSONEncoder().encode(LioV4JSONValue.object(degraded.toJSONValueDictionary()))
        return try decodeAndValidate(degradedData, now: now, authorizedTools: authorizedTools)
    }

    /// Standalone strict JSON duplicate-key checker (keeps `LioV4/*.swift` independently compilable).
    private static func validateNoDuplicateJSONKeys(_ data: Data) throws {
        let bytes = Array(data)
        var i = 0
        let count = bytes.count

        func skipWS() {
            while i < count {
                let b = bytes[i]
                if b == 0x20 || b == 0x09 || b == 0x0A || b == 0x0D { i += 1 } else { break }
            }
        }

        func readString() throws -> String {
            guard i < count, bytes[i] == 0x22 else {
                throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, message: "expected JSON string")
            }
            let start = i
            i += 1
            while i < count {
                let b = bytes[i]
                if b == 0x5C {
                    i += 2
                    continue
                }
                if b == 0x22 {
                    i += 1
                    let slice = Data(bytes[start..<i])
                    guard let decoded = try? JSONDecoder().decode(String.self, from: slice) else {
                        throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, message: "malformed JSON string")
                    }
                    return decoded
                }
                i += 1
            }
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, message: "unterminated JSON string")
        }

        func parseValue(depth: Int) throws {
            guard depth <= 32 else {
                throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, message: "JSON nesting too deep")
            }
            skipWS()
            guard i < count else {
                throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, message: "unexpected end of JSON")
            }
            switch bytes[i] {
            case 0x7B: // '{'
                i += 1
                skipWS()
                if i < count, bytes[i] == 0x7D { i += 1; return }
                var seenKeys = Set<String>()
                while true {
                    skipWS()
                    let key = try readString()
                    guard seenKeys.insert(key).inserted else {
                        throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, message: "duplicate JSON key '\(key)'")
                    }
                    skipWS()
                    guard i < count, bytes[i] == 0x3A else {
                        throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, message: "expected ':'")
                    }
                    i += 1
                    try parseValue(depth: depth + 1)
                    skipWS()
                    guard i < count else {
                        throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, message: "unterminated JSON object")
                    }
                    if bytes[i] == 0x2C { i += 1; continue }
                    if bytes[i] == 0x7D { i += 1; return }
                    throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, message: "expected ',' or '}'")
                }
            case 0x5B: // '['
                i += 1
                skipWS()
                if i < count, bytes[i] == 0x5D { i += 1; return }
                while true {
                    try parseValue(depth: depth + 1)
                    skipWS()
                    guard i < count else {
                        throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, message: "unterminated JSON array")
                    }
                    if bytes[i] == 0x2C { i += 1; continue }
                    if bytes[i] == 0x5D { i += 1; return }
                    throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, message: "expected ',' or ']'")
                }
            case 0x22: // '"'
                _ = try readString()
            default:
                while i < count {
                    let b = bytes[i]
                    if b == 0x2C || b == 0x7D || b == 0x5D || b == 0x20 || b == 0x09 || b == 0x0A || b == 0x0D { break }
                    i += 1
                }
            }
        }

        try parseValue(depth: 0)
        skipWS()
        guard i == count else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, message: "trailing data after JSON document")
        }
    }

    private static let envelopeCandidateKeys: Set<String> = [
        "schema", "batch_id", "view_ref", "projection_id", "authority_ref", "blocks", "answer_block_v2",
    ]
    private static let blockHintKeys: Set<String> = [
        "kind", "runs", "place", "places", "draft_ref", "proposal_ref", "entries", "widget",
        "snapshot_ref", "evidence_ref", "target_ref", "policy_ref", "offer_ref", "cancellation_ref",
        "seller", "mor",
    ]
    private static let allBlockKinds: Set<String> = [
        "prose", "place_card", "place_carousel", "trip_draft_card", "trip_diff_card",
        "tool_action_strip", "inline_widget", "verified_link_card", "commerce_action_card",
    ]
    private static let candidateMaxDepth = 8

    private static func isCandidateNode(_ value: LioV4JSONValue, depth: Int) -> Bool {
        guard depth <= candidateMaxDepth else { return false }
        switch value {
        case .string(let text):
            return text.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() == "answerblock.v2"
        case .object(let dict):
            var normKeys = Set<String>()
            normKeys.reserveCapacity(dict.count)
            for key in dict.keys {
                let norm = key.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
                if envelopeCandidateKeys.contains(norm) {
                    return true
                }
                normKeys.insert(norm)
            }
            if normKeys.contains("block_id") {
                if depth > 0 || dict["block_id"] == nil || !normKeys.isDisjoint(with: blockHintKeys) {
                    return true
                }
                if let bid = dict["block_id"]?.stringValue {
                    let normBid = bid.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
                    if (try? requireUUID(normBid, path: "$.block_id")) != nil {
                        return true
                    }
                }
            }
            for (rawKey, child) in dict {
                if rawKey.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() == "kind",
                   let kindStr = child.stringValue {
                    let normKind = kindStr.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
                    if allBlockKinds.contains(normKind) {
                        return true
                    }
                }
                if isCandidateNode(child, depth: depth + 1) {
                    return true
                }
            }
            return false
        case .array(let items):
            return items.contains { isCandidateNode($0, depth: depth + 1) }
        default:
            return false
        }
    }

    /// True when a `/v2/turns` `verified_block` payload is an `AnswerBlock.v2` batch or attempted/tampered batch.
    /// Recursively checks up to depth 8 for normalized envelope keys, closed block kinds, or `answerblock.v2` markers.
    public static func isAnswerBlockV2Candidate(_ wirePayload: [String: LioV4JSONValue]) -> Bool {
        isCandidateNode(.object(wirePayload), depth: 0)
    }

    /// Decode and validate directly from a `/v2/turns` `verified_block` `LioV4JSONValue` dictionary.
    public static func decodeAndValidate(
        wirePayload: [String: LioV4JSONValue],
        now: Date = Date(),
        authorizedTools: Set<LioV4AnswerBlockV2Tool>? = nil
    ) throws -> LioV4AnswerBlockV2Batch {
        let data = try JSONEncoder().encode(LioV4JSONValue.object(wirePayload))
        return try decodeAndValidate(data, now: now, authorizedTools: authorizedTools)
    }

    /// Decode, strictly validate on the original batch, and degrade naturally expired blocks
    /// directly from a `/v2/turns` `verified_block` `LioV4JSONValue` dictionary.
    public static func decodeAndValidateDegradingExpired(
        wirePayload: [String: LioV4JSONValue],
        now: Date = Date(),
        isChinese: Bool? = nil,
        authorizedTools: Set<LioV4AnswerBlockV2Tool>? = nil
    ) throws -> LioV4AnswerBlockV2Batch {
        let data = try JSONEncoder().encode(LioV4JSONValue.object(wirePayload))
        return try decodeAndValidateDegradingExpired(
            data,
            now: now,
            isChinese: isChinese,
            authorizedTools: authorizedTools
        )
    }

    /// Validate a parsed JSON dictionary against every structural, semantic, expiry, tool, and R11 rule.
    public static func validate(
        dictionary root: [String: Any],
        now: Date = Date(),
        authorizedTools: Set<LioV4AnswerBlockV2Tool>? = nil
    ) throws -> LioV4AnswerBlockV2Batch {
        try validateInternal(
            dictionary: root,
            now: now,
            authorizedTools: authorizedTools,
            allowNaturalExpiry: false
        )
    }

    private static func validateInternal(
        dictionary root: [String: Any],
        now: Date,
        authorizedTools: Set<LioV4AnswerBlockV2Tool>?,
        allowNaturalExpiry: Bool
    ) throws -> LioV4AnswerBlockV2Batch {
        guard let schema = root["schema"] as? String, schema == LioV4AnswerBlockV2Identity.schemaVersion else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "$.schema", message: "schema must be AnswerBlock.v2")
        }
        let batchId = try requireUUID(root["batch_id"], path: "$.batch_id")
        let viewRef = try requireUUID(root["view_ref"], path: "$.view_ref")
        let revision = try requireStrictInt(root["revision"], lo: 1, hi: Int(Int32.max), path: "$.revision")
        let projectionId = try requireUUID(root["projection_id"], path: "$.projection_id")
        let authorityRef = try requireUUID(root["authority_ref"], path: "$.authority_ref")

        guard let riskRaw = root["risk"] as? String, let risk = LioV4AnswerBlockV2Risk(rawValue: riskRaw) else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "$.risk", message: "invalid risk")
        }
        guard let releaseRaw = root["release"] as? String, let release = LioV4AnswerBlockV2Release(rawValue: releaseRaw) else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "$.release", message: "invalid release")
        }
        if release == .progressive && !risk.isProgressiveAllowed {
            throw LioV4AnswerBlockV2ValidationError(
                code: .progressiveWriteAction,
                path: "$.risk",
                message: "progressive release permits only R0/R1 risk"
            )
        }
        if release == .verifiedBatch && risk.isProgressiveAllowed {
            throw LioV4AnswerBlockV2ValidationError(
                code: .schemaViolation,
                path: "$.risk",
                message: "verified_batch release requires R2/R3 risk"
            )
        }

        try requireExactKeys(root, allowed: rootAllowedKeys, required: rootAllowedKeys, path: "$")

        guard let rawBlocks = root["blocks"] as? [Any],
              (1...LioV4AnswerBlockV2Identity.maxBlocksPerBatch).contains(rawBlocks.count) else {
            throw LioV4AnswerBlockV2ValidationError(
                code: .schemaViolation,
                path: "$.blocks",
                message: "blocks must be an array with 1..24 items"
            )
        }

        var seenBlockIDs = Set<String>()
        var batchSlotBindings: [SlotKey: String] = [:]
        var decodedBlocks: [LioV4AnswerBlockV2Block] = []
        var seenBlockSet = Set<LioV4AnswerBlockV2Block>()

        for (idx, rawItem) in rawBlocks.enumerated() {
            let bPath = "$.blocks[\(idx)]"
            guard let blk = rawItem as? [String: Any] else {
                throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: bPath, message: "block must be object")
            }
            guard let kind = blk["kind"] as? String else {
                throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(bPath).kind", message: "missing kind")
            }
            let blockId = try requireUUID(blk["block_id"], path: "\(bPath).block_id")
            guard seenBlockIDs.insert(blockId).inserted else {
                throw LioV4AnswerBlockV2ValidationError(
                    code: .duplicateBlockID,
                    path: "\(bPath).block_id",
                    message: "duplicate block_id \(blockId)"
                )
            }

            let parsed: LioV4AnswerBlockV2Block
            switch kind {
            case "prose":
                parsed = try validateProse(blk, blockId: blockId, path: bPath, batchSlots: &batchSlotBindings)
            case "place_card":
                parsed = try validatePlaceCard(blk, blockId: blockId, release: release, path: bPath, batchSlots: &batchSlotBindings)
            case "place_carousel":
                parsed = try validatePlaceCarousel(blk, blockId: blockId, release: release, path: bPath, batchSlots: &batchSlotBindings)
            case "trip_draft_card":
                if release == .progressive {
                    throw LioV4AnswerBlockV2ValidationError(
                        code: .progressiveWriteAction, path: "\(bPath).kind", message: "progressive forbids trip_draft_card"
                    )
                }
                parsed = try validateTripDraftCard(blk, blockId: blockId, path: bPath, batchSlots: &batchSlotBindings)
            case "trip_diff_card":
                if release == .progressive {
                    throw LioV4AnswerBlockV2ValidationError(
                        code: .progressiveWriteAction, path: "\(bPath).kind", message: "progressive forbids trip_diff_card"
                    )
                }
                parsed = try validateTripDiffCard(
                    blk, blockId: blockId, now: now, path: bPath, allowNaturalExpiry: allowNaturalExpiry
                )
            case "tool_action_strip":
                parsed = try validateToolActionStrip(blk, blockId: blockId, authorizedTools: authorizedTools, path: bPath)
            case "inline_widget":
                parsed = try validateInlineWidget(
                    blk, blockId: blockId, now: now, path: bPath, allowNaturalExpiry: allowNaturalExpiry
                )
            case "verified_link_card":
                parsed = try validateVerifiedLinkCard(
                    blk, blockId: blockId, now: now, path: bPath, allowNaturalExpiry: allowNaturalExpiry
                )
            case "commerce_action_card":
                if release == .progressive {
                    throw LioV4AnswerBlockV2ValidationError(
                        code: .progressiveWriteAction, path: "\(bPath).kind", message: "progressive forbids commerce_action_card"
                    )
                }
                parsed = try validateCommerceActionCard(
                    blk, blockId: blockId, now: now, path: bPath, allowNaturalExpiry: allowNaturalExpiry
                )
            default:
                throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(bPath).kind", message: "unknown kind \(kind)")
            }

            guard seenBlockSet.insert(parsed).inserted else {
                throw LioV4AnswerBlockV2ValidationError(code: .duplicateBlockID, path: bPath, message: "duplicate block item")
            }
            decodedBlocks.append(parsed)
        }

        return LioV4AnswerBlockV2Batch(
            schema: schema,
            batchId: batchId,
            viewRef: viewRef,
            revision: revision,
            risk: risk,
            release: release,
            blocks: decodedBlocks,
            projectionId: projectionId,
            authorityRef: authorityRef
        )
    }

    // MARK: - Block Validators

    private struct SlotKey: Hashable {
        let listId: String
        let ordinal: Int
    }

    private static func validateProse(
        _ blk: [String: Any],
        blockId: String,
        path: String,
        batchSlots: inout [SlotKey: String]
    ) throws -> LioV4AnswerBlockV2Block {
        try requireExactKeys(blk, allowed: proseAllowedKeys, required: proseAllowedKeys, path: path)
        guard let rawRuns = blk["runs"] as? [Any], (1...48).contains(rawRuns.count) else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(path).runs", message: "runs must have 1..48 items")
        }
        var runs: [LioV4AnswerBlockV2Run] = []
        for (idx, item) in rawRuns.enumerated() {
            let rPath = "\(path).runs[\(idx)]"
            guard let dict = item as? [String: Any], let rType = dict["type"] as? String else {
                throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: rPath, message: "invalid run")
            }
            switch rType {
            case "text":
                try requireExactKeys(dict, allowed: ["type", "text"], required: ["type", "text"], path: rPath)
                let text = try requireSafeString(dict["text"], maxLength: 768, path: "\(rPath).text")
                runs.append(.text(text))
            case "entity":
                try requireExactKeys(dict, allowed: ["type", "label", "slot"], required: ["type", "label", "slot"], path: rPath)
                let label = try requireSafeString(dict["label"], maxLength: 96, path: "\(rPath).label")
                let slot = try validateSlot(dict["slot"], path: "\(rPath).slot", batchSlots: &batchSlots)
                runs.append(.entity(label: label, slot: slot))
            case "cite":
                try requireExactKeys(dict, allowed: ["type", "label", "evidence_ref"], required: ["type", "label", "evidence_ref"], path: rPath)
                let label = try requireSafeString(dict["label"], maxLength: 96, path: "\(rPath).label")
                let ref = try requireUUID(dict["evidence_ref"], path: "\(rPath).evidence_ref")
                runs.append(.cite(label: label, evidenceRef: ref))
            default:
                throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(rPath).type", message: "unknown run type \(rType)")
            }
        }
        return .prose(LioV4AnswerBlockV2ProseBlock(blockId: blockId, runs: runs))
    }

    private static func validatePlaceCard(
        _ blk: [String: Any],
        blockId: String,
        release: LioV4AnswerBlockV2Release,
        path: String,
        batchSlots: inout [SlotKey: String]
    ) throws -> LioV4AnswerBlockV2Block {
        try requireExactKeys(blk, allowed: placeCardAllowedKeys, required: placeCardAllowedKeys, path: path)
        let place = try validatePlace(blk["place"], release: release, path: "\(path).place", batchSlots: &batchSlots)
        return .placeCard(LioV4AnswerBlockV2PlaceCardBlock(blockId: blockId, place: place))
    }

    private static func validatePlaceCarousel(
        _ blk: [String: Any],
        blockId: String,
        release: LioV4AnswerBlockV2Release,
        path: String,
        batchSlots: inout [SlotKey: String]
    ) throws -> LioV4AnswerBlockV2Block {
        try requireExactKeys(blk, allowed: placeCarouselAllowedKeys, required: placeCarouselAllowedKeys, path: path)
        guard let rawPlaces = blk["places"] as? [Any], (2...6).contains(rawPlaces.count) else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(path).places", message: "places must have 2..6 items")
        }
        var places: [LioV4AnswerBlockV2Place] = []
        var seenPlaces = Set<LioV4AnswerBlockV2Place>()
        var seenSlotKeys = Set<SlotKey>()
        var seenItemRefs = Set<String>()
        var seenPlaceRefs = Set<String>()
        var listIds = Set<String>()
        var ordinals: [Int] = []

        for (idx, item) in rawPlaces.enumerated() {
            let pPath = "\(path).places[\(idx)]"
            let place = try validatePlace(item, release: release, path: pPath, batchSlots: &batchSlots)
            let sk = SlotKey(listId: place.slot.listId, ordinal: place.slot.ordinal)
            guard seenSlotKeys.insert(sk).inserted else {
                throw LioV4AnswerBlockV2ValidationError(code: .duplicateSlot, path: "\(pPath).slot", message: "duplicate slot in carousel")
            }
            guard seenItemRefs.insert(place.slot.itemRef).inserted, seenPlaceRefs.insert(place.placeRef).inserted else {
                throw LioV4AnswerBlockV2ValidationError(code: .duplicateSlot, path: pPath, message: "duplicate place or item_ref in carousel")
            }
            guard seenPlaces.insert(place).inserted else {
                throw LioV4AnswerBlockV2ValidationError(code: .duplicateSlot, path: pPath, message: "duplicate place entry")
            }
            listIds.insert(place.slot.listId)
            ordinals.append(place.slot.ordinal)
            places.append(place)
        }
        guard listIds.count == 1 else {
            throw LioV4AnswerBlockV2ValidationError(code: .mixedListID, path: "\(path).places", message: "all places must share one list_id")
        }
        guard ordinals == ordinals.sorted() else {
            throw LioV4AnswerBlockV2ValidationError(code: .slotOrderInvalid, path: "\(path).places", message: "carousel ordinals must be strictly ascending")
        }
        return .placeCarousel(LioV4AnswerBlockV2PlaceCarouselBlock(blockId: blockId, places: places))
    }

    private static func validateTripDraftCard(
        _ blk: [String: Any],
        blockId: String,
        path: String,
        batchSlots: inout [SlotKey: String]
    ) throws -> LioV4AnswerBlockV2Block {
        try requireExactKeys(blk, allowed: tripDraftAllowedKeys, required: tripDraftAllowedKeys, path: path)
        let draftRef = try requireUUID(blk["draft_ref"], path: "\(path).draft_ref")
        let planRevision = try requireStrictInt(blk["plan_revision"], lo: 1, hi: Int(Int32.max), path: "\(path).plan_revision")
        let dayCount = try requireStrictInt(blk["day_count"], lo: 1, hi: 60, path: "\(path).day_count")
        let verifiedPlanRef = try requireUUID(blk["verified_plan_ref"], path: "\(path).verified_plan_ref")
        guard (blk["action"] as? String) == "review_draft" else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(path).action", message: "action must be review_draft")
        }
        guard let rawTransfers = blk["transfer_refs"] as? [Any], rawTransfers.count <= 32 else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(path).transfer_refs", message: "invalid transfer_refs")
        }
        var transferRefs: [String] = []
        var seenTransfers = Set<String>()
        for (idx, item) in rawTransfers.enumerated() {
            let ref = try requireUUID(item, path: "\(path).transfer_refs[\(idx)]")
            guard seenTransfers.insert(ref).inserted else {
                throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(path).transfer_refs[\(idx)]", message: "duplicate transfer_ref")
            }
            transferRefs.append(ref)
        }
        guard let rawDays = blk["days"] as? [Any], (1...60).contains(rawDays.count) else {
            throw LioV4AnswerBlockV2ValidationError(code: .invalidDaySequence, path: "\(path).days", message: "days must have 1..60 items")
        }

        var days: [LioV4AnswerBlockV2Day] = []
        var seenDays = Set<LioV4AnswerBlockV2Day>()
        var dayNums: [Int] = []
        for (dIdx, rawDay) in rawDays.enumerated() {
            let dPath = "\(path).days[\(dIdx)]"
            guard let dObj = rawDay as? [String: Any] else {
                throw LioV4AnswerBlockV2ValidationError(code: .invalidDaySequence, path: dPath, message: "day must be object")
            }
            try requireExactKeys(dObj, allowed: dayAllowedKeys, required: dayAllowedKeys, path: dPath)
            let dayNum = try requireStrictInt(dObj["day"], lo: 1, hi: 366, path: "\(dPath).day")
            dayNums.append(dayNum)
            guard let rawSegs = dObj["segments"] as? [Any], (1...16).contains(rawSegs.count) else {
                throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(dPath).segments", message: "segments must have 1..16 items")
            }
            var segments: [LioV4AnswerBlockV2DaySegment] = []
            var seenSegs = Set<LioV4AnswerBlockV2DaySegment>()
            for (sIdx, rawSeg) in rawSegs.enumerated() {
                let sPath = "\(dPath).segments[\(sIdx)]"
                guard let sObj = rawSeg as? [String: Any] else {
                    throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: sPath, message: "segment must be object")
                }
                try requireExactKeys(sObj, allowed: segmentAllowedKeys, required: segmentAllowedKeys, path: sPath)
                let legRef = try requireUUID(sObj["leg_ref"], path: "\(sPath).leg_ref")
                guard let cityKey = sObj["city_key"] as? String,
                      cityKeyRegex.firstMatch(in: cityKey, range: NSRange(cityKey.startIndex..., in: cityKey)) != nil else {
                    throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(sPath).city_key", message: "invalid city_key")
                }
                let cityLabel = try requireSafeString(sObj["city_label"], maxLength: 96, path: "\(sPath).city_label")
                guard let purposeRaw = sObj["purpose"] as? String,
                      let purpose = LioV4AnswerBlockV2SegmentPurpose(rawValue: purposeRaw) else {
                    throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(sPath).purpose", message: "invalid purpose")
                }
                guard let rawStops = sObj["stops"] as? [Any], rawStops.count <= 60 else {
                    throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(sPath).stops", message: "invalid stops")
                }
                var stops: [LioV4AnswerBlockV2Slot] = []
                var segSlotKeys = Set<SlotKey>()
                var seenStops = Set<LioV4AnswerBlockV2Slot>()
                for (stIdx, rawStop) in rawStops.enumerated() {
                    let stPath = "\(sPath).stops[\(stIdx)]"
                    let slot = try validateSlot(rawStop, path: stPath, batchSlots: &batchSlots)
                    let sk = SlotKey(listId: slot.listId, ordinal: slot.ordinal)
                    guard segSlotKeys.insert(sk).inserted, seenStops.insert(slot).inserted else {
                        throw LioV4AnswerBlockV2ValidationError(code: .duplicateSlot, path: stPath, message: "duplicate stop slot in segment")
                    }
                    stops.append(slot)
                }
                let seg = LioV4AnswerBlockV2DaySegment(
                    legRef: legRef, cityKey: cityKey, cityLabel: cityLabel, stops: stops, purpose: purpose
                )
                guard seenSegs.insert(seg).inserted else {
                    throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: sPath, message: "duplicate segment")
                }
                segments.append(seg)
            }
            let day = LioV4AnswerBlockV2Day(day: dayNum, segments: segments)
            guard seenDays.insert(day).inserted else {
                throw LioV4AnswerBlockV2ValidationError(code: .invalidDaySequence, path: dPath, message: "duplicate day")
            }
            days.append(day)
        }

        let expectedDays = Array(1...dayCount)
        guard dayNums == expectedDays else {
            throw LioV4AnswerBlockV2ValidationError(
                code: .invalidDaySequence,
                path: "\(path).days",
                message: "days must be contiguous 1..\(dayCount), got \(dayNums)"
            )
        }

        return .tripDraftCard(LioV4AnswerBlockV2TripDraftCardBlock(
            blockId: blockId,
            draftRef: draftRef,
            planRevision: planRevision,
            days: days,
            dayCount: dayCount,
            verifiedPlanRef: verifiedPlanRef,
            transferRefs: transferRefs
        ))
    }

    private static func validateTripDiffCard(
        _ blk: [String: Any],
        blockId: String,
        now: Date,
        path: String,
        allowNaturalExpiry: Bool = false
    ) throws -> LioV4AnswerBlockV2Block {
        try requireExactKeys(blk, allowed: tripDiffAllowedKeys, required: tripDiffAllowedKeys, path: path)
        let proposalRef = try requireUUID(blk["proposal_ref"], path: "\(path).proposal_ref")
        let journeyRef = try requireUUID(blk["journey_ref"], path: "\(path).journey_ref")
        let readSetRef = try requireUUID(blk["read_set_ref"], path: "\(path).read_set_ref")
        let changeCount = try requireStrictInt(blk["change_count"], lo: 1, hi: 128, path: "\(path).change_count")
        guard (blk["action"] as? String) == "review_diff" else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(path).action", message: "action must be review_diff")
        }
        guard (blk["diff_version"] as? String) == "journey-diff.2" else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(path).diff_version", message: "diff_version must be journey-diff.2")
        }
        let (expiresStr, expiresDate) = try requireRFC3339(blk["expires_at"], path: "\(path).expires_at")
        if !allowNaturalExpiry {
            guard expiresDate > now else {
                throw LioV4AnswerBlockV2ValidationError(code: .expiredBlock, path: "\(path).expires_at", message: "trip_diff_card is expired")
            }
        }
        return .tripDiffCard(LioV4AnswerBlockV2TripDiffCardBlock(
            blockId: blockId,
            proposalRef: proposalRef,
            expiresAt: expiresStr,
            expiresAtDate: expiresDate,
            changeCount: changeCount,
            journeyRef: journeyRef,
            readSetRef: readSetRef
        ))
    }

    private static func validateToolActionStrip(
        _ blk: [String: Any],
        blockId: String,
        authorizedTools: Set<LioV4AnswerBlockV2Tool>?,
        path: String
    ) throws -> LioV4AnswerBlockV2Block {
        try requireExactKeys(blk, allowed: toolStripAllowedKeys, required: toolStripAllowedKeys, path: path)
        guard let rawEntries = blk["entries"] as? [Any], (1...3).contains(rawEntries.count) else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(path).entries", message: "entries must have 1..3 items")
        }
        var entries: [LioV4AnswerBlockV2ToolEntry] = []
        var seen = Set<LioV4AnswerBlockV2ToolEntry>()
        for (idx, rawItem) in rawEntries.enumerated() {
            let ePath = "\(path).entries[\(idx)]"
            guard let dict = rawItem as? [String: Any] else {
                throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: ePath, message: "entry must be object")
            }
            try requireExactKeys(dict, allowed: toolEntryAllowedKeys, required: toolEntryAllowedKeys, path: ePath)
            guard let rawTool = dict["tool"] as? String, let tool = LioV4AnswerBlockV2Tool(rawValue: rawTool) else {
                throw LioV4AnswerBlockV2ValidationError(code: .unregisteredTool, path: "\(ePath).tool", message: "unregistered tool")
            }
            if let authorizedTools, !authorizedTools.contains(tool) {
                throw LioV4AnswerBlockV2ValidationError(
                    code: .toolUnauthorized, path: "\(ePath).tool", message: "tool \(tool.rawValue) is not authorized"
                )
            }
            let paramsRef: String?
            if let rawRef = dict["parameters_ref"], !(rawRef is NSNull) {
                paramsRef = try requireUUID(rawRef, path: "\(ePath).parameters_ref")
            } else {
                paramsRef = nil
            }
            let entry = LioV4AnswerBlockV2ToolEntry(tool: tool, parametersRef: paramsRef)
            guard seen.insert(entry).inserted else {
                throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: ePath, message: "duplicate tool entry")
            }
            entries.append(entry)
        }
        return .toolActionStrip(LioV4AnswerBlockV2ToolActionStripBlock(blockId: blockId, entries: entries))
    }

    private static func validateInlineWidget(
        _ blk: [String: Any],
        blockId: String,
        now: Date,
        path: String,
        allowNaturalExpiry: Bool = false
    ) throws -> LioV4AnswerBlockV2Block {
        try requireExactKeys(blk, allowed: widgetAllowedKeys, required: widgetAllowedKeys, path: path)
        guard let rawWidget = blk["widget"] as? String, let widget = LioV4AnswerBlockV2WidgetKind(rawValue: rawWidget) else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(path).widget", message: "invalid widget kind")
        }
        let snapshotRef = try requireUUID(blk["snapshot_ref"], path: "\(path).snapshot_ref")
        let (obsStr, obsDate) = try requireRFC3339(blk["observed_at"], path: "\(path).observed_at")
        let (expStr, expDate) = try requireRFC3339(blk["expires_at"], path: "\(path).expires_at")
        if allowNaturalExpiry {
            guard expDate > obsDate else {
                throw LioV4AnswerBlockV2ValidationError(
                    code: .invalidTimeWindow, path: "\(path).expires_at", message: "expires_at must be strictly after observed_at"
                )
            }
        } else {
            guard expDate > now else {
                throw LioV4AnswerBlockV2ValidationError(code: .expiredWidget, path: "\(path).expires_at", message: "inline_widget is expired")
            }
            guard expDate > obsDate else {
                throw LioV4AnswerBlockV2ValidationError(
                    code: .invalidTimeWindow, path: "\(path).expires_at", message: "expires_at must be strictly after observed_at"
                )
            }
        }
        return .inlineWidget(LioV4AnswerBlockV2InlineWidgetBlock(
            blockId: blockId,
            widget: widget,
            snapshotRef: snapshotRef,
            observedAt: obsStr,
            observedAtDate: obsDate,
            expiresAt: expStr,
            expiresAtDate: expDate
        ))
    }

    private static func validateVerifiedLinkCard(
        _ blk: [String: Any],
        blockId: String,
        now: Date,
        path: String,
        allowNaturalExpiry: Bool = false
    ) throws -> LioV4AnswerBlockV2Block {
        try requireExactKeys(blk, allowed: verifiedLinkAllowedKeys, required: verifiedLinkAllowedKeys, path: path)
        let evidenceRef = try requireUUID(blk["evidence_ref"], path: "\(path).evidence_ref")
        let targetRef = try requireUUID(blk["target_ref"], path: "\(path).target_ref")
        let policyRef = try requireUUID(blk["policy_ref"], path: "\(path).policy_ref")
        guard let rawScope = blk["scope"] as? String, let scope = LioV4AnswerBlockV2LinkScope(rawValue: rawScope) else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(path).scope", message: "invalid link scope")
        }
        let label = try requireSafeString(blk["label"], maxLength: 96, path: "\(path).label")
        guard (blk["action"] as? String) == "review_source" else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(path).action", message: "action must be review_source")
        }
        let (expStr, expDate) = try requireRFC3339(blk["expires_at"], path: "\(path).expires_at")
        if !allowNaturalExpiry {
            guard expDate > now else {
                throw LioV4AnswerBlockV2ValidationError(code: .expiredBlock, path: "\(path).expires_at", message: "verified_link_card is expired")
            }
        }
        return .verifiedLinkCard(LioV4AnswerBlockV2VerifiedLinkCardBlock(
            blockId: blockId,
            evidenceRef: evidenceRef,
            targetRef: targetRef,
            linkScope: scope,
            label: label,
            expiresAt: expStr,
            expiresAtDate: expDate,
            policyRef: policyRef
        ))
    }

    private static func validateCommerceActionCard(
        _ blk: [String: Any],
        blockId: String,
        now: Date,
        path: String,
        allowNaturalExpiry: Bool = false
    ) throws -> LioV4AnswerBlockV2Block {
        try requireExactKeys(blk, allowed: commerceAllowedKeys, required: commerceAllowedKeys, path: path)
        guard let rawCat = blk["category"] as? String, let category = LioV4AnswerBlockV2CommerceCategory(rawValue: rawCat) else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(path).category", message: "invalid category")
        }
        let offerRef = try requireUUID(blk["offer_ref"], path: "\(path).offer_ref")
        let targetRef = try requireUUID(blk["target_ref"], path: "\(path).target_ref")
        let cancellationRef = try requireUUID(blk["cancellation_ref"], path: "\(path).cancellation_ref")
        let policyRef = try requireUUID(blk["policy_ref"], path: "\(path).policy_ref")
        guard isExactBool(blk["partner"]) == true else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(path).partner", message: "partner must be true")
        }
        let seller = try requireSafeString(blk["seller"], maxLength: 96, path: "\(path).seller")
        let mor = try requireSafeString(blk["mor"], maxLength: 96, path: "\(path).mor")
        guard let rawSuit = blk["suitability"] as? String, let suitability = LioV4AnswerBlockV2Suitability(rawValue: rawSuit) else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(path).suitability", message: "invalid suitability")
        }
        guard (blk["action"] as? String) == "review_partner" else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(path).action", message: "action must be review_partner")
        }
        let (expStr, expDate) = try requireRFC3339(blk["expires_at"], path: "\(path).expires_at")
        // ADR-0018 R11: official-exclusive venues forbid commerce_action_card even when expired.
        if LioV4AnswerBlockV2Identity.isOfficialExclusiveTarget(targetRef: targetRef, seller: seller, mor: mor) {
            throw LioV4AnswerBlockV2ValidationError(
                code: .officialExclusiveCommerceForbidden,
                path: path,
                message: "official-exclusive venue forbids commerce_action_card"
            )
        }
        if !allowNaturalExpiry {
            guard expDate > now else {
                throw LioV4AnswerBlockV2ValidationError(code: .expiredCommerceOffer, path: "\(path).expires_at", message: "commerce offer is expired")
            }
        }
        return .commerceActionCard(LioV4AnswerBlockV2CommerceActionCardBlock(
            blockId: blockId,
            category: category,
            offerRef: offerRef,
            targetRef: targetRef,
            partner: true,
            seller: seller,
            mor: mor,
            cancellationRef: cancellationRef,
            suitability: suitability,
            expiresAt: expStr,
            expiresAtDate: expDate,
            policyRef: policyRef
        ))
    }

    // MARK: - Primitive Validators

    private static func validateSlot(
        _ raw: Any?,
        path: String,
        batchSlots: inout [SlotKey: String]
    ) throws -> LioV4AnswerBlockV2Slot {
        guard let dict = raw as? [String: Any] else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: path, message: "slot must be object")
        }
        try requireExactKeys(dict, allowed: slotAllowedKeys, required: slotAllowedKeys, path: path)
        let listId = try requireUUID(dict["list_id"], path: "\(path).list_id")
        let ordinal = try requireStrictInt(dict["ordinal"], lo: 1, hi: 128, path: "\(path).ordinal")
        let itemRef = try requireUUID(dict["item_ref"], path: "\(path).item_ref")
        let key = SlotKey(listId: listId, ordinal: ordinal)
        if let prev = batchSlots[key], prev != itemRef {
            throw LioV4AnswerBlockV2ValidationError(code: .duplicateSlot, path: path, message: "slot bound to conflicting item_ref")
        }
        batchSlots[key] = itemRef
        return LioV4AnswerBlockV2Slot(listId: listId, ordinal: ordinal, itemRef: itemRef)
    }

    private static func validatePlace(
        _ raw: Any?,
        release: LioV4AnswerBlockV2Release,
        path: String,
        batchSlots: inout [SlotKey: String]
    ) throws -> LioV4AnswerBlockV2Place {
        guard let dict = raw as? [String: Any] else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: path, message: "place must be object")
        }
        try requireExactKeys(dict, allowed: placeAllowedKeys, required: placeAllowedKeys, path: path)
        let slot = try validateSlot(dict["slot"], path: "\(path).slot", batchSlots: &batchSlots)
        let placeRef = try requireUUID(dict["place_ref"], path: "\(path).place_ref")
        let name = try requireSafeString(dict["name"], maxLength: 96, path: "\(path).name")
        let areaLabel = try requireSafeString(dict["area_label"], maxLength: 96, path: "\(path).area_label")

        guard let rawMedia = dict["media"] as? [Any], rawMedia.count <= 3 else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(path).media", message: "media must have 0..3 items")
        }
        var media: [LioV4AnswerBlockV2Media] = []
        var seenMedia = Set<LioV4AnswerBlockV2Media>()
        for (idx, item) in rawMedia.enumerated() {
            let mPath = "\(path).media[\(idx)]"
            guard let mDict = item as? [String: Any] else {
                throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: mPath, message: "media item must be object")
            }
            try requireExactKeys(mDict, allowed: mediaAllowedKeys, required: mediaAllowedKeys, path: mPath)
            let creditRef = try requireUUID(mDict["credit_ref"], path: "\(mPath).credit_ref")
            guard let labelRaw = mDict["label"] as? String, let label = LioV4AnswerBlockV2MediaLabel(rawValue: labelRaw) else {
                throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(mPath).label", message: "invalid media label")
            }
            let assetRef = try requireUUID(mDict["asset_ref"], path: "\(mPath).asset_ref")
            let entry = LioV4AnswerBlockV2Media(creditRef: creditRef, label: label, assetRef: assetRef)
            guard seenMedia.insert(entry).inserted else {
                throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: mPath, message: "duplicate media entry")
            }
            media.append(entry)
        }

        guard let rawActions = dict["actions"] as? [Any], rawActions.count <= 4 else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: "\(path).actions", message: "actions must have 0..4 items")
        }
        var actions: [LioV4AnswerBlockV2PlaceAction] = []
        var seenActions = Set<LioV4AnswerBlockV2PlaceAction>()
        for (idx, item) in rawActions.enumerated() {
            let aPath = "\(path).actions[\(idx)]"
            guard let rawAction = item as? String, let action = LioV4AnswerBlockV2PlaceAction(rawValue: rawAction) else {
                throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: aPath, message: "invalid place action")
            }
            if release == .progressive && !action.isReadOnly {
                throw LioV4AnswerBlockV2ValidationError(
                    code: .progressiveWriteAction, path: aPath, message: "progressive release forbids write action \(action.rawValue)"
                )
            }
            guard seenActions.insert(action).inserted else {
                throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: aPath, message: "duplicate action")
            }
            actions.append(action)
        }

        return LioV4AnswerBlockV2Place(
            slot: slot, placeRef: placeRef, name: name, areaLabel: areaLabel, media: media, actions: actions
        )
    }

    private static func requireExactKeys(
        _ dict: [String: Any],
        allowed: Set<String>,
        required: Set<String>,
        path: String
    ) throws {
        let keys = Set(dict.keys)
        let extra = keys.subtracting(allowed)
        if !extra.isEmpty {
            throw LioV4AnswerBlockV2ValidationError(
                code: .additionalProperty, path: path, message: "unexpected properties: \(extra.sorted().joined(separator: ", "))"
            )
        }
        let missing = required.subtracting(keys)
        if !missing.isEmpty {
            throw LioV4AnswerBlockV2ValidationError(
                code: .schemaViolation, path: path, message: "missing required properties: \(missing.sorted().joined(separator: ", "))"
            )
        }
    }

    private static func isExactBool(_ raw: Any?) -> Bool? {
        guard let num = raw as? NSNumber else { return nil }
        guard CFGetTypeID(num) == CFBooleanGetTypeID() else { return nil }
        return num.boolValue
    }

    private static func requireStrictInt(_ raw: Any?, lo: Int, hi: Int, path: String) throws -> Int {
        guard let num = raw as? NSNumber, CFGetTypeID(num) != CFBooleanGetTypeID() else {
            throw LioV4AnswerBlockV2ValidationError(code: .invalidType, path: path, message: "expected integer")
        }
        let doubleVal = num.doubleValue
        guard doubleVal.isFinite, doubleVal >= Double(lo), doubleVal <= Double(hi), doubleVal.rounded(.towardZero) == doubleVal else {
            throw LioV4AnswerBlockV2ValidationError(code: .invalidType, path: path, message: "integer out of range [\(lo), \(hi)]")
        }
        let intVal = num.intValue
        guard (lo...hi).contains(intVal), Double(intVal) == doubleVal else {
            throw LioV4AnswerBlockV2ValidationError(code: .invalidType, path: path, message: "integer out of range [\(lo), \(hi)]")
        }
        return intVal
    }

    private static func requireUUID(_ raw: Any?, path: String) throws -> String {
        guard let str = raw as? String, isLowercaseUUID(str) else {
            throw LioV4AnswerBlockV2ValidationError(code: .invalidUUID, path: path, message: "expected canonical lowercase UUID")
        }
        return str
    }

    public static func isLowercaseUUID(_ value: String) -> Bool {
        let bytes = Array(value.utf8)
        guard bytes.count == 36 else { return false }
        for (i, b) in bytes.enumerated() {
            if i == 8 || i == 13 || i == 18 || i == 23 {
                if b != 45 { return false } // '-'
            } else {
                let isDigit = (48...57).contains(b)
                let isLowerHex = (97...102).contains(b)
                if !isDigit && !isLowerHex { return false }
            }
        }
        return true
    }

    private static func requireSafeString(_ raw: Any?, maxLength: Int, path: String) throws -> String {
        guard let str = raw as? String else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: path, message: "expected string")
        }
        let scalarCount = str.unicodeScalars.count
        guard (1...maxLength).contains(scalarCount) else {
            throw LioV4AnswerBlockV2ValidationError(code: .schemaViolation, path: path, message: "string length out of 1..\(maxLength)")
        }
        let nsRange = NSRange(str.startIndex..., in: str)
        if rawURLRegex.firstMatch(in: str, range: nsRange) != nil {
            throw LioV4AnswerBlockV2ValidationError(code: .rawURL, path: path, message: "raw URL or mailto:/tel: forbidden")
        }
        for scalar in str.unicodeScalars {
            let v = scalar.value
            if v <= 0x1F || v == 0x7F || (0x202A...0x202E).contains(v) || (0x2066...0x2069).contains(v) || v == 0x3C || v == 0x3E {
                throw LioV4AnswerBlockV2ValidationError(
                    code: .invalidControlOrBiDi, path: path, message: "control/BiDi/angle-bracket character forbidden"
                )
            }
        }
        return str
    }

    private static func requireRFC3339(_ raw: Any?, path: String) throws -> (String, Date) {
        guard let str = raw as? String, str.utf8.count <= 36 else {
            throw LioV4AnswerBlockV2ValidationError(code: .invalidTimeWindow, path: path, message: "invalid RFC3339 string")
        }
        let range = NSRange(str.startIndex..., in: str)
        guard rfc3339Regex.firstMatch(in: str, range: range) != nil else {
            throw LioV4AnswerBlockV2ValidationError(code: .invalidTimeWindow, path: path, message: "malformed RFC3339 date-time")
        }
        // Normalize lowercase `t`/`z` so Swift matches Python `datetime.fromisoformat` / RFC 3339.
        let normalized = str.uppercased()
        let fFrac = ISO8601DateFormatter()
        fFrac.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        if let date = fFrac.date(from: normalized) {
            return (str, date)
        }
        let fBasic = ISO8601DateFormatter()
        fBasic.formatOptions = [.withInternetDateTime]
        if let date = fBasic.date(from: normalized) {
            return (str, date)
        }
        throw LioV4AnswerBlockV2ValidationError(code: .invalidTimeWindow, path: path, message: "unparseable RFC3339 date-time")
    }
}
