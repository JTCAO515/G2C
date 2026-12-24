package cn.go2china.android.hk.trips

import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.journey.*
import com.google.gson.*

internal class PlanningTrip(val owner: Trips, val revision: Revision, val content: String, val needsBound: Boolean)

internal fun Trips.planningTrip(key: String, needsBound: Boolean): PlanningTrip? {
    val root = read("/v${if (needsBound) 4 else 3}/trip-structured?trip_id=${id(key).param()}")
    root.wire(if (needsBound) "TRIP-needs-result.1" else "TRIP-manual-result.1")
    val row = root.optional("trip")?.obj() ?: return null
    row.expect("trip_id", key)
    val content = row.field("content").obj()
    content.expect("content_version", if (needsBound) "structured.2" else "structured.1")
    content.itemLabels()
    return PlanningTrip(this, Revision(key, row.num("version"), content.bytes().sha()), content.toString(), needsBound)
}

internal fun Trips.prepareTitle(trip: PlanningTrip, title: String, needs: Needs? = null): Decision<Candidate> {
    require(trip.owner === this && title.isNotBlank() && trip.needsBound == (needs != null))
    if (needs != null) require(needs.owner === this && !needs.historical)
    val before = response(trip.content.encodeToByteArray())
    require(before.text("title") != title)
    val revision = trip.revision
    val request = actionId()
    val edit = data("version" to "TRIP-manual-edit.${if (needs == null) 1 else 2}".json(),
        "request_id" to request.json(), "trip_id" to revision.tripId.json(),
        "expected_version" to revision.version.json(), "original_hash" to revision.sha256.json(),
        "title" to title.json(), "changes" to JsonArray(), "order" to null)
    val input = if (needs == null) edit else data("version" to "TRIP-needs-edit.1".json(),
        "needs_reference" to data("id" to needs.key.json(), "expected_version" to needs.version.json()), "edit" to edit)
    val path = if (needs == null) "/v1/trip-manual-preparations" else "/v1/trip-needs-edits"
    val origin = if (needs == null) Origin.Manual else Origin.NeedsEdit
    return Decision(this, HkRequest("POST", path, input.bytes()), "$path?request_id=$request") { reply ->
        reply.wire(if (needs == null) "TRIP-manual-result.1" else "TRIP-needs-result.1")
        val row = reply.optional("preparation")?.obj() ?: throw Unresolved()
        val diff = row.field("diff").obj()
        diff.expect("request_id", request)
        diff.expect("trip_id", revision.tripId)
        val after = before.deepCopy().apply { addProperty("title", title) }
        require(diff.num("expected_version") == revision.version && diff.field("before") == before &&
            diff.field("after") == after && row.field("content") == after)
        if (needs == null && row.field("feasibility").obj().text("status") == "CONFLICT") throw NotSaved("conflict")
        candidate(row, origin).also { require(it.trip == revision.tripId && it.base == revision.version) }
    }
}

internal fun Trips.needsProposal(key: String): Candidate {
    val root = read("/v2/trip-needs-proposals?proposal_id=${id(key).param()}")
    root.wire("TRIP-needs-result.1")
    return candidate(root.field("proposal").obj(), Origin.NeedsPlan).also { require(it.proposal == key) }
}

internal class Discovery(val state: String, val proposal: Candidate?)

internal fun Trips.discover(message: String, run: String, conversation: String, needs: Needs): Discovery {
    require(needs.owner === this && !needs.historical && message.isNotBlank() && run.isNotBlank())
    val reply = read("/v1/trip-needs-discovery?message_id=${message.param()}&run_id=${run.param()}")
    reply.wire("TRIP-needs-discovery.1")
    val result = reply.field("discovery").obj()
    val ref = result.field("reference").obj()
    ref.wire("MESSAGE-travel-reference.1")
    ref.expect("message_id", message)
    ref.expect("run_id", run)
    ref.expect("conversation_id", conversation)
    val state = result.text("state")
    val proposal = result.optional("proposal")?.obj()
    if (state == "published") {
        val source = result.field("needs_reference").obj()
        source.expect("id", needs.key)
        require(source.num("expected_version") == needs.version)
        result.expect("run_status", "completed")
        return Discovery(state, candidate(requireNotNull(proposal), Origin.NeedsPlan))
    }
    require(proposal == null && state in setOf("not_requested", "unknown", "pending", "no_candidate", "unavailable"))
    return Discovery(state, null)
}
