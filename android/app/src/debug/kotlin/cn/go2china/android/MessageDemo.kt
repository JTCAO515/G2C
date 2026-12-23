package cn.go2china.android

import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.hk.lio.LioSend
import cn.go2china.android.hk.lio.LioWire
import cn.go2china.android.journey.*
import com.google.gson.JsonArray
import com.google.gson.JsonNull
import com.google.gson.JsonObject
import java.io.IOException
import java.util.UUID

class PendingMessage(
    val id: String, val body: String, val digest: String, val answer: String? = null, val proposal: Proposal? = null,
) {
    internal fun original(): LioSend = LioSend.restore(id, body.encodeToByteArray()).also { require(it.digest == digest) }
}

private val examples by lazy {
    response(checkNotNull(PendingMessage::class.java.getResourceAsStream("/lio-examples.json")).use { it.readBytes() })
}
private fun example(locale: String) = examples.field(locale).obj().getAsJsonArray("messages").single().obj()
fun Language.sampleQuestion() = example(name.lowercase()).text("text")

// Fake service inside the offline-only debug source set. The caller consumes G's
// original v4 encoder, receipt validation, lookup request and timeline decoder.
private class MessageService(private val owner: Owner) {
    val cid = "lio-dialogue-" + owner.name.lowercase().repeat(32)

    fun post(account: Account, request: HkRequest): PendingMessage {
        val pending = checkNotNull(account.message)
        val bytes = requireNotNull(request.body)
        require(account.owner == owner && request.path == "/v4/lio/messages" && request.method == "POST")
        require(request.contentType == "application/octet-stream" && pending.answer == null)
        require(bytes.contentEquals(pending.body.encodeToByteArray()))
        val input = response(bytes)
        require(input.keySet() == setOf("version", "message_id", "text", "locale"))
        require(input.text("version") == "LIO-message.4" && input.text("message_id") == pending.id)
        val locale = input.text("locale")
        val question = input.text("text")
        val sample = example(locale)
        val language = Language.valueOf(locale.uppercase())
        val result = if (question == sample.text("text")) null else account.ask(question, language, System.currentTimeMillis())
        val answer = if (result == null) sample.text("answer") else result.turns.last().answer
        val proposal = result?.journey?.proposal?.takeIf { it != account.journey?.proposal }
        return PendingMessage(pending.id, pending.body, pending.digest, answer, proposal)
    }

    fun receipt(id: String) = JsonObject().apply {
        addProperty("version", "LIO-message-receipt.4")
        addProperty("message_id", id)
        addProperty("conversation_id", cid)
    }

    fun lookup(pending: PendingMessage, request: HkRequest): ByteArray {
        require(request.method == "GET" && request.body == null)
        require(request.path == "/v4/lio/messages?message_id=${pending.id}&input_sha256=${pending.digest}")
        return JsonObject().apply {
            addProperty("version", "LIO-message-lookup.4")
            add("receipt", if (pending.answer == null) JsonNull.INSTANCE else receipt(pending.id))
        }.toString().encodeToByteArray()
    }

    fun timeline(turns: List<Turn>, request: HkRequest): ByteArray {
        require(request.path == "/v4/lio/timeline" && request.method == "GET")
        val messages = turns.filter { it.mid != null }
        val rows = JsonArray()
        for (turn in messages.takeLast(20)) {
            val sample = listOf("en", "zh").map(::example).firstOrNull { it.text("text") == turn.question && it.text("answer") == turn.answer }
            val row = sample?.deepCopy() ?: example("en").deepCopy().apply {
                addProperty("text", turn.question)
                addProperty("answer", turn.answer)
                for (key in listOf("question_groups", "notices", "exits")) add(key, JsonArray())
                add("segments", JsonArray().apply {
                    add(JsonObject().apply { addProperty("purpose", "response"); addProperty("text", turn.answer) })
                })
            }
            row.addProperty("message_id", turn.mid)
            rows.add(row)
        }
        return JsonObject().apply {
            addProperty("version", "LIO-timeline.4")
            addProperty("conversation_id", cid)
            add("messages", rows)
            addProperty("next_before", if (messages.size > 20) rows[0].obj().text("message_id") else null)
        }.toString().encodeToByteArray()
    }
}

fun LocalStore.send(owner: Owner, question: String, language: Language, loseReply: Boolean): Session {
    val session = open()
    val text = question.trim()
    if (session.account.owner != owner || session.account.message != null || text.isBlank() ||
        text.length > MAX_QUESTION || '\u0000' in text) return session
    val original = LioSend.create(UUID.randomUUID().toString(), text, language.name.lowercase())
    val intent = PendingMessage(original.messageId, original.bytes.decodeToString(), original.digest)
    val prepared = update(owner) { it.copy(message = intent) }
    if (prepared.account.owner != owner) return prepared
    val service = MessageService(owner)
    val posted = update(owner) { it.copy(message = service.post(it, original.post())) }
    if (loseReply || posted.account.owner != owner) return posted
    val receipt = service.receipt(original.messageId).toString().encodeToByteArray()
    return readReply(owner, original, original.confirm(receipt))
}

fun LocalStore.checkMessage(owner: Owner, id: String): Session {
    val session = open()
    if (session.account.owner != owner) return session
    val pending = session.account.message?.takeIf { it.id == id } ?: return session
    val original = pending.original()
    val lookup = MessageService(owner).lookup(pending, original.lookup())
    val cid = original.confirmLookup(lookup) ?: return session.copy(missingReceipt = true)
    return readReply(owner, original, cid)
}

private fun LocalStore.readReply(owner: Owner, original: LioSend, cid: String): Session = update(owner) { account ->
    val pending = account.message ?: return@update account
    val service = MessageService(owner)
    if (pending.id != original.messageId || pending.digest != original.digest || service.cid != cid) {
        throw IOException("Unmatched message receipt")
    }
    val text = response(original.bytes).text("text")
    val received = Turn(text, checkNotNull(pending.answer), pending.id)
    val history = (account.turns + received).takeLast(HISTORY_LIMIT)
    val bytes = service.timeline(history, LioWire.timeline())
    val page = LioWire.decodeTimeline(bytes, expectedConversationId = cid)
    val last = page.messages.lastOrNull()
    if (last == null || last.status != "completed" || last.messageId != pending.id || last.text != text ||
        last.answer != received.answer || last.failure != null) throw IOException("Unverified message history")
    val journey = if (pending.proposal == null) account.journey else checkNotNull(account.journey).copy(proposal = pending.proposal)
    account.copy(turns = history, message = null, journey = journey)
}
