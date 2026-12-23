package cn.go2china.android.journey

import com.google.gson.JsonArray
import com.google.gson.JsonObject
import java.time.Instant
import java.util.UUID

private const val ROOT = "/v1/journey"

// The transport must bind the request to its authenticated account at dispatch.
// Neither credentials nor an owner supplied in a response are part of this protocol.
class Request internal constructor(val path: String, val body: ByteArray? = null) {
    val method = if (body == null) "GET" else "POST"
    val contentType = if (body != null) "application/octet-stream" else null
}

class Review internal constructor(
    val change: Replacement, val expires: Instant, internal val reference: String,
)

sealed interface Outcome {
    data object Ignored : Outcome
    data object Loaded : Outcome
    data object ReviewReady : Outcome
    data object Busy : Outcome
    data object CheckOriginal : Outcome
    data object ReadCurrent : Outcome
    data object Verified : Outcome
    data object Superseded : Outcome
    data object Invalid : Outcome
    data object Denied : Outcome
    data class Rejected(val reason: String) : Outcome
}

private class Action(
    val id: String, val journeyId: String, val base: Revision, val change: Replacement,
    var committed: Revision? = null, var original: ByteArray? = null,
    val expires: Instant? = null, var busy: Boolean = false,
)

/** Serialized, in-memory protocol for one foreground session. No network or application state. */
class JourneyProtocol(private val now: () -> Instant = Instant::now) {
    private var owner: String? = null
    private var active: Request? = null
    private var selected: Offer? = null
    private val unresolved = mutableMapOf<String, Action>()
    private val pending get() = owner?.let { unresolved[it] }

    var current: Current? = null
        private set
    var review: Review? = null
        private set

    fun bind(authenticatedScope: String?) {
        require(authenticatedScope == null || authenticatedScope.isNotBlank())
        owner = authenticatedScope
        current = null
        active = null
        selected = null
        review = null
    }

    // A validated, owner-scoped journal can restore only a lookup, never an accept.
    internal fun resumeLookup(scope: String, id: String, base: Current, change: Replacement) {
        require(scope == owner && pending == null && active == null)
        require("app-" + UUID.fromString(id.removePrefix("app-")) == id)
        unresolved[scope] = Action(id, requireNotNull(base.journeyId), requireNotNull(base.trip).revision, change)
        review = null
        selected = null
    }

    // A fresh read invalidates older reads and displayed confirmations. After a lost
    // write the only permitted request is the original action lookup, even on rebind.
    fun refresh(): Request {
        check(owner != null)
        selected = null
        review = null
        // Refresh after a definite refusal abandons that attempt, not an unknown write.
        if (pending?.busy == true) unresolved.remove(owner)
        val action = pending
        val path = if (action != null && action.committed == null) "$ROOT/actions?id=${action.id}" else ROOT
        return Request(path).also { active = it }
    }

    fun confirmation(offer: Offer): Request {
        check(active == null && pending == null)
        val view = checkNotNull(current)
        require(view.offers.any { it === offer } && now() < offer.expires)
        review = null
        selected = offer
        return post("confirmation", proposalBody(view, offer))
    }

    // Called only from the user's explicit acceptance of this exact displayed card.
    fun accept(displayed: Review): Request {
        check(active == null && pending == null)
        require(review === displayed && now() < displayed.expires)
        val view = checkNotNull(current)
        val offer = checkNotNull(selected)
        val action = Action("app-" + UUID.randomUUID(), checkNotNull(view.journeyId),
            checkNotNull(view.trip).revision, displayed.change, expires = displayed.expires)
        val body = proposalBody(view, offer).apply {
            addProperty("confirmation", displayed.reference)
            addProperty("client_action_id", action.id)
        }
        val request = post("accept", body)
        action.original = checkNotNull(request.body).copyOf()
        unresolved[checkNotNull(owner)] = action
        review = null
        selected = null
        return request
    }

    // Explicit caller-controlled retry only after a definite, matching not_saved/busy.
    fun retryBusy(): Request {
        val action = checkNotNull(pending)
        check(active == null && action.busy && now() < checkNotNull(action.expires))
        action.busy = false
        return Request("$ROOT/proposals/accept", checkNotNull(action.original).copyOf()).also { active = it }
    }

    private fun proposalBody(view: Current, offer: Offer) = JsonObject().apply {
        addProperty("journey_id", view.journeyId)
        addProperty("proposal_ref", offer.ref)
        add("op_ids", JsonArray().apply { add(0) })
    }

    private fun post(route: String, body: JsonObject): Request {
        val bytes = body.toString().encodeToByteArray()
        require(bytes.size <= 262144)
        return Request("$ROOT/proposals/$route", bytes).also { active = it }
    }

    /** Pass null status/body for transport loss. A superseded callback cannot mutate this session. */
    fun receive(scope: String, request: Request, status: Int?, bytes: ByteArray?): Outcome {
        if (scope != owner || active !== request) return Outcome.Ignored
        active = null
        if (status == 401 || status == 403) {
            bind(null)
            return Outcome.Denied
        }
        val action = pending
        val reconciling = action != null && action.committed == null
        return try {
            require(status == 200 && bytes != null)
            val json = response(bytes)
            when {
                request.path == ROOT -> readBack(json.current(now()), action)
                action != null -> reconcile(json, action, request.method == "POST")
                else -> present(json, checkNotNull(selected))
            }
        } catch (_: IllegalArgumentException) {
            if (reconciling) Outcome.CheckOriginal else Outcome.Invalid
        }
    }

    private fun present(json: JsonObject, offer: Offer): Outcome {
        if (json.has("state")) {
            require(json.text("state") == "not_saved" && json.field("action_id").isJsonNull)
            return Outcome.Rejected(json.text("reason"))
        }
        val expires = json.expiry()
        if (now() >= expires) return Outcome.Rejected("expired")
        require(expires <= offer.expires)
        val reference = json.text("confirmation")
        require(reference.startsWith("jc1.") && reference.length > 4)
        val change = json.replacement()
        val stops = checkNotNull(current?.trip).stops
        if (stops.none { it.id == change.oldId && it.location == change.before } ||
            stops.any { it.id == change.newId }) return Outcome.Rejected("stale")
        review = Review(change, expires, reference)
        return Outcome.ReviewReady
    }

    private fun reconcile(json: JsonObject, action: Action, direct: Boolean): Outcome {
        require(json.text("action_id") == action.id)
        when (json.text("state")) {
            "not_saved" -> {
                require(json.field("trip").isJsonNull)
                val reason = json.text("reason")
                if (reason == "busy") {
                    require(direct && json.field("needs_version").isJsonNull &&
                        json.field("diff").let { it.isJsonArray && it.asJsonArray.size() == 0 })
                    action.busy = true
                    return Outcome.Busy
                }
                unresolved.remove(owner)
                current = null
                return Outcome.Rejected(reason)
            }
            "saved" -> {
                require(json.field("reason").isJsonNull && json.field("needs_version").isJsonNull)
                val committed = json.field("trip").obj().revision()
                require(committed.tripId == action.base.tripId && committed.version > action.base.version)
                require(json.replacement() == action.change)
                action.committed = committed
                return Outcome.ReadCurrent
            }
            else -> return Outcome.CheckOriginal
        }
    }

    private fun readBack(next: Current, action: Action?): Outcome {
        val old = current?.trip?.revision
        val trip = next.trip
        val revision = trip?.revision
        if (old != null && revision != null && old.tripId == revision.tripId) {
            require(revision.version > old.version || revision == old)
        }
        val outcome = if (action == null) Outcome.Loaded else {
            val expected = checkNotNull(action.committed)
            when {
                next.journeyId != action.journeyId || trip == null || trip.revision.tripId != expected.tripId ||
                    trip.revision.version > expected.version -> Outcome.Superseded
                else -> {
                    require(trip.revision == expected)
                    val change = action.change
                    require(trip.stops.none { it.id == change.oldId })
                    require(trip.stops.any { it.id == change.newId && it.location == change.after })
                    Outcome.Verified
                }
            }
        }
        unresolved.remove(owner)
        current = next
        return outcome
    }
}
