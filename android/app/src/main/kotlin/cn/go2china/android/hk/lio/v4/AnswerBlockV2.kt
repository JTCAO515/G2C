package cn.go2china.android.hk.lio.v4

import cn.go2china.android.i18n.G2CCopy
import cn.go2china.android.i18n.G2CLocale
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.JsonParseException
import com.google.gson.JsonParser
import com.google.gson.Strictness
import com.google.gson.stream.JsonReader
import com.google.gson.stream.JsonToken
import java.io.IOException
import java.nio.ByteBuffer
import java.security.MessageDigest
import java.text.Normalizer
import java.time.Instant
import java.time.OffsetDateTime
import java.time.format.DateTimeParseException
import java.util.UUID

/**
 * Build 109/110 Closed `AnswerBlock.v2` (`blocks.1`) Protocol Model, Fail-Closed Validator,
 * Expired Time-Limited Card Degrader, Deterministic UUIDv5 Identity Helpers, and
 * ADR-0018 R11 Official-Exclusive 10-Venue Zero-Commission Neutrality Gate.
 *
 * Byte-for-byte parity with:
 * - `contracts/ui/AnswerBlock-v2.schema.json` (locked SHA-256: 45ec72295b88c501c5924376c7b448c5c4ca618f3a3896f062834df6f00e69ef)
 * - `contracts/ui/AnswerBlock-v2.examples.json`
 * - `backend/cj_api/lio_v4/answer_block_v2.py`
 * - `ios/Modules/CJMessageClient/Sources/CJMessageHTTP/LioV4/LioV4AnswerBlockV2.swift`
 */
object AnswerBlockV2Identity {
    const val SCHEMA_VERSION = "AnswerBlock.v2"
    const val LOCKED_SCHEMA_SHA256 = "45ec72295b88c501c5924376c7b448c5c4ca618f3a3896f062834df6f00e69ef"
    const val MAX_PAYLOAD_UTF8_BYTES = 262_144
    const val MAX_BLOCKS_PER_BATCH = 24
    const val EXPECTED_PLACE_THUMB_COUNT = 474
    const val EXPECTED_OFFICIAL_EXCLUSIVE_COUNT = 30

    private val PLACE_REF_NAMESPACE = UUID.fromString("5e3d4c2b-1a0f-4e7d-8c6b-0f1e2d3c4b5a")
    private val PLACE_THUMB_ASSET_NAMESPACE = UUID.fromString("6f4e5d3c-2b1a-4f8e-9d7c-1a2b3c4d5e6f")
    private val PLACE_THUMB_CREDIT_NAMESPACE = UUID.fromString("7a5b6c4d-3e2f-4a9b-8c6d-2b3c4d5e6f7a")
    private val OFFICIAL_VENUE_TARGET_NAMESPACE = UUID.fromString("8b6c7d5e-4f3a-4b0c-9d7e-3c4d5e6f7a8b")
    private val DEGRADED_BLOCK_NAMESPACE = UUID.fromString("9c7d8e6f-5a4b-4c1d-8e9f-4d5e6f7a8b9c")

    /** Exact 30 official-exclusive venue IDs aligned 1:1 with `booking-rules.v1.json` & ADR-0018 R11. */
    val OFFICIAL_EXCLUSIVE_VENUE_IDS: List<String> = listOf(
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
    )

    /** Canonical place IDs corresponding to the 30 official-exclusive attractions. */
    val OFFICIAL_EXCLUSIVE_PLACE_IDS: List<String> = listOf(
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
        "pl_dy_sanxingdui",
        "pl_nj_nanjing_bowuyuan",
        "pl_nj_zhongshanling",
        "pl_nj_yunan_tongbao_jinianguan",
        "pl_xm_gulangyu_ferry",
        "pl_xm_xiamen_daxue",
        "pl_hz_lingyin_feilaifeng",
        "pl_hz_liangzhu_yizhi",
        "pl_hz_zhejiang_bowuguan",
        "pl_wh_hubei_bowuguan",
        "pl_cs_hunan_bowuyuan",
        "pl_dh_mogaoku",
        "pl_ls_budalagong",
        "pl_bj_yonghegong",
        "pl_sh_tianwenguan",
        "pl_gz_guangdong_bowuguan",
        "pl_zz_henan_bowuyuan",
        "pl_lj_yulong_xueshan_suodao",
        "pl_cq_sanxia_bowuguan",
    )

    private val OFFICIAL_EXCLUSIVE_SELLER_TOKENS: List<String> = listOf(
        "故宫博物院", "故宫", "紫禁城", "the palace museum", "palace museum", "palacemuseum",
        "forbidden city", "forbiddencity", "cite interdite", "verbotene stadt", "запретный город", "자금성",
        "中国国家博物馆", "国家博物馆", "国博", "national museum of china", "national museum",
        "毛主席纪念堂", "chairman mao memorial hall", "chairman mao memorial",
        "chairman mao mausoleum", "mao mausoleum", "mausoleum of mao zedong",
        "天安门城楼", "天安门广场", "天安门",
        "tiananmen rostrum", "tian'anmen rostrum", "tiananmen gate tower", "tian'anmen gate tower",
        "tiananmen square", "tian'anmen square", "tiananmen", "tian'anmen",
        "陕西历史博物馆本馆", "陕西历史博物馆", "陕历博", "shaanxi history museum",
        "恭王府博物馆", "恭王府",
        "prince kung's palace museum", "prince kung's mansion",
        "prince gong's mansion museum", "prince gong's mansion", "prince gong mansion",
        "西安碑林博物馆", "西安碑林", "碑林博物馆", "碑林",
        "xi'an beilin museum", "beilin museum", "forest of stone steles", "forest of steles",
        "成都博物馆", "成博", "chengdu museum",
        "上海博物馆东馆", "上博东馆", "shanghai museum east",
        "苏州博物馆本馆", "苏博本馆", "suzhou museum main", "i.m. pei museum",
        "三星堆博物馆", "三星堆", "sanxingdui museum", "sanxingdui",
        "南京博物院", "南博", "nanjing museum",
        "南京中山陵", "中山陵", "sun yat-sen mausoleum",
        "南京大屠杀遇难同胞纪念馆", "江东门纪念馆", "nanjing massacre memorial",
        "鼓浪屿轮渡", "鼓浪屿船票", "厦门轮渡", "gulangyu ferry", "kulangsu ferry",
        "厦门大学思明校区", "厦门大学", "xiamen university",
        "灵隐飞来峰景区", "灵隐寺", "飞来峰", "lingyin temple", "feilai peak",
        "良渚古城遗址公园", "良渚古城", "liangzhu ruins",
        "浙江省博物馆之江馆区", "浙博之江馆", "浙江省博物馆", "zhejiang provincial museum",
        "湖北省博物馆", "湖北省博", "鄂博", "hubei provincial museum",
        "湖南博物院", "湖南省博物馆", "湘博", "hunan museum", "hunan provincial museum",
        "敦煌莫高窟", "莫高窟", "mogao caves", "mogao grottoes",
        "拉萨布达拉宫", "布达拉宫", "potala palace",
        "北京雍和宫", "雍和宫", "lama temple", "yonghegong",
        "上海天文馆", "临港天文馆", "shanghai astronomy museum", "shanghai planetarium",
        "广东省博物馆", "粤博", "guangdong museum", "guangdong provincial museum",
        "河南博物院", "河南省博物馆", "豫博", "henan museum", "henan provincial museum",
        "玉龙雪山冰川公园大索道", "玉龙雪山大索道", "jade dragon snow mountain cableway", "yulong snow mountain cableway",
        "重庆中国三峡博物馆", "三峡博物馆", "three gorges museum",
    )

    val OFFICIAL_EXCLUSIVE_TARGET_REFS: Set<String> = buildSet {
        OFFICIAL_EXCLUSIVE_VENUE_IDS.forEach { add(officialVenueTargetRef(it)) }
        OFFICIAL_EXCLUSIVE_PLACE_IDS.forEach { add(placeRef(it)) }
    }

    /** RFC 4122 UUIDv5 (SHA-1) producing identical lowercase UUIDs to Python `uuid5` and Swift `uuidV5`. */
    fun uuidV5(namespace: UUID, name: String): String {
        val nsBytes = ByteBuffer.allocate(16)
            .putLong(namespace.mostSignificantBits)
            .putLong(namespace.leastSignificantBits)
            .array()
        val digest = MessageDigest.getInstance("SHA-1").run {
            update(nsBytes)
            update(name.toByteArray(Charsets.UTF_8))
            digest()
        }
        val bytes = digest.copyOf(16)
        bytes[6] = ((bytes[6].toInt() and 0x0F) or 0x50).toByte()
        bytes[8] = ((bytes[8].toInt() and 0x3F) or 0x80).toByte()
        return buildString(36) {
            bytes.forEachIndexed { i, b ->
                if (i == 4 || i == 6 || i == 8 || i == 10) append('-')
                append("%02x".format(b.toInt() and 0xFF))
            }
        }
    }

    fun placeRef(placeId: String): String =
        uuidV5(PLACE_REF_NAMESPACE, "g2c:place:$placeId")

    fun placeThumbAssetRef(placeId: String, jpgFilename: String): String =
        uuidV5(PLACE_THUMB_ASSET_NAMESPACE, "g2c:place_thumb:$placeId:$jpgFilename")

    fun placeThumbCreditRef(placeId: String, label: String = "illustration"): String =
        uuidV5(PLACE_THUMB_CREDIT_NAMESPACE, "g2c:place_thumb_credit:$placeId:$label")

    fun officialVenueTargetRef(venueId: String): String =
        uuidV5(OFFICIAL_VENUE_TARGET_NAMESPACE, "g2c:official_venue:$venueId")

    internal fun degradedBlockId(originalId: String, index: Int): String =
        uuidV5(DEGRADED_BLOCK_NAMESPACE, "expired:$originalId:$index")

    private fun normalizeOfficialText(text: String): String {
        val nfkc = Normalizer.normalize(text, Normalizer.Form.NFKC)
        val folded = buildString(nfkc.length) {
            for (ch in nfkc) {
                when {
                    ch in setOf('\u2018', '\u2019', '\u02BC', '\uFF07', '`') -> append('\'')
                    ch in '\u00C0'..'\u024F' || ch in '\u1E00'..'\u1EFF' -> {
                        val decomposed = Normalizer.normalize(ch.toString(), Normalizer.Form.NFD)
                        for (d in decomposed) {
                            if (Character.getType(d).toByte() != Character.NON_SPACING_MARK) append(d)
                        }
                    }
                    else -> append(ch)
                }
            }
        }
        return folded.trim().replace(Regex("\\s+"), " ").lowercase()
    }

    fun isOfficialExclusiveTarget(targetRef: String, seller: String, mor: String): Boolean {
        if (targetRef in OFFICIAL_EXCLUSIVE_TARGET_REFS) return true
        val haystack = normalizeOfficialText("$seller $mor")
        return OFFICIAL_EXCLUSIVE_SELLER_TOKENS.any { it in haystack }
    }
}

// ---------------------------------------------------------------------------
// Canonical Validation Error Codes (20 codes, 1:1 with AnswerBlock-v2.examples.json)
// ---------------------------------------------------------------------------

enum class AnswerBlockV2ErrorCode(val wire: String) {
    PAYLOAD_TOO_LARGE("payload_too_large"),
    RAW_URL("raw_url"),
    INVALID_CONTROL_OR_BIDI("invalid_control_or_bidi"),
    INVALID_UUID("invalid_uuid"),
    INVALID_TYPE("invalid_type"),
    PROGRESSIVE_WRITE_ACTION("progressive_write_action"),
    DUPLICATE_BLOCK_ID("duplicate_block_id"),
    DUPLICATE_SLOT("duplicate_slot"),
    SLOT_ORDER_INVALID("slot_order_invalid"),
    MIXED_LIST_ID("mixed_list_id"),
    INVALID_DAY_SEQUENCE("invalid_day_sequence"),
    EXPIRED_WIDGET("expired_widget"),
    EXPIRED_COMMERCE_OFFER("expired_commerce_offer"),
    EXPIRED_BLOCK("expired_block"),
    INVALID_TIME_WINDOW("invalid_time_window"),
    UNREGISTERED_TOOL("unregistered_tool"),
    TOOL_UNAUTHORIZED("tool_unauthorized"),
    OFFICIAL_EXCLUSIVE_COMMERCE_FORBIDDEN("official_exclusive_commerce_forbidden"),
    ADDITIONAL_PROPERTY("additional_property"),
    SCHEMA_VIOLATION("schema_violation"),
}

class AnswerBlockV2ValidationException(
    val code: AnswerBlockV2ErrorCode,
    val path: String = "$",
    override val message: String,
) : IllegalArgumentException("[${code.wire}] $path: $message")

// ---------------------------------------------------------------------------
// Closed Schema Types (9 Block Kinds + 22 Registered Tools)
// ---------------------------------------------------------------------------

enum class AnswerBlockV2Risk(val wire: String) {
    R0("R0"), R1("R1"), R2("R2"), R3("R3");

    val isProgressiveAllowed: Boolean get() = this == R0 || this == R1

    companion object {
        fun fromWire(raw: String): AnswerBlockV2Risk? = entries.firstOrNull { it.wire == raw }
    }
}

enum class AnswerBlockV2Release(val wire: String) {
    PROGRESSIVE("progressive"),
    VERIFIED_BATCH("verified_batch");

    companion object {
        fun fromWire(raw: String): AnswerBlockV2Release? = entries.firstOrNull { it.wire == raw }
    }
}

/** Closed 22-tool enum byte-for-byte aligned with `AnswerBlock-v2.schema.json` `$defs.tool`. */
enum class AnswerBlockV2Tool(val wire: String) {
    SHOW_CARDS("show-cards"),
    TRANSLATION("translation"),
    FACE_TO_FACE("face-to-face"),
    TAXI("taxi"),
    METRO_GUIDE("metro-guide"),
    TRANSPORT("transport"),
    HOTELS("hotels"),
    EAT_PLAY("eat-play"),
    CONVENIENCE("convenience"),
    MONEY("money"),
    NEARBY("nearby"),
    ATTRACTION_BOOKING("attraction-booking"),
    MENU_ORDER("menu-order"),
    PAYMENT_GUIDE("payment-guide"),
    CURRENCY("currency"),
    RETURN_HOTEL("return-hotel"),
    ARRIVAL("arrival"),
    REMINDERS("reminders"),
    ROADBOOK("roadbook"),
    LOCAL_SUPPORT("local-support"),
    SCAN("scan"),
    PICKS("picks");

    companion object {
        fun fromWire(raw: String): AnswerBlockV2Tool? = entries.firstOrNull { it.wire == raw }
    }
}

data class AnswerBlockV2Slot(val listId: String, val ordinal: Int, val itemRef: String)

sealed interface AnswerBlockV2Run {
    data class Text(val text: String) : AnswerBlockV2Run
    data class Entity(val label: String, val slot: AnswerBlockV2Slot) : AnswerBlockV2Run
    data class Cite(val label: String, val evidenceRef: String) : AnswerBlockV2Run
}

enum class AnswerBlockV2MediaLabel(val wire: String) {
    ILLUSTRATION("illustration"),
    LICENSED_PHOTO("licensed_photo");

    companion object {
        fun fromWire(raw: String): AnswerBlockV2MediaLabel? = entries.firstOrNull { it.wire == raw }
    }
}

data class AnswerBlockV2Media(val creditRef: String, val label: AnswerBlockV2MediaLabel, val assetRef: String)

enum class AnswerBlockV2PlaceAction(val wire: String) {
    PROPOSE_STOP("propose_stop"),
    PROPOSE_WISH("propose_wish"),
    SHOW_DRIVER("show_driver"),
    NAVIGATE("navigate"),
    FOCUS("focus");

    val isReadOnly: Boolean get() = this == FOCUS || this == NAVIGATE

    companion object {
        fun fromWire(raw: String): AnswerBlockV2PlaceAction? = entries.firstOrNull { it.wire == raw }
    }
}

data class AnswerBlockV2Place(
    val slot: AnswerBlockV2Slot,
    val placeRef: String,
    val name: String,
    val areaLabel: String,
    val media: List<AnswerBlockV2Media>,
    val actions: List<AnswerBlockV2PlaceAction>,
)

enum class AnswerBlockV2SegmentPurpose(val wire: String) {
    VISIT("visit"), TRANSFER("transfer"), REST("rest"), ARRIVAL("arrival"), DEPARTURE("departure");

    companion object {
        fun fromWire(raw: String): AnswerBlockV2SegmentPurpose? = entries.firstOrNull { it.wire == raw }
    }
}

data class AnswerBlockV2DaySegment(
    val legRef: String,
    val cityKey: String,
    val cityLabel: String,
    val stops: List<AnswerBlockV2Slot>,
    val purpose: AnswerBlockV2SegmentPurpose,
)

data class AnswerBlockV2Day(val day: Int, val segments: List<AnswerBlockV2DaySegment>)

data class AnswerBlockV2ToolEntry(val tool: AnswerBlockV2Tool, val parametersRef: String?)

enum class AnswerBlockV2WidgetKind(val wire: String) {
    WEATHER("weather"), FX("fx"), ROUTE("route"), REMINDER("reminder");

    companion object {
        fun fromWire(raw: String): AnswerBlockV2WidgetKind? = entries.firstOrNull { it.wire == raw }
    }
}

enum class AnswerBlockV2LinkScope(val wire: String) {
    OFFICIAL_ONLY("official_only"), SOURCE("source");

    companion object {
        fun fromWire(raw: String): AnswerBlockV2LinkScope? = entries.firstOrNull { it.wire == raw }
    }
}

enum class AnswerBlockV2CommerceCategory(val wire: String) {
    HOTEL("hotel"), FLIGHT("flight"), PICKUP("pickup"), CONNECTIVITY("connectivity"), LOCAL_SERVICE("local_service");

    companion object {
        fun fromWire(raw: String): AnswerBlockV2CommerceCategory? = entries.firstOrNull { it.wire == raw }
    }
}

enum class AnswerBlockV2Suitability(val wire: String) {
    VERIFIED("verified"), UNKNOWN("unknown");

    companion object {
        fun fromWire(raw: String): AnswerBlockV2Suitability? = entries.firstOrNull { it.wire == raw }
    }
}

sealed interface AnswerBlockV2Block {
    val blockId: String
    val kindName: String

    data class Prose(override val blockId: String, val runs: List<AnswerBlockV2Run>) : AnswerBlockV2Block {
        override val kindName: String = "prose"
        val plainText: String
            get() = runs.joinToString("") { run ->
                when (run) {
                    is AnswerBlockV2Run.Text -> run.text
                    is AnswerBlockV2Run.Entity -> run.label
                    is AnswerBlockV2Run.Cite -> "[${run.label}]"
                }
            }
    }

    data class PlaceCard(override val blockId: String, val place: AnswerBlockV2Place) : AnswerBlockV2Block {
        override val kindName: String = "place_card"
    }

    data class PlaceCarousel(override val blockId: String, val places: List<AnswerBlockV2Place>) : AnswerBlockV2Block {
        override val kindName: String = "place_carousel"
    }

    data class TripDraftCard(
        override val blockId: String,
        val draftRef: String,
        val planRevision: Int,
        val days: List<AnswerBlockV2Day>,
        val action: String = "review_draft",
        val dayCount: Int,
        val verifiedPlanRef: String,
        val transferRefs: List<String>,
    ) : AnswerBlockV2Block {
        override val kindName: String = "trip_draft_card"
    }

    data class TripDiffCard(
        override val blockId: String,
        val proposalRef: String,
        val expiresAt: String,
        val expiresAtInstant: Instant,
        val changeCount: Int,
        val action: String = "review_diff",
        val journeyRef: String,
        val readSetRef: String,
        val diffVersion: String = "journey-diff.2",
    ) : AnswerBlockV2Block {
        override val kindName: String = "trip_diff_card"
    }

    data class ToolActionStrip(
        override val blockId: String,
        val entries: List<AnswerBlockV2ToolEntry>,
    ) : AnswerBlockV2Block {
        override val kindName: String = "tool_action_strip"
    }

    data class InlineWidget(
        override val blockId: String,
        val widget: AnswerBlockV2WidgetKind,
        val snapshotRef: String,
        val observedAt: String,
        val observedAtInstant: Instant,
        val expiresAt: String,
        val expiresAtInstant: Instant,
    ) : AnswerBlockV2Block {
        override val kindName: String = "inline_widget"
    }

    data class VerifiedLinkCard(
        override val blockId: String,
        val evidenceRef: String,
        val targetRef: String,
        val scope: AnswerBlockV2LinkScope,
        val label: String,
        val expiresAt: String,
        val expiresAtInstant: Instant,
        val action: String = "review_source",
        val policyRef: String,
    ) : AnswerBlockV2Block {
        override val kindName: String = "verified_link_card"
        val isOfficialExclusive: Boolean
            get() = scope == AnswerBlockV2LinkScope.OFFICIAL_ONLY || targetRef in AnswerBlockV2Identity.OFFICIAL_EXCLUSIVE_TARGET_REFS
    }

    data class CommerceActionCard(
        override val blockId: String,
        val category: AnswerBlockV2CommerceCategory,
        val offerRef: String,
        val targetRef: String,
        val partner: Boolean = true,
        val seller: String,
        val mor: String,
        val cancellationRef: String,
        val suitability: AnswerBlockV2Suitability,
        val expiresAt: String,
        val expiresAtInstant: Instant,
        val action: String = "review_partner",
        val policyRef: String,
    ) : AnswerBlockV2Block {
        override val kindName: String = "commerce_action_card"
    }
}

data class AnswerBlockV2Batch(
    val schema: String = AnswerBlockV2Identity.SCHEMA_VERSION,
    val batchId: String,
    val viewRef: String,
    val revision: Int,
    val risk: AnswerBlockV2Risk,
    val release: AnswerBlockV2Release,
    val blocks: List<AnswerBlockV2Block>,
    val projectionId: String,
    val authorityRef: String,
) {
    val proseSummary: String
        get() = blocks.filterIsInstance<AnswerBlockV2Block.Prose>().joinToString("\n\n") { it.plainText }

    /**
     * Replaces naturally expired time-limited blocks (`commerce_action_card`, `inline_widget`,
     * `trip_diff_card`, `verified_link_card`) with localized expiry prose while preserving
     * ADR-0018 R11 zero-commission official-channel semantics for official-exclusive venues.
     */
    fun degradingExpiredBlocks(now: Instant = Instant.now(), locale: G2CLocale = G2CLocale.EN): AnswerBlockV2Batch {
        val existingIds = blocks.mapTo(mutableSetOf()) { it.blockId }
        val degraded = blocks.mapIndexed { idx, block ->
            when {
                block is AnswerBlockV2Block.CommerceActionCard && !block.expiresAtInstant.isAfter(now) -> {
                    val newId = nextReplacementId(block.blockId, idx, existingIds)
                    AnswerBlockV2Block.Prose(
                        blockId = newId,
                        runs = listOf(AnswerBlockV2Run.Text(G2CCopy.expiredCommerceNotice(locale))),
                    )
                }
                block is AnswerBlockV2Block.InlineWidget && !block.expiresAtInstant.isAfter(now) -> {
                    val newId = nextReplacementId(block.blockId, idx, existingIds)
                    AnswerBlockV2Block.Prose(
                        blockId = newId,
                        runs = listOf(AnswerBlockV2Run.Text(G2CCopy.expiredWidgetNotice(locale))),
                    )
                }
                block is AnswerBlockV2Block.TripDiffCard && !block.expiresAtInstant.isAfter(now) -> {
                    val newId = nextReplacementId(block.blockId, idx, existingIds)
                    AnswerBlockV2Block.Prose(
                        blockId = newId,
                        runs = listOf(AnswerBlockV2Run.Text(G2CCopy.expiredTripDiffNotice(locale))),
                    )
                }
                block is AnswerBlockV2Block.VerifiedLinkCard && !block.expiresAtInstant.isAfter(now) -> {
                    val newId = nextReplacementId(block.blockId, idx, existingIds)
                    val notice = if (block.isOfficialExclusive) {
                        "${block.label} · ${G2CCopy.officialChannelBadge(locale)} — ${G2CCopy.expiredOfficialLinkNotice(locale)}"
                    } else {
                        "${block.label} — ${G2CCopy.expiredSourceLinkNotice(locale)}"
                    }
                    AnswerBlockV2Block.Prose(
                        blockId = newId,
                        runs = listOf(AnswerBlockV2Run.Text(notice)),
                    )
                }
                else -> block
            }
        }
        return copy(blocks = degraded)
    }

    private fun nextReplacementId(originalId: String, index: Int, existingIds: MutableSet<String>): String {
        var candidate = AnswerBlockV2Identity.degradedBlockId(originalId, index)
        var salt = 0
        while (!existingIds.add(candidate)) {
            salt++
            candidate = AnswerBlockV2Identity.degradedBlockId("$originalId:$salt", index)
        }
        return candidate
    }
}

// ---------------------------------------------------------------------------
// ADR-0018 R11 Neutral Place Ranking (Zero Commission / Revenue Influence)
// ---------------------------------------------------------------------------

/** Allowlist-only place candidate containing ZERO commission, margin, payout, or partner-boost fields. */
data class NeutralPlaceCandidate(
    val placeId: String,
    val name: String,
    val areaLabel: String,
    val matchesIntent: Boolean = true,
    val available: Boolean = true,
    val isOfficial: Boolean = false,
    val travelerFitBps: Int = 8000,
    val distanceMeters: Int = 0,
    val visitMinutes: Int = 90,
    val verified: Boolean = true,
) {
    init {
        require(placeId.isNotBlank()) { "placeId is required" }
        require(travelerFitBps in 0..10_000) { "travelerFitBps must be in 0..10000" }
        require(distanceMeters >= 0) { "distanceMeters must be >= 0" }
        require(visitMinutes >= 0) { "visitMinutes must be >= 0" }
    }
}

object NeutralPlaceRanker {
    private val FORBIDDEN_REVENUE_SUBSTRINGS = listOf(
        "commission", "margin", "payout", "rev_share", "revshare", "kickback",
        "affiliate_fee", "bounty", "cpc", "cpa", "ecpm", "partner_boost", "sponsored",
    )

    fun isForbiddenRevenueKey(key: String): Boolean {
        val norm = key.lowercase()
        return FORBIDDEN_REVENUE_SUBSTRINGS.any { it in norm }
    }

    /** Projects an arbitrary map through strict allowlist, physically discarding all revenue/commission keys. */
    fun projectNeutral(raw: Map<String, Any?>): NeutralPlaceCandidate {
        val safe = raw.filterKeys { !isForbiddenRevenueKey(it) }
        return NeutralPlaceCandidate(
            placeId = (safe["place_id"] as? String).orEmpty(),
            name = (safe["name"] as? String).orEmpty(),
            areaLabel = (safe["area_label"] as? String).orEmpty(),
            matchesIntent = (safe["matches_intent"] as? Boolean) ?: true,
            available = (safe["available"] as? Boolean) ?: true,
            isOfficial = (safe["is_official"] as? Boolean) ?: false,
            travelerFitBps = (safe["traveler_fit_bps"] as? Number)?.toInt() ?: 8000,
            distanceMeters = (safe["distance_meters"] as? Number)?.toInt() ?: 0,
            visitMinutes = (safe["visit_minutes"] as? Number)?.toInt() ?: 90,
            verified = (safe["verified"] as? Boolean) ?: true,
        )
    }

    /** Deterministic traveler-centric ordering invariant under arbitrary commission permutations (R11). */
    fun rank(candidates: List<NeutralPlaceCandidate>): List<NeutralPlaceCandidate> =
        candidates.sortedWith(
            compareBy<NeutralPlaceCandidate>(
                { if (it.matchesIntent) 0 else 1 },
                { if (it.available) 0 else 1 },
                { if (it.isOfficial) 0 else 1 },
                { if (it.verified) 0 else 1 },
                { -it.travelerFitBps },
                { it.distanceMeters },
                { it.placeId },
            ),
        )
}

// ---------------------------------------------------------------------------
// Strict Closed Inbound Validator (100% Parity with Python & Swift)
// ---------------------------------------------------------------------------

object AnswerBlockV2Validator {
    private val ROOT_KEYS = setOf(
        "schema", "batch_id", "view_ref", "revision", "risk", "release", "blocks", "projection_id", "authority_ref",
    )
    private val SLOT_KEYS = setOf("list_id", "ordinal", "item_ref")
    private val MEDIA_KEYS = setOf("credit_ref", "label", "asset_ref")
    private val PLACE_KEYS = setOf("slot", "place_ref", "name", "area_label", "media", "actions")
    private val TOOL_ENTRY_KEYS = setOf("tool", "parameters_ref")
    private val DAY_KEYS = setOf("day", "segments")
    private val SEGMENT_KEYS = setOf("leg_ref", "city_key", "city_label", "stops", "purpose")
    private val PROSE_KEYS = setOf("kind", "block_id", "runs")
    private val PLACE_CARD_KEYS = setOf("kind", "block_id", "place")
    private val PLACE_CAROUSEL_KEYS = setOf("kind", "block_id", "places")
    private val TRIP_DRAFT_KEYS = setOf(
        "kind", "block_id", "draft_ref", "plan_revision", "days", "action", "day_count", "verified_plan_ref", "transfer_refs",
    )
    private val TRIP_DIFF_KEYS = setOf(
        "kind", "block_id", "proposal_ref", "expires_at", "change_count", "action", "journey_ref", "read_set_ref", "diff_version",
    )
    private val TOOL_STRIP_KEYS = setOf("kind", "block_id", "entries")
    private val WIDGET_KEYS = setOf("kind", "block_id", "widget", "snapshot_ref", "observed_at", "expires_at")
    private val VERIFIED_LINK_KEYS = setOf(
        "kind", "block_id", "evidence_ref", "target_ref", "scope", "label", "expires_at", "action", "policy_ref",
    )
    private val COMMERCE_KEYS = setOf(
        "kind", "block_id", "category", "offer_ref", "target_ref", "partner", "seller", "mor",
        "cancellation_ref", "suitability", "expires_at", "action", "policy_ref",
    )

    private val RAW_URL_RE = Regex("(?:[a-zA-Z][a-zA-Z0-9+.\\-]*://|[mM][aA][iI][lL][tT][oO]:|[tT][eE][lL]:)")
    private val RFC3339_RE = Regex("^[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}(?:\\.[0-9]{1,9})?(?:[Zz]|[+-][0-9]{2}:[0-9]{2})$")
    private val CITY_KEY_RE = Regex("^CN_[0-9]{6}$")

    fun decodeAndValidate(
        bytes: ByteArray,
        now: Instant = Instant.now(),
        authorizedTools: Set<AnswerBlockV2Tool>? = null,
    ): AnswerBlockV2Batch {
        if (bytes.size > AnswerBlockV2Identity.MAX_PAYLOAD_UTF8_BYTES) {
            throw AnswerBlockV2ValidationException(
                AnswerBlockV2ErrorCode.PAYLOAD_TOO_LARGE,
                message = "AnswerBlock.v2 payload exceeds ${AnswerBlockV2Identity.MAX_PAYLOAD_UTF8_BYTES} UTF-8 bytes",
            )
        }
        val root = parseStrictJsonObject(bytes)
        return validateInternal(root, now, authorizedTools, allowNaturalExpiry = false)
    }

    /**
     * Validates the ORIGINAL batch strictly against ALL closed schema, security, release/risk,
     * UUID, slot, day, RFC3339, `expires_at > observed_at`, 22-tool, and R11 official-exclusive
     * rules BEFORE degrading ONLY naturally expired (`expires_at <= now`) `commerce_action_card`
     * and `inline_widget` blocks into explicit localized expiry prose.
     */
    fun decodeAndValidateDegradingExpired(
        bytes: ByteArray,
        now: Instant = Instant.now(),
        locale: G2CLocale = G2CLocale.EN,
        authorizedTools: Set<AnswerBlockV2Tool>? = null,
    ): AnswerBlockV2Batch {
        if (bytes.size > AnswerBlockV2Identity.MAX_PAYLOAD_UTF8_BYTES) {
            throw AnswerBlockV2ValidationException(
                AnswerBlockV2ErrorCode.PAYLOAD_TOO_LARGE,
                message = "AnswerBlock.v2 payload exceeds ${AnswerBlockV2Identity.MAX_PAYLOAD_UTF8_BYTES} UTF-8 bytes",
            )
        }
        val root = parseStrictJsonObject(bytes)
        val original = validateInternal(root, now, authorizedTools, allowNaturalExpiry = true)
        return original.degradingExpiredBlocks(now = now, locale = locale)
    }

    fun validate(
        root: JsonObject,
        now: Instant = Instant.now(),
        authorizedTools: Set<AnswerBlockV2Tool>? = null,
    ): AnswerBlockV2Batch {
        val rawSize = root.toString().toByteArray(Charsets.UTF_8).size
        if (rawSize > AnswerBlockV2Identity.MAX_PAYLOAD_UTF8_BYTES) {
            throw AnswerBlockV2ValidationException(
                AnswerBlockV2ErrorCode.PAYLOAD_TOO_LARGE,
                message = "AnswerBlock.v2 payload exceeds ${AnswerBlockV2Identity.MAX_PAYLOAD_UTF8_BYTES} UTF-8 bytes",
            )
        }
        return validateInternal(root, now, authorizedTools, allowNaturalExpiry = false)
    }

    /** Strict UTF-8 JSON parser that rejects duplicate object keys, trailing tokens, and deep nesting. */
    private fun parseStrictJsonObject(bytes: ByteArray): JsonObject {
        val text = try {
            bytes.decodeToString(throwOnInvalidSequence = true)
        } catch (e: CharacterCodingException) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, message = "invalid UTF-8")
        }
        return try {
            JsonReader(text.reader()).use { reader ->
                reader.strictness = Strictness.STRICT
                val parsed = readStrictElement(reader, 0)
                if (reader.peek() != JsonToken.END_DOCUMENT) {
                    throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, message = "trailing JSON data")
                }
                if (!parsed.isJsonObject) {
                    throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, message = "root must be JSON object")
                }
                parsed.asJsonObject
            }
        } catch (e: AnswerBlockV2ValidationException) {
            throw e
        } catch (e: IOException) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, message = "malformed JSON: ${e.message}")
        } catch (e: JsonParseException) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, message = "invalid JSON: ${e.message}")
        }
    }

    private fun readStrictElement(reader: JsonReader, depth: Int): JsonElement {
        if (depth > 32) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, message = "JSON nesting too deep")
        }
        return when (reader.peek()) {
            JsonToken.BEGIN_OBJECT -> {
                reader.beginObject()
                val obj = JsonObject()
                val seen = mutableSetOf<String>()
                while (reader.hasNext()) {
                    val key = reader.nextName()
                    if (!seen.add(key)) {
                        throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, message = "duplicate JSON key '$key'")
                    }
                    obj.add(key, readStrictElement(reader, depth + 1))
                }
                reader.endObject()
                obj
            }
            JsonToken.BEGIN_ARRAY -> {
                reader.beginArray()
                val arr = com.google.gson.JsonArray()
                while (reader.hasNext()) {
                    arr.add(readStrictElement(reader, depth + 1))
                }
                reader.endArray()
                arr
            }
            JsonToken.STRING, JsonToken.NUMBER, JsonToken.BOOLEAN, JsonToken.NULL -> JsonParser.parseReader(reader)
            else -> throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, message = "unexpected JSON token")
        }
    }

    private data class SlotKey(val listId: String, val ordinal: Int)

    private fun validateInternal(
        root: JsonObject,
        now: Instant,
        authorizedTools: Set<AnswerBlockV2Tool>?,
        allowNaturalExpiry: Boolean,
    ): AnswerBlockV2Batch {
        val schema = root.get("schema")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
        if (schema != AnswerBlockV2Identity.SCHEMA_VERSION) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$.schema", "schema must be AnswerBlock.v2")
        }
        val batchId = requireUuid(root.get("batch_id"), "$.batch_id")
        val viewRef = requireUuid(root.get("view_ref"), "$.view_ref")
        val revision = requireStrictInt(root.get("revision"), 1, Int.MAX_VALUE, "$.revision")
        val projectionId = requireUuid(root.get("projection_id"), "$.projection_id")
        val authorityRef = requireUuid(root.get("authority_ref"), "$.authority_ref")

        val riskRaw = root.get("risk")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
        val risk = riskRaw?.let(AnswerBlockV2Risk::fromWire)
            ?: throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$.risk", "invalid risk")
        val releaseRaw = root.get("release")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
        val release = releaseRaw?.let(AnswerBlockV2Release::fromWire)
            ?: throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$.release", "invalid release")

        if (release == AnswerBlockV2Release.PROGRESSIVE && !risk.isProgressiveAllowed) {
            throw AnswerBlockV2ValidationException(
                AnswerBlockV2ErrorCode.PROGRESSIVE_WRITE_ACTION, "$.risk", "progressive release permits only R0/R1 risk",
            )
        }
        if (release == AnswerBlockV2Release.VERIFIED_BATCH && risk.isProgressiveAllowed) {
            throw AnswerBlockV2ValidationException(
                AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$.risk", "verified_batch release requires R2/R3 risk",
            )
        }

        val blocksEl = root.get("blocks")
        if (blocksEl == null || !blocksEl.isJsonArray || blocksEl.asJsonArray.size() !in 1..AnswerBlockV2Identity.MAX_BLOCKS_PER_BATCH) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$.blocks", "blocks must have 1..24 items")
        }
        requireExactKeys(root, ROOT_KEYS, "$")

        val seenBlockIds = mutableSetOf<String>()
        val batchSlots = mutableMapOf<SlotKey, String>()
        val decodedBlocks = mutableListOf<AnswerBlockV2Block>()
        val seenBlockItems = mutableSetOf<AnswerBlockV2Block>()

        blocksEl.asJsonArray.forEachIndexed { idx, rawItem ->
            val bPath = "$.blocks[$idx]"
            if (!rawItem.isJsonObject) {
                throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, bPath, "block must be object")
            }
            val blk = rawItem.asJsonObject
            val kind = blk.get("kind")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
                ?: throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$bPath.kind", "missing kind")
            if (kind !in setOf(
                    "prose", "place_card", "place_carousel", "trip_draft_card", "trip_diff_card",
                    "tool_action_strip", "inline_widget", "verified_link_card", "commerce_action_card",
                )
            ) {
                throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$bPath.kind", "unknown kind $kind")
            }
            val blockId = requireUuid(blk.get("block_id"), "$bPath.block_id")
            if (!seenBlockIds.add(blockId)) {
                throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.DUPLICATE_BLOCK_ID, "$bPath.block_id", "duplicate block_id $blockId")
            }

            val parsed = when (kind) {
                "prose" -> validateProse(blk, blockId, bPath, batchSlots)
                "place_card" -> validatePlaceCard(blk, blockId, release, bPath, batchSlots)
                "place_carousel" -> validatePlaceCarousel(blk, blockId, release, bPath, batchSlots)
                "trip_draft_card" -> {
                    if (release == AnswerBlockV2Release.PROGRESSIVE) {
                        throw AnswerBlockV2ValidationException(
                            AnswerBlockV2ErrorCode.PROGRESSIVE_WRITE_ACTION, "$bPath.kind", "progressive forbids trip_draft_card",
                        )
                    }
                    validateTripDraftCard(blk, blockId, bPath, batchSlots)
                }
                "trip_diff_card" -> {
                    if (release == AnswerBlockV2Release.PROGRESSIVE) {
                        throw AnswerBlockV2ValidationException(
                            AnswerBlockV2ErrorCode.PROGRESSIVE_WRITE_ACTION, "$bPath.kind", "progressive forbids trip_diff_card",
                        )
                    }
                    validateTripDiffCard(blk, blockId, now, bPath, allowNaturalExpiry)
                }
                "tool_action_strip" -> validateToolActionStrip(blk, blockId, authorizedTools, bPath)
                "inline_widget" -> validateInlineWidget(blk, blockId, now, bPath, allowNaturalExpiry)
                "verified_link_card" -> validateVerifiedLinkCard(blk, blockId, now, bPath, allowNaturalExpiry)
                "commerce_action_card" -> {
                    if (release == AnswerBlockV2Release.PROGRESSIVE) {
                        throw AnswerBlockV2ValidationException(
                            AnswerBlockV2ErrorCode.PROGRESSIVE_WRITE_ACTION, "$bPath.kind", "progressive forbids commerce_action_card",
                        )
                    }
                    validateCommerceActionCard(blk, blockId, now, bPath, allowNaturalExpiry)
                }
                else -> throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$bPath.kind", "unknown kind $kind")
            }

            if (!seenBlockItems.add(parsed)) {
                throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.DUPLICATE_BLOCK_ID, bPath, "duplicate block item")
            }
            decodedBlocks += parsed
        }

        return AnswerBlockV2Batch(
            schema = schema,
            batchId = batchId,
            viewRef = viewRef,
            revision = revision,
            risk = risk,
            release = release,
            blocks = decodedBlocks,
            projectionId = projectionId,
            authorityRef = authorityRef,
        )
    }

    private fun validateProse(
        blk: JsonObject,
        blockId: String,
        path: String,
        batchSlots: MutableMap<SlotKey, String>,
    ): AnswerBlockV2Block.Prose {
        val rawRuns = blk.get("runs")
        if (rawRuns == null || !rawRuns.isJsonArray || rawRuns.asJsonArray.size() !in 1..48) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$path.runs", "runs must have 1..48 items")
        }
        val runs = rawRuns.asJsonArray.mapIndexed { idx, elem ->
            val rPath = "$path.runs[$idx]"
            if (!elem.isJsonObject) {
                throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, rPath, "run must be object")
            }
            val obj = elem.asJsonObject
            val rType = obj.get("type")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
                ?: throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$rPath.type", "missing run type")
            when (rType) {
                "text" -> {
                    val text = requireSafeString(obj.get("text"), 768, "$rPath.text")
                    requireExactKeys(obj, setOf("type", "text"), rPath)
                    AnswerBlockV2Run.Text(text)
                }
                "entity" -> {
                    val label = requireSafeString(obj.get("label"), 96, "$rPath.label")
                    val slot = validateSlot(obj.get("slot"), "$rPath.slot", batchSlots)
                    requireExactKeys(obj, setOf("type", "label", "slot"), rPath)
                    AnswerBlockV2Run.Entity(label, slot)
                }
                "cite" -> {
                    val label = requireSafeString(obj.get("label"), 96, "$rPath.label")
                    val ref = requireUuid(obj.get("evidence_ref"), "$rPath.evidence_ref")
                    requireExactKeys(obj, setOf("type", "label", "evidence_ref"), rPath)
                    AnswerBlockV2Run.Cite(label, ref)
                }
                else -> throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$rPath.type", "unknown run type $rType")
            }
        }
        requireExactKeys(blk, PROSE_KEYS, path)
        return AnswerBlockV2Block.Prose(blockId, runs)
    }

    private fun validatePlaceCard(
        blk: JsonObject,
        blockId: String,
        release: AnswerBlockV2Release,
        path: String,
        batchSlots: MutableMap<SlotKey, String>,
    ): AnswerBlockV2Block.PlaceCard {
        val place = validatePlace(blk.get("place"), release, "$path.place", batchSlots)
        requireExactKeys(blk, PLACE_CARD_KEYS, path)
        return AnswerBlockV2Block.PlaceCard(blockId, place)
    }

    private fun validatePlaceCarousel(
        blk: JsonObject,
        blockId: String,
        release: AnswerBlockV2Release,
        path: String,
        batchSlots: MutableMap<SlotKey, String>,
    ): AnswerBlockV2Block.PlaceCarousel {
        val rawPlaces = blk.get("places")
        if (rawPlaces == null || !rawPlaces.isJsonArray || rawPlaces.asJsonArray.size() !in 2..6) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$path.places", "places must have 2..6 items")
        }
        val places = mutableListOf<AnswerBlockV2Place>()
        val seenPlaces = mutableSetOf<AnswerBlockV2Place>()
        val seenSlots = mutableSetOf<SlotKey>()
        val seenItemRefs = mutableSetOf<String>()
        val seenPlaceRefs = mutableSetOf<String>()
        val listIds = mutableSetOf<String>()
        val ordinals = mutableListOf<Int>()

        rawPlaces.asJsonArray.forEachIndexed { idx, item ->
            val pPath = "$path.places[$idx]"
            val place = validatePlace(item, release, pPath, batchSlots)
            val sk = SlotKey(place.slot.listId, place.slot.ordinal)
            if (!seenSlots.add(sk)) {
                throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.DUPLICATE_SLOT, "$pPath.slot", "duplicate slot in carousel")
            }
            if (!seenItemRefs.add(place.slot.itemRef) || !seenPlaceRefs.add(place.placeRef)) {
                throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.DUPLICATE_SLOT, pPath, "duplicate place_ref or item_ref")
            }
            if (!seenPlaces.add(place)) {
                throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.DUPLICATE_SLOT, pPath, "duplicate place entry")
            }
            listIds += place.slot.listId
            ordinals += place.slot.ordinal
            places += place
        }
        if (listIds.size != 1) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.MIXED_LIST_ID, "$path.places", "all places must share one list_id")
        }
        if (ordinals != ordinals.sorted()) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SLOT_ORDER_INVALID, "$path.places", "carousel ordinals must be strictly ascending")
        }
        requireExactKeys(blk, PLACE_CAROUSEL_KEYS, path)
        return AnswerBlockV2Block.PlaceCarousel(blockId, places)
    }

    private fun validateTripDraftCard(
        blk: JsonObject,
        blockId: String,
        path: String,
        batchSlots: MutableMap<SlotKey, String>,
    ): AnswerBlockV2Block.TripDraftCard {
        val draftRef = requireUuid(blk.get("draft_ref"), "$path.draft_ref")
        val planRevision = requireStrictInt(blk.get("plan_revision"), 1, Int.MAX_VALUE, "$path.plan_revision")
        val dayCount = requireStrictInt(blk.get("day_count"), 1, 60, "$path.day_count")
        val verifiedPlanRef = requireUuid(blk.get("verified_plan_ref"), "$path.verified_plan_ref")
        val action = blk.get("action")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
        if (action != "review_draft") {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$path.action", "action must be review_draft")
        }
        val rawTransfers = blk.get("transfer_refs")
        if (rawTransfers == null || !rawTransfers.isJsonArray || rawTransfers.asJsonArray.size() > 32) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$path.transfer_refs", "invalid transfer_refs")
        }
        val transferRefs = mutableListOf<String>()
        val seenTransfers = mutableSetOf<String>()
        rawTransfers.asJsonArray.forEachIndexed { idx, el ->
            val ref = requireUuid(el, "$path.transfer_refs[$idx]")
            if (!seenTransfers.add(ref)) {
                throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$path.transfer_refs[$idx]", "duplicate transfer_ref")
            }
            transferRefs += ref
        }
        val rawDays = blk.get("days")
        if (rawDays == null || !rawDays.isJsonArray || rawDays.asJsonArray.size() !in 1..60) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.INVALID_DAY_SEQUENCE, "$path.days", "days must have 1..60 items")
        }
        val days = mutableListOf<AnswerBlockV2Day>()
        val seenDays = mutableSetOf<AnswerBlockV2Day>()
        val dayNums = mutableListOf<Int>()

        rawDays.asJsonArray.forEachIndexed { dIdx, rawDay ->
            val dPath = "$path.days[$dIdx]"
            if (!rawDay.isJsonObject) {
                throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.INVALID_DAY_SEQUENCE, dPath, "day must be object")
            }
            val dObj = rawDay.asJsonObject
            val dayNum = requireStrictInt(dObj.get("day"), 1, 366, "$dPath.day")
            dayNums += dayNum
            val rawSegs = dObj.get("segments")
            if (rawSegs == null || !rawSegs.isJsonArray || rawSegs.asJsonArray.size() !in 1..16) {
                throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$dPath.segments", "segments must have 1..16 items")
            }
            val segs = mutableListOf<AnswerBlockV2DaySegment>()
            val seenSegs = mutableSetOf<AnswerBlockV2DaySegment>()
            rawSegs.asJsonArray.forEachIndexed { sIdx, rawSeg ->
                val sPath = "$dPath.segments[$sIdx]"
                if (!rawSeg.isJsonObject) {
                    throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, sPath, "segment must be object")
                }
                val sObj = rawSeg.asJsonObject
                val legRef = requireUuid(sObj.get("leg_ref"), "$sPath.leg_ref")
                val cityKey = sObj.get("city_key")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
                if (cityKey == null || !CITY_KEY_RE.matches(cityKey)) {
                    throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$sPath.city_key", "invalid city_key")
                }
                val cityLabel = requireSafeString(sObj.get("city_label"), 96, "$sPath.city_label")
                val purposeRaw = sObj.get("purpose")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
                val purpose = purposeRaw?.let(AnswerBlockV2SegmentPurpose::fromWire)
                    ?: throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$sPath.purpose", "invalid purpose")
                val rawStops = sObj.get("stops")
                if (rawStops == null || !rawStops.isJsonArray || rawStops.asJsonArray.size() > 60) {
                    throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$sPath.stops", "invalid stops")
                }
                val stops = mutableListOf<AnswerBlockV2Slot>()
                val segSlotKeys = mutableSetOf<SlotKey>()
                val seenStops = mutableSetOf<AnswerBlockV2Slot>()
                rawStops.asJsonArray.forEachIndexed { stIdx, rawStop ->
                    val stPath = "$sPath.stops[$stIdx]"
                    val slot = validateSlot(rawStop, stPath, batchSlots)
                    val sk = SlotKey(slot.listId, slot.ordinal)
                    if (!segSlotKeys.add(sk) || !seenStops.add(slot)) {
                        throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.DUPLICATE_SLOT, stPath, "duplicate stop slot in segment")
                    }
                    stops += slot
                }
                requireExactKeys(sObj, SEGMENT_KEYS, sPath)
                val seg = AnswerBlockV2DaySegment(legRef, cityKey, cityLabel, stops, purpose)
                if (!seenSegs.add(seg)) {
                    throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, sPath, "duplicate segment")
                }
                segs += seg
            }
            requireExactKeys(dObj, DAY_KEYS, dPath)
            val day = AnswerBlockV2Day(dayNum, segs)
            if (!seenDays.add(day)) {
                throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.INVALID_DAY_SEQUENCE, dPath, "duplicate day")
            }
            days += day
        }

        val expectedDays = (1..dayCount).toList()
        if (dayNums != expectedDays) {
            throw AnswerBlockV2ValidationException(
                AnswerBlockV2ErrorCode.INVALID_DAY_SEQUENCE, "$path.days", "days must be contiguous 1..$dayCount, got $dayNums",
            )
        }
        requireExactKeys(blk, TRIP_DRAFT_KEYS, path)
        return AnswerBlockV2Block.TripDraftCard(blockId, draftRef, planRevision, days, action, dayCount, verifiedPlanRef, transferRefs)
    }

    private fun validateTripDiffCard(
        blk: JsonObject,
        blockId: String,
        now: Instant,
        path: String,
        allowNaturalExpiry: Boolean,
    ): AnswerBlockV2Block.TripDiffCard {
        val proposalRef = requireUuid(blk.get("proposal_ref"), "$path.proposal_ref")
        val journeyRef = requireUuid(blk.get("journey_ref"), "$path.journey_ref")
        val readSetRef = requireUuid(blk.get("read_set_ref"), "$path.read_set_ref")
        val changeCount = requireStrictInt(blk.get("change_count"), 1, 128, "$path.change_count")
        val (expiresStr, expiresInstant) = requireRfc3339(blk.get("expires_at"), "$path.expires_at")
        if (!allowNaturalExpiry && !expiresInstant.isAfter(now)) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.EXPIRED_BLOCK, "$path.expires_at", "trip_diff_card is expired")
        }
        val action = blk.get("action")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
        if (action != "review_diff") {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$path.action", "action must be review_diff")
        }
        val diffVersion = blk.get("diff_version")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
        if (diffVersion != "journey-diff.2") {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$path.diff_version", "diff_version must be journey-diff.2")
        }
        requireExactKeys(blk, TRIP_DIFF_KEYS, path)
        return AnswerBlockV2Block.TripDiffCard(blockId, proposalRef, expiresStr, expiresInstant, changeCount, action, journeyRef, readSetRef, diffVersion)
    }

    private fun validateToolActionStrip(
        blk: JsonObject,
        blockId: String,
        authorizedTools: Set<AnswerBlockV2Tool>?,
        path: String,
    ): AnswerBlockV2Block.ToolActionStrip {
        val rawEntries = blk.get("entries")
        if (rawEntries == null || !rawEntries.isJsonArray || rawEntries.asJsonArray.size() !in 1..3) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$path.entries", "entries must have 1..3 items")
        }
        val entries = mutableListOf<AnswerBlockV2ToolEntry>()
        val seen = mutableSetOf<AnswerBlockV2ToolEntry>()
        rawEntries.asJsonArray.forEachIndexed { idx, rawItem ->
            val ePath = "$path.entries[$idx]"
            if (!rawItem.isJsonObject) {
                throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, ePath, "entry must be object")
            }
            val obj = rawItem.asJsonObject
            val rawTool = obj.get("tool")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
            val tool = rawTool?.let(AnswerBlockV2Tool::fromWire)
                ?: throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.UNREGISTERED_TOOL, "$ePath.tool", "unregistered tool $rawTool")
            if (authorizedTools != null && tool !in authorizedTools) {
                throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.TOOL_UNAUTHORIZED, "$ePath.tool", "tool ${tool.wire} is not authorized")
            }
            val paramsEl = obj.get("parameters_ref")
            val paramsRef = if (paramsEl == null || paramsEl.isJsonNull) null else requireUuid(paramsEl, "$ePath.parameters_ref")
            requireExactKeys(obj, TOOL_ENTRY_KEYS, ePath)
            val entry = AnswerBlockV2ToolEntry(tool, paramsRef)
            if (!seen.add(entry)) {
                throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, ePath, "duplicate tool entry")
            }
            entries += entry
        }
        requireExactKeys(blk, TOOL_STRIP_KEYS, path)
        return AnswerBlockV2Block.ToolActionStrip(blockId, entries)
    }

    private fun validateInlineWidget(
        blk: JsonObject,
        blockId: String,
        now: Instant,
        path: String,
        allowNaturalExpiry: Boolean,
    ): AnswerBlockV2Block.InlineWidget {
        val snapshotRef = requireUuid(blk.get("snapshot_ref"), "$path.snapshot_ref")
        val (obsStr, obsInstant) = requireRfc3339(blk.get("observed_at"), "$path.observed_at")
        val (expStr, expInstant) = requireRfc3339(blk.get("expires_at"), "$path.expires_at")
        if (allowNaturalExpiry) {
            if (!expInstant.isAfter(obsInstant)) {
                throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.INVALID_TIME_WINDOW, "$path.expires_at", "expires_at must be strictly after observed_at")
            }
        } else {
            if (!expInstant.isAfter(now)) {
                throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.EXPIRED_WIDGET, "$path.expires_at", "inline_widget is expired")
            }
            if (!expInstant.isAfter(obsInstant)) {
                throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.INVALID_TIME_WINDOW, "$path.expires_at", "expires_at must be strictly after observed_at")
            }
        }
        val widgetRaw = blk.get("widget")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
        val widget = widgetRaw?.let(AnswerBlockV2WidgetKind::fromWire)
            ?: throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$path.widget", "invalid widget kind")
        requireExactKeys(blk, WIDGET_KEYS, path)
        return AnswerBlockV2Block.InlineWidget(blockId, widget, snapshotRef, obsStr, obsInstant, expStr, expInstant)
    }

    private fun validateVerifiedLinkCard(
        blk: JsonObject,
        blockId: String,
        now: Instant,
        path: String,
        allowNaturalExpiry: Boolean,
    ): AnswerBlockV2Block.VerifiedLinkCard {
        val evidenceRef = requireUuid(blk.get("evidence_ref"), "$path.evidence_ref")
        val targetRef = requireUuid(blk.get("target_ref"), "$path.target_ref")
        val policyRef = requireUuid(blk.get("policy_ref"), "$path.policy_ref")
        val label = requireSafeString(blk.get("label"), 96, "$path.label")
        val (expStr, expInstant) = requireRfc3339(blk.get("expires_at"), "$path.expires_at")
        if (!allowNaturalExpiry && !expInstant.isAfter(now)) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.EXPIRED_BLOCK, "$path.expires_at", "verified_link_card is expired")
        }
        val scopeRaw = blk.get("scope")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
        val scope = scopeRaw?.let(AnswerBlockV2LinkScope::fromWire)
            ?: throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$path.scope", "invalid scope")
        val action = blk.get("action")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
        if (action != "review_source") {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$path.action", "action must be review_source")
        }
        requireExactKeys(blk, VERIFIED_LINK_KEYS, path)
        return AnswerBlockV2Block.VerifiedLinkCard(blockId, evidenceRef, targetRef, scope, label, expStr, expInstant, action, policyRef)
    }

    private fun validateCommerceActionCard(
        blk: JsonObject,
        blockId: String,
        now: Instant,
        path: String,
        allowNaturalExpiry: Boolean,
    ): AnswerBlockV2Block.CommerceActionCard {
        val offerRef = requireUuid(blk.get("offer_ref"), "$path.offer_ref")
        val targetRef = requireUuid(blk.get("target_ref"), "$path.target_ref")
        val cancellationRef = requireUuid(blk.get("cancellation_ref"), "$path.cancellation_ref")
        val policyRef = requireUuid(blk.get("policy_ref"), "$path.policy_ref")
        val seller = requireSafeString(blk.get("seller"), 96, "$path.seller")
        val mor = requireSafeString(blk.get("mor"), 96, "$path.mor")
        val (expStr, expInstant) = requireRfc3339(blk.get("expires_at"), "$path.expires_at")
        // ADR-0018 R11: 10 official-exclusive attractions strictly forbid commerce_action_card even when expired.
        if (AnswerBlockV2Identity.isOfficialExclusiveTarget(targetRef, seller, mor)) {
            throw AnswerBlockV2ValidationException(
                AnswerBlockV2ErrorCode.OFFICIAL_EXCLUSIVE_COMMERCE_FORBIDDEN,
                path,
                "official-exclusive venue forbids commerce_action_card",
            )
        }
        if (!allowNaturalExpiry && !expInstant.isAfter(now)) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.EXPIRED_COMMERCE_OFFER, "$path.expires_at", "commerce offer is expired")
        }
        val catRaw = blk.get("category")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
        val category = catRaw?.let(AnswerBlockV2CommerceCategory::fromWire)
            ?: throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$path.category", "invalid category")
        val partnerEl = blk.get("partner")
        if (partnerEl == null || !partnerEl.isJsonPrimitive || !partnerEl.asJsonPrimitive.isBoolean || !partnerEl.asBoolean) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$path.partner", "partner must be true")
        }
        val suitRaw = blk.get("suitability")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
        val suitability = suitRaw?.let(AnswerBlockV2Suitability::fromWire)
            ?: throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$path.suitability", "invalid suitability")
        val action = blk.get("action")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
        if (action != "review_partner") {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$path.action", "action must be review_partner")
        }
        requireExactKeys(blk, COMMERCE_KEYS, path)
        return AnswerBlockV2Block.CommerceActionCard(
            blockId = blockId,
            category = category,
            offerRef = offerRef,
            targetRef = targetRef,
            partner = true,
            seller = seller,
            mor = mor,
            cancellationRef = cancellationRef,
            suitability = suitability,
            expiresAt = expStr,
            expiresAtInstant = expInstant,
            action = action,
            policyRef = policyRef,
        )
    }

    private fun validateSlot(
        raw: JsonElement?,
        path: String,
        batchSlots: MutableMap<SlotKey, String>,
    ): AnswerBlockV2Slot {
        if (raw == null || !raw.isJsonObject) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, path, "slot must be object")
        }
        val obj = raw.asJsonObject
        val listId = requireUuid(obj.get("list_id"), "$path.list_id")
        val ordinal = requireStrictInt(obj.get("ordinal"), 1, 128, "$path.ordinal")
        val itemRef = requireUuid(obj.get("item_ref"), "$path.item_ref")
        requireExactKeys(obj, SLOT_KEYS, path)
        val key = SlotKey(listId, ordinal)
        val prev = batchSlots[key]
        if (prev != null && prev != itemRef) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.DUPLICATE_SLOT, path, "slot bound to conflicting item_ref")
        }
        batchSlots[key] = itemRef
        return AnswerBlockV2Slot(listId, ordinal, itemRef)
    }

    private fun validatePlace(
        raw: JsonElement?,
        release: AnswerBlockV2Release,
        path: String,
        batchSlots: MutableMap<SlotKey, String>,
    ): AnswerBlockV2Place {
        if (raw == null || !raw.isJsonObject) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, path, "place must be object")
        }
        val obj = raw.asJsonObject
        val slot = validateSlot(obj.get("slot"), "$path.slot", batchSlots)
        val placeRef = requireUuid(obj.get("place_ref"), "$path.place_ref")
        val name = requireSafeString(obj.get("name"), 96, "$path.name")
        val areaLabel = requireSafeString(obj.get("area_label"), 96, "$path.area_label")

        val rawMedia = obj.get("media")
        if (rawMedia == null || !rawMedia.isJsonArray || rawMedia.asJsonArray.size() > 3) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$path.media", "media must have 0..3 items")
        }
        val media = mutableListOf<AnswerBlockV2Media>()
        val seenMedia = mutableSetOf<AnswerBlockV2Media>()
        rawMedia.asJsonArray.forEachIndexed { idx, item ->
            val mPath = "$path.media[$idx]"
            if (!item.isJsonObject) {
                throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, mPath, "media item must be object")
            }
            val mObj = item.asJsonObject
            val creditRef = requireUuid(mObj.get("credit_ref"), "$mPath.credit_ref")
            val assetRef = requireUuid(mObj.get("asset_ref"), "$mPath.asset_ref")
            val labelRaw = mObj.get("label")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
            val label = labelRaw?.let(AnswerBlockV2MediaLabel::fromWire)
                ?: throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$mPath.label", "invalid media label")
            requireExactKeys(mObj, MEDIA_KEYS, mPath)
            val entry = AnswerBlockV2Media(creditRef, label, assetRef)
            if (!seenMedia.add(entry)) {
                throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, mPath, "duplicate media entry")
            }
            media += entry
        }

        val rawActions = obj.get("actions")
        if (rawActions == null || !rawActions.isJsonArray || rawActions.asJsonArray.size() > 4) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, "$path.actions", "actions must have 0..4 items")
        }
        val actions = mutableListOf<AnswerBlockV2PlaceAction>()
        val seenActions = mutableSetOf<AnswerBlockV2PlaceAction>()
        rawActions.asJsonArray.forEachIndexed { idx, item ->
            val aPath = "$path.actions[$idx]"
            val rawAction = item.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
            val action = rawAction?.let(AnswerBlockV2PlaceAction::fromWire)
                ?: throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, aPath, "invalid place action")
            if (release == AnswerBlockV2Release.PROGRESSIVE && !action.isReadOnly) {
                throw AnswerBlockV2ValidationException(
                    AnswerBlockV2ErrorCode.PROGRESSIVE_WRITE_ACTION, aPath, "progressive forbids write action ${action.wire}",
                )
            }
            if (!seenActions.add(action)) {
                throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, aPath, "duplicate action")
            }
            actions += action
        }

        requireExactKeys(obj, PLACE_KEYS, path)
        return AnswerBlockV2Place(slot, placeRef, name, areaLabel, media, actions)
    }

    private fun requireExactKeys(obj: JsonObject, allowed: Set<String>, path: String) {
        val keys = obj.keySet()
        val extra = keys - allowed
        if (extra.isNotEmpty()) {
            throw AnswerBlockV2ValidationException(
                AnswerBlockV2ErrorCode.ADDITIONAL_PROPERTY,
                path,
                "unexpected properties: ${extra.sorted().joinToString(", ")}",
            )
        }
        val missing = allowed - keys
        if (missing.isNotEmpty()) {
            throw AnswerBlockV2ValidationException(
                AnswerBlockV2ErrorCode.SCHEMA_VIOLATION,
                path,
                "missing required properties: ${missing.sorted().joinToString(", ")}",
            )
        }
    }

    private fun requireStrictInt(raw: JsonElement?, lo: Int, hi: Int, path: String): Int {
        if (raw == null || !raw.isJsonPrimitive || !raw.asJsonPrimitive.isNumber) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.INVALID_TYPE, path, "expected integer")
        }
        val str = raw.asString
        if (!str.matches(Regex("^-?[0-9]+$"))) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.INVALID_TYPE, path, "expected strict integer, got $str")
        }
        val value = str.toIntOrNull()
            ?: throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.INVALID_TYPE, path, "integer out of range [$lo, $hi]")
        if (value !in lo..hi) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.INVALID_TYPE, path, "integer $value out of range [$lo, $hi]")
        }
        return value
    }

    fun isLowercaseUuid(value: String): Boolean {
        if (value.length != 36) return false
        for (i in 0 until 36) {
            val ch = value[i]
            if (i == 8 || i == 13 || i == 18 || i == 23) {
                if (ch != '-') return false
            } else if (ch !in '0'..'9' && ch !in 'a'..'f') {
                return false
            }
        }
        return true
    }

    private fun requireUuid(raw: JsonElement?, path: String): String {
        val str = raw?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
        if (str == null || !isLowercaseUuid(str)) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.INVALID_UUID, path, "expected canonical lowercase UUID")
        }
        return str
    }

    private fun requireSafeString(raw: JsonElement?, maxLength: Int, path: String): String {
        val str = raw?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
            ?: throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, path, "expected string")
        val codePointCount = str.codePointCount(0, str.length)
        if (codePointCount !in 1..maxLength) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, path, "string length out of 1..$maxLength")
        }
        if (RAW_URL_RE.containsMatchIn(str)) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.RAW_URL, path, "raw URL or mailto:/tel: forbidden")
        }
        var i = 0
        while (i < str.length) {
            val cp = str.codePointAt(i)
            if (cp <= 0x1F || cp == 0x7F || cp in 0x202A..0x202E || cp in 0x2066..0x2069 || cp == '<'.code || cp == '>'.code) {
                throw AnswerBlockV2ValidationException(
                    AnswerBlockV2ErrorCode.INVALID_CONTROL_OR_BIDI,
                    path,
                    "control/BiDi/angle-bracket character forbidden",
                )
            }
            i += Character.charCount(cp)
        }
        return str
    }

    private fun requireRfc3339(raw: JsonElement?, path: String): Pair<String, Instant> {
        val str = raw?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
        if (str == null || str.toByteArray(Charsets.UTF_8).size > 36 || !RFC3339_RE.matches(str)) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.INVALID_TIME_WINDOW, path, "malformed RFC3339 timestamp")
        }
        val normalized = str.replace('t', 'T').replace('z', 'Z')
        val instant = try {
            OffsetDateTime.parse(normalized).toInstant()
        } catch (e: DateTimeParseException) {
            throw AnswerBlockV2ValidationException(AnswerBlockV2ErrorCode.INVALID_TIME_WINDOW, path, "unparseable RFC3339 timestamp")
        }
        return str to instant
    }
}
