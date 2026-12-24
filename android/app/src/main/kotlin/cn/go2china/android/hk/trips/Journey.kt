package cn.go2china.android.hk.trips

import cn.go2china.android.hk.core.*
import cn.go2china.android.journey.*
import com.google.gson.*
import java.io.IOException

private const val ROOT = "/v1/journey"

internal class Journey(private val api: Trips) {
    var guide: TripGuide? = null
        private set
    var view: Current? = null
        private set
    var review: Review? = null
        private set
    private var facts: Long? = null
    private var lastDisplay: Revision? = null

    private fun display(next: TripGuide?) {
        val previous = lastDisplay
        if (previous != null && next != null && previous.tripId == next.revision.tripId) {
            require(next.revision.version > previous.version || next.revision == previous)
        }
        lastDisplay = next?.revision
        guide = next
    }
    var partySize: Int? = null
        private set
    var canImport = false
        private set
    private fun boundProtocol() = JourneyProtocol(api.clock).apply { bind(api.scope) }
    private var latest = boundProtocol()

    fun refresh(): Outcome {
        api.active()
        check(api.scope !in api.journal.pending.keys)
        val pending = api.journal.journeys[api.scope]
        if (pending != null) latest = pending
        return synchronized(latest) {
            api.active()
            if (pending != null) latest.bind(api.scope)
            send(latest.refresh())
        }
    }

    fun preview(offer: Offer): Outcome = synchronized(latest) {
        api.active()
        check(!api.journal.pending.containsKey(api.scope) && !api.journal.journeys.containsKey(api.scope))
        require(view?.offers?.any { it === offer } == true)
        send(latest.confirmation(offer))
    }

    fun accept(displayed: Review): Outcome = synchronized(latest) {
        api.active()
        require(review === displayed)
        val request = synchronized(api.journal) {
            check(api.scope !in api.journal.pending.keys && api.scope !in api.journal.journeys.keys)
            latest.accept(displayed).also { api.journal.journeys[api.scope] = latest }
        }
        send(request)
    }

    private fun send(request: Request): Outcome {
        review = null
        view = null
        if (request.path == ROOT || request.path == "$ROOT/proposals/accept") {
            guide = null
            facts = null
            canImport = false
            partySize = null
        }
        val reply = try {
            api.client.execute(HkRequest(request.method, request.path, request.body, request.contentType,
                maxRequestBytes = 262144, maxResponseBytes = 2_000_000))
        } catch (error: IOException) {
            latest.receive(api.scope, request, null, null)
            throw error
        }
        api.active()
        val result = latest.receive(api.scope, request, reply.status, reply.body)
        // A newer read may already have supplied the current version. Even a late refusal
        // of the superseded request must not reset its protocol or clear its journal.
        if (result == Outcome.Ignored) return result
        if (reply.status != 200) {
            // A rejected POST and a failed GET for a lost POST have different recovery rules.
            if (request.method == "POST" && reply.status in setOf(400, 401, 403, 404, 413, 415)) {
                api.journal.journeys.remove(api.scope, latest)
                latest = boundProtocol()
            } else if (result == Outcome.Denied) latest.bind(api.scope)
            throw TripFailure(reply.status)
        }
        when (result) {
            Outcome.Loaded, Outcome.Verified, Outcome.Superseded -> {
                val root = response(reply.body)
                val details = root.optional("facts")?.obj()
                facts = details?.num("needs_version", 0)
                val party = details?.field("fields")?.obj()?.get("party_size")?.obj()
                val state = party?.text("state")
                canImport = details != null && (state == null || state == "missing")
                if (state == "known") partySize = party.knownCount()
                display(latest.current?.trip?.let {
                    api.guideFrom(root.field("trip").obj(), details?.field("fields")?.obj(), it.revision, needsVersion = facts)
                })
                view = latest.current
                api.journal.journeys.remove(api.scope, latest)
            }
            // Older Journey calendar records have no rich place authority. Project names and times
            // only on an ordinary GET. Never resolve a pending action or create a writable Current here.
            Outcome.Invalid -> if (request.path == ROOT && !api.journal.journeys.containsKey(api.scope)) {
                val root = response(reply.body)
                val trip = root.optional("trip")?.obj() ?: return result
                if (trip.field("content").obj().text("content_version") != "structured.3") return result
                root.wire("journey.1")
                val active = root.field("journey").obj()
                active.expect("state", "active")
                id(active.text("journey_id"))
                display(api.guideFrom(trip))
                return Outcome.Loaded
            }
            Outcome.ReviewReady -> { view = latest.current; review = latest.review }
            is Outcome.Rejected -> {
                guide = null
                api.journal.journeys.remove(api.scope, latest)
            }
            else -> Unit
        }
        return result
    }

    fun placeChecks(shown: Itinerary): List<Pair<String, String?>> {
        require(view?.trip === shown)
        return api.checkedPlaces(shown.revision).forItems(shown.stops.associate { it.id to it.text })
    }

    fun ensure(): Decision<Current> {
        val shown = requireNotNull(view)
        require(shown.journeyId == null)
        return Decision(api, HkRequest("POST", "$ROOT/ensure", data().bytes()), ROOT, { view === shown }) {
            val current = it.current(api.clock())
            if (current.journeyId == null) throw Unresolved()
            view = null
            current
        }
    }

    fun rename(title: String): Decision<String> {
        require(title.isNotBlank() && view?.trip != null && view?.trip?.title != title)
        return change("ops", data("op" to "rename_trip".json(), "title" to title.json()))
    }

    fun addWish(text: String): Decision<String> {
        require(text.isNotBlank())
        return change("ops", data("op" to "wish_add".json(), "text" to text.json()))
    }

    fun decline(offer: Offer): Decision<String> {
        require(view?.offers?.any { it === offer } == true && offer.expires > api.clock())
        return change("proposals/decline", offer = offer)
    }

    fun undo(): Decision<String> {
        require(requireNotNull(view?.trip).revision.version > 1)
        return change("undo")
    }
    fun end() = change("end")

    fun importPartySize(count: Int, consent: Boolean): Decision<String> {
        require(consent && count in 1..100000)
        return change("device-import", data("op" to "set_fact".json(), "field" to "party_size".json(),
            "value" to data("state" to "known".json(), "value" to count.json())))
    }

    private fun change(path: String, op: JsonObject? = null, offer: Offer? = null): Decision<String> {
        val shown = requireNotNull(view)
        val revision = shown.trip?.revision
        val needs = facts
        val action = actionId()
        val body = data("client_action_id" to action.json(), "journey_id" to requireNotNull(shown.journeyId).json())
        if (path == "ops" || path == "undo") {
            body.addProperty("trip_id", revision?.tripId)
            body.addProperty("expected_version", revision?.version ?: 0)
        }
        if (path == "undo") body.addProperty("content_sha256", revision!!.sha256)
        if (offer != null) body.addProperty("proposal_ref", offer.ref)
        if (op != null) body.add("ops", JsonArray().apply { add(op) })
        if (path == "device-import") {
            body.addProperty("consent", true)
            body.addProperty("expected_needs_version", requireNotNull(needs))
        }
        val post = HkRequest("POST", "$ROOT/$path", body.bytes(), maxRequestBytes = 262144)
        return Decision(api, post, "$ROOT/actions?id=$action",
            { view === shown && (offer == null || offer.expires > api.clock()) }) { result ->
            result.expect("action_id", action)
            when (result.text("state")) {
                "not_saved" -> {
                    require(result.optional("trip") == null && result.optional("needs_version") == null)
                    require(result.list("diff").isEmpty())
                    val reason = result.text("reason")
                    if (reason != "busy") view = null
                    throw NotSaved(reason)
                }
                "saved" -> {
                    require(result.optional("reason") == null)
                    val committed = result.optional("trip")?.obj()?.revision()
                    if (path == "undo" || op?.text("op") == "rename_trip") {
                        require(revision != null && committed != null && committed.tripId == revision.tripId &&
                            committed.version == revision.version + 1)
                    } else require(committed == null)
                    if (path == "device-import") require(result.num("needs_version") == needs!! + 1)
                    else require(result.optional("needs_version") == null)
                    val changes = result.list("diff")
                    if (op == null) require(changes.isEmpty()) else {
                        val diff = requireNotNull(changes.singleOrNull())
                        require(diff.num("op", 0) == 0L)
                        diff.expect("kind", op.text("op"))
                        when (op.text("op")) {
                            "rename_trip" -> {
                                diff.expect("before", shown.trip!!.title)
                                diff.expect("after", op.text("title"))
                            }
                            "wish_add" -> diff.field("after").obj().expect("text", op.text("text"))
                            "set_fact" -> {
                                diff.expect("item", "party_size")
                                require(diff.field("after") == op.field("value"))
                            }
                        }
                    }
                    view = null
                    review = null
                    "saved"
                }
                else -> throw Unresolved()
            }
        }
    }
}
