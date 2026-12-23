package cn.go2china.android.hk.lio

import cn.go2china.android.hk.core.*
import cn.go2china.android.hk.me.ConsentKind
import cn.go2china.android.hk.me.Food
import cn.go2china.android.hk.me.MeApi
import cn.go2china.android.hk.me.MeFailure
import cn.go2china.android.hk.me.Issue
import cn.go2china.android.hk.tools.cityNames
import cn.go2china.android.hk.trips.GuideStop
import cn.go2china.android.hk.trips.Trips
import cn.go2china.android.hk.trips.guideFrom
import cn.go2china.android.journey.*
import com.google.gson.JsonObject
import java.net.URI
import java.net.URISyntaxException
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.format.DateTimeParseException

internal class AnswerSource(val title: String, val host: String?, val day: LocalDate?)

// Sources are for inspection only, never a navigation instruction or an outbound request.
internal fun JsonObject.answerSource(): AnswerSource {
    val title = text("title")
    val host = get("url")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString?.let {
        try {
            val uri = URI(it)
            uri.host?.takeIf { uri.scheme.equals("https", true) && uri.userInfo == null && uri.port in setOf(-1, 443) }
        } catch (_: URISyntaxException) {
            null
        }
    }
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
internal sealed interface AnswerCard {
    class Metro(val city: String) : AnswerCard
    class Driver(val destination: String, val address: String?, val drop: String? = null) : AnswerCard
    class Transport(val from: String, val to: String) : AnswerCard
    class Currency(val quote: String?) : AnswerCard
    class Phrase(val zh: String, val gloss: String) : AnswerCard
    class Source(val source: AnswerSource) : AnswerCard
    class Allergy(val options: List<Food>) : AnswerCard
    class Steps(val lines: List<String>) : AnswerCard
}
internal class AnswerEvidence(
    val places: List<PlaceSpan>,
    val cards: List<AnswerCard>,
    val preferences: List<UsedPreference>,
    val memoryPrompt: Boolean,
    val hiddenMemory: Boolean = false,
)

private val foodKeys = linkedMapOf(
    "peanut" to Food.Peanut, "treeNuts" to Food.Nuts, "shellfish" to Food.Shellfish,
    "fish" to Food.Fish, "egg" to Food.Egg, "milk" to Food.Milk, "wheat" to Food.Wheat,
    "soy" to Food.Soy, "sesame" to Food.Sesame,
)
private val placeKey = Regex("pl_[a-z]{2}_[a-z0-9]+(?:_[a-z0-9]+)*")
private val itemKey = Regex("[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,255}")

private fun String.line(limit: Int): String {
    require(isNotBlank() && trim() == this && codePointCount(0, length) <= limit)
    require(none { it.isISOControl() || Character.getType(it) == Character.FORMAT.toInt() || it == '\u2028' || it == '\u2029' })
    return this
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

private fun JsonObject.catalogue(): AnswerCard? = when (text("kind")) {
    "ask" -> {
        only(if (has("original")) "kind zh gloss original" else "kind zh gloss")
        if (has("original")) rawString("original") // never projected onto the staff-facing card
        AnswerCard.Phrase(text("zh").line(160), text("gloss").line(320))
    }
    "driver" -> {
        require(keySet().all { it in setOf("kind","destination_zh","address_zh","landmark","pickup_note") })
        AnswerCard.Driver(text("destination_zh").line(40), if (has("address_zh")) text("address_zh").line(80) else null)
    }
    "allergy_offer" -> {
        val values = only("kind items").lines("items", 16, 0..9)
        require(values == foodKeys.keys.filter { it in values })
        AnswerCard.Allergy(values.map(foodKeys::getValue))
    }
    "source" -> {
        only("kind title url observed_at publisher published_on")
        text("publisher").line(60)
        require(text("published_on").matches(Regex("[0-9]{4}-[0-9]{2}-[0-9]{2}")))
        val source = answerSource()
        require(source.host != null && source.day != null)
        source.title.line(80)
        AnswerCard.Source(source)
    }
    "steps" -> {
        only(if (has("destination_zh")) "kind steps destination_zh" else "kind steps")
        AnswerCard.Steps(lines("steps", 80, 2..6))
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
            require(city.text("id").matches(Regex("[a-z_]{1,40}")))
            AnswerCard.Metro(city.text("zh").line(40) + " · " + city.text("en").line(40))
        }
        "taxi" -> {
            only("type label open")
            require(text("label") in setOf("打车去这里", "Taxi there") && open.text("tool") == "taxi")
            require(params.keySet().all { it in setOf("destination", "destinationEN", "address", "lat", "lng") })
            val decimal = Regex("[0-9]{1,3}(?:[.][0-9]{1,6})?")
            val lat = params.text("lat")
            val lng = params.text("lng")
            require(decimal.matches(lat) && decimal.matches(lng) && lat.toDouble() in 3.0..54.0 && lng.toDouble() in 73.0..136.0)
            if (params.has("destinationEN")) params.text("destinationEN").line(200)
            AnswerCard.Driver(params.text("destination").line(200),
                if (params.has("address")) params.text("address").line(200) else null, "$lat,$lng")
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
            val quote = get("data")?.obj()?.let {
                // Historical rates are not live quotes. The tool gets only the currency selection.
                it.only(if (it.has("as_of")) "quote as_of cny_per_unit" else "quote")
                it.text("quote").also { code ->
                    require(code in setOf("USD","EUR","GBP","JPY","KRW","HKD","AUD","CAD","SGD","THB"))
                }
            }
            AnswerCard.Currency(quote)
        }
        else -> null
    }
}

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

internal fun decodeEvidence(rich: JsonObject, answer: String): AnswerEvidence {
    require(rich.text("version") == "LIO-answer-rich.2" && rich.toString().toByteArray().size <= 16384)
    val show = rich.get("show")?.takeIf { it.isJsonObject }?.asJsonObject
    val cards = rich.validCards("cards", "type") { it.tool() } +
        if (show != null && show.keySet() == setOf("version","cards") && optionalCard { show.text("version") } == "cards.1") {
            show.validCards("cards", "kind") { it.catalogue() }
        } else emptyList()
    val memory = rich.get("memory")?.takeIf { it.isJsonObject }?.asJsonObject
    val preferences = memory?.let { optionalCard { it.preferences() } }.orEmpty()
    return AnswerEvidence(rich.spans(answer), cards, preferences, memory != null && optionalCard { memory.text("prompt") } == "consent")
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
    fun cards(): AnswerEvidence? {
        val plan = message.itinerary
        val version = if (plan == null) 2 else 3
        require(if (plan == null) message.answer.isNotBlank() else plan.contentVersion != "structured.4")
        val accepts = if (plan == null) "LIO-answer-rich.2" else "LIO-answer-rich.1"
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
        val match = LioWire.decodePage(root, conversation, before, version, client).messages
            .singleOrNull { it.messageId == message.messageId } ?: return null
        require(match.answer == message.answer && match.text == message.text && match.status == "completed")
        val parts = rich ?: return null
        val evidence = if (plan == null) decodeEvidence(parts, message.answer) else {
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
        return AnswerEvidence(evidence.places, evidence.cards, emptyList(), false, hiddenMemory = true)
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
