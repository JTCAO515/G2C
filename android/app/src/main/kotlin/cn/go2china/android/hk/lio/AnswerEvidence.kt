package cn.go2china.android.hk.lio

import cn.go2china.android.hk.core.*
import cn.go2china.android.hk.lio.v4.AnswerBlockV2Batch
import cn.go2china.android.hk.lio.v4.AnswerBlockV2Identity
import cn.go2china.android.hk.lio.v4.LioBlocks1Payload
import cn.go2china.android.hk.lio.v4.LioV4WireBlockExtractor
import cn.go2china.android.hk.me.ConsentKind
import cn.go2china.android.hk.me.Food
import cn.go2china.android.hk.me.MeApi
import cn.go2china.android.hk.me.MeFailure
import cn.go2china.android.hk.me.Issue
import cn.go2china.android.hk.tools.cityNames
import cn.go2china.android.hk.trips.GuideStop
import cn.go2china.android.hk.trips.Trips
import cn.go2china.android.hk.trips.containsHan
import cn.go2china.android.hk.trips.guideFrom
import cn.go2china.android.i18n.G2CLocale
import cn.go2china.android.journey.*
import com.google.gson.JsonObject
import java.net.URI
import java.net.URISyntaxException
import java.text.Normalizer
import java.time.Instant
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.format.DateTimeParseException

internal class AnswerSource(val title: String, val host: String?, val day: LocalDate?)

private val bareIpv4 = Regex("""^[0-9]{1,3}(?:\.[0-9]{1,3}){3}$""")
private val hostLabel = Regex("""^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$""")
private val alphaTld = Regex("""^[a-z]{2,63}$""")

/** Strict public https host validation matching LioCatalogCard.https & AnswerSource safety rules. */
internal fun verifiedPublicHttpsHost(raw: String): String? {
    if (raw.isBlank() || !raw.startsWith("https://", ignoreCase = true)) return null
    if (raw.any { it.code >= 0x80 || it.isWhitespace() || it.isISOControl() }) return null
    return try {
        val uri = URI(raw)
        if (!uri.scheme.equals("https", ignoreCase = true)) return null
        if (uri.userInfo != null || uri.port !in setOf(-1, 443)) return null
        val host = uri.host?.lowercase() ?: return null
        if (host == "localhost" || bareIpv4.matches(host) || ':' in host) return null
        val labels = host.split('.')
        if (labels.size < 2 || labels.any { !hostLabel.matches(it) } || !alphaTld.matches(labels.last())) return null
        host
    } catch (_: URISyntaxException) {
        null
    }
}

// Sources are for inspection only, never a navigation instruction or an outbound request.
internal fun JsonObject.answerSource(): AnswerSource {
    val title = text("title")
    val host = get("url")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString?.let(::verifiedPublicHttpsHost)
    val date = get("observed_at")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString?.let {
        try {
            if (it.length == 10) LocalDate.parse(it) else OffsetDateTime.parse(it).toLocalDate()
        } catch (_: DateTimeParseException) {
            null
        }
    }
    return AnswerSource(title, host, date)
}

internal class PlaceSpan(val id: String, val name: String)
internal class UsedPreference(val id: String, val title: String)

internal enum class VerifiedStatus(val wire: String) {
    Verified("verified"),
    Stale("stale"),
    Unknown("unknown");

    companion object {
        fun fromWire(value: String): VerifiedStatus? = entries.firstOrNull { it.wire == value }
    }
}

internal enum class PhraseKind(val wire: String) {
    CustomPhrase("custom_phrase"),
    Inquiry("inquiry");

    companion object {
        fun fromWire(value: String): PhraseKind? = entries.firstOrNull { it.wire == value }
    }
}

internal enum class PriceVerdictScope(val wire: String) {
    LocalOnly("local_only"),
    SampleCompared("sample_compared"),
    Unverified("unverified");

    companion object {
        fun fromWire(value: String): PriceVerdictScope? = entries.firstOrNull { it.wire == value }
    }
}

internal enum class SpecCheckKey(val wire: String) {
    Brand("brand"),
    Model("model"),
    Variant("variant"),
    Qty("qty"),
    Warranty("warranty");

    companion object {
        fun fromWire(value: String): SpecCheckKey? = entries.firstOrNull { it.wire == value }
    }
}

internal enum class SpecCheckStatus(val wire: String) {
    Match("match"),
    Mismatch("mismatch"),
    Unknown("unknown");

    companion object {
        fun fromWire(value: String): SpecCheckStatus? = entries.firstOrNull { it.wire == value }
    }
}

internal data class SpecCheck(val key: SpecCheckKey, val status: SpecCheckStatus)
internal data class SavePhraseRequest(val zh: String, val gloss: String, val phraseKind: PhraseKind)

internal sealed interface AnswerCard {
    class Metro(val city: String, val cityId: String? = null) : AnswerCard
    class Driver(
        val destination: String,
        val address: String?,
        val drop: String? = null,
        val landmark: String? = null,
        val pickupNote: String? = null,
        val destinationEn: String? = null,
    ) : AnswerCard
    class Transport(val from: String, val to: String) : AnswerCard
    class Currency(val quote: String?, val cnyPerUnit: String? = null, val asOf: String? = null) : AnswerCard
    class Phrase(val zh: String, val gloss: String, val original: String? = null) : AnswerCard
    class Source(
        val source: AnswerSource,
        val publisher: String? = null,
        val publishedOn: String? = null,
    ) : AnswerCard
    class Allergy(val options: List<Food>) : AnswerCard
    class Steps(val lines: List<String>, val destinationZh: String? = null) : AnswerCard
    class LocalHelp(val channels: List<String>, val numbers: List<String>) : AnswerCard
    class PickChoice(
        val primaryId: String,
        val primaryReasonKeys: List<String>,
        val tradeoff: String,
        val altId: String?,
        val altWhen: String?,
        val verifiedStatus: VerifiedStatus,
    ) : AnswerCard
    class SavePhraseHint(val zh: String, val gloss: String, val phraseKind: PhraseKind) : AnswerCard
    class ShopAssist(
        val itemLabel: String,
        val priceVerdictScope: PriceVerdictScope,
        val specChecks: List<SpecCheck>,
        val barcode: String?,
        val quotedPriceCny: String?,
        val searchKeywordsZh: List<String>?,
        val inquiryZh: String?,
    ) : AnswerCard
}

internal class AnswerEvidence(
    val places: List<PlaceSpan>,
    val cards: List<AnswerCard>,
    val preferences: List<UsedPreference>,
    val memoryPrompt: Boolean,
    val hiddenMemory: Boolean = false,
    val blocks1: LioBlocks1Payload? = null,
    val answerBlocksV2: AnswerBlockV2Batch? = null,
)

/** Explicit action eligibility for every tool & catalogue card; prevents invalid routes or fake details. */
internal sealed interface CardActionState {
    data object Actionable : CardActionState
    data object ShowOnly : CardActionState
    data object ReadOnly : CardActionState
    data class Degraded(val reasonZh: String, val reasonEn: String) : CardActionState
}

internal val supportedCurrencies = setOf("USD", "EUR", "GBP", "JPY", "KRW", "HKD", "AUD", "CAD", "SGD", "THB")
private val coordinatePair = Regex("""^([0-9]{1,3}(?:\.[0-9]{1,6})?),([0-9]{1,3}(?:\.[0-9]{1,6})?)$""")

internal fun isValidChinaPoint(drop: String?): Boolean {
    val match = drop?.let { coordinatePair.matchEntire(it) } ?: return false
    val lat = match.groupValues[1].toDoubleOrNull() ?: return false
    val lng = match.groupValues[2].toDoubleOrNull() ?: return false
    return lat in 3.0..54.0 && lng in 73.0..136.0
}

internal fun evaluateCardAction(
    card: AnswerCard,
    knownPlaceIds: Set<String> = emptySet(),
    supportedMetroCityIds: Set<String> = cityNames.keys,
    canDial: Boolean = false,
    canSavePhrase: Boolean = false,
): CardActionState = when (card) {
    is AnswerCard.Metro -> when {
        card.cityId != null && card.cityId !in supportedMetroCityIds ->
            CardActionState.Degraded("当前版本暂不支持该城市地铁图", "Metro map unavailable for this city in this version")
        else -> CardActionState.Actionable
    }
    is AnswerCard.Driver -> when {
        card.drop != null && !isValidChinaPoint(card.drop) ->
            CardActionState.Degraded("打车坐标无效，仅可出示文字地址", "Invalid coordinates · Show address only")
        card.drop == null -> CardActionState.ShowOnly
        else -> CardActionState.Actionable
    }
    is AnswerCard.Transport -> when {
        card.from == card.to || card.from !in cityNames || card.to !in cityNames ->
            CardActionState.Degraded("交通起终点参数失效，无法打开查询", "Route parameters unavailable")
        else -> CardActionState.Actionable
    }
    is AnswerCard.Currency -> when {
        card.quote != null && card.quote !in supportedCurrencies ->
            CardActionState.Degraded("不支持的币种代码", "Unsupported currency code")
        else -> CardActionState.Actionable
    }
    is AnswerCard.Phrase -> CardActionState.ShowOnly
    is AnswerCard.Source -> if (card.source.host == null || card.source.day == null) {
        CardActionState.Degraded("缺少可核对的公开来源或日期", "Missing verifiable public source or date")
    } else CardActionState.ReadOnly
    is AnswerCard.Steps -> CardActionState.ReadOnly
    is AnswerCard.Allergy -> CardActionState.Actionable
    is AnswerCard.LocalHelp -> if (canDial && card.numbers.isNotEmpty()) CardActionState.Actionable else CardActionState.ReadOnly
    is AnswerCard.PickChoice -> if (card.primaryId in knownPlaceIds) {
        CardActionState.Actionable
    } else {
        CardActionState.Degraded("当前版本暂无此地点详情", "Place details unavailable in this version")
    }
    is AnswerCard.SavePhraseHint -> if (canSavePhrase) CardActionState.Actionable else CardActionState.ShowOnly
    is AnswerCard.ShopAssist -> if (card.inquiryZh != null) CardActionState.ShowOnly else CardActionState.ReadOnly
}

internal fun evaluateTripStopAction(stop: GuideStop?): CardActionState = when {
    stop == null -> CardActionState.Degraded("原件缺失，无法核实该站点", "Original record missing for this stop")
    stop.point == null || !stop.zh.containsHan() ->
        CardActionState.Degraded("地点未核实", "Place not verified")
    else -> CardActionState.ShowOnly
}

private val foodKeys = linkedMapOf(
    "peanut" to Food.Peanut, "treeNuts" to Food.Nuts, "shellfish" to Food.Shellfish,
    "fish" to Food.Fish, "egg" to Food.Egg, "milk" to Food.Milk, "wheat" to Food.Wheat,
    "soy" to Food.Soy, "sesame" to Food.Sesame,
)
private val placeKey = Regex("pl_[a-z]{2}_[a-z0-9]+(?:_[a-z0-9]+)*")
private val itemKey = Regex("[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,255}")
private val dayPattern = Regex("[0-9]{4}-[0-9]{2}-[0-9]{2}")
private val asciiAlnum = Regex("[A-Za-z0-9]{1,32}")
private val quotedPriceCny = Regex("""^(0|[1-9][0-9]{0,12})(\.[0-9]{1,2})?$""")
private val rateDecimal = Regex("""^(0|[1-9][0-9]{0,7})(\.[0-9]{1,6})?$""")

private val allowedSubdivisionTagSequences = setOf("gbeng", "gbsct", "gbwls").map { name ->
    name.map { 0xE0000 + it.code }
}.toSet()

private val emojiParts = setOf(0x200D, 0xFE0E, 0xFE0F)

private val forbiddenShopClaims: List<Pair<Boolean, String>> = listOf(
    "假货", "赝品", "高仿", "山寨", "诈骗", "骗局", "骗子", "黑店", "欺诈", "坑人", "宰客",
    "正品保证", "保证正品", "一定是正品", "绝对正品", "肯定是真", "一定是真", "绝对真品",
    "鉴定为真", "鉴定为假", "真伪鉴定", "保真", "假一赔",
    "fake", "fakes", "counterfeit", "knockoff", "knock-off", "knock off", "replica", "scam", "scams", "scammer",
    "fraud", "fraudulent", "rip-off", "rip off", "ripoff", "cheat", "cheated", "swindle", "forgery", "forged",
    "authentic guaranteed", "guaranteed authentic", "guaranteed genuine", "guaranteed real",
    "100% authentic", "100% genuine", "100% real",
    "definitely authentic", "definitely genuine", "definitely real",
    "verified authentic", "verified real",
    "certified authentic", "certified real",
    "proven fake", "is fake", "is a fake", "is scam", "is a scam",
).map { phrase -> phrase.all { it.code < 0x80 } to phrase }

private fun isShopTokenChar(c: Char): Boolean = c in 'a'..'z' || c in '0'..'9'

private fun matchesForbiddenPhrase(text: String): Boolean {
    for ((isAscii, needle) in forbiddenShopClaims) {
        var index = text.indexOf(needle)
        while (index >= 0) {
            if (!isAscii) return true
            val beforeOk = index == 0 || !isShopTokenChar(text[index - 1])
            val afterIndex = index + needle.length
            val afterOk = afterIndex >= text.length || !isShopTokenChar(text[afterIndex])
            if (beforeOk && afterOk) return true
            index = text.indexOf(needle, index + 1)
        }
    }
    return false
}

/** Matches LioCatalogCard.hasForbiddenShopClaim with NFKC folding and ZWJ/underscore separation checks. */
internal fun hasForbiddenShopClaim(text: String): Boolean {
    val normalized = Normalizer.normalize(text, Normalizer.Form.NFKC)
    val stripped = buildString {
        var i = 0
        while (i < normalized.length) {
            val cp = normalized.codePointAt(i)
            if (cp !in emojiParts) appendCodePoint(cp)
            i += Character.charCount(cp)
        }
    }.lowercase()
    if (matchesForbiddenPhrase(stripped)) return true
    val spaced = buildString {
        var i = 0
        while (i < normalized.length) {
            val cp = normalized.codePointAt(i)
            if (cp in emojiParts || cp == '_'.code) append(' ') else appendCodePoint(cp)
            i += Character.charCount(cp)
        }
    }.trim().split(Regex("\\s+")).joinToString(" ").lowercase()
    return spaced != stripped && matchesForbiddenPhrase(spaced)
}

internal fun isAsciiAlnum(value: String): Boolean = asciiAlnum.matches(value)
internal fun isQuotedPriceCny(value: String): Boolean = value.length <= 16 && quotedPriceCny.matches(value)
internal fun isCatalogPlaceId(value: String): Boolean = value.length <= 64 && placeKey.matches(value)

private fun isInvisibleScalar(cp: Int): Boolean = when (cp) {
    0x3164, 0x115F, 0x1160, 0xFFA0, 0x2800, 0x034F, 0x17B4, 0x17B5 -> true
    in 0x180B..0x180F, in 0xFE00..0xFE0F, in 0xE0100..0xE01EF -> true
    else -> false
}

private fun isVisibleScalar(cp: Int): Boolean {
    if (isInvisibleScalar(cp)) return false
    return when (Character.getType(cp).toByte()) {
        Character.UPPERCASE_LETTER, Character.LOWERCASE_LETTER, Character.TITLECASE_LETTER,
        Character.MODIFIER_LETTER, Character.OTHER_LETTER,
        Character.DECIMAL_DIGIT_NUMBER, Character.LETTER_NUMBER, Character.OTHER_NUMBER,
        Character.CONNECTOR_PUNCTUATION, Character.DASH_PUNCTUATION,
        Character.START_PUNCTUATION, Character.END_PUNCTUATION,
        Character.INITIAL_QUOTE_PUNCTUATION, Character.FINAL_QUOTE_PUNCTUATION,
        Character.OTHER_PUNCTUATION,
        Character.MATH_SYMBOL, Character.CURRENCY_SYMBOL,
        Character.MODIFIER_SYMBOL, Character.OTHER_SYMBOL -> true
        else -> false
    }
}

internal fun String.catalogSingleLine(maxCodePoints: Int): String {
    require(isNotEmpty() && trim() == this)
    val count = codePointCount(0, length)
    require(count in 1..maxCodePoints)
    var index = 0
    var hasVisible = false
    while (index < length) {
        val cp = codePointAt(index)
        if (cp == 0x1F3F4) {
            var next = index + Character.charCount(cp)
            val tags = mutableListOf<Int>()
            while (next < length) {
                val tag = codePointAt(next)
                if (tag in 0xE0020..0xE007E) {
                    tags += tag
                    next += Character.charCount(tag)
                } else break
            }
            require(tags.isNotEmpty() && next < length && codePointAt(next) == 0xE007F && tags in allowedSubdivisionTagSequences)
            hasVisible = true
            index = next + Character.charCount(0xE007F)
            continue
        }
        val nonChar = cp in 0xFDD0..0xFDEF || (cp and 0xFFFE) == 0xFFFE
        require(!nonChar)
        if (cp != 0x20 && cp != 0x200D && cp != 0xFE0E && cp != 0xFE0F) {
            val type = Character.getType(cp).toByte()
            require(
                type != Character.CONTROL && type != Character.LINE_SEPARATOR &&
                    type != Character.PARAGRAPH_SEPARATOR && type != Character.FORMAT &&
                    type != Character.SURROGATE && type != Character.PRIVATE_USE &&
                    type != Character.SPACE_SEPARATOR
            )
        }
        if (isVisibleScalar(cp)) hasVisible = true
        index += Character.charCount(cp)
    }
    require(hasVisible)
    return this
}

private fun String.line(limit: Int): String {
    require(isNotBlank() && trim() == this && codePointCount(0, length) <= limit)
    require(none { it.isISOControl() || Character.getType(it) == Character.FORMAT.toInt() || it == '\u2028' || it == '\u2029' })
    return this
}

private fun JsonObject.optionalText(key: String): String? {
    val element = get(key) ?: return null
    if (element.isJsonNull) return null
    require(element.isJsonPrimitive && element.asJsonPrimitive.isString)
    return element.asString
}

private fun parseIsoDay(raw: String): String {
    require(dayPattern.matches(raw))
    try {
        LocalDate.parse(raw)
    } catch (_: DateTimeParseException) {
        throw IllegalArgumentException("Invalid date")
    }
    return raw
}

// Optional parts of rich.2 fail independently. Malformed siblings must not replace the plain answer.
private inline fun <T> optionalCard(read: () -> T): T? = try {
    read()
} catch (_: IllegalArgumentException) {
    null
}

private fun JsonObject.lines(key: String, limit: Int, count: IntRange): List<String> {
    val values = field(key)
    require(values.isJsonArray && values.asJsonArray.size() in count)
    return values.asJsonArray.map {
        require(it.isJsonPrimitive && it.asJsonPrimitive.isString)
        it.asString.line(limit)
    }
}

private val shopAssistFields = setOf(
    "kind", "item_label", "price_verdict_scope", "spec_checks",
    "barcode", "quoted_price_cny", "search_keywords_zh", "inquiry_zh",
)

private fun JsonObject.catalogue(): AnswerCard? = when (text("kind")) {
    "ask" -> {
        only(if (has("original")) "kind zh gloss original" else "kind zh gloss")
        val original = if (has("original")) optionalText("original")?.takeIf { it.isNotBlank() } else null
        AnswerCard.Phrase(text("zh").line(160), text("gloss").line(320), original)
    }
    "driver" -> {
        require(keySet().all { it in setOf("kind", "destination_zh", "address_zh", "landmark", "pickup_note") })
        AnswerCard.Driver(
            destination = text("destination_zh").line(40),
            address = optionalText("address_zh")?.line(80),
            drop = null,
            landmark = optionalText("landmark")?.line(80),
            pickupNote = optionalText("pickup_note")?.line(80),
        )
    }
    "allergy_offer" -> {
        val values = only("kind items").lines("items", 16, 0..9)
        require(values == foodKeys.keys.filter { it in values })
        AnswerCard.Allergy(values.map(foodKeys::getValue))
    }
    "source" -> {
        only("kind title url observed_at publisher published_on")
        val publisher = text("publisher").line(60)
        val publishedOn = parseIsoDay(text("published_on"))
        val source = answerSource()
        require(source.host != null && source.day != null)
        source.title.line(80)
        AnswerCard.Source(source, publisher, publishedOn)
    }
    "steps" -> {
        only(if (has("destination_zh")) "kind steps destination_zh" else "kind steps")
        val destinationZh = optionalText("destination_zh")?.line(60)
        AnswerCard.Steps(lines("steps", 80, 2..6), destinationZh)
    }
    "local_help" -> {
        only("kind channels numbers")
        AnswerCard.LocalHelp(
            channels = lines("channels", 240, 1..9),
            numbers = lines("numbers", 40, 1..8),
        )
    }
    "pick_choice" -> {
        require(keySet().all {
            it in setOf("kind", "primary_id", "primary_reason_keys", "tradeoff", "alt_id", "alt_when", "verified_status")
        })
        val primaryId = text("primary_id").also { require(isCatalogPlaceId(it)) }
        val rawReasons = field("primary_reason_keys")
        require(rawReasons.isJsonArray && rawReasons.asJsonArray.size() in 1..2)
        val reasons = rawReasons.asJsonArray.map {
            require(it.isJsonPrimitive && it.asJsonPrimitive.isString)
            it.asString.catalogSingleLine(80)
        }
        require(reasons.distinct().size == reasons.size)
        val tradeoff = text("tradeoff").catalogSingleLine(80)
        val status = requireNotNull(VerifiedStatus.fromWire(text("verified_status")))
        val altId = optionalText("alt_id")?.also { require(isCatalogPlaceId(it) && it != primaryId) }
        val altWhen = optionalText("alt_when")?.let {
            require(altId != null)
            it.catalogSingleLine(80)
        }
        AnswerCard.PickChoice(primaryId, reasons, tradeoff, altId, altWhen, status)
    }
    "save_phrase_hint" -> {
        only("kind zh gloss phrase_kind")
        val zh = text("zh").catalogSingleLine(120)
        val gloss = text("gloss").catalogSingleLine(160)
        val phraseKind = requireNotNull(PhraseKind.fromWire(text("phrase_kind")))
        AnswerCard.SavePhraseHint(zh, gloss, phraseKind)
    }
    "shop_assist" -> {
        require(keySet().all { it in shopAssistFields })
        val itemLabel = text("item_label").catalogSingleLine(80).also { require(!hasForbiddenShopClaim(it)) }
        val scope = requireNotNull(PriceVerdictScope.fromWire(text("price_verdict_scope")))
        val rawChecks = field("spec_checks")
        require(rawChecks.isJsonArray && rawChecks.asJsonArray.size() in 1..5)
        val seenKeys = mutableSetOf<SpecCheckKey>()
        val checks = rawChecks.asJsonArray.map { item ->
            require(item.isJsonPrimitive && item.asJsonPrimitive.isString)
            val entry = item.asString.catalogSingleLine(80)
            val parts = entry.split(':')
            require(parts.size == 2)
            val key = requireNotNull(SpecCheckKey.fromWire(parts[0]))
            val status = requireNotNull(SpecCheckStatus.fromWire(parts[1]))
            require(seenKeys.add(key))
            SpecCheck(key, status)
        }
        val barcode = optionalText("barcode")?.also {
            it.catalogSingleLine(32)
            require(isAsciiAlnum(it))
        }
        val price = optionalText("quoted_price_cny")?.also {
            it.catalogSingleLine(16)
            require(isQuotedPriceCny(it))
        }
        val keywords = get("search_keywords_zh")?.takeUnless { it.isJsonNull }?.let { raw ->
            require(raw.isJsonArray && raw.asJsonArray.size() in 1..4)
            val seen = mutableSetOf<String>()
            raw.asJsonArray.map { item ->
                require(item.isJsonPrimitive && item.asJsonPrimitive.isString)
                val keyword = item.asString.catalogSingleLine(40)
                require(seen.add(keyword) && !hasForbiddenShopClaim(keyword))
                keyword
            }
        }
        val inquiry = optionalText("inquiry_zh")?.catalogSingleLine(120)?.also {
            require(!hasForbiddenShopClaim(it))
        }
        AnswerCard.ShopAssist(itemLabel, scope, checks, barcode, price, keywords, inquiry)
    }
    else -> null
}

private fun JsonObject.tool(): AnswerCard? {
    val open = field("open").obj().only("tool parameters")
    val params = open.field("parameters").obj()
    return when (text("type")) {
        "metro" -> {
            only("type label open data")
            require(text("label") in setOf("看地铁线路", "Metro map"))
            require(open.text("tool") == "metro-guide" && params.size() == 0)
            val city = field("data").obj().only("city").field("city").obj().only("id zh en")
            val cityId = city.text("id").also { require(it.matches(Regex("[a-z_]{1,40}"))) }
            AnswerCard.Metro(city.text("zh").line(40) + " · " + city.text("en").line(40), cityId)
        }
        "taxi" -> {
            only("type label open")
            require(text("label") in setOf("打车去这里", "Taxi there") && open.text("tool") == "taxi")
            require(params.keySet().all { it in setOf("destination", "destinationEN", "address", "lat", "lng") })
            val lat = params.text("lat")
            val lng = params.text("lng")
            val drop = "$lat,$lng"
            require(isValidChinaPoint(drop))
            val en = optionalTextFrom(params, "destinationEN")?.line(200)
            AnswerCard.Driver(
                destination = params.text("destination").line(200),
                address = optionalTextFrom(params, "address")?.line(200),
                drop = drop,
                destinationEn = en,
            )
        }
        "transport" -> {
            only("type label open data")
            require(text("label") in setOf("查火车和航班", "Trains & flights") && open.text("tool") == "transport")
            params.only("from to")
            val data = field("data").obj().only("from to")
            fun city(key: String): String {
                val id = params.text(key)
                val info = data.field(key).obj().only("id zh en")
                require(info.text("id") == id && info.text("zh") == cityNames[id])
                info.text("en").line(40)
                return id
            }
            val from = city("from")
            val to = city("to")
            require(from != to)
            AnswerCard.Transport(from, to)
        }
        "currency" -> {
            only(if (has("data")) "type label open data" else "type label open")
            require(text("label") in setOf("汇率换算", "Convert currency"))
            require(open.text("tool") == "currency" && params.size() == 0)
            var rate: String? = null
            var asOf: String? = null
            val quote = get("data")?.takeUnless { it.isJsonNull }?.obj()?.let {
                // Historical rates are not live quotes. The tool gets only the currency selection.
                it.only(if (it.has("as_of")) "quote as_of cny_per_unit" else "quote")
                if (it.has("as_of")) {
                    asOf = parseIsoDay(it.text("as_of"))
                    rate = it.text("cny_per_unit").also { value ->
                        require(rateDecimal.matches(value) && (value.toDoubleOrNull() ?: 0.0) > 0.0)
                    }
                }
                it.text("quote").also { code -> require(code in supportedCurrencies) }
            }
            AnswerCard.Currency(quote, rate, asOf)
        }
        else -> null
    }
}

private fun optionalTextFrom(obj: JsonObject, key: String): String? = obj.optionalText(key)

private fun JsonObject.validCards(key: String, kind: String, read: (JsonObject) -> AnswerCard?): List<AnswerCard> {
    val array = get(key)?.takeIf { it.isJsonArray }?.asJsonArray ?: return emptyList()
    val seen = mutableSetOf<String>()
    return array.mapNotNull { value ->
        optionalCard {
            val row = value.obj()
            read(row)?.takeIf { seen.add(row.text(kind)) }
        }
    }.take(if (kind == "type") 3 else 4)
}

private val stopSuffix = Regex("^(?:路|街|站|区|市|县|镇|村|号线|机场|大道|胡同|口| (?:Station|Road|Street|Avenue|Line|District|Airport))")
private fun String.safeBoundary(offset: Int): Boolean {
    if (offset == 0 || offset == length) return true
    val a = codePointBefore(offset)
    val b = codePointAt(offset)
    if (a == 0x200d || b == 0x200d || b in 0x1f3fb..0x1f3ff || b in 0xe0020..0xe007f) return false
    if (a in 0x1f1e6..0x1f1ff && b in 0x1f1e6..0x1f1ff) return false
    if (a < 128 && b < 128 && a.toChar().isLetterOrDigit() && b.toChar().isLetterOrDigit()) return false
    return Character.getType(b).toByte() !in setOf(Character.NON_SPACING_MARK, Character.COMBINING_SPACING_MARK, Character.ENCLOSING_MARK)
}

private fun JsonObject.spans(answer: String): List<PlaceSpan> {
    val source = get("entities")?.takeIf { it.isJsonArray }?.asJsonArray ?: return emptyList()
    val seen = mutableSetOf<String>()
    val length = answer.codePointCount(0, answer.length)
    if (length > 200000) return emptyList()
    var end = 0
    return source.take(20).mapNotNull { value ->
        optionalCard {
            val item = value.obj().only("type place_id start end")
            val id = item.text("place_id")
            require(item.text("type") == "place" && id.length <= 64 && placeKey.matches(id))
            val first = item.numberAt("start")
            val last = item.numberAt("end")
            require(first >= end && last <= minOf(length, 200000) && last - first in 2..32)
            val startIndex = answer.offsetByCodePoints(0, first.toInt())
            val endIndex = answer.offsetByCodePoints(0, last.toInt())
            require(answer.safeBoundary(startIndex) && answer.safeBoundary(endIndex))
            require(!stopSuffix.containsMatchIn(answer.substring(endIndex, minOf(endIndex + 10, answer.length))))
            val name = answer.substring(startIndex, endIndex).line(32)
            require(name.none { it in "*_`[]()<>#|\\~!" } && seen.add(id))
            end = last.toInt()
            PlaceSpan(id, name)
        }
    }
}

private fun JsonObject.preferences(): List<UsedPreference> {
    val items = rows("used", 3)
    require(items.isNotEmpty() && numberAt("used_total") in items.size.toLong()..99L)
    val used = items.map {
        val id = it.only("item_id title").text("item_id")
        require(itemKey.matches(id))
        UsedPreference(id, it.text("title").line(40))
    }
    require(used.distinctBy { it.id }.size == used.size)
    return used
}

internal fun decodeEvidence(
    rich: JsonObject,
    answer: String,
    locale: G2CLocale = G2CLocale.EN,
    now: Instant = Instant.now(),
): AnswerEvidence {
    val version = rich.text("version")
    require(version == "LIO-answer-rich.2" || version == AnswerBlockV2Identity.SCHEMA_VERSION)
    val maxBytes = if (version == AnswerBlockV2Identity.SCHEMA_VERSION) {
        AnswerBlockV2Identity.MAX_PAYLOAD_UTF8_BYTES
    } else {
        16384
    }
    require(rich.toString().toByteArray().size <= maxBytes)
    val show = rich.get("show")?.takeIf { it.isJsonObject }?.asJsonObject
    val cards = rich.validCards("cards", "type") { it.tool() } +
        if (show != null && show.keySet() == setOf("version", "cards") && optionalCard { show.text("version") } == "cards.1") {
            show.validCards("cards", "kind") { it.catalogue() }
        } else emptyList()
    val memory = rich.get("memory")?.takeIf { it.isJsonObject }?.asJsonObject
    val preferences = memory?.let { optionalCard { it.preferences() } }.orEmpty()
    val blocks1 = LioV4WireBlockExtractor.extractBlocks1(rich.get("blocks") ?: rich.get("lio_blocks"))
    val answerBlocksV2 = if (version == AnswerBlockV2Identity.SCHEMA_VERSION) {
        LioV4WireBlockExtractor.extractAnswerBlockV2(
            rich.get("answer_block_v2") ?: rich.get("answer_blocks_v2"),
            locale = locale,
            now = now,
        )
    } else {
        null
    }
    return AnswerEvidence(
        places = rich.spans(answer),
        cards = cards,
        preferences = preferences,
        memoryPrompt = memory != null && optionalCard { memory.text("prompt") } == "consent",
        blocks1 = blocks1,
        answerBlocksV2 = answerBlocksV2,
    )
}

internal class ReplyOrigin(private val client: HkClient, page: LioPage, private val message: LioMessage) {
    private val conversation = requireNotNull(page.conversationId)
    private val before: String?
    init {
        require(client === page.session && message in page.messages && message.status == "completed")
        val index = page.messages.indexOf(message)
        before = if (index < page.messages.size - 20) page.messages[index + 1].messageId else null
    }

    // A compatible original may also be projected on v4. No automatic fallback or change of send version.
    fun cards(): AnswerEvidence? = readCards(preferAnswerBlockV2 = false, locale = G2CLocale.EN, now = Instant.now())

    /**
     * Reads `AnswerBlock.v2` rich evidence on `/v2/lio/timeline` (falling back cleanly to
     * `LIO-answer-rich.2` if the server or offline probe rejects `accepts=AnswerBlock.v2` with 400/404).
     */
    fun cardsV2(locale: G2CLocale = G2CLocale.EN, now: Instant = Instant.now()): AnswerEvidence? {
        if (message.itinerary != null) return readCards(preferAnswerBlockV2 = false, locale = locale, now = now)
        return try {
            readCards(preferAnswerBlockV2 = true, locale = locale, now = now)
        } catch (failure: HkFailure) {
            if (failure.status == 400 || failure.status == 404) {
                readCards(preferAnswerBlockV2 = false, locale = locale, now = now)
            } else {
                throw failure
            }
        }
    }

    private fun readCards(preferAnswerBlockV2: Boolean, locale: G2CLocale, now: Instant): AnswerEvidence? {
        val plan = message.itinerary
        val version = if (plan == null) 2 else 3
        require(if (plan == null) message.answer.isNotBlank() else plan.contentVersion != "structured.4")
        val accepts = when {
            plan != null -> "LIO-answer-rich.1"
            preferAnswerBlockV2 -> AnswerBlockV2Identity.SCHEMA_VERSION
            else -> "LIO-answer-rich.2"
        }
        val path = query("/v$version/lio/timeline", "conversation_id" to conversation, "before" to before,
            "accepts" to accepts)
        val reply = client.call(HkRequest("GET", path, maxResponseBytes = 2_000_000))
        if (reply.status != 200) throw HkFailure(reply.status)
        val root = response(reply.body)
        var rich: JsonObject? = null
        for (row in root.rows("messages", 20)) {
            val value = row.remove("rich")
            if (version == 2) {
                row.remove("layout")
                row.remove("followups")
            }
            if (row.text("message_id") == message.messageId && value?.isJsonObject == true) {
                if (plan == null) require(row.field("trip").isJsonNull)
                else {
                    val card = row.field("trip").obj().chatItinerary()
                    require(card.revision == plan.revision && card.title == plan.title && card.contentVersion == plan.contentVersion)
                }
                rich = value.asJsonObject
            }
        }
        val match = LioWire.decodePage(root, conversation, before, version, client, locale, now).messages
            .singleOrNull { it.messageId == message.messageId } ?: return null
        require(match.answer == message.answer && match.text == message.text && match.status == "completed")
        val parts = rich ?: return null
        val evidence = if (plan == null) decodeEvidence(parts, message.answer, locale = locale, now = now) else {
            require(parts.only("version memory").text("version") == accepts && parts.toString().toByteArray().size <= 16384)
            val memory = parts.field("memory").obj().only("used used_total")
            AnswerEvidence(emptyList(), emptyList(), memory.preferences(), false)
        }
        val used = evidence.preferences
        client.current()
        if (used.isEmpty()) return evidence
        val api = MeApi(client)
        val authorized = try {
            val consent = api.consent(ConsentKind.MEMORY)
            consent.granted && used.all { api.visible(it.id) }
        } catch (failure: MeFailure) {
            if (failure.issue in setOf(Issue.SESSION, Issue.DENIED, Issue.STALE)) throw HkSessionLost()
            false
        }
        client.current()
        if (authorized) return evidence
        return AnswerEvidence(
            places = evidence.places,
            cards = evidence.cards,
            preferences = emptyList(),
            memoryPrompt = false,
            hiddenMemory = true,
            blocks1 = evidence.blocks1,
            answerBlocksV2 = evidence.answerBlocksV2,
        )
    }

    fun trip(): Map<String, GuideStop>? {
        val plan = requireNotNull(message.itinerary)
        require(plan.contentVersion == "structured.4")
        val api = Trips(client)
        val root = api.read(query("/v7/trip-structured", "trip_id" to plan.revision.tripId))
        require(root.text("version") == "TRIP-structured-read.3")
        val trip = root.field("trip").takeUnless { it.isJsonNull }?.obj() ?: return null
        val guide = api.guideFrom(trip)
        require(guide.revision == plan.revision && guide.title == plan.title && guide.format == plan.contentVersion)
        val stops = guide.days.flatMap { it.stops }.associateBy { it.id }
        require(plan.days.size == guide.days.size && plan.days.indices.all { i ->
            plan.days[i].map { it.id } == guide.days[i].stops.map { it.id }
        })
        api.active()
        return stops
    }
}
