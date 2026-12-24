package cn.go2china.android.hk.lio

import cn.go2china.android.hk.core.*
import cn.go2china.android.journey.*
import com.google.gson.JsonArray
import com.google.gson.JsonNull
import com.google.gson.JsonObject
import java.util.Base64
import java.util.concurrent.atomic.AtomicBoolean

private fun JsonObject.originalBytes(): ByteArray {
    val original = rawString("original_utf8_base64")
    val bytes = Base64.getDecoder().decode(original)
    require(Base64.getEncoder().encodeToString(bytes) == original)
    return bytes
}

internal class ChatHead(val client: HkClient, val id: String, val generation: String, val sequence: Long)
internal class Summary(val id: String, val generation: String, val order: Long)
internal class Batch<T>(val rows: List<T>, val cursor: String?)
internal class Draft(val text: String, val revision: Long)
internal class HistoryRow(val receipt: Accepted, val text: String, val source: String?)
internal class UsageLink(val attempt: String, val operation: String)
internal class TripDiscussion(val trip: String, val version: Long, val hash: String, val travel: String, val travelVersion: Long)

internal const val ORIGINAL_FIELDS = "message_id conversation_id generation run_id sequence input_sha256"
internal val sha = Regex("[a-f0-9]{64}")

internal class Accepted(val client: HkClient, value: JsonObject, val version: Int) {
    val chat = value.text("conversation_id")
    val generation = value.text("generation")
    val message = mid(value.text("message_id"))
    val run = value.text("run_id")
    val sequence = value.numberAt("sequence", 1)
    val hash = value.text("input_sha256")
    internal val cancellationStarted = AtomicBoolean()
    private var pinned: JsonObject? = null
    private var erased = false

    init {
        value.only(ORIGINAL_FIELDS)
        require(sha.matches(hash))
    }

    fun bind(r: JsonObject, index: String = "message_sequence") {
        require(r.text("conversation_id") == chat && r.text("generation") == generation &&
            r.text("message_id") == message && r.text("run_id") == run && r.numberAt(index) == sequence)
    }

    // The public reference establishes identity only. Never reconstruct an erased model input.
    @Synchronized fun reference(r: JsonObject, erasure: Boolean = false, original: JsonObject? = null): String? {
        val ref = r.field("reference")
        val state = if (erasure) r.text("source_state") else null
        if (ref.isJsonNull) {
            require((version == 1 && (!erasure || state == "not_applicable")) ||
                (version in 3..4 && state == "erased"))
            if (state == "erased") {
                erased = true
                pinned = null
            }
            return state
        }
        require(!erased)
        require(!erasure || state == "retained")
        val v = ref.obj()
        bind(v, "sequence")
        require(v.text("input_sha256") == hash && v.text("message_version") == "MESSAGE-send.$version")
        require(v.numberAt("selection_epoch", 1) <= sequence)
        val base = "version message_version $ORIGINAL_FIELDS selection_epoch"
        if (version == 4) {
            v.only("$base modification_intent trip_context resolved_item_ids content_version namespace needs_reference")
            require(v.text("version") == "MESSAGE-edit-reference.1")
            val ns = v.field("namespace").obj().only("kind id version")
            require(ns.text("kind") == "travel" && ns.text("id").matches(Regex("[a-f0-9]{32}")))
            ns.numberAt("version", 1)
            require(v.text("modification_intent") in setOf("none", "propose_scoped_edit"))
            val trip = v.field("trip_context").obj().only("id expected_version content_sha256 day item_ids")
            require(sha.matches(trip.text("content_sha256")))
            trip.numberAt("expected_version", 1)
            val resolved = v.field("resolved_item_ids")
            require(resolved.isJsonArray && resolved.asJsonArray.size() in 1..60)
            val ids = resolved.asJsonArray.map {
                require(it.isJsonPrimitive && it.asJsonPrimitive.isString && it.asString.isNotBlank())
                it.asString
            }
            require(ids.distinct().size == ids.size)
            if (original != null) {
                val travel = original.field("travel_context").obj()
                require(travel.text("id") == ns.text("id") && travel.numberAt("expected_version") == ns.numberAt("version"))
                for (key in listOf("trip_context", "modification_intent", "needs_reference")) require(v.field(key) == original.field(key))
            }
        } else {
            require(version in 2..3)
            val keys = "$base context_kind context_id context_version"
            v.only(if (version == 3) "$keys trip_context content_version content_sha256" else keys)
            require(v.text("version") == if (version == 3) "MESSAGE-trip-reference.1" else "MESSAGE-travel-reference.1")
            val kind = v.text("context_kind")
            when (kind) {
                "none" -> require(v.field("context_id").isJsonNull && v.field("context_version").isJsonNull)
                "travel", "trip" -> {
                    if (kind == "trip") require(version == 3)
                    val id = v.text("context_id")
                    val number = v.numberAt("context_version", 1)
                    if (original != null) {
                        val selection = original.field(kind + "_context").obj()
                        require(selection.text("id") == id && selection.numberAt("expected_version") == number)
                    }
                }
                else -> throw IllegalArgumentException()
            }
            if (original != null) require(original.field("travel_context").isJsonNull == (kind != "travel"))
            if (version == 3) {
                if (original != null) require(v.field("trip_context") == original.field("trip_context"))
                if (kind == "trip") require(v.field("trip_context").isJsonObject && sha.matches(v.text("content_sha256")))
                else require(v.field("trip_context").isJsonNull && v.field("content_sha256").isJsonNull)
            }
        }
        require(pinned == null || pinned == v)
        pinned = v
        return state
    }

    fun association(): UsageLink {
        val r = client.exchange(HkRequest("GET", query("/v1/message-usage-association", "message_id" to message)))
            .only("request_id association").field("association").obj()
            .only("conversation_id generation message_id run_id message_sequence attempt_id operation_id")
        bind(r)
        return UsageLink(bounded(r.text("attempt_id"), 200), bounded(r.text("operation_id"), 200))
    }
}

private fun head(client: HkClient, id: String, r: JsonObject): ChatHead {
    require(r.text("conversation_id") == id)
    return ChatHead(client, id, r.text("generation"), r.numberAt("last_sequence"))
}

internal class MessageApi(private val client: HkClient) {
    fun open(id: String): ChatHead {
        val r = client.exchange(HkRequest("PUT", query("/v1/conversations", "conversation_id" to mid(id)), byteArrayOf()))
        return head(client, id, r.only("request_id conversation_id generation last_sequence"))
    }

    private fun page(path: String, id: String?, cursor: String?): JsonObject {
        val target = query(path, "conversation_id" to id?.let(::mid), "limit" to 20, "cursor" to cursor?.let { bounded(it, 2048) })
        val r = client.exchange(HkRequest("GET", target, maxResponseBytes = 1_000_000))
        r.optional("next_cursor")?.let { require(it != cursor); bounded(it, 2048) }
        return r
    }

    fun conversations(cursor: String? = null): Batch<Summary> {
        val r = page("/v1/conversations", null, cursor).only("request_id conversations next_cursor")
        val rows = r.rows("conversations", 20).map {
            it.only("conversation_id generation epoch list_sequence").numberAt("epoch")
            Summary(mid(it.text("conversation_id")), it.text("generation"), it.numberAt("list_sequence", 1))
        }
        require(rows.distinctBy { it.id }.size == rows.size && rows.zipWithNext().all { (a, b) -> a.order < b.order })
        return Batch(rows, r.optional("next_cursor"))
    }

    fun history(id: String, generation: String, version: Int, cursor: String? = null): Batch<HistoryRow> {
        require(version in setOf(1, 2, 3, 5)) // scoped result history.4 requires a different host
        val r = page("/v$version/message-history", id, cursor)
        val base = "request_id messages next_cursor"
        r.only(if (version == 1) base else "$base version")
        if (version != 1) require(r.text("version") == "MESSAGE-history.$version")
        val rows = r.rows("messages", 20).map { item ->
            val keys = "receipt original_utf8_base64 text"
            item.only(when (version) {
                1 -> keys
                5 -> "$keys reference source_state"
                else -> "$keys reference"
            })
            val raw = item.originalBytes()
            val command = response(raw)
            val v = when (command.text("version")) {
                "MESSAGE-send.1", "MESSAGE-draft.1" -> 1
                "MESSAGE-send.2" -> 2
                "MESSAGE-send.3" -> 3
                "MESSAGE-send.4" -> 4
                else -> throw IllegalArgumentException()
            }
            require((version != 1 || v == 1) && (version != 2 || v <= 3))
            val receipt = Accepted(client, item.field("receipt").obj(), v)
            require(receipt.chat == id && receipt.generation == generation && receipt.hash == digest(raw))
            require(command.text("conversation_id") == id && command.text("message_id") == receipt.message &&
                command.text("text") == item.text("text"))
            if (command.text("version") != "MESSAGE-draft.1") {
                require(command.text("expected_generation") == generation &&
                    command.numberAt("expected_sequence") == receipt.sequence - 1)
            }
            val source = if (version == 1) null else receipt.reference(item, version == 5, command)
            HistoryRow(receipt, item.text("text"), source)
        }
        require(rows.distinctBy { it.receipt.message }.size == rows.size)
        require(rows.zipWithNext().all { (a, b) -> b.receipt.sequence - 1 == a.receipt.sequence })
        if (cursor == null && rows.isNotEmpty()) require(rows.first().receipt.sequence == 1L)
        return Batch(rows, r.optional("next_cursor"))
    }

    fun draft(id: String, generation: String): Draft? = draftExchange(id, generation, null, null)

    fun saveDraft(id: String, generation: String, expectedRevision: Long, text: String): Draft {
        require(expectedRevision in 0 until Long.MAX_VALUE && text.toByteArray().decodeToString() == text)
        return requireNotNull(draftExchange(id, generation, expectedRevision, text))
    }

    private fun draftExchange(id: String, generation: String, revision: Long?, text: String?): Draft? {
        val path = query("/v1/message-drafts", "conversation_id" to mid(id),
            "generation" to bounded(generation, 256), "expected_revision" to revision)
        val bytes = text?.toByteArray()
        require(bytes == null || bytes.size <= 16384)
        val r = client.exchange(HkRequest(if (bytes == null) "GET" else "PUT", path, bytes)).only("request_id draft")
        if (r.field("draft").isJsonNull) return null
        val d = r.field("draft").obj().only("conversation_id generation revision original_utf8_base64")
        require(d.text("conversation_id") == id && d.text("generation") == generation)
        val raw = d.originalBytes()
        val actual = d.numberAt("revision", 1)
        if (revision != null) require(actual == revision + 1 && raw.contentEquals(bytes))
        return Draft(raw.decodeToString(throwOnInvalidSequence = true), actual)
    }
}

/** Explicit legacy discussion only. No inferred trip, proposal, acceptance or automatic retry. */
internal class Discussion(private val chat: ChatHead, private val id: String, text: String,
                          private val version: Int, trip: TripDiscussion? = null) {
    private val client = chat.client
    private val sent = AtomicBoolean()
    private val body = JsonObject().apply {
        require(version in 1..4 && (version == 4) == (trip != null) && chat.sequence < Long.MAX_VALUE)
        addProperty("version", "MESSAGE-send.$version")
        addProperty("conversation_id", chat.id)
        addProperty("message_id", mid(id))
        addProperty("text", bounded(text, 12000))
        add("trip_id", JsonNull.INSTANCE)
        addProperty("creation_intent", "none")
        addProperty("expected_generation", chat.generation)
        addProperty("expected_sequence", chat.sequence)
        if (version >= 2) {
            add("travel_context", JsonNull.INSTANCE)
            add("needs_reference", JsonNull.INSTANCE)
        }
        if (version >= 3) add("trip_context", JsonNull.INSTANCE)
        if (trip != null) {
            require(trip.trip.matches(Regex("[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")) && sha.matches(trip.hash))
            require(trip.travel.matches(Regex("[a-f0-9]{32}")) && trip.version > 0 && trip.travelVersion > 0)
            addProperty("modification_intent", "none")
            add("travel_context", JsonObject().apply {
                addProperty("id", trip.travel); addProperty("expected_version", trip.travelVersion)
            })
            add("trip_context", JsonObject().apply {
                addProperty("id", trip.trip); addProperty("expected_version", trip.version)
                addProperty("content_sha256", trip.hash); add("day", JsonNull.INSTANCE); add("item_ids", JsonArray())
            })
        }
    }
    private val bytes = body.toString().toByteArray().also { require(it.size <= 16384) }

    private fun verified(r: JsonObject): Accepted? {
        if (r.field("receipt").isJsonNull) {
            require(version == 1 || r.field("reference").isJsonNull)
            return null
        }
        val a = Accepted(client, r.field("receipt").obj(), version)
        require(a.chat == chat.id && a.generation == chat.generation && a.message == id &&
            a.hash == digest(bytes) && a.sequence == chat.sequence + 1)
        if (version > 1) a.reference(r, original = body)
        return a
    }

    fun send(): Accepted {
        require(sent.compareAndSet(false, true))
        val r = client.exchange(HkRequest("POST", "/v$version/messages", bytes.copyOf()))
        if (version > 1) require(r.only("request_id version receipt reference").text("version") == "MESSAGE-accept.$version")
        else r.only("request_id receipt")
        return requireNotNull(verified(r))
    }

    fun receipt(): Accepted? {
        require(version == 1)
        return verified(client.exchange(HkRequest("GET", query("/v1/message-receipts", "message_id" to id))).only("request_id receipt"))
    }

    fun status(): Accepted? {
        val target = query("/v$version/message-send-status", "conversation_id" to chat.id, "message_id" to id)
        val r = client.exchange(HkRequest("GET", target))
        if (version > 1) require(r.only("request_id version receipt head reference").text("version") == "MESSAGE-send-status.$version")
        else r.only("request_id receipt head")
        val a = verified(r)
        if (!r.field("head").isJsonNull) {
            val current = head(client, chat.id, r.field("head").obj().only("conversation_id generation last_sequence"))
            require(current.generation == chat.generation && (a == null || current.sequence >= a.sequence))
        }
        return a
    }
}
