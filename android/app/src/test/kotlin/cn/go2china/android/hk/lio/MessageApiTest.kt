package cn.go2china.android.hk.lio

import cn.go2china.android.hk.core.*
import cn.go2china.android.journey.*
import com.google.gson.JsonNull
import com.google.gson.JsonObject
import org.junit.Assert.*
import org.junit.Test
import java.util.Base64

internal fun envelope() = JsonObject().apply { addProperty("request_id", "00000000-0000-4000-8000-000000000001") }
internal fun binding() = JsonObject().apply {
    addProperty("conversation_id", "c")
    addProperty("message_id", "m")
    addProperty("generation", "gen")
    addProperty("run_id", "run")
    addProperty("message_sequence", 1)
}

internal fun original(hash: String = "a".repeat(64)) = binding().apply {
    remove("message_sequence")
    addProperty("sequence", 1)
    addProperty("input_sha256", hash)
}

internal fun reference(version: Int, receipt: JsonObject = original(), body: JsonObject? = null) = receipt.deepCopy().apply {
    val kind = listOf("", "", "travel", "trip", "edit")[version]
    addProperty("version", "MESSAGE-$kind-reference.1")
    addProperty("message_version", "MESSAGE-send.$version")
    addProperty("selection_epoch", 1)
    if (version == 4) {
        addProperty("modification_intent", "none")
        add("trip_context", body?.get("trip_context") ?: response("""{"id":"t","expected_version":1,"content_sha256":"${"a".repeat(64)}","day":null,"item_ids":[]}""".toByteArray()))
        add("resolved_item_ids", com.google.gson.JsonArray().apply { add("first") })
        addProperty("content_version", "structured.1")
        add("namespace", JsonObject().apply {
            addProperty("kind", "travel"); addProperty("id", "b".repeat(32)); addProperty("version", 1)
        })
        add("needs_reference", JsonNull.INSTANCE)
    } else {
        addProperty("context_kind", "none")
        add("context_id", JsonNull.INSTANCE)
        add("context_version", JsonNull.INSTANCE)
        if (version == 3) for (k in listOf("trip_context", "content_sha256", "content_version")) add(k, JsonNull.INSTANCE)
    }
}

class MessageApiTest {
    private val client = Fake()
    private val api = MessageApi(client)

    @Test fun versionedSendStatusAndHistory() {
        for (v in 1..4) {
            val trip = if (v == 4) TripDiscussion("t", 1, "a".repeat(64), "b".repeat(32), 1) else null
            val d = Discussion(ChatHead(client, "c", "gen", 0), "m", "北京", v, trip)
            lateinit var raw: ByteArray
            lateinit var accepted: JsonObject
            client.handle = {
                assertEquals("POST", it.method)
                assertEquals("/v$v/messages", it.path)
                raw = it.body!!
                val command = response(raw)
                assertEquals("MESSAGE-send.$v", command.text("version"))
                val receipt = original(digest(raw))
                accepted = envelope().apply {
                    add("receipt", receipt)
                    if (v > 1) {
                        addProperty("version", "MESSAGE-accept.$v")
                        add("reference", reference(v, receipt, command))
                    }
                }
                ok(accepted.toString())
            }
            assertEquals("run", d.send().run)
            invalid { d.send() }
            if (v == 1) {
                client.handle = { assertEquals("/v1/message-receipts?message_id=m", it.path); ok(accepted.toString()) }
                assertEquals(digest(raw), d.receipt()!!.hash)
            }
            val status = accepted.deepCopy().apply {
                if (v > 1) addProperty("version", "MESSAGE-send-status.$v")
                add("head", response("""{"conversation_id":"c","generation":"gen","last_sequence":1}""".toByteArray()))
            }
            client.handle = {
                assertEquals("GET", it.method)
                assertEquals("/v$v/message-send-status?conversation_id=c&message_id=m", it.path)
                ok(status.toString())
            }
            assertEquals(v, d.status()!!.version)
            client.handle = { ok(status.toString().replace(digest(raw), "0".repeat(64))) }
            invalid { d.status() }
            val item = JsonObject().apply {
                add("receipt", accepted.get("receipt"))
                addProperty("original_utf8_base64", Base64.getEncoder().encodeToString(raw))
                addProperty("text", "北京")
            }
            for (history in listOf(1, 2, 3, 5)) {
                if (history == 1 && v != 1 || history == 2 && v == 4) continue
                if (history > 1) item.add("reference", accepted.get("reference") ?: JsonNull.INSTANCE)
                if (history == 5) item.addProperty("source_state", if (v == 1) "not_applicable" else "retained")
                val result = envelope().apply {
                    if (history != 1) addProperty("version", "MESSAGE-history.$history")
                    add("messages", com.google.gson.JsonArray().apply { add(item) })
                    add("next_cursor", JsonNull.INSTANCE)
                }
                client.handle = {
                    assertEquals("/v$history/message-history?conversation_id=c&limit=20", it.path)
                    ok(result.toString())
                }
                assertEquals("北京", api.history("c", "gen", history).rows.single().text)
                invalid { api.history("c", "other", history) }
                client.handle = { ok(result.toString().replace("北京", "other")) }
                invalid { api.history("c", "gen", history) }
            }
        }
        invalid { api.history("c", "gen", 4) }
    }

    @Test fun conversationsAndDraftCas() {
        client.handle = {
            assertEquals("PUT", it.method)
            assertEquals("/v1/conversations?conversation_id=c", it.path)
            ok("""{"request_id":"request","conversation_id":"c","generation":"gen","last_sequence":0}""")
        }
        assertEquals(0L, api.open("c").sequence)
        client.handle = {
            assertEquals("/v1/conversations?limit=20&cursor=a%2Bb", it.path)
            ok("""{"request_id":"request","conversations":[{"conversation_id":"c","generation":"gen","epoch":0,"list_sequence":1}],"next_cursor":null}""")
        }
        assertEquals("c", api.conversations("a+b").rows.single().id)
        val path = "/v1/message-drafts?conversation_id=c&generation=gen"
        val draft = """{"request_id":"request","draft":{"conversation_id":"c","generation":"gen","revision":1,"original_utf8_base64":"YWJj"}}"""
        client.handle = {
            assertEquals("PUT", it.method)
            assertEquals("$path&expected_revision=0", it.path)
            assertEquals("abc", it.body!!.decodeToString())
            ok(draft)
        }
        assertEquals(1L, api.saveDraft("c", "gen", 0, "abc").revision)
        client.handle = { assertEquals("GET", it.method); assertEquals(path, it.path); ok(draft) }
        assertEquals("abc", api.draft("c", "gen")!!.text)
        client.handle = { ok(draft) }
        invalid { api.saveDraft("c", "gen", 1, "abc") }
        invalid { api.saveDraft("c", "gen", 0, "def") }
        client.handle = { HkResponse(409, byteArrayOf()) }
        assertEquals(409, assertThrows(HkFailure::class.java) { api.saveDraft("c", "gen", 1, "def") }.status)
    }

    @Test fun associationRequiresOriginalRun() {
        val a = Accepted(client, original(), 2)
        val result = envelope().apply {
            add("association", binding().apply { addProperty("attempt_id", "at"); addProperty("operation_id", "op") })
        }
        client.handle = { assertEquals("/v1/message-usage-association?message_id=m", it.path); ok(result.toString()) }
        assertEquals("op", a.association().operation)
        client.handle = { ok(result.toString().replace("\"run\"", "\"other\"")) }
        invalid { a.association() }
        client.handle = { HkResponse(503, byteArrayOf()) }
        assertThrows(HkFailure::class.java) { a.association() }
    }

    @Test fun demoRequiresOwnDigestAndNoFallback() {
        val demo = DemoDialogue(client, "m", "北京", "zh")
        lateinit var result: String
        client.handle = {
            assertEquals("POST", it.method)
            assertEquals("/v1/demo-dialogue/messages", it.path)
            result = """{"request_id":"request","version":"DEMO-dialogue-receipt.1","receipt":{"message_id":"m","conversation_id":"demo-dialogue-${"b".repeat(32)}","run_id":"r","input_sha256":"${digest(it.body!!)}"}}"""
            ok(result)
        }
        assertEquals("r", demo.send().run)
        invalid { demo.send() }
        client.handle = { assertEquals("/v1/demo-dialogue/messages?message_id=m", it.path); ok(result) }
        assertEquals("r", demo.lookup()!!.run)
        invalid { DemoDialogue(client, "m", "other", "zh").lookup() }
    }
}
