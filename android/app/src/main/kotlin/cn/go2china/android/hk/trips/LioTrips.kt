package cn.go2china.android.hk.trips

import cn.go2china.android.hk.core.*
import cn.go2china.android.journey.*
import com.google.gson.*
import java.util.Base64

private fun conversation(value: String) = value.also { require(it.matches(Regex("lio-dialogue-[a-f0-9]{32}"))) }

internal class HistoryCard(val tripId: String, val title: String, val revision: Revision?, val content: String?,
                           val days: List<List<String>>, val labels: Map<String, String>)
internal class History(
    val current: HistoryCard?, val prior: List<HistoryCard>, val before: Long?, val undo: Decision<Boolean>?,
    private val owner: Trips, private val version: Int, private val conversationId: String?,
) {
    // A cursor belongs to this exact account, conversation and reader version. Never splice in
    // another selected trip, replace the head, or transfer a new undo target from a history page.
    fun earlier(api: Trips): History {
        require(owner === api)
        val head = requireNotNull(current)
        val cursor = requireNotNull(before)
        val page = api.history(version, conversationId, cursor)
        require(page.prior.isNotEmpty() && page.prior.all { it.tripId == head.tripId })
        require(cursor - page.prior.size == (page.before ?: 1L))
        api.active()
        return History(head, prior + page.prior, page.before, undo, api, version, conversationId)
    }
}

private fun JsonObject.card(version: Int): HistoryCard {
    val trip = id(text("trip_id"))
    val content = if (version >= 3) text("content_version") else null
    val revision = if (content == null) null else {
        require(content in (1..version).map { "structured.$it" })
        wire(if (content == "structured.4") "LIO-trip-card.3" else "LIO-trip-card.2")
        Revision(trip, num("trip_version"), digest("content_sha256"))
    }
    val labels = mutableMapOf<String, String>()
    val days = list("days").map { day ->
        day.list("items").map { item ->
            val label = item.text("label")
            if (version == 4) require(labels.put(id(item.text("item_id")), label) == null)
            label
        }
    }
    return HistoryCard(trip, text("title"), revision, content, days, labels)
}

internal fun Trips.history(version: Int, cid: String? = null, before: Long? = null): History {
    require(version in 1..4 && (version == 1) == (cid == null))
    require(before == null || before > 0)
    val params = listOfNotNull(cid?.let { "conversation_id=${conversation(it)}" }, before?.let { "before=$it" })
    val path = "/v$version/lio/trip" + if (params.isEmpty()) "" else params.joinToString("&", "?")
    val reply = call(HkRequest("GET", path, maxResponseBytes = 4_500_000))
    reply.wire("LIO-trip-history.$version")
    if (cid != null) reply.expect("conversation_id", cid) else require(!reply.has("conversation_id"))
    val current = reply.optional("current")?.obj()?.card(version)
    val prior = reply.list("history").map { it.card(version) }
    val target = reply.optional("undo_target")
    if (before != null) require(current == null && target == null)
    if (before == null && current == null) require(prior.isEmpty())
    require((listOfNotNull(current) + prior).map { it.tripId }.distinct().size <= 1)
    val next = reply.optional("next_before")?.let {
        val value = reply.text("next_before")
        value.toLong().also { require(it.toString() == value) }
    }
    if (next != null) require(prior.isNotEmpty() && next > 1 && (before == null || next < before))
    if (version >= 3) {
        val start = before ?: current?.revision?.version
        prior.forEachIndexed { index, card -> require(card.revision!!.version == requireNotNull(start) - index - 1) }
        require(next == prior.lastOrNull()?.revision?.version?.takeIf { it > 1 })
    }
    val undo = if (target == null) null else {
        val head = requireNotNull(current)
        require(prior.isNotEmpty())
        val original = if (version == 4) target.obj() else {
            val encoded = reply.text("undo_target")
            val raw = Base64.getUrlDecoder().decode(encoded)
            require(Base64.getUrlEncoder().withoutPadding().encodeToString(raw) == encoded && encoded.length <= 512)
            response(raw).also { require(it.size() == 3 && it.bytes().contentEquals(raw)) }
        }
        original.expect("trip_id", head.tripId)
        val snapshot = Revision(head.tripId, original.num("expected_version", 2), original.digest("original_hash"))
        if (head.revision != null) require(head.revision == snapshot)
        if (version == 4) {
            val last = prior.first()
            require(original.size() == 7 && original.num("restore_version") == snapshot.version - 1)
            original.expect("content_version", head.content!!)
            original.expect("restore_content_version", last.content!!)
            original.expect("restore_hash", last.revision!!.sha256)
            // HK has no rich undo sources. Never redirect a v4 target to a legacy writer.
            null
        } else undoDecision(version, cid, target.asString)
    }
    return History(current, prior, next, undo, this, version, cid)
}

private fun Trips.undoDecision(version: Int, cid: String?, target: String): Decision<Boolean> {
    val action = actionId()
    val body = data("action_id" to action.json(), "target" to target.json(),
        "version" to "LIO-trip-undo.$version".json())
    if (cid != null) body.addProperty("conversation_id", cid)
    val root = "/v$version/lio/trip"
    val post = if (version == 3) "$root-undos" else "$root/undo"
    val get = if (version == 3) "$root-undo-receipts" else post
    val query = "?action_id=$action&target=$target" + if (cid == null) "" else "&conversation_id=$cid"
    return Decision(this, HkRequest("POST", post, body.bytes(), maxRequestBytes = 1024), get + query) {
        it.wire("LIO-trip-undo-receipt.$version")
        if (cid != null) it.expect("conversation_id", cid) else require(!it.has("conversation_id"))
        it.expect("action_id", action)
        if (!it.flag("committed")) throw Unresolved()
        true
    }
}

internal fun Trips.itineraryPreview(cid: String, message: String): List<List<String>>? {
    require(message.isNotBlank() && message.encodeToByteArray().size <= 256 && '\u0000' !in message)
    val reply = read("/v2/lio/itinerary-preview?conversation_id=${conversation(cid)}&message_id=${message.param()}")
    reply.wire("LIO-itinerary-preview.1")
    reply.expect("conversation_id", cid)
    reply.expect("message_id", message)
    val days = reply.optional("preview")?.obj()?.list("days") ?: return null
    require(days.size in 1..366)
    return days.mapIndexed { index, day ->
        require(day.num("day_index") == index + 1L)
        day.list("activities").also { require(it.size in 1..8) }.map {
            require(!it.flag("cancelled"))
            it.text("place_name").also { label -> require(label.encodeToByteArray().size <= 240) }
        }
    }
}
