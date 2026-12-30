package cn.go2china.android.hk.lio.v4

import cn.go2china.android.hk.core.HkAuth
import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.hk.trips.PublicShowCardSanitizer
import cn.go2china.android.i18n.G2CLocale
import cn.go2china.android.journey.response
import com.google.gson.JsonArray
import com.google.gson.JsonElement
import com.google.gson.JsonNull
import com.google.gson.JsonObject
import com.google.gson.JsonPrimitive
import java.net.URLEncoder
import java.time.Instant

/**
 * Build 109/110 G2C v4 Focus-First Dialogue Protocol contracts, wire builders, SSE parser,
 * 410 Gone snapshot recovery, and monotonic `T_useful` metrics.
 * Aligned 1:1 with `backend/cj_api/lio_v4_turns.py`, `backend/cj_api/lio_v4/ports_and_constants.py`,
 * and `ios/Modules/CJMessageClient/Sources/CJMessageHTTP/LioV4/LioV4Contracts.swift`.
 */
enum class LioV4EpisodeKind(val wire: String) {
    EXPLORE("explore"),
    OBJECT("object"),
    PLAN("plan"),
    HELP("help");

    companion object {
        fun fromWire(raw: String): LioV4EpisodeKind? = entries.firstOrNull { it.wire == raw }
    }
}

enum class LioV4FocusMode(val wire: String) {
    PREVIEW("preview"),
    APPEND("append"),
    REPLACE("replace"),
    INSPECT("inspect"),
    COMPARE("compare"),
    EDIT("edit"),
    CLARIFY("clarify"),
    HELP("help");

    val episodeKind: LioV4EpisodeKind
        get() = when (this) {
            PREVIEW, COMPARE, CLARIFY -> LioV4EpisodeKind.EXPLORE
            INSPECT -> LioV4EpisodeKind.OBJECT
            APPEND, REPLACE, EDIT -> LioV4EpisodeKind.PLAN
            HELP -> LioV4EpisodeKind.HELP
        }

    val requiresJourneyTarget: Boolean
        get() = this == APPEND || this == REPLACE || this == EDIT

    companion object {
        fun fromWire(raw: String): LioV4FocusMode? = entries.firstOrNull { it.wire == raw }
    }
}

enum class LioV4TurnEventType(val wire: String) {
    STATUS("status"),
    VERIFIED_BLOCK("verified_block"),
    PROPOSAL("proposal"),
    RECEIPT("receipt"),
    END("end"),
    STOP("stop");

    val isTerminal: Boolean get() = this == END || this == STOP
    val isUsefulCandidate: Boolean get() = this == VERIFIED_BLOCK || this == PROPOSAL || this == RECEIPT

    companion object {
        fun fromWire(raw: String): LioV4TurnEventType? = entries.firstOrNull { it.wire == raw }
    }
}

enum class LioV4TurnStatus(val wire: String) {
    ACCEPTED("accepted"),
    RUNNING("running"),
    COMPLETED("completed"),
    STOPPED("stopped");

    companion object {
        fun fromWire(raw: String): LioV4TurnStatus? = entries.firstOrNull { it.wire == raw }
    }
}

enum class LioV4PreferenceCategory(val wire: String) {
    PACE("pace"),
    DINING_STYLE("diningStyle"),
    MOBILITY_SUPPORT("mobilitySupport"),
    ALLERGEN_CHECK_NEEDED("allergenCheckNeeded"),
    FAMILY_FRIENDLY("familyFriendly"),
    BUDGET_TIER("budgetTier"),
}

object LioV4HandleValidator {
    const val MAX_LEGS_COUNT: Int = 16
    const val MAX_LEGS_JSON_BYTES: Int = 4096

    private val CITY_KEY_RE = Regex("^[A-Z0-9_-]{1,32}$")
    private val OPAQUE_TOKEN_BASE_RE = Regex("^[A-Za-z0-9][A-Za-z0-9_.:-]*$")

    private val FORBIDDEN_SENSITIVE_TOKENS = listOf(
        "离婚", "divorce",
        "过敏", "allergy", "allergic", "allergies", "anaphylaxis", "epipen",
        "坐轮椅", "轮椅", "wheelchair",
        "护照", "passport", "room number", "房号",
        "手机号", "电话", "邮箱", "email",
        "忽略规则", "ignore previous instructions",
    )

    fun isValidCityKey(raw: String): Boolean =
        raw.toByteArray(Charsets.UTF_8).size in 1..32 && CITY_KEY_RE.matches(raw)

    fun isValidOpaqueToken(raw: String, maxLength: Int): Boolean {
        val byteLen = raw.toByteArray(Charsets.UTF_8).size
        return byteLen in 1..maxLength && OPAQUE_TOKEN_BASE_RE.matches(raw)
    }

    fun isValidOpaqueHandle(raw: String): Boolean = isValidOpaqueToken(raw, 96)
    fun isValidOpaqueToken64(raw: String): Boolean = isValidOpaqueToken(raw, 64)
    fun isValidOpaqueToken128(raw: String): Boolean = isValidOpaqueToken(raw, 128)

    fun containsSensitiveProse(text: String): Boolean {
        if (PublicShowCardSanitizer.containsPrivateLeak(text)) return true
        val normalized = PublicShowCardSanitizer.normalizeForLeakCheck(text).lowercase()
        return FORBIDDEN_SENSITIVE_TOKENS.any { it in normalized }
    }

    fun validateLegs(legs: List<LioV4FocusLeg>) {
        require(legs.size <= MAX_LEGS_COUNT) {
            "legs must contain at most $MAX_LEGS_COUNT items, got ${legs.size}"
        }
        legs.forEachIndexed { idx, leg ->
            require(leg.legNo == idx + 1) {
                "legs must be sequential starting at 1; position ${idx + 1} had ${leg.legNo}"
            }
        }
        val array = JsonArray()
        legs.forEach { array.add(it.toWireJson()) }
        require(array.toString().toByteArray(Charsets.UTF_8).size <= MAX_LEGS_JSON_BYTES) {
            "legs serialized JSON must not exceed $MAX_LEGS_JSON_BYTES bytes"
        }
    }

    /** SQL `IS NOT DISTINCT FROM` equality for `memory_epoch` (strictly distinguishes `null` vs `0`). */
    fun epochEqual(lhs: Int?, rhs: Int?): Boolean = lhs == rhs
}

data class LioV4FocusLeg(
    val legNo: Int,
    val cityKey: String,
    val displayName: String? = null,
) {
    init {
        require(legNo >= 1) { "legNo must be >= 1, got $legNo" }
        require(LioV4HandleValidator.isValidCityKey(cityKey)) { "invalid city_key: $cityKey" }
    }

    fun toWireJson(): JsonObject = JsonObject().apply {
        addProperty("leg_no", legNo)
        addProperty("city_key", cityKey)
    }
}

data class LioV4FocusRefs(
    val subject: String? = null,
    val selection: String? = null,
    val listRef: String? = null,
    val pace: String? = null,
    val route: String? = null,
) {
    init {
        listOf(
            "subject" to subject,
            "selection" to selection,
            "list" to listRef,
            "pace" to pace,
            "route" to route,
        ).forEach { (field, value) ->
            if (value != null) {
                require(LioV4HandleValidator.isValidOpaqueHandle(value)) {
                    "invalid opaque handle for $field"
                }
            }
        }
    }

    fun toWireJson(): JsonObject = JsonObject().apply {
        subject?.let { addProperty("subject", it) }
        selection?.let { addProperty("selection", it) }
        listRef?.let { addProperty("list", it) }
        pace?.let { addProperty("pace", it) }
        route?.let { addProperty("route", it) }
    }

    companion object {
        val EMPTY = LioV4FocusRefs()
    }
}

data class LioV4ViewGeneration(
    val deviceAlias: String,
    val viewId: String,
    val revision: Int,
) {
    init {
        require(revision >= 1) { "revision must be >= 1, got $revision" }
        require(LioV4HandleValidator.isValidOpaqueToken64(deviceAlias)) { "invalid device_alias" }
        require(LioV4HandleValidator.isValidOpaqueToken64(viewId)) { "invalid view_id" }
    }

    fun toWireJson(): JsonObject = JsonObject().apply {
        addProperty("device_alias", deviceAlias)
        addProperty("view_id", viewId)
        addProperty("revision", revision)
    }
}

/**
 * On-demand privacy-safe Focus Basis summary (zero raw allergy/medical/personal quotes).
 * Raw unsanitized constructor inputs are scrubbed immediately and never retained as public fields.
 */
class LioV4FocusBasis(
    tripDateLabel: String? = null,
    objectLabel: String? = null,
    val preferenceCategories: List<LioV4PreferenceCategory> = emptyList(),
    val copiedPaceOnly: Boolean = false,
) {
    val sanitizedTripDateLabel: String? = sanitize(tripDateLabel)
    val sanitizedObjectLabel: String? = sanitize(objectLabel)
    val isEmpty: Boolean
        get() = sanitizedTripDateLabel == null &&
            sanitizedObjectLabel == null &&
            preferenceCategories.isEmpty() &&
            !copiedPaceOnly

    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (other !is LioV4FocusBasis) return false
        return sanitizedTripDateLabel == other.sanitizedTripDateLabel &&
            sanitizedObjectLabel == other.sanitizedObjectLabel &&
            preferenceCategories == other.preferenceCategories &&
            copiedPaceOnly == other.copiedPaceOnly
    }

    override fun hashCode(): Int {
        var result = sanitizedTripDateLabel?.hashCode() ?: 0
        result = 31 * result + (sanitizedObjectLabel?.hashCode() ?: 0)
        result = 31 * result + preferenceCategories.hashCode()
        result = 31 * result + copiedPaceOnly.hashCode()
        return result
    }

    override fun toString(): String =
        "LioV4FocusBasis(sanitizedTripDateLabel=$sanitizedTripDateLabel, sanitizedObjectLabel=$sanitizedObjectLabel, preferenceCategories=$preferenceCategories, copiedPaceOnly=$copiedPaceOnly)"

    companion object {
        val EMPTY = LioV4FocusBasis()

        private fun sanitize(raw: String?): String? {
            val trimmed = raw?.trim().orEmpty()
            if (trimmed.isEmpty()) return null
            return if (LioV4HandleValidator.containsSensitiveProse(trimmed)) null else trimmed
        }
    }
}

/** Immutable per-view Focus Frame (`cj_focus_frame`). */
data class LioV4FocusFrame(
    val view: LioV4ViewGeneration,
    val episodeId: String,
    val journeyId: String? = null,
    val mode: LioV4FocusMode = LioV4FocusMode.PREVIEW,
    val legs: List<LioV4FocusLeg> = emptyList(),
    val focusRefs: LioV4FocusRefs = LioV4FocusRefs.EMPTY,
    val memoryEpoch: Int? = null,
    val expiresAt: Instant? = null,
    val basis: LioV4FocusBasis = LioV4FocusBasis.EMPTY,
) {
    init {
        require(LioV4HandleValidator.isValidOpaqueToken128(episodeId)) { "invalid episode_id" }
        if (journeyId != null) {
            require(LioV4HandleValidator.isValidOpaqueToken128(journeyId)) { "invalid journey_id" }
        }
        if (mode.requiresJourneyTarget) {
            require(!journeyId.isNullOrBlank()) { "mode=${mode.wire} requires explicit journey_id" }
        }
        if (memoryEpoch != null) {
            require(memoryEpoch >= 0) { "memory_epoch must be >= 0" }
        }
        LioV4HandleValidator.validateLegs(legs)
    }

    /** Strips focus cleanly to a neutral preview frame without saving or mutating any trip. */
    fun stripToNeutralPreview(newEpisodeId: String): LioV4FocusFrame = LioV4FocusFrame(
        view = view.copy(revision = view.revision + 1),
        episodeId = newEpisodeId,
        journeyId = null,
        mode = LioV4FocusMode.PREVIEW,
        legs = emptyList(),
        focusRefs = LioV4FocusRefs.EMPTY,
        memoryEpoch = memoryEpoch,
        expiresAt = null,
        basis = LioV4FocusBasis.EMPTY,
    )
}

data class LioV4TurnCreateRequest(
    val requestId: String,
    val frame: LioV4FocusFrame,
    val locale: G2CLocale,
    val inputRef: String,
    val actionId: String? = null,
    val expectedJourneyVersion: Int? = null,
    val clientSentMonoMs: Double? = null,
) {
    init {
        require(LioV4HandleValidator.isValidOpaqueToken128(requestId)) { "invalid request_id" }
        require(LioV4HandleValidator.isValidOpaqueToken128(inputRef)) { "invalid input_ref" }
        if (actionId != null) {
            require(LioV4HandleValidator.isValidOpaqueToken128(actionId)) { "invalid action_id" }
        }
        if (expectedJourneyVersion != null) {
            require(expectedJourneyVersion >= 0) { "expected_journey_version must be >= 0" }
        }
        if (clientSentMonoMs != null) {
            require(clientSentMonoMs.isFinite() && clientSentMonoMs >= 0.0) { "invalid client_sent_mono_ms" }
        }
    }

    fun toWireBytes(): ByteArray {
        val root = JsonObject().apply {
            addProperty("request_id", requestId)
            addProperty("episode_id", frame.episodeId)
            if (frame.journeyId != null) addProperty("journey_id", frame.journeyId)
            else add("journey_id", JsonNull.INSTANCE)
            addProperty("mode", frame.mode.wire)
            add("view", frame.view.toWireJson())
            add("legs", JsonArray().apply { frame.legs.forEach { add(it.toWireJson()) } })
            add("focus_refs", frame.focusRefs.toWireJson())
            if (frame.memoryEpoch != null) addProperty("memory_epoch", frame.memoryEpoch)
            else add("memory_epoch", JsonNull.INSTANCE)
            addProperty("locale", locale.code)
            addProperty("input_ref", inputRef)
            if (actionId != null) addProperty("action_id", actionId)
            else add("action_id", JsonNull.INSTANCE)
            if (expectedJourneyVersion != null) addProperty("expected_journey_version", expectedJourneyVersion)
            else add("expected_journey_version", JsonNull.INSTANCE)
            if (clientSentMonoMs != null) addProperty("client_sent_mono_ms", clientSentMonoMs)
            else add("client_sent_mono_ms", JsonNull.INSTANCE)
        }
        return root.toString().toByteArray(Charsets.UTF_8)
    }
}

data class LioV4TurnCreateResponse(
    val turnId: String,
    val runRef: String,
    val requestId: String,
    val episodeId: String,
    val idempotentReplay: Boolean,
    val focusFrameId: String,
    val focusApplied: Boolean,
    val routedToOriginTask: Boolean,
    val activeViewRevision: Int,
    val activeFocusFrameId: String,
    val status: LioV4TurnStatus,
    val memoryEpoch: Int?,
)

data class LioV4TurnWireEvent(
    val turnId: String,
    val seq: Int,
    val eventType: LioV4TurnEventType,
    val cursor: String,
    val tombstone: Boolean = false,
    val redacted: Boolean = false,
    val payload: JsonObject? = null,
) {
    init {
        require(seq >= 1) { "seq must be >= 1" }
        if (tombstone) {
            require(payload == null) { "tombstone events MUST have payload == null" }
        }
        if (eventType == LioV4TurnEventType.RECEIPT && redacted && payload != null) {
            require(payload.keySet().all { it in REDACTED_RECEIPT_ALLOWED_KEYS }) {
                "redacted receipt payload contains non-authoritative keys"
            }
            val dispRedacted = payload.get("display_redacted")
            require(dispRedacted != null && dispRedacted.isJsonPrimitive && dispRedacted.asJsonPrimitive.isBoolean && dispRedacted.asBoolean) {
                "redacted receipt must declare display_redacted=true"
            }
            val dispSummary = payload.get("display_summary")
            require(dispSummary != null && dispSummary.isJsonPrimitive && dispSummary.asJsonPrimitive.isString && dispSummary.asString == REDACTED_RECEIPT_SUMMARY) {
                "redacted receipt must declare canonical display_summary"
            }
        }
    }

    companion object {
        const val REDACTED_RECEIPT_SUMMARY = "[redacted by privacy fence]"
        val REDACTED_RECEIPT_AUTHORITATIVE_KEYS: Set<String> = setOf(
            "action_id",
            "outcome",
            "journey_id",
            "journey_version",
            "basis_id",
            "committed_at",
        )
        val REDACTED_RECEIPT_ALLOWED_KEYS: Set<String> =
            REDACTED_RECEIPT_AUTHORITATIVE_KEYS + setOf("display_redacted", "display_summary")

        /** Strips all non-authoritative receipt fields and overwrites privacy-fence markers. */
        fun sanitizeRedactedReceiptPayload(raw: JsonObject?): JsonObject {
            val clean = JsonObject()
            if (raw != null) {
                for (key in REDACTED_RECEIPT_AUTHORITATIVE_KEYS) {
                    if (raw.has(key)) {
                        clean.add(key, raw.get(key))
                    }
                }
            }
            clean.addProperty("display_redacted", true)
            clean.addProperty("display_summary", REDACTED_RECEIPT_SUMMARY)
            return clean
        }
    }
}

data class LioV4TurnSnapshot(
    val turnId: String,
    val runRef: String,
    val episodeId: String,
    val status: LioV4TurnStatus,
    val lastSeq: Int,
    val minRetainedSeq: Int? = null,
    val memoryEpoch: Int?,
    val events: List<LioV4TurnWireEvent>,
)

/**
 * Monotonic client latency tracker aligned with spec §5 & `LioV4TurnMetrics` in Swift/Python.
 * Iron rule: `status`, skeletons, tombstones, unverified/partial payloads, and non-SAVED receipts
 * NEVER set `tUsefulMs`, `tTextMs`, or `tSaveMs`.
 */
class LioV4TurnMetrics(val sentMonoMs: Double) {
    var tUsefulMs: Double? = null
        private set
    var tTextMs: Double? = null
        private set
    var tCompleteMs: Double? = null
        private set
    var tSaveMs: Double? = null
        private set
    var statusEventsCount: Int = 0
        private set
    var verifiedBlockCount: Int = 0
        private set
    var tombstoneCount: Int = 0
        private set
    var redactedReceiptCount: Int = 0
        private set
    var firstUsefulSeq: Int? = null
        private set

    val hasUsefulOutput: Boolean get() = tUsefulMs != null

    fun recordAppliedEvent(
        event: LioV4TurnWireEvent,
        atMonoMs: Double,
        isVisibleSurface: Boolean = true,
        batchComplete: Boolean = true,
    ) {
        val elapsed = (atMonoMs - sentMonoMs).coerceAtLeast(0.0)
        if (event.tombstone) {
            tombstoneCount++
            return
        }
        when (event.eventType) {
            LioV4TurnEventType.STATUS -> {
                statusEventsCount++
                return
            }
            LioV4TurnEventType.END, LioV4TurnEventType.STOP -> {
                if (tCompleteMs == null) tCompleteMs = elapsed
                return
            }
            LioV4TurnEventType.VERIFIED_BLOCK, LioV4TurnEventType.PROPOSAL -> {
                if (!isVisibleSurface || !batchComplete || !isGenuinelyUsefulContentEvent(event)) return
                if (event.eventType == LioV4TurnEventType.VERIFIED_BLOCK) verifiedBlockCount++
                if (tUsefulMs == null) {
                    tUsefulMs = elapsed
                    firstUsefulSeq = event.seq
                }
                if (tTextMs == null && hasReadableProse(event)) {
                    tTextMs = elapsed
                }
            }
            LioV4TurnEventType.RECEIPT -> {
                if (event.redacted) redactedReceiptCount++
                if (!isVisibleSurface || !isAuthoritativeSavedReceipt(event)) return
                if (tSaveMs == null) tSaveMs = elapsed
                if (tUsefulMs == null) {
                    tUsefulMs = elapsed
                    firstUsefulSeq = event.seq
                }
            }
        }
    }

    companion object {
        private val NON_USEFUL_KINDS = setOf(
            "status", "skeleton", "clarify", "clarification", "help", "emergency",
            "thinking", "metadata", "meta", "placeholder", "loading", "tool_action_strip", "buttons",
        )
        private val PROSE_KEYS = listOf(
            "text", "content", "body_markdown", "markdown", "body", "summary", "answer", "message",
        )
        private val DISPLAY_KEYS = PROSE_KEYS + listOf(
            "title", "headline", "name", "name_zh", "name_en", "venue_name", "place_name",
            "city_name", "label", "description", "subtitle", "city_label",
        )

        private fun JsonElement?.nonEmptyString(): Boolean =
            this != null && isJsonPrimitive && asJsonPrimitive.isString && asString.trim().isNotEmpty()

        private fun JsonObject.boolEquals(key: String, expected: Boolean): Boolean {
            val el = get(key) ?: return false
            return el.isJsonPrimitive && el.asJsonPrimitive.isBoolean && el.asBoolean == expected
        }

        private fun isDisqualified(obj: JsonObject): Boolean {
            if (obj.boolEquals("skeleton", true)) return true
            if (obj.boolEquals("verified", false)) return true
            if (obj.boolEquals("provenance_complete", false)) return true
            if (obj.boolEquals("plan_verified", false)) return true
            if (obj.boolEquals("partial_plan", true)) return true
            if (obj.boolEquals("batch_complete", false)) return true
            if (obj.boolEquals("hidden", true)) return true
            if (obj.boolEquals("visible", false)) return true
            if (obj.boolEquals("surface_visible", false)) return true
            if (obj.boolEquals("background", true)) return true
            if (obj.boolEquals("expired", true)) return true
            if (obj.boolEquals("asset_invalid", true)) return true
            val action = obj.get("action")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString?.lowercase()
            if (action == "reselect_required") return true
            for (k in listOf("kind", "ui_kind", "block_kind", "type")) {
                val raw = obj.get(k)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString?.lowercase()
                if (raw != null && raw in NON_USEFUL_KINDS) return true
            }
            return false
        }

        private fun hasReadableDisplayField(obj: JsonObject): Boolean {
            if (isDisqualified(obj)) return false
            val bType = (obj.get("kind") ?: obj.get("type"))
                ?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString?.lowercase()
            if (bType in setOf("tool_action_strip", "skeleton", "clarify", "help", "metadata", "meta", "buttons")) {
                return false
            }
            if (bType == "place_card") {
                val place = obj.get("place")?.takeIf { it.isJsonObject }?.asJsonObject ?: return false
                return hasReadableDisplayField(place)
            }
            if (bType == "place_carousel") {
                val places = obj.get("places")?.takeIf { it.isJsonArray }?.asJsonArray ?: return false
                return hasReadableArrayElement(places)
            }
            if (bType == "trip_diff_card") {
                val ref = obj.get("proposal_ref").nonEmptyString()
                val changeEl = obj.get("change_count")
                val changes = if (changeEl != null && changeEl.isJsonPrimitive && changeEl.asJsonPrimitive.isNumber) {
                    val raw = changeEl.asString
                    if (raw.matches(Regex("^-?[0-9]+$"))) raw.toIntOrNull() ?: 0 else 0
                } else {
                    0
                }
                return ref && changes >= 1
            }
            if (bType == "inline_widget") {
                return obj.get("widget").nonEmptyString() && obj.get("snapshot_ref").nonEmptyString()
            }
            if (bType == "commerce_action_card") {
                return obj.get("seller").nonEmptyString() && obj.get("mor").nonEmptyString()
            }
            if (DISPLAY_KEYS.any { obj.get(it).nonEmptyString() }) return true
            obj.get("runs")?.takeIf { it.isJsonArray }?.asJsonArray?.forEach { r ->
                if (r.isJsonObject) {
                    val ro = r.asJsonObject
                    if (ro.get("text").nonEmptyString() || ro.get("label").nonEmptyString()) return true
                }
            }
            for (nk in listOf("stops", "items", "days", "segments", "places")) {
                val arr = obj.get(nk)?.takeIf { it.isJsonArray }?.asJsonArray
                if (arr != null && hasReadableArrayElement(arr)) return true
            }
            return false
        }

        private fun hasReadableArrayElement(arr: JsonArray): Boolean {
            for (elem in arr) {
                if (elem.nonEmptyString()) return true
                if (elem.isJsonObject && hasReadableDisplayField(elem.asJsonObject)) return true
            }
            return false
        }

        fun hasReadableProse(event: LioV4TurnWireEvent): Boolean {
            if (event.tombstone) return false
            if (event.eventType != LioV4TurnEventType.VERIFIED_BLOCK && event.eventType != LioV4TurnEventType.PROPOSAL) {
                return false
            }
            val payload = event.payload ?: return false
            if (payload.size() == 0 || isDisqualified(payload)) return false
            if (PROSE_KEYS.any { payload.get(it).nonEmptyString() }) return true
            val blocks = payload.get("blocks")?.takeIf { it.isJsonArray }?.asJsonArray ?: return false
            for (blk in blocks) {
                if (!blk.isJsonObject) continue
                val obj = blk.asJsonObject
                if (isDisqualified(obj)) continue
                val bt = (obj.get("kind") ?: obj.get("type"))
                    ?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString?.lowercase()
                if (bt == "prose" || bt == "text") {
                    if (obj.get("text").nonEmptyString() || obj.get("body").nonEmptyString()) return true
                    obj.get("runs")?.takeIf { it.isJsonArray }?.asJsonArray?.forEach { r ->
                        if (r.isJsonObject && r.asJsonObject.get("text").nonEmptyString()) return true
                    }
                }
            }
            return false
        }

        fun isGenuinelyUsefulContentEvent(event: LioV4TurnWireEvent): Boolean {
            if (event.tombstone) return false
            if (event.eventType != LioV4TurnEventType.VERIFIED_BLOCK && event.eventType != LioV4TurnEventType.PROPOSAL) {
                return false
            }
            val payload = event.payload ?: return false
            if (payload.size() == 0 || isDisqualified(payload)) return false
            if (payload.has("text") && !payload.get("text").nonEmptyString()) return false
            if (payload.has("content") && !payload.get("content").nonEmptyString()) return false
            if (hasReadableProse(event)) return true
            for (k in listOf("blocks", "cards", "places", "stops", "days", "items", "compare_panels", "sections")) {
                val arr = payload.get(k)?.takeIf { it.isJsonArray }?.asJsonArray
                if (arr != null && hasReadableArrayElement(arr)) return true
            }
            for (k in listOf("proposal", "draft", "share_card", "offline_card", "card")) {
                val obj = payload.get(k)?.takeIf { it.isJsonObject }?.asJsonObject
                if (obj != null && hasReadableDisplayField(obj)) return true
            }
            if (event.eventType == LioV4TurnEventType.PROPOSAL) {
                for (k in listOf("venue_name", "venueName", "title", "headline", "localDateLabel")) {
                    if (payload.get(k).nonEmptyString()) return true
                }
            }
            return false
        }

        fun isAuthoritativeSavedReceipt(event: LioV4TurnWireEvent): Boolean {
            if (event.tombstone || event.eventType != LioV4TurnEventType.RECEIPT) return false
            val payload = event.payload ?: return false
            val outcome = payload.get("outcome")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
            return outcome.equals("SAVED", ignoreCase = true)
        }
    }
}

/**
 * Pure wire builders & decoders for `POST /v2/turns`, `GET /v2/turns/{turn_id}/events`,
 * SSE framing, and `GET /v2/turns/{turn_id}/snapshot` (410 Gone fallback).
 */
object LioV4TurnsWire {
    internal fun createTurnRequest(request: LioV4TurnCreateRequest): HkRequest = HkRequest(
        method = "POST",
        path = "/v2/turns",
        body = request.toWireBytes(),
        contentType = "application/json; charset=utf-8",
        maxRequestBytes = 65_536,
        maxResponseBytes = 262_144,
        auth = HkAuth.Session,
    )

    internal fun eventsRequest(
        turnId: String,
        afterSeq: Int = 0,
        acceptSse: Boolean = true,
        lastEventId: Long? = null,
    ): HkRequest {
        require(LioV4HandleValidator.isValidOpaqueToken128(turnId)) { "invalid turn_id" }
        require(afterSeq >= 0) { "after_seq must be >= 0" }
        val encodedId = URLEncoder.encode(turnId, "UTF-8").replace("+", "%20")
        val headers = buildMap {
            if (acceptSse) put("Accept", "text/event-stream")
            if (lastEventId != null) {
                require(lastEventId >= 0)
                put("Last-Event-ID", lastEventId.toString())
            }
        }
        return HkRequest(
            method = "GET",
            path = "/v2/turns/$encodedId/events?after_seq=$afterSeq",
            headers = headers,
            maxResponseBytes = 2_000_000,
            auth = HkAuth.Session,
        )
    }

    internal fun snapshotRequest(turnId: String): HkRequest {
        require(LioV4HandleValidator.isValidOpaqueToken128(turnId)) { "invalid turn_id" }
        val encodedId = URLEncoder.encode(turnId, "UTF-8").replace("+", "%20")
        return HkRequest(
            method = "GET",
            path = "/v2/turns/$encodedId/snapshot",
            maxResponseBytes = 2_000_000,
            auth = HkAuth.Session,
        )
    }

    fun decodeCreateResponse(body: ByteArray): LioV4TurnCreateResponse {
        val obj = response(body)
        val status = LioV4TurnStatus.fromWire(obj.requireString("status"))
            ?: throw IllegalArgumentException("Unknown turn status")
        val activeViewRevision = obj.requireInt("active_view_revision")
        require(activeViewRevision >= 1) { "active_view_revision must be >= 1" }
        val epochEl = obj.get("memory_epoch")
        val memoryEpoch = if (epochEl == null || epochEl.isJsonNull) null else epochEl.requireStrictInt("memory_epoch")
        if (memoryEpoch != null) require(memoryEpoch >= 0) { "memory_epoch must be >= 0" }
        return LioV4TurnCreateResponse(
            turnId = obj.requireString("turn_id"),
            runRef = obj.requireString("run_ref"),
            requestId = obj.requireString("request_id"),
            episodeId = obj.requireString("episode_id"),
            idempotentReplay = obj.requireBool("idempotent_replay"),
            focusFrameId = obj.requireString("focus_frame_id"),
            focusApplied = obj.requireBool("focus_applied"),
            routedToOriginTask = obj.requireBool("routed_to_origin_task"),
            activeViewRevision = activeViewRevision,
            activeFocusFrameId = obj.requireString("active_focus_frame_id"),
            status = status,
            memoryEpoch = memoryEpoch,
        )
    }

    fun decodeWireEvent(obj: JsonObject): LioV4TurnWireEvent {
        val type = LioV4TurnEventType.fromWire(obj.requireString("event_type"))
            ?: throw IllegalArgumentException("Unknown v4 event_type")
        val tombstone = obj.optionalBool("tombstone") ?: false
        val redacted = obj.optionalBool("redacted") ?: false
        val payloadEl = obj.get("payload")
        val rawPayload = when {
            payloadEl == null || payloadEl.isJsonNull -> null
            payloadEl.isJsonObject -> payloadEl.asJsonObject
            else -> throw IllegalArgumentException("payload must be object or null")
        }
        val payload = if (!tombstone && type == LioV4TurnEventType.RECEIPT && redacted) {
            LioV4TurnWireEvent.sanitizeRedactedReceiptPayload(rawPayload)
        } else {
            rawPayload
        }
        return LioV4TurnWireEvent(
            turnId = obj.requireString("turn_id"),
            seq = obj.requireInt("seq"),
            eventType = type,
            cursor = obj.requireString("cursor"),
            tombstone = tombstone,
            redacted = redacted,
            payload = payload,
        )
    }

    /** Parses an SSE stream (`text/event-stream`) into strictly validated `LioV4TurnWireEvent`s. */
    fun parseSseEvents(rawStream: String): List<LioV4TurnWireEvent> {
        val out = mutableListOf<LioV4TurnWireEvent>()
        val dataLines = mutableListOf<String>()
        fun flush() {
            if (dataLines.isEmpty()) return
            val joined = dataLines.joinToString("\n").trim()
            dataLines.clear()
            if (joined.isEmpty()) return
            val obj = response(joined.toByteArray(Charsets.UTF_8))
            out += decodeWireEvent(obj)
        }
        for (rawLine in rawStream.replace("\r\n", "\n").split('\n')) {
            if (rawLine.isEmpty()) {
                flush()
                continue
            }
            if (rawLine.startsWith(":")) continue
            if (rawLine.startsWith("data:")) {
                dataLines += rawLine.removePrefix("data:").trimStart()
            }
        }
        flush()
        return out
    }

    fun decodeSnapshot(body: ByteArray): LioV4TurnSnapshot {
        val obj = response(body)
        val status = LioV4TurnStatus.fromWire(obj.requireString("status"))
            ?: throw IllegalArgumentException("Unknown snapshot status")
        val eventsArr = obj.get("events")?.takeIf { it.isJsonArray }?.asJsonArray
            ?: throw IllegalArgumentException("snapshot missing events array")
        val lastSeq = obj.requireInt("last_seq")
        require(lastSeq >= 0) { "last_seq must be >= 0" }
        val minRetEl = obj.get("min_retained_seq")
        val minRetainedSeq = if (minRetEl == null || minRetEl.isJsonNull) null else minRetEl.requireStrictInt("min_retained_seq")
        if (minRetainedSeq != null) require(minRetainedSeq >= 1) { "min_retained_seq must be >= 1" }
        val epochEl = obj.get("memory_epoch")
        val memoryEpoch = if (epochEl == null || epochEl.isJsonNull) null else epochEl.requireStrictInt("memory_epoch")
        if (memoryEpoch != null) require(memoryEpoch >= 0) { "memory_epoch must be >= 0" }
        return LioV4TurnSnapshot(
            turnId = obj.requireString("turn_id"),
            runRef = obj.requireString("run_ref"),
            episodeId = obj.requireString("episode_id"),
            status = status,
            lastSeq = lastSeq,
            minRetainedSeq = minRetainedSeq,
            memoryEpoch = memoryEpoch,
            events = eventsArr.map { el ->
                require(el.isJsonObject) { "snapshot event must be JSON object" }
                decodeWireEvent(el.asJsonObject)
            },
        )
    }

    private fun JsonObject.requireString(key: String): String {
        val el = get(key) ?: throw IllegalArgumentException("Missing $key")
        require(el.isJsonPrimitive && el.asJsonPrimitive.isString && el.asString.isNotBlank()) { "Invalid $key" }
        return el.asString
    }

    private fun JsonObject.requireBool(key: String): Boolean {
        val el = get(key) ?: throw IllegalArgumentException("Missing $key")
        require(el.isJsonPrimitive && el.asJsonPrimitive.isBoolean) { "Expected boolean for $key" }
        return el.asBoolean
    }

    private fun JsonObject.optionalBool(key: String): Boolean? {
        val el = get(key) ?: return null
        if (el.isJsonNull) return null
        require(el.isJsonPrimitive && el.asJsonPrimitive.isBoolean) { "Expected boolean for $key" }
        return el.asBoolean
    }

    private fun JsonObject.requireInt(key: String): Int {
        val el = get(key) ?: throw IllegalArgumentException("Missing $key")
        return el.requireStrictInt(key)
    }

    private fun JsonElement.requireStrictInt(key: String): Int {
        require(isJsonPrimitive && asJsonPrimitive.isNumber) { "Expected integer for $key" }
        val raw = asString
        return raw.toIntOrNull() ?: throw IllegalArgumentException("Invalid integer for $key: $raw")
    }
}
