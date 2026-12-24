package cn.go2china.android

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import cn.go2china.android.hk.core.*
import cn.go2china.android.hk.lio.LioSend
import cn.go2china.android.hk.lio.digest
import cn.go2china.android.journey.*
import com.google.gson.*
import java.io.File
import java.io.IOException
import java.nio.file.Files
import java.nio.file.StandardCopyOption.ATOMIC_MOVE
import java.nio.file.StandardCopyOption.REPLACE_EXISTING
import java.util.UUID

internal data class ProbeEvidence(val id: String, val hash: String, val reads: Int, val accepted: Int)

// Only the four public examples can be accepted. The simulated recipient persists an index,
// not a free-text body, so a restart can recover a receipt without submitting a message again.
private val questions = listOf("dinner", "help", "晚餐", "求助")
private const val LAST_CHECK = 3
private data class Sample(val id: String, val index: Int, val locale: String, val hash: String, val reads: Int) {
    fun row(): JsonObject {
        val text = questions[index]
        val help = text == "help" || text == "求助"
        val reply = when {
            locale == "zh" && help -> "我可以帮你准备一张中文求助卡。"
            locale == "zh" -> "第 2 天 18:30 吃烤鸭。"
            help -> "I can help you show a request for assistance in Chinese."
            else -> "Peking duck dinner is at 18:30 on day 2."
        }
        return probeJson("""{"status":"completed","failure":null,"activity":null,"trip":null,"memory":null,"progress":null,"sources":[],"question_groups":[],"profile":[],"notices":[],"exits":[]}""").apply {
            addProperty("message_id", id)
            addProperty("text", text)
            addProperty("answer", reply)
            add("segments", JsonArray().apply {
                add(JsonObject().apply { addProperty("purpose", "response"); addProperty("text", reply) })
            })
        }
    }
}

internal class ReceiptScenario(directory: File, scope: String) {
    private val owner = digest(scope.encodeToByteArray())
    private val file = File(directory, "receipt-demo-$owner")
    private val cid = "lio-dialogue-" + owner.take(32)
    var evidence by mutableStateOf<ProbeEvidence?>(null)
        private set

    private companion object { val lock = Any() }

    private fun load(): List<Sample> {
        if (Files.notExists(file.toPath())) return emptyList()
        require(file.length() in 1..16_384)
        val data = response(file.readBytes())
        require(data.text("owner") == owner)
        val entries = data.field("rows")
        require(entries.isJsonArray && entries.asJsonArray.size() in 1..20)
        val seen = mutableSetOf<String>()
        return entries.asJsonArray.mapIndexed { i, element ->
            val row = element.obj()
            val id = row.text("id")
            require(UUID.fromString(id).toString() == id && seen.add(id))
            val index = row.field("sample").toString().toInt()
            val locale = row.text("locale")
            val reads = row.field("reads").toString().toInt()
            require(index in questions.indices && reads in 0..LAST_CHECK)
            require(i == entries.asJsonArray.size() - 1 || reads == LAST_CHECK)
            val hash = row.text("hash")
            require(hash == LioSend.create(id, questions[index], locale).digest)
            Sample(id, index, locale, hash, reads)
        }
    }

    private fun store(rows: List<Sample>) {
        val data = JsonObject().apply {
            addProperty("owner", owner)
            add("rows", JsonArray().apply {
                for (row in rows) add(JsonObject().apply {
                    addProperty("id", row.id)
                    addProperty("hash", row.hash)
                    addProperty("locale", row.locale)
                    addProperty("sample", row.index)
                    addProperty("reads", row.reads)
                })
            })
        }
        val temp = File(file.parentFile, file.name + ".tmp")
        temp.outputStream().use {
            it.write(data.toString().encodeToByteArray())
            it.fd.sync()
        }
        Files.move(temp.toPath(), file.toPath(), ATOMIC_MOVE, REPLACE_EXISTING)
        show(rows)
    }

    private fun show(rows: List<Sample>) {
        evidence = rows.lastOrNull()?.let { ProbeEvidence(it.id, it.hash, it.reads, rows.size) }
    }

    fun exchange(request: HkRequest): HkResponse = synchronized(lock) {
        val rows = load()
        show(rows)
        val path = request.path
        when {
            request.method == "POST" && path == "/v4/lio/messages" -> {
                val bytes = requireNotNull(request.body)
                val body = response(bytes)
                val id = body.text("message_id")
                val index = questions.indexOf(body.text("text"))
                if (index < 0) return probeError(400, "unavailable")
                require(UUID.fromString(id).toString() == id)
                if (rows.any { it.id == id || it.reads != LAST_CHECK }) return probeError(409, "conflict")
                val locale = body.text("locale")
                val original = LioSend.create(id, questions[index], locale)
                require(original.bytes.contentEquals(bytes))
                store((rows + Sample(id, index, locale, original.digest, 0)).takeLast(20))
                // The local recipient has accepted it, but the application never saw the POST reply.
                throw IOException("Simulated lost response")
            }
            request.method == "GET" && path.startsWith("/v4/lio/messages?") -> {
                val last = rows.lastOrNull() ?: return missing()
                if (path != "/v4/lio/messages?message_id=${last.id}&input_sha256=${last.hash}") {
                    return if (path.startsWith("/v4/lio/messages?message_id=${last.id}&"))
                        probeError(409, "conflict") else missing()
                }
                val n = minOf(LAST_CHECK, last.reads + 1)
                if (last.reads < LAST_CHECK) store(rows.dropLast(1) + last.copy(reads = n))
                when (n) {
                    1 -> probeError(503, "unavailable")
                    2 -> missing()
                    else -> probeReply(JsonObject().apply {
                        addProperty("version", "LIO-message-lookup.4")
                        add("receipt", JsonObject().apply {
                            addProperty("version", "LIO-message-receipt.4")
                            addProperty("conversation_id", cid)
                            addProperty("message_id", last.id)
                        })
                    })
                }
            }
            request.method == "GET" && (path == "/v4/lio/timeline" || path == "/v4/lio/timeline?conversation_id=$cid") -> {
                val visible = rows.filter { it.reads == LAST_CHECK }
                probeReply(JsonObject().apply {
                    addProperty("version", "LIO-timeline.4")
                    addProperty("conversation_id", cid.takeIf { visible.isNotEmpty() })
                    add("messages", JsonArray().apply { visible.forEach { add(it.row()) } })
                    add("next_before", JsonNull.INSTANCE)
                })
            }
            else -> probeError(404, "offline_fixture_unavailable")
        }
    }

    private fun missing() = probeReply(probeJson("""{"version":"LIO-message-lookup.4","receipt":null}"""))
}
