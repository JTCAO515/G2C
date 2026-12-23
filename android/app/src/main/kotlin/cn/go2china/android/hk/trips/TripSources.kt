package cn.go2china.android.hk.trips

import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.journey.*
import com.google.gson.JsonObject

/** The shell supplies only completed messages from the selected version of the current client's timeline. */
internal class TripTimeline(
    val client: HkClient, val version: Int, val conversationId: String?,
    val completed: List<Pair<String, String>>,
)

internal class ConversationTrips(private val api: Trips, private val timeline: (Int) -> TripTimeline) {
    private var legacy: TripTimeline? = null
    private var currentCard: HistoryCard? = null

    private fun load(version: Int): TripTimeline {
        legacy = null
        currentCard = null
        api.active()
        val source = timeline(version)
        api.active()
        require(source.client === api.client && source.version == version)
        return source
    }

    fun current(): History? {
        val cid = load(4).conversationId ?: return null
        return api.history(4, cid).also { currentCard = it.current }
    }

    fun earlier(shown: History): History {
        require(shown.current === currentCard)
        val earlier = shown.earlier(api)
        require(currentCard === shown.current)
        return earlier
    }

    fun places(card: HistoryCard): List<Pair<String, String?>> {
        require(currentCard === card)
        return api.checkedPlaces(requireNotNull(card.revision)).forItems(card.labels)
    }

    fun previous(): TripTimeline {
        val source = load(2)
        require(source.conversationId != null || source.completed.isEmpty())
        legacy = source
        return source
    }

    fun preview(source: TripTimeline, index: Int): List<List<String>>? {
        require(source === legacy && index in source.completed.indices)
        return api.itineraryPreview(requireNotNull(source.conversationId), source.completed[index].first)
    }
}

internal fun partyCount(text: String): Int? =
    text.takeIf { it.matches(Regex("[1-9][0-9]{0,5}")) }?.toInt()?.takeIf { it <= 100000 }

/** Manual records have their own CAS and source. Journey and Lio facts have different write authorities. */
internal class ManualNeeds(private val api: Trips) {
    private var shown: Needs? = null
    private var checked: Needs? = null
    private var original: Decision<Long>? = null

    fun open(key: String): Needs? {
        shown = null
        checked = null
        original = null
        require(!key.startsWith("journey-") && !key.startsWith("lio-"))
        return api.needs(key)?.also { shown = it }
    }

    fun revision(record: Needs): Needs {
        require(shown === record)
        checked = null
        val historical = requireNotNull(api.needs(record.key, record.version))
        require(historical.manualRevision && historical.hash == record.hash)
        checked = record
        return historical
    }

    fun save(record: Needs, entered: String): Long {
        require(shown === record && checked === record)
        val count = requireNotNull(partyCount(entered))
        require(count != record.party())
        val decision = api.partySize(record.key, record, count, entered)
        // Invalidate the editor even when the request fails. Recovery can only use its original id.
        shown = null
        checked = null
        val version = decision.confirm()
        original = decision
        return version
    }

    fun receipt() = checkNotNull(original).verifyReceipt()
}

internal fun JsonObject.knownCount() =
    num("value").also { require(it <= 100000) }.toInt()

internal fun JsonObject.party(): Int? {
    val field = get("party_size")?.obj() ?: return null
    return when (field.text("state")) {
        "known" -> field.knownCount()
        "missing", "unknown", "uncertain" -> null
        else -> throw IllegalArgumentException()
    }
}

internal class LocalParty(val journey: Current, val size: Int)

internal fun Journey.draftParty(shown: Current, entered: String): LocalParty {
    require(shown === view && shown.journeyId != null && canImport)
    return LocalParty(shown, requireNotNull(partyCount(entered)))
}

internal fun Journey.importDraft(draft: LocalParty, consent: Boolean): String {
    require(view === draft.journey && canImport)
    return importPartySize(draft.size, consent).confirm()
}
