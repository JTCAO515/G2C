package cn.go2china.android.hk.me

import cn.go2china.android.hk.core.HkRequest
import com.google.gson.JsonObject
import java.time.Instant

internal enum class MemoryRead(val n: Int, val version: String?) {
    LEGACY(1, null), TYPED(2, "MEMORY-result.2"), TITLED(3, "MEMORY-result.3")
}
internal class MemoryItem(
    val api: MeApi, val generation: Long, val legacy: Boolean, val id: String, val source: String, val version: Long, val sourceVersion: Long,
    val status: String, val kind: String, val text: String, val title: String?, val recorded: Instant,
    val context: String?, val travelVersion: Long?,
)
internal class MemoryPage(val rows: List<MemoryItem>, val next: String?)
internal class Group(val subject: String, val status: String, val count: Long)

private fun MeApi.item(row: JsonObject, read: MemoryRead): MemoryItem {
    val legacy = read == MemoryRead.LEGACY
    val titled = read == MemoryRead.TITLED
    if (titled) row.exact("command","version","status","recorded_at","title")
    else row.exact("command","version","status","recorded_at")
    val c = row.field("command").obj()
    val contextKey = if (legacy) "context_id" else "context"
    c.exact("operation_id","item_id","subject","slot","text","source_id","occurred_at","kind","extent","source_version",contextKey)
    c.str("operation_id"); c.str("subject"); c.str("slot")
    require(c.stamp("occurred_at") != null)
    val current = c.one("extent","current","long_term") == "current"
    require(current == !c.field(contextKey).isJsonNull)
    var travelVersion: Long? = null
    val context = when {
        !current -> null
        legacy -> c.str(contextKey)
        else -> with(c.field(contextKey).obj().exact("kind","id","expected_version")) {
            if (one("kind","travel","legacy") == "travel") travelVersion = number("expected_version")
            else require(field("expected_version").isJsonNull)
            str("id")
        }
    }
    val status = row.one("status","active","disabled","candidate","withdrawn")
    if (status == "withdrawn" || !visible(c.str("item_id"))) throw MeFailure(Issue.STALE)
    return MemoryItem(this, requireMemory(), legacy, c.str("item_id"), c.str("source_id"), row.number("version"), c.number("source_version"),
        status, c.one("kind","fact","preference","experience","inference"), c.str("text"),
        if (titled) row.optional("title") else null, requireNotNull(row.stamp("recorded_at")), context, travelVersion)
}

internal fun MeApi.memories(read: MemoryRead = MemoryRead.TITLED, after: String? = null): MemoryPage {
    val path = "/v${read.n}/memories?limit=20" + (after?.let { "&after=${query(it)}" } ?: "")
    return send(HkRequest("GET", path), usesMemory = true) { j ->
        if (read == MemoryRead.LEGACY) {
            j.exact("request_id","items","next_after")
            j.str("request_id")
        } else j.envelope(read.version, "items")
        val rows = j.list("items").map { item(it.obj(), read) }
        require(rows.size <= 20 && rows.map { it.id }.distinct().size == rows.size && rows.none { it.id == after })
        val last = rows.lastOrNull()?.id
        if (read == MemoryRead.LEGACY) require(j.optional("next_after") == last)
        MemoryPage(rows, last?.takeIf { rows.size == 20 })
    }
}
internal fun MeApi.detail(itemId: String, read: MemoryRead = MemoryRead.TITLED) =
    send(HkRequest("GET","/v${read.n}/memory-items?item_id=${query(itemId)}"), usesMemory = true) {
        it.envelope(read.version, "item").takeUnless { value -> value.isJsonNull }?.let { value ->
            item(value.obj(), read).also { found -> require(found.id == itemId) }
        }
    }

internal fun MeApi.groups() = send(HkRequest("GET","/v1/memory-groups"), usesMemory = true) { j ->
    j.envelope(null, "groups")
    j.list("groups").map { with(it.obj().exact("subject","status","count")) {
        Group(str("subject"), one("status","active","disabled","candidate","withdrawn"), number("count"))
    } }
}

internal enum class Change { PAUSE, RESUME, EDIT, WITHDRAW }

// An immutable action owns the original bytes. The only follow-up is a read by the original ID.
internal class MemoryAction private constructor(
    private val api: MeApi, private val generation: Long, private val action: String, private val itemId: String, private val body: ByteArray,
    private val legacy: Boolean, private val expected: String, private val version: Long, private val change: Change?,
) {
    private val n = if (legacy) 1 else 2
    private val key = if (change == null) "operation_id" else "action_id"
    private val hash = body.sha()
    init { require(body.size <= 32768) }

    fun submit(): String {
        val route = when (change) {
            null -> "memories"
            Change.WITHDRAW -> "memory-withdrawal-actions"
            Change.EDIT -> if (legacy) "memory-edit-actions" else "memory-management-actions"
            else -> "memory-management-actions"
        }
        return api.send(HkRequest("POST", "/v$n/$route", body.copyOf()), action,
            usesMemory = change != Change.WITHDRAW, generation = generation, itemId = itemId,
            stop = itemId.takeIf { change == Change.WITHDRAW }) { receipt(it, false) }
    }

    fun original(): String {
        val route = when {
            change == null -> "memory-receipts"
            change == Change.WITHDRAW && legacy -> "memory-withdrawal-receipts"
            else -> "memory-management-receipts"
        }
        return api.send(HkRequest("GET","/v$n/$route?$key=$action")) { receipt(it, true) }
    }

    private fun receipt(j: JsonObject, read: Boolean): String {
        val raw = j.envelope(if (legacy) null else "MEMORY-result.2", "receipt")
        if (read && raw.isJsonNull) throw MeFailure(Issue.PENDING)
        return with(raw.obj().exact(key,"item_id","version","status","input_sha256")) {
            one(key, action); one("item_id", itemId); one("input_sha256", hash)
            require(number("version") == version)
            if (change == null && expected == "active") one("status", "active", "candidate") else one("status", expected)
        }
    }

    companion object {
        fun save(api: MeApi, subject: String, slot: String, text: String, kind: String,
                 occurred: Instant, legacy: Boolean = false): MemoryAction {
            val generation = api.requireMemory()
            require(listOf(subject,slot,text).all { it.isNotBlank() && '\u0000' !in it })
            require(kind in setOf("fact","experience","preference","inference"))
            val action = id()
            val item = id()
            val fields = mutableListOf<Pair<String, Any?>>("operation_id" to action, "item_id" to item,
                "subject" to subject, "slot" to slot, "text" to text, "kind" to kind, "occurred_at" to occurred.toString(),
                "extent" to "long_term")
            if (legacy) fields += "context_id" to null else {
                fields += "context" to null
                fields += "version" to "MEMORY-manual.2"
            }
            return MemoryAction(api, generation, action, item, bytes(*fields.toTypedArray()), legacy,
                if (kind == "inference") "candidate" else "active", 1, null)
        }

        fun manage(row: MemoryItem, change: Change, text: String? = null): MemoryAction {
            val action = id()
            require(row.version < Long.MAX_VALUE && (change == Change.EDIT) == (text != null))
            val fields = mutableListOf<Pair<String, Any?>>("action_id" to action,"operation" to change.name.lowercase(),
                "item_id" to row.id,"expected_version" to row.version,"expected_source_version" to row.sourceVersion)
            val expected = when (change) {
                Change.PAUSE -> { require(row.status == "active"); "disabled" }
                Change.RESUME -> { require(row.status == "disabled"); "active" }
                Change.EDIT -> {
                    require(row.kind != "inference" && row.status in setOf("active","disabled"))
                    require(!text.isNullOrBlank() && '\u0000' !in text)
                    fields += "text" to text
                    if (row.legacy) fields += "version" to "MEMORY-MANAGEMENT-EDIT@1"
                    else fields += "context" to row.context?.let {
                        mapOf("kind" to "travel","id" to it,"expected_version" to requireNotNull(row.travelVersion))
                    }
                    row.status
                }
                Change.WITHDRAW -> {
                    fields += "source_id" to row.source
                    fields += "version" to if (row.legacy) "MEMORY-STOP-USE@1" else "MEMORY-STOP-USE@2"
                    "withdrawn"
                }
            }
            if (!row.legacy && change != Change.WITHDRAW) fields += "version" to "MEMORY-management.2"
            return MemoryAction(row.api, row.generation, action, row.id, bytes(*fields.toTypedArray()), row.legacy, expected, row.version+1, change)
        }
    }
}

internal class Suggestion(private val api: MeApi, target: String, private val remember: Boolean) {
    private val action = id()
    private val generation = api.requireMemory()
    private val body = bytes("version" to "LIO-memory-action.1", "action_id" to action,
        "operation" to if (remember) "remember" else "dismiss", "target" to target)
    init {
        require(target.length in 1..262144 && target.matches(Regex("[A-Za-z0-9_-]+")))
    }
    fun submit() = api.send(HkRequest("POST","/v1/lio/memory/actions",body.copyOf()), action, usesMemory = true, generation = generation, decode = ::decode)
    fun original() = api.send(HkRequest("POST","/v1/lio/memory/receipt",body.copyOf()), usesMemory = true, generation = generation, decode = ::decode)
    private fun decode(j: JsonObject): String {
        j.exact("version","action_id","status").one("version","LIO-memory-action-receipt.1")
        j.one("action_id", action)
        val status = j.one("status","pending",if (remember) "remembered" else "dismissed")
        if (status == "pending") throw MeFailure(Issue.PENDING)
        return status
    }
}
