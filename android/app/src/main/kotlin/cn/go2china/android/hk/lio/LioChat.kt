package cn.go2china.android.hk.lio

import cn.go2china.android.hk.core.*
import cn.go2china.android.i18n.G2CLocale
import cn.go2china.android.journey.*
import com.google.gson.JsonObject
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.util.UUID

internal class HkFailure(
    val status: Int, val code: String? = null, val outcome: String? = null, val recovery: String? = null,
) : IOException()

internal fun HkClient.current() {
    if (!isCurrent()) throw HkSessionLost()
}

internal fun HkClient.call(request: HkRequest): HkResponse {
    current()
    val reply = execute(request)
    current()
    return reply
}

internal fun HkClient.exchange(request: HkRequest): JsonObject {
    val reply = call(request)
    if (reply.status != 200) {
        if (reply.body.isEmpty()) throw HkFailure(reply.status)
        val error = response(reply.body).only("request_id error").field("error").obj()
        val outcome = error.text("outcome")
        val recovery = error.text("recovery")
        require(outcome in setOf("failed", "unknown"))
        require(recovery in setOf("reconcile_original", "retry_safe_read", "do_not_retry"))
        throw HkFailure(reply.status, error.text("code"), outcome, recovery)
    }
    return response(reply.body).also { it.text("request_id") }
}

internal class Pending(val key: Original, val conversation: String?)

// Single-process debug app, shared across tab changes. Sync the key before dispatch.
// No-backup storage, one outstanding v4 send per account. Drafts are encrypted separately.
internal class Recovery(private val client: HkClient, dir: File) {
    private val owner = digest(client.scope.toByteArray())
    private val file = File(dir, "lio-$owner")
    private companion object { val lock = Any() }

    fun load(): Pending? = synchronized(lock) {
        client.current()
        if (!file.exists()) return null
        require(file.length() in 1..2048)
        val record = response(file.readBytes()).only("owner message_id input_sha256 conversation_id version")
        require(record.text("owner") == owner && record.text("version") == "LIO-message.4")
        val hash = record.text("input_sha256")
        require(sha.matches(hash))
        Pending(Original(mid(record.text("message_id")), hash, 4), record.optional("conversation_id")?.let(::cid))
    }

    fun begin(pending: Pending) = synchronized(lock) {
        client.current()
        val bytes = JsonObject().apply {
            addProperty("owner", owner)
            addProperty("version", "LIO-message.4")
            addProperty("message_id", pending.key.messageId)
            addProperty("input_sha256", pending.key.digest)
            addProperty("conversation_id", pending.conversation)
        }.toString().toByteArray()
        if (!file.createNewFile()) throw IOException("Outstanding message")
        FileOutputStream(file).use { it.write(bytes); it.fd.sync() }
    }

    fun finish(pending: Pending) = synchronized(lock) {
        val saved = load() ?: throw IOException("Missing original")
        require(saved.key.messageId == pending.key.messageId && saved.key.digest == pending.key.digest &&
            saved.conversation == pending.conversation)
        client.current()
        if (!file.delete()) throw IOException("Cannot settle original")
    }
}

internal class Probe(val messageId: String, val position: Long, val revision: Long, val settled: Boolean)

internal class LioChat(private val client: HkClient, private val dir: File) {
    private val recovery = Recovery(client, dir)
    private var previous: Probe? = null
    private var olderCheck: Pair<String, String>? = null

    fun page(conversation: String? = null, before: String? = null, version: Int = 4, locale: G2CLocale = G2CLocale.EN): LioPage {
        val reply = client.call(LioWire.timeline(conversation, before, version))
        if (reply.status != 200) throw HkFailure(reply.status)
        return LioWire.decodeTimeline(reply.body, conversation, before, version, client, locale = locale)
    }

    fun probe(conversation: String?): Probe? {
        val reply = client.call(HkRequest("GET", query("/v4/lio/timeline/status",
            "conversation_id" to conversation?.let(::cid))))
        if (reply.status != 200) throw HkFailure(reply.status)
        val r = response(reply.body).only("version conversation_id latest")
        require(r.text("version") == "LIO-timeline-status.1")
        val chat = r.optional("conversation_id")?.let(::cid)
        require(conversation == null || conversation == chat)
        if (r.field("latest").isJsonNull) {
            require(chat == null)
            return null
        }
        require(chat != null)
        val v = r.field("latest").obj().only("message_id position revision settled")
        return Probe(mid(v.text("message_id")), v.numberAt("position", 1), v.numberAt("revision"), v.flag("settled"))
    }

    fun progress(page: LioPage, locale: G2CLocale = G2CLocale.EN): View {
        require(page.session === client)
        val latest = requireNotNull(probe(page.conversationId))
        val observed = page.messages.firstOrNull { it.pending }
        if (observed != null && latest.messageId != observed.messageId) return continueReading(page, locale)
        val old = previous
        if (old != null && latest.messageId == old.messageId) {
            require(latest.position == old.position && latest.revision >= old.revision)
            if (!latest.settled && latest.revision == old.revision) return View(Notice.Ready, page)
        }
        val refreshed = continueReading(page, locale)
        previous = latest
        return refreshed
    }

    fun continueReading(page: LioPage, locale: G2CLocale = G2CLocale.EN): View {
        require(page.session === client)
        val refreshed = refresh(locale)
        val current = refreshed.page ?: return refreshed
        require(current.conversationId == page.conversationId)
        for (turn in page.messages.filter { it.pending }) {
            val updated = current.messages.singleOrNull { it.messageId == turn.messageId }
            require(updated != null && updated.text == turn.text)
        }
        return refreshed
    }

    fun details(page: LioPage, message: LioMessage): LioRun {
        val (run, status) = OriginalRun.fromLio(client, page, message)
        return LioRun(client, run, status, dir, message.messageId)
    }

    fun supportOffered(page: LioPage, message: LioMessage): Boolean {
        require(page.session === client && message in page.messages && message.status == "completed")
        return supportOffered(requireNotNull(page.conversationId), message.messageId)
    }

    fun supportOffered(chat: String, message: String): Boolean {
        val path = "/v4/lio/local-support-action"
        val reply = client.call(HkRequest("GET", query(path, "conversation_id" to cid(chat), "message_id" to mid(message))))
        if (reply.status != 200) throw HkFailure(reply.status)
        val r = response(reply.body)
        require(r.text("conversation_id") == chat && r.text("message_id") == message)
        r.only("version conversation_id message_id action")
        require(r.text("version") == "LIO-local-support-action.1")
        val action = r.optional("action") ?: return false
        require(action == "open_local_support")
        return true
    }

    enum class Notice { Ready, Unknown, Conflict, Quota, Refused, Accepted, Offline, Invalid, InvalidInput, Expired, Disabled }
    class View(val notice: Notice, val page: LioPage? = null)

    private fun settled(pending: Pending, chat: String, locale: G2CLocale = G2CLocale.EN): View {
        require(pending.conversation == null || pending.conversation == chat)
        val snapshot = page(locale = locale) // check against the default, never switch chats on the strength of a receipt
        require(snapshot.conversationId == chat)
        if (snapshot.messages.none { it.messageId == pending.key.messageId }) {
            // A long absence may have moved the accepted message off the first page.
            // Advance one page per explicit check, without issuing another write.
            val cursor = olderCheck?.takeIf { it.first == pending.key.messageId }?.second ?: snapshot.nextBefore
            val older = cursor?.let { page(chat, it, locale = locale) }
            if (older == null || older.messages.none { it.messageId == pending.key.messageId }) {
                olderCheck = older?.nextBefore?.let { pending.key.messageId to it }
                return View(Notice.Accepted, snapshot)
            }
        }
        olderCheck = null
        recovery.finish(pending)
        return View(Notice.Ready, snapshot)
    }

    fun refresh(locale: G2CLocale = G2CLocale.EN): View {
        val pending = recovery.load() ?: return View(Notice.Ready, page(locale = locale))
        val reply = client.call(pending.key.lookup())
        if (reply.status == 409) return View(Notice.Conflict)
        if (reply.status != 200) return View(Notice.Unknown)
        val chat = pending.key.confirmLookup(reply.body) ?: return View(Notice.Unknown)
        return settled(pending, chat, locale)
    }

    fun send(text: String, language: String, current: LioPage): View {
        require(current.session === client)
        if (recovery.load() != null || current.messages.any { it.pending }) return View(Notice.Unknown)
        val locale = G2CLocale.normalize(language)
        val wireLanguage = locale.toLegacyBilingualWire()
        val q = try {
            LioSend.create(UUID.randomUUID().toString(), text, wireLanguage)
        } catch (_: IllegalArgumentException) {
            return View(Notice.InvalidInput, current)
        }
        if (!current.submitted.compareAndSet(false, true)) return View(Notice.Unknown)
        val pending = Pending(q.original, current.conversationId)
        recovery.begin(pending)
        val reply = client.call(q.post())
        return when (reply.status) {
            200 -> settled(pending, q.confirm(reply.body), locale)
            409 -> View(Notice.Conflict)
            400, 403, 413, 415, 429 -> {
                val quota = reply.status == 429
                require(response(reply.body).only("failure").text("failure") == if (quota) "quota" else "unavailable")
                recovery.finish(pending)
                View(if (quota) Notice.Quota else Notice.Refused)
            }
            else -> View(Notice.Unknown)
        }
    }
}
