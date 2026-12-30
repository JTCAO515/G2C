package cn.go2china.android.hk.lio.v4

import cn.go2china.android.hk.commerce.CustomTabsL1Router
import cn.go2china.android.hk.commerce.L1AttributionConfig
import cn.go2china.android.hk.commerce.L1LinkResolution
import cn.go2china.android.hk.lio.catalogSingleLine
import cn.go2china.android.hk.lio.hasForbiddenShopClaim
import cn.go2china.android.hk.lio.isAsciiAlnum
import cn.go2china.android.hk.lio.isCatalogPlaceId
import cn.go2china.android.hk.lio.isQuotedPriceCny
import cn.go2china.android.hk.lio.verifiedPublicHttpsHost
import cn.go2china.android.hk.trips.BrightFaceResult
import cn.go2china.android.hk.trips.BrightFaceShowCard
import com.google.gson.JsonArray
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.JsonParseException
import com.google.gson.JsonParser
import com.google.gson.Strictness
import com.google.gson.stream.JsonReader
import com.google.gson.stream.JsonToken
import java.io.IOException
import java.math.BigDecimal
import java.text.Normalizer
import java.time.LocalDate
import java.time.format.DateTimeParseException

/**
 * Unified declarative block-based rich answer protocol (`blocks.1`, additive `LIO-answer-rich.3`;
 * aligned 1:1 with `contracts/message/LIO-ANSWER-BLOCKS-V1.md`, `backend/cj_api/lio_harness/blocks.py`,
 * and `ios/Modules/CJShell/Sources/CJLioUser/LioAnswerBlock.swift`).
 *
 * Trust-boundary guarantees:
 * - Unknown `version` values yield an empty `blocks` list without crashing.
 * - Unknown or malformed individual blocks are skipped gracefully so valid siblings remain intact.
 * - At most [MAX_BLOCKS] (8) blocks and at most [MAX_PRIMARY_CARDS] (1) primary visual card per payload.
 * - Closed action enums reject invented deep links, arbitrary URLs, and path-traversal `media_key`s.
 * - `shop_card` rejects forbidden authenticity/scam fields and absolute claims.
 * - `driver_action_card` converts cleanly to a zero-PII, pure-Simplified-Chinese [BrightFaceShowCard]
 *   with strictly single thanks (`== 1`).
 * - ADR-0018 R11 official-exclusive venues are tagged and routed exclusively to zero-commission official URLs.
 */
object LioBlocks1Constants {
    const val PROTOCOL_VERSION = "blocks.1"
    const val EFFECT_PREFIX = "lio_blocks:"
    const val MAX_BLOCKS = 8
    const val MAX_PRIMARY_CARDS = 1
    const val MAX_EFFECT_BYTES = 8192
    const val MAX_PAYLOAD_BYTES = 65_536
    const val MAX_JSON_DEPTH = 16
}

enum class Blocks1SubjectKind(val wire: String) {
    PLACE("place"),
    CITY("city"),
    GIFT("gift");

    companion object {
        fun fromWire(raw: String): Blocks1SubjectKind? = entries.firstOrNull { it.wire == raw }
    }
}

enum class Blocks1VerifiedStatus(val wire: String) {
    VERIFIED("verified"),
    STALE("stale"),
    UNKNOWN("unknown");

    companion object {
        fun fromWire(raw: String): Blocks1VerifiedStatus? = entries.firstOrNull { it.wire == raw }
    }
}

enum class Blocks1MediaPickAction(val wire: String) {
    PREVIEW_ITINERARY("preview_itinerary"),
    COMPARE_ALTERNATIVE("compare_alternative"),
    SAVE_TO_CARDS("save_to_cards"),
    OPEN_PLACE("open_place"),
    GET_A_RIDE("get_a_ride"),
    FACE_TO_FACE("face_to_face");

    companion object {
        fun fromWire(raw: String): Blocks1MediaPickAction? = entries.firstOrNull { it.wire == raw }
    }
}

enum class Blocks1DriverPrimaryAction(val wire: String) {
    SHOW_FULLSCREEN("show_fullscreen");

    companion object {
        fun fromWire(raw: String): Blocks1DriverPrimaryAction? = entries.firstOrNull { it.wire == raw }
    }
}

enum class Blocks1DriverSecondaryAction(val wire: String) {
    PLAY_AUDIO("play_audio"),
    GET_A_RIDE("get_a_ride");

    companion object {
        fun fromWire(raw: String): Blocks1DriverSecondaryAction? = entries.firstOrNull { it.wire == raw }
    }
}

enum class Blocks1ShopMode(val wire: String) {
    PRICE_COMPARE("price_compare"),
    SIMILAR_ITEMS("similar_items");

    companion object {
        fun fromWire(raw: String): Blocks1ShopMode? = entries.firstOrNull { it.wire == raw }
    }
}

enum class Blocks1PriceVerdictScope(val wire: String) {
    LOCAL_ONLY("local_only"),
    SAMPLE_COMPARED("sample_compared"),
    UNVERIFIED("unverified");

    companion object {
        fun fromWire(raw: String): Blocks1PriceVerdictScope? = entries.firstOrNull { it.wire == raw }
    }
}

enum class Blocks1SpecCheckKey(val wire: String) {
    BRAND("brand"),
    MODEL("model"),
    VARIANT("variant"),
    QTY("qty"),
    WARRANTY("warranty");

    companion object {
        fun fromWire(raw: String): Blocks1SpecCheckKey? = entries.firstOrNull { it.wire == raw }
    }
}

enum class Blocks1SpecCheckStatus(val wire: String) {
    MATCH("match"),
    MISMATCH("mismatch"),
    UNKNOWN("unknown");

    companion object {
        fun fromWire(raw: String): Blocks1SpecCheckStatus? = entries.firstOrNull { it.wire == raw }
    }
}

data class Blocks1SpecCheck(val key: Blocks1SpecCheckKey, val status: Blocks1SpecCheckStatus)

enum class Blocks1ShopAction(val wire: String) {
    COMPARE_PRICES("compare_prices"),
    ASK_SELLER("ask_seller"),
    SEE_SIMILAR("see_similar"),
    COPY_CHINESE_NAME("copy_chinese_name"),
    SCAN_TAG("scan_tag");

    companion object {
        fun fromWire(raw: String): Blocks1ShopAction? = entries.firstOrNull { it.wire == raw }
    }
}

enum class Blocks1TripDiffOp(val wire: String) {
    ADD("add"),
    REMOVE("remove"),
    MOVE("move"),
    REPLACE("replace");

    companion object {
        fun fromWire(raw: String): Blocks1TripDiffOp? = entries.firstOrNull { it.wire == raw }
    }
}

enum class Blocks1TripDiffStatus(val wire: String) {
    PROPOSED("proposed"),
    CONFIRMED("confirmed");

    companion object {
        fun fromWire(raw: String): Blocks1TripDiffStatus? = entries.firstOrNull { it.wire == raw }
    }
}

enum class Blocks1TripDiffAction(val wire: String) {
    PREVIEW_ITINERARY("preview_itinerary"),
    CONFIRM_CHANGE("confirm_change"),
    DISCARD_CHANGE("discard_change");

    companion object {
        fun fromWire(raw: String): Blocks1TripDiffAction? = entries.firstOrNull { it.wire == raw }
    }
}

data class Blocks1TripDiffChange(
    val op: Blocks1TripDiffOp,
    val label: String,
    val dayLabel: String? = null,
    val detail: String? = null,
)

enum class Blocks1InlineToolActionKind(val wire: String) {
    SCAN_TAG("scan_tag"),
    SAVE_TO_CARDS("save_to_cards"),
    FACE_TO_FACE("face_to_face"),
    PREVIEW_ITINERARY("preview_itinerary"),
    GET_A_RIDE("get_a_ride"),
    COMPARE_PRICES("compare_prices");

    companion object {
        fun fromWire(raw: String): Blocks1InlineToolActionKind? = entries.firstOrNull { it.wire == raw }
    }
}

enum class Blocks1MemoryToastScope(val wire: String) {
    JOURNEY("journey"),
    LONG_TERM("long_term");

    companion object {
        fun fromWire(raw: String): Blocks1MemoryToastScope? = entries.firstOrNull { it.wire == raw }
    }
}

enum class Blocks1MemoryToastSubject(val wire: String) {
    SELF("self"),
    COMPANION("companion"),
    GIFT_RECIPIENT("gift_recipient");

    companion object {
        fun fromWire(raw: String): Blocks1MemoryToastSubject? = entries.firstOrNull { it.wire == raw }
    }
}

enum class Blocks1MemoryToastAction(val wire: String) {
    UNDO("undo"),
    DISMISS("dismiss");

    companion object {
        fun fromWire(raw: String): Blocks1MemoryToastAction? = entries.firstOrNull { it.wire == raw }
    }
}

enum class Blocks1PhraseKind(val wire: String) {
    CUSTOM_PHRASE("custom_phrase"),
    INQUIRY("inquiry");

    companion object {
        fun fromWire(raw: String): Blocks1PhraseKind? = entries.firstOrNull { it.wire == raw }
    }
}

data class Blocks1EntityRef(val start: Int, val end: Int, val placeId: String)

sealed interface Blocks1LegacyCard {
    val kindName: String

    data class Source(
        val title: String,
        val url: String,
        val host: String,
        val observedAt: String,
        val publisher: String,
        val publishedOn: String,
    ) : Blocks1LegacyCard {
        override val kindName: String = "source"
        val isOfficialExclusive: Boolean
            get() = runCatching {
                CustomTabsL1Router.matchOfficialExclusive(venueName = title, destinationUrl = url)
            }.getOrNull() != null
    }

    data class Steps(
        val steps: List<String>,
        val destinationZh: String? = null,
    ) : Blocks1LegacyCard {
        override val kindName: String = "steps"
    }

    data class LocalHelp(
        val channels: List<String>,
        val numbers: List<String>,
    ) : Blocks1LegacyCard {
        override val kindName: String = "local_help"
    }

    data class AllergyOffer(
        val allergenKeys: List<String>,
    ) : Blocks1LegacyCard {
        override val kindName: String = "allergy_offer"
    }

    data class Ask(
        val zh: String,
        val gloss: String,
        val original: String? = null,
    ) : Blocks1LegacyCard {
        override val kindName: String = "ask"
        fun toBrightFace(): BrightFaceShowCard? = BrightFaceShowCard.forPhrase(zh)
    }

    data class SavePhraseHint(
        val zh: String,
        val gloss: String,
        val phraseKind: Blocks1PhraseKind,
    ) : Blocks1LegacyCard {
        override val kindName: String = "save_phrase_hint"
        fun toBrightFace(): BrightFaceShowCard? = BrightFaceShowCard.forPhrase(zh)
    }
}

sealed interface LioBlocks1Block {
    val typeName: String
    val isPrimaryVisual: Boolean

    data class Text(
        val lead: String? = null,
        val body: String,
        val entityRefs: List<Blocks1EntityRef>? = null,
    ) : LioBlocks1Block {
        override val typeName: String = "text"
        override val isPrimaryVisual: Boolean = false
    }

    data class MediaPickCard(
        val subjectKind: Blocks1SubjectKind,
        val primaryId: String,
        val title: String? = null,
        val subtitle: String? = null,
        val mediaKey: String? = null,
        val primaryReasonKeys: List<String>,
        val tradeoff: String,
        val altId: String? = null,
        val altWhen: String? = null,
        val verifiedStatus: Blocks1VerifiedStatus,
        val actions: List<Blocks1MediaPickAction> = emptyList(),
    ) : LioBlocks1Block {
        override val typeName: String = "media_pick_card"
        override val isPrimaryVisual: Boolean = true

        /** ADR-0018 R11: Identifies whether this pick matches one of the 30 official-exclusive attractions. */
        val isOfficialExclusiveVenue: Boolean
            get() = primaryId in AnswerBlockV2Identity.OFFICIAL_EXCLUSIVE_PLACE_IDS ||
                CustomTabsL1Router.matchOfficialExclusive(
                    venueId = primaryId,
                    venueName = listOfNotNull(title, subtitle).joinToString(" "),
                    targetRef = if (subjectKind == Blocks1SubjectKind.PLACE) AnswerBlockV2Identity.placeRef(primaryId) else null,
                ) != null
    }

    data class DriverActionCard(
        val destinationZh: String,
        val addressZh: String? = null,
        val landmark: String? = null,
        val pickupNote: String? = null,
        val gloss: String? = null,
        val eyebrow: String? = null,
        val mediaKey: String? = null,
        val primaryAction: Blocks1DriverPrimaryAction = Blocks1DriverPrimaryAction.SHOW_FULLSCREEN,
        val secondaryActions: List<Blocks1DriverSecondaryAction> = emptyList(),
    ) : LioBlocks1Block {
        override val typeName: String = "driver_action_card"
        override val isPrimaryVisual: Boolean = true

        /** Converts into a strictly validated pure-Simplified-Chinese BrightFace card (zero PII, single thanks == 1). */
        fun toBrightFace(): BrightFaceShowCard? = BrightFaceShowCard.forDriver(
            destinationZh = destinationZh,
            addressZh = addressZh,
            landmarkZh = landmark,
            pickupNoteZh = pickupNote,
        )

        /** Diagnostic BrightFace builder distinguishing PII blocks from non-Chinese text rejections. */
        fun toBrightFaceResult(): BrightFaceResult = BrightFaceShowCard.buildDriverResult(
            destinationZh = destinationZh,
            addressZh = addressZh,
            landmarkZh = landmark,
            pickupNoteZh = pickupNote,
        )
    }

    data class ShopCard(
        val mode: Blocks1ShopMode,
        val itemLabel: String,
        val priceVerdictScope: Blocks1PriceVerdictScope,
        val specChecks: List<Blocks1SpecCheck>,
        val barcode: String? = null,
        val quotedPriceCny: String? = null,
        val sampleMinCny: String? = null,
        val sampleMaxCny: String? = null,
        val sampleCount: Int? = null,
        val observedAt: String? = null,
        val mediaKey: String? = null,
        val searchKeywordsZh: List<String>? = null,
        val inquiryZh: String? = null,
        val sizeUnconfirmed: Boolean = false,
        val actions: List<Blocks1ShopAction> = emptyList(),
    ) : LioBlocks1Block {
        override val typeName: String = "shop_card"
        override val isPrimaryVisual: Boolean = true
    }

    data class TripDiffCard(
        val summary: String,
        val changes: List<Blocks1TripDiffChange>,
        val status: Blocks1TripDiffStatus,
        val actions: List<Blocks1TripDiffAction> = emptyList(),
    ) : LioBlocks1Block {
        override val typeName: String = "trip_diff_card"
        override val isPrimaryVisual: Boolean = true
    }

    data class InlineToolAction(
        val action: Blocks1InlineToolActionKind,
        val label: String? = null,
        val targetId: String? = null,
    ) : LioBlocks1Block {
        override val typeName: String = "inline_tool_action"
        override val isPrimaryVisual: Boolean = false
    }

    data class MemoryToast(
        val toastId: String,
        val summary: String,
        val scope: Blocks1MemoryToastScope,
        val subject: Blocks1MemoryToastSubject,
        val actions: List<Blocks1MemoryToastAction> = emptyList(),
    ) : LioBlocks1Block {
        override val typeName: String = "memory_toast"
        override val isPrimaryVisual: Boolean = false
    }

    data class LegacyCard(
        val card: Blocks1LegacyCard,
    ) : LioBlocks1Block {
        override val typeName: String = "legacy_card"
        override val isPrimaryVisual: Boolean = false
    }
}

data class LioBlocks1Payload(
    val version: String = LioBlocks1Constants.PROTOCOL_VERSION,
    val blocks: List<LioBlocks1Block>,
)

/** ADR-0018 R11 enforcement bridge for `blocks.1` cards & booking links. */
object LioBlocks1OfficialGate {
    fun resolveBookingChannel(
        partnerId: String,
        venueId: String? = null,
        venueName: String? = null,
        destinationUrl: String? = null,
        config: L1AttributionConfig = L1AttributionConfig.FAIL_CLOSED_DEFAULT,
    ): L1LinkResolution = CustomTabsL1Router.resolve(
        partnerId = partnerId,
        destinationUrl = destinationUrl,
        venueId = venueId,
        venueName = venueName,
        config = config,
    )
}

object LioBlocks1Parser {
    private val SAFE_KEY_RE = Regex("^[a-z0-9][a-z0-9_-]{0,63}$")
    private val SAFE_MEDIA_KEY_CHARS_RE = Regex("^[A-Za-z0-9_.\\-/]{1,128}$")
    private val ISO_DAY_RE = Regex("^20[0-9]{2}-[0-9]{2}-[0-9]{2}$")
    private val CANONICAL_ALLERGEN_ORDER = listOf(
        "peanut", "treeNuts", "shellfish", "fish", "egg", "milk", "wheat", "soy", "sesame",
    )

    private val TEXT_KEYS = setOf("type", "lead", "body", "entity_refs")
    private val MEDIA_PICK_KEYS = setOf(
        "type", "subject_kind", "primary_id", "title", "subtitle", "media_key",
        "primary_reason_keys", "tradeoff", "alt_id", "alt_when", "verified_status", "actions",
    )
    private val DRIVER_KEYS = setOf(
        "type", "destination_zh", "address_zh", "landmark", "pickup_note",
        "gloss", "eyebrow", "media_key", "primary_action", "secondary_actions",
    )
    private val SHOP_KEYS = setOf(
        "type", "mode", "item_label", "price_verdict_scope", "spec_checks", "barcode",
        "quoted_price_cny", "sample_min_cny", "sample_max_cny", "sample_count", "observed_at",
        "media_key", "search_keywords_zh", "inquiry_zh", "size_unconfirmed", "actions",
    )
    private val TRIP_DIFF_KEYS = setOf("type", "summary", "changes", "status", "actions")
    private val TRIP_DIFF_CHANGE_KEYS = setOf("op", "label", "day_label", "detail")
    private val INLINE_TOOL_KEYS = setOf("type", "action", "label", "target_id")
    private val MEMORY_TOAST_KEYS = setOf("type", "toast_id", "summary", "scope", "subject", "actions")
    private val LEGACY_WRAPPER_KEYS = setOf("type", "card")

    fun fromEffect(effect: String): LioBlocks1Payload? {
        if (!effect.startsWith(LioBlocks1Constants.EFFECT_PREFIX)) return null
        if (effect.toByteArray(Charsets.UTF_8).size > LioBlocks1Constants.MAX_EFFECT_BYTES) return null
        val jsonBody = effect.removePrefix(LioBlocks1Constants.EFFECT_PREFIX)
        val payload = parsePayload(jsonBody) ?: return null
        if (payload.version != LioBlocks1Constants.PROTOCOL_VERSION || payload.blocks.isEmpty()) return null
        return payload
    }

    fun parsePayload(rawJson: String): LioBlocks1Payload? {
        if (rawJson.toByteArray(Charsets.UTF_8).size > LioBlocks1Constants.MAX_PAYLOAD_BYTES) return null
        val root = parseStrictJsonObject(rawJson) ?: return null
        val version = root.strictString("version") ?: return null
        if (version != LioBlocks1Constants.PROTOCOL_VERSION) {
            return LioBlocks1Payload(version = version, blocks = emptyList())
        }
        val rawBlocks = root.get("blocks")?.takeIf { it.isJsonArray }?.asJsonArray ?: return null
        val kept = mutableListOf<LioBlocks1Block>()
        var primarySeen = false
        for (item in rawBlocks) {
            if (kept.size >= LioBlocks1Constants.MAX_BLOCKS) break
            if (!item.isJsonObject) continue
            val parsed = parseBlock(item.asJsonObject) ?: continue
            if (parsed.isPrimaryVisual) {
                if (primarySeen) continue
                primarySeen = true
            }
            kept += parsed
        }
        return LioBlocks1Payload(version = version, blocks = kept)
    }

    private fun parseStrictJsonObject(rawJson: String): JsonObject? = try {
        JsonReader(rawJson.reader()).use { reader ->
            reader.strictness = Strictness.STRICT
            val parsed = readStrictElement(reader, depth = 0) ?: return null
            if (reader.peek() != JsonToken.END_DOCUMENT) return null
            if (!parsed.isJsonObject) return null
            parsed.asJsonObject
        }
    } catch (_: IOException) {
        null
    } catch (_: JsonParseException) {
        null
    } catch (_: IllegalStateException) {
        null
    } catch (_: NumberFormatException) {
        null
    }

    private fun readStrictElement(reader: JsonReader, depth: Int): JsonElement? {
        if (depth > LioBlocks1Constants.MAX_JSON_DEPTH) return null
        return when (reader.peek()) {
            JsonToken.BEGIN_OBJECT -> {
                reader.beginObject()
                val obj = JsonObject()
                val seen = mutableSetOf<String>()
                while (reader.hasNext()) {
                    val key = reader.nextName()
                    if (!seen.add(key)) return null
                    val child = readStrictElement(reader, depth + 1) ?: return null
                    obj.add(key, child)
                }
                reader.endObject()
                obj
            }
            JsonToken.BEGIN_ARRAY -> {
                reader.beginArray()
                val arr = JsonArray()
                while (reader.hasNext()) {
                    val child = readStrictElement(reader, depth + 1) ?: return null
                    arr.add(child)
                }
                reader.endArray()
                arr
            }
            JsonToken.STRING, JsonToken.NUMBER, JsonToken.BOOLEAN, JsonToken.NULL -> JsonParser.parseReader(reader)
            else -> null
        }
    }

    fun parseBlock(obj: JsonObject): LioBlocks1Block? {
        val type = obj.strictString("type") ?: return null
        return when (type) {
            "text" -> parseText(obj)
            "media_pick_card" -> parseMediaPick(obj)
            "driver_action_card" -> parseDriverAction(obj)
            "shop_card" -> parseShopCard(obj)
            "trip_diff_card" -> parseTripDiff(obj)
            "inline_tool_action" -> parseInlineToolAction(obj)
            "memory_toast" -> parseMemoryToast(obj)
            "legacy_card" -> parseLegacyCardWrapper(obj)
            else -> null
        }
    }

    private fun parseText(obj: JsonObject): LioBlocks1Block.Text? {
        if (!obj.hasOnlyKeys(TEXT_KEYS)) return null
        val body = obj.strictString("body") ?: return null
        if (body.trim().isEmpty() || body.codePointCount(0, body.length) > 4000 || containsUnsafeChars(body, allowNewlines = true)) {
            return null
        }
        val lead = obj.optionalSingleLine("lead", 160) ?: return null
        val bodyCodePoints = body.codePointCount(0, body.length)
        val rawRefs = obj.get("entity_refs")
        val refs = if (rawRefs == null || rawRefs.isJsonNull) {
            null
        } else {
            if (!rawRefs.isJsonArray || rawRefs.asJsonArray.size() > 32) return null
            val list = mutableListOf<Blocks1EntityRef>()
            var prevEnd = 0
            for (elem in rawRefs.asJsonArray) {
                if (!elem.isJsonObject) return null
                val item = elem.asJsonObject
                if (item.keySet() != setOf("start", "end", "place_id")) return null
                val start = item.strictInt("start") ?: return null
                val end = item.strictInt("end") ?: return null
                val placeId = item.strictString("place_id") ?: return null
                if (start < prevEnd || end <= start || end > bodyCodePoints || !isCatalogPlaceId(placeId)) return null
                list += Blocks1EntityRef(start, end, placeId)
                prevEnd = end
            }
            list
        }
        return LioBlocks1Block.Text(lead = lead.value, body = body, entityRefs = refs)
    }

    private fun parseMediaPick(obj: JsonObject): LioBlocks1Block.MediaPickCard? {
        if (!obj.hasOnlyKeys(MEDIA_PICK_KEYS)) return null
        val subjectKind = obj.strictString("subject_kind")?.let(Blocks1SubjectKind::fromWire) ?: return null
        val primaryId = obj.strictString("primary_id") ?: return null
        if (!isSafeSubjectId(primaryId, subjectKind)) return null
        val title = obj.optionalSingleLine("title", 80) ?: return null
        val subtitle = obj.optionalSingleLine("subtitle", 80) ?: return null
        val mediaKey = obj.optionalMediaKey() ?: return null
        val rawReasons = obj.get("primary_reason_keys")?.takeIf { it.isJsonArray }?.asJsonArray ?: return null
        if (rawReasons.size() !in 1..2) return null
        val reasons = mutableListOf<String>()
        for (el in rawReasons) {
            val s = el.strictStringOrNull()?.let { singleLineOrNull(it, 80) } ?: return null
            if (s in reasons) return null
            reasons += s
        }
        val tradeoff = obj.strictString("tradeoff")?.let { singleLineOrNull(it, 80) } ?: return null
        val status = obj.strictString("verified_status")?.let(Blocks1VerifiedStatus::fromWire) ?: return null
        val altIdEl = obj.get("alt_id")
        val altId = if (altIdEl == null || altIdEl.isJsonNull) {
            null
        } else {
            val rawAlt = altIdEl.strictStringOrNull() ?: return null
            if (!isSafeSubjectId(rawAlt, subjectKind) || rawAlt == primaryId) return null
            rawAlt
        }
        val altWhen = obj.optionalSingleLine("alt_when", 80) ?: return null
        if (altWhen.value != null && altId == null) return null
        val actions = obj.optionalEnumList("actions", 6, Blocks1MediaPickAction::fromWire) ?: return null
        return LioBlocks1Block.MediaPickCard(
            subjectKind = subjectKind,
            primaryId = primaryId,
            title = title.value,
            subtitle = subtitle.value,
            mediaKey = mediaKey.value,
            primaryReasonKeys = reasons,
            tradeoff = tradeoff,
            altId = altId,
            altWhen = altWhen.value,
            verifiedStatus = status,
            actions = actions,
        )
    }

    private fun parseDriverAction(obj: JsonObject): LioBlocks1Block.DriverActionCard? {
        if (!obj.hasOnlyKeys(DRIVER_KEYS)) return null
        val dest = obj.strictString("destination_zh")?.let { singleLineOrNull(it, 40) } ?: return null
        val primary = obj.strictString("primary_action")?.let(Blocks1DriverPrimaryAction::fromWire) ?: return null
        val address = obj.optionalSingleLine("address_zh", 80) ?: return null
        val landmark = obj.optionalSingleLine("landmark", 40) ?: return null
        val pickup = obj.optionalSingleLine("pickup_note", 60) ?: return null
        val gloss = obj.optionalSingleLine("gloss", 160) ?: return null
        val eyebrow = obj.optionalSingleLine("eyebrow", 40) ?: return null
        val mediaKey = obj.optionalMediaKey() ?: return null
        val secondary = obj.optionalEnumList("secondary_actions", 2, Blocks1DriverSecondaryAction::fromWire) ?: return null
        return LioBlocks1Block.DriverActionCard(
            destinationZh = dest,
            addressZh = address.value,
            landmark = landmark.value,
            pickupNote = pickup.value,
            gloss = gloss.value,
            eyebrow = eyebrow.value,
            mediaKey = mediaKey.value,
            primaryAction = primary,
            secondaryActions = secondary,
        )
    }

    private fun parseShopCard(obj: JsonObject): LioBlocks1Block.ShopCard? {
        if (!obj.hasOnlyKeys(SHOP_KEYS)) return null
        val mode = obj.strictString("mode")?.let(Blocks1ShopMode::fromWire) ?: return null
        val itemLabel = obj.strictString("item_label")?.let { singleLineOrNull(it, 80) } ?: return null
        if (hasForbiddenShopClaim(itemLabel)) return null
        val scope = obj.strictString("price_verdict_scope")?.let(Blocks1PriceVerdictScope::fromWire) ?: return null
        val rawChecks = obj.get("spec_checks")?.takeIf { it.isJsonArray }?.asJsonArray ?: return null
        if (rawChecks.size() !in 1..5) return null
        val seenKeys = mutableSetOf<Blocks1SpecCheckKey>()
        val checks = mutableListOf<Blocks1SpecCheck>()
        for (el in rawChecks) {
            val raw = el.strictStringOrNull()?.let { singleLineOrNull(it, 80) } ?: return null
            val parts = raw.split(':')
            if (parts.size != 2) return null
            val key = Blocks1SpecCheckKey.fromWire(parts[0]) ?: return null
            val status = Blocks1SpecCheckStatus.fromWire(parts[1]) ?: return null
            if (!seenKeys.add(key)) return null
            checks += Blocks1SpecCheck(key, status)
        }
        val barcodeEl = obj.get("barcode")
        val barcode = if (barcodeEl == null || barcodeEl.isJsonNull) {
            null
        } else {
            val raw = barcodeEl.strictStringOrNull() ?: return null
            if (!isAsciiAlnum(raw)) return null
            raw
        }
        val quoted = obj.optionalPriceCny("quoted_price_cny") ?: return null
        val sampleMin = obj.optionalPriceCny("sample_min_cny") ?: return null
        val sampleMax = obj.optionalPriceCny("sample_max_cny") ?: return null
        if ((sampleMin.value == null) != (sampleMax.value == null)) return null
        if (sampleMin.value != null && sampleMax.value != null) {
            if (BigDecimal(sampleMin.value) > BigDecimal(sampleMax.value)) return null
        }
        val countEl = obj.get("sample_count")
        val sampleCount = if (countEl == null || countEl.isJsonNull) {
            null
        } else {
            val n = obj.strictInt("sample_count") ?: return null
            if (n !in 1..100_000) return null
            n
        }
        val observedAtEl = obj.get("observed_at")
        val observedAt = if (observedAtEl == null || observedAtEl.isJsonNull) {
            null
        } else {
            val raw = observedAtEl.strictStringOrNull() ?: return null
            if (!isValidIsoDay(raw)) return null
            raw
        }
        val mediaKey = obj.optionalMediaKey() ?: return null
        val kwEl = obj.get("search_keywords_zh")
        val keywords = if (kwEl == null || kwEl.isJsonNull) {
            null
        } else {
            if (!kwEl.isJsonArray || kwEl.asJsonArray.size() !in 1..4) return null
            val list = mutableListOf<String>()
            for (el in kwEl.asJsonArray) {
                val kw = el.strictStringOrNull()?.let { singleLineOrNull(it, 40) } ?: return null
                if (kw in list || hasForbiddenShopClaim(kw)) return null
                list += kw
            }
            list
        }
        val inquiry = obj.optionalSingleLine("inquiry_zh", 120) ?: return null
        if (inquiry.value != null && hasForbiddenShopClaim(inquiry.value)) return null
        val sizeUnconfirmed = if (obj.has("size_unconfirmed")) {
            val el = obj.get("size_unconfirmed")
            if (el == null || !el.isJsonPrimitive || !el.asJsonPrimitive.isBoolean) return null
            el.asBoolean
        } else {
            false
        }
        val actions = obj.optionalEnumList("actions", 5, Blocks1ShopAction::fromWire) ?: return null
        return LioBlocks1Block.ShopCard(
            mode = mode,
            itemLabel = itemLabel,
            priceVerdictScope = scope,
            specChecks = checks,
            barcode = barcode,
            quotedPriceCny = quoted.value,
            sampleMinCny = sampleMin.value,
            sampleMaxCny = sampleMax.value,
            sampleCount = sampleCount,
            observedAt = observedAt,
            mediaKey = mediaKey.value,
            searchKeywordsZh = keywords,
            inquiryZh = inquiry.value,
            sizeUnconfirmed = sizeUnconfirmed,
            actions = actions,
        )
    }

    private fun parseTripDiff(obj: JsonObject): LioBlocks1Block.TripDiffCard? {
        if (!obj.hasOnlyKeys(TRIP_DIFF_KEYS)) return null
        val summary = obj.strictString("summary")?.let { singleLineOrNull(it, 120) } ?: return null
        val status = obj.strictString("status")?.let(Blocks1TripDiffStatus::fromWire) ?: return null
        val rawChanges = obj.get("changes")?.takeIf { it.isJsonArray }?.asJsonArray ?: return null
        if (rawChanges.size() !in 1..8) return null
        val changes = mutableListOf<Blocks1TripDiffChange>()
        for (el in rawChanges) {
            if (!el.isJsonObject) return null
            val row = el.asJsonObject
            if (!row.hasOnlyKeys(TRIP_DIFF_CHANGE_KEYS)) return null
            val op = row.strictString("op")?.let(Blocks1TripDiffOp::fromWire) ?: return null
            val label = row.strictString("label")?.let { singleLineOrNull(it, 80) } ?: return null
            val dayLabel = row.optionalSingleLine("day_label", 32) ?: return null
            val detail = row.optionalSingleLine("detail", 120) ?: return null
            changes += Blocks1TripDiffChange(op, label, dayLabel.value, detail.value)
        }
        val actions = obj.optionalEnumList("actions", 3, Blocks1TripDiffAction::fromWire) ?: return null
        return LioBlocks1Block.TripDiffCard(summary, changes, status, actions)
    }

    private fun parseInlineToolAction(obj: JsonObject): LioBlocks1Block.InlineToolAction? {
        if (!obj.hasOnlyKeys(INLINE_TOOL_KEYS)) return null
        val action = obj.strictString("action")?.let(Blocks1InlineToolActionKind::fromWire) ?: return null
        val label = obj.optionalSingleLine("label", 40) ?: return null
        val targetEl = obj.get("target_id")
        val targetId = if (targetEl == null || targetEl.isJsonNull) {
            null
        } else {
            val raw = targetEl.strictStringOrNull() ?: return null
            if (!isCatalogPlaceId(raw) && !SAFE_KEY_RE.matches(raw)) return null
            raw
        }
        return LioBlocks1Block.InlineToolAction(action, label.value, targetId)
    }

    private fun parseMemoryToast(obj: JsonObject): LioBlocks1Block.MemoryToast? {
        if (!obj.hasOnlyKeys(MEMORY_TOAST_KEYS)) return null
        val toastId = obj.strictString("toast_id") ?: return null
        if (!SAFE_KEY_RE.matches(toastId)) return null
        val summary = obj.strictString("summary")?.let { singleLineOrNull(it, 120) } ?: return null
        val scope = obj.strictString("scope")?.let(Blocks1MemoryToastScope::fromWire) ?: return null
        val subject = obj.strictString("subject")?.let(Blocks1MemoryToastSubject::fromWire) ?: return null
        if (scope == Blocks1MemoryToastScope.LONG_TERM && subject != Blocks1MemoryToastSubject.SELF) return null
        val actions = obj.optionalEnumList("actions", 2, Blocks1MemoryToastAction::fromWire) ?: return null
        return LioBlocks1Block.MemoryToast(toastId, summary, scope, subject, actions)
    }

    private fun parseLegacyCardWrapper(obj: JsonObject): LioBlocks1Block.LegacyCard? {
        if (obj.keySet() != LEGACY_WRAPPER_KEYS) return null
        val cardObj = obj.get("card")?.takeIf { it.isJsonObject }?.asJsonObject ?: return null
        val parsed = parseLegacyCard(cardObj) ?: return null
        return LioBlocks1Block.LegacyCard(parsed)
    }

    private fun parseLegacyCard(card: JsonObject): Blocks1LegacyCard? {
        val kind = card.strictString("kind") ?: return null
        return when (kind) {
            "source" -> {
                if (card.keySet() != setOf("kind", "title", "url", "observed_at", "publisher", "published_on")) return null
                val title = card.strictString("title")?.let { singleLineOrNull(it, 80) } ?: return null
                val url = card.strictString("url")?.let { singleLineOrNull(it, 500) } ?: return null
                val host = verifiedPublicHttpsHost(url) ?: return null
                // Fail-closed at parse time if URL encoding depth or URI syntax is unsafe for official routing.
                if (runCatching {
                        CustomTabsL1Router.matchOfficialExclusive(venueName = title, destinationUrl = url)
                    }.isFailure
                ) {
                    return null
                }
                val observedAt = card.strictString("observed_at") ?: return null
                if (!isValidIsoDay(observedAt)) return null
                val publisher = card.strictString("publisher")?.let { singleLineOrNull(it, 60) } ?: return null
                val publishedOn = card.strictString("published_on") ?: return null
                if (!isValidIsoDay(publishedOn)) return null
                Blocks1LegacyCard.Source(title, url, host, observedAt, publisher, publishedOn)
            }
            "steps" -> {
                if (!card.hasOnlyKeys(setOf("kind", "steps", "destination_zh"))) return null
                val lines = card.stringList("steps", 80, 2..6) ?: return null
                val dest = card.optionalSingleLine("destination_zh", 40) ?: return null
                if (lines.any(::hasForbiddenStepsContent)) return null
                if (dest.value != null && hasForbiddenStepsContent(dest.value)) return null
                Blocks1LegacyCard.Steps(lines, dest.value)
            }
            "local_help" -> {
                if (card.keySet() != setOf("kind", "channels", "numbers")) return null
                val channels = card.stringList("channels", 420, 1..9) ?: return null
                val numbers = card.stringList("numbers", 16, 1..8) ?: return null
                Blocks1LegacyCard.LocalHelp(channels, numbers)
            }
            "allergy_offer" -> {
                if (card.keySet() != setOf("kind", "items")) return null
                val items = card.stringList("items", 16, 0..9) ?: return null
                val canonical = CANONICAL_ALLERGEN_ORDER.filter { it in items }
                if (items != canonical) return null
                Blocks1LegacyCard.AllergyOffer(items)
            }
            "ask" -> {
                if (!card.hasOnlyKeys(setOf("kind", "zh", "gloss", "original"))) return null
                val zh = card.strictString("zh")?.let { singleLineOrNull(it, 160) } ?: return null
                val gloss = card.strictString("gloss")?.let { singleLineOrNull(it, 320) } ?: return null
                val origEl = card.get("original")
                val orig = if (origEl == null || origEl.isJsonNull) {
                    null
                } else {
                    val rawOrig = origEl.strictStringOrNull() ?: return null
                    if (rawOrig.isEmpty()) {
                        null
                    } else {
                        if (hasLoneSurrogate(rawOrig) || !isMaskedAskOriginal(rawOrig)) return null
                        rawOrig
                    }
                }
                Blocks1LegacyCard.Ask(zh, gloss, orig)
            }
            "save_phrase_hint" -> {
                if (card.keySet() != setOf("kind", "zh", "gloss", "phrase_kind")) return null
                val zh = card.strictString("zh")?.let { singleLineOrNull(it, 120) } ?: return null
                val gloss = card.strictString("gloss")?.let { singleLineOrNull(it, 160) } ?: return null
                val phraseKind = card.strictString("phrase_kind")?.let(Blocks1PhraseKind::fromWire) ?: return null
                Blocks1LegacyCard.SavePhraseHint(zh, gloss, phraseKind)
            }
            else -> null
        }
    }

    private data class Opt<T>(val value: T?)

    private fun JsonObject.hasOnlyKeys(allowed: Set<String>): Boolean = keySet().all { it in allowed }

    private fun JsonElement?.strictStringOrNull(): String? =
        if (this != null && isJsonPrimitive && asJsonPrimitive.isString) asString else null

    private fun JsonObject.strictString(key: String): String? = get(key).strictStringOrNull()

    private fun JsonObject.strictInt(key: String): Int? {
        val el = get(key) ?: return null
        if (!el.isJsonPrimitive || !el.asJsonPrimitive.isNumber) return null
        val raw = el.asString
        if (!raw.matches(Regex("^-?[0-9]+$"))) return null
        return raw.toIntOrNull()
    }

    private fun JsonObject.optionalSingleLine(key: String, maxChars: Int): Opt<String>? {
        val el = get(key)
        if (el == null || el.isJsonNull) return Opt(null)
        val raw = el.strictStringOrNull() ?: return null
        val clean = singleLineOrNull(raw, maxChars) ?: return null
        return Opt(clean)
    }

    private fun JsonObject.optionalMediaKey(): Opt<String>? {
        val el = get("media_key")
        if (el == null || el.isJsonNull) return Opt(null)
        val raw = el.strictStringOrNull() ?: return null
        return if (isSafeMediaKey(raw)) Opt(raw) else null
    }

    private fun JsonObject.optionalPriceCny(key: String): Opt<String>? {
        val el = get(key)
        if (el == null || el.isJsonNull) return Opt(null)
        val raw = el.strictStringOrNull() ?: return null
        return if (isQuotedPriceCny(raw)) Opt(raw) else null
    }

    private fun <T> JsonObject.optionalEnumList(
        key: String,
        maxCount: Int,
        parse: (String) -> T?,
    ): List<T>? {
        val el = get(key)
        if (el == null || el.isJsonNull) return emptyList()
        if (!el.isJsonArray || el.asJsonArray.size() > maxCount) return null
        val result = mutableListOf<T>()
        for (item in el.asJsonArray) {
            val raw = item.strictStringOrNull() ?: return null
            val parsed = parse(raw) ?: return null
            if (parsed in result) return null
            result += parsed
        }
        return result
    }

    private fun JsonObject.stringList(key: String, maxChars: Int, countRange: IntRange): List<String>? {
        val el = get(key) ?: return null
        if (!el.isJsonArray || el.asJsonArray.size() !in countRange) return null
        val out = mutableListOf<String>()
        for (item in el.asJsonArray) {
            val s = item.strictStringOrNull()?.let { singleLineOrNull(it, maxChars) } ?: return null
            out += s
        }
        return out
    }

    private fun isSafeSubjectId(id: String, kind: Blocks1SubjectKind): Boolean =
        if (kind == Blocks1SubjectKind.PLACE) isCatalogPlaceId(id) else SAFE_KEY_RE.matches(id)

    fun isSafeMediaKey(value: String): Boolean {
        if (value.isEmpty() || value.length > 128) return false
        if (!SAFE_MEDIA_KEY_CHARS_RE.matches(value)) return false
        if ("://" in value || ".." in value || value.startsWith('/') || value.endsWith('/')) return false
        return value.split('/').all { seg -> seg.isNotEmpty() && seg != "." && seg != ".." }
    }

    private fun isValidIsoDay(raw: String): Boolean {
        if (!ISO_DAY_RE.matches(raw)) return false
        return try {
            LocalDate.parse(raw)
            true
        } catch (_: DateTimeParseException) {
            false
        }
    }

    private val FORBIDDEN_STEPS_SUBSTRINGS = listOf(
        "provider_id", "parent_id", "navigation_id", "binding_digest", "recording_ref",
        "raw_response_sha256", "source_sha256", "http://", "https://",
        "gcj-02", "gcj02", "wgs84", "wgs-84", "bd09", "bd-09",
        "¥", "￥", "$", "€", "£", "₩", "₽",
        "票价", "车费", "打车费", "起步价", "单价", "块钱", "人民币",
    )

    private val FORBIDDEN_STEPS_TOKENS = listOf(
        "rmb", "cny", "usd", "eur", "fare", "fares", "ticket price",
        "lat:", "lng:", "lon:", "latitude:", "longitude:",
    )

    private val PHONE_CUES_ZH = listOf("电话", "手机", "号码", "联系方式", "打给")
    private val PHONE_CUES_EN = setOf("call", "phone", "telephone", "cellphone", "mobile", "tel", "number", "numbers")
    private val HANZI_DIGITS = setOf('〇', '零', '一', '二', '三', '四', '五', '六', '七', '八', '九')
    private val SPLIT_MARKS = setOf(',', '、', '·', '・')
    private val CLAUSE_BREAKS = setOf('。', '！', '？', '!', '?', '；', ';', '\n', ',', '，')

    private fun isInvisibleFiller(cp: Int): Boolean = when (cp) {
        0x3164, 0x115F, 0x1160, 0xFFA0, 0x2800, 0x034F, 0x17B4, 0x17B5 -> true
        else -> false
    }

    private fun hasLoneSurrogate(text: String): Boolean {
        var i = 0
        while (i < text.length) {
            val ch = text[i]
            if (Character.isHighSurrogate(ch)) {
                if (i + 1 >= text.length || !Character.isLowSurrogate(text[i + 1])) return true
                i += 2
            } else if (Character.isLowSurrogate(ch)) {
                return true
            } else {
                i++
            }
        }
        return false
    }

    private fun containsUnsafeChars(text: String, allowNewlines: Boolean): Boolean {
        if (hasLoneSurrogate(text)) return true
        var i = 0
        while (i < text.length) {
            val cp = text.codePointAt(i)
            val isNl = allowNewlines && (cp == '\n'.code || cp == '\r'.code)
            if (!isNl && cp != 0x20 && cp != 0x200D && cp != 0xFE0E && cp != 0xFE0F) {
                val nonChar = cp in 0xFDD0..0xFDEF || (cp and 0xFFFE) == 0xFFFE
                if (nonChar || isInvisibleFiller(cp)) return true
                val type = Character.getType(cp).toByte()
                if (type == Character.CONTROL ||
                    type == Character.FORMAT ||
                    type == Character.SURROGATE ||
                    type == Character.PRIVATE_USE ||
                    type == Character.LINE_SEPARATOR ||
                    type == Character.PARAGRAPH_SEPARATOR
                ) {
                    return true
                }
            }
            i += Character.charCount(cp)
        }
        return false
    }

    private fun singleLineOrNull(raw: String, maxCodePoints: Int): String? {
        val checked = runCatching { raw.catalogSingleLine(maxCodePoints) }.getOrNull() ?: return null
        var i = 0
        while (i < checked.length) {
            val cp = checked.codePointAt(i)
            if (isInvisibleFiller(cp)) return null
            i += Character.charCount(cp)
        }
        return checked
    }

    private fun hasForbiddenStepsContent(text: String): Boolean {
        val normalized = Normalizer.normalize(text, Normalizer.Form.NFKC)
        val lowered = normalized.lowercase()
        if (FORBIDDEN_STEPS_SUBSTRINGS.any { it in lowered }) return true
        if (hasAsciiTokenPhrase(lowered, FORBIDDEN_STEPS_TOKENS)) return true
        if (hasCoordinatePair(normalized) || hasInternalIdToken(normalized) || hasDigitYuan(normalized)) return true
        return false
    }

    private fun hasAsciiTokenPhrase(lowered: String, phrases: List<String>): Boolean {
        val endLimit = lowered.length
        for (phrase in phrases) {
            var start = 0
            val pLen = phrase.length
            val checkBefore = phrase.first() in 'a'..'z'
            val checkAfter = phrase.last() in 'a'..'z'
            while (true) {
                val idx = lowered.indexOf(phrase, start)
                if (idx == -1) break
                val beforeOk = !checkBefore || idx == 0 || lowered[idx - 1] !in 'a'..'z'
                val afterPos = idx + pLen
                val afterOk = !checkAfter || afterPos >= endLimit || lowered[afterPos] !in 'a'..'z'
                if (beforeOk && afterOk) return true
                start = idx + 1
            }
        }
        return false
    }

    private fun isCoordNumber(token: String): Boolean {
        val body = if (token.startsWith('-')) token.substring(1) else token
        val dot = body.indexOf('.')
        if (dot <= 0 || dot >= body.length - 2) return false
        val whole = body.substring(0, dot)
        val frac = body.substring(dot + 1)
        return frac.length >= 2 && whole.all { it in '0'..'9' } && frac.all { it in '0'..'9' }
    }

    private fun hasCoordinatePair(text: String): Boolean {
        var start = 0
        while (true) {
            val comma = text.indexOf(',', start)
            if (comma == -1) return false
            var left = comma - 1
            while (left >= 0 && text[left] == ' ') left--
            val leftEnd = left + 1
            while (left >= 0 && (text[left] in '0'..'9' || text[left] == '.' || text[left] == '-')) left--
            val leftNum = text.substring(left + 1, leftEnd)
            var right = comma + 1
            while (right < text.length && text[right] == ' ') right++
            val rightStart = right
            while (right < text.length && (text[right] in '0'..'9' || text[right] == '.' || text[right] == '-')) right++
            val rightNum = text.substring(rightStart, right)
            if (isCoordNumber(leftNum) && isCoordNumber(rightNum)) return true
            start = comma + 1
        }
    }

    private fun hasInternalIdToken(text: String): Boolean {
        var i = 0
        val n = text.length
        while (i < n) {
            val ch = text[i]
            if (ch in 'a'..'z' || ch in 'A'..'Z' || ch in '0'..'9' || ch == '_' || ch == '-') {
                var j = i
                while (j < n && (text[j] in 'a'..'z' || text[j] in 'A'..'Z' || text[j] in '0'..'9' || text[j] == '_' || text[j] == '-')) {
                    j++
                }
                val token = text.substring(i, j)
                val low = token.lowercase()
                if (low.startsWith("op-") && low.length >= 6) return true
                if (isCatalogPlaceId(low)) return true
                for (part in token.replace('-', '_').split('_')) {
                    if (part.length in 8..16 && part.lowercase().startsWith("b0") &&
                        isAsciiAlnum(part) && part.any { it in '0'..'9' }
                    ) {
                        return true
                    }
                }
                i = j
            } else {
                i++
            }
        }
        return false
    }

    private fun hasDigitYuan(text: String): Boolean {
        var start = 0
        while (true) {
            val idx = text.indexOf('元', start)
            if (idx == -1) return false
            var prev = idx - 1
            while (prev >= 0 && text[prev] == ' ') prev--
            if (prev >= 0 && text[prev] in '0'..'9') return true
            start = idx + 1
        }
    }

    private fun foldNumbersForMaskCheck(text: String): String {
        val sb = StringBuilder(text.length)
        var i = 0
        while (i < text.length) {
            val cp = text.codePointAt(i)
            val chunk = String(Character.toChars(cp))
            val nfkc = Normalizer.normalize(chunk, Normalizer.Form.NFKC)
            var j = 0
            while (j < nfkc.length) {
                val partCp = nfkc.codePointAt(j)
                val type = Character.getType(partCp).toByte()
                if (type == Character.FORMAT ||
                    type == Character.NON_SPACING_MARK ||
                    type == Character.ENCLOSING_MARK ||
                    partCp == 0x115F || partCp == 0x1160 || partCp == 0x3164 || partCp == 0xFFA0
                ) {
                    j += Character.charCount(partCp)
                    continue
                }
                when {
                    type == Character.SPACE_SEPARATOR ||
                        type == Character.LINE_SEPARATOR ||
                        type == Character.PARAGRAPH_SEPARATOR ||
                        Character.isWhitespace(partCp) -> sb.append(' ')
                    type == Character.DASH_PUNCTUATION ||
                        partCp == 0x2212 || partCp == 0xFE63 || partCp == 0xFF0D -> sb.append('-')
                    Character.isDigit(partCp) -> {
                        val digit = Character.getNumericValue(partCp)
                        if (digit in 0..9) sb.append(('0'.code + digit).toChar())
                        else sb.append(Character.toChars(partCp))
                    }
                    partCp in 0x24EA..0x24EA -> sb.append('0')
                    partCp in 0x2460..0x2468 -> sb.append(('1'.code + (partCp - 0x2460)).toChar())
                    partCp in 0x2776..0x277E -> sb.append(('1'.code + (partCp - 0x2776)).toChar())
                    partCp in 0x2780..0x2788 -> sb.append(('1'.code + (partCp - 0x2780)).toChar())
                    partCp in 0x278A..0x2792 -> sb.append(('1'.code + (partCp - 0x278A)).toChar())
                    else -> sb.append(Character.toChars(partCp))
                }
                j += Character.charCount(partCp)
            }
            i += Character.charCount(cp)
        }
        return sb.toString()
    }

    private fun isMaskedAskOriginal(text: String): Boolean {
        val norm = foldNumbersForMaskCheck(text)

        fun collectSpans(source: String, member: (Char) -> Boolean, hide: (String) -> Boolean): List<IntRange> {
            val out = mutableListOf<IntRange>()
            var start = -1
            for (idx in 0..source.length) {
                val match = idx < source.length && member(source[idx])
                if (match) {
                    if (start < 0) start = idx
                } else if (start >= 0) {
                    if (hide(source.substring(start, idx))) out += start until idx
                    start = -1
                }
            }
            return out
        }

        // 1. Word tokens containing >= 5 digits or an email address must already be masked.
        val tokenSpans = collectSpans(
            source = norm,
            member = { ch -> ch in 'a'..'z' || ch in 'A'..'Z' || ch in '0'..'9' || ch in "@._-" },
            hide = { run ->
                val core = run.trimEnd('.', '-', '_')
                core.count { it in '0'..'9' } >= 5 || ('@' in core && '.' in core)
            },
        )
        if (tokenSpans.isNotEmpty()) return false

        // 2. Phone-like runs containing >= 7 digits must already be masked.
        val phoneSpans = collectSpans(
            source = norm,
            member = { ch -> ch in '0'..'9' || ch in " -+()/" },
            hide = { run -> run.count { it in '0'..'9' } >= 7 },
        )
        if (phoneSpans.isNotEmpty()) return false

        // 3. Mainland mobile numbers in Chinese numerals or split by commas/middle dots near phone cue words.
        val lowerNorm = norm.lowercase()
        val enCueWords = collectSpans(
            source = lowerNorm,
            member = { ch -> ch in 'a'..'z' },
            hide = { run -> run in PHONE_CUES_EN },
        )
        fun isCued(a: Int, b: Int): Boolean {
            var left = a
            while (left > 0 && norm[left - 1] !in CLAUSE_BREAKS) left--
            var right = b
            while (right < norm.length && norm[right] !in CLAUSE_BREAKS) right++
            val windows = listOf(
                minOf(left, maxOf(a - 12, 0)) to a,
                b to minOf(norm.length, maxOf(right, b + 12)),
            )
            return windows.any { (start, end) ->
                val slice = norm.substring(start, end)
                PHONE_CUES_ZH.any { it in slice } || enCueWords.any { w -> w.first >= start && (w.last + 1) <= end }
            }
        }
        val hanziPhones = collectSpans(
            source = norm,
            member = { ch -> ch in HANZI_DIGITS },
            hide = { run -> run.length == 11 && run[0] == '一' && run[1] in "三四五六七八九" },
        )
        if (hanziPhones.any { isCued(it.first, it.last + 1) }) return false

        val splitRuns = collectSpans(
            source = norm,
            member = { ch -> ch in '0'..'9' || ch in " -+" || ch in SPLIT_MARKS },
            hide = { run -> run.any { it in SPLIT_MARKS } },
        )
        for (span in splitRuns) {
            val run = norm.substring(span.first, span.last + 1)
            val digitIndices = run.indices.filter { run[it] in '0'..'9' }
            if (digitIndices.isEmpty()) continue
            val firstDigit = digitIndices.first()
            val relStart = if (firstDigit > 0 && run[firstDigit - 1] == '+') firstDigit - 1 else firstDigit
            val a = span.first + relStart
            val b = span.first + digitIndices.last() + 1
            val sub = norm.substring(a, b)
            var number = sub.filter { it in '0'..'9' }
            if (sub.startsWith('+') && number.startsWith("86")) number = number.substring(2)
            else if (number.startsWith("0086")) number = number.substring(4)
            if (number.length == 11 && number[0] == '1' && number[1] in "3456789" &&
                sub.any { it in SPLIT_MARKS } && isCued(a, b)
            ) {
                return false
            }
        }
        return true
    }
}
