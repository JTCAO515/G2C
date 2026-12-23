package cn.go2china.android.hk.trips

import cn.go2china.android.hk.core.*
import cn.go2china.android.hk.tools.ArrivalEventContract
import cn.go2china.android.hk.tools.ArrivalEventParseResult
import cn.go2china.android.journey.*
import com.google.gson.JsonObject
import java.time.OffsetDateTime
import java.time.ZoneId

internal class TravelContext(val owner: Trips, val key: String, val version: Long, val active: Boolean)
internal enum class TravelOperation { create, advance, deactivate }

/** Bind an incoming arrival event payload strictly to the live Trips owner and clock. */
internal fun Trips.verifyArrivalEvent(
    rawJson: String,
    isProbe: Boolean,
    zone: ZoneId = ZoneId.systemDefault(),
): ArrivalEventParseResult {
    active()
    return ArrivalEventContract.parse(rawJson, client, isProbe, clock(), zone)
}

private fun contextId(key: String) = key.also { require(it.matches(Regex("[a-f0-9]{32}"))) }

internal fun Trips.context(key: String): TravelContext {
    val root = read("/v1/travel-contexts/${contextId(key)}")
    root.wire("TRAVEL-context.1")
    val row = root.field("travel_context").obj()
    row.expect("id", key)
    OffsetDateTime.parse(row.text("created_at"))
    return TravelContext(this, key, row.num("version"), row.flag("active"))
}

internal fun Trips.changeContext(operation: TravelOperation, prior: TravelContext?): Decision<TravelContext> {
    require((operation == TravelOperation.create) == (prior == null))
    val selection = prior?.let {
        require(it.owner === this && it.active && it.version < Long.MAX_VALUE)
        data("id" to it.key.json(), "expected_version" to it.version.json())
    }
    val action = actionId()
    val command = data("version" to "TRAVEL-context-action.1".json(), "action_id" to action.json(),
        "operation" to operation.name.json(), "travel_context" to selection)
    val path = "/v1/travel-context-actions"
    return Decision(this, HkRequest("POST", path, command.bytes()), "$path/$action") { reply ->
        val receipt = reply.receipt(action)
        receipt.wire("TRAVEL-context-receipt.1")
        receipt.expect("operation", operation.name)
        val row = receipt.field("travel_context").obj()
        val key = contextId(row.text("id"))
        if (prior != null) require(prior.key == key)
        require(row.num("version") == (prior?.version ?: 0) + 1)
        require(row.flag("active") == (operation != TravelOperation.deactivate))
        TravelContext(this, key, row.num("version"), row.flag("active"))
    }
}

internal fun JsonObject.receipt(action: String): JsonObject {
    val row = optional("receipt")?.obj() ?: throw Unresolved()
    row.expect("action_id", action)
    return row
}

internal class Needs(val owner: Trips, val key: String, val version: Long, val fields: JsonObject,
                     val hash: String, val historical: Boolean, val manualRevision: Boolean) {
    private val count = fields.party()
    fun party() = count
}

private fun needsId(key: String) = id(key).also { require(it.length <= 96) }

internal fun Trips.needs(key: String, revision: Long? = null): Needs? {
    val resource = if (revision == null) "needs" else "needs-revisions"
    val suffix = revision?.let { require(it > 0); "&version=$it" }.orEmpty()
    val reply = read("/v1/$resource?needs_id=${needsId(key).param()}$suffix")
    val row = reply.optional(if (revision == null) "needs" else "revision")?.obj() ?: return null
    row.expect("needs_id", key)
    row.expect("source_kind", "user_provided")
    val version = row.num("version")
    var changes: JsonObject? = null
    if (revision != null) {
        require(version == revision)
        val command = response(row.raw("original_input_utf8_base64"))
        command.expect("action_id", row.text("action_id"))
        command.expect("needs_id", key)
        // A revision can be inspected without a full input, but it cannot authorize the manual editor.
        if (command.has("source") && command.has("changes")) {
            val origin = command.field("source").obj()
            origin.text("text")
            if (origin.text("kind") == "manual") changes = command.field("changes").obj()
        }
        require(command.num("expected_version", 0) == revision - 1)
    }
    val raw = row.raw("content_utf8_base64")
    val fields = response(raw)
    require(raw.size <= 131072 && fields == row.field("fields"))
    val manual = changes != null && changes.size() > 0 && changes.entrySet().all { (name, value) ->
        fields.get(name)?.toString() == value.toString()
    }
    return Needs(this, key, version, fields, raw.sha(), revision != null, manual)
}

internal fun Trips.partySize(key: String, prior: Needs?, count: Int, source: String): Decision<Long> {
    require(prior == null || (prior.owner === this && prior.key == key && !prior.historical))
    require(count in 1..100000 && source.isNotBlank())
    val action = actionId()
    val base = prior?.version ?: 0
    require(base < Long.MAX_VALUE)
    val input = data("needs_id" to needsId(key).json(), "action_id" to action.json(),
        "expected_version" to base.json(), "source" to data("kind" to "manual".json(), "text" to source.json()),
        "changes" to data("party_size" to data("state" to "known".json(), "value" to count.json())))
    return Decision(this, HkRequest("POST", "/v1/needs-actions", input.bytes(), maxRequestBytes = 131072),
        "/v1/needs-action-receipts?action_id=$action") {
        val receipt = it.receipt(action)
        receipt.expect("needs_id", key)
        receipt.expect("operation", "manual_patch")
        receipt.num("version").also { version -> require(version == base + 1) }
    }
}

internal fun Trips.feasibility(current: Needs): String {
    require(current.owner === this && !current.historical)
    val report = read("/v1/needs-feasibility?needs_id=${current.key.param()}").field("evaluation").obj()
    report.wire("CJ-FEASIBILITY-CURRENT-READ@0.1.0-candidate.1")
    report.expect("needs_id", current.key)
    report.expect("overall", "UNKNOWN")
    report.expect("content_sha256", current.hash)
    require(report.num("revision") == current.version && report.list("checks").isNotEmpty())
    return report.text("status").also { require(it in setOf("CONFLICT", "UNKNOWN")) }
}
