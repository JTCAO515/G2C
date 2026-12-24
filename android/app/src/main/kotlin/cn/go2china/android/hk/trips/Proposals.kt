package cn.go2china.android.hk.trips

import cn.go2china.android.hk.core.*
import cn.go2china.android.journey.*
import com.google.gson.*

private val provenance = mapOf("X-CJ-Trip-Content" to "provenance.1")
private fun JsonObject.representation(source: Boolean) {
    if (source) expect("representation", "provenance.1") else require(!has("representation"))
}

internal class Document(val owner: Trips, val trip: String, val version: Long,
                        val original: String, val title: String, val items: List<String>)
private fun JsonObject.document(): JsonObject {
    val content = response(raw("content_utf8_base64"))
    require(content == field("document"))
    return content
}
private fun Trips.record(row: JsonObject): Document {
    val content = row.document()
    return Document(this, id(row.text("trip_id")), row.num("version"), row.text("content_utf8_base64"),
        content.text("title"), content.itemLabels())
}

internal fun Trips.listTrips(after: String? = null, limit: Int = 20, source: Boolean = false): Page<Document> {
    require(limit in 1..50)
    val path = "/v1/trips?limit=$limit" + after?.let { "&after=${id(it).param()}" }.orEmpty()
    val root = read(path, if (source) provenance else emptyMap())
    root.representation(source)
    val trips = root.list("trips").map { record(it) }
    val keys = trips.map { it.trip }
    require(keys.size <= limit && keys == keys.sorted().distinct() && keys.all { it > after.orEmpty() })
    val next = root.optional("next_after")?.let { root.text("next_after") }
    require(next == keys.lastOrNull())
    return Page(trips, next)
}

internal fun Trips.tripDetail(key: String, source: Boolean = false): Document? {
    val root = read("/v1/trip-details?trip_id=${id(key).param()}", if (source) provenance else emptyMap())
    root.representation(source)
    return root.optional("trip")?.obj()?.let { record(it).also { row -> require(row.trip == key) } }
}

// This preview has no authority to issue a confirmation or save a change.
internal fun Trips.previewTitle(original: Document, title: String): List<JsonObject> {
    require(original.owner === this && title.isNotBlank())
    val input = data("trip_id" to original.trip.json(), "expected_version" to original.version.json(),
        "original_content_utf8_base64" to original.original.json(), "title_selected" to JsonPrimitive(true),
        "title" to title.json(), "selected_ids" to JsonArray(), "text_updates" to JsonArray(), "order" to null)
    val preview = call(HkRequest("POST", "/v1/trip-manual-previews", input.bytes(), "application/json"))
        .field("preview").obj()
    preview.expect("preview_status", "LOCAL")
    preview.expect("protection_status", "UNKNOWN")
    val before = record(preview.field("original").obj())
    require(!preview.flag("can_save") && before.trip == original.trip && before.version == original.version &&
        before.original == original.original && preview.flag("title_selected"))
    preview.document().expect("title", title)
    return preview.list("diff")
}

internal enum class Origin { Formal, Manual, NeedsEdit, NeedsPlan }
internal class Candidate(val owner: Trips, val origin: Origin, val proposal: String, val trip: String,
                         val base: Long, val hash: String, val content: String, val status: String,
                         val expires: Long?, val source: Boolean = false, val diff: String? = null)

internal fun Trips.candidate(row: JsonObject, origin: Origin, source: Boolean = false): Candidate {
    val content = if (origin == Origin.Formal) row.document() else row.field("content").obj()
    content.itemLabels()
    content.text("title")
    val diff = if (origin in setOf(Origin.Manual, Origin.NeedsEdit)) row.field("diff").obj().toString() else null
    val expires = if (origin == Origin.NeedsEdit) null else row.num("expires_at")
    val status = row.text("status")
    require(status in setOf("pending", "accepted", "rejected", "expired", "superseded"))
    return Candidate(this, origin, id(row.text("proposal_id")), id(row.text("trip_id")),
        row.num("expected_version", 0), row.digest("candidate_hash"), content.toString(), status, expires, source, diff)
}

internal fun Trips.proposal(key: String, source: Boolean = false): Candidate {
    val root = read("/v1/trip-proposals?proposal_id=${id(key).param()}", if (source) provenance else emptyMap())
    root.representation(source)
    return candidate(root.field("proposal").obj(), Origin.Formal, source).also { require(it.proposal == key) }
}

internal enum class Choice { accept, reject }

internal fun Trips.reviewCandidate(shown: Candidate, choice: Choice): Decision<Long?> {
    require(shown.owner === this && shown.status == "pending")
    val action = actionId()
    var expires = shown.expires
    fun fresh() = expires?.let { clock().epochSecond < it } ?: true
    require(fresh())
    val command = data("action_id" to action.json(), "candidate_hash" to shown.hash.json(),
        "proposal_id" to shown.proposal.json())
    val post: HkRequest
    val query: String
    when (shown.origin) {
        Origin.Formal -> {
            command.addProperty("kind", choice.name)
            val headers = if (shown.source) provenance else emptyMap()
            val root = call(HkRequest("POST", "/v1/trip-confirmations", command.bytes(), "application/json", headers))
            root.representation(shown.source)
            val issued = candidate(root.field("proposal").obj(), Origin.Formal, shown.source)
            require(issued.proposal == shown.proposal && issued.hash == shown.hash && issued.trip == shown.trip &&
                issued.base == shown.base && issued.status == "pending" && issued.content == shown.content &&
                issued.expires == shown.expires)
            expires = root.num("expires_at")
            require(expires!! <= requireNotNull(shown.expires) && fresh())
            val raw = root.raw("action_utf8_base64")
            val array = response("{\"action\":".encodeToByteArray() + raw + "}".encodeToByteArray()).field("action")
            require(array.isJsonArray && array.asJsonArray.size() == 5 && array.bytes().contentEquals(raw))
            val fields = array.asJsonArray.map { require(it.isJsonPrimitive && it.asJsonPrimitive.isString); it.asString }
            require(fields.take(4) == listOf(action, choice.name, shown.proposal, shown.hash))
            require(fields.last().matches(Regex("tc1[.]$expires[.][a-f0-9]{64}")))
            post = HkRequest("POST", "/v1/trip-actions", raw, maxRequestBytes = 4096)
            query = "/v1/trip-action-receipts"
        }
        Origin.Manual, Origin.NeedsEdit, Origin.NeedsPlan -> {
            val path = if (shown.origin == Origin.Manual) "manual" else "needs"
            val plan = shown.origin == Origin.NeedsPlan
            if (plan) command.addProperty("kind", choice.name) else require(choice == Choice.accept)
            val kind = if (plan) "action" else "save"
            command.addProperty("version", "TRIP-$path-$kind.1")
            post = HkRequest("POST", "/v1/trip-$path-${kind}s", response(command.bytes()).bytes(),
                maxRequestBytes = 32768)
            query = if (path == "manual") "/v1/trip-manual-receipts" else "/v1/trip-needs-action-receipts"
        }
    }
    return Decision(this, post, "$query?action_id=$action", ::fresh) { reply ->
        when (shown.origin) {
            Origin.Formal -> Unit
            Origin.Manual -> reply.wire("TRIP-manual-result.1")
            else -> reply.wire("TRIP-needs-result.1")
        }
        val receipt = reply.receipt(action)
        receipt.expect("kind", choice.name)
        receipt.expect("proposal_id", shown.proposal)
        receipt.expect("candidate_hash", shown.hash)
        receipt.expect("trip_id", shown.trip)
        val version = receipt.optional("committed_version")?.let { receipt.num("committed_version") }
        if (choice == Choice.accept) require(version == shown.base + 1) else require(version == null)
        version
    }
}
