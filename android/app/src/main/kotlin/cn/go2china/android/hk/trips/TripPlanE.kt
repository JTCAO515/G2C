package cn.go2china.android.hk.trips

import cn.go2china.android.hk.core.HkAuth
import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.i18n.G2CCopy
import cn.go2china.android.i18n.G2CLocale
import cn.go2china.android.journey.field
import cn.go2china.android.journey.obj
import cn.go2china.android.journey.response
import cn.go2china.android.journey.text
import java.text.Normalizer
import java.time.Instant
import java.time.LocalDate
import java.time.format.DateTimeParseException

// ---------------------------------------------------------------------------
// Trip Plan E: Now (此刻) / Full Plan (全程) Two-State Model & Session Lock
// ---------------------------------------------------------------------------

/** Plan E top-level segments inside the Trips tab (`Now / Full Plan`). Map is an expandable fullscreen overlay. */
enum class TripPlanESegment(val wire: String) {
    NOW("now"),
    FULL_PLAN("full-plan");

    fun title(locale: G2CLocale): String = when (this) {
        NOW -> G2CCopy.tripPlanENow(locale)
        FULL_PLAN -> G2CCopy.tripPlanEFullPlan(locale)
    }

    fun title(languageCode: String): String = title(G2CLocale.normalize(languageCode))
}

enum class TripPlanEPhase {
    BEFORE_TRIP,
    ARRIVAL_DAY,
    IN_CHINA,
    DEPARTURE_DAY,
    ENDED;

    companion object {
        fun resolve(start: LocalDate?, end: LocalDate?, today: LocalDate): TripPlanEPhase = when {
            start == null || end == null -> IN_CHINA
            today.isBefore(start) -> BEFORE_TRIP
            today.isAfter(end) -> ENDED
            today == start -> ARRIVAL_DAY
            today == end -> DEPARTURE_DAY
            else -> IN_CHINA
        }
    }
}

/** Pure Plan E default-landing resolver: BeforeTrip with trip -> FullPlan; otherwise -> Now. */
object TripPlanEInitialSegment {
    fun resolve(
        phase: TripPlanEPhase,
        hasTrip: Boolean,
        lockedSegment: TripPlanESegment? = null,
    ): TripPlanESegment {
        if (lockedSegment != null) return lockedSegment
        if (!hasTrip) return TripPlanESegment.NOW
        return when (phase) {
            TripPlanEPhase.BEFORE_TRIP -> TripPlanESegment.FULL_PLAN
            TripPlanEPhase.ARRIVAL_DAY,
            TripPlanEPhase.IN_CHINA,
            TripPlanEPhase.DEPARTURE_DAY,
            TripPlanEPhase.ENDED,
            -> TripPlanESegment.NOW
        }
    }
}

sealed interface TripPlanEMapScope {
    data object WholeTrip : TripPlanEMapScope
    data class City(val cityName: String) : TripPlanEMapScope
    data class Day(val dayNumber: Int) : TripPlanEMapScope
}

/**
 * Session-scoped Plan E Trips tab state.
 * Locks `lockedSegment` on initial landing or manual tap (`hasUserOrSessionSelectedMode`) so
 * background refreshes / minute ticks NEVER jump the traveler between `Now` and `Full Plan`.
 * Resets ONLY when `tripId` or `accountScope` changes.
 */
data class TripPlanESession(
    val tripId: String? = null,
    val accountScope: String? = null,
    val lockedSegment: TripPlanESegment? = null,
    val isMapOverlayPresented: Boolean = false,
    val mapScope: TripPlanEMapScope = TripPlanEMapScope.WholeTrip,
) {
    val hasUserOrSessionSelectedMode: Boolean get() = lockedSegment != null

    fun sync(
        tripId: String?,
        accountScope: String?,
        phase: TripPlanEPhase? = null,
        hasTrip: Boolean? = null,
    ): TripPlanESession {
        val identityChanged = this.tripId != tripId || this.accountScope != accountScope
        val base = if (identityChanged) {
            TripPlanESession(tripId = tripId, accountScope = accountScope)
        } else {
            this
        }
        return if (base.lockedSegment == null && phase != null && hasTrip != null) {
            base.copy(lockedSegment = TripPlanEInitialSegment.resolve(phase, hasTrip, lockedSegment = null))
        } else {
            base
        }
    }

    fun select(segment: TripPlanESegment): TripPlanESession = copy(lockedSegment = segment)

    fun openMapOverlay(scope: TripPlanEMapScope? = null): TripPlanESession =
        copy(isMapOverlayPresented = true, mapScope = scope ?: mapScope)

    fun openMapDay(day: Int): TripPlanESession =
        copy(isMapOverlayPresented = true, mapScope = TripPlanEMapScope.Day(day))

    fun closeMapOverlay(): TripPlanESession = copy(isMapOverlayPresented = false)

    fun activeSegment(phase: TripPlanEPhase, hasTrip: Boolean): TripPlanESegment =
        TripPlanEInitialSegment.resolve(phase, hasTrip, lockedSegment)
}

/** 2-second scan card density limits aligned with iOS `LioTripCardDensityPolicy`. */
object TripCardDensityPolicy {
    const val MAX_FIELDS_PER_CARD = 4
    const val MAX_TITLE_LINES = 2
    const val MAX_SUBTITLE_LINES = 1
    const val MAX_VISIBLE_PASS_CHIPS_PER_CARD = 2
    const val MAX_TOTAL_TEXT_LINES_PER_CARD = 4
    const val MAX_LATER_TODAY_STOPS = 3

    fun maxFirstScreenModules(phase: TripPlanEPhase, hasTrip: Boolean): Int {
        if (!hasTrip) return 2
        return when (phase) {
            TripPlanEPhase.BEFORE_TRIP -> 3
            TripPlanEPhase.ARRIVAL_DAY, TripPlanEPhase.IN_CHINA, TripPlanEPhase.DEPARTURE_DAY -> 4
            TripPlanEPhase.ENDED -> 2
        }
    }
}

// ---------------------------------------------------------------------------
// Read-Only Historical Journey Query: GET /v1/journey/history/{journey_id}
// ---------------------------------------------------------------------------

data class HistoricalWish(val wishId: String, val text: String)

/** Strictly read-only snapshot of an ended historical journey (`GET /v1/journey/history/{journey_id}`). */
internal data class HistoricalJourneySnapshot(
    val journeyId: String,
    val endedReason: String,
    val endedAt: Instant,
    val readOnly: Boolean,
    val guide: TripGuide?,
    val wishes: List<HistoricalWish>,
) {
    init {
        require(readOnly) { "Historical journey snapshot must always be read_only=true" }
    }
}

internal object JourneyHistoryRead {
    private val HISTORY_JOURNEY_ID_RE = Regex("^j-[A-Za-z0-9_-]+$")

    /** Validates `journey_id` for `GET /v1/journey/history/{journey_id}` (aligned with Swift `JourneyV1.validHistoryJourneyID`). */
    fun isValidHistoryJourneyId(journeyId: String): Boolean =
        journeyId.startsWith("j-") &&
            journeyId.toByteArray(Charsets.UTF_8).size <= 128 &&
            HISTORY_JOURNEY_ID_RE.matches(journeyId)

    fun buildRequest(journeyId: String): HkRequest {
        require(isValidHistoryJourneyId(journeyId)) { "Invalid historical journey_id: $journeyId" }
        return HkRequest(
            method = "GET",
            path = "/v1/journey/history/$journeyId",
            maxResponseBytes = 2_000_000,
            auth = HkAuth.Session,
        )
    }

    /**
     * Reads an ended historical journey read-only without mutating active `Journey` state.
     * Cross-account or still-active journeys return HTTP 404 (`unknown_journey`) -> throws `TripFailure(404)`.
     */
    fun fetch(api: Trips, journeyId: String): HistoricalJourneySnapshot {
        val req = buildRequest(journeyId)
        val root = api.call(req)
        root.wire("journey.1")
        val jObj = root.field("journey").obj()
        jObj.expect("journey_id", journeyId)
        jObj.expect("state", "ended")
        require(jObj.flag("read_only")) { "Historical journey must declare read_only=true" }
        val endedReason = jObj.text("ended_reason")
        val endedAtRaw = jObj.text("ended_at")
        val endedAt = try {
            Instant.parse(endedAtRaw).also { require(endedAtRaw.endsWith("Z")) }
        } catch (e: DateTimeParseException) {
            throw IllegalArgumentException("Invalid ended_at timestamp", e)
        }
        val proposals = root.list("proposals")
        require(proposals.isEmpty()) { "Read-only historical journey must not carry active proposals" }

        val tripEl = root.optional("trip")
        val factsEl = root.optional("facts")?.obj()
        val guide = if (tripEl != null) {
            val tripObj = tripEl.obj()
            val fields = factsEl?.optional("fields")?.obj()
            val needsVer = factsEl?.optional("needs_version")?.asLong
            api.guideFrom(tripObj, fields = fields, needsVersion = needsVer)
        } else {
            null
        }
        val wishes = root.optional("wishes")?.asJsonArray?.mapNotNull { el ->
            val w = el.obj()
            val wid = w.optional("wish_id")?.asString ?: w.optional("id")?.asString ?: return@mapNotNull null
            val txt = w.optional("text")?.asString?.takeIf { it.isNotBlank() } ?: return@mapNotNull null
            HistoricalWish(wid, txt)
        }.orEmpty()

        return HistoricalJourneySnapshot(
            journeyId = journeyId,
            endedReason = endedReason,
            endedAt = endedAt,
            readOnly = true,
            guide = guide,
            wishes = wishes,
        )
    }
}

// ---------------------------------------------------------------------------
// R12 Public ShowCard Privacy Isolation & Fail-Closed Sanitizer
// ---------------------------------------------------------------------------

/**
 * Compile-time whitelisted public ShowCard content shown to a taxi driver or local passerby (R12).
 * Contains ONLY public destination / station / hotel / transit code fields — NEVER passport numbers,
 * phone numbers, booking confirmation codes, room numbers, private notes, legal names, or medical/allergy quotes.
 */
data class PublicShowCard(
    val id: String,
    val requestZh: String?,
    val placeNameZh: String,
    val placeNameEn: String?,
    val addressZh: String?,
    val publicTransitCode: String?,
    val containsHistory: Boolean = false,
    val containsFocusBar: Boolean = false,
    val containsPrivateNotes: Boolean = false,
    val containsNotifications: Boolean = false,
) {
    init {
        require(!containsHistory && !containsFocusBar && !containsPrivateNotes && !containsNotifications) {
            "R12 ShowCard must stay strictly isolated from history, focus bar, private notes, and notifications"
        }
    }
}

/**
 * Runtime R12 privacy sanitizer matching iOS `LioTripPublicShowCardSanitizer` & Web `v4_showcard.js` 1:1.
 * Fail-closed: scrubs private bracketed/delimited clauses and returns `null` if no leak-free destination remains.
 */
object PublicShowCardSanitizer {
    const val DEFAULT_DRIVER_REQUEST_ZH = "师傅，麻烦送我到这里。"
    const val DEFAULT_HOTEL_REQUEST_ZH = "师傅，麻烦送我回这家酒店。"

    private val PUBLIC_TRANSIT_CODE_RE = Regex("^(?:[A-Z]{2}\\d{2,4}|[GDCZTKYLSP]\\d{1,4})$")

    private val ZERO_WIDTH_RE = Regex("[\\u200B-\\u200F\\u202A-\\u202E\\u2060-\\u2069\\uFEFF\\u00AD]")

    private val PRIVATE_LEAK_PATTERNS: List<Regex> = listOf(
        // Passport & national ID numbers
        Regex("(?i)(?<![A-Za-z])passport\\s*(?:no\\.?|number|id|#)?\\s*[:#：]?\\s*[A-Za-z0-9-]{4,16}"),
        Regex("(?:护照号?|证件号?)\\s*[:#：]?\\s*[A-Za-z0-9-]{4,18}|(?:护照号|证件号?)\\s*[:#：]"),
        Regex("(?<![A-Za-z0-9])E[A-HJ-NP-Z]\\d{7}(?!\\d)"),
        Regex("(?<![A-Za-z0-9])[EGPM]\\d{8}(?!\\d)"),
        Regex("(?<!\\d)\\d{17}[\\dXx](?!\\d)"),
        // Phone numbers (CN mobile including dot-separated & 0086, CN landline, North American 10-digit, international)
        Regex("(?i)(?:phone|tel|mobile|手机|电话)\\s*[:#：]?\\s*[+\\d\\-.()\\s]{6,}"),
        Regex("(?<!\\d)(?:(?:\\+|00)?86[\\s\\-.]?)?1[3-9]\\d[\\s\\-.]?\\d{4}[\\s\\-.]?\\d{4}(?!\\d)"),
        Regex("\\+\\d{1,3}[\\s\\-.]?\\(?\\d{2,4}\\)?[\\s\\-.]?\\d{3,4}[\\s\\-.]?\\d{3,4}"),
        Regex("(?<!\\d)(?:\\(\\d{3}\\)\\s*|\\d{3}[\\-.])\\d{3}[\\-.]\\d{4}(?!\\d)"),
        Regex("(?<!\\d)(?:0\\d{2,3}[\\-\\s]\\d{7,8}|\\(0\\d{2,3}\\)\\s*\\d{7,8})(?!\\d)"),
        // Booking confirmation / PNR / reservation / order / voucher / ref codes (with or without colon/#)
        Regex("(?i)(?<![A-Za-z])(?:pnr|conf(?:irmation)?|booking|reservation|ref(?:erence)?|order|voucher)\\s*(?:no\\.?|number|id|ref|code|#)?\\s*[:#：]+\\s*[A-Za-z0-9-]{3,}"),
        Regex("(?i)(?<![A-Za-z])(?:pnr|conf(?:irmation)?|booking|reservation|ref(?:erence)?|order|voucher)\\s+(?:no\\.?|number|id|ref|code|#)\\s*[A-Za-z0-9-]{3,}"),
        Regex("(?i)(?<![A-Za-z])(?:pnr|conf(?:irmation)?|booking|reservation|ref(?:erence)?|order|voucher|pin|password)\\s+(?=[A-Za-z0-9-]*\\d)[A-Za-z0-9-]{4,}"),
        Regex("(?i)(?<![A-Za-z])(?:pin|password)\\s*[:#：]\\s*\\S{3,}"),
        Regex("(?:预订号|预定号|预约码|确认码|确认号|订单编号|订单号|订单|取票码|验证码|密码)\\s*[:#：]?\\s*(?=[A-Za-z0-9-]*\\d)[A-Za-z0-9-]{3,}|(?:预订号|预定号|预约码|确认码|确认号|订单编号|订单号|取票码|验证码|密码)\\s*[:#：]\\s*[A-Za-z0-9-]{3,}"),
        // Room / suite numbers (including alpha-prefixed Room A1208 / 房号A802, 802号房, 8楼 802, and hyphenated Room 12-08)
        Regex("(?i)(?<![A-Za-z])(?:room|rm|suite)\\.?\\s*(?:no\\.?|#)?\\s*[:#：]?\\s*(?:[A-Za-z]{1,2}[-\\s]?\\d{2,5}[A-Za-z]?|\\d{1,3}-\\d{2,4}[A-Za-z]?|\\d{2,5}[A-Za-z]?)(?![A-Za-z0-9])"),
        Regex("(?:房间号?|房号)\\s*[:#：]?\\s*(?:[A-Za-z]{1,2}[-\\s]?\\d{2,5}[A-Za-z]?|\\d{1,3}-\\d{2,4}[A-Za-z]?|\\d{2,5}[A-Za-z]?)|(?<![A-Za-z0-9])(?:[A-Za-z]?\\d{2,5}|\\d{1,3}-\\d{2,4})[A-Za-z]?\\s*(?:号房|[室房])|(?<!\\d)\\d{1,2}楼[\\s\\-]*\\d{3,4}(?!\\d)"),
        // Legal names, emails, WeChat IDs, personal/private notes
        Regex("(?i)(?<![A-Za-z])(?:(?:guest|passenger|full|legal)\\s+name|guest|passenger|legal\\s*name|full\\s*name|name)\\s*[:：]"),
        Regex("(?i)(?<![A-Za-z])(?:(?:personal|private)\\s+notes?|notes?|secret|remarks?)\\s*[:：]"),
        Regex("(?:旅客姓名|真实姓名|姓名|住客|预订人|入住人|私密备注|私人备注|备注)\\s*[:：]|私密备注"),
        Regex("(?i)微信(?:号)?\\s*[:#：]?\\s*[A-Za-z0-9_-]{4,}|(?<![A-Za-z])wx\\s*[:#：]\\s*[A-Za-z0-9_-]{4,}|(?<![A-Za-z])wechat\\s*(?:id|no\\.?|number|#)?\\s*[:#：]?\\s*[A-Za-z0-9_-]{4,}"),
        Regex("[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}"),
        // Medical & allergy raw personal prose
        Regex("(?i)(?<![A-Za-z])(?:allerg(?:y|ic|ies)|anaphylaxis|peanut|penicillin|insulin|diabet(?:es|ic)|asthma|blood\\s*type|epipen|medication|prescription|medical)(?![A-Za-z])"),
        Regex("(?:过敏|哮喘|糖尿病|青霉素|对花生|花生过敏|忌花生|不吃花生|不能吃花生|胰岛素|血型|用药|病史|急救药)"),
    )

    private val BRACKET_PATTERNS: List<Regex> = listOf(
        Regex("\\([^)]*\\)"),
        Regex("（[^）]*）"),
        Regex("\\[[^\\]]*]"),
        Regex("【[^】]*】"),
    )

    internal fun normalizeForLeakCheck(text: String): String =
        ZERO_WIDTH_RE.replace(Normalizer.normalize(text, Normalizer.Form.NFKC), "")

    fun containsPrivateLeak(text: String): Boolean {
        val normalized = normalizeForLeakCheck(text)
        return PRIVATE_LEAK_PATTERNS.any { it.containsMatchIn(normalized) }
    }

    fun sanitizePublicText(raw: String?): String? {
        if (raw == null) return null
        val cleaned = ZERO_WIDTH_RE.replace(raw, "")
            .replace("\r\n", "\n")
            .split('\n', ';', '|', '｜')
            .map { stripBracketedPrivateClauses(it).trim() }
            .filter { it.isNotEmpty() && !containsPrivateLeak(it) }
        val first = cleaned.firstOrNull() ?: return null
        val joined = cleaned.joinToString(" ").take(120).trim()
        return if (joined.isNotEmpty() && !containsPrivateLeak(joined)) joined
        else first.take(120).takeIf { it.isNotEmpty() && !containsPrivateLeak(it) }
    }

    fun sanitizePublicTransitCode(raw: String?): String? {
        val token = raw?.trim()?.uppercase() ?: return null
        return token.takeIf { PUBLIC_TRANSIT_CODE_RE.matches(it) }
    }

    fun makePublicShowCard(
        id: String,
        requestZh: String? = DEFAULT_DRIVER_REQUEST_ZH,
        placeNameZh: String?,
        placeNameEn: String? = null,
        addressZh: String? = null,
        publicTransitCode: String? = null,
    ): PublicShowCard? {
        val safeNameZh = sanitizePublicText(placeNameZh)
        val safeNameEn = sanitizePublicText(placeNameEn)
        val mainZh = safeNameZh ?: safeNameEn ?: return null
        val safeRequest = sanitizePublicText(requestZh)
        val safeAddress = sanitizePublicText(addressZh)?.takeIf { it != mainZh }
        val safeCode = sanitizePublicTransitCode(publicTransitCode)
        val card = PublicShowCard(
            id = id,
            requestZh = safeRequest,
            placeNameZh = mainZh,
            placeNameEn = safeNameEn?.takeIf { it != mainZh },
            addressZh = safeAddress,
            publicTransitCode = safeCode,
        )
        // Defense-in-depth post-condition check across every emitted field.
        val allFields = listOfNotNull(card.requestZh, card.placeNameZh, card.placeNameEn, card.addressZh, card.publicTransitCode)
        if (allFields.any(::containsPrivateLeak)) return null
        return card
    }

    private fun stripBracketedPrivateClauses(text: String): String {
        var result = text
        for (pattern in BRACKET_PATTERNS) {
            result = pattern.replace(result) { match ->
                if (containsPrivateLeak(match.value)) "" else match.value
            }
        }
        return result
    }
}
